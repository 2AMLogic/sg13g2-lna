"""Entry-point tests for layout/tools/report_publisher.sh (issue #719).

The curated and PDK-runset runners use their real request generators and
identity recorder on a copy of the committed evidence. klt is stubbed to
capture the invocation and control its report and exit status. Exits 0
and 3 publish the request and report that the sidecar binds. On any other
exit the previous evidence must still pass layout freshness, with the
tool's stdout available in the report's .tmp file.

Run from the repo root:
    python3 -I -m unittest discover -s layout/tests -v
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SOURCE = Path(__file__).resolve().parent.parent
OLD_REPORT = b'{"lvs_status": "previous"}\n'
NEW_REPORT = b'{"lvs_status": "fresh"}\n'
RECORDED = (0, 3)
REFUSED = (1, 7)
# run_flow.sh regenerates the ERC evidence after its compares; that is
# test_erc_control's business, so the step between ends the flow here.
AFTER_LVS = 86
RUNSET_FILE = b"# IHP LVS runset stand-in\n"
STUB_KLT = """#!/usr/bin/env bash
printf '%s\\t%s\\n' "${PWD}" "$*" >> "${KLT_CALLS}"
if [ "$1" = lvs ]; then
  cp -- "$2" "${KLT_CALLS}.$2" || exit 1
  cat "${KLT_LVS_STDOUT}"
  exit "${KLT_LVS_EXIT}"
fi
"""
# entry point -> diagnostic prefix, (request, report) compares in order, exit
# status once every compare was recorded, and whether a failure names the
# unpublished output by its full path (the curated flow always has) or by its
# bare name (the runset flow always has).
RUNNERS = {
    "run_flow.sh": {
        "prefix": "run_flow",
        "compares": (("lvs_request.json", "lvs_report.json"),
                     ("lvs_full_request.json", "lvs_full_report.json")),
        "done": AFTER_LVS,
        "full_tmp_path": True,
    },
    "run_lvs_runset.sh": {
        "prefix": "run_lvs_runset",
        "compares": (("lvs_runset_request.json", "lvs_runset_report.json"),),
        "done": 0,
        "full_tmp_path": False,
    },
    "run_lvs_committed.sh": {
        "prefix": "run_lvs_committed",
        "compares": (("lvs_committed_request.json", "lvs_committed_report.json"),),
        "done": 0,
        "full_tmp_path": False,
    },
}
RUNSET_REQUESTS = {"lvs_runset_request.json", "lvs_committed_request.json"}


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def lvs_calls(cell: Path, compares) -> list:
    inputs = [f"{request}.tmp" if request in RUNSET_REQUESTS else request for request, _ in compares]
    return [(str(cell), f"lvs {name} --format json") for name in inputs]


class ReportPublisherTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        layout = self.root / "layout"
        self.cell = layout / "lna_core"
        shutil.copytree(SOURCE / "lna_core", self.cell, ignore=shutil.ignore_patterns("*.tmp", "__pycache__"))
        (layout / "tools").mkdir()
        for rel in (*RUNNERS, "lvs_identity.py", "lvs_reference.py", "lvs_runset_reference.py",
                    "lvs_committed_request.py", "tools/report_publisher.sh"):
            shutil.copyfile(SOURCE / rel, layout / rel)
        (layout / "tools/fetch-pcell-deps.sh").symlink_to(shutil.which("true"))
        (self.cell / "generate.py").write_text("")
        (layout / "inductance_report.py").touch()
        (layout / "item2_envelope.py").write_text(f"raise SystemExit({AFTER_LVS})\n")

        netlist = Path("design/netlist/lna.spice")
        (self.root / netlist.parent).mkdir(parents=True)
        shutil.copyfile(SOURCE.parent / netlist, self.root / netlist)
        self.deck = self.root / "other install" / "sg13g2.lvs"
        self.deck.parent.mkdir()
        self.deck.write_bytes(RUNSET_FILE)
        stub = self.root / "stub-klt"
        stub.write_text(STUB_KLT)
        stub.chmod(0o755)
        (self.root / "lvs-stdout").write_bytes(NEW_REPORT)

    def seed(self, compares):
        """A previous run's reports and sidecar entries, to replace or to stand."""
        for _, report in compares:
            (self.cell / report).write_bytes(OLD_REPORT)
        (self.cell / "lvs_inputs.json").write_text(json.dumps({
            "schema": "sg13g2-lna.lvs-inputs/1",
            "reports": {report: {"report_sha256": sha(OLD_REPORT)} for _, report in compares},
        }, indent=2, sort_keys=True) + "\n")

    def run_runner(self, entry, code):
        """Run one entry point with klt's LVS exit set; return the process
        and every stubbed klt call as (working directory, arguments)."""
        calls = self.root / "klt-calls.tsv"
        calls.unlink(missing_ok=True)
        env = {
            **os.environ,
            "KLT": str(self.root / "stub-klt"),
            "PYTHON": sys.executable,
            "LVS_RUNSET_DECK": str(self.deck),
            "KLT_CALLS": str(calls),
            "KLT_LVS_EXIT": str(code),
            "KLT_LVS_STDOUT": str(self.root / "lvs-stdout"),
        }
        proc = subprocess.run(
            ["bash", self.root / "layout" / entry], cwd=self.root, env=env,
            capture_output=True, text=True, timeout=30,
        )
        lines = calls.read_text().splitlines() if calls.exists() else []
        return proc, [tuple(line.split("\t")) for line in lines]

    def sidecar(self) -> dict:
        return json.loads((self.cell / "lvs_inputs.json").read_text())

    def test_recorded_exits_publish_the_bound_evidence(self):
        for entry, runner in RUNNERS.items():
            prefix, compares, done = runner["prefix"], runner["compares"], runner["done"]
            for code in RECORDED:
                with self.subTest(entry=entry, exit=code):
                    self.seed(compares)
                    proc, calls = self.run_runner(entry, code)
                    self.assertEqual(proc.returncode, done, proc.stdout + proc.stderr)
                    self.assertEqual(proc.stderr, "")
                    self.assertEqual([c for c in calls if c[1].startswith("lvs ")],
                                     lvs_calls(self.cell, compares))
                    reports = self.sidecar()["reports"]
                    self.assertEqual(sorted(reports), sorted(report for _, report in compares))
                    for request, report in compares:
                        # Published: the staged output was renamed into place.
                        self.assertEqual((self.cell / report).read_bytes(), NEW_REPORT)
                        self.assertFalse((self.cell / f"{report}.tmp").exists())
                        self.assertIn(f"{prefix}: klt lvs -> {report} (exit {code})", proc.stdout)
                        # The binding names the final request and hashes the exact klt inputs.
                        bound = reports[report]
                        self.assertEqual(bound["request"], request)
                        self.assertEqual(bound["request_sha256"],
                                         sha((self.cell / request).read_bytes()))
                        self.assertEqual(bound["gds_sha256"], sha((self.cell / "lna_core.gds").read_bytes()))
                        self.assertEqual(bound["report_sha256"], sha(NEW_REPORT))
                        if request in RUNSET_REQUESTS:
                            seen = self.root / f"klt-calls.tsv.{request}.tmp"
                            self.assertEqual(seen.read_bytes(), (self.cell / request).read_bytes())
                            self.assertFalse((self.cell / f"{request}.tmp").exists())
                            self.assertEqual(bound["deck_file"], str(self.deck))
                            self.assertEqual(bound["deck_sha256"], sha(RUNSET_FILE))
                        else:
                            self.assertNotIn("deck_file", bound)

    def test_other_exits_keep_the_previous_evidence(self):
        for entry, runner in RUNNERS.items():
            prefix, compares = runner["prefix"], runner["compares"]
            failed = compares[0][1]
            named = f"{self.cell / failed}.tmp" if runner["full_tmp_path"] else f"{failed}.tmp"
            for code in REFUSED:
                with self.subTest(entry=entry, exit=code):
                    self.seed(compares)
                    sidecar = (self.cell / "lvs_inputs.json").read_bytes()
                    proc, calls = self.run_runner(entry, code)
                    self.assertEqual(proc.returncode, code)
                    # The failed compare is the last one run.
                    self.assertEqual([c for c in calls if c[1].startswith("lvs ")],
                                     lvs_calls(self.cell, compares[:1]))
                    self.assertNotIn("klt lvs ->", proc.stdout)
                    self.assertEqual(proc.stderr, f"{prefix}: klt lvs failed (exit {code}); "
                                                  f"output left in {named}\n")
                    for _, report in compares:
                        self.assertEqual((self.cell / report).read_bytes(), OLD_REPORT)
                        staged = self.cell / f"{report}.tmp"
                        if report == failed:
                            self.assertEqual(staged.read_bytes(), NEW_REPORT)
                        else:
                            self.assertFalse(staged.exists())
                    self.assertEqual((self.cell / "lvs_inputs.json").read_bytes(), sidecar)

    def test_failed_runset_reruns_preserve_freshness(self):
        checker = SOURCE.parent / ".github/scripts/check-layout-freshness"

        def check_freshness():
            proc = subprocess.run([checker, "--root", self.root], capture_output=True, text=True)
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)

        check_freshness()
        for entry in ("run_lvs_runset.sh", "run_lvs_committed.sh"):
            with self.subTest(entry=entry):
                (request, report), = RUNNERS[entry]["compares"]
                self.assertNotEqual(json.loads((self.cell / request).read_text())["deck_file"], str(self.deck))
                evidence = [self.cell / name for name in (request, report, "lvs_inputs.json")]
                before = [p.read_bytes() for p in evidence]
                proc, _ = self.run_runner(entry, 1)
                self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
                check_freshness()
                self.assertEqual([p.read_bytes() for p in evidence], before)

    def test_failed_normalization_keeps_the_previous_evidence(self):
        """A write that dies part-way through dropping `timing` publishes nothing."""
        (self.root / "lvs-stdout").write_text(json.dumps(
            {"lvs_status": "fresh", "pad": "x" * 4096, "timing": {"total_seconds": 1.0}}))
        # A python3 that caps the file size of the `-c` normalizer only, so its
        # rewrite fails after some bytes have already reached the file.
        shim = self.root / "bin" / "python3"
        shim.parent.mkdir()
        shim.write_text('#!/usr/bin/env bash\n'
                        'if [ "$2" = -c ]; then ulimit -f 1; fi\n'
                        f'exec "{sys.executable}" "$@"\n')
        shim.chmod(0o755)
        path = f"{shim.parent}{os.pathsep}{os.environ['PATH']}"
        for entry, runner in RUNNERS.items():
            prefix, compares = runner["prefix"], runner["compares"]
            with self.subTest(entry=entry):
                self.seed(compares)
                sidecar = (self.cell / "lvs_inputs.json").read_bytes()
                with mock.patch.dict(os.environ, {"PATH": path}):
                    proc, calls = self.run_runner(entry, 3)
                self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
                self.assertIn("File too large", proc.stderr)
                self.assertIn(f"{prefix}: dropping the timing block failed", proc.stderr)
                self.assertNotIn("klt lvs ->", proc.stdout)
                self.assertEqual([c for c in calls if c[1].startswith("lvs ")],
                                 lvs_calls(self.cell, compares[:1]))
                for _, report in compares:
                    self.assertEqual((self.cell / report).read_bytes(), OLD_REPORT)
                self.assertEqual((self.cell / "lvs_inputs.json").read_bytes(), sidecar)

    def test_curated_drc_and_extraction_take_the_same_path(self):
        proc, calls = self.run_runner("run_flow.sh", 0)
        self.assertEqual(proc.returncode, AFTER_LVS, proc.stdout + proc.stderr)
        cell, root = str(self.cell), str(self.root)
        self.assertEqual(calls, [
            (root, "version --format json"),
            (cell, "drc lna_core.gds --deck sg13g2 --format json"),
            (cell, "extract lna_core.gds --deck sg13g2 -o lna_core.extracted.spice --format json"),
            *lvs_calls(self.cell, RUNNERS["run_flow.sh"]["compares"]),
        ])
        for sub, report in (("drc", "drc_report.json"), ("extract", "extract_report.json")):
            self.assertFalse((self.cell / f"{report}.tmp").exists())
            self.assertIn(f"run_flow: klt {sub} -> {report} (exit 0)", proc.stdout)

    def test_entry_points_source_the_one_publisher(self):
        for entry in RUNNERS:
            with self.subTest(entry=entry):
                text = (SOURCE / entry).read_text()
                self.assertIn('source "${LAYOUT_DIR}/tools/report_publisher.sh" ', text)
                self.assertIsNone(re.search(r"^\s*python3\s+.*lvs_identity\.py", text, re.M))

    def test_the_wall_clock_timing_block_is_not_published(self):
        """klt >= 0.10.15 stamps `timing`; two runs must stay byte-identical."""
        report = self.cell / "r.json"
        script = (f'set -euo pipefail; CELL_DIR="{self.cell}"; '
                  f'source "{self.root}/layout/tools/report_publisher.sh" t; drop_timing r.json')

        def publish(data: bytes) -> bytes:
            report.write_bytes(data)
            subprocess.run(["bash", "-c", script], check=True, capture_output=True)
            return report.read_bytes()

        kept = json.dumps({"status": "mismatch"}, indent=2).encode() + b"\n"
        for seconds in (6.4, 6.6):
            stamped = json.dumps({"status": "mismatch", "timing": {"total_seconds": seconds}},
                                 indent=2).encode() + b"\n"
            self.assertEqual(publish(stamped), kept)
        untouched = b'{"status":"match"}'
        self.assertEqual(publish(untouched), untouched)

    def test_sourcing_needs_the_runner_name(self):
        script = (f'set -euo pipefail; source "{self.root}/layout/tools/report_publisher.sh"; '
                  "echo reached")
        proc = subprocess.run(["bash", "-c", script], capture_output=True, text=True)
        self.assertEqual(proc.returncode, 1)
        self.assertIn("report_publisher.sh: <runner-name> is required", proc.stderr)
        self.assertNotIn("reached", proc.stdout)


if __name__ == "__main__":
    unittest.main()
