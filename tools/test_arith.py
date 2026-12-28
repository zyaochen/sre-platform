"""Unit tests for tools/arith.py: python3 -m unittest discover -s tools"""

import io
import math
import unittest
from contextlib import redirect_stdout

import arith


class ArithTest(unittest.TestCase):
    def test_stage1_declarative_foundations(self):
        calls, sec, mins = arith.state_plan(3000, 4, 100, 20, 0.40, 10, 0.12)
        self.assertEqual(calls, 12000.0)
        self.assertAlmostEqual(mins, 14.453333, places=4)
        self.assertAlmostEqual(sec, mins * 60.0, places=4)

        rho, wq, tot = arith.lock_queue(18.07, 2.4, 0.5)
        self.assertAlmostEqual(rho, 0.7228, places=4)
        self.assertAlmostEqual(wq, 29.45, places=1)
        self.assertAlmostEqual(tot, wq + 18.07, places=4)
        self.assertTrue(math.isinf(arith.lock_queue(60.0, 1.0)[1]))

        lr, lg, py, mtbf = arith.blast_ccf(500, 0.002, 0.20, 0.85, 0.85, 0.90)
        self.assertAlmostEqual(lr, 1.0)
        self.assertAlmostEqual(lg, 0.00045)
        self.assertAlmostEqual(py, 1.0 - math.exp(-0.00045), places=9)
        self.assertAlmostEqual(mtbf, 2222.2222, places=3)

        pd, md = arith.drift_risk(0.1, 168)
        self.assertAlmostEqual(pd, 1.0 - math.exp(-16.8), places=9)
        self.assertAlmostEqual(md, 84.0)

        qps, util = arith.crd_poll(2000, 60, 12)
        self.assertAlmostEqual(qps, 2000.0 / 60.0)
        self.assertAlmostEqual(util, 2000.0 / 720.0)

        waves, tmin, th = arith.image_wave(1000, 50, 15)
        self.assertEqual(waves, 20)
        self.assertAlmostEqual(tmin, 400.0)
        self.assertAlmostEqual(th, 400.0 / 60.0)

    def test_stage2_delivery_and_self_dependency(self):
        a, dm = arith.pipeline_avail(6, 0.999)
        self.assertAlmostEqual(a, 0.999**6, places=9)
        self.assertAlmostEqual(dm, (1.0 - a) * 525600.0, places=4)

        b, br, bi = arith.rollback_budget(25, 2, 99.95)
        self.assertAlmostEqual(b, 262.8, places=4)
        self.assertAlmostEqual(br, 25.0 / 262.8 * 100.0, places=4)
        self.assertAlmostEqual(bi, 2.0 / 262.8 * 100.0, places=4)

        tot_gib, tc, hops, tp = arith.pull_storm(500, 2.0, 10, 0.85)
        self.assertAlmostEqual(tot_gib, 1000.0)
        self.assertEqual(hops, 9)
        self.assertGreater(tc, 1000.0)
        self.assertLess(tp, 20.0)

        qps, cph = arith.gitops_poll(2000, 180)
        self.assertAlmostEqual(qps, 2000.0 / 180.0)
        self.assertAlmostEqual(cph, 40000.0)

        eg, ep, red = arith.wave_blast(200, 1, 20, 0.01, 0.80)
        self.assertAlmostEqual(eg, 2.0)
        self.assertAlmostEqual(ep, 0.1216, places=4)
        self.assertAlmostEqual(red, 93.92, places=2)

        b2, bg, bk = arith.breakglass_slo(8, 66, 99.99)
        self.assertAlmostEqual(b2, 52.56, places=4)
        self.assertGreater(bk, 100.0)
        self.assertLess(bg, 20.0)

    def test_stage3_multi_cluster_platforms(self):
        self.assertEqual(arith.cell_count(0.80, 0.10), (10, 6, 10))
        self.assertEqual(arith.cidr_nodes(16, 24), (256, 254))
        with self.assertRaises(ValueError):
            arith.cidr_nodes(24, 16)

        self.assertEqual(arith.upgrade_drain(500, 10, 8), (50, 400.0, 400.0 / 60.0))
        self.assertEqual(arith.apf_seats(600, 100, 0.20), (100, 120, 480))

        kc, pr = arith.mem_overcommit(1.5, 0.95, 16)
        self.assertEqual(kc, 11)
        self.assertLess(pr, 1e-6)

        ef, ep, red = arith.template_blast(200, 0.02, 0.85)
        self.assertAlmostEqual(ef, 4.0)
        self.assertAlmostEqual(ep, 0.617, places=4)
        self.assertAlmostEqual(red, 84.575, places=3)

        # PLT-24 Model 1: pv_rebuild_quorum
        tr, pc, fe, pf = arith.pv_rebuild_quorum(8.0, 200, 3, 0.05, 100, 12)
        self.assertAlmostEqual(tr, 11.1111, places=3)
        self.assertAlmostEqual(pc * 1e6, 126.831, places=2)
        self.assertAlmostEqual(fe, 1215.0, places=3)
        self.assertAlmostEqual(pf * 100.0, 14.2822, places=3)
        _, _, _, pf5 = arith.pv_rebuild_quorum(8.0, 200, 5, 0.05, 100, 12)
        self.assertLess(pf5 * 100.0, 0.005)
        with self.assertRaises(ValueError):
            arith.pv_rebuild_quorum(8.0, 200, 4, 0.05)
        with self.assertRaises(ValueError):
            arith.pv_rebuild_quorum(0.0, 200, 3, 0.05)

        # PLT-24 Model 5: snapshot_rto
        th, wg, tw, tot = arith.snapshot_rto(2.0, 250, 6.0, 15.0, 80.0)
        self.assertAlmostEqual(th, 133.3333, places=3)
        self.assertAlmostEqual(wg, 324.0, places=3)
        self.assertAlmostEqual(tw, 67.5, places=3)
        self.assertAlmostEqual(tot, 204.3333, places=3)
        th_fsr, wg_1h, tw_1h, tot_fsr = arith.snapshot_rto(2.0, 0, 1.0, 15.0, 80.0)
        self.assertEqual(th_fsr, 0.0)
        self.assertAlmostEqual(wg_1h, 54.0, places=3)
        self.assertAlmostEqual(tw_1h, 11.25, places=3)
        self.assertAlmostEqual(tot_fsr, 14.75, places=4)
        with self.assertRaises(ValueError):
            arith.snapshot_rto(2.0, -1, 6.0, 15.0, 80.0)

    def test_stage4_capacity_and_economics(self):
        oh, nc = arith.az_redundancy(3)
        self.assertAlmostEqual(oh, 0.5)
        self.assertAlmostEqual(nc, 2.0 / 3.0)
        with self.assertRaises(ValueError):
            arith.az_redundancy(1)

        proj, safety, tot = arith.cap_stock(1000, 0.05, 3, 120, 1.96)
        self.assertAlmostEqual(proj, 1157.625, places=3)
        self.assertAlmostEqual(tot, proj + safety, places=6)

        mult, share = arith.drain_stress(3, 0.50)
        self.assertAlmostEqual(mult, 1.25)
        self.assertAlmostEqual(share, 1.25 / 3.0)

        self.assertEqual(arith.subnet_pods(22, 30), (1019, 32))

        ps, pf = arith.fallback_avail(0.80, 4, 0.10)
        self.assertAlmostEqual(ps + pf, 1.0)
        self.assertAlmostEqual(ps, 0.97856, places=5)

        tb, cost = arith.cross_az_cost(100, 0.6667, 0.02)
        self.assertAlmostEqual(tb, 21601.08, places=2)
        self.assertAlmostEqual(cost, 432021.6, places=1)

        self.assertEqual(arith.newsvendor_ri(0.40), (0.40, 0.60))
        with self.assertRaises(ValueError):
            arith.newsvendor_ri(1.0)

    def test_stage5_chaos_cold_start_and_migration(self):
        bm, bs, pct = arith.chaos_budget(0.05, 60, 99.95)
        self.assertAlmostEqual(bm, 21.6)
        self.assertAlmostEqual(bs, 3.0)
        self.assertAlmostEqual(pct, 3.0 / 1296.0 * 100.0, places=4)

        ac, ax, dm = arith.static_stab(0.995, 5)
        self.assertAlmostEqual(ac, 0.9999**5, places=9)
        self.assertAlmostEqual(ax, ac * 0.995, places=9)
        self.assertGreater(dm, 2600.0)

        self.assertAlmostEqual(arith.cold_cache(0.95), 20.0)
        with self.assertRaises(ValueError):
            arith.cold_cache(1.0)

        # PLT-23 Model 1: mig_catchup
        bw, rho, tb, dd, tc, tt = arith.mig_catchup(500, 40, 0.80, 2.0, 3.0, 0.40)
        self.assertAlmostEqual(bw, 2.0)
        self.assertAlmostEqual(rho, 0.20)
        self.assertAlmostEqual(tb, 69.4444, places=3)
        self.assertAlmostEqual(dd, 100.0, places=4)
        self.assertAlmostEqual(tc, 17.3611, places=3)
        self.assertAlmostEqual(tt, 86.8056, places=3)

        # rho = 0.90 -> 10x blowup
        _, rho90, _, _, tc90, tt90 = arith.mig_catchup(500, 40, 0.80, 2.0, 3.0, 1.80)
        self.assertAlmostEqual(rho90, 0.90)
        self.assertAlmostEqual(tc90, 625.0, places=2)
        self.assertAlmostEqual(tt90, 694.4444, places=3)

        # rho >= 1.0 -> diverges
        _, rho_div, _, _, tc_div, tt_div = arith.mig_catchup(
            500, 40, 0.80, 2.0, 3.0, 2.00
        )
        self.assertAlmostEqual(rho_div, 1.0)
        self.assertTrue(math.isinf(tc_div))
        self.assertTrue(math.isinf(tt_div))

        with self.assertRaises(ValueError):
            arith.mig_catchup(500, 40, 0.80, 0.0, 3.0, 0.40)
        with self.assertRaises(ValueError):
            arith.mig_catchup(500, 40, 0.80, 2.0, 3.0, -0.1)

        # PLT-23 Model 2: overlap_payback
        iov0, tp0, tbe0 = arith.overlap_payback(400000, 300000, 4, 0.75, 150000, 0)
        self.assertAlmostEqual(iov0, 1_050_000.0)
        self.assertAlmostEqual(tp0, 10.5)
        self.assertAlmostEqual(tbe0, 14.5)

        iov2, tp2, tbe2 = arith.overlap_payback(400000, 300000, 4, 0.75, 150000, 2)
        self.assertAlmostEqual(iov2, 1_650_000.0)
        self.assertAlmostEqual(tp2, 16.5)
        self.assertAlmostEqual(tbe2, 22.5)

        iov6, tp6, tbe6 = arith.overlap_payback(400000, 300000, 4, 0.75, 150000, 6)
        self.assertAlmostEqual(iov6, 2_850_000.0)
        self.assertAlmostEqual(tp6, 28.5)
        self.assertAlmostEqual(tbe6, 38.5)

        iov12, tp12, tbe12 = arith.overlap_payback(400000, 300000, 4, 0.75, 150000, 12)
        self.assertAlmostEqual(iov12, 4_650_000.0)
        self.assertAlmostEqual(tp12, 46.5)
        self.assertAlmostEqual(tbe12, 62.5)

        with self.assertRaises(ValueError):
            arith.overlap_payback(300000, 300000, 4, 0.75, 150000, 0)

    def test_all_thirty_two_cli_subcommands_and_selftest(self):
        valid_calls = [
            ["state_plan", "3000", "4", "100", "20", "0.40", "10", "0.12"],
            ["lock_queue", "18.07", "2.4", "0.5"],
            ["blast_ccf", "500", "0.002", "0.20", "0.85", "0.85", "0.90"],
            ["drift_risk", "0.1", "168"],
            ["crd_poll", "2000", "60", "12"],
            ["image_wave", "1000", "50", "15"],
            ["pipeline_avail", "6", "0.999"],
            ["rollback_budget", "25", "2", "99.95"],
            ["pull_storm", "500", "2.0", "10", "0.85"],
            ["gitops_poll", "2000", "180"],
            ["wave_blast", "200", "1", "20", "0.01", "0.80"],
            ["breakglass_slo", "8", "66", "99.99"],
            ["cell_count", "0.80", "0.10"],
            ["cidr_nodes", "16", "24"],
            ["upgrade_drain", "500", "10", "8"],
            ["apf_seats", "600", "100", "0.20"],
            ["mem_overcommit", "1.5", "0.95", "16"],
            ["template_blast", "200", "0.02", "0.85"],
            ["pv_rebuild_quorum", "8.0", "200", "3", "0.05", "100", "12"],
            ["snapshot_rto", "2.0", "250", "6.0", "15.0", "80.0"],
            ["snapshot_rto", "2.0", "0", "1.0", "15.0", "80.0"],
            ["az_redundancy", "3"],
            ["cap_stock", "1000", "0.05", "3", "120", "1.96"],
            ["drain_stress", "3", "0.50"],
            ["subnet_pods", "22", "30"],
            ["fallback_avail", "0.80", "4", "0.10"],
            ["cross_az_cost", "100", "0.6667", "0.02"],
            ["newsvendor_ri", "0.40"],
            ["chaos_budget", "0.05", "60", "99.95"],
            ["static_stab", "0.995", "5"],
            ["cold_cache", "0.95"],
            ["mig_catchup", "500", "40", "0.80", "2.0", "3.0", "0.40"],
            ["mig_catchup", "500", "40", "0.80", "2.0", "3.0", "2.00"],
            ["overlap_payback", "400000", "300000", "4", "0.75", "150000", "6"],
        ]
        buf = io.StringIO()
        with redirect_stdout(buf):
            for argv in valid_calls:
                self.assertEqual(arith.main(argv), 0, msg=f"failed for {argv}")
            self.assertEqual(arith.main(["--selftest"]), 0)
            self.assertEqual(arith.main(["--help"]), 0)
        with self.assertRaises(SystemExit):
            arith.main(["nonexistent"])


if __name__ == "__main__":
    unittest.main()
