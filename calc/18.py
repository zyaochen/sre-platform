#!/usr/bin/env python3
"""PLT-18 reproducible arithmetic models: hidden dependencies, degradation, and static stability.

Pure Python standard library. Run directly to print every table and chart figure used in
book/18-dependency-mapping-hidden-couplings.md and figures/18-dependency-mapping-hidden-couplings/.
"""

import math

MINUTES_PER_YEAR = 365.0 * 24.0 * 60.0  # 525,600 min
MINUTES_PER_30D = 30.0 * 24.0 * 60.0    # 43,200 min
HOURS_PER_30D = 30.0 * 24.0             # 720 h


def serial_hidden_dependency_model():
    """Model 1: 5-hop critical path availability degraded by a 99.5% hidden strong dependency,
    compared against 50 ms timeout graceful degradation and asynchronous decoupling.

    Serial reliability: A_total = prod(A_i) (AWS Whitepaper: Availability with dependencies).
    Annual downtime (min) = (1 - A_total) * 525,600.
    Thread pool concurrency via Little's Law: N = lambda * T_resp.
    """
    n_core = 5
    a_core = 0.9999          # 99.99% per core microservice (52.56 min/yr each)
    a_hidden = 0.995         # 99.5% hidden strong dependency (2,628.00 min/yr)
    a_base = a_core ** n_core

    scenarios = [
        ("5 核心服务串联基线（无隐蔽强依赖）", a_base),
        ("混入 1 个 99.5% 隐蔽强依赖（同步无降级）", a_base * a_hidden),
        ("混入 2 个 99.5% 隐蔽强依赖（同步无降级）", a_base * (a_hidden ** 2)),
        ("50 ms 超时 + 未演练降级路径（降级缺陷率 10%）", a_base * (1.0 - (1.0 - a_hidden) * 0.10)),
        ("50 ms 超时 + 熔断 + 持续演练降级（缺陷率 0.2%）", a_base * (1.0 - (1.0 - a_hidden) * 0.002)),
        ("异步解耦（消息队列/Outbox，脱离同步主链路）", a_base),
    ]

    added_downtime_1 = (1.0 - a_base * a_hidden) * MINUTES_PER_YEAR - (1.0 - a_base) * MINUTES_PER_YEAR
    rows = []
    for name, avail in scenarios:
        down_yr = (1.0 - avail) * MINUTES_PER_YEAR
        down_30d = (1.0 - avail) * MINUTES_PER_30D
        extra_yr = down_yr - (1.0 - a_base) * MINUTES_PER_YEAR
        recovered_pct = max(0.0, (1.0 - extra_yr / added_downtime_1) * 100.0) if extra_yr <= added_downtime_1 else 0.0
        rows.append({
            "name": name,
            "avail_pct": avail * 100.0,
            "down_yr_min": down_yr,
            "down_30d_min": down_30d,
            "recovered_pct": recovered_pct,
        })

    # Little's Law worker pool saturation under slow-hang of hidden dependency
    # Baseline: lambda = 500 req/s, base 5-hop latency = 45 ms, worker pool = 200 threads
    qps = 500.0
    base_lat_ms = 45.0
    pool_size = 200
    timeout_cases = [
        ("正常基线（无故障）", 0.0),
        ("50 ms 超时优雅降级", 50.0),
        ("200 ms 超时降级", 200.0),
        ("500 ms 超时（逼近打满）", 500.0),
        ("2,000 ms 同步超时", 2000.0),
        ("30,000 ms 默认超时", 30000.0),
    ]
    little_rows = []
    for label, added_ms in timeout_cases:
        total_ms = base_lat_ms + added_ms
        active = qps * (total_ms / 1000.0)
        util_pct = (active / pool_size) * 100.0
        little_rows.append({
            "label": label,
            "total_ms": total_ms,
            "active_threads": active,
            "util_pct": util_pct,
            "ratio_pool": active / pool_size,
        })

    return rows, little_rows, added_downtime_1


def static_stability_ttl_model():
    """Model 2: Data-plane availability during a 2-hour control-plane outage (and outage duration sweep).

    Compare live per-request control-plane lookup (TTL = 0) vs hard-expiring caches (TTL = 5 min, 1 h, 24 h)
    vs full static stability (TTL = 24 h local LKG snapshot + serve_stale).

    For uniformly staggered hard-expiring cache with TTL T during a control-plane outage of duration D:
    - Fraction of nodes still valid at time t in [0, D] is max(0, 1 - t / T).
    - Average availability over [0, D]:
        if D <= T: 1 - D / (2 * T)
        if D > T:  T / (2 * D)
    """
    outage_h = 2.0
    outage_min = outage_h * 60.0  # 120 min

    def hard_expire_window_avail(ttl_h, d_h):
        if ttl_h <= 0.0:
            return 0.0
        if d_h <= ttl_h:
            return 1.0 - d_h / (2.0 * ttl_h)
        return ttl_h / (2.0 * d_h)

    modes = [
        ("实时同步查控制面（无本地缓存，TTL = 0）", 0.0, False, 0.0),
        ("短缓存硬过期（TTL = 5 min，无 serve_stale）", 5.0 / 60.0, False, 0.0),
        ("中缓存硬过期（TTL = 1 h，无 serve_stale）", 1.0, False, 0.0),
        ("长缓存硬过期（TTL = 24 h，无 serve_stale）", 24.0, False, 0.0),
        ("静态稳定（本地快照 TTL = 24 h + serve_stale，含 0.05% 新变更冻结）", 24.0, True, 0.0005),
        ("静态稳定（本地快照 TTL = 24 h + serve_stale，现存流量）", 24.0, True, 0.0),
    ]

    summary_rows = []
    for name, ttl_h, serve_stale, new_change_loss in modes:
        if serve_stale:
            win_avail = 1.0 - new_change_loss
        else:
            win_avail = hard_expire_window_avail(ttl_h, outage_h)
        equiv_down_min = (1.0 - win_avail) * outage_min
        avail_30d = 1.0 - (equiv_down_min / MINUTES_PER_30D)
        summary_rows.append({
            "name": name,
            "win_avail_pct": win_avail * 100.0,
            "equiv_down_min": equiv_down_min,
            "avail_30d_pct": avail_30d * 100.0,
        })

    # Outage duration sweep (hours)
    durations_h = [0.5, 1.0, 2.0, 4.0, 8.0, 12.0, 24.0, 36.0]
    sweep_rows = []
    for d in durations_h:
        sweep_rows.append({
            "d_h": d,
            "live_pct": 0.0,
            "ttl_5m_pct": hard_expire_window_avail(5.0 / 60.0, d) * 100.0,
            "ttl_1h_pct": hard_expire_window_avail(1.0, d) * 100.0,
            "ttl_24h_hard_pct": hard_expire_window_avail(24.0, d) * 100.0,
            "static_stable_pct": 100.0,
        })

    return summary_rows, sweep_rows


def static_stability_az_redundancy():
    """Model 3: Pre-provisioned multi-AZ static stability overhead & single-point ceiling collapse.

    Grounded in AWS Builders' Library 'Static stability using Availability Zones' and
    AWS Whitepaper 'Availability with redundancy'.
    Peak capacity required: 120 compute units. Survive 1 AZ loss without invoking control plane.
    """
    peak_units = 120
    az_rows = []
    for n_az in [2, 3, 4, 5, 6]:
        per_az = peak_units / (n_az - 1)
        total = per_az * n_az
        spare_pct = ((total - peak_units) / peak_units) * 100.0
        # Availability of (n_az - 1)-of-n_az independent AZs each with A_az = 99.9%
        p_fail = 0.001
        # System up iff 0 or 1 AZ fails
        a_multi = ((1.0 - p_fail) ** n_az) + n_az * p_fail * ((1.0 - p_fail) ** (n_az - 1))
        down_yr_multi = (1.0 - a_multi) * MINUTES_PER_YEAR
        # Now add ONE hidden single-AZ or global 99.9% dependency behind the multi-AZ fleet
        a_with_spof = a_multi * 0.999
        down_yr_spof = (1.0 - a_with_spof) * MINUTES_PER_YEAR
        az_rows.append({
            "n_az": n_az,
            "per_az": per_az,
            "total": total,
            "spare_pct": spare_pct,
            "a_multi_pct": a_multi * 100.0,
            "down_yr_multi": down_yr_multi,
            "a_spof_pct": a_with_spof * 100.0,
            "down_yr_spof": down_yr_spof,
            "collapse_ratio": down_yr_spof / down_yr_multi,
        })

    # Bimodal reactive scaling under 3-AZ without static stability (40 units/AZ = 120 total)
    bimodal_surviving = 80.0
    bimodal_util_pct = (peak_units / bimodal_surviving) * 100.0
    bimodal_deficit_pct = ((peak_units - bimodal_surviving) / peak_units) * 100.0
    return az_rows, bimodal_util_pct, bimodal_deficit_pct


def dependency_discovery_coverage():
    """Model 4: Illustrative dependency discovery funnel & head-sampling blind spot math.

    Probability of missing an edge invoked n times/day under head-sampling rate p:
      P_miss = (1 - p)^n
    """
    n_calls_day = 20  # e.g., token refresh / cert reload / SaaS webhook called 20 times/day
    sampling_rates = [0.001, 0.01, 0.05, 0.10, 0.25, 1.00]
    sampling_rows = []
    for p in sampling_rates:
        p_miss_1d = (1.0 - p) ** n_calls_day
        p_miss_7d = (1.0 - p) ** (n_calls_day * 7)
        sampling_rows.append({
            "rate_pct": p * 100.0,
            "miss_1d_pct": p_miss_1d * 100.0,
            "miss_7d_pct": p_miss_7d * 100.0,
        })

    # Illustrative 200-edge platform audit funnel
    total_edges = 200
    funnel = [
        ("架构图与 CMDB 静态台账", 140, 0, 140 / total_edges * 100.0),
        ("分布式 Trace（OTel service_graph，10% 采样）", 158, 18, 158 / total_edges * 100.0),
        ("Trace + eBPF 连接图谱（Cilium Hubble）", 190, 50, 190 / total_edges * 100.0),
        ("Trace + eBPF + 灰度黑洞故障注入验证", 198, 58, 198 / total_edges * 100.0),
    ]
    return sampling_rows, funnel


def main():
    print("=" * 78)
    print("MODEL 1A: 5-Hop Critical Path + 99.5% Hidden Strong Dependency vs Degradation")
    print("=" * 78)
    m1_rows, little_rows, added_down = serial_hidden_dependency_model()
    print(f"Added annual downtime from 1x 99.5% hidden dep: {added_down:.2f} min/yr\n")
    for r in m1_rows:
        print(
            f"{r['name']:46s} | A={r['avail_pct']:8.5f}% | "
            f"Yr={r['down_yr_min']:7.2f} min | 30d={r['down_30d_min']:6.2f} min | "
            f"Rec={r['recovered_pct']:6.2f}%"
        )

    print("\n" + "=" * 78)
    print("MODEL 1B: Little's Law Worker Pool Saturation (500 req/s, 200 threads, base 45 ms)")
    print("=" * 78)
    for r in little_rows:
        print(
            f"{r['label']:28s} | T={r['total_ms']:7.1f} ms | "
            f"N={r['active_threads']:8.1f} | Util={r['util_pct']:7.2f}% ({r['ratio_pool']:.2f}x)"
        )

    print("\n" + "=" * 78)
    print("MODEL 2A: 2-Hour Control-Plane Outage — Static Stability TTL=24h vs Live Lookup")
    print("=" * 78)
    m2_rows, sweep_rows = static_stability_ttl_model()
    for r in m2_rows:
        print(
            f"{r['name']:58s} | 2h={r['win_avail_pct']:6.2f}% | "
            f"Down={r['equiv_down_min']:6.2f} min | 30d={r['avail_30d_pct']:8.4f}%"
        )

    print("\n" + "=" * 78)
    print("MODEL 2B: Outage Duration Sweep (Data-Plane Window Availability %)")
    print("=" * 78)
    print("Dur(h) |  Live  | TTL=5m | TTL=1h | TTL=24h(Hard) | StaticStable(24h+stale)")
    for r in sweep_rows:
        print(
            f"{r['d_h']:6.1f} | {r['live_pct']:6.2f} | {r['ttl_5m_pct']:6.2f} | "
            f"{r['ttl_1h_pct']:6.2f} | {r['ttl_24h_hard_pct']:13.2f} | {r['static_stable_pct']:10.2f}"
        )

    print("\n" + "=" * 78)
    print("MODEL 3: Multi-AZ Static Stability Capacity & Single-Point Ceiling Collapse")
    print("=" * 78)
    az_rows, bm_util, bm_def = static_stability_az_redundancy()
    print(f"Bimodal 3-AZ (0% spare) surviving 2 AZs util={bm_util:.1f}%, capacity deficit={bm_def:.1f}%\n")
    for r in az_rows:
        print(
            f"{r['n_az']} AZ | perAZ={r['per_az']:5.1f} | total={r['total']:5.1f} | "
            f"spare={r['spare_pct']:5.1f}% | A_multi={r['a_multi_pct']:8.5f}% ({r['down_yr_multi']:5.2f} min/yr) | "
            f"with_SPOF={r['a_spof_pct']:8.5f}% ({r['down_yr_spof']:6.2f} min/yr, {r['collapse_ratio']:6.1f}x)"
        )

    print("\n" + "=" * 78)
    print("MODEL 4: Dependency Discovery Funnel & Head-Sampling Blind Spot (20 calls/day)")
    print("=" * 78)
    samp_rows, funnel = dependency_discovery_coverage()
    for r in samp_rows:
        print(
            f"Sample={r['rate_pct']:6.2f}% | P_miss(1d)={r['miss_1d_pct']:6.2f}% | "
            f"P_miss(7d)={r['miss_7d_pct']:6.2f}%"
        )
    print()
    for name, found, hidden_found, cov in funnel:
        print(f"{name:44s} | total={found:3d}/200 ({cov:5.1f}%) | hidden={hidden_found:2d}/60")


if __name__ == "__main__":
    main()
