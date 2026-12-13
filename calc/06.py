#!/usr/bin/env python3
"""Reproducible arithmetic models for PLT-06: Artifact Registry, Image Distribution & Pull Storms.

All calculations use Python standard library only. Every number appearing in
book/06-artifact-registry-image-distribution.md and
figures/06-artifact-registry-image-distribution/*.json is produced by running
this script.

Run:
    python3 calc/06.py
"""

import math


GIB_TO_GB = (1024 ** 3) / (1000 ** 3)  # 1.073741824 GB per GiB
GIB_TO_GBIT = (1024 ** 3) * 8 / 1e9  # 8.589934592 Gbit per GiB
MIB_TO_GBIT = (1024 ** 2) * 8 / 1e9  # 0.008388608 Gbit per MiB


def pull_storm_central_registry(
    n_nodes: int,
    image_gib: float,
    egress_gbps: float,
    efficiency: float = 0.85,
    unpack_s: float = 12.0,
) -> dict:
    """Compute fleet-wide pull completion time for a centralized OCI registry.

    Formulas:
        total_gib = n_nodes * image_gib
        total_gbit = total_gib * GIB_TO_GBIT
        t_theory_s = total_gbit / egress_gbps
        t_effective_s = total_gbit / (egress_gbps * efficiency) + unpack_s
        per_node_mbps = (egress_gbps * efficiency * 1000.0) / n_nodes

    Source: Bandwidth conservation lower bound + illustrative protocol efficiency
    (0.85) and local NVMe decompression/unpack time (12.0 s for 2 GiB image).
    """
    total_gib = n_nodes * image_gib
    total_tib = total_gib / 1024.0
    total_gbit = total_gib * GIB_TO_GBIT
    t_theory_s = total_gbit / egress_gbps
    t_effective_s = total_gbit / (egress_gbps * efficiency) + unpack_s
    per_node_mbps = (egress_gbps * efficiency * 1000.0) / n_nodes
    return {
        "n_nodes": n_nodes,
        "image_gib": image_gib,
        "egress_gbps": egress_gbps,
        "total_gib": total_gib,
        "total_tib": total_tib,
        "total_gbit": total_gbit,
        "t_theory_s": t_theory_s,
        "t_theory_min": t_theory_s / 60.0,
        "t_effective_s": t_effective_s,
        "t_effective_min": t_effective_s / 60.0,
        "per_node_mbps": per_node_mbps,
    }


def pull_storm_p2p_tree(
    n_nodes: int,
    image_gib: float,
    node_upload_gbps: float,
    fanout_k: int = 2,
    n_pieces: int = 256,
    efficiency: float = 0.85,
    scheduler_overhead_s: float = 2.0,
    unpack_s: float = 12.0,
    n_seeds: int = 3,
) -> dict:
    """Compute fleet-wide pull completion time under chunked pipelined P2P tree distribution.

    Model:
        An image of size S (GiB) is split into M = n_pieces chunks (e.g., 256 x 8 MiB).
        A k-ary distribution tree across N nodes has depth:
            D = ceil(log_k(N * (k - 1) + 1)) - 1  (for k > 1), else N - 1.
        Each parent shares its upload bandwidth B_up across k children, so one piece
        clears one hop in t_piece = k * (S_gbit / M) / B_up.

        Theoretical lower bound (efficiency = 1.0, zero control/unpack overhead):
            T_theory = (k * S_gbit / B_up) * (1 + (D - 1) / M)

        Store-and-forward reference (M = 1, no chunk pipelining):
            T_sf_theory = D * (k * S_gbit / B_up)

        Engineering effective time (with protocol efficiency, scheduler/DHT setup,
        seed first-piece fetch, and local unpack):
            T_effective = (k * S_gbit / (B_up * efficiency)) * (1 + (D - 1) / M)
                          + scheduler_overhead_s + unpack_s

        Upstream back-to-source savings (n_seeds fetch full image from Registry):
            back_to_source_gib = min(n_seeds, n_nodes) * image_gib
            offload_pct = (1 - back_to_source_gib / (n_nodes * image_gib)) * 100

    Source: Standard chunked-multicast / P2P pipelined tree bound (Dragonfly / Kraken model).
    """
    s_gbit = image_gib * GIB_TO_GBIT
    if fanout_k <= 1:
        depth = max(1, n_nodes - 1)
    else:
        # Number of levels (edges from root to deepest leaf) in a k-ary tree of N nodes
        depth = max(1, math.ceil(math.log(n_nodes * (fanout_k - 1) + 1, fanout_k)) - 1)
    t_single_stream_theory = (fanout_k * s_gbit) / node_upload_gbps
    t_theory_s = t_single_stream_theory * (1.0 + (depth - 1) / n_pieces)
    t_sf_theory_s = depth * t_single_stream_theory
    t_effective_s = (
        (fanout_k * s_gbit) / (node_upload_gbps * efficiency)
        * (1.0 + (depth - 1) / n_pieces)
        + scheduler_overhead_s
        + unpack_s
    )
    back_to_source_gib = min(n_seeds, n_nodes) * image_gib
    offload_pct = (1.0 - back_to_source_gib / (n_nodes * image_gib)) * 100.0
    return {
        "n_nodes": n_nodes,
        "image_gib": image_gib,
        "node_upload_gbps": node_upload_gbps,
        "fanout_k": fanout_k,
        "n_pieces": n_pieces,
        "piece_mib": (image_gib * 1024.0) / n_pieces,
        "depth": depth,
        "t_theory_s": t_theory_s,
        "t_sf_theory_s": t_sf_theory_s,
        "t_effective_s": t_effective_s,
        "t_effective_min": t_effective_s / 60.0,
        "back_to_source_gib": back_to_source_gib,
        "offload_pct": offload_pct,
    }


def image_slimming_and_cost(
    fat_gib: float = 1.8,
    slim_mib: float = 220.0,
    lazy_read_ratio: float = 0.15,
    pulls_per_month: int = 60_000,
    n_services: int = 200,
    tags_per_service: int = 50,
    unique_layer_ratio: float = 0.40,
    node_bw_gbps: float = 1.0,
    congested_bw_gbps: float = 0.1,
    unpack_mib_per_s: float = 150.0,
    manifest_auth_s: float = 1.5,
    lazy_mount_overhead_s: float = 1.2,
    # Official AWS pricing verified Dec 2026:
    # ECR Standard storage: $0.10/GB-month (aws.amazon.com/ecr/pricing/)
    # NAT Gateway data processing: $0.045/GB (aws.amazon.com/vpc/pricing/)
    # Internet egress (>5TB/mo or private ECR out): $0.09/GB (aws.amazon.com/ecr/pricing/)
    # Cross-AZ two-sided transfer ($0.01 out + $0.01 in = $0.02/GB, 2/3 pulls cross-AZ in 3-AZ cluster)
    ecr_storage_per_gb: float = 0.10,
    nat_proc_per_gb: float = 0.045,
    internet_egress_per_gb: float = 0.09,
    cross_az_two_sided_per_gb: float = 0.02,
    cross_az_fraction: float = 2.0 / 3.0,
) -> dict:
    """Compute single-node scale-out latency and monthly transfer/storage savings from slimming & lazy pulling.

    Formulas:
        slim_gib = slim_mib / 1024
        size_reduction_pct = (1 - slim_gib / fat_gib) * 100
        pull_s(size_mib, bw_gbps) = (size_mib * MIB_TO_GBIT) / bw_gbps
        total_start_s = manifest_auth_s + pull_s + size_mib / unpack_mib_per_s
        monthly_gb = pulls_per_month * size_gib * GIB_TO_GB

    Sources:
        - AWS ECR Pricing ($0.10/GB-mo storage, $0.09/GB internet egress, Dec 2026)
        - AWS VPC Pricing ($0.045/GB NAT Gateway processing, Dec 2026)
        - USENIX FAST '16 Slacker (6.4% read at startup; 15% conservative engineering ratio used for SOCI/eStargz)
    """
    fat_mib = fat_gib * 1024.0
    slim_gib = slim_mib / 1024.0
    lazy_mib = fat_mib * lazy_read_ratio

    size_reduction_pct = (1.0 - slim_gib / fat_gib) * 100.0
    size_ratio = fat_gib / slim_gib

    def node_latency(
        size_mib: float,
        bw_gbps: float,
        is_lazy: bool = False,
        range_reqs: int = 0,
        range_rtt_s: float = 0.045,
    ) -> dict:
        t_pull = (size_mib * MIB_TO_GBIT) / bw_gbps
        if is_lazy:
            # Lazy loading avoids upfront full tar unpack; pays zTOC/FUSE mount +
            # on-demand random HTTP Range RTT overhead + partial gzip chunk decode.
            t_range = range_reqs * range_rtt_s
            t_unpack = (size_mib / unpack_mib_per_s) * 0.45
            t_total = manifest_auth_s + lazy_mount_overhead_s + t_pull + t_range + t_unpack
            return {"pull_s": t_pull + t_range, "unpack_s": t_unpack, "total_s": t_total}
        t_unpack = size_mib / unpack_mib_per_s
        t_total = manifest_auth_s + t_pull + t_unpack
        return {"pull_s": t_pull, "unpack_s": t_unpack, "total_s": t_total}

    lat_1g = {
        "fat": node_latency(fat_mib, node_bw_gbps),
        "slim": node_latency(slim_mib, node_bw_gbps),
        "lazy_15pct": node_latency(lazy_mib, node_bw_gbps, is_lazy=True, range_reqs=30),
        "lazy_85pct_bad": node_latency(fat_mib * 0.85, node_bw_gbps, is_lazy=True, range_reqs=260),
    }
    lat_100m = {
        "fat": node_latency(fat_mib, congested_bw_gbps),
        "slim": node_latency(slim_mib, congested_bw_gbps),
        "lazy_15pct": node_latency(lazy_mib, congested_bw_gbps, is_lazy=True, range_reqs=30),
    }

    fat_mo_gib = pulls_per_month * fat_gib
    slim_mo_gib = pulls_per_month * slim_gib
    saved_mo_gib = fat_mo_gib - slim_mo_gib
    fat_mo_gb = fat_mo_gib * GIB_TO_GB
    slim_mo_gb = slim_mo_gib * GIB_TO_GB
    saved_mo_gb = fat_mo_gb - slim_mo_gb

    # Storage across fleet
    total_tags = n_services * tags_per_service
    fat_store_gb = total_tags * fat_gib * unique_layer_ratio * GIB_TO_GB
    slim_store_gb = total_tags * slim_gib * unique_layer_ratio * GIB_TO_GB

    costs = {
        "cross_az_fat_usd": fat_mo_gb * cross_az_fraction * cross_az_two_sided_per_gb,
        "cross_az_slim_usd": slim_mo_gb * cross_az_fraction * cross_az_two_sided_per_gb,
        "nat_fat_usd": fat_mo_gb * nat_proc_per_gb,
        "nat_slim_usd": slim_mo_gb * nat_proc_per_gb,
        "egress_fat_usd": fat_mo_gb * internet_egress_per_gb,
        "egress_slim_usd": slim_mo_gb * internet_egress_per_gb,
        "storage_fat_usd": fat_store_gb * ecr_storage_per_gb,
        "storage_slim_usd": slim_store_gb * ecr_storage_per_gb,
    }
    costs["cross_az_save_usd"] = costs["cross_az_fat_usd"] - costs["cross_az_slim_usd"]
    costs["nat_save_usd"] = costs["nat_fat_usd"] - costs["nat_slim_usd"]
    costs["egress_save_usd"] = costs["egress_fat_usd"] - costs["egress_slim_usd"]
    costs["storage_save_usd"] = costs["storage_fat_usd"] - costs["storage_slim_usd"]

    return {
        "fat_gib": fat_gib,
        "fat_mib": fat_mib,
        "slim_mib": slim_mib,
        "slim_gib": slim_gib,
        "lazy_mib": lazy_mib,
        "size_reduction_pct": size_reduction_pct,
        "size_ratio": size_ratio,
        "lat_1g": lat_1g,
        "lat_100m": lat_100m,
        "fat_mo_gib": fat_mo_gib,
        "slim_mo_gib": slim_mo_gib,
        "saved_mo_gib": saved_mo_gib,
        "fat_mo_gb": fat_mo_gb,
        "slim_mo_gb": slim_mo_gb,
        "saved_mo_gb": saved_mo_gb,
        "fat_store_gb": fat_store_gb,
        "slim_store_gb": slim_store_gb,
        "costs": costs,
    }


def rate_limit_critical_nodes(
    quota_per_6h: int,
    n_nat_ips: int,
    per_ip_scoped: bool,
    bg_pulls_used: int,
    images_per_node: int,
    arch_multiplier: int = 1,
) -> dict:
    """Compute critical concurrent node count before Docker Hub 429 / ImagePullBackOff.

    Formula:
        effective_quota = quota_per_6h * n_nat_ips if per_ip_scoped else quota_per_6h
        available = max(0, effective_quota - bg_pulls_used)
        n_crit = available // (images_per_node * arch_multiplier)

    Source: Docker Hub Pull Usage and Limits Documentation (Dec 2026):
        - Unauthenticated: 100 pulls / 6h per IPv4 address or IPv6 /64 subnet
        - Personal (authenticated): 200 pulls / 6h per account (NOT multiplied by NAT IPs)
        - Pro / Team / Business: Unlimited pulls (subject to fair use & abuse rate limits)
    """
    effective_quota = quota_per_6h * n_nat_ips if per_ip_scoped else quota_per_6h
    available = max(0, effective_quota - bg_pulls_used)
    pulls_per_node = images_per_node * arch_multiplier
    n_crit = available // pulls_per_node
    return {
        "effective_quota": effective_quota,
        "available": available,
        "images_per_node": images_per_node,
        "n_crit": n_crit,
        "first_failing_node": n_crit + 1,
    }


def concurrency_stream_amplification(
    n_nodes: int,
    parallel_images: int,
    concurrent_layers: int,
    manifest_reqs_per_image: int = 3,
) -> dict:
    """Compute fleet-wide concurrent blob streams and initial metadata request burst.

    Model:
        streams_per_node = parallel_images * concurrent_layers
        fleet_streams = n_nodes * streams_per_node
        metadata_burst = n_nodes * parallel_images * manifest_reqs_per_image
        (manifest_reqs_per_image ~ 3: auth token GET + manifest GET + config blob GET)

    Sources:
        - Kubernetes kubelet config: serializeImagePulls (default true), maxParallelImagePulls
        - containerd CRI config: max_concurrent_downloads (default 3)
        - containerd PR #6109 (bug #6054): 26-layer image spawning 26 concurrent fetches
    """
    streams_per_node = parallel_images * concurrent_layers
    fleet_streams = n_nodes * streams_per_node
    metadata_burst = n_nodes * parallel_images * manifest_reqs_per_image
    return {
        "n_nodes": n_nodes,
        "parallel_images": parallel_images,
        "concurrent_layers": concurrent_layers,
        "streams_per_node": streams_per_node,
        "fleet_streams": fleet_streams,
        "metadata_burst": metadata_burst,
    }


def kubelet_backoff_schedule(blocked_pods: int) -> dict:
    """Compute kubelet ImagePullBackOff exponential backoff schedule and retry load.

    Kubelet backoff progression: 10s, 20s, 40s, 80s, 160s, 300s (5m cap).
    In the first 30 s, a newly blocked pod fires at t=0s, t=10s, t=30s (3 attempts).
    In steady state (capped at 300s), blocked_pods generate blocked_pods / 300 req/s.

    Source: Kubernetes Images documentation (ImagePullBackOff exponential backoff capped at 5m).
    """
    delays = [10, 20, 40, 80, 160, 300]
    cumulative = []
    t = 0
    for d in delays:
        t += d
        cumulative.append(t)
    first_30s_reqs = blocked_pods * 3
    steady_qps = blocked_pods / 300.0
    steady_rpm = steady_qps * 60.0
    return {
        "delays_s": delays,
        "cumulative_s": cumulative,
        "first_30s_reqs": first_30s_reqs,
        "steady_qps": steady_qps,
        "steady_rpm": steady_rpm,
    }


if __name__ == "__main__":
    print("=" * 78)
    print("MODEL 1: 500-Node x 2 GiB Pull Storm (Total 1,000 GiB / 0.977 TiB)")
    print("=" * 78)
    for label, bw in [
        ("Central 10 Gbps", 10.0),
        ("Central 40 Gbps", 40.0),
        ("Central 100 Gbps", 100.0),
    ]:
        r = pull_storm_central_registry(500, 2.0, bw)
        print(
            f"{label:20s} | total={r['total_gib']:.0f} GiB ({r['total_tib']:.3f} TiB, {r['total_gbit']:.2f} Gbit) | "
            f"theory={r['t_theory_s']:.2f} s ({r['t_theory_min']:.2f} min) | "
            f"eff={r['t_effective_s']:.2f} s ({r['t_effective_min']:.2f} min) | "
            f"per_node={r['per_node_mbps']:.1f} Mbps"
        )

    for label, bup, k, m in [
        ("P2P Full-NIC 10G (k=2, M=256)", 10.0, 2, 256),
        ("P2P Full-NIC 10G (k=4, M=256)", 10.0, 4, 256),
        ("P2P Rate-Cap 2G (k=2, M=256)", 2.0, 2, 256),
        ("P2P Rate-Cap 4G (k=2, M=256)", 4.0, 2, 256),
    ]:
        r = pull_storm_p2p_tree(500, 2.0, bup, fanout_k=k, n_pieces=m)
        print(
            f"{label:32s} | depth={r['depth']} | piece={r['piece_mib']:.1f} MiB | "
            f"theory={r['t_theory_s']:.2f} s | sf_theory={r['t_sf_theory_s']:.2f} s | "
            f"eff={r['t_effective_s']:.2f} s ({r['t_effective_min']:.2f} min) | "
            f"upstream={r['back_to_source_gib']:.0f} GiB (offload {r['offload_pct']:.1f}%)"
        )

    print("\n--- Scaling Sweep (N = 50..2000, 2 GiB image) ---")
    for n in [50, 100, 250, 500, 1000, 2000]:
        c10 = pull_storm_central_registry(n, 2.0, 10.0)
        c40 = pull_storm_central_registry(n, 2.0, 40.0)
        p2 = pull_storm_p2p_tree(n, 2.0, 2.0, fanout_k=2, n_pieces=256)
        p10 = pull_storm_p2p_tree(n, 2.0, 10.0, fanout_k=2, n_pieces=256)
        print(
            f"N={n:4d} | 10G_eff={c10['t_effective_s']:7.1f} s ({c10['t_effective_min']:5.2f} m) | "
            f"40G_eff={c40['t_effective_s']:6.1f} s ({c40['t_effective_min']:5.2f} m) | "
            f"P2P_2G_eff={p2['t_effective_s']:5.2f} s (D={p2['depth']:2d}) | "
            f"P2P_10G_eff={p10['t_effective_s']:5.2f} s | speedup(10G/P2P2G)={c10['t_effective_s']/p2['t_effective_s']:.1f}x"
        )

    print("\n" + "=" * 78)
    print("MODEL 2: Image Slimming (1.8 GiB -> 220 MiB) & Lazy Pulling (SOCI/eStargz)")
    print("=" * 78)
    m2 = image_slimming_and_cost()
    print(
        f"Fat={m2['fat_gib']:.2f} GiB ({m2['fat_mib']:.1f} MiB) -> Slim={m2['slim_mib']:.0f} MiB ({m2['slim_gib']:.4f} GiB) | "
        f"Reduction={m2['size_reduction_pct']:.1f}% ({m2['size_ratio']:.2f}x smaller)"
    )
    print(f"Lazy 15% startup read = {m2['lazy_mib']:.1f} MiB")
    for bw_lbl, d in [("1.0 Gbps", m2["lat_1g"]), ("0.1 Gbps (100 Mbps)", m2["lat_100m"])]:
        print(f"  [{bw_lbl}]")
        for k, v in d.items():
            print(f"    {k:16s}: pull={v['pull_s']:6.2f} s, unpack={v['unpack_s']:5.2f} s, total={v['total_s']:6.2f} s")
    print(
        f"Monthly Pulls (60,000): Fat={m2['fat_mo_gib']:,.1f} GiB ({m2['fat_mo_gb']:,.1f} GB) -> "
        f"Slim={m2['slim_mo_gib']:,.1f} GiB ({m2['slim_mo_gb']:,.1f} GB) | "
        f"Saved={m2['saved_mo_gib']:,.1f} GiB ({m2['saved_mo_gb']:,.1f} GB)"
    )
    c = m2["costs"]
    print(f"  Cross-AZ (3-AZ, 2/3 cross, $0.02/GB): Fat=${c['cross_az_fat_usd']:,.2f} -> Slim=${c['cross_az_slim_usd']:,.2f} | Save=${c['cross_az_save_usd']:,.2f}/mo (${c['cross_az_save_usd']*12:,.2f}/yr)")
    print(f"  NAT GW ($0.045/GB):                   Fat=${c['nat_fat_usd']:,.2f} -> Slim=${c['nat_slim_usd']:,.2f} | Save=${c['nat_save_usd']:,.2f}/mo (${c['nat_save_usd']*12:,.2f}/yr)")
    print(f"  Internet Egress ($0.09/GB):           Fat=${c['egress_fat_usd']:,.2f} -> Slim=${c['egress_slim_usd']:,.2f} | Save=${c['egress_save_usd']:,.2f}/mo (${c['egress_save_usd']*12:,.2f}/yr)")
    print(f"  ECR Storage ($0.10/GB-mo, 40% uniq):  Fat=${c['storage_fat_usd']:,.2f} ({m2['fat_store_gb']:,.1f} GB) -> Slim=${c['storage_slim_usd']:,.2f} ({m2['slim_store_gb']:,.1f} GB) | Save=${c['storage_save_usd']:,.2f}/mo")

    print("\n" + "=" * 78)
    print("MODEL 3: Docker Hub Rate-Limit Critical Concurrent Nodes & Backoff")
    print("=" * 78)
    for label, q, nats, per_ip, bg in [
        ("Unauth (100/6h, 1 NAT IP, bg=20)", 100, 1, True, 20),
        ("Unauth (100/6h, 3 NAT IPs, bg=60)", 100, 3, True, 60),
        ("Personal Auth (200/6h, 1 acct, bg=20)", 200, 3, False, 20),
    ]:
        print(f"  {label}:")
        for imgs in [1, 3, 5, 8, 10]:
            r = rate_limit_critical_nodes(q, nats, per_ip, bg, imgs)
            print(f"    images/node={imgs:2d} -> avail={r['available']:3d} -> N_crit={r['n_crit']:3d} nodes (node #{r['first_failing_node']} hits 429)")

    kb = kubelet_backoff_schedule(500)
    print(f"  Kubelet Backoff (500 blocked pods): delays={kb['delays_s']} s, cumulative={kb['cumulative_s']} s")
    print(f"    first 30s burst = {kb['first_30s_reqs']} reqs | steady-state = {kb['steady_qps']:.2f} req/s ({kb['steady_rpm']:.0f} req/min)")

    print("\n" + "=" * 78)
    print("MODEL 4: Node Concurrency Amplification (500 Nodes)")
    print("=" * 78)
    for label, pi, cl in [
        ("Default Serial (serialize=true, dl=3)", 1, 3),
        ("Bounded Parallel (maxParallel=3, dl=3)", 3, 3),
        ("Unbounded Parallel (maxParallel=nil, 6 pods, dl=3)", 6, 3),
        ("containerd #6054 Bug (26 layers, serial)", 1, 26),
        ("containerd #6054 Bug + 3 parallel pods", 3, 26),
    ]:
        r = concurrency_stream_amplification(500, pi, cl)
        print(f"  {label:52s} | streams/node={r['streams_per_node']:2d} | fleet_streams={r['fleet_streams']:6,d} | meta_burst={r['metadata_burst']:5,d}")
