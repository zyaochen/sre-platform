#!/usr/bin/env python3
"""Reproducible arithmetic models for PLT-09: Multi-Cluster Fleet Architecture.

All models use Python standard library only. Parameters marked 'illustrative'
are engineering baselines anchored to official Kubernetes, etcd, and AWS VPC/EKS
documented thresholds (verified December 2026).

Models:
  1. cidr_node_ceiling(): VPC /16 Pod CIDR vs per-node mask size (/24../27)
     and AWS VPC subnet (/20) + Prefix Delegation (/28) exhaustion arithmetic.
  2. control_plane_fanout_and_etcd(): Legacy Endpoints O(N^2) vs EndpointSlice
     O(N) WATCH bandwidth, plus etcd 2 GiB / 8 GiB quota saturation estimate.
  3. cell_sizing_and_redundancy(): Minimum cluster/cell count from max blast
     radius (<=10%) and max scheduling watermark (80%), plus N+1 failover headroom.
  4. fleet_cost_resilience_tradeoff(): 1x2,000 vs 4x500 vs 10x200 vs 40x50
     cost-resilience U-curve (both Managed EKS Standard/Extended and Self-Hosted).
"""

import math


def cidr_node_ceiling():
    """Calculate max nodes and IP utilization under a /16 Pod CIDR and AWS /20 subnets.

    Sources:
      - Kubernetes kube-controller-manager: --node-cidr-mask-size default 24 (IPv4)
      - Kubernetes large cluster criteria: <= 110 pods per node
      - AWS VPC Subnet Sizing: 5 reserved IPs per subnet (first 4 + last 1)
      - AWS EKS Prefix Mode: /28 prefix = 16 contiguous IPv4 addresses
    """
    vpc_ips = 2 ** (32 - 16)  # 65,536 IPs in a /16 CIDR
    actual_pods_per_node = 30  # illustrative steady-state pod density

    # (mask, k8s_safe_max_pods_per_node)
    # Note: K8s reserves ~2x IPs per node for rolling updates / IP reuse cooldown
    masks = [
        (24, 110),
        (25, 64),
        (26, 32),
        (27, 16),
    ]
    cidr_rows = []
    for mask, max_pods in masks:
        ips_per_node = 2 ** (32 - mask)
        usable_ips = ips_per_node - 2
        max_nodes = vpc_ips // ips_per_node
        max_cluster_pods = max_nodes * max_pods
        eff_pods = min(actual_pods_per_node, max_pods)
        used_ips_at_density = max_nodes * eff_pods
        util_pct = (used_ips_at_density / vpc_ips) * 100.0
        cidr_rows.append(
            {
                "mask": f"/{mask}",
                "ips_per_node": ips_per_node,
                "usable_ips": usable_ips,
                "max_nodes": max_nodes,
                "max_pods_per_node": max_pods,
                "max_cluster_pods": max_cluster_pods,
                "util_at_30_pods_pct": round(util_pct, 2),
            }
        )

    # AWS VPC 3 AZ x /20 subnet vs Secondary CIDR Custom Networking (3 AZ x /18 from 100.64.0.0/16)
    aws_reserved_per_subnet = 5
    az_count = 3
    subnet_20_total = 2 ** (32 - 20)  # 4,096
    subnet_20_usable = subnet_20_total - aws_reserved_per_subnet  # 4,091
    three_az_20_usable = az_count * subnet_20_usable  # 12,273

    # Secondary IP mode (m6i.2xlarge: ENILimit=4, IPv4Limit=15 -> 1 primary + 14 secondary Pod IPs/ENI)
    # WARM_ENI_TARGET=1 keeps a full ENI (14 secondary IPs) warm:
    # 30 pods -> ceil(30/14)=3 ENIs (42 sec IPs, 12 unused < 14) -> attaches 4th ENI -> 4*15 = 60 VPC IPs/node
    sec_ips_per_eni = 15 - 1  # 14 assignable Pod IPs per ENI
    active_enis = math.ceil(30 / sec_ips_per_eni)  # 3 ENIs
    unused_sec_ips = active_enis * sec_ips_per_eni - 30  # 12 < 14
    total_enis = min(4, active_enis + (1 if unused_sec_ips < sec_ips_per_eni else 0))  # 4 ENIs
    sec_ip_per_node = total_enis * 15  # 60 VPC IPs/node
    max_nodes_sec_ip = three_az_20_usable // sec_ip_per_node

    # Prefix Delegation mode (/28 = 16 IPs/prefix, WARM_PREFIX_TARGET=1)
    # 30 pods -> ceil(30/16) = 2 active prefixes + 1 warm prefix = 3 prefixes = 48 IPs + 1 node primary = 49 IPs
    active_prefixes = math.ceil(30 / 16)  # 2
    prefix_ips_per_node = (active_prefixes + 1) * 16 + 1  # 49 IPs
    max_nodes_prefix_20 = three_az_20_usable // prefix_ips_per_node

    # Custom Networking with secondary RFC 6598 CIDR 100.64.0.0/16 -> 3 AZ x /18 subnets
    subnet_18_total = 2 ** (32 - 18)  # 16,384
    subnet_18_usable = subnet_18_total - aws_reserved_per_subnet  # 16,379
    three_az_18_usable = az_count * subnet_18_usable  # 49,137
    # Pods only on secondary CIDR (3 prefixes x 16 = 48 IPs/node)
    max_nodes_custom_18 = three_az_18_usable // 48

    return {
        "vpc_16_ips": vpc_ips,
        "cidr_rows": cidr_rows,
        "aws_3az_20_usable": three_az_20_usable,
        "max_nodes_sec_ip_20": max_nodes_sec_ip,
        "max_nodes_prefix_20": max_nodes_prefix_20,
        "aws_3az_18_usable": three_az_18_usable,
        "max_nodes_custom_18": max_nodes_custom_18,
    }


def control_plane_fanout_and_etcd():
    """Calculate Endpoints vs EndpointSlice WATCH fan-out and etcd DB size scaling.

    Sources:
      - Kubernetes EndpointSlices: default 100 endpoints per slice (--max-endpoints-per-slice)
      - etcd v3.5 System limits: default 2 GiB, suggested max 8 GiB (--quota-backend-bytes)
      - OpenAI 7,500-node post: O(N^2) Endpoints WATCH reaching >=1 GB/s before EndpointSlices
    """
    bytes_per_endpoint = 150  # illustrative serialized JSON/protobuf size per endpoint entry
    slice_cap = 100  # Kubernetes default maxEndpointsPerSlice
    churn_events_per_sec = 0.5  # illustrative node/pod churn rate on a cluster-wide service

    fanout_rows = []
    for n in [200, 500, 1000, 2000, 5000]:
        # Legacy Endpoints: 1 object of size (n * bytes_per_endpoint) pushed to all n kube-proxy watchers
        legacy_event_mib = (n * n * bytes_per_endpoint) / (1024 * 1024)
        legacy_bw_mibs = legacy_event_mib * churn_events_per_sec

        # EndpointSlice: 1 slice of min(n, 100) endpoints pushed to all n kube-proxy watchers
        slice_eps = min(n, slice_cap)
        slice_event_mib = (n * slice_eps * bytes_per_endpoint) / (1024 * 1024)
        slice_bw_mibs = slice_event_mib * churn_events_per_sec

        reduction = legacy_event_mib / slice_event_mib
        fanout_rows.append(
            {
                "nodes": n,
                "legacy_event_mib": round(legacy_event_mib, 2),
                "legacy_bw_mibs": round(legacy_bw_mibs, 2),
                "slice_event_mib": round(slice_event_mib, 2),
                "slice_bw_mibs": round(slice_bw_mibs, 2),
                "reduction_x": round(reduction, 1),
            }
        )

    # etcd DB size model (illustrative engineering baseline):
    # Per Pod live metadata (Pod + ReplicaSet/EndpointSlice/Lease share): 12 KiB
    # Per Node metadata (Node + CSINode + Lease + DaemonSet pods): 80 KiB
    # Uncompacted MVCC revisions over 5-min auto-compaction window:
    #   churn_rate = 0.08 writes/s per node (pods + leases + events), avg write 10 KiB
    #   plus Events in same etcd (if not split): 0.20 writes/s per node, avg 4 KiB
    # BoltDB B-tree + freelist amplification factor: 2.2x
    pods_per_node = 30
    compaction_window_s = 300
    bolt_amp = 2.2
    etcd_rows = []
    for n in [200, 500, 1000, 2000, 5000]:
        pods = n * pods_per_node
        live_kib = n * 80 + pods * 12
        mvcc_core_kib = (n * 0.08 * compaction_window_s) * 10
        mvcc_events_kib = (n * 0.20 * compaction_window_s) * 4
        # Without Event split & with CRD/ConfigMap baseline (256 MiB fixed + 2.2x amp)
        total_shared_gib = ((live_kib + mvcc_core_kib + mvcc_events_kib) * bolt_amp) / (
            1024 * 1024
        ) + 0.25
        # With dedicated Events etcd (Kubernetes large cluster recommendation)
        total_split_gib = ((live_kib + mvcc_core_kib) * bolt_amp) / (1024 * 1024) + 0.25
        # Heavy CRD / PolicyReport bloat (e.g., +3x live keys)
        total_bloated_gib = total_shared_gib * 2.4
        etcd_rows.append(
            {
                "nodes": n,
                "pods": pods,
                "shared_gib": round(total_shared_gib, 2),
                "split_events_gib": round(total_split_gib, 2),
                "crd_bloated_gib": round(total_bloated_gib, 2),
            }
        )

    return {"fanout_rows": fanout_rows, "etcd_rows": etcd_rows}


def cell_sizing_and_redundancy():
    """Derive minimum cluster count K and N+1 failover headroom under 80% max watermark.

    Given:
      - Total peak demand D = 1,600 effective worker-node equivalents (illustrative)
      - Max safe scheduling watermark u_max = 0.80 (80%)
      - Max tolerable single-cluster blast radius b_max (e.g., 10% -> K >= 10)
    Formula:
      - Single-cluster blast radius = 1 / K
      - Strict static cell (no cross-cell spillover):
          total provisioned = D / u_max = 1.25 * D (2,000 nodes)
      - N+1 stateless failover fleet (surviving K-1 clusters stay <= u_max = 0.80):
          normal watermark u_normal = u_max * (K - 1) / K
          total provisioned = D / u_normal = (D / u_max) * K / (K - 1)
    """
    demand_d = 1600  # effective peak worker-node equivalents
    u_max = 0.80
    base_provisioned = demand_d / u_max  # 2,000 nodes at 80% watermark

    rows = []
    for k in [1, 2, 3, 4, 6, 8, 10, 16, 20, 40]:
        blast_pct = (1.0 / k) * 100.0
        static_per_cell = base_provisioned / k
        if k == 1:
            u_normal_pct = 80.0
            n_plus_1_total = None
            n_plus_1_per_cluster = None
            redundancy_mult = None
            extra_vs_base_pct = None
        else:
            u_normal = u_max * (k - 1) / k
            u_normal_pct = u_normal * 100.0
            n_plus_1_total = math.ceil(demand_d / u_normal)
            n_plus_1_per_cluster = math.ceil(n_plus_1_total / k)
            n_plus_1_total = n_plus_1_per_cluster * k
            redundancy_mult = n_plus_1_total / demand_d
            extra_vs_base_pct = ((n_plus_1_total - base_provisioned) / base_provisioned) * 100.0
        rows.append(
            {
                "k": k,
                "blast_pct": round(blast_pct, 2),
                "static_nodes_per_cell": round(static_per_cell, 1),
                "n1_normal_util_pct": round(u_normal_pct, 2),
                "n1_total_nodes": n_plus_1_total,
                "n1_nodes_per_cluster": n_plus_1_per_cluster,
                "n1_mult_of_demand": round(redundancy_mult, 3) if redundancy_mult else None,
                "n1_extra_over_base_pct": round(extra_vs_base_pct, 2) if extra_vs_base_pct is not None else None,
            }
        )

    # Specifically evaluate target blast radius thresholds
    targets = []
    for b_max in [0.25, 0.20, 0.10, 0.05]:
        k_min = math.ceil(1.0 / b_max)
        u_norm = u_max * (k_min - 1) / k_min
        tot = math.ceil((demand_d / u_norm) / k_min) * k_min
        targets.append(
            {
                "b_max_pct": round(b_max * 100, 1),
                "k_min": k_min,
                "u_normal_pct": round(u_norm * 100, 2),
                "n1_total_nodes": tot,
                "per_cluster_nodes": tot // k_min,
            }
        )

    return {
        "demand_d": demand_d,
        "u_max": u_max,
        "base_provisioned": int(base_provisioned),
        "rows": rows,
        "targets": targets,
    }


def fleet_cost_resilience_tradeoff():
    """Compare 1x2,000 vs 4x500 vs 10x200 vs 20x100 vs 40x50 clusters on cost & blast radius.

    Sources & illustrative baselines (verified December 2026):
      - AWS EKS pricing: $0.10/hr ($73.00/mo @ 730 h) Standard support;
        $0.60/hr ($438.00/mo @ 730 h) Extended support.
      - Worker node baseline: m6i.2xlarge (8 vCPU / 32 GiB), illustrative blended
        rate $220/month (2,000 base worker nodes = $440,000/month).
      - DaemonSet overhead per worker node: 0.6 vCPU / 2.4 GiB = 7.5% of node.
      - Fixed cluster platform add-ons (CoreDNS HA, Ingress/Gateway, cert-manager,
        GitOps agent, Prometheus+Thanos sidecar, autoscaler):
          4 node-equivalents ($880/mo) for clusters <=500 nodes;
          12 node-equivalents ($2,640/mo) for 2,000-node mega-cluster (vertical/HA scaling).
      - Self-hosted control plane (if not managed):
          10 dedicated CP nodes (5 API/Master + 5 etcd) for 2,000-node cluster;
          6 dedicated CP nodes (3 Master + 3 etcd) per cluster for <=500-node clusters.
      - Bin-packing fragmentation penalty (extra worker nodes required due to smaller
        scheduling pools): 2.0% (2,000), 3.5% (500), 5.5% (200), 8.0% (100), 11.0% (50).
      - Fleet SRE operational overhead (upgrade waves, cert/policy drift, cross-cluster
        routing & observability maintenance): illustrative $120/hr blended SRE cost,
        24 h/mo base + 3.5 h/cluster/mo.
    """
    base_workers = 2000
    node_cost = 220.0  # USD/month illustrative blended rate
    eks_std_mo = 0.10 * 730  # $73.00/month
    eks_ext_mo = 0.60 * 730  # $438.00/month
    sre_hourly = 120.0  # USD/hr illustrative
    daemonset_pct = 7.5  # 0.6 / 8 vCPU

    # (k_clusters, nodes_per_cluster, addon_nodes_per_cluster, self_cp_nodes_per_cluster, frag_pct)
    topologies = [
        (1, 2000, 12, 10, 2.0),
        (4, 500, 4, 6, 3.5),
        (10, 200, 4, 6, 5.5),
        (20, 100, 3, 6, 8.0),
        (40, 50, 3, 6, 11.0),
    ]

    rows = []
    base_compute_usd = base_workers * node_cost  # $440,000
    daemonset_usd = base_compute_usd * (daemonset_pct / 100.0)  # $33,000 (included inside worker footprint)

    for k, n_per, addon_nodes, cp_nodes, frag_pct in topologies:
        eks_std_usd = k * eks_std_mo
        eks_ext_usd = k * eks_ext_mo
        addon_usd = k * addon_nodes * node_cost
        self_cp_usd = k * cp_nodes * node_cost
        frag_nodes = math.ceil(base_workers * (frag_pct / 100.0))
        frag_usd = frag_nodes * node_cost
        sre_hours = 24.0 + k * 3.5
        sre_usd = sre_hours * sre_hourly

        # Total platform tax (excluding baseline 2,000 worker nodes = $440,000)
        tax_eks_std = eks_std_usd + addon_usd + frag_usd + sre_usd
        tax_eks_ext = eks_ext_usd + addon_usd + frag_usd + sre_usd
        tax_self = self_cp_usd + addon_usd + frag_usd + sre_usd

        total_eks_std = base_compute_usd + tax_eks_std
        tax_pct_of_base = (tax_eks_std / base_compute_usd) * 100.0
        blast_pct = 100.0 / k

        rows.append(
            {
                "label": f"{k}x{n_per}",
                "k": k,
                "nodes_per_cluster": n_per,
                "blast_pct": round(blast_pct, 2),
                "eks_std_usd": round(eks_std_usd, 2),
                "eks_ext_usd": round(eks_ext_usd, 2),
                "self_cp_nodes": k * cp_nodes,
                "self_cp_usd": round(self_cp_usd, 2),
                "addon_nodes_total": k * addon_nodes,
                "addon_usd": round(addon_usd, 2),
                "frag_nodes": frag_nodes,
                "frag_usd": round(frag_usd, 2),
                "sre_hours": round(sre_hours, 1),
                "sre_usd": round(sre_usd, 2),
                "tax_eks_std_usd": round(tax_eks_std, 2),
                "tax_eks_ext_usd": round(tax_eks_ext, 2),
                "tax_self_usd": round(tax_self, 2),
                "total_eks_std_usd": round(total_eks_std, 2),
                "tax_pct_of_base": round(tax_pct_of_base, 2),
            }
        )

    return {
        "base_workers": base_workers,
        "node_cost_usd": node_cost,
        "base_compute_usd": base_compute_usd,
        "daemonset_pct": daemonset_pct,
        "daemonset_equiv_usd": daemonset_usd,
        "eks_std_mo": eks_std_mo,
        "eks_ext_mo": eks_ext_mo,
        "rows": rows,
    }


def main():
    print("=== 1. VPC /16 CIDR & AWS SUBNET PREFIX ARITHMETIC ===")
    m1 = cidr_node_ceiling()
    for r in m1["cidr_rows"]:
        print(
            f"  mask={r['mask']} ips/node={r['ips_per_node']:3d} usable={r['usable_ips']:3d} "
            f"max_nodes={r['max_nodes']:4d} max_pods/node={r['max_pods_per_node']:3d} "
            f"max_pods={r['max_cluster_pods']:6d} util@30pods={r['util_at_30_pods_pct']:5.2f}%"
        )
    print(
        f"  AWS 3x/20 usable={m1['aws_3az_20_usable']} | SecondaryIP max_nodes={m1['max_nodes_sec_ip_20']} "
        f"| Prefix(/28) max_nodes={m1['max_nodes_prefix_20']}"
    )
    print(
        f"  AWS CustomNet 3x/18 (100.64.0.0/16) usable={m1['aws_3az_18_usable']} "
        f"| Prefix(/28) max_nodes={m1['max_nodes_custom_18']}"
    )

    print("\n=== 2. WATCH FAN-OUT & ETCD QUOTA SCALING ===")
    m2 = control_plane_fanout_and_etcd()
    for r in m2["fanout_rows"]:
        print(
            f"  N={r['nodes']:4d} | Legacy={r['legacy_event_mib']:7.2f} MiB/ev ({r['legacy_bw_mibs']:7.2f} MiB/s) "
            f"| Slice={r['slice_event_mib']:6.2f} MiB/ev ({r['slice_bw_mibs']:6.2f} MiB/s) "
            f"| Reduction={r['reduction_x']:5.1f}x"
        )
    print("  -- etcd DB Size (GiB) --")
    for r in m2["etcd_rows"]:
        print(
            f"  N={r['nodes']:4d} pods={r['pods']:6d} | shared_events={r['shared_gib']:5.2f} GiB "
            f"| split_events={r['split_events_gib']:5.2f} GiB | crd_bloated={r['crd_bloated_gib']:5.2f} GiB"
        )

    print("\n=== 3. CELL SIZING & N+1 REDUNDANCY (D=1600, u_max=80%) ===")
    m3 = cell_sizing_and_redundancy()
    for r in m3["rows"]:
        print(
            f"  K={r['k']:2d} | blast={r['blast_pct']:6.2f}% | static/cell={r['static_nodes_per_cell']:6.1f} "
            f"| N+1 u_norm={r['n1_normal_util_pct']:5.2f}% total={str(r['n1_total_nodes']):>5s} "
            f"per_cl={str(r['n1_nodes_per_cluster']):>5s} mult={str(r['n1_mult_of_demand']):>6s} "
            f"extra_vs_base={str(r['n1_extra_over_base_pct']):>6s}%"
        )
    print("  -- Target Blast Radius Thresholds --")
    for t in m3["targets"]:
        print(
            f"  b_max<={t['b_max_pct']:4.1f}% -> K_min={t['k_min']:2d}, u_norm={t['u_normal_pct']:5.2f}%, "
            f"N+1_total={t['n1_total_nodes']} ({t['per_cluster_nodes']}/cluster)"
        )

    print("\n=== 4. FLEET COST-RESILIENCE TRADEOFF (2,000 BASE WORKERS = $440,000/mo) ===")
    m4 = fleet_cost_resilience_tradeoff()
    for r in m4["rows"]:
        print(
            f"  {r['label']:6s} | blast={r['blast_pct']:6.2f}% | EKS_std=${r['eks_std_usd']:7.2f} "
            f"EKS_ext=${r['eks_ext_usd']:8.2f} SelfCP=${r['self_cp_usd']:8.2f} ({r['self_cp_nodes']}n) "
            f"| Addon=${r['addon_usd']:8.2f} ({r['addon_nodes_total']}n) Frag=${r['frag_usd']:8.2f} ({r['frag_nodes']}n) "
            f"SRE=${r['sre_usd']:8.2f} ({r['sre_hours']}h) | Tax_EKS_std=${r['tax_eks_std_usd']:9.2f} ({r['tax_pct_of_base']:5.2f}%) "
            f"| Tax_EKS_ext=${r['tax_eks_ext_usd']:9.2f} | Tax_Self=${r['tax_self_usd']:9.2f}"
        )


if __name__ == "__main__":
    main()
