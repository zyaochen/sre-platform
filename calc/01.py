#!/usr/bin/env python3
"""Reproducible arithmetic for PLT-01: IaC State Management, Locking & Blast Radius.

Covers four quantitative models referenced in book/01-iac-state-blast-radius.md:
1. Plan refresh latency & M/G/1 state-lock queueing under AWS-like token-bucket throttling.
2. Expected single-region & global outage frequency under mis-deletion probability p,
   common-cause beta-factor coupling, and defense-in-depth guardrails.
3. State JSON growth, S3 full-object version retention storage, and daily transfer I/O.
4. OPA Terraform Plan JSON blast-radius scoring (official tutorial weights + prod tiering).

All assumptions are explicit and labeled as illustrative engineering scenarios anchored to
official Terraform/OpenTofu/AWS/OPA mechanics. Pure Python standard library only.
"""

from __future__ import annotations

import math


def plan_refresh_and_lock_queue(
    total_resources: int = 3000,
    calls_per_resource: float = 4.0,
    parallelism: int = 10,
    rtt_sec: float = 0.12,
    bucket_burst: int = 100,
    refill_rate_rps: float = 20.0,
    backoff_overhead: float = 0.40,
    fleet_applies_per_hour: float = 2.4,
    service_cv: float = 0.5,
) -> list[dict]:
    """Compare monolith vs split state topologies on plan latency, lock wait, and blast radius.

    Formulas (illustrative scenario anchored to AWS EC2 DescribeHosts token bucket:
    burst=100 tokens, refill=20 tokens/s, and Terraform default -parallelism=10):
      C(N)       = calls_per_resource * N
      r_unthrot  = parallelism / rtt_sec
      T_burst    = min(C, bucket_burst) / r_unthrot
      T_refill   = (max(0, C - bucket_burst) / refill_rate_rps) * (1 + backoff_overhead)
      T_graph    = 3.0 + 0.01 * N  (state download, JSON parse, DAG build, diff)
      T_plan     = T_burst + T_refill + T_graph
      S_hold     = 1.25 * T_plan   (apply lock hold: refresh + mutate + state upload, in min)
      W_q (M/G/1)= (rho * S_hold / (1 - rho)) * (1 + cv^2) / 2   (Pollaczek-Khinchine)
    """
    topologies = [
        ("单体 State（1×3,000）", 1, 1.0),
        ("按环境/区域粗分（3×1,000）", 3, 1 / 3),
        ("4层×3区域切分（12×250，均值）", 12, 1 / 12),
        ("4层×3区域切分（12×250，热点应用层）", 12, 0.20),
        ("按服务细粒度切分（30×100，均值）", 30, 1 / 30),
    ]
    r_unthrot = parallelism / rtt_sec
    rows = []
    for name, num_states, traffic_share in topologies:
        n_res = total_resources // num_states
        total_calls = calls_per_resource * n_res
        t_burst = min(total_calls, bucket_burst) / r_unthrot
        throttled_calls = max(0.0, total_calls - bucket_burst)
        t_refill = (throttled_calls / refill_rate_rps) * (1.0 + backoff_overhead)
        t_graph = 3.0 + 0.01 * n_res
        t_plan_sec = t_burst + t_refill + t_graph
        t_plan_min = t_plan_sec / 60.0

        # Lock hold during apply: refresh + mutation + state write (~1.25x plan time)
        s_hold_min = 1.25 * t_plan_min
        lam_per_hour = fleet_applies_per_hour * traffic_share
        rho = lam_per_hour * (s_hold_min / 60.0)
        if rho >= 1.0:
            wq_min = math.inf
            total_lead_min = math.inf
        else:
            wq_min = (rho * s_hold_min / (1.0 - rho)) * (1.0 + service_cv**2) / 2.0
            total_lead_min = wq_min + s_hold_min

        blast_pct = (n_res / total_resources) * 100.0
        rows.append(
            {
                "name": name,
                "num_states": num_states,
                "resources_per_state": n_res,
                "api_calls": int(total_calls),
                "plan_sec": round(t_plan_sec, 1),
                "plan_min": round(t_plan_min, 2),
                "lock_hold_min": round(s_hold_min, 2),
                "lam_per_hour": round(lam_per_hour, 2),
                "rho": round(rho, 4),
                "wait_min": round(wq_min, 2),
                "total_lead_min": round(total_lead_min, 2),
                "blast_pct": round(blast_pct, 2),
            }
        )
    return rows


def lock_queue_saturation_curve(
    s_hold_min: float = 18.07,
    service_cv: float = 0.5,
) -> list[dict]:
    """Compute M/G/1 lock wait time vs arrival rate lambda for the monolith state."""
    rates = [0.6, 1.2, 1.8, 2.4, 2.8, 3.0, 3.2]
    out = []
    for lam in rates:
        rho = lam * (s_hold_min / 60.0)
        if rho >= 1.0:
            wq = math.inf
        else:
            wq = (rho * s_hold_min / (1.0 - rho)) * (1.0 + service_cv**2) / 2.0
        out.append(
            {
                "lambda_per_h": lam,
                "rho": round(rho, 3),
                "wait_min": round(wq, 1) if math.isfinite(wq) else math.inf,
                "total_min": round(wq + s_hold_min, 1) if math.isfinite(wq) else math.inf,
            }
        )
    return out


def blast_radius_and_outage_frequency(
    changes_per_year: int = 500,
    p_destructive: float = 0.002,
    regions: int = 3,
    beta_common_cause: float = 0.20,
    canary_catch_rate: float = 0.85,
    opa_catch_rate: float = 0.85,
    iam_delete_protect_catch: float = 0.90,
) -> list[dict]:
    """Compute expected single-region and global outage rates across isolation & guardrail tiers.

    Uses Poisson/binomial outage expectation with an IEC 61508-style common-cause beta factor
    so shared-module bugs are never understated as purely independent p^K events:
      Lambda_raw     = N_chg * p
      P(>=1 / yr)    = 1 - exp(-Lambda)  (for small p, matches 1 - (1-p)^N closely)
      Independent K  = p^K (negligible compared to common-cause beta * Lambda_raw)
      Global w/ beta = beta * Lambda_raw * (1 - canary_catch) * (1 - opa_catch) * (1 - iam_catch)
    """
    lam_raw = changes_per_year * p_destructive
    p_indep_all_k = p_destructive**regions

    scenarios = [
        ("L0 单体无护栏（全区单 State）", 100.0, lam_raw, lam_raw),
        (
            "L1 仅按账户×3区域隔离（并行发布，无灰度）",
            100.0 / regions,
            lam_raw,
            beta_common_cause * lam_raw + changes_per_year * p_indep_all_k,
        ),
        (
            "L2 3区域隔离 + 区域1金丝雀观察窗（拦截85%共因）",
            100.0 / regions,
            lam_raw,
            beta_common_cause * lam_raw * (1.0 - canary_catch_rate),
        ),
        (
            "L3 L2 + OPA Plan 策略门禁（拦截85%高危删除）",
            100.0 / (regions * 4),
            lam_raw * (1.0 - opa_catch_rate),
            beta_common_cause * lam_raw * (1.0 - canary_catch_rate) * (1.0 - opa_catch_rate),
        ),
        (
            "L4 L3 + 云端删除保护与 IAM 禁删（再拦90%）",
            100.0 / (regions * 4),
            lam_raw * (1.0 - opa_catch_rate) * (1.0 - iam_delete_protect_catch),
            beta_common_cause
            * lam_raw
            * (1.0 - canary_catch_rate)
            * (1.0 - opa_catch_rate)
            * (1.0 - iam_delete_protect_catch),
        ),
    ]

    rows = []
    for name, max_blast_pct, lam_single, lam_global in scenarios:
        p_yr_single = (1.0 - math.exp(-lam_single)) * 100.0
        p_yr_global = (1.0 - math.exp(-lam_global)) * 100.0
        mtbf_global_yr = 1.0 / lam_global if lam_global > 0 else math.inf
        rows.append(
            {
                "name": name,
                "max_blast_pct": round(max_blast_pct, 2),
                "lam_single_yr": round(lam_single, 4),
                "p_single_yr_pct": round(p_yr_single, 2),
                "lam_global_yr": round(lam_global, 5),
                "p_global_yr_pct": round(p_yr_global, 3),
                "mtbf_global_yr": round(mtbf_global_yr, 1),
            }
        )
    return rows


def state_size_and_version_storage(
    total_resources: int = 3000,
    kib_per_resource: float = 6.0,
    applies_per_day: int = 40,
    reads_per_apply: int = 5,
    s3_price_usd_per_gib_mo: float = 0.023,
) -> list[dict]:
    """Estimate tfstate file size, S3 Versioning storage (90d/365d), and monthly transfer I/O.

    S3 Versioning stores full object copies on each PutObject, not binary diffs.
    Illustrative S3 Standard price: 0.023 USD/GiB-month (US East baseline).
    """
    configs = [
        ("单体 State（1×3,000）", 1),
        ("按区域粗分（3×1,000）", 3),
        ("4层×3区域（12×250）", 12),
        ("细粒度服务（30×100）", 30),
    ]
    rows = []
    for name, num_states in configs:
        n_res = total_resources // num_states
        single_mib = (n_res * kib_per_resource) / 1024.0
        # Each apply writes 1 full version of the touched state
        stor_90d_gib = (applies_per_day * 90 * single_mib) / 1024.0
        stor_365d_gib = (applies_per_day * 365 * single_mib) / 1024.0
        # Monthly I/O: (reads_per_apply + 1 write) * applies_per_day * 30
        io_day_gib = (applies_per_day * (reads_per_apply + 1) * single_mib) / 1024.0
        io_month_gib = io_day_gib * 30.0
        cost_365d_usd = stor_365d_gib * s3_price_usd_per_gib_mo
        rows.append(
            {
                "name": name,
                "num_states": num_states,
                "resources_per_state": n_res,
                "single_state_mib": round(single_mib, 2),
                "storage_90d_gib": round(stor_90d_gib, 2),
                "storage_365d_gib": round(stor_365d_gib, 2),
                "io_month_gib": round(io_month_gib, 2),
                "cost_365d_usd_mo": round(cost_365d_usd, 2),
            }
        )
    return rows


def opa_blast_radius_examples() -> list[dict]:
    """Reproduce official OPA Terraform tutorial blast-radius score and prod extension.

    Official OPA docs weights (openpolicyagent.org/docs/terraform):
      aws_autoscaling_group: delete=100, create=10, modify=1
      aws_instance:          delete=10,  create=1,  modify=1
      threshold blast_radius = 30; touches_iam => deny.
    Prod extension adds stateful/network weights:
      aws_db_instance / aws_vpc: delete=1000; aws_eks_cluster: delete=500.
    """
    weights = {
        "aws_autoscaling_group": {"delete": 100, "create": 10, "modify": 1},
        "aws_instance": {"delete": 10, "create": 1, "modify": 1},
        "aws_db_instance": {"delete": 1000, "create": 20, "modify": 5},
        "aws_vpc": {"delete": 1000, "create": 20, "modify": 10},
        "aws_eks_cluster": {"delete": 500, "create": 30, "modify": 10},
    }
    threshold = 30
    plans = [
        (
            "常规扩容（+2 EC2, 改 1 ASG）",
            [("aws_instance", "create", 2), ("aws_autoscaling_group", "modify", 1)],
            False,
        ),
        (
            "蓝绿替换 3 台 EC2（3 删 + 3 建）",
            [("aws_instance", "delete", 3), ("aws_instance", "create", 3)],
            False,
        ),
        (
            "误触 ASG ForceNew（1 删 + 1 建）",
            [("aws_autoscaling_group", "delete", 1), ("aws_autoscaling_group", "create", 1)],
            False,
        ),
        (
            "低分但改动 IAM（+1 EC2 + 改 IAM）",
            [("aws_instance", "create", 1)],
            True,
        ),
        (
            "误删单实例 RDS（扩展权重）",
            [("aws_db_instance", "delete", 1)],
            False,
        ),
    ]
    rows = []
    for label, ops, touches_iam in plans:
        score = sum(weights[rtype][action] * cnt for rtype, action, cnt in ops)
        authz = (score < threshold) and (not touches_iam)
        rows.append(
            {
                "plan": label,
                "score": score,
                "threshold": threshold,
                "touches_iam": touches_iam,
                "decision": "AUTO-ALLOW" if authz else "DENY / DUAL-APPROVAL",
            }
        )
    return rows


if __name__ == "__main__":
    print("=== 1. Plan Refresh Latency & M/G/1 Lock Queue ===")
    for r in plan_refresh_and_lock_queue():
        print(r)

    print("\n=== 1B. Monolith Lock Queue Saturation Curve (S_hold = 18.07 min) ===")
    for r in lock_queue_saturation_curve():
        print(r)

    print("\n=== 2. Blast Radius & Global Outage Frequency (N=500/yr, p=0.002, beta=0.20) ===")
    for r in blast_radius_and_outage_frequency():
        print(r)

    print("\n=== 3. State Size, S3 Versioning Storage & Monthly Transfer I/O ===")
    for r in state_size_and_version_storage():
        print(r)

    print("\n=== 4. OPA Terraform Plan JSON Blast Radius Score ===")
    for r in opa_blast_radius_examples():
        print(r)
