#!/usr/bin/env python3
"""Reproducible arithmetic models for PLT-05: CI/CD Pipeline Resilience & Breaking Self-Dependency.

All calculations use Python standard library only. Every number appearing in
book/05-cicd-pipeline-resilience.md and figures/05-cicd-pipeline-resilience/*.json
is produced by running this script.

Run:
    python3 calc/05.py
"""

import math


MINUTES_PER_YEAR = 365 * 24 * 60  # 525,600 min/yr
HOURS_PER_YEAR = 365 * 24  # 8,760 h/yr


def serial_chain_availability(n_components: int, component_avail: float) -> dict:
    """Compute joint availability of a serial delivery chain with independent components.

    Formula:
        A_chain = A_i ** n
        unavail_pct = (1 - A_chain) * 100
        downtime_hours_yr = (1 - A_chain) * 8760
        downtime_min_yr = (1 - A_chain) * 525600

    Source: Standard series-system reliability model (SRE release pipeline topology).
    """
    a_chain = component_avail ** n_components
    unavail = 1.0 - a_chain
    return {
        "n": n_components,
        "a_i_pct": component_avail * 100.0,
        "a_chain_pct": a_chain * 100.0,
        "unavail_pct": unavail * 100.0,
        "downtime_h_yr": unavail * HOURS_PER_YEAR,
        "downtime_min_yr": unavail * MINUTES_PER_YEAR,
    }


def conditional_deploy_block_prob(
    n_total: int,
    m_shared: int,
    component_avail: float,
    coupling_c: float,
    domain_incident_share_gamma: float,
) -> dict:
    """Compute conditional probability that deployment is blocked during a production incident.

    Model:
        A serial delivery chain has `n_total` components, each with independent baseline
        availability `component_avail` (default 0.999). `m_shared` of these components share
        the production fault domain (cluster, AZ, region, backbone, or internal DNS/IAM).

        1) Conditional on a shared fault-domain infrastructure outage:
           Each co-located component fails with coupling probability `coupling_c` (in [0, 1]),
           while the remaining (n_total - m_shared) isolated components succeed independently
           with probability `component_avail`.
           P(Block | Domain Outage) = 1 - (1 - coupling_c)^m_shared * component_avail^(n_total - m_shared)

        2) Conditional on any production incident (mixture model):
           A fraction `gamma` of production incidents involve the shared infrastructure fault
           domain, and (1 - gamma) are application/config bugs where infrastructure is healthy.
           P(Block | Prod Incident) = gamma * P(Block | Domain Outage) + (1 - gamma) * (1 - component_avail^n_total)

    Source: Fault-tree / common-cause conditional reliability formulation (illustrative parameters).
    """
    p_base_fail = 1.0 - (component_avail ** n_total)
    p_survive_domain = ((1.0 - coupling_c) ** m_shared) * (
        component_avail ** (n_total - m_shared)
    )
    p_block_given_domain = 1.0 - p_survive_domain
    p_block_given_any = (
        domain_incident_share_gamma * p_block_given_domain
        + (1.0 - domain_incident_share_gamma) * p_base_fail
    )
    return {
        "n_total": n_total,
        "m_shared": m_shared,
        "coupling_c": coupling_c,
        "gamma": domain_incident_share_gamma,
        "p_base_fail_pct": p_base_fail * 100.0,
        "p_block_given_domain_pct": p_block_given_domain * 100.0,
        "p_block_given_any_pct": p_block_given_any * 100.0,
    }


def error_budget_comparison(
    slo: float = 0.9995,
    detect_min: float = 5.0,
    rebuild_exec_min: float = 25.0,
    rollback_exec_min: float = 2.0,
    ci_blocked_wait_min: float = 45.0,
    annual_incidents: int = 6,
) -> dict:
    """Compare error-budget burn: code-fix+CI rebuild (25 min) vs immutable artifact rollback (2 min).

    Formula:
        Budget(SLO) = 525,600 * (1 - SLO)  [min/yr]
        Burn_pct(T) = T / Budget(SLO) * 100
        Max_incidents(T) = Budget(SLO) / T

    Source: Google SRE error-budget arithmetic (365-day year = 525,600 min).
    """
    budget_min = MINUTES_PER_YEAR * (1.0 - slo)

    def summarize(name: str, exec_min: float, extra_wait: float = 0.0) -> dict:
        total_mttr = detect_min + extra_wait + exec_min
        exec_burn = (exec_min / budget_min) * 100.0
        mttr_burn = (total_mttr / budget_min) * 100.0
        annual_exec = exec_min * annual_incidents
        annual_mttr = total_mttr * annual_incidents
        return {
            "name": name,
            "exec_min": exec_min,
            "extra_wait_min": extra_wait,
            "total_mttr_min": total_mttr,
            "exec_burn_pct": exec_burn,
            "mttr_burn_pct": mttr_burn,
            "max_incidents_mttr": budget_min / total_mttr,
            "annual_exec_min": annual_exec,
            "annual_exec_burn_pct": (annual_exec / budget_min) * 100.0,
            "annual_mttr_min": annual_mttr,
            "annual_mttr_burn_pct": (annual_mttr / budget_min) * 100.0,
        }

    rollback = summarize("不可变制品直接回滚", rollback_exec_min)
    rebuild = summarize("改代码重跑 CI 构建+测试+发布", rebuild_exec_min)
    blocked = summarize("自依赖卡死（等 CI 恢复 45 min + 重编）", rebuild_exec_min, ci_blocked_wait_min)

    return {
        "slo_pct": slo * 100.0,
        "budget_min": budget_min,
        "detect_min": detect_min,
        "annual_incidents": annual_incidents,
        "scenarios": [rollback, rebuild, blocked],
        "exec_delta_min": rebuild_exec_min - rollback_exec_min,
        "exec_delta_burn_pct": ((rebuild_exec_min - rollback_exec_min) / budget_min) * 100.0,
        "exec_speedup": rebuild_exec_min / rollback_exec_min,
        "mttr_speedup": rebuild["total_mttr_min"] / rollback["total_mttr_min"],
        "annual_saved_min": (rebuild["total_mttr_min"] - rollback["total_mttr_min"]) * annual_incidents,
        "annual_saved_burn_pct": (
            ((rebuild["total_mttr_min"] - rollback["total_mttr_min"]) * annual_incidents) / budget_min
        ) * 100.0,
    }


def mirror_cache_resilience(
    jobs_per_6h: int = 120,
    pulls_per_job: int = 2,
    unauth_limit_6h: int = 100,
    personal_limit_6h: int = 200,
    n_deps: int = 20,
) -> dict:
    """Model public registry rate limits (Docker Hub) and multi-dependency build survival under upstream outage.

    Formulas:
        1) Rate limit:
           total_pulls_6h = jobs_per_6h * pulls_per_job
           upstream_pulls_6h(h) = total_pulls_6h * (1 - h)
           blocked_pct = max(0, upstream_pulls_6h - limit) / upstream_pulls_6h * 100
           (Docker Hub official limits: 100 pulls / 6h unauthenticated per IPv4; 200 pulls / 6h Personal)
        2) Build survival during a total upstream package registry outage:
           P(build_ok | upstream_down) = h ** n_deps
           where h is the per-dependency local mirror cache hit probability across n_deps packages.

    Source: Docker Hub Pull Usage and Limits (official docs) & independent cache-hit product model.
    """
    total_pulls = jobs_per_6h * pulls_per_job
    rate_rows = []
    for label, hit_rate in [
        ("直连公网（无代理缓存，0%）", 0.0),
        ("冷启/低命中缓存（50%）", 0.50),
        ("常规本地代理缓存（95%）", 0.95),
        ("锁定基镜像 + 预热镜像（99%）", 0.99),
    ]:
        up_pulls = total_pulls * (1.0 - hit_rate)
        blocked_unauth = max(0.0, up_pulls - unauth_limit_6h)
        blocked_unauth_pct = (blocked_unauth / up_pulls * 100.0) if up_pulls > 0 else 0.0
        # Also fraction of total jobs blocked when NAT shares 1 IPv4
        jobs_ok_unauth = min(jobs_per_6h, math.floor(unauth_limit_6h / (pulls_per_job * (1.0 - hit_rate)))) if hit_rate < 1.0 else jobs_per_6h
        jobs_blocked_pct = (jobs_per_6h - jobs_ok_unauth) / jobs_per_6h * 100.0
        headroom_unauth_pct = max(0.0, (unauth_limit_6h - up_pulls) / unauth_limit_6h * 100.0)
        rate_rows.append(
            {
                "label": label,
                "hit_rate_pct": hit_rate * 100.0,
                "upstream_pulls_6h": up_pulls,
                "jobs_blocked_unauth_pct": jobs_blocked_pct,
                "blocked_pulls_pct": blocked_unauth_pct,
                "headroom_unauth_pct": headroom_unauth_pct,
            }
        )

    outage_rows = []
    for hit_rate in [0.0, 0.80, 0.90, 0.95, 0.99, 0.999, 1.0]:
        p_ok = hit_rate ** n_deps
        outage_rows.append(
            {
                "hit_rate_pct": hit_rate * 100.0,
                "p_build_ok_pct": p_ok * 100.0,
                "p_build_fail_pct": (1.0 - p_ok) * 100.0,
            }
        )

    return {
        "jobs_per_6h": jobs_per_6h,
        "pulls_per_job": pulls_per_job,
        "total_pulls_6h": total_pulls,
        "unauth_limit_6h": unauth_limit_6h,
        "personal_limit_6h": personal_limit_6h,
        "n_deps": n_deps,
        "rate_rows": rate_rows,
        "outage_rows": outage_rows,
    }


def main() -> None:
    print("=" * 72)
    print("1. SERIAL DELIVERY CHAIN AVAILABILITY")
    print("=" * 72)
    print("Baseline 6 components at 99.9% each:")
    b6 = serial_chain_availability(6, 0.999)
    print(
        f"  n={b6['n']}, A_i={b6['a_i_pct']:.2f}% -> A_chain={b6['a_chain_pct']:.4f}% "
        f"(unavail={b6['unavail_pct']:.4f}%, {b6['downtime_h_yr']:.2f} h/yr = {b6['downtime_min_yr']:.1f} min/yr)"
    )

    print("\nComparison across component SLAs and chain lengths:")
    for n in [2, 3, 4, 6, 7]:
        row = []
        for a_i in [0.995, 0.999, 0.9995, 0.9999]:
            r = serial_chain_availability(n, a_i)
            row.append(f"{a_i*100:.2f}% -> {r['a_chain_pct']:.2f}% ({r['downtime_h_yr']:.2f}h)")
        print(f"  n={n}: " + " | ".join(row))

    print("\n" + "=" * 72)
    print("2. CONDITIONAL DEPLOYMENT BLOCK PROBABILITY (SELF-DEPENDENCY)")
    print("=" * 72)
    print("Fixed: n=6 serial components, A_i=99.9%, gamma=30% shared-domain incidents:")
    for m in [0, 1, 2, 3]:
        for c in [0.50, 0.80, 0.90, 1.00]:
            r = conditional_deploy_block_prob(6, m, 0.999, c, 0.30)
            if m == 0 and c != 0.90:
                continue
            print(
                f"  m={m}, c={c:.2f} | P(Block|DomainOutage)={r['p_block_given_domain_pct']:6.2f}% "
                f"| P(Block|AnyProdIncident, gamma=0.30)={r['p_block_given_any_pct']:5.2f}%"
            )

    print("\nSensitivity to shared-domain incident share gamma (n=6, m=2, A_i=99.9%, c=0.90):")
    for gamma in [0.10, 0.20, 0.30, 0.50, 1.00]:
        r_m2 = conditional_deploy_block_prob(6, 2, 0.999, 0.90, gamma)
        r_m0 = conditional_deploy_block_prob(6, 0, 0.999, 0.90, gamma)
        ratio = r_m2["p_block_given_any_pct"] / r_m0["p_block_given_any_pct"]
        print(
            f"  gamma={gamma*100:5.1f}% -> m=2: {r_m2['p_block_given_any_pct']:6.2f}% "
            f"vs m=0: {r_m0['p_block_given_any_pct']:5.2f}% (ratio={ratio:5.1f}x)"
        )

    print("\n" + "=" * 72)
    print("3. EMERGENCY MITIGATION: REBUILD (25m) VS IMMUTABLE ROLLBACK (2m)")
    print("=" * 72)
    for slo in [0.999, 0.9995, 0.9999]:
        eb = error_budget_comparison(slo=slo)
        print(f"\nSLO = {eb['slo_pct']:.2f}% (Annual Error Budget = {eb['budget_min']:.2f} min/yr):")
        print(
            f"  Pure exec delta = {eb['exec_delta_min']:.1f} min ({eb['exec_delta_burn_pct']:.2f}% of budget), "
            f"exec speedup = {eb['exec_speedup']:.1f}x, MTTR speedup = {eb['mttr_speedup']:.2f}x"
        )
        for s in eb["scenarios"]:
            print(
                f"  - {s['name']}: exec={s['exec_min']:.1f}m ({s['exec_burn_pct']:.2f}%), "
                f"MTTR={s['total_mttr_min']:.1f}m ({s['mttr_burn_pct']:.2f}%), "
                f"max_inc/yr={s['max_incidents_mttr']:.2f}, "
                f"6 inc/yr: exec={s['annual_exec_min']:.1f}m ({s['annual_exec_burn_pct']:.2f}%), "
                f"MTTR={s['annual_mttr_min']:.1f}m ({s['annual_mttr_burn_pct']:.2f}%)"
            )
        print(
            f"  6 incidents/yr net saved: {eb['annual_saved_min']:.1f} min "
            f"({eb['annual_saved_burn_pct']:.2f}% of annual budget)"
        )

    print("\n" + "=" * 72)
    print("4. PUBLIC REGISTRY RATE LIMIT & LOCAL MIRROR CACHE RESILIENCE")
    print("=" * 72)
    mc = mirror_cache_resilience()
    print(
        f"Burst: {mc['jobs_per_6h']} jobs/6h x {mc['pulls_per_job']} pulls/job = {mc['total_pulls_6h']} pulls/6h "
        f"(Docker Hub unauth limit = {mc['unauth_limit_6h']}/6h per IPv4, Personal = {mc['personal_limit_6h']}/6h)"
    )
    for r in mc["rate_rows"]:
        print(
            f"  {r['label']:28s} | upstream={r['upstream_pulls_6h']:5.1f}/6h "
            f"| jobs_blocked={r['jobs_blocked_unauth_pct']:5.2f}% | headroom={r['headroom_unauth_pct']:5.1f}%"
        )

    print(f"\nBuild survival across n={mc['n_deps']} external deps during total upstream outage:")
    for r in mc["outage_rows"]:
        print(
            f"  hit_rate={r['hit_rate_pct']:5.1f}% -> P(build_ok)={r['p_build_ok_pct']:6.2f}% "
            f"| P(build_fail)={r['p_build_fail_pct']:6.2f}%"
        )


if __name__ == "__main__":
    main()
