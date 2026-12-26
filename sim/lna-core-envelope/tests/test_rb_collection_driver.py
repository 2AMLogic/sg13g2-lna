"""Offline checks for the retained rb hot collection and its driver."""
import csv
import json
import subprocess
import tempfile
import unittest
from pathlib import Path


BENCH = Path(__file__).resolve().parents[1]
RECORD = "rb-20261226-120500-48b28747"
DRIVER = BENCH / "corners" / RECORD / "collect-driver-v2.sh"
GATE = BENCH / "corners/rbgate-20261225-060314-574b12a2/gate-verdict.json"
LAST = "rb__s_ctrl_a8__ideal__rb05__sp_band"

FAKE_KLT = """#!/usr/bin/env python3
import json, os, sys, time
from pathlib import Path

args = sys.argv[1:]
bucket = "fixture.storage-bucket"
job = "klt-sim-abcdef012345"
receipt = {"bucket": bucket, "job_id": job, "job_uri": f"s3://{bucket}/jobs/{job}"}
if args == ["--version"]:
    print("klt 0.10.0")
elif "--submit-only" in args:
    marker = Path(os.environ["WT"]) / "refused-job"
    if not marker.exists():
        marker.write_text("klt-sim-fedcba543210")
        refused = marker.read_text()
        print(f"klt: batch job {refused} submitting to s3://{bucket}/jobs/{refused}",
              file=sys.stderr)
        sys.exit(17)
    with (Path(os.environ["WT"]) / "launches").open("a") as f:
        f.write("launch\\n")
    print(json.dumps(dict(receipt, status="submitted")))
elif "--cancel" in args:
    refused = (Path(os.environ["WT"]) / "refused-job").read_text()
    assert args[args.index("--cancel") + 1] == refused
    if os.environ.get("FAIL_CANCEL"):
        sys.exit(1)
    print(json.dumps(dict(receipt, state="cancelled", job_id=refused,
                          job_uri=f"s3://{bucket}/jobs/{refused}"), indent=2))
elif "--attach" in args:
    time.sleep(0.3)  # The lane can exhaust the queue before this report arrives.
    if os.environ.get("FAIL_ATTACH"):
        sys.exit(1)
    remote = {"state": os.environ.get("REMOTE_STATE", "done"), "exit_code": 0,
              "job_id": args[args.index("--attach") + 1],
              "runner_klt_version": os.environ.get("RUNNER", "0.10.0")}
    print(json.dumps({"status": "pass", "corners": [], "environment": {"remote": remote}}))
elif "--job-status" in args:
    print(json.dumps({"state": os.environ.get("JOB_STATE", "failed")}))
else:
    sys.exit("unexpected fake klt invocation")
"""


class HotLadder(unittest.TestCase):
    def test_readme_counts_and_current_ranges_follow_measured_cells(self):
        with (DRIVER.parent / "reduction" / f"{RECORD}-cells.csv").open(newline="") as f:
            measured = [r for r in csv.DictReader(f)
                        if r["sizing"] == "s_fixi_a80" and r["loss"] == "ideal"]
        section = (BENCH / "README.md").read_text().split("### Fleet run, 2026-12-26:", 1)[1]
        table = {}
        for line in section.split("\n### ", 1)[0].splitlines():
            if line.startswith("| `rb"):
                step, *columns = (c.strip() for c in line.strip("|").split("|"))
                table[step.strip("`")] = columns
        for step in {r["rb_label"] for r in measured}:
            with self.subTest(step=step):
                cells = [r for r in measured if r["rb_label"] == step]
                below = sum(float(r["nf290_db_worst"]) < 1.5 for r in cells)
                current = [100 * float(r["d_ic1_rel_vs_rb100"]) for r in cells]
                self.assertRegex(table[step][3], rf"^{below} of {len(cells)}\b")
                self.assertEqual(table[step][-1], f"{min(current):+.3f} % to {max(current):+.3f} %")


class CollectionDriver(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        bench = root / "sim/lna-core-envelope"
        self.record = bench / "corners" / RECORD
        ledger = self.record / "ledger"
        ledger.mkdir(parents=True)
        (bench / "netlist-snapshots").symlink_to(BENCH / "netlist-snapshots")
        (bench / "core_envelope_campaign.py").symlink_to(BENCH / "core_envelope_campaign.py")
        snapshot = BENCH / "netlist-snapshots" / RECORD
        for request in snapshot.glob("*.request.json"):
            stem = request.name.removesuffix(".request.json")
            if stem != LAST:
                (ledger / stem).write_text("collected prior-job\n")
        for name, script in {"klt": FAKE_KLT, "sleep": "#!/bin/sh\nexit 0\n"}.items():
            tool = root / name
            tool.write_text(script)
            tool.chmod(0o755)
        self.env = {"PATH": f"{root}:/usr/bin:/bin", "WT": str(root),
                    "RB_TMPDIR": str(root / "tmp"), "RB_GATE_VERDICT": str(GATE), "RB_K": "1"}

    def collect(self):
        return subprocess.run(["bash", str(DRIVER)], env=self.env, capture_output=True,
                              text=True, timeout=20)

    def test_refusal_cancel_retry_and_final_attach(self):
        result = self.collect()
        self.assertEqual(result.returncode, 0, result.stderr)
        for pattern, key, value, job in [
            ("*.cancel.*.json", "state", "cancelled", "klt-sim-fedcba543210"),
            ("*.submit.*-2.json", "status", "submitted", "klt-sim-abcdef012345"),
        ]:
            (path,) = self.record.glob(pattern)
            self.assertEqual(json.loads(path.read_text()),
                             {"bucket": "<bucket>", "job_id": job,
                              "job_uri": f"s3://<bucket>/jobs/{job}", key: value})
        for path in self.record.rglob("*"):
            if path.is_file():
                self.assertNotIn(b"fixture.storage-bucket", path.read_bytes(), path)
        log = (self.record / "collection.log").read_text()
        self.assertIn("refused, exit 17: klt: batch job klt-sim-fedcba543210 submitting to "
                      "s3://<bucket>/jobs/klt-sim-fedcba543210", log)
        self.assertTrue((self.record / f"{LAST}.report.json").is_file())
        self.assertTrue(log.rstrip().endswith("lanes finished: collected 72"), log)

    def test_failed_attach_is_recoverable_and_returns_failure(self):
        self.env["FAIL_ATTACH"] = "1"
        result = self.collect()
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertEqual((self.record / "ledger" / LAST).read_text(),
                         "uncollected klt-sim-abcdef012345\n")
        log = (self.record / "collection.log").read_text()
        self.assertTrue(log.rstrip().endswith("lanes finished: collected 71, uncollected 1"), log)

    def test_unconfirmed_cancel_keeps_job_for_resume(self):
        self.env["FAIL_CANCEL"] = "1"
        result = self.collect()
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertEqual((self.record / "ledger" / LAST).read_text(),
                         "submitted klt-sim-fedcba543210\n")
        self.assertEqual(len(list(self.record.glob("*.submit.*.json"))), 1)

    def launches(self):
        path = self.env["WT"] + "/launches"
        return len(Path(path).read_text().split()) if Path(path).exists() else 0

    def seed(self, ledger=None, receipt=None):
        (Path(self.env["WT"]) / "refused-job").write_text("klt-sim-000000000000")
        if ledger:
            (self.record / "ledger" / LAST).write_text(ledger + "\n")
        if receipt is not None:
            (self.record / f"{LAST}.submit.000000.1.stderr.log").write_text(receipt)

    def ledger(self):
        return (self.record / "ledger" / LAST).read_text()

    def test_unreadable_job_state_holds_the_saved_job(self):
        self.seed(ledger="submitted klt-sim-111111111111")
        self.env["JOB_STATE"] = ""
        self.assertEqual(self.collect().returncode, 1)
        self.assertEqual(self.ledger(), "submitted klt-sim-111111111111\n")
        self.assertEqual(self.launches(), 0)

    def test_failed_reattach_of_a_live_job_does_not_resubmit(self):
        self.seed(ledger="uncollected klt-sim-111111111111")
        self.env.update(JOB_STATE="running", FAIL_ATTACH="1", RB_ATTACH_TRIES="2")
        self.assertEqual(self.collect().returncode, 1)
        self.assertEqual(self.ledger(), "uncollected klt-sim-111111111111\n")
        self.assertEqual(self.launches(), 0)

    def test_interrupted_submit_is_adopted_from_its_diagnostic(self):
        self.seed(receipt="klt: batch job klt-sim-222222222222 submitting to s3://<bucket>/x\n")
        self.env["JOB_STATE"] = "done"
        self.assertEqual(self.collect().returncode, 0)
        self.assertEqual(self.ledger(), "collected klt-sim-222222222222\n")
        self.assertEqual(self.launches(), 0)

    def test_interrupted_submit_without_a_job_id_is_held(self):
        self.seed(ledger=f"submitting {LAST}.submit.000000.1", receipt="")
        self.assertEqual(self.collect().returncode, 1)
        self.assertEqual(self.launches(), 0)

    def stale_report(self):
        path = self.record / f"{LAST}.report.json"
        path.write_text("earlier report\n")
        return path

    def test_old_report_does_not_stand_in_for_a_failed_attach(self):
        path = self.stale_report()
        (self.record / LAST).mkdir()
        (self.record / LAST / "report.json").write_text("earlier report\n")
        self.env.update(FAIL_ATTACH="1", RB_ATTACH_TRIES="1")
        self.assertEqual(self.collect().returncode, 1)
        self.assertTrue(self.ledger().startswith("uncollected "))
        self.assertEqual(path.read_text(), "earlier report\n")

    def test_another_runner_aborts_even_beside_an_old_matching_report(self):
        path = self.stale_report()
        self.env["RUNNER"] = "0.11.0"
        self.assertEqual(self.collect().returncode, 3)
        self.assertTrue(self.ledger().startswith("job_failed "))
        self.assertEqual(path.read_text(), "earlier report\n")

    def test_failed_job_is_a_failure_and_is_retried_on_restart(self):
        self.env["REMOTE_STATE"] = "failed"
        self.assertEqual(self.collect().returncode, 1)
        self.assertTrue(self.ledger().startswith("job_failed "))
        self.assertFalse((self.record / f"{LAST}.report.json").exists())
        self.assertEqual(len(list(self.record.glob(f"{LAST}/attach.*"))), 1)
        before = self.launches()
        self.collect()
        self.assertEqual(self.launches(), before + 1)
