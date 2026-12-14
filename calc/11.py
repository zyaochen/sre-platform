#!/usr/bin/env python3
"""Reproducible arithmetic for PLT-11: Multi-Tenancy Isolation & Noisy Neighbors.

Three self-contained models using Python standard library only:
1. apf_seat_allocation_and_latency: Kubernetes APF (flowcontrol.apiserver.k8s.io/v1)
   seat allocation, borrowing/lending rebalancing (10s period), worst-case latency
   under tenant LIST storms, and shuffle sharding collision probability.
   Source formulas: staging/src/k8s.io/apiserver/pkg/util/flowcontrol/apf_controller.go
   and bootstrap/default.go (ServerCL = 400 + 200 = 600 seats).
2. memory_overcommit_oom_model: Node memory overcommit (Limits/Allocatable = 1.0..2.0)
   OOM eviction probability and expected monthly eviction events under independent P95
   bursts (exact Binomial) and correlated bursts (exact Beta-Binomial), plus
   ephemeral-storage log exhaustion time and node-loss cascade.
3. tenancy_isolation_tco_comparison: Monthly TCO, fragmentation overhead, and blast
   radius comparison across 4 isolation tiers (Shared Namespace, Dedicated Node Pools,
   vCluster Virtual Control Plane, Dedicated Clusters) for 10 tenants and scale sweep.
   Control plane fees anchored to AWS EKS / GKE standard ($0.10/hr) and extended ($0.60/hr).
"""

import math
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple


# ---------------------------------------------------------------------------
# Model 1: APF Seat Allocation, Borrowing Limit & Worst-Case Latency
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class PriorityLevelSpec:
    name: str
    shares: int
    lendable_pct: int
    borrowing_limit_pct: Optional[int]  # None means unbounded (borrowingCL = ServerCL)
    queues: int
    hand_size: int
    queue_len: int


def compute_apf_table(
    levels: List[PriorityLevelSpec], server_cl: int = 600
) -> List[Dict[str, object]]:
    """Compute NominalCL, LendableCL, minCL, BorrowingCL, maxCL per K8s apf_controller.go.

    Exact upstream formulas:
      NominalCL   = ceil(ServerCL * NCS / sum(NCS))
      LendableCL  = round(NominalCL * lendablePercent / 100)
      minCL       = NominalCL - LendableCL
      BorrowingCL = round(NominalCL * borrowingLimitPercent / 100) if set else ServerCL
      maxCL       = NominalCL + BorrowingCL
    """
    share_sum = sum(lv.shares for lv in levels)
    rows = []
    for lv in levels:
        nominal = 0 if lv.shares == 0 else math.ceil(server_cl * lv.shares / share_sum)
        lendable = int(math.floor(nominal * lv.lendable_pct / 100.0 + 0.5))
        min_cl = nominal - lendable
        if lv.borrowing_limit_pct is None:
            borrowing = server_cl
        else:
            borrowing = int(math.floor(nominal * lv.borrowing_limit_pct / 100.0 + 0.5))
        max_cl = nominal + borrowing
        rows.append(
            {
                "name": lv.name,
                "shares": lv.shares,
                "lendable_pct": lv.lendable_pct,
                "borrowing_limit_pct": lv.borrowing_limit_pct,
                "nominal_cl": nominal,
                "lendable_cl": lendable,
                "min_cl": min_cl,
                "borrowing_cl": borrowing,
                "max_cl": max_cl,
                "queues": lv.queues,
                "hand_size": lv.hand_size,
                "queue_len": lv.queue_len,
            }
        )
    return rows


def worst_case_burst_latency(
    nominal_cl: int,
    lent_seats: int,
    burst_seat_seconds: float,
    rebalance_period_s: float = 10.0,
) -> Tuple[float, float, float]:
    """Compute tail completion latency for a sudden burst while seats are lent out.

    During [0, rebalance_period_s], only `avail_cl = nominal_cl - lent_seats` seats are
    immediately available; after `rebalance_period_s` (10s APF adjustment period), lent
    seats return and concurrency restores to `nominal_cl`.
    Returns: (baseline_tail_s, degraded_tail_s, added_delay_s).
    """
    baseline_tail_s = burst_seat_seconds / nominal_cl
    avail_cl = max(1, nominal_cl - lent_seats)
    work_in_rebalance = avail_cl * rebalance_period_s
    if burst_seat_seconds <= work_in_rebalance:
        degraded_tail_s = burst_seat_seconds / avail_cl
    else:
        rem_work = burst_seat_seconds - work_in_rebalance
        degraded_tail_s = rebalance_period_s + rem_work / nominal_cl
    return baseline_tail_s, degraded_tail_s, degraded_tail_s - baseline_tail_s


def shuffle_sharding_collision(
    queues: int, hand_size: int, noisy_tenants: int = 1
) -> Tuple[float, float]:
    """Exact Shuffle Sharding collision probability via DP over union of k random h-subsets."""
    total_hands = math.comb(queues, hand_size)
    if noisy_tenants == 1:
        p_full = 1.0 / total_hands
        p_any = 1.0 - math.comb(queues - hand_size, hand_size) / total_hands
        return p_full, p_any

    dist = {0: 1.0}
    for _ in range(noisy_tenants):
        nxt: Dict[int, float] = {}
        for u, prob in dist.items():
            j_min = max(0, hand_size - (queues - u))
            j_max = min(hand_size, u)
            for j in range(j_min, j_max + 1):
                ways = math.comb(u, j) * math.comb(queues - u, hand_size - j)
                new_u = u + (hand_size - j)
                nxt[new_u] = nxt.get(new_u, 0.0) + prob * (ways / total_hands)
        dist = nxt

    p_full = 0.0
    p_any = 0.0
    for u, prob in dist.items():
        if u >= hand_size:
            p_full += prob * (math.comb(u, hand_size) / total_hands)
        p_zero = (math.comb(queues - u, hand_size) / total_hands) if (queues - u >= hand_size) else 0.0
        p_any += prob * (1.0 - p_zero)
    return p_full, p_any


def apf_seat_allocation_and_latency() -> Dict[str, object]:
    """Run APF default vs hardened multi-tenant models at ServerCL = 600."""
    server_cl = 600
    default_levels = [
        PriorityLevelSpec("exempt", 0, 0, None, 0, 0, 0),
        PriorityLevelSpec("node-high", 40, 25, None, 64, 6, 50),
        PriorityLevelSpec("system", 30, 33, None, 64, 6, 50),
        PriorityLevelSpec("leader-election", 10, 0, None, 16, 4, 50),
        PriorityLevelSpec("workload-high", 40, 50, None, 128, 6, 50),
        PriorityLevelSpec("workload-low", 100, 90, None, 128, 6, 50),
        PriorityLevelSpec("global-default", 20, 50, None, 128, 6, 50),
        PriorityLevelSpec("catch-all", 5, 0, None, 0, 0, 0),
    ]
    default_tbl = compute_apf_table(default_levels, server_cl)
    default_other_lendable = sum(
        r["lendable_cl"] for r in default_tbl if r["name"] != "workload-low"
    )
    wl_low = next(r for r in default_tbl if r["name"] == "workload-low")
    default_wl_effective_max = wl_low["nominal_cl"] + default_other_lendable

    hardened_levels = [
        PriorityLevelSpec("exempt", 0, 0, None, 0, 0, 0),
        PriorityLevelSpec("node-high", 40, 0, None, 64, 6, 50),
        PriorityLevelSpec("system", 30, 0, None, 64, 6, 50),
        PriorityLevelSpec("leader-election", 10, 0, None, 16, 4, 50),
        PriorityLevelSpec("workload-high", 40, 25, None, 128, 6, 50),
        PriorityLevelSpec("workload-low", 40, 50, None, 128, 6, 50),
        PriorityLevelSpec("tenant-standard", 60, 50, 25, 128, 6, 50),
        PriorityLevelSpec("global-default", 20, 50, None, 128, 6, 50),
        PriorityLevelSpec("catch-all", 5, 0, None, 0, 0, 0),
    ]
    hardened_tbl = compute_apf_table(hardened_levels, server_cl)

    # Burst scenario (illustrative):
    # - node-high burst: 1,200 node status/lease updates @ 0.50 s = 600 seat-seconds
    # - system burst:    900 kubelet/system sync calls @ 0.50 s = 450 seat-seconds
    # - workload-high:   1,200 controller reconcile calls @ 0.50 s = 600 seat-seconds
    # - single noisy tenant max queue backlog in tenant-standard:
    #   6 queues * 50 queued LISTs = 300 LISTs @ 10 seats * 1.5 s = 4,500 seat-seconds
    sweep = []
    tenant_nom = next(r["nominal_cl"] for r in hardened_tbl if r["name"] == "tenant-standard")  # 147
    for blp in [0, 25, 50, 100, None]:
        borrow_cap = (
            server_cl
            if blp is None
            else int(math.floor(tenant_nom * blp / 100.0 + 0.5))
        )
        # Hardened policy (node-high/system lendablePercent=0; non-tenant lendable pool = 99)
        borrowed_hard = min(borrow_cap, 99)
        wh_lent_hard = round(borrowed_hard * (25 / 99.0))
        wh_base, wh_deg, wh_add = worst_case_burst_latency(
            nominal_cl=98, lent_seats=wh_lent_hard, burst_seat_seconds=600.0
        )
        # Unhardened lending (node-high=25, system=24 also lendable; total pool = 148)
        borrowed_unhard = min(borrow_cap, 148)
        nh_lent_unhard = round(borrowed_unhard * (25 / 148.0))
        sys_lent_unhard = round(borrowed_unhard * (24 / 148.0))
        nh_base, nh_deg, nh_add = worst_case_burst_latency(
            nominal_cl=98, lent_seats=nh_lent_unhard, burst_seat_seconds=600.0
        )
        sys_base, sys_deg, sys_add = worst_case_burst_latency(
            nominal_cl=74, lent_seats=sys_lent_unhard, burst_seat_seconds=450.0
        )
        eff_tenant_cl = tenant_nom + borrowed_hard
        noisy_drain_s = (300 * 10 * 1.5) / eff_tenant_cl
        sweep.append(
            {
                "borrowing_limit_pct": "无上限(nil)" if blp is None else f"{blp}%",
                "borrow_cap": borrow_cap,
                "borrowed_hard": borrowed_hard,
                "eff_tenant_cl_hard": eff_tenant_cl,
                "wh_lent_hard": wh_lent_hard,
                "wh_base_s": round(wh_base, 2),
                "wh_tail_s": round(wh_deg, 2),
                "wh_added_s": round(wh_add, 2),
                "nh_lent_unhard": nh_lent_unhard,
                "nh_base_s": round(nh_base, 2),
                "nh_tail_s": round(nh_deg, 2),
                "nh_added_s": round(nh_add, 2),
                "sys_lent_unhard": sys_lent_unhard,
                "sys_base_s": round(sys_base, 2),
                "sys_tail_s": round(sys_deg, 2),
                "sys_added_s": round(sys_add, 2),
                "noisy_drain_s": round(noisy_drain_s, 1),
            }
        )

    ss_rows = []
    for q, h in [(16, 4), (64, 6), (128, 6), (128, 8)]:
        p1_full, p1_any = shuffle_sharding_collision(q, h, 1)
        p3_full, _ = shuffle_sharding_collision(q, h, 3)
        p5_full, _ = shuffle_sharding_collision(q, h, 5)
        ss_rows.append(
            {
                "Q": q,
                "h": h,
                "hands": math.comb(q, h),
                "p1_full": p1_full,
                "p1_any": p1_any,
                "p3_full": p3_full,
                "p5_full": p5_full,
            }
        )

    return {
        "server_cl": server_cl,
        "default_table": default_tbl,
        "default_other_lendable": default_other_lendable,
        "default_wl_effective_max": default_wl_effective_max,
        "hardened_table": hardened_tbl,
        "borrowing_sweep": sweep,
        "shuffle_sharding": ss_rows,
    }


# ---------------------------------------------------------------------------
# Model 2: Node Memory Overcommit OOM Eviction Probability & Ephemeral Storage
# ---------------------------------------------------------------------------

def binom_tail(n: int, k_min: int, p: float) -> float:
    """Exact P(X >= k_min) for X ~ Binomial(n, p)."""
    if k_min <= 0:
        return 1.0
    if k_min > n:
        return 0.0
    return sum(
        math.comb(n, k) * (p**k) * ((1.0 - p) ** (n - k)) for k in range(k_min, n + 1)
    )


def beta_binom_tail(n: int, k_min: int, p: float, rho: float) -> float:
    """Exact P(X >= k_min) for X ~ Beta-Binomial(n, alpha, beta) with mean p and corr rho."""
    if rho <= 0.0:
        return binom_tail(n, k_min, p)
    if k_min <= 0:
        return 1.0
    if k_min > n:
        return 0.0
    m = (1.0 - rho) / rho
    a = p * m
    b = (1.0 - p) * m
    total = 0.0
    log_b_ab = math.lgamma(a) + math.lgamma(b) - math.lgamma(a + b)
    for k in range(k_min, n + 1):
        log_comb = math.lgamma(n + 1) - math.lgamma(k + 1) - math.lgamma(n - k + 1)
        log_b_num = math.lgamma(k + a) + math.lgamma(n - k + b) - math.lgamma(a + b + n)
        total += math.exp(log_comb + log_b_num - log_b_ab)
    return min(1.0, total)


def memory_overcommit_oom_model() -> Dict[str, object]:
    """Compute node OOM eviction probability and monthly expected count for R_oc = 1.0..2.0."""
    alloc_gib = 64.0
    evict_trigger_gib = 64.0 - (100.0 / 1024.0)  # 63.90234375 GiB (memory.available < 100Mi)
    n_pods = 20
    req_gib = 2.56  # sum(Requests) = 51.20 GiB (80% of 64 GiB)
    base_used_gib = n_pods * req_gib
    headroom_gib = evict_trigger_gib - base_used_gib  # 12.7023 GiB
    p_burst = 0.05
    n_nodes = 30
    windows_per_month = 24 * 30  # 720
    node_windows = n_nodes * windows_per_month  # 21,600

    rows = []
    for ratio in [1.0, 1.25, 1.5, 1.75, 2.0]:
        total_limits_gib = alloc_gib * ratio
        pod_limit_gib = total_limits_gib / n_pods
        delta_gib = pod_limit_gib - req_gib
        limit_req_ratio = pod_limit_gib / req_gib
        if delta_gib <= 0 or base_used_gib + n_pods * delta_gib <= evict_trigger_gib:
            k_star = n_pods + 1
        else:
            k_star = math.ceil(headroom_gib / delta_gib)

        p_ind_win = binom_tail(n_pods, k_star, p_burst)
        p_ind_month = 1.0 - (1.0 - p_ind_win) ** node_windows
        exp_ind_month = node_windows * p_ind_win

        p_corr15_win = beta_binom_tail(n_pods, k_star, p_burst, rho=0.15)
        p_corr15_month = 1.0 - (1.0 - p_corr15_win) ** node_windows
        exp_corr15_month = node_windows * p_corr15_win

        p_corr30_win = beta_binom_tail(n_pods, k_star, p_burst, rho=0.30)
        p_corr30_month = 1.0 - (1.0 - p_corr30_win) ** node_windows
        exp_corr30_month = node_windows * p_corr30_win

        rows.append(
            {
                "overcommit_ratio": ratio,
                "total_limits_gib": round(total_limits_gib, 1),
                "pod_limit_gib": round(pod_limit_gib, 2),
                "limit_req_ratio": round(limit_req_ratio, 2),
                "delta_gib": round(delta_gib, 2),
                "k_star": k_star,
                "p_ind_win": p_ind_win,
                "p_ind_month": p_ind_month,
                "exp_ind_month": exp_ind_month,
                "p_corr15_win": p_corr15_win,
                "p_corr15_month": p_corr15_month,
                "exp_corr15_month": exp_corr15_month,
                "p_corr30_win": p_corr30_win,
                "p_corr30_month": p_corr30_month,
                "exp_corr30_month": exp_corr30_month,
            }
        )

    ephem_disk_gib = 200.0
    ephem_base_used_gib = 100.0
    ephem_evict_free_gib = 0.10 * ephem_disk_gib  # 20 GiB
    ephem_runway_gib = ephem_disk_gib - ephem_base_used_gib - ephem_evict_free_gib  # 80 GiB
    log_rate_mibs = 25.0
    t_disk_pressure_min = ((ephem_runway_gib * 1024.0) / log_rate_mibs) / 60.0  # 54.61 min

    cascade_rows = []
    total_req_cluster = n_nodes * base_used_gib  # 1,536 GiB
    for failed_nodes in [0, 1, 2, 4, 6]:
        surviving = n_nodes - failed_nodes
        new_commit_pct = (total_req_cluster / (surviving * alloc_gib)) * 100.0
        new_headroom_gib = evict_trigger_gib - (total_req_cluster / surviving)
        cascade_rows.append(
            {
                "failed_nodes": failed_nodes,
                "surviving_nodes": surviving,
                "commit_pct": round(new_commit_pct, 2),
                "headroom_gib": round(new_headroom_gib, 2),
            }
        )

    return {
        "alloc_gib": alloc_gib,
        "evict_trigger_gib": round(evict_trigger_gib, 2),
        "n_pods": n_pods,
        "req_gib": req_gib,
        "base_used_gib": base_used_gib,
        "headroom_gib": round(headroom_gib, 2),
        "node_windows": node_windows,
        "rows": rows,
        "ephem_runway_gib": ephem_runway_gib,
        "log_rate_mibs": log_rate_mibs,
        "t_disk_pressure_min": round(t_disk_pressure_min, 2),
        "cascade_rows": cascade_rows,
    }


# ---------------------------------------------------------------------------
# Model 3: Multi-Tenancy Isolation Tiers TCO & Control Plane Cost Model
# ---------------------------------------------------------------------------

def tenancy_isolation_tco_comparison() -> Dict[str, object]:
    """Compare 10 tenants across 4 isolation tiers + tenant-size inflection sweep."""
    hours = 730.0
    cp_std_month = 0.10 * hours  # $73.00 (AWS EKS / GKE Standard)
    cp_ext_month = 0.60 * hours  # $438.00 (AWS EKS / GKE Extended)
    node_month = 0.384 * hours   # $280.32 (illustrative 8 vCPU / 32 GiB node)
    net_per_cluster = 65.0       # illustrative NAT GW + Ingress LB fixed overhead

    usable_cpu = 7.5
    usable_mem = 30.0
    sys_cpu = 4.0
    sys_mem = 12.0
    vc_cpu = 1.0
    vc_mem = 2.5

    def calc_tiers(n_tenants: int, t_cpu: float, t_mem: float) -> List[Dict[str, object]]:
        l1_nodes = max(
            math.ceil((n_tenants * t_cpu + sys_cpu) / usable_cpu),
            math.ceil((n_tenants * t_mem + sys_mem) / usable_mem),
        ) + 2
        l1_total_std = cp_std_month + net_per_cluster + l1_nodes * node_month
        l1_total_ext = cp_ext_month + net_per_cluster + l1_nodes * node_month

        per_pool_nodes = max(math.ceil(t_cpu / usable_cpu), math.ceil(t_mem / usable_mem)) + 1
        sys_pool_nodes = max(2, math.ceil(sys_cpu / usable_cpu) + 1)
        l2_nodes = n_tenants * per_pool_nodes + sys_pool_nodes
        l2_total_std = cp_std_month + net_per_cluster + l2_nodes * node_month
        l2_total_ext = cp_ext_month + net_per_cluster + l2_nodes * node_month

        l3a_nodes = max(
            math.ceil((n_tenants * (t_cpu + vc_cpu) + sys_cpu) / usable_cpu),
            math.ceil((n_tenants * (t_mem + vc_mem) + sys_mem) / usable_mem),
        ) + 2
        l3a_total_std = cp_std_month + net_per_cluster + l3a_nodes * node_month
        l3a_total_ext = cp_ext_month + net_per_cluster + l3a_nodes * node_month

        vc_host_nodes = max(
            2,
            math.ceil((n_tenants * vc_cpu + sys_cpu) / usable_cpu) + 1,
            math.ceil((n_tenants * vc_mem + sys_mem) / usable_mem) + 1,
        )
        l3b_nodes = n_tenants * per_pool_nodes + vc_host_nodes
        l3b_total_std = cp_std_month + net_per_cluster + l3b_nodes * node_month
        l3b_total_ext = cp_ext_month + net_per_cluster + l3b_nodes * node_month

        per_cluster_nodes = (
            max(
                math.ceil((t_cpu + sys_cpu) / usable_cpu),
                math.ceil((t_mem + sys_mem) / usable_mem),
            )
            + 1
        )
        l4_nodes = n_tenants * per_cluster_nodes
        l4_cp_std = n_tenants * cp_std_month
        l4_cp_ext = n_tenants * cp_ext_month
        l4_net = n_tenants * net_per_cluster
        l4_total_std = l4_cp_std + l4_net + l4_nodes * node_month
        l4_total_ext = l4_cp_ext + l4_net + l4_nodes * node_month

        raw = [
            ("L1 共享大集群 (Namespace+APF)", l1_nodes, cp_std_month, cp_ext_month, net_per_cluster, l1_nodes * node_month, l1_total_std, l1_total_ext),
            ("L2 共享控制面 + 独立节点池", l2_nodes, cp_std_month, cp_ext_month, net_per_cluster, l2_nodes * node_month, l2_total_std, l2_total_ext),
            ("L3a 虚拟控制面 vCluster (共享节点)", l3a_nodes, cp_std_month, cp_ext_month, net_per_cluster, l3a_nodes * node_month, l3a_total_std, l3a_total_ext),
            ("L3b 虚拟控制面 vCluster (独立节点池)", l3b_nodes, cp_std_month, cp_ext_month, net_per_cluster, l3b_nodes * node_month, l3b_total_std, l3b_total_ext),
            ("L4 硬隔离独立集群 (10 集群)", l4_nodes, l4_cp_std, l4_cp_ext, l4_net, l4_nodes * node_month, l4_total_std, l4_total_ext),
        ]
        out = []
        for name, nodes, cp_s, cp_e, net, comp, tot_s, tot_e in raw:
            out.append(
                {
                    "tier": name,
                    "nodes": nodes,
                    "cp_std": round(cp_s, 2),
                    "cp_ext": round(cp_e, 2),
                    "net": round(net, 2),
                    "compute": round(comp, 2),
                    "total_std": round(tot_s, 2),
                    "total_ext": round(tot_e, 2),
                    "premium_std_pct": round((tot_s / l1_total_std - 1.0) * 100.0, 2),
                    "premium_ext_pct": round((tot_e / l1_total_ext - 1.0) * 100.0, 2),
                }
            )
        return out

    baseline_10 = calc_tiers(10, 24.0, 96.0)
    size_sweep = []
    for t_cpu in [6.0, 12.0, 24.0, 48.0, 96.0, 144.0]:
        t_mem = t_cpu * 4.0
        tiers = calc_tiers(10, t_cpu, t_mem)
        size_sweep.append(
            {
                "tenant_cpu": int(t_cpu),
                "tenant_mem": int(t_mem),
                "l1_std": tiers[0]["total_std"],
                "l3a_std": tiers[2]["total_std"],
                "l4_std": tiers[4]["total_std"],
                "l3a_premium_pct": tiers[2]["premium_std_pct"],
                "l4_premium_pct": tiers[4]["premium_std_pct"],
                "l4_ext_premium_pct": tiers[4]["premium_ext_pct"],
            }
        )

    return {
        "cp_std_month": cp_std_month,
        "cp_ext_month": cp_ext_month,
        "node_month": node_month,
        "baseline_10": baseline_10,
        "size_sweep": size_sweep,
    }


if __name__ == "__main__":
    print("=== MODEL 1: APF SEAT ALLOCATION (ServerCL = 600) ===")
    m1 = apf_seat_allocation_and_latency()
    for r in m1["default_table"]:
        print(
            f"[DEF] {r['name']:16s} shares={r['shares']:3d} lend%={r['lendable_pct']:2d} "
            f"NominalCL={r['nominal_cl']:3d} LendableCL={r['lendable_cl']:3d} minCL={r['min_cl']:3d}"
        )
    print(
        f"Default non-workload-low lendable = {m1['default_other_lendable']} seats; "
        f"workload-low max = {m1['default_wl_effective_max']} / {m1['server_cl']} "
        f"({m1['default_wl_effective_max']/m1['server_cl']*100:.1f}%)"
    )
    for r in m1["hardened_table"]:
        print(
            f"[HRD] {r['name']:16s} shares={r['shares']:3d} lend%={r['lendable_pct']:2d} "
            f"borrow%={str(r['borrowing_limit_pct']):4s} NominalCL={r['nominal_cl']:3d} "
            f"LendableCL={r['lendable_cl']:3d} minCL={r['min_cl']:3d} maxCL={r['max_cl']:3d}"
        )
    print("\n-- Borrowing Limit Sweep on tenant-standard (NominalCL=147) --")
    for s in m1["borrowing_sweep"]:
        print(
            f"borrow={s['borrowing_limit_pct']:10s} cap={s['borrow_cap']:3d} "
            f"hard_brw={s['borrowed_hard']:2d} eff_cl={s['eff_tenant_cl_hard']:3d} "
            f"wh_lent={s['wh_lent_hard']:2d} wh_tail={s['wh_tail_s']:4.2f}s (+{s['wh_added_s']:4.2f}s) | "
            f"unhard: nh_lent={s['nh_lent_unhard']:2d} nh_tail={s['nh_tail_s']:4.2f}s (+{s['nh_added_s']:4.2f}s) "
            f"sys_lent={s['sys_lent_unhard']:2d} sys_tail={s['sys_tail_s']:4.2f}s (+{s['sys_added_s']:4.2f}s) | "
            f"drain={s['noisy_drain_s']:4.1f}s"
        )
    print("\n-- Shuffle Sharding Collision --")
    for s in m1["shuffle_sharding"]:
        print(
            f"Q={s['Q']:3d} h={s['h']} hands={s['hands']:14,d} "
            f"1-noisy(full={s['p1_full']:.3e}, any={s['p1_any']*100:.2f}%) "
            f"3-noisy(full={s['p3_full']:.3e}) 5-noisy(full={s['p5_full']:.3e})"
        )

    print("\n=== MODEL 2: NODE MEMORY OVERCOMMIT & OOM EVICTION ===")
    m2 = memory_overcommit_oom_model()
    for r in m2["rows"]:
        print(
            f"R_oc={r['overcommit_ratio']:.2f} LimTot={r['total_limits_gib']:5.1f}G "
            f"PodLim={r['pod_limit_gib']:4.2f}G Lim/Req={r['limit_req_ratio']:.2f} k*={r['k_star']:2d} | "
            f"ind(win={r['p_ind_win']:.3e}, mo={r['p_ind_month']*100:6.2f}%, E={r['exp_ind_month']:7.2f}) | "
            f"r15(win={r['p_corr15_win']:.3e}, mo={r['p_corr15_month']*100:6.2f}%, E={r['exp_corr15_month']:7.1f}) | "
            f"r30(win={r['p_corr30_win']:.3e}, mo={r['p_corr30_month']*100:6.2f}%, E={r['exp_corr30_month']:7.1f})"
        )
    print(f"Ephemeral: {m2['ephem_runway_gib']} GiB @ {m2['log_rate_mibs']} MiB/s -> {m2['t_disk_pressure_min']} min")
    for c in m2["cascade_rows"]:
        print(f"Failed={c['failed_nodes']} Surviving={c['surviving_nodes']:2d} Commit={c['commit_pct']:6.2f}% Headroom={c['headroom_gib']:5.2f} GiB")

    print("\n=== MODEL 3: MULTI-TENANCY ISOLATION TCO ===")
    m3 = tenancy_isolation_tco_comparison()
    for t in m3["baseline_10"]:
        print(
            f"{t['tier']:36s} nodes={t['nodes']:2d} CP_std=${t['cp_std']:6.2f} "
            f"Net=${t['net']:6.2f} Comp=${t['compute']:8.2f} "
            f"Tot_std=${t['total_std']:8.2f} (+{t['premium_std_pct']:5.2f}%) "
            f"Tot_ext=${t['total_ext']:8.2f} (+{t['premium_ext_pct']:5.2f}%)"
        )
    for s in m3["size_sweep"]:
        print(
            f"PerTenant={s['tenant_cpu']:3d}vCPU/{s['tenant_mem']:3d}GiB | "
            f"L1=${s['l1_std']:9.2f} L3a=${s['l3a_std']:9.2f} (+{s['l3a_premium_pct']:5.2f}%) "
            f"L4=${s['l4_std']:9.2f} (+{s['l4_premium_pct']:5.2f}%, ext +{s['l4_ext_premium_pct']:5.2f}%)"
        )
