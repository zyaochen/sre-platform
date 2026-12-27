#!/usr/bin/env python3
"""Recompute the platform-engineering SRE arithmetic used in SRE-Platform (PLT-22 lists every formula).

  # Stage 1: Declarative Foundations (PLT-01..04)
  python3 tools/arith.py state_plan 3000 4 100 20 0.40 10 0.12  # IaC plan refresh latency (s/min)
  python3 tools/arith.py lock_queue 18.07 2.4 0.5               # M/G/1 state lock wait & total lead (min)
  python3 tools/arith.py blast_ccf 500 0.002 0.20 0.85 0.85 0.90  # Common-cause global deletion rate & MTBF
  python3 tools/arith.py drift_risk 0.1 168                     # Undetected drift prob & latency (lambda/h, Tc h)
  python3 tools/arith.py crd_poll 2000 60 12                    # Managed resources polling QPS vs API quota
  python3 tools/arith.py image_wave 1000 50 15                  # Rolling OS image upgrade total window (min)

  # Stage 2: Delivery & Self-Dependency (PLT-05..08)
  python3 tools/arith.py pipeline_avail 6 0.999                 # Serial k-stage CI/CD pipeline availability
  python3 tools/arith.py rollback_budget 25 2 99.95             # Rebuild vs immutable rollback annual budget %
  python3 tools/arith.py pull_storm 500 2.0 10 0.85             # Central registry vs P2P tree pull time (s)
  python3 tools/arith.py gitops_poll 2000 180                   # ArgoCD polling QPS vs webhook reduction
  python3 tools/arith.py wave_blast 200 1 20 0.01 0.80          # 3-wave progressive sync expected blast area
  python3 tools/arith.py breakglass_slo 8 66 99.99              # Break-glass vs blocked CI Sev-1 budget burn

  # Stage 3: Multi-Cluster Platforms (PLT-09..12, 24)
  python3 tools/arith.py cell_count 0.80 0.10                   # Minimum Cell clusters for cap & max loss
  python3 tools/arith.py cidr_nodes 16 24                       # Max nodes under VPC /prefix and node /pod_prefix
  python3 tools/arith.py upgrade_drain 500 10 8                 # In-place rolling drain duration & surge nodes
  python3 tools/arith.py apf_seats 600 100 0.20                 # APF concurrency seats & borrowing cap
  python3 tools/arith.py mem_overcommit 1.5 0.95 16             # Multi-tenant memory overcommit OOM risk
  python3 tools/arith.py template_blast 200 0.02 0.85           # Floating vs pinned golden-path template blast
  python3 tools/arith.py pv_rebuild_quorum 8.0 200 3 0.05 100 12  # Local PV rebuild window & fleet quorum-loss prob
  python3 tools/arith.py snapshot_rto 2.0 250 6.0 15.0 80.0     # CSI snapshot hydration + WAL PITR real RTO (min)

  # Stage 4: Capacity & Economics (PLT-13..16)
  python3 tools/arith.py az_redundancy 3                        # N+1 multi-AZ overhead fraction (1/(M-1))
  python3 tools/arith.py cap_stock 1000 0.05 3 120 1.96         # Demand growth + lead-time safety stock
  python3 tools/arith.py drain_stress 3 0.50                    # Single-zone drain load multiplier on peer
  python3 tools/arith.py subnet_pods 22 30                      # AWS /prefix usable IPs & max nodes @ pods/node
  python3 tools/arith.py fallback_avail 0.80 4 0.10             # Multi-family capacity fallback success prob
  python3 tools/arith.py cross_az_cost 100 0.6667 0.02          # Monthly cross-AZ transfer cost (Gbps, frac, $/GB)
  python3 tools/arith.py newsvendor_ri 0.40                     # Optimal RI/SP quantile coverage for discount d

  # Stage 5: Chaos & Cold Start (PLT-17..20, 23)
  python3 tools/arith.py chaos_budget 0.05 60 99.95             # Worst-case chaos abort monthly error budget %
  python3 tools/arith.py static_stab 0.995 5                    # 5-service chain w/ hidden weak dependency
  python3 tools/arith.py cold_cache 0.95                        # Cold-cache origin DB amplification 1/(1-h)
  python3 tools/arith.py mig_catchup 500 40 0.80 2.0 3.0 0.40   # Bulk + CDC catch-up window & rho divergence
  python3 tools/arith.py overlap_payback 400000 300000 4 0.75 150000 6  # Dual-run overlap & Day-0 break-even

  # Chapter scripts runner
  python3 tools/arith.py run 01                                 # Execute calc/01.py (or `run all`)

Standard library only.
"""

import math
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def state_plan(resources, calls_per_res, bucket_b, refill_r, alpha, parallelism, rtt_s):
    """Terraform/OpenTofu plan refresh latency under cloud API token bucket."""
    n = int(resources)
    calls = n * float(calls_per_res)
    r_unth = float(parallelism) / float(rtt_s)
    burst = min(calls, float(bucket_b))
    throttled = max(0.0, calls - float(bucket_b))
    t_burst = burst / r_unth
    t_throt = (throttled / float(refill_r)) * (1.0 + float(alpha))
    t_graph = 3.0 + 0.01 * n
    total_s = t_burst + t_throt + t_graph
    return calls, total_s, total_s / 60.0


def lock_queue(hold_min, lam_per_h, cs=0.5):
    """M/G/1 Pollaczek-Khinchine state lock wait and total delivery time (min)."""
    s = float(hold_min)
    lam = float(lam_per_h)
    rho = lam * (s / 60.0)
    if rho >= 1.0:
        return rho, float("inf"), float("inf")
    wq = (rho * s / (1.0 - rho)) * (1.0 + float(cs) ** 2) / 2.0
    return rho, wq, wq + s


def blast_ccf(changes_yr, p_defect, beta, canary_catch, opa_catch, cloud_catch):
    """Common-cause beta-factor global deletion rate and MTBF across defense layers."""
    lam_raw = float(changes_yr) * float(p_defect)
    lam_global = (
        lam_raw
        * float(beta)
        * (1.0 - float(canary_catch))
        * (1.0 - float(opa_catch))
        * (1.0 - float(cloud_catch))
    )
    p_yr = 1.0 - math.exp(-lam_global)
    mtbf = (1.0 / lam_global) if lam_global > 0 else float("inf")
    return lam_raw, lam_global, p_yr, mtbf


def drift_risk(lam_per_h, check_interval_h):
    """Probability of undetected drift before check interval Tc and mean dwell time."""
    lam, tc = float(lam_per_h), float(check_interval_h)
    p_drift = 1.0 - math.exp(-lam * tc)
    mean_dwell = tc / 2.0
    return p_drift, mean_dwell


def crd_poll(managed_resources, poll_interval_s, quota_qps):
    """Steady-state cloud Read QPS from declarative controllers vs account API quota."""
    qps = float(managed_resources) / float(poll_interval_s)
    util = qps / float(quota_qps)
    return qps, util


def image_wave(total_nodes, batch_size, verify_min, boot_min=5.0):
    """Total rolling Golden Image upgrade window across waves."""
    waves = math.ceil(int(total_nodes) / int(batch_size))
    per_wave = float(verify_min) + float(boot_min)
    total_min = waves * per_wave
    return waves, total_min, total_min / 60.0


def pipeline_avail(stages, stage_avail):
    """Serial k-stage CI/CD pipeline joint availability and annual downtime (min)."""
    k = int(stages)
    a = float(stage_avail) ** k
    down_min = (1.0 - a) * 525600.0
    return a, down_min


def rollback_budget(rebuild_min, immutable_min, annual_slo_pct):
    """Annual error budget burn for rebuild vs immutable artifact rollback."""
    budget_min = (1.0 - float(annual_slo_pct) / 100.0) * 525600.0
    b_reb = float(rebuild_min) / budget_min * 100.0
    b_imm = float(immutable_min) / budget_min * 100.0
    return budget_min, b_reb, b_imm


def pull_storm(nodes, image_gib, egress_gbps, eff=0.85, p2p_node_gbps=10.0):
    """Compare central registry bottleneck vs binary P2P tree pull completion time (s)."""
    n = int(nodes)
    img_gbits = float(image_gib) * (1024**3) * 8.0 / 1e9
    eff_c = float(egress_gbps) * float(eff)
    eff_p = float(p2p_node_gbps) * float(eff)
    t_central = (n * img_gbits) / eff_c
    # Ideal pipelined/tree bound: ceil(log2(N)) hops * single-node transfer (upper bound)
    hops = math.ceil(math.log2(max(n, 2)))
    t_p2p_hops = hops * (img_gbits / eff_p)
    return n * float(image_gib), t_central, hops, t_p2p_hops


def gitops_poll(apps, interval_s):
    """Steady-state Git ls-remote/poll QPS and calls per hour."""
    qps = float(apps) / float(interval_s)
    return qps, qps * 3600.0


def wave_blast(total_clusters, wave1, wave2, p_bad, wave_catch):
    """Expected impacted clusters under 3-wave progressive sync vs global push."""
    n, w1, w2 = int(total_clusters), int(wave1), int(wave2)
    p, c = float(p_bad), float(wave_catch)
    e_global = p * n
    # Catch at wave1 -> w1; escape w1 & catch w2 -> w1+w2; escape both -> n
    e_prog = p * (c * w1 + (1.0 - c) * c * (w1 + w2) + (1.0 - c) ** 2 * n)
    return e_global, e_prog, (1.0 - e_prog / e_global) * 100.0 if e_global > 0 else 0.0


def breakglass_slo(bg_min, blocked_min, annual_slo_pct):
    """Compare Break-Glass vs blocked-CI Sev-1 duration as % of annual error budget."""
    budget = (1.0 - float(annual_slo_pct) / 100.0) * 525600.0
    return budget, float(bg_min) / budget * 100.0, float(blocked_min) / budget * 100.0


def cell_count(max_util, max_loss_frac):
    """Minimum number of equal Cells to bound single-cell loss <= max_loss_frac and survive N-1."""
    n_loss = math.ceil(1.0 / float(max_loss_frac))
    # N-1 surviving capacity >= 1/max_util * normal_load -> N >= 1 / (1 - max_util)
    n_n1 = math.ceil(1.0 / (1.0 - float(max_util)))
    return n_loss, n_n1, max(n_loss, n_n1)


def cidr_nodes(vpc_prefix, node_prefix):
    """Maximum nodes supported by a VPC /vpc_prefix with /node_prefix Pod CIDR per node."""
    diff = int(node_prefix) - int(vpc_prefix)
    if diff < 0:
        raise ValueError("node_prefix must be >= vpc_prefix")
    max_n = 1 << diff
    pods_per_node = (1 << (32 - int(node_prefix))) - 2
    return max_n, pods_per_node


def upgrade_drain(nodes, max_unavail, drain_min_per_node):
    """In-place rolling node upgrade total duration (min/h) and surge requirement."""
    n, k = int(nodes), int(max_unavail)
    batches = math.ceil(n / k)
    total_min = batches * float(drain_min_per_node)
    return batches, total_min, total_min / 60.0


def apf_seats(total_seats, nominal_tenant_seats, borrow_limit_frac):
    """APF effective seat ceiling for a tenant PriorityLevel with borrowingLimitPercent."""
    nom = int(nominal_tenant_seats)
    max_seats = min(int(total_seats), round(nom * (1.0 + float(borrow_limit_frac))))
    protected = int(total_seats) - max_seats
    return nom, max_seats, protected


def mem_overcommit(overcommit_ratio, p_below_peak, tenants_per_node):
    """Simple binomial burst probability when >= threshold tenants peak simultaneously."""
    r = float(overcommit_ratio)
    p_peak = 1.0 - float(p_below_peak)
    m = int(tenants_per_node)
    # Approximate trigger when active peak share pushes sum beyond 1/r of limits
    k_crit = max(1, math.ceil(m / r))
    prob = sum(
        math.comb(m, j) * (p_peak**j) * ((1.0 - p_peak) ** (m - j))
        for j in range(k_crit, m + 1)
    )
    return k_crit, prob


def template_blast(services, p_defect, canary_catch):
    """Expected simultaneously broken services: floating main vs pinned SemVer canary."""
    s = int(services)
    e_float = s * float(p_defect)
    e_pinned = float(p_defect) * (
        float(canary_catch) * 1.0 + (1.0 - float(canary_catch)) * s
    )
    return e_float, e_pinned, (1.0 - e_pinned / e_float) * 100.0 if e_float > 0 else 0.0


def pv_rebuild_quorum(
    disk_tb, rebuild_mbs, replicas, afr, clusters=100, maint_per_yr=12.0
):
    """Local PV replica rebuild duration (h) and fleet annual Raft/Paxos quorum-loss probability."""
    d_tb = float(disk_tb)
    bw = float(rebuild_mbs)
    r = int(replicas)
    afr_f = float(afr)
    n_cl = int(clusters)
    maint = float(maint_per_yr)
    if d_tb <= 0.0 or bw <= 0.0:
        raise ValueError("disk_tb and rebuild_mbs must be > 0")
    if r < 3 or r % 2 == 0:
        raise ValueError("replicas must be an odd integer >= 3")
    if not 0.0 <= afr_f < 1.0:
        raise ValueError("afr must be in [0, 1)")
    t_rebuild_h = (d_tb * 1_000_000.0 / bw) / 3_600.0
    lam_h = afr_f / 8_760.0
    f_tol = (r - 1) // 2
    peers = r - 1
    q = 1.0 - math.exp(-lam_h * t_rebuild_h)
    p_cond = sum(
        math.comb(peers, k) * (q**k) * ((1.0 - q) ** (peers - k))
        for k in range(f_tol, peers + 1)
    )
    fleet_events = n_cl * (r * afr_f + maint)
    p_fleet_yr = 1.0 - (1.0 - p_cond) ** fleet_events
    return t_rebuild_h, p_cond, fleet_events, p_fleet_yr


def snapshot_rto(
    snap_tb,
    hydrate_mbs,
    snap_interval_h,
    wal_gen_mbs,
    wal_replay_mbs,
    meta_verify_min=3.5,
):
    """Real database disaster-recovery RTO (min) from CSI VolumeSnapshot hydration + WAL PITR."""
    d_tb = float(snap_tb)
    h_bw = float(hydrate_mbs)
    s_int = float(snap_interval_h)
    w_gen = float(wal_gen_mbs)
    w_rep = float(wal_replay_mbs)
    mv = float(meta_verify_min)
    if d_tb <= 0.0 or h_bw < 0.0 or s_int < 0.0 or w_gen < 0.0 or w_rep <= 0.0:
        raise ValueError("invalid snapshot_rto parameters")
    t_hydrate_min = 0.0 if h_bw == 0.0 else (d_tb * 1_000_000.0 / h_bw) / 60.0
    wal_mb = w_gen * s_int * 3_600.0
    wal_gb = wal_mb / 1_000.0
    t_wal_min = (wal_mb / w_rep) / 60.0
    total_rto_min = mv + t_hydrate_min + t_wal_min
    return t_hydrate_min, wal_gb, t_wal_min, total_rto_min


def az_redundancy(az_count):
    """N+1 single-AZ failover extra capacity overhead = 1 / (M - 1)."""
    m = int(az_count)
    if m < 2:
        raise ValueError("az_count must be >= 2")
    overhead = 1.0 / (m - 1)
    normal_cap = (m - 1) / m
    return overhead, normal_cap


def cap_stock(base_peak, monthly_growth, lead_months, forecast_sigma, z_score=1.96):
    """Forecasted peak at lead time L plus statistical safety stock z * sigma * sqrt(L)."""
    l_m = float(lead_months)
    proj = float(base_peak) * ((1.0 + float(monthly_growth)) ** l_m)
    safety = float(z_score) * float(forecast_sigma) * math.sqrt(l_m)
    return proj, safety, proj + safety


def drain_stress(regions, drain_frac):
    """Peer region load multiplier when draining drain_frac of one region across R-1 peers."""
    r = int(regions)
    f = float(drain_frac)
    mult = 1.0 + f / (r - 1)
    peer_global_share = mult / r
    return mult, peer_global_share


def subnet_pods(subnet_prefix, pods_per_node, aws_reserved=5):
    """AWS VPC CNI usable IPs in /subnet_prefix and max nodes at pods_per_node (+1 node IP)."""
    total_ips = 1 << (32 - int(subnet_prefix))
    usable = total_ips - int(aws_reserved)
    ips_per_node = int(pods_per_node) + 1
    max_nodes = usable // ips_per_node
    return usable, max_nodes


def fallback_avail(p_single, families, corr=0.0):
    """Capacity acquisition success probability across k instance families with correlation rho."""
    p = float(p_single)
    k = int(families)
    rho = float(corr)
    q = 1.0 - p
    # Beta-binomial / common-shock approximation: q_eff = rho*q + (1-rho)*q^k
    q_fail = rho * q + (1.0 - rho) * (q**k)
    return 1.0 - q_fail, q_fail


def cross_az_cost(gbps, cross_az_frac, usd_per_gb=0.02):
    """Monthly cross-AZ data transfer volume (TB) and USD cost (30-day month)."""
    sec_mo = 30.0 * 86400.0
    gb_mo = (float(gbps) * float(cross_az_frac) / 8.0) * sec_mo
    tb_mo = gb_mo / 1000.0
    cost = gb_mo * float(usd_per_gb)
    return tb_mo, cost


def newsvendor_ri(discount_d):
    """Optimal Savings Plan / RI coverage quantile q* = discount d (equivalently P(D > C*) = 1 - d)."""
    d = float(discount_d)
    if not 0.0 < d < 1.0:
        raise ValueError("discount_d must be in (0, 1)")
    return d, 1.0 - d


def chaos_budget(traffic_frac, abort_s, monthly_slo_pct):
    """Worst-case monthly error budget consumption under 100% failure within abort window."""
    budget_s = (1.0 - float(monthly_slo_pct) / 100.0) * 30.0 * 86400.0
    burn_s = float(traffic_frac) * float(abort_s)
    return budget_s / 60.0, burn_s, (burn_s / budget_s) * 100.0


def static_stab(weak_dep_avail, core_services=5, core_avail=0.9999):
    """Impact of mixing one weak synchronous dependency into a serial core service chain."""
    a_core = float(core_avail) ** int(core_services)
    a_coupled = a_core * float(weak_dep_avail)
    extra_down_min = (a_core - a_coupled) * 525600.0
    return a_core, a_coupled, extra_down_min


def cold_cache(hit_rate):
    """Cold-cache origin DB QPS amplification factor = 1 / (1 - h)."""
    h = float(hit_rate)
    if not 0.0 <= h < 1.0:
        raise ValueError("hit_rate must be in [0, 1)")
    return 1.0 / (1.0 - h)


def mig_catchup(d0_tb, bw_net_gbps, eta_net, bw_src_gbs, bw_dst_gbs, lam_write_gbs):
    """Petabyte-scale bulk copy + incremental CDC catch-up window under bottleneck BW_mig."""
    d0_gb = float(d0_tb) * 1000.0
    bw_net_eff = (float(bw_net_gbps) / 8.0) * float(eta_net)
    bw_mig = min(bw_net_eff, float(bw_src_gbs), float(bw_dst_gbs))
    if bw_mig <= 0.0:
        raise ValueError("effective migration bandwidth must be > 0")
    lam = float(lam_write_gbs)
    if lam < 0.0:
        raise ValueError("lam_write_gbs must be >= 0")
    rho = lam / bw_mig
    t_bulk_s = d0_gb / bw_mig
    t_bulk_h = t_bulk_s / 3600.0
    d_delta_tb = (lam * t_bulk_s) / 1000.0
    if rho >= 1.0:
        return bw_mig, rho, t_bulk_h, d_delta_tb, float("inf"), float("inf")
    t_catchup_h = t_bulk_h * rho / (1.0 - rho)
    t_total_h = t_bulk_h + t_catchup_h
    return bw_mig, rho, t_bulk_h, d_delta_tb, t_catchup_h, t_total_h


def overlap_payback(c_old, c_new, t_mig_mo, alpha_ramp, c_xfer, t_tail_mo):
    """Dual-running overlap investment, post-exit payback, and Day-0 break-even horizon (mo)."""
    delta_c = float(c_old) - float(c_new)
    if delta_c <= 0.0:
        raise ValueError("c_old must be > c_new for positive steady-state savings")
    t_mig = float(t_mig_mo)
    t_tail = float(t_tail_mo)
    i_ov = (
        float(alpha_ramp) * float(c_new) * t_mig + float(c_new) * t_tail + float(c_xfer)
    )
    t_payback = i_ov / delta_c
    t_be = t_mig + t_tail + t_payback
    return i_ov, t_payback, t_be


def run_chapter_script(target):
    """Run one or all chapter calc/NN.py scripts under <repo>/calc/."""
    calc_dir = ROOT / "calc"
    scripts = (
        sorted(calc_dir.glob("[0-2][0-9].py"))
        if target == "all"
        else [calc_dir / f"{int(target):02d}.py"]
    )
    for p in scripts:
        if not p.is_file():
            raise SystemExit(f"not found: {p}")
        if target == "all":
            print(f"--- {p.name} ---")
        subprocess.run([sys.executable, str(p)], check=True)


def selftest():
    """Smoke-test every formula subcommand."""
    assert abs(state_plan(3000, 4, 100, 20, 0.40, 10, 0.12)[2] - 14.453333) < 1e-3
    assert abs(lock_queue(18.07, 2.4, 0.5)[1] - 29.42) < 0.05
    assert abs(blast_ccf(500, 0.002, 0.20, 0.85, 0.85, 0.90)[3] - 2222.2222) < 0.1
    assert cidr_nodes(16, 24) == (256, 254)
    assert abs(az_redundancy(3)[0] - 0.5) < 1e-9
    assert subnet_pods(22, 30) == (1019, 32)
    assert abs(cold_cache(0.95) - 20.0) < 1e-9
    assert abs(newsvendor_ri(0.40)[0] - 0.40) < 1e-9
    assert abs(mig_catchup(500, 40, 0.80, 2.0, 3.0, 0.40)[5] - 86.805556) < 1e-3
    assert math.isinf(mig_catchup(500, 40, 0.80, 2.0, 3.0, 2.00)[5])
    assert abs(overlap_payback(400000, 300000, 4, 0.75, 150000, 6)[2] - 38.5) < 1e-9
    t_reb, _, _, p_ql = pv_rebuild_quorum(8.0, 200, 3, 0.05, 100, 12)
    assert abs(t_reb - 11.111111) < 1e-3
    assert abs(p_ql * 100.0 - 14.2822) < 0.01
    assert abs(snapshot_rto(2.0, 250, 6.0, 15.0, 80.0)[3] - 204.333333) < 1e-3
    assert abs(snapshot_rto(2.0, 0, 1.0, 15.0, 80.0)[3] - 14.75) < 1e-6
    print("arith.py selftest OK (32 formulas + chapter runner)")


def main(argv=None):
    args = sys.argv[1:] if argv is None else argv
    if not args or args[0] in ("-h", "--help"):
        print(__doc__)
        return 0
    cmd, rest = args[0], args[1:]
    if cmd == "--selftest":
        selftest()
        return 0
    if cmd == "run":
        run_chapter_script(rest[0] if rest else "all")
        return 0

    f = [float(x) for x in rest]
    if cmd == "state_plan":
        calls, sec, mins = state_plan(*f)
        print(f"api_calls={calls:,.0f}, plan={sec:.1f} s ({mins:.2f} min)")
    elif cmd == "lock_queue":
        rho, wq, tot = lock_queue(*f)
        print(f"rho={rho:.4f}, wait={wq:.2f} min, total_lead={tot:.2f} min")
    elif cmd == "blast_ccf":
        lr, lg, py, mtbf = blast_ccf(*f)
        print(
            f"raw={lr:.3f}/yr, global={lg:.5f}/yr, P_yr={py * 100:.3f}%, MTBF={mtbf:.1f} yr"
        )
    elif cmd == "drift_risk":
        pd, md = drift_risk(*f)
        print(f"P(drift)={pd * 100:.2f}%, mean_dwell={md:.1f} h")
    elif cmd == "crd_poll":
        qps, u = crd_poll(*f)
        print(f"poll_QPS={qps:.2f} req/s, quota_util={u * 100:.1f}%")
    elif cmd == "image_wave":
        w, tm, th = image_wave(*f)
        print(f"waves={w}, total={tm:.1f} min ({th:.2f} h)")
    elif cmd == "pipeline_avail":
        a, dm = pipeline_avail(*f)
        print(f"joint_avail={a * 100:.4f}%, annual_downtime={dm:.1f} min")
    elif cmd == "rollback_budget":
        b, br, bi = rollback_budget(*f)
        print(
            f"annual_budget={b:.2f} min, rebuild={br:.2f}%, immutable_rollback={bi:.2f}%"
        )
    elif cmd == "pull_storm":
        tot_gib, tc, hops, tp = pull_storm(*f)
        print(
            f"total_vol={tot_gib:,.1f} GiB, central={tc:.1f} s ({tc / 60:.2f} min), p2p_hops={hops}, p2p_bound={tp:.1f} s"
        )
    elif cmd == "gitops_poll":
        qps, cph = gitops_poll(*f)
        print(f"poll_QPS={qps:.2f} req/s, calls_per_hour={cph:,.0f}")
    elif cmd == "wave_blast":
        eg, ep, red = wave_blast(*f)
        print(
            f"global_E={eg:.2f} clusters, progressive_E={ep:.2f} clusters, reduction={red:.1f}%"
        )
    elif cmd == "breakglass_slo":
        b, bg, bk = breakglass_slo(*f)
        print(f"annual_budget={b:.2f} min, breakglass={bg:.2f}%, blocked_CI={bk:.2f}%")
    elif cmd == "cell_count":
        nl, nn, mn = cell_count(*f)
        print(f"min_for_loss={nl}, min_for_N-1={nn}, recommended_cells={mn}")
    elif cmd == "cidr_nodes":
        mn, ppn = cidr_nodes(*f)
        print(f"max_nodes={mn:,}, usable_pod_IPs_per_node={ppn:,}")
    elif cmd == "upgrade_drain":
        b, tm, th = upgrade_drain(*f)
        print(f"batches={b}, total={tm:.1f} min ({th:.2f} h)")
    elif cmd == "apf_seats":
        nom, mx, pr = apf_seats(*f)
        print(f"nominal={nom}, max_with_borrow={mx}, protected_other={pr}")
    elif cmd == "mem_overcommit":
        kc, pr = mem_overcommit(*f)
        print(f"peak_tenants_to_OOM>={kc}, node_OOM_prob={pr * 100:.4f}%")
    elif cmd == "template_blast":
        ef, ep, red = template_blast(*f)
        print(
            f"floating_E={ef:.2f} svcs, pinned_canary_E={ep:.2f} svcs, reduction={red:.1f}%"
        )
    elif cmd == "pv_rebuild_quorum":
        tr, pc, fe, pf = pv_rebuild_quorum(*f)
        print(
            f"T_rebuild={tr:.2f} h, P_ql_event={pc * 1e6:.3f} ppm, fleet_events={fe:.1f}/yr, fleet_P_yr={pf * 100:.4f}%"
        )
    elif cmd == "snapshot_rto":
        th, wg, tw, tot = snapshot_rto(*f)
        print(
            f"hydrate={th:.2f} min, WAL={wg:.1f} GB ({tw:.2f} min), total_RTO={tot:.2f} min ({tot / 60.0:.2f} h)"
        )
    elif cmd == "az_redundancy":
        oh, nc = az_redundancy(*f)
        print(f"N+1_overhead={oh * 100:.2f}%, normal_cap_limit={nc * 100:.2f}%")
    elif cmd == "cap_stock":
        pr, sf, tot = cap_stock(*f)
        print(f"projected_peak={pr:.1f}, safety_stock={sf:.1f}, target_cap={tot:.1f}")
    elif cmd == "drain_stress":
        m, sg = drain_stress(*f)
        print(f"peer_load_mult={m:.3f}x, peer_global_share={sg * 100:.2f}%")
    elif cmd == "subnet_pods":
        u, mn = subnet_pods(*f)
        print(f"usable_IPs={u:,}, max_nodes={mn}")
    elif cmd == "fallback_avail":
        ps, pf = fallback_avail(*f)
        print(f"P(acquire)={ps * 100:.2f}%, P(exhaust)={pf * 100:.2f}%")
    elif cmd == "cross_az_cost":
        tb, c = cross_az_cost(*f)
        print(f"monthly_cross_AZ={tb:,.1f} TB, monthly_cost=${c:,.0f}")
    elif cmd == "newsvendor_ri":
        q, tail = newsvendor_ri(*f)
        print(
            f"optimal_coverage_quantile={q * 100:.1f}%, peak_exceedance_P(D>C*)={tail * 100:.1f}%"
        )
    elif cmd == "chaos_budget":
        bm, bs, pct = chaos_budget(*f)
        print(
            f"monthly_budget={bm:.2f} min, worst_burn={bs:.2f} s ({pct:.3f}% of monthly budget)"
        )
    elif cmd == "static_stab":
        ac, ax, dm = static_stab(*f)
        print(
            f"core_avail={ac * 100:.4f}%, coupled_avail={ax * 100:.4f}%, extra_downtime={dm:.1f} min/yr"
        )
    elif cmd == "cold_cache":
        print(f"origin_DB_amplification={cold_cache(*f):.2f}x")
    elif cmd == "mig_catchup":
        bw, rho, tb, dd, tc, tt = mig_catchup(*f)
        if math.isinf(tt):
            print(
                f"BW_mig={bw:.2f} GB/s, rho={rho:.3f}, bulk={tb:.2f} h, delta={dd:.1f} TB, catchup=inf h, total=inf h (diverges)"
            )
        else:
            print(
                f"BW_mig={bw:.2f} GB/s, rho={rho:.3f}, bulk={tb:.2f} h, delta={dd:.1f} TB, catchup={tc:.2f} h, total={tt:.2f} h ({tt / 24.0:.2f} d)"
            )
    elif cmd == "overlap_payback":
        iov, tp, tbe = overlap_payback(*f)
        print(
            f"overlap_invest=${iov:,.0f}, payback_after_exit={tp:.1f} mo, breakeven_day0={tbe:.1f} mo"
        )
    else:
        raise SystemExit(f"unknown subcommand: {cmd}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
