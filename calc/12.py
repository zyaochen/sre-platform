#!/usr/bin/env python3
"""Reproducible arithmetic models for PLT-12: Internal Developer Platform (IDP) Reliability Boundaries.

Pure Python standard library. Run directly (`python3 calc/12.py`) to verify every
computed figure and table in PLT-12.
"""

import math


def erlang_c_wait_hours(lam_per_hr: float, mu_per_hr: float, servers: int) -> float:
    """Return expected queue wait time W_q (hours) for an M/M/c queue using Erlang-C.

    Args:
        lam_per_hr: Arrival rate (requests/hour).
        mu_per_hr: Service rate per server (requests/hour).
        servers: Number of parallel servers c.

    Returns:
        Expected waiting time in queue W_q in hours (math.inf if rho >= 1).
    """
    a = lam_per_hr / mu_per_hr
    rho = a / servers
    if rho >= 1.0:
        return math.inf
    sum_terms = sum((a**k) / math.factorial(k) for k in range(servers))
    last_term = (a**servers) / (math.factorial(servers) * (1.0 - rho))
    p0 = 1.0 / (sum_terms + last_term)
    p_wait = last_term * p0
    return p_wait / (servers * mu_per_hr - lam_per_hr)


def model_template_rollout_blast_radius() -> dict:
    """Model 1: Synchronous blast radius of a defective shared template across N=200 services.

    Compares four distribution modes when a latent breaking default is introduced at t=0:
      1. Floating GitOps main (`ref=main`, 5-min reconciliation interval):
         all N=200 services absorb the defect within 0.083 h (5 min).
      2. Floating SemVer patch range (`~2.4.0`, CI rebuild Poisson rate lambda=0.05/h, i.e., 1.2/day):
         E[affected(t)] = N * (1 - exp(-lambda * t)).
      3. Pinned SemVer + uncapped Renovate automerge (prHourlyLimit=40, no minimumReleaseAge):
         min(N, 40 * t).
      4. Pinned SemVer + ringed progressive rollout (Ring 0 canary = 5 services = 2.5%,
         minimumReleaseAge = 72 h, wave rate = 10 services/h after soak with auto-halt).

    Annual risk under M=24 template releases/year and latent defect probability q=0.05/release
    (1.20 defects/year), with detection latency mix:
      50% detected at 0.5 h, 30% at 4 h, 15% at 24 h, 5% at 96 h (escapes 72 h soak).
    Fleet-wide incident defined as >= 20% of fleet (40 services) simultaneously affected.
    """
    n_services = 200
    lam_ci = 1.2 / 24.0  # 0.05 /h per service
    uncapped_rate = 40.0  # PRs merged/hour
    canary_size = 5  # 2.5%
    soak_hours = 72.0
    wave_rate_after_soak = 10.0  # prConcurrentLimit=10, ~10 services/h after soak

    horizons_h = [0.5, 2.0, 4.0, 12.0, 24.0, 72.0, 96.0]
    rows = []
    for t in horizons_h:
        f_main = float(n_services)
        f_patch = n_services * (1.0 - math.exp(-lam_ci * t))
        f_uncapped = min(float(n_services), uncapped_rate * t)
        if t <= soak_hours:
            f_ringed = float(canary_size)
        else:
            f_ringed = min(
                float(n_services),
                canary_size + wave_rate_after_soak * (t - soak_hours),
            )
        rows.append(
            {
                "t_h": t,
                "floating_main": f_main,
                "floating_main_pct": 100.0 * f_main / n_services,
                "floating_patch": f_patch,
                "floating_patch_pct": 100.0 * f_patch / n_services,
                "pinned_uncapped": f_uncapped,
                "pinned_uncapped_pct": 100.0 * f_uncapped / n_services,
                "pinned_ringed": f_ringed,
                "pinned_ringed_pct": 100.0 * f_ringed / n_services,
            }
        )

    releases_per_year = 24
    defect_prob = 0.05
    expected_defects_yr = releases_per_year * defect_prob  # 1.20 /yr
    latency_mix = [(0.5, 0.50), (4.0, 0.30), (24.0, 0.15), (96.0, 0.05)]
    mttr_rollback_h = {
        "floating_main": 1.5,
        "floating_patch": 2.0,
        "pinned_uncapped": 1.2,
        "pinned_ringed": 0.5,
    }

    annual = {}
    for mode in ("floating_main", "floating_patch", "pinned_uncapped", "pinned_ringed"):
        exp_affected_per_defect = 0.0
        fleet_wide_prob_given_defect = 0.0
        for t_det, weight in latency_mix:
            if mode == "floating_main":
                aff = float(n_services)
            elif mode == "floating_patch":
                aff = n_services * (1.0 - math.exp(-lam_ci * t_det))
            elif mode == "pinned_uncapped":
                aff = min(float(n_services), uncapped_rate * t_det)
            else:
                aff = (
                    float(canary_size)
                    if t_det <= soak_hours
                    else min(
                        float(n_services),
                        canary_size + wave_rate_after_soak * (t_det - soak_hours),
                    )
                )
            exp_affected_per_defect += weight * aff
            if aff >= 0.20 * n_services:
                fleet_wide_prob_given_defect += weight

        fleet_incidents_yr = expected_defects_yr * fleet_wide_prob_given_defect
        p_at_least_one_fleet = 1.0 - math.exp(-fleet_incidents_yr)
        svc_outage_hrs_yr = expected_defects_yr * exp_affected_per_defect * mttr_rollback_h[mode]
        annual[mode] = {
            "exp_affected_per_defect": exp_affected_per_defect,
            "fleet_wide_incidents_yr": fleet_incidents_yr,
            "p_fleet_incident_yr_pct": 100.0 * p_at_least_one_fleet,
            "svc_outage_hrs_yr": svc_outage_hrs_yr,
        }

    return {"n_services": n_services, "timeline": rows, "annual": annual}


def model_ticket_vs_golden_path_toil() -> dict:
    """Model 2: TicketOps vs Naive Self-Service vs Guarded Golden Path lead time & Toil %.

    Platform team: P = 4 engineers * 40 h/week = 160 eng-h/week.
    Google SRE Toil cap: 50% (80 h/week max operational toil).
    Demand: lambda_0 = 0.15 platform requests / (service * week).

    Modes:
      1. TicketOps:
         - 100% requests handled manually by platform engineers, mean service time = 4.0 h/ticket.
         - Baseline cluster/on-call toil = 20 h/week (12.5% of team, 5 h/eng/week).
         - M/M/c Erlang-C queue with c=4 engineers, net available workweek = 35 h/eng/week
           (140 h/week max ticket capacity before saturation at N=233.3 services).
      2. Naive Self-Service (portal without admission/schema guardrails):
         - 85% self-served by developers (0.25 h), 15% escalated to platform tickets (4.0 h).
         - 12% of self-service actions produce production misconfigs requiring 5.0 h platform
           firefighting/remediation each.
         - Baseline cluster + portal ops toil = 24 h/week (6 h/eng/week -> 34 h/eng/week net).
      3. Guarded Golden Path (Scaffolder + schema + CEL ValidatingAdmissionPolicy + escape hatch):
         - 90% self-served on golden path (0.35 h including CI + policy gate).
         - 10% escape-hatch / custom architecture reviews handled by platform (3.0 h).
         - Misconfig escape rate drops to 1.0% (2.5 h remediation).
         - Baseline cluster + template ops toil = 24 h/week (6 h/eng/week -> 34 h/eng/week net).
    """
    p_eng = 4
    hrs_per_eng = 40.0
    total_cap = p_eng * hrs_per_eng  # 160 h/week
    req_per_svc_wk = 0.15
    scales = [50, 100, 150, 200, 225, 250, 300, 400]

    results = []
    for n_svc in scales:
        req_wk = n_svc * req_per_svc_wk

        # 1. TicketOps
        t_base = 20.0
        t_ticket_hrs = req_wk * 4.0
        t_toil_hrs = t_base + t_ticket_hrs
        t_toil_pct = 100.0 * t_toil_hrs / total_cap
        avail_wk_t = hrs_per_eng - (t_base / p_eng)  # 35 h/eng/week
        lam_hr_t = req_wk / avail_wk_t
        mu_hr_t = 1.0 / 4.0
        wq_t = erlang_c_wait_hours(lam_hr_t, mu_hr_t, p_eng)
        lead_t = wq_t + 4.0

        # 2. Naive Self-Service
        n_base = 24.0
        n_self_req = req_wk * 0.85
        n_esc_req = req_wk * 0.15
        n_misconfig = n_self_req * 0.12
        n_platform_hrs = n_esc_req * 4.0 + n_misconfig * 5.0
        n_toil_hrs = n_base + n_platform_hrs
        n_toil_pct = 100.0 * n_toil_hrs / total_cap
        avail_wk_n = hrs_per_eng - (n_base / p_eng)  # 34 h/eng/week
        lam_hr_n = (n_esc_req + n_misconfig) / avail_wk_n
        mean_svc_n = n_platform_hrs / (n_esc_req + n_misconfig)
        wq_n = erlang_c_wait_hours(lam_hr_n, 1.0 / mean_svc_n, p_eng)
        lead_n = 0.85 * 0.25 + 0.15 * (wq_n + 4.0)

        # 3. Guarded Golden Path
        g_base = 24.0
        g_self_req = req_wk * 0.90
        g_esc_req = req_wk * 0.10
        g_misconfig = g_self_req * 0.01
        g_platform_hrs = g_esc_req * 3.0 + g_misconfig * 2.5
        g_toil_hrs = g_base + g_platform_hrs
        g_toil_pct = 100.0 * g_toil_hrs / total_cap
        avail_wk_g = hrs_per_eng - (g_base / p_eng)  # 34 h/eng/week
        lam_hr_g = (g_esc_req + g_misconfig) / avail_wk_g
        mean_svc_g = g_platform_hrs / (g_esc_req + g_misconfig)
        wq_g = erlang_c_wait_hours(lam_hr_g, 1.0 / mean_svc_g, p_eng)
        lead_g = 0.90 * 0.35 + 0.10 * (wq_g + 3.0)

        results.append(
            {
                "n_svc": n_svc,
                "req_wk": req_wk,
                "ticket_toil_hrs": t_toil_hrs,
                "ticket_toil_pct": t_toil_pct,
                "ticket_wq_h": wq_t,
                "ticket_lead_h": lead_t,
                "naive_toil_hrs": n_toil_hrs,
                "naive_toil_pct": n_toil_pct,
                "naive_misconfig_wk": n_misconfig,
                "naive_lead_h": lead_n,
                "guarded_toil_hrs": g_toil_hrs,
                "guarded_toil_pct": g_toil_pct,
                "guarded_misconfig_wk": g_misconfig,
                "guarded_lead_h": lead_g,
            }
        )

    n_cap_ticket = (80.0 - 20.0) / (req_per_svc_wk * 4.0)
    n_cap_naive = (80.0 - 24.0) / (req_per_svc_wk * (0.15 * 4.0 + 0.85 * 0.12 * 5.0))
    n_cap_guarded = (80.0 - 24.0) / (req_per_svc_wk * (0.10 * 3.0 + 0.90 * 0.01 * 2.5))

    return {
        "rows": results,
        "n_cap_50pct": {
            "ticket": n_cap_ticket,
            "naive": n_cap_naive,
            "guarded": n_cap_guarded,
        },
    }


def model_leaky_abstraction_mttr() -> dict:
    """Model 3: Incident MTTR breakdown under three abstraction transparency tiers.

    Monthly error budget for 99.9% SLO (30 days = 43,200 min) = 43.2 min.
    Compares:
      1. Opaque black-box template (no local render, no escape hatch):
         diagnose 45m + platform ticket wait 120m + template release & QA 90m + redeploy 15m = 270m.
      2. Semi-transparent template (local `helm template`, still gated on central template release):
         diagnose 15m + platform review & merge 60m + template release 45m + redeploy 15m = 135m.
      3. Tiered contract + controlled escape hatch (bounded override within CEL policy):
         diagnose 10m + override PR & automated policy check 15m + canary rollout 10m = 35m.
    """
    budget_999_min = 43.2
    tiers = [
        {
            "name": "黑盒模板（无逃生舱）",
            "diagnose_m": 45,
            "wait_or_pr_m": 120,
            "release_m": 90,
            "deploy_m": 15,
        },
        {
            "name": "半透明模板（需中心发版）",
            "diagnose_m": 15,
            "wait_or_pr_m": 60,
            "release_m": 45,
            "deploy_m": 15,
        },
        {
            "name": "三层契约+受控逃生舱",
            "diagnose_m": 10,
            "wait_or_pr_m": 15,
            "release_m": 0,
            "deploy_m": 10,
        },
    ]
    for t in tiers:
        total = t["diagnose_m"] + t["wait_or_pr_m"] + t["release_m"] + t["deploy_m"]
        t["total_m"] = total
        t["total_h"] = total / 60.0
        t["budget_999_ratio"] = total / budget_999_min
    return {"budget_999_min": budget_999_min, "tiers": tiers}


def model_guardrail_reliability_and_cost() -> dict:
    """Model 4: Production reliability and FinOps cost leakage prevented by admission guardrails.

    Illustrative fleet of 200 services (30% Tier-1 = 60 services, 70% Tier-2 = 140 services).
    Illustrative cloud unit pricing (marked as illustrative in prose, anchored to typical
    managed PostgreSQL on-demand pricing as of Dec 2026):
      - Standard non-prod DB (`2 vCPU / 4 GiB`, illustrative): 65 USD/month
      - Oversized self-provisioned DB (`16 vCPU / 128 GiB`, illustrative): 1,450 USD/month
      - Monthly waste per oversized non-prod DB: 1,385 USD/month
    """
    n_total = 200
    n_tier1 = 60
    no_pdb_unprotected = int(n_total * 0.15)  # 30
    no_az_tier1 = int(n_tier1 * 0.20)  # 12
    az_outage_min = 60.0
    single_az_svc_min_yr = no_az_tier1 * az_outage_min  # 720 service-min/yr
    monthly_budget_ratio = az_outage_min / 43.2  # 1.3889x

    std_db_usd = 65.0
    big_db_usd = 1450.0
    delta_db_usd = big_db_usd - std_db_usd  # 1,385 USD/month
    mis_sized_before = int(n_total * 0.10)  # 20
    mis_sized_after = 2  # 90% blocked
    waste_before_mo = mis_sized_before * delta_db_usd
    waste_after_mo = mis_sized_after * delta_db_usd
    saved_mo = waste_before_mo - waste_after_mo
    saved_yr = saved_mo * 12.0

    return {
        "no_pdb_before": no_pdb_unprotected,
        "no_az_tier1_before": no_az_tier1,
        "single_az_svc_min_yr": single_az_svc_min_yr,
        "az_budget_ratio": monthly_budget_ratio,
        "delta_db_usd": delta_db_usd,
        "mis_sized_before": mis_sized_before,
        "mis_sized_after": mis_sized_after,
        "waste_before_mo": waste_before_mo,
        "waste_before_yr": waste_before_mo * 12.0,
        "waste_after_mo": waste_after_mo,
        "saved_mo": saved_mo,
        "saved_yr": saved_yr,
    }


if __name__ == "__main__":
    print("=== Model 1: Shared Template Rollout Blast Radius (N=200 services) ===")
    m1 = model_template_rollout_blast_radius()
    print(f"{'t(h)':>6} | {'main':>13} | {'~2.4.0':>13} | {'pin+uncap':>13} | {'pin+ring':>13}")
    for r in m1["timeline"]:
        print(
            f"{r['t_h']:6.1f} | "
            f"{r['floating_main']:5.1f}({r['floating_main_pct']:5.1f}%) | "
            f"{r['floating_patch']:5.1f}({r['floating_patch_pct']:5.1f}%) | "
            f"{r['pinned_uncapped']:5.1f}({r['pinned_uncapped_pct']:5.1f}%) | "
            f"{r['pinned_ringed']:5.1f}({r['pinned_ringed_pct']:5.1f}%)"
        )
    print("\n--- Annual Risk (M=24 releases/yr, q=0.05) ---")
    for mode, st in m1["annual"].items():
        print(
            f"{mode:16s} | E[aff/defect]={st['exp_affected_per_defect']:6.2f} | "
            f"fleet_inc/yr={st['fleet_wide_incidents_yr']:5.3f} | "
            f"P(>=1 fleet/yr)={st['p_fleet_incident_yr_pct']:5.1f}% | "
            f"svc_outage_h/yr={st['svc_outage_hrs_yr']:6.1f}"
        )

    print("\n=== Model 2: TicketOps vs Naive Self-Service vs Guarded Golden Path (P=4 eng) ===")
    m2 = model_ticket_vs_golden_path_toil()
    print(
        f"{'N_svc':>5} {'req/w':>5} | "
        f"{'T_toil%':>7} {'T_wq_h':>7} {'T_lead_h':>8} | "
        f"{'N_toil%':>7} {'N_mis/w':>7} {'N_lead_h':>8} | "
        f"{'G_toil%':>7} {'G_mis/w':>7} {'G_lead_h':>8}"
    )
    for r in m2["rows"]:
        t_wq = f"{r['ticket_wq_h']:7.2f}" if math.isfinite(r["ticket_wq_h"]) else "    inf"
        t_ld = f"{r['ticket_lead_h']:8.2f}" if math.isfinite(r["ticket_lead_h"]) else "     inf"
        print(
            f"{r['n_svc']:5d} {r['req_wk']:5.1f} | "
            f"{r['ticket_toil_pct']:6.2f}% {t_wq} {t_ld} | "
            f"{r['naive_toil_pct']:6.2f}% {r['naive_misconfig_wk']:7.2f} {r['naive_lead_h']:8.2f} | "
            f"{r['guarded_toil_pct']:6.2f}% {r['guarded_misconfig_wk']:7.2f} {r['guarded_lead_h']:8.2f}"
        )
    caps = m2["n_cap_50pct"]
    print(
        f"50% Toil Cap service limit -> TicketOps: {caps['ticket']:.1f}, "
        f"Naive: {caps['naive']:.1f}, Guarded: {caps['guarded']:.1f}"
    )

    print("\n=== Model 3: Leaky Abstraction Incident MTTR ===")
    m3 = model_leaky_abstraction_mttr()
    for t in m3["tiers"]:
        print(
            f"{t['name']:18s} | diag={t['diagnose_m']:2d}m wait/pr={t['wait_or_pr_m']:3d}m "
            f"rel={t['release_m']:2d}m dep={t['deploy_m']:2d}m | "
            f"total={t['total_m']:3d}m ({t['total_h']:.2f}h) | 99.9%_budget={t['budget_999_ratio']:.2f}x"
        )

    print("\n=== Model 4: Admission Guardrail Reliability & FinOps Cost ===")
    m4 = model_guardrail_reliability_and_cost()
    for k, v in m4.items():
        print(f"  {k}: {v}")
