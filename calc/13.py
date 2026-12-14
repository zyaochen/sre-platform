#!/usr/bin/env python3
"""Reproducible arithmetic for PLT-13 (Capacity Modeling & Demand Forecasting).

Standard library only. Every number in book/13-capacity-modeling-demand-forecast.md
and figures/13-capacity-modeling-demand-forecast/*.json comes from this script.
"""

from __future__ import annotations

import math


def usl_capacity(n: int, sigma: float, kappa: float) -> float:
    """Neil Gunther's Universal Scalability Law (arXiv:0808.1431).

    C(N) = N / (1 + sigma * (N - 1) + kappa * N * (N - 1))
    where sigma is contention (serialization) and kappa is coherency penalty.
    """
    return n / (1.0 + sigma * (n - 1) + kappa * n * (n - 1))


def usl_peak_nodes(sigma: float, kappa: float) -> float:
    """Analytical peak node count N* = sqrt((1 - sigma) / kappa) for USL."""
    return math.sqrt((1.0 - sigma) / kappa)


def mg1_wait_ratio(rho: float, cs: float) -> float:
    """M/G/1 Pollaczek-Khinchine normalized waiting time W_q / E[S].

    W_q / E[S] = (rho / (1 - rho)) * ((1 + cs^2) / 2).
    """
    return (rho / (1.0 - rho)) * ((1.0 + cs * cs) / 2.0)


def model_usl_and_queueing() -> None:
    """Section 1.2 & 1.3: USL negative scaling and M/G/1 latency knee."""
    print("=== 1. USL Scalability Comparison (sigma=0.02, kappa=0.0005) ===")
    sigma = 0.02
    kappa = 0.0005
    n_star = usl_peak_nodes(sigma, kappa)
    c_star = usl_capacity(round(n_star), sigma, kappa)
    print(f"Peak N* = {n_star:.2f} nodes (at N={round(n_star)}, C(N)={c_star:.2f}x)")
    nodes_list = [1, 4, 8, 16, 32, 44, 64, 80, 100]
    print(f"{'N':>4} | {'Linear':>8} | {'Amdahl(k=0)':>11} | {'USL(k=5e-4)':>11} | {'USL Eff%':>8}")
    for n in nodes_list:
        c_lin = float(n)
        c_amd = usl_capacity(n, sigma, 0.0)
        c_usl = usl_capacity(n, sigma, kappa)
        eff = (c_usl / n) * 100.0
        print(f"{n:4d} | {c_lin:8.2f} | {c_amd:11.2f} | {c_usl:11.2f} | {eff:7.1f}%")

    print("\n=== 1B. M/G/1 Response Time Multiplier (E[T]/E[S] = 1 + W_q/E[S]) ===")
    rhos = [0.30, 0.50, 0.60, 0.70, 0.80, 0.85, 0.90, 0.95]
    print(f"{'rho':>5} | {'M/D/1(cs=0)':>11} | {'M/M/1(cs=1)':>11} | {'Heavy(cs=2)':>11}")
    for rho in rhos:
        r0 = 1.0 + mg1_wait_ratio(rho, 0.0)
        r1 = 1.0 + mg1_wait_ratio(rho, 1.0)
        r2 = 1.0 + mg1_wait_ratio(rho, 2.0)
        print(f"{rho:5.2f} | {r0:11.2f} | {r1:11.2f} | {r2:11.2f}")


def capacity_formula(
    d0: float,
    g_month: float,
    lead_months: float,
    season_mult: float,
    sigma_month: float,
    z: float,
    headroom: float,
    az_count: int,
    n_plus: int = 1,
    per_instance_qps: float = 250.0,
) -> dict[str, float]:
    """Full capacity provisioning formula with trend, seasonality, safety stock,
    headroom, and multi-AZ N+k static-stability redundancy.

    D_trend  = D_0 * (1 + g)^L
    D_peak   = D_trend * M_season
    SS       = z * sigma_m * sqrt(L)
    D_need   = (D_peak + SS) * (1 + headroom)
    C_target = D_need * (K / (K - n_plus))
    """
    d_trend = d0 * ((1.0 + g_month) ** lead_months)
    d_peak = d_trend * season_mult
    ss = z * sigma_month * math.sqrt(lead_months)
    d_buffered = (d_peak + ss) * (1.0 + headroom)
    az_factor = az_count / (az_count - n_plus)
    c_target = d_buffered * az_factor
    instances_total = math.ceil(c_target / per_instance_qps)
    # Round up to multiple of az_count for balanced multi-AZ placement
    instances_per_az = math.ceil(instances_total / az_count)
    instances_balanced = instances_per_az * az_count
    return {
        "d_trend": d_trend,
        "d_peak": d_peak,
        "ss": ss,
        "d_buffered": d_buffered,
        "az_factor": az_factor,
        "c_target": c_target,
        "instances_raw": instances_total,
        "instances_per_az": instances_per_az,
        "instances_balanced": instances_balanced,
    }


def model_demand_and_safety_stock() -> None:
    """Section 2.2: Full capacity formula across lead times L and z-scores."""
    d0 = 20000.0        # Current baseline peak demand (req/s)
    g = 0.06            # Monthly organic growth rate (6%/month)
    m_season = 1.80     # Seasonal / promotional peak multiplier
    sigma_m = 1200.0    # Monthly forecast error std dev (req/s)
    headroom = 0.15     # Autoscaling reaction & microburst headroom (15%)
    az_count = 3        # 3 AZ N+1 static stability (factor 1.50)
    per_inst = 250.0    # Safe throughput per instance (req/s at target utilization)

    print("\n=== 2. Full Capacity Formula (D0=20,000, g=6%/mo, M=1.80, sigma=1,200, h=15%, 3-AZ N+1) ===")
    lead_cases = [
        ("Cloud Elastic (0.25 mo / ~1 wk)", 0.25),
        ("Cloud Reserved (1.0 mo)", 1.0),
        ("Server Procurement (3.0 mo)", 3.0),
        ("Custom HW / Power (6.0 mo)", 6.0),
    ]
    z_map = [("95%", 1.645), ("99%", 2.326), ("99.9%", 3.090)]

    print("--- By Lead Time at z=2.326 (99% service level) ---")
    print(
        f"{'Lead Time':32s} | {'D_trend':>8} | {'D_peak':>8} | {'SS(99%)':>7} | "
        f"{'Need+15%':>8} | {'3-AZ C_tgt':>10} | {'Inst(3AZ)':>9}"
    )
    for label, L in lead_cases:
        res = capacity_formula(d0, g, L, m_season, sigma_m, 2.326, headroom, az_count, 1, per_inst)
        print(
            f"{label:32s} | {res['d_trend']:8.1f} | {res['d_peak']:8.1f} | {res['ss']:7.1f} | "
            f"{res['d_buffered']:8.1f} | {res['c_target']:10.1f} | {res['instances_balanced']:4d} ({res['instances_per_az']}/AZ)"
        )

    print("\n--- Sensitivity to Service Level z across Lead Times (Safety Stock & C_target) ---")
    for label, L in lead_cases:
        parts = []
        for z_lbl, z_val in z_map:
            res = capacity_formula(d0, g, L, m_season, sigma_m, z_val, headroom, az_count, 1, per_inst)
            parts.append(f"{z_lbl}: SS={res['ss']:.0f}, C={res['c_target']:.0f} ({res['instances_balanced']})")
        print(f"{label:32s} | " + " | ".join(parts))

    print("\n--- Lead-Time Variance Amplification (L=3.0 mo, sigma_LT=0.5 mo, z=2.326) ---")
    # When lead time itself has std dev sigma_LT (months), during delivery window
    # monthly demand increment std dev adds: SS_full = z * sqrt(L * sigma_m^2 + (d_monthly_peak_delta)^2 * sigma_LT^2)
    # Using average monthly demand growth rate at peak: delta_D = d0 * m_season * g = 2,160 req/s per month
    delta_d_per_month = d0 * m_season * g
    sigma_lt = 0.5
    ss_fixed_lt = 2.326 * sigma_m * math.sqrt(3.0)
    ss_var_lt = 2.326 * math.sqrt(3.0 * (sigma_m ** 2) + (delta_d_per_month ** 2) * (sigma_lt ** 2))
    print(
        f"Monthly peak growth rate = {delta_d_per_month:.1f} req/s/mo | "
        f"Fixed-L SS = {ss_fixed_lt:.1f} req/s | Variable-L(sigma_LT=0.5mo) SS = {ss_var_lt:.1f} req/s "
        f"(+{(ss_var_lt / ss_fixed_lt - 1) * 100:.1f}%)"
    )

    print("\n--- Section 2.3: Autoscaling Reaction Window Headroom ---")
    # Ramp rate during flash-sale opening: 1,500 req/s per minute
    # Scale-out latency components: metric scrape+eval (60s) + node launch (90s) + image pull (45s) + app/cache warmup (45s) = 240s (4.0 min)
    ramp_per_min = 1500.0
    t_scale_sec = 60 + 90 + 45 + 45
    t_scale_min = t_scale_sec / 60.0
    delta_q_window = ramp_per_min * t_scale_min
    base_q_open = 20000.0
    min_headroom_pct = (delta_q_window / base_q_open) * 100.0
    # With warm pool (node ready in 15s, image cached 0s, warmup 30s, metric 30s -> 75s = 1.25 min)
    t_warm_sec = 30 + 15 + 0 + 30
    delta_q_warm = ramp_per_min * (t_warm_sec / 60.0)
    warm_headroom_pct = (delta_q_warm / base_q_open) * 100.0
    print(
        f"Cold scale-out: {t_scale_sec}s ({t_scale_min:.2f} min) -> +{delta_q_window:.0f} req/s "
        f"(min headroom {min_headroom_pct:.1f}% over {base_q_open:.0f} req/s)"
    )
    print(
        f"Warm-pool scale-out: {t_warm_sec}s ({t_warm_sec/60:.2f} min) -> +{delta_q_warm:.0f} req/s "
        f"(min headroom {warm_headroom_pct:.1f}%)"
    )


def model_az_redundancy() -> None:
    """Section 3.2: Multi-AZ N+1 and N+2 redundancy overhead and total cost curve."""
    print("\n=== 3. Multi-AZ Redundancy Overhead & Total Monthly Cost (Illustrative) ===")
    # Per-AZ fixed platform overhead (NAT GW, ALB, monitoring/control-plane baseline): $1,800/mo per AZ
    fixed_per_az = 1800.0
    scales = [
        ("Small ($12,000/mo base compute)", 12000.0),
        ("Medium ($60,000/mo base compute)", 60000.0),
        ("Large ($240,000/mo base compute)", 240000.0),
    ]
    print(
        f"{'AZ (K)':>6} | {'N+1 Extra%':>10} | {'N+1 Normal Load%':>16} | "
        f"{'N+2 Extra%':>10} | {'N+2 Normal Load%':>16}"
    )
    for k in [2, 3, 4, 5, 6]:
        n1_extra = (1.0 / (k - 1)) * 100.0
        n1_load = ((k - 1) / k) * 100.0
        if k >= 3:
            n2_extra = (2.0 / (k - 2)) * 100.0
            n2_load = ((k - 2) / k) * 100.0
            n2_str = f"{n2_extra:9.2f}%"
            n2_ld = f"{n2_load:15.2f}%"
        else:
            n2_str = "       N/A"
            n2_ld = "             N/A"
        print(f"{k:6d} | {n1_extra:9.2f}% | {n1_load:15.2f}% | {n2_str} | {n2_ld}")

    print("\n--- Total Monthly Cost for N+1 Static Stability (Base Compute * K/(K-1) + K * $1,800) ---")
    print(f"{'Scale':34s} | {'2 AZ':>10} | {'3 AZ':>10} | {'4 AZ':>10} | {'5 AZ':>10} | {'6 AZ':>10} | {'3->4 Save':>10} | {'4->5 Save':>10}")
    for s_name, base in scales:
        costs = {}
        for k in [2, 3, 4, 5, 6]:
            costs[k] = base * (k / (k - 1)) + k * fixed_per_az
        save_34 = costs[3] - costs[4]
        save_45 = costs[4] - costs[5]
        print(
            f"{s_name:34s} | ${costs[2]:9,.0f} | ${costs[3]:9,.0f} | ${costs[4]:9,.0f} | "
            f"${costs[5]:9,.0f} | ${costs[6]:9,.0f} | ${save_34:9,.0f} | ${save_45:9,.0f}"
        )


def model_call_chain_bottleneck() -> None:
    """Section 4.1: 3-tier 1:3:5 fanout microservice chain under 3x promotional traffic
    plus hidden hard-limit barrels (RDS PostgreSQL max_connections, AWS NAT Gateway 55k ports).
    """
    print("\n=== 4. Three-Tier Call Chain (Fanout 1:3:5) Under 3x Promo Traffic ===")
    q_base = 10000.0     # Baseline ingress traffic (req/s)
    promo_mult = 3.0     # Promo target multiplier
    q_promo = q_base * promo_mult

    # Tiers: (name, cumulative fanout from ingress, per_replica_qps, current_replicas, pre_promo_scaled_replicas)
    tiers = [
        ("L1 Frontend/BFF", 1, 500.0, 30, 90),     # Planned & scaled to 3x + N+1 (90 replicas -> 45,000 req/s)
        ("L2 Core Order/Risk", 3, 600.0, 75, 150), # Scaled to 2x only (150 replicas -> 90,000 req/s, zero N+1)
        ("L3 Auth/Inventory/DB API", 15, 1500.0, 150, 200), # Under-scaled (200 replicas -> 300,000 req/s)
    ]

    print(
        f"{'Tier':26s} | {'Fanout':>6} | {'Base QPS':>9} | {'3x QPS':>9} | "
        f"{'Need(1x)':>8} | {'Need(N+1)':>9} | {'Actual':>6} | {'Max Ingress X':>13}"
    )
    for name, fanout, cap, cur, actual in tiers:
        base_q = q_base * fanout
        promo_q = q_promo * fanout
        need_raw = math.ceil(promo_q / cap)
        need_n1 = math.ceil(need_raw * 1.5)  # 3-AZ N+1
        max_layer_qps = actual * cap
        max_ingress_qps = max_layer_qps / fanout
        max_mult = max_ingress_qps / q_base
        print(
            f"{name:26s} | {fanout:5d}x | {base_q:9,.0f} | {promo_q:9,.0f} | "
            f"{need_raw:8d} | {need_n1:9d} | {actual:6d} | {max_mult:6.2f}x ({max_ingress_qps:,.0f})"
        )

    print("\n--- Hidden Hard-Quota Barrels ---")
    # Barrel A: AWS RDS PostgreSQL max_connections on 32 GiB instance (e.g. db.r7i.xlarge)
    # Official AWS formula: LEAST({DBInstanceClassMemory/9531392}, 5000)
    mem_32gib_bytes = 32 * (1024 ** 3)  # 34,359,738,368 bytes
    rds_max_conn_32g = min(int(mem_32gib_bytes / 9531392), 5000)
    # Reserved connections: 3 superuser_reserved_connections + 2 rds.rds_superuser_reserved_connections = 5
    rds_usable_32g = rds_max_conn_32g - 5
    # Suppose each L3 replica opens a connection pool of 20 connections to primary DB
    # To serve 3x traffic (300 replicas needed), L3 needs 300 * 20 = 6,000 connections!
    pool_per_pod = 20
    max_l3_pods_by_db = rds_usable_32g // pool_per_pod
    max_ingress_by_db = (max_l3_pods_by_db * 1500.0) / 15.0
    mult_by_db = max_ingress_by_db / q_base

    # Also check 128 GiB instance (hits 5,000 cap)
    mem_128gib_bytes = 128 * (1024 ** 3)
    rds_raw_128g = int(mem_128gib_bytes / 9531392)
    rds_max_conn_128g = min(rds_raw_128g, 5000)
    rds_usable_128g = rds_max_conn_128g - 5

    print(
        f"RDS PostgreSQL 32 GiB: raw={mem_32gib_bytes}/9531392={rds_max_conn_32g}, "
        f"usable(-5)={rds_usable_32g} | At {pool_per_pod} conn/pod -> max {max_l3_pods_by_db} L3 pods -> "
        f"breaks at {max_ingress_by_db:,.0f} req/s ({mult_by_db:.2f}x ingress)"
    )
    print(
        f"RDS PostgreSQL 128 GiB: raw={rds_raw_128g}, capped at {rds_max_conn_128g}, usable(-5)={rds_usable_128g} "
        f"(still < 6,000 needed by 300 pods x 20 conn)"
    )

    # Barrel B: AWS VPC NAT Gateway port allocation limit (55,000 concurrent connections per IPv4 per unique destination)
    # Suppose 1 of the 3 L2 calls per ingress request calls a single external payment/risk API endpoint
    # (1x ingress -> 1x external HTTPS call, or 1.2x with webhook/callbacks). Let's make it super clean:
    # Out of L2's 3x calls per ingress request, 100% of external risk/payment checks = 1.5 calls/ingress go through
    # a single public NAT Gateway (1 primary EIP = 55,000 ports) to one unique partner IP:443,
    # with average TCP connection + ephemeral port hold time W = 2.4 s (handshakes + RTT + close/cooldown).
    # By Little's Law: L = lambda * W => lambda_max = 55,000 / 2.4 = 22,916.7 ext req/s.
    # At 1.5 ext calls per ingress req -> ingress ceiling = 22,916.7 / 1.5 = 15,277.8 req/s (1.53x)!
    nat_ports_1eip = 55000.0
    hold_time_sec = 2.4
    ext_calls_per_ingress = 1.5
    nat_max_ext_qps = nat_ports_1eip / hold_time_sec
    nat_max_ingress_qps = nat_max_ext_qps / ext_calls_per_ingress
    nat_mult_1eip = nat_max_ingress_qps / q_base
    # With 2 EIPs (default AWS quota) -> 110,000 ports -> 3.06x
    nat_max_ingress_2eip = (2 * nat_ports_1eip / hold_time_sec) / ext_calls_per_ingress
    nat_mult_2eip = nat_max_ingress_2eip / q_base
    # With 8 EIPs (max per zonal NAT GW) -> 440,000 ports -> 12.22x
    nat_ports_8eip = 8 * nat_ports_1eip

    print(
        f"NAT GW (1 EIP = 55,000 ports, W={hold_time_sec}s, {ext_calls_per_ingress} ext calls/req): "
        f"max ext={nat_max_ext_qps:,.1f} req/s -> breaks at {nat_max_ingress_qps:,.0f} req/s ({nat_mult_1eip:.2f}x ingress)"
    )
    print(
        f"NAT GW (2 EIPs default max = 110,000 ports): max ingress={nat_max_ingress_2eip:,.0f} req/s ({nat_mult_2eip:.2f}x); "
        f"8 EIPs max = {nat_ports_8eip:,.0f} ports"
    )

    # Barrel C: Retry amplification on L3 when NAT/DB saturates
    # If L2 retries 2 times on timeout (total 3 attempts per L2 call), L3 effective fanout jumps from 15x to 45x!
    retry_attempts = 3
    retry_fanout = 15 * retry_attempts
    q_l3_retry_at_153 = nat_max_ingress_qps * retry_fanout
    print(
        f"Retry storm (2 retries = 3 attempts): L3 effective fanout 15x -> {retry_fanout}x; "
        f"even at {nat_max_ingress_qps:,.0f} req/s ingress, L3 demand spikes to {q_l3_retry_at_153:,.0f} req/s "
        f"({q_l3_retry_at_153 / (200 * 1500.0):.2f}x of 200-pod L3 capacity)"
    )


if __name__ == "__main__":
    model_usl_and_queueing()
    model_demand_and_safety_stock()
    model_az_redundancy()
    model_call_chain_bottleneck()
