#!/usr/bin/env python3
"""Reproducible arithmetic for PLT-20: Regional Cold Start & Zero-Dependency Bootstrap.

Models included (pure Python standard library):
  1. cold_start_dag_cpm()      -- 4-tier, 12-component bootstrap DAG: serial vs tier-barrier
                                  parallel vs fine-grained CPM parallel (ES/EF/LS/LF/Slack).
  2. cycle_detection_demo()    -- Kahn's topological sort + Tarjan SCC detecting a single
                                  hidden reverse dependency edge (Tier 1 depending on Tier 2)
                                  and blast-radius sweep across tier-violation pairs.
  3. cold_cache_ramp_model()   -- Cold-cache DB QPS amplification 1/(1-h) across steady-state
                                  hit rates, direct 100% cutover collapse, premature 2-step
                                  overshoot, and 5-step progressive warm-up ramp.
  4. queue_backlog_drain()     -- Bimodal async queue backlog drain time after regional outage
                                  (headroom sweep, cold-mode divergence, sidelining + TTL).

All illustrative baseline parameters are explicitly labeled as illustrative (示意) in the text.
"""

from collections import deque
import math


# ---------------------------------------------------------------------------
# Model 1: 4-Tier 12-Component Cold-Start DAG & Critical Path Method (CPM)
# ---------------------------------------------------------------------------

# (id, tier, name_cn, duration_min, prereqs)
# Note: T2-K8S uses local static-Pod etcd (kubeadm pattern), so it depends on T0-DNS, T0-PKI,
# and T1-IAM/Registry rather than waiting for the business datastore T1-DB to finish restoring.
DAG_NODES = [
    ("T0-NET",   0, "物理网络与静态路由",        4.0, []),
    ("T0-DNS",   0, "最小本地权威DNS",           2.0, ["T0-NET"]),
    ("T0-PKI",   0, "离线根CA与引导镜像",        5.0, ["T0-NET"]),
    ("T1-KMS",   1, "区域KMS密钥服务",           6.0, ["T0-DNS", "T0-PKI"]),
    ("T1-DB",    1, "核心业务数据库集群",       16.0, ["T0-DNS", "T1-KMS"]),
    ("T1-IAM",   1, "区域身份与核心制品库",      8.0, ["T0-DNS", "T1-KMS"]),
    ("T2-K8S",   2, "容器控制面与CNI",          10.0, ["T0-DNS", "T0-PKI", "T1-IAM"]),
    ("T2-OBS",   2, "监控指标与日志告警",        7.0, ["T1-DB", "T2-K8S"]),
    ("T2-MQ",    2, "异步消息队列总线",          8.0, ["T1-IAM", "T2-K8S"]),
    ("T3-CACHE", 3, "分布式缓存集群",            5.0, ["T1-DB", "T2-K8S"]),
    ("T3-APP",   3, "核心在线业务微服务",        9.0, ["T1-DB", "T2-K8S", "T2-MQ", "T3-CACHE"]),
    ("T3-EDGE",  3, "外部网关与GSLB入口",        4.0, ["T3-APP", "T2-OBS"]),
]


def _kahn_order(nodes, edges_prereq):
    """Return (topo_order, stuck_nodes) using Kahn's algorithm.

    edges_prereq[u] = list of prerequisites p that must finish before u starts (edge p -> u).
    """
    adj = {n: [] for n in nodes}
    indeg = {n: 0 for n in nodes}
    for u, prereqs in edges_prereq.items():
        for p in prereqs:
            adj[p].append(u)
            indeg[u] += 1
    q = deque(sorted(n for n, d in indeg.items() if d == 0))
    order = []
    while q:
        u = q.popleft()
        order.append(u)
        for v in sorted(adj[u]):
            indeg[v] -= 1
            if indeg[v] == 0:
                q.append(v)
    stuck = [n for n in nodes if n not in set(order)]
    return order, stuck


def _tarjan_scc(nodes, edges_prereq):
    """Return strongly connected components with size > 1 (or self-loop).

    Edge direction: p -> u (p must precede u).
    """
    adj = {n: [] for n in nodes}
    for u, prereqs in edges_prereq.items():
        for p in prereqs:
            adj[p].append(u)

    index_counter = [0]
    stack = []
    on_stack = set()
    index = {}
    lowlink = {}
    sccs = []

    def strongconnect(v):
        index[v] = lowlink[v] = index_counter[0]
        index_counter[0] += 1
        stack.append(v)
        on_stack.add(v)
        for w in adj[v]:
            if w not in index:
                strongconnect(w)
                lowlink[v] = min(lowlink[v], lowlink[w])
            elif w in on_stack:
                lowlink[v] = min(lowlink[v], index[w])
        if lowlink[v] == index[v]:
            comp = []
            while True:
                w = stack.pop()
                on_stack.remove(w)
                comp.append(w)
                if w == v:
                    break
            if len(comp) > 1 or v in adj[v]:
                sccs.append(comp)

    for v in nodes:
        if v not in index:
            strongconnect(v)
    return sccs


def cold_start_dag_cpm():
    """Compute serial, tier-barrier parallel, and fine-grained CPM schedules for the 12-node DAG.

    Formulas:
      Serial RTO = sum(d_i)
      Fine-grained CPM:
        ES(v) = max(EF(p) for p in prereq(v)), or 0 if no prereq
        EF(v) = ES(v) + d_v
        RTO_cpm = max(EF(v))
        LF(v) = min(LS(s) for s in succ(v)), or RTO_cpm if sink
        LS(v) = LF(v) - d_v
        Slack(v) = LS(v) - ES(v); critical path nodes have Slack(v) == 0.
      Tier-barrier parallel:
        Tier k starts only after max(EF(u) for u in Tier k-1) completes; intra-tier deps honored.
    """
    node_ids = [n[0] for n in DAG_NODES]
    tier_map = {n[0]: n[1] for n in DAG_NODES}
    name_map = {n[0]: n[2] for n in DAG_NODES}
    dur_map = {n[0]: n[3] for n in DAG_NODES}
    prereq_map = {n[0]: list(n[4]) for n in DAG_NODES}
    succ_map = {n: [] for n in node_ids}
    for u, ps in prereq_map.items():
        for p in ps:
            succ_map[p].append(u)

    order, stuck = _kahn_order(node_ids, prereq_map)
    assert not stuck, f"Baseline DAG must be acyclic, got stuck={stuck}"

    # 1. Serial
    serial_rto = sum(dur_map.values())

    # 2. Fine-grained CPM
    es, ef = {}, {}
    for u in order:
        es[u] = max((ef[p] for p in prereq_map[u]), default=0.0)
        ef[u] = es[u] + dur_map[u]
    cpm_rto = max(ef.values())

    ls, lf = {}, {}
    for u in reversed(order):
        lf[u] = min((ls[s] for s in succ_map[u]), default=cpm_rto)
        ls[u] = lf[u] - dur_map[u]
    slack = {u: round(ls[u] - es[u], 6) for u in node_ids}
    crit_path = [u for u in order if slack[u] == 0.0]

    # 3. Tier-barrier parallel (strict tier synchronization gate between Tier k-1 and Tier k)
    tb_es, tb_ef = {}, {}
    tier_end = {}
    for t in sorted(set(tier_map.values())):
        gate = tier_end[t - 1] if t > 0 else 0.0
        for u in order:
            if tier_map[u] != t:
                continue
            intra = max((tb_ef[p] for p in prereq_map[u] if tier_map[p] == t), default=gate)
            tb_es[u] = max(gate, intra)
            tb_ef[u] = tb_es[u] + dur_map[u]
        tier_end[t] = max(tb_ef[u] for u in node_ids if tier_map[u] == t)
    tier_barrier_rto = max(tb_ef.values())

    # 4. Also compute CPM if T2-K8S had a hidden coupling to T1-DB (coupled control-plane baseline)
    coupled_prereq = {k: list(v) for k, v in prereq_map.items()}
    coupled_prereq["T2-K8S"].append("T1-DB")
    c_order, _ = _kahn_order(node_ids, coupled_prereq)
    c_ef = {}
    for u in c_order:
        c_ef[u] = max((c_ef[p] for p in coupled_prereq[u]), default=0.0) + dur_map[u]
    coupled_rto = max(c_ef.values())

    rows = []
    for u in node_ids:
        rows.append({
            "id": u, "tier": tier_map[u], "name": name_map[u], "dur": dur_map[u],
            "es": es[u], "ef": ef[u], "ls": ls[u], "lf": lf[u], "slack": slack[u],
            "critical": slack[u] == 0.0,
            "tb_es": tb_es[u], "tb_ef": tb_ef[u],
        })

    return {
        "serial_rto": serial_rto,
        "tier_barrier_rto": tier_barrier_rto,
        "tier_ends": tier_end,
        "coupled_cpm_rto": coupled_rto,
        "cpm_rto": cpm_rto,
        "speedup_vs_serial_pct": (1.0 - cpm_rto / serial_rto) * 100.0,
        "speedup_factor_serial": serial_rto / cpm_rto,
        "saved_vs_barrier_min": tier_barrier_rto - cpm_rto,
        "saved_vs_coupled_min": coupled_rto - cpm_rto,
        "critical_path": crit_path,
        "rows": rows,
    }


# ---------------------------------------------------------------------------
# Model 2: Hidden Reverse Edge Cycle Detection (Kahn + Tarjan SCC)
# ---------------------------------------------------------------------------

def cycle_detection_demo():
    """Inject single hidden reverse edges into the 12-node DAG and measure deadlock blast radius.

    A reverse edge (u depends on v where tier(u) < tier(v)) violates strict tier ordering.
    Primary case: T1-KMS requires T2-OBS (e.g., synchronous audit logging before unseal).
    """
    node_ids = [n[0] for n in DAG_NODES]
    base_prereq = {n[0]: list(n[4]) for n in DAG_NODES}

    scenarios = [
        ("无环基线（严格单向分层）", None, None),
        ("T0-DNS 隐蔽依赖 T1-IAM（Tier 0→Tier 1）", "T0-DNS", "T1-IAM"),
        ("T1-KMS 隐蔽依赖 T2-OBS（Tier 1→Tier 2，主示例）", "T1-KMS", "T2-OBS"),
        ("T1-IAM 隐蔽依赖 T2-K8S（Tier 1→Tier 2，Webhook/SPIRE 类）", "T1-IAM", "T2-K8S"),
        ("T2-K8S 隐蔽依赖 T3-APP（Tier 2→Tier 3，应用准入回调）", "T2-K8S", "T3-APP"),
    ]
    results = []
    for label, u, v in scenarios:
        prereq = {k: list(vals) for k, vals in base_prereq.items()}
        if u is not None:
            prereq[u].append(v)
        order, stuck = _kahn_order(node_ids, prereq)
        sccs = _tarjan_scc(node_ids, prereq)
        results.append({
            "label": label,
            "added_dep": f"{u} depends on {v}" if u else "none",
            "bootable_count": len(order),
            "stuck_count": len(stuck),
            "stuck_pct": len(stuck) / len(node_ids) * 100.0,
            "bootable": order,
            "stuck": stuck,
            "sccs": sccs,
        })
    return results


# ---------------------------------------------------------------------------
# Model 3: Cold-Cache Thundering Herd & 5-Step Progressive Warm-Up Model
# ---------------------------------------------------------------------------

def cold_cache_ramp_model():
    """Compute cold-cache DB QPS amplification 1/(1-h) and compare cutover strategies.

    Formulas:
      Steady-state DB QPS:   Q_db,steady = Q_in * (1 - h_0)
      Cold-start DB QPS:     Q_db,cold   = Q_in * (1 - 0) = Q_in
      Amplification factor:  A = Q_db,cold / Q_db,steady = 1 / (1 - h_0)
      Exponential warm-up:   h(V) = h_0 * (1 - exp(-V / V_0))
        where V is cumulative admitted request volume and V_0 is characteristic working-set
        fill volume (illustrative V_0 = 1.2e7 requests; Q_in = 100,000 QPS; h_0 = 0.95;
        DB sustainable peak capacity C_db = 12,000 QPS, safe operating ceiling = 85% = 10,200 QPS).
    """
    q_in = 100_000.0
    h0 = 0.95
    c_db = 12_000.0
    c_safe = 0.85 * c_db  # 10,200 QPS
    v0 = 1.0e7  # 10M requests characteristic working set

    # 1. Hit-rate amplification sweep (each baseline provisioned at 2.4x steady-state DB QPS)
    hit_sweep = []
    for h in [0.80, 0.90, 0.95, 0.98, 0.99]:
        q_steady = q_in * (1.0 - h)
        amp = 1.0 / (1.0 - h)
        c_prov = 2.4 * q_steady
        hit_sweep.append({
            "h0": h,
            "q_steady": q_steady,
            "q_cold": q_in,
            "amp": amp,
            "cold_vs_cap": q_in / c_prov,
        })

    # 2. Direct 100% cutover (with and without 2-retry amplification)
    direct_db_qps = q_in
    direct_vs_cap = direct_db_qps / c_db
    direct_retry_qps = q_in * 3.0  # 1 initial + 2 retries
    direct_retry_vs_cap = direct_retry_qps / c_db

    # 3. 5-step progressive ramp: (step_no, traffic_frac, hold_min)
    # Chosen so every step starts strictly below c_safe (10,200 QPS) and converges to 100% safely.
    steps_spec = [
        (1, 0.10, 12.5),  # 10k QPS * 750s = 7.5M req
        (2, 0.20,  7.5),  # 20k QPS * 450s = 9.0M req (cum 16.5M)
        (3, 0.40,  5.0),  # 40k QPS * 300s = 12.0M req (cum 28.5M)
        (4, 0.70,  3.0),  # 70k QPS * 180s = 12.6M req (cum 41.1M)
        (5, 1.00,  2.0),  # 100k QPS * 120s = 12.0M req (cum 53.1M)
    ]

    ramp_rows = []
    cum_v = 0.0
    cum_t = 0.0
    for step_no, frac, hold_min in steps_spec:
        q_adm = q_in * frac
        h_start = h0 * (1.0 - math.exp(-cum_v / v0))
        q_db_peak = q_adm * (1.0 - h_start)
        util_peak = q_db_peak / c_db * 100.0

        cum_v += q_adm * hold_min * 60.0
        cum_t += hold_min
        h_end = h0 * (1.0 - math.exp(-cum_v / v0))
        q_db_end = q_adm * (1.0 - h_end)

        ramp_rows.append({
            "step": step_no,
            "frac_pct": frac * 100.0,
            "q_adm": q_adm,
            "hold_min": hold_min,
            "cum_min": cum_t,
            "h_start_pct": h_start * 100.0,
            "h_end_pct": h_end * 100.0,
            "q_db_peak": q_db_peak,
            "q_db_end": q_db_end,
            "util_peak_pct": util_peak,
            "safe": q_db_peak <= c_safe,
        })

    # 4. Premature jump counter-example: after 6 min at 10% (cum_v = 3.6M), jump straight to 50%
    v_early = (q_in * 0.10) * (6.0 * 60.0)  # 3.6M req
    h_early = h0 * (1.0 - math.exp(-v_early / v0))
    q_db_overshoot = (q_in * 0.50) * (1.0 - h_early)
    overshoot_util_pct = q_db_overshoot / c_db * 100.0

    # 5. Pre-warmed Step-0 variant: offline top-key preload achieves h_init = 0.60 before opening 25%
    h_preload = 0.60
    q_db_preload_25 = (q_in * 0.25) * (1.0 - h_preload)  # 10,000 QPS

    return {
        "q_in": q_in,
        "h0": h0,
        "c_db": c_db,
        "c_safe": c_safe,
        "v0": v0,
        "q_db_steady": q_in * (1.0 - h0),
        "steady_util_pct": q_in * (1.0 - h0) / c_db * 100.0,
        "hit_sweep": hit_sweep,
        "direct_db_qps": direct_db_qps,
        "direct_vs_cap": direct_vs_cap,
        "direct_retry_qps": direct_retry_qps,
        "direct_retry_vs_cap": direct_retry_vs_cap,
        "ramp_rows": ramp_rows,
        "total_ramp_min": cum_t,
        "max_ramp_db_qps": max(r["q_db_peak"] for r in ramp_rows),
        "max_ramp_util_pct": max(r["util_peak_pct"] for r in ramp_rows),
        "overshoot": {
            "h_early_pct": h_early * 100.0,
            "q_db_overshoot": q_db_overshoot,
            "util_pct": overshoot_util_pct,
        },
        "preload_h_pct": h_preload * 100.0,
        "preload_25_db_qps": q_db_preload_25,
    }


# ---------------------------------------------------------------------------
# Model 4: Bimodal Queue Backlog Drain Model (AWS Builders' Library)
# ---------------------------------------------------------------------------

def queue_backlog_drain():
    """Compute asynchronous queue backlog drain time after a regional outage.

    Formula:
      Backlog accumulated during outage T_down: B = lambda_in * T_down
      With consumer throughput mu > lambda_in:  T_drain = B / (mu - lambda_in)
      With mu <= lambda_in:                     diverges (infinite backlog / bimodal lock-in).

    Illustrative baseline: T_down = 60 min (3,600 s), lambda_in = 2,000 msg/s (B = 7.20M msgs).
    """
    t_down_min = 60.0
    lam = 2_000.0  # msg/s
    backlog_msgs = lam * t_down_min * 60.0  # 7,200,000 msgs

    cases = [
        ("冷态性能折损（mu=1,800 msg/s，低于到达率）", 1_800.0, 1.0),
        ("低余量稳态（mu=2,200 msg/s，+10% 余量）",   2_200.0, 1.0),
        ("常规稳态（mu=2,500 msg/s，+25% 余量）",     2_500.0, 1.0),
        ("2x 弹性扩容（mu=4,000 msg/s，+100% 余量）", 4_000.0, 1.0),
        ("TTL 丢弃陈旧消息（留最近 15 min）+ 常规消费", 2_500.0, 0.25),
        ("旁路隔离积压队列 + TTL 15 min + 2x 扩容",   4_000.0, 0.25),
    ]
    rows = []
    for label, mu, keep_frac in cases:
        eff_backlog = backlog_msgs * keep_frac
        if mu <= lam:
            drain_min = math.inf
            drain_hr = math.inf
        else:
            drain_min = (eff_backlog / (mu - lam)) / 60.0
            drain_hr = drain_min / 60.0
        rows.append({
            "label": label,
            "mu": mu,
            "keep_frac_pct": keep_frac * 100.0,
            "eff_backlog_m": eff_backlog / 1e6,
            "drain_min": drain_min,
            "drain_hr": drain_hr,
        })
    return {
        "t_down_min": t_down_min,
        "lam": lam,
        "backlog_m": backlog_msgs / 1e6,
        "rows": rows,
    }


if __name__ == "__main__":
    print("=== MODEL 1: 4-TIER 12-COMPONENT COLD-START DAG (CPM) ===")
    m1 = cold_start_dag_cpm()
    print(f"Serial RTO:         {m1['serial_rto']:.1f} min")
    print(f"Tier-Barrier RTO:   {m1['tier_barrier_rto']:.1f} min  (tier ends: {m1['tier_ends']})")
    print(f"Coupled-K8S CPM:    {m1['coupled_cpm_rto']:.1f} min  (if T2-K8S waited on T1-DB)")
    print(f"Fine-Grained CPM:   {m1['cpm_rto']:.1f} min  (speedup vs serial: {m1['speedup_vs_serial_pct']:.1f}% / {m1['speedup_factor_serial']:.2f}x)")
    print(f"Saved vs barrier:   {m1['saved_vs_barrier_min']:.1f} min; saved vs coupled: {m1['saved_vs_coupled_min']:.1f} min")
    print(f"Critical path:      {' -> '.join(m1['critical_path'])}")
    print(f"{'ID':8s} {'T':2s} {'Dur':>5s} {'ES':>5s} {'EF':>5s} {'LS':>5s} {'LF':>5s} {'Slack':>6s} {'Crit':>5s} {'TB_EF':>6s}")
    for r in m1["rows"]:
        print(f"{r['id']:8s} T{r['tier']} {r['dur']:5.1f} {r['es']:5.1f} {r['ef']:5.1f} {r['ls']:5.1f} {r['lf']:5.1f} {r['slack']:6.1f} {str(r['critical']):>5s} {r['tb_ef']:6.1f}")

    print("\n=== MODEL 2: HIDDEN REVERSE EDGE CYCLE DETECTION ===")
    for r in cycle_detection_demo():
        print(f"{r['label']}")
        print(f"  dep={r['added_dep']} | bootable={r['bootable_count']}/12 | stuck={r['stuck_count']}/12 ({r['stuck_pct']:.1f}%) | SCC={r['sccs']}")

    print("\n=== MODEL 3: COLD-CACHE AMPLIFICATION & 5-STEP WARM-UP ===")
    m3 = cold_cache_ramp_model()
    print(f"Baseline: Q_in={m3['q_in']:.0f} QPS, h0={m3['h0']*100:.0f}%, Q_db_steady={m3['q_db_steady']:.0f} QPS ({m3['steady_util_pct']:.1f}% of C_db={m3['c_db']:.0f} QPS)")
    print(f"Direct 100% cold cutover: {m3['direct_db_qps']:.0f} QPS ({m3['direct_vs_cap']:.2f}x C_db); with 2 retries (3x): {m3['direct_retry_qps']:.0f} QPS ({m3['direct_retry_vs_cap']:.2f}x C_db)")
    print("Hit-rate sweep:")
    for r in m3["hit_sweep"]:
        print(f"  h0={r['h0']*100:4.0f}% -> Q_steady={r['q_steady']:7.0f} QPS, Amp={r['amp']:5.1f}x, Cold/Cap={r['cold_vs_cap']:.2f}x")
    print(f"5-Step Progressive Warm-Up (total {m3['total_ramp_min']:.1f} min, max DB QPS={m3['max_ramp_db_qps']:.0f} / {m3['max_ramp_util_pct']:.1f}% cap):")
    for r in m3["ramp_rows"]:
        print(f"  Step {r['step']}: {r['frac_pct']:5.1f}% ({r['q_adm']:7.0f} QPS) hold {r['hold_min']:4.1f}m (cum {r['cum_min']:4.1f}m) | h: {r['h_start_pct']:5.1f}%->{r['h_end_pct']:5.1f}% | DB peak={r['q_db_peak']:7.0f} ({r['util_peak_pct']:5.1f}%) end={r['q_db_end']:6.0f} | safe={r['safe']}")
    ov = m3["overshoot"]
    print(f"Premature 10%->50% jump at 6m: h={ov['h_early_pct']:.1f}%, DB peak={ov['q_db_overshoot']:.0f} QPS ({ov['util_pct']:.1f}% cap -> OVERLOAD)")
    print(f"Offline preload h={m3['preload_h_pct']:.0f}% allows immediate 25% open at DB={m3['preload_25_db_qps']:.0f} QPS")

    print("\n=== MODEL 4: BIMODAL QUEUE BACKLOG DRAIN ===")
    m4 = queue_backlog_drain()
    print(f"Outage={m4['t_down_min']:.0f} min, lambda={m4['lam']:.0f} msg/s, Backlog={m4['backlog_m']:.2f}M msgs")
    for r in m4["rows"]:
        d_str = "INF (diverges)" if math.isinf(r["drain_min"]) else f"{r['drain_min']:.1f} min ({r['drain_hr']:.2f} h)"
        print(f"  {r['label']}: mu={r['mu']:.0f}, eff={r['eff_backlog_m']:.2f}M -> {d_str}")
