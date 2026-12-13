#!/usr/bin/env python3
"""Reproducible arithmetic for PLT-04 (Immutable Infrastructure & Image Factory).

Pure Python standard library. Covers:
1. Snowflake server configuration drift divergence across mutable hosts.
2. 200-node scale-out comparison: Full Bake (75 s) vs Hybrid (135 s) vs Boot-time
   package pull (480 s + 1% external repo failure rate), including exact expected
   retry rounds, wall-clock completion time, capacity loss, and EBS FSR credit limits.
3. 1,000-node fleet rolling OS/kernel security patch wave budgets (5% batch,
   15 min validation) across batch sizes, progressive checkpoints, and surge headroom.
4. Monthly/biweekly/weekly Golden Image rebuild cycles: max node age, max package
   age, and unpatched High/Critical CVE exposure windows (passive TTL vs AMI drift
   vs event-driven emergency rebuild).
5. Image factory build load: monolithic per-app AMI baking vs layered Golden Image
   (OS/runtime AMI + OCI container workloads).
"""

import math


def snowflake_drift_divergence(
    n_hosts=100,
    manual_ops_per_week=4,
    unrecorded_delta_prob=0.10,
    weeks_list=(1, 4, 12, 26, 52),
):
    """Model configuration drift accumulation on mutable hosts via Poisson unrecorded edits.

    Formula:
      Per-host weekly unrecorded mutation rate:
        lambda_h = (manual_ops_per_week * unrecorded_delta_prob) / n_hosts
      Wait — if each manual operation targets a subset k_target hosts (e.g., 1 host
      for ad-hoc SSH debug or partial rollout), expected unrecorded deltas per host
      after W weeks is mu(W) = lambda_h * W.
      Probability a single host stays clean (zero unrecorded deltas): P_clean = exp(-mu).
      Expected drifted hosts in fleet: E_drifted = n_hosts * (1 - P_clean).
      Probability ENTIRE fleet stays identical to baseline: P_fleet_clean = exp(-n_hosts * mu).
    Source: Illustrative Poisson drift model anchoring Fowler SnowflakeServer (2012).
    """
    # Suppose fleet sees 4 ad-hoc SSH/manual interventions per week, each touching
    # 5 hosts on average with 10% chance of leaving an unrecorded config/package delta.
    hosts_touched_per_op = 5
    lambda_fleet = manual_ops_per_week * hosts_touched_per_op * unrecorded_delta_prob
    lambda_host = lambda_fleet / n_hosts
    rows = []
    for w in weeks_list:
        mu_host = lambda_host * w
        p_host_clean = math.exp(-mu_host)
        p_host_drifted = 1.0 - p_host_clean
        e_drifted = n_hosts * p_host_drifted
        p_fleet_clean = math.exp(-lambda_fleet * w)
        rows.append(
            {
                "weeks": w,
                "mu_host": mu_host,
                "p_host_drifted_pct": p_host_drifted * 100.0,
                "e_drifted_hosts": e_drifted,
                "p_fleet_clean_pct": p_fleet_clean * 100.0,
            }
        )
    return {
        "n_hosts": n_hosts,
        "lambda_fleet_per_week": lambda_fleet,
        "lambda_host_per_week": lambda_host,
        "rows": rows,
    }


def expected_retry_rounds(n_nodes, p_fail, max_k=50):
    """Exact expected number of parallel retry rounds for N i.i.d. nodes.

    Each node succeeds independently with probability (1 - p_fail) per round.
    Let R = max_{i=1..N} G_i where G_i ~ Geom(1 - p_fail) on {1, 2, ...}.
    P(R <= k) = (1 - p_fail^k)^N.
    Therefore E[R] = sum_{k=0}^{infty} (1 - (1 - p_fail^k)^N).
    For p_fail == 0, E[R] = 1.0. For p_fail >= 1, returns float('inf').
    """
    if p_fail <= 0.0:
        return 1.0
    if p_fail >= 1.0:
        return float("inf")
    total = 0.0
    for k in range(max_k):
        pk = p_fail**k
        prob_gt_k = 1.0 - (1.0 - pk) ** n_nodes
        total += prob_gt_k
        if prob_gt_k < 1e-12:
            break
    return total


def scaleout_bake_vs_boot(n_nodes=200, launch_rate_per_s=20.0, detect_overhead_s=60.0):
    """Compare 200-node scale-out under Full Bake, Hybrid Bake, and Boot-time pull.

    Parameters (editor brief + illustrative cloud launch baseline):
      - Full Bake (Golden Image): boot_s = 75 s, p_fail = 0.0005 (0.05%, internal transient only)
      - Hybrid Bake (OS+runtime baked, small config): boot_s = 135 s, p_fail = 0.002 (0.2%)
      - Boot-time dependency pull (user-data apt/yum): boot_s = 480 s, p_fail = 0.01 (1.0%)
    Formulas:
      - First-wave all-success probability: P_all_wave1 = (1 - p_fail)^N
      - Expected failed nodes in wave 1: E_fail_wave1 = N * p_fail
      - Expected retry rounds to reach 100% healthy: E[R] = sum_{k>=0} (1 - (1 - p^k)^N)
      - Wave 1 wall-clock time: T_w1 = N / launch_rate_per_s + boot_s
      - Each additional retry round wall-clock time: T_retry = detect_overhead_s + boot_s
      - Expected total completion time for 100% (200/200) nodes ready:
          E[T_100] = T_w1 + (E[R] - 1) * T_retry
      - Expected node-minutes unavailable during scale-out (vs instant readiness):
          Wave 1 nodes wait T_w1; failed nodes in round r wait additional T_retry.
          Exact expected wait per node:
            E[W_node] = T_w1 + (p_fail / (1 - p_fail)) * T_retry
          Total shortfall (node-minutes) = N * E[W_node] / 60.
    """
    t_api = n_nodes / launch_rate_per_s  # 200 / 20 = 10.0 s
    profiles = [
        ("Full Bake（全烘焙 Golden Image）", 75.0, 0.0005),
        ("Hybrid Bake（OS/运行时烘焙 + 轻量配置）", 135.0, 0.0020),
        ("Boot-time Pull（启动期拉取 apt/yum）", 480.0, 0.0100),
    ]
    results = []
    for name, boot_s, p in profiles:
        p_all_w1 = (1.0 - p) ** n_nodes
        p_any_fail_w1 = 1.0 - p_all_w1
        e_fail_w1 = n_nodes * p
        p_all_w2 = (1.0 - p**2) ** n_nodes
        e_rounds = expected_retry_rounds(n_nodes, p)
        t_w1 = t_api + boot_s
        t_retry = detect_overhead_s + boot_s
        e_total_s = t_w1 + (e_rounds - 1.0) * t_retry
        e_node_wait_s = t_w1 + (p / (1.0 - p)) * t_retry
        shortfall_node_min = n_nodes * e_node_wait_s / 60.0
        results.append(
            {
                "name": name,
                "boot_s": boot_s,
                "p_fail_pct": p * 100.0,
                "p_all_w1_pct": p_all_w1 * 100.0,
                "p_any_fail_w1_pct": p_any_fail_w1 * 100.0,
                "e_fail_w1": e_fail_w1,
                "p_all_w2_pct": p_all_w2 * 100.0,
                "e_rounds": e_rounds,
                "t_w1_s": t_w1,
                "t_w1_min": t_w1 / 60.0,
                "e_total_s": e_total_s,
                "e_total_min": e_total_s / 60.0,
                "shortfall_node_min": shortfall_node_min,
            }
        )

    # Sensitivity sweep for Boot-time pull (480 s) across external repo failure rates
    sweep = []
    for p in (0.001, 0.005, 0.01, 0.02, 0.05, 0.10, 0.25, 0.50, 1.00):
        p_all_w1 = (1.0 - p) ** n_nodes
        e_fail_w1 = n_nodes * p
        if p < 1.0:
            e_r = expected_retry_rounds(n_nodes, p)
            e_t_min = (t_api + 480.0 + (e_r - 1.0) * (detect_overhead_s + 480.0)) / 60.0
            ready_w1 = n_nodes * (1.0 - p)
        else:
            e_r = float("inf")
            e_t_min = float("inf")
            ready_w1 = 0.0
        sweep.append(
            {
                "p_fail_pct": p * 100.0,
                "ready_w1": ready_w1,
                "e_fail_w1": e_fail_w1,
                "p_all_w1_pct": p_all_w1 * 100.0,
                "e_rounds": e_r,
                "e_total_min": e_t_min,
            }
        )
    return {"n_nodes": n_nodes, "t_api_s": t_api, "profiles": results, "sweep": sweep}


def ebs_fsr_credit_analysis(n_nodes=200, n_azs=3, snapshot_sizes_gib=(32, 64, 128, 256, 512)):
    """Compute Amazon EBS Fast Snapshot Restore (FSR) volume creation credits.

    Official AWS formula (docs.aws.amazon.com/ebs/latest/userguide/volume-creation-credits.html):
      fill_rate_per_hr = MIN(10, 1024 / snapshot_size_gib)
      bucket_size      = MAX(1, MIN(10, 1024 / snapshot_size_gib))
    For a simultaneous burst of N nodes distributed evenly across n_azs AZs,
    instant FSR-initialized volumes across the Region = n_azs * floor(bucket_size),
    and the remainder fall back to S3 lazy-loading (unless using Provisioned Rate
    for Volume Initialization at 100-300 MiB/s).
    """
    nodes_per_az = math.ceil(n_nodes / n_azs)
    rows = []
    for sz in snapshot_sizes_gib:
        fill_hr = min(10.0, 1024.0 / sz)
        fill_min = fill_hr / 60.0
        bucket = max(1.0, min(10.0, 1024.0 / sz))
        instant_total = min(n_nodes, int(math.floor(bucket)) * n_azs)
        lazy_fallback = n_nodes - instant_total
        # Provisioned Volume Initialization Rate at 300 MiB/s (AWS docs: 100-300 MiB/s)
        init_300_s = (sz * 1024.0) / 300.0
        rows.append(
            {
                "size_gib": sz,
                "fill_per_hr": fill_hr,
                "fill_per_min": fill_min,
                "bucket_per_az": bucket,
                "instant_total": instant_total,
                "lazy_fallback": lazy_fallback,
                "lazy_fallback_pct": lazy_fallback / n_nodes * 100.0,
                "init_300_s": init_300_s,
                "init_300_min": init_300_s / 60.0,
            }
        )
    return {"n_nodes": n_nodes, "n_azs": n_azs, "nodes_per_az": nodes_per_az, "rows": rows}


def rolling_upgrade_wave_budget(
    fleet_size=1000,
    boot_s=75.0,
    drain_s=180.0,
    validation_min=15.0,
):
    """Compute 1,000-node fleet OS/kernel security patch rolling update windows.

    Per-batch replacement + validation time:
      t_replace_min = (boot_s + drain_s) / 60.0   (75 s + 180 s = 255 s = 4.25 min)
      t_batch_min   = t_replace_min + validation_min (4.25 + 15.0 = 19.25 min)
    Also reports validation-only lower bound: n_batches * validation_min.
    Surge mode (MinHealthy=100%, MaxHealthy=100%+batch_pct) requires extra cloud
    capacity equal to batch_nodes; In-place/Terminate-first mode (MaxHealthy=100%,
    MinHealthy=100%-batch_pct) reduces available fleet capacity by batch_pct.
    """
    t_replace_min = (boot_s + drain_s) / 60.0
    t_batch_min = t_replace_min + validation_min

    fixed_rows = []
    for pct in (1, 2, 5, 10, 20):
        batch_nodes = int(fleet_size * pct / 100)
        n_batches = math.ceil(fleet_size / batch_nodes)
        val_only_min = n_batches * validation_min
        total_min = n_batches * t_batch_min
        # Effective fleet capacity under terminate-first vs surge extra quota
        min_healthy_pct = 100 - pct
        surge_extra_nodes = batch_nodes
        fixed_rows.append(
            {
                "batch_pct": pct,
                "batch_nodes": batch_nodes,
                "n_batches": n_batches,
                "val_only_min": val_only_min,
                "val_only_hr": val_only_min / 60.0,
                "total_min": total_min,
                "total_hr": total_min / 60.0,
                "min_healthy_pct": min_healthy_pct,
                "surge_extra_nodes": surge_extra_nodes,
            }
        )

    # Progressive geometric canary-checkpoint schedule (1% -> 4% -> 15% -> 30% -> 50% = 5 waves)
    # Checkpoints at [1, 5, 20, 50, 100]% with bake/validation [30, 30, 20, 15, 15] min
    # Wait: wave 4 (300 nodes) and wave 5 (500 nodes) still respect maxUnavailable=10% (100 nodes)
    # internally as sub-batches of 100 nodes!
    # Let's compute exact time for progressive schedule with max_parallel=100 nodes (10%):
    # Wave 1: 10 nodes (1 sub-batch of 4.25m) + 30m canary soak = 34.25m (cum 1%)
    # Wave 2: 40 nodes (1 sub-batch of 4.25m) + 30m checkpoint = 34.25m (cum 5%)
    # Wave 3: 150 nodes (2 sub-batches * 4.25m = 8.50m) + 20m checkpoint = 28.50m (cum 20%)
    # Wave 4: 300 nodes (3 sub-batches * 4.25m = 12.75m) + 15m checkpoint = 27.75m (cum 50%)
    # Wave 5: 500 nodes (5 sub-batches * 4.25m = 21.25m) + 15m final check = 36.25m (cum 100%)
    max_sub = 100
    prog_spec = [
        ("Wave 1 (Canary 1%)", 10, 30.0, 1),
        ("Wave 2 (Early 5%)", 40, 30.0, 5),
        ("Wave 3 (Zone-A 20%)", 150, 20.0, 20),
        ("Wave 4 (Half 50%)", 300, 15.0, 50),
        ("Wave 5 (Full 100%)", 500, 15.0, 100),
    ]
    prog_rows = []
    cum_min = 0.0
    for label, nodes, soak_min, cp_pct in prog_spec:
        sub_batches = math.ceil(nodes / max_sub)
        wave_min = sub_batches * t_replace_min + soak_min
        cum_min += wave_min
        prog_rows.append(
            {
                "label": label,
                "nodes": nodes,
                "sub_batches": sub_batches,
                "soak_min": soak_min,
                "wave_min": wave_min,
                "cum_min": cum_min,
                "cum_hr": cum_min / 60.0,
                "cp_pct": cp_pct,
            }
        )

    return {
        "fleet_size": fleet_size,
        "t_replace_min": t_replace_min,
        "t_batch_min": t_batch_min,
        "fixed_rows": fixed_rows,
        "progressive_rows": prog_rows,
        "progressive_total_min": cum_min,
        "progressive_total_hr": cum_min / 60.0,
    }


def rebuild_cycle_cve_exposure(rollout_hr=6.4166666667, emergency_build_hr=2.0):
    """Compute max node age, max package age, and Critical/High CVE exposure windows.

    Two retirement regimes:
      A. Passive TTL only (image rebuilt every T_build days, nodes live up to T_ttl
         days before expireAfter replacement, no AMI drift push):
         - Max single-node uptime age = T_ttl
         - Max baked package/OS age   = T_build + T_ttl
         - Worst-case CVE exposure    = T_build + T_ttl
         - Average CVE exposure       = T_build / 2 + T_ttl / 2
      B. Active AMI Drift rollout immediately after each scheduled build
         (rollout duration T_roll = rollout_hr / 24 days):
         - Max single-node uptime age = T_build + T_roll
         - Max baked package/OS age   = T_build + T_roll
         - Worst-case CVE exposure    = T_build + T_roll
         - Average CVE exposure       = T_build / 2 + T_roll
      C. Event-driven emergency Critical CVE pipeline (triggered immediately upon
         advisory: build+scan+canary = emergency_build_hr, plus 1,000-node rollout):
         - Emergency CVE exposure     = emergency_build_hr + rollout_hr
    """
    t_roll_d = rollout_hr / 24.0
    scenarios = [
        ("月度构建 + 30天被动TTL（无AMI Drift）", 30.0, 30.0, False),
        ("月度构建 + 主动AMI Drift（5%波次）", 30.0, 30.0, True),
        ("双周构建 + 14天被动TTL（无AMI Drift）", 14.0, 14.0, False),
        ("双周构建 + 主动AMI Drift（5%波次）", 14.0, 14.0, True),
        ("周度构建 + 主动AMI Drift（5%波次）", 7.0, 7.0, True),
        ("日度构建 + 主动AMI Drift（高敏集群）", 1.0, 7.0, True),
    ]
    rows = []
    for name, t_build, t_ttl, active_drift in scenarios:
        if active_drift:
            max_node_age_d = t_build + t_roll_d
            max_pkg_age_d = t_build + t_roll_d
            max_cve_d = t_build + t_roll_d
            avg_cve_d = t_build / 2.0 + t_roll_d
        else:
            max_node_age_d = t_ttl
            max_pkg_age_d = t_build + t_ttl
            max_cve_d = t_build + t_ttl
            avg_cve_d = t_build / 2.0 + t_ttl / 2.0
        rows.append(
            {
                "name": name,
                "t_build_d": t_build,
                "t_ttl_d": t_ttl,
                "active_drift": active_drift,
                "max_node_age_d": max_node_age_d,
                "max_pkg_age_d": max_pkg_age_d,
                "max_cve_d": max_cve_d,
                "avg_cve_d": avg_cve_d,
            }
        )
    emerg_hr = emergency_build_hr + rollout_hr
    return {
        "rollout_hr": rollout_hr,
        "rollout_d": t_roll_d,
        "emergency_build_hr": emergency_build_hr,
        "emergency_total_hr": emerg_hr,
        "emergency_total_d": emerg_hr / 24.0,
        "rows": rows,
    }


def build_frequency_tradeoff(
    n_services=40,
    app_releases_per_month=8,
    ami_bake_min=22.0,
    container_build_min=2.5,
    os_base_bakes_per_month=4,
    n_os_variants=3,
):
    """Compare monthly image factory build minutes: Monolithic App-in-AMI vs Layered Golden Image.

    Monolithic App-in-AMI:
      Every app release triggers a full AMI bake (n_services * app_releases_per_month * ami_bake_min)
      plus monthly OS patch rebuilds across all services (n_services * os_base_bakes_per_month * ami_bake_min).
    Layered Golden Image (OS/runtime AMI + OCI Container):
      OS Golden Image factory only bakes n_os_variants * os_base_bakes_per_month AMIs,
      while apps build OCI containers (n_services * app_releases_per_month * container_build_min).
    """
    mono_app_builds = n_services * app_releases_per_month
    mono_os_builds = n_services * os_base_bakes_per_month
    mono_total_ami = mono_app_builds + mono_os_builds
    mono_minutes = mono_total_ami * ami_bake_min

    layered_ami = n_os_variants * os_base_bakes_per_month
    layered_ami_min = layered_ami * ami_bake_min
    layered_oci_builds = n_services * app_releases_per_month
    layered_oci_min = layered_oci_builds * container_build_min
    layered_total_min = layered_ami_min + layered_oci_min

    return {
        "mono_total_ami": mono_total_ami,
        "mono_minutes": mono_minutes,
        "mono_hours": mono_minutes / 60.0,
        "layered_ami": layered_ami,
        "layered_ami_min": layered_ami_min,
        "layered_oci_builds": layered_oci_builds,
        "layered_oci_min": layered_oci_min,
        "layered_total_min": layered_total_min,
        "layered_total_hours": layered_total_min / 60.0,
        "ami_reduction_ratio": mono_total_ami / layered_ami,
        "time_reduction_ratio": mono_minutes / layered_total_min,
    }


if __name__ == "__main__":
    print("=== 1. SNOWFLAKE DRIFT DIVERGENCE (100 mutable hosts, lambda_fleet=2.0 deltas/wk) ===")
    sd = snowflake_drift_divergence()
    for r in sd["rows"]:
        print(
            f"  W={r['weeks']:2d} wk | mu_host={r['mu_host']:.2f} | "
            f"P(host drifted)={r['p_host_drifted_pct']:5.2f}% | "
            f"E[drifted]={r['e_drifted_hosts']:5.1f} | "
            f"P(all 100 clean)={r['p_fleet_clean_pct']:6.3f}%"
        )

    print("\n=== 2. 200-NODE SCALE-OUT: BAKE VS BOOT ===")
    sb = scaleout_bake_vs_boot()
    for r in sb["profiles"]:
        print(
            f"  {r['name']} | boot={r['boot_s']:.0f}s | p={r['p_fail_pct']:.2f}% | "
            f"P(all W1)={r['p_all_w1_pct']:5.2f}% | E[fail W1]={r['e_fail_w1']:.2f} | "
            f"P(all<=W2)={r['p_all_w2_pct']:6.2f}% | E[R]={r['e_rounds']:.3f} | "
            f"T_w1={r['t_w1_s']:.0f}s ({r['t_w1_min']:.2f}m) | "
            f"E[T_100]={r['e_total_s']:.1f}s ({r['e_total_min']:.2f}m) | "
            f"shortfall={r['shortfall_node_min']:.1f} node-min"
        )
    print("  -- Boot-time pull (480 s) external repo failure sensitivity --")
    for r in sb["sweep"]:
        er = f"{r['e_rounds']:.3f}" if math.isfinite(r["e_rounds"]) else "inf"
        et = f"{r['e_total_min']:.2f}m" if math.isfinite(r["e_total_min"]) else "inf"
        print(
            f"  p={r['p_fail_pct']:6.2f}% | W1 ready={r['ready_w1']:5.1f}/200 | "
            f"W1 fail={r['e_fail_w1']:5.1f} | P(all W1)={r['p_all_w1_pct']:6.2f}% | "
            f"E[R]={er:>6s} | E[T_100]={et:>8s}"
        )

    print("\n=== 2B. EBS FSR VOLUME CREATION CREDITS (200 nodes across 3 AZs) ===")
    fsr = ebs_fsr_credit_analysis()
    for r in fsr["rows"]:
        print(
            f"  {r['size_gib']:3d} GiB | fill={r['fill_per_hr']:5.2f}/hr ({r['fill_per_min']:.4f}/min) | "
            f"bucket/AZ={r['bucket_per_az']:4.1f} | instant(3AZ)={r['instant_total']:2d}/200 | "
            f"lazy={r['lazy_fallback']:3d} ({r['lazy_fallback_pct']:.1f}%) | "
            f"init@300MiB/s={r['init_300_s']:.1f}s ({r['init_300_min']:.2f}m)"
        )

    print("\n=== 3. 1,000-NODE FLEET ROLLING UPGRADE WAVE BUDGET ===")
    ru = rolling_upgrade_wave_budget()
    print(f"  t_replace={ru['t_replace_min']:.2f} min, t_batch={ru['t_batch_min']:.2f} min")
    for r in ru["fixed_rows"]:
        print(
            f"  batch={r['batch_pct']:2d}% ({r['batch_nodes']:3d} nodes) | batches={r['n_batches']:3d} | "
            f"val_only={r['val_only_min']:6.1f}m ({r['val_only_hr']:5.2f}h) | "
            f"total={r['total_min']:6.2f}m ({r['total_hr']:5.2f}h) | "
            f"minHealthy={r['min_healthy_pct']:2d}% | surge=+{r['surge_extra_nodes']:3d}"
        )
    print(f"  -- Progressive canary-checkpoint schedule (total {ru['progressive_total_min']:.2f}m = {ru['progressive_total_hr']:.2f}h) --")
    for r in ru["progressive_rows"]:
        print(
            f"  {r['label']:22s} | nodes={r['nodes']:3d} | sub={r['sub_batches']} | "
            f"soak={r['soak_min']:4.1f}m | wave={r['wave_min']:5.2f}m | cum={r['cum_min']:6.2f}m ({r['cum_hr']:.2f}h)"
        )

    print("\n=== 4. REBUILD CYCLE: MAX NODE AGE & CVE EXPOSURE WINDOW ===")
    rc = rebuild_cycle_cve_exposure(rollout_hr=ru["fixed_rows"][2]["total_hr"])
    for r in rc["rows"]:
        print(
            f"  {r['name']:36s} | maxNodeAge={r['max_node_age_d']:5.2f}d | "
            f"maxPkgAge={r['max_pkg_age_d']:5.2f}d | maxCVE={r['max_cve_d']:5.2f}d | avgCVE={r['avg_cve_d']:5.2f}d"
        )
    print(
        f"  Emergency Critical CVE out-of-band: build+scan={rc['emergency_build_hr']:.2f}h + "
        f"rollout={rc['rollout_hr']:.2f}h = {rc['emergency_total_hr']:.2f}h ({rc['emergency_total_d']:.2f}d)"
    )

    print("\n=== 5. IMAGE FACTORY BUILD LOAD: MONOLITHIC AMI VS LAYERED GOLDEN IMAGE ===")
    bf = build_frequency_tradeoff()
    print(
        f"  Monolithic: {bf['mono_total_ami']} AMIs/mo, {bf['mono_minutes']:.1f} min ({bf['mono_hours']:.2f} h)"
    )
    print(
        f"  Layered:    {bf['layered_ami']} AMIs/mo ({bf['layered_ami_min']:.1f}m) + "
        f"{bf['layered_oci_builds']} OCI builds ({bf['layered_oci_min']:.1f}m) = "
        f"{bf['layered_total_min']:.1f} min ({bf['layered_total_hours']:.2f} h)"
    )
    print(
        f"  Reduction:  AMI count {bf['ami_reduction_ratio']:.1f}x lower, build time {bf['time_reduction_ratio']:.2f}x lower"
    )
