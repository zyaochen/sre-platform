#!/usr/bin/env python3
"""Reproducible quantitative models for PLT-16:
Cloud Platform FinOps and Reliability-Cost Trade-offs.

Pure Python standard library. Run directly to print every figure and table value
referenced in book/16-cloud-finops-unit-economics.md.
"""

import math


def cross_az_network_economics():
    """Model monthly/annual cross-AZ network transfer costs for 100 Gbps sustained traffic.

    Pricing basis (AWS US-East-1 public pricing, verified 2026-12):
    - Inter-AZ transfer: $0.01/GB each direction (InterZone-Out + InterZone-In) = $0.02/GB effective.
    - Same-AZ private IP transfer: $0.00/GB.
    - NAT Gateway data processing: $0.045/GB + $0.045/hour per NAT Gateway.
    - S3 Gateway Endpoint: $0.00/GB.
    - Decimal network conversion: 100 Gbps = 12.5 GB/s; 30 days = 2,592,000 s -> 32,400,000 GB/month.
    """
    gbps = 100.0
    gb_per_sec = gbps / 8.0  # 12.5 GB/s (decimal GB = 10^9 bytes)
    seconds_month = 30 * 86400  # 2,592,000 s
    total_gb_month = gb_per_sec * seconds_month  # 32,400,000 GB/month (32.4 PB/month)
    rate_per_gb = 0.02  # $0.01 out + $0.01 in

    scenarios = [
        ("3-AZ 双跳跨区 LB（4/3 跨区因子）", 4.0 / 3.0),
        ("3-AZ 默认随机路由（2/3 跨区）", 2.0 / 3.0),
        ("TAR 启发式半退化（35% 跨区）", 0.35),
        ("PreferSameZone 同区优先（90% 本区）", 0.10),
        ("严格同区隔离（98% 本区）", 0.02),
    ]
    base_cost = total_gb_month * (2.0 / 3.0) * rate_per_gb  # $432,000/month
    rows = []
    for name, ratio in scenarios:
        cross_gb = total_gb_month * ratio
        monthly = cross_gb * rate_per_gb
        annual = monthly * 12.0
        delta_pct = (monthly - base_cost) / base_cost * 100.0
        rows.append((name, ratio * 100.0, cross_gb / 1e6, monthly, annual, delta_pct))

    # Single-AZ skew / overload risk under PreferSameZone
    # Steady cluster utilization u0 = 65%, equal pods (33.33% per AZ).
    # If Zone A receives share s_A of traffic (0.333 to 0.50), local utilization = u0 * (s_A / (1/3)).
    # Also compute Envoy locality weighted LB effective weight with default overprovisioning_factor = 1.4.
    u0 = 0.65
    skew_rows = []
    for share in [1.0 / 3.0, 0.38, 0.42, 0.45, 0.48, 0.50]:
        u_local = u0 * (share / (1.0 / 3.0))
        # M/M/1 normalized latency multiplier 1/(1-u) vs baseline 1/(1-0.65)
        if u_local < 1.0:
            lat_mult = (1.0 - u0) / (1.0 - u_local)
        else:
            lat_mult = float("inf")
        skew_rows.append((share * 100.0, u_local * 100.0, lat_mult))

    # Envoy overprovisioning_factor = 1.4 spill threshold
    op_factor = 1.4
    spill_threshold_pct = 100.0 / op_factor  # 71.4286%

    # Kafka 3-AZ RF=3 cross-AZ transfer per 1 GB produced, as function of consumer fan-out F
    # Default: Producer (2/3) + Inter-broker Replication (2.0) + Consumer (2/3 * F)
    # With KIP-392 Follower Fetching: Consumer cross-AZ -> 0
    kafka_rows = []
    for fanout in [1, 2, 3, 5, 8]:
        default_xaz = (2.0 / 3.0) + 2.0 + (2.0 / 3.0) * fanout
        kip392_xaz = (2.0 / 3.0) + 2.0
        saved_pct = (default_xaz - kip392_xaz) / default_xaz * 100.0
        kafka_rows.append((fanout, default_xaz, kip392_xaz, saved_pct))

    # NAT Gateway vs S3 Gateway Endpoint for 100 TB/month (100,000 GB/month) across 3 AZs
    s3_gb = 100_000.0
    nat_hourly = 3 * 0.045 * 720.0  # $97.20/month
    nat_data = s3_gb * 0.045  # $4,500.00/month
    nat_total = nat_hourly + nat_data  # $4,597.20/month
    gw_ep_total = 0.0

    return {
        "total_gb_month": total_gb_month,
        "rows": rows,
        "base_cost": base_cost,
        "skew_rows": skew_rows,
        "spill_threshold_pct": spill_threshold_pct,
        "kafka_rows": kafka_rows,
        "nat_hourly": nat_hourly,
        "nat_data": nat_data,
        "nat_total": nat_total,
        "gw_ep_total": gw_ep_total,
    }


def commitment_newsvendor_optimization():
    """Verify exact Newsvendor optimal commitment coverage P(D > C*) = 1 - d on an 8760-hour LDC.

    Formula:
    - Hourly demand D (in vCPU) over 8,760 hours of a year.
    - On-Demand unit price p_OD = $0.05/vCPU-hour (illustrative baseline).
    - Commitment discount d -> committed price p_C = p_OD * (1 - d) paid for all C every hour.
    - Expected hourly cost: E[Cost(C)] = p_OD * ((1 - d)*C + E[max(D - C, 0)]).
    - First-order optimality condition: dE/dC = p_OD * ((1 - d) - P(D > C*)) = 0
      => P(D > C*) = 1 - d  <=>  F(C*) = d.
    """
    p_od = 0.05  # USD per vCPU-hour (illustrative)
    hours = 8760
    demands = []
    for h in range(hours):
        day = h // 24
        hod = h % 24
        dow = day % 7
        # Deterministic smooth diurnal + weekly + seasonal + promotion load curve
        diurnal = 0.32 * math.sin(2.0 * math.pi * (hod - 8) / 24.0)
        weekend = -0.14 if dow >= 5 else 0.05
        seasonal = 0.18 * math.sin(2.0 * math.pi * (day - 200) / 365.0)
        # 12 promotional peak days (days 310..321)
        promo = 0.35 if 310 <= day <= 321 and 10 <= hod <= 22 else 0.0
        # Small deterministic ripple to avoid ties
        ripple = 0.03 * math.cos(2.0 * math.pi * h / 17.0)
        val = 1400.0 * (1.0 + diurnal + weekend + seasonal + promo + ripple)
        demands.append(max(550.0, val))

    demands_sorted = sorted(demands)
    d_min = demands_sorted[0]
    d_max = demands_sorted[-1]
    d_mean = sum(demands) / hours
    total_vcpu_hours = sum(demands)
    all_od_cost = total_vcpu_hours * p_od

    def eval_commitment(c, disc):
        committed_cost = hours * c * p_od * (1.0 - disc)
        od_vcpu_h = sum(max(0.0, x - c) for x in demands)
        used_c_vcpu_h = sum(min(c, x) for x in demands)
        total_cost = committed_cost + od_vcpu_h * p_od
        coverage = used_c_vcpu_h / total_vcpu_hours * 100.0
        utilization = (used_c_vcpu_h / (hours * c) * 100.0) if c > 0 else 0.0
        esr = (all_od_cost - total_cost) / all_od_cost * 100.0
        return total_cost, coverage, utilization, esr

    # Check optimal C* across discount levels d
    discounts = [
        ("1年 Compute SP (d=28%)", 0.28),
        ("1年 EC2 Instance SP (d=40%)", 0.40),
        ("3年 Compute SP (d=52%)", 0.52),
        ("3年 EC2 Instance SP (d=62%)", 0.62),
    ]
    opt_rows = []
    for label, disc in discounts:
        # Exact quantile from F(C*) = d
        idx = min(hours - 1, max(0, int(round(disc * hours)) - 1))
        c_theory = demands_sorted[idx]
        # Numerical grid verification (step 5 vCPU)
        best_c, best_cost = 0.0, float("inf")
        for c_int in range(0, int(math.ceil(d_max)) + 10, 5):
            cost, _, _, _ = eval_commitment(float(c_int), disc)
            if cost < best_cost:
                best_cost = cost
                best_c = float(c_int)
        cost_t, cov_t, util_t, esr_t = eval_commitment(c_theory, disc)
        # Compare against naive "100% utilization" policy C = d_min
        cost_floor, cov_floor, util_floor, esr_floor = eval_commitment(d_min, disc)
        extra_saved = cost_floor - cost_t
        opt_rows.append(
            (label, disc * 100.0, (1.0 - disc) * 100.0, c_theory, best_c,
             cost_t, cov_t, util_t, esr_t, esr_floor, extra_saved)
        )

    # Sweep curve for d = 0.40 (1-year EC2 Instance SP) for Figure
    sweep_d = 0.40
    sweep_rows = []
    for c_val in [0, 600, 800, 1000, 1150, 1283, 1400, 1600, 1800, 2000, 2400]:
        cost, cov, util, esr = eval_commitment(float(c_val), sweep_d)
        sweep_rows.append((c_val, cost, cov, util, esr))

    # 3-Tier Portfolio: C* (d=0.40) + 35% of burst above C* on Spot (65% discount, 3% rework/checkpoint overhead)
    c_star_40 = opt_rows[1][3]
    burst_vcpu_h = sum(max(0.0, x - c_star_40) for x in demands)
    spot_share = 0.35
    spot_disc = 0.65
    spot_overhead = 0.03  # 2-min interruption checkpointing + drain overhead
    spot_effective_rate = p_od * (1.0 - spot_disc) * (1.0 + spot_overhead)
    cost_commit_part = hours * c_star_40 * p_od * (1.0 - sweep_d)
    cost_spot_part = burst_vcpu_h * spot_share * spot_effective_rate
    cost_od_part = burst_vcpu_h * (1.0 - spot_share) * p_od
    portfolio_total = cost_commit_part + cost_spot_part + cost_od_part
    portfolio_esr = (all_od_cost - portfolio_total) / all_od_cost * 100.0

    return {
        "d_min": d_min,
        "d_mean": d_mean,
        "d_max": d_max,
        "all_od_cost": all_od_cost,
        "opt_rows": opt_rows,
        "sweep_rows": sweep_rows,
        "c_star_40": c_star_40,
        "portfolio_total": portfolio_total,
        "portfolio_esr": portfolio_esr,
        "cost_commit_part": cost_commit_part,
        "cost_spot_part": cost_spot_part,
        "cost_od_part": cost_od_part,
    }


def storage_tiering_orphan_gc():
    """Model EBS gp2->gp3, orphan resource GC, and S3 Intelligent-Tiering small-object break-even.

    Pricing basis (AWS US-East-1 public pricing, verified 2026-12):
    - EBS gp2: $0.10/GB-month; gp3: $0.08/GB-month (3,000 IOPS + 125 MB/s free).
    - EBS Snapshot Standard: $0.05/GB-month.
    - S3 Standard: $0.023/GB-month; IA: $0.0125/GB-month; Archive Instant: $0.004/GB-month.
    - S3 Intelligent-Tiering monitoring fee: $0.0025 per 1,000 objects/month (objects >= 128 KB).
    """
    # 1. EBS gp2 -> gp3 migration (500 TB = 500,000 GB)
    ebs_gb = 500_000.0
    gp2_mo = ebs_gb * 0.10  # $50,000/mo
    gp3_mo = ebs_gb * 0.08  # $40,000/mo
    gp3_save_mo = gp2_mo - gp3_mo  # $10,000/mo

    # 2. Orphan resource audit (illustrative mid-size platform)
    orphans = [
        ("未挂载 EBS gp3 孤儿卷 (180 TB)", 180_000 * 0.08),
        ("超 90 天过期 EBS 快照 (420 TB)", 420_000 * 0.05),
        ("零后端僵尸 ALB/NLB (65 个, 示意 $20/月)", 65 * 20.0),
        ("未绑定空闲 Elastic IP (80 个, $0.005/h)", 80 * 0.005 * 720.0),
    ]
    orphan_total_mo = sum(c for _, c in orphans)
    orphan_total_yr = orphan_total_mo * 12.0

    # 3. S3 1 PB (1,000,000 GB) data lake: 20% hot (FA), 30% warm (IA), 50% cold (AIA)
    lake_gb = 1_000_000.0
    s3_std_mo = lake_gb * 0.023  # $23,000/mo
    s3_tiered_storage_mo = lake_gb * (0.20 * 0.023 + 0.30 * 0.0125 + 0.50 * 0.004)  # $10,350/mo
    storage_saving_per_gb = 0.023 - (0.20 * 0.023 + 0.30 * 0.0125 + 0.50 * 0.004)  # $0.01265/GB
    # Break-even object size (where monitoring fee $0.0025/1000 objs == storage saving):
    # (1e6 / s_KB) * (0.0025 / 1000) = 0.01265  (since 1 GB = 1e6 KB decimal)
    # => s_KB = 0.0025 * 1000 / 0.01265 = 197.63 KB!
    breakeven_kb = (1_000_000.0 * (0.0025 / 1000.0)) / storage_saving_per_gb

    s3_cases = []
    for label, avg_kb in [
        ("全量 S3 Standard（对照组）", None),
        ("IT 分层 · 均值 2,000 KB (2 MB)", 2000.0),
        ("IT 分层 · 均值 500 KB", 500.0),
        ("IT 分层 · 盈亏平衡点 198 KB", breakeven_kb),
        ("IT 分层 · 均值 150 KB（小对象陷阱）", 150.0),
        ("IT 分层 · 均值 64 KB（<128 KB 不监控不分层）", 64.0),
    ]:
        if avg_kb is None:
            s3_cases.append((label, 0.0, s3_std_mo, 0.0, s3_std_mo, 0.0))
        elif avg_kb < 128.0:
            # Per AWS docs: objects < 128 KB are not monitored, no monitoring fee, stay in Frequent Access
            objs_m = (lake_gb * 1_000_000.0 / avg_kb) / 1e6
            s3_cases.append((label, objs_m, s3_std_mo, 0.0, s3_std_mo, 0.0))
        else:
            objs = lake_gb * 1_000_000.0 / avg_kb
            mon_mo = (objs / 1000.0) * 0.0025
            tot_mo = s3_tiered_storage_mo + mon_mo
            delta = (tot_mo - s3_std_mo) / s3_std_mo * 100.0
            s3_cases.append((label, objs / 1e6, s3_tiered_storage_mo, mon_mo, tot_mo, delta))

    return {
        "gp2_mo": gp2_mo,
        "gp3_mo": gp3_mo,
        "gp3_save_mo": gp3_save_mo,
        "orphans": orphans,
        "orphan_total_mo": orphan_total_mo,
        "orphan_total_yr": orphan_total_yr,
        "s3_std_mo": s3_std_mo,
        "s3_tiered_storage_mo": s3_tiered_storage_mo,
        "breakeven_kb": breakeven_kb,
        "s3_cases": s3_cases,
    }


def redundancy_availability_marginal_cost():
    """Model availability gain vs marginal annual cost across multi-AZ & multi-region topologies.

    Model (illustrative baseline):
    - Peak load requires N = 200 compute nodes (blended $250/node-month -> $3,000/node-year).
    - Single AZ annual unavailability u_az = 1e-3 (A_az = 99.90%, 525.6 min/year).
    - Single-region common-cause failure fraction beta_reg = 0.05 -> u_reg_cc = 5e-5 (26.28 min/year).
    - Independent per-AZ failure u_ind = u_az - u_reg_cc = 9.5e-4.
    - Cross-region global common-cause floor u_glob_cc = 5e-6 (2.628 min/year).
    """
    node_yr = 250.0 * 12.0  # $3,000/node-year
    u_az = 1e-3
    u_reg_cc = 5e-5  # 26.28 min/year
    u_ind = u_az - u_reg_cc  # 9.5e-4
    u_glob_cc = 5e-6  # 2.628 min/year
    mins_yr = 525_600.0

    # Topologies: (name, nodes, net_yr, unavail)
    # 1-AZ: 200 nodes, $0 cross-AZ, u = u_az
    u_1az = u_az
    c_1az = 200 * node_yr + 0.0  # $600k? Wait: use 400 base nodes ($1.20M/yr) for realistic platform scale!
    # Let's use base peak N = 400 nodes ($1,200,000/yr compute at $250/node-mo)
    base_nodes = 400
    # 1-AZ: 400 nodes, $0 cross-AZ
    c_1az = 400 * node_yr  # $1,200,000
    # 2-AZ Active-Active (N, no headroom: 200/AZ -> any 1 AZ failure overloads remaining AZ):
    # u = u_reg_cc + (1 - (1 - u_ind)^2)
    u_2az_n = u_reg_cc + (1.0 - (1.0 - u_ind) ** 2)
    c_2az_n = 400 * node_yr + 120_000.0  # $1,320,000 (cross-AZ replication/sync)
    # 2-AZ N+1 (100% headroom: 400/AZ = 800 nodes; fails if region CC OR both AZs fail independently)
    u_2az_n1 = u_reg_cc + (u_ind ** 2)
    c_2az_n1 = 800 * node_yr + 180_000.0  # $2,580,000
    # 3-AZ N+1 (50% headroom: 200/AZ = 600 nodes; fails if region CC OR >=2 of 3 AZs fail)
    u_3az_n1 = u_reg_cc + (3 * (u_ind ** 2) * (1.0 - u_ind) + (u_ind ** 3))
    c_3az_n1 = 600 * node_yr + 240_000.0  # $2,040,000
    # 4-AZ N+2 (100% headroom: 200/AZ = 800 nodes; fails if region CC OR >=3 of 4 AZs fail)
    u_4az_n2 = u_reg_cc + (4 * (u_ind ** 3) * (1.0 - u_ind) + (u_ind ** 4))
    c_4az_n2 = 800 * node_yr + 300_000.0  # $2,700,000
    # 2-Region Active-Active (2 x 3-AZ N+1 = 1,200 nodes + cross-region replication/egress $960k/yr)
    u_2reg = u_glob_cc + (u_3az_n1 ** 2)
    c_2reg = 1200 * node_yr + 960_000.0  # $4,560,000

    topos = [
        ("1-AZ 单区部署（无容灾）", 400, 0.0, c_1az, u_1az),
        ("2-AZ 满载无余量（伪多活）", 400, 120_000.0, c_2az_n, u_2az_n),
        ("3-AZ N+1（50% 冗余，推荐）", 600, 240_000.0, c_3az_n1, u_3az_n1),
        ("2-AZ N+1（100% 冗余）", 800, 180_000.0, c_2az_n1, u_2az_n1),
        ("4-AZ N+2（抗双 AZ 并发故障）", 800, 300_000.0, c_4az_n2, u_4az_n2),
        ("双区域 3-AZ N+1 双活", 1200, 960_000.0, c_2reg, u_2reg),
    ]

    results = []
    base_down = u_1az * mins_yr
    for name, nodes, net_c, tot_c, u in topos:
        avail_pct = (1.0 - u) * 100.0
        down_min = u * mins_yr
        saved_min = base_down - down_min
        delta_c = tot_c - c_1az
        cost_per_min = (delta_c / saved_min) if saved_min > 0 else float("nan")
        results.append((name, nodes, net_c, tot_c, avail_pct, down_min, saved_min, delta_c, cost_per_min))

    # Incremental marginal cost: 3-AZ N+1 -> 4-AZ N+2, and 3-AZ N+1 -> 2-Region
    inc_4az_min = (u_3az_n1 - u_4az_n2) * mins_yr
    inc_4az_cost = c_4az_n2 - c_3az_n1
    inc_4az_per_min = inc_4az_cost / inc_4az_min

    inc_2reg_min = (u_3az_n1 - u_2reg) * mins_yr
    inc_2reg_cost = c_2reg - c_3az_n1
    inc_2reg_per_min = inc_2reg_cost / inc_2reg_min

    return {
        "results": results,
        "inc_4az_min": inc_4az_min,
        "inc_4az_cost": inc_4az_cost,
        "inc_4az_per_min": inc_4az_per_min,
        "inc_2reg_min": inc_2reg_min,
        "inc_2reg_cost": inc_2reg_cost,
        "inc_2reg_per_min": inc_2reg_per_min,
    }


def unit_economics_decomposition():
    """Model Unit Business Cost (USD per 10,000 orders) vs Total Monthly Bill.

    Demonstrates why total bill growth (+65.0%) can coincide with improving unit cost (-17.5%),
    and quantifies the false-economy loss when Finance cuts N+1 headroom blindly.
    """
    # Q1 baseline: 120M orders/month (12,000 units of 10k orders)
    q1_orders_10k = 12_000.0
    q1_items = {
        "基础计算 (OD为主)": 540_000.0,
        "跨 AZ 网络传输": 288_000.0,
        "存储与孤儿浪费": 192_000.0,
        "3-AZ N+1 容灾余量": 180_000.0,
    }
    q1_total = sum(q1_items.values())  # $1,200,000
    q1_unit = q1_total / q1_orders_10k  # $100.00 / 10k orders

    # Q4 post-FinOps at 2x scale: 240M orders/month (24,000 units of 10k orders)
    q4_orders_10k = 24_000.0
    q4_items = {
        "基础计算 (SP+Spot 组合)": 960_000.0,
        "跨 AZ 网络传输 (同区优先)": 240_000.0,
        "存储与分层 (清孤儿+gp3+IT)": 300_000.0,
        "3-AZ N+1 容灾余量": 480_000.0,
    }
    q4_total = sum(q4_items.values())  # $1,980,000
    q4_unit = q4_total / q4_orders_10k  # $82.50 / 10k orders

    bill_growth_pct = (q4_total - q1_total) / q1_total * 100.0  # +65.0%
    unit_change_pct = (q4_unit - q1_unit) / q1_unit * 100.0  # -17.5%

    # False-economy scenario: CFO cuts the $480,000/month N+1 headroom by 100%
    # -> 1 single-AZ outage of 4 hours during peak (1.5x avg order rate, $16 gross margin/order -> wait: $4/order margin)
    # Avg orders/hour at 240M/mo = 240M / 720 = 333,333 orders/h; peak 1.5x = 500,000 orders/h
    # 4h outage loses 2,000,000 orders; at $1.60 net contribution margin/order -> $3,200,000 direct loss!
    outage_hours = 4.0
    peak_orders_per_h = (240_000_000.0 / 720.0) * 1.5  # 500,000 orders/h
    lost_orders = peak_orders_per_h * outage_hours  # 2,000,000 orders
    margin_per_order = 1.60
    outage_loss = lost_orders * margin_per_order  # $3,200,000
    months_of_savings_erased = outage_loss / q4_items["3-AZ N+1 容灾余量"]  # 6.67 months

    return {
        "q1_orders_10k": q1_orders_10k,
        "q1_items": q1_items,
        "q1_total": q1_total,
        "q1_unit": q1_unit,
        "q4_orders_10k": q4_orders_10k,
        "q4_items": q4_items,
        "q4_total": q4_total,
        "q4_unit": q4_unit,
        "bill_growth_pct": bill_growth_pct,
        "unit_change_pct": unit_change_pct,
        "lost_orders": lost_orders,
        "outage_loss": outage_loss,
        "months_of_savings_erased": months_of_savings_erased,
    }


def main():
    print("=" * 72)
    print("MODEL 1: 100 Gbps Cross-AZ Network Economics (30d, $0.02/GB effective)")
    print("=" * 72)
    m1 = cross_az_network_economics()
    print(f"Total monthly volume: {m1['total_gb_month']/1e6:.2f} million GB ({m1['total_gb_month']/1e6:.1f} PB)")
    for name, pct, gb_m, mo, yr, dpct in m1["rows"]:
        print(f"  {name:34s} | xAZ={pct:6.2f}% | {gb_m:6.2f}M GB | ${mo:10,.0f}/mo | ${yr:11,.0f}/yr | {dpct:+6.1f}%")
    print(f"PreferSameZone vs Random savings: ${m1['base_cost'] - m1['rows'][3][3]:,.0f}/mo (${(m1['base_cost'] - m1['rows'][3][3])*12:,.0f}/yr)")
    print(f"Envoy default overprovisioning_factor=1.4 spill threshold: {m1['spill_threshold_pct']:.2f}% healthy")
    print("Single-AZ Skew Overload (steady u0=65%, equal 33.3% pods):")
    for sh, ul, lm in m1["skew_rows"]:
        lm_s = f"{lm:.2f}x" if math.isfinite(lm) else "INF (saturated)"
        print(f"  Zone A share={sh:5.1f}% -> local util={ul:6.2f}% -> M/M/1 latency={lm_s}")
    print("Kafka 3-AZ RF=3 Cross-AZ per 1 GB produced (Default vs KIP-392):")
    for f, df, kp, sp in m1["kafka_rows"]:
        print(f"  Fan-out F={f} | Default={df:.2f} GB | KIP-392={kp:.2f} GB | Saved={sp:.2f}%")
    print(f"NAT GW (100 TB/mo, 3 AZ): hourly=${m1['nat_hourly']:,.2f} + data=${m1['nat_data']:,.2f} = ${m1['nat_total']:,.2f}/mo vs S3 Gateway Endpoint=${m1['gw_ep_total']:.2f}/mo")

    print("\n" + "=" * 72)
    print("MODEL 2: Commitment Newsvendor Optimization P(D > C*) = 1 - d (8,760h)")
    print("=" * 72)
    m2 = commitment_newsvendor_optimization()
    print(f"LDC stats: min={m2['d_min']:.1f} vCPU, mean={m2['d_mean']:.1f} vCPU, max={m2['d_max']:.1f} vCPU")
    print(f"All On-Demand annual cost: ${m2['all_od_cost']:,.0f}/yr")
    for row in m2["opt_rows"]:
        label, d_pct, p_exc, c_th, c_num, cost_t, cov, util, esr, esr_fl, extra = row
        print(f"  {label:28s} | P(D>C*)={p_exc:4.0f}% | C*_theory={c_th:6.1f} (grid={c_num:6.0f}) | "
              f"Cost=${cost_t:9,.0f} | Cov={cov:5.1f}% | Util={util:5.1f}% | ESR={esr:5.2f}% (floor ESR={esr_fl:5.2f}%, extra=${extra:,.0f}/yr)")
    print("Sweep for d=40% (1-yr EC2 Instance SP):")
    for c_val, cost, cov, util, esr in m2["sweep_rows"]:
        print(f"  C={c_val:4d} vCPU | Cost=${cost:9,.0f}/yr | Cov={cov:5.1f}% | Util={util:5.1f}% | ESR={esr:5.2f}%")
    print(f"3-Tier Portfolio (C*={m2['c_star_40']:.1f} vCPU + 35% burst Spot): "
          f"Commit=${m2['cost_commit_part']:,.0f} + Spot=${m2['cost_spot_part']:,.0f} + OD=${m2['cost_od_part']:,.0f} "
          f"= ${m2['portfolio_total']:,.0f}/yr (ESR={m2['portfolio_esr']:.2f}%)")

    print("\n" + "=" * 72)
    print("MODEL 3: Storage Tiering, Orphan GC & S3 IT Small-Object Trap")
    print("=" * 72)
    m3 = storage_tiering_orphan_gc()
    print(f"EBS 500 TB gp2->gp3: ${m3['gp2_mo']:,.0f}/mo -> ${m3['gp3_mo']:,.0f}/mo (save ${m3['gp3_save_mo']:,.0f}/mo = ${m3['gp3_save_mo']*12:,.0f}/yr)")
    for name, c in m3["orphans"]:
        print(f"  Orphan: {name:40s} = ${c:9,.2f}/mo")
    print(f"  Total orphan waste: ${m3['orphan_total_mo']:,.2f}/mo (${m3['orphan_total_yr']:,.2f}/yr)")
    print(f"S3 1 PB (20% FA / 30% IA / 50% AIA): Standard=${m3['s3_std_mo']:,.0f}/mo, Tiered storage=${m3['s3_tiered_storage_mo']:,.0f}/mo, Break-even object size={m3['breakeven_kb']:.2f} KB")
    for label, objs_m, st_c, mon_c, tot_c, delta in m3["s3_cases"]:
        print(f"  {label:44s} | objs={objs_m:7.1f}M | store=${st_c:8,.0f} | mon=${mon_c:8,.0f} | tot=${tot_c:8,.0f}/mo ({delta:+5.1f}%)")

    print("\n" + "=" * 72)
    print("MODEL 4: Multi-AZ / Multi-Region Redundancy Availability vs Cost")
    print("=" * 72)
    m4 = redundancy_availability_marginal_cost()
    for name, nodes, net_c, tot_c, av, dm, sm, dc, cpm in m4["results"]:
        cpm_s = f"${cpm:,.0f}/min" if math.isfinite(cpm) else "N/A"
        print(f"  {name:28s} | {nodes:4d} nodes | net=${net_c:7,.0f} | total=${tot_c:9,.0f}/yr | "
              f"A={av:.5f}% | down={dm:6.2f} min/yr | saved={sm:6.2f} min | {cpm_s}")
    print(f"Marginal 3-AZ N+1 -> 4-AZ N+2: +${m4['inc_4az_cost']:,.0f}/yr for {m4['inc_4az_min']:.2f} min saved = ${m4['inc_4az_per_min']:,.0f}/min")
    print(f"Marginal 3-AZ N+1 -> 2-Region: +${m4['inc_2reg_cost']:,.0f}/yr for {m4['inc_2reg_min']:.2f} min saved = ${m4['inc_2reg_per_min']:,.0f}/min")

    print("\n" + "=" * 72)
    print("MODEL 5: Unit Business Economics (USD per 10,000 Orders)")
    print("=" * 72)
    m5 = unit_economics_decomposition()
    print(f"Q1 (120M orders): Total=${m5['q1_total']:,.0f}/mo -> Unit=${m5['q1_unit']:.2f} / 10k orders")
    for k, v in m5["q1_items"].items():
        print(f"  Q1 {k:26s}: ${v:9,.0f}/mo (${v/m5['q1_orders_10k']:6.2f}/10k)")
    print(f"Q4 (240M orders): Total=${m5['q4_total']:,.0f}/mo -> Unit=${m5['q4_unit']:.2f} / 10k orders")
    for k, v in m5["q4_items"].items():
        print(f"  Q4 {k:26s}: ${v:9,.0f}/mo (${v/m5['q4_orders_10k']:6.2f}/10k)")
    print(f"Bill growth={m5['bill_growth_pct']:+.1f}%, Unit cost change={m5['unit_change_pct']:+.1f}%")
    print(f"False-economy 4h single-AZ peak outage: {m5['lost_orders']/1e6:.2f}M lost orders = ${m5['outage_loss']:,.0f} loss ({m5['months_of_savings_erased']:.2f} months of N+1 headroom erased)")


if __name__ == "__main__":
    main()
