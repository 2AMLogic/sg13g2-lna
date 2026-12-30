"""Offline tests for attribute_control_drift.py.

All report data comes from tests/synthetic_reports.py or is built here: INVENTED
numbers, labeled synthetic, never evidence. The reference summaries these tests
write are invented too.
"""
import contextlib
import csv
import importlib.util
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
EXP = HERE.parent
sys.path.insert(0, str(HERE))
import synthetic_reports as syn  # noqa: E402

_spec = importlib.util.spec_from_file_location("acd", EXP / "attribute_control_drift.py")
A = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(A)
C, RED, LVC = A.CAMP, A.RED, A.LVC

# invented cells, one per purpose
CELL_REF = ("typ", 27.0, 1.8)      # agrees_at_stored_precision on a dB column
CELL_CONV = ("sf", 125.0, 1.8)     # op_convergence
CELL_RF = ("bcs", -40.0, 1.62)     # an RF column beyond the stored resolution
CELL_NOPROBE = ("fs", -40.0, 1.98)  # an op column beyond the stored digits, no probe
CELL_BELOW = ("wcs", -40.0, 1.98)  # below_probe_resolution
CONVERGED_PDC = 0.008442677675     # invented "converged" value for CELL_CONV


class Storage(unittest.TestCase):
    def test_reference_storage_functions(self):
        self.assertEqual(RED.REFERENCE_STORAGE["nfmin_sp_db_at_band_lo"](2.38165216), 2.3817)
        self.assertEqual(RED.REFERENCE_STORAGE["pdc_w"](0.0084859596), 0.00848596)
        self.assertEqual(RED.REFERENCE_STORAGE["ic1_a"](5.4304e-06), 5.4304e-06)
        self.assertEqual(RED.REFERENCE_STORAGE["nf290_db_worst"](2.65592142), 2.6559)
        self.assertEqual(RED.REFERENCE_STORAGE["nf290_db_worst"](2.65596), 2.6560)
        # ngspice prints 2.65585 first. Rounding the original value directly would give 2.6558.
        self.assertEqual(RED.REFERENCE_STORAGE["nf290_db_worst"](2.6558499), 2.6559)

    def test_every_compared_column_has_a_storage_rule(self):
        self.assertEqual({t for _, t in RED.REPLAY_COLUMNS}, set(RED.REFERENCE_STORAGE))
        self.assertEqual(set(RED.OP_REFERENCE), {"pdc_w", "ic1_a"})

    def test_stored_resolution(self):
        self.assertEqual(A.stored_resolution("s21_db_min", 11.8455), 5e-5)
        self.assertEqual(A.stored_resolution("pdc_w", 8.44268e-3), 5e-9)        # 6 significant digits
        self.assertEqual(A.stored_resolution("ic1_a", 0.00389844), 5e-9)
        self.assertEqual(A.stored_resolution("nf290_db_worst", 2.1456), 5e-5)   # 4 decimals of the print


class Converged(unittest.TestCase):
    """converged() on hand-built probe tables: probe[(solver, level)][cell][column]."""
    K = ("typ", 27.0, 1.8)

    def table(self, values):
        return {k: {self.K: {"pdc": v}} for k, v in values.items()}

    def test_tightest_concordant_level_wins(self):
        t = self.table({("sparse", "1e-8"): 7.0e-3, ("klu", "1e-8"): 7.00000001e-3,
                          ("sparse", "1e-6"): 7.000002e-3, ("klu", "1e-6"): 7.000004e-3})
        c = A.converged(t, "pdc", self.K)
        self.assertEqual((c["level"], c["solvers"]), ("1e-8", "sparse+klu"))
        self.assertAlmostEqual(c["value"], 7.000000005e-3)
        self.assertEqual(c["uncertainty"], 1e-8)  # the level's reltol floors it

    def test_disagreeing_tight_level_falls_back_to_the_looser_pair(self):
        t = self.table({("sparse", "1e-8"): 7.0e-3, ("klu", "1e-8"): 7.1e-3,   # 1.4e-2 apart > 100 x 1e-8
                          ("sparse", "1e-6"): 7.000002e-3, ("klu", "1e-6"): 7.000004e-3})
        c = A.converged(t, "pdc", self.K)
        self.assertEqual(c["level"], "1e-6")
        self.assertEqual(c["uncertainty"], 1e-6)

    def test_a_tighter_single_solver_widens_the_uncertainty(self):
        t = self.table({("klu", "1e-8"): 7.0e-3,                       # only KLU converged at 1e-8
                          ("sparse", "1e-6"): 7.00004e-3, ("klu", "1e-6"): 7.00006e-3})
        c = A.converged(t, "pdc", self.K)
        self.assertEqual((c["level"], c["solvers"]), ("1e-6", "sparse+klu"))
        self.assertAlmostEqual(c["value"], 7.00005e-3)
        self.assertAlmostEqual(c["spread"], 1e-5 / 7.00005)   # the two solvers, 1e-8 apart
        self.assertAlmostEqual(c["uncertainty"], 5e-5 / 7.00005)  # widened to cover the 1e-8 value

    def test_single_solver_only(self):
        t = self.table({("sparse", "1e-6"): 7.0e-3})
        c = A.converged(t, "pdc", self.K)
        self.assertEqual((c["level"], c["solvers"], c["spread"]), ("1e-6", "sparse", None))
        self.assertEqual(c["uncertainty"], 100 * 1e-6)
        self.assertEqual(A.converged(self.table({("klu", "1e-8"): 7.0e-3, ("klu", "1e-6"): 7.0e-3}),
                                     "pdc", self.K)["level"], "1e-8")  # tightest single

    def test_nothing_converged_or_nonfinite(self):
        self.assertIsNone(A.converged({}, "pdc", self.K))
        t = self.table({("sparse", "1e-8"): float("nan"), ("klu", "1e-8"): None, ("klu", "1e-6"): 0.0})
        self.assertIsNone(A.converged(t, "pdc", self.K))


class Classify(unittest.TestCase):
    K = ("sf", 125.0, 1.8)

    def conv(self, value=CONVERGED_PDC, level="1e-8", uncertainty=1e-8):
        return {"value": value, "level": level, "solvers": "sparse+klu", "spread": 6e-10,
                "uncertainty": uncertainty}

    def test_within_tolerance(self):
        e = A.classify(0.0084859596, 0.00848596, "pdc", "pdc_w", self.K, None)
        self.assertEqual(e["finding"], "within_tolerance")
        self.assertEqual(A.classify(2.0, 2.0, "nf290_db_3pt_worst", "nf290_db_worst", self.K, None)["finding"],
                         "within_tolerance")

    def test_agrees_at_stored_precision_on_each_storage_kind(self):
        for a, b, col, ref in ((2.38165216, 2.3817, "nfmin_sp_db_lo", "nfmin_sp_db_at_band_lo"),
                               (0.0039403049, 0.0039403, "ic1", "ic1_a"),
                               (2.65596, 2.6560, "nf290_db_3pt_worst", "nf290_db_worst")):
            e = A.classify(a, b, col, ref, self.K, None)
            self.assertEqual(e["finding"], "agrees_at_stored_precision", (col, e))
            self.assertGreater(e["rel_diff"], RED.REPLAY_REL_TOL)
            self.assertTrue(e["stored_resolution_abs"])

    def test_op_convergence_reports_both_distances(self):
        e = A.classify(0.00844583216, 0.00844268, "pdc", "pdc_w", self.K, self.conv())
        self.assertEqual(e["finding"], "op_convergence")
        self.assertAlmostEqual(e["replay_residual_rel"], 3.736e-4, places=6)
        self.assertAlmostEqual(e["reference_residual_rel"], 2.754e-7, places=9)
        self.assertEqual((e["probe_level"], e["probe_solvers"]), ("1e-8", "sparse+klu"))
        # the same kind of difference with the reference side carrying the residual
        e = A.classify(CONVERGED_PDC * (1 + 1e-7), 0.00844335, "pdc", "pdc_w", self.K, self.conv())
        self.assertEqual(e["finding"], "op_convergence")
        self.assertLess(e["replay_residual_rel"], 2e-7)
        self.assertGreater(e["reference_residual_rel"], 7.9e-5)

    def test_below_probe_resolution(self):
        c = 0.007475423
        e = A.classify(0.00747543, 0.00747540, "pdc", "pdc_w", self.K, self.conv(c, "1e-6", 2e-6))
        self.assertEqual(e["finding"], "below_probe_resolution")
        self.assertGreater(e["rel_diff"], RED.REPLAY_REL_TOL)
        self.assertIsNotNone(e["replay_residual_rel"])

    def test_unattributed_rfk_column_and_missing_probe(self):
        e = A.classify(11.8455785, 11.8455, "s21_db_min", "s21_db_min", self.K, self.conv())
        self.assertEqual(e["finding"], "unattributed")
        self.assertIn("RF/noise", e["note"])
        self.assertIsNone(e["probe_value"])
        e = A.classify(0.00844583216, 0.00844268, "pdc", "pdc_w", self.K, None)
        self.assertEqual(e["finding"], "unattributed")
        self.assertIn("no converged probe", e["note"])


class Run(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.snap = C.generate("ctl", "control", self.root)
        self.cd = self.root / "corners-ctl"
        self.out = self.root / "out"
        self.ref = self.root / "ref-summary.csv"
        self.psnap = C.generate("tight", "control-tight", self.root)
        self.pcd = self.root / "corners-tight"
        self.rows = {}

    def tearDown(self):
        self.tmp.cleanup()

    def replay_override(self, stem, case_id, analysis, cell, vals):
        self.rows.setdefault(cell, {}).update(vals)
        if cell == CELL_REF and analysis == "sp_band":
            vals["nfmin_sp_db_lo"] = 2.38165216
        if cell == CELL_RF and analysis == "sp_band":
            vals["s21_db_min"] = 12.1454768
        if cell == CELL_CONV and analysis == "op":
            vals["pdc"] = 0.00844583216
        if cell == CELL_NOPROBE and analysis == "op":
            vals["pdc"] = 0.00975701257
        if cell == CELL_BELOW and analysis == "op":
            vals["pdc"] = 0.00747543

    def probe_override(self, stem, case_id, analysis, cell, vals):
        if cell == CELL_CONV:
            vals["pdc"] = CONVERGED_PDC + (6e-10 if "klu" in stem else 0.0)
        if cell == CELL_BELOW:
            # the 1e-8 level disagrees between the solvers, the 1e-6 level agrees
            vals["pdc"] = ((7.2e-3 if "klu" in stem else 7.1e-3) if "r1e-8" in stem
                           else 0.007475423 + (1e-8 if "klu" in stem else 0.0))

    def build(self, with_probe=True):
        syn.write_reports(self.snap, self.cd, override=self.replay_override)
        # the invented reference: the replay's own values at the reference's storage resolution,
        # with the cells under test moved
        key = lambda cell: (cell[0], float(cell[1]), cell[2])
        with open(self.ref, "w", newline="") as fh:
            w = csv.writer(fh)
            w.writerow(["corner_label", "temp_c", "vdd_v", "s21_db_min", "s11_db_worst",
                        "nfmin_sp_db_at_band_lo", "nf290_db_worst", "pdc_w", "ic1_a"])
            for cell in C.grid_cells():
                v = self.rows[key(cell)]
                nf = max(v["nf290_db_lo"], v["nf290_db_mid"], v["nf290_db_hi"])
                row = [cell[0], int(cell[1]), cell[2], f"{v['s21_db_min']:.4f}", f"{v['s11_db_worst']:.4f}",
                       f"{v['nfmin_sp_db_lo']:.4f}", f"{nf:.4f}", f"{v['pdc']:.6e}", f"{v['ic1']:.6e}"]
                if cell == CELL_REF:
                    row[5] = "2.3817"
                elif cell == CELL_CONV:
                    row[7] = "8.442680e-03"
                elif cell == CELL_RF:
                    row[3] = "12.1454"
                elif cell == CELL_NOPROBE:
                    row[7] = "9.757100e-03"
                elif cell == CELL_BELOW:
                    row[7] = "7.475420e-03"
                w.writerow(row)
        if not with_probe:
            return
        syn.write_reports(self.psnap, self.pcd, override=self.probe_override)
        for p in self.pcd.glob("*.report.json"):
            doc = json.loads(p.read_text())
            for c in doc["corners"]:
                if (c["process"]["name"], float(c["temperature_c"]), c["supply_v"]["vdd"]) == CELL_NOPROBE:
                    c["status"] = "error"  # this cell did not converge in any probe request
                    c["diagnostics"] = [{"severity": "error", "code": "nonconvergence",
                                         "message": "Warning: Dynamic gmin stepping failed"}]
                    for m in c["measurements"]:
                        m["value"] = None
            doc["status"], doc["passed"], doc["errored"] = "error", 44, 1
            p.write_text(json.dumps(doc))

    def run_tool(self, probe=True):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            rc = A.run(self.snap, self.cd, self.ref, self.out,
                       self.psnap if probe else None, self.pcd if probe else None)
        return rc, out.getvalue()

    def doc(self):
        return json.loads((self.out / "ctl-drift-attribution.json").read_text())

    def findings(self, doc, cell, column):
        key = LVC.cell_text(cell)
        return [e["finding"] for e in doc["entries"] if e["cell"] == key and e["column"] == column]

    def test_every_finding_and_exit_3(self):
        self.build()
        rc, out = self.run_tool()
        self.assertEqual(rc, 3)  # one RF value and one op value without a probe stay unattributed
        d = self.doc()
        self.assertTrue(d["synthetic_fixture"])
        self.assertEqual(d["schema"], A.SCHEMA)
        self.assertEqual(d["reducer_drift_entries"], 5)
        self.assertEqual((d["summary"]["n_entries"], d["summary"]["n_cells"]), (270, 45))
        f = d["summary"]["findings"]
        self.assertEqual((f["agrees_at_stored_precision"], f["op_convergence"], f["below_probe_resolution"],
                          f["unattributed"]), (1, 1, 1, 2))
        self.assertEqual(self.findings(d, CELL_REF, "nfmin_sp_db_lo"), ["agrees_at_stored_precision"])
        self.assertEqual(self.findings(d, CELL_CONV, "pdc"), ["op_convergence"])
        self.assertEqual(self.findings(d, CELL_RF, "s21_db_min"), ["unattributed"])
        self.assertEqual(self.findings(d, CELL_NOPROBE, "pdc"), ["unattributed"])
        self.assertEqual(self.findings(d, CELL_BELOW, "pdc"), ["below_probe_resolution"])
        self.assertEqual(d["summary"]["probe"]["cells_by_level_and_solvers"],
                         {"1e-6/sparse+klu": 1, "1e-8/sparse+klu": 43, "none": 1})
        self.assertIn("SYNTHETIC", out)
        md = (self.out / "ctl-drift-attribution.md").read_text()
        self.assertIn("SYNTHETIC FIXTURE OUTPUT", md)
        self.assertIn("Not a gate", md)
        self.assertIn("| unattributed | 2 |", md)
        with open(self.out / "ctl-drift-attribution.csv") as fh:
            rows = list(csv.DictReader(fh))
        self.assertEqual(len(rows), 270)
        self.assertEqual(tuple(rows[0].keys()), A.ENTRY_COLS)
        self.assertEqual(d["problems"], [])

    def test_all_attributed_exits_0(self):
        self.build()
        # move the unattributed and below-resolution cells: the RF value back onto the stored
        # 4 decimals, the unprobed op value back within tolerance, the below-resolution op value too
        with open(self.ref, newline="") as fh:
            rows = list(csv.reader(fh))
        for r in rows[1:]:
            if (r[0], float(r[1]), float(r[2])) == CELL_RF:
                r[3] = "12.1455"       # reproduces the stored 4 decimals
            if (r[0], float(r[1]), float(r[2])) == CELL_NOPROBE:
                r[7] = f"{0.00975701257:.6e}"
            if (r[0], float(r[1]), float(r[2])) == CELL_BELOW:
                r[7] = f"{0.00747543:.6e}"
        with open(self.ref, "w", newline="") as fh:
            csv.writer(fh).writerows(rows)
        rc, _ = self.run_tool()
        self.assertEqual(rc, 0)
        f = self.doc()["summary"]["findings"]
        self.assertEqual((f["agrees_at_stored_precision"], f["op_convergence"], f["unattributed"]), (2, 1, 0))

    def test_without_a_probe_the_op_columns_stay_unattributed(self):
        self.build()
        rc, _ = self.run_tool(probe=False)
        self.assertEqual(rc, 3)
        f = self.doc()["summary"]["findings"]
        self.assertEqual((f["op_convergence"], f["unattributed"]), (0, 4))
        self.assertNotIn("probe", self.doc()["summary"])

    def test_a_set_that_is_not_the_probe_is_an_input_problem(self):
        self.build()
        err = io.StringIO()
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
            rc = A.run(self.snap, self.cd, self.ref, self.out, self.snap, self.cd)
        self.assertEqual(rc, 2)
        self.assertIn("not 'control-tight'", err.getvalue())
        self.assertFalse(self.out.exists())  # nothing is written for an input problem

    def test_half_a_probe_or_a_missing_reference_is_an_input_problem(self):
        self.build()
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(A.run(self.snap, self.cd, self.ref, self.out, self.psnap, None), 2)
        self.assertFalse(self.out.exists())
        self.ref.unlink()
        err = io.StringIO()
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
            self.assertEqual(A.run(self.snap, self.cd, self.ref, self.out), 2)
        self.assertIn("cannot read the reference", err.getvalue())

    def run_quiet(self, **kw):
        err = io.StringIO()
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
            rc = A.run(self.snap, self.cd, self.ref, self.out, self.psnap, self.pcd, **kw)
        return rc, err.getvalue()

    def test_partial_replay_is_an_input_failure(self):
        self.build()
        for p in sorted(self.cd.glob("*.report.json")):
            doc = json.loads(p.read_text())
            doc["corners"] = doc["corners"][:1]
            doc["corner_count"] = 1
            p.write_text(json.dumps(doc))
        rc, err = self.run_quiet()
        self.assertEqual(rc, 2)
        self.assertIn("missing_cell", err)
        self.assertFalse(self.out.exists())

    def test_matching_short_manifest_and_reports_are_an_input_failure(self):
        self.build()
        path = self.snap / "campaign-manifest.json"
        man = json.loads(path.read_text())
        for req in man["requests"]:
            req["expected_cells"] = req["expected_cells"][:1]
            report = self.cd / f"{req['stem']}.report.json"
            doc = json.loads(report.read_text())
            doc.update(corners=doc["corners"][:1], corner_count=1)
            report.write_text(json.dumps(doc))
        path.write_text(json.dumps(man))
        rc, err = self.run_quiet()
        self.assertEqual(rc, 2)
        self.assertIn("generated grid", err)
        self.assertFalse(self.out.exists())

    def test_missing_stability_request_is_an_input_failure(self):
        self.build()
        path = self.snap / "campaign-manifest.json"
        man = json.loads(path.read_text())
        man["requests"] = [r for r in man["requests"] if r["analysis"] != "sp_stab"]
        path.write_text(json.dumps(man))
        rc, err = self.run_quiet()
        self.assertEqual(rc, 2)
        self.assertIn("sp_stab", err)
        self.assertFalse(self.out.exists())

    def test_missing_requested_probe_is_an_input_failure(self):
        self.build()
        path = self.psnap / "campaign-manifest.json"
        man = json.loads(path.read_text())
        missing = man["requests"].pop()
        path.write_text(json.dumps(man))
        rc, err = self.run_quiet()
        self.assertEqual(rc, 2)
        self.assertIn(missing["stem"], err)
        self.assertFalse(self.out.exists())

    def test_campaign_ignores_unrelated_reports_and_their_provenance(self):
        self.build(with_probe=False)
        # Model live control reports and unrelated empty/synthetic reports.
        for report in self.cd.glob("*.report.json"):
            doc = json.loads(report.read_text())
            del doc["synthetic_fixture"]
            report.write_text(json.dumps(doc))
        self.snap = C.generate("campaign", "campaign", self.root)
        others = [r for r in C.load_manifest(self.snap)["requests"] if r["case"] != A.CONTROL_CASE]
        (self.cd / f"{others[0]['stem']}.report.json").write_text("")
        (self.cd / f"{others[1]['stem']}.report.json").write_text(json.dumps({
            "synthetic_fixture": True, "environment": {"engine_version": "irrelevant"}, "corners": []}))
        rc, _ = self.run_tool(probe=False)
        self.assertEqual(rc, 3)
        doc = json.loads((self.out / "campaign-drift-attribution.json").read_text())
        self.assertEqual(doc["summary"]["n_entries"], 270)
        self.assertFalse(doc["synthetic_fixture"])
        self.assertEqual(doc["engines"], [])

    def test_nonfinite_reference_values_are_input_errors(self):
        self.build()
        with self.ref.open(newline="") as fh:
            table = list(csv.reader(fh))
        for column, value in (("pdc_w", "nan"), ("s21_db_min", "inf")):
            with self.subTest(column=column):
                index = table[0].index(column)
                original = table[1][index]
                table[1][index] = value
                with self.ref.open("w", newline="") as fh:
                    csv.writer(fh).writerows(table)
                rc, err = self.run_quiet()
                self.assertEqual(rc, 2)
                self.assertIn(f"column {column} not finite", err)
                self.assertFalse(self.out.exists())
                table[1][index] = original

    def test_runner_client_version_mismatch_is_an_input_failure(self):
        self.build()
        rc, err = self.run_quiet(client_version="0.9.0")   # the fixtures' runner is 0.7.0
        self.assertEqual(rc, 2)
        self.assertIn("version_mismatch", err)
        self.assertFalse(self.out.exists())

    def test_probe_cell_failed_for_a_fleet_reason_is_an_input_failure(self):
        self.build()
        for p in self.pcd.glob("*.report.json"):
            doc = json.loads(p.read_text())
            for c in doc["corners"]:
                if c["status"] == "error":
                    c["diagnostics"] = [{"severity": "error", "code": "batch_job_timeout",
                                         "message": "job killed at the ceiling"}]
            p.write_text(json.dumps(doc))
        rc, err = self.run_quiet()
        self.assertEqual(rc, 2)
        self.assertIn("without a solver convergence diagnostic", err)
        self.assertFalse(self.out.exists())

    def test_substituted_passing_probe_report_is_rejected(self):
        self.build()
        syn.write_reports(self.psnap, self.pcd)  # every cell passed
        src = next(self.pcd.glob("*sparse_r1e-6__op.report.json"))
        doc = json.loads(src.read_text())
        del doc["synthetic_fixture"]  # exercise the live report shape
        for report in self.pcd.glob("*.report.json"):
            report.write_text(json.dumps(doc))
        rc, err = self.run_quiet()
        self.assertEqual(rc, 2)
        self.assertIn("netlist_sha256", err)
        self.assertFalse(self.out.exists())

    def test_missing_replay_netlist_hash_is_an_input_failure(self):
        self.build()
        report = next(self.cd.glob("*.report.json"))
        doc = json.loads(report.read_text())
        del doc["synthetic_fixture"]
        del doc["environment"]["netlist_sha256"]
        report.write_text(json.dumps(doc))
        rc, err = self.run_quiet()
        self.assertEqual(rc, 2)
        self.assertIn("netlist_sha256", err)
        self.assertFalse(self.out.exists())

    def test_explicit_pdk_mismatch_invalidates_replay_or_probe(self):
        self.build()
        for directory in (self.cd, self.pcd):
            with self.subTest(directory=directory):
                report = next(directory.glob("*.report.json"))
                original = report.read_text()
                doc = json.loads(original)
                del doc["synthetic_fixture"]
                doc["environment"]["remote"]["worker_environment"] = {"pdk_stamp_comparison": {"status": "mismatch"}}
                report.write_text(json.dumps(doc))
                rc, err = self.run_quiet()
                self.assertEqual(rc, 2)
                self.assertIn("pdk_stamp_comparison", err)
                self.assertFalse(self.out.exists())
                report.write_text(original)

    def test_probe_cell_with_a_solver_failure_is_the_finding(self):
        self.build()
        rc, err = self.run_quiet()
        self.assertEqual(rc, 3, err)   # nonconvergence diagnostic present: not an input problem
        self.assertTrue(self.out.exists())

    def test_probe_report_missing_is_an_input_failure(self):
        self.build()
        next(iter(sorted(self.pcd.glob("*.report.json")))).unlink()
        rc, err = self.run_quiet()
        self.assertEqual(rc, 2)
        self.assertIn("missing_report", err)

    def test_outputs_are_append_only(self):
        self.build()
        self.run_tool()
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(A.run(self.snap, self.cd, self.ref, self.out, self.psnap, self.pcd), 2)
        self.assertEqual(sorted(p.name for p in self.out.iterdir()),
                         ["ctl-drift-attribution.csv", "ctl-drift-attribution.json", "ctl-drift-attribution.md"])


if __name__ == "__main__":
    unittest.main()
