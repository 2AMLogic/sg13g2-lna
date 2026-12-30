"""Offline tests for the issue-#693 base-resistance bracket.

Report data comes from tests/synthetic_reports.py: INVENTED numbers, labeled
synthetic, never evidence. No klt, ngspice or PDK is needed.
"""
import contextlib
import csv
import importlib.util
import io
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
EXP = HERE.parent
sys.path.insert(0, str(HERE))
import synthetic_reports as syn  # noqa: E402


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


C = _load("cec_rb", EXP / "core_envelope_campaign.py")
R = _load("reduce_rb", EXP / "reduce_rb_bracket.py")
LVC = C.LVC
WANT = C.RB_WRAPPER_NAME


def expected_readback(sizing, label, scale):
    return C.rb_expected_devices(sizing, label, scale)


class Generator(unittest.TestCase):
    def lines(self, sizing, rb=None):
        a = C.dut_text(sizing, "ideal", 0).splitlines()
        b = C.dut_text(sizing, "ideal", 0, rb_scale=rb).splitlines() if rb is not None else None
        return a, b

    def test_rf_pair_goes_through_the_wrapper_and_nothing_else_changes(self):
        for sizing, geom in (("s_ctrl_a8", "Nx=8"), ("s_fixi_a80", "Nx=10 m=8")):
            with self.subTest(sizing=sizing):
                plain, wrapped = self.lines(sizing, 0.5)
                kept = [ln for ln in wrapped if not ln.startswith("* VARIANT EDIT (rb bracket")]
                rf = ("XQ1 ", "XQ2 ")
                plain_rest = [ln for ln in plain if not ln.startswith(rf)]
                changed = [ln for ln in kept if not ln.startswith(rf)]
                self.assertEqual(changed, plain_rest)  # every other line, in order, byte-identical
                new = [ln for ln in wrapped if ln.startswith(rf)]
                self.assertEqual(len(new), 2, new)
                for line in new:
                    self.assertTrue(line.endswith(f"{WANT} {geom} rbmult=rb_scale vbic_rbx_corner=vbic_rbx"), line)
                for bias in C.BIAS_HBT_PREFIXES:
                    self.assertEqual(sum(ln.startswith(bias) and " npn13G2 " in ln for ln in wrapped),
                                     sum(ln.startswith(bias) and " npn13G2 " in ln for ln in plain))
                    self.assertFalse(any(ln.startswith(bias) and WANT in ln for ln in wrapped))

    def test_wrapper_instantiates_the_pdk_subckt_unedited_and_scales_by_multiplication(self):
        nl = C.netlist(C.make_case("rb", "s_ctrl_a8", "ideal", 0, [LVC.norm_key("typ", 125, 1.8)],
                                   ["op"], rb_label="rb50"), "op", "x")
        self.assertEqual(nl.count(f".subckt {WANT} c b e bn"), 1)
        self.assertIn(".param vbic_rbx='rbmult*vbic_rbx_corner'", nl)
        self.assertIn("Xq c b e bn npn13G2 Nx=Nx m=m", nl)
        self.assertIn(".param rb_scale=0.5\n", nl)
        self.assertNotIn(".model", nl)  # the PDK card is referenced, never copied or edited
        self.assertIn("rbx and rbi = 0.5 x the card value", nl)

    def test_op_measurements_read_the_loaded_values_one_level_deeper(self):
        plain = C.measurements("op")
        rb = C.measurements("op", rb=True)
        self.assertEqual([m["name"] for m in rb][:len(plain)],
                         [m["name"] for m in plain] + [n for n, _, _ in C.RB_READBACK][:0])
        by = {m["name"]: m["expr"] for m in rb}
        self.assertEqual(by["ic1"], "@q.xa.xq1.xq.qnpn13g2[ic]")
        self.assertEqual(by["ib2"], "@q.xa.xq2.xq.qnpn13g2[ib]")
        self.assertEqual(by["vce1"], next(m["expr"] for m in plain if m["name"] == "vce1"))
        self.assertEqual(by["rbx_q1"], "@xa.xq1.xq:npn13g2_nx_vbic[rbx]")
        self.assertEqual(by["rbi_q2"], "@xa.xq2.xq:npn13g2_nx_vbic[rbi]")
        self.assertEqual(by["rbx_qb"], "@xa.xqb:npn13g2_nx_vbic[rbx]")
        for name in ("rbm", "vbic_rbm"):
            self.assertFalse(any(name in m["expr"] for m in rb), name)
        self.assertEqual(C.measurements("noise", rb=True), C.measurements("noise"))

    def test_expected_loaded_values_follow_the_card(self):
        nx8 = 6.93 * 0.5 ** 0.95
        self.assertAlmostEqual(C.rb_expected(8, "typ", 1.0)["rbx"], nx8, places=12)
        self.assertAlmostEqual(C.rb_expected(8, "typ", 1.0)["rbi"], nx8 * 22.0 / 6.93, places=12)
        # The issue's read-back example: hbt_wcs, Nx=8 -> 4.01766 / 12.7545 / 2.75.
        w = C.rb_expected(8, "wcs", 1.0)
        # showmod prints 6 significant digits
        self.assertEqual(tuple(float(f"{v:.6g}") for v in (w["rbx"], w["rbi"], w["rbp"])), (4.01766, 12.7545, 2.75))
        got = C.rb_expected_devices("s_fixi_a80", "typ", 0.5)
        self.assertAlmostEqual(got["rbx_q1"], 1.45097601, places=8)
        self.assertAlmostEqual(got["rbi_q1"], 4.60627303, places=8)
        self.assertEqual(got["rbp_q1"], 2.2)           # rbp is not corner-scaled on the card
        self.assertEqual(got["rbx_qb"], C.rb_expected(8, "typ", 1.0)["rbx"])  # bias core unscaled
        self.assertAlmostEqual(got["rbx_qa"], 25.8636745, places=7)
        self.assertEqual(C.rb_expected_devices("s_fixi_a80", "bcs", 0.25)["rbx_q2"],
                         C.rb_expected(10, "bcs", 0.25)["rbx"])

    def test_readback_problems_name_a_scale_that_did_not_load_or_leaked(self):
        ok = expected_readback("s_fixi_a80", "typ", 0.5)
        self.assertEqual(C.rb_readback_problems(ok, "s_fixi_a80", "typ", 0.5, "typ/125C/1.80V"), [])
        # A misspelled parameter leaves the card's value in place.
        unscaled = {k: v for k, v in expected_readback("s_fixi_a80", "typ", 1.0).items()
                    if k.endswith(("_q1", "_q2")) and not k.startswith("rbp")}
        probs = C.rb_readback_problems({**ok, **unscaled}, "s_fixi_a80", "typ", 0.5, "typ/125C/1.80V")
        self.assertEqual(len(probs), 4, probs)  # rbx and rbi of XQ1 and XQ2
        self.assertTrue(all("loaded" in p for p in probs), probs)
        self.assertTrue(any("rbx_q1" in p for p in probs))
        self.assertFalse(any(tok in p for p in probs for tok in ("rbp", "_qb", "_qa", "_q3", "_qc")))
        # A scale applied outside the RF pair reaches the bias core.
        leaked = dict(ok, rbx_qb=ok["rbx_qb"] * 0.5)
        probs = C.rb_readback_problems(leaked, "s_fixi_a80", "typ", 0.5, "typ/125C/1.80V")
        self.assertEqual(len(probs), 1, probs)
        self.assertIn("rbx_qb", probs[0])
        missing = C.rb_readback_problems(dict(ok, rbi_q3=None), "s_fixi_a80", "typ", 0.5, "c")
        self.assertEqual(len(missing), 1, missing)
        self.assertIn("no loaded value", missing[0])
        self.assertTrue(C.rb_readback_problems(dict(ok, rbp_q2=1.1), "s_fixi_a80", "typ", 0.5, "c"))


class Sets(unittest.TestCase):
    def test_hot_set_is_the_15_hot_cells_for_every_step(self):
        cases = C.rb_hot_cases()
        self.assertEqual(len(cases), 2 * 2 * len(C.RB_SCALE_STEPS))
        for c in cases:
            self.assertEqual((c["kind"], c["rb_scale"]), ("rb", C.RB_SCALE_STEPS[c["rb_label"]]))
            self.assertEqual(c["case"] if "case" in c else c["id"], f"rb__{c['sizing']}__{c['loss']}__{c['rb_label']}")
            self.assertEqual(len(c["cells"]), 15)
            self.assertEqual({t for _, t, _ in c["cells"]}, {125})
            self.assertEqual(c["analyses"], ["op", "sp_band", "noise"])
        self.assertIn(1.0, C.RB_SCALE_STEPS.values())
        self.assertLessEqual(min(C.RB_SCALE_STEPS.values()), 0.01)
        self.assertGreaterEqual(len(C.RB_SCALE_STEPS), 5)

    def test_cold_set_needs_steps_and_is_the_other_30_cells(self):
        with self.assertRaises(SystemExit):
            C.rb_cold_cases(None)
        cases = C.rb_cold_cases(["rb100", "rb01"])
        self.assertEqual(len(cases), 2 * 2 * 2)
        for c in cases:
            self.assertIn(c["rb_label"], ("rb100", "rb01"))
            self.assertEqual(len(c["cells"]), 30)
            self.assertEqual({t for _, t, _ in c["cells"]}, {-40, 27})
        self.assertEqual(len(set(C.hot_grid_cells()) | set(C.cold_grid_cells())), 45)
        self.assertFalse(set(C.hot_grid_cells()) & set(C.cold_grid_cells()))

    def test_gen_manifest_and_requests(self):
        with tempfile.TemporaryDirectory() as tmp:
            snap = C.generate("t", "rb-hot", Path(tmp))
            man = C.load_manifest(snap)
            self.assertEqual(len(man["requests"]), 72)
            self.assertEqual(man["issue"], 693)
            self.assertEqual(man["rb_bracket"]["steps_requested"], list(C.RB_SCALE_STEPS))
            self.assertEqual(man["rb_bracket"]["scaled_parameters"], ["rbx", "rbi"])
            r = man["requests"][0]
            self.assertEqual(r["rb_scale"], 1.0)
            self.assertIn("rbx_q1", r["expected_measurements"])
            self.assertEqual(C.verify_snapshot(snap), [])
            with self.assertRaises(SystemExit):
                C.generate("t2", "rb-hot", Path(tmp), rb_steps=["rb50"])
            cold = C.generate("t-cold", "rb-cold", Path(tmp), rb_steps=["rb50"])
            cm = C.load_manifest(cold)
            self.assertEqual((cm["set"], cm["rb_bracket"]["steps_requested"]), ("rb-cold", ["rb50"]))
            self.assertEqual(len(cm["requests"]), 2 * 2 * 3)

    def test_rb_gate(self):
        with tempfile.TemporaryDirectory() as tmp:
            snap = C.generate("g", "rb-gate", Path(tmp))
            man = C.load_manifest(snap)
            self.assertEqual([r["rb_label"] for r in man["requests"]], ["rb50"] * 3)
            self.assertEqual([r["analysis"] for r in man["requests"]], ["op", "sp_band", "noise"])

            def override(stem, case, an, cell, vals):
                vals.update(expected_readback("s_fixi_a80", cell[0], 0.5))

            cd = Path(tmp) / "corners"
            syn.write_reports(snap, cd, override=override, client="0.10.0", runner="0.10.0")
            verdict = C.verify_gate(snap, cd, "0.10.0")
            self.assertEqual((verdict["pass"], verdict["provenance"]), (True, "synthetic"), verdict["problems"])
            self.assertFalse(C.authorizes_campaign(verdict, "0.10.0") == "")  # synthetic never authorizes

            # The scale did not load: the readback says so and the gate fails.
            cd2 = Path(tmp) / "corners2"
            syn.write_reports(snap, cd2, override=lambda s, c, a, cell, vals: vals.update(
                expected_readback("s_fixi_a80", cell[0], 1.0)), client="0.10.0", runner="0.10.0")
            bad = C.verify_gate(snap, cd2, "0.10.0")
            self.assertFalse(bad["pass"])
            self.assertTrue(any("rb_readback" in p and "rbx_q1" in p for p in bad["problems"]), bad["problems"])


class NegativeDecks(unittest.TestCase):
    def decks(self):
        return {c["negative"]: C.netlist(c, "op", "x") for c in C.rb_negative_cases()}

    def test_each_negative_deck_differs_from_the_good_deck_by_its_one_fault(self):
        good_case = C.make_case("rb", "s_fixi_a80", "ideal", 0, [LVC.norm_key(*C.NOMINAL)], ["op"], rb_label="rb50")
        good = C.netlist(good_case, "op", "x")
        decks = self.decks()
        self.assertEqual(set(decks), set(C.RB_NEGATIVE_KINDS))
        for k, text in decks.items():
            with self.subTest(k):
                self.assertIn("NEGATIVE CONTROL (issue #693)", text)
                self.assertNotIn(".param vbic_rbx='rbmult*vbic_rbx_corner'", decks["neg_misspell"])
                self.assertIn(".param vbic_rbm='rbmult*vbic_rbx_corner'", decks["neg_misspell"])
                self.assertEqual(decks["neg_misspell"].count("npn13G2 Nx=Nx m=m"), 1)
                self.assertIn("XQb nc_b nc_a nc_e vss npn13g2_rbmult Nx=8 rbmult=rb_scale", decks["neg_leak"])
                self.assertEqual(sum(ln.startswith("XQ") and " npn13g2_rbmult " in ln for ln in decks["neg_leak"].splitlines()), 3)
                self.assertEqual(decks["neg_leak"].count(".param vbic_rbx='rbmult*vbic_rbx_corner'"), 1)
        self.assertEqual(sum(ln.startswith("XQ") and " npn13g2_rbmult " in ln for ln in good.splitlines()), 2)
        self.assertNotIn("vbic_rbm", good)

    def test_a_run_rejects_both_decks_by_their_loaded_values(self):
        with tempfile.TemporaryDirectory() as tmp:
            snap = C.generate("n", "rb-negative", Path(tmp))
            man = C.load_manifest(snap)
            self.assertEqual(man["set"], "rb-negative")
            req = {r["stem"]: r for r in man["requests"]}
            leak = next(r for r in req.values() if r["negative"] == "neg_leak")
            rq = json.loads((snap / leak["request"]).read_text())
            self.assertEqual(next(m["expr"] for m in rq["measurements"] if m["name"] == "rbx_qb"),
                             "@xa.xqb.xq:npn13g2_nx_vbic[rbx]")
            cd = Path(tmp) / "corners"

            def as_run(stem, case, an, cell, vals):
                r = req[stem]
                vals.update(expected_readback("s_fixi_a80", cell[0], 0.5))
                if r["negative"] == "neg_misspell":     # the card's value stays: nothing was scaled
                    vals.update({k: v for k, v in expected_readback("s_fixi_a80", cell[0], 1.0).items()
                                 if k.endswith(("_q1", "_q2")) and not k.startswith("rbp")})
                else:                                   # the scale reached the bias core
                    vals.update(rbx_qb=vals["rbx_qb"] * 0.5, rbi_qb=vals["rbi_qb"] * 0.5)

            syn.write_reports(snap, cd, override=as_run)
            v = C.check_rb_negative(snap, cd)
            self.assertTrue(v["pass"], v)
            self.assertTrue(all(d["rejected"] and d["problems"] for d in v["decks"].values()))
            self.assertTrue(any("rbx_q1: loaded" in p for p in v["decks"][next(s for s in req if "misspell" in s)]["problems"]))
            self.assertTrue(any("rbx_qb: loaded" in p for p in v["decks"][next(s for s in req if "leak" in s)]["problems"]))
            # A deck whose loaded values are right is not a rejected negative control.
            cd2 = Path(tmp) / "corners2"
            syn.write_reports(snap, cd2, override=lambda s, c, a, cell, vals: vals.update(
                expected_readback("s_fixi_a80", cell[0], 0.5)))
            self.assertFalse(C.check_rb_negative(snap, cd2)["pass"])


class ReducerBase(unittest.TestCase):
    CLIENT = "0.10.0"

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.snap = C.generate("rbt", "rb-hot", self.root)
        self.cd = self.root / "corners"
        self.out = self.root / "out"

    def tearDown(self):
        self.tmp.cleanup()

    def build(self, override=None, *, snapshot=None, corners=None):
        snapshot = self.snap if snapshot is None else snapshot
        corners = self.cd if corners is None else corners
        requests = {r["stem"]: r for r in C.load_manifest(snapshot)["requests"]}

        def inner(stem, case, an, cell, vals):
            req = requests[stem]
            vals.update(expected_readback(req["sizing"], cell[0], req["rb_scale"]))
            vals["nf290_db_worst"] = 1.4 if req["rb_scale"] <= 0.1 else 1.7
            vals["nfmin_sp_db_worst"] = 1.2
            if override:
                override(stem, case, an, cell, vals, req)

        syn.write_reports(snapshot, corners, override=inner, client=self.CLIENT, runner=self.CLIENT)

    def reduce(self, *request_sets):
        snapshots, corners = zip(*(request_sets or ((self.snap, self.cd),)))
        err = io.StringIO()
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
            rc = R.run(snapshots, corners, self.out, self.CLIENT)
        self.err = err.getvalue()
        return rc

    def summary(self):
        return json.loads((self.out / "rbt-summary.json").read_text())


class Reducer(ReducerBase):
    def test_complete_but_controls_do_not_hold_on_invented_numbers(self):
        self.build()
        self.assertEqual(self.reduce(), 3)
        s = self.summary()
        self.assertTrue(s["complete"])
        self.assertFalse(s["controls_hold"])
        self.assertTrue(s["synthetic_fixture"])
        self.assertIn("SYNTHETIC", (self.out / "rbt-summary.md").read_text())
        self.assertTrue(all(ld["verdict"]["all_hot_cells_pass_at"] == "rb10" for ld in s["ladders"].values()))
        self.assertEqual(s["ladders"]["s_fixi_a80__ideal"]["verdict"]["any_hot_cell_pass_at"], 0.1)

    def test_holds_with_matching_controls(self):
        self.build()
        with patch.object(R, "control_committed_core", return_value={"holds": True, "note": "x"}), \
             patch.object(R, "control_array", return_value={"holds": True, "note": "y"}):
            self.assertEqual(self.reduce(), 0)
        with open(self.out / "rbt-readback.csv", newline="") as f:
            rows = list(csv.DictReader(f))
        self.assertEqual(len(rows), 15 * 24)
        self.assertTrue(all(r["readback_ok"] == "True" for r in rows))

    def test_combining_hot_and_cold_preserves_cells_verdicts_and_jobs(self):
        def set_hot_nf(stem, case, analysis, cell, values, request):
            values["nf290_db_worst"] = 1.4 if request["rb_label"] == "rb01" else 1.7

        self.build(override=set_hot_nf)
        cold = C.generate("rbt__cold", "rb-cold", self.root, rb_steps=["rb01"])
        cold_reports = self.root / "cold_reports"
        self.build(snapshot=cold, corners=cold_reports,
                   override=lambda s, c, an, cell, vals, req: vals.update(nf290_db_worst=1.9))
        stem = "rb__s_ctrl_a8__ideal__rb01__noise"
        report = cold_reports / f"{stem}.report.json"
        doc = json.loads(report.read_text())
        doc["environment"]["remote"]["job_id"] = "SYNTHETIC-COLD"
        report.write_text(json.dumps(doc))

        with patch.object(R, "control_committed_core", return_value={"holds": True}), \
             patch.object(R, "control_array", return_value={"holds": True}):
            self.assertEqual(self.reduce((self.snap, self.cd), (cold, cold_reports)), 0, self.err)

        with (self.out / "rbt-cells.csv").open(newline="") as f:
            rows = list(csv.DictReader(f))
        hot = [r for r in rows if int(r["temp_c"]) == 125]
        cold_and_nominal = [r for r in rows if int(r["temp_c"]) != 125]
        self.assertEqual((len(hot), len(cold_and_nominal)), (360, 120))
        self.assertEqual(len({(r["case"], r["corner_label"], r["temp_c"], r["vdd_v"]) for r in rows}), 480)
        self.assertTrue(all(r["complete"] == "True" for r in rows))
        self.assertEqual({r["nf290_db_worst"] for r in hot if r["rb_label"] == "rb01"}, {"1.4"})
        self.assertTrue(all(r["nf290_db_worst"] == "1.9" for r in cold_and_nominal))
        with (self.out / "rbt-readback.csv").open(newline="") as f:
            readbacks = list(csv.DictReader(f))
        self.assertEqual(len(readbacks), 480)
        self.assertTrue(all(r["readback_ok"] == "True" for r in readbacks))
        summary = self.summary()
        self.assertEqual(summary["issues"], [])
        for ladder in summary["ladders"].values():
            self.assertEqual(ladder["verdict"]["status"], "passes")
            self.assertEqual(ladder["verdict"]["all_hot_cells_pass_at"], "rb01")
            self.assertEqual(ladder["steps"][-1]["hot_n_nf290_pass"], 15)
        jobs = summary["jobs"]
        self.assertEqual((len(jobs["rbt"]), len(jobs["rbt__cold"])), (72, 12))
        self.assertEqual(jobs["rbt"][stem]["job_id"], "SYNTHETIC")
        self.assertEqual(jobs["rbt__cold"][stem]["job_id"], "SYNTHETIC-COLD")

    def test_cold_only_reports_leave_hot_ladders_unevaluated(self):
        cold = C.generate("rbt", "rb-cold", self.root / "cold", rb_steps=["rb01"])
        self.build(snapshot=cold)

        self.assertEqual(self.reduce((cold, self.cd)), 2)
        summary = self.summary()
        self.assertFalse(summary["complete"])
        for ladder in summary["ladders"].values():
            self.assertEqual(ladder["verdict"]["status"], "insufficient_coverage")
            self.assertEqual(ladder["steps"][0]["hot_cells_expected"], 15)
            self.assertEqual(ladder["steps"][0]["hot_cells_counted"], 0)
        self.assertNotIn("no swept step passes", (self.out / "rbt-summary.md").read_text())

    def test_no_swept_step_passes_when_the_limit_stays_over_the_row(self):
        self.build(override=lambda *a: None)
        self.build(override=lambda s, c, an, cell, vals, req: vals.update(nf290_db_worst=1.6))
        with patch.object(R, "control_committed_core", return_value={"holds": True}), \
             patch.object(R, "control_array", return_value={"holds": True}):
            self.reduce()
        v = self.summary()["ladders"]["s_ctrl_a8__ideal"]["verdict"]
        self.assertIsNone(v["all_hot_cells_pass_at"])
        self.assertIsNone(v["any_hot_cell_pass_at"])
        self.assertIn("no swept step passes all 15 hot cells", v["text"])
        self.assertIn("0 of 15 hot cells pass", v["text"])

    def test_an_unmeasured_step_leaves_the_ladder_and_the_controls_unsettled(self):
        self.build(override=lambda s_, c, an, cell, vals, req: vals.update(nf290_db_worst=1.6))
        for p in self.cd.glob("*.report.json"):
            if not p.name.startswith("rb__s_ctrl_a8__ideal__rb01__"):
                p.unlink()
        self.assertEqual(self.reduce(), 2)
        s = self.summary()
        for key, ld in s["ladders"].items():
            v = ld["verdict"]
            self.assertEqual((v["status"], v["all_hot_cells_pass_at"]), ("insufficient_coverage", None), key)
            self.assertNotIn("no swept step passes", v["text"])
        self.assertIn("at rb01", s["ladders"]["s_ctrl_a8__ideal"]["verdict"]["text"])
        self.assertIn("0 of 15 hot cells pass", s["ladders"]["s_ctrl_a8__ideal"]["verdict"]["text"])
        self.assertNotIn("hot cells pass", s["ladders"]["s_fixi_a80__ideal"]["verdict"]["text"])
        for c in s["controls"].values():
            self.assertEqual((c["present"], c["holds"]), (False, None), c)
        md = (self.out / "rbt-summary.md").read_text()
        self.assertEqual(md.count(": NOT EVALUATED."), 2)
        self.assertNotIn(": HOLDS.", md)

    def test_a_pass_is_not_the_needed_reduction_while_a_larger_scale_is_unmeasured(self):
        self.build()
        for p in self.cd.glob("rb__s_ctrl_a8__ideal__rb25__*.report.json"):
            p.unlink()
        self.reduce()
        v = self.summary()["ladders"]["s_ctrl_a8__ideal"]["verdict"]
        self.assertEqual((v["status"], v["all_hot_cells_pass_at"]), ("insufficient_coverage", None))

    def test_collector_current_is_printed_in_milliamperes(self):
        self.build(override=lambda s_, c, an, cell, vals, req: vals.update(ic1=0.0037) if "ic1" in vals else None)
        self.reduce()
        self.assertAlmostEqual(self.summary()["ladders"]["s_ctrl_a8__ideal"]["steps"][0]["hot_ic1_a_range"][0], 0.0037)
        self.assertIn("| 3.7 to 3.7 |", (self.out / "rbt-summary.md").read_text())

    def negative(self, mutate):
        self.build(override=mutate)
        rc = self.reduce()
        s = self.summary()
        kinds = {i["kind"] for i in s["issues"]}
        return rc, s, kinds

    def test_a_scale_that_did_not_load_is_rejected(self):
        rc, s, kinds = self.negative(
            lambda s_, c, an, cell, vals, req: vals.update(expected_readback(req["sizing"], cell[0], 1.0))
            if req["rb_scale"] != 1.0 else None)
        self.assertEqual(rc, 2)
        self.assertIn("rb_readback", kinds)
        self.assertFalse(s["complete"])
        self.assertTrue(all(not st["campaign_complete"] for ld in s["ladders"].values()
                            for st in ld["steps"] if st["rb_scale"] != 1.0))
        self.assertIn("rbx_q1: loaded", self.err)
        md = (self.out / "rbt-summary.md").read_text()
        self.assertIn("COVERAGE INCOMPLETE", md)
        self.assertNotIn("| rb50 | 0.5 | 15/15", md)

    def test_a_scale_applied_outside_the_rf_pair_is_rejected(self):
        rc, s, kinds = self.negative(
            lambda s_, c, an, cell, vals, req: vals.update(rbx_qb=vals["rbx_qb"] * req["rb_scale"],
                                                           rbi_qa=vals["rbi_qa"] * req["rb_scale"]))
        self.assertEqual((rc, "rb_readback" in kinds), (2, True))
        self.assertTrue(any("rbx_qb: loaded" in i["detail"] for i in s["issues"]))

    def test_a_missing_readback_is_rejected(self):
        rc, s, kinds = self.negative(lambda s_, c, an, cell, vals, req: vals.update(rbx_q2=None))
        self.assertEqual(rc, 2)
        self.assertIn("missing_measurement", kinds)

    def test_synthetic_output_is_refused_under_records(self):
        self.build()
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            rc = R.run([self.snap], [self.cd], EXP / "records", self.CLIENT)
        self.assertEqual(rc, 2)
        self.assertFalse((EXP / "records" / "rbt-summary.json").exists())


class ArrayControl(unittest.TestCase):
    """The s_fixi_a80 scale-1.0 comparison against the committed record's own rows."""

    def test_a_partial_comparison_is_not_a_pass_but_a_difference_still_fails(self):
        rows = self.rows_from_record()[:14]
        c = R.control_array(rows, R.ARRAY_REFERENCE)
        self.assertEqual((c["holds"], c["present"], c["n_hot_compared"]), (None, True, 14))
        rows[0]["nf290_db_worst"] += 1e-3
        self.assertIs(R.control_array(rows, R.ARRAY_REFERENCE)["holds"], False)

    def rows_from_record(self, mutate=None):
        ref = R.load_array_reference(R.ARRAY_REFERENCE)
        rows = []
        for key, rr in ref.items():
            if int(rr["temp_c"]) != 125:
                continue
            r = {"case": R.case_id("s_fixi_a80", "ideal", "rb100"), "corner_label": key[0], "temp_c": key[1],
                 "vdd_v": key[2], "complete": True}
            for mine, theirs in R.ARRAY_COLUMNS:
                r[mine] = float(rr[theirs]) if rr[theirs] not in ("", None) else None
            if mutate:
                mutate(r)
            rows.append(r)
        return rows

    def test_rule_classes(self):
        self.assertEqual(R.classify_array_value(1.75199282, "1.7519928"), "within_tolerance")
        self.assertEqual(R.classify_array_value(1.751992, "1.7519928"), "within_tolerance")
        self.assertEqual(R.classify_array_value(1.75199, "1.7519928"), "difference")
        self.assertEqual(R.classify_array_value(3.3526138e-3, "0.0033526138"), "within_tolerance")

    def test_holds_on_the_record_itself_and_reports_every_difference(self):
        rows = self.rows_from_record()
        rows.append(dict(rows[0], temp_c=-40, nf290_db_worst=10.0))
        c = R.control_array(rows, R.ARRAY_REFERENCE)
        self.assertTrue(c["holds"], c["differences"])
        self.assertEqual(c["n_cells"], 15)
        self.assertEqual(c["counts"]["op_difference"] + c["counts"]["rf_noise_difference"], 0)

        def bump_nf(r):
            if (r["corner_label"], r["vdd_v"]) == ("wcs", 1.62):
                r["nf290_db_worst"] += 1e-3

        def bump_ic(r):
            if (r["corner_label"], r["vdd_v"]) == ("wcs", 1.62):
                r["ic1"] *= 1 + 1e-4

        c = R.control_array(self.rows_from_record(bump_nf), R.ARRAY_REFERENCE)
        self.assertFalse(c["holds"])
        self.assertEqual([(d["column"], d["kind"]) for d in c["differences"]], [("nf290_db_worst", "rf_noise")])
        c = R.control_array(self.rows_from_record(bump_ic), R.ARRAY_REFERENCE)
        self.assertFalse(c["holds"])  # no 5e-4 band is applied to this case
        d = c["differences"][0]
        self.assertEqual((d["column"], d["kind"], d["inside_milestone_b_band_magnitude"]), ("ic1", "op", True))
        self.assertIn("No op-convergence band is applied", c["rule"])


class CommittedCoreControl(unittest.TestCase):
    def test_ruled_rule_is_reused_for_the_committed_core(self):
        rows = [{"case": R.case_id("s_ctrl_a8", "ideal", "rb100"), "corner_label": "typ", "temp_c": 125,
                 "vdd_v": 1.8, "complete": True}]
        rows.append(dict(rows[0], temp_c=27))
        with patch.object(R.RED, "control_replay_ruled", return_value=("n", [], {})) as f:
            self.assertIsNone(R.control_committed_core(rows, R.COMMITTED_REFERENCE)["holds"])  # 1 of 15
        sub = f.call_args[0][0]
        self.assertEqual(sub, [dict(rows[0], case="grid__s_ctrl_a8__ideal")])
        self.assertIsNone(R.control_committed_core([], R.COMMITTED_REFERENCE)["holds"])


class Runner(unittest.TestCase):
    def test_syntax_and_usage(self):
        sh = EXP / "run_rb_bracket.sh"
        self.assertTrue(sh.stat().st_mode & 0o111)
        self.assertEqual(subprocess.run(["bash", "-n", str(sh)]).returncode, 0)
        with tempfile.TemporaryDirectory() as tmp:
            stub = Path(tmp) / "klt"
            stub.write_text("#!/bin/sh\necho 'klt 0.10.0'\n")
            stub.chmod(0o755)
            env = {"PATH": f"{tmp}:/usr/bin:/bin", "HOME": "/nonexistent"}
            self.assertEqual(subprocess.run(["bash", str(sh)], env=env, capture_output=True).returncode, 2)
            r = subprocess.run(["bash", str(sh), "hot"], env=env, capture_output=True, text=True)
            self.assertEqual((r.returncode, "must be 'batch'" in r.stderr), (3, True), r.stderr)
            r = subprocess.run(["bash", str(sh)], env={"PATH": "/usr/bin:/bin"}, capture_output=True, text=True)
            self.assertEqual(r.returncode, 2)
            r = subprocess.run(["bash", str(sh), "hot"], env={"PATH": "/usr/bin:/bin", "RB_CAPACITY_RETRIES": "x"},
                               capture_output=True, text=True)
            self.assertEqual((r.returncode, "RB_CAPACITY_RETRIES" in r.stderr), (3, True), r.stderr)


if __name__ == "__main__":
    unittest.main()
