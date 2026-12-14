#!/usr/bin/env python3
"""Reproducible quantitative models for PLT-15:
Cloud Quotas, API Throttling, and Elasticity Exhaustion.

Pure Python standard library. Run directly to print every figure and table value
referenced in book/15-cloud-quotas-capacity-exhaustion.md.
"""

import math


def subnet_ip_capacity():
    """Model /22 subnet IP exhaustion under Amazon VPC CNI allocation modes.

    Reference mechanisms:
    - AWS VPC Subnet Sizing reserves 5 IPs per subnet (first 4 + last 1):
      usable IPs in /22 = 2^(32-22) - 5 = 1024 - 5 = 1019.
    - Reference Nitro node (e.g. m6i.2xlarge): max 4 ENIs, 15 IPv4 per ENI.
      Each ENI consumes 1 primary IP (not assignable to Pods) + 14 secondary IPs.
    - Average workload density: 30 business Pods per node.
    """
    cidr_total = 1024
    aws_reserved = 5
    usable_ips = cidr_total - aws_reserved  # 1019
    pods_per_node = 30
    ips_per_eni = 15
    secondary_per_eni = ips_per_eni - 1  # 14

    # ENIs needed for 30 business Pods (2 ENIs = 28 < 30; 3 ENIs = 42 >= 30)
    enis_needed = math.ceil(pods_per_node / secondary_per_eni)  # 3

    scenarios = []

    # 1. Theoretical minimum (no warm pool, 1 node IP + 30 Pod IPs)
    ips_ideal = 1 + pods_per_node  # 31
    scenarios.append(("理想无预热理论上限", ips_ideal, usable_ips // ips_ideal))

    # 2. Default WARM_ENI_TARGET=1 (3 active ENIs full = 45 + 1 warm ENI = 15 -> 60 IPs/node)
    ips_warm_eni = (enis_needed + 1) * ips_per_eni  # 60
    scenarios.append(("默认 WARM_ENI_TARGET=1", ips_warm_eni, usable_ips // ips_warm_eni))

    # 3. Tuned WARM_IP_TARGET=5, MINIMUM_IP_TARGET=35 (3 ENI primary IPs + 35 secondary IPs = 38)
    ips_warm_ip = enis_needed + (pods_per_node + 5)  # 3 + 35 = 38
    scenarios.append(("精调 WARM_IP_TARGET=5", ips_warm_ip, usable_ips // ips_warm_ip))

    # 4. Prefix Delegation (/28 = 16 IPs, WARM_PREFIX_TARGET=1):
    #    1 primary IP + ceil(30/16)=2 active /28 (32 IPs) + 1 warm /28 (16 IPs) = 49 IPs/node
    prefixes_active = math.ceil(pods_per_node / 16)  # 2
    ips_prefix = 1 + (prefixes_active + 1) * 16  # 49
    scenarios.append(("前缀委派 /28 + WARM_PREFIX=1", ips_prefix, usable_ips // ips_prefix))

    # 5. High-churn workload with 30s cooldown (0.2 Pod/s churn -> 6 IPs locked in cooldown)
    churn_rate_per_s = 0.2
    cooldown_s = 30
    cooldown_locked = int(round(churn_rate_per_s * cooldown_s))  # 6
    ips_churn = ips_warm_ip + cooldown_locked  # 44
    scenarios.append(("精调+高周转30s冷却(0.2 Pod/s)", ips_churn, usable_ips // ips_churn))

    results = []
    for name, ips_node, max_nodes in scenarios:
        max_pods = max_nodes * pods_per_node
        alloc_ips = max_nodes * ips_node
        pod_ip_util = (max_pods / usable_ips) * 100.0
        alloc_ip_util = (alloc_ips / usable_ips) * 100.0
        # Safe steady-state nodes preserving 1.5x failover surge headroom (3-AZ N+1 -> +50%)
        steady_nodes_15x = math.floor(max_nodes / 1.5)
        steady_pod_util = (steady_nodes_15x * pods_per_node / usable_ips) * 100.0
        results.append({
            "name": name,
            "ips_per_node": ips_node,
            "max_nodes": max_nodes,
            "max_pods": max_pods,
            "alloc_ips": alloc_ips,
            "pod_ip_util": pod_ip_util,
            "alloc_ip_util": alloc_ip_util,
            "steady_nodes_15x": steady_nodes_15x,
            "steady_pod_util": steady_pod_util,
        })
    return usable_ips, results


def api_token_bucket_polling():
    """Model AWS EC2 per-account per-Region token bucket consumption under monitoring polling.

    Reference mechanisms (AWS EC2 API Request Throttling docs):
    - Non-mutating read action (e.g. DescribeHosts / DescribeInstances baseline):
      bucket capacity B = 100 tokens, steady refill rate R = 20 tokens/s (full refill in 5.0 s).
    - Resource rate limiting for RunInstances:
      resource bucket B_run = 1000 tokens, refill rate R_run = 2 tokens/s (120 instances/min).
    - Scenario (illustrative): 12 polling clients (6 Prometheus ec2_sd_configs + 3 FinOps/CMDB
      collectors + 3 audit scripts), each issuing 15 paginated DescribeInstances calls per cycle
      (180 calls/cycle); plus 4 autoscaling controllers consuming 0.40 req/s steady-state.
    """
    bucket_cap = 100.0
    refill_rate = 20.0  # tokens/s
    clients = 12
    calls_per_client = 15
    burst_per_round = clients * calls_per_client  # 180
    controller_steady = 0.40  # req/s

    configs = [
        ("基线：15s 同步轮询（无缓存）", 15.0, 0.00, True),
        ("优化一：60s 轮询 + 随机抖动", 60.0, 0.00, False),
        ("优化二：60s 轮询 + 70% 本地缓存", 60.0, 0.70, False),
        ("优化三：60s 轮询 + 85% 本地缓存", 60.0, 0.85, False),
    ]

    rows = []
    baseline_headroom = None
    for name, interval_s, cache_hit, synchronized in configs:
        poll_rps = (burst_per_round / interval_s) * (1.0 - cache_hit)
        total_rps = poll_rps + controller_steady
        headroom_rps = refill_rate - total_rps
        poll_pct = (poll_rps / refill_rate) * 100.0
        headroom_pct = (headroom_rps / refill_rate) * 100.0
        if baseline_headroom is None:
            baseline_headroom = headroom_rps
        headroom_gain_rps = headroom_rps - baseline_headroom
        headroom_ratio = headroom_rps / baseline_headroom
        sync_dropped = max(0, int(burst_per_round - bucket_cap)) if synchronized else 0
        rows.append({
            "name": name,
            "interval_s": interval_s,
            "cache_hit_pct": cache_hit * 100.0,
            "poll_rps": poll_rps,
            "total_rps": total_rps,
            "poll_pct": poll_pct,
            "headroom_rps": headroom_rps,
            "headroom_pct": headroom_pct,
            "headroom_gain_rps": headroom_gain_rps,
            "headroom_ratio": headroom_ratio,
            "sync_dropped": sync_dropped,
        })

    # RunInstances resource bucket surge time calculation
    run_bucket = 1000
    run_refill = 2.0  # instances/s
    surge_targets = [500, 1000, 1200, 1600, 2200]
    run_rows = []
    for n in surge_targets:
        excess = max(0, n - run_bucket)
        min_api_wait_s = excess / run_refill
        run_rows.append((n, excess, min_api_wait_s, min_api_wait_s / 60.0))

    return bucket_cap, refill_rate, rows, run_rows


def instance_family_fallback_model():
    """Model scale-out success probability for 1 vs 4 equivalent instance families with correlation.

    Equicorrelated common-shock Bernoulli model:
    - Each family has marginal availability probability p (exhaustion probability q = 1 - p).
    - With probability rho, a common-shock regime governs all k families identically
      (all fail with probability q, all succeed with probability p).
    - With probability (1 - rho), the k families are mutually independent.
    - Exact verification:
      Marginal P(fail_i) = rho*q + (1-rho)*q = q;
      Pairwise Pearson correlation Corr(X_i, X_j) = rho exactly.
    - Failure probability across k fallback families:
      P_fail(k, p, rho) = rho*(1 - p) + (1 - rho)*(1 - p)^k
    - Success probability:
      P_succ(k, p, rho) = 1 - P_fail(k, p, rho)
    """
    p_values = [0.50, 0.70, 0.80, 0.90, 0.95]
    rhos = [0.00, 0.10, 0.25, 0.50, 0.80]
    k_fallback = 4

    def p_succ(k, p, rho):
        q = 1.0 - p
        p_fail = rho * q + (1.0 - rho) * (q ** k)
        return 1.0 - p_fail

    # Table 1: p vs k=1 and k=4 across rho values
    table_p = []
    for p in p_values:
        entry = {"p": p, "k1": p_succ(1, p, 0.0)}
        for rho in rhos:
            entry[f"rho_{rho:.2f}"] = p_succ(k_fallback, p, rho)
        table_p.append(entry)

    # Table 2: at p=0.70, k=1..6 across rho in [0.00, 0.10, 0.25, 0.50]
    table_k = []
    for k in range(1, 7):
        row = {"k": k}
        for rho in [0.00, 0.10, 0.25, 0.50]:
            row[f"rho_{rho:.2f}"] = p_succ(k, 0.70, rho)
        table_k.append(row)

    return table_p, table_k


def odcr_reservation_economics():
    """Compare annual reservation cost vs expected capacity-exhaustion outage loss (illustrative).

    Illustrative baseline (anchored to AWS us-east-1 Linux On-Demand m6i.4xlarge magnitude,
    verified Dec 2026):
    - Unit On-Demand price: 0.768 USD/h; 1-year No-Upfront Savings Plan discount: 28% (0.55296 USD/h).
    - N+1 regional failover gap: 30 instances (3 AZs x 30 steady nodes -> losing 1 AZ requires +30).
    - Annual hours: 8,760 h.
    - Expected stress events/yr: 2; single exhaustion outage duration: 2 h;
      business outage cost: 25,000 USD/h -> 50,000 USD/event.
    """
    unit_od = 0.768
    sp_discount = 0.28
    unit_sp = unit_od * (1.0 - sp_discount)  # 0.55296
    gap_nodes = 30
    hours_yr = 8760
    events_yr = 2
    loss_per_event = 50000.0  # 2h * 25,000 USD/h

    # Strategy 1: Pure On-Demand, single instance family (p=0.70 -> fail=0.30)
    s1_res = 0.0
    s1_loss = events_yr * 0.30 * loss_per_event  # 30,000
    s1_total = s1_res + s1_loss

    # Strategy 2a: Full idle ODCR (30 nodes 24x7, On-Demand rate)
    s2a_res = gap_nodes * unit_od * hours_yr  # 201,830.40
    s2a_loss = 0.0
    s2a_total = s2a_res

    # Strategy 2b: Full idle ODCR + 1yr SP (28% discount)
    s2b_res = gap_nodes * unit_sp * hours_yr  # 145,317.89
    s2b_loss = 0.0
    s2b_total = s2b_res

    # Strategy 3: Scheduled Event-Window ODCR (6 peak events/yr x 96h each = 576 h/yr)
    event_hours = 6 * 96  # 576 h
    s3_res = gap_nodes * unit_od * event_hours  # 13,271.04
    # Covers planned peak events; unplanned sudden AZ failure risk remains ~0.5 event/yr * 0.0373 (with 4-family fallback)
    p_fail_4_rho10 = 0.10 * 0.30 + 0.90 * (0.30 ** 4)  # 0.03729
    s3_loss = 0.5 * p_fail_4_rho10 * loss_per_event  # 932.25
    s3_total = s3_res + s3_loss

    # Strategy 4: Tiered Hybrid (15 P0 ODCR+SP with 80% batch bin-packing reuse + 15 P1 4-family fallback rho=0.10)
    p0_nodes = 15
    batch_reuse = 0.80
    s4_res = p0_nodes * unit_sp * hours_yr * (1.0 - batch_reuse)  # 14,531.79
    # P0 guaranteed; only P1 half incurs 50% of outage impact when 4-family fallback fails
    s4_loss = events_yr * p_fail_4_rho10 * (loss_per_event * 0.5)  # 1,864.50
    s4_total = s4_res + s4_loss

    strategies = [
        ("纯按需单族（无预留）", s1_res, s1_loss, s1_total),
        ("全量空置 ODCR（按需价）", s2a_res, s2a_loss, s2a_total),
        ("全量空置 ODCR + 1年SP", s2b_res, s2b_loss, s2b_total),
        ("大促窗口按期 ODCR（576h/年）", s3_res, s3_loss, s3_total),
        ("分层 ODCR+批处理填槽+4族回退", s4_res, s4_loss, s4_total),
    ]
    return p_fail_4_rho10, strategies


if __name__ == "__main__":
    print("=== 1. /22 Subnet IP Capacity under VPC CNI ===")
    usable, sub_rows = subnet_ip_capacity()
    print(f"Usable IPs in /22: {usable} (1024 - 5 AWS reserved)")
    for r in sub_rows:
        print(
            f"  {r['name']:28s} | {r['ips_per_node']:2d} IP/node | "
            f"max_nodes={r['max_nodes']:2d} | max_pods={r['max_pods']:3d} | "
            f"alloc_ips={r['alloc_ips']:4d} ({r['alloc_ip_util']:5.1f}%) | "
            f"pod_util={r['pod_ip_util']:5.1f}% | "
            f"1.5x_steady_nodes={r['steady_nodes_15x']:2d} (pod_util={r['steady_pod_util']:4.1f}%)"
        )

    print("\n=== 2. EC2 API Token Bucket & Polling Interval ===")
    bcap, rrate, poll_rows, run_rows = api_token_bucket_polling()
    print(f"Read bucket: B={bcap:.0f} tokens, R={rrate:.1f} req/s (empty->full={bcap/rrate:.1f}s)")
    for r in poll_rows:
        print(
            f"  {r['name']:30s} | poll={r['poll_rps']:5.2f} req/s ({r['poll_pct']:5.2f}%) | "
            f"total={r['total_rps']:5.2f} | headroom={r['headroom_rps']:5.2f} ({r['headroom_pct']:5.2f}%) | "
            f"gain=+{r['headroom_gain_rps']:5.2f} ({r['headroom_ratio']:.2f}x) | sync_drop={r['sync_dropped']}"
        )
    print("RunInstances resource bucket (B=1000, R=2/s):")
    for n, ex, ws, wm in run_rows:
        print(f"  target={n:4d} instances | excess={ex:4d} | min_wait={ws:6.1f}s ({wm:4.2f} min)")

    print("\n=== 3. Instance Family Fallback Model (k=1 vs k=4) ===")
    tp, tk = instance_family_fallback_model()
    print("By marginal p (k=1 vs k=4 across rho):")
    for row in tp:
        print(
            f"  p={row['p']:.2f} | k=1: {row['k1']*100:5.2f}% | "
            f"rho=0.00: {row['rho_0.00']*100:6.2f}% | rho=0.10: {row['rho_0.10']*100:6.2f}% | "
            f"rho=0.25: {row['rho_0.25']*100:6.2f}% | rho=0.50: {row['rho_0.50']*100:6.2f}% | "
            f"rho=0.80: {row['rho_0.80']*100:6.2f}%"
        )
    print("By k=1..6 at p=0.70:")
    for row in tk:
        print(
            f"  k={row['k']} | rho=0.00: {row['rho_0.00']*100:6.2f}% | "
            f"rho=0.10: {row['rho_0.10']*100:6.2f}% | rho=0.25: {row['rho_0.25']*100:6.2f}% | "
            f"rho=0.50: {row['rho_0.50']*100:6.2f}%"
        )

    print("\n=== 4. ODCR & Hybrid Capacity Economics (Illustrative) ===")
    pf, strats = odcr_reservation_economics()
    print(f"4-family rho=0.10 failure probability at p=0.70: {pf*100:.2f}%")
    for name, res, loss, tot in strats:
        print(f"  {name:30s} | res={res:10.2f} | exp_loss={loss:9.2f} | total={tot:10.2f} USD/yr")
    saving_vs_idle_sp = (1.0 - strats[4][3] / strats[2][3]) * 100.0
    saving_vs_idle_od = (1.0 - strats[4][3] / strats[1][3]) * 100.0
    print(f"Tiered Hybrid vs Idle ODCR+SP saving: {saving_vs_idle_sp:.1f}% | vs Idle ODCR(OD): {saving_vs_idle_od:.1f}%")
