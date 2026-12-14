#!/usr/bin/env python3
"""Reproducible arithmetic models for PLT-10: Kubernetes Fleet Upgrades & API Deprecation Governance.

All formulas use Python standard library only. Parameters marked as illustrative
are engineering baselines anchored to official Kubernetes, AWS EKS, and Google GKE
upgrade specifications verified in December 2026.
"""

from __future__ import annotations

import heapq
import math
from dataclasses import dataclass


@dataclass(frozen=True)
class ExtendedSupportRow:
    clusters: int
    std_monthly_usd: float
    ext_monthly_usd: float
    surcharge_monthly_usd: float
    std_annual_usd: float
    ext_annual_usd: float
    surcharge_annual_usd: float


def extended_support_cost(
    cluster_counts: tuple[int, ...] = (1, 10, 25, 50, 100),
    std_rate_per_hr: float = 0.10,
    ext_rate_per_hr: float = 0.60,
    hours_per_month: float = 730.0,
    hours_per_year: float = 8760.0,
) -> list[ExtendedSupportRow]:
    """Compute control-plane management fees under Standard vs Extended Support.

    Source rates (verified Dec 2026):
      - AWS EKS: $0.10/cluster/hr Standard (14 months) vs $0.60/cluster/hr Extended (+12 months).
      - Google GKE: $0.10/cluster/hr Standard (14 months) + $0.50/cluster/hr Extended (+~10 months)
        = $0.60/cluster/hr.
    """
    rows: list[ExtendedSupportRow] = []
    for c in cluster_counts:
        std_m = c * std_rate_per_hr * hours_per_month
        ext_m = c * ext_rate_per_hr * hours_per_month
        std_y = c * std_rate_per_hr * hours_per_year
        ext_y = c * ext_rate_per_hr * hours_per_year
        rows.append(
            ExtendedSupportRow(
                clusters=c,
                std_monthly_usd=round(std_m, 2),
                ext_monthly_usd=round(ext_m, 2),
                surcharge_monthly_usd=round(ext_m - std_m, 2),
                std_annual_usd=round(std_y, 2),
                ext_annual_usd=round(ext_y, 2),
                surcharge_annual_usd=round(ext_y - std_y, 2),
            )
        )
    return rows


@dataclass(frozen=True)
class RollingUpgradeRow:
    k: int
    concurrency_pct: float
    batches: int
    dataplane_min: float
    dataplane_hr: float
    total_min: float
    total_hr: float
    surge_nodes: int
    zero_surge_util_70: float
    zero_surge_util_78: float
    extra_surge_node_hr: float


def rolling_upgrade_model(
    n_nodes: int = 500,
    t_node_min: float = 8.0,
    t_cp_min: float = 25.0,
    k_values: tuple[int, ...] = (1, 2, 5, 10, 20, 25, 50),
) -> list[RollingUpgradeRow]:
    """Model 500-node in-place rolling upgrade duration, surge buffer, and zero-surge utilization.

    Formulas:
      - batches = ceil(N / k)
      - T_dataplane = batches * t_node_min
      - T_total = t_cp_min + T_dataplane
      - Surge nodes required for 100% online capacity (maxUnavailable=0): S = k
      - Zero-surge (maxSurge=0, maxUnavailable=k) post-drain utilization:
            u_after = u_avg * N / (N - k)
      - Extra compute overhead for surge upgrade: E_surge = k * (T_dataplane / 60) node-hours
    """
    rows: list[RollingUpgradeRow] = []
    for k in k_values:
        batches = math.ceil(n_nodes / k)
        dp_min = batches * t_node_min
        tot_min = t_cp_min + dp_min
        u70 = 0.70 * n_nodes / (n_nodes - k) * 100.0
        u78 = 0.78 * n_nodes / (n_nodes - k) * 100.0
        extra_nh = k * (dp_min / 60.0)
        rows.append(
            RollingUpgradeRow(
                k=k,
                concurrency_pct=round(k / n_nodes * 100.0, 2),
                batches=batches,
                dataplane_min=round(dp_min, 2),
                dataplane_hr=round(dp_min / 60.0, 2),
                total_min=round(tot_min, 2),
                total_hr=round(tot_min / 60.0, 2),
                surge_nodes=k,
                zero_surge_util_70=round(u70, 2),
                zero_surge_util_78=round(u78, 2),
                extra_surge_node_hr=round(extra_nh, 2),
            )
        )
    return rows


def blue_green_compute_comparison(
    n_nodes: int = 500,
    t_node_min: float = 8.0,
    k_inplace: int = 20,
    bg_nodepool_soak_hr: float = 4.0,
    bg_cluster_soak_hr: float = 48.0,
    node_hourly_usd: float = 0.192,  # Illustrative m6i.xlarge on-demand baseline
) -> dict[str, dict[str, float]]:
    """Compare temporary extra compute (node-hours and illustrative USD) across 3 upgrade paradigms."""
    dp_hr = math.ceil(n_nodes / k_inplace) * t_node_min / 60.0
    inplace_nh = k_inplace * dp_hr
    bg_np_nh = n_nodes * bg_nodepool_soak_hr
    bg_cl_nh = n_nodes * bg_cluster_soak_hr
    return {
        "in_place_surge_k20": {
            "peak_extra_nodes": float(k_inplace),
            "duration_hr": round(dp_hr, 2),
            "extra_node_hr": round(inplace_nh, 2),
            "extra_cost_usd": round(inplace_nh * node_hourly_usd, 2),
            "ratio_vs_inplace": 1.0,
        },
        "blue_green_nodepool_4h": {
            "peak_extra_nodes": float(n_nodes),
            "duration_hr": round(bg_nodepool_soak_hr, 2),
            "extra_node_hr": round(bg_np_nh, 2),
            "extra_cost_usd": round(bg_np_nh * node_hourly_usd, 2),
            "ratio_vs_inplace": round(bg_np_nh / inplace_nh, 1),
        },
        "blue_green_cluster_48h": {
            "peak_extra_nodes": float(n_nodes),
            "duration_hr": round(bg_cluster_soak_hr, 2),
            "extra_node_hr": round(bg_cl_nh, 2),
            "extra_cost_usd": round(bg_cl_nh * node_hourly_usd, 2),
            "ratio_vs_inplace": round(bg_cl_nh / inplace_nh, 1),
        },
    }


@dataclass(frozen=True)
class FleetWaveRegime:
    name: str
    prep_days: int
    exec_days: int
    soak_days: int
    freeze_rework_days: int
    total_days: int
    margin_vs_90d: int
    margin_vs_120d: int
    utilization_120d_pct: float


def fleet_wave_schedule(
    quarter_days: int = 90,
    release_cycle_days: int = 120,
) -> list[FleetWaveRegime]:
    """Calculate 10-cluster, 4-wave fleet upgrade calendar days and cadence margins.

    Wave breakdown (10 clusters total):
      - Wave 0 (Canary): 1 cluster
      - Wave 1 (Pre-prod / Staging): 2 clusters
      - Wave 2 (Non-critical / Regional Prod): 3 clusters
      - Wave 3 (Tier-0 Multi-region Prod): 4 clusters
    Cadence baselines:
      - 90-day quarterly target (1 upgrade per quarter)
      - 120-day upstream Kubernetes minor release cadence (3 releases/year)
    """
    configs = [
        # (name, prep, wave_execs, wave_soaks, freeze_or_rework)
        ("敏捷自动波次（GitOps + 自动化预检）", 5, (1, 1, 2, 2), (3, 3, 4, 5), 0),
        ("稳健生产波次（工作日执行 + 周末冻结）", 7, (1, 1, 2, 4), (5, 5, 7, 7), 6),
        ("保守人工波次（含 1 次 API/PDB 阻断返工）", 14, (2, 2, 4, 6), (7, 7, 10, 14), 14),
        ("拖延雪崩波次（2 次返工 + 21 天变更冻结）", 14, (2, 2, 4, 6), (7, 7, 10, 14), 49),
    ]
    out: list[FleetWaveRegime] = []
    for name, prep, execs, soaks, extra in configs:
        e_sum = sum(execs)
        s_sum = sum(soaks)
        total = prep + e_sum + s_sum + extra
        out.append(
            FleetWaveRegime(
                name=name,
                prep_days=prep,
                exec_days=e_sum,
                soak_days=s_sum,
                freeze_rework_days=extra,
                total_days=total,
                margin_vs_90d=quarter_days - total,
                margin_vs_120d=release_cycle_days - total,
                utilization_120d_pct=round(total / release_cycle_days * 100.0, 1),
            )
        )
    return out


def simulate_sliding_window(
    n_nodes: int,
    k: int,
    t_normal: float,
    t_bad: float,
    bad_positions: set[int],
) -> float:
    """Exact discrete-event simulation of k parallel drain slots (sliding window)."""
    slots = [0.0] * k
    heapq.heapify(slots)
    for idx in range(n_nodes):
        start = heapq.heappop(slots)
        dur = t_bad if idx in bad_positions else t_normal
        heapq.heappush(slots, start + dur)
    return max(slots)


@dataclass(frozen=True)
class PDBAmplificationRow:
    bad_nodes: int
    sliding_even_min: float
    sliding_tail_min: float
    barrier_min: float
    barrier_ratio: float
    eks_failstop_min: float
    eks_failstop_ratio: float
    unbounded_effective_k: int
    unbounded_remaining_factor: str


def pdb_deadlock_amplification(
    n_nodes: int = 500,
    k: int = 10,
    t_node_min: float = 8.0,
    gke_timeout_min: float = 60.0,
    eks_interrupt_penalty_min: float = 50.0,  # 15 min timeout + 30 min triage/fix + 5 min re-entry
    bad_counts: tuple[int, ...] = (0, 1, 3, 5, 8, 9, 10),
) -> list[PDBAmplificationRow]:
    """Quantify upgrade queue amplification under misconfigured/deadlocked PDB nodes.

    Four real-world failure modes on a 500-node, k=10 rolling upgrade (baseline 400.0 min):
      1. Sliding window + 60-min timeout (GKE forced eviction):
         - evenly spread bad nodes vs tail-concentrated bad nodes.
      2. Batch barrier + 60-min timeout:
         - each batch containing >=1 bad node stalls all k slots for 60 min (+52 min/batch).
      3. EKS Managed Node Group fail-stop:
         - 15-min drain timeout raises PodEvictionFailure, aborting update; each distinct bad node
           encounter adds 50 min (15m timeout + 30m manual PDB remediation + 5m update restart).
      4. Unbounded drain slot lockup (manual kubectl drain without timeout):
         - m permanent deadlocked nodes reduce effective concurrency from k to k - m,
           amplifying remaining node drain time by k / (k - m) until full deadlock at m >= k.
    """
    baseline = math.ceil(n_nodes / k) * t_node_min  # 400.0 min
    rows: list[PDBAmplificationRow] = []
    for m in bad_counts:
        # Evenly spread positions across [0, n_nodes)
        if m == 0:
            even_pos: set[int] = set()
            tail_pos: set[int] = set()
        else:
            step = n_nodes // m
            even_pos = {i * step for i in range(m)}
            tail_pos = {n_nodes - 1 - i for i in range(m)}
        sl_even = simulate_sliding_window(n_nodes, k, t_node_min, gke_timeout_min, even_pos)
        sl_tail = simulate_sliding_window(n_nodes, k, t_node_min, gke_timeout_min, tail_pos)

        # Worst-case distinct batches impacted (m <= 50 batches)
        barrier = baseline + m * (gke_timeout_min - t_node_min)
        eks_fs = baseline + m * eks_interrupt_penalty_min
        eff_k = max(0, k - m)
        factor = f"{k / eff_k:.2f}x" if eff_k > 0 else "INF (死锁)"

        rows.append(
            PDBAmplificationRow(
                bad_nodes=m,
                sliding_even_min=round(sl_even, 1),
                sliding_tail_min=round(sl_tail, 1),
                barrier_min=round(barrier, 1),
                barrier_ratio=round(barrier / baseline, 2),
                eks_failstop_min=round(eks_fs, 1),
                eks_failstop_ratio=round(eks_fs / baseline, 2),
                unbounded_effective_k=eff_k,
                unbounded_remaining_factor=factor,
            )
        )
    return rows


if __name__ == "__main__":
    print("=== 1. Extended Support Control-Plane Cost (EKS / GKE: $0.10 -> $0.60/hr) ===")
    for r in extended_support_cost():
        print(
            f"  clusters={r.clusters:3d} | std={r.std_monthly_usd:8.2f}/mo ({r.std_annual_usd:9.2f}/yr) "
            f"| ext={r.ext_monthly_usd:9.2f}/mo ({r.ext_annual_usd:10.2f}/yr) "
            f"| surcharge=+{r.surcharge_monthly_usd:8.2f}/mo (+{r.surcharge_annual_usd:9.2f}/yr)"
        )

    print("\n=== 2. 500-Node Rolling Upgrade Duration & Surge Buffer (t_node=8m, t_cp=25m) ===")
    for r in rolling_upgrade_model():
        print(
            f"  k={r.k:2d} ({r.concurrency_pct:5.2f}%) | batches={r.batches:3d} "
            f"| dp={r.dataplane_min:6.1f}m ({r.dataplane_hr:5.2f}h) "
            f"| total={r.total_min:6.1f}m ({r.total_hr:5.2f}h) "
            f"| surge={r.surge_nodes:2d} | u_after(70%)={r.zero_surge_util_70:5.2f}% "
            f"| u_after(78%)={r.zero_surge_util_78:5.2f}% | extra_nh={r.extra_surge_node_hr:6.2f}"
        )

    print("\n=== 3. In-Place Surge vs Blue-Green Node Pool vs Blue-Green Cluster (500 nodes) ===")
    for k, v in blue_green_compute_comparison().items():
        print(f"  {k:24s} | {v}")

    print("\n=== 4. 10-Cluster 4-Wave Fleet Upgrade Calendar & Margins ===")
    for r in fleet_wave_schedule():
        print(
            f"  {r.name} | prep={r.prep_days}d exec={r.exec_days}d soak={r.soak_days}d "
            f"extra={r.freeze_rework_days}d => total={r.total_days}d "
            f"| margin_90d={r.margin_vs_90d:+3d}d | margin_120d={r.margin_vs_120d:+3d}d "
            f"| cycle_util={r.utilization_120d_pct:5.1f}%"
        )

    print("\n=== 5. PDB Deadlock Queue Amplification (500 nodes, k=10, baseline=400.0m / 6.67h) ===")
    for r in pdb_deadlock_amplification():
        print(
            f"  bad={r.bad_nodes:2d} | slide_even={r.sliding_even_min:5.1f}m "
            f"| slide_tail={r.sliding_tail_min:5.1f}m "
            f"| barrier={r.barrier_min:5.1f}m ({r.barrier_ratio:4.2f}x) "
            f"| eks_failstop={r.eks_failstop_min:5.1f}m ({r.eks_failstop_ratio:4.2f}x) "
            f"| unbounded_eff_k={r.unbounded_effective_k:2d} ({r.unbounded_remaining_factor})"
        )
