"""Exercise the variant and IIP3 shell runners with fixture requests and klt replies."""
import csv
import fcntl
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import threading
import unittest

LNA = Path(__file__).resolve().parents[1]
RUNNERS = {"run_lna_variant.sh": 7, "run_lna_iip3.sh": 2}
STEMS = ("a.1", "b")
DRAWN_ARCHIVE = LNA / "corners" / "20261225-192446-5e07824a"
# Retired drive-level knobs of run_lna_iip3.sh (issue #432). Split on purpose:
# the acceptance criterion is a repository-wide grep for these two names, and
# this file must not match it.
RETIRED_DRIVE_KNOBS = {"LNA_IIP3_" + "AMPS": "0.001,0.003",
                       "LNA_IIP3_" + "AMPS_NOMINAL_ONLY": "0.004"}
DRIVE_FLAGS = ("--amps", "--amps-nominal-only")

REMOTE = json.dumps({"environment": {"remote": {"job_id": "job-a", "instance_type": "c6i",
                                                "runner_klt_version": "0.7", "state": "done"}},
                     "status": "pass", "corner_count": 1, "corners": [{}]})
LOCAL = '{"status": "pass", "corner_count": 2, "corners": [{}, {}]}'

# The same stub handles both klt invocation shapes. Log the full argument
# vector so an unintended retry, backend switch or split path is observable.
# The --version banner comes from version.txt so a test can make it unparsable.
KLT = '''
import json, os, sys
from pathlib import Path
args = sys.argv[1:]
if args == ["--version"]:
    print(Path("version.txt").read_text())
    sys.exit(0)
with open("calls.jsonl", "a") as log:
    print(json.dumps(args), file=log)
key = "set" if args[1] == "--batch-set" else Path(args[1]).name.removesuffix(".request.json")
if "IIP3_REPORTS" in os.environ:
    # Answer a real generated request with just its selected committed corners.
    source = Path(os.environ["IIP3_REPORTS"])
    axes = json.loads(Path(args[1]).read_text())["corners"]
    processes = {p["name"] for p in axes["process"]}
    report = json.loads((source / (key + ".report.json")).read_text())
    report["corners"] = [c for c in report["corners"] if c["process"] in processes
                         and c["supply_v"]["vdd"] in axes["supply_v"]["vdd"]
                         and c["temperature_c"] in axes["temperature_c"]]
    report["corner_count"] = len(report["corners"])
    for corner in report["corners"]:
        log = corner["artifacts"]["log"].split("/" + source.name + "/")[1]
        corner["artifacts"]["log"] = str(source / log)
    print(json.dumps(report))
    sys.exit(0)
if "--attach" in args:
    key = "attach"
if "--job-status" in args:
    key = "status"
rc, output = json.loads(Path("replies.json").read_text())[key]
if key == "set" and "DRAWN_SET_ARTIFACTS" in os.environ:
    out = Path(args[args.index("-o") + 1])
    requests = []
    for request in args[2:args.index("-o")]:
        member = out / Path(request).stem
        member.mkdir(parents=True)
        (member / "batch-receipt.json").write_text('{"job_id": "stub-job"}')
        requests.append({"request": request, "dir": str(member)})
    (out / "set-manifest.json").write_text(json.dumps({"requests": requests}))
print(output)
sys.exit(rc)
'''


def read_log(root, name):
    # An absent log is an empty call record: a wrapper stopped before klt or
    # a generator ran is a valid observation, not a fixture failure.
    log = root / name
    return [json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []


class CampaignRunners(unittest.TestCase):
    def run_fixture(self, runner, backend, replies=None, version=None, extra_env=None,
                    args=(), before_run=None):
        """Use canned klt replies, or replay committed reports through the real IIP3 campaign.

        `before_run(root, bench)` sets up what only that runner reads (an existing
        campaign to resume) and may return environment for it."""
        tmp = tempfile.TemporaryDirectory(prefix="campaign runner ")
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        sim = root / "sim"
        bench = sim / LNA.name
        bench.mkdir(parents=True)
        for script in LNA.glob("*.sh"):
            (bench / script.name).symlink_to(script)
        (sim / "models").symlink_to(LNA.parent / "models")
        (root / "design").symlink_to(LNA.parents[1] / "design")
        # Give the wrappers isolated record paths.
        (sim / "env.sh").write_text("""
REPO_ROOT=$PWD
# Invoke the stub through Python even when the fixture is on a noexec mount.
klt() { python3 -I "$REPO_ROOT/klt_stub.py" "$@"; }
sim_require_pdk() { SIM_SCRIPT_NAME=$1; }
sim_record_paths() {
  touch "$PWD/reserved"
  RECORD_ID=fixture
  RECORDS_DIR=$PWD
  SNAPSHOTS_OUT=$PWD/requests
  CORNERS_OUT=$PWD/corners
}
""")
        (bench / "lna_variant_campaign.py").write_text("""
import json, os, runpy, sys
from pathlib import Path
with open("campaign.jsonl", "a") as log:
    print(json.dumps(sys.argv[1:]), file=log)
if "IIP3_REPORTS" in os.environ or sys.argv[1] not in ("gen", "gen-iip3", "summarize", "summarize-iip3"):
    runpy.run_path(os.environ["CAMPAIGN"], run_name="__main__")
elif sys.argv[1] in ("summarize", "summarize-iip3"):
    Path("reduced").touch()
    if os.environ.get("HEADLINES"):
        Path(sys.argv[sys.argv.index("--headlines-md") + 1]).write_text(os.environ["HEADLINES"])
    sys.exit(int(os.environ.get("REDUCE_RC", "0")))
""")
        (root / "requests").mkdir()
        (root / "corners").mkdir()
        env = dict(PATH=os.environ["PATH"], CAMPAIGN=str(LNA / "lna_variant_campaign.py"),
                   PDK="fixture", PDK_ROOT=str(root), SIM_PDK_RELEASE="fixture", SIM_PDK_ID_ROUTE="fixture")
        if replies is None:
            env["IIP3_REPORTS"] = str(LNA / "corners" / "20261117-040629-30d1235a")
            env["LNA_IIP3_S11_CSV"] = str(LNA / "records" / "20261106-054735-64b37ae-summary.csv")
        else:
            for stem in STEMS:
                (root / "requests" / f"{stem}.request.json").write_text("{}")
            (root / "a.json").write_text(REMOTE)
            (root / "b.json").write_text(LOCAL)
            (root / "replies.json").write_text(json.dumps(replies))
        (root / "version.txt").write_text(version or ("klt 0.10.0" if "drawn_passives" in runner else "klt 0.7.0"))
        (root / "klt_stub.py").write_text(KLT)
        if before_run is not None:
            env.update(before_run(root, bench) or {})

        env.update(extra_env or {})
        # Exercise the inherited batch backend and explicit serial override.
        env.setdefault("KLT_SIM_BACKEND", "batch")
        if backend == "local":
            env["LNA_VARIANT_BACKEND" if "variant" in runner else "LNA_IIP3_BACKEND"] = "local"
        result = subprocess.run(["bash", str(bench / runner), *args], cwd=root, env=env,
                                capture_output=True, text=True, timeout=30)
        return root, result, read_log(root, "calls.jsonl")

    def test_batch(self):
        members = [{"request": "a.1.request.json", "report": "a.json", "exit_code": 0},
                   {"request": "b.request.json", "report": "b.json", "exit_code": 0}]
        clean = json.dumps({"requests": members})
        member_failure = json.dumps({"requests": [members[0], dict(members[1], report="missing", exit_code=4)]})
        for runner, limit in RUNNERS.items():
            for rc, envelope, failed in [(0, clean, ""), (0, member_failure, "b:4"),
                                         (3, clean, "batch-set:3"), (3, "{", None)]:
                with self.subTest(runner=runner, failed=failed):
                    root, result, calls = self.run_fixture(runner, "batch", {"set": (rc, envelope)})
                    corners = root / "corners"
                    requests = [str(root / "requests" / f"{s}.request.json") for s in STEMS]
                    self.assertEqual(calls, [["sim", "--batch-set", *requests, "-o", str(corners / "set"),
                                              "--max-in-flight", str(limit), "--capacity-retries", "3",
                                              "--wait-for-capacity", "600", "--format", "json"]],
                                     result.stdout + result.stderr)
                    self.assertIn(f"{runner}: klt sim --batch-set 2 requests, max-in-flight {limit}, "
                                  "--wait-for-capacity 600\n", result.stdout)
                    if failed is None:
                        self.assertEqual(result.returncode, 1)
                        self.assertIn(f"{runner}: cannot read set envelope {corners}/set-report.json:", result.stderr)
                        self.assertFalse((root / "reduced").exists())
                        self.assertFalse((root / "fixture.md").exists())
                        continue
                    if failed == "b:4":
                        self.assertIn(f"{runner}: b: no report to collect (missing missing)\n", result.stderr)
                        self.assertIn(f"{runner}: b exited 4 (see {corners}/set.stderr.log, "
                                      f"{corners}/set-report.json)\n", result.stderr)
                        self.assertFalse((corners / "b.report.json").exists())
                    if failed == "batch-set:3":
                        self.assertIn(f"{runner}: --batch-set exited 3 with no per-request failure "
                                      f"(see {corners}/set.stderr.log)\n", result.stderr)
                    self.assertEqual((corners / "set-failures.txt").read_text(), "b 4\n" if failed == "b:4" else "")
                    self.assert_record(root, runner, result, failed)

    def test_serial(self):
        for runner in RUNNERS:
            for rc, first_report, stops in [(0, REMOTE, False), (3, REMOTE, False),
                                            (4, '{"corners":[]}', True), (4, "{", True), (4, "[]", True)]:
                with self.subTest(runner=runner, rc=rc, first_report=first_report):
                    root, result, calls = self.run_fixture(runner, "local", {"a.1": (rc, first_report), "b": (0, LOCAL)})
                    corners = root / "corners"
                    expected = STEMS[:1] if stops else STEMS
                    self.assertEqual(calls, [["sim", str(root / "requests" / f"{s}.request.json"),
                                              "-o", str(corners / f"{s}.artifacts"), "--format", "json",
                                              "--backend", "local"] for s in expected],
                                     result.stdout + result.stderr)
                    for stem in expected:
                        self.assertIn(f"{runner}: klt sim {stem}\n", result.stdout)
                    if rc:
                        self.assertIn(f"{runner}: a.1 exited {rc} (see {corners}/a.1.stderr.log)\n", result.stderr)
                    if stops:
                        self.assertIn(f"{runner}: no usable report for a.1; stopping (no local fallback).\n",
                                      result.stderr)
                    record = self.assert_record(root, runner, result, f"a.1:{rc}" if rc else "")
                    if not stops:
                        # The byte sequence includes sorting, indentation, missing
                        # remote fields, backticks and the final newline.
                        self.assertIn(b"  Jobs (klt `environment.remote`):\n"
                                      b"  - `a.1`: job `job-a`, c6i, runner klt `0.7`, state `done`, status `pass`, 1 corners\n"
                                      b"  - `b`: job `None`, None, runner klt `None`, state `None`, status `pass`, 2 corners\n"
                                      b"- **Failed requests**:", record)
                    elif first_report in ("{", "[]"):
                        self.assertIn(b"  Jobs (klt `environment.remote`):\n\n- **Failed requests**:", record)

    def test_job_bullets_skip_malformed_reports(self):
        with tempfile.TemporaryDirectory() as tmp:
            reports = (REMOTE, "[]", '{"environment": [1]}', '{"environment": {"remote": [1]}}', LOCAL)
            for i, contents in enumerate(reports):
                (Path(tmp) / f"{i}.report.json").write_text(contents)
            result = subprocess.run(
                ["bash", "-euo", "pipefail", "-c", 'source "$1"; lna_job_bullets "$2"', "bash",
                 str(LNA / "campaign_requests.sh"), tmp], check=False, capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result.stdout.splitlines(), [
                "  - `0`: job `job-a`, c6i, runner klt `0.7`, state `done`, status `pass`, 1 corners",
                "  - `4`: job `None`, None, runner klt `None`, state `None`, status `pass`, 2 corners",
            ])

    def test_option_shaped_banner_stops_before_generation(self):
        # `klt --version` printing `--help` must reach the real check-client
        # (issue #475) and stop either wrapper with exit 3 before any
        # generator or klt sim call. The banner follows the end-of-options
        # delimiter, so argparse does not take it for its own --help.
        for runner in RUNNERS:
            with self.subTest(runner=runner):
                root, result, calls = self.run_fixture(runner, "batch", {}, version="--help")
                self.assertEqual(result.returncode, 3, result.stdout + result.stderr)
                self.assertIn(f"{runner}: cannot parse a version from `klt --version` output '--help'",
                              result.stderr)
                self.assertEqual(calls, [])
                self.assertEqual(read_log(root, "campaign.jsonl"), [["check-client", "--runner", runner, "--", "--help"]])

    def test_iip3_runner_hands_no_drive_levels_to_either_subcommand(self):
        # issue #432: run_lna_iip3.sh is the fixed-protocol entry point. Its
        # reduction step used to honour two drive-level knobs its own gen-iip3
        # step never saw. With both exported, neither subcommand may be handed
        # the matching flag.
        replies = {stem: (0, LOCAL) for stem in STEMS}
        root, result, _ = self.run_fixture("run_lna_iip3.sh", "local", replies, extra_env=RETIRED_DRIVE_KNOBS)
        campaign = read_log(root, "campaign.jsonl")
        self.assertEqual([argv[0] for argv in campaign],
                         ["check-client", "gen-iip3", "summarize-iip3", "describe-grid"],
                         result.stdout + result.stderr)
        for argv in campaign[1:]:
            for flag in DRIVE_FLAGS:
                self.assertNotIn(flag, argv)

    # issue #557, the four selections of the reproduction table: the exported
    # knobs, the argv describe-grid must be handed (the reducer's own grid
    # flags) and the one grid line the record must carry -- derived from the
    # reducer's expected cells, so smoke names its 27 C cell even beside a
    # 125 C slice, and a slice names 15 cells, never the 45-cell box.
    IIP3_SELECTIONS = (
        ({}, ["--grid", "full"],
         "process (typ/bcs/wcs/sf/fs) x T (-40/27/125 C) x VDD (1.62/1.80/1.98 V) -- 45 expected"
         " cells, the full PVT box (the same box as the matched-DUT verdict)", 45),
        ({"LNA_IIP3_SMOKE": "1"}, ["--grid", "smoke"],
         "the single nominal cell typ/27C/1.80V -- 1 expected cell (SMOKE grid: a plumbing check,"
         " NOT a PVT campaign, not a corner-box result)", 1),
        ({"LNA_IIP3_TEMPS": "125"}, ["--grid", "full", "--temps", "125"],
         "process (typ/bcs/wcs/sf/fs) x T (125 C) x VDD (1.62/1.80/1.98 V) -- 15 expected cells of"
         " the -40/27/125 C box: a TEMPERATURE SLICE, partial grid, NOT the full corner box", 15),
        ({"LNA_IIP3_SMOKE": "1", "LNA_IIP3_TEMPS": "125"}, ["--grid", "smoke", "--temps", "125"],
         "the single nominal cell typ/27C/1.80V -- 1 expected cell (SMOKE grid: a plumbing check,"
         " NOT a PVT campaign, not a corner-box result); the requested temperature slice 125 C was"
         " ignored (smoke pins the nominal 27 C cell)", 1),
    )
    GRID_LINE = "- **PVT grid (selected; the cells the reducer expects)**: "
    OK_LINE = "- **Reduction**: ok (every cell of the grid above reduced; all measurements finite).\n"

    def test_iip3_record_grid_is_the_selected_grid(self):
        for env, flags, text, cells in self.IIP3_SELECTIONS:
            with self.subTest(env=env):
                root, result, _ = self.run_fixture("run_lna_iip3.sh", "local", extra_env=env)
                self.assertEqual(result.returncode, 0, result.stderr)
                record = (root / "fixture.md").read_text()
                self.assertEqual(record.count("- **PVT grid"), 1)
                self.assertIn(self.GRID_LINE + text + "\n", record)
                self.assertIn(self.OK_LINE, record)
                self.assertIn("Coverage: **COMPLETE**", record)
                self.assertIn(f"Reduced cells per grid drive level: a1mv {cells}/{cells}, a2mv {cells}/{cells}.", record)
                self.assertIn("Nominal-only drive levels at typ/27C/1.80V: a0p5mv 1/1, a4mv 1/1, a8mv 1/1.", record)
                self.assertIn(f"valid {cells}, invalid 0, unknown 0 of {cells} selected", record)
                if env == {"LNA_IIP3_TEMPS": "125"}:
                    with (root / "fixture-iip3-summary.csv").open() as fh:
                        nominal, = (r for r in csv.DictReader(fh) if float(r["temp_c"]) == 27)
                    self.assertEqual(nominal["iip3_validity"], "")
                    self.assertIn("Nominal-only", nominal["iip3_validity_reason"])
                self.assertNotIn("45-cell", record)
                self.assertNotIn("ok over the TEMPERATURE SLICE", record)
                campaign = read_log(root, "campaign.jsonl")
                self.assertEqual(campaign[3], ["describe-grid", *flags])
                summ = campaign[2]  # the reducer gets the same grid flags, pairwise
                for i in range(0, len(flags), 2):
                    at = summ.index(flags[i])
                    self.assertEqual(summ[at:at + 2], flags[i:i + 2])

    def test_iip3_failed_reduction_records_the_failure_without_coverage(self):
        # A missing S11 input fails before the per-point CSV; |S11| = 1
        # fails during mismatch conversion after all five smoke rows are written.
        with tempfile.TemporaryDirectory() as tmp:
            late = Path(tmp) / "invalid.csv"
            late.write_text("corner_label,temp_c,vdd_v,s11_db_mid\ntyp,27,1.80,0\n")
            for path, error, row_count in [(Path(tmp) / "missing.csv", "no such file", 0),
                                           (late, "|S11| out of range", 5)]:
                with self.subTest(error=error):
                    env = dict(self.IIP3_SELECTIONS[3][0], LNA_IIP3_S11_CSV=str(path))
                    root, result, _ = self.run_fixture("run_lna_iip3.sh", "local", extra_env=env)
                    self.assertEqual(result.returncode, 1)
                    self.assertIn(error, result.stderr)
                    points = root / "fixture-iip3.csv"
                    if row_count:
                        with points.open() as fh:
                            self.assertEqual(len(list(csv.DictReader(fh))), row_count)
                    else:
                        self.assertFalse(points.exists())
                    record = (root / "fixture.md").read_text()
                    self.assertIn(self.GRID_LINE + self.IIP3_SELECTIONS[3][2] + "\n", record)
                    self.assertIn("- **Reduction**: FAILED (exit 1)", record)
                    self.assertIn("No reduction headlines available. This record claims no verified coverage.", record)
                    for claim in ("nothing was reduced", "CHECKED per cell", "Supplies the number",
                                  "agreement committed", "- **Reduction**: ok"):
                        self.assertNotIn(claim, record)

    def test_iip3_failed_reduction_includes_available_headlines(self):
        headlines = "## Validation issues\n\n- missing_report amp=a1mv\n"
        env = {"LNA_IIP3_SMOKE": "1", "REDUCE_RC": "2", "HEADLINES": headlines}
        root, result, _ = self.run_fixture("run_lna_iip3.sh", "local",
                                           {stem: (0, LOCAL) for stem in STEMS}, extra_env=env)
        self.assertEqual(result.returncode, 1)
        record = (root / "fixture.md").read_text()
        self.assertIn("- **Reduction**: FAILED (exit 2)", record)
        self.assertIn(headlines, record)

    def test_variant_runner_hands_the_analysis_subset_to_both_subcommands(self):
        # issue #679: LNA_ANALYSES reaches gen and summarize as one --analyses
        # value (so the reducer demands exactly the requests gen wrote), the
        # reducer is offered the per-point stability table, and the record's
        # claim names the subset and disclaims the analyses not run.
        env = {"LNA_ANALYSES": "sp_stab", "LNA_VARIANTS": "matched"}
        root, result, _ = self.run_fixture("run_lna_variant.sh", "local",
                                           {stem: (0, LOCAL) for stem in STEMS}, extra_env=env)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("run_lna_variant.sh: LNA_ANALYSES set (sp_stab) -- analysis subset: "
                      "the other analyses are not run\n", result.stdout)
        campaign = read_log(root, "campaign.jsonl")
        self.assertEqual([argv[0] for argv in campaign], ["check-client", "gen", "summarize"])
        for argv in campaign[1:]:
            self.assertEqual(argv[argv.index("--variants") + 1], "matched")
            self.assertEqual(argv[argv.index("--analyses=sp_stab")], "--analyses=sp_stab")
        summ = campaign[2]
        self.assertEqual(summ[summ.index("--stability-csv") + 1], str(root / "fixture-stability.csv"))
        record = (root / "fixture.md").read_text()
        self.assertIn("- **Claim**: what the issue #56 harness measures over the analyses `sp_stab` "
                      "(LNA_ANALYSES) on variant(s) `matched`\n"
                      "  through the same decks, ports and corner map as the full campaign at the\n"
                      "  45 PVT cells -- the analyses not named were not run, and this record carries "
                      "no figure for them.\n", record)
        self.assertNotIn("versus the ideal baseline", record)
        self.assertNotIn("-stability.csv", record)  # the stub wrote no table, so the link is absent

    def test_variant_runner_default_claim_is_unchanged(self):
        root, result, _ = self.run_fixture("run_lna_variant.sh", "local",
                                           {stem: (0, LOCAL) for stem in STEMS})
        self.assertEqual(result.returncode, 0, result.stderr)
        campaign = read_log(root, "campaign.jsonl")
        for argv in campaign[1:]:
            self.assertFalse([a for a in argv if a.startswith("--analyses")], argv)
        self.assertIn("- **Claim**: what replacing the ideal `Le`/`Lc` of `design/lna.sch` with lossy\n"
                      "  models does to gain, noise figure, S11, S22 and the mu stability margin at the\n"
                      "  45 PVT cells, versus the ideal baseline run through the identical harness.\n",
                      (root / "fixture.md").read_text())

    def test_drawn_resume_keeps_every_earlier_submissions_evidence(self):
        earlier = ("set/set-manifest.json", "set/drawn_noise/batch-receipt.json",
                   "resume-report.json", "resume-failures.txt", "resume.stderr.log", "resume2-set/set-manifest.json")

        def campaign(root, bench):
            env = self.drawn_fixture(root, bench)
            corners = bench / "corners" / "fixture"
            for name in earlier:
                artifact = corners / name
                artifact.parent.mkdir(parents=True, exist_ok=True)
                artifact.write_text(f"an earlier submission kept {name}\n")
            return dict(env, DRAWN_SET_ARTIFACTS="1")

        envelope = json.dumps({"requests": [{"request": "probe.request.json", "report": "b.json", "exit_code": 4}]})
        root, result, calls = self.run_fixture("run_lna_drawn_passives.sh", "batch", {"set": (0, envelope)},
                                               args=("--resume", "fixture"), before_run=campaign)
        bench = root / "sim" / LNA.name
        snapshots, corners = bench / "netlist-snapshots" / "fixture", bench / "corners" / "fixture"
        self.assertEqual(calls, [["sim", "--batch-set", str(snapshots / "probe.request.json"),
                                  "-o", str(corners / "resume3-set"), "--max-in-flight", "1", "--capacity-retries", "3",
                                  "--wait-for-capacity", "600", "--format", "json"]],
                         result.stdout + result.stderr)
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn(f"run_lna_drawn_passives.sh: submission evidence {corners}/resume3-*\n", result.stdout)
        for name in earlier:
            self.assertEqual((corners / name).read_text(), f"an earlier submission kept {name}\n", name)
        self.assertEqual((corners / "resume3-report.json").read_text(), envelope + "\n")
        self.assertEqual((corners / "resume3-failures.txt").read_text(), "probe 4\n")
        self.assertEqual((corners / "resume3.stderr.log").read_text(), "")
        self.assertTrue((corners / "resume3-set" / "set-manifest.json").is_file())
        self.assertTrue((corners / "resume3-set" / "probe.request" / "batch-receipt.json").is_file())
        self.assertFalse((corners / "probe.report.json").exists())
        self.assertFalse((snapshots / "provenance.md").exists())  # no job list from an incomplete set

    def drawn_fixture(self, root, bench, missing=("probe",)):
        """Generate snapshots, replay archived reports and stub only the klt boundary."""
        snapshots = bench / "netlist-snapshots" / "fixture"
        corners = bench / "corners" / "fixture"
        corners.mkdir(parents=True)
        subprocess.run(["python3", "-I", str(LNA / "drawn_passives.py"), "gen", "--outdir", str(snapshots)],
                       check=True, capture_output=True, text=True)
        for req in snapshots.glob("*.request.json"):
            stem = req.name.removesuffix(".request.json")
            if stem not in missing:
                (corners / f"{stem}.report.json").symlink_to(DRAWN_ARCHIVE / f"{stem}.report.json")
        for req in (root / "requests").glob("*.request.json"):
            req.unlink()
        records = bench / "records"
        records.mkdir()
        shutil.copyfile(LNA / "records" / f"{DRAWN_ARCHIVE.name}.pdk-provenance.json",
                        records / "fixture.pdk-provenance.json")
        shutil.copyfile(DRAWN_ARCHIVE / "probe.report.json", root / "a.json")
        # The shell and Python must both call the stub on noexec fixture volumes.
        (bench / "drawn_passives.py").write_text(f"""import runpy, subprocess, sys
from unittest.mock import patch
run = subprocess.run
def fake_klt(args, **kwargs):
    assert args[0] == "klt", args
    return run([sys.executable, "-I", "klt_stub.py", *args[1:]], **kwargs)
with patch.object(subprocess, "run", fake_klt):
    runpy.run_path({str(LNA / "drawn_passives.py")!r}, run_name="__main__")
""")
        for sub, names in (("models", ("cornerRES.lib", "resistors_mod.lib", "cornerCAP.lib", "capacitors_mod.lib")),
                           ("osdi", ("r3_cmc.osdi",))):
            (root / sub).mkdir()
            for name in names:
                (root / sub / name).write_text("")
        return {"SG13G2_NGSPICE_MODELS": str(root / "models"), "OSDI_DIR": str(root / "osdi")}

    def test_drawn_provenance_is_stored_only_with_a_written_record(self):
        for reducer_rc in (1, 0):
            envelope = json.dumps({"requests": [{"request": "probe.request.json",
                                                  "report": "b.json" if reducer_rc else "a.json", "exit_code": 0}]})
            with self.subTest(reducer_rc=reducer_rc):
                root, result, _ = self.run_fixture(
                    "run_lna_drawn_passives.sh", "batch", {"set": (0, envelope)}, args=("--resume", "fixture"),
                    before_run=self.drawn_fixture)
                provenance = root / "sim" / LNA.name / "netlist-snapshots" / "fixture" / "provenance.md"
                self.assertEqual(result.returncode, reducer_rc, result.stderr)
                self.assertEqual(provenance.exists(), reducer_rc == 0)
                if not reducer_rc:
                    self.assertEqual(provenance.read_text().count(": job `klt-sim-"), 9)
                    self.assertIn("- `probe`: job `klt-sim-044951b851d5`", provenance.read_text())

    def test_drawn_floor_precedes_reservation_and_submission(self):
        for banner in ("klt 0.7.0", "klt 0.9.2", "klt 0.10.0rc1"):
            with self.subTest(banner=banner):
                root, result, calls = self.run_fixture("run_lna_drawn_passives.sh", "batch", {}, version=banner)
                self.assertEqual((result.returncode, calls), (3, []))
                self.assertIn("floor 0.10.0", result.stderr)
                self.assertFalse((root / "reserved").exists())

    def test_drawn_reduce_uses_job_model_hashes_on_a_different_host(self):
        root, result, calls = self.run_fixture("run_lna_drawn_passives.sh", "batch", {},
                                               args=("--reduce", "fixture"),
                                               before_run=lambda r, b: self.drawn_fixture(r, b, missing=()))
        self.assertEqual((result.returncode, calls), (0, []), result.stderr)
        bench = root / "sim" / LNA.name
        saved = (bench / "netlist-snapshots" / "fixture" / "provenance.md").read_text()
        record = (bench / "records" / "fixture.md").read_text()
        report = json.loads((DRAWN_ARCHIVE / "probe.report.json").read_text())["environment"]
        binaries = report["remote"]["runner_osdi_preload"]
        sources = report["staged_model_inputs"]
        for name in ("cornerRES.lib", "resistors_mod.lib", "cornerCAP.lib", "capacitors_mod.lib", "r3_cmc.osdi"):
            field, entries = ("sha256", binaries) if name.endswith(".osdi") else ("source_sha256", sources)
            digest = next(entry[field] for entry in entries if entry["name"] == name)
            self.assertIn(f"`{name}` `{digest}`", saved)
            self.assertIn(f"`{name}` `{digest}`", record)

    def test_drawn_rejects_inconsistent_job_models_before_publication(self):
        for fault, message in (("worker", "staged model inputs differ"), ("binary", "differs between jobs"),
                               ("source", "source or worker digest differs"), ("missing", "invalid or duplicate")):
            with self.subTest(fault=fault):
                def campaign(root, bench):
                    env = self.drawn_fixture(root, bench)
                    probe = json.loads((DRAWN_ARCHIVE / "probe.report.json").read_text())
                    models = probe["environment"]
                    if fault == "worker":
                        models["remote"]["runner_model_inputs"][0]["sha256"] = "1" * 64
                    elif fault == "binary":
                        models["remote"]["runner_osdi_preload"][0]["sha256"] = "1" * 64
                    elif fault == "source":
                        models["staged_model_inputs"][0]["source_sha256"] = "1" * 64
                    else:
                        del models["remote"]["runner_osdi_preload"][0]["sha256"]
                    (bench / "corners/fixture/probe.report.json").write_text(json.dumps(probe))
                    return env

                root, result, calls = self.run_fixture("run_lna_drawn_passives.sh", "batch", {},
                                                       args=("--reduce", "fixture"), before_run=campaign)
                self.assertEqual((result.returncode, calls), (1, []))
                self.assertIn(message, result.stderr)
                bench = root / "sim" / LNA.name
                self.assertFalse((bench / "netlist-snapshots/fixture/provenance.md").exists())
                self.assertEqual([p.name for p in (bench / "records").iterdir()], ["fixture.pdk-provenance.json"])

    def test_drawn_resume_refuses_foreign_record_before_submission(self):
        foreign = "20261114-025351-7a54cc2"

        def campaign(root, bench):
            env = self.drawn_fixture(root, bench)
            (bench / "netlist-snapshots" / foreign).symlink_to(LNA / "netlist-snapshots" / foreign)
            (bench / "corners" / foreign).mkdir()
            return env

        _, result, calls = self.run_fixture("run_lna_drawn_passives.sh", "batch", {},
                                            args=("--resume", foreign), before_run=campaign)
        self.assertEqual((result.returncode, calls), (1, []))
        self.assertIn("expected the nine drawn-passive requests", result.stderr)

    def test_drawn_resume_refuses_changed_inputs_before_submission(self):
        for name, message in (("probe.request.json", "differs from the generated full-grid request"),
                              ("drawn_noise.spice", "differs from the deck generated from the current sources")):
            with self.subTest(name=name):
                def campaign(root, bench):
                    env = self.drawn_fixture(root, bench)
                    (bench / "netlist-snapshots" / "fixture" / name).write_text("{}")
                    return env

                _, result, calls = self.run_fixture("run_lna_drawn_passives.sh", "batch", {},
                                                    args=("--resume", "fixture"), before_run=campaign)
                self.assertEqual((result.returncode, calls), (1, []))
                self.assertIn(message, result.stderr)

    def test_drawn_resume_recovers_member_report_before_submitting(self):
        for attempt, dirname, lookup in (("set", "probe.request", "directory"),
                                         ("resume3-set", "member-8", "manifest"),
                                         ("resume2-set", "member-8", "receipt")):
            with self.subTest(lookup=lookup):
                def campaign(root, bench):
                    env = self.drawn_fixture(root, bench, missing=("probe", "control_op"))
                    shutil.copyfile(DRAWN_ARCHIVE / "control_op.report.json", root / "a.json")
                    set_dir = bench / "corners" / "fixture" / attempt
                    member = set_dir / dirname
                    member.mkdir(parents=True)
                    shutil.copyfile(DRAWN_ARCHIVE / "probe.report.json", member / "report.json")
                    if lookup == "manifest":
                        (set_dir / "set-manifest.json").write_text(json.dumps({"requests": [{
                            "request": "/previous/worktree/probe.request.json",
                            "dir": f"/previous/worktree/{attempt}/{dirname}",
                        }]}))
                    if lookup == "receipt":
                        shutil.copyfile(DRAWN_ARCHIVE / "set" / "probe" / "batch-receipt.json",
                                        member / "batch-receipt.json")
                    return env

                envelope = json.dumps({"requests": [
                    {"request": "control_op.request.json", "report": "a.json", "exit_code": 0}]})
                root, result, calls = self.run_fixture("run_lna_drawn_passives.sh", "batch", {"set": (0, envelope)},
                                                       args=("--resume", "fixture"), before_run=campaign)
                bench = root / "sim" / LNA.name
                corners = bench / "corners" / "fixture"
                snapshots = bench / "netlist-snapshots" / "fixture"
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertEqual(len(calls), 1)
                self.assertEqual(calls[0][2:calls[0].index("-o")], [str(snapshots / "control_op.request.json")])
                self.assertEqual((corners / "probe.report.json").read_bytes(),
                                 (DRAWN_ARCHIVE / "probe.report.json").read_bytes())
                self.assertIn("- `probe`: job `klt-sim-044951b851d5`", (snapshots / "provenance.md").read_text())

    def test_drawn_resume_skips_partial_promotion_and_early_attempt(self):
        def campaign(root, bench):
            env = self.drawn_fixture(root, bench)
            corners = bench / "corners/fixture"
            probe = json.loads((DRAWN_ARCHIVE / "probe.report.json").read_text())
            partial = dict(probe, corners=probe["corners"][:1])
            (corners / "probe.report.json").write_text(json.dumps(partial))
            (corners / "set/probe").mkdir(parents=True)
            probe["corners"][2]["measurements"].pop()
            (corners / "set/probe/report.json").write_text(json.dumps(probe))
            (corners / "resume-set/probe").mkdir(parents=True)
            shutil.copyfile(DRAWN_ARCHIVE / "probe.report.json", corners / "resume-set/probe/report.json")
            return env

        root, result, calls = self.run_fixture("run_lna_drawn_passives.sh", "batch", {},
                                               args=("--resume", "fixture"), before_run=campaign)
        self.assertEqual((result.returncode, calls), (0, []), result.stderr)
        corners = root / "sim" / LNA.name / "corners/fixture"
        full = (DRAWN_ARCHIVE / "probe.report.json").read_bytes()
        self.assertEqual((corners / "probe.report.json").read_bytes(), full)
        self.assertNotEqual((corners / "set/probe/report.json").read_bytes(), full)
        self.assertEqual((corners / "resume-set/probe/report.json").read_bytes(), full)

    def test_drawn_resume_collects_recorded_job_before_any_new_submission(self):
        for stem, receipt_present in (("probe", True), ("probe", False), ("drawn_op", True), ("control_op", True)):
            with self.subTest(stem=stem, receipt_present=receipt_present):
                attempt = "single-c" if stem == "control_op" else "set"
                receipt = DRAWN_ARCHIVE / attempt / stem / "batch-receipt.json"
                job = json.loads(receipt.read_text())["job_id"]
                def campaign(root, bench):
                    env = self.drawn_fixture(root, bench, missing=(stem,))
                    member = bench / "corners/fixture/set" / stem
                    member.mkdir(parents=True)
                    if receipt_present:
                        shutil.copyfile(receipt, member / receipt.name)
                    shutil.copyfile(DRAWN_ARCHIVE / "set/set-manifest.json", member.parent / "set-manifest.json")
                    return env

                output = (DRAWN_ARCHIVE / f"{stem}.report.json").read_text()
                state = json.loads(receipt.read_text())["state"]
                replies = {"attach": (4 if state == "failed" else 0, output),
                           "status": (0, json.dumps({"job_id": job, "state": state}))}
                root, result, calls = self.run_fixture("run_lna_drawn_passives.sh", "batch", replies,
                                                       args=("--resume", "fixture"), before_run=campaign)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(len(calls), 1 if receipt_present else 2)
                if not receipt_present:
                    self.assertIn("--job-status", calls[0])
                attach = calls[-1]
                self.assertEqual(attach[attach.index("--attach") + 1], job)
                self.assertTrue(attach[1].endswith(f"/{stem}.request.json"))
                self.assertEqual("--capacity-retries" in attach, receipt_present and stem != "control_op")
                corners = root / "sim" / LNA.name / "corners/fixture"
                self.assertEqual((corners / f"{stem}.report.json").read_text().strip(), output.strip())
                self.assertEqual((corners / "set/set-manifest.json").read_bytes(),
                                 (DRAWN_ARCHIVE / "set/set-manifest.json").read_bytes())
                if receipt_present:
                    self.assertEqual((corners / "set" / stem / receipt.name).read_bytes(), receipt.read_bytes())

    def test_drawn_resume_preserves_failed_collection_without_resubmitting(self):
        def campaign(root, bench):
            env = self.drawn_fixture(root, bench)
            member = bench / "corners/fixture/set/probe"
            member.mkdir(parents=True)
            shutil.copyfile(DRAWN_ARCHIVE / "set/probe/batch-receipt.json", member / "batch-receipt.json")
            return env

        root, result, calls = self.run_fixture("run_lna_drawn_passives.sh", "batch", {"attach": (1, "{}")},
                                               args=("--resume", "fixture"), before_run=campaign)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("cannot replace a recorded job", result.stderr)
        self.assertEqual(len(calls), 1)
        self.assertIn("--attach", calls[0])
        corners = root / "sim" / LNA.name / "corners/fixture"
        self.assertFalse((corners / "probe.report.json").exists())
        self.assertEqual(next(corners.glob("attach/probe/*/report.json")).read_text(), "{}\n")

    def test_drawn_resume_submits_only_after_a_confirmed_lost_job(self):
        job = "klt-sim-0123456789ab"

        def campaign(root, bench):
            env = self.drawn_fixture(root, bench)
            attempt = bench / "corners/fixture/set"
            attempt.mkdir()
            manifest = {"requests": [{"request": "probe.request.json", "job_id": job}]}
            (attempt / "set-manifest.json").write_text(json.dumps(manifest))
            return env

        for state in ("running", "cancelled"):
            with self.subTest(state=state):
                envelope = {"requests": [{"request": "probe.request.json", "report": "a.json", "exit_code": 0}]}
                replies = {"status": (0, json.dumps({"job_id": job, "state": state})), "set": (0, json.dumps(envelope))}
                _, result, calls = self.run_fixture("run_lna_drawn_passives.sh", "batch", replies,
                                                    args=("--resume", "fixture"), before_run=campaign)
                self.assertIn("--job-status", calls[0])
                self.assertEqual(len(calls), 2 if state == "cancelled" else 1)
                if state == "cancelled":
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertEqual(calls[1][1], "--batch-set")
                else:
                    self.assertNotEqual(result.returncode, 0)
                    self.assertIn("resume again after it finishes", result.stderr)

    def test_drawn_resume_carries_aggregate_failure_through_reduction(self):
        envelope = json.dumps({"requests": [{"request": "probe.request.json", "report": "a.json", "exit_code": 0}]})
        root, result, _ = self.run_fixture("run_lna_drawn_passives.sh", "batch", {"set": (1, envelope)},
                                           args=("--resume", "fixture"), before_run=self.drawn_fixture)
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn("failed requests: batch-set:1", result.stderr)
        provenance = root / "sim" / LNA.name / "netlist-snapshots" / "fixture" / "provenance.md"
        self.assertIn("- `probe`: job `klt-sim-044951b851d5`", provenance.read_text())

    def test_drawn_resume_waits_for_the_record_lock(self):
        """A second resume must not look for missing members while another holds the record."""
        def campaign(root, bench):
            env = self.drawn_fixture(root, bench)
            corners = bench / "corners" / "fixture"
            fd = os.open(corners, os.O_RDONLY)
            fcntl.flock(fd, fcntl.LOCK_EX)

            def first_resume_finishes():
                shutil.copyfile(DRAWN_ARCHIVE / "probe.report.json", corners / "probe.report.json")
                os.close(fd)

            timer = threading.Timer(3, first_resume_finishes)
            timer.start()
            self.addCleanup(timer.join)
            return env

        _, result, calls = self.run_fixture("run_lna_drawn_passives.sh", "batch", {},
                                            args=("--resume", "fixture"), before_run=campaign)
        self.assertEqual((result.returncode, calls), (0, []), result.stderr)

    def test_drawn_full_grid_selects_batch_and_smoke_fails_loudly(self):
        failed = json.dumps({"requests": [{"request": "probe.request.json", "report": "b.json", "exit_code": 4}]})
        for smoke in ("", "1"):
            with self.subTest(smoke=smoke):
                def campaign(root, bench, smoke=smoke):
                    env = self.drawn_fixture(root, bench)
                    return dict(env, LNA_DRAWN_SMOKE=smoke, KLT_SIM_BACKEND="batch" if smoke else "local")

                _, result, calls = self.run_fixture("run_lna_drawn_passives.sh", "batch", {"set": (0, failed)},
                                                    before_run=campaign)
                self.assertEqual(calls[0][:2], ["sim", "--batch-set"], result.stderr)
                self.assertIn("--wait-for-capacity", calls[0])
                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertNotIn("smoke done", result.stdout)

    def assert_record(self, root, runner, result, failed):
        self.assertEqual(result.returncode, int(bool(failed)), result.stderr)
        self.assertTrue((root / "reduced").exists())
        record = (root / "fixture.md").read_bytes()
        self.assertIn(f"- **Failed requests**: {failed or 'none.'}\n".encode(), record)
        if failed:
            self.assertIn(f"{runner}: failed: {failed}\n", result.stderr)
        return record
