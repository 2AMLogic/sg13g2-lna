"""Offline test of the control-tight mode of run_core_envelope_campaign.sh with a
stub `klt` (no fleet, no simulator). The stub's reports are the committed probe
report of a corner that did not converge, or nothing: invented plumbing only."""
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
EXP = HERE.parent
SIM = EXP.parent
ERR = "klt-test-stub"


def committed(pattern):
    return sorted(EXP.glob(pattern))[0]


STUB = """#!/usr/bin/env bash
if [[ "$1" == "--version" ]]; then echo "klt 0.9.0"; exit 0; fi
echo "$2" >> "${STUB_LOG}"
case "${STUB_MODE}" in
  converge) cat "${STUB_REPORT}"; exit 4;;
  infra)    exit 4;;
  mismatch) python3 -I -c "
import json,sys
d=json.load(open(sys.argv[1])); d['environment']['remote']['runner_compatibility']='mismatch'
print(json.dumps(d))" "${STUB_REPORT}"; exit 4;;
  allpass)  python3 -I -c "
import json,sys
d=json.load(open(sys.argv[1]))
for c in d['corners']: c['status']='pass'; c['diagnostics']=[]
print(json.dumps(d))" "${STUB_REPORT}"; exit 4;;
esac
"""


class ProbeRunner(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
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
        bindir = root / "bin"
        bindir.mkdir()
        (bindir / "klt").write_text(STUB)
        (bindir / "klt").chmod(0o755)
        self.verdict = committed("corners/gate-20261207-065843-*/gate-verdict.json")
        self.report = [p for p in committed("corners/control-tight-*/NONZERO-EXIT").parent.glob("*klu_r1e-6__op.report.json")][0]
        self.log = root / "stub.log"
        self.bindir = bindir

    def tearDown(self):
        self.tmp.cleanup()

    def run_probe(self, mode):
        env = dict(os.environ, KLT_SIM_BACKEND="batch", CORE_ENV_GATE_VERDICT=str(self.verdict),
                   CORE_ENV_RECORD_ID="probe-test", PATH=f"{self.bindir}:{os.environ['PATH']}",
                   STUB_MODE=mode, STUB_LOG=str(self.log), STUB_REPORT=str(self.report))
        r = subprocess.run(["bash", str(self.dst / "run_core_envelope_campaign.sh"), "control-tight"],
                           env=env, capture_output=True, text=True, timeout=300)
        calls = self.log.read_text().splitlines() if self.log.exists() else []
        return r, calls, self.dst / "corners" / "probe-test"

    def test_a_solver_convergence_failure_is_the_probe_finding(self):
        r, calls, corners = self.run_probe("converge")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(len(calls), 4)
        self.assertEqual(len((corners / "NONZERO-EXIT").read_text().splitlines()), 4)
        self.assertFalse((corners / "STOPPED").exists())

    def test_missing_report_stops_the_run(self):
        r, calls, corners = self.run_probe("infra")
        self.assertEqual(r.returncode, 4)
        self.assertEqual(len(calls), 1)   # no further submission
        self.assertIn("not a convergence failure", (corners / "STOPPED").read_text())
        self.assertFalse((corners / "NONZERO-EXIT").exists())

    def test_runner_mismatch_stops_the_run(self):
        r, calls, corners = self.run_probe("mismatch")
        self.assertEqual((r.returncode, len(calls)), (4, 1))
        self.assertIn("runner_compatibility", (corners / "probe__s_ctrl_a8__ideal__sparse_r1e-8__op.stderr.log").read_text()
                      if (corners / "probe__s_ctrl_a8__ideal__sparse_r1e-8__op.stderr.log").exists()
                      else "".join(p.read_text() for p in corners.glob("*.stderr.log")))

    def test_nonzero_exit_with_every_corner_passing_stops_the_run(self):
        r, calls, _ = self.run_probe("allpass")
        self.assertEqual((r.returncode, len(calls)), (4, 1))


if __name__ == "__main__":
    unittest.main()
