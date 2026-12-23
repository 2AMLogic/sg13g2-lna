"""Offline test of the control-tight mode of run_core_envelope_campaign.sh with a
stub `klt` (no fleet, no simulator). Each request receives its retained probe
report and exit status unless a test substitutes a bad response."""
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

import runner_mirror as rm

HERE = Path(__file__).resolve().parent
EXP = HERE.parent
SIM = EXP.parent


def committed(pattern):
    return sorted(EXP.glob(pattern))[0]


STUB = """#!/usr/bin/env bash
if [[ "$1" == "--version" ]]; then echo "klt 0.9.0"; exit 0; fi
[[ "$1" == sim ]] || exit 2
echo "$2" >> "${STUB_LOG}"
request="${2##*/}"
stem="${request%.request.json}"
cat "${STUB_REPORTS}/${stem}.report.json"
exit "$(cat "${STUB_REPORTS}/${stem}.rc")"
"""


class ProbeRunner(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        repo = EXP.parent.parent
        # A mirror of the repository: code is copied (so a module's own location
        # is the mirror), everything else is linked, and the output directories
        # of this directory are the mirror's own.
        for e in repo.iterdir():
            if e.name not in ("sim", ".git", ".loom"):
                (root / e.name).symlink_to(e)
        (root / "sim").mkdir()
        for e in SIM.iterdir():
            if e.name not in ("lna-core-envelope", "lna-characterization", "tools"):
                (root / "sim" / e.name).symlink_to(e)

        def mirror(src, dst, own=()):
            dst.mkdir()
            for e in src.iterdir():
                if e.name in own or e.name == "__pycache__":
                    continue
                if e.is_file() and e.suffix in (".py", ".sh"):
                    shutil.copy(e, dst / e.name)
                else:
                    (dst / e.name).symlink_to(e)

        mirror(SIM / "lna-characterization", root / "sim" / "lna-characterization")
        mirror(SIM / "tools", root / "sim" / "tools")
        dst = root / "sim" / "lna-core-envelope"
        mirror(EXP, dst, own=("corners", "netlist-snapshots", "records", "tests"))
        self.dst = dst
        # TMPDIR can be mounted noexec. Only the stub needs an executable
        # filesystem. Give the runner a private PATH with no other klt.
        exec_dir = tempfile.TemporaryDirectory(dir=HERE)
        self.addCleanup(exec_dir.cleanup)
        bindir = Path(exec_dir.name)
        for name in ("bash", "basename", "cat", "date", "dirname", "git", "grep", "head", "mkdir",
                     "mv", "python3", "rm"):
            (bindir / name).symlink_to(shutil.which(name))
        (bindir / "klt").write_text(STUB)
        (bindir / "klt").chmod(0o755)
        self.verdict = committed("corners/gate-20261207-065843-*/gate-verdict.json")
        self.reports = root / "stub-reports"
        self.reports.mkdir()
        fresh = rm.generator(dst).generate("stub-src", "control-tight", root / "fresh")
        for src in sorted(committed("corners/control-tight-*").glob("*.report.json")):
            shutil.copyfile(src, self.reports / src.name)
            deck = src.name.replace(".report.json", ".spice")
            rm.restamp(self.reports / src.name, EXP / "netlist-snapshots" / src.parent.name / deck, fresh / deck)
            rc = 0 if json.loads(src.read_text())["status"] == "pass" else 4
            (self.reports / src.name.replace(".report.json", ".rc")).write_text(str(rc))
        self.report = next(self.reports.glob("*klu_r1e-6__op.report.json"))  # first request submitted
        self.log = root / "stub.log"
        self.bindir = bindir

    def run_probe(self):
        env = dict(KLT_SIM_BACKEND="batch", CORE_ENV_GATE_VERDICT=str(self.verdict),
                   CORE_ENV_RECORD_ID="probe-test", PATH=str(self.bindir),
                   STUB_LOG=str(self.log), STUB_REPORTS=str(self.reports))
        subprocess.run([self.bindir / "klt", "--version"], env=env, check=True, capture_output=True)
        r = subprocess.run(["bash", str(self.dst / "run_core_envelope_campaign.sh"), "control-tight"],
                           env=env, capture_output=True, text=True, timeout=300)
        calls = self.log.read_text().splitlines() if self.log.exists() else []
        return r, calls, self.dst / "corners" / "probe-test"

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
        (self.bindir / "klt").chmod(0o644)
        with self.assertRaises(PermissionError):
            self.run_probe()
        self.assertFalse((self.dst / "corners").exists())

    def test_nonzero_exit_with_every_corner_passing_stops_the_run(self):
        doc = json.loads(self.report.read_text())
        for c in doc["corners"]:
            c.update(status="pass", diagnostics=[])
        self.report.write_text(json.dumps(doc))
        r, calls, _ = self.run_probe()
        self.assertEqual((r.returncode, len(calls)), (4, 1))


if __name__ == "__main__":
    unittest.main()
