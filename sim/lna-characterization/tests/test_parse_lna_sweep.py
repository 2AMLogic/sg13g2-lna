"""Unit tests for the lna-characterization result-reduction code.

Stdlib only, headless, no ngspice, no PDK. Expectations are hand-computed
(see each test's comment), not read back from the code under test. Nothing
here writes under sim/: the regression test re-parses a committed record's
raw inputs into a temporary directory and only reads the committed files.

Run from the repo root (single process):

    python3 -I -m unittest discover -s sim/lna-characterization/tests
"""
import contextlib
import importlib.util
import io
import math
import shutil
import sys
import os
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
LNA = HERE.parent
FIX = HERE / "fixtures"
RECORD = "20260926-122301-088c734"


def load(name: str):
    spec = importlib.util.spec_from_file_location(name, LNA / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


P = load("parse_lna_sweep")


class PowerHelpers(unittest.TestCase):
    def test_db20(self):
        self.assertAlmostEqual(P.db20(1.0), 0.0)
        self.assertAlmostEqual(P.db20(10.0), 20.0)
        self.assertAlmostEqual(P.db20(0.1), -20.0)
        self.assertAlmostEqual(P.db20(2.0), 6.0206, places=4)
        self.assertEqual(P.db20(0.0), float("-inf"))

    def test_dbm_from_w(self):
        self.assertAlmostEqual(P.dbm_from_w(1e-3), 0.0)
        self.assertAlmostEqual(P.dbm_from_w(1.0), 30.0)
        self.assertAlmostEqual(P.dbm_from_w(1e-6), -30.0)
        self.assertEqual(P.dbm_from_w(0.0), float("-inf"))

    def test_out_power_dbm(self):
        # 1 V peak into 50 Ohm: V^2/(2*50) = 10 mW = +10 dBm.
        self.assertAlmostEqual(P.out_power_dbm(1.0), 10.0)
        # 0.1 V peak: 0.01/100 = 100 uW = -10 dBm.
        self.assertAlmostEqual(P.out_power_dbm(0.1), -10.0)
        # Doubling the voltage adds 6.0206 dB.
        self.assertAlmostEqual(
            P.out_power_dbm(0.2) - P.out_power_dbm(0.1), 6.0206, places=4
        )

    def test_avail_power_dbm(self):
        # 1 V peak open-circuit source behind 50 Ohm: V^2/(8*50) = 2.5 mW.
        self.assertAlmostEqual(P.avail_power_dbm(1.0), 10 * math.log10(2.5), places=9)
        self.assertAlmostEqual(P.avail_power_dbm(1.0), 3.9794, places=4)
        # 0.2 V peak: 0.04/400 = 100 uW = -10 dBm exactly.
        self.assertAlmostEqual(P.avail_power_dbm(0.2), -10.0)

    def test_matched_source_is_6db_below_load_power(self):
        # A matched load sees half the open-circuit voltage: the available
        # power is the load-power formula at V/2 (factor 4 = 6.0206 dB).
        for v in (0.001, 0.37, 1.0):
            self.assertAlmostEqual(P.avail_power_dbm(v), P.out_power_dbm(v / 2.0))
            self.assertAlmostEqual(
                P.out_power_dbm(v) - P.avail_power_dbm(v), 6.0206, places=4
            )


class Iip3(unittest.TestCase):
    def test_iip3_from_hand_values(self):
        # Pin -30, Pout -20, PIM3 -80 dBm: -30 + (60)/2 = 0 dBm.
        self.assertAlmostEqual(P.iip3_from(-30.0, -20.0, -80.0), 0.0)
        # Pin -50, Pout -40, PIM3 -130: -50 + 90/2 = -5.
        self.assertAlmostEqual(P.iip3_from(-50.0, -40.0, -130.0), -5.0)

    def test_three_to_one_point_is_drive_invariant(self):
        # Ideal cubic: gain 10 dB, IIP3 = +5 dBm, so
        # Pout - PIM3 = 2*(IIP3 - Pin). Every drive level must return +5.
        for pin in (-60.0, -45.0, -30.0):
            pout = pin + 10.0
            pim3 = pout - 2.0 * (5.0 - pin)
            self.assertAlmostEqual(P.iip3_from(pin, pout, pim3), 5.0)

    def test_slope_flag_in_and_out_of_3to1_region(self):
        def cell(pim3_lo, pim3_hi):
            # Two drive levels 1 mV / 2 mV: Pin steps by 6.0206 dB.
            rows = []
            for tag, amp, pim3 in (("a1mv", 1e-3, pim3_lo), ("a2mv", 2e-3, pim3_hi)):
                pin = P.avail_power_dbm(amp)
                rows.append(
                    {
                        "point_id": f"iip3_typ_27c_vdd1.80v_{tag}",
                        "corner_label": "typ",
                        "temp_c": "27",
                        "vdd_v": "1.80",
                        "amp_v_peak_per_tone": f"{amp:.6e}",
                        "pin_avail_dbm_per_tone": f"{pin:.4f}",
                        "pim3_dbm": f"{pim3:.4f}",
                        "iip3_dbm": "0",
                    }
                )
            per_cell = {
                "c": {"corner_label": "typ", "temp_c": "27", "vdd_v": "1.80"}
            }
            P.join_iip3_into_summary(per_cell, rows)
            return per_cell["c"]

        dpin = P.avail_power_dbm(2e-3) - P.avail_power_dbm(1e-3)
        ideal = cell(-100.0, -100.0 + 3.0 * dpin)
        self.assertAlmostEqual(float(ideal["im3_slope_2pt"]), 3.0, places=3)
        # IM3 growing only 2 dB/dB (compressing / IM5 contamination).
        off = cell(-100.0, -100.0 + 2.0 * dpin)
        self.assertAlmostEqual(float(off["im3_slope_2pt"]), 2.0, places=3)
        self.assertGreater(abs(float(off["im3_slope_2pt"]) - 3.0), 0.5)
        self.assertEqual(ideal["iip3_dbm_a1mv"], "0")

    def test_single_drive_level_gives_no_slope(self):
        per_cell = {"c": {"corner_label": "typ", "temp_c": "27", "vdd_v": "1.80"}}
        P.join_iip3_into_summary(per_cell, [])
        self.assertEqual(per_cell["c"]["im3_slope_2pt"], "")


class LogReaders(unittest.TestCase):
    def test_is_complete(self):
        self.assertTrue(P.is_complete(str(FIX / "sp_typ_27c_vdd1.80v.log")))
        self.assertTrue(P.is_complete(str(FIX / "iip3_typ_27c_vdd1.80v_a1mv.log")))
        self.assertFalse(P.is_complete(str(FIX / "sp_trunc.log")))

    def test_validate_sp_log(self):
        d, why = P.validate_sp_log(str(FIX / "sp_typ_27c_vdd1.80v.log"))
        self.assertEqual(why, [])
        self.assertEqual(d["ic1"], 0.0039403)
        self.assertEqual(d["pdc"], 0.00848596)
        self.assertEqual(d["vbe1"], 0.843494)
        self.assertEqual(d["gain"], {"lo": 11.5657, "mid": 11.5137, "hi": 11.4604})
        self.assertEqual(d["nf290"]["lo"], 2.65592)
        self.assertEqual(d["nf30015"]["lo"], 2.58821)
        self.assertEqual(set(d["nf290"]), {"lo", "mid", "hi"})

    def test_validate_sp_log_truncated_is_rejected(self):
        d, why = P.validate_sp_log(str(FIX / "sp_trunc.log"))
        self.assertIsNone(d)
        self.assertEqual(why, ["GAIN: missing key mid", "GAIN: missing key hi",
                               "NF: missing key lo", "NF: missing key mid",
                               "NF: missing key hi"])

    def test_validate_iip3_log(self):
        d, why = P.validate_iip3_log(str(FIX / "iip3_typ_27c_vdd1.80v_a1mv.log"))
        self.assertEqual(why, [])
        self.assertEqual(d["npts"], 65536)
        self.assertEqual(d["fft_df"], 3.8147e6)
        self.assertEqual(d["dft_tone1"], 0.00187927)
        self.assertEqual(d["dft_im3h"], 6.47937e-9)
        self.assertEqual(d["fft_im3l"], 6.5763e-9)
        self.assertEqual(d["fft_im5h"], 7.74664e-11)
        self.assertEqual(d["fft_src2"], 0.000999618)
        self.assertEqual(d["ic1"], 0.0039403)

    def test_iip3_reduction_of_fixture(self):
        # Hand chain for the fixture: tones ~1.878225 mV, IM3 ~6.5333e-9 V,
        # Pin = avail(1 mV). IIP3 = Pin + (Pout - PIM3)/2.
        d, why = P.validate_iip3_log(str(FIX / "iip3_typ_27c_vdd1.80v_a1mv.log"))
        self.assertEqual(why, [])
        t = (d["fft_tone1"] + d["fft_tone2"]) / 2
        i3 = (d["fft_im3l"] + d["fft_im3h"]) / 2
        pin = P.avail_power_dbm(1e-3)
        self.assertAlmostEqual(pin, -56.0206, places=4)  # (1e-3)^2/400 = 2.5 nW
        pout = P.out_power_dbm(t)
        self.assertAlmostEqual(pout, 10 * math.log10(t * t / 100 / 1e-3), places=9)
        iip3 = P.iip3_from(pin, pout, P.out_power_dbm(i3))
        # Committed value for this point: records/20260926-122301-088c734-iip3.csv,
        # row iip3_typ_27c_vdd1.80v_a1mv, iip3_dbm = -1.4345.
        self.assertAlmostEqual(iip3, -1.4345, places=3)

    def test_read_table(self):
        with tempfile.TemporaryDirectory() as td:
            p = os.path.join(td, "t.dat")
            with open(p, "w") as fh:
                fh.write(" 1.0 2.0 3.0\n\n 4.0e0 5 6\n")
            self.assertEqual(P.read_table(p, 3), [[1.0, 2.0, 3.0], [4.0, 5.0, 6.0]])
            with self.assertRaises(SystemExit):
                P.read_table(p, 4)
            empty = os.path.join(td, "e.dat")
            open(empty, "w").close()
            with self.assertRaises(SystemExit):
                P.read_table(empty, 3)


class Iip3MeasurementFields(unittest.TestCase):
    """The shared per-point measurement (issue #439): the 19 CSV fields both
    reducers record, in the column order they inherit from it."""

    FF = {"tone1": 0.00187927, "tone2": 0.00187718, "im3l": 6.5763e-09,
          "im3h": 6.49033e-09, "im5l": 4.95399e-11, "im5h": 7.74664e-11,
          "src1": 0.000999621, "fft_df": 3.8147e+06}
    DFT = {"dft_tone1": 0.00187927, "dft_tone2": 0.00187718,
           "dft_im3l": 6.58348e-09, "dft_im3h": 6.47937e-09,
           "ic1": 0.0039403, "idd": 0.00471442, "npts": 65536}

    def fields(self, fft=None, dft=None, amp=1e-3):
        return P.iip3_measurement_fields(amp, fft or self.FF, dft or self.DFT)

    def test_field_order_is_the_shared_csv_contract(self):
        fields, _iip3, _iip3_dft = self.fields()
        self.assertEqual(list(fields), [
            "amp_v_peak_per_tone", "src_tone_v_peak_measured",
            "pin_avail_dbm_per_tone", "pout_dbm_per_tone", "pim3_dbm",
            "gain_db", "iip3_dbm", "oip3_dbm", "iip3_dbm_dft_crosscheck",
            "v_tone1_out_v", "v_tone2_out_v", "v_im3l_out_v", "v_im3h_out_v",
            "v_im5_out_v", "im3_over_im5_db", "ic1_a", "idd_a", "fft_npts",
            "fft_df_hz"])

    def test_arithmetic_matches_the_definition(self):
        # Hand chain over the fixture's bins: Pin = avail(amp),
        # Pout/PIM3 = out_power_dbm of the averaged pairs,
        # IIP3 = Pin + (Pout - PIM3)/2, OIP3 = IIP3 + gain.
        fields, iip3, iip3_dft = self.fields()
        pin = P.avail_power_dbm(1e-3)
        t = (self.FF["tone1"] + self.FF["tone2"]) / 2
        i3 = (self.FF["im3l"] + self.FF["im3h"]) / 2
        im5 = (self.FF["im5l"] + self.FF["im5h"]) / 2
        pout, pim3 = P.out_power_dbm(t), P.out_power_dbm(i3)
        self.assertEqual(fields["pin_avail_dbm_per_tone"], f"{pin:.4f}")
        self.assertEqual(fields["pout_dbm_per_tone"], f"{pout:.4f}")
        self.assertEqual(fields["pim3_dbm"], f"{pim3:.4f}")
        self.assertEqual(fields["gain_db"], f"{pout - pin:.4f}")
        self.assertAlmostEqual(iip3, P.iip3_from(pin, pout, pim3), places=12)
        self.assertEqual(fields["iip3_dbm"], f"{iip3:.4f}")
        self.assertEqual(fields["oip3_dbm"], f"{iip3 + (pout - pin):.4f}")
        self.assertAlmostEqual(iip3_dft, P.iip3_from(
            pin,
            P.out_power_dbm((self.DFT["dft_tone1"] + self.DFT["dft_tone2"]) / 2),
            P.out_power_dbm((self.DFT["dft_im3l"] + self.DFT["dft_im3h"]) / 2)),
            places=12)
        self.assertEqual(fields["im3_over_im5_db"], f"{P.db20(i3 / im5):.2f}")

    def test_zero_im5_leaves_the_ratio_empty(self):
        fields, _iip3, _iip3_dft = self.fields(dict(self.FF, im5l=0.0, im5h=0.0))
        self.assertEqual(fields["im3_over_im5_db"], "")
        self.assertEqual(fields["v_im5_out_v"], "0.000000e+00")

    def test_absent_npts_formats_as_empty(self):
        dft = dict(self.DFT)
        del dft["npts"]
        fields, _iip3, _iip3_dft = self.fields(dft=dft)
        self.assertEqual(fields["fft_npts"], "")

    def test_zero_im5_log_reduces_to_an_empty_ratio_field(self):
        with tempfile.TemporaryDirectory() as td:
            log = os.path.join(td, "iip3_typ_27c_vdd1.80v_a1mv.log")
            with open(log, "w") as fh:
                fh.write("OP ic1 0.0039403 ic2 0.00393483 vce1 0.802693 "
                         "vce2 0.997307 idd 0.00471442\n"
                         "NPTS 65536\n"
                         "DFT tone1 0.00187927 tone2 0.00187718 "
                         "im3l 6.58348E-09 im3h 6.47937E-09 src1 0.000999621\n"
                         "FFTDF 3.8147E+06\n"
                         "FFT tone1 0.00187927 tone2 0.00187718 "
                         "im3l 6.5763E-09 im3h 6.49033E-09 "
                         "im5l 0.0 im5h 0.0 src1 0.000999621 src2 0.000999618\n"
                         "BENCH_COMPLETE\n")
            rows, skipped = P.build_iip3_rows(td)
            self.assertEqual(skipped, [])
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["im3_over_im5_db"], "")
            self.assertEqual(rows[0]["v_im5_out_v"], "0.000000e+00")
            self.assertEqual(rows[0]["fft_npts"], "65536")


SP = "sp_typ_27c_vdd1.80v"
A1 = "iip3_typ_27c_vdd1.80v_a1mv"
A2 = "iip3_typ_27c_vdd1.80v_a2mv"
A4 = "iip3_typ_27c_vdd1.80v_a4mv"
BCS_SP = "sp_bcs_27c_vdd1.80v"
BCS_A1 = "iip3_bcs_27c_vdd1.80v_a1mv"
BCS_A2 = "iip3_bcs_27c_vdd1.80v_a2mv"


def _write_table(path, ncols, nrows=2):
    with open(path, "w") as fh:
        for i in range(nrows):
            fh.write(" ".join(f"{0.5 + 0.01 * (i + j):.4f}" for j in range(ncols)) + "\n")


def make_cell(d: Path, sp_id: str, iip3_ids, sp_fix=SP, ip_fix=A1):
    """Synthesise one cell's artefacts from the committed fixture logs. The
    wrdata tables are synthetic: coverage tests care about which files exist
    and are complete, not about the numbers."""
    shutil.copy(FIX / f"{sp_fix}.log", d / f"{sp_id}.log")
    _write_table(d / f"{sp_id}.inband.dat", 24)
    _write_table(d / f"{sp_id}.stability.dat", 12)
    for pid in iip3_ids:
        shutil.copy(FIX / f"{ip_fix}.log", d / f"{pid}.log")


MANIFEST_TEXT = f"""# test inventory
kind campaign
sp {SP}
iip3 {A1}
iip3 {A2}
pair {A1} {A2}
iip3 {A4}
sp {BCS_SP}
iip3 {BCS_A1}
iip3 {BCS_A2}
pair {BCS_A1} {BCS_A2}
"""


class Coverage(unittest.TestCase):
    """Expected-point manifest: absent / truncated / dropped-level cases."""

    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.addCleanup(self._td.cleanup)
        self.td = Path(self._td.name)
        self.cd = self.td / "corners"
        self.cd.mkdir()
        make_cell(self.cd, SP, [A1, A2, A4])
        make_cell(self.cd, BCS_SP, [BCS_A1, BCS_A2])
        self.manifest = self.td / "expected.txt"
        self.manifest.write_text(MANIFEST_TEXT)

    def run_main(self, *extra, manifest=True):
        argv = [
            "parse_lna_sweep.py",
            "--corners-dir", str(self.cd),
            "--sparam-csv", str(self.td / "sp.csv"),
            "--iip3-csv", str(self.td / "ip.csv"),
            "--summary-csv", str(self.td / "sum.csv"),
            "--coverage-json", str(self.td / "cov.json"),
        ]
        if manifest:
            argv += ["--manifest", str(self.manifest)]
        argv += list(extra)
        old = sys.argv
        sys.argv = argv
        try:
            with contextlib.redirect_stderr(io.StringIO()):
                return P.main()
        finally:
            sys.argv = old

    def cov(self):
        import json
        return json.loads((self.td / "cov.json").read_text())

    def test_valid_inventory_is_complete(self):
        self.assertEqual(self.run_main("--strict"), 0)
        c = self.cov()
        self.assertEqual(c["status"], "complete")
        self.assertEqual((c["missing"], c["failed"], c["missing_drive_pairs"]), ([], [], []))
        self.assertEqual(len(c["completed"]), len(c["expected"]), 8)
        self.assertIn("complete", "\n".join(P.coverage_prose(c)))
        self.assertNotIn("PARTIAL", "\n".join(P.coverage_prose(c)))

    def test_valid_smoke_inventory(self):
        for f in list(self.cd.glob("*bcs*")) + [self.cd / f"{A4}.log"]:
            f.unlink()
        self.manifest.write_text(
            f"kind smoke\nsp {SP}\niip3 {A1}\niip3 {A2}\npair {A1} {A2}\n"
        )
        self.assertEqual(self.run_main("--strict"), 0)
        c = self.cov()
        self.assertEqual(c["status"], "complete")
        self.assertEqual(c["inventory_kind"], "smoke")
        prose = "\n".join(P.coverage_prose(c))
        self.assertIn("NOT a PVT campaign", prose)

    def test_deleted_sp_log_is_reported_and_distinct_exit(self):
        (self.cd / f"{BCS_SP}.log").unlink()
        # diagnostic reduction still succeeds and is marked partial
        self.assertEqual(self.run_main(), 0)
        self.assertEqual(self.cov()["missing"], [BCS_SP])
        self.assertEqual(self.cov()["status"], "partial")
        self.assertEqual(self.run_main("--strict"), P.STRICT_EXIT_BASE + P.EXIT_MISSING)

    def test_truncated_log_is_failed_not_missing(self):
        shutil.copy(FIX / "sp_trunc.log", self.cd / f"{BCS_SP}.log")
        self.assertEqual(self.run_main("--strict"), P.STRICT_EXIT_BASE + P.EXIT_FAILED)
        c = self.cov()
        self.assertEqual((c["missing"], c["failed"]), ([], [BCS_SP]))

    def test_removed_iip3_level_breaks_drive_pair(self):
        (self.cd / f"{BCS_A2}.log").unlink()
        self.assertEqual(
            self.run_main("--strict"),
            P.STRICT_EXIT_BASE + P.EXIT_MISSING + P.EXIT_PAIR,
        )
        c = self.cov()
        self.assertEqual(c["missing"], [BCS_A2])
        self.assertEqual(c["missing_drive_pairs"],
                         [{"points": [BCS_A1, BCS_A2], "unavailable": [BCS_A2]}])
        prose = "\n".join(P.coverage_prose(c))
        self.assertIn("PARTIAL INVENTORY", prose)
        self.assertIn("NOT a full campaign", prose)
        self.assertIn(BCS_A2, prose)

    def test_nominal_only_level_is_not_a_required_pair_member(self):
        # Dropping the nominal-only 4 mV level is a missing point but leaves
        # the mandatory pair intact; non-nominal cells never list it at all.
        (self.cd / f"{A4}.log").unlink()
        self.assertEqual(self.run_main("--strict"), P.STRICT_EXIT_BASE + P.EXIT_MISSING)
        c = self.cov()
        self.assertEqual(c["missing_drive_pairs"], [])
        self.assertNotIn(A4.replace("typ", "bcs"), c["expected"])

    def test_extra_levels_on_disk_are_unexpected_not_required(self):
        shutil.copy(FIX / f"{A1}.log", self.cd / "iip3_bcs_27c_vdd1.80v_a4mv.log")
        self.assertEqual(self.run_main("--strict"), 0)
        self.assertEqual(self.cov()["unexpected"], ["iip3_bcs_27c_vdd1.80v_a4mv"])
        # Issue #180: diagnostic only -- never part of the campaign IIP3 CSV.
        import csv
        ids = [r["point_id"] for r in csv.DictReader(open(self.td / "ip.csv"))]
        self.assertNotIn("iip3_bcs_27c_vdd1.80v_a4mv", ids)
        self.assertIn(A4, ids)

    def test_sp_log_without_wrdata_is_failed(self):
        (self.cd / f"{BCS_SP}.stability.dat").unlink()
        self.assertEqual(self.run_main("--strict"), P.STRICT_EXIT_BASE + P.EXIT_FAILED)

    def test_historical_replay_without_manifest_unchanged(self):
        self.assertEqual(self.run_main(manifest=False), 0)
        self.assertFalse((self.td / "cov.json").exists())
        self.assertIn("NOT established", "\n".join(P.coverage_prose(None)))

    def test_strict_requires_manifest(self):
        with self.assertRaises(SystemExit):
            self.run_main("--strict", manifest=False)

    def test_manifest_rejects_bad_lines(self):
        self.manifest.write_text("bogus line\n")
        with self.assertRaises(SystemExit):
            P.read_manifest(str(self.manifest))
        self.manifest.write_text(f"sp {SP}\npair {A1} {A2}\n")
        with self.assertRaises(SystemExit):
            P.read_manifest(str(self.manifest))

    def test_committed_record_dir_has_no_sidecars_required(self):
        # Historical records predate the manifest; nothing is demanded of them.
        self.assertFalse(
            list((LNA / "records").glob(f"{RECORD}-expected-points.txt"))
        )


GRID_LINES = (
    "grid inband lin 11 2.4e9 2.4835e9\n"
    "grid stability dec 40 1e7 3e10\n"
)


def grid_freqs(kind):
    # Hand-derived: lin 11 pts 2.4e9..2.4835e9; dec 40/decade from 1e7 gives
    # floor(40*log10(3000))+1 = 140 points ending at 1e7*10^(139/40) = 2.985e10.
    if kind == "inband":
        return [2.4e9 + i * 8.35e6 for i in range(11)]
    return [1e7 * 10 ** (i / 40) for i in range(140)]


def write_grid_table(path, kind, freqs=None, edit=None):
    ncols, scale_cols = (24, [0, 3, 6, 9, 12, 14, 16, 18, 21]) if kind == "inband" else (12, [0, 2, 4, 6, 8, 10])
    freqs = grid_freqs(kind) if freqs is None else freqs
    with open(path, "w") as fh:
        for i, f in enumerate(freqs):
            row = [0.5 + 0.001 * i] * ncols
            for c in scale_cols:
                row[c] = f
            if edit:
                edit(i, row)
            fh.write(" ".join(f"{v:.8e}" for v in row) + "\n")


class GridHarness(unittest.TestCase):
    """Shared temp-dir/manifest harness (no tests of its own)."""

    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.addCleanup(self._td.cleanup)
        self.td = Path(self._td.name)
        self.cd = self.td / "corners"
        self.cd.mkdir()
        make_cell(self.cd, SP, [A1, A2])
        self.write(SP)
        self.manifest = self.td / "expected.txt"
        self.manifest.write_text(
            f"kind smoke\n{GRID_LINES}sp {SP}\niip3 {A1}\niip3 {A2}\npair {A1} {A2}\n"
        )

    def write(self, pid, inband=None, stab=None):
        write_grid_table(self.cd / f"{pid}.inband.dat", "inband", **(inband or {}))
        write_grid_table(self.cd / f"{pid}.stability.dat", "stability", **(stab or {}))

    def run_main(self, *extra):
        argv = ["parse_lna_sweep.py", "--corners-dir", str(self.cd),
                "--sparam-csv", str(self.td / "sp.csv"),
                "--iip3-csv", str(self.td / "ip.csv"),
                "--summary-csv", str(self.td / "sum.csv"),
                "--coverage-json", str(self.td / "cov.json"),
                "--manifest", str(self.manifest), *extra]
        old = sys.argv
        sys.argv = argv
        try:
            with contextlib.redirect_stderr(io.StringIO()):
                return P.main()
        finally:
            sys.argv = old

    def cov(self):
        import json
        return json.loads((self.td / "cov.json").read_text())

    def assert_invalid(self, artifact, needle):
        self.assertEqual(self.run_main("--strict"), P.STRICT_EXIT_BASE + P.EXIT_GRID)
        c = self.cov()
        self.assertEqual(c["status"], "partial")
        self.assertEqual(c["completed"], [A1, A2])
        hits = [g for g in c["invalid_grids"] if g["artifact"] == f"{SP}.{artifact}.dat"]
        self.assertTrue(hits, c["invalid_grids"])
        self.assertTrue(any(needle in g["reason"] for g in hits), hits)
        self.assertEqual(hits[0]["point"], SP)
        self.assertIn("Invalid frequency grid", "\n".join(P.coverage_prose(c)))


class FrequencyGrid(GridHarness):
    """Raw-table frequency contract: a complete log with a bad table is not
    a completed point."""

    def test_expected_grid_shapes(self):
        g = P.expected_grid({"mode": "dec", "n": 40, "lo": 1e7, "hi": 3e10})
        self.assertEqual(len(g), 140)
        self.assertAlmostEqual(g[-1] / 2.98538262e10, 1.0, places=8)
        self.assertEqual(len(P.expected_grid({"mode": "lin", "n": 11, "lo": 2.4e9, "hi": 2.4835e9})), 11)

    def test_valid_grids_are_complete_and_smoke_keeps_contract(self):
        self.assertEqual(self.run_main("--strict"), 0)
        c = self.cov()
        self.assertEqual(c["status"], "complete")
        self.assertEqual(c["inventory_kind"], "smoke")
        self.assertEqual(c["invalid_grids"], [])
        self.assertEqual(set(c["frequency_grid_contract"]), {"inband", "stability"})
        self.assertIn("validated", "\n".join(P.coverage_prose(c)))
        self.assertNotIn("NOT validated", "\n".join(P.coverage_prose(c)))

    def test_legacy_manifest_without_contract_is_marked_unvalidated(self):
        self.manifest.write_text(f"sp {SP}\niip3 {A1}\niip3 {A2}\npair {A1} {A2}\n")
        write_grid_table(self.cd / f"{SP}.inband.dat", "inband", freqs=grid_freqs("inband")[:3])
        self.assertEqual(self.run_main("--strict"), 0)
        c = self.cov()
        self.assertIn("legacy", c["frequency_grid_contract"])
        self.assertIn("NOT validated", "\n".join(P.coverage_prose(c)))

    def test_deleted_interior_row(self):
        f = grid_freqs("stability")
        del f[70]
        self.write(SP, stab={"freqs": f})
        self.assert_invalid("stability", "139 frequency points, expected 140")
        self.assertIn("first grid mismatch at row 71",
                      "\n".join(g["reason"] for g in self.cov()["invalid_grids"]))

    def test_deleted_interior_row_inband_same_count_shape(self):
        f = grid_freqs("inband")
        del f[5]
        self.write(SP, inband={"freqs": f})
        self.assert_invalid("inband", "10 frequency points, expected 11")

    def test_shortened_upper_endpoint(self):
        f = grid_freqs("inband")[:-1] + [2.45e9]
        self.write(SP, inband={"freqs": f})
        self.assert_invalid("inband", "upper endpoint")

    def test_truncated_table_valid_width_rows(self):
        self.write(SP, stab={"freqs": grid_freqs("stability")[:100]})
        self.assert_invalid("stability", "100 frequency points, expected 140")

    def test_duplicate_frequency(self):
        f = grid_freqs("inband")
        f[4] = f[3]
        self.write(SP, inband={"freqs": f})
        self.assert_invalid("inband", "duplicate frequency")

    def test_unordered_frequency(self):
        f = grid_freqs("inband")
        f[4], f[5] = f[5], f[4]
        self.write(SP, inband={"freqs": f})
        self.assert_invalid("inband", "not increasing")

    def test_inconsistent_repeated_scale_column(self):
        def edit(i, row):
            if i == 3:
                row[9] *= 1.01
        self.write(SP, inband={"edit": edit})
        self.assert_invalid("inband", "repeated frequency column 9")

    def test_nan_and_inf(self):
        for bad in ("nan", "inf"):
            def edit(i, row, bad=bad):
                if i == 2:
                    row[13] = float(bad)
            self.write(SP, stab=None, inband={"edit": edit})
            self.assert_invalid("inband", "non-finite")

    def test_wrong_width_row_reported(self):
        (self.cd / f"{SP}.stability.dat").write_text("1.0 2.0\n")
        self.assert_invalid("stability", "expected 12 columns")

    def test_invalid_point_excluded_from_extrema_and_nonstrict_still_reduces(self):
        make_cell(self.cd, BCS_SP, [BCS_A1, BCS_A2])
        self.write(BCS_SP)
        self.manifest.write_text(
            f"kind campaign\n{GRID_LINES}sp {SP}\nsp {BCS_SP}\n"
            f"iip3 {A1}\niip3 {A2}\npair {A1} {A2}\n"
            f"iip3 {BCS_A1}\niip3 {BCS_A2}\npair {BCS_A1} {BCS_A2}\n"
        )
        self.write(SP, inband={"freqs": grid_freqs("inband")[:-1]})
        self.assertEqual(self.run_main(), 0)
        import csv
        ids = {r["point_id"] for r in csv.DictReader(open(self.td / "sum.csv"))}
        self.assertEqual(ids, {BCS_SP})
        self.assertEqual(self.cov()["status"], "partial")
        self.assertEqual(self.run_main("--strict"), P.STRICT_EXIT_BASE + P.EXIT_GRID)

    def test_failed_run_keeps_its_own_exit_bit_alongside_grid_bit(self):
        make_cell(self.cd, BCS_SP, [BCS_A1, BCS_A2])
        self.write(BCS_SP)
        self.manifest.write_text(
            f"{GRID_LINES}sp {SP}\nsp {BCS_SP}\niip3 {A1}\niip3 {A2}\npair {A1} {A2}\n"
        )
        (self.cd / f"{BCS_SP}.stability.dat").unlink()
        self.write(SP, inband={"freqs": grid_freqs("inband")[:-1]})
        self.assertEqual(self.run_main("--strict"),
                         P.STRICT_EXIT_BASE + P.EXIT_FAILED + P.EXIT_GRID)

    def test_manifest_grid_parsing_rejects_garbage(self):
        for bad in ("grid inband lin x 1 2", "grid inband lin 11 5 1",
                    "grid foo lin 11 1 2", "grid inband lin 11 1 2"):
            self.manifest.write_text(f"sp {SP}\n{bad}\n")
            with self.assertRaises(SystemExit):
                P.read_manifest(str(self.manifest))

    def test_committed_record_tables_satisfy_the_contract(self):
        # Read-only: the real 088c734 tables must satisfy the grid derived
        # from the deck, proving the tolerances fit real ngspice output.
        d = LNA / "corners" / RECORD
        specs = {"inband": {"mode": "lin", "n": 11, "lo": 2.4e9, "hi": 2.4835e9},
                 "stability": {"mode": "dec", "n": 40, "lo": 1e7, "hi": 3e10}}
        files = sorted(d.glob("sp_*.inband.dat"))[:6] + sorted(d.glob("sp_*.stability.dat"))[:6]
        self.assertTrue(files)
        for f in files:
            kind = "inband" if f.name.endswith(".inband.dat") else "stability"
            self.assertEqual(P.validate_table(str(f), kind, specs[kind]), [], f.name)


NF_LINE = "grid nf290 lin 11 2.4e9 2.4835e9\n"
# lo/mid/hi values of tests/fixtures/sp_typ_27c_vdd1.80v.log (the cross-check).
NF_LMH = {0: 2.65592, 5: 2.65551, 10: 2.6551}


def write_nf_table(path, freqs=None, nf=None, peak=None):
    """Synthetic-fixture 290 K NF table: flat-ish, optionally an interior
    peak that none of the lo/mid/hi samples can see."""
    freqs = grid_freqs("inband") if freqs is None else freqs
    with open(path, "w") as fh:
        for i, f in enumerate(freqs):
            v = NF_LMH.get(i, 2.6) if nf is None else nf[i]
            if peak and i == peak[0]:
                v = peak[1]
            fh.write(f" {f:.8e} {v:.8e} {f:.8e} {v - 0.0677:.8e}\n")


class Nf290Grid(GridHarness):
    """Issue #134: the independent 290 K NF sweep covers the whole in-band
    grid; malformed tables never produce a complete-grid summary."""

    def setUp(self):
        super().setUp()
        self.manifest.write_text(
            f"kind smoke\n{GRID_LINES}{NF_LINE}sp {SP}\niip3 {A1}\niip3 {A2}\npair {A1} {A2}\n")
        write_nf_table(self.cd / f"{SP}.nf290.dat")

    def run_main(self, *extra):
        return super().run_main("--nf-csv", str(self.td / "nf.csv"), *extra)

    def summary(self):
        import csv
        return list(csv.DictReader(open(self.td / "sum.csv")))[0]

    def test_valid_grid_reports_worst_sample_frequency_and_limits(self):
        self.assertEqual(self.run_main("--strict"), 0)
        r = self.summary()
        self.assertEqual(r["nf290_n_samples"], "11")
        self.assertEqual(r["nf290_db_worst"], "2.6559")  # band lo, first max
        self.assertEqual(float(r["nf290_f_at_worst_hz"]), 2.4e9)
        self.assertIn("lin 11 pts 2.4..2.4835 GHz", r["nf290_grid"])
        self.assertIn("not a continuous-band bound", r["nf290_sampling"])
        self.assertIn("8.35 MHz", r["nf290_sampling"])
        self.assertEqual(r["nf290_db_at_band_mid"], "2.6555")  # cross-check retained
        import csv
        rows = list(csv.DictReader(open(self.td / "nf.csv")))
        self.assertEqual(len(rows), 11)  # raw table retained
        self.assertEqual({r["freq_hz"] for r in rows}, {f"{f:.6e}" for f in grid_freqs("inband")})

    def test_interior_peak_beats_lo_mid_hi(self):
        write_nf_table(self.cd / f"{SP}.nf290.dat", peak=(3, 2.9))
        self.assertEqual(self.run_main("--strict"), 0)
        r = self.summary()
        self.assertEqual(r["nf290_db_worst"], "2.9000")
        self.assertAlmostEqual(float(r["nf290_f_at_worst_hz"]), 2.4e9 + 3 * 8.35e6, delta=10)
        self.assertEqual(r["nf290_db_at_band_lo"], "2.6559")  # 3-point view would say 2.6559
        self.assertIn("2.9", P.headlines(str(self.td / "sum.csv"), str(self.td / "ip.csv")))

    def test_headline_states_grid_and_limit(self):
        write_nf_table(self.cd / f"{SP}.nf290.dat", peak=(3, 2.9))
        self.run_main()
        h = P.headlines(str(self.td / "sum.csv"), str(self.td / "ip.csv"))
        nf_line = next(l for l in h.splitlines() if "NF (T0 = 290 K" in l)
        self.assertIn("2.425050e+09 Hz", nf_line)
        self.assertIn("lin 11 pts", nf_line)
        self.assertIn("peak narrower than the spacing", nf_line)

    def test_missing_interior_row_is_invalid(self):
        f = grid_freqs("inband")
        del f[4]
        write_nf_table(self.cd / f"{SP}.nf290.dat", freqs=f, nf=[2.6] * 10)
        self.assertEqual(self.run_main("--strict"), P.STRICT_EXIT_BASE + P.EXIT_GRID)
        self.assertEqual(self.cov()["status"], "partial")
        self.assertTrue(any(g["artifact"].endswith(".nf290.dat") for g in self.cov()["invalid_grids"]))

    def test_missing_file_is_failed_point(self):
        (self.cd / f"{SP}.nf290.dat").unlink()
        self.assertEqual(self.run_main("--strict"), P.STRICT_EXIT_BASE + P.EXIT_FAILED)

    def test_duplicate_and_nonfinite_samples_are_invalid(self):
        f = grid_freqs("inband")
        f[5] = f[4]
        write_nf_table(self.cd / f"{SP}.nf290.dat", freqs=f)
        self.assertEqual(self.run_main("--strict"), P.STRICT_EXIT_BASE + P.EXIT_GRID)
        self.assertTrue(any("duplicate" in g["reason"] for g in self.cov()["invalid_grids"]))
        for bad in (float("nan"), float("inf")):
            nf = [2.6] * 11
            nf[7] = bad
            write_nf_table(self.cd / f"{SP}.nf290.dat", nf=nf)
            self.assertEqual(self.run_main("--strict"), P.STRICT_EXIT_BASE + P.EXIT_GRID)
            self.assertTrue(any("non-finite" in g["reason"] for g in self.cov()["invalid_grids"]))

    def test_without_manifest_gaps_and_short_tables_still_rejected(self):
        why = P.validate_nf_table(str(self.cd / f"{SP}.nf290.dat"))
        self.assertEqual(why, [])
        f = grid_freqs("inband")
        write_nf_table(self.cd / f"{SP}.nf290.dat", freqs=[f[0], f[5], f[10]], nf=[2.6] * 3)
        self.assertTrue(P.validate_nf_table(str(self.cd / f"{SP}.nf290.dat")))  # 3 points
        del f[4]
        write_nf_table(self.cd / f"{SP}.nf290.dat", freqs=f, nf=[2.6] * 10)
        self.assertTrue(P.validate_nf_table(str(self.cd / f"{SP}.nf290.dat")))

    def test_grid_disagreeing_with_lo_mid_hi_crosscheck_is_excluded(self):
        nf = [2.6] * 11
        write_nf_table(self.cd / f"{SP}.nf290.dat", nf=nf)  # lo/mid/hi 2.6 != log
        self.assertNotEqual(self.run_main("--strict"), 0)

    def test_coverage_crosscheck_reuses_the_validated_log_parse(self):
        # Issue #425: with lo/mid/hi consistent with the 290 K table the
        # cross-check passes under --strict, and within coverage the
        # S-parameter log is validated exactly once -- the cross-check
        # consumes the parse validate_sp_log returned rather than
        # re-reading the log.
        self.assertEqual(self.run_main("--strict"), 0)
        self.assertEqual(self.cov()["status"], "complete")
        calls = []
        real = P.validate_sp_log
        P.validate_sp_log = lambda path: calls.append(path) or real(path)
        try:
            cov = P.compute_coverage(str(self.cd), P.read_manifest(str(self.manifest)))
        finally:
            P.validate_sp_log = real
        self.assertEqual(calls, [str(self.cd / f"{SP}.log")])
        self.assertEqual(cov["status"], "complete")

    def test_mismatched_nf_upper_endpoint_names_point_and_table(self):
        # Issue #425 regression check: a shortened nf290 upper endpoint is
        # reported against the affected point and its .nf290.dat table.
        f = grid_freqs("inband")
        f[-1] = 2.4834e9  # still increasing, but off contract hi by ~4e-5 rel
        write_nf_table(self.cd / f"{SP}.nf290.dat", freqs=f)
        self.assertEqual(self.run_main("--strict"), P.STRICT_EXIT_BASE + P.EXIT_GRID)
        c = self.cov()
        self.assertEqual(c["status"], "partial")
        hits = [g for g in c["invalid_grids"] if g["artifact"] == f"{SP}.nf290.dat"]
        self.assertEqual(len(hits), 2, c["invalid_grids"])
        self.assertEqual({g["point"] for g in hits}, {SP})
        self.assertIn("upper endpoint", hits[0]["reason"])
        self.assertNotIn(SP, c["completed"])

    def test_denser_grid_via_manifest(self):
        n = 21
        self.manifest.write_text(
            f"kind smoke\n{GRID_LINES}grid nf290 lin {n} 2.4e9 2.4835e9\nsp {SP}\n"
            f"iip3 {A1}\niip3 {A2}\npair {A1} {A2}\n")
        f = [2.4e9 + i * 4.175e6 for i in range(n)]
        write_nf_table(self.cd / f"{SP}.nf290.dat", freqs=f,
                       nf=[{0: 2.65592, 10: 2.65551, 20: 2.6551}.get(i, 2.6) for i in range(n)])
        self.assertEqual(self.run_main("--strict"), 0)
        self.assertEqual(self.summary()["nf290_n_samples"], "21")

    def test_manifest_rejects_even_or_small_nf_grid(self):
        for bad in ("grid nf290 lin 10 2.4e9 2.4835e9", "grid nf290 lin 3 2.4e9 2.4835e9"):
            self.manifest.write_text(f"{GRID_LINES}{bad}\nsp {SP}\n")
            with self.assertRaises(SystemExit):
                P.read_manifest(str(self.manifest))

    def test_historical_points_are_labelled_three_point_when_mixed(self):
        # A directory with no nf290 tables at all keeps the historical column
        # set; with one grid cell, the legacy cell is explicitly marked.
        (self.cd / f"{SP}.nf290.dat").unlink()
        self.manifest.write_text(
            f"kind smoke\n{GRID_LINES}sp {SP}\niip3 {A1}\niip3 {A2}\npair {A1} {A2}\n")
        self.assertEqual(self.run_main("--strict"), 0)
        self.assertNotIn("nf290_n_samples", self.summary())
        import shutil as sh
        for ext in (".log", ".inband.dat", ".stability.dat"):
            sh.copy(self.cd / f"{SP}{ext}", self.cd / f"{BCS_SP}{ext}")
        write_nf_table(self.cd / f"{SP}.nf290.dat")
        rows, per_cell, _, _ = P.build_sparam_rows(str(self.cd))
        self.assertEqual(per_cell[SP]["nf290_n_samples"], "11")
        self.assertEqual(per_cell[BCS_SP]["nf290_n_samples"], "3")
        self.assertIn("HISTORICAL three-point", per_cell[BCS_SP]["nf290_grid"])


class IIP3MethodValidity(unittest.TestCase):
    """Per-cell IIP3 method validity (issue #137): synthetic data only."""

    DPIN = P.avail_power_dbm(2e-3) - P.avail_power_dbm(1e-3)

    def pair(self, slope, corner="typ", temp="27", vdd="1.80", iip3=(-5.0, -5.0)):
        rows = []
        for tag, amp, pim3, ip in (
            ("a1mv", 1e-3, -100.0, iip3[0]),
            ("a2mv", 2e-3, -100.0 + slope * self.DPIN, iip3[1]),
        ):
            rows.append(
                {
                    "point_id": f"iip3_{corner}_{temp}c_vdd{vdd}v_{tag}",
                    "corner_label": corner,
                    "temp_c": temp,
                    "vdd_v": vdd,
                    "amp_v_peak_per_tone": f"{amp:.6e}",
                    "pin_avail_dbm_per_tone": f"{P.avail_power_dbm(amp):.4f}",
                    "pim3_dbm": f"{pim3:.4f}",
                    "iip3_dbm": f"{ip:.4f}",
                }
            )
        return rows

    def headline(self, rows, cells, tol=P.IIP3_SLOPE_TOL):
        with tempfile.TemporaryDirectory() as td:
            per_cell = {
                i: {"corner_label": c[0], "temp_c": c[1], "vdd_v": c[2]}
                for i, c in enumerate(cells)
            }
            P.join_iip3_into_summary(per_cell, rows)
            sm = [dict(per_cell[k], **_SUMMARY_STUB) for k in sorted(per_cell)]
            P.write_csv(os.path.join(td, "s.csv"), sm, list(sm[0].keys()))
            P.write_csv(os.path.join(td, "i.csv"), rows, list(rows[0].keys()))
            return P.headlines(os.path.join(td, "s.csv"), os.path.join(td, "i.csv"), tol)

    def test_valid_and_documented_tolerance(self):
        self.assertEqual(P.IIP3_SLOPE_TOL, 0.15)
        v, why = P.classify_iip3_cell(self.pair(3.0))
        self.assertEqual((v, why), ("valid", "slope 3.000 within 3 +/- 0.15"))

    def test_slope_1_and_5_invalid_with_reasons(self):
        self.assertEqual(
            P.classify_iip3_cell(self.pair(1.0)),
            ("invalid", "slope 1.000 outside 3 +/- 0.15"),
        )
        self.assertEqual(
            P.classify_iip3_cell(self.pair(5.0)),
            ("invalid", "slope 5.000 outside 3 +/- 0.15"),
        )

    def test_boundary_is_inclusive_and_deterministic(self):
        for s, want in ((3.15, "valid"), (2.85, "valid"), (3.16, "invalid"), (2.84, "invalid")):
            self.assertEqual(P.classify_iip3_cell(self.pair(s))[0], want, s)
        self.assertEqual(P.classify_iip3_cell(self.pair(3.2), tol=0.2)[0], "valid")

    def test_unknown_cases_do_not_raise(self):
        full = self.pair(3.0)
        self.assertEqual(P.classify_iip3_cell([])[0], "unknown")
        v, why = P.classify_iip3_cell(full[:1])
        self.assertEqual(v, "unknown")
        self.assertIn("a2mv", why)
        self.assertIn("duplicated", P.classify_iip3_cell(full + full[:1])[1])
        for bad in ("nan", "inf", "-inf", ""):
            rows = self.pair(3.0)
            rows[1]["pim3_dbm"] = bad
            v, why = P.classify_iip3_cell(rows)
            self.assertEqual(v, "unknown", bad)
            self.assertEqual(why, "nonfinite or unparsable pim3_dbm at a2mv")
        rows = self.pair(3.0)
        rows[1]["pin_avail_dbm_per_tone"] = rows[0]["pin_avail_dbm_per_tone"]
        self.assertEqual(
            P.classify_iip3_cell(rows),
            ("unknown", "zero Pin step between drive levels"),
        )

    def test_slope_helper_is_the_single_rounded_arithmetic(self):
        # im3_slope_2pt (issue #492) is the one two-point slope computation
        # behind the summary column and the verdict: rounded to the 3 decimals
        # the summary CSV records, None when the Pin step is zero.
        def row(pin, pim3):
            return {"pin_avail_dbm_per_tone": f"{pin:.4f}",
                    "pim3_dbm": f"{pim3:.4f}"}

        self.assertEqual(P.im3_slope_2pt(row(-50.0, -100.0), row(-44.0, -82.0)), 3.0)
        self.assertEqual(P.im3_slope_2pt(row(-50.0, -100.0), row(-44.0, -86.0)), 2.333)
        self.assertIsNone(P.im3_slope_2pt(row(-50.0, -100.0), row(-50.0, -82.0)))

    def test_summary_slope_string_matches_the_verdict_reason(self):
        # The CSV column and the validity reason quote one computation, so a
        # rounding change cannot make the displayed slope disagree with the
        # reason the intercept was accepted or rejected (issue #492).
        for slope in (3.0, 3.15, 2.84, 1.0):
            rows = self.pair(slope)
            per_cell = {"c": {"corner_label": "typ", "temp_c": "27", "vdd_v": "1.80"}}
            P.join_iip3_into_summary(per_cell, rows)
            _v, why = P.classify_iip3_cell(rows)
            self.assertIn(f"slope {per_cell['c']['im3_slope_2pt']} ", why, slope)

    def test_invalid_pair_cannot_claim_cubic_assumption(self):
        for slope in (1.0, 5.0):
            h = self.headline(self.pair(slope), [("typ", "27", "1.80")])
            self.assertNotIn("holds at every cell", h)
            self.assertIn("NO accepted intercept", h)
            self.assertIn("0 valid / 1 invalid / 0 unknown of 1 cells", h)
            self.assertNotIn("across all points", h)

    def test_all_valid_keeps_original_wording(self):
        h = self.headline(self.pair(3.0), [("typ", "27", "1.80")])
        self.assertIn("holds at every cell", h)
        self.assertIn("IIP3 (two-tone, 2 drive points)", h)

    def test_mixed_cells_extrema_only_over_valid(self):
        rows = (
            self.pair(3.0, "typ", "27", iip3=(-5.0, -4.0))
            + self.pair(5.0, "bcs", "27", iip3=(-90.0, 90.0))  # invalid
            + self.pair(1.0, "wcs", "27", iip3=(-80.0, 80.0))  # invalid
        )
        rows += self.pair(3.0, "tt", "85")[:1]  # unknown: a2mv missing
        cells = [("typ", "27", "1.80"), ("bcs", "27", "1.80"), ("wcs", "27", "1.80"),
                 ("tt", "85", "1.80")]
        h = self.headline(rows, cells)
        self.assertNotIn("holds at every cell", h)
        self.assertIn("1 valid / 2 invalid / 1 unknown of 4 cells", h)
        self.assertIn("min -5.0000 dBm at typ/27 C", h)
        self.assertIn("max -4.0000 dBm at typ/27 C", h)
        self.assertNotIn("90.0000", h)
        self.assertNotIn("-80.0000", h)
        self.assertIn("claimed only at the valid cells", h)

    def test_zero_valid_cells_no_accepted_claim(self):
        rows = self.pair(5.0, "bcs") + self.pair(1.0, "wcs")
        h = self.headline(rows, [("bcs", "27", "1.80"), ("wcs", "27", "1.80")])
        self.assertIn("NO accepted intercept", h)
        self.assertIn("no cell has a validated slope", h)

    def test_validity_does_not_change_summary_columns(self):
        per_cell = {"c": {"corner_label": "typ", "temp_c": "27", "vdd_v": "1.80"}}
        P.join_iip3_into_summary(per_cell, self.pair(5.0))
        self.assertNotIn("iip3_method_validity", per_cell["c"])
        self.assertEqual(per_cell["c"]["im3_slope_2pt"], "5.000")


_SUMMARY_STUB = {'point_id': 'sp_bcs_-40c_vdd1.62v', 'ic1_a': '3.898010e-03', 'ic2_a': '3.896460e-03', 'vce1_v': '0.5967', 'vce2_v': '1.0233', 'vbe1_v': '0.8894', 'idd_a': '4.643000e-03', 'pdc_w': '7.521660e-03', 's11_db_worst': '-2.9695', 's21_db_min': '12.1454', 's21_db_max': '12.2799', 's22_db_worst': '-0.0036', 'k_inband_min': '4.404008', 'mu_inband_min': '1.000306', 'mag_delta_inband_max': '0.710134', 'nf_sp_db_at_band_lo': '2.2051', 'nfmin_sp_db_at_band_lo': '2.0823', 'nf290_db_worst': '1.8522', 'nf290_db_at_band_lo': '1.8522', 'nf290_db_at_band_mid': '1.8519', 'nf290_db_at_band_hi': '1.8516', 'nf30015_db_at_band_lo': '1.8009', 'gain_ac_db_at_band_lo': '12.2799', 'gain_ac_minus_s21_db': '-0.0000', 'k_broadband_min': '-2.950322', 'f_at_k_broadband_min_hz': '5.011872e+07', 'n_broadband_pts_k_lt_1': '61', 'n_broadband_pts': '140', 'mu_broadband_min': '0.999996', 'f_at_mu_broadband_min_hz': '5.956621e+08', 'n_broadband_pts_mu_lt_1': '61', 'mag_delta_broadband_max': '0.811068', 'f_at_mag_delta_broadband_max_hz': '1.000000e+07', 's11_mag_broadband_max': '0.811068', 'f_at_s11_mag_broadband_max_hz': '1.000000e+07', 's22_mag_broadband_max': '1.000000', 'f_at_s22_mag_broadband_max_hz': '1.584893e+08'}


class RecordRegression(unittest.TestCase):
    """Re-parse a committed record's retained raw artefacts; the output must
    match the committed CSVs byte-for-byte and the record's headline text."""

    def test_reparse_reproduces_committed_record(self):
        corners = LNA / "corners" / RECORD
        rec = LNA / "records"
        with tempfile.TemporaryDirectory() as td:
            out = {k: os.path.join(td, k + ".csv") for k in ("sparam", "iip3", "summary")}
            sp, per_cell, sp_skipped, _nf = P.build_sparam_rows(str(corners))
            ip, ip_skipped = P.build_iip3_rows(str(corners))
            P.join_iip3_into_summary(per_cell, ip)
            P.write_csv(out["sparam"], sp, list(sp[0].keys()))
            P.write_csv(out["iip3"], ip, list(ip[0].keys()))
            summ = [per_cell[k] for k in sorted(per_cell)]
            P.write_csv(out["summary"], summ, list(summ[0].keys()))
            self.assertEqual((sp_skipped, ip_skipped), ([], []))
            for kind, path in out.items():
                self.assertEqual(
                    Path(path).read_bytes(),
                    (rec / f"{RECORD}-{kind}.csv").read_bytes(),
                    kind,
                )
            text = P.headlines(out["summary"], out["iip3"])
        md_lines = set((rec / f"{RECORD}.md").read_text().splitlines())
        lines = text.split("\n")
        self.assertEqual(len(lines), 12)
        for line in lines:
            self.assertIn(line, md_lines)


class LogContract(unittest.TestCase):
    """Issue #150: required-measurement integrity of raw SP / IIP3 logs."""

    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.addCleanup(self._td.cleanup)
        self.td = Path(self._td.name)
        self.sp = (FIX / f"{SP}.log").read_text()
        self.ip = (FIX / f"{A1}.log").read_text()

    def reasons(self, kind, text, **kwargs):
        f = self.td / "x.log"
        f.write_text(text)
        v = P.validate_sp_log if kind == "sp" else P.validate_iip3_log
        parsed, why = v(str(f), **kwargs)
        self.assertEqual(parsed is None, bool(why))
        return " | ".join(why)

    def _fleet_iip3_log(self):
        return "\n".join(
            ln for ln in self.ip.splitlines()
            if ln.split()[:1] not in (["FFTDF"], ["FFT"])
        ) + "\n"

    def test_iip3_require_fft_false_accepts_fleet_log(self):
        f = self.td / "fleet.log"
        f.write_text(self._fleet_iip3_log())
        parsed, why = P.validate_iip3_log(str(f), require_fft=False)
        self.assertEqual(why, [])
        self.assertEqual(parsed["npts"], 65536)
        self.assertEqual(parsed["ic1"], 0.0039403)
        self.assertEqual(parsed["idd"], 0.00471442)
        self.assertEqual(parsed["dft_tone1"], 0.00187927)
        self.assertEqual(parsed["dft_im3h"], 6.47937e-9)
        self.assertNotIn("fft_df", parsed)
        self.assertFalse(any(k.startswith("fft_") for k in parsed))
        # Default require_fft=True still rejects a log missing FFT/FFTDF.
        full_parsed, full_why = P.validate_iip3_log(str(f))
        self.assertIsNone(full_parsed)
        self.assertIn("FFTDF: missing block", full_why)
        self.assertIn("FFT: missing block", full_why)

    def test_iip3_require_fft_false_rejects_malformed_fleet_logs(self):
        fleet = self._fleet_iip3_log()
        for tag in ("OP", "NPTS", "DFT"):
            txt = "\n".join(ln for ln in fleet.splitlines()
                            if ln.split()[:1] != [tag])
            self.assertIn(f"{tag}: missing block",
                          self.reasons("iip3", txt, require_fft=False))
        self.assertIn("OP: duplicate block",
                      self.reasons("iip3", fleet + "OP ic1 1 idd 1\n",
                                   require_fft=False))
        self.assertIn("NPTS: duplicate block",
                      self.reasons("iip3", fleet + "NPTS 65536\n",
                                   require_fft=False))
        self.assertIn("DFT: duplicate block",
                      self.reasons("iip3", fleet + "DFT tone1 1\n",
                                   require_fft=False))
        self.assertIn("DFT: duplicate key tone1",
                      self.reasons("iip3", fleet.replace("DFT tone1", "DFT tone1 1 tone1"),
                                   require_fft=False))
        self.assertIn("odd/empty key-value",
                      self.reasons("iip3", fleet.replace("src1 0.00099962", "src1"),
                                   require_fft=False))
        for bad in ("nan", "inf", "abc"):
            self.assertIn("non-finite",
                          self.reasons("iip3", fleet.replace("ic1 0.0039403", f"ic1 {bad}"),
                                       require_fft=False))
            self.assertIn("NPTS: non-finite",
                          self.reasons("iip3", fleet.replace("NPTS 65536", f"NPTS {bad}"),
                                       require_fft=False))
        self.assertIn("zero tone",
                      self.reasons("iip3", fleet.replace("DFT tone1 0.00187927",
                                                         "DFT tone1 0"),
                                   require_fft=False))
        self.assertIn("IM3 amplitudes are both zero",
                      self.reasons(
                          "iip3",
                          fleet.replace("im3l 6.58348E-09", "im3l 0")
                               .replace("im3h 6.47937E-09", "im3h 0"),
                          require_fft=False))
        self.assertIn("negative amplitude",
                      self.reasons("iip3", fleet.replace("im3l 6.58348E-09", "im3l -1e-9"),
                                   require_fft=False))

    def test_sp_missing_measurements(self):
        txt = self.sp.replace("NF mid 2.65551 2.58781\n", "")
        self.assertIn("NF: missing key mid", self.reasons("sp", txt))
        txt = self.sp.replace("GAIN lo 11.5657\n", "")
        self.assertIn("GAIN: missing key lo", self.reasons("sp", txt))
        txt = "\n".join(ln for ln in self.sp.splitlines() if not ln.startswith("OP"))
        self.assertIn("OP: missing block", self.reasons("sp", txt))
        self.assertIn("OP: missing key pdc",
                      self.reasons("sp", self.sp.replace(" pdc 0.00848596", "")))

    def test_sp_duplicate_and_nonfinite(self):
        self.assertIn("GAIN: duplicate key lo",
                      self.reasons("sp", self.sp + "GAIN lo 1.0\n"))
        self.assertIn("OP: duplicate block",
                      self.reasons("sp", self.sp + "OP ic1 1\n"))
        self.assertIn("OP: duplicate key ic1",
                      self.reasons("sp", self.sp.replace("ic2", "ic1", 1)))
        for bad in ("nan", "inf", "-inf", "1e999", "abc"):
            r = self.reasons("sp", self.sp.replace("pdc 0.00848596", f"pdc {bad}"))
            self.assertIn("key pdc: non-finite", r)
            r = self.reasons("sp", self.sp.replace("NF hi 2.6551 2.5874",
                                                   f"NF hi {bad} 2.5874"))
            self.assertIn("NF: malformed", r)

    def test_sp_odd_tokens(self):
        r = self.reasons("sp", self.sp.replace("pdc 0.00848596", "pdc"))
        self.assertIn("odd/empty key-value", r)

    def test_sp_extra_op_required(self):
        # #543: a caller that consumes an OP key this bench does not require
        # (lna-core-envelope publishes ib1_a) asks for it explicitly.
        parsed, why = P.validate_sp_log(str(FIX / f"{SP}.log"),
                                        extra_op_required=("ib1",))
        self.assertEqual(why, [])
        self.assertEqual(parsed["ib1"], 5.4304e-06)
        no_ib1 = self.sp.replace(" ib1 5.4304E-06", "")
        self.assertIn("OP: missing key ib1",
                      self.reasons("sp", no_ib1, extra_op_required=("ib1",)))
        # The default contract is untouched: without the kwarg the same log is
        # still valid and ib1 is simply absent, not required.
        f = self.td / "no_ib1.log"
        f.write_text(no_ib1)
        parsed, why = P.validate_sp_log(str(f))
        self.assertEqual(why, [])
        self.assertNotIn("ib1", parsed)
        # Extra keys compose with, not replace, the base requirement.
        r = self.reasons("sp", no_ib1.replace(" pdc 0.00848596", ""),
                         extra_op_required=("ib1",))
        self.assertIn("OP: missing key pdc", r)
        self.assertIn("OP: missing key ib1", r)

    def test_iip3_missing_data(self):
        for tag, expect in (("NPTS", "NPTS: missing block"),
                            ("FFTDF", "FFTDF: missing block"),
                            ("DFT", "DFT: missing block"),
                            ("FFT", "FFT: missing block"),
                            ("OP", "OP: missing block")):
            txt = "\n".join(ln for ln in self.ip.splitlines()
                            if ln.split()[:1] != [tag])
            self.assertIn(expect, self.reasons("iip3", txt))
        self.assertIn("FFT: missing key im5h",
                      self.reasons("iip3", self.ip.replace(" im5h 7.74664E-11", "")))

    def test_iip3_duplicates_odd_nonfinite_counts(self):
        self.assertIn("FFT: duplicate block",
                      self.reasons("iip3", self.ip + "FFT tone1 1\n"))
        self.assertIn("NPTS: duplicate block",
                      self.reasons("iip3", self.ip + "NPTS 4\n"))
        self.assertIn("FFT: duplicate key tone1",
                      self.reasons("iip3", self.ip.replace("FFT tone1", "FFT tone1 1 tone1")))
        self.assertIn("odd/empty key-value",
                      self.reasons("iip3", self.ip.replace("src2 0.000999618", "src2")))
        for bad in ("nan", "inf", "1e999"):
            self.assertIn("non-finite",
                          self.reasons("iip3", self.ip.replace("im3l 6.5763E-09",
                                                               f"im3l {bad}")))
            self.assertIn("NPTS: non-finite",
                          self.reasons("iip3", self.ip.replace("NPTS 65536", f"NPTS {bad}")))
        for bad in ("0", "-4", "1.5", "65536 7"):
            self.assertIn("NPTS:",
                          self.reasons("iip3", self.ip.replace("NPTS 65536", f"NPTS {bad}")))
        self.assertIn("FFTDF: non-finite",
                      self.reasons("iip3", self.ip.replace("3.8147E+06", "nan")))

    def test_iip3_zero_or_negative_amplitude(self):
        self.assertIn("zero tone",
                      self.reasons("iip3", self.ip.replace("FFT tone1 0.00187927",
                                                           "FFT tone1 0")))
        self.assertIn("negative amplitude",
                      self.reasons("iip3", self.ip.replace("im5l 4.95399E-11",
                                                           "im5l -1e-11")))


class InvalidLogCoverage(Coverage):
    """Marked-complete logs with bad measurements are not complete coverage."""

    def _corrupt(self, pid, old, new):
        f = self.cd / f"{pid}.log"
        t = f.read_text()
        self.assertIn(old, t)
        f.write_text(t.replace(old, new))

    def test_sp_missing_measurement_not_completed(self):
        self._corrupt(BCS_SP, "NF mid 2.65551 2.58781\n", "")
        self.assertEqual(self.run_main("--strict"), P.STRICT_EXIT_BASE + P.EXIT_LOG)
        c = self.cov()
        self.assertEqual(c["status"], "partial")
        self.assertNotIn(BCS_SP, c["completed"])
        self.assertEqual(c["invalid"], [BCS_SP])
        self.assertEqual(c["invalid_logs"][0]["point"], BCS_SP)
        self.assertEqual(c["invalid_logs"][0]["artifact"], BCS_SP + ".log")
        self.assertIn("NF: missing key mid", c["invalid_logs"][0]["reason"])
        self.assertIn("Invalid log measurement", "\n".join(P.coverage_prose(c)))

    def test_sp_nonfinite_op_not_in_summary(self):
        self._corrupt(BCS_SP, "pdc 0.00848596", "pdc nan")
        self.assertEqual(self.run_main(), 0)
        import csv
        ids = [r["point_id"] for r in csv.DictReader(open(self.td / "sum.csv"))]
        self.assertNotIn(BCS_SP, ids)
        self.assertIn(SP, ids)

    def test_iip3_invalid_breaks_pair_and_is_excluded(self):
        self._corrupt(BCS_A2, "FFTDF 3.8147E+06\n", "")
        self.assertEqual(
            self.run_main("--strict"),
            P.STRICT_EXIT_BASE + P.EXIT_PAIR + P.EXIT_LOG,
        )
        c = self.cov()
        self.assertEqual(c["missing_drive_pairs"],
                         [{"points": [BCS_A1, BCS_A2], "unavailable": [BCS_A2]}])
        import csv
        ids = [r["point_id"] for r in csv.DictReader(open(self.td / "ip.csv"))]
        self.assertNotIn(BCS_A2, ids)
        self.assertIn(BCS_A1, ids)

    def test_iip3_nan_without_manifest_no_traceback(self):
        self._corrupt(BCS_A1, "im3l 6.5763E-09", "im3l nan")
        self.assertEqual(self.run_main(manifest=False), 0)
        import csv
        ids = [r["point_id"] for r in csv.DictReader(open(self.td / "ip.csv"))]
        self.assertNotIn(BCS_A1, ids)


WCS_SP = "sp_wcs_27c_vdd1.80v"
BCS_A4 = "iip3_bcs_27c_vdd1.80v_a4mv"


def _csv_rows(path):
    import csv
    with open(path) as fh:
        return list(csv.DictReader(fh))


def _hot_s11(i, row):
    # |S11| = |5.0 + j*0.5| ~ 14 dB: an extremum no declared cell can reach.
    row[1] = 5.0


class ManifestMembershipSp(GridHarness):
    """Issue #180: with a manifest, the S-parameter CSVs, summary and headlines
    are built from the declared sp inventory only; undeclared cells stay listed
    as `unexpected` and do not change completeness or the strict exit."""

    def setUp(self):
        super().setUp()
        make_cell(self.cd, BCS_SP, [BCS_A1, BCS_A2])
        self.write(BCS_SP)
        self.manifest.write_text(
            f"kind campaign\n{GRID_LINES}sp {SP}\nsp {BCS_SP}\n"
            f"iip3 {A1}\niip3 {A2}\npair {A1} {A2}\n"
            f"iip3 {BCS_A1}\niip3 {BCS_A2}\npair {BCS_A1} {BCS_A2}\n"
        )
        # Third, undeclared sp cell on disk with an extreme in-band |S11|.
        make_cell(self.cd, WCS_SP, [])

    def run_free(self):
        """Manifest-free (historical replay) invocation of main()."""
        argv = ["parse_lna_sweep.py", "--corners-dir", str(self.cd),
                "--sparam-csv", str(self.td / "sp.csv"),
                "--iip3-csv", str(self.td / "ip.csv"),
                "--summary-csv", str(self.td / "sum.csv")]
        old = sys.argv
        sys.argv = argv
        try:
            with contextlib.redirect_stderr(io.StringIO()):
                return P.main()
        finally:
            sys.argv = old

    def assert_declared_only(self):
        self.assertEqual(self.run_main("--strict"), 0)
        c = self.cov()
        self.assertEqual(c["status"], "complete")
        self.assertEqual(c["unexpected"], [WCS_SP])
        self.assertIn("excluded", c["aggregate_membership"])
        prose = "\n".join(P.coverage_prose(c))
        self.assertIn(f"Unexpected (undeclared; excluded from every aggregate): {WCS_SP}",
                      prose)
        summ = _csv_rows(self.td / "sum.csv")
        self.assertEqual(sorted(r["point_id"] for r in summ), sorted([BCS_SP, SP]))
        self.assertNotIn(WCS_SP, {r["point_id"] for r in _csv_rows(self.td / "sp.csv")})
        h = P.headlines(str(self.td / "sum.csv"), str(self.td / "ip.csv"))
        self.assertIn("worst of 2 PVT cells", h)
        self.assertNotIn("wcs/", h)

    def test_valid_undeclared_cell_is_unexpected_not_summarised(self):
        self.write(WCS_SP, inband={"edit": _hot_s11})
        self.assert_declared_only()
        # Manifest-free replay keeps reducing every sp_* log on disk.
        self.assertEqual(self.run_free(), 0)
        summ = _csv_rows(self.td / "sum.csv")
        self.assertEqual(len(summ), 3)
        h = P.headlines(str(self.td / "sum.csv"), str(self.td / "ip.csv"))
        self.assertIn("In-band S11 (worst of 3 PVT cells)", h)
        self.assertIn("at wcs/27 C/VDD=1.80 V", h)

    def test_undeclared_cell_with_bad_grid_cannot_enter_extrema(self):
        for freqs in (grid_freqs("inband")[:-1],                    # truncated
                      [2.3e9 + i * 1e7 for i in range(11)]):        # different grid
            self.write(WCS_SP, inband={"freqs": freqs, "edit": _hot_s11})
            self.assert_declared_only()
            # Never validated, so never an invalid-grid finding either.
            self.assertEqual(self.cov()["invalid_grids"], [])


def write_level_log(path: Path, scale: float, im3_pow: float = 3.0, im3_gain: float = 1.0):
    """Synthesise a two-tone log at `scale` x the 1 mV fixture drive: tones
    and source scale linearly, IM3 as scale**im3_pow (3 = ideal cubic, so the
    intercept is drive-invariant), IM5 as scale**5. `im3_gain` multiplies IM3
    (an IIP3 shift of -10*log10(im3_gain) dB)."""
    fx, why = P.validate_iip3_log(str(FIX / f"{A1}.log"))
    assert not why, why
    i3 = scale ** im3_pow * im3_gain

    def kv(pref, keys, mul):
        return " ".join(f"{k} {fx[f'{pref}_{k}'] * mul[k]:.9e}" for k in keys)

    mul = {"tone1": scale, "tone2": scale, "im3l": i3, "im3h": i3,
           "im5l": scale ** 5, "im5h": scale ** 5, "src1": scale, "src2": scale}
    path.write_text(
        "Circuit: synthetic (issue #180 membership test)\n"
        f"OP ic1 {fx['ic1']} ic2 {fx['ic2']} vce1 {fx['vce1']} vce2 {fx['vce2']}"
        f" idd {fx['idd']}\n"
        f"NPTS {fx['npts']}\n"
        "DFT " + kv("dft", ("tone1", "tone2", "im3l", "im3h", "src1"), mul) + "\n"
        f"FFTDF {fx['fft_df']}\n"
        "FFT " + kv("fft", ("tone1", "tone2", "im3l", "im3h", "im5l", "im5h",
                            "src1", "src2"), mul) + "\n"
        "BENCH_COMPLETE\n")


class ManifestMembershipIip3(Coverage):
    """Issue #180: undeclared IIP3 drive levels never enter the IIP3 CSV, the
    accepted intercepts or the slope check; declared nominal-only extra levels
    (here the typ cell's 4 mV level) remain included."""

    def setUp(self):
        super().setUp()
        for pid, s in ((A1, 1), (A2, 2), (A4, 4), (BCS_A1, 1), (BCS_A2, 2)):
            write_level_log(self.cd / f"{pid}.log", s)

    def ip_ids(self):
        return [r["point_id"] for r in _csv_rows(self.td / "ip.csv")]

    def test_undeclared_level_cannot_enter_accepted_intercepts(self):
        # Undeclared 4 mV level on a non-nominal cell, with IM3 1e-6 x lower
        # (+60 dB IIP3): it would be the campaign maximum if it were reduced.
        write_level_log(self.cd / f"{BCS_A4}.log", 4, im3_gain=1e-6)
        self.assertEqual(self.run_main(manifest=False), 0)
        leak = next(r for r in _csv_rows(self.td / "ip.csv") if r["point_id"] == BCS_A4)
        h_free = P.headlines(str(self.td / "sum.csv"), str(self.td / "ip.csv"))
        self.assertIn(f"max {leak['iip3_dbm']} dBm", h_free)  # fixture really leaks

        self.assertEqual(self.run_main("--strict"), 0)  # harmless extra: exit 0
        self.assertEqual(self.cov()["unexpected"], [BCS_A4])
        ids = self.ip_ids()
        self.assertNotIn(BCS_A4, ids)
        self.assertEqual(sorted(ids), sorted([A1, A2, A4, BCS_A1, BCS_A2]))
        h = P.headlines(str(self.td / "sum.csv"), str(self.td / "ip.csv"))
        self.assertIn("IIP3 (two-tone, 5 drive points)", h)  # declared A4 counted
        self.assertNotIn(leak["iip3_dbm"], h)
        self.assertIn("holds at every cell", h)

    def test_declared_nominal_extra_level_stays_in_accepted_set(self):
        # Membership, not drive amplitude: the declared typ 4 mV level is
        # accepted; give it the campaign-maximum intercept to prove it.
        write_level_log(self.cd / f"{A4}.log", 4, im3_gain=1e-2)
        self.assertEqual(self.run_main("--strict"), 0)
        a4 = next(r for r in _csv_rows(self.td / "ip.csv") if r["point_id"] == A4)
        h = P.headlines(str(self.td / "sum.csv"), str(self.td / "ip.csv"))
        self.assertIn(f"max {a4['iip3_dbm']} dBm at typ/27 C/VDD=1.80 V", h)

    def test_undeclared_pair_cannot_alter_slope_check(self):
        # The manifest declares no IIP3 levels for the bcs cell; its on-disk
        # 1/2 mV logs are off the 3:1 region (slope 1).
        write_level_log(self.cd / f"{BCS_A2}.log", 2, im3_pow=1.0)
        self.manifest.write_text(
            f"kind campaign\nsp {SP}\nsp {BCS_SP}\n"
            f"iip3 {A1}\niip3 {A2}\npair {A1} {A2}\niip3 {A4}\n")
        self.assertEqual(self.run_main(manifest=False), 0)
        free = {r["point_id"]: r for r in _csv_rows(self.td / "sum.csv")}
        self.assertEqual(free[BCS_SP]["im3_slope_2pt"], "1.000")  # would leak

        self.assertEqual(self.run_main("--strict"), 0)
        self.assertEqual(self.cov()["unexpected"], [BCS_A1, BCS_A2])
        summ = {r["point_id"]: r for r in _csv_rows(self.td / "sum.csv")}
        self.assertEqual(summ[BCS_SP]["im3_slope_2pt"], "")
        self.assertEqual(summ[BCS_SP]["iip3_dbm_a1mv"], "")
        self.assertEqual(summ[SP]["im3_slope_2pt"], "3.000")
        self.assertEqual(sorted(self.ip_ids()), sorted([A1, A2, A4]))
        h = P.headlines(str(self.td / "sum.csv"), str(self.td / "ip.csv"))
        self.assertIn("1 valid / 0 invalid / 1 unknown of 2 cells", h)
        self.assertIn("slope over valid cells in [3.000, 3.000]", h)
        self.assertNotIn("slope 1.000", h)


class Nfmin290(unittest.TestCase):
    """Issue #181: analysis-temperature NFmin re-referenced to T0 = 290 K."""

    VIEW = LNA / "views" / f"{RECORD}-nfmin290.csv"

    def test_hand_computed_cases(self):
        # NFmin = 2.0 dB -> F_T = 10**0.2 = 1.5848931925, F_T - 1 = 0.5848931925.
        #  -40 C: T = 233.15 K, (F-1)*T/290 = 0.4702339580 -> 10*log10(1.4702339580)
        #   27 C: T = 300.15 K, (F-1)*T/290 = 0.6053644542 -> 10*log10(1.6053644542)
        #  125 C: T = 398.15 K, (F-1)*T/290 = 0.8030180158 -> 10*log10(1.8030180158)
        for temp_c, want in (("-40", 1.6738644943), ("27", 2.0557364265),
                             ("125", 2.5600006622)):
            self.assertAlmostEqual(P.nfmin290_db(2.0, temp_c), want, places=9, msg=temp_c)
        self.assertAlmostEqual(P.analysis_temp_k("-40"), 233.15)
        self.assertAlmostEqual(P.analysis_temp_k("125"), 398.15)

    def test_identity_at_290k(self):
        # temp_c = 16.85 C is exactly 290 K: the conversion is the identity.
        for nf in (0.5, 2.0, 3.7759):
            self.assertAlmostEqual(P.nfmin290_db(nf, 16.85), nf, places=12)
        self.assertEqual(P.T0_REF_K, 290.0)

    def test_reuses_core_envelope_nf_reref(self):
        spec = importlib.util.spec_from_file_location(
            "envelope_rf_check", LNA.parent / "lna-core-envelope" / "envelope_rf.py")
        rf = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(rf)
        for nf, t in ((2.0749, -40), (2.3817, 27), (2.7275, 125)):
            self.assertEqual(P.nfmin290_db(nf, t), rf.nf_reref(nf, t + 273.15, 290.0))

    def test_fields_use_band_lo_gap(self):
        f = P.nfmin290_fields("27", 2.0, 2.5)
        self.assertEqual(f["nfmin_analysis_temp_k"], "300.15")
        self.assertEqual(f["nfmin290_t_ref_k"], "290.00")
        self.assertEqual(f["nfmin290_db_at_band_lo"], "2.0557")
        self.assertEqual(f["nf290_minus_nfmin290_db_at_band_lo"], "0.4443")

    def derive(self):
        return P.derive_nfmin290_view(str(LNA / "records" / f"{RECORD}-summary.csv"), RECORD)

    def test_record_extrema_reproduced(self):
        rows = self.derive()
        self.assertEqual(len(rows), 45)
        self.assertTrue(all(r["source_record_id"] == RECORD for r in rows))
        self.assertTrue(all(r["nfmin290_t_ref_k"] == "290.00" for r in rows))
        self.assertTrue(all(r["freq_hz"] == "2.400000e+09" for r in rows))
        vals = {r["point_id"]: P.nfmin290_db(float(r["nfmin_sp_db_at_band_lo"]), r["temp_c"])
                for r in rows}
        # Independent arithmetic quoted in issue #181 / spec/target-spec.md;
        # tolerance = half an LSB of the 4-decimal source column.
        best, worst = min(vals, key=vals.get), max(vals, key=vals.get)
        self.assertEqual(best, "sp_bcs_-40c_vdd1.98v")
        self.assertEqual(worst, "sp_wcs_125c_vdd1.62v")
        self.assertAlmostEqual(vals[best], 1.738852, delta=5e-5)
        self.assertAlmostEqual(vals["sp_typ_27c_vdd1.80v"], 2.445396, delta=5e-5)
        self.assertAlmostEqual(vals[worst], 3.423883, delta=5e-5)
        nom = next(r for r in rows if r["point_id"] == "sp_typ_27c_vdd1.80v")
        # Common reference and frequency: 2.6559 - 2.445396 = 0.2105 dB.
        self.assertEqual(nom["nf290_minus_nfmin290_db_at_band_lo"], "0.2105")

    def test_committed_view_rederives_byte_identical(self):
        with tempfile.TemporaryDirectory() as td:
            out = os.path.join(td, "v.csv")
            P.write_csv(out, self.derive(), list(P.NFMIN290_VIEW_COLS))
            self.assertEqual(Path(out).read_bytes(), self.VIEW.read_bytes())

    def test_headline_states_reference_and_scope(self):
        with open(self.VIEW) as fh:
            import csv
            h = P.nfmin290_headline(list(csv.DictReader(fh)))
        for needle in ("T0 = 290 K", "band-low sample only", "not an in-band extremum",
                       "best 1.7389 dB at bcs/-40 C/VDD=1.98 V", "nominal 2.4454 dB",
                       "worst 3.4239 dB at wcs/125 C/VDD=1.62 V", "0/45 cells below 1.5 dB",
                       "both 290 K, same frequency", "nominal 0.2105 dB",
                       "analysis-temperature NFmin (context only, not 290 K)"):
            self.assertIn(needle, h)

    def test_new_record_reduction_gets_new_headline(self):
        # A reduction run with --nfmin290 adds the columns and switches the
        # headline wording; without it the historical wording is kept.
        h = GridHarness("run")
        h.setUp()
        try:
            self.assertEqual(h.run_main("--nfmin290"), 0)
            import csv
            cells = list(csv.DictReader(io.StringIO((h.td / "sum.csv").read_text())))
            for col in P.NFMIN290_FIELDS:
                self.assertIn(col, cells[0])
            text = P.headlines(str(h.td / "sum.csv"), str(h.td / "ip.csv"))
            self.assertIn("NFmin re-referenced to T0 = 290 K", text)
            self.assertNotIn("i.e. what an ideal noise match", text)
            self.assertEqual(h.run_main(), 0)
            cells = list(csv.DictReader(io.StringIO((h.td / "sum.csv").read_text())))
            self.assertNotIn("nfmin290_db_at_band_lo", cells[0])
            text = P.headlines(str(h.td / "sum.csv"), str(h.td / "ip.csv"))
            self.assertIn("i.e. what an ideal noise match", text)
        finally:
            h.doCleanups()

    def test_historical_record_headlines_unchanged(self):
        # The committed record's own NFmin line is reproduced verbatim.
        rec = LNA / "records"
        text = P.headlines(str(rec / f"{RECORD}-summary.csv"), str(rec / f"{RECORD}-iip3.csv"))
        md = (rec / f"{RECORD}.md").read_text().splitlines()
        self.assertIn(
            "- **NFmin (ngspice `sp`, at 2.4 GHz, i.e. what an ideal noise match would"
            " give this circuit)**: best 2.0749 dB at bcs/-40 C/VDD=1.98 V.", text.split("\n"))
        for line in text.split("\n"):
            self.assertIn(line, md)

    def test_readme_states_reference_and_scope(self):
        readme = (LNA / "README.md").read_text()
        for needle in ("re-referenced\n> to the ratified T0 = 290 K",
                       "**band-low sample\n> only**",
                       "**1.7389 dB at the best cell**", "**2.4454 dB\nnominal**",
                       "**3.4239 dB at the worst cell**",
                       "both at 290 K and both at the\n2.4 GHz band-low sample",
                       "**0.2105 dB**", "F290 = 1 + (F_T − 1) · T / 290"):
            self.assertIn(needle, readme)


class SinglePassReuse(unittest.TestCase):
    """Issue #562: validated tables and logs are parsed once and reused across
    coverage and reduction, and the five unread CLI flags are removed."""

    SMOKE = "20261101-023117-5bbb70c"

    @contextlib.contextmanager
    def _count_opens(self, targets: set[Path]):
        import builtins
        want = {os.path.realpath(p) for p in targets}
        counts = {os.path.realpath(p): 0 for p in targets}
        real_open = builtins.open

        def tracked(file, *args, **kwargs):
            if isinstance(file, (str, os.PathLike)):
                rp = os.path.realpath(os.fspath(file))
                if rp in want:
                    counts[rp] += 1
            return real_open(file, *args, **kwargs)

        builtins.open = tracked
        try:
            yield counts
        finally:
            builtins.open = real_open

    def test_load_validated_table_valid_and_invalid(self):
        cd = LNA / "corners" / self.SMOKE
        specs = {
            "inband": (24, {"mode": "lin", "n": 11, "lo": 2.4e9, "hi": 2.4835e9}, ".inband.dat"),
            "stability": (12, {"mode": "dec", "n": 40, "lo": 1e7, "hi": 3e10}, ".stability.dat"),
            "nf290": (4, {"mode": "lin", "n": 11, "lo": 2.4e9, "hi": 2.4835e9}, ".nf290.dat"),
        }
        for kind, (ncols, spec, ext) in specs.items():
            path = str(cd / f"{SP}{ext}")
            rows, why = P.load_validated_table(path, kind, spec)
            self.assertEqual(why, [], kind)
            self.assertEqual(rows, P.read_table(path, ncols), kind)

        with tempfile.TemporaryDirectory() as td:
            bad = Path(td) / "bad.nf290.dat"
            bad.write_text("2.4e9 2.6 2.4e9\n")  # wrong column count
            rows, why = P.load_validated_table(str(bad), "nf290", specs["nf290"][1])
            self.assertIsNone(rows)
            self.assertEqual(why, P.validate_table(str(bad), "nf290", specs["nf290"][1]))
            self.assertTrue(why)
            rows, why = P.load_validated_table(str(Path(td) / "missing.dat"), "nf290", specs["nf290"][1])
            self.assertIsNone(rows)
            self.assertTrue(why and "unreadable" in why[0])

    def test_nf_table_without_manifest_opens_once(self):
        h = Nf290Grid("run")
        h.setUp()
        try:
            nf_path = h.cd / f"{SP}.nf290.dat"
            with self._count_opens({nf_path}) as counts:
                self.assertEqual(P.validate_nf_table(str(nf_path)), [])
            self.assertEqual(counts[os.path.realpath(nf_path)], 1)

            with self._count_opens({nf_path}) as counts:
                nf_grid, why = P.load_validated_nf_table(str(nf_path))
            self.assertEqual(why, [])
            self.assertEqual(nf_grid, P.read_nf_grid(str(nf_path)))
            self.assertEqual(counts[os.path.realpath(nf_path)], 1)

            with self._count_opens({nf_path}) as counts:
                _rows, per_cell, skipped, nf_rows = P.build_sparam_rows(str(h.cd))
            self.assertEqual(skipped, [])
            self.assertEqual(len(nf_rows), 11)
            self.assertIn(SP, per_cell)
            self.assertEqual(counts[os.path.realpath(nf_path)], 1)
        finally:
            h.doCleanups()

    def test_main_with_manifest_reads_manifest_and_tables_once_and_validates_logs_once(self):
        cd = LNA / "corners" / self.SMOKE
        rec = LNA / "records"
        manifest = rec / f"{self.SMOKE}-expected-points.txt"
        dats = [
            cd / f"{SP}.inband.dat",
            cd / f"{SP}.stability.dat",
            cd / f"{SP}.nf290.dat",
        ]
        sp_log = cd / f"{SP}.log"
        iip3_logs = [cd / f"{A1}.log", cd / f"{A2}.log"]

        sp_calls, iip3_calls = [], []
        real_sp, real_ip = P.validate_sp_log, P.validate_iip3_log
        P.validate_sp_log = lambda path, **kw: sp_calls.append(os.path.realpath(path)) or real_sp(path, **kw)
        P.validate_iip3_log = lambda path, **kw: iip3_calls.append(os.path.realpath(path)) or real_ip(path, **kw)
        try:
            with tempfile.TemporaryDirectory() as td:
                td = Path(td)
                argv = [
                    "parse_lna_sweep.py",
                    "--corners-dir", str(cd),
                    "--sparam-csv", str(td / "sparam.csv"),
                    "--iip3-csv", str(td / "iip3.csv"),
                    "--nf-csv", str(td / "nf290.csv"),
                    "--summary-csv", str(td / "summary.csv"),
                    "--manifest", str(manifest),
                    "--coverage-json", str(td / "coverage.json"),
                    "--nfmin290",
                    "--strict",
                ]
                old_argv = sys.argv
                sys.argv = argv
                try:
                    with self._count_opens({manifest, *dats}) as counts:
                        with contextlib.redirect_stderr(io.StringIO()):
                            rc = P.main()
                finally:
                    sys.argv = old_argv

                self.assertEqual(rc, 0)
                self.assertEqual(counts[os.path.realpath(manifest)], 1)
                for dat in dats:
                    self.assertEqual(counts[os.path.realpath(dat)], 1, dat.name)
                self.assertEqual(sp_calls, [os.path.realpath(sp_log)])
                self.assertEqual(sorted(iip3_calls), sorted(os.path.realpath(p) for p in iip3_logs))
                for name, committed in (
                    ("sparam.csv", f"{self.SMOKE}-sparam.csv"),
                    ("iip3.csv", f"{self.SMOKE}-iip3.csv"),
                    ("nf290.csv", f"{self.SMOKE}-nf290.csv"),
                    ("summary.csv", f"{self.SMOKE}-summary.csv"),
                    ("coverage.json", f"{self.SMOKE}-coverage.json"),
                ):
                    self.assertEqual((td / name).read_bytes(), (rec / committed).read_bytes(), committed)
        finally:
            P.validate_sp_log, P.validate_iip3_log = real_sp, real_ip

    def test_main_with_manifest_rejected_points_skip_without_revalidating(self):
        h = InvalidLogCoverage("run")
        h.setUp()
        try:
            # Corrupt one sp log and one iip3 log while leaving valid peers so
            # reduction succeeds and exercises both cached-invalid branches.
            h._corrupt(BCS_SP, "NF mid 2.65551 2.58781\n", "")
            h._corrupt(BCS_A2, "FFTDF 3.8147E+06\n", "")
            sp_calls, iip3_calls = [], []
            real_sp, real_ip = P.validate_sp_log, P.validate_iip3_log
            P.validate_sp_log = lambda path, **kw: sp_calls.append(Path(path).name) or real_sp(path, **kw)
            P.validate_iip3_log = lambda path, **kw: iip3_calls.append(Path(path).name) or real_ip(path, **kw)
            try:
                err = io.StringIO()
                argv = [
                    "parse_lna_sweep.py",
                    "--corners-dir", str(h.cd),
                    "--sparam-csv", str(h.td / "sp.csv"),
                    "--iip3-csv", str(h.td / "ip.csv"),
                    "--summary-csv", str(h.td / "sum.csv"),
                    "--manifest", str(h.manifest),
                    "--coverage-json", str(h.td / "cov.json"),
                    "--strict",
                ]
                old_argv = sys.argv
                sys.argv = argv
                try:
                    with contextlib.redirect_stderr(err):
                        rc = P.main()
                finally:
                    sys.argv = old_argv
            finally:
                P.validate_sp_log, P.validate_iip3_log = real_sp, real_ip

            self.assertEqual(rc, P.STRICT_EXIT_BASE + P.EXIT_PAIR + P.EXIT_LOG)
            # Each declared log was validated exactly once across coverage + reduction.
            self.assertEqual(len(sp_calls), len(set(sp_calls)))
            self.assertEqual(len(iip3_calls), len(set(iip3_calls)))
            stderr = err.getvalue()
            self.assertIn(f"{BCS_SP}: invalid sp log: NF: missing key mid", stderr)
            self.assertIn(f"{BCS_A2}: invalid iip3 log: FFTDF: missing block", stderr)
        finally:
            h.doCleanups()

    def test_unused_cli_flags_rejected(self):
        for flag in ("--band-lo", "--band-hi", "--df", "--f1", "--f2"):
            old_argv = sys.argv
            sys.argv = ["parse_lna_sweep.py", flag, "1"]
            try:
                with contextlib.redirect_stderr(io.StringIO()):
                    with self.assertRaises(SystemExit) as ctx:
                        P.main()
                self.assertEqual(ctx.exception.code, 2, flag)
            finally:
                sys.argv = old_argv

    def test_late_arriving_missing_logs_do_not_crash_and_keep_strict_exit(self):
        src = LNA / "corners" / self.SMOKE
        manifest = LNA / "records" / f"{self.SMOKE}-expected-points.txt"
        cases = (
            (f"{SP}.log", "build_sparam_rows", P.STRICT_EXIT_BASE + P.EXIT_MISSING),
            (f"{A1}.log", "build_iip3_rows", P.STRICT_EXIT_BASE + P.EXIT_MISSING + P.EXIT_PAIR),
        )
        for missing_name, hook_attr, want_rc in cases:
            with self.subTest(missing=missing_name):
                with tempfile.TemporaryDirectory() as td:
                    td = Path(td)
                    cd = td / "corners"
                    shutil.copytree(src, cd)
                    target = cd / missing_name
                    saved = target.read_bytes()
                    target.unlink()

                    real_builder = getattr(P, hook_attr)

                    def restore_and_run(*args, _saved=saved, _target=target, _real=real_builder, **kwargs):
                        _target.write_bytes(_saved)
                        return _real(*args, **kwargs)

                    setattr(P, hook_attr, restore_and_run)
                    old_argv = sys.argv
                    sys.argv = [
                        "parse_lna_sweep.py",
                        "--corners-dir", str(cd),
                        "--sparam-csv", str(td / "sparam.csv"),
                        "--iip3-csv", str(td / "iip3.csv"),
                        "--nf-csv", str(td / "nf290.csv"),
                        "--summary-csv", str(td / "summary.csv"),
                        "--manifest", str(manifest),
                        "--coverage-json", str(td / "coverage.json"),
                        "--nfmin290",
                        "--strict",
                    ]
                    try:
                        with contextlib.redirect_stderr(io.StringIO()):
                            rc = P.main()
                    finally:
                        sys.argv = old_argv
                        setattr(P, hook_attr, real_builder)

                    self.assertEqual(rc, want_rc)
                    if hook_attr == "build_iip3_rows":
                        import csv
                        with open(td / "iip3.csv") as fh:
                            ids = [r["point_id"] for r in csv.DictReader(fh)]
                        self.assertEqual(ids, [A2])

    def test_manifest_rejects_point_declared_as_both_sp_and_iip3(self):
        with tempfile.TemporaryDirectory() as td:
            manifest = Path(td) / "expected.txt"
            for pid, first, second in ((SP, "sp", "iip3"), (A1, "iip3", "sp")):
                with self.subTest(point=pid):
                    manifest.write_text(f"{first} {pid}\n{second} {pid}\n")
                    with self.assertRaises(SystemExit) as error:
                        P.read_manifest(str(manifest))
                    self.assertIn(f"{pid} declared as both sp and iip3", str(error.exception))

    def test_missing_required_nf_table_reports_first_reduction_error(self):
        import json
        from unittest.mock import patch

        src = LNA / "corners" / self.SMOKE
        manifest = LNA / "records" / f"{self.SMOKE}-expected-points.txt"
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            cd = td / "corners"
            shutil.copytree(src, cd)
            nf_path = cd / f"{SP}.nf290.dat"
            nf_path.unlink()
            sp_log = cd / f"{SP}.log"
            argv = [
                "parse_lna_sweep.py",
                "--corners-dir", str(cd),
                "--sparam-csv", str(td / "sparam.csv"),
                "--iip3-csv", str(td / "iip3.csv"),
                "--nf-csv", str(td / "nf290.csv"),
                "--summary-csv", str(td / "summary.csv"),
                "--manifest", str(manifest),
                "--coverage-json", str(td / "coverage.json"),
                "--nfmin290",
                "--strict",
            ]
            for malformed in (False, True):
                with self.subTest(malformed_log=malformed):
                    if malformed:
                        lines = sp_log.read_text().splitlines(keepends=True)
                        sp_log.write_text("".join(line for line in lines
                                                  if not line.startswith("NF mid ")))
                    err = io.StringIO()
                    with patch.object(sys, "argv", argv), contextlib.redirect_stderr(err):
                        with patch.object(P, "validate_sp_log", wraps=P.validate_sp_log) as validate:
                            rc = P.main()

                    self.assertEqual(rc, P.STRICT_EXIT_BASE + P.EXIT_FAILED)
                    coverage = json.loads((td / "coverage.json").read_text())
                    self.assertEqual(coverage["failed"], [SP])
                    self.assertEqual(coverage["invalid_logs"], [])
                    stderr = err.getvalue()
                    if malformed:
                        self.assertIn(f"{SP}: invalid sp log: NF: missing key mid", stderr)
                        self.assertNotIn("invalid 290 K NF grid", stderr)
                    else:
                        self.assertIn("invalid 290 K NF grid: unreadable", stderr)
                        self.assertIn(nf_path.name, stderr)
                    validate.assert_called_once_with(str(sp_log))

    def test_manifest_free_malformed_nf_table_preserves_count_and_parse_reasons(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            cases = (
                (
                    "non_numeric_short.nf290.dat",
                    "not-a-number 1 2 3\n",
                    [f"1 NF points; need an odd count >= {P.NF_MIN_POINTS}", "line 1: non-numeric token"],
                ),
                (
                    "wrong_cols_short.nf290.dat",
                    "2.4e9 2.6 2.4e9\n",
                    [f"1 NF points; need an odd count >= {P.NF_MIN_POINTS}", "line 1: expected 4 columns, got 3"],
                ),
                (
                    "non_numeric_11_lines.nf290.dat",
                    "not-a-number 1 2 3\n" + "2.4e9 2.6 2.4e9 2.5\n" * 10,
                    ["line 1: non-numeric token"],
                ),
                (
                    "wrong_cols_12_lines.nf290.dat",
                    "2.4e9 2.6 2.4e9 2.5\n" + "2.4e9 2.6\n" + "2.4e9 2.6 2.4e9 2.5\n" * 10,
                    [f"12 NF points; need an odd count >= {P.NF_MIN_POINTS}", "line 2: expected 4 columns, got 2"],
                ),
            )
            for name, content, want in cases:
                with self.subTest(case=name):
                    p = td / name
                    p.write_text(content)
                    with self._count_opens({p}) as counts:
                        grid, why = P.load_validated_nf_table(str(p))
                    self.assertIsNone(grid)
                    self.assertEqual(why, want)
                    self.assertEqual(counts[os.path.realpath(p)], 1)
                    with self._count_opens({p}) as counts:
                        self.assertEqual(P.validate_nf_table(str(p)), want)
                    self.assertEqual(counts[os.path.realpath(p)], 1)

            missing = td / "absent.nf290.dat"
            grid, why = P.load_validated_nf_table(str(missing))
            self.assertIsNone(grid)
            self.assertEqual(len(why), 1)
            self.assertIn("unreadable:", why[0])


if __name__ == "__main__":
    unittest.main()
