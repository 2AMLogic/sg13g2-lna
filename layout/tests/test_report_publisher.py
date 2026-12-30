"""Entry-point tests for layout/tools/report_publisher.sh (issue #719).

Both layout LVS runners -- run_flow.sh (the curated deck's scoped and full
compares) and run_lvs_runset.sh (the PDK's own runset, issue #230) -- publish
through the one sourced run_klt / run_lvs, so the publication contract is
pinned here at the entry points, with klt stubbed and the real
layout/lvs_identity.py. Over a previous report and its sidecar entry:

- LVS exit 0 and the recorded-mismatch exit 3 publish the report (klt's
  stdout, staged in the .tmp file, renamed into place) and only then record
  its identity: the sidecar's report_sha256 is the hash of the bytes at the
  published path, never the previous report's.
- any other exit ends the runner with klt's own status and one diagnostic;
  the previous report and the sidecar stand byte for byte, and the new
  output stays in the .tmp file.

klt must run in the cell directory as ``lvs <request> --format json``, each
runner's diagnostics keep their own prefix and report naming, and the runset
request binds its deck. Stdlib only: no klt, klayout or PDK. The fixture is a
temp repo root laid out as <root>/layout/lna_core/ with stand-in inputs; the
flow steps around the compares are empty stubs.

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
GDS = b"GDS-standin"
RUNSET_FILE = b"# IHP LVS runset stand-in\n"
STUB_KLT = """#!/usr/bin/env bash
printf '%s\\t%s\\n' "${PWD}" "$*" >> "${KLT_CALLS}"
if [ "$1" = lvs ]; then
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
}
DECKS = {"lvs_runset_request.json": RUNSET_FILE}


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def lvs_calls(cell: Path, compares) -> list:
    return [(str(cell), f"lvs {request} --format json") for request, _ in compares]


class ReportPublisherTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        layout = self.root / "layout"
        self.cell = layout / "lna_core"
        self.cell.mkdir(parents=True)
        (layout / "tools").mkdir()
        for rel in ("run_flow.sh", "run_lvs_runset.sh", "lvs_identity.py",
                    "tools/report_publisher.sh"):
            shutil.copyfile(SOURCE / rel, layout / rel)
        (layout / "tools/fetch-pcell-deps.sh").symlink_to(shutil.which("true"))
        for script in ("lna_core/generate.py", "lvs_reference.py",
                       "inductance_report.py", "lvs_runset_reference.py"):
            (layout / script).touch()
        (layout / "item2_envelope.py").write_text(f"raise SystemExit({AFTER_LVS})\n")

        (self.cell / "lna_core.gds").write_bytes(GDS)
        (self.cell / "lna_core.lvs_reference.spice").write_bytes(b"* scoped\n")
        (self.cell / "lna_core.lvs_runset_reference.spice").write_bytes(b"* runset\n")
        (self.root / "design" / "netlist").mkdir(parents=True)
        (self.root / "design" / "netlist" / "lna.spice").write_bytes(b"* design\n")
        runset = self.root / "pdk" / "lvs.dvc"
        runset.parent.mkdir()
        runset.write_bytes(RUNSET_FILE)
        requests = {
            "lvs_request.json": {
                "reference": {"netlist": "lna_core.lvs_reference.spice"},
                "layout": {"file": "lna_core.gds"},
            },
            "lvs_full_request.json": {
                "reference": {"netlist": "../../design/netlist/lna.spice"},
                "layout": {"file": "lna_core.gds"},
            },
            "lvs_runset_request.json": {
                "reference": {"netlist": "lna_core.lvs_runset_reference.spice"},
                "layout": {"file": "lna_core.gds"},
                "deck_file": str(runset),
            },
        }
        for name, spec in requests.items():
            (self.cell / name).write_text(json.dumps(spec, indent=2) + "\n")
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
            "KLT_CALLS": str(calls),
            "KLT_LVS_EXIT": str(code),
            "KLT_LVS_STDOUT": str(self.root / "lvs-stdout"),
        }
        proc = subprocess.run(
            ["bash", self.root / "layout" / entry], cwd=self.root, env=env,
            capture_output=True, text=True, timeout=30,
        )
        return proc, [tuple(line.split("\t")) for line in calls.read_text().splitlines()]

    def sidecar(self) -> dict:
        return json.loads((self.cell / "lvs_inputs.json").read_text())

    def test_recorded_exits_publish_then_bind(self):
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
                        # Then bound: to the published bytes, not the previous report's.
                        bound = reports[report]
                        self.assertEqual(bound["request"], request)
                        self.assertEqual(bound["request_sha256"],
                                         sha((self.cell / request).read_bytes()))
                        self.assertEqual(bound["gds_sha256"], sha(GDS))
                        self.assertEqual(bound["report_sha256"], sha(NEW_REPORT))
                        deck = DECKS.get(request)
                        self.assertEqual("deck_file" in bound, deck is not None)
                        self.assertEqual(bound.get("deck_sha256"), sha(deck) if deck else None)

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

    def test_both_entry_points_source_the_one_publisher(self):
        for entry in RUNNERS:
            with self.subTest(entry=entry):
                text = (SOURCE / entry).read_text()
                self.assertIn('source "${LAYOUT_DIR}/tools/report_publisher.sh" ', text)
                self.assertIsNone(re.search(r"^\s*python3\s+.*lvs_identity\.py", text, re.M))

    def test_the_wall_clock_timing_block_is_not_published(self):
        """klt >= 0.10.15 stamps `timing`; two runs must stay byte-identical."""
        report = self.cell / "r.json"
        script = (f'set -euo pipefail; source "{self.root}/layout/tools/report_publisher.sh" t; '
                  f'CELL_DIR="{self.cell}"; drop_timing r.json')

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
