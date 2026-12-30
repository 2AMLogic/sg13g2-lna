"""Offline tests for reduce_core_envelope_campaign.py.

All report data comes from tests/synthetic_reports.py: INVENTED numbers, labeled
synthetic, never evidence.
"""
import contextlib
import csv
import importlib.util
import io
import json
import math
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
EXP = HERE.parent
sys.path.insert(0, str(HERE))
import synthetic_reports as syn  # noqa: E402

_spec = importlib.util.spec_from_file_location("reduce_cec", EXP / "reduce_core_envelope_campaign.py")
R = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(R)
C = R.CAMP


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.snap = C.generate("t", "campaign", self.root)
        self.cd = self.root / "corners"
        self.out = self.root / "out"

    def tearDown(self):
        self.tmp.cleanup()

    def build(self, override=None, **kw):
        syn.write_reports(self.snap, self.cd, override=override, **kw)

    def reduce(self, **kw):
        err = io.StringIO()
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
            rc = R.run(self.snap, self.cd, self.out, **kw)
        self.err = err.getvalue()
        return rc

    def summary(self):
        return json.loads((self.out / "t-summary.json").read_text())

    def cells(self):
        with open(self.out / "t-cells.csv") as f:
            return list(csv.DictReader(f))


class BiasClassification(unittest.TestCase):
    def op(self, **kw):
        d = {"ic1": 3.5e-3, "ic2": 3.5e-3, "vbe1": 0.77, "vbe2": 0.77, "vbc1": -0.1, "vbc2": -0.1,
             "vce1": 0.87, "vce2": 0.87}
        d.update(kw)
        return d

    def test_forward_active(self):
        c = R.classify_bias(self.op())
        self.assertEqual((c["class"], c["valid"]), ("forward_active", True))

    def test_each_failure_class(self):
        cases = {
            "marginal": dict(vbc2=0.4),
            "saturated": dict(vbc1=0.65, vce1=0.1),
            "cutoff": dict(ic2=0.0),
            "reverse": dict(vce2=-0.1),
            "nonfinite": dict(vbe1=float("nan")),
        }
        for want, kw in cases.items():
            c = R.classify_bias(self.op(**kw))
            self.assertEqual(c["class"], want, kw)
            self.assertFalse(c["valid"])

    def test_either_hbt_decides(self):
        self.assertEqual(R.classify_bias(self.op(vbc2=0.7))["class2"], "saturated")
        self.assertEqual(R.classify_bias(self.op(vbc2=0.7))["class1"], "forward_active")

    def test_missing_and_model_box_flag(self):
        self.assertEqual(R.classify_bias({})["class"], "missing")
        self.assertEqual(R.classify_bias(self.op(vce1=0.3))["vce_box_flag"], "vce1")
        self.assertEqual(R.classify_bias(self.op())["vce_box_flag"], "")


class CompleteCampaign(Base):
    def test_complete_synthetic_reduces_and_is_stamped(self):
        self.build()
        self.assertEqual(self.reduce(client_version="klt 0.7.0"), 0, self.err)
        s = self.summary()
        self.assertTrue(s["complete"])
        self.assertTrue(s["synthetic_fixture"])
        md = (self.out / "t-summary.md").read_text()
        self.assertIn("SYNTHETIC FIXTURE OUTPUT -- NOT EVIDENCE", md)
        g = s["cases"]["grid__s_fixi_a80__ideal"]
        self.assertEqual(g["n_expected"], 45)
        self.assertEqual(g["n_nf290_pass"], 45)
        self.assertIn("45/45", g["claim"])
        self.assertEqual(g["emitter_units"], 80)
        self.assertEqual(s["cases"]["grid__s_ctrl_a8__ideal"]["emitter_units"], 8)
        self.assertAlmostEqual(g["emitter_area_um2"], 80 * 0.1152)
        self.assertEqual(len(self.cells()), 2 * 5 * 45 + 2 * 7 * 3)

    def test_measured_columns(self):
        self.build()
        self.reduce()
        row = next(r for r in self.cells() if r["case"] == "grid__s_ctrl_a8__ideal"
                   and r["corner_label"] == "typ" and r["temp_c"] == "27" and r["vdd_v"] == "1.8")
        want = 10 * math.log10(1 + (10 ** 0.1 - 1) * (27 + 273.15) / 290.0)
        self.assertAlmostEqual(float(row["nfmin290_db_worst"]), want, places=6)
        self.assertAlmostEqual(float(row["nf290_db_worst"]), 1.2)           # distinct quantity
        self.assertNotAlmostEqual(float(row["nf290_db_worst"]), float(row["nfmin290_db_worst"]), places=2)
        self.assertAlmostEqual(float(row["pdc_mw"]), 7.0)
        self.assertAlmostEqual(float(row["nf_margin_db"]), 0.3)
        self.assertAlmostEqual(float(row["gain_margin_db"]), 1.0)
        self.assertAlmostEqual(float(row["pdc_margin_mw"]), 3.0)
        self.assertEqual(row["bias_class"], "forward_active")

    def test_nf_failures_counted_and_hot_gap(self):
        def ov(stem, case, an, cell, vals):
            if an == "noise" and case == "grid__s_fixi_a80__ideal" and cell[1] == 125:
                vals["nf290_db_worst"] = 1.62 if cell[0] == "wcs" else 1.3
                for i in range(11):
                    vals[f"nf290_db_f{i:02d}"] = vals["nf290_db_worst"] if i == 0 else 1.0
        self.build(override=ov)
        self.assertEqual(self.reduce(), 0)
        g = self.summary()["cases"]["grid__s_fixi_a80__ideal"]
        self.assertEqual(g["n_nf290_pass"], 45 - 3)  # wcs at 125 C, three supplies
        self.assertAlmostEqual(g["worst_hot_gap_nf290_db"], 0.12)
        self.assertEqual(g["worst_hot_gap_nf290_cell"], "wcs/125C/1.62V")
        self.assertAlmostEqual(g["worst_nf290_db_worst"], 1.62)
        self.assertEqual(g["hot_cells_expected"], 15)
        self.assertEqual(g["hot_cells_counted_nf290"], 15)
        self.assertEqual(g["hot_cells_counted_nfmin290"], 15)
        self.assertNotIn("worst_hot_gap_db", g)  # ambiguous unqualified name is gone

    def test_hot_gap_uses_all_15_hot_cells_not_the_3_split_cells(self):
        # Only sf/125/1.98 fails, and it is NOT one of the 3 divider-sweep cells.
        self.assertNotIn(("sf", 125, 1.98), [tuple(c) for c in C.HOT_CELLS])

        def ov(stem, case, an, cell, vals):
            if case != "grid__s_fixi_a80__ideal" or tuple(cell) != ("sf", 125, 1.98):
                return
            if an == "noise":
                vals["nf290_db_worst"] = 1.71
                vals["nf290_db_f00"] = 1.71
        self.build(override=ov)
        self.assertEqual(self.reduce(), 0, self.err)
        g = self.summary()["cases"]["grid__s_fixi_a80__ideal"]
        self.assertEqual(g["n_nf290_pass"], 44)
        self.assertAlmostEqual(g["worst_hot_gap_nf290_db"], 0.21)
        self.assertEqual(g["worst_hot_gap_nf290_cell"], "sf/125C/1.98V")
        self.assertEqual(g["hot_cells_counted_nf290"], 15)
        md = (self.out / "t-summary.md").read_text()
        self.assertIn("sf/125C/1.98V", md)
        self.assertIn("15/15 hot cells counted", md)

    def test_hot_gap_nfmin290_reported_separately(self):
        # NFmin worst hot cell (wcs/125/1.98, not a split cell) differs from the
        # 50 Ohm-source NF worst hot cell (fs/125/1.62): the two are not conflated.
        def ov(stem, case, an, cell, vals):
            if case != "grid__s_fixi_a80__ideal":
                return
            if an == "sp_band" and tuple(cell) == ("wcs", 125, 1.98):
                vals["nfmin_sp_db_worst"] = 1.9
            if an == "noise" and tuple(cell) == ("fs", 125, 1.62):
                vals["nf290_db_worst"] = 1.6
                vals["nf290_db_f00"] = 1.6
        self.build(override=ov)
        self.assertEqual(self.reduce(), 0, self.err)
        g = self.summary()["cases"]["grid__s_fixi_a80__ideal"]
        self.assertEqual(g["worst_hot_gap_nf290_cell"], "fs/125C/1.62V")
        self.assertAlmostEqual(g["worst_hot_gap_nf290_db"], 0.1)
        self.assertEqual(g["worst_hot_gap_nfmin290_cell"], "wcs/125C/1.98V")
        want = R.nf_reref(1.9, 125 + 273.15, 290.0) - 1.5
        self.assertAlmostEqual(g["worst_hot_gap_nfmin290_db"], want)

    def test_hot_gap_excludes_invalid_bias_and_reports_count(self):
        def ov(stem, case, an, cell, vals):
            if case == "grid__s_fixi_a80__ideal" and tuple(cell) == ("sf", 125, 1.62):
                if an == "op":
                    vals.update(ic2=0.0)
                if an == "noise":
                    vals["nf290_db_worst"] = 2.5
                    vals["nf290_db_f00"] = 2.5
        self.build(override=ov)
        self.assertEqual(self.reduce(), 0, self.err)
        g = self.summary()["cases"]["grid__s_fixi_a80__ideal"]
        self.assertEqual(g["hot_cells_counted_nf290"], 14)
        self.assertEqual(g["hot_cells_expected"], 15)
        self.assertNotEqual(g["worst_hot_gap_nf290_cell"], "sf/125C/1.62V")

    def test_split_dnf_against_same_cell_baseline(self):
        def ov(stem, case, an, cell, vals):
            if an == "noise" and case.startswith("split__s_fixi_a80__dp2"):
                vals["nf290_db_worst"] = 1.25
                vals["nf290_db_f00"] = 1.25
        self.build(override=ov)
        self.reduce()
        with open(self.out / "t-split.csv") as f:
            rows = list(csv.DictReader(f))
        self.assertEqual(len(rows), 2 * 7 * 3)
        dp2 = [r for r in rows if r["sizing"] == "s_fixi_a80" and r["divider"] == "dp2"]
        self.assertEqual(len(dp2), 3)
        for r in dp2:
            self.assertAlmostEqual(float(r["d_nf290_db_vs_d0"]), 0.05)
        d0 = [r for r in rows if r["divider"] == "d0"]
        self.assertTrue(all(abs(float(r["d_nf290_db_vs_d0"])) < 1e-12 for r in d0))

    def test_invalid_bias_point_retained_flagged_not_passed(self):
        def ov(stem, case, an, cell, vals):
            if an == "op" and case == "split__s_fixi_a80__dp3" and cell[0] == "bcs":
                vals.update(vbc2=0.7, vce2=0.05)  # Q2 into saturation: raised vb2 / low supply
        self.build(override=ov)
        self.assertEqual(self.reduce(), 0)  # coverage complete; bias invalid is a flag
        with open(self.out / "t-split.csv") as f:
            rows = list(csv.DictReader(f))
        bad = [r for r in rows if r["bias_class"] != "forward_active"]
        self.assertEqual(len(bad), 1)
        self.assertEqual(bad[0]["bias_class2"], "saturated")
        self.assertEqual(bad[0]["counts_for_pass"], "False")
        self.assertIn("INVALID BIAS POINT", (self.out / "t-summary.md").read_text())

    def test_invalid_bias_in_grid_excluded_from_pass_count(self):
        def ov(stem, case, an, cell, vals):
            if an == "op" and case == "grid__s_fixi_a80__ideal" and cell == ("sf", -40, 1.62):
                vals.update(ic2=0.0)
        self.build(override=ov)
        self.reduce()
        g = self.summary()["cases"]["grid__s_fixi_a80__ideal"]
        self.assertEqual(g["n_bias_invalid"], 1)
        self.assertEqual(g["n_nf290_pass"], 44)

    def test_outputs_append_only_and_refuse_records(self):
        self.build()
        self.assertEqual(self.reduce(), 0)
        self.assertEqual(self.reduce(), 2)
        self.assertIn("append-only", self.err)
        self.out = EXP / "records" / "__never_written__"
        try:
            self.assertEqual(self.reduce(), 2)
            self.assertIn("synthetic-fixture", self.err)
            self.assertFalse(self.out.exists())
        finally:
            if self.out.exists():
                import shutil
                shutil.rmtree(self.out)


class Rejections(Base):
    def kinds(self):
        return {(i["kind"], i["analysis"]) for i in self.summary()["issues"]}

    def incomplete(self, override=None):
        self.build(override=override)
        rc = self.reduce()
        self.assertEqual(rc, 2, self.err)
        s = self.summary()
        self.assertFalse(s["complete"])
        self.assertIn("COVERAGE INCOMPLETE", (self.out / "t-summary.md").read_text())
        return s

    def test_missing_report(self):
        self.build()
        (self.cd / "grid__s_fixi_a80__ideal__noise.report.json").unlink()
        self.assertEqual(self.reduce(), 2)
        self.assertIn(("missing_report", "noise"), self.kinds())
        c = self.summary()["cases"]["grid__s_fixi_a80__ideal"]
        self.assertIn("INCOMPLETE", c["claim"])
        self.assertNotIn("/45 cells with", c["claim"])

    def test_missing_cell(self):
        self.build()
        p = self.cd / "grid__s_ctrl_a8__ideal__op.report.json"
        d = json.loads(p.read_text())
        d["corners"].pop()
        p.write_text(json.dumps(d))
        self.assertEqual(self.reduce(), 2)
        self.assertIn(("missing_cell", "op"), self.kinds())
        self.assertEqual(self.summary()["cases"]["grid__s_ctrl_a8__ideal"]["n_complete"], 44)

    def test_error_status_cell(self):
        self.build()
        p = self.cd / "grid__s_ctrl_a8__ideal__sp_stab.report.json"
        d = json.loads(p.read_text())
        d["corners"][3]["status"] = "error"
        d["corners"][4]["error"] = "ngspice crashed"
        p.write_text(json.dumps(d))
        self.assertEqual(self.reduce(), 2)
        self.assertEqual(sum(1 for i in self.summary()["issues"] if i["kind"] == "failed_cell"), 2)

    def test_nonfinite_and_null_and_absent_measurement(self):
        def ov(stem, case, an, cell, vals):
            if case == "grid__s_ctrl_a8__ideal" and an == "op" and cell == ("typ", 27, 1.8):
                vals["ic1"] = float("inf")
                vals["pdc"] = None
                del vals["vce2"]
        self.incomplete(ov)
        k = {i["kind"] for i in self.summary()["issues"]}
        self.assertTrue({"non_finite_value", "missing_measurement"} <= k)

    def test_duplicate_and_unexpected_cell(self):
        self.build()
        p = self.cd / "grid__s_ctrl_a8__ideal__op.report.json"
        d = json.loads(p.read_text())
        d["corners"].append(dict(d["corners"][0]))
        d["corners"].append({**d["corners"][0], "temperature_c": 85})
        p.write_text(json.dumps(d))
        self.assertEqual(self.reduce(), 2)
        k = {i["kind"] for i in self.summary()["issues"]}
        self.assertTrue({"duplicate_cell", "unexpected_cell"} <= k)

    def test_runner_client_version_mismatch(self):
        self.build(runner="0.6.0")
        self.assertEqual(self.reduce(client_version="klt 0.7.0"), 2)
        self.assertIn("version_mismatch", {i["kind"] for i in self.summary()["issues"]})

    def envelope_defect(self, mutate):
        self.build()
        p = self.cd / "grid__s_ctrl_a8__ideal__op.report.json"
        d = json.loads(p.read_text())
        mutate(d)
        p.write_text(json.dumps(d))
        self.assertEqual(self.reduce(client_version="klt 0.7.0"), 2, self.err)
        return {(i["kind"], i["detail"]) for i in self.summary()["issues"]}

    def test_malformed_environment_is_an_issue_not_a_crash(self):
        k = self.envelope_defect(lambda d: d.update(environment="not-a-dict"))
        self.assertIn(("unreadable_report", "grid__s_ctrl_a8__ideal__op.report.json: 'environment' is not a dict"), k)

    def test_malformed_remote_is_an_issue_not_a_crash(self):
        k = self.envelope_defect(lambda d: d["environment"].update(remote="not-a-dict"))
        self.assertIn(("unreadable_report", "grid__s_ctrl_a8__ideal__op.report.json: 'remote' is not a dict"), k)

    def test_optional_metadata_distinguishes_null_from_omission(self):
        self.build()
        stem = "grid__s_ctrl_a8__ideal__op"
        path = self.cd / f"{stem}.report.json"
        report = json.loads(path.read_text())
        del report["environment"]
        for name, metadata, malformed in (
                ("absent-environment", {}, None),
                ("null-environment", {"environment": None}, "environment"),
                ("absent-remote", {"environment": {}}, None),
                ("null-remote", {"environment": {"remote": None}}, "remote")):
            with self.subTest(name=name):
                path.write_text(json.dumps({**report, **metadata}))
                self.out = self.root / name
                self.assertEqual(self.reduce(client_version="klt 0.7.0"), 2 if malformed else 0, self.err)
                summary = self.summary()
                self.assertEqual(summary["complete"], malformed is None)
                issues = [(i["kind"], i["stem"], i["detail"]) for i in summary["issues"]]
                self.assertEqual(issues, [("unreadable_report", stem, f"{path.name}: {malformed!r} is not a dict")]
                                 if malformed else [])

    def test_absent_runner_version_is_optional_but_invalid_values_are_mismatches(self):
        self.build()
        stem = "grid__s_ctrl_a8__ideal__op"
        path = self.cd / f"{stem}.report.json"
        report = json.loads(path.read_text())
        remote = report["environment"]["remote"]
        del remote["runner_klt_version"]
        path.write_text(json.dumps(report))
        self.assertEqual(self.reduce(client_version="klt 0.7.0"), 0, self.err)
        self.assertTrue(self.summary()["complete"])

        for index, value in enumerate((False, 0, [], {}, "", None, 123)):
            with self.subTest(runner_klt_version=value):
                remote["runner_klt_version"] = value
                path.write_text(json.dumps(report))
                self.out = self.root / f"invalid-{index}"
                self.assertEqual(self.reduce(client_version="klt 0.7.0"), 2, self.err)
                summary = self.summary()
                self.assertFalse(summary["complete"])
                self.assertEqual([(i["kind"], i["stem"], i["detail"]) for i in summary["issues"]],
                                 [("version_mismatch", stem, f"runner klt {value} != client klt klt 0.7.0")])

    def test_synthetic_flag_is_classified_identically_by_both_readers(self):
        gate = C.generate("g", "gate", self.root)
        cd = self.root / "gate-corners"
        syn.write_reports(gate, cd)
        for flag, synthetic in ((None, False), (False, False), (0, False), (True, True),
                                ("", True), ([], True), ({}, True), ("yes", True)):
            with self.subTest(synthetic_fixture=flag):
                for rep in cd.glob("*.report.json"):
                    d = json.loads(rep.read_text())
                    if flag is None:
                        d.pop("synthetic_fixture")
                    else:
                        d["synthetic_fixture"] = flag
                    rep.write_text(json.dumps(d))
                self.assertEqual(R.read_requests(gate, cd, None)[3], synthetic)
                self.assertEqual(C.verify_gate(gate, cd, "klt 0.7.0")["provenance"],
                                 "synthetic" if synthetic else "live")

    def test_unreadable_report(self):
        self.build()
        (self.cd / "grid__s_ctrl_a8__ideal__op.report.json").write_text("{not json")
        self.assertEqual(self.reduce(), 2)
        self.assertIn("unreadable_report", {i["kind"] for i in self.summary()["issues"]})

    def test_malformed_synthetic_report_cannot_publish_under_records(self):
        self.build()
        for path in self.cd.glob("*.report.json"):
            report = json.loads(path.read_text())
            del report["synthetic_fixture"]
            path.write_text(json.dumps(report))
        path = self.cd / "grid__s_ctrl_a8__ideal__op.report.json"
        report = json.loads(path.read_text())
        report["synthetic_fixture"] = True
        del report["corners"]

        with patch.object(R, "HERE", self.root):
            for name, fields in (("missing", {}), ("null", {"corners": None}), ("object", {"corners": {}})):
                with self.subTest(corners=name):
                    path.write_text(json.dumps({**report, **fields}))
                    self.out = self.root / "records" / name
                    self.out.mkdir(parents=True)
                    self.assertEqual(self.reduce(), 2, self.err)
                    self.assertEqual(list(self.out.iterdir()), [])
                    self.assertIn("refusing to write synthetic-fixture output", self.err)

    def test_tampered_snapshot(self):
        self.build()
        p = self.snap / "grid__s_ctrl_a8__ideal__op.request.json"
        p.write_text(p.read_text() + " ")
        self.assertEqual(self.reduce(), 2)
        self.assertIn("snapshot_drift", {i["kind"] for i in self.summary()["issues"]})


class ControlReplay(Base):
    def reference(self, bump=0.0):
        path = self.root / "ref.csv"
        cols = ["point_id", "corner_label", "temp_c", "vdd_v", "ic1_a", "pdc_w", "s11_db_worst",
                "s21_db_min", "nfmin_sp_db_at_band_lo", "nf290_db_worst"]
        with open(path, "w", newline="") as f:
            w = csv.writer(f)
            w.writerow(cols)
            for lab in C.LABELS:
                for t in C.TEMPS:
                    for v in C.VDDS:
                        w.writerow(["x", lab, t, f"{v:.2f}", 3.5e-3, 7.0e-3, -12.0, 16.0 * (1 + bump), 1.0, 1.2])
        return path

    def test_replay_matches(self):
        self.build()
        self.assertEqual(self.reduce(reference_csv=self.reference()), 0, self.err)
        self.assertIn("45 control cells compared", self.summary()["control_replay"])

    def test_drift_beyond_tolerance_fails(self):
        self.build()
        self.assertEqual(self.reduce(reference_csv=self.reference(bump=1e-5)), 3)
        self.assertTrue(self.summary()["control_drift"])
        self.assertEqual(R.REPLAY_REL_TOL, 1e-6)  # the existing parser's tolerance, not relaxed

    def test_tolerance_matches_existing_parser(self):
        # Assert the parser's tolerance VALUE, not a source spelling: since
        # #276 the parser is importable, so the constant the control-drift
        # gate actually compares against can be read directly.
        _s = importlib.util.spec_from_file_location(
            "parse_core_envelope", EXP / "parse_core_envelope.py")
        pce = importlib.util.module_from_spec(_s)
        _s.loader.exec_module(pce)
        self.assertEqual(pce.CONTROL_RTOL, 1e-6)
        self.assertEqual(pce.CONTROL_RTOL, R.REPLAY_REL_TOL)


class RuledReplayComparisonTests(unittest.TestCase):
    """Operator ruling on #58 (option a): stored precision + a stated op band."""

    def test_classification(self):
        c = R.classify_replay_value
        self.assertEqual(c(11.8455, 11.8455, "s21_db_min"), "within_tolerance")
        # same stored digits, difference above 1e-6 relative
        self.assertEqual(c(10.7522222, 10.7522, "s21_db_min"), "agrees_at_stored_precision")
        # op column: beyond stored digits but inside the band / outside it
        self.assertEqual(c(8.4430e-3 * 1.0003, 8.4430e-3, "pdc_w"), "op_convergence_band")
        self.assertEqual(c(8.4430e-3 * 1.001, 8.4430e-3, "pdc_w"), "drift")
        # RF column: one stored unit away is unresolved, two is drift; the op band never applies
        self.assertEqual(c(10.7523, 10.7522, "s21_db_min"), "unresolved")
        self.assertEqual(c(10.7524, 10.7522, "s21_db_min"), "drift")
        self.assertEqual(c(11.8455 * 1.0003, 11.8455, "s21_db_min"), "drift")

    def test_the_record_points_beside_each_unresolved_value_to_its_followup(self):
        u = {"column": "s21_db_min", "corner_label": "typ", "temp_c": -40.0, "vdd_v": 1.62,
             "replay_value": 11.0, "reference_value": 10.9999, "rel_diff": 1e-5, "stored_unit_abs": 1e-4,
             "followup": "single-cell re-run"}
        summary = {"record_id": "t", "set": "campaign", "complete": True, "control_comparison": {
            "op_band": R.OP_BAND_DERIVATION, "strict_tolerance_rel": 1e-6,
            "strict_baseline": {"note": "", "n_differences": 1}, "unresolved": [u],
            "op_band_ratified": R.OP_BAND_RATIFIED}}
        md = R.markdown(summary, {}, [], [], "note", False)
        self.assertIn("UNRESOLVED (1;", md)
        self.assertIn("s21_db_min at typ/-40 C/1.62 V: replay 11.0 vs reference 10.9999", md)
        self.assertIn("corners/t/rf-followup/", md)
        self.assertIn("changes none of them", md)

    def test_band_is_derived_not_blanket(self):
        d = R.OP_BAND_DERIVATION
        self.assertGreaterEqual(R.OP_CONVERGENCE_BAND_REL, d["sum_rel"])
        self.assertAlmostEqual(d["replay_deck_residual_rel_max"] + d["reference_residual_rel_max"],
                               d["sum_rel"], places=6)
        self.assertEqual(R.REPLAY_REL_TOL, 1e-6)  # strict tolerance unchanged
        self.assertEqual(set(R.OP_REFERENCE), {"pdc_w", "ic1_a"})
        self.assertEqual({t for _, t in R.REPLAY_COLUMNS}, set(R.REFERENCE_STORAGE))

    def test_ratification_record_matches_the_flag(self):
        d = R.OP_BAND_RATIFICATION
        self.assertEqual(d["ratified"], R.OP_BAND_RATIFIED)
        self.assertEqual(d["band_rel"], R.OP_CONVERGENCE_BAND_REL)
        if R.OP_BAND_RATIFIED:
            # A ratified band names the operator's recorded ruling and its scope.
            self.assertIn("issues/58#issuecomment-", d["ruling"])
            self.assertIn("2026-12-10", d["ruling"])
            self.assertEqual(d["scope"], "DC quantities only: ic1 and pdc of the milestone-B control replay")
        else:
            self.assertEqual(d["ruling"], "")   # nothing may cite a ruling that was not made


class PublicationHold(ControlReplay):
    """A reduction says whether the band its replay was judged under is
    ratified, and is held only while OP_BAND_RATIFIED is False."""

    def test_an_unratified_band_marks_the_reduction_held(self):
        self.build()
        with patch.object(R, "OP_BAND_RATIFIED", False):
            self.assertEqual(self.reduce(reference_csv=self.reference()), 0, self.err)
            self.assertFalse(self.summary()["control_comparison"]["op_band_ratified"])
        md = (self.out / "t-summary.md").read_text()
        self.assertIn("PUBLICATION HELD", md)
        self.assertIn("not operator-ratified", md)
        self.assertIn("NOT operator-ratified", md)

    def test_a_ratified_band_carries_no_hold(self):
        self.build()
        with patch.object(R, "OP_BAND_RATIFIED", True):
            self.assertEqual(self.reduce(reference_csv=self.reference()), 0, self.err)
            self.assertTrue(self.summary()["control_comparison"]["op_band_ratified"])
        md = (self.out / "t-summary.md").read_text()
        self.assertNotIn("PUBLICATION HELD", md)
        self.assertIn("ratified 2026-12-10, r35-q20", md)
        self.assertNotIn("rf-followup/", md)      # nothing is unresolved here: no pointer to a follow-up

    def test_without_a_reference_nothing_is_held_or_compared(self):
        self.build()
        self.assertEqual(self.reduce(), 0, self.err)
        self.assertIsNone(self.summary()["control_comparison"])
        self.assertNotIn("PUBLICATION HELD", (self.out / "t-summary.md").read_text())

    def test_band_status_exit_code_follows_the_flag(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = R.main(["--op-band-status"])
        self.assertEqual(rc, 0 if R.OP_BAND_RATIFIED else 1)
        self.assertEqual(json.loads(out.getvalue()), R.OP_BAND_RATIFICATION)
        with patch.object(R, "OP_BAND_RATIFIED", True), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(R.main(["--op-band-status"]), 0)


class ResumeListing(Base):
    """`--list-complete`: what the runner may skip when it resumes."""

    def unstamp(self):
        for path in self.cd.glob("*.report.json"):
            report = json.loads(path.read_text())
            del report["synthetic_fixture"]
            path.write_text(json.dumps(report))

    def listing(self):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            rc = R.main(["--list-complete", "--snapshot-dir", str(self.snap), "--corners-dir", str(self.cd),
                         "--client-version", "klt 0.7.0"])
        return rc, out.getvalue().split()

    def rewrite(self, stem, mutate):
        path = self.cd / f"{stem}.report.json"
        doc = json.loads(path.read_text())
        mutate(doc)
        path.write_text(json.dumps(doc))

    def test_every_collected_request_is_listed(self):
        self.build()
        self.unstamp()
        rc, stems = self.listing()
        self.assertEqual(rc, 0)
        self.assertEqual(len(stems), 82)

    def test_fixtures_are_never_collected_evidence(self):
        self.build()
        self.assertEqual(self.listing(), (0, []))

    def test_mixed_live_and_synthetic_reports_are_each_loaded_once(self):
        self.build()
        order = [r["stem"] for r in R.CAMP.load_manifest(self.snap)["requests"]]
        self.unstamp()
        fixture, absent = order[1], order[-2]
        self.rewrite(fixture, lambda d: d.update(synthetic_fixture=True))
        (self.cd / f"{absent}.report.json").unlink()
        with patch.object(R.CAMP, "load_report_envelope", wraps=R.CAMP.load_report_envelope) as load:
            rc, stems = self.listing()
        self.assertEqual(rc, 0)
        self.assertEqual(stems, [s for s in order if s not in (fixture, absent)])
        self.assertEqual([c.args[0].name for c in load.call_args_list],
                         [f"{s}.report.json" for s in order])

    def test_missing_failed_foreign_and_mismatched_reports_are_not_listed(self):
        self.build()
        self.unstamp()
        (self.cd / "grid__s_fixi_a80__ideal__noise.report.json").unlink()
        self.rewrite("grid__s_ctrl_a8__ideal__sp_stab", lambda d: d["corners"][3].update(status="error"))
        self.rewrite("grid__s_ctrl_a8__ideal__op", lambda d: d["environment"].update(netlist_sha256="0" * 64))
        self.rewrite("grid__s_ctrl_a8__ideal__sp_band",
                     lambda d: d["environment"]["remote"].update(runner_klt_version="0.6.0"))
        self.rewrite("grid__s_fixi_a80__le_q5__op", lambda d: d["corners"][0]["measurements"].pop(0))
        rc, stems = self.listing()
        self.assertEqual(rc, 0)
        self.assertEqual(len(stems), 77)
        for stem in ("grid__s_ctrl_a8__ideal__sp_stab", "grid__s_ctrl_a8__ideal__op",
                     "grid__s_ctrl_a8__ideal__sp_band", "grid__s_fixi_a80__ideal__noise",
                     "grid__s_fixi_a80__le_q5__op"):
            self.assertNotIn(stem, stems)
        self.assertIn("grid__s_ctrl_a8__ideal__noise", stems)

    def test_batch_identity_and_success_are_required_for_live_reports(self):
        self.build()
        self.unstamp()
        defects = {
            "grid__s_ctrl_a8__ideal__op": ("version_mismatch", lambda r: r.pop("runner_klt_version")),
            "grid__s_fixi_a80__ideal__noise": ("unsuccessful_batch", lambda r: r.update(state="failed", exit_code=1)),
            "grid__s_fixi_a80__ideal__op": ("unsuccessful_batch", lambda r: r.pop("state")),
            "grid__s_fixi_a80__ideal__sp_band": ("unsuccessful_batch", lambda r: r.pop("exit_code")),
            "grid__s_fixi_a80__ideal__sp_stab": ("unsuccessful_batch", lambda r: r.update(exit_code=False)),
            "grid__s_ctrl_a8__ideal__sp_band": ("version_mismatch", lambda r: r.update(runner_compatibility="mismatch")),
        }
        for stem, (_, mutate) in defects.items():
            self.rewrite(stem, lambda d: mutate(d["environment"]["remote"]))
        # Both integer and string zero are supported by the report reader.
        self.rewrite("grid__s_ctrl_a8__ideal__noise", lambda d: d["environment"]["remote"].update(exit_code=0))
        rc, stems = self.listing()
        self.assertEqual(rc, 0)
        self.assertEqual(len(stems), 82 - len(defects))
        self.assertTrue(set(stems).isdisjoint(defects))
        self.assertIn("grid__s_ctrl_a8__ideal__noise", stems)
        self.assertEqual(self.reduce(client_version="klt 0.7.0"), 2, self.err)
        summary = self.summary()
        self.assertFalse(summary["complete"])
        self.assertEqual({i["stem"]: i["kind"] for i in summary["issues"]},
                         {stem: kind for stem, (kind, _) in defects.items()})

    def test_live_reports_need_a_client_version_to_verify_runner_identity(self):
        self.build()
        self.unstamp()
        self.assertEqual(R.complete_requests(self.snap, self.cd), [])
        self.assertEqual(self.reduce(), 2, self.err)
        self.assertFalse(self.summary()["complete"])

    def test_needs_the_directories(self):
        out = io.StringIO()
        with contextlib.redirect_stderr(out), self.assertRaises(SystemExit) as cm:
            R.main(["--list-complete", "--snapshot-dir", str(self.snap)])
        self.assertEqual(cm.exception.code, 2)
        with contextlib.redirect_stderr(out), self.assertRaises(SystemExit) as cm:
            R.main([])
        self.assertEqual(cm.exception.code, 2)


if __name__ == "__main__":
    unittest.main()
