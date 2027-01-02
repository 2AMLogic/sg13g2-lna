"""Unit tests for mc_campaign.py (issue #90): request generation and the
fleet-report reducer.

Stdlib only, headless, no ngspice, no PDK, no klt, no network. Reports are
synthesized inline (they are fixtures, never evidence) and written to temp
dirs; nothing writes under sim/. Historical replay tests use the archived
reports and validation record for 20261105-080636-5383b49.

Run from the repo root:

    python3 -I -m unittest discover -s sim/lna-bias-pvt/tests
"""
import builtins
import contextlib
import gzip
import importlib.util
import io
import json
import math
import random
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

HERE = Path(__file__).resolve().parent
BIAS = HERE.parent

_spec = importlib.util.spec_from_file_location("mc_campaign", BIAS / "mc_campaign.py")
mc = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(mc)


def sample_values(rng, mismatch=True):
    if mismatch:
        a = {k: (1 + 0.1 * rng.gauss(0, 1)) for k in
             ("q1_area", "q2_area", "q3_area", "qa_area", "qb_area", "qc_area")}
        d = {k: 0.002 * rng.gauss(0, 1) for k in
             ("mnp1_delvto", "mnp2_delvto", "mis_delvto", "mref_delvto")}
    else:
        a = {k: 1.0 for k in ("q1_area", "q2_area", "q3_area", "qa_area", "qb_area", "qc_area")}
        d = {k: 0.0 for k in ("mnp1_delvto", "mnp2_delvto", "mis_delvto", "mref_delvto")}
    ic1 = 0.0039403 * a["q1_area"] / a["q3_area"]
    idd = ic1 + 0.000774
    dv = d["mis_delvto"]
    v = {"ic1": ic1, "ic2": ic1 * 0.998, "ic3": 0.000506174 * (1 + dv), "ib1": ic1 / 725.6,
         "vb1": 0.843494 + dv, "vbref": 0.845286 + dv, "vdd_node": 1.8, "idd": idd,
         "pdc": 1.8 * idd}
    v.update(a)
    v.update(d)
    return v


BENCH_SHA = mc.sha256_bytes(mc.bench_netlist().encode())


def report(n, mismatch=True, seed=1, job="klt-sim-x", state="done", mutate=None):
    rng = random.Random(seed)
    process = "typ_mismatch" if mismatch else "typ"
    corners = []
    for i in range(n):
        vals = sample_values(rng, mismatch)
        corners.append({
            "corner_id": f"{process}/1.800V/27C/mc{i}", "status": "pass",
            "process": process, "supply_v": {"vdd": 1.8}, "temperature_c": 27,
            "monte_carlo": {"sample_index": i, "seed": 1000 + i, "process_seed": 1,
                            "mismatch_seed": 2000 + i},
            "measurements": [{"name": k, "value": vals[k]} for k in mc.ALL_MEAS],
            "diagnostics": []})
    rep = {"schema_version": 3, "status": "pass", "corners": corners,
           "environment": {"engine_version": "ngspice-46", "netlist_sha256": BENCH_SHA,
                           "corner_section_libs": [{"name": "cornerHBT.lib"},
                                                   {"name": "cornerMOShv.lib"}],
                           "monte_carlo": {"n": n, "seed": mc.SEED, "vary": "mismatch"},
                           "remote": {"provider": "aws-batch-fleet", "job_id": job,
                                      "state": state, "runner_klt_version": "0.7.0",
                                      "client_klt_version": "0.7.0",
                                      "runner_compatibility": "match"}}}
    if mutate:
        mutate(rep)
    return rep


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.snap = mc.generate("t", self.tmp / "snap")
        # Stand-in for `validate` output: digest of the fixture's 1000+i seed sequence.
        (self.snap / "request-validation.json").write_text(json.dumps({
            "problems": [], "requests": {
                stem: {"rndseed_sha256": mc.sha256_bytes(
                    ",".join(str(1000 + i) for i in range(r["n"])).encode())}
                for stem, r in mc.load_manifest(self.snap)["requests"].items()}}))
        self.corners = self.tmp / "corners"
        self.corners.mkdir()
        self.out = self.tmp / "out"

    def write(self, run, rep):
        (self.corners / f"{run}.report.json").write_text(json.dumps(rep))

    def write_all(self, main=None, replay=None, neg=None):
        self.write("mc_mismatch", main or report(mc.N_MAIN))
        self.write("mc_mismatch_replay", replay or report(mc.N_MAIN, job="klt-sim-y"))
        self.write("negctl_nominal", neg or report(mc.N_NEGCTL, mismatch=False, job="klt-sim-z"))

    def reduce(self):
        rc = mc.reduce(self.snap, self.corners, self.out, "t")
        return rc, json.loads((self.out / "t-mc-summary.json").read_text())


@contextlib.contextmanager
def trace_read_opens():
    """Record resolved paths of every read-mode open() / Path.open() call."""
    real_open = io.open
    opened = []

    def wrapped(file, mode="r", *args, **kwargs):
        if "r" in mode and not isinstance(file, int):
            opened.append(Path(file).resolve())
        return real_open(file, mode, *args, **kwargs)

    with mock.patch.object(builtins, "open", wrapped), mock.patch.object(io, "open", wrapped):
        yield opened


class TestGen(Base):
    def test_requests(self):
        m = mc.load_manifest(self.snap)
        self.assertEqual(m["requests"]["mc_mismatch"]["n"], 200)
        r = json.loads((self.snap / "mc_mismatch.request.json").read_text())
        self.assertEqual(r["monte_carlo"]["seed"], 68001)
        self.assertEqual(r["backend"], "batch")
        self.assertTrue(r["options"]["stage_model_inputs"])
        secs = [s["section"] for s in r["corners"]["process"][0]["sections"]]
        self.assertEqual(secs, ["hbt_typ_mismatch", "mos_tt_mismatch"])
        n = json.loads((self.snap / "negctl_nominal.request.json").read_text())
        self.assertEqual([s["section"] for s in n["corners"]["process"][0]["sections"]],
                         ["hbt_typ", "mos_tt"])
        self.assertEqual(r["corners"]["supply_v"], {"vdd": [1.8]})
        self.assertEqual(r["corners"]["temperature_c"], [27])

    def test_bench_is_full_dut(self):
        b = (self.snap / "bench_mc.spice").read_text()
        self.assertIn(".subckt lna vdd vss rfin rfout", b)
        self.assertIn("\nVdd vdd 0 dc 1.8\n", b)
        self.assertIn("Xdut vdd vss rfin rfout lna", b)
        self.assertNotIn("\n.end\n", b)
        for line in mc.DESIGN_NETLIST.read_text().splitlines():
            if line and not line.startswith("*") and line != ".end":
                self.assertIn(line, b)
        pdc = [m for m in mc.measurements() if m["name"] == "pdc"][0]
        self.assertEqual(pdc["expr"], "v(vdd)*(-i(vdd))")

    def test_manifest_names_the_file_it_hashed(self):
        m = mc.load_manifest(self.snap)
        self.assertEqual(m["design_netlist"], "sim/pre-match-dut/lna.pre27.spice")
        self.assertEqual(mc.sha256_file(mc.REPO / m["design_netlist"]), m["design_netlist_sha256"])
        self.assertIn(f"* DUT: {m['design_netlist']} sha256 {m['design_netlist_sha256']}, inlined\n",
                      (self.snap / m["bench"]).read_text())

    def test_bench_hashes_the_supplied_dut_text(self):
        text = mc.DESIGN_NETLIST.read_text() + "* cached DUT revision\n"
        with trace_read_opens() as reads:
            bench = mc.bench_netlist(mc.DESIGN_NETLIST, text=text)
        self.assertIn("* cached DUT revision\n", bench)
        self.assertIn(f" sha256 {mc.sha256_bytes(text.encode())}, inlined\n", bench)
        self.assertEqual(reads, [])
        with self.assertRaisesRegex(ValueError, "netlist_sha"):
            mc.bench_netlist(text=text, netlist_sha=mc.sha256_file(mc.DESIGN_NETLIST))

    def test_labels_follow_the_selected_netlist(self):
        # A different input (outside the repo, so named by absolute path) gets
        # its own label and digest in both the manifest and the bench header.
        alt = self.tmp / "alt" / "lna.spice"
        alt.parent.mkdir()
        alt.write_text(mc.DESIGN_NETLIST.read_text() + "* alternate input\n")
        snap = mc.generate("alt", self.tmp / "snap-alt", netlist_path=alt)
        m = mc.load_manifest(snap)
        named = Path(m["design_netlist"])
        named = named if named.is_absolute() else mc.REPO / named
        self.assertEqual(named, alt.resolve())
        self.assertEqual(mc.sha256_file(named), m["design_netlist_sha256"])
        self.assertNotEqual(m["design_netlist_sha256"], mc.sha256_file(mc.DESIGN_NETLIST))
        self.assertIn(f"* DUT: {m['design_netlist']} sha256 {m['design_netlist_sha256']}, inlined\n",
                      (snap / m["bench"]).read_text())
        # Inside the repo the label is the repo-relative POSIX path.
        self.assertEqual(mc.design_netlist_label(mc.REPO / "design" / "netlist" / "lna.spice"),
                         "design/netlist/lna.spice")

    def test_append_only_and_hash_drift(self):
        with self.assertRaises(SystemExit):
            mc.generate("t", self.tmp / "snap")
        self.assertEqual(mc.verify_snapshot(self.snap), [])
        p = self.snap / "mc_mismatch.request.json"
        p.write_text(p.read_text() + " ")
        self.assertTrue(mc.verify_snapshot(self.snap))

    def test_generate_reads_each_input_once(self):
        with trace_read_opens() as reads:
            mc.generate("single-pass", self.tmp / "snap-once")
        expected = {
            mc.DESIGN_NETLIST.resolve(),
            mc.PDK_JSON.resolve(),
            Path(mc.__file__).resolve(),
        }
        self.assertEqual(len(reads), 3, reads)
        self.assertEqual(set(reads), expected)


#: Attributes of `klayout_tools.sim` that `validate()` may touch, bounded to one
#: klt release line so that any other access raises AttributeError as it would on
#: the real module (a bare Mock would auto-create it). The lists differ only where
#: the releases do: 0.9.2 exposes the corner expander as `_expand_corners` and
#: re-exports `_validate_expr_names_unique`; 0.9.3+ promotes the expander to public
#: `expand_corners` and drops both private names.
KSIM_COMMON = ("SimError", "validate_request_shape", "_validate_monte_carlo_spec",
               "_validate_mc_statistics_spec", "_validate_measurement_forms",
               "_validate_ngspice_init", "_expand_monte_carlo")
KSIM_092 = KSIM_COMMON + ("_expand_corners", "_validate_expr_names_unique")
KSIM_093 = KSIM_COMMON + ("expand_corners",)


class TestValidate(Base):
    def use_ksim(self, names):
        """Patch in `klayout_tools.sim` exposing exactly `names`, with stand-ins
        for KLT's seed expansion that need no PDK, netlist or simulator."""
        ksim = mock.Mock(spec=names)
        ksim.SimError = RuntimeError

        def expand(corners, exclude):
            return [SimpleNamespace(
                process_sections=[s["section"] for s in corners["process"][0]["sections"]])]

        expander = "expand_corners" if "expand_corners" in names else "_expand_corners"
        ksim._validate_monte_carlo_spec.side_effect = (
            lambda spec: (spec["n"], spec["seed"], spec["vary"]))
        getattr(ksim, expander).side_effect = expand
        ksim._expand_monte_carlo.side_effect = lambda points, spec: (
            [SimpleNamespace(mc_seed={"rndseed": i}) for i in range(spec["n"])], {})
        modules = mock.patch.dict(sys.modules, {
            "klayout_tools": SimpleNamespace(sim=ksim, __version__="fixture")})
        modules.start()
        self.addCleanup(modules.stop)
        self.ksim = ksim

    def setUp(self):
        super().setUp()
        self.use_ksim(KSIM_093)

    def test_validate_reads_each_snapshot_file_once(self):
        with trace_read_opens() as reads:
            result = mc.validate(self.snap)
        self.assertEqual(result["problems"], [])
        self.assertEqual(set(result["requests"]), set(mc.REQUESTS))
        self.assertCountEqual(reads, [self.snap / name for name in (
            "campaign-manifest.json", "bench_mc.spice",
            "mc_mismatch.request.json", "negctl_nominal.request.json")])

    def test_validate_prefers_public_expand_corners_on_klt_093(self):
        result = mc.validate(self.snap)
        self.assertEqual(result["problems"], [])
        self.assertEqual(set(result["requests"]), set(mc.REQUESTS))
        self.assertEqual(self.ksim.expand_corners.call_count, len(mc.REQUESTS))

    def test_validate_falls_back_to_private_expand_corners_on_klt_092(self):
        self.use_ksim(KSIM_092)
        result = mc.validate(self.snap)
        self.assertEqual(result["problems"], [])
        self.assertEqual(set(result["requests"]), set(mc.REQUESTS))
        self.assertEqual(self.ksim._expand_corners.call_count, len(mc.REQUESTS))
        self.ksim._validate_expr_names_unique.assert_not_called()

    def test_validate_cli_records_bad_request_and_checks_its_sibling(self):
        path = self.snap / "mc_mismatch.request.json"
        path.unlink()
        for data, problem in ((None, "missing request"), (b"{", "unreadable request JSON"),
                              (b"\xff", "unreadable request JSON")):
            with self.subTest(problem=problem, data=data):
                if data is not None:
                    path.write_bytes(data)
                output = self.tmp / "validation.json"
                with contextlib.redirect_stderr(io.StringIO()):
                    rc = mc.main(["validate", "--snapshot-dir", str(self.snap), "--out", str(output)])
                result = json.loads(output.read_text())
                self.assertEqual(rc, 2)
                self.assertTrue(any(f"mc_mismatch: {problem}" in p for p in result["problems"]))
                self.assertEqual(set(result["requests"]), {"negctl_nominal"})

    def test_klt_validation_error_is_a_per_request_problem(self):
        self.ksim._validate_measurement_forms.side_effect = [self.ksim.SimError("bad measurement"), None]
        result = mc.validate(self.snap)
        self.assertIn("mc_mismatch: bad measurement", result["problems"])
        self.assertEqual(set(result["requests"]), {"negctl_nominal"})


class TestReduce(Base):
    def test_good_campaign(self):
        self.write_all()
        rc, s = self.reduce()
        self.assertEqual(rc, 0)
        self.assertTrue(s["complete"], s["problems"])
        self.assertTrue(s["replay"]["pass"])
        self.assertTrue(s["negative_control"]["pass"])
        self.assertTrue(s["variation"]["pass"], s["variation"])
        self.assertTrue(s["controls_pass"])
        self.assertEqual(s["variation"]["zero_spread_quantities"], ["vdd_node"])
        csv_text = (self.out / "t-mc-samples.csv").read_text().splitlines()
        self.assertEqual(len(csv_text), 1 + mc.N_MAIN)

    def test_summary_names_the_manifest_input(self):
        self.write_all()
        rc, s = self.reduce()
        self.assertEqual(rc, 0)
        m = mc.load_manifest(self.snap)
        self.assertEqual(s["design_netlist"], m["design_netlist"])
        self.assertEqual(s["design_netlist_sha256"], m["design_netlist_sha256"])
        self.assertIn(f"- DUT `{m['design_netlist']}` sha256 `{m['design_netlist_sha256']}`; bench "
                      f"sha256 `{m['bench_sha256']}`", (self.out / "t-mc-summary.md").read_text())

    def test_missing_samples_stay_visible(self):
        def drop(rep):
            del rep["corners"][5]
        self.write_all(main=report(mc.N_MAIN, mutate=drop))
        rc, s = self.reduce()
        self.assertEqual(rc, 0)  # structurally a fleet report; the gap is a counted failure
        main = s["runs"]["mc_mismatch"]["summary"]
        self.assertEqual(main["failures"].get("missing"), 1)
        self.assertEqual(main["samples_ok"], mc.N_MAIN - 1)
        self.assertFalse(s["replay"]["pass"])
        row = (self.out / "t-mc-samples.csv").read_text().splitlines()[6]
        self.assertIn("missing", row)

    def test_nonfinite_and_nonconvergence(self):
        def bad(rep):
            rep["corners"][3]["measurements"][0]["value"] = float("nan")
            rep["corners"][4]["status"] = "error"
            rep["corners"][4]["diagnostics"] = [{"code": "nonconvergence", "severity": "error"}]
            rep["corners"][7]["measurements"][7]["value"] = None
        self.write_all(main=report(mc.N_MAIN, mutate=bad))
        rc, s = self.reduce()
        main = s["runs"]["mc_mismatch"]["summary"]
        self.assertEqual(main["failures"]["failed_nonfinite_ic1"], 1)
        self.assertEqual(main["failures"]["failed_error"], 1)
        self.assertEqual(main["failures"]["failed_missing_idd"], 1)
        self.assertEqual(main["diagnostic_counts"], {"nonconvergence": 1})
        self.assertEqual(main["excluded_value_counts"]["ic1"]["n_nonfinite"], 1)
        self.assertEqual(main["excluded_value_counts"]["idd"]["n_missing"], 1)
        self.assertEqual(main["stats"]["ic1"]["n_nonfinite"], 0)
        self.assertEqual(main["stats"]["ic1"]["n_finite"], mc.N_MAIN - 3)
        self.assertEqual(main["samples_ok"], mc.N_MAIN - 3)
        # allow_nan=False: the summary is strict JSON even with NaN inputs
        json.loads((self.out / "t-mc-summary.json").read_text())

    def test_threshold_equality(self):
        def edge(rep):
            m = {x["name"]: x for x in rep["corners"][0]["measurements"]}
            m["ic1"]["value"] = mc.I_C1_BAR_A        # equal: not an exceedance
            m["pdc"]["value"] = mc.P_DC_BAR_W        # equal: counts (bar is strict <)
            m = {x["name"]: x for x in rep["corners"][1]["measurements"]}
            m["ic1"]["value"] = mc.I_C1_BAR_A * 1.0001
            m["pdc"]["value"] = 0.001
        self.write_all(main=report(mc.N_MAIN, mutate=edge))
        _, s = self.reduce()
        main = s["runs"]["mc_mismatch"]["summary"]
        self.assertEqual(main["count_ic1_eq_bar"], 1)
        self.assertEqual(main["count_pdc_eq_bar"], 1)
        ic1 = [r for r in self._rows() if r["sample_index"] in ("0", "1")]
        self.assertEqual(ic1[0]["ic1_gt_4p5mA"], "0")
        self.assertEqual(ic1[0]["pdc_ge_10mW"], "1")
        self.assertEqual(ic1[1]["ic1_gt_4p5mA"], "1")

    def _rows(self):
        import csv
        with open(self.out / "t-mc-samples.csv") as f:
            return list(csv.DictReader(f))

    def test_zero_spread_main_is_not_variation(self):
        self.write_all(main=report(mc.N_MAIN, mismatch=False),
                       replay=report(mc.N_MAIN, mismatch=False, job="y"))
        _, s = self.reduce()
        self.assertFalse(s["variation"]["all_sampled_params_vary"])
        self.assertFalse(s["variation"]["pass"])
        self.assertFalse(s["controls_pass"])
        self.assertEqual(s["runs"]["mc_mismatch"]["summary"]["stats"]["ic1"]["stdev"], 0.0)

    def test_unexplained_zero_spread_fails_variation(self):
        def freeze(rep):
            for c in rep["corners"]:
                for m in c["measurements"]:
                    if m["name"] == "ic3":
                        m["value"] = 5e-4
        self.write_all(main=report(mc.N_MAIN, mutate=freeze),
                       replay=report(mc.N_MAIN, job="y", mutate=freeze))
        _, s = self.reduce()
        self.assertIn("ic3", s["variation"]["zero_spread_quantities"])
        self.assertTrue(s["variation"]["zero_spread_explanations"]["ic3"].startswith("UNEXPLAINED"))
        self.assertFalse(s["variation"]["pass"])

    def test_negative_control_that_varies_fails(self):
        def nominal_id(rep):
            for c in rep["corners"]:
                c["process"] = "typ"
                c["corner_id"] = c["corner_id"].replace("typ_mismatch", "typ")
        self.write_all(neg=report(mc.N_NEGCTL, mismatch=True, job="z", mutate=nominal_id))
        _, s = self.reduce()
        self.assertFalse(s["negative_control"]["pass"])
        self.assertFalse(s["controls_pass"])

    def test_negative_control_disagreeing_with_reference_fails(self):
        def shift(rep):
            for c in rep["corners"]:
                for m in c["measurements"]:
                    if m["name"] in ("ic1", "idd"):
                        m["value"] *= 1.01
                    elif m["name"] == "pdc":
                        m["value"] = 1.8 * next(x["value"] for x in c["measurements"]
                                                if x["name"] == "idd")
        self.write_all(neg=report(mc.N_NEGCTL, mismatch=False, job="z", mutate=shift))
        _, s = self.reduce()
        nc = s["negative_control"]
        self.assertTrue(nc["collapsed"])
        self.assertFalse(nc["deterministic_reference"]["agrees"])
        self.assertFalse(nc["pass"])
        self.assertFalse(s["controls_pass"])

    def test_replay_divergence_fails(self):
        self.write_all(replay=report(mc.N_MAIN, seed=2, job="y"))
        _, s = self.reduce()
        self.assertFalse(s["replay"]["pass"])
        self.assertGreater(s["replay"]["n_mismatches"], 0)

    def test_errored_sample_with_finite_values_is_excluded_from_stats(self):
        def err(rep):
            rep["corners"][1]["status"] = "error"
            for m in rep["corners"][1]["measurements"]:
                if m["name"] == "ic1":
                    m["value"] = 1.0
        self.write_all(main=report(mc.N_MAIN, mutate=err))
        _, s = self.reduce()
        main = s["runs"]["mc_mismatch"]["summary"]
        self.assertEqual(main["failures"], {"failed_error": 1})
        self.assertEqual(main["samples_ok"], mc.N_MAIN - 1)
        self.assertEqual(main["stats"]["ic1"]["n_finite"], mc.N_MAIN - 1)
        self.assertLess(main["stats"]["ic1"]["max"], 1.0)
        self.assertEqual(main["excluded_value_counts"]["ic1"]["n_finite"], 1)

    def test_limit_fail_with_valid_values_stays_usable(self):
        def lim(rep):
            rep["corners"][2]["status"] = "fail"
        self.write_all(main=report(mc.N_MAIN, mutate=lim))
        _, s = self.reduce()
        main = s["runs"]["mc_mismatch"]["summary"]
        self.assertEqual(main["samples_ok"], mc.N_MAIN)
        self.assertEqual(main["stats"]["ic1"]["n_finite"], mc.N_MAIN)

    def _seed_case(self, mutate, needle):
        self.write_all(replay=report(mc.N_MAIN, job="y", mutate=mutate),
                       main=report(mc.N_MAIN, mutate=mutate))
        rc, s = self.reduce()
        self.assertEqual(rc, 2)
        self.assertFalse(s["complete"])
        self.assertFalse(s["controls_pass"])
        self.assertTrue(any(needle in p for p in s["problems"]), s["problems"])

    def test_missing_seeds_rejected_even_if_replay_agrees(self):
        def drop(rep):
            for c in rep["corners"]:
                del c["monte_carlo"]["seed"]
        self._seed_case(drop, "missing or non-integer monte_carlo.seed")

    def test_repeated_seeds_rejected(self):
        def rep(r):
            for c in r["corners"]:
                c["monte_carlo"]["seed"] = 1000
        self._seed_case(rep, "repeated monte_carlo.seed")

    def test_wrong_seed_sequence_rejected_even_if_replay_agrees(self):
        def shift(rep):
            for c in rep["corners"]:
                c["monte_carlo"]["seed"] += 7
        self._seed_case(shift, "seed sequence sha256")

    def test_permuted_seed_sequence_rejected(self):
        def swap(rep):
            a, b = rep["corners"][0]["monte_carlo"], rep["corners"][1]["monte_carlo"]
            a["seed"], b["seed"] = b["seed"], a["seed"]
        self._seed_case(swap, "seed sequence sha256")

    def _gap_case(self, mutate):
        self.write_all(replay=report(mc.N_MAIN, job="y", mutate=mutate),
                       main=report(mc.N_MAIN, mutate=mutate))
        rc, s = self.reduce()
        self.assertFalse(s["seed_sequences_verified"])
        self.assertFalse(s["runs"]["mc_mismatch"]["seed_sequence_verified"])
        self.assertFalse(s["controls_pass"])
        return rc, s

    def test_matching_gap_with_wrong_seeds_cannot_pass_controls(self):
        def gap_wrong(rep):
            del rep["corners"][3]
            for c in rep["corners"]:
                c["monte_carlo"]["seed"] += 7
        self._gap_case(gap_wrong)

    def test_matching_gap_with_correct_seeds_cannot_pass_controls(self):
        def gap(rep):
            del rep["corners"][3]
        rc, s = self._gap_case(gap)
        self.assertEqual(rc, 0)  # gap stays a counted failure; only the controls verdict fails

    def test_missing_validation_record_rejected(self):
        self.write_all()
        (self.snap / "request-validation.json").unlink()
        rc, s = self.reduce()
        self.assertEqual(rc, 2)
        self.assertTrue(any("request-validation.json unusable" in p for p in s["problems"]))

    def test_null_corners_fails_cleanly(self):
        self.write_all()
        self.write("mc_mismatch", {"schema_version": 3, "corners": None})
        rc, s = self.reduce()
        self.assertEqual(rc, 2)
        self.assertFalse(s["complete"])
        self.assertTrue(any("no corners[]" in p for p in s["problems"]))
        self.assertTrue((self.out / "t-mc-summary.md").is_file())

    def test_non_object_corner_and_fields_fail_cleanly(self):
        for bad, needle in (
                (lambda r: r["corners"].__setitem__(3, "x"), "corners[3] is not an object"),
                (lambda r: r["corners"][2].__setitem__("monte_carlo", "s"), "monte_carlo is not an object"),
                (lambda r: r.__setitem__("environment", []), "environment is not an object"),
                (lambda r: r["environment"].__setitem__("remote", "r"), "environment.remote")):
            with self.subTest(needle=needle):
                self.write_all(main=report(mc.N_MAIN, mutate=bad))
                rc, s = self.reduce()
                self.assertEqual(rc, 2)
                self.assertFalse(s["complete"])
                self.assertTrue(any(needle in p for p in s["problems"]), s["problems"])

    def test_wrong_dut_hash_is_rejected(self):
        def bad(rep):
            rep["environment"]["netlist_sha256"] = "0" * 64
        self.write_all(main=report(mc.N_MAIN, mutate=bad))
        rc, s = self.reduce()
        self.assertEqual(rc, 2)
        self.assertFalse(s["complete"])
        self.assertTrue(any("netlist_sha256" in p for p in s["problems"]))

    def test_wrong_corner_identity_is_rejected(self):
        def bad(rep):
            for i, c in enumerate(rep["corners"]):
                c["corner_id"] = f"wrong_process/1.200V/125C/mc{i}"
                c["process"], c["supply_v"], c["temperature_c"] = "wrong_process", {"vdd": 1.2}, 125
        self.write_all(main=report(mc.N_MAIN, mutate=bad))
        rc, s = self.reduce()
        self.assertEqual(rc, 2)
        self.assertFalse(s["controls_pass"])
        self.assertTrue(any("process 'wrong_process'" in p for p in s["problems"]))
        self.assertTrue(any("temperature_c 125" in p for p in s["problems"]))

    def test_missing_provenance_and_wrong_section_libs_rejected(self):
        def bad(rep):
            del rep["corners"][0]["process"]
            rep["environment"]["corner_section_libs"] = [{"name": "cornerHBT.lib"}]
        self.write_all(main=report(mc.N_MAIN, mutate=bad))
        rc, s = self.reduce()
        self.assertEqual(rc, 2)
        self.assertTrue(any("missing process" in p for p in s["problems"]))
        self.assertTrue(any("corner_section_libs" in p for p in s["problems"]))

    def test_not_fleet_evidence(self):
        def local(rep):
            del rep["environment"]["remote"]
        self.write_all(main=report(mc.N_MAIN, mutate=local))
        rc, s = self.reduce()
        self.assertEqual(rc, 2)
        self.assertFalse(s["complete"])

    def test_failed_job_and_missing_report(self):
        self.write("mc_mismatch", report(mc.N_MAIN, state="failed"))
        rc, s = self.reduce()
        self.assertEqual(rc, 2)
        self.assertTrue(any("state 'failed'" in p for p in s["problems"]))
        self.assertTrue(any("missing_report" in p for p in s["problems"]))

    def test_failed_state_with_bar_exceeded_exit_is_accepted(self):
        def bar(rep):
            rep["environment"]["remote"]["exit_code"] = "3"
        self.write_all(main=report(mc.N_MAIN, state="failed", mutate=bar))
        rc, s = self.reduce()
        self.assertFalse(any("fleet job state" in p for p in s["problems"]))

    def test_failed_state_with_other_exit_is_rejected(self):
        def bad(rep):
            rep["environment"]["remote"]["exit_code"] = "1"
        self.write_all(main=report(mc.N_MAIN, state="failed", mutate=bad))
        rc, s = self.reduce()
        self.assertTrue(any("fleet job state" in p for p in s["problems"]))

    def test_error_envelope(self):
        self.write_all()
        self.write("negctl_nominal", {"schema_version": 1, "error": {"command": "sim", "message": "boom"}})
        rc, s = self.reduce()
        self.assertEqual(rc, 2)
        self.assertTrue(any("boom" in p for p in s["problems"]))

    def test_reduce_reads_each_snapshot_and_report_file_once(self):
        self.write_all()
        with trace_read_opens() as reads:
            rc = mc.reduce(self.snap, self.corners, self.out, "t")
        self.assertEqual(rc, 0)
        expected = {
            (self.snap / "campaign-manifest.json").resolve(),
            (self.snap / "bench_mc.spice").resolve(),
            (self.snap / "mc_mismatch.request.json").resolve(),
            (self.snap / "negctl_nominal.request.json").resolve(),
            (self.snap / "request-validation.json").resolve(),
            (self.corners / "mc_mismatch.report.json").resolve(),
            (self.corners / "mc_mismatch_replay.report.json").resolve(),
            (self.corners / "negctl_nominal.report.json").resolve(),
        }
        self.assertEqual(len(reads), 8, reads)
        self.assertEqual(set(reads), expected)

    def test_missing_bench_fails_cleanly(self):
        self.write_all()
        (self.snap / "bench_mc.spice").unlink()
        probs = mc.verify_snapshot(self.snap)
        self.assertTrue(any("missing bench netlist" in p for p in probs), probs)
        rc, s = self.reduce()
        self.assertEqual(rc, 2)
        self.assertFalse(s["complete"])
        self.assertTrue(any("missing bench netlist" in p for p in s["problems"]), s["problems"])
        self.assertTrue((self.out / "t-mc-summary.json").is_file())
        self.assertTrue((self.out / "t-mc-summary.md").is_file())

    def test_missing_request_fails_cleanly(self):
        self.write_all()
        (self.snap / "mc_mismatch.request.json").unlink()
        probs = mc.verify_snapshot(self.snap)
        self.assertTrue(any("mc_mismatch: missing request" in p for p in probs), probs)
        rc, s = self.reduce()
        self.assertEqual(rc, 2)
        self.assertFalse(s["complete"])
        self.assertTrue(any("mc_mismatch: missing request" in p for p in s["problems"]), s["problems"])
        self.assertTrue((self.out / "t-mc-summary.json").is_file())
        self.assertTrue((self.out / "t-mc-summary.md").is_file())

    def test_non_json_request_fails_cleanly(self):
        self.write_all()
        (self.snap / "mc_mismatch.request.json").write_text("{not valid json")
        probs = mc.verify_snapshot(self.snap)
        self.assertTrue(any("mc_mismatch: request hash drift" in p for p in probs), probs)
        self.assertTrue(any("mc_mismatch: unreadable request JSON" in p for p in probs), probs)
        rc, s = self.reduce()
        self.assertEqual(rc, 2)
        self.assertFalse(s["complete"])
        self.assertTrue(any("mc_mismatch: unreadable request JSON" in p for p in s["problems"]),
                        s["problems"])
        self.assertTrue((self.out / "t-mc-summary.json").is_file())
        self.assertTrue((self.out / "t-mc-summary.md").is_file())

    def test_malformed_request_corners_fails_cleanly(self):
        self.write_all()
        (self.snap / "mc_mismatch.request.json").write_text(json.dumps({"corners": {"process": []}}))
        probs = mc.verify_snapshot(self.snap)
        self.assertTrue(any("mc_mismatch: malformed request corners" in p for p in probs), probs)
        rc, s = self.reduce()
        self.assertEqual(rc, 2)
        self.assertFalse(s["complete"])
        self.assertTrue(any("mc_mismatch: malformed request corners" in p for p in s["problems"]),
                        s["problems"])
        self.assertTrue((self.out / "t-mc-summary.json").is_file())
        self.assertTrue((self.out / "t-mc-summary.md").is_file())

    def test_multi_corner_request_cannot_complete_single_corner_reports(self):
        self.write_all()
        path = self.snap / "mc_mismatch.request.json"
        original = path.read_bytes()
        manifest = mc.load_manifest(self.snap)
        for axis in ("process", "supply_v", "temperature_c", "params"):
            with self.subTest(axis=axis):
                req = json.loads(original)
                corners = req["corners"]
                if axis == "process":
                    corners[axis].append(dict(corners[axis][0], name="second"))
                elif axis == "supply_v":
                    corners[axis]["vdd"].append(1.6)
                elif axis == "temperature_c":
                    corners[axis].append(85)
                else:
                    corners[axis] = {"load": [1, 2]}
                path.write_text(json.dumps(req))
                manifest["requests"]["mc_mismatch"]["request_sha256"] = mc.sha256_file(path)
                (self.snap / "campaign-manifest.json").write_text(json.dumps(manifest))
                problems = mc.verify_snapshot(self.snap)
                self.assertTrue(any("mc_mismatch:" in p and "corner" in p for p in problems), problems)
                rc, summary = self.reduce()
                self.assertEqual(rc, 2)
                self.assertFalse(summary["complete"])
                self.assertEqual(summary["problems"], problems)
                self.assertTrue((self.out / "t-mc-summary.md").is_file())


class TestHistoricalSnapshot(unittest.TestCase):
    """Snapshots generated before the DUT label was derived from the input
    (up to 20261105-080636-5383b49) name design/netlist/lna.spice in their
    manifest while carrying the frozen pre-match DUT's digest. They are
    append-only evidence: reduce must still work from their own manifest and
    bench hash, and describe exactly what they record."""

    RECORD = "20261105-080636-5383b49"

    def setUp(self):
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, True)
        corners = tmp / "corners"
        corners.mkdir()
        for run in mc.RUNS:
            src = BIAS / "corners" / self.RECORD / f"{run}.report.redacted.json.gz"
            (corners / f"{run}.report.json").write_bytes(gzip.decompress(src.read_bytes()))
        self.corners = corners
        self.archive = BIAS / "netlist-snapshots" / self.RECORD
        self.snap = tmp / "snapshot"
        self.out = tmp / "out"

    def test_committed_record_reduces_from_its_own_evidence(self):
        snap = self.archive
        m = mc.load_manifest(snap)
        self.assertEqual(mc.verify_snapshot(snap), [])
        self.assertEqual(m["design_netlist"], "design/netlist/lna.spice")
        self.assertEqual(m["design_netlist_sha256"], mc.sha256_file(mc.DESIGN_NETLIST))

        out = self.out
        rc = mc.reduce(snap, self.corners, out, self.RECORD)
        self.assertEqual(rc, 0)
        s = json.loads((out / f"{self.RECORD}-mc-summary.json").read_text())
        self.assertTrue(s["complete"], s["problems"])
        self.assertTrue(s["controls_pass"])
        self.assertEqual(s["design_netlist"], m["design_netlist"])
        self.assertEqual(s["design_netlist_sha256"], m["design_netlist_sha256"])
        self.assertEqual(s["bench_sha256"], m["bench_sha256"])
        md = (out / f"{self.RECORD}-mc-summary.md").read_text()
        self.assertIn(f"- DUT `{m['design_netlist']}` sha256 `{m['design_netlist_sha256']}`; bench "
                      f"sha256 `{m['bench_sha256']}`", md)
        # Apart from the carried label, the published record is reproduced exactly.
        rec = BIAS / "records"
        published = json.loads((rec / f"{self.RECORD}-mc-summary.json").read_text())
        self.assertEqual({k: v for k, v in s.items() if k != "design_netlist"}, published)
        self.assertNotIn("design_netlist", published)
        self.assertEqual(md, (rec / f"{self.RECORD}-mc-summary.md").read_text())
        self.assertEqual((out / f"{self.RECORD}-mc-samples.csv").read_bytes(),
                         (rec / f"{self.RECORD}-mc-samples.csv").read_bytes())

    def check_request_replay(self, stem, req, problem=None):
        """Rebind only the request hash, keeping the archived reports and validation."""
        shutil.copytree(self.archive, self.snap, dirs_exist_ok=True)
        manifest = mc.load_manifest(self.snap)
        entry = manifest["requests"][stem]
        path = self.snap / entry["request"]
        path.write_text(json.dumps(req))
        entry["request_sha256"] = mc.sha256_file(path)
        (self.snap / "campaign-manifest.json").write_text(json.dumps(manifest))

        problems = mc.verify_snapshot(self.snap)
        rc = mc.reduce(self.snap, self.corners, self.out, self.RECORD)
        summary = json.loads((self.out / f"{self.RECORD}-mc-summary.json").read_text())
        self.assertEqual(rc, 2 if problem else 0)
        self.assertEqual(summary["complete"], problem is None)
        self.assertEqual(summary["controls_pass"], problem is None)
        self.assertEqual(summary["problems"], problems)
        if problem:
            self.assertTrue(any(p.startswith(f"{stem}:") and problem in p for p in problems),
                            problems)
        else:
            self.assertEqual(problems, [])

    def test_process_sections_must_match_archived_manifest(self):
        requests = mc.load_manifest(self.archive)["requests"]
        for stem, other in (("mc_mismatch", "negctl_nominal"), ("negctl_nominal", "mc_mismatch")):
            original = (self.archive / requests[stem]["request"]).read_bytes()
            for index, replacement in ((0, None), (0, requests[other]["hbt_section"]),
                                       (1, requests[other]["mos_section"])):
                with self.subTest(stem=stem, index=index, replacement=replacement):
                    req = json.loads(original)
                    section = req["corners"]["process"][0]["sections"][index]
                    if replacement is None:
                        del section["section"]
                    else:
                        section["section"] = replacement
                    self.check_request_replay(stem, req, "section")

    def test_model_libraries_must_match_full_pdk_paths(self):
        for stem, entry in mc.load_manifest(self.archive)["requests"].items():
            original = (self.archive / entry["request"]).read_bytes()
            for index, lib in enumerate((mc.HBT_LIB, mc.MOS_LIB)):
                with self.subTest(stem=stem, lib=lib):
                    req = json.loads(original)
                    other_path = f"other-revision/{Path(lib).name}"
                    req["corners"]["process"][0]["sections"][index]["lib"] = other_path
                    self.check_request_replay(stem, req, other_path)

    def test_only_surviving_corner_can_complete_archived_reports(self):
        req = json.loads((self.archive / "mc_mismatch.request.json").read_text())
        for rules, excluded in (
                ([{"process": "typ_mismatch"}], True),
                ([{"temperature_c": 27}], True),
                ([{"supply_v": {"vdd": 1.8}}], True),
                ([{"process": "typ"}, {"supply_v": {"vdd": 1.8}, "temperature_c": 27}], True),
                ([{}], True),
                ([{"process": "typ"}, {"supply_v": {"vdd": 1.8}, "temperature_c": 85}], False)):
            with self.subTest(rules=rules):
                req["exclude"] = rules
                self.check_request_replay("mc_mismatch", req, "0 after applying exclude" if excluded else None)


class TestStats(unittest.TestCase):
    def test_stats(self):
        st = mc.stats([1.0, 2.0, None, float("inf")])
        self.assertEqual((st["n_finite"], st["n_missing"], st["n_nonfinite"]), (2, 1, 1))
        self.assertAlmostEqual(st["stdev"], math.sqrt(0.5))
        self.assertIsNone(mc.stats([1.0])["stdev"])
        self.assertTrue(mc.stats([3.0, 3.0])["zero_spread"])
        self.assertIsNone(mc.stats([])["mean"])

    def test_negative_control_summary_matches_standalone(self):
        rows, _ = mc.extract_samples(report(mc.N_NEGCTL, mismatch=False), mc.N_NEGCTL)
        summary = mc.summarize_run(rows)
        self.assertEqual(mc.negative_control(rows), mc.negative_control(rows, summary=summary))
        empty_rows, _ = mc.extract_samples({"corners": []}, mc.N_NEGCTL)
        empty_summary = mc.summarize_run(empty_rows)
        self.assertEqual(
            mc.negative_control(empty_rows),
            mc.negative_control(empty_rows, summary=empty_summary),
        )


if __name__ == "__main__":
    unittest.main()
