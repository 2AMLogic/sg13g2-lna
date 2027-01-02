"""Offline tests for core_envelope_campaign.py (stdlib only; no klt, ngspice or PDK)."""
import importlib.util
import json
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
EXP = HERE.parent
sys.path.insert(0, str(HERE))
import synthetic_reports as syn  # noqa: E402

_spec = importlib.util.spec_from_file_location("core_envelope_campaign", EXP / "core_envelope_campaign.py")
C = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(C)
LVC = C.LVC
STEM = "gate__s_fixi_a80__ideal__op"  # the report _first_corner mutates
CELL = "typ/27C/1.80V"  # the gate's one nominal cell, as LVC.cell_text renders it


def committed_lines():
    out = []
    for ln in C.DESIGN_NETLIST.read_text().splitlines():
        out.append(ln[2:] if ln.startswith("**.subckt") or ln.startswith("**.ends") else ln)
    return [ln for ln in out if ln != ".end"]


class VariantScope(unittest.TestCase):
    def changed(self, sizing, loss="ideal", k=0):
        base = committed_lines()
        new = [ln for ln in C.dut_text(sizing, loss, k).splitlines() if not ln.startswith("* VARIANT EDIT")]
        return base, new

    def test_control_is_byte_identical_to_committed(self):
        base, new = self.changed("s_ctrl_a8")
        self.assertEqual(base, new)

    def test_larger_array_touches_only_xq1_xq2_xmis(self):
        base, new = self.changed("s_fixi_a80")
        self.assertEqual(len(base), len(new))
        diff = {a.split()[0] for a, b in zip(base, new) if a != b}
        self.assertEqual(diff, {"XQ1", "XQ2", "XMis"})
        txt = "\n".join(new)
        self.assertIn("XQ1 casc b1 e1 vss npn13G2 Nx=10 m=8", txt)
        self.assertIn("XQ2 outn vb2 casc vss npn13G2 Nx=10 m=8", txt)
        self.assertIn("XMis bref gsvo vdd vdd sg13_hv_pmos w=51.2u l=1u ng=1 m=1", txt)

    def test_bias_core_hbts_untouched(self):
        base, new = self.changed("s_fixi_a80")
        for pfx in C.BIAS_HBT_PREFIXES:
            self.assertEqual([x for x in base if x.startswith(pfx)], [x for x in new if x.startswith(pfx)])
        self.assertIn("XQb nc_b nc_a nc_e vss npn13G2 Nx=8", new)  # a blanket Nx=8 sed would hit this

    def test_sizing_matches_run_core_envelope_table(self):
        text = C.RUN_SCRIPT.read_text()
        for vid, row in C.RUN_SCRIPT_ROWS.items():
            self.assertIn(f'"{row}', text, vid)
        s = C.SIZING["s_fixi_a80"]
        self.assertEqual((s["nx"], s["m"], s["xmis_w_um"]), (10, 8, "51.2"))
        # mirror scaled 4096/(Nx*m), the A2 fix-I_C rule
        self.assertAlmostEqual(4096 / (s["nx"] * s["m"]), float(s["xmis_w_um"]))

    def test_edit_refused_when_line_missing(self):
        with self.assertRaises(SystemExit):
            C._replace_line_once("a\nb", "zzz", "y")

    def test_loss_cases_are_separate_bases(self):
        self.assertEqual(list(C.LOSS_CASES), ["ideal", "lc_em", "le_q20", "le_q10", "le_q5"])
        em = C.dut_text("s_ctrl_a8", "lc_em")
        self.assertIn("XLc vdd outn vss " + LVC.LC_EM_INSTANCE, em)
        self.assertIn(LVC.LE_LINE, em)  # Le stays ideal
        for q in (20, 10, 5):
            t = C.dut_text("s_ctrl_a8", f"le_q{q}")
            self.assertIn(f"Rle le_x vss {LVC.le_series_r(q):.5f}", t)
            self.assertIn(LVC.LC_LINE, t)  # Lc stays ideal
        self.assertLess(LVC.le_series_r(20), LVC.le_series_r(10))
        self.assertLess(LVC.le_series_r(10), LVC.le_series_r(5))

    def test_divider_points(self):
        self.assertEqual(len(C.SPLIT_K), 7)
        self.assertEqual(C.divider_ohms(0), (1000, 11000))
        self.assertEqual(sum(1 for k in C.SPLIT_K if k < 0), 3)
        self.assertEqual(sum(1 for k in C.SPLIT_K if k > 0), 3)
        ratios = [C.divider_ohms(k)[1] / C.divider_ohms(k)[0] for k in C.SPLIT_K]
        self.assertEqual(ratios, sorted(ratios))  # k up => R2b/R2a up => vb2 up
        self.assertEqual({sum(C.divider_ohms(k)) for k in C.SPLIT_K}, {12000})
        self.assertTrue(all(C.divider_ohms(k)[0] > 0 for k in C.SPLIT_K))
        base, new = self.changed("s_ctrl_a8", k=0)
        self.assertEqual(base, new)  # d0 is the committed divider
        base, new = self.changed("s_ctrl_a8", k=-2)
        self.assertEqual({a.split()[0] for a, b in zip(base, new) if a != b}, {"R2a", "R2b"})
        self.assertIn("R2a vdd vb2 1500 m=1", new)


class Requests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.root = Path(cls.tmp.name).resolve()
        cls.camp = C.generate("t-camp", "campaign", cls.root)
        cls.gate = C.generate("t-gate", "gate", cls.root)
        cls.man = C.load_manifest(cls.camp)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def reqs(self, kind):
        return [r for r in self.man["requests"] if r["kind"] == kind]

    def load(self, r):
        return json.loads((self.camp / r["request"]).read_text())

    def test_counts(self):
        self.assertEqual(len(self.reqs("grid")), 2 * 5 * 4)
        self.assertEqual(len(self.reqs("split")), 2 * 7 * 3)
        self.assertEqual(len(self.man["requests"]), 82)

    def test_grid_is_exact_45_cell_box_with_skew_corners(self):
        want = {(l, t, v) for l in ("typ", "bcs", "wcs", "sf", "fs") for t in (-40, 27, 125)
                for v in (1.62, 1.8, 1.98)}
        self.assertEqual(len(want), 45)
        for r in self.reqs("grid"):
            req = self.load(r)
            got = {(a, int(b), c) for a, b, c in C.expand_request_cells(req)}
            self.assertEqual(got, want, r["stem"])
            self.assertNotIn("exclude", req)
        names = {p["name"]: p["sections"] for p in self.load(self.reqs("grid")[0])["corners"]["process"]}
        self.assertEqual(names["sf"][0]["section"], "hbt_typ")
        self.assertEqual(names["sf"][1]["section"], "mos_sf")
        self.assertEqual(names["fs"][1]["section"], "mos_fs")
        self.assertEqual(names["bcs"][0]["section"], "hbt_bcs")
        self.assertEqual(names["wcs"][1]["section"], "mos_ss")

    def test_split_is_exactly_the_three_hot_cells(self):
        for r in self.reqs("split"):
            cells = sorted(C.expand_request_cells(self.load(r)))
            self.assertEqual(cells, sorted(((c[0], float(c[1]), c[2]) for c in C.HOT_CELLS)), r["stem"])
            self.assertEqual(len(cells), 3)
        pts = {r["divider_k"] for r in self.reqs("split")}
        self.assertEqual(pts, set(C.SPLIT_K))

    def test_analyses_and_measurements(self):
        for r in self.reqs("grid"):
            self.assertEqual(self.load(r)["analysis"]["kind"], {"op": "op", "noise": "noise"}.get(r["analysis"], "sp"))
        by = {(r["case"], r["analysis"]) for r in self.man["requests"]}
        for sz in C.SIZING:
            for loss in C.LOSS_CASES:
                for an in C.GRID_ANALYSES:
                    self.assertIn((f"grid__{sz}__{loss}", an), by)
        op = {m["name"] for m in C.measurements("op")}
        self.assertTrue({"ic1", "ic2", "vce1", "vce2", "vbc1", "vbc2", "idd", "pdc"} <= op)
        sp = {m["name"] for m in C.measurements("sp_band")}
        self.assertTrue({"nfmin_sp_db_worst", "cin_ff_mid", "s21_db_min"} <= sp)
        nz = {m["name"] for m in C.measurements("noise")}
        self.assertEqual(sum(n.startswith("nf290_db_f") for n in nz), 11)

    def test_netlists_carry_bench_and_edit_markers(self):
        t = (self.camp / "split__s_fixi_a80__dm3__op.spice").read_text()
        self.assertIn("R2a/R2b = 1750/10250", t)
        self.assertIn("Nx=10 m=8", t)
        self.assertIn(".options gmin=1e-10 tnom=27", t)
        n = (self.camp / "grid__s_ctrl_a8__ideal__noise.spice").read_text()
        self.assertIn("Rs vin nfin 50 noisy=0", n)
        self.assertFalse([ln for ln in n.splitlines() if ln.startswith("* VARIANT EDIT")])  # control verbatim
        em = (self.camp / "grid__s_ctrl_a8__lc_em__sp_band.spice").read_text()
        self.assertIn('.include "', em)

    def test_dut_header_names_the_file_it_hashes(self):
        # The header once named design/netlist/lna.spice beside the frozen pre-match hash.
        for r in self.man["requests"]:
            t = (self.camp / r["netlist"]).read_text()
            hits = re.findall(r"^\* DUT: (\S+) \(frozen pre-match\) sha256 ([0-9a-f]{64}),", t, re.M)
            self.assertEqual(len(hits), 1, r["stem"])
            path, sha = hits[0]
            self.assertEqual(path, "sim/pre-match-dut/lna.pre27.spice")
            self.assertEqual(C.sha256_file(C.LVC.REPO / path), sha)
            self.assertEqual(sha, self.man["design_netlist_sha256"])

    def test_provenance_and_snapshot_integrity(self):
        self.assertEqual(self.man["status"], "request-set-not-run")
        self.assertEqual(self.man["design_netlist_sha256"], C.sha256_file(C.DESIGN_NETLIST))
        self.assertEqual(C.verify_snapshot(self.camp), [])
        with self.assertRaises(SystemExit):
            C.generate("t-camp", "campaign", self.root)  # append-only
        # A changed request can fail both checks, even when its netlist also drifted.
        with tempfile.TemporaryDirectory() as d:
            g = C.generate("tamper", "gate", Path(d))
            netlist = g / f"{STEM}.spice"
            netlist.write_text(netlist.read_text() + "* edited\n")
            request = g / f"{STEM}.request.json"
            data = json.loads(request.read_text())
            data["corners"]["temperature_c"].append(125)
            request.write_text(json.dumps(data))

            # Trace both open() in the file digest helper and pathlib's io.open().
            opens = mock.Mock(wraps=open)
            with mock.patch("builtins.open", opens), mock.patch("io.open", opens):
                problems = C.verify_snapshot(g)
            self.assertEqual(problems, [
                f"{request.name} sha256 differs from the manifest (edited after generation)",
                f"{netlist.name} sha256 differs from the manifest (edited after generation)",
                f"{request.name} expands to 2 cells != manifest 1",
            ])
            reads = [Path(call.args[0]) for call in opens.call_args_list]
            self.assertCountEqual([p for p in reads if p.name.endswith(".request.json")],
                                  g.glob("*.request.json"))

    def test_gate_is_one_nominal_cell_per_analysis(self):
        gm = C.load_manifest(self.gate)
        self.assertEqual(gm["set"], "gate")
        self.assertEqual(len(gm["requests"]), 5)
        for r in gm["requests"]:
            self.assertEqual(r["expected_cells"], [["typ", 27, 1.8]])
        by_loss = {}
        for r in gm["requests"]:
            by_loss.setdefault(r["loss"], []).append(r["analysis"])
        self.assertEqual(sorted(by_loss["ideal"]), sorted(C.GATE_ANALYSES))
        self.assertEqual(by_loss["lc_em"], ["sp_band"])

    def test_gate_exercises_em_model_include(self):
        nl = self.gate / "gate__s_fixi_a80__lc_em__sp_band.spice"
        inc = [ln for ln in nl.read_text().splitlines() if ln.startswith(".include ")]
        self.assertEqual(len(inc), 1)
        rel = inc[0].split('"')[1]
        self.assertFalse(Path(rel).is_absolute())
        self.assertEqual((self.gate / rel).resolve(), C.EM_MODEL.resolve())

    def test_bad_record_id(self):
        with self.assertRaises(SystemExit):
            C.generate("../x", "gate", self.root)


class ControlAndProbe(unittest.TestCase):
    """The two diagnostic sets: the control replay on its own, and the op probe."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.root = Path(cls.tmp.name).resolve()
        cls.camp = C.generate("p-camp", "campaign", cls.root)
        cls.ctl = C.generate("p-ctl", "control", cls.root)
        cls.tight = C.generate("p-tight", "control-tight", cls.root)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def by_stem(self, snapshot):
        return {r["stem"]: r for r in C.load_manifest(snapshot)["requests"]}

    def test_control_set_is_the_campaign_control_case_byte_for_byte(self):
        man = C.load_manifest(self.ctl)
        self.assertEqual(man["set"], "control")
        self.assertEqual(C.verify_snapshot(self.ctl), [])
        camp, reqs = self.by_stem(self.camp), self.by_stem(self.ctl)
        self.assertEqual(sorted(reqs), sorted(f"grid__s_ctrl_a8__ideal__{a}" for a in C.GRID_ANALYSES))
        for stem, r in reqs.items():
            self.assertEqual(len(r["expected_cells"]), 45, stem)
            self.assertEqual(r["sizing"], "s_ctrl_a8")
            for f in ("netlist", "request"):
                self.assertEqual((self.ctl / r[f]).read_bytes(), (self.camp / camp[stem][f]).read_bytes(),
                                 (stem, f))

    def test_probe_set_is_the_control_op_netlist_plus_solver_and_tolerance(self):
        man = C.load_manifest(self.tight)
        self.assertEqual(man["set"], "control-tight")
        self.assertEqual(C.verify_snapshot(self.tight), [])
        self.assertEqual(C.PROBE_ANALYSES, ["op"])  # no `sp` quantity is probed (KLU NFmin, see generator)
        self.assertEqual(list(C.PROBE_LEVELS), ["1e-8", "1e-6"])  # tightest first
        base = (self.ctl / "grid__s_ctrl_a8__ideal__op.spice").read_text().splitlines()
        reqs = self.by_stem(self.tight)
        self.assertEqual(sorted(reqs), sorted(f"probe__s_ctrl_a8__ideal__{s}_r{l}__op"
                                              for s in C.PROBE_SOLVERS for l in C.PROBE_LEVELS))
        ctl_rq = json.loads((self.ctl / "grid__s_ctrl_a8__ideal__op.request.json").read_text())
        for stem, r in reqs.items():
            solver, level = r["solver"], r["probe_level"]
            self.assertTrue(stem.endswith(f"__{solver}_r{level}__op"), stem)
            self.assertEqual((r["kind"], r["analysis"], r["sizing"]), ("probe", "op", "s_ctrl_a8"))
            self.assertEqual(len(r["expected_cells"]), 45, stem)
            lines = C.probe_options(solver, level).splitlines()
            self.assertEqual(lines[-1], C.PROBE_LEVELS[level])
            self.assertIn(f"reltol={level}", lines[-1])
            self.assertEqual(lines[:-1], [".option klu"] if solver == "klu" else [])
            got = (self.tight / r["netlist"]).read_text().splitlines()
            i = got.index(".options gmin=1e-10 tnom=27")
            self.assertEqual(got[i + 1:i + 1 + len(lines)], lines, stem)
            stripped = [ln for ln in got if not ln.startswith("* sg13g2-lna core-envelope campaign bench")
                        and not ln.startswith("* Convergence probe") and ln not in lines]
            self.assertEqual(stripped, base[1:], stem)  # every other line is the control replay's
            rq = json.loads((self.tight / r["request"]).read_text())
            self.assertEqual(rq["netlist"], r["netlist"])
            rq["netlist"] = ctl_rq["netlist"]
            self.assertEqual(rq, ctl_rq, stem)  # same cells, sections, measurements and options

    def test_probe_solver_or_level_is_refused_by_name(self):
        for solver, level in ("klu", "1e-5"), ("umfpack", "1e-8"):
            with self.assertRaises(SystemExit):
                C.probe_options(solver, level)

    def test_unknown_set_is_refused_by_name(self):
        with self.assertRaises(SystemExit) as cm:
            C.generate("p-x", "bogus", self.root)
        self.assertIn("control-tight", str(cm.exception))


class GateVerdict(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.snap = C.generate("g", "gate", Path(self.tmp.name))
        self.cd = Path(self.tmp.name) / "corners"

    def tearDown(self):
        self.tmp.cleanup()

    def verdict(self, **kw):
        syn.write_reports(self.snap, self.cd, **{k: v for k, v in kw.items() if k in ("client", "runner")},
                          override=kw.get("override"))
        return C.verify_gate(self.snap, self.cd, "klt 0.7.0+gabc")

    def test_pass_is_plumbing_only(self):
        v = self.verdict(client="0.7.0", runner="0.7.0")
        self.assertTrue(v["pass"], v["problems"])
        self.assertIn("plumbing only", v["scope"])

    # --- provenance / authorization boundary (issue #158) ---
    # "Live-shaped" fixtures below are SHAPE-ONLY: invented values with the
    # synthetic marker stripped, to exercise the predicate. Never evidence.
    CLIENT = "klt 0.7.0+gabc"

    def _rewrite(self, fn):
        for rep in self.cd.glob("*.report.json"):
            d = json.loads(rep.read_text())
            fn(rep.name, d)
            rep.write_text(json.dumps(d))

    def _live_shaped(self):
        syn.write_reports(self.snap, self.cd)
        self._rewrite(lambda n, d: d.pop("synthetic_fixture"))
        return C.verify_gate(self.snap, self.cd, self.CLIENT)

    def test_synthetic_passes_but_does_not_authorize(self):
        v = self.verdict()
        self.assertTrue(v["pass"], v["problems"])
        self.assertEqual(v["provenance"], "synthetic")
        self.assertIn("provenance", C.authorizes_campaign(v, self.CLIENT))

    def test_mixed_does_not_authorize(self):
        syn.write_reports(self.snap, self.cd)
        first = sorted(self.cd.glob("*.report.json"))[0]
        d = json.loads(first.read_text())
        d.pop("synthetic_fixture")
        first.write_text(json.dumps(d))
        v = C.verify_gate(self.snap, self.cd, self.CLIENT)
        self.assertTrue(v["pass"], v["problems"])
        self.assertEqual(v["provenance"], "mixed")
        self.assertNotEqual(C.authorizes_campaign(v, self.CLIENT), "")

    def test_live_shaped_authorizes(self):
        v = self._live_shaped()
        self.assertTrue(v["pass"], v["problems"])
        self.assertEqual(v["provenance"], "live")
        self.assertEqual(C.authorizes_campaign(v, self.CLIENT), "")
        self.assertNotEqual(C.authorizes_campaign(v, "klt 0.8.0"), "")

    def test_legacy_verdict_refused(self):
        v = self._live_shaped()
        legacy = {k: x for k, x in v.items() if k != "provenance"}
        legacy["schema"] = "core-envelope-gate/1"
        self.assertIn("rerun", C.authorizes_campaign(legacy, self.CLIENT))
        nofield = dict(v)
        del nofield["provenance"]
        self.assertNotEqual(C.authorizes_campaign(nofield, self.CLIENT), "")
        self.assertNotEqual(C.authorizes_campaign([], self.CLIENT), "")

    def test_failed_live_verdict_refused(self):
        v = self._live_shaped()
        v["pass"] = False
        self.assertNotEqual(C.authorizes_campaign(v, self.CLIENT), "")

    def test_check_gate_verdict_cli(self):
        v = self._live_shaped()
        p = Path(self.tmp.name) / "v.json"
        p.write_text(json.dumps(v))
        self.assertEqual(C.main(["check-gate-verdict", str(p), self.CLIENT]), 0)
        v["provenance"] = "synthetic"
        p.write_text(json.dumps(v))
        self.assertEqual(C.main(["check-gate-verdict", str(p), self.CLIENT]), 1)

    def _first_corner(self, fn):
        syn.write_reports(self.snap, self.cd)
        def go(n, d):
            if n.startswith("gate__s_fixi_a80__ideal__op"):
                fn(d)
        self._rewrite(go)
        return C.verify_gate(self.snap, self.cd, self.CLIENT)

    def _kinds(self, v):
        return [p.split(" ")[1] for p in v["problems"]]

    def test_wrong_corner_identity_fails(self):
        # Delegated to LVC.validate_report_cells (issue #528): a corner with
        # another identity is unexpected_cell (malformed_cell when an identity
        # field cannot be parsed) and the wanted cell is then missing.
        for mutate, kind in ((lambda c: c.update(temperature_c=125.0), "unexpected_cell"),
                             (lambda c: c.update(process={"name": "ss"}), "unexpected_cell"),
                             (lambda c: c.update(supply_v={"vdd": 1.62}), "unexpected_cell"),
                             (lambda c: c.pop("temperature_c"), "malformed_cell"),
                             (lambda c: c.pop("supply_v"), "malformed_cell"),
                             (lambda c: c.pop("process"), "unexpected_cell")):
            with self.subTest(kind=kind):
                v = self._first_corner(lambda d: mutate(d["corners"][0]))
                self.assertFalse(v["pass"])
                self.assertEqual(self._kinds(v), [kind, "missing_cell"], v["problems"])
                self.assertEqual(v["problems"][-1], f"{STEM}: missing_cell cell={CELL}")

    def test_duplicate_measurement_fails(self):
        v = self._first_corner(lambda d: d["corners"][0]["measurements"].append(
            dict(d["corners"][0]["measurements"][0])))
        self.assertFalse(v["pass"])
        self.assertEqual(self._kinds(v), ["duplicate_measurement"], v["problems"])

    def test_extra_corner_fails_as_unexpected_cell(self):
        def add_other(d):
            d["corners"].append(dict(d["corners"][0], temperature_c=125.0))
        v = self._first_corner(add_other)
        self.assertFalse(v["pass"])
        self.assertEqual(v["problems"], [f"{STEM}: unexpected_cell cell=typ/125C/1.80V"])

    def test_duplicate_corner_fails_as_duplicate_cell(self):
        v = self._first_corner(lambda d: d["corners"].append(dict(d["corners"][0])))
        self.assertFalse(v["pass"])
        self.assertEqual(v["problems"], [f"{STEM}: duplicate_cell cell={CELL} cell appears more "
                                         "than once; excluded from reduction"])

    def test_empty_corners_fail_as_missing_cell(self):
        v = self._first_corner(lambda d: d.update(corners=[]))
        self.assertFalse(v["pass"])
        self.assertEqual(v["problems"], [f"{STEM}: missing_cell cell={CELL}"])

    def test_non_list_corners_is_a_problem_not_a_crash(self):
        for bad in ({}, None, "x"):
            with self.subTest(corners=bad):
                v = self._first_corner(lambda d: d.update(corners=bad))
                self.assertFalse(v["pass"])
                self.assertEqual(v["problems"], [f"{STEM}: 'corners' is not a list"])

    def test_malformed_measurements_shape_is_malformed_cell(self):
        for bad in (5, "", {}, None, ["x", {"value": 1}], [{"name": 123, "value": 1}]):
            with self.subTest(measurements=bad):
                v = self._first_corner(lambda d: d["corners"][0].update(measurements=bad))
                self.assertFalse(v["pass"])
                self.assertEqual(self._kinds(v), ["malformed_cell", "missing_cell"], v["problems"])

    def test_status_null_and_whitespace_are_ok_like_the_shared_validator(self):
        for st in (None, " OK "):
            with self.subTest(status=st):
                v = self._first_corner(lambda d: d["corners"][0].update(status=st))
                self.assertTrue(v["pass"], v["problems"])

    def test_failed_status_is_failed_cell(self):
        v = self._first_corner(lambda d: d["corners"][0].update(status="error"))
        self.assertFalse(v["pass"])
        self.assertEqual(v["problems"], [f"{STEM}: failed_cell cell={CELL} status='error'"])

    def test_missing_and_non_finite_measurements_are_distinct_kinds(self):
        for mutate, kind in (
                (lambda d: d["corners"][0]["measurements"].pop(0), "missing_measurement"),
                (lambda d: d["corners"][0]["measurements"][0].update(value=None), "missing_measurement"),
                (lambda d: d["corners"][0]["measurements"][0].update(value=float("nan")),
                 "non_finite_value"),
                (lambda d: d["corners"][0]["measurements"][0].update(value="1.0"), "non_finite_value")):
            with self.subTest(kind=kind):
                v = self._first_corner(mutate)
                self.assertFalse(v["pass"])
                self.assertEqual(self._kinds(v), [kind], v["problems"])

    def test_malformed_shapes_fail_without_exception(self):
        cases = [
            lambda d: d.update(corners=["x"]),
            lambda d: d["corners"][0].update(measurements=5),
            lambda d: d["corners"][0].update(measurements=["x", {"value": 1}]),
            lambda d: d.update(environment="x"),
            lambda d: d["corners"][0].update(temperature_c="hot"),
        ]
        for fn in cases:
            with self.subTest():
                v = self._first_corner(fn)
                self.assertFalse(v["pass"])
                self.assertTrue(v["problems"])
        self.cd.joinpath("gate__s_fixi_a80__ideal__op.report.json").write_text("[1]")
        v = C.verify_gate(self.snap, self.cd, self.CLIENT)
        self.assertTrue(any("malformed report" in p for p in v["problems"]))

    def test_runner_client_mismatch_fails(self):
        v = self.verdict(runner="0.6.0")
        self.assertFalse(v["pass"])
        self.assertTrue(any("runner klt" in p for p in v["problems"]))

    def test_non_string_runner_version_is_a_mismatch_not_a_crash(self):
        v = self._first_corner(lambda d: d["environment"]["remote"].update(runner_klt_version=123))
        self.assertFalse(v["pass"])
        self.assertIn(f"{STEM}: runner klt 123 != client klt {self.CLIENT}", v["problems"])

    def test_unparseable_versions_never_match(self):
        syn.write_reports(self.snap, self.cd, runner="garbage")
        v = C.verify_gate(self.snap, self.cd, "no version")
        self.assertFalse(v["pass"])
        self.assertIn(f"{STEM}: runner klt garbage != client klt no version", v["problems"])
        self.assertTrue(C.versions_match("klt 0.7.0+gabc", "0.7.0"))
        self.assertFalse(C.versions_match("garbage", "garbage"))
        self.assertFalse(C.versions_match(123, "0.7.0"))

    def test_jobs_summary_carries_image_keys(self):
        syn.write_reports(self.snap, self.cd)
        self._rewrite(lambda n, d: d["environment"]["remote"].update(runner_image="img@sha:1"))
        j = C.verify_gate(self.snap, self.cd, self.CLIENT)["jobs"][STEM]
        self.assertEqual({k: j[k] for k in ("job_id", "instance_type", "runner_klt_version", "state")},
                         {"job_id": "SYNTHETIC", "instance_type": "none", "runner_klt_version": "0.7.0",
                          "state": "done"})
        self.assertEqual(j["runner_image"], "img@sha:1")

    def test_load_report_envelope_contract(self):
        rep = self.cd / "x.report.json"
        self.cd.mkdir(parents=True, exist_ok=True)
        env = C.load_report_envelope(rep)
        self.assertEqual((env["error"], env["detail"], env["corners"]), ("no_report", "", None))
        rep.write_text("{not json")
        env = C.load_report_envelope(rep)
        self.assertEqual(env["error"], "unreadable_report")
        self.assertIn("Expecting", env["detail"])
        for bad in ("[1]", "null", "3"):
            with self.subTest(doc=bad):
                rep.write_text(bad)
                env = C.load_report_envelope(rep)
                self.assertEqual((env["error"], env["detail"]),
                                 ("malformed_report", f"top level is {type(json.loads(bad)).__name__}"))
        empty_job = {"job_id": None, "instance_type": None, "runner_klt_version": None, "state": None}
        doc = {"synthetic_fixture": "", "corners": {}, "environment": {"remote": "bad"}}
        rep.write_text(json.dumps(doc))
        env = C.load_report_envelope(rep)
        self.assertEqual((env["error"], env["synthetic"], env["corners"]), (None, True, None))
        self.assertEqual((env["remote"], env["job"], env["malformed"]), ({}, empty_job, "remote"))
        doc.update(synthetic_fixture=False, corners=[], environment={"remote": {"job_id": "j", "image_id": "img"}})
        rep.write_text(json.dumps(doc))
        env = C.load_report_envelope(rep)
        self.assertEqual((env["synthetic"], env["corners"], env["malformed"]), (False, [], ""))
        self.assertEqual(env["remote"], {"job_id": "j", "image_id": "img"})
        self.assertEqual(env["job"], dict(empty_job, job_id="j"))
        doc["environment"] = "x"
        rep.write_text(json.dumps(doc))
        self.assertEqual(C.load_report_envelope(rep)["malformed"], "environment")

    def test_nonfinite_fails(self):
        def ov(stem, case, an, cell, vals):
            if an == "noise":
                vals["nf290_db_worst"] = float("nan")
        v = self.verdict(override=ov)
        self.assertFalse(v["pass"])

    def test_missing_report_and_not_batch(self):
        syn.write_reports(self.snap, self.cd)
        (self.cd / "gate__s_fixi_a80__ideal__op.report.json").unlink()
        rep = self.cd / "gate__s_fixi_a80__ideal__noise.report.json"
        d = json.loads(rep.read_text())
        d["environment"] = {}
        rep.write_text(json.dumps(d))
        v = C.verify_gate(self.snap, self.cd, "0.7.0")
        self.assertFalse(v["pass"])
        self.assertTrue(any("no report" in p for p in v["problems"]))
        self.assertTrue(any("not a batch run" in p for p in v["problems"]))

    def test_client_floor(self):
        C.check_client_floor("klt 0.7.0+gabc")
        C.check_client_floor("0.9.1")
        with self.assertRaises(SystemExit):
            C.check_client_floor("klt 0.5.0")
        with self.assertRaises(SystemExit):
            C.check_client_floor("no version")


if __name__ == "__main__":
    unittest.main()
