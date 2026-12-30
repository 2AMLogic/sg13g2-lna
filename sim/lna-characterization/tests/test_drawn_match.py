"""Generator and selection checks for the output-match study (drawn_match.py, issue #740)."""
import importlib.util
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location("drawn_match", HERE / "drawn_match.py")
M = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(M)


def diff(a, b):
    a, b = a.splitlines(), b.splitlines()
    return [x for x in b if x not in a]


class DrawnMatch(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.inputs = {stem: (deck, req) for stem, deck, req in M.stage1_inputs()}

    def test_stage1_members(self):
        self.assertEqual(sorted(self.inputs), sorted(M.STAGE1))

    def test_replay_is_the_drawn_deck_unseeded(self):
        real = M.json.loads(M.D.PRE739_REALIZATION.read_text())
        self.assertEqual(real["in_scope"]["Rbleed"]["pcell"], "rppd")
        for an in M.ANALYSES:
            deck, req = self.inputs[f"replay_{an}"]
            self.assertEqual(deck, M.D.drawn_netlist(an, real, M.D.PRE739_REALIZATION))
            self.assertNotIn("nodeset", req["options"])

    def test_common_cells_at_every_capacitor_corner(self):
        for stem in ("replay_op", "base_sp_band", "sweep_damp"):
            req = self.inputs[stem][1]
            ax = req["corners"]
            n = len(ax["process"]) * len(ax["temperature_c"]) * len(ax["supply_v"]["vdd"])
            self.assertEqual(n - len(req.get("exclude", [])), 9, stem)
            self.assertEqual({p["name"].split("_c-")[1] for p in ax["process"]}, set(M.RC))

    def test_sweep_params_are_the_zipped_product(self):
        for option, axes in M.SWEEPS.items():
            params = self.inputs[f"sweep_{option}"][1]["corners"]["params"]
            want = 1
            for v in axes.values():
                want *= len(v)
            self.assertEqual({len(v) for v in params.values()}, {want})
            self.assertEqual(len(set(zip(*params.values()))), want)

    def test_network_edit_touches_only_the_output_cards(self):
        base = self.inputs["base_sp_band"][0]
        damped = M.modify(base, {"cpo": 15.5, "cso": 19, "rdq": 900})
        self.assertEqual(diff(base, damped), [
            "XCpout_0 xout vss cap_cmim w=15.5u l=15.5u",
            "XCsout_0 xout rfout cap_cmim w=19u l=19u",
            "XRdq xout vss vss rppd w=2u l=6.675u"])
        series = M.modify(base, {"cpo": M.CPO0, "cso": M.CSO0, "rser": 20})
        self.assertEqual(diff(base, series), [
            "XRser xout xrs vss rsil w=4u l=11.43u",
            "XCsout_0 xrs rfout cap_cmim w=15.145u l=15.145u"])

    def test_selection_respects_the_gain_guard(self):
        rows = [{"unsolved": 0, "gain_min": 14.0, "s22_worst": -20.0},
                {"unsolved": 1, "gain_min": 17.0, "s22_worst": -18.0},
                {"unsolved": 0, "gain_min": 15.6, "s22_worst": -10.0},
                {"unsolved": 0, "gain_min": 17.0, "s22_worst": -8.0}]
        self.assertIs(M.pick(rows), rows[2])
        with self.assertRaises(SystemExit):
            M.pick(rows[:2])


class ExpectedCorners(unittest.TestCase):
    def test_exclude_and_zipped_params(self):
        request = {"corners": {"process": [{"name": "a"}, {"name": "b"}], "temperature_c": [27],
                               "supply_v": {"vdd": [1.8]}, "params": {"p_x": [1, 2], "p_y": [3, 4]}},
                   "exclude": [{"process": "b", "temperature_c": 27, "supply_v": {"vdd": 1.8}}]}
        self.assertEqual(M.expected_corners(request),
                         {("a", 27, 1.8, (("p_x", 1), ("p_y", 3))), ("a", 27, 1.8, (("p_x", 2), ("p_y", 4)))})

if __name__ == "__main__":
    unittest.main()
