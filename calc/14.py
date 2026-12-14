#!/usr/bin/env python3
"""Reproducible arithmetic models for PLT-14: Production Load Testing & Shadowing.

Models (pure Python standard library):
  1. Multi-region progressive traffic-drain stress arithmetic & error-budget burn.
  2. Traffic shadowing proxy CPU, memory buffer, NIC bandwidth & AWS Cross-AZ cost.
  3. M/M/c queueing knee point, adaptive step-load schedule & Coordinated Omission bias.
  4. Multi-hop W3C Baggage tag-propagation leak probability & fail-closed guard impact.

All illustrative parameters are explicitly documented; cloud transfer rate ($0.01/GB
per direction across AWS Availability Zones) anchors to AWS EC2 On-Demand Pricing
verified in December 2026.
"""

import math


def drain_traffic_shift(global_qps=120_000, n_regions=3):
    """Compute progressive single-region drain ratios and target multipliers.

    With N equally balanced active regions, each carries global_qps / N at baseline.
    Shifting fraction alpha of Region A's traffic into Region B gives:
      share_A = (1 - alpha) / N
      share_B = (1 + alpha) / N   (target multiplier = 1 + alpha)
      share_C = 1 / N             (control regions remain at 1.0x)
    Full single-region evacuation across N-1 survivors imposes multiplier N / (N - 1),
    which is matched on Region B alone when alpha_eq = 1 / (N - 1).
    """
    base_qps = global_qps / n_regions
    steps = []
    for alpha in (0.0, 0.10, 0.20, 0.30, 0.40, 0.50, 0.60, 0.75, 1.00):
        qps_a = base_qps * (1.0 - alpha)
        qps_b = base_qps * (1.0 + alpha)
        qps_c = base_qps
        steps.append(
            {
                "alpha_pct": alpha * 100.0,
                "share_a_pct": (1.0 - alpha) / n_regions * 100.0,
                "share_b_pct": (1.0 + alpha) / n_regions * 100.0,
                "share_c_pct": 1.0 / n_regions * 100.0,
                "qps_a": qps_a,
                "qps_b": qps_b,
                "qps_c": qps_c,
                "mult_b": 1.0 + alpha,
                "shifted_global_pct": alpha / n_regions * 100.0,
            }
        )

    topology_compare = []
    for n in (2, 3, 4, 5):
        n_plus_1_mult = n / (n - 1)
        alpha_eq = 1.0 / (n - 1)
        shifted_global = alpha_eq / n
        target_global = (1.0 + alpha_eq) / n
        topology_compare.append(
            {
                "n_regions": n,
                "base_share_pct": 100.0 / n,
                "evac_mult": n_plus_1_mult,
                "alpha_eq_pct": alpha_eq * 100.0,
                "shifted_global_pct": shifted_global * 100.0,
                "target_global_pct": target_global * 100.0,
            }
        )

    # Error-budget burn for 99.95% monthly SLO (30 days = 43,200 min -> 21.60 min budget)
    monthly_min = 30.0 * 24.0 * 60.0
    slo = 0.9995
    budget_min = monthly_min * (1.0 - slo)
    burn_scenarios = []
    for label, target_share, err_rate, abort_sec in (
        ("自动闭环熔断（2 min / 2% 报错）", 0.50, 0.02, 120.0),
        ("自动闭环熔断（2 min / 5% 报错）", 0.50, 0.05, 120.0),
        ("半自动人工介入（10 min / 5% 报错）", 0.50, 0.05, 600.0),
        ("无自动回切（15 min / 20% 报错）", 0.50, 0.20, 900.0),
    ):
        global_err = target_share * err_rate
        outage_equiv_min = (abort_sec / 60.0) * global_err
        budget_pct = (outage_equiv_min / budget_min) * 100.0
        burn_scenarios.append(
            {
                "label": label,
                "target_share_pct": target_share * 100.0,
                "err_rate_pct": err_rate * 100.0,
                "abort_min": abort_sec / 60.0,
                "global_err_pct": global_err * 100.0,
                "outage_equiv_min": outage_equiv_min,
                "budget_pct": budget_pct,
            }
        )

    return {
        "global_qps": global_qps,
        "n_regions": n_regions,
        "base_qps": base_qps,
        "steps": steps,
        "topology_compare": topology_compare,
        "budget_min": budget_min,
        "burn_scenarios": burn_scenarios,
    }


def shadowing_overhead(
    qps=40_000,
    req_kib=6.0,
    resp_kib=18.0,
    base_qps_per_vcpu=4_000.0,
    mirror_cpu_factor=0.75,
    cross_az_usd_per_gb_each_dir=0.01,
):
    """Compute Envoy traffic-shadowing proxy CPU, NIC bandwidth, memory & AWS transfer cost.

    Billing units:
      - Payload size uses binary KiB (1,024 B); AWS data transfer uses decimal GB (10^9 B).
      - AWS Cross-AZ transfer charges $0.01/GB out + $0.01/GB in = $0.02/GB per crossing.
      - Because Envoy opens a real upstream connection to the mirror cluster and reads/drains
        its HTTP response before discarding it, both request egress and response ingress
        traverse the network unless the mirror endpoint returns a lightweight 204 response.
    """
    req_bytes = req_kib * 1024.0
    resp_bytes = resp_kib * 1024.0
    base_vcpu = qps / base_qps_per_vcpu
    cross_az_combined = 2.0 * cross_az_usd_per_gb_each_dir  # $0.02/GB per crossing

    rows = []
    for m in (0.01, 0.05, 0.10, 0.25, 0.50, 1.00):
        mqps = qps * m
        extra_vcpu = base_vcpu * m * mirror_cpu_factor
        total_vcpu = base_vcpu + extra_vcpu
        cpu_overhead_pct = (extra_vcpu / base_vcpu) * 100.0

        egress_gbps = (mqps * req_bytes * 8.0) / 1e9
        ingress_gbps = (mqps * resp_bytes * 8.0) / 1e9
        total_gbps = egress_gbps + ingress_gbps

        req_gb_per_h = (mqps * req_bytes * 3600.0) / 1e9
        resp_gb_per_h = (mqps * resp_bytes * 3600.0) / 1e9
        total_gb_per_h = req_gb_per_h + resp_gb_per_h

        cross_az_usd_h = total_gb_per_h * cross_az_combined
        cross_az_usd_day = cross_az_usd_h * 24.0
        cross_az_usd_month = cross_az_usd_day * 30.0

        # Lightweight 204 response (0.2 KiB = 204.8 B) optimization
        resp_204_gb_per_h = (mqps * (0.2 * 1024.0) * 3600.0) / 1e9
        cross_az_204_usd_h = (req_gb_per_h + resp_204_gb_per_h) * cross_az_combined
        saving_pct = (1.0 - cross_az_204_usd_h / cross_az_usd_h) * 100.0

        rows.append(
            {
                "mirror_pct": m * 100.0,
                "mqps": mqps,
                "extra_vcpu": extra_vcpu,
                "total_vcpu": total_vcpu,
                "cpu_overhead_pct": cpu_overhead_pct,
                "egress_gbps": egress_gbps,
                "ingress_gbps": ingress_gbps,
                "total_gbps": total_gbps,
                "total_gb_per_h": total_gb_per_h,
                "cross_az_usd_h": cross_az_usd_h,
                "cross_az_usd_day": cross_az_usd_day,
                "cross_az_usd_month": cross_az_usd_month,
                "cross_az_204_usd_h": cross_az_204_usd_h,
                "saving_204_pct": saving_pct,
            }
        )

    # Full-body buffering memory risk (pre-streaming shadow or slow mirror backpressure)
    buf_normal_mib = (qps * 0.040 * req_bytes) / (1024.0 ** 2)
    buf_slow_mib = (qps * 1.500 * req_bytes) / (1024.0 ** 2)
    # 5% of traffic (2,000 req/s) are 2 MiB uploads held for 1.5 s
    upload_qps = qps * 0.05
    buf_upload_gib = (upload_qps * 1.500 * (2.0 * 1024.0 ** 2)) / (1024.0 ** 3)

    return {
        "qps": qps,
        "req_kib": req_kib,
        "resp_kib": resp_kib,
        "base_vcpu": base_vcpu,
        "rows": rows,
        "buf_normal_mib": buf_normal_mib,
        "buf_slow_mib": buf_slow_mib,
        "buf_upload_gib": buf_upload_gib,
    }


def _erlang_c(c, rho):
    """Exact Erlang-C queueing probability C(c, a) with a = c * rho."""
    a = c * rho
    sum_terms = sum((a ** k) / math.factorial(k) for k in range(c))
    top_term = (a ** c) / (math.factorial(c) * (1.0 - rho))
    return top_term / (sum_terms + top_term)


def _mmc_sojourn_cdf(t_ms, c, mu_per_ms, rho, p_q):
    """Exact CDF P(W <= t) for M/M/c total sojourn time W = W_q + S.

    Since W_q is 0 w.p. (1 - P_Q) and Exp(rate_q) w.p. P_Q where rate_q = c*mu*(1-rho),
    and S ~ Exp(mu) independently:
      P(W <= t) = (1 - P_Q)*(1 - exp(-mu*t)) + P_Q * P(E_q + E_s <= t)
    where for rate_q != mu:
      P(E_q + E_s <= t) = 1 - (rate_q*exp(-mu*t) - mu*exp(-rate_q*t)) / (rate_q - mu)
    and for rate_q == mu:
      P(E_q + E_s <= t) = 1 - (1 + mu*t)*exp(-mu*t).
    """
    mu = mu_per_ms
    rate_q = c * mu * (1.0 - rho)
    cdf_no_q = 1.0 - math.exp(-mu * t_ms)
    if abs(rate_q - mu) < 1e-12:
        cdf_q = 1.0 - (1.0 + mu * t_ms) * math.exp(-mu * t_ms)
    else:
        cdf_q = 1.0 - (
            rate_q * math.exp(-mu * t_ms) - mu * math.exp(-rate_q * t_ms)
        ) / (rate_q - mu)
    return (1.0 - p_q) * cdf_no_q + p_q * cdf_q


def _mmc_sojourn_quantile(q, c, mu_per_ms, rho, p_q):
    """Invert exact M/M/c sojourn CDF by bisection to 1e-6 ms precision."""
    lo, hi = 0.0, 100.0
    while _mmc_sojourn_cdf(hi, c, mu_per_ms, rho, p_q) < q:
        hi *= 2.0
    for _ in range(80):
        mid = 0.5 * (lo + hi)
        if _mmc_sojourn_cdf(mid, c, mu_per_ms, rho, p_q) < q:
            lo = mid
        else:
            hi = mid
    return 0.5 * (lo + hi)


def step_load_knee_and_co(c=16, mean_service_ms=16.0, n_pods=10):
    """Compute exact M/M/c knee-point curve, step schedules & Coordinated Omission bias.

    Each pod has c=16 concurrent worker slots with mean service time S=16.0 ms
    (mu_slot = 62.5 req/s, pod capacity = 1,000 req/s, 10-pod cluster = 10,000 req/s).
    """
    mu_per_ms = 1.0 / mean_service_ms
    cluster_cap = n_pods * c * (1000.0 / mean_service_ms)

    curve = []
    rhos = (0.30, 0.50, 0.60, 0.70, 0.75, 0.80, 0.85, 0.90, 0.92, 0.95)
    prev_p99 = None
    prev_rho = None
    for rho in rhos:
        p_q = _erlang_c(c, rho)
        wq_ms = p_q / (c * mu_per_ms * (1.0 - rho))
        w_ms = mean_service_ms + wq_ms
        p50 = _mmc_sojourn_quantile(0.50, c, mu_per_ms, rho, p_q)
        p95 = _mmc_sojourn_quantile(0.95, c, mu_per_ms, rho, p_q)
        p99 = _mmc_sojourn_quantile(0.99, c, mu_per_ms, rho, p_q)
        slope_p99_per_10pct = (
            (p99 - prev_p99) / ((rho - prev_rho) * 10.0)
            if prev_p99 is not None
            else 0.0
        )
        curve.append(
            {
                "rho": rho,
                "qps": cluster_cap * rho,
                "p_q_pct": p_q * 100.0,
                "wq_ms": wq_ms,
                "w_ms": w_ms,
                "p50_ms": p50,
                "p95_ms": p95,
                "p99_ms": p99,
                "p99_p50_ratio": p99 / p50,
                "slope_per_10pct_ms": slope_p99_per_10pct,
            }
        )
        prev_p99 = p99
        prev_rho = rho

    # Step-load soak schedule comparison (warmup 120s + measurement 180s = 5 min/step)
    soak_min = 5.0
    coarse_steps = [0.40, 0.55, 0.70, 0.85, 1.00]
    adaptive_steps = [0.40, 0.50, 0.60, 0.70, 0.75, 0.80, 0.85, 0.87, 0.89, 0.91]

    # Coordinated Omission deterministic stall arithmetic:
    # Target 1,000 req/s (1 ms interval), 60 s window (60,000 expected requests),
    # baseline 10 ms latency, single 3,000 ms STW GC / lock stall.
    target_qps = 1_000
    window_s = 60
    base_lat_ms = 10.0
    stall_ms = 3_000
    closed_vus = 10

    # Closed-loop: 57 s at 1,000 req/s = 57,000 normal requests + 10 stalled requests
    closed_normal = (window_s - stall_ms // 1000) * target_qps
    closed_stalled = closed_vus
    closed_total = closed_normal + closed_stalled
    closed_stalled_pct = (closed_stalled / closed_total) * 100.0
    # Because only 0.0175% are stalled, P95, P99, and P99.9 all fall inside normal 10 ms samples
    closed_p95 = base_lat_ms
    closed_p99 = base_lat_ms
    closed_p999 = base_lat_ms

    # Open-loop: 57,000 normal requests + 3,000 requests arriving 1 ms apart during 3,000 ms stall
    # Stalled request latencies are base_lat_ms + 1, base_lat_ms + 2, ..., base_lat_ms + 3000
    open_normal = closed_normal
    open_stalled = stall_ms * (target_qps // 1000)
    open_total = open_normal + open_stalled
    open_stalled_pct = (open_stalled / open_total) * 100.0

    def open_quantile(q):
        rank = math.ceil(q * open_total)
        if rank <= open_normal:
            return base_lat_ms
        return base_lat_ms + (rank - open_normal)

    open_p95 = open_quantile(0.95)
    open_p99 = open_quantile(0.99)
    open_p999 = open_quantile(0.999)

    return {
        "c": c,
        "mean_service_ms": mean_service_ms,
        "cluster_cap": cluster_cap,
        "curve": curve,
        "soak_min": soak_min,
        "coarse_total_min": len(coarse_steps) * soak_min,
        "adaptive_total_min": len(adaptive_steps) * soak_min,
        "co": {
            "target_qps": target_qps,
            "window_s": window_s,
            "base_lat_ms": base_lat_ms,
            "stall_ms": stall_ms,
            "closed_total": closed_total,
            "closed_stalled": closed_stalled,
            "closed_stalled_pct": closed_stalled_pct,
            "closed_p95_ms": closed_p95,
            "closed_p99_ms": closed_p99,
            "closed_p999_ms": closed_p999,
            "open_total": open_total,
            "open_stalled": open_stalled,
            "open_stalled_pct": open_stalled_pct,
            "open_p95_ms": open_p95,
            "open_p99_ms": open_p99,
            "open_p999_ms": open_p999,
            "p99_understatement_x": open_p99 / closed_p99,
            "p999_understatement_x": open_p999 / closed_p999,
        },
    }


def tag_propagation_risk(shadow_qps=500, duration_min=6.0):
    """Compute end-to-end W3C Baggage propagation reliability & dirty-write blast radius.

    12-hop checkout chain: 10 sync RPC hops + 2 async MQ/thread-pool hops.
    """
    duration_s = duration_min * 60.0
    total_shadow_reqs = shadow_qps * duration_s
    scenarios = []
    for label, p_sync, n_sync, p_async, n_async, guard_intercept in (
        ("单异步消费者漏透传（无存储兜底）", 0.999, 10, 0.0, 1, 0.0),
        ("全链路透传但线程池偶发丢上下文（无兜底）", 0.999, 10, 0.98, 2, 0.0),
        ("同步+异步强化透传（仍无存储兜底）", 0.9999, 10, 0.999, 2, 0.0),
        ("透传偶发丢失 + 存储层 Fail-Closed 号段隔离", 0.999, 10, 0.98, 2, 1.0),
    ):
        p_clean = (p_sync ** n_sync) * (p_async ** n_async)
        raw_leak_rate = 1.0 - p_clean
        effective_leak_rate = raw_leak_rate * (1.0 - guard_intercept)
        leaked_qps = shadow_qps * effective_leak_rate
        leaked_rows = leaked_qps * duration_s
        scenarios.append(
            {
                "label": label,
                "p_clean_pct": p_clean * 100.0,
                "raw_leak_pct": raw_leak_rate * 100.0,
                "leaked_qps": leaked_qps,
                "leaked_rows": leaked_rows,
            }
        )
    return {
        "shadow_qps": shadow_qps,
        "duration_min": duration_min,
        "total_shadow_reqs": total_shadow_reqs,
        "scenarios": scenarios,
    }


def main():
    print("=" * 72)
    print("PLT-14 Arithmetic Verification (calc/14.py)")
    print("=" * 72)

    m1 = drain_traffic_shift()
    print("\n[Model 1] 3-Region Progressive Traffic Drain (Global = 120,000 req/s)")
    print(f"{'Alpha%':>7} {'RegA%':>7} {'RegB%':>7} {'RegC%':>7} {'QPS_B':>9} {'Mult_B':>7} {'ShiftGlob%':>11}")
    for s in m1["steps"]:
        print(
            f"{s['alpha_pct']:7.1f} {s['share_a_pct']:7.2f} {s['share_b_pct']:7.2f} "
            f"{s['share_c_pct']:7.2f} {s['qps_b']:9.0f} {s['mult_b']:6.2f}x {s['shifted_global_pct']:10.2f}%"
        )

    print("\n[Model 1b] N-Region Equivalent Evacuation Shift")
    print(f"{'N':>3} {'Base%':>7} {'N+1 Mult':>9} {'Alpha_eq%':>10} {'ShiftGlob%':>11} {'TargetGlob%':>12}")
    for t in m1["topology_compare"]:
        print(
            f"{t['n_regions']:3d} {t['base_share_pct']:6.2f}% {t['evac_mult']:8.2f}x "
            f"{t['alpha_eq_pct']:9.2f}% {t['shifted_global_pct']:10.2f}% {t['target_global_pct']:11.2f}%"
        )

    print(f"\n[Model 1c] Error-Budget Burn (99.95% SLO -> {m1['budget_min']:.2f} min/month)")
    for b in m1["burn_scenarios"]:
        print(
            f"  {b['label']}: global_err={b['global_err_pct']:.2f}%, "
            f"equiv={b['outage_equiv_min']:.3f} min, budget_used={b['budget_pct']:.3f}%"
        )

    m2 = shadowing_overhead()
    print(f"\n[Model 2] Traffic Shadowing Overhead (40,000 req/s, req=6 KiB, resp=18 KiB, base={m2['base_vcpu']:.1f} vCPU)")
    print(f"{'Mir%':>6} {'+vCPU':>7} {'TotCPU':>7} {'CPU+%':>7} {'EgGbps':>7} {'InGbps':>7} {'TotGbps':>8} {'GB/h':>9} {'$/h(AZ)':>9} {'$/mo(AZ)':>10} {'$/h(204)':>9}")
    from decimal import Decimal, ROUND_HALF_UP

    def _d2(v):
        return str(Decimal(f"{v:.6f}").quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))

    for r in m2["rows"]:
        print(
            f"{r['mirror_pct']:5.0f}% {_d2(r['extra_vcpu']):>7} {_d2(r['total_vcpu']):>7} "
            f"{r['cpu_overhead_pct']:6.2f}% {r['egress_gbps']:7.2f} {r['ingress_gbps']:7.2f} "
            f"{r['total_gbps']:8.2f} {r['total_gb_per_h']:9.2f} {r['cross_az_usd_h']:9.2f} "
            f"{r['cross_az_usd_month']:10.2f} {r['cross_az_204_usd_h']:9.2f}"
        )
    print(
        f"  204 Response Cost Saving: {m2['rows'][-1]['saving_204_pct']:.2f}%\n"
        f"  Mirror Buffer (100%): normal(40ms)={m2['buf_normal_mib']:.2f} MiB, "
        f"slow(1.5s)={m2['buf_slow_mib']:.2f} MiB, 5%-2MiB-uploads(1.5s)={m2['buf_upload_gib']:.2f} GiB"
    )

    m3 = step_load_knee_and_co()
    print(f"\n[Model 3a] Exact M/M/c Knee Curve (c={m3['c']}, S={m3['mean_service_ms']:.1f} ms, Cap={m3['cluster_cap']:.0f} req/s)")
    print(f"{'rho':>6} {'QPS':>8} {'P_Q%':>7} {'Wq(ms)':>8} {'W(ms)':>8} {'P50(ms)':>8} {'P95(ms)':>8} {'P99(ms)':>8} {'P99/P50':>8} {'dP99/10%':>9}")
    for pt in m3["curve"]:
        print(
            f"{pt['rho']:6.2f} {pt['qps']:8.0f} {pt['p_q_pct']:6.2f}% {pt['wq_ms']:8.2f} "
            f"{pt['w_ms']:8.2f} {pt['p50_ms']:8.2f} {pt['p95_ms']:8.2f} {pt['p99_ms']:8.2f} "
            f"{pt['p99_p50_ratio']:7.2f}x {pt['slope_per_10pct_ms']:9.2f}"
        )
    print(f"  Step Schedule: coarse(5 steps)={m3['coarse_total_min']:.0f} min, adaptive(10 steps)={m3['adaptive_total_min']:.0f} min")

    co = m3["co"]
    print("\n[Model 3b] Coordinated Omission Distortion (1,000 req/s, 60 s, single 3,000 ms stall)")
    print(
        f"  Closed-loop (10 VUs): total={co['closed_total']}, stalled={co['closed_stalled']} ({co['closed_stalled_pct']:.4f}%), "
        f"P95={co['closed_p95_ms']:.1f} ms, P99={co['closed_p99_ms']:.1f} ms, P99.9={co['closed_p999_ms']:.1f} ms"
    )
    print(
        f"  Open-loop (arrival):  total={co['open_total']}, stalled={co['open_stalled']} ({co['open_stalled_pct']:.2f}%), "
        f"P95={co['open_p95_ms']:.1f} ms, P99={co['open_p99_ms']:.1f} ms, P99.9={co['open_p999_ms']:.1f} ms"
    )
    print(
        f"  Understatement: P99={co['p99_understatement_x']:.1f}x, P99.9={co['p999_understatement_x']:.1f}x"
    )

    m4 = tag_propagation_risk()
    print(f"\n[Model 4] W3C Baggage Tag Propagation Leak ({m4['shadow_qps']} req/s x {m4['duration_min']:.0f} min = {m4['total_shadow_reqs']:.0f} reqs)")
    for sc in m4["scenarios"]:
        print(
            f"  {sc['label']}: clean={sc['p_clean_pct']:.2f}%, raw_leak={sc['raw_leak_pct']:.2f}%, "
            f"leaked_qps={sc['leaked_qps']:.2f}, dirty_rows={sc['leaked_rows']:.0f}"
        )


if __name__ == "__main__":
    main()
