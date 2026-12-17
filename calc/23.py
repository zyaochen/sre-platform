#!/usr/bin/env python3
"""Reproducible arithmetic for PLT-23: Planned Large-Scale Migration & Decommissioning Engineering.

Models included (pure Python standard library):
  1. migration_catchup_window()     -- Petabyte-scale baseline bulk copy + incremental CDC catch-up
                                       time, bottleneck min(BW_net, BW_src, BW_dst), write-ratio
                                       rho = lambda_write / BW_mig nonlinear blow-up 1/(1-rho),
                                       and WAN vs physical Transfer Appliance comparison.
  2. overlap_cost_model()           -- Dual-running overlap investment I_ov, zombie-tail deferral
                                       penalty, post-decommission payback, and Day-0 break-even
                                       horizon across last-10% delay scenarios (0/2/6/12 months).
  3. reconciliation_error_model()   -- (A) Async replication lag false-positive rate (uniform vs
                                       hot-key skew, single-pass vs two-pass vs snapshot diff);
                                       (B) Random sampling miss probability (1 - p_d)^n and
                                       minimum sample size n_min for 99% / 99.9% detection.
  4. long_tail_decommission_model() -- 1,000-service datacenter exit cohort timeline: passive
                                       ticket chasing (90% in 18w, last 10% in 25w -> 43w) vs
                                       eBPF/NetFlow + graded Scream Test (last 10% in 8w -> 26w),
                                       plus mixed-client DNS TTL decay residual tail.
  5. decommission_wave_blast_model()-- (A) NIST SP 800-88 Rev. 2 sanitization duration comparison
                                       (Clear overwrite vs Purge Cryptographic Erase vs Destroy
                                       physical shred) for 50-server and 500-server fleets;
                                       (B) 5-layer teardown alert-storm suppression (6,080 -> 0).

All illustrative baseline parameters are explicitly labeled as illustrative (示意) in the text.
"""

import argparse
import json
import math
import sys


# ---------------------------------------------------------------------------
# Model 1: Migration Bulk Copy + Incremental CDC Catch-Up Convergence Window
# ---------------------------------------------------------------------------

def migration_catchup_window():
    """Compute bulk + incremental CDC catch-up window and write-ratio sensitivity.

    Units: decimal TB = 1,000 GB (10^12 B); 1 GB/s = 8 Gbps (decimal).
    Formulas:
      BW_mig     = min(eta_net * BW_net, BW_src, BW_dst)
      T_bulk     = D_0 / BW_mig
      D_delta    = lambda_write * T_bulk
      T_catchup  = D_delta / (BW_mig - lambda_write)          for BW_mig > lambda_write
      T_total    = T_bulk + T_catchup = D_0 / (BW_mig - lambda_write)
                 = T_bulk / (1 - rho),  where rho = lambda_write / BW_mig
    """
    d0_tb = 500.0
    d0_gb = d0_tb * 1_000.0  # 500,000 GB

    bw_net_raw_gbps = 40.0
    eta_net = 0.80
    bw_net_eff_gbs = (bw_net_raw_gbps / 8.0) * eta_net  # 4.0 GB/s (32 Gbps)
    bw_src_gbs = 2.0  # source IOPS throttle cap (20% of 10 GB/s read pool)
    bw_dst_gbs = 3.0  # target B-tree sorted ingestion cap
    bw_mig_gbs = min(bw_net_eff_gbs, bw_src_gbs, bw_dst_gbs)  # 2.0 GB/s

    lam_base_gbs = 0.40  # 3.2 Gbps -> 34.56 TB/day
    lam_daily_tb = lam_base_gbs * 86_400.0 / 1_000.0

    t_bulk_s = d0_gb / bw_mig_gbs
    t_bulk_h = t_bulk_s / 3_600.0
    d_delta_tb = (lam_base_gbs * t_bulk_s) / 1_000.0
    t_catchup_s = (d_delta_tb * 1_000.0) / (bw_mig_gbs - lam_base_gbs)
    t_catchup_h = t_catchup_s / 3_600.0
    t_total_h = t_bulk_h + t_catchup_h

    rho_sweep = []
    for rho in [0.10, 0.20, 0.40, 0.50, 0.75, 0.90, 1.00]:
        lam = rho * bw_mig_gbs
        if rho >= 1.0:
            rho_sweep.append({
                "rho": rho,
                "lambda_write_gbs": round(lam, 3),
                "multiplier": None,
                "t_bulk_h": round(t_bulk_h, 2),
                "t_catchup_h": None,
                "t_total_h": None,
                "t_total_days": None,
                "diverges": True,
            })
        else:
            mult = 1.0 / (1.0 - rho)
            tot_h = t_bulk_h * mult
            catch_h = tot_h - t_bulk_h
            rho_sweep.append({
                "rho": rho,
                "lambda_write_gbs": round(lam, 3),
                "multiplier": round(mult, 2),
                "t_bulk_h": round(t_bulk_h, 2),
                "t_catchup_h": round(catch_h, 2),
                "t_total_h": round(tot_h, 2),
                "t_total_days": round(tot_h / 24.0, 2),
                "diverges": False,
            })

    # WAN link vs physical Transfer Appliance comparison for D_0 = 500 TB (assuming 80% WAN eff,
    # pure bulk seed time before CDC catch-up, plus appliance load + 7-day transit/ingest)
    transport_options = [
        ("1 Gbps 常规公网专线（80% 有效带宽）", 0.10, 0.0),
        ("10 Gbps 跨区专线（80% 有效带宽）", 1.00, 0.0),
        ("40 Gbps 专线（受源库 2.0 GB/s 限流）", 2.00, 0.0),
        ("100 Gbps 专线（源库放宽至 5.0 GB/s）", 5.00, 0.0),
        ("5 台 100 TB 离线搬运设备（2.5 GB/s 本地灌入 + 7 天物流）", 2.50, 7.0 * 24.0),
    ]
    transport_rows = []
    for label, eff_gbs, fixed_h in transport_options:
        copy_h = (d0_gb / eff_gbs) / 3_600.0
        tot_h = copy_h + fixed_h
        transport_rows.append({
            "label": label,
            "eff_gbs": eff_gbs,
            "copy_h": round(copy_h, 2),
            "fixed_logistics_h": round(fixed_h, 2),
            "seed_total_h": round(tot_h, 2),
            "seed_total_days": round(tot_h / 24.0, 2),
        })

    return {
        "d0_tb": d0_tb,
        "bw_net_eff_gbs": bw_net_eff_gbs,
        "bw_src_gbs": bw_src_gbs,
        "bw_dst_gbs": bw_dst_gbs,
        "bw_mig_gbs": bw_mig_gbs,
        "bottleneck": "source_iops_throttle",
        "lam_base_gbs": lam_base_gbs,
        "lam_daily_tb": round(lam_daily_tb, 2),
        "t_bulk_h": round(t_bulk_h, 2),
        "d_delta_tb": round(d_delta_tb, 2),
        "t_catchup_h": round(t_catchup_h, 2),
        "t_total_h": round(t_total_h, 2),
        "t_total_days": round(t_total_h / 24.0, 2),
        "rho_sweep": rho_sweep,
        "transport_rows": transport_rows,
    }


# ---------------------------------------------------------------------------
# Model 2: Dual-Running Overlap Cost & Financial Break-Even Model
# ---------------------------------------------------------------------------

def overlap_cost_model():
    """Compute excess dual-running overlap cost, payback, and Day-0 break-even horizon.

    Illustrative baseline:
      C_old      = $400,000 / mo (legacy datacenter/cloud fixed run-rate until full exit)
      C_new      = $300,000 / mo (target environment 100% run-rate)
      Delta_C    = $100,000 / mo (steady-state monthly savings unlocked ONLY after old exit)
      T_mig      = 4.0 mo (active migration window, target ramps at average factor alpha=0.75)
      C_xfer     = $150,000 (500 TB dedicated interconnect egress + validation/tooling cost)
      T_tail     = zombie-tail deferral window (months where target is at 100% and old cannot shut down)

    Formulas:
      I_ov       = alpha * C_new * T_mig + 1.0 * C_new * T_tail + C_xfer
      T_payback  = I_ov / Delta_C
      T_breakeven= T_mig + T_tail + T_payback
    """
    c_old = 400_000.0
    c_new = 300_000.0
    delta_c = c_old - c_new  # 100,000 / mo
    t_mig = 4.0
    alpha_ramp = 0.75
    c_xfer = 150_000.0

    # Egress sub-comparison for 500 TB (500,000 GB)
    egress_public_usd = 500_000.0 * 0.09  # $45,000
    egress_direct_usd = 500_000.0 * 0.02  # $10,000

    scenarios = []
    for label, t_tail in [
        ("严格按期关停（零尾延）", 0.0),
        ("常规收尾（拖延 2 个月）", 2.0),
        ("长尾停滞（拖延 6 个月）", 6.0),
        ("放弃清理（拖延 12 个月）", 12.0),
    ]:
        active_ov = alpha_ramp * c_new * t_mig
        tail_ov = c_new * t_tail
        i_ov = active_ov + tail_ov + c_xfer
        t_payback = i_ov / delta_c
        t_be = t_mig + t_tail + t_payback
        net_24m = (24.0 - t_mig - t_tail) * delta_c - i_ov
        scenarios.append({
            "label": label,
            "t_mig_mo": t_mig,
            "t_tail_mo": t_tail,
            "active_overlap_usd": active_ov,
            "tail_overlap_usd": tail_ov,
            "xfer_usd": c_xfer,
            "total_overlap_investment_usd": i_ov,
            "total_overlap_investment_m": round(i_ov / 1e6, 2),
            "payback_after_exit_mo": round(t_payback, 2),
            "breakeven_from_day0_mo": round(t_be, 2),
            "net_savings_24m_usd": round(net_24m, 2),
        })

    return {
        "c_old_usd": c_old,
        "c_new_usd": c_new,
        "delta_c_usd": delta_c,
        "t_mig_mo": t_mig,
        "alpha_ramp": alpha_ramp,
        "c_xfer_usd": c_xfer,
        "egress_public_usd": egress_public_usd,
        "egress_direct_usd": egress_direct_usd,
        "scenarios": scenarios,
    }


# ---------------------------------------------------------------------------
# Model 3: Dual-Write Reconciliation False-Positive & False-Negative Math
# ---------------------------------------------------------------------------

def reconciliation_error_model():
    """Model async-lag false positives and sampling false-negative detection bounds.

    Sub-model A (False Positives under Async Replication Lag tau_lag):
      Dataset size N = 100,000,000 (100M) rows; total write rate Lambda_w = 50,000 writes/s.
      Uniform key write rate: lambda_u = Lambda_w / N = 5e-4 / s.
      Hot-key subset (10% keys = 10M rows taking 80% writes = 40,000 writes/s):
        lambda_h = 40,000 / 10,000,000 = 4e-3 / s.
      Single-pass FP prob:  p_fp = 1 - exp(-lambda * tau_lag)
      Two-pass re-check FP: p_fp2 = p_fp^2  (re-verify flagged mismatches after wait W > 2*tau_lag)
      Point-in-time snapshot / watermarked diff: p_fp = 0.0.

    Sub-model B (Random Sampling False Negatives):
      True defect rate p_d; sample size n -> miss prob P_miss = (1 - p_d)^n.
      Min samples for confidence 1 - alpha: n_min = ceil(ln(alpha) / ln(1 - p_d)).
    """
    n_total = 100_000_000
    lam_w = 50_000.0
    lam_unif = lam_w / n_total  # 0.0005 / s
    lam_hot = (0.80 * lam_w) / (0.10 * n_total)  # 0.0040 / s
    batch_size = 1_000_000  # alerts per 1M live checks

    lag_rows = []
    for tau in [0.1, 0.5, 2.0, 10.0, 30.0]:
        p_u = 1.0 - math.exp(-lam_unif * tau)
        p_h = 1.0 - math.exp(-lam_hot * tau)
        p_h2 = p_h * p_h
        lag_rows.append({
            "tau_lag_s": tau,
            "fp_unif_pct": round(p_u * 100.0, 4),
            "fp_hot_single_pct": round(p_h * 100.0, 4),
            "fp_hot_twopass_pct": round(p_h2 * 100.0, 5),
            "alerts_per_1m_hot_single": round(p_h * batch_size),
            "alerts_per_1m_hot_twopass": round(p_h2 * batch_size),
        })

    sample_rows = []
    for p_d in [1e-3, 1e-4, 1e-5, 1e-6]:
        n_99 = math.ceil(math.log(0.01) / math.log(1.0 - p_d))
        n_999 = math.ceil(math.log(0.001) / math.log(1.0 - p_d))
        miss_at_10k = (1.0 - p_d) ** 10_000
        sample_rows.append({
            "defect_rate": p_d,
            "defect_ppm": round(p_d * 1e6, 1),
            "defective_rows_in_100m": round(p_d * n_total),
            "n_min_99": n_99,
            "n_min_999": n_999,
            "miss_prob_at_10k_pct": round(miss_at_10k * 100.0, 2),
        })

    return {
        "n_total": n_total,
        "lam_w": lam_w,
        "lam_unif": lam_unif,
        "lam_hot": lam_hot,
        "lag_rows": lag_rows,
        "sample_rows": sample_rows,
    }


# ---------------------------------------------------------------------------
# Model 4: "Last 10%" Long-Tail Decommissioning & Scream Test Convergence
# ---------------------------------------------------------------------------

def long_tail_decommission_model():
    """Model the 90/10 decommissioning timeline asymmetry and DNS TTL residual tail.

    Fleet: 1,000 services / dependency edges in a datacenter exit:
      - Cohort 1 (700 standard stateless services, 70%): 70 / week -> 10.0 weeks
      - Cohort 2 (200 stateful DB/MQ services, 20%):     25 / week ->  8.0 weeks (90% done at 18.0 w)
      - Cohort 3 (100 long-tail hidden deps, 10%: 35 hardcoded IP, 25 stale DNS, 20 rogue cron, 20 external/orphan):
          * Passive ticket chasing (4 / week):                       25.0 weeks -> 43.0 weeks total (58.1% in last 10%)
          * Active eBPF/NetFlow + 3-stage Scream Test (12.5 / week):  8.0 weeks -> 26.0 weeks total (saves 17.0 w / 39.5%)

    DNS residual tail after lowering TTL to 60s and switching records:
      Client mix: 70% compliant (TTL 60s), 18% recursive/ISP sticky (TTL 3,600s),
                  8% JVM/Go legacy cache (TTL 86,400s), 4% hardcoded IP (never decays).
      Remaining stale share at time t: sum(w_i * exp(-t / tau_i)) + w_hardcoded.
    """
    c1_weeks = 700.0 / 70.0  # 10.0 w
    c2_weeks = 200.0 / 25.0  # 8.0 w
    first_90_weeks = c1_weeks + c2_weeks  # 18.0 w

    c3_passive_weeks = 100.0 / 4.0  # 25.0 w
    total_passive_weeks = first_90_weeks + c3_passive_weeks  # 43.0 w
    passive_tail_share_pct = (c3_passive_weeks / total_passive_weeks) * 100.0

    c3_active_weeks = 100.0 / 12.5  # 8.0 w
    total_active_weeks = first_90_weeks + c3_active_weeks  # 26.0 w
    active_tail_share_pct = (c3_active_weeks / total_active_weeks) * 100.0
    weeks_saved = total_passive_weeks - total_active_weeks
    time_reduction_pct = (weeks_saved / total_passive_weeks) * 100.0

    # Mixed client stale-traffic decay after DNS cutover (t in hours)
    dns_decay = []
    for label, t_h in [
        ("切流后 5 分钟", 5.0 / 60.0),
        ("切流后 1 小时", 1.0),
        ("切流后 6 小时", 6.0),
        ("切流后 24 小时", 24.0),
        ("切流后 72 小时", 72.0),
        ("切流后 168 小时（7 天）", 168.0),
    ]:
        t_s = t_h * 3_600.0
        compliant = 0.70 * math.exp(-t_s / 60.0)
        sticky_isp = 0.18 * math.exp(-t_s / 3_600.0)
        legacy_jvm = 0.08 * math.exp(-t_s / 86_400.0)
        hardcoded = 0.04
        rem_pct = (compliant + sticky_isp + legacy_jvm + hardcoded) * 100.0
        dns_decay.append({
            "label": label,
            "hours": round(t_h, 3),
            "remaining_old_traffic_pct": round(rem_pct, 2),
            "hardcoded_floor_pct": 4.0,
        })

    return {
        "total_services": 1_000,
        "cohort_breakdown": {
            "standard_stateless": 700,
            "stateful_db_mq": 200,
            "long_tail_total": 100,
            "hardcoded_ip": 35,
            "stale_dns_ttl": 25,
            "unregistered_cron": 20,
            "external_whitelist_or_orphan": 20,
        },
        "c1_weeks": c1_weeks,
        "c2_weeks": c2_weeks,
        "first_90_weeks": first_90_weeks,
        "passive_last10_weeks": c3_passive_weeks,
        "passive_total_weeks": total_passive_weeks,
        "passive_tail_share_pct": round(passive_tail_share_pct, 1),
        "active_last10_weeks": c3_active_weeks,
        "active_total_weeks": total_active_weeks,
        "active_tail_share_pct": round(active_tail_share_pct, 1),
        "weeks_saved": weeks_saved,
        "time_reduction_pct": round(time_reduction_pct, 1),
        "dns_decay": dns_decay,
    }


# ---------------------------------------------------------------------------
# Model 5: Physical/Logical Teardown Order & NIST SP 800-88 Sanitization
# ---------------------------------------------------------------------------

def decommission_wave_blast_model():
    """Compute NIST SP 800-88 sanitization durations and 5-layer teardown alert suppression.

    Sub-model A (NIST SP 800-88 Rev. 2 Sanitization Timing):
      500-server datacenter fleet, 8 x 16 TB drives per server = 4,000 drives (64 PB raw).
      Also compute 50-server small DC (8 x 16 TB = 400 drives, 6.4 PB raw).
      - Clear (1-pass sequential overwrite at 200 MB/s per 16 TB drive):
          16,000,000 MB / 200 MB/s = 80,000 s = 22.22 h per drive (parallel per host, plus ~1.5% bad-drive triage).
      - Purge (Cryptographic Erase via KMS/SED key zeroization):
          < 0.05 h key-destruction execution (after mandatory 7-30 day KMS waiting window).
      - Destroy (Industrial physical shredder at 150 drives/hour):
          4,000 / 150 = 26.67 h active shredding (+ chain-of-custody transport/certification).

    Sub-model B (Alert Storm & Ghost-Resource Suppression):
      500 servers x 12 host alert rules + 80 cluster-level rules = 6,080 alert sources.
      Naive power-off before detaching monitoring/IaC -> 6,080 firing alerts + Terraform drift recreate loop.
      Strict 5-layer reverse teardown -> 0 false teardown alerts, 100% signal preserved for real breaks.
    """
    servers = 500
    drives_per_server = 8
    drive_tb = 16.0
    total_drives = servers * drives_per_server  # 4,000
    total_pb = total_drives * drive_tb / 1_000.0  # 64.0 PB

    overwrite_speed_mbs = 200.0  # decimal MB/s
    clear_per_drive_h = (drive_tb * 1_000_000.0 / overwrite_speed_mbs) / 3_600.0  # 22.22 h
    failed_drives_est = round(total_drives * 0.015)  # 60 drives failing mid-wipe requiring physical Destroy

    shred_rate_per_h = 150.0
    destroy_500_h = total_drives / shred_rate_per_h  # 26.67 h
    destroy_50_h = (50 * drives_per_server) / shred_rate_per_h  # 2.67 h

    host_rules = 12
    cluster_rules = 80
    naive_alerts = servers * host_rules + cluster_rules  # 6,080

    return {
        "servers": servers,
        "drives_per_server": drives_per_server,
        "drive_tb": drive_tb,
        "total_drives": total_drives,
        "total_pb": total_pb,
        "sanitization": [
            {
                "method": "Clear（单遍全盘覆写，200 MB/s）",
                "nist_level": "Clear",
                "exec_hours_500_servers": round(clear_per_drive_h, 2),
                "reusable_media": True,
                "note": f"单盘 16 TB 需 {clear_per_drive_h:.2f} h，约 {failed_drives_est} 块坏盘覆写失败需转物理销毁",
            },
            {
                "method": "Purge（NIST SP 800-88 加密擦除 CE）",
                "nist_level": "Purge",
                "exec_hours_500_servers": 0.05,
                "reusable_media": True,
                "note": "销毁 KMS/SED 密钥秒级失效（另含 7–30 天防误删等待期）",
            },
            {
                "method": "Destroy（工业碎盘机 150 块/小时）",
                "nist_level": "Destroy",
                "exec_hours_500_servers": round(destroy_500_h, 2),
                "reusable_media": False,
                "note": f"4,000 块盘纯碎盘 {destroy_500_h:.2f} h（50 台规模约 {destroy_50_h:.2f} h），需含押运与销毁证明",
            },
        ],
        "failed_drives_est": failed_drives_est,
        "destroy_50_servers_h": round(destroy_50_h, 2),
        "alert_storm": {
            "naive_poweroff_alerts": naive_alerts,
            "ordered_teardown_alerts": 0,
            "suppression_pct": 100.0,
        },
    }


def run_all():
    return {
        "model1_migration_catchup": migration_catchup_window(),
        "model2_overlap_cost": overlap_cost_model(),
        "model3_reconciliation_error": reconciliation_error_model(),
        "model4_long_tail_decommission": long_tail_decommission_model(),
        "model5_decommission_teardown": decommission_wave_blast_model(),
    }


def selftest():
    data = run_all()
    m1 = data["model1_migration_catchup"]
    assert m1["bw_mig_gbs"] == 2.0, m1
    assert abs(m1["t_bulk_h"] - 69.44) < 0.01, m1
    assert abs(m1["d_delta_tb"] - 100.0) < 0.01, m1
    assert abs(m1["t_catchup_h"] - 17.36) < 0.01, m1
    assert abs(m1["t_total_h"] - 86.81) < 0.01, m1
    assert m1["rho_sweep"][-1]["diverges"] is True
    assert abs(m1["rho_sweep"][-2]["t_total_h"] - 694.44) < 0.05

    m2 = data["model2_overlap_cost"]
    assert m2["scenarios"][0]["total_overlap_investment_usd"] == 1_050_000.0
    assert m2["scenarios"][0]["breakeven_from_day0_mo"] == 14.5
    assert m2["scenarios"][2]["total_overlap_investment_usd"] == 2_850_000.0
    assert m2["scenarios"][2]["breakeven_from_day0_mo"] == 38.5
    assert m2["scenarios"][3]["total_overlap_investment_usd"] == 4_650_000.0
    assert m2["scenarios"][3]["breakeven_from_day0_mo"] == 62.5

    m3 = data["model3_reconciliation_error"]
    row_2s = [r for r in m3["lag_rows"] if r["tau_lag_s"] == 2.0][0]
    assert row_2s["alerts_per_1m_hot_single"] == 7968, row_2s
    assert row_2s["alerts_per_1m_hot_twopass"] == 63, row_2s
    row_1ppm = [r for r in m3["sample_rows"] if r["defect_rate"] == 1e-6][0]
    assert row_1ppm["n_min_99"] == 4_605_168, row_1ppm
    assert row_1ppm["miss_prob_at_10k_pct"] == 99.0, row_1ppm

    m4 = data["model4_long_tail_decommission"]
    assert m4["first_90_weeks"] == 18.0
    assert m4["passive_last10_weeks"] == 25.0
    assert m4["passive_total_weeks"] == 43.0
    assert m4["active_last10_weeks"] == 8.0
    assert m4["active_total_weeks"] == 26.0
    assert m4["weeks_saved"] == 17.0
    assert abs(m4["time_reduction_pct"] - 39.5) < 0.1
    assert m4["dns_decay"][-1]["remaining_old_traffic_pct"] >= 4.0

    m5 = data["model5_decommission_teardown"]
    assert m5["total_drives"] == 4_000
    assert abs(m5["sanitization"][0]["exec_hours_500_servers"] - 22.22) < 0.01
    assert abs(m5["sanitization"][2]["exec_hours_500_servers"] - 26.67) < 0.01
    assert m5["alert_storm"]["naive_poweroff_alerts"] == 6_080
    assert m5["alert_storm"]["ordered_teardown_alerts"] == 0
    print("SELFTEST PASS: all 5 PLT-23 models verified.")


def print_text_report(data):
    m1 = data["model1_migration_catchup"]
    print("=== MODEL 1: PB-SCALE BULK + INCREMENTAL CDC CATCH-UP WINDOW ===")
    print(
        f"D0={m1['d0_tb']:.0f} TB | BW_net_eff={m1['bw_net_eff_gbs']:.1f} GB/s, "
        f"BW_src={m1['bw_src_gbs']:.1f} GB/s, BW_dst={m1['bw_dst_gbs']:.1f} GB/s "
        f"-> BW_mig={m1['bw_mig_gbs']:.1f} GB/s ({m1['bottleneck']})"
    )
    print(
        f"Baseline lambda_write={m1['lam_base_gbs']:.2f} GB/s ({m1['lam_daily_tb']:.2f} TB/day): "
        f"T_bulk={m1['t_bulk_h']:.2f} h, Delta={m1['d_delta_tb']:.1f} TB, "
        f"T_catchup={m1['t_catchup_h']:.2f} h -> T_total={m1['t_total_h']:.2f} h ({m1['t_total_days']:.2f} d)"
    )
    for r in m1["rho_sweep"]:
        if r["diverges"]:
            print(f"  rho={r['rho']:.2f} (lam={r['lambda_write_gbs']:.2f} GB/s): DIVERGES (INF)")
        else:
            print(
                f"  rho={r['rho']:.2f} (lam={r['lambda_write_gbs']:.2f} GB/s): "
                f"mult={r['multiplier']:.2f}x | catchup={r['t_catchup_h']:.2f} h | "
                f"total={r['t_total_h']:.2f} h ({r['t_total_days']:.2f} d)"
            )
    print("Transport seed options (500 TB bulk):")
    for r in m1["transport_rows"]:
        print(
            f"  {r['label']}: eff={r['eff_gbs']:.2f} GB/s, copy={r['copy_h']:.2f} h, "
            f"logistics={r['fixed_logistics_h']:.1f} h -> total={r['seed_total_h']:.2f} h ({r['seed_total_days']:.2f} d)"
        )

    m2 = data["model2_overlap_cost"]
    print("\n=== MODEL 2: DUAL-RUNNING OVERLAP COST & BREAK-EVEN ===")
    print(
        f"C_old=${m2['c_old_usd']:,.0f}/mo, C_new=${m2['c_new_usd']:,.0f}/mo, "
        f"Delta=${m2['delta_c_usd']:,.0f}/mo, T_mig={m2['t_mig_mo']:.0f} mo, C_xfer=${m2['c_xfer_usd']:,.0f}"
    )
    for s in m2["scenarios"]:
        print(
            f"  {s['label']}: T_tail={s['t_tail_mo']:.0f} mo | I_ov=${s['total_overlap_investment_m']:.2f}M "
            f"| payback={s['payback_after_exit_mo']:.1f} mo | break-even={s['breakeven_from_day0_mo']:.1f} mo "
            f"| 24m net=${s['net_savings_24m_usd']:,.0f}"
        )

    m3 = data["model3_reconciliation_error"]
    print("\n=== MODEL 3: DUAL-WRITE RECONCILIATION FP & FN ===")
    print("Async lag false positives (N=100M, Lambda_w=50k/s; hot 10% keys take 80% writes):")
    for r in m3["lag_rows"]:
        print(
            f"  tau={r['tau_lag_s']:4.1f}s | unif={r['fp_unif_pct']:.4f}% | "
            f"hot_1pass={r['fp_hot_single_pct']:.4f}% ({r['alerts_per_1m_hot_single']:,}/1M) | "
            f"hot_2pass={r['fp_hot_twopass_pct']:.5f}% ({r['alerts_per_1m_hot_twopass']:,}/1M)"
        )
    print("Random sampling false negatives:")
    for r in m3["sample_rows"]:
        print(
            f"  p_d={r['defect_rate']:.0e} ({r['defect_ppm']:6.1f} ppm, {r['defective_rows_in_100m']:,} rows/100M) | "
            f"n_99%={r['n_min_99']:,} | n_99.9%={r['n_min_999']:,} | miss@10k={r['miss_prob_at_10k_pct']:.2f}%"
        )

    m4 = data["model4_long_tail_decommission"]
    print("\n=== MODEL 4: LAST-10% LONG-TAIL DECOMMISSION & DNS RESIDUAL ===")
    print(
        f"1,000 services: first 90% = {m4['first_90_weeks']:.1f} w (C1={m4['c1_weeks']:.1f}w + C2={m4['c2_weeks']:.1f}w)"
    )
    print(
        f"  Passive chasing: last 10% = {m4['passive_last10_weeks']:.1f} w -> total {m4['passive_total_weeks']:.1f} w "
        f"(tail share {m4['passive_tail_share_pct']:.1f}%)"
    )
    print(
        f"  Active Scream Test: last 10% = {m4['active_last10_weeks']:.1f} w -> total {m4['active_total_weeks']:.1f} w "
        f"(tail share {m4['active_tail_share_pct']:.1f}%, saved {m4['weeks_saved']:.1f} w / {m4['time_reduction_pct']:.1f}%)"
    )
    for r in m4["dns_decay"]:
        print(f"  DNS {r['label']}: remaining={r['remaining_old_traffic_pct']:.2f}% (hardcoded floor {r['hardcoded_floor_pct']:.1f}%)")

    m5 = data["model5_decommission_teardown"]
    print("\n=== MODEL 5: NIST SP 800-88 SANITIZATION & ALERT-STORM SUPPRESSION ===")
    print(f"Fleet: {m5['servers']} servers x {m5['drives_per_server']} x {m5['drive_tb']:.0f} TB = {m5['total_drives']:,} drives ({m5['total_pb']:.1f} PB)")
    for s in m5["sanitization"]:
        print(f"  {s['method']}: {s['exec_hours_500_servers']:.2f} h | reuse={s['reusable_media']} | {s['note']}")
    print(
        f"Alert storm: naive power-off = {m5['alert_storm']['naive_poweroff_alerts']:,} alerts "
        f"vs 5-layer ordered teardown = {m5['alert_storm']['ordered_teardown_alerts']} alerts "
        f"({m5['alert_storm']['suppression_pct']:.1f}% suppressed)"
    )


def main(argv=None):
    parser = argparse.ArgumentParser(description="PLT-23 quantitative models.")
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
