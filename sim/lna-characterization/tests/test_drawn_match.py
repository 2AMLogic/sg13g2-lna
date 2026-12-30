"""Generator and selection checks for the output-match study (drawn_match.py, issue #740)."""
import contextlib
import copy
import gzip
import importlib.util
import io
import json
import tempfile
import unittest
from argparse import Namespace
from pathlib import Path
from unittest.mock import patch

HERE = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location("drawn_match", HERE / "drawn_match.py")
M = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(M)
RID = "20261230-002720-a562c366"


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

class ArchivedCampaign(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.corners = self.root / "corners"
        self.corners.mkdir()
        self.records = self.root / "records"
        self.snapshots = HERE / "netlist-snapshots" / RID
        for path in (HERE / "corners" / RID).glob("*.report.json.gz"):
            (self.corners / path.name).symlink_to(path)

    def report(self, stem):
        return M.load_report(self.corners / f"{stem}.report.json.gz")

    def write_report(self, stem, report):
        path = self.corners / f"{stem}.report.json"
        path.write_text(json.dumps(report))
        return path

    def reduce(self):
        with contextlib.redirect_stdout(io.StringIO()):
            M.cmd_reduce(Namespace(corners_dir=self.corners, snapshots_dir=self.snapshots,
                                   records_dir=self.records, record_id=RID, runner_version="test"))

    def select(self):
        out = self.root / "final.json"
        with contextlib.redirect_stdout(io.StringIO()):
            M.cmd_select(Namespace(corners_dir=self.corners, snapshots_dir=self.snapshots, out=out))
        return json.loads(out.read_text())

    @staticmethod
    def abort(corner):
        # Retained numbers from an aborted analysis must never be used.
        corner["status"] = "error"
        corner["diagnostics"] = [{"code": "analysis_aborted"}, {"code": "nonconvergence"}]

    def test_replay_verifies_all_published_bytes_before_writing(self):
        self.reduce()
        for file in self.records.iterdir():
            self.assertEqual(file.read_bytes(), (HERE / "records" / file.name).read_bytes(), file.name)
        before = {p: p.stat().st_mtime_ns for p in self.records.iterdir()}
        self.reduce()
        self.assertEqual({p: p.stat().st_mtime_ns for p in self.records.iterdir()}, before)

        record = self.records / f"{RID}.md"
        record.write_text("different published record\n")
        unchanged = {p: (p.read_bytes(), p.stat().st_mtime_ns) for p in self.records.iterdir()}
        with self.assertRaisesRegex(ValueError, r"\.md differs from the replay; no files written"):
            self.reduce()
        self.assertEqual({p: (p.read_bytes(), p.stat().st_mtime_ns) for p in self.records.iterdir()}, unchanged)

    def test_bad_replay_measurements_block_collection_and_reduction(self):
        report = self.report("replay_op")
        report["corners"][0]["measurements"].clear()
        path = self.write_report("replay_op", report)
        self.assertFalse(M.complete("replay_op", path, self.snapshots))
        with self.assertRaisesRegex(ValueError, "replay_op: missing_measurement"):
            self.reduce()
        self.assertFalse(self.records.exists())

    def test_malformed_sweep_members_cannot_be_selected(self):
        report = self.report("sweep_damp")
        faults = {
            "failed_cell": lambda c: c.update(status="error"),
            "malformed_cell": lambda c: c.pop("status"),
            "unexpected_cell": lambda c: c["params"].update(p_cpo=99),
            "duplicate_measurement": lambda c: c["measurements"].append(c["measurements"][0]),
            "non_finite_value": lambda c: c["measurements"][0].update(value=float("nan")),
            "unexpected_measurement": lambda c: c["measurements"].append({"name": "ic1", "value": 0.001}),
        }
        for kind, fault in faults.items():
            with self.subTest(kind=kind):
                bad = copy.deepcopy(report)
                fault(bad["corners"][0])
                path = self.write_report("sweep_damp", bad)
                self.assertFalse(M.complete("sweep_damp", path, self.snapshots))
                with self.assertRaisesRegex(ValueError, f"sweep_damp: {kind}"):
                    self.select()
        report["corners"].append(report["corners"][0])
        path = self.write_report("sweep_damp", report)
        self.assertFalse(M.complete("sweep_damp", path, self.snapshots))
        with self.assertRaisesRegex(ValueError, "sweep_damp: duplicate_cell"):
            self.select()
        self.assertFalse((self.root / "final.json").exists())

    def test_solver_abort_disqualifies_the_winning_sweep_point(self):
        final = json.loads((self.snapshots / "final.json").read_text())
        network = final["network"]
        params = {M.param_name(a): M.axis_value(a, x) for a, x in network.items()}
        report = self.report("sweep_damp")
        corner = next(c for c in report["corners"] if c["params"] == params)
        self.abort(corner)
        path = self.write_report("sweep_damp", report)
        self.assertTrue(M.complete("sweep_damp", path, self.snapshots))
        self.assertNotEqual(self.select()["network"], network)
        with self.assertRaisesRegex(ValueError, "final.json differs from the selection"):
            self.reduce()

    def test_unsolved_s22_groups_keep_counts_and_render_empty_ranges(self):
        report = self.report("final_sp_band")
        for corner in report["corners"]:
            if corner["process"].endswith("_c-bcs"):
                self.abort(corner)
        self.write_report("final_sp_band", report)
        self.reduce()
        md = (self.records / f"{RID}.md").read_text()
        cap_bcs = next(line for line in md.splitlines() if line.startswith("| `cap_bcs`"))
        self.assertTrue(cap_bcs.endswith("| 0 / 0 / 81, - |"))
        self.assertIn("| S22 < -10 dB | 138 | 24 | 81 |", md)
        self.assertIn("| selected | - |", md)
        self.assertIn("81 / 0 / 0, -15.500616 dB at wcs/125C/1.62V R wcs / C typ", md)

        for corner in report["corners"]:
            self.abort(corner)
        self.write_report("final_sp_band", report)
        self.records = self.root / "all-aborted"
        self.reduce()
        md = (self.records / f"{RID}.md").read_text()
        self.assertIn("| S22 < -10 dB | 0 | 0 | 243 | - | - |", md)
        self.assertIn("Lowest measured gain [dB]: original 16.6912, selected -", md)
        self.assertIn("S22 was unsolved in every cell.", md)

    def test_recovery_promotes_a_complete_sweep_from_an_interrupted_set(self):
        stem = "sweep_retune"
        src = self.corners / "stage1" / f"{stem}.request" / "report.json"
        src.parent.mkdir(parents=True)
        compressed = self.corners / f"{stem}.report.json.gz"
        src.write_bytes(gzip.decompress(compressed.read_bytes()))
        compressed.unlink()
        output = io.StringIO()
        with contextlib.redirect_stdout(output), patch.object(M.D.subprocess, "run") as klt:
            M.cmd_recover(Namespace(stage=1, corners_dir=self.corners, snapshots_dir=self.snapshots))
        klt.assert_not_called()
        self.assertEqual(output.getvalue(), "")
        self.assertEqual((self.corners / f"{stem}.report.json").read_bytes(), src.read_bytes())

    def test_recovery_checks_a_recorded_job_then_attaches_when_done(self):
        stem = "sweep_retune"
        compressed = self.corners / f"{stem}.report.json.gz"
        report = self.report(stem)
        job = report["environment"]["remote"]["job_id"]
        compressed.unlink()
        envelope = {"requests": [{"request": f"{stem}.request.json", "job_id": job}]}
        (self.corners / "stage1-report.json.gz").write_bytes(gzip.compress(json.dumps(envelope).encode()))
        args = Namespace(stage=1, corners_dir=self.corners, snapshots_dir=self.snapshots)

        def fleet(state, argv, **kwargs):
            if "--job-status" in argv:
                return Namespace(stdout=json.dumps({"job_id": job, "state": state}))
            self.assertEqual(argv[argv.index("--attach") + 1], job)
            json.dump(report, kwargs["stdout"])
            return Namespace(returncode=0)

        with (patch.object(M.D.subprocess, "run", side_effect=lambda *a, **kw: fleet("running", *a, **kw)) as klt,
              self.assertRaisesRegex(SystemExit, "resume again after it finishes")):
            M.cmd_recover(args)
        klt.assert_called_once()
        canonical = self.corners / f"{stem}.report.json"
        self.assertFalse(canonical.exists())

        output = io.StringIO()
        with (patch.object(M.D.subprocess, "run", side_effect=lambda *a, **kw: fleet("done", *a, **kw)) as klt,
              contextlib.redirect_stdout(output)):
            M.cmd_recover(args)
        self.assertEqual(klt.call_count, 2)
        self.assertEqual(output.getvalue(), "")
        self.assertEqual(json.loads(canonical.read_text()), report)


if __name__ == "__main__":
    unittest.main()
