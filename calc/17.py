#!/usr/bin/env python3
"""Reproducible arithmetic models for PLT-17 (Chaos Engineering & Safety Guardrails).

Standard-library only. Computes:
  1. Error-budget worst-case burn under varying blast-radius traffic fractions & abort latencies.
  2. Compound timeout amplification of 5% packet loss + 100 ms latency across multi-hop serial RPC chains.
  3. End-to-end automated abort latency breakdown and inverse max safe blast-radius sizing.
  4. Two-proportion Z-test sample size & minimum observation window for steady-state hypothesis testing.
"""

import math


def error_budget_guardrail():
    """Model 1: Worst-case monthly error budget consumption under bounded blast radius.

    Basis:
      - Monthly window: 30 days = 43,200 min = 2,592,000 s.
      - SLO 99.95% -> monthly error budget = 21.6 min = 1,296 s.
      - SLO 99.99% -> monthly error budget = 4.32 min = 259.2 s.
      - Worst-case assumption: 100% failure within the experimental traffic fraction f
        for the full end-to-end abort duration T_abort (seconds), while control group stays healthy.
      - Effective fleet downtime (s): delta_B = f * T_abort.
      - Budget share (%): (delta_B / B_month) * 100.
    """
    month_s = 30 * 24 * 3600  # 2,592,000 s
    b_9995_s = month_s * (1.0 - 0.9995)  # 1,296.0 s = 21.6 min
    b_9999_s = month_s * (1.0 - 0.9999)  # 259.2 s = 4.32 min

    fractions = [0.01, 0.05, 0.10, 0.25, 1.00]
    t_aborts = [30, 60, 180, 600]

    rows = []
    for f in fractions:
        for t in t_aborts:
            eff_s = f * t
            eff_min = eff_s / 60.0
            pct_9995 = (eff_s / b_9995_s) * 100.0
            pct_9999 = (eff_s / b_9999_s) * 100.0
            rows.append(
                {
                    "f_pct": f * 100.0,
                    "t_abort_s": t,
                    "eff_s": eff_s,
                    "eff_min": eff_min,
                    "pct_9995": pct_9995,
                    "pct_9999": pct_9999,
                    "denom_9995": b_9995_s / eff_s,
                }
            )
    # Reference: unguarded 32-min full-fleet impact (1,920 s) vs 99.95% budget
    outage_32m_pct = (1920.0 / b_9995_s) * 100.0
    return {
        "b_9995_s": b_9995_s,
        "b_9995_min": b_9995_s / 60.0,
        "b_9999_s": b_9999_s,
        "b_9999_min": b_9999_s / 60.0,
        "rows": rows,
        "outage_32m_pct": outage_32m_pct,
    }


def _hop_retransmit_dist(p_loss, rto_ms=200.0, max_k=8):
    """Exact discrete distribution of extra TCP RTO delay on one lossy traversal.

    For short RPC messages (1-2 MSS) where Fast Retransmit (3 DupACKs) cannot trigger,
    each packet loss incurs exponential backoff RTO:
      k = 0 losses -> 0 ms
      k = 1 loss   -> rto_ms
      k = 2 losses -> rto_ms * (1 + 2) = 3 * rto_ms
      k losses     -> rto_ms * (2^k - 1)
    with P(K = k) = (p_loss^k) * (1 - p_loss) for k < max_k, and tail lumped at max_k.
    """
    dist = {}
    rem = 1.0
    for k in range(max_k):
        prob = (p_loss**k) * (1.0 - p_loss)
        delay = rto_ms * ((2**k) - 1)
        dist[delay] = dist.get(delay, 0.0) + prob
        rem -= prob
    tail_delay = rto_ms * ((2**max_k) - 1)
    dist[tail_delay] = dist.get(tail_delay, 0.0) + rem
    return dist


def _convolve(d1, d2):
    out = {}
    for k1, p1 in d1.items():
        for k2, p2 in d2.items():
            k = k1 + k2
            out[k] = out.get(k, 0.0) + p1 * p2
    return out


def _multi_traversal_dist(n_traversals, p_loss, rto_ms=200.0):
    single = _hop_retransmit_dist(p_loss, rto_ms=rto_ms)
    acc = {0.0: 1.0}
    for _ in range(n_traversals):
        acc = _convolve(acc, single)
    return acc


def _percentile(dist, q):
    cum = 0.0
    for val in sorted(dist):
        cum += dist[val]
        if cum >= q:
            return val
    return max(dist)


def chain_timeout_amplification():
    """Model 2: Compound effect of 5% packet loss and 100 ms delay on a 3-hop serial RPC chain.

    Baseline topology:
      - H = 3 serial RPC hops (A -> B -> C -> D).
      - Normal per-hop baseline latency (processing + clean RTT): t0 = 30 ms -> 3-hop baseline = 90 ms.
      - End-to-end deadline: T_deadline = 500 ms (clean headroom = 410 ms).
      - Linux TCP_RTO_MIN baseline = 200 ms (RFC 6298 exponential backoff: 200, 400, 800 ms ...).
    Evaluates:
      (a) Clean baseline (0% loss, 0 ms delay)
      (b) Loss only: 5% unidirectional loss, 0 ms delay (3 traversals)
      (c) Delay only: 0% loss, +100 ms/hop delay (total +300 ms -> headroom shrinks to 110 ms)
      (d) Compound (unidirectional): 5% loss + 100 ms/hop delay across 3 hops
      (e) Compound (bidirectional loss): 5% loss on both request & response (6 traversals) + 100 ms/hop delay
      (f) Sensitivity across hop depth H = 1..5 under compound fault (with deadline scaled as 150*H + 50 ms
          and fixed 500 ms deadline for H=1..4) and across injected delay 0..150 ms.
    """
    t0_per_hop = 30.0
    deadline_3hop = 500.0
    rto_ms = 200.0

    scenarios = [
        ("基线（0% 丢包 + 0 ms 延迟）", 3, 3, 0.0, 0.0, deadline_3hop),
        ("单因素：仅 5% 单向丢包（0 ms 延迟）", 3, 3, 0.05, 0.0, deadline_3hop),
        ("单因素：仅 +100 ms/跳延迟（0% 丢包）", 3, 3, 0.0, 100.0, deadline_3hop),
        ("复合：5% 单向丢包 + 100 ms/跳延迟", 3, 3, 0.05, 100.0, deadline_3hop),
        ("复合：5% 双向丢包 + 100 ms/跳延迟", 3, 6, 0.05, 100.0, deadline_3hop),
        ("复合：5% 单向丢包 + 100 ms/跳（RTO=300 ms）", 3, 3, 0.05, 100.0, deadline_3hop),
    ]

    results = []
    for name, hops, travs, p_loss, add_delay, dl in scenarios:
        use_rto = 300.0 if "RTO=300" in name else rto_ms
        base_total = hops * (t0_per_hop + add_delay)
        headroom = dl - base_total
        extra_dist = _multi_traversal_dist(travs, p_loss, rto_ms=use_rto)
        total_dist = {base_total + k: v for k, v in extra_dist.items()}
        p_timeout = sum(v for k, v in total_dist.items() if k > dl)
        p95 = _percentile(total_dist, 0.95)
        p99 = _percentile(total_dist, 0.99)
        mean_lat = sum(k * v for k, v in total_dist.items())
        results.append(
            {
                "name": name,
                "hops": hops,
                "traversals": travs,
                "p_loss_pct": p_loss * 100.0,
                "add_delay_ms": add_delay,
                "base_total_ms": base_total,
                "headroom_ms": headroom,
                "timeout_pct": p_timeout * 100.0,
                "mean_ms": mean_lat,
                "p95_ms": p95,
                "p99_ms": p99,
            }
        )

    # Amplification ratio: compound unidirectional vs loss-only
    loss_only_pct = results[1]["timeout_pct"]
    comp_uni_pct = results[3]["timeout_pct"]
    amp_factor = comp_uni_pct / loss_only_pct

    # Sweep injected per-hop delay from 0 to 150 ms at fixed 5% unidirectional loss (3 hops, deadline 500 ms)
    delay_sweep = []
    for d in [0, 30, 60, 70, 80, 100, 120, 140]:
        base = 3 * (t0_per_hop + d)
        extra = _multi_traversal_dist(3, 0.05, rto_ms=rto_ms)
        p_to_uni = sum(v for k, v in extra.items() if base + k > deadline_3hop) * 100.0
        extra_bi = _multi_traversal_dist(6, 0.05, rto_ms=rto_ms)
        p_to_bi = sum(v for k, v in extra_bi.items() if base + k > deadline_3hop) * 100.0
        delay_sweep.append(
            {
                "add_delay_ms": d,
                "base_total_ms": base,
                "headroom_ms": deadline_3hop - base,
                "uni_timeout_pct": p_to_uni,
                "bi_timeout_pct": p_to_bi,
            }
        )

    # Sweep hop count H = 1..5 under 5% loss + 100 ms/hop delay, assuming deadline = 130*H + 110 ms
    # (keeps constant 110 ms post-delay headroom so any single packet loss breaks deadline)
    hop_sweep = []
    for h in range(1, 6):
        uni_to = (1.0 - (1.0 - 0.05) ** h) * 100.0
        bi_to = (1.0 - (1.0 - 0.05) ** (2 * h)) * 100.0
        # Unbounded per-hop retry amplification when per-hop retry count = 2 (max 3 attempts)
        # and observed per-hop timeout prob under compound overload is q = 0.20 vs 0.05
        # Total requests reaching bottom layer per top request: (1 + q + q^2)^h
        amp_q05 = (1.0 + 0.05 + 0.05**2) ** h
        amp_q20 = (1.0 + 0.20 + 0.20**2) ** h
        hop_sweep.append(
            {
                "hops": h,
                "uni_timeout_pct": uni_to,
                "bi_timeout_pct": bi_to,
                "retry_amp_q05": amp_q05,
                "retry_amp_q20": amp_q20,
            }
        )

    return {
        "scenarios": results,
        "amp_factor": amp_factor,
        "delay_sweep": delay_sweep,
        "hop_sweep": hop_sweep,
    }


def abort_latency_breakdown():
    """Model 3: End-to-end automated abort latency breakdown & max safe blast-radius sizing.

    Under a single-experiment worst-case budget cap of 0.5% of the 99.95% monthly error budget
    (0.005 * 1,296 s = 6.48 s effective fleet downtime), calculates max safe traffic share f_max = 6.48 / T_abort.
    """
    cap_s = 0.005 * 1296.0  # 6.48 s = 0.5% of 21.6 min budget
    profiles = [
        # (name, emit_s, eval_s, dispatch_s, converge_s)
        ("极速本地流式（Envoy/Mantis 级）", 5.0, 10.0, 2.0, 3.0),
        ("标准 Prometheus + Chaos Mesh", 15.0, 30.0, 5.0, 10.0),
        ("CloudWatch 标准 1m×2 点 + AWS FIS", 15.0, 120.0, 5.0, 10.0),
        ("CloudWatch 1m×3 点 + AWS FIS", 15.0, 180.0, 5.0, 10.0),
        ("无自动中止（人工值班 10 min 撤回）", 60.0, 180.0, 300.0, 60.0),
        ("边界 BGP 切流回滚（对照 32 min 级收敛）", 20.0, 40.0, 60.0, 1800.0),
    ]
    rows = []
    for name, emit, ev, disp, conv in profiles:
        total = emit + ev + disp + conv
        f_max_pct = min(100.0, (cap_s / total) * 100.0)
        burn_at_5pct = (0.05 * total / 1296.0) * 100.0
        rows.append(
            {
                "name": name,
                "emit_s": emit,
                "eval_s": ev,
                "dispatch_s": disp,
                "converge_s": conv,
                "total_s": total,
                "f_max_pct": f_max_pct,
                "burn_at_5pct": burn_at_5pct,
            }
        )
    return {"cap_s": cap_s, "rows": rows}


def statistical_sample_power():
    """Model 4: Two-proportion Z-test sample size & minimum observation window.

    Detects error-rate degradation from baseline p0 to p1 at two-sided alpha = 0.05
    (z_alpha = 1.959964) and power 1 - beta = 0.80 (z_beta = 0.841621).
    """
    z_a = 1.959963984540054
    z_b = 0.8416212335729143
    p0 = 0.001  # 0.1% baseline error rate

    cases = [
        # (delta_pct, total_qps, exp_frac)
        (0.2, 5000, 0.01),
        (0.2, 5000, 0.05),
        (0.5, 5000, 0.01),
        (0.2, 200, 0.01),
        (0.2, 200, 0.05),
        (0.5, 200, 0.05),
    ]
    rows = []
    for delta_pct, qps, frac in cases:
        p1 = p0 + delta_pct / 100.0
        p_bar = 0.5 * (p0 + p1)
        num = (
            z_a * math.sqrt(2.0 * p_bar * (1.0 - p_bar))
            + z_b * math.sqrt(p0 * (1.0 - p0) + p1 * (1.0 - p1))
        ) ** 2
        n_per_arm = math.ceil(num / ((p1 - p0) ** 2))
        arm_qps = qps * frac
        duration_s = n_per_arm / arm_qps
        rows.append(
            {
                "p0_pct": p0 * 100.0,
                "p1_pct": p1 * 100.0,
                "delta_pct": delta_pct,
                "total_qps": qps,
                "exp_frac_pct": frac * 100.0,
                "arm_qps": arm_qps,
                "n_per_arm": n_per_arm,
                "duration_s": duration_s,
                "duration_min": duration_s / 60.0,
            }
        )
    return rows


if __name__ == "__main__":
    print("=== MODEL 1: Error-Budget Guardrail (99.95% = 21.6 min = 1,296 s) ===")
    m1 = error_budget_guardrail()
    print(
        f"99.95% budget = {m1['b_9995_min']:.2f} min ({m1['b_9995_s']:.0f} s) | "
        f"99.99% budget = {m1['b_9999_min']:.2f} min ({m1['b_9999_s']:.1f} s) | "
        f"32-min full outage = {m1['outage_32m_pct']:.2f}% of 99.95% budget"
    )
    print(
        f"{'f(%)':>6} {'T_abort(s)':>10} {'Eff(s)':>8} {'Eff(min)':>9} "
        f"{'%B(99.95)':>10} {'1/N(99.95)':>11} {'%B(99.99)':>10}"
    )
    for r in m1["rows"]:
        print(
            f"{r['f_pct']:6.1f} {r['t_abort_s']:10d} {r['eff_s']:8.2f} {r['eff_min']:9.4f} "
            f"{r['pct_9995']:9.4f}% {r['denom_9995']:11.1f} {r['pct_9999']:9.4f}%"
        )

    print("\n=== MODEL 2: 3-Hop Serial RPC Compound Timeout Amplification ===")
    m2 = chain_timeout_amplification()
    print(f"Compound vs Loss-only amplification factor: {m2['amp_factor']:.2f}x")
    for s in m2["scenarios"]:
        print(
            f"  {s['name']}: base={s['base_total_ms']:.0f} ms, headroom={s['headroom_ms']:.0f} ms, "
            f"timeout={s['timeout_pct']:.2f}%, mean={s['mean_ms']:.1f} ms, p95={s['p95_ms']:.0f} ms, p99={s['p99_ms']:.0f} ms"
        )
    print("\n  Delay sweep (3 hops, 5% loss, deadline=500 ms):")
    for d in m2["delay_sweep"]:
        print(
            f"    +{d['add_delay_ms']:3d} ms/hop -> base={d['base_total_ms']:3.0f} ms, "
            f"headroom={d['headroom_ms']:3.0f} ms, uni_to={d['uni_timeout_pct']:6.2f}%, bi_to={d['bi_timeout_pct']:6.2f}%"
        )
    print("\n  Hop sweep (5% loss + 100 ms/hop, headroom=110 ms):")
    for h in m2["hop_sweep"]:
        print(
            f"    H={h['hops']}: uni_to={h['uni_timeout_pct']:6.2f}%, bi_to={h['bi_timeout_pct']:6.2f}%, "
            f"retry_amp(q=5%)={h['retry_amp_q05']:.3f}x, retry_amp(q=20%)={h['retry_amp_q20']:.3f}x"
        )

    print("\n=== MODEL 3: Abort Latency Breakdown & Max Safe Blast Radius (Cap = 0.5% Budget = 6.48 s) ===")
    m3 = abort_latency_breakdown()
    for r in m3["rows"]:
        print(
            f"  {r['name']}: emit={r['emit_s']:.0f}s + eval={r['eval_s']:.0f}s + disp={r['dispatch_s']:.0f}s "
            f"+ conv={r['converge_s']:.0f}s = {r['total_s']:.0f}s | f_max={r['f_max_pct']:.2f}% | burn@5%={r['burn_at_5pct']:.2f}%"
        )

    print("\n=== MODEL 4: Two-Proportion Z-Test Sample Size & Observation Window ===")
    for r in statistical_sample_power():
        print(
            f"  p0={r['p0_pct']:.1f}%->p1={r['p1_pct']:.1f}% (+{r['delta_pct']:.1f}%), QPS={r['total_qps']}, "
            f"f={r['exp_frac_pct']:.0f}% ({r['arm_qps']:.0f} req/s) -> n={r['n_per_arm']}, dur={r['duration_s']:.1f}s ({r['duration_min']:.2f} min)"
        )
