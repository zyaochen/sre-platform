#!/usr/bin/env python3
"""Reproducible arithmetic models for PLT-08: Break-Glass & Emergency Delivery.

Pure Python standard library only. Prints every numeric result used in
book/08-break-glass-emergency-delivery.md and figures/08-break-glass-emergency-delivery/*.json.

Usage:
    python3 calc/08.py
"""

import math


def annual_error_budget_minutes(slo: float) -> float:
    """Return annual error budget in minutes for a 365-day year.

    Formula: Budget = 365 * 24 * 60 * (1 - SLO).
    """
    return 365.0 * 24.0 * 60.0 * (1.0 - slo)


def model_1_mitigation_latency_and_budget():
    """Model 1: Sev-1 mitigation latency breakdown vs annual SLO error budget
    and k-of-n dual-approval waiting time / lockout probability.

    Parameters are illustrative engineering baselines anchored to standard
    CI/CD build queues, GitOps polling intervals, and exponential responder times.
    """
    budget_999 = annual_error_budget_minutes(0.999)
    budget_9995 = annual_error_budget_minutes(0.9995)
    budget_9999 = annual_error_budget_minutes(0.9999)
    budget_99995 = annual_error_budget_minutes(0.99995)

    # (name, detect, approve, auth, build_deliver, converge) in minutes
    paths = [
        ("常规 CI/CD + GitOps（控制面正常）", 3.0, 8.0, 0.5, 18.0, 5.5),
        ("常规路径（IdP/CI 降级拥塞）", 3.0, 15.0, 12.0, 32.0, 8.0),
        ("无预建破窗（临时找 Root + Webhook 死锁）", 3.0, 25.0, 8.0, 24.0, 6.0),
        ("Tier-0 离线硬件密钥 + 静态逃生开关", 3.0, 6.0, 1.0, 0.5, 1.0),
        ("Tier-1 值班日历 JIT + 离线回滚包", 3.0, 1.0, 0.5, 1.5, 2.0),
    ]

    path_rows = []
    for name, d, a, au, bd, cv in paths:
        total = d + a + au + bd + cv
        pct_9999 = (total / budget_9999) * 100.0
        pct_99995 = (total / budget_99995) * 100.0
        path_rows.append(
            {
                "name": name,
                "detect": d,
                "approve": a,
                "auth": au,
                "deliver": bd,
                "converge": cv,
                "total": total,
                "pct_9999": pct_9999,
                "pct_99995": pct_99995,
            }
        )

    # Order statistics for k-of-n exponential approvers (mean m = 12 min)
    # and lockout probability when each approver is unreachable with q = 0.15.
    mean_resp = 12.0
    q_unreach = 0.15
    approver_rows = []
    for label, k, n in [
        ("2-of-2 串行/固定双审", 2, 2),
        ("2-of-3 池化双审", 2, 3),
        ("2-of-5 池化双审", 2, 5),
        ("1-of-3 单审 + 事后审计", 1, 3),
    ]:
        # E[T_(k)] = sum_{i=0}^{k-1} mean_resp / (n - i)
        expected_wait = sum(mean_resp / (n - i) for i in range(k))
        # P(fewer than k reachable) = sum_{r=0}^{k-1} C(n,r) (1-q)^r q^(n-r)
        p_lockout = sum(
            math.comb(n, r) * ((1.0 - q_unreach) ** r) * (q_unreach ** (n - r))
            for r in range(k)
        )
        approver_rows.append(
            {
                "label": label,
                "k": k,
                "n": n,
                "expected_wait": expected_wait,
                "lockout_pct": p_lockout * 100.0,
            }
        )

    return {
        "budgets": {
            "99.9%": budget_999,
            "99.95%": budget_9995,
            "99.99%": budget_9999,
            "99.995%": budget_99995,
        },
        "paths": path_rows,
        "approvers": approver_rows,
    }


def model_2_jit_ttl_and_shamir():
    """Model 2: JIT privilege TTL exposure window, manual-revoke residual risk,
    and k-of-n hardware MFA / Shamir share availability (anchored to AWS 8-MFA
    limit and HashiCorp Vault operator generate-root quorum).
    """
    engineers = 40
    invocations_per_year = 24
    active_hours = 0.5  # 30 min actual mitigation work
    hours_per_year = 8760.0
    standing_hours = engineers * hours_per_year  # 350,400 person-hours/year

    ttl_configs = [
        ("常驻永久超级权限（40 人）", standing_hours, standing_hours - invocations_per_year * active_hours, None),
        ("静态破窗账号（人工回收均值 72 h）", invocations_per_year * 72.0, invocations_per_year * (72.0 - active_hours), 72.0),
        ("JIT 自动到期（TTL = 24 h）", invocations_per_year * 24.0, invocations_per_year * (24.0 - active_hours), 24.0),
        ("JIT 自动到期（TTL = 4 h）", invocations_per_year * 4.0, invocations_per_year * (4.0 - active_hours), 4.0),
        ("JIT 自动到期（TTL = 1 h，推荐基线）", invocations_per_year * 1.0, invocations_per_year * (1.0 - active_hours), 1.0),
    ]

    ttl_rows = []
    for name, total_h, idle_h, ttl in ttl_configs:
        reduction_pct = (1.0 - total_h / standing_hours) * 100.0
        reduction_factor = standing_hours / total_h
        # Probability repair exceeds TTL under Exponential(mean=0.5 h)
        renew_pct = math.exp(-ttl / active_hours) * 100.0 if ttl is not None else 0.0
        ttl_rows.append(
            {
                "name": name,
                "total_h": total_h,
                "idle_h": idle_h,
                "reduction_pct": reduction_pct,
                "reduction_factor": reduction_factor,
                "renew_pct": renew_pct,
            }
        )

    # Residual unrevoked privilege risk when manual revoke misses with p_miss = 0.15
    p_miss_manual = 0.15
    p_miss_auto = 0.002  # 99.8% automated controller revocation coverage
    p_year_leak_manual = (1.0 - (1.0 - p_miss_manual) ** invocations_per_year) * 100.0
    p_year_leak_auto = (1.0 - (1.0 - p_miss_auto) ** invocations_per_year) * 100.0

    # Shamir / Hardware MFA quorum availability (single share/device loss p = 0.05)
    p_loss = 0.05
    quorum_rows = []
    for label, k, n in [
        ("单硬件 MFA / 单人保管 (1-of-1)", 1, 1),
        ("双硬件 MFA 备份 (1-of-2)", 1, 2),
        ("三人双签 / Vault 2-of-3 门限", 2, 3),
        ("五人双签 / Vault 2-of-5 门限", 2, 5),
        ("五人三签 / Vault 3-of-5 门限", 3, 5),
        ("八设备冗余 / AWS 1-of-8 上限", 1, 8),
    ]:
        p_lockout = sum(
            math.comb(n, r) * ((1.0 - p_loss) ** r) * (p_loss ** (n - r))
            for r in range(k)
        )
        quorum_rows.append(
            {
                "label": label,
                "k": k,
                "n": n,
                "avail_pct": (1.0 - p_lockout) * 100.0,
                "lockout_pct": p_lockout * 100.0,
                "single_insider_blocked": k >= 2,
            }
        )

    return {
        "standing_hours": standing_hours,
        "ttl_rows": ttl_rows,
        "p_year_leak_manual": p_year_leak_manual,
        "p_year_leak_auto": p_year_leak_auto,
        "quorum_rows": quorum_rows,
    }


def model_3_survival_and_offline_bundle():
    """Model 3: Control-plane serial dependency survival probability during
    regional/IdP/CI impairment + offline rollback bundle storage sizing.
    """
    # Conditional component availability during a major control-plane incident (illustrative)
    comp = {
        "IdP/SSO": 0.60,
        "Git": 0.75,
        "CI_Builder": 0.65,
        "Ext_Registry": 0.70,
        "GitOps_Hub": 0.75,
        "Webhook": 0.80,
        "K8s_API": 0.95,
        "Local_Mirror": 0.99,
        "DataPlane_Lever": 0.995,
    }

    chains = [
        ("常规全链路 CI/CD + GitOps", ["IdP/SSO", "Git", "CI_Builder", "Ext_Registry", "GitOps_Hub", "Webhook", "K8s_API"]),
        ("跳过 CI 构建（Git Revert + GitOps）", ["IdP/SSO", "Git", "GitOps_Hub", "Webhook", "K8s_API"]),
        ("直连集群但受 Webhook 阻拦", ["IdP/SSO", "Webhook", "K8s_API"]),
        ("离线凭据 + 豁免 Webhook + 本地回滚包", ["K8s_API", "Local_Mirror"]),
        ("数据面预置静态逃生开关（Zonal Shift / LKG）", ["DataPlane_Lever"]),
    ]

    chain_rows = []
    for name, keys in chains:
        surv = 1.0
        for k in keys:
            surv *= comp[k]
        chain_rows.append(
            {
                "name": name,
                "hops": len(keys),
                "survival_pct": surv * 100.0,
                "blocked_pct": (1.0 - surv) * 100.0,
            }
        )

    # Offline bundle footprint for 200 services, 3 LKG revisions
    n_svc = 200
    revs = 3
    manifest_kib_per_rev = 45.0
    total_manifest_mib = (n_svc * revs * manifest_kib_per_rev) / 1024.0

    # Unique image delta per revision = 350 MiB, 50% shared base-layer dedup
    img_mib_raw = n_svc * revs * 350.0
    img_gib_raw = img_mib_raw / 1024.0
    img_gib_dedup = img_gib_raw * 0.5
    # Illustrative S3 Standard price: 0.023 USD/GiB-month (AWS us-east-1 baseline, 2026-12)
    monthly_cost_usd = img_gib_dedup * 0.023

    return {
        "chains": chain_rows,
        "manifest_mib": total_manifest_mib,
        "img_gib_raw": img_gib_raw,
        "img_gib_dedup": img_gib_dedup,
        "monthly_cost_usd": monthly_cost_usd,
    }


def model_4_reconciliation_backfill_and_drift():
    """Model 4: Auto-reconciliation overwrite latency, Flux resume stale-artifact
    race probability (matching Flux #6168 mechanism), and forgotten-pause drift
    accumulation across pause durations.
    """
    # Overwrite race
    selfheal_watch_s = 5.0
    poll_interval_s = 180.0
    poll_expected_overwrite_s = poll_interval_s / 2.0

    # Flux resume race: source poll T_src = 60 s, operator resumes dt = 20 s after merge
    t_src = 60.0
    dt_resume = 20.0
    p_stale_resume = max(0.0, 1.0 - dt_resume / t_src) * 100.0
    max_stale_window_s = t_src - dt_resume
    median_stale_window_s = max_stale_window_s / 2.0

    # Forgotten pause drift accumulation: mu = 0.4 Git changes/day per app
    mu_per_day = 0.40
    durations_h = [4.0, 12.0, 24.0, 72.0, 168.0, 720.0]
    drift_rows = []
    for h in durations_h:
        days = h / 24.0
        exp_commits = mu_per_day * days
        p_collide = (1.0 - math.exp(-exp_commits)) * 100.0
        drift_rows.append(
            {
                "hours": h,
                "days": days,
                "exp_commits": exp_commits,
                "p_collide_pct": p_collide,
            }
        )

    # Fleet zombie-pause accumulation (500 apps, 6 pauses/month = 72 pauses/year)
    pauses_per_year = 72
    p_forget_no_guard = 0.12
    p_forget_with_sla = 0.005
    zombies_no_guard = pauses_per_year * p_forget_no_guard
    zombies_with_sla = pauses_per_year * p_forget_with_sla
    zombie_reduction = zombies_no_guard / zombies_with_sla

    return {
        "selfheal_watch_s": selfheal_watch_s,
        "poll_expected_overwrite_s": poll_expected_overwrite_s,
        "p_stale_resume_pct": p_stale_resume,
        "max_stale_window_s": max_stale_window_s,
        "median_stale_window_s": median_stale_window_s,
        "drift_rows": drift_rows,
        "zombies_no_guard": zombies_no_guard,
        "zombies_with_sla": zombies_with_sla,
        "zombie_reduction": zombie_reduction,
    }


def model_5_scenario_5_4():
    """Model 5: Section 5.4 constructed scenario (200-service payment platform,
    99.99% SLO = 52.56 min/yr) comparing No-BG, BG-with-72h-Forgotten-Pause,
    and BG-with-24h-Backfill-SLA.
    """
    budget = annual_error_budget_minutes(0.9999)
    t_no_bg = 66.0
    t_bg_first = 8.0
    t_blind_resume_second = 18.5
    t_bg_forgotten_total = t_bg_first + t_blind_resume_second

    return {
        "budget_9999": budget,
        "no_bg_min": t_no_bg,
        "no_bg_pct": t_no_bg / budget * 100.0,
        "bg_sla_min": t_bg_first,
        "bg_sla_pct": t_bg_first / budget * 100.0,
        "second_outage_min": t_blind_resume_second,
        "second_outage_pct": t_blind_resume_second / budget * 100.0,
        "bg_forgotten_min": t_bg_forgotten_total,
        "bg_forgotten_pct": t_bg_forgotten_total / budget * 100.0,
    }


def main():
    print("=== MODEL 1: MITIGATION LATENCY & ANNUAL ERROR BUDGET ===")
    m1 = model_1_mitigation_latency_and_budget()
    for k, v in m1["budgets"].items():
        print(f"  SLO {k}: {v:.2f} min/yr")
    for r in m1["paths"]:
        print(
            f"  {r['name']}: total={r['total']:.1f} min "
            f"(detect={r['detect']}, approve={r['approve']}, auth={r['auth']}, "
            f"deliver={r['deliver']}, converge={r['converge']}) | "
            f"99.99%={r['pct_9999']:.2f}% | 99.995%={r['pct_99995']:.2f}%"
        )
    speedup_norm = m1["paths"][0]["total"] / m1["paths"][4]["total"]
    speedup_deg = m1["paths"][1]["total"] / m1["paths"][4]["total"]
    print(f"  Tier-1 speedup vs normal CI/CD: {speedup_norm:.2f}x | vs degraded: {speedup_deg:.2f}x")
    print("  -- Approver Wait & Lockout (m=12 min, q=15%) --")
    for a in m1["approvers"]:
        print(
            f"  {a['label']}: E[wait]={a['expected_wait']:.2f} min | "
            f"lockout={a['lockout_pct']:.3f}%"
        )

    print("\n=== MODEL 2: JIT TTL EXPOSURE & SHAMIR/MFA QUORUM ===")
    m2 = model_2_jit_ttl_and_shamir()
    print(f"  Standing baseline: {m2['standing_hours']:,.1f} person-hours/yr")
    for r in m2["ttl_rows"]:
        print(
            f"  {r['name']}: total={r['total_h']:,.1f} h | idle={r['idle_h']:,.1f} h | "
            f"reduction={r['reduction_pct']:.4f}% ({r['reduction_factor']:,.1f}x) | "
            f"renew_prob={r['renew_pct']:.2f}%"
        )
    print(
        f"  Annual >=1 unrevoked backdoor prob: manual(15%)={m2['p_year_leak_manual']:.2f}% "
        f"vs auto-JIT(0.2%)={m2['p_year_leak_auto']:.2f}%"
    )
    print("  -- Quorum Availability (p_loss=5%) --")
    for q in m2["quorum_rows"]:
        print(
            f"  {q['label']}: avail={q['avail_pct']:.5f}% | "
            f"lockout={q['lockout_pct']:.5f}% | blocks_single_insider={q['single_insider_blocked']}"
        )

    print("\n=== MODEL 3: SURVIVAL PROBABILITY & OFFLINE BUNDLE ===")
    m3 = model_3_survival_and_offline_bundle()
    for c in m3["chains"]:
        print(
            f"  {c['name']} ({c['hops']} hops): survival={c['survival_pct']:.2f}% | "
            f"blocked={c['blocked_pct']:.2f}%"
        )
    ratio_offline = m3["chains"][3]["survival_pct"] / m3["chains"][0]["survival_pct"]
    ratio_static = m3["chains"][4]["survival_pct"] / m3["chains"][0]["survival_pct"]
    print(f"  Offline vs CI/CD survival gain: {ratio_offline:.2f}x | Static lever gain: {ratio_static:.2f}x")
    print(
        f"  Offline bundle (200 svc x 3 rev): manifests={m3['manifest_mib']:.2f} MiB | "
        f"images_raw={m3['img_gib_raw']:.2f} GiB | images_dedup={m3['img_gib_dedup']:.2f} GiB | "
        f"storage_cost={m3['monthly_cost_usd']:.2f} USD/month"
    )

    print("\n=== MODEL 4: RECONCILIATION BACKFILL & FORGOTTEN PAUSE ===")
    m4 = model_4_reconciliation_backfill_and_drift()
    print(
        f"  Overwrite: Watch selfHeal={m4['selfheal_watch_s']:.1f} s | "
        f"Poll(180s) expected={m4['poll_expected_overwrite_s']:.1f} s"
    )
    print(
        f"  Flux resume stale race (T_src=60s, dt=20s): P_stale={m4['p_stale_resume_pct']:.2f}% | "
        f"median_win={m4['median_stale_window_s']:.1f} s | max_win={m4['max_stale_window_s']:.1f} s"
    )
    for d in m4["drift_rows"]:
        print(
            f"  Pause {d['hours']:5.1f} h ({d['days']:5.2f} d): "
            f"E[commits]={d['exp_commits']:.2f} | P(collide)={d['p_collide_pct']:.4f}%"
        )
    print(
        f"  Fleet zombie pauses/yr (72 pauses/yr): no_guard={m4['zombies_no_guard']:.2f} vs "
        f"24h_SLA={m4['zombies_with_sla']:.2f} ({m4['zombie_reduction']:.1f}x reduction)"
    )

    print("\n=== MODEL 5: SECTION 5.4 SCENARIO ===")
    m5 = model_5_scenario_5_4()
    print(
        f"  No-BG={m5['no_bg_min']:.1f} min ({m5['no_bg_pct']:.2f}%) | "
        f"BG+24hSLA={m5['bg_sla_min']:.1f} min ({m5['bg_sla_pct']:.2f}%) | "
        f"SecondOutage={m5['second_outage_min']:.1f} min ({m5['second_outage_pct']:.2f}%) | "
        f"BG+72hForgotten={m5['bg_forgotten_min']:.1f} min ({m5['bg_forgotten_pct']:.2f}%)"
    )


if __name__ == "__main__":
    main()
