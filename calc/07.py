#!/usr/bin/env python3
"""Reproducible arithmetic models for PLT-07 (GitOps at Scale: ArgoCD / Flux).

All parameters are explicitly documented; schematic operational baselines are
marked as such and anchored to official Argo CD, Flux CD, and GitHub rate-limit
documentation (verified December 2026).

Run:
    python3 calc/07.py
"""

import math


def model_git_polling_and_rendering():
    """Model 1: Git ls-remote polling QPS vs Webhook + Monorepo rendering storm.

    Anchored to:
    - Argo CD default reconciliation interval: 180s (3 min); also 120s + 60s jitter (mean 150s).
    - GitHub REST API rate limits: 5,000 req/h (standard PAT/App), 15,000 req/h (GHEC App).
    - Monorepo manifest-generate-paths optimization & repo-server --parallelismlimit.
    """
    n_apps = 2000
    n_repos = 200
    gh_std_limit = 5000
    gh_ent_limit = 15000

    # Part A: Git polling / API request rate
    scenarios = [
        ("每应用独立轮询 (180s 默认)", n_apps, 180.0, 0),
        ("每应用独立轮询 (120s+60s 均值 150s)", n_apps, 150.0, 0),
        ("200 仓共享修订缓存 (180s 轮询)", n_repos, 180.0, 0),
        ("Webhook(300 push/h) + 3600s 兜底轮询", n_repos, 3600.0, 300),
    ]

    poll_results = []
    for name, units, interval_s, webhook_pushes_per_h in scenarios:
        poll_per_h = units * (3600.0 / interval_s)
        total_per_h = poll_per_h + webhook_pushes_per_h
        qps = total_per_h / 3600.0
        pct_std = (total_per_h / gh_std_limit) * 100.0
        pct_ent = (total_per_h / gh_ent_limit) * 100.0
        poll_results.append({
            "name": name,
            "qps": qps,
            "req_per_h": total_per_h,
            "pct_std": pct_std,
            "pct_ent": pct_ent,
        })

    # Part B: Monorepo Repo-Server rendering storm (schematic parameters)
    commits_per_h = 12  # 1 commit every 5 min
    cpu_per_render_s = 0.8  # CPU-seconds per Helm/Kustomize render
    wall_per_render_s = 1.6  # wall-clock seconds per render
    mem_per_subprocess_mib = 180.0
    base_pod_mem_mib = 512.0
    repo_replicas = 3
    parallelism_limit = 10  # --parallelismlimit=10 per replica
    total_workers = repo_replicas * parallelism_limit  # 30 concurrent renders
    unbounded_burst_forks = 50  # forks hitting one pod when parallelism_limit=0
    touched_apps_with_annotation = 5

    # Without manifest-generate-paths
    renders_h_no_ann = commits_per_h * n_apps
    renders_s_no_ann = renders_h_no_ann / 3600.0
    avg_cpu_no_ann = renders_s_no_ann * cpu_per_render_s
    burst_clear_s_no_ann = (n_apps * wall_per_render_s) / total_workers
    peak_mem_limited_mib = base_pod_mem_mib + parallelism_limit * mem_per_subprocess_mib
    peak_mem_unbounded_mib = base_pod_mem_mib + unbounded_burst_forks * mem_per_subprocess_mib

    # With manifest-generate-paths
    renders_h_ann = commits_per_h * touched_apps_with_annotation
    renders_s_ann = renders_h_ann / 3600.0
    avg_cpu_ann = renders_s_ann * cpu_per_render_s
    burst_clear_s_ann = wall_per_render_s  # 5 renders <= 30 workers -> 1 wave
    reduction_pct = (1.0 - renders_h_ann / renders_h_no_ann) * 100.0

    render_results = {
        "no_ann": {
            "renders_per_h": renders_h_no_ann,
            "renders_per_s": renders_s_no_ann,
            "avg_vcpu": avg_cpu_no_ann,
            "burst_clear_s": burst_clear_s_no_ann,
            "peak_mem_limited_gib": peak_mem_limited_mib / 1024.0,
            "peak_mem_unbounded_gib": peak_mem_unbounded_mib / 1024.0,
        },
        "with_ann": {
            "renders_per_h": renders_h_ann,
            "renders_per_s": renders_s_ann,
            "avg_vcpu": avg_cpu_ann,
            "burst_clear_s": burst_clear_s_ann,
            "reduction_pct": reduction_pct,
        },
    }
    return poll_results, render_results


def model_controller_sharding():
    """Model 2: Application Controller sharding memory, watch reconnect storm, and sync latency.

    Schematic baseline:
    - 120 clusters, 6,000 Applications (50 apps/cluster), 25 tracked K8s objects/app = 150,000 objects.
    - Unmanaged cluster noise (Events/EndpointSlices/Leases): 2,500 objects/cluster = 300,000 objects;
      with resource.exclusions removing 80% noise -> 500 objects/cluster = 60,000 objects.
    - Base memory per shard: 512 MiB; per-cluster watch overhead: 18 MiB.
    - Raw object footprint: 14 KiB/object; Go GC 2x effective RSS factor (GOGC=100) -> 28 KiB/object.
    - Sharding skew: legacy=1.45, consistent-hashing=1.15, round-robin=1.00 (for uniform clusters).
    - Full-fleet sync: --operation-processors=25 per shard, avg sync time=3.2 s/app.
    - Full-fleet reconcile: --status-processors=50 per shard, avg reconcile time=0.45 s/app.
    """
    n_clusters = 120
    n_apps = 6000
    objs_per_app = 25
    tracked_objs = n_apps * objs_per_app  # 150,000
    noise_raw = n_clusters * 2500         # 300,000
    noise_filtered = n_clusters * 500     # 60,000

    total_raw = tracked_objs + noise_raw            # 450,000
    total_filtered = tracked_objs + noise_filtered  # 210,000
    obj_reduction_pct = (1.0 - total_filtered / total_raw) * 100.0

    base_mib = 512.0
    per_cluster_mib = 18.0
    raw_kib_per_obj = 14.0
    eff_kib_per_obj = 28.0  # includes Go GC 2x headroom

    op_processors = 25
    status_processors = 50
    t_sync_s = 3.2
    t_reconcile_s = 0.45

    shard_counts = [1, 2, 4, 6, 8, 12]
    rows = []
    for s in shard_counts:
        avg_clusters = n_clusters / s
        avg_apps = n_apps / s
        avg_objs_raw = total_raw / s
        avg_objs_flt = total_filtered / s

        def mem_gib(objs, clusters, skew):
            # When S=1, skew is always 1.0
            k = 1.0 if s == 1 else skew
            mib = base_mib + (clusters * k) * per_cluster_mib + (objs * k) * eff_kib_per_obj / 1024.0
            return mib / 1024.0

        mem_raw_legacy = mem_gib(avg_objs_raw, avg_clusters, 1.45)
        mem_flt_legacy = mem_gib(avg_objs_flt, avg_clusters, 1.45)
        mem_flt_ch = mem_gib(avg_objs_flt, avg_clusters, 1.15)
        mem_flt_rr = mem_gib(avg_objs_flt, avg_clusters, 1.00)

        # Watch reconnect full re-List payload per shard (filtered, consistent-hashing max shard)
        k_ch = 1.0 if s == 1 else 1.15
        relist_raw_gib = (avg_objs_raw * k_ch * raw_kib_per_obj) / (1024.0 * 1024.0)
        relist_flt_gib = (avg_objs_flt * k_ch * raw_kib_per_obj) / (1024.0 * 1024.0)

        # Bottleneck shard sync & reconcile times (consistent-hashing skew)
        max_apps_ch = avg_apps * k_ch
        full_sync_min = (max_apps_ch * t_sync_s / op_processors) / 60.0
        full_reconcile_s = (max_apps_ch * t_reconcile_s) / status_processors

        rows.append({
            "shards": s,
            "avg_clusters": avg_clusters,
            "avg_apps": avg_apps,
            "mem_raw_legacy_gib": mem_raw_legacy,
            "mem_flt_legacy_gib": mem_flt_legacy,
            "mem_flt_ch_gib": mem_flt_ch,
            "mem_flt_rr_gib": mem_flt_rr,
            "relist_raw_gib": relist_raw_gib,
            "relist_flt_gib": relist_flt_gib,
            "full_sync_min": full_sync_min,
            "full_reconcile_s": full_reconcile_s,
        })

    return {
        "total_raw": total_raw,
        "total_filtered": total_filtered,
        "obj_reduction_pct": obj_reduction_pct,
        "rows": rows,
    }


def model_progressive_waves():
    """Model 3: 3-Wave Progressive Promotion (1 -> 10% -> 100%) vs All-at-Once blast radius.

    Fleet: C = 200 clusters.
    Given a bad change with probability p and conditional wave detection probabilities d_k:
        E[I | bad] = sum_{k=1}^{K} P(caught at wave k) * W_k + P(escapes all gates) * C
    Annual fleet releases: M = 500 releases/year.
    P(>=1 global outage/yr) = 1 - (1 - p * P_escape)^M
    """
    c_total = 200
    m_releases = 500

    # Cumulative cluster counts per wave
    w1, w2, w3 = 1, 20, 200  # 0.5%, 10%, 100%

    strategies = [
        ("全量同步 (AllAtOnce)", [(200, 0.0)], 1.0),
        ("三波次 + 弱门禁 (仅Pod Ready: d1=0.40, d2=0.30)", [(w1, 0.40), (w2, 0.30), (w3, 0.0)], 1.0),
        ("三波次 + 强门禁 (SLO+观察窗: d1=0.85, d2=0.80)", [(w1, 0.85), (w2, 0.80), (w3, 0.0)], 1.0),
        ("四波次 + 合入前门禁 (p降75%, 1->10->50->200)", [(1, 0.85), (10, 0.75), (50, 0.60), (200, 0.0)], 0.25),
    ]

    summary = []
    for name, waves, p_mult in strategies:
        rem = 1.0
        exp_cond = 0.0
        for idx, (cum_c, det) in enumerate(waves):
            if idx < len(waves) - 1:
                caught = rem * det
                exp_cond += caught * cum_c
                rem *= (1.0 - det)
            else:
                exp_cond += rem * cum_c
        escape_prob = rem
        # Evaluate at baseline p = 0.02 (2% defect rate before CI gate)
        p_eff = 0.02 * p_mult
        exp_per_release = p_eff * exp_cond
        annual_cluster_hits = m_releases * exp_per_release
        p_global_yr = 1.0 - (1.0 - p_eff * escape_prob) ** m_releases
        summary.append({
            "name": name,
            "exp_cond_clusters": exp_cond,
            "exp_cond_pct": (exp_cond / c_total) * 100.0,
            "escape_prob": escape_prob,
            "p_eff": p_eff,
            "exp_per_release": exp_per_release,
            "annual_cluster_hits": annual_cluster_hits,
            "p_global_yr_pct": p_global_yr * 100.0,
        })

    # Sweep p for AllAtOnce vs 3-Wave Strong Gate vs 3-Wave Weak Gate
    p_sweep = []
    for p in [0.005, 0.01, 0.02, 0.05, 0.10]:
        all_hit = p * 200.0
        weak_hit = p * summary[1]["exp_cond_clusters"]
        strong_hit = p * summary[2]["exp_cond_clusters"]
        all_yr = (1.0 - (1.0 - p) ** m_releases) * 100.0
        strong_yr = (1.0 - (1.0 - p * summary[2]["escape_prob"]) ** m_releases) * 100.0
        p_sweep.append({
            "p": p,
            "all_exp": all_hit,
            "weak_exp": weak_hit,
            "strong_exp": strong_hit,
            "all_yr_pct": all_yr,
            "strong_yr_pct": strong_yr,
        })

    return summary, p_sweep


def model_oci_vs_git_transfer():
    """Model 4: 200-cluster source distribution bandwidth (Full Git vs Shallow Git vs Flux OCI)."""
    n_clusters = 200
    full_mib = 350.0
    shallow_mib = 45.0
    oci_mib = 1.8
    link_gbps = 10.0  # 10 Gbps = 1,250 MB/s = 1,192.09 MiB/s
    link_mibs = (link_gbps * 1e9 / 8.0) / (1024.0 * 1024.0)

    modes = [
        ("Git 全量克隆 (Full Clone)", full_mib),
        ("Git 浅克隆 (depth=1)", shallow_mib),
        ("Flux OCIRepository (.tar.gz 制品)", oci_mib),
    ]
    out = []
    for name, per_cluster_mib in modes:
        total_mib = n_clusters * per_cluster_mib
        total_gib = total_mib / 1024.0
        wire_s = total_mib / link_mibs
        saving_pct = (1.0 - per_cluster_mib / full_mib) * 100.0
        out.append({
            "name": name,
            "per_cluster_mib": per_cluster_mib,
            "total_gib": total_gib,
            "wire_s": wire_s,
            "saving_pct": saving_pct,
        })
    return out


def fmt_prob_pct(pct):
    """Format probability percentage without misleading 100.00% rounding."""
    if pct >= 99.999:
        return ">99.999%"
    if pct >= 99.99:
        return f"{pct:.3f}%"
    return f"{pct:.2f}%"


if __name__ == "__main__":
    print("=== Model 1A: Git Polling QPS vs GitHub Rate Limits (2,000 Apps) ===")
    polls, renders = model_git_polling_and_rendering()
    for r in polls:
        print(
            f"  {r['name']:36s} | {r['qps']:6.2f} req/s | {r['req_per_h']:8.1f} req/h "
            f"| std5k={r['pct_std']:6.1f}% | ghec15k={r['pct_ent']:5.1f}%"
        )

    print("\n=== Model 1B: Monorepo Repo-Server Rendering Storm (12 commits/h, 3x10 workers) ===")
    na = renders["no_ann"]
    wa = renders["with_ann"]
    print(
        f"  无 manifest-generate-paths: {na['renders_per_h']:,} renders/h ({na['renders_per_s']:.2f}/s), "
        f"avg {na['avg_vcpu']:.2f} vCPU, 单次提交清空 {na['burst_clear_s']:.1f} s, "
        f"限流峰值内存 {na['peak_mem_limited_gib']:.2f} GiB, 无限制50并发 {na['peak_mem_unbounded_gib']:.2f} GiB"
    )
    print(
        f"  开 manifest-generate-paths: {wa['renders_per_h']:,} renders/h ({wa['renders_per_s']:.3f}/s), "
        f"avg {wa['avg_vcpu']:.3f} vCPU, 单次提交清空 {wa['burst_clear_s']:.1f} s, "
        f"降幅 {wa['reduction_pct']:.2f}%"
    )

    print("\n=== Model 2: Application Controller Sharding (120 Clusters, 6,000 Apps) ===")
    sh = model_controller_sharding()
    print(
        f"  对象总数: 无过滤={sh['total_raw']:,}, 开 resource.exclusions={sh['total_filtered']:,} "
        f"(降幅 {sh['obj_reduction_pct']:.1f}%)"
    )
    for r in sh["rows"]:
        print(
            f"  S={r['shards']:2d} | {r['avg_clusters']:5.1f} cls/sh | {r['avg_apps']:6.1f} apps/sh "
            f"| Raw(leg)={r['mem_raw_legacy_gib']:5.2f} GiB | Flt(leg)={r['mem_flt_legacy_gib']:5.2f} GiB "
            f"| Flt(CH)={r['mem_flt_ch_gib']:5.2f} GiB | Flt(RR)={r['mem_flt_rr_gib']:5.2f} GiB "
            f"| ReList(CH)={r['relist_flt_gib']:.2f} GiB (raw {r['relist_raw_gib']:.2f}) "
            f"| FullSync={r['full_sync_min']:5.2f} min | FullRec={r['full_reconcile_s']:5.1f} s"
        )

    print("\n=== Model 3: Progressive Waves vs All-at-Once (200 Clusters, p=2%, 500 rel/yr) ===")
    ms, ps = model_progressive_waves()
    for r in ms:
        print(
            f"  {r['name']:46s} | E[I|bad]={r['exp_cond_clusters']:6.2f} ({r['exp_cond_pct']:6.2f}%) "
            f"| escape={r['escape_prob']*100:5.2f}% | E[I]={r['exp_per_release']:.3f} "
            f"| annual={r['annual_cluster_hits']:7.1f} | P(global/yr)={fmt_prob_pct(r['p_global_yr_pct']):>8s}"
        )
    print("\n--- Model 3B: Defect Probability p Sweep (200 Clusters, 500 rel/yr) ---")
    for r in ps:
        print(
            f"  p={r['p']*100:4.1f}% | All={r['all_exp']:5.2f} cls | Weak3W={r['weak_exp']:5.2f} cls "
            f"| Strong3W={r['strong_exp']:5.3f} cls | P_yr(All)={fmt_prob_pct(r['all_yr_pct']):>8s} "
            f"| P_yr(Strong3W)={fmt_prob_pct(r['strong_yr_pct']):>8s}"
        )

    print("\n=== Model 4: 200-Cluster Source Transfer (Git Full vs Shallow vs Flux OCI) ===")
    for r in model_oci_vs_git_transfer():
        print(
            f"  {r['name']:34s} | {r['per_cluster_mib']:6.1f} MiB/cls | total={r['total_gib']:6.2f} GiB "
            f"| 10G wire={r['wire_s']:5.2f} s | saving={r['saving_pct']:5.2f}%"
        )
