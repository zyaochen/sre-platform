#!/usr/bin/env python3
"""Reproducible arithmetic for PLT-19: Cloud Provider Regional Outage & Evacuation Engineering.

All models use Python standard library only. Schematic baseline assumptions are explicitly
marked; cloud data transfer unit prices reflect official published North America / Europe
rates verified in December 2026 (AWS, Google Cloud, Microsoft Azure).
"""

from dataclasses import dataclass
from typing import List, Tuple


@dataclass
class RtoProfile:
    name: str
    detect_min: float
    approve_min: float
    capacity_min: float
    db_cutover_min: float
    traffic_min: float
    cache_warm_min: float

    @property
    def total_min(self) -> float:
        return (
            self.detect_min
            + self.approve_min
            + self.capacity_min
            + self.db_cutover_min
            + self.traffic_min
            + self.cache_warm_min
        )


def rto_critical_path() -> List[RtoProfile]:
    """Full-chain single-region evacuation RTO critical path across 4 operational modes.

    Formula:
        RTO_total = T_detect + T_approve + T_capacity + T_db + T_traffic + T_cache_warm

    Schematic engineering parameters anchored in AWS ARC Region Switch, Aurora Global
    Database (<1 min managed failover / <30 s switchover), Route 53 DNS TTL convergence,
    and Global Accelerator Anycast endpoint shifts.
    """
    return [
        RtoProfile(
            name="手动审批+临时扩容（无预置，冷缓存）",
            detect_min=12.0,
            approve_min=20.0,
            capacity_min=35.0,
            db_cutover_min=10.0,
            traffic_min=12.0,
            cache_warm_min=15.0,
        ),
        RtoProfile(
            name="Pilot Light+自动编排（冷算力正常扩容）",
            detect_min=5.0,
            approve_min=5.0,
            capacity_min=18.0,
            db_cutover_min=3.0,
            traffic_min=3.0,
            cache_warm_min=10.0,
        ),
        RtoProfile(
            name="Pilot Light+邻区库存竞争（扩容受阻）",
            detect_min=5.0,
            approve_min=5.0,
            capacity_min=38.0,
            db_cutover_min=3.0,
            traffic_min=3.0,
            cache_warm_min=10.0,
        ),
        RtoProfile(
            name="预置温备（25%骨架+ODCR）+一键切换",
            detect_min=3.0,
            approve_min=2.0,
            capacity_min=3.5,
            db_cutover_min=1.0,
            traffic_min=2.0,
            cache_warm_min=2.5,
        ),
        RtoProfile(
            name="双区 Active-Active（各50%水位+Anycast）",
            detect_min=1.0,
            approve_min=0.5,
            capacity_min=0.0,
            db_cutover_min=0.5,
            traffic_min=0.5,
            cache_warm_min=1.0,
        ),
    ]


def cache_cold_start_amplification(
    total_read_qps: float = 50000.0,
    warm_hit_rate: float = 0.95,
    hit_rates: Tuple[float, ...] = (0.95, 0.80, 0.50, 0.20, 0.10, 0.00),
) -> List[Tuple[float, float, float]]:
    """Compute database read QPS amplification when shifting into a cold-cache region.

    Formula:
        DB_QPS(h) = Q_total * (1 - h)
        Amplification(h) = (1 - h) / (1 - h_warm)

    With Q_total = 50,000 req/s and h_warm = 95%, steady-state DB read load is 2,500 req/s.
    """
    base_db_qps = total_read_qps * (1.0 - warm_hit_rate)
    results = []
    for h in hit_rates:
        db_qps = total_read_qps * (1.0 - h)
        amp = db_qps / base_db_qps
        results.append((h, db_qps, amp))
    return results


def dr_cost_rto_matrix() -> List[dict]:
    """Monthly infrastructure cost multiplier and RTO/RPO across cross-region DR patterns.

    Schematic single-region production baseline (3-AZ multi-AZ, USD/month):
        Compute:        $40,000
        Database:       $25,000
        Cache/Net/LB:   $15,000
        Storage/Backup: $10,000
        Observability:  $10,000
        Total baseline: $100,000 / month ($1,200,000 / year)

    Notes on AWS EC2 On-Demand Capacity Reservations (ODCR): unused reserved instances
    are billed at full On-Demand rates, so reserving 75% fallback compute adds $30,000/mo,
    whereas reserving Tier-0 core paths only (35% extra compute) adds $14,000/mo.
    """
    base = 100000.0
    rows = [
        {
            "pattern": "单区多 AZ（基线，无跨区容灾）",
            "primary": base,
            "standby_compute": 0.0,
            "standby_db_storage": 0.0,
            "standby_net_obs_sync": 0.0,
            "rto": "依赖云厂商修复（数小时至数十小时）",
            "rpo": "0（无数据损毁）或永久丢失",
        },
        {
            "pattern": "Backup & Restore（异地快照备份）",
            "primary": base,
            "standby_compute": 0.0,
            "standby_db_storage": 8500.0,
            "standby_net_obs_sync": 1500.0,
            "rto": "240–1,440 min（4–24 h）",
            "rpo": "60–1,440 min",
        },
        {
            "pattern": "Pilot Light（仅数据同步，0% 常驻算力）",
            "primary": base,
            "standby_compute": 0.0,
            "standby_db_storage": 35000.0,
            "standby_net_obs_sync": 5000.0,
            "rto": "44.0 min（库存竞争 64.0 min）",
            "rpo": "< 1 s – 1 min",
        },
        {
            "pattern": "Warm Standby（25% 骨架，无 ODCR）",
            "primary": base,
            "standby_compute": 10000.0,
            "standby_db_storage": 35000.0,
            "standby_net_obs_sync": 12000.0,
            "rto": "18.0–35.0 min（受邻区库存制约）",
            "rpo": "< 1 s – 1 min",
        },
        {
            "pattern": "Warm Standby+核心 ODCR（25%活+35%预留）",
            "primary": base,
            "standby_compute": 24000.0,
            "standby_db_storage": 35000.0,
            "standby_net_obs_sync": 12000.0,
            "rto": "14.0 min（Tier-0 全保，非核心降级）",
            "rpo": "< 1 s – 1 min",
        },
        {
            "pattern": "Warm Standby+全量 ODCR（25%活+75%预留）",
            "primary": base,
            "standby_compute": 40000.0,
            "standby_db_storage": 35000.0,
            "standby_net_obs_sync": 12000.0,
            "rto": "14.0 min（全量无降级）",
            "rpo": "< 1 s – 1 min",
        },
        {
            "pattern": "Multi-Site Active-Active（双区各 50% 水位）",
            "primary": base,
            "standby_compute": 40000.0,
            "standby_db_storage": 35000.0,
            "standby_net_obs_sync": 37000.0,  # 15k cache/net + 10k obs + 12k active sync/GA/ARC
            "rto": "3.5 min",
            "rpo": "0 – < 1 s",
        },
    ]
    for r in rows:
        total = (
            r["primary"]
            + r["standby_compute"]
            + r["standby_db_storage"]
            + r["standby_net_obs_sync"]
        )
        r["monthly_usd"] = total
        r["multiplier"] = total / base
        r["annual_delta_usd"] = (total - base) * 12.0
    return rows


def tiered_cost(gb: float, tiers: List[Tuple[float, float]]) -> float:
    """Compute progressive tiered data transfer cost.

    tiers: list of (tier_size_gb, price_per_gb); use float('inf') for final open tier.
    """
    rem = gb
    cost = 0.0
    for size, price in tiers:
        if rem <= 0:
            break
        take = min(rem, size)
        cost += take * price
        rem -= take
    return cost


def multicloud_egress_arithmetic() -> dict:
    """Annual egress cost for a 10 TB database with 500 GB/day cross-cloud incremental sync.

    Parameters:
        Base database size: 10 TB = 10,000 GB (decimal GB; 9,313.23 GiB for GCP GiB billing)
        Daily incremental replication: 500 GB/day -> 182,500 GB/year (15,208.33 GB/month avg)
        GCP GiB conversion: 1 GB = 10^9 / 2^30 GiB = 0.9313225746 GiB

    Official published North America / Europe rates (verified Dec 2026):
        - AWS Same-Cloud Inter-Region (us-east-1 <-> us-west-2): $0.02 / GB
        - AWS Internet DTO (US/EU): first 100 GB free, next 10,000 GB @ $0.09,
          next 40,000 GB @ $0.085, next 100,000 GB @ $0.07, >150,000 GB @ $0.05
        - AWS Direct Connect DTO (US): $0.02 / GB (excludes port & colocation fixed fees)
        - Azure Internet Egress (Zone 1 NA/EU, Microsoft Premium Global Network):
          first 100 GB free, next 10,000 GB @ $0.087, next 40,000 GB @ $0.083,
          next 100,000 GB @ $0.070, >150,000 GB @ $0.050
        - GCP Internet Egress (Premium Tier, NA): first 1 GiB free, next 1,023 GiB @ $0.12,
          next 9,216 GiB @ $0.11, >10,240 GiB @ $0.08 per GiB
    """
    db_gb = 10000.0
    daily_gb = 500.0
    annual_inc_gb = daily_gb * 365.0  # 182,500 GB
    monthly_inc_gb = annual_inc_gb / 12.0  # 15,208.3333 GB
    gb_to_gib = 1e9 / (1024.0 ** 3)  # 0.9313225746

    aws_inet = [
        (100.0, 0.0),
        (10000.0, 0.09),
        (40000.0, 0.085),
        (100000.0, 0.07),
        (float("inf"), 0.05),
    ]
    azure_inet = [
        (100.0, 0.0),
        (10000.0, 0.087),
        (40000.0, 0.083),
        (100000.0, 0.070),
        (float("inf"), 0.050),
    ]
    gcp_inet_gib = [
        (1.0, 0.0),
        (1023.0, 0.12),
        (9216.0, 0.11),
        (float("inf"), 0.08),
    ]

    # Steady-state unidirectional (500 GB/day = 182.5 TB/yr) + Year-1 with 10 TB initial seed
    aws_ir_steady = annual_inc_gb * 0.02
    aws_ir_y1 = (annual_inc_gb + db_gb) * 0.02

    aws_inet_m = tiered_cost(monthly_inc_gb, aws_inet)
    aws_inet_steady = aws_inet_m * 12.0
    aws_inet_m1 = tiered_cost(monthly_inc_gb + db_gb, aws_inet)
    aws_inet_y1 = aws_inet_m1 + aws_inet_m * 11.0

    azure_inet_m = tiered_cost(monthly_inc_gb, azure_inet)
    azure_inet_steady = azure_inet_m * 12.0
    azure_inet_m1 = tiered_cost(monthly_inc_gb + db_gb, azure_inet)
    azure_inet_y1 = azure_inet_m1 + azure_inet_m * 11.0

    gcp_monthly_gib = monthly_inc_gb * gb_to_gib
    gcp_db_gib = db_gb * gb_to_gib
    gcp_inet_m = tiered_cost(gcp_monthly_gib, gcp_inet_gib)
    gcp_inet_steady = gcp_inet_m * 12.0
    gcp_inet_m1 = tiered_cost(gcp_monthly_gib + gcp_db_gib, gcp_inet_gib)
    gcp_inet_y1 = gcp_inet_m1 + gcp_inet_m * 11.0

    # AWS Direct Connect (data charge $0.02/GB + schematic dual-1Gbps port+colo $1,200/mo = $14,400/yr)
    dx_data_steady = annual_inc_gb * 0.02
    dx_fixed_annual = 14400.0  # schematic redundant cross-cloud interconnect fixed cost
    dx_total_steady = dx_data_steady + dx_fixed_annual
    dx_total_y1 = (annual_inc_gb + db_gb) * 0.02 + dx_fixed_annual

    # Bidirectional Active-Active (AWS <-> Azure) with 20% CDC/protocol overhead + 2x annual 10 TB resync
    # Each cloud sends 500 * 1.2 = 600 GB/day = 219,000 GB/yr (18,250 GB/mo) + one 10 TB resync/yr
    bi_monthly_gb = (daily_gb * 1.2 * 365.0) / 12.0  # 18,250 GB/mo per direction
    bi_aws_yr = tiered_cost(bi_monthly_gb + db_gb, aws_inet) + tiered_cost(bi_monthly_gb, aws_inet) * 11.0
    bi_az_yr = tiered_cost(bi_monthly_gb + db_gb, azure_inet) + tiered_cost(bi_monthly_gb, azure_inet) * 11.0
    bi_total_yr = bi_aws_yr + bi_az_yr
    bi_total_gb_yr = (daily_gb * 1.2 * 365.0 + db_gb) * 2.0  # 458,000 GB/yr

    return {
        "db_gb": db_gb,
        "daily_gb": daily_gb,
        "annual_inc_gb": annual_inc_gb,
        "monthly_inc_gb": monthly_inc_gb,
        "gcp_monthly_gib": gcp_monthly_gib,
        "gcp_db_gib": gcp_db_gib,
        "paths": [
            ("同云跨区（AWS Inter-Region, $0.02/GB）", aws_ir_steady / 12.0, aws_ir_steady, aws_ir_y1, 1.0),
            ("跨云公网（AWS DTO, $0.09/$0.085）", aws_inet_m, aws_inet_steady, aws_inet_y1, aws_inet_steady / aws_ir_steady),
            ("跨云公网（Azure Zone 1, $0.087/$0.083）", azure_inet_m, azure_inet_steady, azure_inet_y1, azure_inet_steady / aws_ir_steady),
            ("跨云公网（GCP Premium NA, $0.12/$0.11/$0.08/GiB）", gcp_inet_m, gcp_inet_steady, gcp_inet_y1, gcp_inet_steady / aws_ir_steady),
            ("跨云专线（AWS Direct Connect $0.02/GB+示意固定费）", dx_total_steady / 12.0, dx_total_steady, dx_total_y1, dx_total_steady / aws_ir_steady),
        ],
        "bi_monthly_gb": bi_monthly_gb,
        "bi_total_gb_yr": bi_total_gb_yr,
        "bi_aws_yr": bi_aws_yr,
        "bi_az_yr": bi_az_yr,
        "bi_total_yr": bi_total_yr,
    }


def multicloud_availability_boundary() -> List[dict]:
    """Compare annual expected downtime (min/yr) of Single-Cloud Multi-Region vs Multi-Cloud.

    Model (schematic reliability boundary):
        Single-Region baseline:
            - Regional infra outage: 240 min/yr (99.954%)
            - Global control-plane outage: 60 min/yr
            - App/Ops/Deploy outage: 60 min/yr
            Total = 360.0 min/yr (99.9315%)

        Single-Cloud Dual-Region (Warm Standby + ODCR, RTO 14 min):
            - Regional infra outage mitigated to RTO: 14.0 min/yr (assuming 1 regional event/yr)
            - Global control-plane outage (shared across regions of same cloud): 60.0 min/yr
            - App/Ops/Deploy outage (single cloud toolchain): 60.0 min/yr
            Total = 134.0 min/yr (99.9745%)

        Multi-Cloud Dual-Provider (AWS + GCP/Azure, schematic):
            - Regional infra outage: 14.0 min/yr
            - Global cloud control-plane outage (independent clouds, rare simultaneous): 2.0 min/yr
            - App/Ops/Deploy + cross-cloud abstraction & dual-stack failure surface:
              swept over ops_overhead_min in [20, 40, 58, 90, 140, 200] min/yr
              (total ops = 60 + ops_overhead_min).
            Break-even threshold: ops_overhead_min = 60.0 - 2.0 = 58.0 min/yr!
            If dual-cloud operational & abstraction failures add > 58.0 min/yr of downtime,
            Multi-Cloud has LOWER availability than Single-Cloud Dual-Region.
    """
    minutes_per_year = 525600.0
    out = []
    # Baselines
    for label, reg, gcp_cp, ops in [
        ("单云单区（基线）", 240.0, 60.0, 60.0),
        ("单云双区（Warm Standby+ODCR）", 14.0, 60.0, 60.0),
        ("多云（成熟平台，抽象增量 +20 min/yr）", 14.0, 2.0, 80.0),
        ("多云（盈亏临界，抽象增量 +58 min/yr）", 14.0, 2.0, 118.0),
        ("多云（浅抽象失控，抽象增量 +120 min/yr）", 14.0, 2.0, 180.0),
        ("多云（两套运维过载，抽象增量 +200 min/yr）", 14.0, 2.0, 260.0),
    ]:
        tot = reg + gcp_cp + ops
        avail = (1.0 - tot / minutes_per_year) * 100.0
        out.append({
            "label": label,
            "regional_min": reg,
            "global_cp_min": gcp_cp,
            "ops_min": ops,
            "total_min": tot,
            "availability_pct": avail,
        })
    return out


def breakeven_downtime_cost() -> List[Tuple[str, float, float, float]]:
    """Compute hourly outage loss threshold ($/h) where DR upgrades pay for themselves.

    Assumes 1 regional outage every 4 years (freq = 0.25/yr) lasting 8.0 hours without
    evacuation (expected unmitigated downtime = 2.0 h/yr).
    Formula:
        Saved_hours_per_yr = 0.25 * (8.0 - RTO_hours)
        Breakeven_USD_per_hour = Annual_DR_Delta_USD / Saved_hours_per_yr
    """
    freq = 0.25
    unmitigated_h = 8.0
    cases = [
        ("Pilot Light (1.40x, RTO 44 min)", 480000.0, 44.0 / 60.0),
        ("Warm Standby 无ODCR (1.57x, RTO 25 min)", 684000.0, 25.0 / 60.0),
        ("Warm Standby+核心ODCR (1.71x, RTO 14 min)", 852000.0, 14.0 / 60.0),
        ("Warm Standby+全量ODCR (1.87x, RTO 14 min)", 1044000.0, 14.0 / 60.0),
        ("Multi-Site Active-Active (2.12x, RTO 3.5 min)", 1344000.0, 3.5 / 60.0),
    ]
    res = []
    for name, delta_yr, rto_h in cases:
        saved_h = freq * (unmitigated_h - rto_h)
        be_per_h = delta_yr / saved_h
        res.append((name, delta_yr, saved_h, be_per_h))
    return res


if __name__ == "__main__":
    print("=== 1. 单区撤离全链路 RTO 关键路径拆解 ===")
    for p in rto_critical_path():
        if "Active-Active" in p.name:
            note = "Anycast 无 DNS TTL 尾延迟"
        else:
            dns_ttl = 5.0 if "手动" in p.name else 1.0
            note = f"纯DNS TTL占比={dns_ttl / p.total_min * 100.0:4.1f}%"
        print(
            f"{p.name:34s} | 检测={p.detect_min:4.1f} 审批={p.approve_min:4.1f} "
            f"扩容={p.capacity_min:4.1f} DB={p.db_cutover_min:4.1f} "
            f"切流={p.traffic_min:4.1f} 预热={p.cache_warm_min:4.1f} "
            f"=> 总RTO={p.total_min:5.1f} min ({note})"
        )

    print("\n=== 2. 缓存冷启动数据库读放大（总读 50,000 req/s，热命中率 95%） ===")
    for h, db_qps, amp in cache_cold_start_amplification():
        print(f"命中率={h*100:5.1f}% | DB读QPS={db_qps:8.0f} req/s | 放大倍数={amp:5.1f}x")

    print("\n=== 3. 跨区容灾架构月度成本倍数与 RTO/RPO 矩阵（基线 $100,000/mo） ===")
    for r in dr_cost_rto_matrix():
        print(
            f"{r['pattern']:38s} | 月费=${r['monthly_usd']:9,.0f} ({r['multiplier']:.2f}x) "
            f"| 年增量=${r['annual_delta_usd']:10,.0f} | RTO={r['rto']}"
        )

    print("\n=== 4. 10 TB 数据库日增量 500 GB 跨云年出口流量费（2026-12 官方公开费率） ===")
    mc = multicloud_egress_arithmetic()
    print(f"年增量={mc['annual_inc_gb']:,.0f} GB (月均 {mc['monthly_inc_gb']:,.2f} GB; GCP {mc['gcp_monthly_gib']:,.2f} GiB/mo; 10TB={mc['gcp_db_gib']:,.2f} GiB)")
    for name, m_usd, y_steady, y1, ratio in mc["paths"]:
        print(f"{name:52s} | 月均=${m_usd:8,.2f} | 稳态年费=${y_steady:9,.2f} | 首年含全量=${y1:9,.2f} | 倍数={ratio:.2f}x")
    print(
        f"双向 Active-Active (含20% CDC开销 + 每年各1次10TB重同步, {mc['bi_total_gb_yr']:,.0f} GB/yr): "
        f"AWS=${mc['bi_aws_yr']:,.2f} + Azure=${mc['bi_az_yr']:,.2f} = 总计 ${mc['bi_total_yr']:,.2f}/yr"
    )

    print("\n=== 5. 单云双区 vs 多云可用性边界（年期望不可用分钟数） ===")
    for row in multicloud_availability_boundary():
        print(
            f"{row['label']:40s} | 区域={row['regional_min']:5.1f} 全局CP={row['global_cp_min']:4.1f} "
            f"运维/抽象={row['ops_min']:5.1f} => 总停机={row['total_min']:5.1f} min/yr ({row['availability_pct']:.4f}%)"
        )

    print("\n=== 6. 容灾投入盈亏平衡（假设每4年1次8h区域故障，年均期望2.0h） ===")
    for name, delta_yr, saved_h, be_per_h in breakeven_downtime_cost():
        print(f"{name:46s} | 年增量=${delta_yr:10,.0f} | 年省停机={saved_h:.3f} h | 盈亏平衡每小时损失=${be_per_h:10,.0f}/h")
