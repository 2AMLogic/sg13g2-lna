"""Unit tests for layout/inductance_report.py (issue #347). Stdlib only."""

from __future__ import annotations

import importlib.util
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import inductance_report as ir  # noqa: E402


class TestLowFreq(unittest.TestCase):
    def test_extracted_p13_point(self):
        # 5 turns, w=6.1, s=3.29, d=110.11 (EM point p13): ~5.05 nH
        self.assertAlmostEqual(ir.l_lowfreq(5, 6.1, 3.29, 110.11) * 1e9, 5.0474, places=3)

    def test_drawn_geometries_hit_netlist_values(self):
        # The committed geometries (realization.json, issue #703): Le and Lc
        # within the curated 1 % of the netlist (Lc sits at the PyCell's
        # minimum diameter, the EM point p13), Lb to 0.1 %.
        for n, w, s, d, target, tol in [
            (2, 8.22, 3.74, 123.12, 1.0, 0.01),
            (5, 6.1, 3.29, 110.11, 5.0, 0.01),
            (4, 8.22, 3.74, 151.95, 4.56374, 0.001),
        ]:
            self.assertAlmostEqual(ir.l_lowfreq(n, w, s, d) * 1e9, target, delta=tol * target)

    def test_the_pre_703_le_geometry_is_undrawable_at_its_asked_diameter(self):
        # 4 turns of 8.22/3.74 cannot be drawn below 141.975 um, where the
        # model gives 4.23 nH, not the 1 nH the old d=30.13 claimed (#703).
        self.assertAlmostEqual(ir.l_lowfreq(4, 8.22, 3.74, 141.975) * 1e9, 4.2309, places=3)

    def test_monotonic_in_d_and_turns(self):
        self.assertLess(ir.l_lowfreq(4, 8.22, 3.74, 30), ir.l_lowfreq(4, 8.22, 3.74, 60))
        self.assertLess(ir.l_lowfreq(1, 8.22, 3.29, 47.65), ir.l_lowfreq(4, 8.22, 3.29, 47.65))

    def test_em_point_flag(self):
        self.assertTrue(ir._nearest_em_point(4, 8.22, 3.74, 141.975)["within_0p5um_of_extracted_d"])
        self.assertFalse(ir._nearest_em_point(4, 8.22, 3.74, 151.95)["within_0p5um_of_extracted_d"])
        # the committed Lc is the extracted point p13 itself; Le's 2-turn
        # spiral has no extracted point at its turn count
        self.assertEqual(ir._nearest_em_point(5, 6.1, 3.29, 110.11)["within_0p5um_of_extracted_d"], ["p13"])
        self.assertEqual(ir._nearest_em_point(2, 8.22, 3.74, 123.12),
                         {"same_turns_w_s_point": [], "within_0p5um_of_extracted_d": []})

    def test_non_micron_length_rejected(self):
        with self.assertRaises(SystemExit):
            ir._um("1m")


class TestGateCopy(unittest.TestCase):
    """The gate must not import layout/ (issue #359), and its module keeps a
    separate ``netlist_values`` that diverges from ``_netlist_values`` on
    purpose: pin the parity and the divergence. ``l_lowfreq`` is no longer a
    copy — layout/inductance_report.py loads the gate-side module by path
    (issue #647)."""

    def _gate(self):
        root = Path(__file__).resolve().parent.parent.parent
        spec = importlib.util.spec_from_file_location(
            "inductance_lowfreq", root / ".github" / "scripts" / "inductance_lowfreq.py")
        gate = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(gate)
        return gate

    def test_netlist_values_parity(self):
        """Gate netlist_values == ir._netlist_values on good input.

        Value grammar both share today: bare float (incl. exponent form such as
        1e-9) and a trailing n/N (nanohenries). p/u suffixes are NOT handled by
        either copy (float("5p") raises).
        """
        gate = self._gate()
        text = "\n".join([
            "* comment",
            "L1 a b 1.5",
            "L2 a b 2.2n",
            "L3 a b 3.3N",
            "L4 a b 1e-9",
            "R1 a b 5n",
            "L9 a b 7n",
        ])
        names = {"L1", "L2", "L3", "L4", "R1_not_inductor"}  # L9 absent from scope
        got = ir._netlist_values(text, names)
        self.assertEqual(got, gate.netlist_values(text, names))
        self.assertEqual(set(got), {"L1", "L2", "L3", "L4"})
        self.assertAlmostEqual(got["L3"], 3.3e-9)
        # Non-inductor2 card excluded by scope selection (R1 not in names).
        self.assertNotIn("R1", got)

    def test_netlist_values_bad_value_divergence(self):
        """Documented divergence: build() raises where the gate copy skips."""
        gate = self._gate()
        text = "L1 a b 5p\nL2 a b 2n"
        with self.assertRaises(ValueError):
            ir._netlist_values(text, {"L1", "L2"})
        self.assertEqual(gate.netlist_values(text, {"L1", "L2"}), {"L2": 2e-9})


#: What _drawn_inductors measures, as (outer span, turns, w) per cell:
#: from the committed GDS (issue #703's geometries) and from the pre-#703
#: GDS, whose Le the PyCell clamped to its minimum while its label still
#: read diameter=30.13.
DRAWN_703 = [
    {"cell": "inductor2", "turns": 2, "w": 8.22, "dout": 163.5},
    {"cell": "inductor2$1", "turns": 5, "w": 6.1, "dout": 197.51},
    {"cell": "inductor2$2", "turns": 4, "w": 8.22, "dout": 240.21},
]
DRAWN_PRE_703 = [
    {"cell": "inductor2", "turns": 4, "w": 8.22, "dout": 230.234},
    {"cell": "inductor2$1", "turns": 5, "w": 6.1, "dout": 197.51},
    {"cell": "inductor2$2", "turns": 4, "w": 8.22, "dout": 240.21},
]


class TestSpiralDiameter(unittest.TestCase):
    """Issue #703: the diameter comes from the metal's outer span, so a
    spiral the PyCell clamped cannot pass for the diameter that was asked."""

    def test_committed_spans_recover_the_committed_diameters(self):
        for x, (n, w, s, d) in zip(DRAWN_703, [(2, 8.22, 3.74, 123.12), (5, 6.1, 3.29, 110.11), (4, 8.22, 3.74, 151.95)]):
            self.assertAlmostEqual(ir.spiral_diameter(x["dout"], n, w, s), d, places=9)

    def test_the_span_is_the_model_s_own_dout(self):
        # l_lowfreq stacks the turns at pitch s + w + GRID around d; the
        # inversion uses the same pitch, so round-tripping is exact.
        for n, w, s, d in [(1, 8.22, 3.29, 47.65), (2, 8.22, 3.74, 123.12), (3, 5.0, 2.1, 90.0),
                           (4, 8.22, 3.74, 141.975), (5, 6.1, 3.29, 110.11), (6, 3.3, 2.1, 62.525)]:
            pitch = s + w + ir.inductance_lowfreq.GRID * 1e6
            self.assertAlmostEqual(ir.spiral_diameter(d + 2 * (n - 1) * pitch + 2 * w, n, w, s), d, places=9)

    def test_clamped_le_does_not_match_its_asked_diameter(self):
        # pre-#703 GDS, pre-#703 realization: Le asked for 30.13 um and was
        # drawn at 141.975 um (141.974 through the 1 nm database unit).
        self.assertEqual(ir._match_spiral(DRAWN_PRE_703, 8.22, 3.74, 30.13, 4), [])
        # Lb, above the minimum, matched then as it does now
        self.assertEqual([m["d"] for m in ir._match_spiral(DRAWN_PRE_703, 8.22, 3.74, 151.95, 4)], [151.95])

    def test_every_committed_inductor_matches_and_nothing_else_does(self):
        for n, w, s, d in [(2, 8.22, 3.74, 123.12), (5, 6.1, 3.29, 110.11), (4, 8.22, 3.74, 151.95)]:
            self.assertEqual(len(ir._match_spiral(DRAWN_703, w, s, d, n)), 1)
        # another turn count, width or space is another spiral: the span
        # through the wrong space does not recover the diameter
        for n, w, s, d in [(4, 8.22, 3.74, 123.12), (2, 8.22, 3.74, 124.0), (2, 8.22, 3.29, 123.12),
                           (2, 6.1, 3.74, 123.12)]:
            with self.subTest(n=n, w=w, s=s, d=d):
                self.assertEqual(ir._match_spiral(DRAWN_703, w, s, d, n), [])

    def test_the_py_cell_s_grid_is_the_match_tolerance(self):
        # w and d are floored to 0.01 um by the PyCell: a request there is
        # the same spiral; one step further is not.
        self.assertEqual(ir.PCELL_GRID_UM, 0.01)
        self.assertEqual(len(ir._match_spiral(DRAWN_703, 8.22, 3.74, 123.13, 2)), 1)
        self.assertEqual(len(ir._match_spiral(DRAWN_703, 8.225, 3.74, 123.1, 2)), 1)  # span at that w
        self.assertEqual(ir._match_spiral(DRAWN_703, 8.22, 3.74, 123.14, 2), [])
        self.assertEqual(ir._match_spiral(DRAWN_703, 8.24, 3.74, 123.12, 2), [])

    def test_failure_message_names_the_clamped_spiral(self):
        msg = ir._describe(DRAWN_PRE_703, 4, 8.22, 3.74)
        self.assertIn("inductor2 (turns=4 w=8.22 d=141.974)", msg)
        self.assertIn("inductor2$1 (turns=5 w=6.1 outer_span=197.51)", msg)
        self.assertEqual(ir._describe([], 4, 8.22, 3.74), "no inductor2 cell")


class TestCommittedReport(unittest.TestCase):
    """The committed report, read from the repo: the curated criteria of
    issue #703 on the evidence itself."""

    def _report(self):
        return json.loads((Path(__file__).resolve().parent.parent / "lna_core" / "inductance_report.json").read_text())

    def test_le_and_lc_are_within_one_percent_of_the_netlist(self):
        rows = self._report()["inductors"]
        for inst in ("Le", "Lc", "Lb"):
            self.assertAlmostEqual(rows[inst]["drawn_over_netlist"], 1.0, delta=0.01, msg=inst)

    def test_every_spiral_is_measured_at_its_realization_diameter(self):
        rows = self._report()["inductors"]
        self.assertEqual(set(rows), {"Le", "Lc", "Lb"})
        for inst, row in rows.items():
            self.assertEqual(row["drawn_cells_matching"], 1, inst)
            self.assertEqual(row["measured_um"]["d"], row["geometry_um"]["d"], inst)
            self.assertEqual(row["measured_um"]["turns"], row["geometry_um"]["turns"], inst)
            self.assertEqual(row["measured_um"]["w"], row["geometry_um"]["w"], inst)

    def test_em_verified_is_true_only_at_an_extracted_geometry(self):
        rows = self._report()["inductors"]
        self.assertTrue(rows["Lc"]["em_verified"])  # the extracted point p13
        self.assertFalse(rows["Le"]["em_verified"])  # 2 turns: no extracted point
        self.assertFalse(rows["Lb"]["em_verified"])  # 10 um beyond p11

    def test_method_does_not_rest_on_the_py_cell_label(self):
        # the pre-#703 wording: "geometry read back from the GDS PyCell label"
        rep = self._report()
        self.assertNotIn("read back from the GDS PyCell label", rep["method"])
        self.assertIn("measured from the GDS metal", rep["method"])
        self.assertNotIn("drawn_cells_matching_label", json.dumps(rep))


if __name__ == "__main__":
    unittest.main()
