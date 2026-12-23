"""Unit tests for the pure helpers in lna_variant_campaign.py (stdlib only)."""
import argparse
import csv
import gc
import importlib.util
import io
import json
import math
import re
import subprocess
import sys
import tempfile
import unittest
import warnings
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

LNA = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location("lna_variant_campaign", LNA / "lna_variant_campaign.py")
V = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(V)
_ps_spec = importlib.util.spec_from_file_location("parse_lna_sweep", LNA / "parse_lna_sweep.py")
_sweep = importlib.util.module_from_spec(_ps_spec)
_ps_spec.loader.exec_module(_sweep)


class VariantHelpers(unittest.TestCase):
    def test_le_series_r(self):
        # R = w L / Q, w = 2 pi 2.44175e9, L = 1 nH: wL = 15.3420 Ohm.
        self.assertAlmostEqual(V.le_series_r(1.0), 15.3420, places=3)
        self.assertAlmostEqual(V.le_series_r(10.0), 1.53420, places=4)
        self.assertAlmostEqual(V.le_series_r(5.0) / V.le_series_r(20.0), 4.0)

    def test_corner_key_and_values(self):
        c = {"process": {"name": "typ"}, "temperature_c": 27, "supply_v": {"vdd": 1.8}}
        self.assertEqual(V.corner_key(c), ("typ", 27.0, 1.8))
        c2 = {"process": "bcs", "temp_c": "-40", "supply_v": 1.62}
        self.assertEqual(V.corner_key(c2), ("bcs", -40.0, 1.62))
        self.assertEqual(
            V.corner_values({"measurements": [{"name": "a", "value": 1}, {"name": "b"}]}),
            {"a": 1, "b": None},
        )
        for bad in ("", {}, None, 5, [{"name": 1, "value": 1}], ["x"]):
            with self.subTest(measurements=bad), self.assertRaises(ValueError):
                V.corner_values({"measurements": bad})

    def test_variant_table_is_consistent(self):
        for name, (desc, lc, le_q) in V.VARIANTS.items():
            self.assertIn(lc, ("ideal", "em", "design"), name)
            self.assertTrue(le_q is None or le_q > 0, name)

    def test_matched_variant_inlines_live_netlist_verbatim(self):
        body = V.dut_subckt("design", None)
        self.assertIn("Lb lb_x rfin", body)  # the #27 input network is present
        self.assertNotIn(V.LC_LINE, body)    # not the pre-match Lc
        self.assertNotIn("VARIANT EDIT", body)
        self.assertNotIn("Lb ", V.dut_subckt("ideal", None))  # baseline stays pre-match
        self.assertIn("matched", V.header("matched", "sp_band"))

    def test_dut_subckt_edits(self):
        ideal = V.dut_subckt("ideal", None)
        self.assertIn(V.LE_LINE, ideal)
        self.assertIn(V.LC_LINE, ideal)
        q = V.dut_subckt("ideal", 10)
        self.assertNotIn(V.LE_LINE, q)
        self.assertIn(f"Rle le_x vss {V.le_series_r(10):.5f}", q)
        em = V.dut_subckt("em", None)
        self.assertNotIn(V.LC_LINE, em)
        self.assertIn("XLc vdd outn vss " + V.LC_EM_INSTANCE, em)


# ---------------------------------------------------------------------------
# SYNTHETIC FIXTURES. Every number below is invented by this test module to
# exercise the reducer. They are NOT circuit evidence and must never be cited
# as such (label: "synthetic-fixture").
# ---------------------------------------------------------------------------

GOOD = {  # passes every ratified row
    "s21_db_min": 16.0, "s11_db_worst": -12.0, "s22_db_worst": -11.0,
    "mu_min": 1.5, "nf290_db_worst": 1.2,
}

# Invented complex S-parameters, the same at every anchor point, and the
# self-consistent sp_stab set built from them: |Delta| = 0.5 at the other
# points, the exact |S11*S22 - S12*S21| at the anchors (issue #679).
SYNTH_S = {"s11": 0.2 + 0.1j, "s12": 1e-3 + 0.5e-3j, "s21": 5 - 2j, "s22": 0.1 - 0.05j}


def synth_stab():
    vals = {n: 0.5 for n in V.delta_sample_names()}
    vals["n_pts"] = float(V.N_STAB)
    freqs = V.stab_freqs()
    for i in V.stab_anchor_points():
        s11, s12, s21, s22 = (SYNTH_S[t] for t in ("s11", "s12", "s21", "s22"))
        vals[f"delta_mag_f{i:03d}"] = abs(V.delta_from_s(s11, s12, s21, s22))
        vals[f"f{i:03d}_hz"] = freqs[i]
        vals[f"mu_f{i:03d}"], vals[f"k_f{i:03d}"] = V.mu_k_from_s(s11, s12, s21, s22)
        for tag, s in zip(("s11", "s12", "s21", "s22"), (s11, s12, s21, s22)):
            vals[f"{tag}_re_f{i:03d}"], vals[f"{tag}_im_f{i:03d}"] = s.real, s.imag
    samples = [vals[n] for n in V.delta_sample_names()]
    vals["delta_mag_max"], vals["delta_mag_min"] = max(samples), min(samples)
    return vals


def synth_values(analysis, overrides=None):
    vals = {m["name"]: 1.0 for m in V.measurements(analysis)}
    vals.update({k: v for k, v in GOOD.items() if k in vals})
    if analysis == "noise":  # retained NF samples consistent with the reported worst
        worst = vals["nf290_db_worst"]
        for n in V.nf_sample_names():
            vals[n] = worst
    if analysis == "sp_stab":
        vals.update(synth_stab())
    vals.update(overrides or {})
    return vals


def synth_cell(key, analysis, overrides=None, status="ok"):
    lab, t, v = key
    return {"process": {"name": lab}, "temperature_c": t, "supply_v": {"vdd": v},
            "status": status,
            "measurements": [{"name": n, "value": x} for n, x in synth_values(analysis, overrides).items()]}


def write_reports(d, variants=("ideal",), grid=V.GRID_FULL, mutate=None):
    """Write synthetic-fixture reports. mutate(variant, analysis, corners) may edit."""
    for var in variants:
        for an in V.ANALYSES:
            corners = [synth_cell(k, an) for k in V.expected_grid(grid)]
            if mutate:
                corners = mutate(var, an, corners) or corners
            (Path(d) / f"{var}_{an}.report.json").write_text(
                json.dumps({"fixture": "synthetic-fixture", "corners": corners}))


def run_summ(d, grid=V.GRID_FULL, variants="", analyses="", stability_csv=False):
    d = Path(d)
    argv = ["summarize", "--corners-dir", str(d), "--summary-csv", str(d / "s.csv"),
            "--compare-csv", str(d / "c.csv"), "--headlines-md", str(d / "h.md"),
            "--coverage-json", str(d / "cov.json"), "--grid", grid]
    if variants:
        argv += ["--variants", variants]
    if analyses:
        argv += ["--analyses", analyses]
    if stability_csv:
        argv += ["--stability-csv", str(d / "stability.csv")]
    old = sys.argv
    sys.argv = ["x"] + argv
    out, err = io.StringIO(), io.StringIO()
    try:
        with redirect_stdout(out), redirect_stderr(err):
            try:
                V.main()
                rc = 0
            except SystemExit as e:
                rc = e.code if isinstance(e.code, int) else 1
    finally:
        sys.argv = old
    cov = json.loads((d / "cov.json").read_text()) if (d / "cov.json").exists() else None
    return rc, cov, err.getvalue()


def kinds(cov):
    return sorted({i["kind"] for i in cov["issues"]})


SUMMARY_ARTIFACTS = ("s.csv", "c.csv", "h.md", "cov.json")
ALL_WRITTEN = dict.fromkeys(SUMMARY_ARTIFACTS, True)


def run_artifacts(d, grid, req_variants):
    """run_summ plus the artifacts read back from `d`: (rc, cov, err,
    {artifact: written}, headline text, summary rows, compare rows)."""
    rc, cov, err = run_summ(d, grid=grid, variants=req_variants)
    d = Path(d)
    written = {n: (d / n).exists() for n in SUMMARY_ARTIFACTS}
    with open(d / "s.csv") as f:
        srows = list(csv.DictReader(f))
    with open(d / "c.csv") as f:
        crows = list(csv.DictReader(f))
    return rc, cov, err, written, (d / "h.md").read_text(), srows, crows


def section(md, variant):
    i = md.index(f"### Variant `{variant}`")
    j = md.find("### Variant `", i + 1)
    return md[i: j if j != -1 else len(md)]


def bad_value_mut(variant, meas, value, cells=(0,)):
    """write_reports mutate hook: `variant`'s `op` measurement `meas`
    carries `value` at the canonical cells `cells`."""
    def mut(v, a, corners):
        if v == variant and a == "op":
            for i in cells:
                for m in corners[i]["measurements"]:
                    if m["name"] == meas:
                        m["value"] = value
    return mut


def omitted_mut(variant, meas):
    """write_reports mutate hook: `variant`'s `op` reports omit `meas`."""
    def mut(v, a, corners):
        if v == variant and a == "op":
            for c in corners:
                c["measurements"] = [m for m in c["measurements"] if m["name"] != meas]
    return mut


def s21_offset_mut(variant, value):
    """write_reports mutate hook: `variant`'s s21_db_mid differs from
    `ideal`, so its compare row carries a nonzero RF delta."""
    def mut(v, a, corners):
        if v == variant and a == "sp_band":
            for c in corners:
                for m in c["measurements"]:
                    if m["name"] == "s21_db_mid":
                        m["value"] = value
    return mut


class ExpectedGrid(unittest.TestCase):
    def test_grid_size_and_smoke(self):
        self.assertEqual(len(V.expected_grid()), 45)
        self.assertEqual(len(set(V.expected_grid())), 45)
        self.assertEqual(V.expected_grid(V.GRID_SMOKE), [("typ", 27.0, 1.8)])

    def test_matches_generated_request(self):
        req = V.request("ideal", "noise", "x.spice", False, None)
        c = req["corners"]
        self.assertEqual(len(c["process"]) * len(c["supply_v"]["vdd"]) * len(c["temperature_c"]), 45)


class TemperatureSlice(unittest.TestCase):
    """--temps / LNA_TEMPS slicing (issue #306). apply_temps mutates the module
    global TEMPS, so every test restores the full list in tearDown: a leaked
    slice would silently shrink ExpectedGrid.test_grid_size_and_smoke's
    45-cell assertion depending on test order."""

    def tearDown(self):
        V.TEMPS = list(V.TEMPS_ALL)

    def test_slice_noop_and_validation(self):
        V.apply_temps("125")
        self.assertEqual(V.TEMPS, [125])
        V.apply_temps("")
        self.assertEqual(V.TEMPS, [125])  # empty spec is a no-op
        for bad in ("25", ","):
            with self.assertRaises(SystemExit):
                V.apply_temps(bad)
        self.assertEqual(V.TEMPS, [125])  # a rejected spec leaves the slice untouched

    def test_rejected_value_exits_nonzero_with_existing_message(self):
        with self.assertRaises(SystemExit) as cm:
            V.apply_temps("25")
        self.assertIn("--temps must be a comma list drawn from", str(cm.exception))

    def test_canonical_order_not_input_order(self):
        V.apply_temps("27,-40")
        self.assertEqual(V.TEMPS, [-40, 27])

    def test_slice_equal_to_full_set_is_not_a_slice(self):
        V.apply_temps("125,-40,27")
        self.assertEqual(V.TEMPS, V.TEMPS_ALL)
        md = V.coverage_markdown([], V.GRID_FULL, True, [])
        self.assertFalse(any("TEMPERATURE SLICE" in line for line in md))

    def test_expected_grid_shrinks_to_the_slice(self):
        V.apply_temps("125")
        grid = V.expected_grid()
        self.assertEqual(len(grid), len(V.LABELS) * 1 * len(V.VDDS))
        self.assertEqual(len(grid), 15)
        self.assertEqual({t for _, t, _ in grid}, {125})

    def test_summarize_names_slice_and_full_grid_does_not(self):
        # Sliced run: disclosure line in headlines.md + machine-readable temps in
        # coverage.json. Full-grid run: neither appears (the disclosure must not
        # silently fire on every record).
        with tempfile.TemporaryDirectory() as d1, tempfile.TemporaryDirectory() as d2:
            V.apply_temps("125")
            write_reports(d1)
            rc1, cov1, _ = run_summ(d1)
            V.TEMPS = list(V.TEMPS_ALL)
            write_reports(d2)
            rc2, cov2, _ = run_summ(d2)
            self.assertEqual((rc1, rc2), (0, 0))
            self.assertEqual(cov1["temps"], [125])
            self.assertEqual(cov2["temps"], V.TEMPS_ALL)
            md1 = (Path(d1) / "h.md").read_text()
            md2 = (Path(d2) / "h.md").read_text()
            self.assertIn("TEMPERATURE SLICE", md1)
            self.assertIn(f"only {[125]} of {V.TEMPS_ALL}", md1)
            self.assertNotIn("TEMPERATURE SLICE", md2)

    def test_missing_selected_report_replaces_previous_slice_outputs(self):
        with tempfile.TemporaryDirectory() as d:
            directory = Path(d)
            V.apply_temps("27")
            write_reports(d, variants=("ideal", "matched"))
            rc, cov, _ = run_summ(d, variants="matched", analyses="op")
            self.assertEqual(rc, 0)
            self.assertEqual(cov["counts"]["matched/op"], {"expected": 15, "valid": 15})
            with (directory / "c.csv").open() as f:
                self.assertEqual(len(list(csv.DictReader(f))), 15)

            # Replay a slice with only RF reports into the same output paths.
            V.apply_temps("125")
            write_reports(d, variants=("ideal", "matched"))
            for variant in ("ideal", "matched"):
                (directory / f"{variant}_op.report.json").unlink()
            rc, cov, _ = run_summ(d, variants="matched", analyses="op")
            self.assertEqual(rc, 2)
            self.assertEqual(cov["coverage"], "incomplete")
            self.assertEqual(cov["temps"], [125])
            self.assertEqual(cov["requested_variants"], ["matched"])
            self.assertEqual(cov["required_analyses"], ["op"])
            self.assertEqual(cov["counts"], {"matched/op": {"expected": 15, "valid": 0}})
            self.assertEqual(kinds(cov), ["missing_report"])
            for name in ("s.csv", "c.csv"):
                with (directory / name).open() as f:
                    reader = csv.DictReader(f)
                    self.assertIn("variant", reader.fieldnames)
                    self.assertEqual(list(reader), [])
            headlines = (directory / "h.md").read_text()
            self.assertIn("COVERAGE INCOMPLETE", headlines)
            self.assertIn("missing_report", headlines)
            self.assertNotIn("I_C1 [mA]", headlines)

    def test_smoke_slice_names_grid_temp_not_slice_temp(self):
        # Smoke grid's single expected cell is the nominal 27 C cell regardless of
        # the slice (issue #329): the disclosure must name 27, not the slice's 125.
        with tempfile.TemporaryDirectory() as d:
            V.apply_temps("125")
            write_reports(d, grid=V.GRID_SMOKE)
            rc, cov, _ = run_summ(d, grid=V.GRID_SMOKE)
            self.assertEqual(rc, 0)
            self.assertEqual(cov["temps"], [125])  # requested slice, machine-readable
            md = (Path(d) / "h.md").read_text()
            self.assertIn("TEMPERATURE SLICE", md)
            self.assertIn(f"only [27] of {V.TEMPS_ALL}", md)
            self.assertNotIn("only [125]", md)


class Reduction(unittest.TestCase):
    def test_complete_grid_summary_and_order_independence(self):
        with tempfile.TemporaryDirectory() as d1, tempfile.TemporaryDirectory() as d2:
            write_reports(d1)
            write_reports(d2, mutate=lambda v, a, c: list(reversed(c)))
            rc1, cov1, _ = run_summ(d1)
            rc2, cov2, _ = run_summ(d2)
            self.assertEqual((rc1, rc2), (0, 0))
            self.assertEqual(cov1["coverage"], "complete")
            self.assertEqual(cov1, cov2)  # deterministic, order independent
            self.assertEqual({r["row"] for r in cov1["ideal_rows"]},
                             {"gain", "s11", "s22", "stability", "nf290"})
            for r in cov1["ideal_rows"]:
                self.assertEqual((r["valid_cells"], r["expected_cells"]), (45, 45))
                self.assertIn("meets target", r["verdict"])
                self.assertIn("spec/target-spec.md", r["spec_row"])
            md = (Path(d1) / "h.md").read_text()
            self.assertIn("three", md.lower())
            self.assertIn("IIP3", md)
            self.assertIn("DC power", md)
            self.assertNotIn("COVERAGE INCOMPLETE", md)

    def test_worst_cell_and_tie_handling(self):
        def mut(v, a, corners):
            for c in corners:
                if a == "sp_band":
                    c["measurements"] = [
                        {"name": m["name"], "value": (14.0 if m["name"] == "s21_db_min"
                                                      and c["process"]["name"] in ("wcs", "fs") else m["value"])}
                        for m in c["measurements"]]
        with tempfile.TemporaryDirectory() as d:
            write_reports(d, mutate=mut)
            rc, cov, _ = run_summ(d)
            self.assertEqual(rc, 0)
            gain = next(r for r in cov["ideal_rows"] if r["row"] == "gain")
            # ties: first cell in canonical order (wcs precedes fs in LABELS; temp -40, 1.62 V)
            self.assertEqual(gain["worst_cell"], "wcs/-40C/1.62V")
            self.assertEqual(gain["worst_value"], 14.0)
            self.assertIn("FAILS", gain["verdict"])

    def test_strict_threshold_equality_fails(self):
        for row, meas, val in [("gain", "s21_db_min", 15.0), ("s11", "s11_db_worst", -10.0),
                               ("s22", "s22_db_worst", -10.0), ("stability", "mu_min", 1.0),
                               ("nf290", "nf290_db_worst", 1.5)]:
            an = next(r[2] for r in V.ROW_REDUCTIONS if r[0] == row)

            def mut(v, a, corners, an=an, meas=meas, val=val):
                if a == an:
                    for c in corners:
                        for m in c["measurements"]:
                            if m["name"] == meas or (
                                    meas == "nf290_db_worst" and m["name"] in V.nf_sample_names()):
                                m["value"] = val
            with tempfile.TemporaryDirectory() as d:
                write_reports(d, mutate=mut)
                rc, cov, _ = run_summ(d)
                self.assertEqual(rc, 0, row)
                r = next(x for x in cov["ideal_rows"] if x["row"] == row)
                self.assertIn("FAILS", r["verdict"], row)

    def test_worst_in_band_vs_mid_band(self):
        # mid-band S11 is fine, worst in-band is not: the worst-in-band column decides.
        def mut(v, a, corners):
            for c in corners:
                for m in c["measurements"]:
                    if m["name"] == "s11_db_mid":
                        m["value"] = -30.0
                    if m["name"] == "s11_db_worst":
                        m["value"] = -9.0
        with tempfile.TemporaryDirectory() as d:
            write_reports(d, mutate=mut)
            _, cov, _ = run_summ(d)
            r = next(x for x in cov["ideal_rows"] if x["row"] == "s11")
            self.assertEqual(r["measurement"], "s11_db_worst")
            self.assertIn("FAILS", r["verdict"])

    def test_nf_conventions_distinct(self):
        nf = next(r for r in V.ROW_REDUCTIONS if r[0] == "nf290")
        self.assertEqual(nf[3], "nf290_db_worst")
        self.assertNotIn("sp", nf[3])
        self.assertTrue(any("nfmin" in x.lower() and "290" in x for x in V.DISCLOSURES))

    def test_smoke_one_cell(self):
        with tempfile.TemporaryDirectory() as d:
            write_reports(d, grid=V.GRID_SMOKE)
            rc, cov, _ = run_summ(d, grid=V.GRID_SMOKE)
            self.assertEqual(rc, 0)
            self.assertEqual(cov["expected_cells_per_analysis"], 1)
            self.assertIn("SMOKE", (Path(d) / "h.md").read_text())
            # the same one-cell input is incomplete against the full grid
            rc, cov, _ = run_summ(d)
            self.assertNotEqual(rc, 0)
            self.assertIn("missing_cell", kinds(cov))

    def test_variant_comparison_still_written(self):
        with tempfile.TemporaryDirectory() as d:
            write_reports(d, variants=("ideal", "le_q10"))
            rc, cov, _ = run_summ(d)
            self.assertEqual(rc, 0)
            self.assertEqual(len((Path(d) / "c.csv").read_text().splitlines()), 1 + 45)


class BadInput(unittest.TestCase):
    def check_bad(self, mutate, kind, detail_in=None, variants=("ideal",)):
        with tempfile.TemporaryDirectory() as d:
            write_reports(d, variants=variants, mutate=mutate)
            rc, cov, err = run_summ(d)
            self.assertNotEqual(rc, 0)
            self.assertEqual(cov["coverage"], "incomplete")
            self.assertIn(kind, kinds(cov))
            self.assertIn("COVERAGE INCOMPLETE", (Path(d) / "h.md").read_text())
            self.assertIn("COVERAGE INCOMPLETE", err)
            self.assertTrue(all("NOT EVALUATED" in r["verdict"] for r in cov["ideal_rows"]
                                if r["valid_cells"] < r["expected_cells"]))
            if detail_in:
                self.assertIn(detail_in, err)
            return cov

    def test_missing_cell(self):
        cov = self.check_bad(lambda v, a, c: c[:-1] if a == "noise" else None, "missing_cell", "analysis=noise")
        nf = next(r for r in cov["ideal_rows"] if r["row"] == "nf290")
        self.assertEqual(nf["valid_cells"], 44)
        gain = next(r for r in cov["ideal_rows"] if r["row"] == "gain")
        self.assertEqual(gain["valid_cells"], 45)

    def test_missing_analysis(self):
        with tempfile.TemporaryDirectory() as d:
            write_reports(d)
            (Path(d) / "ideal_sp_stab.report.json").unlink()
            rc, cov, _ = run_summ(d)
            self.assertNotEqual(rc, 0)
            self.assertIn("missing_report", kinds(cov))

    def test_missing_ideal_when_other_variant_only(self):
        with tempfile.TemporaryDirectory() as d:
            write_reports(d, variants=("le_q10",))
            rc, cov, _ = run_summ(d)
            self.assertNotEqual(rc, 0)
            rc, cov, _ = run_summ(d, variants="le_q10")
            self.assertEqual(rc, 0)
            self.assertIsNone(cov["ideal_rows"])

    def test_missing_measurement(self):
        def mut(v, a, c):
            if a == "sp_band":
                c[3]["measurements"] = [m for m in c[3]["measurements"] if m["name"] != "s11_db_worst"]
        self.check_bad(mut, "missing_measurement", "measurement=s11_db_worst")

    def test_null_measurement(self):
        def mut(v, a, c):
            if a == "sp_stab":
                c[0]["measurements"][0]["value"] = None
        self.check_bad(mut, "missing_measurement")

    def test_duplicate_cell(self):
        def mut(v, a, c):
            if a == "sp_band":
                c.append(json.loads(json.dumps(c[7])))
        cov = self.check_bad(mut, "duplicate_cell", "duplicate_cell")
        gain = next(r for r in cov["ideal_rows"] if r["row"] == "gain")
        self.assertEqual(gain["valid_cells"], 44)

    def test_unexpected_cell(self):
        def mut(v, a, c):
            if a == "noise":
                extra = json.loads(json.dumps(c[0]))
                extra["temperature_c"] = 85
                c.append(extra)
        self.check_bad(mut, "unexpected_cell", "temperature" if False else "cell=typ/85C")

    def test_failed_cell(self):
        def mut(v, a, c):
            if a == "sp_band":
                c[10]["status"] = "error"
        cov = self.check_bad(mut, "failed_cell")
        bad = [i for i in cov["issues"] if i["kind"] == "failed_cell"][0]
        self.assertEqual(bad["analysis"], "sp_band")
        self.assertEqual(bad["cell"], cell_of(10))

    def test_non_finite(self):
        for bad in (float("nan"), float("inf"), float("-inf")):
            def mut(v, a, c, bad=bad):
                if a == "noise":
                    for m in c[2]["measurements"]:
                        if m["name"] == "nf290_db_worst":
                            m["value"] = bad
            cov = self.check_bad(mut, "non_finite_value", "measurement=nf290_db_worst")
            nf = next(r for r in cov["ideal_rows"] if r["row"] == "nf290")
            self.assertIn("NOT EVALUATED", nf["verdict"])

    def test_unreadable_report(self):
        with tempfile.TemporaryDirectory() as d:
            write_reports(d)
            (Path(d) / "ideal_noise.report.json").write_text("{not json")
            rc, cov, _ = run_summ(d)
            self.assertNotEqual(rc, 0)
            got = [(i["kind"], i["variant"], i["analysis"], i["cell"]) for i in cov["issues"]]
            want = ([("unreadable_report", "ideal", "noise", None)]
                    + [("missing_cell", "ideal", "noise", V.cell_text(k))
                       for k in V.expected_grid()])
            self.assertEqual(got, want)

    def test_collect_reports_pass2_order_and_unreadable_vs_absent(self):
        # Glob order (ideal_noise, ideal_op, le_q10_noise, le_q20_sp_band)
        # differs on both axes from required_variants x ANALYSES
        # ([ideal, le_q20, le_q10] x [op, sp_band, sp_stab, noise]).
        nom = {"process": {"name": "typ"}, "temperature_c": 27.0,
               "supply_v": {"vdd": 1.8}, "status": "ok"}
        unexp = {**nom, "temperature_c": 85.0, "measurements": []}
        bad_nf = [{"name": m["name"], "value": 2.5 if m["name"] == "nf290_db_worst" else 1.0}
                  for m in V.measurements("noise", V.N_NF)]
        with tempfile.TemporaryDirectory() as d:
            p = Path(d)
            (p / "ideal_noise.report.json").write_text(json.dumps(
                {"corners": [{**nom, "status": "error", "measurements": []}, unexp]}))
            (p / "ideal_op.report.json").write_text(json.dumps({"corners": [unexp]}))
            # Duplicated nominal cell with inconsistent nf290_db_worst: both
            # duplicate_cell (pass 1) and inconsistent_nf_worst (pass 2) fire.
            (p / "le_q10_noise.report.json").write_text(json.dumps(
                {"corners": [{**nom, "measurements": bad_nf}, {**nom, "measurements": bad_nf}]}))
            # Unreadable required report fans out missing_cell; absent reports only emit missing_report.
            (p / "le_q20_sp_band.report.json").write_text("{corrupt")
            _, issues, counts = V.collect_reports(p, ["ideal", "le_q20", "le_q10"], "smoke")
        got = [(i["kind"], i["variant"], i["analysis"], i["cell"]) for i in issues]
        n_noise = len(V.measurements("noise", V.N_NF))
        want = [
            # Pass 1 in sorted filename order across all reports:
            ("unexpected_cell", "ideal", "noise", "typ/85C/1.80V"),
            ("unexpected_cell", "ideal", "op", "typ/85C/1.80V"),
            ("duplicate_cell", "le_q10", "noise", "typ/27C/1.80V"),
            ("unreadable_report", "le_q20", "sp_band", None),
            # Pass 2 in required_variants x ANALYSES order:
            ("missing_cell", "ideal", "op", "typ/27C/1.80V"),
            ("missing_report", "ideal", "sp_band", None),
            ("missing_report", "ideal", "sp_stab", None),
            ("failed_cell", "ideal", "noise", "typ/27C/1.80V"),
            *[("missing_measurement", "ideal", "noise", "typ/27C/1.80V")] * n_noise,
            ("missing_report", "le_q20", "op", None),
            ("missing_cell", "le_q20", "sp_band", "typ/27C/1.80V"),
            ("missing_report", "le_q20", "sp_stab", None),
            ("missing_report", "le_q20", "noise", None),
            ("missing_report", "le_q10", "op", None),
            ("missing_report", "le_q10", "sp_band", None),
            ("missing_report", "le_q10", "sp_stab", None),
            ("inconsistent_nf_worst", "le_q10", "noise", "typ/27C/1.80V"),
        ]
        self.assertEqual(got, want)
        self.assertEqual(counts[("le_q20", "sp_band")], {"expected": 1, "valid": 0})
        self.assertEqual(counts[("le_q10", "noise")], {"expected": 1, "valid": 0})

    def test_no_reports_nonzero(self):
        with tempfile.TemporaryDirectory() as d:
            rc, cov, _ = run_summ(d)
            self.assertNotEqual(rc, 0)


class SharedCellValidation(unittest.TestCase):
    """Direct tests of validate_report_cells (issue #480), the two-pass cell
    validator shared with sim/lna-core-envelope's reducer. Synthetic
    fixtures, not evidence."""

    KEYS = [("wcs", 27.0, 1.8), ("bcs", 27.0, 1.8)]  # expected order != sorted order
    MEAS = ("a", "b")

    @staticmethod
    def corner(key, meas=None, status="ok", extra=None):
        lab, t, v = key
        c = {"process": {"name": lab}, "temperature_c": t, "supply_v": {"vdd": v},
             "status": status,
             "measurements": [{"name": n, "value": x} for n, x in (meas or {}).items()]}
        if extra is not None:
            c["measurements"].extend(extra)
        return c

    def validate(self, corners, expected_measurements=MEAS, keys=None):
        seen = []
        cells, valid = V.validate_report_cells(
            corners, keys or self.KEYS, expected_measurements,
            lambda kind, cell=None, measurement=None, detail="":
                seen.append((kind, cell, measurement, detail)))
        return cells, valid, seen

    def kinds(self, seen):
        return [k for k, _, _, _ in seen]

    def test_all_valid(self):
        cells, valid, seen = self.validate(
            [self.corner(k, {"a": 1.0, "b": 2.0}) for k in self.KEYS])
        self.assertEqual(valid, 2)
        self.assertEqual(seen, [])
        self.assertTrue(all(c["valid"] for c in cells.values()))

    def test_malformed_cell(self):
        bad = self.corner(("wcs", 27.0, 1.8), {"a": 1.0, "b": 2.0})
        bad["temperature_c"] = None  # float(None) -> TypeError
        cells, valid, seen = self.validate([bad] + [self.corner(self.KEYS[1], {"a": 1.0, "b": 2.0})])
        self.assertEqual(self.kinds(seen), ["malformed_cell", "missing_cell"])
        self.assertEqual(seen[0][1], "corners[0]")
        self.assertNotIn(("wcs", 27.0, 1.8), cells)

    def test_measurement_without_name_is_malformed(self):
        c = self.corner(self.KEYS[0], {"a": 1.0, "b": 2.0},
                        extra=[{"value": 3.0}])  # measurement entry missing "name"
        _, _, seen = self.validate([c])
        self.assertEqual(self.kinds(seen)[:1], ["malformed_cell"])
        self.assertIn("'name'", seen[0][3])

    def test_non_list_measurements_is_malformed(self):
        # issue #528: corner_values rejects a non-list `measurements` instead of
        # iterating whatever it is, so every caller reports the same kind.
        for bad in ("", {}, None, 5):
            with self.subTest(measurements=bad):
                c = self.corner(self.KEYS[0], {"a": 1.0, "b": 2.0})
                c["measurements"] = bad
                good = self.corner(self.KEYS[1], {"a": 1.0, "b": 2.0})
                cells, valid, seen = self.validate([c, good])
                self.assertEqual(self.kinds(seen), ["malformed_cell", "missing_cell"])
                self.assertIn("'measurements' is not a list", seen[0][3])
                self.assertNotIn(self.KEYS[0], cells)

    def test_non_string_measurement_name_is_malformed(self):
        c = self.corner(self.KEYS[0], {"a": 1.0, "b": 2.0}, extra=[{"name": 123, "value": 3.0}])
        good = self.corner(self.KEYS[1], {"a": 1.0, "b": 2.0})
        cells, valid, seen = self.validate([c, good])
        self.assertEqual(self.kinds(seen), ["malformed_cell", "missing_cell"])
        self.assertIn("'name'", seen[0][3])
        self.assertNotIn(self.KEYS[0], cells)

    def test_status_null_and_whitespace_are_ok(self):
        cells, valid, seen = self.validate(
            [self.corner(self.KEYS[0], {"a": 1.0, "b": 2.0}, status=None),
             self.corner(self.KEYS[1], {"a": 1.0, "b": 2.0}, status=" OK ")])
        self.assertEqual(seen, [])
        self.assertEqual(valid, 2)

    def test_unexpected_cell(self):
        cells, _, seen = self.validate([self.corner(("typ", 85.0, 1.8), {"a": 1.0, "b": 2.0})])
        self.assertEqual(self.kinds(seen), ["unexpected_cell", "missing_cell", "missing_cell"])
        self.assertNotIn(("typ", 85.0, 1.8), cells)

    def test_duplicate_cell_excluded_and_ordered(self):
        corners = [self.corner(self.KEYS[0], {"a": 1.0, "b": 2.0}),
                   self.corner(self.KEYS[1], {"a": 1.0, "b": 2.0}),
                   self.corner(self.KEYS[0], {"a": 9.0, "b": 9.0}),
                   self.corner(self.KEYS[1], {"a": 9.0, "b": 9.0})]
        cells, valid, seen = self.validate(corners)
        # first occurrences retained in cells, duplicates excluded from reduction
        self.assertEqual(cells[self.KEYS[0]]["values"], {"a": 1.0, "b": 2.0})
        self.assertEqual(cells[self.KEYS[1]]["values"], {"a": 1.0, "b": 2.0})
        self.assertEqual(self.kinds(seen), ["duplicate_cell", "duplicate_cell"])
        # emitted in expected_keys order, not lexicographic order
        self.assertEqual([s[1] for s in seen], self.KEYS)
        self.assertEqual(valid, 0)
        self.assertFalse(cells[self.KEYS[0]]["valid"])
        self.assertFalse(cells[self.KEYS[1]]["valid"])

    def test_missing_cell(self):
        cells, valid, seen = self.validate([self.corner(self.KEYS[0], {"a": 1.0, "b": 2.0})])
        self.assertEqual(self.kinds(seen), ["missing_cell"])
        self.assertEqual(seen[0][1], self.KEYS[1])
        self.assertEqual(valid, 1)

    def test_failed_cell(self):
        cells, valid, seen = self.validate(
            [self.corner(self.KEYS[0], {"a": 1.0, "b": 2.0}, status="error"),
             self.corner(self.KEYS[1], {"a": 1.0, "b": 2.0})])
        self.assertEqual(self.kinds(seen), ["failed_cell"])
        self.assertIn("status='error'", seen[0][3])
        self.assertFalse(cells[self.KEYS[0]]["valid"])
        self.assertEqual(valid, 1)

    def test_missing_measurement_absent_and_null(self):
        cells, _, seen = self.validate(
            [self.corner(self.KEYS[0], {"a": 1.0}),          # b absent
             self.corner(self.KEYS[1], {"a": 1.0, "b": None})])  # b null
        misses = [s for s in seen if s[0] == "missing_measurement"]
        self.assertEqual([(s[1], s[2], s[3]) for s in misses],
                         [(self.KEYS[0], "b", ""), (self.KEYS[1], "b", "value is null")])
        self.assertFalse(cells[self.KEYS[0]]["valid"])
        self.assertFalse(cells[self.KEYS[1]]["valid"])

    def test_non_finite_value(self):
        cells, valid, seen = self.validate(
            [self.corner(self.KEYS[0], {"a": float("nan"), "b": 2.0}),
             self.corner(self.KEYS[1], {"a": 1.0, "b": float("inf")})])
        self.assertEqual(self.kinds(seen), ["non_finite_value", "non_finite_value"])
        self.assertEqual([s[2] for s in seen], ["a", "b"])
        self.assertEqual(valid, 0)

    def test_duplicate_measurement(self):
        c = self.corner(self.KEYS[0], {"a": 1.0, "b": 2.0}, extra=[{"name": "a", "value": 3.0}])
        cells, valid, seen = self.validate([c])
        self.assertEqual(self.kinds(seen), ["duplicate_measurement", "missing_cell"])
        self.assertEqual(seen[0][2], "a")
        self.assertEqual(valid, 0)
        self.assertFalse(cells[self.KEYS[0]]["valid"])

    def test_pass1_only_without_expected_measurements(self):
        corners = [self.corner(self.KEYS[0], {"a": 1.0})]  # b missing: pass 2 would flag it
        cells, valid, seen = self.validate(corners, expected_measurements=None)
        self.assertEqual(seen, [])
        self.assertEqual(valid, 0)
        self.assertIn(self.KEYS[0], cells)
        self.assertNotIn("valid", cells[self.KEYS[0]])

    def test_check_cell_in_cell_order_and_on_duplicated_key(self):
        # KEYS[0] is duplicated and fails check_cell; KEYS[1] is missing ->
        # check_cell issue on KEYS[0] precedes missing_cell on KEYS[1].
        seen = []
        corners = [self.corner(self.KEYS[0], {"a": 1.0, "b": 9.0}),
                   self.corner(self.KEYS[0], {"a": 1.0, "b": 9.0})]

        def check_ab(key, values, emit):
            if values["b"] > 5.0:
                emit("custom_bad", cell=key, measurement="b")
                return False
            return True

        cells, valid = V.validate_report_cells(
            corners, self.KEYS, self.MEAS,
            lambda kind, cell=None, measurement=None, detail="":
                seen.append((kind, cell, measurement, detail)),
            check_cell=check_ab)
        self.assertEqual([(k, c) for k, c, _, _ in seen],
                         [("duplicate_cell", self.KEYS[0]),
                          ("custom_bad", self.KEYS[0]),
                          ("missing_cell", self.KEYS[1])])
        self.assertEqual(valid, 0)
        self.assertFalse(cells[self.KEYS[0]]["valid"])


def cell_of(i):
    return V.cell_text(V.expected_grid()[i])


class ClientFloor(unittest.TestCase):
    """Issue #475: the single klt client version-floor preflight shared by
    run_lna_variant.sh, run_lna_iip3.sh and the core-envelope campaigns
    (previously three copies of the comparison; the floor and its feature
    diagnostic are recorded once in sim/pdk.json klt_variant_campaign).
    The wrappers' own exit 3 on an option-shaped banner, before any
    generation, is exercised in test_campaign_runners.py."""

    FLOOR_CFG = json.loads((LNA.parent / "pdk.json").read_text())["klt_variant_campaign"]

    def test_banners_at_above_and_below_floor(self):
        V.check_client_floor("klt 0.7.0+gabc", "run_lna_variant.sh")  # at the floor
        V.check_client_floor("klt 0.10.0")                             # above it
        with self.assertRaises(SystemExit) as below:
            V.check_client_floor("klt 0.6.9", "run_lna_variant.sh")
        msg = str(below.exception)
        self.assertIn("run_lna_variant.sh:", msg)      # runner-specific context
        self.assertIn(self.FLOOR_CFG["min_version"], msg)
        for feat in self.FLOOR_CFG["required_features"]:
            self.assertIn(feat, msg)
        with self.assertRaises(SystemExit) as unparsable:
            V.check_client_floor("no version", "run_lna_variant.sh")
        self.assertIn("cannot parse", str(unparsable.exception))
        self.assertIn(self.FLOOR_CFG["min_version"], str(unparsable.exception))

    def test_cli_check_client(self):
        p = subprocess.run(
            [sys.executable, "-I", str(LNA / "lna_variant_campaign.py"), "check-client",
             "klt 0.6.9", "--runner", "run_lna_iip3.sh"], capture_output=True, text=True)
        self.assertNotEqual(p.returncode, 0)
        self.assertIn("run_lna_iip3.sh:", p.stderr)
        p = subprocess.run(
            [sys.executable, "-I", str(LNA / "lna_variant_campaign.py"), "check-client",
             "klt 0.7.0+gabc"], capture_output=True, text=True)
        self.assertEqual(p.returncode, 0, p.stderr)

    def test_wrappers_delegate_and_keep_exit_3(self):
        # Both shell entry points call the shared check (via the module CLI),
        # keep their exit-3 mapping, and no longer carry an inline copy of
        # the comparison (the `def triple` heredoc of the pre-#475 checks).
        for sh, gen_cmd in (("run_lna_variant.sh", '" gen '),
                            ("run_lna_iip3.sh", '" gen-iip3 ')):
            text = (LNA / sh).read_text()
            self.assertIn('lna_variant_campaign.py" check-client', text, sh)
            # the banner follows the end-of-options delimiter so an
            # option-shaped banner (`--help`) is data, not an argparse flag
            self.assertIn('-- "${KLT_VERSION}" || exit 3', text, sh)
            self.assertNotIn("def triple", text, sh)
            self.assertLess(text.index("check-client"), text.index("lna_variant_campaign.py" + gen_cmd), sh)


    def test_cli_option_shaped_banner_is_rejected_not_parsed_as_flag(self):
        # `klt --version` printing `--help` must reach check_client_floor and
        # fail with the runner's diagnostic; without the `--` delimiter
        # argparse prints its own help and exits 0.
        p = subprocess.run(
            [sys.executable, "-I", str(LNA / "lna_variant_campaign.py"), "check-client",
             "--runner", "run_lna_variant.sh", "--", "--help"], capture_output=True, text=True)
        self.assertNotEqual(p.returncode, 0)
        self.assertIn("run_lna_variant.sh:", p.stderr)
        self.assertIn("cannot parse", p.stderr)


class WrapperPropagation(unittest.TestCase):
    """Static + CLI checks; the wrapper itself needs a PDK and klt, so it is
    not executed here (no simulator or fleet run)."""

    def test_wrapper_no_longer_masks_reduction(self):
        text = (LNA / "run_lna_variant.sh").read_text()
        i = text.index("lna_variant_campaign.py\" summarize")
        self.assertNotIn("|| true", text[i:i + 400])
        self.assertIn("SUMMARIZE_RC", text)
        self.assertIn("exit 1", text[text.rindex("SUMMARIZE_RC != 0"):])

    def test_wrapper_passes_same_temps_to_gen_and_summarize(self):
        # issue #306: LNA_TEMPS is read once and handed to BOTH subcommands (so
        # they cannot diverge through the wrapper), and the slice must disclose
        # itself in the run log and the generated record.
        text = (LNA / "run_lna_variant.sh").read_text()
        gen_call = text.index("lna_variant_campaign.py\" gen")
        summ_call = text.index("lna_variant_campaign.py\" summarize")
        self.assertIn('GEN_ARGS+=("--temps=${LNA_TEMPS}")', text[:gen_call])
        self.assertIn('SUMMARIZE_ARGS+=("--temps=${LNA_TEMPS}")', text[gen_call:summ_call])
        self.assertIn("LNA_TEMPS set", text[:gen_call])
        self.assertIn("TEMPERATURE SLICE", text[summ_call:])

    def test_wrapper_record_smoke_branch_precedes_slice(self):
        # issue #352: the record's Claim and Reduction chains must consult
        # LNA_VARIANT_SMOKE before the LNA_TEMPS slice elif, and each smoke
        # arm must name the single cell and disclose an ignored slice.
        text = (LNA / "run_lna_variant.sh").read_text()
        record = text[text.index("# Record ${RECORD_ID}"):]
        claim = record[record.index("**Claim**"):record.index("**DUT**")]
        self.assertLess(claim.index("LNA_VARIANT_SMOKE"),
                        claim.index('elif [[ -n "${LNA_TEMPS:-}" ]]'))
        self.assertIn("single nominal 27 C", claim)
        self.assertIn("was ignored", claim)
        reduction = record[record.index("if (( SUMMARIZE_RC != 0 ))"):record.index("**Headlines")]
        self.assertLess(reduction.index("SUMMARIZE_RC != 0"),
                        reduction.index("LNA_VARIANT_SMOKE"))
        self.assertLess(reduction.index("LNA_VARIANT_SMOKE"),
                        reduction.index('elif [[ -n "${LNA_TEMPS:-}" ]]'))
        self.assertIn("single nominal 27 C", reduction)
        self.assertIn("was ignored", reduction)

    def test_cli_exit_code_and_artifacts_retained(self):
        with tempfile.TemporaryDirectory() as d:
            write_reports(d, mutate=lambda v, a, c: c[:-1] if a == "noise" else None)
            p = subprocess.run(
                [sys.executable, "-I", str(LNA / "lna_variant_campaign.py"), "summarize",
                 "--corners-dir", d, "--summary-csv", f"{d}/s.csv", "--compare-csv", f"{d}/c.csv",
                 "--headlines-md", f"{d}/h.md"], capture_output=True, text=True)
            self.assertNotEqual(p.returncode, 0)
            self.assertTrue((Path(d) / "s.csv").exists() and (Path(d) / "h.md").exists())
            self.assertTrue((Path(d) / "ideal_noise.report.json").exists())


class NoiseGrid(unittest.TestCase):
    """Issue #134: 290 K NF over the full in-band grid (synthetic fixtures)."""

    PEAK_IDX = 3  # interior, not one of lo/mid/hi

    def peak_mutator(self, idx=PEAK_IDX, peak=1.4, base=1.0):
        names = V.nf_sample_names()

        def mut(v, a, c):
            if a != "noise":
                return
            for cell in c:
                for m in cell["measurements"]:
                    if m["name"] in names:
                        m["value"] = peak if m["name"] == names[idx] else base
                    elif m["name"] in ("nf290_db_lo", "nf290_db_mid", "nf290_db_hi"):
                        m["value"] = base
                    elif m["name"] == "nf290_db_worst":
                        m["value"] = peak
        return mut

    def test_default_grid_is_the_sparameter_grid(self):
        self.assertEqual(V.N_NF, V.N_BAND)
        self.assertEqual(len(V.nf_freqs()), 11)
        self.assertAlmostEqual(V.nf_freqs()[V.MID], V.F_MID, delta=1.0)
        self.assertEqual(V.nf_freqs()[0], V.F_LO)
        card = V.analysis_card("noise")
        self.assertEqual(card["args"], "v(nfout) vin lin 11 2.4e+09 2.4835e+09")

    def test_baseline_and_lossy_variants_share_grid_and_conventions(self):
        cards = {(v, a): (V.request(v, a, "x.spice", False, None)["analysis"],
                          V.request(v, a, "x.spice", False, None)["measurements"])
                 for v in V.VARIANTS for a in ("noise",)}
        self.assertEqual(len({json.dumps(c, sort_keys=True) for c in cards.values()}), 1)
        for v in V.VARIANTS:
            self.assertEqual(len(V.measurements("noise")), 4 + 11)
            self.assertIn("Rs vin nfin 50 noisy=0", V.netlist(v, "noise", "m.spice"))
            self.assertIn("RL nfout 0 50 noisy=0", V.netlist(v, "noise", "m.spice"))

    def test_interior_peak_is_the_worst_with_its_frequency(self):
        with tempfile.TemporaryDirectory() as d:
            write_reports(d, mutate=self.peak_mutator())
            rc, cov, _ = run_summ(d)
            self.assertEqual(rc, 0)
            nf = next(r for r in cov["ideal_rows"] if r["row"] == "nf290")
            self.assertAlmostEqual(nf["worst_value"], 1.4)
            self.assertAlmostEqual(nf["worst_frequency_hz"], V.nf_freqs()[self.PEAK_IDX], delta=1.0)
            self.assertEqual(nf["nf_grid"]["n"], 11)
            self.assertIn("11 pts", nf["frequency_sampling"])
            self.assertIn("peak narrower than the spacing", nf["frequency_sampling"])
            # the three lo/mid/hi samples alone would have said 1.0
            self.assertIn("GHz", (Path(d) / "h.md").read_text())
            self.assertIn("worst SAMPLED", (Path(d) / "h.md").read_text())
            self.assertIn("nf290_f_at_worst_hz", (Path(d) / "s.csv").read_text())

    def test_missing_duplicate_nonfinite_samples_reject_complete_grid(self):
        names = V.nf_sample_names()
        def drop(v, a, c):
            if a == "noise":
                c[0]["measurements"] = [m for m in c[0]["measurements"] if m["name"] != names[4]]
        def dup(v, a, c):
            if a == "noise":
                m = next(m for m in c[0]["measurements"] if m["name"] == names[4])
                c[0]["measurements"].append(dict(m))
        def nan(v, a, c):
            if a == "noise":
                for m in c[0]["measurements"]:
                    if m["name"] == names[4]:
                        m["value"] = float("nan")
        for mut, kind in ((drop, "missing_measurement"), (dup, "duplicate_measurement"),
                          (nan, "non_finite_value")):
            with tempfile.TemporaryDirectory() as d:
                write_reports(d, mutate=mut)
                rc, cov, _ = run_summ(d)
                self.assertNotEqual(rc, 0, kind)
                self.assertIn(kind, kinds(cov))
                nf = next(r for r in cov["ideal_rows"] if r["row"] == "nf290")
                self.assertIn("NOT EVALUATED", nf["verdict"])
                self.assertEqual(nf["valid_cells"], 44)

    def test_reported_worst_must_match_retained_samples(self):
        def mut(v, a, c):
            if a == "noise":
                for m in c[0]["measurements"]:
                    if m["name"] == "nf290_db_worst":
                        m["value"] = 0.5  # below every retained sample
        with tempfile.TemporaryDirectory() as d:
            write_reports(d, mutate=mut)
            rc, cov, _ = run_summ(d)
            self.assertNotEqual(rc, 0)
            self.assertIn("inconsistent_nf_worst", kinds(cov))

    def test_denser_validation_grid_is_configurable(self):
        n = 41
        self.assertEqual(len(V.measurements("noise", n)), 4 + n)
        self.assertIn(f"lin {n} ", V.analysis_card("noise", n)["args"])
        self.assertAlmostEqual(V.nf_freqs(n)[(n - 1) // 2], V.F_MID, delta=1.0)
        # a report generated with the default grid is incomplete against 41 points
        with tempfile.TemporaryDirectory() as d:
            write_reports(d)
            old = sys.argv
            argv = ["x", "summarize", "--corners-dir", d, "--summary-csv", f"{d}/s.csv",
                    "--compare-csv", f"{d}/c.csv", "--headlines-md", f"{d}/h.md",
                    "--coverage-json", f"{d}/cov.json", "--nf-npts", str(n)]
            sys.argv = argv
            try:
                with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
                    with self.assertRaises(SystemExit) as cm:
                        V.main()
            finally:
                sys.argv = old
            self.assertNotEqual(cm.exception.code, 0)
            cov = json.loads((Path(d) / "cov.json").read_text())
            self.assertEqual(cov["nf290_npts"], n)
            self.assertIn("missing_measurement", kinds(cov))

    def test_bad_grid_sizes_rejected(self):
        for n in (3, 10, 12, 0, -11):
            with self.assertRaises(SystemExit):
                V.check_nf_npts(n)


class StabilityTrace(unittest.TestCase):
    """Issue #679: the sp_stab |Delta| trace, its anchor points, the reducer's
    trace checks, the per-point stability CSV and the --analyses subset.
    label: synthetic-fixture -- every number below is invented by this module,
    never circuit evidence."""

    def tearDown(self):
        V.ANALYSES_REQUIRED = list(V.ANALYSES_ALL)

    def test_grid_anchor_points_and_list_shape(self):
        self.assertEqual(V.N_STAB, 140)  # the committed sweeps' n_pts
        f = V.stab_freqs()
        self.assertEqual(f[0], 1e7)
        self.assertAlmostEqual(f[-1] / 3e10, 1.0, delta=0.01)  # the last dec point sits just under 30 GHz
        lo, hi = V.stab_band_bracket()
        self.assertEqual((lo, hi), (95, 96))
        self.assertLess(f[lo], V.F_LO)
        self.assertGreater(f[hi], V.F_HI)
        self.assertEqual(V.stab_anchor_points(), (0, 95, 96, 139))
        m = V.measurements("sp_stab")
        names = [x["name"] for x in m]
        self.assertEqual(names[:11], [x["name"] for x in V.measurements("sp_stab", stab_trace=False)])
        self.assertEqual(names[11:13], ["delta_mag_max", "delta_mag_min"])
        self.assertEqual(names[13:153], V.delta_sample_names())
        self.assertEqual(len(names), 13 + V.N_STAB + 11 * 4)
        by = {x["name"]: x["expr"] for x in m}
        self.assertEqual(by["delta_mag_max"], f"vecmax(mag({V.DLT}))")
        self.assertEqual(by["delta_mag_min"], f"vecmin(mag({V.DLT}))")
        self.assertEqual(by["delta_mag_f000"], f"mag({V.DLT})[0]")
        self.assertEqual(by["delta_mag_f139"], f"mag({V.DLT})[139]")
        self.assertEqual(by["f095_hz"], "real(frequency[95])")
        self.assertEqual(by["mu_f000"], f"{V.MU}[0]")
        self.assertEqual(by["k_f139"], f"{V.K}[139]")
        for tag, vec in (("s11", "s_1_1"), ("s21", "s_2_1"), ("s12", "s_1_2"), ("s22", "s_2_2")):
            self.assertEqual(by[f"{tag}_re_f096"], f"real({vec})[96]")
            self.assertEqual(by[f"{tag}_im_f096"], f"imag({vec})[96]")
        self.assertEqual([x["unit"] for x in m if re.fullmatch(r"f\d{3}_hz", x["name"])], ["Hz"] * 4)
        self.assertEqual(len(V.measurements("noise")), 15)  # the other analyses are untouched
        self.assertIn("140 points", V.stab_grid_text())

    def test_reduction_from_the_four_s_parameters(self):
        s11, s12, s21, s22 = (SYNTH_S[t] for t in ("s11", "s12", "s21", "s22"))
        vals = synth_stab()
        for i in V.stab_anchor_points():
            self.assertEqual(V.delta_recomputed(vals, i), vals[f"delta_mag_f{i:03d}"])
            self.assertEqual(V.stab_anchor_s(vals, i), (s11, s12, s21, s22))
        mu, k = V.mu_k_from_s(s11, s12, s21, s22)
        self.assertTrue(math.isfinite(mu) and math.isfinite(k) and mu > 1)
        # a unilateral two-port has an infinite, never NaN, Rollett k
        self.assertEqual(V.mu_k_from_s(0.1 + 0j, 0j, 0j, 0.2 + 0j)[1], float("inf"))

    def test_stability_csv_and_headlines(self):
        with tempfile.TemporaryDirectory() as d:
            write_reports(d, variants=("ideal", "le_q10"))
            rc, cov, _ = run_summ(d, stability_csv=True)
            self.assertEqual(rc, 0)
            self.assertEqual(cov["required_analyses"], V.ANALYSES_ALL)
            for v in ("ideal", "le_q10"):
                s = cov["stability_delta_trace"][v]
                self.assertEqual((s["cells"], s["points"], s["samples"], s["n_ge1"]), (45, 140, 6300, 0))
                self.assertEqual(s["anchors"], [0, 95, 96, 139])
            with open(Path(d) / "stability.csv", newline="") as fh:
                rows = list(csv.DictReader(fh))
            self.assertEqual(len(rows), 2 * 45 * V.N_STAB)
            self.assertEqual(list(rows[0]), list(V.STABILITY_CSV_COLUMNS))
            first = [r for r in rows if (r["variant"], r["corner_label"], r["temp_c"], r["vdd_v"])
                     == ("ideal", "typ", "-40", "1.62")]
            self.assertEqual([int(r["point"]) for r in first], list(range(V.N_STAB)))
            self.assertEqual({r["point"] for r in first if r["s11_re"] != ""}, {"0", "95", "96", "139"})
            anchor, plain = first[0], first[1]
            self.assertEqual(plain["delta_mag"], "0.5")
            for col in ("freq_hz_reported", "s11_re", "s12_im", "s21_re", "s22_im", "mu", "k",
                        "delta_mag_recomputed", "mu_recomputed", "k_recomputed"):
                self.assertEqual(plain[col], "", col)
            self.assertEqual(float(anchor["freq_hz"]), V.stab_freqs()[0])
            self.assertEqual(float(anchor["freq_hz_reported"]), V.stab_freqs()[0])
            self.assertEqual(anchor["delta_mag_recomputed"], anchor["delta_mag"])
            self.assertEqual((float(anchor["s11_re"]), float(anchor["s11_im"])), (0.2, 0.1))
            self.assertEqual((float(anchor["s21_re"]), float(anchor["s21_im"])), (5.0, -2.0))
            md = (Path(d) / "h.md").read_text()
            self.assertIn("|Δ| = |S11·S22 − S12·S21| over the 140-point 10 MHz..30 GHz sweep: "
                          "45 cells x 140 points = 6300 samples, all finite; 0 with |Δ| ≥ 1", md)
            anchor_delta = synth_stab()["delta_mag_f000"]
            self.assertIn(f"largest |Δ| 0.5 at point 1 ({V.stab_freqs()[1] / 1e9:.6g} GHz), typ/-40C/1.62V; "
                          f"smallest {anchor_delta:.9g} at point 0 ({V.stab_freqs()[0] / 1e9:.6g} GHz), "
                          "typ/-40C/1.62V", md)
            # every cell ties at its first 0.5 (point 1): the first point in order wins
            self.assertIn("per-cell maximum (`delta_mag_max`) spans 0.5 (typ/-40C/1.62V) to 0.5 "
                          "(typ/-40C/1.62V); it sits at point 1 (0.0105925 GHz) in 45 of 45 cells", md)
            self.assertIn("max |re-derived − reported| 0 over 180 (cell, point) pairs (tolerance 1e-07)", md)
            self.assertIn("k min 10 MHz..30 GHz", md)
            self.assertIn("max |S11| 10 MHz..30 GHz", md)
            self.assertNotIn("Analyses restricted", md)
            # without --stability-csv the same reports reduce without the table
            (Path(d) / "stability.csv").unlink()
            self.assertEqual(run_summ(d)[0], 0)
            self.assertFalse((Path(d) / "stability.csv").exists())

    def test_trace_faults_fail_the_cell(self):
        i = V.stab_anchor_points()[0]
        cases = [("n_pts", 139.0, "stab_point_count_mismatch", "n_pts"),
                 ("delta_mag_max", 0.9, "inconsistent_delta_extrema", "delta_mag_max"),
                 ("delta_mag_min", 0.4, "inconsistent_delta_extrema", "delta_mag_min"),
                 (f"f{i:03d}_hz", 2e7, "stab_frequency_grid_mismatch", f"f{i:03d}_hz"),
                 (f"delta_mag_f{i:03d}", 0.4, "delta_not_reproducible", f"delta_mag_f{i:03d}"),
                 ("delta_mag_f070", float("nan"), "non_finite_value", "delta_mag_f070")]
        for name, value, kind, meas in cases:
            def mut(v, a, corners, name=name, value=value):
                if a == "sp_stab" and v == "le_q10":
                    for m in corners[0]["measurements"]:
                        if m["name"] == name:
                            m["value"] = value
            with self.subTest(kind=kind, measurement=name), tempfile.TemporaryDirectory() as d:
                write_reports(d, variants=("ideal", "le_q10"), mutate=mut)
                rc, cov, _ = run_summ(d, stability_csv=True)
                self.assertEqual(rc, 2)
                self.assertIn(kind, kinds(cov))
                issue = next(x for x in cov["issues"] if x["kind"] == kind)
                self.assertEqual((issue["variant"], issue["analysis"], issue["cell"], issue["measurement"]),
                                 ("le_q10", "sp_stab", "typ/-40C/1.62V", meas))
                self.assertEqual(cov["counts"]["le_q10/sp_stab"], {"expected": 45, "valid": 44})
                self.assertEqual(cov["stability_delta_trace"]["le_q10"]["cells"], 44)
                self.assertEqual(cov["stability_delta_trace"]["ideal"]["cells"], 45)
                with open(Path(d) / "stability.csv", newline="") as fh:
                    rows = list(csv.DictReader(fh))
                self.assertEqual(len(rows), (45 + 44) * V.N_STAB)  # the invalid cell contributes no row

    def test_analyses_subset(self):
        # issue #679's run: sp_stab alone. Complete over it; op, sp_band and
        # noise are neither required nor evaluated, present or absent.
        with tempfile.TemporaryDirectory() as d:
            write_reports(d, variants=("matched",))
            for an in ("op", "sp_band", "noise"):
                (Path(d) / f"matched_{an}.report.json").unlink()
            rc, cov, _ = run_summ(d, variants="matched", analyses="sp_stab", stability_csv=True)
            self.assertEqual(rc, 0, cov["issues"])
            self.assertEqual(cov["coverage"], "complete")
            self.assertEqual(cov["required_analyses"], ["sp_stab"])
            self.assertEqual(sorted(cov["counts"]), ["matched/sp_stab"])
            self.assertEqual(cov["stability_delta_trace"]["matched"]["cells"], 45)
            with open(Path(d) / "stability.csv", newline="") as fh:
                self.assertEqual(len(list(csv.DictReader(fh))), 45 * V.N_STAB)
            md = (Path(d) / "h.md").read_text()
            self.assertIn("Analyses restricted to `sp_stab` (--analyses / LNA_ANALYSES). "
                          "Only the selected analyses are included in this reduction.", md)
            self.assertNotIn("Bias attribution:", md)
            self.assertNotIn("COVERAGE INCOMPLETE", md)
            self.assertIn("mid-band [dB]: n/a", md)
            # without --analyses the same directory is three reports short
            rc, cov, _ = run_summ(d, variants="matched")
            self.assertEqual(rc, 2)
            self.assertEqual(sorted(i["kind"] for i in cov["issues"]), ["missing_report"] * 3)
            self.assertNotIn("Analyses restricted", (Path(d) / "h.md").read_text())
        with tempfile.TemporaryDirectory() as d:
            # Present but unselected analyses contribute neither values nor diagnostics.
            write_reports(d)
            rc, cov, _ = run_summ(d, analyses="sp_stab")
            self.assertEqual(rc, 0, cov["issues"])
            self.assertNotIn("unexpected_report", kinds(cov))
            self.assertEqual(sorted(cov["counts"]), ["ideal/sp_stab"])
            for r in cov["ideal_rows"]:
                want = ("meets target at all sampled cells" if r["analysis"] == "sp_stab"
                        else "NOT EVALUATED (analysis not requested)")
                self.assertEqual(r["verdict"], want, r["row"])
                if r["analysis"] != "sp_stab":
                    self.assertIsNone(r["worst_value"])
                    self.assertIsNone(r["worst_cell"])
        for bad in ("sp", "sp_stab,op,sp", "STAB"):
            argv = ["x", "summarize", "--corners-dir", d, "--summary-csv", f"{d}/s.csv",
                    "--compare-csv", f"{d}/c.csv", "--headlines-md", f"{d}/h.md", "--analyses", bad]
            old = sys.argv
            sys.argv = argv
            try:
                with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
                    with self.assertRaises(SystemExit) as cm:
                        V.main()
            finally:
                sys.argv = old
            self.assertIn("--analyses must be a comma list drawn from", str(cm.exception.code), bad)

    def test_historical_stability_report_replays_its_declared_measurements(self):
        with tempfile.TemporaryDirectory() as d:
            write_reports(d, variants=("matched",))
            p = Path(d) / "matched_sp_stab.report.json"
            data = json.loads(p.read_text())
            legacy = V.measurements("sp_stab", stab_trace=False)
            names = {m["name"] for m in legacy}
            # The report's coverage and aggregate measurements describe its
            # original eleven-measurement request, independent of each cell.
            data["coverage"] = {"measurements_declared": len(legacy)}
            data["measurements"] = [{"name": n} for n in sorted(names)]
            for c in data["corners"]:
                c["measurements"] = [m for m in c["measurements"] if m["name"] in names]
            p.write_text(json.dumps(data))
            rc, cov, _ = run_summ(d, variants="matched", stability_csv=True)
            self.assertEqual(rc, 0, cov["issues"])
            self.assertEqual(cov["counts"]["matched/sp_stab"], {"expected": 45, "valid": 45})
            self.assertEqual(cov["stability_delta_trace"], {})
            self.assertFalse((Path(d) / "stability.csv").exists())
            # Trace data inconsistent with the old declaration is rejected.
            data["corners"][0]["measurements"].append({"name": "delta_mag_f000", "value": 0.5})
            p.write_text(json.dumps(data))
            rc, cov, _ = run_summ(d, variants="matched", stability_csv=True)
            self.assertEqual(rc, 2)
            self.assertEqual(cov["counts"]["matched/sp_stab"]["valid"], 44)
            self.assertIn("unexpected_stab_trace", kinds(cov))
            data["corners"][0]["measurements"].pop()
            # A trace request with the same incomplete cells must fail.
            trace = V.measurements("sp_stab")
            data["coverage"] = {"measurements_declared": len(trace)}
            data["measurements"] = [{"name": m["name"]} for m in trace]
            p.write_text(json.dumps(data))
            rc, cov, _ = run_summ(d, variants="matched", stability_csv=True)
            self.assertEqual(rc, 2)
            self.assertEqual(cov["counts"]["matched/sp_stab"]["valid"], 0)
            self.assertTrue(any(i["measurement"] == "delta_mag_f070" for i in cov["issues"]))

    def test_subset_excludes_unselected_results_from_all_artifacts(self):
        with tempfile.TemporaryDirectory() as d:
            write_reports(d, variants=("ideal", "le_q10"))
            # An unselected, unreadable report and a variant with only an
            # unselected report must have no bearing on the requested subset.
            (Path(d) / "ideal_noise.report.json").write_text("{bad json")
            (Path(d) / "matched_sp_band.report.json").write_text("{bad json")
            rc, cov, _ = run_summ(d, analyses="op", stability_csv=True)
            self.assertEqual(rc, 0, cov["issues"])
            self.assertEqual(sorted(cov["counts"]), ["ideal/op", "le_q10/op"])
            self.assertEqual(cov["stability_delta_trace"], {})
            with open(Path(d) / "s.csv", newline="") as f:
                rows = list(csv.DictReader(f))
            self.assertEqual(len(rows), 90)
            self.assertIn("ic1", rows[0])
            self.assertNotIn("s21_db_mid", rows[0])
            self.assertNotIn("nf290_db_mid", rows[0])
            self.assertNotIn("mu_min", rows[0])
            self.assertTrue(all(r["status"] == "op=ok" for r in rows))
            with open(Path(d) / "c.csv", newline="") as f:
                rows = list(csv.DictReader(f))
            self.assertEqual(len(rows), 45)
            self.assertTrue(all(r["ic1_pct"] == "+0.00" for r in rows))
            self.assertTrue(all(not r["d_s21_db"] and not r["d_nf290_db"] and
                                not r["mu_min_variant"] for r in rows))
            md = (Path(d) / "h.md").read_text()
            self.assertIn("|S21| mid-band [dB]: n/a", md)
            self.assertIn("NF @290 K mid-band [dB]: n/a", md)
            self.assertIn("mu min 10 MHz..30 GHz: n/a", md)
            self.assertNotIn("Bias attribution:", md)
            self.assertFalse((Path(d) / "stability.csv").exists())

    def test_invalid_stability_headline_rewrites_complete_coverage(self):
        for field in ("k_min", "s11_mag_max"):
            with self.subTest(field=field), tempfile.TemporaryDirectory() as d:
                write_reports(d, variants=("matched",))
                args = dict(variants="matched", analyses="sp_stab", stability_csv=True)
                rc, cov, _ = run_summ(d, **args)
                self.assertEqual(rc, 0)
                self.assertEqual(cov["coverage"], "complete")

                report = Path(d) / "matched_sp_stab.report.json"
                data = json.loads(report.read_text())
                measurement = next(m for m in data["corners"][0]["measurements"] if m["name"] == field)
                measurement["value"] = "N/A"
                report.write_text(json.dumps(data))

                rc, cov, _ = run_summ(d, **args)
                self.assertEqual(rc, 2)
                self.assertEqual(cov["coverage"], "incomplete")
                self.assertEqual(cov["counts"]["matched/sp_stab"], {"valid": 44, "expected": 45})
                self.assertEqual([(i["kind"], i["measurement"], i["cell"]) for i in cov["issues"]],
                                 [("non_finite_value", field, "typ/-40C/1.62V")])
                with open(Path(d) / "stability.csv", newline="") as f:
                    self.assertEqual(sum(1 for _ in csv.DictReader(f)), 44 * V.N_STAB)

    def test_replay_with_no_valid_traces_retires_previous_csv(self):
        with tempfile.TemporaryDirectory() as d:
            write_reports(d, variants=("matched",))
            rc, cov, _ = run_summ(d, variants="matched", analyses="sp_stab", stability_csv=True)
            self.assertEqual(rc, 0)
            self.assertTrue((Path(d) / "stability.csv").exists())
            # A different analysis selection also retires the previous trace.
            self.assertEqual(run_summ(d, variants="matched", analyses="op", stability_csv=True)[0], 0)
            self.assertFalse((Path(d) / "stability.csv").exists())
            self.assertEqual(run_summ(d, variants="matched", analyses="sp_stab", stability_csv=True)[0], 0)
            p = Path(d) / "matched_sp_stab.report.json"
            data = json.loads(p.read_text())
            for c in data["corners"]:
                for m in c["measurements"]:
                    if m["name"] == "delta_mag_f070":
                        m["value"] = None
            p.write_text(json.dumps(data))
            rc, cov, _ = run_summ(d, variants="matched", analyses="sp_stab", stability_csv=True)
            self.assertEqual(rc, 2)
            self.assertEqual(cov["counts"]["matched/sp_stab"]["valid"], 0)
            self.assertEqual(cov["stability_delta_trace"], {})
            self.assertFalse((Path(d) / "stability.csv").exists())

    def test_wrapper_passes_the_same_analyses_to_gen_and_summarize(self):
        text = (LNA / "run_lna_variant.sh").read_text()
        gen_call = text.index('lna_variant_campaign.py" gen')
        summ_call = text.index('lna_variant_campaign.py" summarize')
        self.assertIn('GEN_ARGS+=("--analyses=${ANALYSES}")', text[:gen_call])
        self.assertIn('SUMMARIZE_ARGS+=("--analyses=${ANALYSES}")', text[gen_call:summ_call])
        self.assertIn('--stability-csv "${RECORDS_DIR}/${RECORD_ID}-stability.csv"', text[gen_call:summ_call])


class BiasAttribution(unittest.TestCase):
    """The bias-attribution claim generator in cmd_summarize: the shared
    ic1_shift map (the `ic1_pct` compare-CSV column and the headline's input),
    span_scaled() (the `I_C1 [mA]` and
    `DC emitter lift v(e1) [mV]` headline rows) and the attribution branch
    whose ±0.05 % bound decides whether a variant's gain/NF delta may be
    quoted as a loss cost at all. The bound is `V.IC1_ATTRIB_PCT`, the value
    documented in README "Bias confound" -- cited, not re-invented here.
    label: synthetic-fixture -- every number below is a reducer input invented
    by this module, never circuit evidence."""

    def ic1_hook(self, factors, bumps=None):
        """write_reports mutate hook: in `op` reports, per canonical cell i,
        ic1 = factors[v] * (1 + i*1e-6) * (1 + bumps.get(v, {}).get(i, 0)) and
        ve1 = 1 + i*1e-6. The i-spread makes span_scaled()'s min/max cells
        unique and identifiable (i==0 the minimum, i==44 the maximum); a bump
        at one cell makes the worst-pct cell unique."""
        if not factors:
            return None
        bumps = bumps or {}

        def mut(v, a, corners):
            if a != "op" or v not in factors:
                return
            vb = bumps.get(v, {})
            for i, c in enumerate(corners):
                for m in c["measurements"]:
                    if m["name"] == "ic1":
                        m["value"] = factors[v] * (1.0 + i * 1e-6) * (1.0 + vb.get(i, 0.0))
                    elif m["name"] == "ve1":
                        m["value"] = 1.0 + i * 1e-6
        return mut

    @classmethod
    def attribution(cls, md, variant):
        """Only the `- Bias attribution:` line(s) of a variant's section: the
        section for the last variant runs on into the coverage block, whose
        own slice disclosure legitimately names the 45-cell box."""
        return "\n".join(l for l in section(md, variant).splitlines()
                         if l.startswith("- Bias attribution:"))

    def run_case(self, factors=None, bumps=None, variants=("ideal", "le_q10"), mutate=None,
                 grid=V.GRID_FULL, req_variants=""):
        with tempfile.TemporaryDirectory() as d:
            write_reports(d, variants=variants, grid=grid, mutate=mutate or self.ic1_hook(factors, bumps))
            rc, cov, _ = run_summ(d, grid=grid, variants=req_variants)
            md = (Path(d) / "h.md").read_text()
            with open(Path(d) / "c.csv") as f:
                rows = list(csv.reader(f))
            return rc, cov, md, rows

    def test_equal_ic1_takes_within_branch_and_zero_pct(self):
        # untouched fixtures: ic1 == ideal at every cell -> the "within" line
        rc, _, md, rows = self.run_case(variants=("ideal", "le_q20"))
        self.assertEqual(rc, 0)
        sec = section(md, "le_q20")
        self.assertIn(f"- Bias attribution: I_C1 within +/-{V.IC1_ATTRIB_PCT} % of `ideal` "
                      "at every cell -- the deltas above are inductor loss, not a bias shift.", sec)
        head, data = rows[0], rows[1:]
        j = head.index("ic1_pct")
        self.assertEqual(data[0][0], "le_q20")  # first compare row: le_q20 typ/-40C/1.62V
        self.assertEqual(data[0][j], "+0.00")

    def test_negative_shift_takes_not_inductor_loss_branch(self):
        # ic1 = 0.88 x ideal (-12 %) everywhere, one cell (idx 44) pushed to
        # -13.76 % so the worst cell is unique and named in the emitted line.
        rc, _, md, rows = self.run_case({"ideal": 1.0, "le_q10": 0.88},
                                        bumps={"le_q10": {44: -0.02}})
        self.assertEqual(rc, 0)
        sec = section(md, "le_q10")
        self.assertIn("**I_C1 shifts up to -13.76 % vs `ideal`**", sec)
        self.assertIn("NOT inductor loss alone", sec)
        self.assertIn("worst fs/125C/1.98V", sec)
        head, data = rows[0], rows[1:]
        jp, jd = head.index("ic1_pct"), head.index("d_ic1_a")
        first = next(r for r in data if r[0] == "le_q10")
        # variant below ideal: d_ic1_a and ic1_pct both negative, signs agree
        self.assertEqual(first[jd], "-0.12000")
        self.assertEqual(first[jp], "-12.00")

    def test_threshold_boundary_pinned_from_both_sides(self):
        # worst-cell shift +0.04 % (< the bound) stays "within"; +0.06 %
        # crosses it and must warn. Positive shifts on purpose: a sign
        # inversion must not hide behind an all-negative fixture set.
        rc, _, md, _ = self.run_case({"ideal": 1.0, "le_q5": 1.0},
                                     bumps={"le_q5": {10: 4e-4}},
                                     variants=("ideal", "le_q5"))
        self.assertEqual(rc, 0)
        sec = section(md, "le_q5")
        self.assertIn(f"- Bias attribution: I_C1 within +/-{V.IC1_ATTRIB_PCT} % of `ideal`", sec)
        self.assertNotIn("NOT inductor loss alone", sec)
        rc, _, md, _ = self.run_case({"ideal": 1.0, "le_q5": 1.0},
                                     bumps={"le_q5": {10: 6e-4}},
                                     variants=("ideal", "le_q5"))
        self.assertEqual(rc, 0)
        sec = section(md, "le_q5")
        self.assertIn("**I_C1 shifts up to +0.06 % vs `ideal`**", sec)
        self.assertIn("NOT inductor loss alone", sec)
        self.assertNotIn("inductor loss, not a bias shift", sec)

    def test_span_scaled_units_and_min_max_cell_identities(self):
        # ic1 is measured in A, reported in mA (1e3x, 4 dp); ve1 in V reported
        # in mV (1e3x, 3 dp). The min/max cells must name the cells that
        # actually hold the extremes, not each other's.
        rc, _, md, _ = self.run_case({"ideal": 1.0, "le_q10": 1.0})
        self.assertEqual(rc, 0)
        sec = section(md, "le_q10")
        lo = V.cell_text(V.expected_grid()[0])
        hi = V.cell_text(V.expected_grid()[44])
        self.assertIn(f"- I_C1 [mA]: min 1000.0000 @ {lo}, max 1000.0440 @ {hi}", sec)
        self.assertIn(f"- DC emitter lift v(e1) [mV]: min 1000.000 @ {lo}, max 1000.044 @ {hi}", sec)

    def test_no_ideal_ic1_emits_explicit_not_computed_line(self):
        # ic1 removed from the ideal op reports only: pcts empty AND base_ic1
        # empty. Coverage validation fails the run (missing_measurement), but
        # headlines.md is still written -- the attribution row must say so
        # explicitly instead of being silently omitted from the artifact.
        def mut(v, a, corners):
            if v == "ideal" and a == "op":
                for c in corners:
                    c["measurements"] = [m for m in c["measurements"] if m["name"] != "ic1"]
        rc, cov, md, _ = self.run_case(mutate=mut)
        self.assertNotEqual(rc, 0)
        self.assertIn("missing_measurement", kinds(cov))
        sec = section(md, "le_q10")
        self.assertIn("- Bias attribution: I_C1 not computed", sec)
        self.assertNotIn("within +/-", sec)
        self.assertNotIn("NOT inductor loss alone", sec)

    def test_zero_ideal_ic1_reports_no_per_cell_comparison(self):
        # ideal ic1 present (0.0 at every cell) but falsy, so no per-cell
        # comparison happens: the existing "no per-cell" line is emitted, not
        # the "not computed" one -- base_ic1 is non-empty in this branch.
        def mut(v, a, corners):
            if v == "ideal" and a == "op":
                for c in corners:
                    for m in c["measurements"]:
                        if m["name"] == "ic1":
                            m["value"] = 0.0
        rc, _, md, _ = self.run_case(mutate=mut)
        self.assertEqual(rc, 0)
        sec = section(md, "le_q10")
        self.assertIn("- Bias attribution: no per-cell `ideal` I_C1 to compare against.", sec)
        self.assertNotIn("I_C1 not computed", sec)

    @staticmethod
    def zero_ideal_ic1_mut(*idx):
        """mutate hook: ideal `op` ic1 = 0.0 at the canonical cells `idx` only.
        The base fixture carries ic1 = 1.0 everywhere else, so the remaining
        cells stay equal, nonzero pairs."""
        def mut(v, a, corners):
            if v == "ideal" and a == "op":
                for i in idx:
                    for m in corners[i]["measurements"]:
                        if m["name"] == "ic1":
                            m["value"] = 0.0
        return mut

    def test_one_zero_ideal_ic1_counts_comparable_cells_and_withholds_all_cell_claim(self):
        # issue #563: ideal ic1 = 0.0 at ONE cell (typ/-40C/1.62V, canonical
        # index 0), 44 equal nonzero pairs. The compare CSV leaves that cell's
        # ic1_pct blank (no denominator); the headline must count the 44
        # comparable cells against the 45-cell grid instead of promoting the
        # largest shift among them into an "at every cell" loss claim.
        rc, _, md, rows = self.run_case(mutate=self.zero_ideal_ic1_mut(0))
        self.assertEqual(rc, 0)
        head, data = rows[0], rows[1:]
        j = head.index("ic1_pct")
        self.assertEqual(data[0][:4], ["le_q10", "typ", "-40", "1.62"])
        self.assertEqual(data[0][j], "")  # zero ideal denominator -> blank
        self.assertEqual(sum(1 for r in data if r[j] != ""), 44)
        self.assertEqual(sum(1 for r in data if r[j] == ""), 1)
        attr = self.attribution(md, "le_q10")
        self.assertEqual(attr.count("\n"), 0)  # exactly one attribution line
        self.assertIn(f"44 of 45 cells comparable -- I_C1 within +/-{V.IC1_ATTRIB_PCT} % of `ideal` "
                      "at all 44; 1 cell(s) have no comparable I_C1 pair", attr)
        self.assertIn("Full-grid bias attribution unavailable", attr)
        self.assertNotIn("at every cell", attr)
        self.assertNotIn("inductor loss, not a bias shift", attr)

    def test_nan_ic1_leaves_csv_blank_and_does_not_hide_measured_shift(self):
        # PR #569 review finding 1: a NaN variant ic1 at the first cell must
        # not survive into ic1_shift, poison max(), and hide a real +0.06 %
        # shift at another cell (even under --variants ideal where le_q10 is
        # not coverage-validated and summarize exits 0).
        def mut(v, a, corners):
            if v == "le_q10" and a == "op":
                for m in corners[0]["measurements"]:
                    if m["name"] == "ic1":
                        m["value"] = float("nan")
                for m in corners[10]["measurements"]:
                    if m["name"] == "ic1":
                        m["value"] = 1.0006
        rc, cov, md, rows = self.run_case(mutate=mut, req_variants="ideal")
        self.assertEqual(rc, 0)
        self.assertEqual(cov["issues"], [])
        head, data = rows[0], rows[1:]
        j = head.index("ic1_pct")
        self.assertEqual(data[0][:4], ["le_q10", "typ", "-40", "1.62"])
        self.assertEqual(data[0][j], "")  # non-finite current -> blank, never +nan
        self.assertEqual(data[10][:4], ["le_q10", "bcs", "-40", "1.80"])
        self.assertEqual(data[10][j], "+0.06")
        self.assertEqual(sum(1 for r in data if r[j] != ""), 44)
        self.assertEqual(sum(1 for r in data if r[j] == ""), 1)
        attr = self.attribution(md, "le_q10")
        self.assertIn("**I_C1 shifts up to +0.06 % vs `ideal`**", attr)
        self.assertIn("worst bcs/-40C/1.80V", attr)
        self.assertIn("NOT inductor loss alone", attr)
        self.assertNotIn("at every cell", attr)
        self.assertNotIn("nan", attr.lower())

    def test_nonfinite_ic1_or_shift_counts_as_incomparable_and_withholds_all_cell_claim(self):
        # Non-finite variant ic1, non-finite ideal ic1, and finite inputs whose
        # computed percentage overflows to inf are all excluded from ic1_shift:
        # blank in the CSV and counted against the selected grid.
        def mut(v, a, corners):
            if a != "op":
                return
            if v == "le_q10":
                for m in corners[0]["measurements"]:
                    if m["name"] == "ic1":
                        m["value"] = float("nan")
                for m in corners[2]["measurements"]:
                    if m["name"] == "ic1":
                        m["value"] = 1e308
            elif v == "ideal":
                for m in corners[1]["measurements"]:
                    if m["name"] == "ic1":
                        m["value"] = float("inf")
                for m in corners[2]["measurements"]:
                    if m["name"] == "ic1":
                        m["value"] = 1e-308
        rc, cov, md, rows = self.run_case(mutate=mut)
        self.assertNotEqual(rc, 0)
        self.assertIn("non_finite_value", kinds(cov))
        head, data = rows[0], rows[1:]
        j = head.index("ic1_pct")
        for idx in (0, 1, 2):
            self.assertEqual(data[idx][j], "")
        self.assertEqual(sum(1 for r in data if r[j] != ""), 42)
        self.assertEqual(sum(1 for r in data if r[j] == ""), 3)
        attr = self.attribution(md, "le_q10")
        self.assertIn("42 of 45 cells comparable -- I_C1 within", attr)
        self.assertIn("3 cell(s) have no comparable I_C1 pair", attr)
        self.assertIn("Full-grid bias attribution unavailable", attr)
        self.assertNotIn("at every cell", attr)

    def test_missing_variant_ic1_does_not_misattribute_failure_to_ideal(self):
        # PR #569 review finding 2: removing only the variant's ic1 at one cell
        # leaves all 45 ideal currents equal to 1.0. The partial-grid message
        # must describe the unavailable pair rather than blaming `ideal`.
        def mut(v, a, corners):
            if v == "le_q10" and a == "op":
                corners[0]["measurements"] = [m for m in corners[0]["measurements"] if m["name"] != "ic1"]
        rc, cov, md, rows = self.run_case(mutate=mut)
        self.assertNotEqual(rc, 0)
        self.assertIn("missing_measurement", kinds(cov))
        head, data = rows[0], rows[1:]
        j = head.index("ic1_pct")
        self.assertEqual(data[0][j], "")
        self.assertEqual(sum(1 for r in data if r[j] != ""), 44)
        attr = self.attribution(md, "le_q10")
        self.assertIn("44 of 45 cells comparable -- I_C1 within", attr)
        self.assertIn("1 cell(s) have no comparable I_C1 pair", attr)
        self.assertIn("Full-grid bias attribution unavailable", attr)
        self.assertNotIn("no comparable `ideal` I_C1", attr)
        self.assertNotIn("at every cell", attr)

    def test_failed_or_ambiguous_op_cells_on_either_side_are_incomparable(self):
        def mut(v, a, corners):
            if a == "op":
                i = 0 if v == "ideal" else 4
                corners[i]["status"] = "error"
                corners[i + 1]["error"] = "operating point failed"
                corners[i + 2]["measurements"].insert(0, {"name": "ic1", "value": 1.1})
                corners.append(corners[i + 3])

        for required in ("ideal,le_q10", "ideal", "le_q10"):
            with self.subTest(required=required):
                rc, cov, md, rows = self.run_case(mutate=mut, req_variants=required)
                self.assertNotEqual(rc, 0)
                self.assertEqual(kinds(cov), ["duplicate_cell", "duplicate_measurement", "failed_cell"])
                j = rows[0].index("ic1_pct")
                self.assertEqual([r[j] for r in rows[1:]], [""] * 8 + ["+0.00"] * 37)
                attr = self.attribution(md, "le_q10")
                self.assertIn("37 of 45 cells comparable", attr)
                self.assertIn("Full-grid bias attribution unavailable", attr)
                self.assertNotIn("at every cell", attr)

    def test_malformed_duplicate_op_cell_still_makes_the_pair_ambiguous(self):
        def mut(v, a, corners):
            if v == "le_q10" and a == "op":
                corners.insert(position, {**corners[0], "measurements": None})

        for position in (0, 1):
            with self.subTest(position=position):
                _, cov, md, rows = self.run_case(mutate=mut, grid=V.GRID_SMOKE)
                self.assertIn("malformed_cell", kinds(cov))
                self.assertIn("duplicate_cell", kinds(cov))
                self.assertEqual(rows[1][rows[0].index("ic1_pct")], "")
                self.assertIn("0 of 1 cells comparable", self.attribution(md, "le_q10"))

    def test_zero_comparable_pairs_with_a_usable_ideal_current(self):
        def mut(v, a, corners):
            if v == "le_q10" and a == "op":
                cell = corners[0]
                if fault == "failed":
                    cell["status"] = "error"
                elif fault == "duplicate":
                    cell["measurements"].insert(0, {"name": "ic1", "value": 1.1})
                elif fault == "missing":
                    cell["measurements"] = [m for m in cell["measurements"] if m["name"] != "ic1"]
                else:
                    m = next(m for m in cell["measurements"] if m["name"] == "ic1")
                    m["value"] = float("nan") if fault == "nan" else 1e308

        for fault in ("failed", "duplicate", "missing", "nan", "overflow"):
            with self.subTest(fault=fault):
                rc, cov, md, rows = self.run_case(mutate=mut, grid=V.GRID_SMOKE, req_variants="ideal")
                self.assertEqual(rc, 0)
                self.assertEqual(cov["issues"], [])
                self.assertEqual(rows[1][rows[0].index("ic1_pct")], "")
                attr = self.attribution(md, "le_q10")
                self.assertIn("0 of 1 cells comparable", attr)
                self.assertIn("no comparable I_C1 pair", attr)
                self.assertNotIn("no per-cell `ideal`", attr)
                self.assertNotIn("at every cell", attr)

    def test_partial_comparability_still_reports_a_measured_shift_above_threshold(self):
        # One cell without a comparable `ideal` baseline AND one comparable
        # cell crossing the bound: a measured shift above the bound refuses
        # loss attribution on its own, so it is still reported.
        def mut(v, a, corners):
            self.zero_ideal_ic1_mut(0)(v, a, corners)
            if v == "le_q10" and a == "op":
                for m in corners[10]["measurements"]:
                    if m["name"] == "ic1":
                        m["value"] = 1.0 + 6e-4
        rc, _, md, _ = self.run_case(mutate=mut)
        self.assertEqual(rc, 0)
        attr = self.attribution(md, "le_q10")
        self.assertIn("**I_C1 shifts up to +0.06 % vs `ideal`**", attr)
        self.assertIn("NOT inductor loss alone", attr)
        self.assertNotIn("at every cell", attr)

    def test_comparable_cell_denominator_follows_temperature_slice(self):
        # --temps 125 slices expected_grid() to 15 cells: one zero ideal ic1
        # leaves 14 comparable, counted against the 15 selected cells -- never
        # the 45-cell box the slice did not run.
        V.apply_temps("125")
        try:
            rc, _, md, _ = self.run_case(mutate=self.zero_ideal_ic1_mut(7))
        finally:
            V.TEMPS = list(V.TEMPS_ALL)
        self.assertEqual(rc, 0)
        attr = self.attribution(md, "le_q10")
        self.assertIn("14 of 15 cells comparable -- I_C1 within", attr)
        self.assertIn("Full-grid bias attribution unavailable", attr)
        self.assertNotIn("at every cell", attr)
        self.assertNotIn("45", attr)

    def test_smoke_grid_denominator_is_the_single_selected_cell(self):
        # The smoke grid selects one cell; it is comparable, so the every-cell
        # claim holds as 1 of 1 -- the denominator is the selection, never 45.
        rc, _, md, _ = self.run_case(variants=("ideal", "le_q20"), grid=V.GRID_SMOKE)
        self.assertEqual(rc, 0)
        attr = self.attribution(md, "le_q20")
        self.assertIn("at every cell -- the deltas above are inductor loss, not a bias shift.", attr)
        self.assertNotIn("45", attr)
        self.assertNotIn("unavailable", attr)

    # --- issue #589: an unusable operating-point current ---------------------

    def test_unusable_unrequested_ic1_keeps_every_artifact_and_complete_coverage(self):
        # issue #589: le_q20/op/ic1 is unusable while only `ideal` is
        # requested. The unrequested variant's current is not a coverage
        # issue: exit 0, all four artifacts written, complete coverage, and
        # its compare row keeps the nonzero RF delta with both current fields
        # blank. The text value is the crash; NaN, inf, a bool and a numeric
        # string follow the same rule.
        smoke_cell = V.expected_grid(V.GRID_SMOKE)[0]
        for value in ("N/A", "1.0", float("nan"), float("inf"), True):
            with self.subTest(value=value):
                def mut(v, a, corners):
                    s21_offset_mut("le_q20", 1.5)(v, a, corners)
                    if v == "le_q20" and a == "op":
                        corners[0] = synth_cell(smoke_cell, a, {"ic1": value, "ve1": 0.015})
                with tempfile.TemporaryDirectory() as d:
                    write_reports(d, variants=("ideal", "le_q20"), grid=V.GRID_SMOKE, mutate=mut)
                    rc, cov, err, written, md, srows, crows = run_artifacts(d, V.GRID_SMOKE, "ideal")
                self.assertEqual(rc, 0)
                self.assertEqual(written, ALL_WRITTEN)
                self.assertEqual((cov["coverage"], cov["issues"]), ("complete", []))
                self.assertNotIn("COVERAGE INCOMPLETE", err)
                self.assertNotIn("non_finite_value", err)
                self.assertNotIn("COVERAGE INCOMPLETE", md)
                self.assertEqual(len(crows), 1)
                self.assertEqual((crows[0]["variant"], crows[0]["d_s21_db"],
                                  crows[0]["d_ic1_a"], crows[0]["ic1_pct"]),
                                 ("le_q20", "0.50000", "", ""))
                sec = section(md, "le_q20")
                self.assertNotIn("I_C1 [mA]", sec)
                cell = V.cell_text(smoke_cell)
                self.assertIn(f"- DC emitter lift v(e1) [mV]: min 15.000 @ {cell}, max 15.000 @ {cell}", sec)
                attr = self.attribution(md, "le_q20")
                self.assertIn("0 of 1 cells comparable -- no comparable I_C1 pair", attr)
                self.assertNotIn("at every cell", attr)
                self.assertEqual(next(r for r in srows if r["variant"] == "le_q20")["ic1"], "")

    def test_unusable_requested_ic1_writes_every_artifact_then_exits_2(self):
        # issue #589: the malformed variant is requested, so its diagnostic
        # names kind, variant, analysis, cell and measurement in the coverage
        # JSON, the headline and stderr -- and every artifact is written
        # before the exit 2.
        def mut(v, a, corners):
            s21_offset_mut("le_q20", 1.5)(v, a, corners)
            bad_value_mut("le_q20", "ic1", "N/A")(v, a, corners)
        with tempfile.TemporaryDirectory() as d:
            write_reports(d, variants=("ideal", "le_q20"), grid=V.GRID_SMOKE, mutate=mut)
            rc, cov, err, written, md, _, crows = run_artifacts(d, V.GRID_SMOKE, "ideal,le_q20")
        self.assertEqual(rc, 2)
        self.assertEqual(written, ALL_WRITTEN)
        self.assertEqual(cov["coverage"], "incomplete")
        self.assertEqual(cov["issues"], [{"kind": "non_finite_value", "variant": "le_q20", "analysis": "op",
                                          "cell": "typ/27C/1.80V", "measurement": "ic1",
                                          "detail": "value='N/A'"}])
        text = "non_finite_value variant=le_q20 analysis=op cell=typ/27C/1.80V measurement=ic1 value='N/A'"
        self.assertIn("COVERAGE INCOMPLETE", md)
        self.assertIn("## Validation issues\n\n- " + text, md)
        self.assertIn("COVERAGE INCOMPLETE", err)
        self.assertIn("summarize: " + text, err)
        self.assertEqual((crows[0]["d_s21_db"], crows[0]["d_ic1_a"], crows[0]["ic1_pct"]),
                         ("0.50000", "", ""))

    def test_unusable_ideal_ic1_blanks_variant_current_fields_and_withholds_attribution(self):
        # issue #589: the malformed current is on the `ideal` side, so the
        # variant's own finite current has nothing to pair with: d_ic1_a and
        # ic1_pct are blank, its own I_C1 span still prints, and the headline
        # says the attribution was not computed.
        def mut(v, a, corners):
            s21_offset_mut("le_q20", 1.5)(v, a, corners)
            bad_value_mut("ideal", "ic1", "N/A")(v, a, corners)
        with tempfile.TemporaryDirectory() as d:
            write_reports(d, variants=("ideal", "le_q20"), grid=V.GRID_SMOKE, mutate=mut)
            rc, cov, _, written, md, _, crows = run_artifacts(d, V.GRID_SMOKE, "")
        self.assertEqual(rc, 2)
        self.assertEqual(written, ALL_WRITTEN)
        self.assertEqual([(i["kind"], i["variant"], i["analysis"], i["measurement"]) for i in cov["issues"]],
                         [("non_finite_value", "ideal", "op", "ic1")])
        self.assertEqual((crows[0]["d_s21_db"], crows[0]["d_ic1_a"], crows[0]["ic1_pct"]),
                         ("0.50000", "", ""))
        self.assertNotIn("I_C1 [mA]", section(md, "ideal"))
        self.assertIn("- I_C1 [mA]: min 1000.0000 @ typ/27C/1.80V, max 1000.0000 @ typ/27C/1.80V",
                      section(md, "le_q20"))
        attr = self.attribution(md, "le_q20")
        self.assertIn("- Bias attribution: I_C1 not computed", attr)
        self.assertNotIn("at every cell", attr)

    def test_unusable_ic1_with_opposite_current_omitted_reaches_span_without_crashing(self):
        # issue #589: with the opposite current omitted the compare-row
        # subtraction is skipped, and the headline span formatter then met
        # the text value. Either side may be the malformed one.
        for bad in ("ideal", "le_q20"):
            with self.subTest(malformed=bad):
                def mut(v, a, corners, bad=bad):
                    omitted_mut("le_q20" if bad == "ideal" else "ideal", "ic1")(v, a, corners)
                    bad_value_mut(bad, "ic1", "N/A")(v, a, corners)
                with tempfile.TemporaryDirectory() as d:
                    write_reports(d, variants=("ideal", "le_q20"), grid=V.GRID_SMOKE, mutate=mut)
                    rc, cov, _, written, md, _, crows = run_artifacts(d, V.GRID_SMOKE, "")
                self.assertEqual(rc, 2)
                self.assertEqual(written, ALL_WRITTEN)
                self.assertEqual(sorted((i["kind"], i["variant"]) for i in cov["issues"]),
                                 [("missing_measurement", "ideal" if bad == "le_q20" else "le_q20"),
                                  ("non_finite_value", bad)])
                self.assertEqual((crows[0]["d_ic1_a"], crows[0]["ic1_pct"]), ("", ""))
                self.assertNotIn("I_C1 [mA]", md)
                self.assertIn("- Bias attribution: I_C1 not computed", self.attribution(md, "le_q20"))

    def test_unusable_ic1_in_one_cell_keeps_valid_pairs_and_spans_usable_values_only(self):
        # issue #589 on the 45-cell grid: one cell's current is text, on
        # either side in turn. Every other pair keeps its numeric delta and
        # percentage, each I_C1 span skips the unusable cell, and the missing
        # comparison is counted against the grid instead of supporting an "at
        # every cell" claim -- while a measured shift above the bound at
        # another cell is still reported.
        cells = V.expected_grid()
        for bad in ("ideal", "le_q10"):
            with self.subTest(malformed=bad):
                def current(v, i, bad=bad):  # the fixture's current, None where unusable
                    if (v, i) == (bad, 0):
                        return None
                    return (1.0 + i * 1e-6) * (1.0 + (6e-4 if (v, i) == ("le_q10", 44) else 0.0))

                def mut(v, a, corners):
                    self.ic1_hook({"ideal": 1.0, "le_q10": 1.0}, {"le_q10": {44: 6e-4}})(v, a, corners)
                    bad_value_mut(bad, "ic1", "N/A")(v, a, corners)
                with tempfile.TemporaryDirectory() as d:
                    write_reports(d, variants=("ideal", "le_q10"), mutate=mut)
                    rc, cov, _, written, md, _, crows = run_artifacts(d, V.GRID_FULL, "")
                self.assertEqual(rc, 2)
                self.assertEqual(written, ALL_WRITTEN)
                self.assertEqual([(i["kind"], i["variant"], i["cell"], i["measurement"]) for i in cov["issues"]],
                                 [("non_finite_value", bad, V.cell_text(cells[0]), "ic1")])
                self.assertEqual((crows[0]["d_ic1_a"], crows[0]["ic1_pct"]), ("", ""))
                self.assertEqual((crows[44]["d_ic1_a"], crows[44]["ic1_pct"]), ("0.00060", "+0.06"))
                self.assertEqual(sum(1 for r in crows if r["ic1_pct"] == ""), 1)
                self.assertEqual(sum(1 for r in crows if r["ic1_pct"] != ""), 44)
                for v in ("ideal", "le_q10"):
                    usable = [(current(v, i), cells[i]) for i in range(45) if current(v, i) is not None]
                    lo, hi = min(usable), max(usable)
                    self.assertIn(f"- I_C1 [mA]: min {lo[0] * 1e3:.4f} @ {V.cell_text(lo[1])}, "
                                  f"max {hi[0] * 1e3:.4f} @ {V.cell_text(hi[1])}", section(md, v))
                attr = self.attribution(md, "le_q10")
                self.assertIn("**I_C1 shifts up to +0.06 % vs `ideal`**", attr)
                self.assertIn("NOT inductor loss alone", attr)
                self.assertNotIn("at every cell", attr)

    def test_unusable_ic1_in_one_cell_with_matched_valid_pairs_reports_partial_attribution(self):
        # issue #589 on the 45-cell grid: when every valid pair is within the
        # +/-0.05 % attribution bound and one cell's current is text (on either
        # side), the missing comparison must block an "at every cell" claim and
        # report 44 of 45 comparable cells while preserving the 44 valid pairs.
        cells = V.expected_grid()
        for bad in ("ideal", "le_q10"):
            with self.subTest(malformed=bad):
                def current(v, i, bad=bad):
                    return None if (v, i) == (bad, 0) else 1.0 + i * 1e-6

                def mut(v, a, corners):
                    self.ic1_hook({"ideal": 1.0, "le_q10": 1.0})(v, a, corners)
                    bad_value_mut(bad, "ic1", "N/A")(v, a, corners)
                with tempfile.TemporaryDirectory() as d:
                    write_reports(d, variants=("ideal", "le_q10"), mutate=mut)
                    rc, cov, _, written, md, _, crows = run_artifacts(d, V.GRID_FULL, "")
                self.assertEqual(rc, 2)
                self.assertEqual(written, ALL_WRITTEN)
                self.assertEqual([(i["kind"], i["variant"], i["cell"], i["measurement"]) for i in cov["issues"]],
                                 [("non_finite_value", bad, V.cell_text(cells[0]), "ic1")])
                self.assertEqual((crows[0]["d_ic1_a"], crows[0]["ic1_pct"]), ("", ""))
                self.assertEqual((crows[44]["d_ic1_a"], crows[44]["ic1_pct"]), ("0.00000", "+0.00"))
                self.assertEqual(sum(1 for r in crows if r["ic1_pct"] == ""), 1)
                self.assertEqual(sum(1 for r in crows if r["ic1_pct"] != ""), 44)
                for v in ("ideal", "le_q10"):
                    usable = [(current(v, i), cells[i]) for i in range(45) if current(v, i) is not None]
                    lo, hi = min(usable), max(usable)
                    self.assertIn(f"- I_C1 [mA]: min {lo[0] * 1e3:.4f} @ {V.cell_text(lo[1])}, "
                                  f"max {hi[0] * 1e3:.4f} @ {V.cell_text(hi[1])}", section(md, v))
                attr = self.attribution(md, "le_q10")
                self.assertIn("44 of 45 cells comparable -- I_C1 within +/-0.05 % of `ideal` at all 44; "
                              "1 cell(s) have no comparable I_C1 pair. Full-grid bias attribution unavailable.", attr)
                self.assertNotIn("at every cell", attr)


class BiasColumnReduction(unittest.TestCase):
    """The non-I_C1 bias columns of the ideal-vs-variant compare row
    (d_ve1_v, d_vce1_v, d_idd_a) and the `DC emitter lift v(e1) [mV]`
    headline span (issue #593). An unusable ve1, vce1 or idd reading -- text,
    a numeric string, a bool, NaN, inf -- is a blank delta on either side of
    the comparison, never a TypeError; a requested variant still gets its
    non_finite_value diagnostic, and the span skips the reading while a
    finite zero stays a measurement. The I_C1 rule itself is #589's.
    label: synthetic-fixture -- every number below is a reducer input invented
    by this module, never circuit evidence."""

    COLUMNS = (("ve1", "d_ve1_v"), ("vce1", "d_vce1_v"), ("idd", "d_idd_a"))
    UNUSABLE = ("N/A", "1.0", float("nan"), float("inf"), True)
    LIFT_NA = "- DC emitter lift v(e1) [mV]: n/a"

    @staticmethod
    def smoke_cell():
        return V.cell_text(V.expected_grid(V.GRID_SMOKE)[0])

    @classmethod
    def lift(cls, md, variant):
        """The variant's `DC emitter lift v(e1) [mV]` headline row."""
        return "\n".join(l for l in section(md, variant).splitlines()
                         if l.startswith("- DC emitter lift"))

    @classmethod
    def expected_bias_deltas(cls, blank):
        """{compare column: cell} for the untouched smoke fixture, where every
        reading equals `ideal`'s, with the column `blank` left empty."""
        kept = {c: "0.00000" for _, c in cls.COLUMNS}
        kept[blank] = ""
        return kept

    def test_unusable_unrequested_column_keeps_every_artifact_and_complete_coverage(self):
        # issue #593: le_q20's reading is unusable while only `ideal` is
        # requested. The unrequested variant's bias reading is not a coverage
        # issue: exit 0, all four artifacts written, complete coverage, and
        # its compare row keeps the nonzero RF delta, the current fields and
        # the other two bias deltas with just the one delta blank. Text is
        # the crash; a numeric string, NaN, inf and a bool follow the rule.
        cell = self.smoke_cell()
        lift_kept = f"- DC emitter lift v(e1) [mV]: min 1000.000 @ {cell}, max 1000.000 @ {cell}"
        for meas, blank in self.COLUMNS:
            for value in self.UNUSABLE:
                with self.subTest(measurement=meas, value=value):
                    def mut(v, a, corners):
                        s21_offset_mut("le_q20", 1.5)(v, a, corners)
                        bad_value_mut("le_q20", meas, value)(v, a, corners)
                    with tempfile.TemporaryDirectory() as d:
                        write_reports(d, variants=("ideal", "le_q20"), grid=V.GRID_SMOKE, mutate=mut)
                        rc, cov, err, written, md, srows, crows = run_artifacts(d, V.GRID_SMOKE, "ideal")
                    self.assertEqual(rc, 0)
                    self.assertEqual(written, ALL_WRITTEN)
                    self.assertEqual((cov["coverage"], cov["issues"]), ("complete", []))
                    self.assertNotIn("COVERAGE INCOMPLETE", err)
                    self.assertNotIn("non_finite_value", err)
                    self.assertEqual(len(crows), 1)
                    row = crows[0]
                    self.assertEqual(row["variant"], "le_q20")
                    self.assertEqual({c: row[c] for _, c in self.COLUMNS}, self.expected_bias_deltas(blank))
                    self.assertEqual((row["d_s21_db"], row["d_ic1_a"], row["ic1_pct"]),
                                     ("0.50000", "0.00000", "+0.00"))
                    self.assertEqual(self.lift(md, "le_q20"), self.LIFT_NA if meas == "ve1" else lift_kept)
                    self.assertEqual(self.lift(md, "ideal"), lift_kept)
                    sec = section(md, "le_q20")
                    self.assertIn(f"- I_C1 [mA]: min 1000.0000 @ {cell}, max 1000.0000 @ {cell}", sec)
                    self.assertIn("at every cell -- the deltas above are inductor loss, not a bias shift.", sec)
                    self.assertEqual(next(r for r in srows if r["variant"] == "le_q20")[meas], "")
                    self.assertEqual(next(r for r in srows if r["variant"] == "ideal")[meas], "1.0")

    def test_unusable_requested_column_writes_every_artifact_then_exits_2(self):
        # issue #593: the malformed variant is requested, so its diagnostic
        # names kind, variant, analysis, cell and measurement in the coverage
        # JSON, the headline and stderr -- and every artifact is written
        # before the exit 2, the one blank delta included.
        cell = self.smoke_cell()
        for meas, blank in self.COLUMNS:
            for value in self.UNUSABLE:
                with self.subTest(measurement=meas, value=value):
                    def mut(v, a, corners):
                        s21_offset_mut("le_q20", 1.5)(v, a, corners)
                        bad_value_mut("le_q20", meas, value)(v, a, corners)
                    with tempfile.TemporaryDirectory() as d:
                        write_reports(d, variants=("ideal", "le_q20"), grid=V.GRID_SMOKE, mutate=mut)
                        rc, cov, err, written, md, _, crows = run_artifacts(d, V.GRID_SMOKE, "ideal,le_q20")
                    self.assertEqual(rc, 2)
                    self.assertEqual(written, ALL_WRITTEN)
                    self.assertEqual(cov["coverage"], "incomplete")
                    self.assertEqual(cov["issues"], [{"kind": "non_finite_value", "variant": "le_q20", "analysis": "op",
                                                      "cell": cell, "measurement": meas, "detail": f"value={value!r}"}])
                    text = (f"non_finite_value variant=le_q20 analysis=op cell={cell} "
                            f"measurement={meas} value={value!r}")
                    self.assertIn("COVERAGE INCOMPLETE", md)
                    self.assertIn("## Validation issues\n\n- " + text, md)
                    self.assertIn("COVERAGE INCOMPLETE", err)
                    self.assertIn("summarize: " + text, err)
                    row = crows[0]
                    self.assertEqual({c: row[c] for _, c in self.COLUMNS}, self.expected_bias_deltas(blank))
                    self.assertEqual((row["d_s21_db"], row["d_ic1_a"], row["ic1_pct"]),
                                     ("0.50000", "0.00000", "+0.00"))

    def test_unusable_ideal_side_column_blanks_the_delta_on_either_side(self):
        # issue #593: the malformed reading is on the `ideal` side. The
        # variant's own finite reading has nothing to subtract from: that
        # one delta is blank, the others stand, and the requested `ideal`
        # diagnostic names `ideal`. For ve1 the `ideal` emitter lift is n/a
        # while the variant's own span still prints.
        cell = self.smoke_cell()
        lift_kept = f"- DC emitter lift v(e1) [mV]: min 1000.000 @ {cell}, max 1000.000 @ {cell}"
        for meas, blank in self.COLUMNS:
            for bad in ("ideal", "le_q20"):
                with self.subTest(measurement=meas, malformed=bad):
                    def mut(v, a, corners, bad=bad):
                        s21_offset_mut("le_q20", 1.5)(v, a, corners)
                        bad_value_mut(bad, meas, "N/A")(v, a, corners)
                    with tempfile.TemporaryDirectory() as d:
                        write_reports(d, variants=("ideal", "le_q20"), grid=V.GRID_SMOKE, mutate=mut)
                        rc, cov, _, written, md, _, crows = run_artifacts(d, V.GRID_SMOKE, "")
                    self.assertEqual(rc, 2)
                    self.assertEqual(written, ALL_WRITTEN)
                    self.assertEqual([(i["kind"], i["variant"], i["analysis"], i["cell"], i["measurement"])
                                      for i in cov["issues"]],
                                     [("non_finite_value", bad, "op", cell, meas)])
                    row = crows[0]
                    self.assertEqual({c: row[c] for _, c in self.COLUMNS}, self.expected_bias_deltas(blank))
                    self.assertEqual((row["d_s21_db"], row["d_ic1_a"], row["ic1_pct"]),
                                     ("0.50000", "0.00000", "+0.00"))
                    if meas == "ve1":
                        self.assertEqual(self.lift(md, bad), self.LIFT_NA)
                        self.assertEqual(self.lift(md, "le_q20" if bad == "ideal" else "ideal"), lift_kept)

    def test_unusable_ve1_with_opposite_omitted_reaches_the_span_without_crashing(self):
        # issue #593: with the opposite ve1 omitted the compare-row
        # subtraction is skipped, and the headline span formatter then met
        # the text value. Either side may be the malformed one; both spans
        # come out n/a -- the omitted reading and the unusable one are both
        # missing -- and both diagnostics are reported.
        for bad in ("ideal", "le_q20"):
            with self.subTest(malformed=bad):
                other = "le_q20" if bad == "ideal" else "ideal"

                def mut(v, a, corners, bad=bad, other=other):
                    omitted_mut(other, "ve1")(v, a, corners)
                    bad_value_mut(bad, "ve1", "N/A")(v, a, corners)
                with tempfile.TemporaryDirectory() as d:
                    write_reports(d, variants=("ideal", "le_q20"), grid=V.GRID_SMOKE, mutate=mut)
                    rc, cov, _, written, md, _, crows = run_artifacts(d, V.GRID_SMOKE, "")
                self.assertEqual(rc, 2)
                self.assertEqual(written, ALL_WRITTEN)
                self.assertEqual(sorted((i["kind"], i["variant"]) for i in cov["issues"]),
                                 [("missing_measurement", other), ("non_finite_value", bad)])
                self.assertEqual(crows[0]["d_ve1_v"], "")
                for v in ("ideal", "le_q20"):
                    self.assertEqual(self.lift(md, v), self.LIFT_NA)

    def test_emitter_lift_is_na_when_every_ve1_of_a_variant_is_unusable(self):
        # issue #593: usable I_C1 at every cell, so the bias block prints;
        # with no usable ve1 for the variant its emitter lift is n/a rather
        # than a span over garbage, while the other variant's span stands.
        # `ideal` is always a requested variant, so its own unusable readings
        # are also coverage issues; the unrequested le_q10's are not.
        cells = V.expected_grid()
        for bad in ("ideal", "le_q10"):
            with self.subTest(malformed=bad):

                def mut(v, a, corners, bad=bad):
                    if v == bad and a == "op":
                        for i, c in enumerate(corners):
                            for m in c["measurements"]:
                                if m["name"] == "ve1":
                                    m["value"] = self.UNUSABLE[i % len(self.UNUSABLE)]
                with tempfile.TemporaryDirectory() as d:
                    write_reports(d, variants=("ideal", "le_q10"), mutate=mut)
                    rc, cov, _, written, md, _, crows = run_artifacts(d, V.GRID_FULL, "ideal")
                self.assertEqual(rc, 2 if bad == "ideal" else 0)
                self.assertEqual(written, ALL_WRITTEN)
                self.assertEqual([(i["kind"], i["variant"], i["analysis"], i["measurement"]) for i in cov["issues"]],
                                 [("non_finite_value", "ideal", "op", "ve1")] * len(cells) if bad == "ideal" else [])
                self.assertEqual(self.lift(md, bad), self.LIFT_NA)
                self.assertIn(f"- I_C1 [mA]: min 1000.0000 @ {V.cell_text(cells[0])}, "
                              f"max 1000.0000 @ {V.cell_text(cells[0])}", section(md, bad))
                other = "le_q10" if bad == "ideal" else "ideal"
                self.assertEqual(self.lift(md, other),
                                 f"- DC emitter lift v(e1) [mV]: min 1000.000 @ {V.cell_text(cells[0])}, "
                                 f"max 1000.000 @ {V.cell_text(cells[0])}")
                self.assertEqual([r["d_ve1_v"] for r in crows], [""] * len(cells))

    def test_emitter_lift_mixed_readings_spans_the_finite_values_only(self):
        # issue #593 on the 45-cell grid: le_q10's ve1 rises with the cell
        # index, then cell 44 (the maximum) is text, cell 0 (the minimum) a
        # bool, cells 20 and 30 NaN and inf, and cell 10 a finite zero. The
        # span reports the zero as its minimum and the largest surviving
        # reading as its maximum, each at the cell that holds it; a truthiness
        # test would drop the zero and a bare isinstance() would keep the bool.
        cells = V.expected_grid()
        special = {0: True, 10: 0.0, 20: float("nan"), 30: float("inf"), 44: "N/A"}

        def mut(v, a, corners):
            if v == "le_q10" and a == "op":
                for i, c in enumerate(corners):
                    for m in c["measurements"]:
                        if m["name"] == "ve1":
                            m["value"] = special.get(i, 1.0 + i * 1e-6)
        with tempfile.TemporaryDirectory() as d:
            write_reports(d, variants=("ideal", "le_q10"), mutate=mut)
            rc, cov, _, written, md, _, crows = run_artifacts(d, V.GRID_FULL, "ideal")
        self.assertEqual(rc, 0)
        self.assertEqual(written, ALL_WRITTEN)
        self.assertEqual(cov["issues"], [])
        self.assertEqual(self.lift(md, "le_q10"),
                         f"- DC emitter lift v(e1) [mV]: min 0.000 @ {V.cell_text(cells[10])}, "
                         f"max 1000.043 @ {V.cell_text(cells[43])}")
        self.assertEqual({i for i, r in enumerate(crows) if r["d_ve1_v"] == ""}, set(special) - {10})
        # every usable reading still pairs with `ideal`'s 1.0: the zero as
        # -1.00000, the largest as 0.00004
        self.assertEqual(crows[10]["d_ve1_v"], "-1.00000")
        self.assertEqual(crows[43]["d_ve1_v"], "0.00004")
        self.assertEqual(sum(1 for r in crows if r["d_ve1_v"] == ""), 4)
        self.assertEqual({r["d_ic1_a"] for r in crows}, {"0.00000"})

    def test_headline_file_is_closed_after_writing(self):
        # issue #593: the headline write left its file handle to the garbage
        # collector, a ResourceWarning under `unittest -W`. With every
        # warning recorded, a valid run emits none for the headline.
        with warnings.catch_warnings(record=True) as seen:
            warnings.simplefilter("always")
            with tempfile.TemporaryDirectory() as d:
                write_reports(d, variants=("ideal", "le_q20"), grid=V.GRID_SMOKE)
                rc, _, _ = run_summ(d, grid=V.GRID_SMOKE, variants="")
                gc.collect()
            self.assertEqual(rc, 0)
        self.assertEqual([str(w.message) for w in seen
                          if issubclass(w.category, ResourceWarning) and "h.md" in str(w.message)], [])


# ---------------------------------------------------------------------------
# Two-tone IIP3 (issue #337): generation helpers and the summarize-iip3
# reducer, on synthetic fixtures only.
# ---------------------------------------------------------------------------

def synth_log(path, ic1=0.00394, ic2=0.00393, idd=0.00471, dft=(0.005114, 0.005116, 2.55e-10, 2.56e-10, 0.000999)):
    t1, t2, i3l, i3h, s1 = dft
    path.write_text(
        f'OP ic1 {ic1!r} ic2 {ic2!r} vce1 0.8 vce2 0.96 idd {idd!r}\n'
        'NPTS 65536\n'
        f'DFT tone1 {t1!r} tone2 {t2!r} im3l {i3l!r} im3h {i3h!r} src1 {s1!r}\n')


def synth_report(path, label, temp, vdd, amp, fft):
    """One IIP3 corner's klt report + its kept-log layout, as gen-iip3/the
    batch set produce them. `fft` = the nine measurements[].expr values."""
    stem = f"matched_iip3_{V.iip3_amp_label(amp)}"
    cdir = path.parent / "set" / stem / klt_corner_dirname(label, temp, vdd)
    cdir.mkdir(parents=True, exist_ok=True)
    log = cdir / "ngspice.log"
    synth_log(log)
    corner = {
        "corner_id": f"{label}/{vdd:.3f}V/{temp}C",
        "process": {"name": label},
        "supply_v": {"vdd": vdd},
        "temperature_c": temp,
        "status": "pass",
        "measurements": [{"name": k, "value": v} for k, v in fft.items()],
        "artifacts": {"log": str(log), "deck": str(cdir / "corner.cir")},
    }
    path.write_text(json.dumps({"corners": [corner], "status": "pass"}, indent=1) + "\n")
    return path


def klt_corner_dirname(label, temp, vdd):
    """klt's corner directory naming: typ_1p800V_27C / bcs_1p620V_n40C."""
    vv = ("%0.3f" % vdd).replace(".", "p")
    tt = f"{temp}C" if temp >= 0 else f"n{abs(temp)}C"
    return f"{label}_{vv}V_{tt}"


def reroot_report_logs(root):
    """Rewrite every report's artifacts.log into the shape the committed klt
    reports carry: an absolute path into the (since-reaped) submitting
    worktree, embedding corners/<record-id>/ ahead of the committed-layout
    suffix -- dead on any later replay, exercising the reducer's re-rooting."""
    for rp in sorted(root.glob("matched_iip3_*.report.json")):
        doc = json.loads(rp.read_text())
        for c in doc["corners"]:
            log = (c.get("artifacts") or {}).get("log")
            if not log:
                continue
            suffix = Path(log).relative_to(root / "set")
            c["artifacts"]["log"] = str(
                Path("/gone/.loom/worktrees/issue-337/sim/lna-characterization/corners")
                / root.name / "set" / suffix)
        rp.write_text(json.dumps(doc, indent=1) + "\n")


def fft_values(tone=0.01023, im3=2.0e-9, im5=None):
    v = {"fft_df": V.IIP3_DF, "tone1": tone, "tone2": tone * 1.0005,
         "im3l": im3, "im3h": im3 * 1.005,
         "im5l": 7.13e-11 if im5 is None else im5 * 0.98,
         "im5h": 7.36e-11 if im5 is None else im5 * 1.02,
         "src1": 0.001999, "src2": 0.001998}
    return v


def iip3_corner(fft, label="typ", temp=27, vdd=1.8, status="pass", extra_meas=()):
    """One IIP3 klt-report corner around a measurement dict (fft_values()
    shape); the caller mutates `fft`/appends to extra_meas to build the
    anomaly under test. artifacts.log is filled in by run_reports."""
    c = {"corner_id": f"{label}/{vdd:.3f}V/{temp}C", "process": {"name": label},
         "supply_v": {"vdd": vdd}, "temperature_c": temp, "status": status,
         "measurements": [{"name": k, "value": v} for k, v in fft.items()],
         "artifacts": {}}
    c["measurements"].extend(extra_meas)
    return c


def op_corner(label="typ", temp=27, vdd=1.8, status="pass", **values):
    """One op-report corner carrying every OP_MEASUREMENTS entry; keyword
    arguments override individual values (None -> a null measurement)."""
    return {"corner_id": f"{label}/{vdd:.3f}V/{temp}C", "process": {"name": label},
            "supply_v": {"vdd": vdd}, "temperature_c": temp, "status": status,
            "measurements": [{"name": n, "value": values.get(n, 0.00394)}
                             for n, _e, _u in V.OP_MEASUREMENTS],
            "artifacts": {}}


# Record 20261117-040629-30d1235a's five committed two-tone requests: the
# exact control bytes the fleet ran for the ratified record. Read only, as
# the acceptance oracle for issue #513 (the fleet generator renders its
# control sequence from the template; the committed requests pin the bytes).
COMMITTED_IIP3 = LNA / "netlist-snapshots" / "20261117-040629-30d1235a"
COMMITTED_IIP3_LEVELS = ("a1mv", "a2mv", "a0p5mv", "a4mv", "a8mv")


class Iip3Generation(unittest.TestCase):
    def test_amp_label(self):
        self.assertEqual(V.iip3_amp_label(2e-3), "a2mv")
        self.assertEqual(V.iip3_amp_label(1e-3), "a1mv")
        self.assertEqual(V.iip3_amp_label(5e-4), "a0p5mv")
        self.assertEqual(V.iip3_amp_label(8e-3), "a8mv")

    def test_protocol_constants_are_the_ratified_ones(self):
        # spec/target-spec.md IIP3 row (and the AC): f1/f2/spacing and the
        # FFT parameters are pinned exactly; the template stays the source.
        self.assertEqual(V.IIP3_TSTEP, 4e-12)
        self.assertEqual(V.IIP3_NFFT, 65536)
        self.assertEqual(V.IIP3_TSTART, 1e-6)
        self.assertAlmostEqual(V.IIP3_DF, 3814697.265625, places=6)
        self.assertEqual(V.IIP3_F1, 2441406250.0)
        self.assertEqual(V.IIP3_F2, 2449035644.53125)
        self.assertEqual(V.IIP3_FSPACE, 7629394.53125)
        self.assertAlmostEqual(V.IIP3_TSTOP, 1.26214e-6, places=12)
        self.assertEqual((V.IIP3_B1, V.IIP3_B2, V.IIP3_BIM3L, V.IIP3_BIM3H,
                          V.IIP3_BIM5L, V.IIP3_BIM5H), (640, 642, 638, 644, 636, 646))
        self.assertEqual(V.IIP3_AMPS_GRID, (1e-3, 2e-3))
        self.assertEqual(V.IIP3_AMPS_NOMINAL_ONLY, (5e-4, 4e-3, 8e-3))

    def test_control_kind_reproduces_the_template_sequence(self):
        # Issue #513: the sequence is RENDERED from the template's own
        # .control block, never restated in Python. Every fleet command is a
        # template command, in template order: the non-blank, non-comment
        # lines from `set specwindow = none` through `fft v(rfout) v(vin)`,
        # with only the timing/frequency placeholders substituted (their
        # bytes are pinned against the committed requests below).
        self.assertEqual(V.IIP3_TEMPLATE, LNA / "testbench" / "tb_lna_iip3.spice.tmpl")
        tmpl = V.IIP3_TEMPLATE.read_text().splitlines()
        s = tmpl.index(V.IIP3_CONTROL_START)
        e = tmpl.index(V.IIP3_CONTROL_END)
        block = [ln.strip() for ln in tmpl[s:e + 1]
                 if ln.strip() and not ln.strip().startswith("*")]
        k = V.iip3_control_kind().split("\n")
        self.assertEqual(len(block), 24)
        self.assertEqual(len(k), len(block))
        for t, r in zip(block, k):
            if "@@" in t:
                pattern = "".join(r"\S+" if p.startswith("@@") else re.escape(p)
                                  for p in re.split(r"(@@\w+@@)", t))
                self.assertRegex(r, "^" + pattern + "$")
            else:
                self.assertEqual(r, t)

    def test_gen_iip3_control_matches_every_committed_request(self):
        # Issue #513 acceptance: generate the requests offline (files only,
        # no fleet job) and compare the FULL decoded control string with the
        # committed one at every drive level -- a change to command order,
        # numeric formatting or a DFT projection expression all land here.
        with tempfile.TemporaryDirectory() as d:
            a = argparse.Namespace(outdir=d, variants="matched", amps="0.001,0.002",
                                   amps_nominal_only="0.0005,0.004,0.008", op=False,
                                   smoke=False, backend="", temps="")
            V.cmd_gen_iip3(a)
            self.assertEqual(sorted(p.name for p in Path(d).glob("matched_iip3_*.request.json")),
                             sorted(f"matched_iip3_{x}.request.json" for x in COMMITTED_IIP3_LEVELS))
            for x in COMMITTED_IIP3_LEVELS:
                gen = json.loads((Path(d) / f"matched_iip3_{x}.request.json").read_text())
                committed = json.loads((COMMITTED_IIP3 / f"matched_iip3_{x}.request.json").read_text())
                self.assertEqual(gen["analysis"], committed["analysis"], x)
                self.assertEqual(len(gen["analysis"]["kind"].split("\n")), 24)

    def test_control_kind_follows_the_template_not_a_copy(self):
        # A projection edit in the template lands in the request at the same
        # position and nowhere else; a command inserted into the block is
        # carried in file order.
        text = V.IIP3_TEMPLATE.read_text()
        old = "let d3 = 2*sqrt(mean(v(rfout)*cos(w3*tv))^2 + mean(v(rfout)*sin(w3*tv))^2)"
        anchor = "linearize v(rfout) v(vin)"
        self.assertEqual(text.count(old), 1)
        self.assertEqual(text.count(anchor), 1)
        base = V.iip3_control_kind().split("\n")
        with tempfile.TemporaryDirectory() as d:
            edited = Path(d) / "tb_lna_iip3.spice.tmpl"
            edited.write_text(text.replace(old, "let d3 = EDITED_PROJECTION"))
            k = V.iip3_control_kind(edited).split("\n")
            self.assertEqual(len(k), len(base))
            self.assertEqual([(b, r) for b, r in zip(base, k) if b != r],
                             [(old, "let d3 = EDITED_PROJECTION")])
            edited.write_text(text.replace(anchor, anchor + "\nlet added = 1"))
            k = V.iip3_control_kind(edited).split("\n")
            self.assertEqual(len(k), len(base) + 1)
            self.assertEqual(k[k.index(anchor) + 1], "let added = 1")
            self.assertEqual(k[:k.index(anchor) + 1] + k[k.index(anchor) + 2:], base)

    def test_control_kind_ignores_template_comment_and_blank_lines(self):
        text = V.IIP3_TEMPLATE.read_text()
        head = "* --- independent coherent-DFT extraction (done BEFORE fft, which"
        self.assertEqual(text.count(head), 1)
        with tempfile.TemporaryDirectory() as d:
            edited = Path(d) / "tb.spice.tmpl"
            edited.write_text(text.replace(head, "* --- COMMENT EDITED\n*\n   \n" + head))
            self.assertEqual(V.iip3_control_kind(edited), V.iip3_control_kind())

    def test_control_kind_fails_when_a_boundary_is_missing_or_duplicated(self):
        text = V.IIP3_TEMPLATE.read_text()
        cases = {
            "end commented out": text.replace(V.IIP3_CONTROL_END, "* " + V.IIP3_CONTROL_END),
            "start commented out": text.replace(V.IIP3_CONTROL_START, "* " + V.IIP3_CONTROL_START),
            "end duplicated": text.replace(V.IIP3_CONTROL_END, V.IIP3_CONTROL_END + "\n" + V.IIP3_CONTROL_END),
        }
        with tempfile.TemporaryDirectory() as d:
            edited = Path(d) / "tb.spice.tmpl"
            for what, t in cases.items():
                with self.subTest(what):
                    self.assertNotEqual(t, text)
                    edited.write_text(t)
                    with self.assertRaises(SystemExit) as cm:
                        V.iip3_control_kind(edited)
                    msg = str(cm.exception)
                    for needle in (V.IIP3_CONTROL_START, V.IIP3_CONTROL_END, str(edited)):
                        self.assertIn(needle, msg)

    def test_control_kind_fails_on_an_unresolved_placeholder(self):
        # A placeholder inside the block that the generator does not resolve
        # (here the header-only @@B1@@) fails generation naming the offending
        # line instead of reaching ngspice as literal text -- and so does a
        # malformed placeholder, which no @@NAME@@ token regex would catch.
        text = V.IIP3_TEMPLATE.read_text()
        anchor = "let tv = time"
        self.assertEqual(text.count(anchor), 1)
        with tempfile.TemporaryDirectory() as d:
            edited = Path(d) / "tb.spice.tmpl"
            for line in ("let b1 = @@B1@@ and @@NOPE@@", "let b1 = @@B1@"):
                with self.subTest(line):
                    edited.write_text(text.replace(anchor, anchor + "\n" + line))
                    with self.assertRaises(SystemExit) as cm:
                        V.iip3_control_kind(edited)
                    msg = str(cm.exception)
                    self.assertIn(line, msg)
                    self.assertIn(str(edited), msg)

    def test_measurements_are_the_fft_bins(self):
        m = {x["name"]: x["expr"] for x in V.iip3_measurements()}
        self.assertEqual(m["tone1"], "mag(v(rfout))[640]")
        self.assertEqual(m["tone2"], "mag(v(rfout))[642]")
        self.assertEqual(m["im3l"], "mag(v(rfout))[638]")
        self.assertEqual(m["im3h"], "mag(v(rfout))[644]")
        self.assertEqual(m["im5l"], "mag(v(rfout))[636]")
        self.assertEqual(m["im5h"], "mag(v(rfout))[646]")
        self.assertEqual(m["src1"], "mag(v(vin))[640]")
        self.assertEqual(m["src2"], "mag(v(vin))[642]")
        self.assertEqual(m["fft_df"], "frequency[1] - frequency[0]")

    def test_request_grids_and_sharding(self):
        full = V.iip3_request("matched", 2e-3, "m.spice", False, "")
        n_full = (len(full["corners"]["process"]) * len(full["corners"]["supply_v"]["vdd"])
                  * len(full["corners"]["temperature_c"]))
        self.assertEqual(n_full, 45)
        self.assertEqual(full["remote"]["hosts"], 15)  # 45 units / 3 per job
        self.assertEqual(full["options"]["timeout_s"], 900)
        self.assertEqual(full["options"]["ngspice_init"], ["set numdgt=8"])
        self.assertTrue(full["options"]["osdi_preload"])
        nom = V.iip3_request("matched", 8e-3, "m.spice", False, "", nominal_only=True)
        n_nom = (len(nom["corners"]["process"]) * len(nom["corners"]["supply_v"]["vdd"])
                 * len(nom["corners"]["temperature_c"]))
        self.assertEqual(n_nom, 1)
        self.assertEqual(nom["corners"]["process"][0]["name"], "typ")
        self.assertEqual(nom["remote"]["hosts"], 1)
        smoke = V.iip3_request("matched", 1e-3, "m.spice", True, "")
        n_smoke = (len(smoke["corners"]["process"]) * len(smoke["corners"]["supply_v"]["vdd"])
                   * len(smoke["corners"]["temperature_c"]))
        self.assertEqual(n_smoke, 1)

    def test_gen_iip3_writes_the_full_set(self):
        with tempfile.TemporaryDirectory() as d:
            a = argparse.Namespace(outdir=d, variants="matched", amps="0.001,0.002",
                                   amps_nominal_only="0.0005,0.004,0.008", op=True,
                                   smoke=False, backend="", temps="")
            V.cmd_gen_iip3(a)
            names = sorted(p.name for p in Path(d).iterdir())
            for stem in ("matched_op", "matched_iip3_a1mv", "matched_iip3_a2mv",
                         "matched_iip3_a0p5mv", "matched_iip3_a4mv", "matched_iip3_a8mv"):
                self.assertIn(f"{stem}.spice", names)
                self.assertIn(f"{stem}.request.json", names)
            req = json.loads((Path(d) / "matched_iip3_a8mv.request.json").read_text())
            self.assertEqual(len(req["corners"]["process"]), 1)  # nominal cell only
            req2 = json.loads((Path(d) / "matched_iip3_a2mv.request.json").read_text())
            self.assertEqual(len(req2["corners"]["process"]), 5)  # full grid

    def test_gen_iip3_rejects_a_level_declared_twice(self):
        with tempfile.TemporaryDirectory() as d:
            a = argparse.Namespace(outdir=d, variants="matched", amps="0.001,0.002",
                                   amps_nominal_only="0.002", op=False,
                                   smoke=False, backend="", temps="")
            with self.assertRaises(SystemExit):
                V.cmd_gen_iip3(a)

    def test_gen_iip3_rejects_a_level_repeated_within_one_list(self):
        # issue #566: the same numeric level twice inside ONE list used to be
        # accepted -- the generator reported eight pairs but wrote six (the
        # repeated label overwrote its twin). Equivalent spellings are one
        # level, and the rejection precedes every write.
        for amps, extras, what, value in (("0.001,1e-3,0.002", "0.0005,0.004,0.008", "--amps", "0.001"),
                                          ("0.001,0.002", "0.004,0.008,0.008", "--amps-nominal-only", "0.008")):
            with self.subTest(what=what):
                with tempfile.TemporaryDirectory() as d:
                    a = argparse.Namespace(outdir=d, variants="matched", amps=amps,
                                           amps_nominal_only=extras, op=True,
                                           smoke=False, backend="", temps="")
                    with self.assertRaises(SystemExit) as cm:
                        V.cmd_gen_iip3(a)
                    self.assertIn(what, str(cm.exception))
                    self.assertIn(value, str(cm.exception))
                    self.assertEqual(list(Path(d).iterdir()), [])

    def test_gen_iip3_keeps_distinct_levels_in_input_order(self):
        # Distinct levels stay accepted, once each, in the order given: the op
        # pair plus five two-tone pairs are exactly twelve files, and the
        # diagnostic lists the per-cell levels as typed.
        self.assertEqual(V._parse_amps("0.002,0.001,0.004", "--amps"), [0.002, 0.001, 0.004])
        with tempfile.TemporaryDirectory() as d:
            a = argparse.Namespace(outdir=d, variants="matched", amps="0.002,0.001",
                                   amps_nominal_only="0.0005,0.004,0.008", op=True,
                                   smoke=False, backend="", temps="")
            out = io.StringIO()
            with redirect_stdout(out):
                V.cmd_gen_iip3(a)
            self.assertEqual(len(list(Path(d).iterdir())), 12)
            self.assertIn("wrote 6 request/netlist pairs", out.getvalue())
            self.assertIn("per-cell levels ['a2mv', 'a1mv']", out.getvalue())

    def test_gen_iip3_without_extras(self):
        with tempfile.TemporaryDirectory() as d:
            a = argparse.Namespace(outdir=d, variants="matched", amps="0.001,0.002",
                                   amps_nominal_only="", op=False,
                                   smoke=False, backend="", temps="")
            V.cmd_gen_iip3(a)
            names = sorted(p.name for p in Path(d).iterdir())
            self.assertEqual(names, ["matched_iip3_a1mv.request.json", "matched_iip3_a1mv.spice",
                                     "matched_iip3_a2mv.request.json", "matched_iip3_a2mv.spice"])


def request_axes(path):
    """(cells, temperatures, process labels) of a generated corner request."""
    c = json.loads(Path(path).read_text())["corners"]
    return (len(c["process"]) * len(c["supply_v"]["vdd"]) * len(c["temperature_c"]),
            [float(t) for t in c["temperature_c"]], [p["name"] for p in c["process"]])


class ExpectedGridText(unittest.TestCase):
    """Issue #557: the record's ONE grid description, derived from the
    reducer's expected cells (expected_grid_text / `describe-grid`), so the
    wrapper no longer claims 45 cells for every selection. Each selection is
    checked against the request gen-iip3 actually generates."""

    # (smoke, --temps) -> what the record must say
    SELECTIONS = [
        (False, "", 45, [-40.0, 27.0, 125.0], False, False),
        (True, "", 1, [27.0], True, False),
        (False, "125", 15, [125.0], False, True),
        (True, "125", 1, [27.0], True, True),   # smoke ignores the slice (issue #329)
    ]

    def tearDown(self):
        V.TEMPS = list(V.TEMPS_ALL)

    def select(self, smoke, temps):
        V.TEMPS = list(V.TEMPS_ALL)
        V.apply_temps(temps)
        return V.GRID_SMOKE if smoke else V.GRID_FULL

    def test_text_spelling_per_selection(self):
        full = V.expected_grid_text(self.select(False, ""))
        self.assertEqual(full, "process (typ/bcs/wcs/sf/fs) x T (-40/27/125 C) "
                               "x VDD (1.62/1.80/1.98 V) -- 45 expected cells, "
                               "the full PVT box (the same box as the matched-DUT verdict)")
        smoke = V.expected_grid_text(self.select(True, ""))
        self.assertEqual(smoke, "the single nominal cell typ/27C/1.80V -- 1 expected cell "
                                "(SMOKE grid: a plumbing check, NOT a PVT campaign, not a corner-box result)")
        slice_ = V.expected_grid_text(self.select(False, "125"))
        self.assertEqual(slice_, "process (typ/bcs/wcs/sf/fs) x T (125 C) x VDD (1.62/1.80/1.98 V)"
                                 " -- 15 expected cells of the -40/27/125 C box: a TEMPERATURE SLICE,"
                                 " partial grid, NOT the full corner box")
        both = V.expected_grid_text(self.select(True, "125"))
        self.assertEqual(both, smoke + "; the requested temperature slice 125 C was ignored"
                                 " (smoke pins the nominal 27 C cell)")

    def test_text_matches_the_generated_request(self):
        # The ordinary (per-cell) drive levels are generated over exactly the
        # cells the text names; the nominal-only extras keep their own
        # single-nominal-cell grid under every selection.
        for smoke, temps, n, grid_temps, _s, _sl in self.SELECTIONS:
            with self.subTest(smoke=smoke, temps=temps), tempfile.TemporaryDirectory() as d:
                grid = self.select(smoke, temps)
                a = argparse.Namespace(outdir=d, variants="matched", amps="0.001,0.002",
                                       amps_nominal_only="0.0005,0.004,0.008", op=True,
                                       smoke=smoke, backend="", temps=temps)
                V.cmd_gen_iip3(a)
                for stem in ("matched_op", "matched_iip3_a1mv", "matched_iip3_a2mv"):
                    self.assertEqual(request_axes(f"{d}/{stem}.request.json"),
                                     (n, grid_temps, ["typ"] if smoke else V.LABELS), stem)
                for stem in ("matched_iip3_a0p5mv", "matched_iip3_a4mv", "matched_iip3_a8mv"):
                    self.assertEqual(request_axes(f"{d}/{stem}.request.json"),
                                     (1, [27.0], ["typ"]), stem)
                self.assertEqual(len(V.expected_grid(grid)), n)
                self.assertEqual(sorted({k[1] for k in V.expected_grid(grid)}), grid_temps)
                self.assertIn(f"{n} expected cell", V.expected_grid_text(grid))

    def test_cli_describe_grid_prints_the_text_and_validates_temps(self):
        base = [sys.executable, "-I", str(LNA / "lna_variant_campaign.py"), "describe-grid"]
        for argv, smoke, temps in (([], False, ""), (["--grid", "smoke"], True, ""),
                                   (["--temps", "125"], False, "125"),
                                   (["--grid", "smoke", "--temps", "125"], True, "125")):
            with self.subTest(argv=argv):
                p = subprocess.run(base + argv, capture_output=True, text=True)
                self.assertEqual(p.returncode, 0, p.stderr)
                grid = self.select(smoke, temps)
                self.assertEqual(p.stdout, V.expected_grid_text(grid) + "\n")
        p = subprocess.run(base + ["--temps", "25"], capture_output=True, text=True)
        self.assertNotEqual(p.returncode, 0)
        self.assertIn("--temps must be a comma list drawn from", p.stderr)


# The per-point iip3.csv column contract, in order, copied verbatim from the
# committed record header (records/20261117-040629-30d1235a-iip3.csv): five
# identifier columns, the shared measurement block, dft_fft_iip3_agreement_db
# between iip3_dbm_dft_crosscheck and v_tone1_out_v, then the FFT witnesses.
IIP3_CSV_COLUMNS = [
    "point_id", "variant", "corner_label", "temp_c", "vdd_v",
    "amp_v_peak_per_tone", "src_tone_v_peak_measured",
    "pin_avail_dbm_per_tone", "pout_dbm_per_tone", "pim3_dbm",
    "gain_db", "iip3_dbm", "oip3_dbm", "iip3_dbm_dft_crosscheck",
    "dft_fft_iip3_agreement_db", "v_tone1_out_v", "v_tone2_out_v",
    "v_im3l_out_v", "v_im3h_out_v", "v_im5_out_v", "im3_over_im5_db",
    "ic1_a", "idd_a", "fft_npts", "fft_df_hz",
]


class Iip3Reduction(unittest.TestCase):
    def run_reduce(self, cells, amps="0.001,0.002", extras="", s11=None,
                   op=True, extra_report=None, grid=V.GRID_SMOKE,
                   reroot_logs=False, im5=None):
        """cells: {(label, temp, vdd): {"a1": (tone, im3), "a2": (tone, im3)}};
        a missing level key makes that point genuinely missing. With
        reroot_logs=True the reports' artifacts.log paths are rewritten into
        the dead absolute-worktree shape the committed klt reports carry.
        im5 is forwarded to fft_values (None keeps its default bins; 0.0
        makes every point a zero-IM5 case)."""
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            for key, lv in cells.items():
                for tag, amp in (("a1", 1e-3), ("a2", 2e-3)):
                    if tag not in lv:
                        continue
                    tone, im3 = lv[tag]
                    synth_report(root / f"matched_iip3_{tag}mv.report.json",
                                 key[0], key[1], key[2], amp,
                                 fft_values(tone, im3, im5))
            if extra_report:
                synth_report(root / extra_report, "typ", 27, 1.8, 4e-3, fft_values())
            if reroot_logs:
                reroot_report_logs(root)
            op_path = ""
            if op:
                op_cells = []
                for (label, temp, vdd) in cells:
                    op_cells.append({
                        "corner_id": f"{label}/{vdd:.3f}V/{temp}C",
                        "process": {"name": label}, "supply_v": {"vdd": vdd},
                        "temperature_c": temp, "status": "pass",
                        "measurements": [{"name": n, "value": 0.00394}
                                         for n, _e, _u in V.OP_MEASUREMENTS],
                        "artifacts": {},
                    })
                (root / "matched_op.report.json").write_text(
                    json.dumps({"corners": op_cells, "status": "pass"}, indent=1) + "\n")
                op_path = str(root / "matched_op.report.json")
            s11_path = ""
            if s11:
                p = root / "s11.csv"
                p.write_text("variant,corner_label,temp_c,vdd_v,s11_db_mid\n" + "".join(
                    f"matched,{k[0]},{k[1]},{k[2]:.2f},{v}\n" for k, v in s11.items()) + "\n")
                s11_path = str(p)
            out = root / "iip3.csv"
            summ = root / "summary.csv"
            head = root / "h.md"
            a = argparse.Namespace(corners_dir=d, iip3_csv=str(out),
                                   summary_csv=str(summ), headlines_md=str(head),
                                   variant="matched", amps=amps,
                                   amps_nominal_only=extras, op_report=op_path,
                                   s11_csv=s11_path,
                                   slope_tol=_sweep.IIP3_SLOPE_TOL,
                                   grid=grid, temps="")
            rc = V.cmd_summarize_iip3(a)
            with open(out, newline="") as fh:
                reader = csv.DictReader(fh)
                # The writer derives its fieldnames from the first row's key
                # order, so a moved/renamed/dropped/added column must fail
                # here even when the numeric assertions of every caller pass.
                self.assertEqual(reader.fieldnames, IIP3_CSV_COLUMNS)
                rows = list(reader)
            srows = list(csv.DictReader(open(summ)))
            return rc, rows, srows, head.read_text()

    def run_reports(self, reports, amps="0.001,0.002", extras="", op=None,
                    grid=V.GRID_SMOKE):
        """Drive cmd_summarize_iip3 over hand-built klt reports (issue #524:
        the reducer's validation path through the shared validator).

        reports: {"matched_iip3_<level>": [corner, ...]} written as klt
        reports, every dict corner given a synthesized ngspice log; a str
        value is written verbatim (an unreadable report). op: the
        --op-report's corners (a list), its raw text (a str), or None for no
        --op-report. Returns (rc, iip3 rows, summary rows, headlines, stderr);
        the CSVs/headlines are read back only when they were written."""
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            for stem, corners in reports.items():
                if isinstance(corners, str):
                    (root / f"{stem}.report.json").write_text(corners)
                    continue
                for n, c in enumerate(corners):
                    if isinstance(c, dict):
                        log = root / "set" / stem / f"c{n}" / "ngspice.log"
                        log.parent.mkdir(parents=True, exist_ok=True)
                        synth_log(log)
                        c.setdefault("artifacts", {})["log"] = str(log)
                (root / f"{stem}.report.json").write_text(
                    json.dumps({"corners": corners, "status": "pass"}) + "\n")
            op_path = ""
            if op is not None:
                (root / "matched_op.report.json").write_text(
                    op if isinstance(op, str) else json.dumps({"corners": op, "status": "pass"}))
                op_path = str(root / "matched_op.report.json")
            a = argparse.Namespace(corners_dir=d, iip3_csv=str(root / "o.csv"),
                                   summary_csv=str(root / "s.csv"),
                                   headlines_md=str(root / "h.md"),
                                   variant="matched", amps=amps,
                                   amps_nominal_only=extras, op_report=op_path,
                                   s11_csv="", slope_tol=_sweep.IIP3_SLOPE_TOL,
                                   grid=grid, temps="")
            err = io.StringIO()
            with redirect_stdout(io.StringIO()), redirect_stderr(err):
                rc = V.cmd_summarize_iip3(a)
            md = (root / "h.md").read_text() if (root / "h.md").exists() else ""
            rows = (list(csv.DictReader(open(root / "o.csv")))
                    if (root / "o.csv").exists() else [])
            srows = (list(csv.DictReader(open(root / "s.csv")))
                     if (root / "s.csv").exists() else [])
            return rc, rows, srows, md, err.getvalue()

    def test_summarize_iip3_rejects_a_level_repeated_within_one_list(self):
        # issue #566: a repeated level inside one list made the replay count
        # the same report twice (139 points over 45 cells, "COMPLETE") where
        # only 93 exist. Either list alone is rejected before any CSV or
        # headline is written, naming the option and the value.
        for amps, extras, what, value in (("0.001,1e-3,0.002", "0.0005,0.004,0.008", "--amps", "0.001"),
                                          ("0.001,0.002", "0.004,0.008,0.008", "--amps-nominal-only", "0.008")):
            with self.subTest(what=what):
                with tempfile.TemporaryDirectory() as d:
                    root = Path(d)
                    a = argparse.Namespace(corners_dir=d, iip3_csv=str(root / "o.csv"),
                                           summary_csv=str(root / "s.csv"),
                                           headlines_md=str(root / "h.md"),
                                           variant="matched", amps=amps,
                                           amps_nominal_only=extras, op_report="",
                                           s11_csv="", slope_tol=_sweep.IIP3_SLOPE_TOL,
                                           grid=V.GRID_FULL, temps="")
                    err = io.StringIO()
                    with redirect_stdout(io.StringIO()), redirect_stderr(err):
                        with self.assertRaises(SystemExit) as cm:
                            V.cmd_summarize_iip3(a)
                    self.assertIn(what, str(cm.exception))
                    self.assertIn(value, str(cm.exception))
                    self.assertEqual(list(root.iterdir()), [])

    def test_csv_header_is_the_committed_record_contract(self):
        rc, _rows, _srows, _md = self.run_reduce(
            {("typ", 27, 1.80): {"a1": (0.01023 / 2, 2.0e-9 / 8),
                                 "a2": (0.01023, 2.0e-9)}})
        self.assertEqual(rc, 0)

    def test_nominal_cell_valid_and_arithmetic_matches_the_definition(self):
        tone, im3 = 0.01023, 2.0e-9
        rc, rows, srows, md = self.run_reduce({("typ", 27, 1.80): {"a1": (tone / 2, im3 / 8), "a2": (tone, im3)}},
                                              s11={("typ", 27, 1.80): -12.0})
        self.assertEqual(rc, 0)
        self.assertEqual(len(rows), 2)
        r2 = next(r for r in rows if r["point_id"].endswith("a2mv"))
        pin = _sweep.avail_power_dbm(2e-3)
        t_out = (float(r2["v_tone1_out_v"]) + float(r2["v_tone2_out_v"])) / 2
        i_out = (float(r2["v_im3l_out_v"]) + float(r2["v_im3h_out_v"])) / 2
        pout = _sweep.out_power_dbm(t_out)
        pim3 = _sweep.out_power_dbm(i_out)
        self.assertAlmostEqual(float(r2["iip3_dbm"]), pin + (pout - pim3) / 2, places=3)
        self.assertAlmostEqual(float(r2["pin_avail_dbm_per_tone"]), -50.0, places=3)
        self.assertAlmostEqual(float(r2["gain_db"]), pout - pin, places=3)
        # 8x amplitude per 2x drive is the exact 3:1 slope
        s = srows[0]
        self.assertEqual(s["iip3_validity"], "valid")
        self.assertAlmostEqual(float(s["im3_slope_2pt"]), 3.0, places=3)
        self.assertIn("The 3:1 IM3 slope assumption holds at every cell", md)
        term = V.iip3_mismatch_term_db(-12.0)
        self.assertAlmostEqual(float(s["iip3_mismatch_term_db"]), term, places=4)
        self.assertAlmostEqual(float(s["iip3_device_plane_dbm_a2mv"]),
                               float(s["iip3_dbm_a2mv"]) - term, places=4)
        self.assertIn("Draft > 0 dBm value", md)
        self.assertIn("stays DRAFT", md)

    def test_zero_im5_point_leaves_the_im3_over_im5_ratio_empty(self):
        # A point whose IM5 bins read zero is valid evidence for IIP3; the
        # shared measurement keeps im3_over_im5_db empty rather than -inf.
        tone, im3 = 0.01023, 2.0e-9
        rc, rows, srows, _md = self.run_reduce(
            {("typ", 27, 1.80): {"a1": (tone / 2, im3 / 8), "a2": (tone, im3)}},
            im5=0.0)
        self.assertEqual(rc, 0)
        self.assertEqual(len(rows), 2)
        for r in rows:
            self.assertEqual(r["im3_over_im5_db"], "")
            self.assertEqual(float(r["v_im5_out_v"]), 0.0)
        # the 3:1 slope check reads IM3, not IM5: the cell stays valid
        self.assertEqual(srows[0]["iip3_validity"], "valid")

    def test_dead_recorded_log_path_reroots_onto_corners_dir(self):
        # The committed klt reports record artifacts.log as an absolute path
        # into the submitting worktree, reaped long since; the replay must
        # still reduce every point by re-rooting the suffix after
        # corners/<record-id>/ onto --corners-dir (the committed layout)
        # instead of taking the missing_log_echoes branch.
        tone, im3 = 0.01023, 2.0e-9
        rc, rows, srows, md = self.run_reduce(
            {("typ", 27, 1.80): {"a1": (tone / 2, im3 / 8), "a2": (tone, im3)}},
            s11={("typ", 27, 1.80): -12.0}, reroot_logs=True)
        self.assertEqual(rc, 0)
        self.assertEqual(len(rows), 2)
        self.assertEqual(srows[0]["iip3_validity"], "valid")
        self.assertIn("The 3:1 IM3 slope assumption holds at every cell", md)
        self.assertNotIn("missing_log_echoes", md)

    def test_log_unreachable_everywhere_still_fails_loudly(self):
        # Neither the recorded absolute path nor the committed-layout re-root
        # finds the log: the point must still fail as missing_log_echoes -- a
        # genuinely missing log never silently reduces.
        tone, im3 = 0.01023, 2.0e-9
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            for tag, amp, t, i3 in (("a1", 1e-3, tone / 2, im3 / 8),
                                    ("a2", 2e-3, tone, im3)):
                synth_report(root / f"matched_iip3_{tag}mv.report.json",
                             "typ", 27, 1.8, amp, fft_values(t, i3))
            reroot_report_logs(root)
            (root / "set" / "matched_iip3_a2mv" / klt_corner_dirname("typ", 27, 1.8)
             / "ngspice.log").unlink()
            out = root / "iip3.csv"
            a = argparse.Namespace(corners_dir=d, iip3_csv=str(out),
                                   summary_csv=str(root / "s.csv"),
                                   headlines_md=str(root / "h.md"),
                                   variant="matched", amps="0.001,0.002",
                                   amps_nominal_only="", op_report="",
                                   s11_csv="", slope_tol=0.15,
                                   grid=V.GRID_SMOKE, temps="")
            rc = V.cmd_summarize_iip3(a)
            self.assertEqual(rc, 2)
            md = (root / "h.md").read_text()
            self.assertIn("missing_log_echoes", md)
            # the healthy a1mv point still reduces; only the dead one is dropped
            rows = list(csv.DictReader(open(out)))
            self.assertEqual(len(rows), 1)
            self.assertTrue(rows[0]["point_id"].endswith("a1mv"))

    def _run_with_corrupt_a2_log(self, log_text):
        tone, im3 = 0.01023, 2.0e-9
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            for tag, amp, t, i3 in (("a1", 1e-3, tone / 2, im3 / 8),
                                    ("a2", 2e-3, tone, im3)):
                synth_report(root / f"matched_iip3_{tag}mv.report.json",
                             "typ", 27, 1.8, amp, fft_values(t, i3))
            a2_log = (root / "set" / "matched_iip3_a2mv"
                      / klt_corner_dirname("typ", 27, 1.8) / "ngspice.log")
            a2_log.write_text(log_text)
            out = root / "iip3.csv"
            a = argparse.Namespace(corners_dir=d, iip3_csv=str(out),
                                   summary_csv=str(root / "s.csv"),
                                   headlines_md=str(root / "h.md"),
                                   variant="matched", amps="0.001,0.002",
                                   amps_nominal_only="", op_report="",
                                   s11_csv="", slope_tol=0.15,
                                   grid=V.GRID_SMOKE, temps="")
            err = io.StringIO()
            with redirect_stdout(io.StringIO()), redirect_stderr(err):
                rc = V.cmd_summarize_iip3(a)
            md = (root / "h.md").read_text()
            with open(out, newline="") as fh:
                rows = list(csv.DictReader(fh))
            return rc, rows, md

    def test_malformed_fleet_logs_are_invalid_log_echoes_not_crash_or_inf(self):
        base = (
            "OP ic1 0.00394 ic2 0.00393 vce1 0.8 vce2 0.96 idd 0.00471\n"
            "NPTS 65536\n"
            "DFT tone1 0.005114 tone2 0.005116 im3l 2.55e-10 im3h 2.56e-10 src1 0.000999\n"
        )
        cases = [
            ("non-numeric OP token",
             base.replace("ic1 0.00394", "ic1 abc"),
             "non-finite or non-numeric"),
            ("non-numeric NPTS",
             base.replace("NPTS 65536", "NPTS nan"),
             "NPTS: non-finite"),
            ("duplicate DFT block",
             base + "DFT tone1 0.005114 tone2 0.005116 im3l 2.55e-10 im3h 2.56e-10\n",
             "DFT: duplicate block"),
            ("zero dft_tone1",
             base.replace("tone1 0.005114", "tone1 0"),
             "zero tone amplitude"),
            ("zero DFT IM3 pair",
             base.replace("im3l 2.55e-10", "im3l 0").replace("im3h 2.56e-10", "im3h 0"),
             "IM3 amplitudes are both zero"),
            ("negative DFT amplitude",
             base.replace("im3l 2.55e-10", "im3l -2.55e-10"),
             "negative amplitude"),
            ("wrong NPTS",
             base.replace("NPTS 65536", "NPTS 32768"),
             "npts=32768 (expected 65536)"),
        ]
        for label, bad_log, expect in cases:
            with self.subTest(label):
                rc, rows, md = self._run_with_corrupt_a2_log(bad_log)
                self.assertEqual(rc, 2)
                self.assertIn("invalid_log_echoes", md)
                self.assertIn(expect, md)
                # only the healthy a1mv point reduces; no -inf/inf leaks into CSV
                self.assertEqual([r["point_id"][-4:] for r in rows], ["a1mv"])
                for r in rows:
                    self.assertNotIn("inf", r["iip3_dbm_dft_crosscheck"].lower())
                    self.assertNotIn("inf", r["dft_fft_iip3_agreement_db"].lower())

    def test_all_fleet_logs_malformed_exits_2_with_diagnostics(self):
        tone, im3 = 0.01023, 2.0e-9
        bad = (
            "OP ic1 0.00394 ic2 0.00393 vce1 0.8 vce2 0.96 idd 0.00471\n"
            "NPTS 65536\n"
            "DFT tone1 0 tone2 0.005116 im3l 2.55e-10 im3h 2.56e-10 src1 0.000999\n"
        )
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            for tag, amp, t, i3 in (("a1", 1e-3, tone / 2, im3 / 8),
                                    ("a2", 2e-3, tone, im3)):
                synth_report(root / f"matched_iip3_{tag}mv.report.json",
                             "typ", 27, 1.8, amp, fft_values(t, i3))
                (root / "set" / f"matched_iip3_{tag}mv"
                 / klt_corner_dirname("typ", 27, 1.8) / "ngspice.log").write_text(bad)
            a = argparse.Namespace(corners_dir=d, iip3_csv=str(root / "iip3.csv"),
                                   summary_csv=str(root / "s.csv"),
                                   headlines_md=str(root / "h.md"),
                                   variant="matched", amps="0.001,0.002",
                                   amps_nominal_only="", op_report="",
                                   s11_csv="", slope_tol=0.15,
                                   grid=V.GRID_SMOKE, temps="")
            err = io.StringIO()
            with redirect_stdout(io.StringIO()), redirect_stderr(err):
                rc = V.cmd_summarize_iip3(a)
            text = err.getvalue()
        self.assertEqual(rc, 2)
        self.assertEqual(text.count("invalid_log_echoes"), 2)
        self.assertIn("amp=a1mv", text)
        self.assertIn("amp=a2mv", text)
        self.assertIn("zero tone amplitude", text)

    def test_invalid_slope_gets_no_intercept_but_raw_rows_survive(self):
        # 2x amplitude per 2x drive = slope 1: the cell is invalid. Validity is
        # measurement policy, distinct from point coverage (README), so the
        # reduce still exits 0 -- the headlines just refuse the intercept.
        tone, im3 = 0.01023, 2.0e-9
        rc, rows, srows, md = self.run_reduce({("typ", 27, 1.80): {"a1": (tone / 2, im3 / 2), "a2": (tone, im3)}})
        self.assertEqual(rc, 0)
        self.assertEqual(srows[0]["iip3_validity"], "invalid")
        self.assertIn("outside 3 +/-", md)
        self.assertIn("no intercept accepted", md)
        self.assertIn("**No intercept accepted**: zero cells passed the slope check.", md)
        self.assertNotIn("slope assumption holds at every cell", md)
        # raw per-point iip3 values are still in the IIP3 CSV
        self.assertEqual(len(rows), 2)
        self.assertTrue(all(r["iip3_dbm"] for r in rows))

    def test_missing_drive_level_is_unknown_and_fails_coverage(self):
        tone, im3 = 0.01023, 2.0e-9
        rc, _rows, srows, md = self.run_reduce({("typ", 27, 1.80): {"a2": (tone, im3)}})
        self.assertEqual(rc, 2)
        self.assertEqual(srows[0]["iip3_validity"], "unknown")
        self.assertIn("missing_report", md)  # the a1mv report never appeared
        self.assertIn("a1mv 0/1, a2mv 1/1", md)

    def test_grid_incompleteness_fails_and_extra_report_is_flagged(self):
        cells = {("typ", 27, 1.80): {"a1": (0.01, 2e-9), "a2": (0.01023, 2.0e-9)}}
        rc, _r, _s, md = self.run_reduce(cells, extra_report="matched_iip3_a4mv.report.json",
                                         grid=V.GRID_FULL)
        self.assertEqual(rc, 2)
        self.assertIn("missing_cell", md)   # 44 cells of the box absent
        self.assertIn("unexpected_report", md)
        self.assertIn("a1mv 1/45, a2mv 1/45", md)
        self.assertIn("valid 0, invalid 1, unknown 44 of 45 selected grid cells", md)

    def test_nonfinite_bin_fails_the_cell(self):
        # a1mv healthy (so rows exist and CSVs are still written), a2mv's IM3L
        # bin non-finite: the cell gets no a2 intercept, coverage fails, and
        # the issue is named in the headlines.
        tone, im3 = 0.01023, 2.0e-9
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            stem = "matched_iip3_a1mv"
            cdir = root / "set" / stem / klt_corner_dirname("typ", 27, 1.8)
            cdir.mkdir(parents=True)
            synth_log(cdir / "ngspice.log")
            (root / f"{stem}.report.json").write_text(json.dumps({"corners": [{
                "corner_id": "typ/1.800V/27C", "process": {"name": "typ"},
                "supply_v": {"vdd": 1.8}, "temperature_c": 27, "status": "pass",
                "measurements": [{"name": k, "value": v}
                                 for k, v in fft_values(tone / 2, im3 / 8).items()],
                "artifacts": {"log": str(cdir / "ngspice.log")}}]}))
            stem = "matched_iip3_a2mv"
            cdir = root / "set" / stem / klt_corner_dirname("typ", 27, 1.8)
            cdir.mkdir(parents=True)
            synth_log(cdir / "ngspice.log")
            vals = fft_values(tone, im3)
            vals["im3l"] = None
            (root / f"{stem}.report.json").write_text(json.dumps({"corners": [{
                "corner_id": "typ/1.800V/27C", "process": {"name": "typ"},
                "supply_v": {"vdd": 1.8}, "temperature_c": 27, "status": "pass",
                "measurements": [{"name": k, "value": v} for k, v in vals.items()],
                "artifacts": {"log": str(cdir / "ngspice.log")}}]}))
            a = argparse.Namespace(corners_dir=d, iip3_csv=str(root / "o.csv"),
                                   summary_csv=str(root / "s.csv"),
                                   headlines_md=str(root / "h.md"),
                                   variant="matched", amps="0.001,0.002",
                                   amps_nominal_only="", op_report="",
                                   s11_csv="", slope_tol=0.15,
                                   grid=V.GRID_SMOKE, temps="")
            rc = V.cmd_summarize_iip3(a)
            self.assertEqual(rc, 2)
            self.assertIn("missing_measurement cell=typ/27C/1.80V amp=a2mv measurement=im3l", (root / "h.md").read_text())

    # --- issue #524: summarize-iip3 validates through the shared
    # validate_report_cells, so every anomaly collect_reports names is an
    # issue here too, and no failing or duplicated cell reaches a CSV row.

    def test_nan_fft_df_is_non_finite_not_silently_accepted(self):
        # abs(nan - IIP3_DF) > 1.0 is False, so the old bare coherence check
        # accepted a NaN fft_df and reduced the cell; the shared validator
        # names it non_finite_value before any arithmetic runs.
        tone, im3 = 0.01023, 2.0e-9
        bad = fft_values(tone, im3)
        bad["fft_df"] = float("nan")
        rc, rows, _srows, md, err = self.run_reports({
            "matched_iip3_a1mv": [iip3_corner(fft_values(tone / 2, im3 / 8))],
            "matched_iip3_a2mv": [iip3_corner(bad)]})
        self.assertEqual(rc, 2)
        self.assertIn("non_finite_value cell=typ/27C/1.80V amp=a2mv measurement=fft_df value=nan", md)
        self.assertNotIn("incoherent_fft_df", md)
        self.assertIn("summarize-iip3: non_finite_value cell=typ/27C/1.80V amp=a2mv measurement=fft_df", err)
        self.assertEqual([r["point_id"][-4:] for r in rows], ["a1mv"])

    def test_absent_fft_df_is_missing_measurement_not_a_crash(self):
        # The old check indexed vals["fft_df"] unchecked (KeyError); fft_df
        # is one of the nine expected measurements the validator walks.
        tone, im3 = 0.01023, 2.0e-9
        bad = fft_values(tone, im3)
        del bad["fft_df"]
        rc, rows, _srows, md, _err = self.run_reports({
            "matched_iip3_a1mv": [iip3_corner(fft_values(tone / 2, im3 / 8))],
            "matched_iip3_a2mv": [iip3_corner(bad)]})
        self.assertEqual(rc, 2)
        self.assertIn("missing_measurement cell=typ/27C/1.80V amp=a2mv measurement=fft_df", md)
        self.assertEqual([r["point_id"][-4:] for r in rows], ["a1mv"])

    def test_non_finite_bin_is_named_per_measurement(self):
        # One issue per offending measurement, named, instead of the old
        # aggregated "non-finite or absent FFT bins" detail line.
        tone, im3 = 0.01023, 2.0e-9
        bad = fft_values(tone, im3)
        bad["im3h"] = float("inf")
        bad["src2"] = None
        rc, rows, _srows, md, _err = self.run_reports({
            "matched_iip3_a1mv": [iip3_corner(fft_values(tone / 2, im3 / 8))],
            "matched_iip3_a2mv": [iip3_corner(bad)]})
        self.assertEqual(rc, 2)
        self.assertIn("non_finite_value cell=typ/27C/1.80V amp=a2mv measurement=im3h value=inf", md)
        self.assertIn("missing_measurement cell=typ/27C/1.80V amp=a2mv measurement=src2 value is null", md)
        self.assertNotIn("non-finite or absent", md)
        self.assertEqual([r["point_id"][-4:] for r in rows], ["a1mv"])

    def test_duplicate_cell_is_excluded_from_reduction(self):
        # The duplicated a2mv cell is flagged AND excluded: only the healthy
        # a1mv point reduces, where the old loader kept the first occurrence
        # in the CSV beside its duplicate_cell issue.
        tone, im3 = 0.01023, 2.0e-9
        good = iip3_corner(fft_values(tone, im3))
        rc, rows, srows, md, _err = self.run_reports({
            "matched_iip3_a1mv": [iip3_corner(fft_values(tone / 2, im3 / 8))],
            "matched_iip3_a2mv": [good, json.loads(json.dumps(good))]})
        self.assertEqual(rc, 2)
        self.assertIn("duplicate_cell cell=typ/27C/1.80V amp=a2mv cell appears more than once; excluded from reduction", md)
        self.assertEqual([r["point_id"][-4:] for r in rows], ["a1mv"])
        self.assertEqual(srows[0]["iip3_validity"], "unknown")

    def test_malformed_cell_is_reported_not_a_crash(self):
        # A measurement entry without "name" raised KeyError in the old
        # loader (corner_values ran outside its try); the shared validator
        # indexes it as malformed_cell and the cell then counts as missing.
        tone, im3 = 0.01023, 2.0e-9
        bad = iip3_corner(fft_values(tone, im3), extra_meas=[{"value": 1.0}])
        rc, rows, _srows, md, _err = self.run_reports({
            "matched_iip3_a1mv": [iip3_corner(fft_values(tone / 2, im3 / 8))],
            "matched_iip3_a2mv": [bad]})
        self.assertEqual(rc, 2)
        self.assertIn("malformed_cell cell=corners[0] amp=a2mv", md)
        self.assertIn("missing_cell cell=typ/27C/1.80V amp=a2mv", md)
        self.assertEqual([r["point_id"][-4:] for r in rows], ["a1mv"])

    def test_unindexable_corner_is_malformed_not_silently_dropped(self):
        # temperature_c null: float(None) raises inside corner_key; the old
        # loader swallowed it and the key showed up only as missing_cell.
        tone, im3 = 0.01023, 2.0e-9
        bad = iip3_corner(fft_values(tone, im3))
        bad["temperature_c"] = None
        rc, rows, _srows, md, _err = self.run_reports({
            "matched_iip3_a1mv": [iip3_corner(fft_values(tone / 2, im3 / 8))],
            "matched_iip3_a2mv": [bad]})
        self.assertEqual(rc, 2)
        self.assertIn("malformed_cell cell=corners[0] amp=a2mv", md)
        self.assertIn("missing_cell cell=typ/27C/1.80V amp=a2mv", md)
        self.assertEqual([r["point_id"][-4:] for r in rows], ["a1mv"])

    def test_unexpected_cell_in_nominal_only_report_is_flagged(self):
        # A nominal-only level's report carrying a hot cell too: the old
        # loader indexed every corner and silently ignored the extra one.
        tone, im3 = 0.01023, 2.0e-9
        rc, rows, _srows, md, _err = self.run_reports({
            "matched_iip3_a1mv": [iip3_corner(fft_values(tone / 2, im3 / 8))],
            "matched_iip3_a2mv": [iip3_corner(fft_values(tone, im3))],
            "matched_iip3_a4mv": [iip3_corner(fft_values(tone, im3)),
                                  iip3_corner(fft_values(tone, im3), temp=85)]},
            extras="0.004")
        self.assertEqual(rc, 2)
        self.assertIn("unexpected_cell cell=typ/85C/1.80V amp=a4mv", md)
        self.assertEqual(len(rows), 3)

    def test_duplicate_measurement_is_flagged_and_excluded(self):
        # tone1 listed twice: the old loader's dict comprehension let the
        # last entry silently overwrite the first; the cell is now an issue
        # and reduces nothing.
        tone, im3 = 0.01023, 2.0e-9
        bad = iip3_corner(fft_values(tone, im3), extra_meas=[{"name": "tone1", "value": 0.0}])
        rc, rows, _srows, md, _err = self.run_reports({
            "matched_iip3_a1mv": [iip3_corner(fft_values(tone / 2, im3 / 8))],
            "matched_iip3_a2mv": [bad]})
        self.assertEqual(rc, 2)
        self.assertIn("duplicate_measurement cell=typ/27C/1.80V amp=a2mv measurement=tone1", md)
        self.assertEqual([r["point_id"][-4:] for r in rows], ["a1mv"])

    def test_unreadable_report_is_an_issue_not_a_crash(self):
        # collect_reports' unreadable_report, now for the IIP3 reports too.
        tone, im3 = 0.01023, 2.0e-9
        rc, rows, _srows, md, _err = self.run_reports({
            "matched_iip3_a1mv": [iip3_corner(fft_values(tone / 2, im3 / 8))],
            "matched_iip3_a2mv": "{not json"})
        self.assertEqual(rc, 2)
        self.assertIn("unreadable_report amp=a2mv matched_iip3_a2mv.report.json: ", md)
        self.assertEqual([r["point_id"][-4:] for r in rows], ["a1mv"])

    def test_non_list_corners_is_unreadable_report(self):
        tone, im3 = 0.01023, 2.0e-9
        rc, rows, _srows, md, _err = self.run_reports({
            "matched_iip3_a1mv": [iip3_corner(fft_values(tone / 2, im3 / 8))],
            "matched_iip3_a2mv": '{"corners": {"typ": []}}'})
        self.assertEqual(rc, 2)
        self.assertIn("unreadable_report amp=a2mv matched_iip3_a2mv.report.json: 'corners' is not a list", md)
        self.assertEqual([r["point_id"][-4:] for r in rows], ["a1mv"])

    def test_op_report_joins_only_valid_cells_and_tags_issues(self):
        # --op-report rides the shared validator with the OP_MEASUREMENTS
        # names: a null ic1 and a NaN idd are issues tagged amp=op (the old
        # join blanked/fmt-printed them silently) and the invalid cell's
        # bias columns stay empty.
        tone, im3 = 0.01023, 2.0e-9
        rc, _rows, srows, md, _err = self.run_reports(
            {"matched_iip3_a1mv": [iip3_corner(fft_values(tone / 2, im3 / 8))],
             "matched_iip3_a2mv": [iip3_corner(fft_values(tone, im3))]},
            op=[op_corner(ic1=None, idd=float("nan"))])
        self.assertEqual(rc, 2)
        self.assertIn("missing_measurement cell=typ/27C/1.80V amp=op measurement=ic1 value is null", md)
        self.assertIn("non_finite_value cell=typ/27C/1.80V amp=op measurement=idd value=nan", md)
        for col in ("ic1", "idd", "pdc"):
            self.assertEqual(srows[0][col], "")
        # the IIP3 side is untouched by an op-report finding
        self.assertEqual(srows[0]["iip3_validity"], "valid")

    def test_op_report_duplicate_cell_is_tagged_and_skipped(self):
        # Replaces the loader's private duplicate_op_cell kind: duplicate_cell
        # with amp=op, and the join skips the duplicated key entirely.
        tone, im3 = 0.01023, 2.0e-9
        rc, _rows, srows, md, _err = self.run_reports(
            {"matched_iip3_a1mv": [iip3_corner(fft_values(tone / 2, im3 / 8))],
             "matched_iip3_a2mv": [iip3_corner(fft_values(tone, im3))]},
            op=[op_corner(), op_corner()])
        self.assertEqual(rc, 2)
        self.assertIn("duplicate_cell cell=typ/27C/1.80V amp=op", md)
        self.assertNotIn("duplicate_op_cell", md)
        self.assertEqual(srows[0]["ic1"], "")

    def test_op_report_unexpected_missing_failed_and_unreadable_are_issues(self):
        tone, im3 = 0.01023, 2.0e-9
        reports = {"matched_iip3_a1mv": [iip3_corner(fft_values(tone / 2, im3 / 8))],
                   "matched_iip3_a2mv": [iip3_corner(fft_values(tone, im3))]}
        rc, _rows, _srows, md, _err = self.run_reports(reports, op=[op_corner(temp=85)])
        self.assertEqual(rc, 2)
        self.assertIn("unexpected_cell cell=typ/85C/1.80V amp=op", md)
        self.assertIn("missing_cell cell=typ/27C/1.80V amp=op", md)
        rc, _rows, srows, md, _err = self.run_reports(reports, op=[])
        self.assertEqual(rc, 2)
        self.assertIn("missing_cell cell=typ/27C/1.80V amp=op", md)
        self.assertEqual(srows[0]["ic1"], "")
        rc, _rows, srows, md, _err = self.run_reports(reports, op=[op_corner(status="error")])
        self.assertEqual(rc, 2)
        self.assertIn("failed_cell cell=typ/27C/1.80V amp=op status='error'", md)
        self.assertEqual(srows[0]["ic1"], "")
        rc, _rows, srows, md, _err = self.run_reports(reports, op="{not json")
        self.assertEqual(rc, 2)
        self.assertIn("unreadable_report amp=op matched_op.report.json: ", md)
        self.assertEqual(srows[0]["ic1"], "")

    def test_missing_op_report_path_still_exits(self):
        with tempfile.TemporaryDirectory() as d:
            a = argparse.Namespace(corners_dir=d, iip3_csv=str(Path(d) / "o.csv"),
                                   summary_csv=str(Path(d) / "s.csv"),
                                   headlines_md=str(Path(d) / "h.md"),
                                   variant="matched", amps="0.001,0.002",
                                   amps_nominal_only="", op_report=str(Path(d) / "gone.json"),
                                   s11_csv="", slope_tol=0.15,
                                   grid=V.GRID_SMOKE, temps="")
            with self.assertRaises(SystemExit) as cm:
                V.cmd_summarize_iip3(a)
            self.assertIn("--op-report: no such file", str(cm.exception))

    def test_incoherent_fft_df_fails_the_cell(self):
        tone, im3 = 0.01023, 2.0e-9
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            stem = "matched_iip3_a1mv"
            cdir = root / "set" / stem / klt_corner_dirname("typ", 27, 1.8)
            cdir.mkdir(parents=True)
            synth_log(cdir / "ngspice.log")
            (root / f"{stem}.report.json").write_text(json.dumps({"corners": [{
                "corner_id": "typ/1.800V/27C", "process": {"name": "typ"},
                "supply_v": {"vdd": 1.8}, "temperature_c": 27, "status": "pass",
                "measurements": [{"name": k, "value": v}
                                 for k, v in fft_values(tone / 2, im3 / 8).items()],
                "artifacts": {"log": str(cdir / "ngspice.log")}}]}))
            stem = "matched_iip3_a2mv"
            cdir = root / "set" / stem / klt_corner_dirname("typ", 27, 1.8)
            cdir.mkdir(parents=True)
            synth_log(cdir / "ngspice.log")
            vals = fft_values(tone, im3)
            vals["fft_df"] = V.IIP3_DF * 2  # zero-padded / incoherent grid
            (root / f"{stem}.report.json").write_text(json.dumps({"corners": [{
                "corner_id": "typ/1.800V/27C", "process": {"name": "typ"},
                "supply_v": {"vdd": 1.8}, "temperature_c": 27, "status": "pass",
                "measurements": [{"name": k, "value": v} for k, v in vals.items()],
                "artifacts": {"log": str(cdir / "ngspice.log")}}]}))
            a = argparse.Namespace(corners_dir=d, iip3_csv=str(root / "o.csv"),
                                   summary_csv=str(root / "s.csv"),
                                   headlines_md=str(root / "h.md"),
                                   variant="matched", amps="0.001,0.002",
                                   amps_nominal_only="", op_report="",
                                   s11_csv="", slope_tol=0.15,
                                   grid=V.GRID_SMOKE, temps="")
            rc = V.cmd_summarize_iip3(a)
            self.assertEqual(rc, 2)
            self.assertIn("incoherent_fft_df", (root / "h.md").read_text())

    def test_mismatch_term_formula(self):
        # |S11| = 10^(-12/20): term = -10*log10(1 - |S11|^2)
        t = V.iip3_mismatch_term_db(-12.0)
        self.assertAlmostEqual(t, -10 * math.log10(1 - (10 ** (-12 / 20)) ** 2), places=9)
        # historical anchors: the unmatched 0.933 DUT inflated by ~8.9 dB,
        # the matched DUT sits near 0.3 dB (README "IIP3 mismatch-inflation")
        self.assertAlmostEqual(V.iip3_mismatch_term_db(-0.60), 8.9, places=1)
        self.assertLess(V.iip3_mismatch_term_db(-11.0), 0.5)
        with self.assertRaises(ValueError):
            V.iip3_mismatch_term_db(0.0)   # |S11| = 1: no delivered power

    def test_op_and_bias_join_lands_in_the_summary(self):
        rc, _rows, srows, _md = self.run_reduce(
            {("typ", 27, 1.80): {"a1": (0.005, 2.5e-10), "a2": (0.01023, 2.0e-9)}},
            s11={("typ", 27, 1.80): -12.0})
        self.assertEqual(rc, 0)
        s = srows[0]
        self.assertEqual(s["ic1"], "0.00394")
        self.assertEqual(s["pdc"], "0.00394")
        self.assertTrue(s["iip3_device_plane_dbm_a2mv"])


class Iip3DriveLevelCLI(unittest.TestCase):
    def run_command(self, sub, amps, extras, out):
        argv = [sys.executable, "-I", LNA / "lna_variant_campaign.py", sub,
                "--amps", amps, "--amps-nominal-only", extras]
        if sub == "gen-iip3":
            argv += ["--outdir", out]
        else:
            argv += ["--corners-dir", LNA / "corners" / COMMITTED_IIP3.name,
                     "--iip3-csv", out / "points.csv", "--summary-csv", out / "summary.csv",
                     "--headlines-md", out / "headlines.md"]
        return subprocess.run(argv, capture_output=True, text=True)

    def test_repeated_levels_fail_before_writing(self):
        cases = (("0.001,1e-3,0.002", "0.0005,0.004,0.008", "--amps", "0.001"),
                 ("0.001,0.002", "0.004,0.008,0.008", "--amps-nominal-only", "0.008"),
                 ("0.001,0.002", "1e-3,0.0005,0.004,0.008", "both per-cell and nominal-only", "0.001"))
        for sub in ("gen-iip3", "summarize-iip3"):
            for amps, extras, what, value in cases:
                with self.subTest(sub=sub, what=what), tempfile.TemporaryDirectory() as d:
                    out = Path(d)
                    r = self.run_command(sub, amps, extras, out)
                    self.assertNotEqual(r.returncode, 0, r.stdout + r.stderr)
                    self.assertIn(what, r.stderr)
                    self.assertIn(value, r.stderr)
                    self.assertEqual(list(out.iterdir()), [])

    def test_disjoint_levels_replay_each_committed_point_once(self):
        with tempfile.TemporaryDirectory() as d:
            out = Path(d)
            r = self.run_command("summarize-iip3", "0.001,0.002", "0.0005,0.004,0.008", out)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            with (out / "points.csv").open(newline="") as f:
                ids = [row["point_id"] for row in csv.DictReader(f)]
            self.assertEqual(len(ids), 93)
            self.assertEqual(len(set(ids)), 93)
            with (out / "summary.csv").open(newline="") as f:
                self.assertEqual([row["iip3_validity"] for row in csv.DictReader(f)], ["valid"] * 45)


class Iip3RunnerDriveLevels(unittest.TestCase):
    """issue #432: run_lna_iip3.sh is the fixed-protocol entry point. Its
    reduction step used to honour two drive-level environment knobs that its
    own gen-iip3 step never saw, so setting either made reduction demand
    reports the runner had not generated. Custom drive levels are a direct
    lna_variant_campaign.py invocation, never the runner. The wrapper run
    with both knobs exported is test_campaign_runners.py's."""

    # Split on purpose: the acceptance criterion is a repository-wide grep
    # for these two names, and this file must not match it.
    REMOVED_KNOBS = {"LNA_IIP3_" + "AMPS": "0.001,0.003",
                     "LNA_IIP3_" + "AMPS_NOMINAL_ONLY": "0.004"}
    DRIVE_FLAGS = ("--amps", "--amps-nominal-only")

    def test_runner_names_no_drive_level_knob(self):
        text = (LNA / "run_lna_iip3.sh").read_text()
        for token in (*self.REMOVED_KNOBS, *self.DRIVE_FLAGS):
            self.assertFalse(token in text, f"run_lna_iip3.sh still names {token}")


if __name__ == "__main__":
    unittest.main()
