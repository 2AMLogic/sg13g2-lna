"""Generator checks for the Rbleed drawing comparison (drawn_bleed.py, issue #732)."""
import importlib.util
import json
import shlex
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location("drawn_bleed", HERE / "drawn_bleed.py")
B = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(B)


def rbleed_lines(deck):
    return [x for x in deck.splitlines() if x.startswith("XRbleed ")]


class DrawnBleed(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.inputs = {stem: (deck, req) for stem, deck, req in B.campaign_inputs()}

    def test_one_request_per_drawing_and_analysis(self):
        self.assertEqual(sorted(self.inputs), sorted(B.STEMS))

    def test_only_rbleed_differs_from_the_control(self):
        real = json.loads(B.D.PRE739_REALIZATION.read_text())
        for drawing, (pcell, w, l, _, _) in B.DRAWINGS.items():
            for an in B.ANALYSES:
                deck = self.inputs[f"drawn_{drawing}-{an}"][0].splitlines()
                base = B.D.drawn_netlist(an, real, B.D.PRE739_REALIZATION).splitlines()
                del deck[1]  # the drawing's own header line
                diff = [(a, b) for a, b in zip(base, deck) if a != b]
                self.assertEqual(len(base), len(deck))
                self.assertEqual(rbleed_lines("\n".join(deck)), [f"XRbleed xout vss vss {pcell} w={w} l={l}"])
                self.assertEqual(len(diff), 0 if drawing == B.CONTROL else 1)

    def test_typical_passives_over_the_graded_grid(self):
        _, req = self.inputs["drawn_rhigh-w0p5-sp_band"]
        axes = req["corners"]
        cells = len(axes["process"]) * len(axes["temperature_c"]) * len(axes["supply_v"]["vdd"])
        self.assertEqual(cells - len(req.get("exclude", [])), 27)
        self.assertTrue(all(p["name"].endswith("_r-typ_c-typ") for p in axes["process"]))

    def test_delta_trace_dropped_extrema_kept(self):
        names = [m["name"] for m in B.measurements("sp_stab")]
        self.assertIn("delta_mag_max", names)
        self.assertFalse([n for n in names if n.startswith("delta_mag_f")])

    def test_control_must_match_realization(self):
        real = json.loads(B.D.PRE739_REALIZATION.read_text())
        real["in_scope"]["Rbleed"]["params"]["l"] = "1u"
        with self.assertRaises(SystemExit):
            B.variant(real, B.CONTROL)

    def test_control_reference_has_the_solved_typ_cells(self):
        ref = {k: v for k, v in B.reference_typ(HERE / "records").items() if v}
        self.assertEqual(len(ref), 26)

    def test_indexed_replay_command_reproduces_the_record(self):
        root, rid = HERE.parent.parent, "20261228-201432-48dd4a83"
        index = json.loads((root / "signoff" / "testbench-coverage.json").read_text())
        claim, = [c for c in index["claims"] if c.get("record_ids") == [rid]]
        cmd, = [s["command"] for s in claim["cold_start"]
                if s["kind"] == "replay" and " reduce " in s["command"]]
        with tempfile.TemporaryDirectory() as tmp:
            argv = shlex.split(cmd.replace("<record-id>", rid).replace("/tmp/drawn-replay", tmp))
            argv[0] = sys.executable
            run = subprocess.run(argv, cwd=root, capture_output=True, text=True)
            self.assertEqual(run.returncode, 0, run.stderr)
            for suffix in (".md", "-summary.csv", "-probe.csv"):
                self.assertEqual((Path(tmp) / f"{rid}{suffix}").read_text(),
                                 (HERE / "records" / f"{rid}{suffix}").read_text(), suffix)


if __name__ == "__main__":
    unittest.main()
