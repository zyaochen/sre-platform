#!/usr/bin/env python3
"""Reproducible arithmetic for PLT-24: Kubernetes Stateful Infrastructure Operations.

Models included (pure Python standard library):
  1. local_pv_rebuild_quorum_model()     -- Local NVMe PV replica rebuild window T_rebuild,
                                            foreground M/M/1 P99 latency multiplier under shared
                                            I/O bandwidth, and 3-replica vs 5-replica fleet annual
                                            Quorum Loss probability across 2 TB / 8 TB volumes and
                                            2% / 5% annual drive/node failure rates (plus Network
                                            Cloud Disk reattach baseline).
  2. statefulset_fencing_model()         -- NodeLost recovery timeline breakdown (default infinite
                                            Terminating stall vs DB lease primary failover vs
                                            fenced out-of-service taint recovery vs unsafe --force
                                            split-brain risk) and AZ-pinned PVC scheduling conflict.
  3. pdb_drain_deadlock_model()          -- 90-node / 30-cluster stateful node-pool upgrade:
                                            concurrent drain PDB collision probability across batch
                                            size K=1..9, degraded-cluster block probability, and
                                            Network Disk vs Local PV full-pool maintenance duration.
  4. operator_reconcile_blast_model()    -- 120-tenant DB Operator upgrade spec-hash drift storm:
                                            unconstrained global rollout (120 concurrent restarts &
                                            primary switchovers) vs 4-wave canary/pause gating
                                            (expected impacted clusters and API reconcile burst).
  5. snapshot_restore_rto_model()        -- 2 TB database CSI VolumeSnapshot + WAL PITR real RTO:
                                            metadata-only illusion (0.5 min) vs GP3 eager hydration,
                                            provisioned 1,000 MB/s pre-warm, cold lazy-load working-
                                            set fault-in penalty, and Fast Snapshot Restore (FSR).

All illustrative baseline parameters are explicitly labeled as illustrative (示意) in the text.
"""

import argparse
import json
import math
import sys


# ---------------------------------------------------------------------------
# Model 1: Local NVMe PV Rebuild Storm & Quorum Loss Probability
# ---------------------------------------------------------------------------


def _quorum_loss_given_one_down(replicas, lam_per_h, t_rebuild_h):
    """Conditional probability of losing Raft/Paxos quorum during a single rebuild window.

    An R-replica quorum tolerates f = (R - 1) // 2 simultaneous failures.
    With 1 replica already down (rebuilding), quorum is lost if >= f of the remaining
    (R - 1) healthy replicas fail independently within T_rebuild.
    """
    r = int(replicas)
    if r < 3 or r % 2 == 0:
        raise ValueError("replicas must be an odd integer >= 3")
    f_tol = (r - 1) // 2
    peers = r - 1
    q = 1.0 - math.exp(-float(lam_per_h) * float(t_rebuild_h))
    return sum(
        math.comb(peers, k) * (q**k) * ((1.0 - q) ** (peers - k))
        for k in range(f_tol, peers + 1)
    )


def local_pv_rebuild_quorum_model():
    """Compare Local NVMe PV rebuild windows, foreground tail latency, and Quorum Loss risk.

    Units: decimal 1 TB = 1,000 GB = 1,000,000 MB; 1 year = 8,760 hours.
    Fleet baseline (illustrative): 100 stateful clusters, 12 planned node replacements/yr/cluster
    (rolling OS/kernel/hardware maintenance on Local PV hosts).
    """
    hours_per_year = 8_760.0
    fleet_clusters = 100
    planned_maint_per_cluster_yr = 12.0

    # Part A: Disk size x replica count x AFR matrix at safe throttled rebuild 200 MB/s
    matrix_rows = []
    for disk_tb in [2.0, 8.0]:
        for bw_mbs in [200.0, 500.0]:
            t_reb_h = (disk_tb * 1_000_000.0 / bw_mbs) / 3_600.0
            for replicas in [3, 5]:
                for afr in [0.02, 0.05]:
                    lam_h = afr / hours_per_year
                    p_cond = _quorum_loss_given_one_down(replicas, lam_h, t_reb_h)
                    events_per_cluster_yr = replicas * afr + planned_maint_per_cluster_yr
                    fleet_events_yr = fleet_clusters * events_per_cluster_yr
                    p_fleet_yr = 1.0 - (1.0 - p_cond) ** fleet_events_yr
                    matrix_rows.append(
                        {
                            "disk_tb": disk_tb,
                            "bw_mbs": bw_mbs,
                            "t_rebuild_h": round(t_reb_h, 2),
                            "replicas": replicas,
                            "afr_pct": round(afr * 100.0, 1),
                            "p_ql_per_event": p_cond,
                            "p_ql_per_event_ppm": round(p_cond * 1e6, 3),
                            "fleet_events_yr": round(fleet_events_yr, 1),
                            "p_fleet_yr_pct": round(p_fleet_yr * 100.0, 4),
                        }
                    )

    # Part B: Disk-size sweep at 200 MB/s (1, 2, 4, 8, 16 TB) for Figure 03
    size_sweep = []
    for disk_tb in [1.0, 2.0, 4.0, 8.0, 16.0]:
        t_reb_h = (disk_tb * 1_000_000.0 / 200.0) / 3_600.0
        row = {"disk_tb": disk_tb, "t_rebuild_h": round(t_reb_h, 2)}
        for key, rep, afr in [
            ("r3_afr2_pct", 3, 0.02),
            ("r3_afr5_pct", 3, 0.05),
            ("r5_afr5_pct", 5, 0.05),
        ]:
            lam_h = afr / hours_per_year
            p_cond = _quorum_loss_given_one_down(rep, lam_h, t_reb_h)
            ev = fleet_clusters * (rep * afr + planned_maint_per_cluster_yr)
            row[key] = round((1.0 - (1.0 - p_cond) ** ev) * 100.0, 4)
        size_sweep.append(row)

    # Part C: Network Cloud Disk reattach baseline (45s CSI detach/attach + 30s WAL catchup = 75s)
    t_net_h = 75.0 / 3_600.0
    lam_5pct = 0.05 / hours_per_year
    p_cond_net = _quorum_loss_given_one_down(3, lam_5pct, t_net_h)
    ev_net = fleet_clusters * (3 * 0.05 + planned_maint_per_cluster_yr)
    p_fleet_net_pct = (1.0 - (1.0 - p_cond_net) ** ev_net) * 100.0

    # Part D: Rebuild speed vs Foreground P99 Latency (shared 2,000 MB/s NVMe/NIC pool,
    # foreground baseline rho_fg = 0.45, base P99 = 4.0 ms; M/M/1 response multiplier)
    pool_mbs = 2_000.0
    rho_fg = 0.45
    base_p99_ms = 4.0
    throttle_rows = []
    for bw_mbs in [200.0, 500.0, 800.0, 1_000.0, 1_500.0]:
        t_8tb_h = (8.0 * 1_000_000.0 / bw_mbs) / 3_600.0
        rho_tot = rho_fg + bw_mbs / pool_mbs
        if rho_tot >= 1.0:
            mult = None
            p99_ms = None
            saturated = True
        else:
            mult = (1.0 - rho_fg) / (1.0 - rho_tot)
            p99_ms = base_p99_ms * mult
            saturated = False
        throttle_rows.append(
            {
                "bw_mbs": bw_mbs,
                "t_rebuild_8tb_h": round(t_8tb_h, 2),
                "rho_tot": round(rho_tot, 3),
                "p99_mult": round(mult, 2) if mult is not None else None,
                "p99_ms": round(p99_ms, 2) if p99_ms is not None else None,
                "saturated": saturated,
            }
        )

    return {
        "fleet_clusters": fleet_clusters,
        "planned_maint_per_cluster_yr": planned_maint_per_cluster_yr,
        "matrix_rows": matrix_rows,
        "size_sweep": size_sweep,
        "network_disk_baseline": {
            "reattach_and_wal_s": 75.0,
            "t_rebuild_h": round(t_net_h, 4),
            "p_ql_per_event_ppm": round(p_cond_net * 1e6, 4),
            "p_fleet_yr_afr5_pct": round(p_fleet_net_pct, 4),
        },
        "throttle_rows": throttle_rows,
    }


# ---------------------------------------------------------------------------
# Model 2: StatefulSet NodeLost Timeline, Fencing & AZ-Pinned PVC Conflict
# ---------------------------------------------------------------------------


def statefulset_fencing_model():
    """Model NodeLost timeout chain, fencing RTO comparison, and AZ PVC lock-in."""
    node_monitor_grace_s = 40.0
    unreachable_toleration_s = 300.0
    eviction_mark_s = node_monitor_grace_s + unreachable_toleration_s  # 340 s

    # Path 1: DB/Operator internal lease failover (write availability restored, replica still degraded)
    db_lease_ttl_s = 30.0
    promote_s = 5.0
    primary_rto_s = db_lease_ttl_s + promote_s  # 35 s

    # Path 2: Verified Fencing + out-of-service taint (Network Disk reattach)
    alert_detect_s = 60.0
    oob_poweroff_verify_s = 120.0
    apply_taint_s = 10.0
    csi_reattach_s = 45.0
    pod_start_wal_s = 45.0
    fenced_full_recovery_s = (
        alert_detect_s
        + oob_poweroff_verify_s
        + apply_taint_s
        + csi_reattach_s
        + pod_start_wal_s
    )  # 280 s (4.67 min)

    # Path 3: Unsafe force-delete without fencing
    # Illustrative: 35% of NodeLost events are asymmetric network partitions where old host is alive
    p_asymmetric_partition = 0.35
    unsafe_recreate_s = 50.0

    # AZ-pinned PVC capacity math: 3 AZs, 10 nodes/AZ = 30 nodes.
    # If AZ-a nodes are at 100% Pod/Local-PV occupancy (0 spare nodes), losing 1 node in AZ-a
    # leaves 0 schedulable targets in AZ-a despite 6 spare nodes in AZ-b and AZ-c combined.
    return {
        "k8s_defaults": {
            "node_monitor_grace_s": node_monitor_grace_s,
            "unreachable_toleration_s": unreachable_toleration_s,
            "terminating_entered_at_s": eviction_mark_s,
            "without_fencing_recovery": "infinite (stuck in Terminating)",
        },
        "recovery_paths": [
            {
                "path": "默认无 Fencing（等待节点恢复）",
                "primary_write_rto_s": primary_rto_s,
                "full_redundancy_rto_s": None,
                "split_brain_risk_pct": 0.0,
                "note": "写服务 35 s 靠数据库租约切主恢复，但原 Pod 永久 Terminating，长期 2/3 裸奔",
            },
            {
                "path": "带外断电 Fencing + out-of-service Taint（云盘重挂）",
                "primary_write_rto_s": primary_rto_s,
                "full_redundancy_rto_s": fenced_full_recovery_s,
                "full_redundancy_rto_min": round(fenced_full_recovery_s / 60.0, 2),
                "split_brain_risk_pct": 0.0,
                "note": "确认物理/云 API 关机后打 Taint，280 s（4.67 min）安全恢复 3/3 冗余",
            },
            {
                "path": "未确认 Fencing 强行 --force --grace-period=0 删除",
                "primary_write_rto_s": primary_rto_s,
                "full_redundancy_rto_s": unsafe_recreate_s,
                "split_brain_risk_pct": round(p_asymmetric_partition * 100.0, 1),
                "note": "约 35% 节点失联属不对称网络分区，强删引发双 Pod 同时挂载或双主脑裂",
            },
        ],
    }


# ---------------------------------------------------------------------------
# Model 3: Node Drain, PDB & Local PV Three-Way Deadlock Arithmetic
# ---------------------------------------------------------------------------


def pdb_drain_deadlock_model():
    """Compute PDB collision probability and upgrade window on a 90-node stateful pool.

    Illustrative pool: N = 90 nodes (3 AZ x 30 nodes), M = 30 three-replica StatefulSet clusters
    (90 stateful pods total, 1 per node on average, each cluster spread across 3 distinct nodes).
    Draining K random nodes concurrently triggers a PDB deadlock on cluster i iff >= 2 of its
    3 replicas land in the K-node batch.
    """
    n_nodes = 90
    m_clusters = 30
    p_degraded_bg = 0.02  # 2% background probability a cluster is already 2/3 degraded

    # Probability >= 1 of 30 clusters is already at allowedDisruptions == 0
    p_any_degraded_stall = 1.0 - (1.0 - p_degraded_bg) ** m_clusters

    concurrency_rows = []
    for k in [1, 2, 3, 6, 9]:
        # Single 3-replica cluster has 0 or 1 replica in K-node batch -> no collision
        no_col_ways = math.comb(n_nodes - 3, k) + 3 * math.comb(n_nodes - 3, k - 1)
        total_ways = math.comb(n_nodes, k)
        p_col_single = 1.0 - (no_col_ways / total_ways)
        p_batch_lock = 1.0 - (1.0 - p_col_single) ** m_clusters
        batches = math.ceil(n_nodes / k)
        p_upgrade_any_lock = 1.0 - (1.0 - p_batch_lock) ** batches
        concurrency_rows.append(
            {
                "k_concurrent_nodes": k,
                "batches": batches,
                "single_cluster_collision_pct": round(p_col_single * 100.0, 4),
                "batch_deadlock_pct": round(p_batch_lock * 100.0, 2),
                "full_upgrade_deadlock_pct": round(p_upgrade_any_lock * 100.0, 2),
            }
        )

    # Topology-aware non-overlapping K=3 upgrade windows (30 batches):
    # Network Disk: stepdown 1m + CSI detach/attach 1m + WAL catchup 2m + verify 2m = 6 min/batch
    net_per_batch_min = 6.0
    net_total_min = 30 * net_per_batch_min  # 180 min (3.00 h)

    # Local PV (2 TB replica, host NIC / peer stream effective 333.33 MB/s -> 100 min/batch)
    # Must wait for full rebuild + quorum rejoin before next batch can touch peer replicas
    local_disk_tb = 2.0
    local_bw_mbs = 1_000.0 / 3.0  # 10 Gbps host NIC shared across 3 concurrent streams
    local_rebuild_min = (local_disk_tb * 1_000_000.0 / local_bw_mbs) / 60.0  # 100.0 min
    local_total_min = 30 * local_rebuild_min  # 3,000 min (50.00 h / 2.08 d)

    return {
        "n_nodes": n_nodes,
        "m_clusters": m_clusters,
        "p_degraded_bg_pct": round(p_degraded_bg * 100.0, 1),
        "p_any_degraded_stall_pct": round(p_any_degraded_stall * 100.0, 2),
        "concurrency_rows": concurrency_rows,
        "topology_aware_k3_upgrade": {
            "batches": 30,
            "network_disk_batch_min": net_per_batch_min,
            "network_disk_total_min": net_total_min,
            "network_disk_total_h": round(net_total_min / 60.0, 2),
            "local_pv_rebuild_mbs": round(local_bw_mbs, 2),
            "local_pv_batch_min": round(local_rebuild_min, 1),
            "local_pv_total_min": round(local_total_min, 1),
            "local_pv_total_h": round(local_total_min / 60.0, 2),
            "local_pv_total_days": round(local_total_min / 1_440.0, 2),
        },
    }


# ---------------------------------------------------------------------------
# Model 4: Stateful Operator Spec-Hash Drift Storm & Wave Gating
# ---------------------------------------------------------------------------


def operator_reconcile_blast_model():
    """Quantify blast radius & reconcile burst for a 120-tenant DB Operator upgrade.

    Illustrative fleet: 120 tenant clusters (3 replicas each = 360 Pods).
    Latent upgrade/CRD defect probability p_bad = 0.05 (5% per major Operator upgrade).
    Each rolling step emits 15 API server read/write requests within a 5 s burst window.
    Progressive 4-wave rollout: Canary=2, Wave1=10, Wave2=36, Wave3=72 (total 120),
    wave defect detection rate c = 0.85, maxConcurrentReconciles = 4.
    """
    n_clusters = 120
    replicas = 3
    total_pods = n_clusters * replicas  # 360
    p_bad = 0.05
    api_calls_per_step = 15.0
    burst_window_s = 5.0

    # Unconstrained global rollout
    global_concurrent_pods = n_clusters  # 1/3 of every cluster simultaneously -> 120 pods
    global_concurrent_switchovers = n_clusters  # 120 concurrent primary switchovers
    global_api_qps = (n_clusters * api_calls_per_step) / burst_window_s  # 360 req/s
    global_expected_broken = p_bad * n_clusters  # 6.00 clusters

    # Progressive 4-wave rollout with Pause / MaintenanceWindow & maxConcurrentReconciles = 4
    waves = [2, 10, 36, 72]
    assert sum(waves) == n_clusters
    c_catch = 0.85
    max_conc = 4

    cum_waves = []
    running = 0
    for w in waves:
        running += w
        cum_waves.append(running)

    # Catch at wave 0 -> cum[0]=2; escape 0 catch 1 -> cum[1]=12; escape 0,1 catch 2 -> cum[2]=48; escape all -> 120
    e_prog = p_bad * (
        c_catch * cum_waves[0]
        + (1.0 - c_catch) * c_catch * cum_waves[1]
        + ((1.0 - c_catch) ** 2) * c_catch * cum_waves[2]
        + ((1.0 - c_catch) ** 3) * cum_waves[3]
    )
    prog_api_qps = (max_conc * api_calls_per_step) / burst_window_s  # 12 req/s
    blast_reduction_pct = (1.0 - e_prog / global_expected_broken) * 100.0
    pod_burst_reduction_pct = (1.0 - max_conc / global_concurrent_pods) * 100.0

    return {
        "n_clusters": n_clusters,
        "total_pods": total_pods,
        "p_bad": p_bad,
        "wave_catch": c_catch,
        "waves": waves,
        "unconstrained": {
            "concurrent_restarting_pods": global_concurrent_pods,
            "concurrent_primary_switchovers": global_concurrent_switchovers,
            "api_burst_qps": round(global_api_qps, 1),
            "expected_broken_clusters": round(global_expected_broken, 3),
        },
        "gated_4wave": {
            "max_concurrent_reconciles": max_conc,
            "concurrent_restarting_pods": max_conc,
            "concurrent_primary_switchovers": max_conc,
            "api_burst_qps": round(prog_api_qps, 1),
            "expected_broken_clusters": round(e_prog, 4),
            "blast_reduction_pct": round(blast_reduction_pct, 1),
            "pod_burst_reduction_pct": round(pod_burst_reduction_pct, 1),
        },
    }


# ---------------------------------------------------------------------------
# Model 5: CSI VolumeSnapshot Restore RTO & Lazy-Loading Pre-Warm Arithmetic
# ---------------------------------------------------------------------------


def snapshot_restore_rto_model():
    """Decompose real disaster-recovery RTO for a 2 TB DB from CSI VolumeSnapshot + WAL PITR.

    Illustrative baseline:
      D_snap       = 2.0 TB (2,000,000 MB)
      meta_min     = 0.5 min (30 s control-plane PVC creation from VolumeSnapshot)
      verify_min   = 3.0 min (DB crash-recovery check, checksum & readiness gate)
      wal_gen_mbs  = 15.0 MB/s (54.0 GB/h continuous WAL generation)
      wal_replay   = 80.0 MB/s (single-stream WAL apply ceiling)
      working_set  = 25% of 2.0 TB = 500 GB (for cold lazy-load random fault-in @ 40 MB/s)
      fsr_usd_az_h = $0.75 / AZ-hour (AWS EBS Fast Snapshot Restore public list rate -> $540/AZ-mo)
    """
    d_snap_tb = 2.0
    d_snap_mb = d_snap_tb * 1_000_000.0
    meta_min = 0.5
    verify_min = 3.0
    wal_gen_mbs = 15.0
    wal_replay_mbs = 80.0
    working_set_mb = 0.25 * d_snap_mb  # 500,000 MB (500 GB)
    lazy_random_mbs = 40.0
    lazy_warm_min = (working_set_mb / lazy_random_mbs) / 60.0  # 208.33 min

    fsr_usd_az_h = 0.75
    fsr_usd_az_mo = fsr_usd_az_h * 24.0 * 30.0  # $540 / AZ-month
    fsr_usd_3az_mo = fsr_usd_az_mo * 3.0  # $1,620 / 3-AZ-month

    scenarios = [
        ("仅建 PVC 幻觉（未拉块未回放）", None, 0.0, False, True),
        ("冷盘 Lazy Load + 6h 快照间隔（未预热）", None, 6.0, True, False),
        ("GP3 250 MB/s 全量预热 + 6h 快照间隔", 250.0, 6.0, False, False),
        ("预置 1,000 MB/s 全量预热 + 6h 快照间隔", 1_000.0, 6.0, False, False),
        ("预置 1,000 MB/s 全量预热 + 1h 快照间隔", 1_000.0, 1.0, False, False),
        ("EBS FSR 预热池 + 1h 快照间隔", 0.0, 1.0, False, False),
    ]

    rows = []
    for label, hydrate_mbs, snap_int_h, is_lazy, is_illusion in scenarios:
        wal_mb = wal_gen_mbs * snap_int_h * 3_600.0
        wal_gb = wal_mb / 1_000.0
        t_wal_min = (wal_mb / wal_replay_mbs) / 60.0
        if is_illusion:
            t_hyd_min = 0.0
            t_lazy_min = 0.0
            tot_min = meta_min
        elif is_lazy:
            t_hyd_min = 0.0
            t_lazy_min = lazy_warm_min
            tot_min = meta_min + t_wal_min + verify_min + t_lazy_min
        elif hydrate_mbs == 0.0:
            t_hyd_min = 0.0
            t_lazy_min = 0.0
            tot_min = meta_min + t_wal_min + verify_min
        else:
            t_hyd_min = (d_snap_mb / hydrate_mbs) / 60.0
            t_lazy_min = 0.0
            tot_min = meta_min + t_hyd_min + t_wal_min + verify_min

        rows.append(
            {
                "label": label,
                "snap_interval_h": snap_int_h,
                "meta_min": meta_min,
                "hydrate_min": round(t_hyd_min, 2),
                "wal_gb": round(wal_gb, 1),
                "wal_replay_min": round(t_wal_min, 2),
                "lazy_slo_degraded_min": round(t_lazy_min, 2),
                "verify_min": 0.0 if is_illusion else verify_min,
                "effective_slo_rto_min": round(tot_min, 2),
                "effective_slo_rto_h": round(tot_min / 60.0, 2),
            }
        )

    # Also compute 24 h snapshot interval WAL replay penalty
    wal_24h_gb = (wal_gen_mbs * 24.0 * 3_600.0) / 1_000.0  # 1,296 GB
    wal_24h_replay_min = (wal_24h_gb * 1_000.0 / wal_replay_mbs) / 60.0  # 270.0 min (4.50 h)

    return {
        "d_snap_tb": d_snap_tb,
        "wal_gen_mbs": wal_gen_mbs,
        "wal_replay_mbs": wal_replay_mbs,
        "working_set_gb": working_set_mb / 1_000.0,
        "lazy_random_mbs": lazy_random_mbs,
        "fsr_usd_az_month": fsr_usd_az_mo,
        "fsr_usd_3az_month": fsr_usd_3az_mo,
        "wal_24h_gb": round(wal_24h_gb, 1),
        "wal_24h_replay_min": round(wal_24h_replay_min, 2),
        "scenarios": rows,
    }


def run_all():
    return {
        "model1_local_pv_rebuild_quorum": local_pv_rebuild_quorum_model(),
        "model2_statefulset_fencing": statefulset_fencing_model(),
        "model3_pdb_drain_deadlock": pdb_drain_deadlock_model(),
        "model4_operator_reconcile_blast": operator_reconcile_blast_model(),
        "model5_snapshot_restore_rto": snapshot_restore_rto_model(),
    }


def selftest():
    data = run_all()

    m1 = data["model1_local_pv_rebuild_quorum"]
    row_8tb_r3_5 = [
        r
        for r in m1["matrix_rows"]
        if r["disk_tb"] == 8.0
        and r["bw_mbs"] == 200.0
        and r["replicas"] == 3
        and r["afr_pct"] == 5.0
    ][0]
    row_8tb_r5_5 = [
        r
        for r in m1["matrix_rows"]
        if r["disk_tb"] == 8.0
        and r["bw_mbs"] == 200.0
        and r["replicas"] == 5
        and r["afr_pct"] == 5.0
    ][0]
    assert abs(row_8tb_r3_5["t_rebuild_h"] - 11.11) < 0.01, row_8tb_r3_5
    assert 14.0 < row_8tb_r3_5["p_fleet_yr_pct"] < 14.6, row_8tb_r3_5
    assert row_8tb_r5_5["p_fleet_yr_pct"] < 0.005, row_8tb_r5_5
    assert m1["throttle_rows"][0]["p99_ms"] == 4.89, m1["throttle_rows"][0]
    assert m1["throttle_rows"][3]["p99_ms"] == 44.0, m1["throttle_rows"][3]
    assert m1["throttle_rows"][4]["saturated"] is True

    m2 = data["model2_statefulset_fencing"]
    assert m2["k8s_defaults"]["terminating_entered_at_s"] == 340.0
    assert m2["recovery_paths"][1]["full_redundancy_rto_s"] == 280.0

    m3 = data["model3_pdb_drain_deadlock"]
    assert abs(m3["p_any_degraded_stall_pct"] - 45.45) < 0.05, m3
    k1 = [r for r in m3["concurrency_rows"] if r["k_concurrent_nodes"] == 1][0]
    k3 = [r for r in m3["concurrency_rows"] if r["k_concurrent_nodes"] == 3][0]
    k6 = [r for r in m3["concurrency_rows"] if r["k_concurrent_nodes"] == 6][0]
    assert k1["full_upgrade_deadlock_pct"] == 0.0
    assert k3["full_upgrade_deadlock_pct"] > 85.0
    assert k6["full_upgrade_deadlock_pct"] > 99.0
    assert m3["topology_aware_k3_upgrade"]["network_disk_total_h"] == 3.0
    assert m3["topology_aware_k3_upgrade"]["local_pv_total_h"] == 50.0

    m4 = data["model4_operator_reconcile_blast"]
    assert m4["unconstrained"]["concurrent_restarting_pods"] == 120
    assert m4["unconstrained"]["expected_broken_clusters"] == 6.0
    assert m4["gated_4wave"]["blast_reduction_pct"] == 96.2
    assert m4["gated_4wave"]["pod_burst_reduction_pct"] == 96.7

    m5 = data["model5_snapshot_restore_rto"]
    by_lbl = {r["label"]: r for r in m5["scenarios"]}
    assert abs(by_lbl["GP3 250 MB/s 全量预热 + 6h 快照间隔"]["effective_slo_rto_min"] - 204.33) < 0.05
    assert abs(by_lbl["预置 1,000 MB/s 全量预热 + 1h 快照间隔"]["effective_slo_rto_min"] - 48.08) < 0.05
    assert abs(by_lbl["EBS FSR 预热池 + 1h 快照间隔"]["effective_slo_rto_min"] - 14.75) < 0.05
    assert abs(by_lbl["冷盘 Lazy Load + 6h 快照间隔（未预热）"]["effective_slo_rto_min"] - 279.33) < 0.05
    assert m5["fsr_usd_az_month"] == 540.0
    print("SELFTEST PASS: all 5 PLT-24 models verified.")


def print_text_report(data):
    m1 = data["model1_local_pv_rebuild_quorum"]
    print("=== MODEL 1: LOCAL NVME PV REBUILD WINDOW & QUORUM LOSS ===")
    for r in m1["matrix_rows"]:
        print(
            f"  {r['disk_tb']:4.1f} TB @ {r['bw_mbs']:5.0f} MB/s ({r['t_rebuild_h']:5.2f} h) | "
            f"R={r['replicas']} AFR={r['afr_pct']:3.1f}% | P_event={r['p_ql_per_event_ppm']:8.3f} ppm | "
            f"100-cluster P_yr={r['p_fleet_yr_pct']:7.4f}%"
        )
    print("Disk-size sweep @ 200 MB/s:")
    for r in m1["size_sweep"]:
        print(
            f"  {r['disk_tb']:4.1f} TB ({r['t_rebuild_h']:5.2f} h): "
            f"R3/AFR2%={r['r3_afr2_pct']:.4f}%, R3/AFR5%={r['r3_afr5_pct']:.4f}%, "
            f"R5/AFR5%={r['r5_afr5_pct']:.4f}%"
        )
    nb = m1["network_disk_baseline"]
    print(
        f"Network Disk baseline ({nb['reattach_and_wal_s']:.0f}s): "
        f"P_event={nb['p_ql_per_event_ppm']:.4f} ppm, 100-cluster AFR5% P_yr={nb['p_fleet_yr_afr5_pct']:.4f}%"
    )
    print("Foreground P99 vs rebuild speed (8 TB, 2,000 MB/s shared pool, rho_fg=0.45, base=4.0 ms):")
    for r in m1["throttle_rows"]:
        if r["saturated"]:
            print(f"  {r['bw_mbs']:6.0f} MB/s ({r['t_rebuild_8tb_h']:5.2f} h): rho={r['rho_tot']:.3f} -> SATURATED")
        else:
            print(
                f"  {r['bw_mbs']:6.0f} MB/s ({r['t_rebuild_8tb_h']:5.2f} h): "
                f"rho={r['rho_tot']:.3f}, mult={r['p99_mult']:.2f}x -> P99={r['p99_ms']:.2f} ms"
            )

    m2 = data["model2_statefulset_fencing"]
    print("\n=== MODEL 2: STATEFULSET NODELOST & FENCING BOUNDARIES ===")
    print(
        f"K8s defaults: Unknown={m2['k8s_defaults']['node_monitor_grace_s']:.0f}s, "
        f"Evict=+{m2['k8s_defaults']['unreachable_toleration_s']:.0f}s -> "
        f"Terminating @ {m2['k8s_defaults']['terminating_entered_at_s']:.0f}s"
    )
    for p in m2["recovery_paths"]:
        print(
            f"  {p['path']}: primary_RTO={p['primary_write_rto_s']:.0f}s, "
            f"full_RTO={p['full_redundancy_rto_s']}s, split_brain={p['split_brain_risk_pct']}%"
        )

    m3 = data["model3_pdb_drain_deadlock"]
    print("\n=== MODEL 3: PDB + DRAIN + LOCAL PV THREE-WAY DEADLOCK ===")
    print(
        f"Pool: {m3['n_nodes']} nodes, {m3['m_clusters']} clusters | "
        f"P(>=1 cluster already degraded @ {m3['p_degraded_bg_pct']}%) = {m3['p_any_degraded_stall_pct']:.2f}%"
    )
    for r in m3["concurrency_rows"]:
        print(
            f"  K={r['k_concurrent_nodes']} ({r['batches']:2d} batches): "
            f"single={r['single_cluster_collision_pct']:.4f}%, "
            f"batch_lock={r['batch_deadlock_pct']:6.2f}%, "
            f"upgrade_lock={r['full_upgrade_deadlock_pct']:6.2f}%"
        )
    up = m3["topology_aware_k3_upgrade"]
    print(
        f"Topology-aware K=3 (30 batches): Network Disk={up['network_disk_total_h']:.2f} h "
        f"({up['network_disk_batch_min']:.0f}m/batch) vs Local PV={up['local_pv_total_h']:.2f} h "
        f"({up['local_pv_total_days']:.2f} d, {up['local_pv_batch_min']:.1f}m/batch @ {up['local_pv_rebuild_mbs']:.1f} MB/s)"
    )

    m4 = data["model4_operator_reconcile_blast"]
    print("\n=== MODEL 4: OPERATOR SPEC-HASH DRIFT BLAST RADIUS ===")
    u, g = m4["unconstrained"], m4["gated_4wave"]
    print(
        f"Unconstrained (120 clusters): {u['concurrent_restarting_pods']} concurrent Pods, "
        f"{u['api_burst_qps']} req/s burst, E[broken]={u['expected_broken_clusters']:.2f} clusters"
    )
    print(
        f"4-Wave Gated (waves {m4['waves']}, maxConc={g['max_concurrent_reconciles']}): "
        f"{g['concurrent_restarting_pods']} concurrent Pods (-{g['pod_burst_reduction_pct']:.1f}%), "
        f"{g['api_burst_qps']} req/s burst, E[broken]={g['expected_broken_clusters']:.4f} clusters "
        f"(-{g['blast_reduction_pct']:.1f}%)"
    )

    m5 = data["model5_snapshot_restore_rto"]
    print("\n=== MODEL 5: CSI VOLUMESNAPSHOT + WAL PITR REAL RTO (2 TB DB) ===")
    print(
        f"24h WAL backlog: {m5['wal_24h_gb']:.1f} GB -> {m5['wal_24h_replay_min']:.1f} min replay | "
        f"FSR list cost: ${m5['fsr_usd_az_month']:.0f}/AZ-mo (${m5['fsr_usd_3az_month']:.0f}/3-AZ-mo)"
    )
    for r in m5["scenarios"]:
        print(
            f"  {r['label']}: meta={r['meta_min']:.1f}m, hyd={r['hydrate_min']:.2f}m, "
            f"WAL={r['wal_replay_min']:.2f}m ({r['wal_gb']:.0f} GB), lazy={r['lazy_slo_degraded_min']:.2f}m "
            f"-> SLO RTO={r['effective_slo_rto_min']:.2f} min ({r['effective_slo_rto_h']:.2f} h)"
        )


def main(argv=None):
    parser = argparse.ArgumentParser(description="PLT-24 quantitative models.")
    parser.add_argument("--selftest", action="store_true", help="Run invariant self-tests.")
    parser.add_argument("--json", action="store_true", help="Output all model results as JSON.")
    args = parser.parse_args(argv)

    if args.selftest:
        selftest()
        return 0
    data = run_all()
    if args.json:
        print(json.dumps(data, indent=2, ensure_ascii=False))
    else:
        print_text_report(data)
    return 0


if __name__ == "__main__":
    sys.exit(main())
