"""I/O and synthesis counts when replaying the committed matching-study records."""
import builtins
import io
import json
import shutil
import sys
import tempfile
import unittest
from collections import Counter
from contextlib import contextmanager
from pathlib import Path
from unittest import mock

EXP = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(EXP))
import feed_study as fs  # noqa: E402
import le_study as ls  # noqa: E402
import matching_solver as ms  # noqa: E402
import q_study as qs  # noqa: E402

HIST = EXP / "corners" / "20261010-201010-6aca84c"
SENS_RID = "20261010-213251-3ccb391"
Q_RID = "20261011-164702-455c67d"


class ReducerReuse(unittest.TestCase):
    @contextmanager
    def single_reads(self, paths):
        """Count actual reads of the specified inputs through open() or pathlib."""
        expected = set(paths)
        self.assertTrue(expected)
        counts = Counter()
        real_open = open

        def track(path, mode="r", *args, **kwargs):
            if "r" in mode and isinstance(path, (str, Path)) and Path(path) in expected:
                counts[Path(path)] += 1
            return real_open(path, mode, *args, **kwargs)

        with mock.patch.object(builtins, "open", track), mock.patch.object(io, "open", track):
            yield
        for path in sorted(expected):
            self.assertEqual(counts[path], 1, str(path))

    def test_characterization_logs(self):
        with self.single_reads([HIST / "char.log", HIST / "char_feed.log"]):
            ms.load_char(HIST)

    def test_sensitivity_baseline_and_candidate_inputs(self):
        doc = json.loads((EXP / "netlist-snapshots" / SENS_RID / "candidates.json").read_text())
        corners = EXP / "corners" / SENS_RID
        paths = {directory / f"{entry[key]}.{suffix}"
                 for entry in doc["candidates"] if not entry.get("infeasible")
                 for directory, key in ((corners, "stem"), (HIST, "base_stem"))
                 for suffix in ("log", "inband.dat", "stab.dat", "nf290.dat")}
        with self.single_reads(paths):
            _, problems = ms.sensitivity_rows(doc, corners, HIST)
            self.assertEqual(problems, [])

    def test_feed_scan_logs(self):
        with self.single_reads(ls.PRIOR_CORNERS.glob("scan_*.log")):
            _, problems = fs.reduce_scan(ls.PRIOR_CORNERS, ls.prior_feed_plan(), 21)
            self.assertEqual(problems, [])

    def test_bad_sensitivity_baseline_reports_each_affected_candidate(self):
        doc = json.loads((EXP / "netlist-snapshots" / SENS_RID / "candidates.json").read_text())
        stem = doc["candidates"][0]["base_stem"]
        doc["candidates"] = [e for e in doc["candidates"] if e["base_stem"] == stem]
        with tempfile.TemporaryDirectory() as td:
            bad = Path(td, f"{stem}.inband.dat")
            bad.write_text("")
            with self.single_reads([bad]):
                rows, problems = ms.sensitivity_rows(doc, EXP / "corners" / SENS_RID, Path(td))
            self.assertEqual(rows, [])
            self.assertEqual(problems, [
                f"{e['candidate']}/{e['qcase']}/rdc{e['xout_rdc_ohm']:g}: {bad}: empty"
                for e in doc["candidates"]])

    def test_feed_match_logs(self):
        with tempfile.TemporaryDirectory() as td:
            corners = Path(td, "corners")
            shutil.copytree(ls.PRIOR_CORNERS, corners)
            with self.single_reads(corners.glob("match_*.log")):
                self.assertEqual(fs.main(["match-reduce", "--snapdir", str(ls.PRIOR_SNAP),
                                          "--corners", str(corners), "--csv", f"{td}/m.csv",
                                          "--markdown", f"{td}/m.md"]), 0)

    def test_le_point_and_bracket_logs(self):
        corners, snap = qs.RETAINED_CORNERS, qs.RETAINED_SNAP
        with self.single_reads([*corners.glob("verify_*.log"), *corners.glob("bracket_*.log")]):
            doc, points, audit = ls.collect(snap, corners)
            ls.bracket_results(snap, corners, points, audit, doc["nf_npts"])

    def test_qmap_retained_inputs_and_solves(self):
        paths = [qs.RETAINED_SNAP / "le_match_plan.json", qs.RETAINED_SNAP / "le_plan.json"]
        for arm in qs.ARMS:
            paths.extend((qs.RETAINED_CORNERS / "charset" / qs.point_id(arm)).glob("char*"))
        with tempfile.TemporaryDirectory() as td, self.single_reads(paths):
            with mock.patch.object(qs, "synth_input", wraps=qs.synth_input) as solve:
                self.assertEqual(qs.main(["qmap", "--snapdir", td, "--outdir", td,
                                          "--models-lib", "/m/hbt", "--mos-lib", "/m/mos",
                                          "--cap-lib", "/m/cap", "--osdi-dir", "/o"]), 0)
            self.assertEqual(solve.call_count, len(qs.ARMS) * len(qs.Q_IN_CASES))
            # The two retained arms have distinct midband input impedances.
            calls = [(rows[ms.MID]["zin"], q) for (rows, q), _ in solve.call_args_list]
            impedances = {zin for zin, _ in calls}
            self.assertEqual(len(impedances), len(qs.ARMS))
            self.assertCountEqual(calls, [(zin, q) for zin in impedances for _, q in qs.Q_IN_CASES])

    def test_q_reduction_logs(self):
        corners = EXP / "corners" / Q_RID
        logs = [*corners.glob("charset/*/char.log"), *corners.glob("verify_bound_*.log"),
                corners / "verify_ctl_em5_cmim_le0p60.log",
                qs.RETAINED_CORNERS / "charset" / qs.point_id("ideal_choke") / "char.log"]
        with tempfile.TemporaryDirectory() as td, self.single_reads(logs):
            self.assertEqual(qs.main(["reduce", "--snapdir", str(EXP / "netlist-snapshots" / Q_RID),
                                      "--corners", str(corners), "--isolation-csv", f"{td}/iso.csv",
                                      "--map-csv", f"{td}/map.csv", "--markdown", f"{td}/q.md",
                                      "--recommendation-json", f"{td}/rec.json"]), 0)
