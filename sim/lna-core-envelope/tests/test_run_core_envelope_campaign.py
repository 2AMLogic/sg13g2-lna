"""Offline test of the control-tight mode of run_core_envelope_campaign.sh on the
runner_mirror harness: a stub `klt` (no fleet, no simulator). Each request
receives its retained probe report and exit status unless a test substitutes a
bad response."""
import json
import shutil
import subprocess
import unittest

import runner_mirror as rm

RECORD_ID = "probe-test"


class ProbeRunner(unittest.TestCase):
    def setUp(self):
        self.m = rm.Mirror()
        self.addCleanup(self.m.close)
        self.reports = self.m.reports
        fresh = rm.generator(self.m.exp).generate("stub-src", "control-tight", self.m.root / "fresh")
        retained = rm.committed("corners/control-tight-*")[0]
        for src in sorted(retained.glob("*.report.json")):
            shutil.copyfile(src, self.reports / src.name)
            deck = src.name.replace(".report.json", ".spice")
            rm.restamp(self.reports / src.name, rm.EXP / "netlist-snapshots" / retained.name / deck, fresh / deck)
            rc = 0 if json.loads(src.read_text())["status"] == "pass" else 4
            (self.reports / src.name.replace(".report.json", ".rc")).write_text(str(rc))
        # The stub exits 0 for a request with no .rc file, so every request of
        # the set must have its retained exit status written above.
        requests = {p.name.replace(".request.json", "") for p in fresh.glob("*.request.json")}
        self.assertEqual({p.stem for p in self.reports.glob("*.rc")}, requests)
        self.report = next(self.reports.glob("*klu_r1e-6__op.report.json"))  # first request submitted

    def run_probe(self):
        # Execute the stub directly first: one that cannot run must fail here,
        # before the runner creates corners/.
        subprocess.run([self.m.bindir / "klt", "--version"], env=self.m.env(), check=True, capture_output=True)
        r, calls = self.m.run("control-tight", record_id=RECORD_ID)
        return r, calls, self.m.corners(RECORD_ID)

    def test_a_solver_convergence_failure_is_the_probe_finding(self):
        r, calls, corners = self.run_probe()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(len(calls), 4)
        self.assertEqual(len((corners / "NONZERO-EXIT").read_text().splitlines()), 3)
        self.assertFalse((corners / "STOPPED").exists())

    def test_missing_report_stops_the_run(self):
        self.report.write_text("")
        r, calls, corners = self.run_probe()
        self.assertEqual(r.returncode, 4)
        self.assertEqual(len(calls), 1)   # no further submission
        self.assertIn("invalid probe report", (corners / "STOPPED").read_text())
        self.assertFalse((corners / "NONZERO-EXIT").exists())

    def test_runner_mismatch_stops_the_run(self):
        doc = json.loads(self.report.read_text())
        doc["environment"]["remote"]["runner_compatibility"] = "mismatch"
        self.report.write_text(json.dumps(doc))
        r, calls, corners = self.run_probe()
        self.assertEqual((r.returncode, len(calls)), (4, 1))
        self.assertIn("runner_compatibility", next(corners.glob("*.stderr.log")).read_text())

    def test_report_from_another_netlist_stops_the_run(self):
        shutil.copyfile(next(self.reports.glob("*klu_r1e-8__op.report.json")), self.report)
        r, calls, corners = self.run_probe()
        self.assertEqual((r.returncode, len(calls)), (4, 1))
        self.assertTrue((corners / "STOPPED").is_file())
        self.assertIn("netlist_sha256", next(corners.glob("*.stderr.log")).read_text())

    def check_pdk_mismatch(self, first_rc):
        doc = json.loads(self.report.read_text())
        doc["environment"]["remote"]["worker_environment"]["pdk_stamp_comparison"]["status"] = "mismatch"
        self.report.write_text(json.dumps(doc))
        self.report.with_suffix("").with_suffix(".rc").write_text(str(first_rc))
        r, calls, corners = self.run_probe()
        self.assertEqual((r.returncode, len(calls)), (4, 1))
        self.assertTrue((corners / "STOPPED").is_file())
        self.assertFalse((corners / "NONZERO-EXIT").exists())
        self.assertIn("pdk_stamp_comparison", next(corners.glob("*.stderr.log")).read_text())

    def test_pdk_mismatch_stops_after_failed_submission(self):
        self.check_pdk_mismatch(4)

    def test_pdk_mismatch_stops_after_zero_exit(self):
        self.check_pdk_mismatch(0)

    def test_older_runner_without_compatibility_flag_stops_the_run(self):
        doc = json.loads(self.report.read_text())
        remote = doc["environment"]["remote"]
        del remote["runner_compatibility"]
        remote["runner_klt_version"] = "0.7.0"
        self.report.write_text(json.dumps(doc))
        r, calls, corners = self.run_probe()
        self.assertEqual((r.returncode, len(calls)), (4, 1))
        self.assertTrue((corners / "STOPPED").is_file())

    def test_short_report_with_accurate_count_stops_the_run(self):
        doc = json.loads(self.report.read_text())
        doc["corners"] = [next(c for c in doc["corners"] if c["status"] == "error")]
        doc["corner_count"] = 1
        self.report.write_text(json.dumps(doc))
        r, calls, corners = self.run_probe()
        self.assertEqual((r.returncode, len(calls)), (4, 1))
        self.assertTrue((corners / "STOPPED").is_file())

    def test_duplicate_replacing_one_requested_cell_stops_the_run(self):
        doc = json.loads(self.report.read_text())
        doc["corners"][0] = doc["corners"][1]
        self.report.write_text(json.dumps(doc))
        r, calls, corners = self.run_probe()
        self.assertEqual((r.returncode, len(calls)), (4, 1))
        self.assertTrue((corners / "STOPPED").is_file())

    def test_unexecutable_stub_fails_before_starting_the_runner(self):
        (self.m.bindir / "klt").chmod(0o644)
        with self.assertRaises(PermissionError):
            self.run_probe()
        self.assertFalse((self.m.exp / "corners").exists())

    def test_nonzero_exit_with_every_corner_passing_stops_the_run(self):
        doc = json.loads(self.report.read_text())
        for c in doc["corners"]:
            c.update(status="pass", diagnostics=[])
        self.report.write_text(json.dumps(doc))
        r, calls, _ = self.run_probe()
        self.assertEqual((r.returncode, len(calls)), (4, 1))


if __name__ == "__main__":
    unittest.main()
