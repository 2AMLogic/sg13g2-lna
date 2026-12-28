"""Nodeset retry of the unsolved drawn-passive cells (issue #733)."""
import importlib.util
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location("drawn_passives_nodeset", HERE / "drawn_passives_nodeset.py")
N = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(N)
D = N.D

BASELINE = HERE / "corners" / N.BASELINE_ID


def fake_hints():
    """A distinct value per (cell, node), so a wrong mapping cannot agree."""
    return {k: {n: i + j / 100 for j, n in enumerate(N.nodes())} for i, k in enumerate(D.GRADED)}


class Mapping(unittest.TestCase):
    def test_nodes_are_the_internal_dut_nodes(self):
        nodes = N.nodes()
        for name in ("outn", "casc", "b1", "vb2", "e1", "nc_a", "vbg", "gsvo", "bref"):
            self.assertIn(name, nodes)
        for port in ("vdd", "vss", "rfin", "rfout", "0"):
            self.assertNotIn(port, nodes)
        self.assertEqual(len(nodes), len(set(nodes)))

    def test_hint_request_measures_every_node_of_the_ideal_netlist(self):
        deck, req = N.hint_inputs()
        self.assertEqual(deck, D.V.netlist("matched", "op", ""))
        exprs = {m["name"]: m["expr"] for m in req["measurements"]}
        for node in N.nodes():
            self.assertEqual(exprs["nv_" + node], f"v(xa.{node})")

    def test_each_corner_gets_the_hint_of_its_own_hbt_mos_temperature_and_vdd(self):
        hints = fake_hints()
        cells = [(("wcs", "bcs"), N.cell_key("wcs", 27, 1.62)), (("typ", "wcs"), N.cell_key("typ", -40, 1.62)),
                 (("bcs", "typ"), N.cell_key("wcs", -40, 1.98))]
        for an, inst in (("op", "xa"), ("sp_band", "xa"), ("sp_stab", "xa"), ("noise", "xb")):
            got = N.expected_hints(N.retry_request(an, cells, hints))
            self.assertEqual(len(got), 3)
            for rc, k in cells:
                key = N.V.norm_key(D.proc_name(k[0], *rc), k[1], k[2])
                self.assertEqual(got[key], {f"{inst}.{n}": x for n, x in hints[k].items()})

    def test_instance_names_match_the_bench_decks(self):
        for an, inst in N.INSTANCE.items():
            deck = D.V.netlist("matched", an, "")
            lines = [l.split() for l in deck.splitlines() if l.lower().startswith(inst + " ")]
            self.assertEqual([l[-1] for l in lines], ["lna"], an)

    def test_excluded_corners_are_exactly_those_not_selected(self):
        cells = N.retry_cells(BASELINE)["noise"]
        req = N.retry_request("noise", cells, fake_hints())
        axes = req["corners"]
        product = len(axes["process"]) * len(axes["temperature_c"]) * len(axes["supply_v"]["vdd"])
        self.assertEqual(product - len(req["exclude"]), len(cells))
        self.assertEqual(len(req["options"]["nodeset"]), len(cells))


class Selection(unittest.TestCase):
    def test_retries_cover_the_75_missing_pairs_and_the_equivalence_cells(self):
        cells = N.retry_cells(BASELINE)
        self.assertEqual({an: len(v) for an, v in cells.items()},
                         {"op": 27, "sp_band": 27, "sp_stab": 27, "noise": 30})
        self.assertEqual(sum(map(len, cells.values())) - 4 * len(N.EQUIVALENCE), 75)

    def test_equivalence_cells_span_corners_and_combinations(self):
        self.assertEqual({rc for rc, _ in N.EQUIVALENCE}, set(D.COMBOS))
        for axis, values in enumerate((D.GRADED_LABELS, D.V.TEMPS, D.V.VDDS)):
            self.assertEqual({k[axis] for _, k in N.EQUIVALENCE}, set(values))


class Accounting(unittest.TestCase):
    def setUp(self):
        self.pairs = [((rc, k), an) for rc in D.COMBOS for k in D.GRADED for an in D.ANALYSES]
        self.gap, self.lost = self.pairs[0], self.pairs[1]

    def test_baseline_is_retained_retry_fills_and_failure_stays_unsolved(self):
        baseline = {p: {f"{p[1]}": 1.0} for p in self.pairs[2:]}
        retry = {self.gap: {"ic1": 2.0}, self.pairs[2]: {f"{self.pairs[2][1]}": 9.0}}
        cov = N.coverage(baseline, retry, {self.lost: ["analysis_aborted"]})
        self.assertEqual(len(cov), 243 * 4)
        self.assertEqual(cov[self.gap][0], "retry")
        self.assertEqual(cov[self.lost], ("unsolved", {}, ["analysis_aborted"]))
        self.assertEqual(cov[self.pairs[2]], ("baseline", baseline[self.pairs[2]], []))

    def test_an_unaccounted_pair_is_refused(self):
        with self.assertRaisesRegex(SystemExit, "1 .*not accounted for"):
            N.coverage({p: {} for p in self.pairs[1:]}, {}, {})

    def test_limit_counts_sum_to_243_and_keep_partial_cells(self):
        cells = {(rc, k): {} for rc in D.COMBOS for k in D.GRADED}
        first, second = list(cells)[:2]
        cells[first] = {"ic1": 4e-3}
        cells[second] = {"ic1": 5e-3}
        counts = {col: (p, m, u) for col, _, p, m, u in N.limit_counts(cells)}
        self.assertEqual(counts["ic1"], (1, 1, 241))
        self.assertTrue(all(sum(v) == 243 for v in counts.values()))

    def test_comparison_tolerance(self):
        rows = {r[0]: r[4] for r in N.compare({"a": 1.0, "b": 1.0, "c": 1.0},
                                              {"a": 1.0 + 1e-8, "b": 1.0 + 1e-4})}
        self.assertEqual(rows, {"a": True, "b": False, "c": False})


class Polish(unittest.TestCase):
    def test_tight_deck_adds_only_the_tolerance_line(self):
        deck = D.V.netlist("matched", "op", "")
        deck = deck if N.OPTIONS_LINE in deck else "x\n" + N.OPTIONS_LINE + "y\n"
        tight = N.tight_deck(deck)
        self.assertEqual(tight.replace(f".options reltol={N.POLISH_RELTOL}\n", ""), deck)
        self.assertNotEqual(tight, deck)


if __name__ == "__main__":
    unittest.main()
