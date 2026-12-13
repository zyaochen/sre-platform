#!/usr/bin/env python3
"""Reproducible arithmetic models for PLT-03: Declarative Cloud Resource Controllers.

All models use Python standard library only. Run:
    python3 calc/03.py
"""

from __future__ import annotations


def reconcile_api_qps_model() -> dict:
    """Model 1: Continuous reconciliation Read QPS for N=2,000 Managed Resources
    versus AWS RDS account-level shared token bucket (300 burst, 12 req/s sustained)
    and multi-account isolation.

    Sources:
    - AWS RDS API Throttling: single shared token bucket per account per Region,
      default 300 requests burst and 12 requests/sec sustained.
    - Crossplane core default --poll-interval=1m (60s); Upjet AWS --poll=10m (600s);
      GCP Config Connector typical default average 600s; AWS ACK default 10h (36000s).
    """
    n_total = 2000
    k_avg = 2.5  # average read API calls per MR observe (describe + tags/policy)
    n_rds = 400
    k_rds = 2.0  # DescribeDBInstances + ListTagsForResource / DescribeDBParameters
    rds_burst = 300.0
    rds_sustained = 12.0  # req/s account+region shared limit
    rds_biz_baseline = 4.0  # normal business + monitoring exporter baseline req/s

    profiles = [
        ("Crossplane 原生默认 (1m)", 60),
        ("激进高频巡检 (3m)", 180),
        ("Upjet / Config Connector 默认 (10m)", 600),
        ("生产稳态调优 (30m)", 1800),
        ("AWS ACK 默认 (10h)", 36000),
    ]

    rows = []
    for name, interval_s in profiles:
        total_qps = (n_total * k_avg) / interval_s
        rds_ctrl_qps = (n_rds * k_rds) / interval_s
        rds_total_qps = rds_ctrl_qps + rds_biz_baseline
        rds_util_pct = (rds_total_qps / rds_sustained) * 100.0
        if rds_total_qps > rds_sustained:
            exhaust_s = rds_burst / (rds_total_qps - rds_sustained)
        else:
            exhaust_s = None
        rows.append(
            {
                "name": name,
                "interval_s": interval_s,
                "total_qps": round(total_qps, 2),
                "rds_ctrl_qps": round(rds_ctrl_qps, 2),
                "rds_total_qps": round(rds_total_qps, 2),
                "rds_util_pct": round(rds_util_pct, 1),
                "exhaust_s": round(exhaust_s, 2) if exhaust_s is not None else None,
            }
        )

    # Multi-account sharding at 1m poll interval for the 400 RDS MRs (each account keeps 4 req/s biz baseline)
    account_rows = []
    for accounts in (1, 2, 4, 8):
        per_acct_rds_ctrl = ((n_rds / accounts) * k_rds) / 60.0
        per_acct_total = per_acct_rds_ctrl + rds_biz_baseline
        util_pct = (per_acct_total / rds_sustained) * 100.0
        account_rows.append(
            {
                "accounts": accounts,
                "rds_per_account": int(n_rds / accounts),
                "rds_ctrl_qps": round(per_acct_rds_ctrl, 2),
                "rds_total_qps": round(per_acct_total, 2),
                "util_pct": round(util_pct, 1),
            }
        )

    # Max safe MRs in single account RDS bucket leaving 30% headroom (12 * 0.70 - 4.0 = 4.4 req/s)
    safe_rds_budget = round(rds_sustained * 0.70 - rds_biz_baseline, 6)  # 4.4 req/s
    safe_capacity = {
        "1m": int(round(safe_rds_budget * 60 / k_rds)),
        "10m": int(round(safe_rds_budget * 600 / k_rds)),
        "30m": int(round(safe_rds_budget * 1800 / k_rds)),
    }

    return {
        "params": {
            "n_total": n_total,
            "k_avg": k_avg,
            "n_rds": n_rds,
            "k_rds": k_rds,
            "rds_burst": rds_burst,
            "rds_sustained": rds_sustained,
            "rds_biz_baseline": rds_biz_baseline,
            "safe_rds_budget": round(safe_rds_budget, 2),
        },
        "profiles": rows,
        "account_sharding": account_rows,
        "safe_capacity": safe_capacity,
    }


def crd_control_plane_overhead_model() -> dict:
    """Model 2: Impact of installed CRD count (up to 1,500 CRDs) on kube-apiserver memory,
    aggregated discovery payload size, OpenAPI schema size, and per-reconcile decode traffic.

    Sources:
    - Crossplane MRD documentation: ~3 MiB kube-apiserver memory per active CRD.
    - Discovery/OpenAPI per-CRD unit sizes are illustrative engineering baseline parameters
      anchored to provider-kubernetes#541 (1,572 CRDs, multi-MB aggregated discovery payload).
    """
    base_mem_mib = 450.0  # baseline kube-apiserver memory with built-in APIs (illustrative)
    mem_per_crd_mib = 3.0  # Crossplane official MRD documentation figure
    base_disc_mib = 0.35
    disc_per_crd_kib = 1.8  # illustrative aggregated discovery entry per CRD
    base_openapi_mib = 4.2
    openapi_per_crd_kib = 28.0  # illustrative OpenAPI schema size per CRD
    reconciles_per_round = 300  # anchored to provider-kubernetes#541 (300 Objects)

    rows = []
    for n_crd in (50, 150, 300, 600, 1000, 1500):
        crd_mem = n_crd * mem_per_crd_mib
        total_mem_mib = base_mem_mib + crd_mem
        total_mem_gib = total_mem_mib / 1024.0
        crd_share_pct = (crd_mem / total_mem_mib) * 100.0
        disc_mib = base_disc_mib + (n_crd * disc_per_crd_kib) / 1024.0
        openapi_mib = base_openapi_mib + (n_crd * openapi_per_crd_kib) / 1024.0
        # Naive client rebuild per reconcile issues 2 requests (/api + /apis); decode amplification
        naive_round_traffic_mib = reconciles_per_round * disc_mib
        rows.append(
            {
                "n_crd": n_crd,
                "crd_mem_mib": round(crd_mem, 1),
                "total_mem_mib": round(total_mem_mib, 1),
                "total_mem_gib": round(total_mem_gib, 2),
                "crd_share_pct": round(crd_share_pct, 1),
                "disc_mib": round(disc_mib, 2),
                "openapi_mib": round(openapi_mib, 2),
                "naive_round_traffic_mib": round(naive_round_traffic_mib, 1),
            }
        )

    # Crossplane v2 MRAP selective activation comparison (1,200 total MRDs vs 45 active CRDs)
    mrd_total = 1200
    mrd_active = 45
    mem_before = mrd_total * mem_per_crd_mib
    mem_after = mrd_active * mem_per_crd_mib
    saving_pct = ((mem_before - mem_after) / mem_before) * 100.0

    return {
        "rows": rows,
        "mrap": {
            "mrd_total": mrd_total,
            "mrd_active": mrd_active,
            "mem_before_mib": round(mem_before, 1),
            "mem_after_mib": round(mem_after, 1),
            "saving_pct": round(saving_pct, 2),
        },
    }


def etcd_write_amplification_model() -> dict:
    """Model 3: etcd write amplification from status-churning reconciliations.

    Formula:
        writes_per_sec = (N * churn_ratio) / poll_interval_s
        daily_gib = writes_per_sec * 86400 * obj_kib / (1024 * 1024)
        compact_window_mib = writes_per_sec * 300 * obj_kib / 1024  (5-min compaction window)
    """
    n_mr = 2000
    obj_kib = 6.0  # illustrative serialized MR object size in etcd
    compact_window_s = 300  # 5 min auto-compaction window

    scenarios = [
        ("健康稳态 (10m 轮询, 1% 真实变更)", 600, 0.01),
        ("轻度状态抖动 (1m 轮询, 5% 状态抖动)", 60, 0.05),
        ("中度状态抖动 (1m 轮询, 20% 状态抖动)", 60, 0.20),
        ("时间戳全量刷新反模式 (1m 轮询, 100% 写回)", 60, 1.00),
    ]
    rows = []
    for name, poll_s, churn in scenarios:
        wps = (n_mr * churn) / poll_s
        writes_per_day = wps * 86400
        daily_gib = (writes_per_day * obj_kib) / (1024.0 * 1024.0)
        window_mib = (wps * compact_window_s * obj_kib) / 1024.0
        rows.append(
            {
                "name": name,
                "poll_s": poll_s,
                "churn_pct": round(churn * 100.0, 1),
                "wps": round(wps, 2),
                "writes_per_day": int(round(writes_per_day)),
                "daily_gib": round(daily_gib, 2),
                "window_mib": round(window_mib, 2),
            }
        )
    return {"n_mr": n_mr, "obj_kib": obj_kib, "rows": rows}


def namespace_deletion_protection_model() -> dict:
    """Model 4: Cloud resource survival boundary under accidental Namespace deletion
    for a production Namespace containing 80 cloud Managed Resources:
    - 12 stateful core resources (RDS, S3, KMS)
    - 24 network & identity base resources (VPC, Subnets, IAM Roles)
    - 44 stateless peripheral resources (SQS, Alarms, TargetGroups)
    """
    stateful = 12
    network_iam = 24
    stateless = 44
    total = stateful + network_iam + stateless

    policies = [
        {
            "policy": "A. 默认 Delete（无额外护栏）",
            "survived_stateful": 0,
            "survived_network": 0,
            "survived_stateless": 0,
            "ns_stuck": False,
        },
        {
            "policy": "B. 分层 Orphan/retain（核心+网络留存）",
            "survived_stateful": stateful,
            "survived_network": network_iam,
            "survived_stateless": 0,
            "ns_stuck": False,
        },
        {
            "policy": "C. 全量 Orphan + Usage + VAP 拦截",
            "survived_stateful": stateful,
            "survived_network": network_iam,
            "survived_stateless": stateless,
            "ns_stuck": False,
        },
        {
            "policy": "D. Orphan 但 Provider 宕机/失权",
            "survived_stateful": stateful,
            "survived_network": network_iam,
            "survived_stateless": stateless,
            "ns_stuck": True,
        },
    ]

    rows = []
    for p in policies:
        survived = p["survived_stateful"] + p["survived_network"] + p["survived_stateless"]
        rows.append(
            {
                "policy": p["policy"],
                "survived_total": survived,
                "total": total,
                "survival_pct": round((survived / total) * 100.0, 1),
                "core_survival_pct": round((p["survived_stateful"] / stateful) * 100.0, 1),
                "deleted_total": total - survived,
                "ns_stuck": p["ns_stuck"],
            }
        )
    return {"breakdown": {"stateful": stateful, "network_iam": network_iam, "stateless": stateless, "total": total}, "rows": rows}


def main() -> None:
    print("=== Model 1: Continuous Reconciliation Read QPS & AWS RDS Throttling ===")
    m1 = reconcile_api_qps_model()
    print("Params:", m1["params"])
    for r in m1["profiles"]:
        print(
            f"  {r['name']}: total={r['total_qps']} req/s | rds_ctrl={r['rds_ctrl_qps']} req/s | "
            f"rds_total={r['rds_total_qps']} req/s ({r['rds_util_pct']}%) | burst_exhaust={r['exhaust_s']} s"
        )
    print("Multi-account sharding (1m poll, 400 RDS MRs):")
    for a in m1["account_sharding"]:
        print(
            f"  {a['accounts']} accts ({a['rds_per_account']} RDS/acct): "
            f"rds_ctrl={a['rds_ctrl_qps']} req/s | rds_total={a['rds_total_qps']} req/s ({a['util_pct']}%)"
        )
    print("Safe single-account RDS MR ceiling (30% headroom, 4.4 req/s budget):", m1["safe_capacity"])

    print("\n=== Model 2: CRD Count vs kube-apiserver Memory, Discovery & OpenAPI ===")
    m2 = crd_control_plane_overhead_model()
    for r in m2["rows"]:
        print(
            f"  {r['n_crd']:4d} CRDs: crd_mem={r['crd_mem_mib']} MiB | total={r['total_mem_mib']} MiB "
            f"({r['total_mem_gib']} GiB, CRD={r['crd_share_pct']}%) | disc={r['disc_mib']} MiB | "
            f"openapi={r['openapi_mib']} MiB | 300-reconcile_naive={r['naive_round_traffic_mib']} MiB"
        )
    print("Crossplane v2 MRAP:", m2["mrap"])

    print("\n=== Model 3: etcd Write Amplification from Status Churn ===")
    m3 = etcd_write_amplification_model()
    for r in m3["rows"]:
        print(
            f"  {r['name']}: {r['wps']} writes/s | {r['writes_per_day']} writes/day | "
            f"{r['daily_gib']} GiB/day | 5m_window={r['window_mib']} MiB"
        )

    print("\n=== Model 4: Accidental Namespace Deletion Survival Boundary (80 MRs) ===")
    m4 = namespace_deletion_protection_model()
    for r in m4["rows"]:
        print(
            f"  {r['policy']}: survived={r['survived_total']}/{r['total']} ({r['survival_pct']}%) | "
            f"core={r['core_survival_pct']}% | deleted={r['deleted_total']} | ns_stuck={r['ns_stuck']}"
        )


if __name__ == "__main__":
    main()
