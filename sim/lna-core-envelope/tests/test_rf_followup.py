"""Offline tests for rf_followup.py (the paired single-cell re-solves).

SYNTHETIC FIXTURES, NOT EVIDENCE: the decks, logs and reports built here copy
the SHAPE of the real bench (a klt corner deck, the committed reference deck,
a campaign report) so the tool's edits and checks are exercised on text that
looks like what it reads. Every number is invented for the test, no simulator
runs (a fake stands in for `ngspice -b`) and nothing here may be cited.
"""
import contextlib
import hashlib
import importlib.util
import io
import json
import math
import re
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

EXP = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location("rf_followup", EXP / "rf_followup.py")
F = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(F)

sha = lambda text: hashlib.sha256(text.encode()).hexdigest()  # noqa: E731
OLD_PDK = "/elsewhere/pdk/ihp-sg13g2/libs.tech/ngspice"
JOB = "/var/tmp/eda-job-klt-sim-synthetic"
OP_LINE = "OP ic1 0.00386969 ic2 0.00386683 ib1 2.77953E-06 vce1 0.586854 vce2 1.03315 " \
          "vbe1 0.898094 idd 0.00461417 pdc 0.00747495"
OP_LINE_MOVED = OP_LINE.replace("0.00386969", "0.00387004")

REF_DECK = f"""* SYNTHETIC test fixture: shape of the committed reference deck (not evidence)
.lib "{OLD_PDK}/models/cornerHBT.lib" hbt_typ
.lib "{OLD_PDK}/models/cornerMOShv.lib" @@MOS@@
.options temp=@@TEMP@@ tnom=27 gmin=1e-10
.subckt lna vdd vss rfin rfout
R1 vdd vss 1k
.ends
Vdda vdda 0 dc 1.62
Xa vdda 0 pin pout lna
Vddb vddb 0 dc 1.62
Xb vddb 0 nfin nfout lna
.control
pre_osdi {OLD_PDK}/osdi/psp103.osdi
pre_osdi {OLD_PDK}/osdi/psp103_nqs.osdi
pre_osdi {OLD_PDK}/osdi/mosvar.osdi
op
let ic1 = 1
echo "OP ic1 $&ic1"
sp lin 11 2.4e9 2.4835e9 1
wrdata /old/@@REF@@.inband.dat s_1_1 s_2_1 s_1_2 s_2_2 kfac mufac mag(dlt) NF NFmin
echo "INBAND_DAT_WRITTEN /old/@@REF@@.inband.dat"
sp dec 40 1e7 3e10
wrdata /old/@@REF@@.stability.dat kfacb
ac lin 1 2.4e9 2.4e9
noise v(nfout) vin lin 1 2.4e9 2.4e9
let f290 = 1
let nf290 = 10*log10(f290)
echo "NF lo $&nf290 $&nf290"
ac lin 1 2.44175e9 2.44175e9
noise v(nfout) vin lin 1 2.44175e9 2.44175e9
let f290m = 1
let nf290m = 10*log10(f290m)
echo "NF mid $&nf290m $&nf290m"
ac lin 1 2.4835e9 2.4835e9
noise v(nfout) vin lin 1 2.4835e9 2.4835e9
let f290h = 1
let nf290h = 10*log10(f290h)
echo "NF hi $&nf290h $&nf290h"
echo "BENCH_COMPLETE"
.endc
.end
"""

CORNER_SP = f"""* klt sim -- generated corner deck, do not edit
.lib {JOB}/inputs/cornerHBT.lib hbt_typ
.lib {JOB}/inputs/cornerMOShv.lib @@MOS@@
.include {JOB}/inputs/netlist.cir
.temp @@TEMP@@
.control
pre_osdi /opt/pdk/ihp-sg13g2/libs.tech/ngspice/osdi/psp103.osdi
pre_osdi /opt/pdk/ihp-sg13g2/libs.tech/ngspice/osdi/psp103_nqs.osdi
pre_osdi /opt/pdk/ihp-sg13g2/libs.tech/ngspice/osdi/mosvar.osdi
save all
alter vdd=@@VDD@@
sp lin 11 2.4e+09 2.4835e9 1
echo klt_expr_begin s21_db_mid
let s21_db_mid = db(s_2_1)[5]
print s21_db_mid
echo klt_expr_end
echo klt_expr_begin s21_db_min
let s21_db_min = vecmin(db(s_2_1))
print s21_db_min
echo klt_expr_end
quit
.endc
.end
"""

NOISE_BLOCK = ("noise v(nfout) vin lin 11 2.4e9 2.4835e9\n"
               + "".join(f"echo klt_expr_begin nf290_db_{t}\nlet nf290_db_{t} = 1\nprint nf290_db_{t}\n"
                         "echo klt_expr_end\n" for t in ("lo", "mid", "hi")))
CORNER_NF = CORNER_SP.replace("sp lin 11 2.4e+09 2.4835e9 1\necho klt_expr_begin s21_db_mid\n"
                              "let s21_db_mid = db(s_2_1)[5]\nprint s21_db_mid\necho klt_expr_end\n"
                              "echo klt_expr_begin s21_db_min\nlet s21_db_min = vecmin(db(s_2_1))\n"
                              "print s21_db_min\necho klt_expr_end\n", NOISE_BLOCK)

SP_EXPRS = ("s21_db_mid", "s21_db_min")
NF_EXPRS = ("nf290_db_lo", "nf290_db_mid", "nf290_db_hi")

GMIN = ["Note: Starting dynamic gmin stepping", "Note: Dynamic gmin stepping completed"]
TRANSIENT = ["Note: Starting dynamic gmin stepping", "Warning: Dynamic gmin stepping failed",
             "Note: Starting source stepping", "Warning: source stepping failed",
             "Note: Transient op started", "Note: Transient op finished successfully"]
FAILED = ["Note: Starting dynamic gmin stepping", "Note: Transient op started",
          "Error: Transient op failed, timestep too small",
          "Error: The operating point could not be simulated successfully."]

# Invented values (dB) of the compared column, by (deck, solver, level, sequence).
S21 = {("ref", "sparse", None, "as-run"): 10.4999995, ("ref", "klu", "1e-6", "as-run"): 10.5000030,
       ("ref", "klu", "1e-7", "as-run"): 10.4999970, ("ref", "klu", "1e-8", "as-run"): 10.5000008,
       ("camp", "sparse", None, "as-run"): 10.5000005, ("camp", "sparse", None, "op-first"): 10.4999995,
       ("camp", "sparse", None, "source-stepping"): 10.4999995,
       ("camp", "sparse", "1e-6", "as-run"): 10.5000010, ("camp", "sparse", "1e-8", "as-run"): None,
       ("camp", "klu", "1e-6", "as-run"): 10.5000030, ("camp", "klu", "1e-7", "as-run"): 10.4999970,
       ("camp", "klu", "1e-8", "as-run"): 10.5000008}
NF = {("ref", "sparse", None, "as-run"): 2.1000044, ("ref", "sparse", "1e-6", "as-run"): 2.1000140,
      ("ref", "sparse", "1e-8", "as-run"): None,
      ("camp", "sparse", None, "as-run"): 2.1000004, ("camp", "sparse", None, "op-first"): 2.1000004,
      ("camp", "sparse", None, "source-stepping"): 2.1000044,
      **{("camp", "sparse", lv, "as-run"): 2.0999984 for lv in F.NF_SPARSE_LEVELS}}
NOTES = {("camp", "sparse", "1e-6", "as-run"): TRANSIENT, ("camp", "sparse", "1e-8", "as-run"): FAILED,
         ("ref", "klu", "1e-6", "as-run"): TRANSIENT, ("ref", "klu", "1e-7", "as-run"): TRANSIENT,
         ("camp", "klu", "1e-6", "as-run"): TRANSIENT, ("camp", "klu", "1e-7", "as-run"): TRANSIENT,
         ("ref", "sparse", "1e-6", "as-run"): TRANSIENT, ("ref", "sparse", "1e-8", "as-run"): FAILED}


def deck_key(deck: str):
    """(deck, solver, level, sequence, column) of a rendered fixture deck."""
    reltol = re.search(r"reltol=(\S+)", deck)
    level = re.sub(r"e([+-])0(\d)$", r"e\1\2", f"{float(reltol.group(1)):.0e}") if reltol else None
    kind = "ref" if deck.startswith("* SYNTHETIC test fixture") else "camp"
    solver = "klu" if re.search(r"^\.options klu", deck, re.M) else "sparse"
    sequence = ("op-first" if re.search(r"^alter vdd=\S+\nop\n", deck, re.M) else
                "source-stepping" if "no-opiter" in deck else "as-run")
    column = "s21_db_min" if "s21_db_min" in deck else "nf290_db_3pt_worst"
    return kind, solver, level, sequence, column


def table(value_db: float) -> str:
    """An 11-row, 9-vector wrdata table whose smallest |S21| is `value_db` dB."""
    mag = 10 ** (value_db / 20)
    rows = []
    for i in range(11):
        f = f"{2.4e9 + i * 1e7:.8e}"
        vecs = [(0.7, -0.03), (mag, 0.0), (1e-5, -4e-6), (0.4, 0.9)]
        cells = [c for re_, im_ in vecs for c in (f, f"{re_:.8e}", f"{im_:.8e}")]
        cells += [x for v in (4.1, 1.0003, 0.7) for x in (f, f"{v:.8e}")]      # three real vectors
        cells += [x for v in (2.5, 2.3) for x in (f, f"{v:.8e}", f"{0.0:.8e}")]  # two complex ones
        rows.append("  ".join(cells) + " ")
    return "\n".join(rows) + "\n"


def ref_deck(label, temp, vdd, mos):
    return REF_DECK.replace("@@REF@@", F.reference_stem(label, temp, vdd)).replace(
        "@@MOS@@", mos).replace("@@TEMP@@", f"{temp:g}")


def corner_deck(vdd, mos, noise):
    return (CORNER_NF if noise else CORNER_SP).replace("@@MOS@@", mos).replace(
        "@@TEMP@@", "-40").replace("@@VDD@@", f"{vdd:g}")


class FakeNgspice:
    """Stands in for `ngspice -b corner.cir` in `run_dir`: prints what the real
    engine prints for the deck it is given, from the invented tables above."""

    def __init__(self, values=None, notes=None):
        """`values` / `notes` override the invented tables for a (deck, solver,
        level, sequence) key."""
        self.calls = []
        self.values, self.notes = values or {}, notes or {}

    def __call__(self, run_dir):
        deck = (run_dir / "corner.cir").read_text()
        self.calls.append(run_dir.name)
        kind, solver, level, sequence, column = deck_key(deck)
        key = (kind, solver, level, sequence)
        notes = self.notes.get(key, NOTES.get(key, GMIN))
        failed = any("Error" in n for n in notes)
        n_solves = 9 if kind == "ref" else (2 if sequence == "op-first" else 1)
        log = ["", "Note: No compatibility mode selected!", ""]
        if kind == "ref" and not failed:
            log.append(OP_LINE_MOVED if notes is TRANSIENT else OP_LINE)
        log += notes * n_solves
        v = self.values.get(key, (S21 if column == "s21_db_min" else NF).get(key))
        if v is not None and not failed:
            if kind == "ref" and column == "s21_db_min":
                name = re.search(r"wrdata (\S+inband\.dat)", deck).group(1).split("/")[-1]
                (run_dir / name).write_text(table(v))
                log.append("fu_s21_db_min = %.15e" % v)
            elif kind == "ref":
                for i, tag in enumerate(("", "m", "h")):
                    log.append(f"nf290{tag} = %.15e" % (v - 1e-4 * i))
            else:
                exprs = SP_EXPRS if column == "s21_db_min" else NF_EXPRS
                for i, name in enumerate(exprs):
                    x = v + (0.0611218 if name == "s21_db_mid" else -1e-4 * i if column != "s21_db_min" else 0)
                    log += [f"klt_expr_begin {name}", f"{name} = %.15e" % x, "klt_expr_end"]
        if kind == "ref":       # the deck's own six-digit echo lines, whatever the tolerance
            echo = "" if failed else "NF lo 2.1 2.09\nNF mid 2.09 2.08\nNF hi 2.08 2.07"
            log.append(echo)
        if kind == "ref" and solver == "klu":
            return 1, "\n".join(log + ["Error: Noise simulation is not (yet) supported with 'option KLU'."])
        return 0, "\n".join(log)


def fleet_print(log: str) -> str:
    """A log as the batch runner printed it (`set numdgt=8`: 8 decimals)."""
    out = []
    for ln in log.splitlines():
        m = re.match(r"^(\w+ = )(\S+e[+-]\d+)$", ln)
        out.append(f"{m.group(1)}{float(m.group(2)):.8e}" if m else ln)
    return "\n".join(out)


class Fixture:
    """A synthetic campaign record and its committed reference, on disk."""

    def __init__(self, root: Path, *, same_cell=False):
        self.root = root
        self.pdk_root = root / "pdk-root"
        self.pdk = self.pdk_root / "ihp-sg13g2" / "libs.tech" / "ngspice"
        files = {"models": {"cornerHBT.lib": '.lib hbt_typ\n.lib "a_mod.lib" typ\n.endl\n',
                            "cornerMOShv.lib": "* synthetic mos\n",
                            "a_mod.lib": '.lib typ\n.inc "a_parm.lib"\n.endl\n',
                            "a_parm.lib": "* synthetic model parameters\n"},
                 "osdi": {"psp103.osdi": "osdi-1", "psp103_nqs.osdi": "osdi-2", "mosvar.osdi": "osdi-3"}}
        for d, fs in files.items():
            (self.pdk / d).mkdir(parents=True)
            for name, text in fs.items():
                (self.pdk / d / name).write_text(text)
        self.corners, self.snapshot = root / "corners", root / "snapshot"
        self.ref_snapshots, self.ref_corners = root / "refsnap", root / "refcorn"
        for d in (self.corners, self.snapshot, self.ref_snapshots, self.ref_corners, root / "reduction"):
            d.mkdir()
        self.requests = []
        self.cells = [("typ", -40.0, 1.62, "sp_band", "mos_tt", False, "s21_db_min", 10.5),
                      ("fs", -40.0, 1.8, "noise", "mos_fs", True, "nf290_db_3pt_worst", 2.1)]
        if same_cell:
            self.cells[1] = ("typ", -40.0, 1.62, "noise", "mos_tt", True, "nf290_db_3pt_worst", 2.1)
        unresolved = []
        for label, temp, vdd, analysis, mos, noise, column, stored in self.cells:
            stem = f"grid__s_ctrl_a8__ideal__{analysis}"
            netlist = self.snapshot / f"{stem}.spice"
            netlist.write_text("* SYNTHETIC test fixture netlist\n.subckt lna vdd vss rfin rfout\n.ends\n")
            self.requests.append({"stem": stem, "netlist_sha256": sha(netlist.read_text())})
            corner = corner_deck(vdd, mos, noise)
            cdir = self.corners / f"{stem}.artifacts" / f"{label}_{mos}"
            cdir.mkdir(parents=True)
            (cdir / "corner.cir").write_text(corner)
            scratch = root / "scratch" / f"{label}-{analysis}"
            scratch.mkdir(parents=True)
            (scratch / "corner.cir").write_text(F.render_campaign(corner, netlist, self.pdk, None, "sparse",
                                                                  "as-run"))
            fleet = fleet_print(FakeNgspice()(scratch)[1])
            (cdir / "ngspice.log").write_text(fleet)
            values = {k: float(v) for k, v in re.findall(r"^(\w+) = (\S+)$", fleet, re.M)}
            self.write_report(stem, label, temp, vdd, values)
            replay = values["s21_db_min"] if column == "s21_db_min" else max(values[n] for n in NF_EXPRS)
            unresolved.append({"corner_label": label, "temp_c": temp, "vdd_v": vdd, "column": column,
                               "replay_value": replay, "reference_value": stored})
            ref_stem = F.reference_stem(label, temp, vdd)
            (self.ref_snapshots / f"{ref_stem}.spice").write_text(ref_deck(label, temp, vdd, mos))
            ref_run = root / "scratch" / f"ref-{label}-{analysis}"
            ref_run.mkdir()
            deck = F.render_reference((self.ref_snapshots / f"{ref_stem}.spice").read_text(), ref_run,
                                      self.pdk, None, "sparse", column)
            (ref_run / "corner.cir").write_text(deck)
            (self.ref_corners / f"{ref_stem}.log").write_text(FakeNgspice()(ref_run)[1])
            if column == "s21_db_min":
                (self.ref_corners / f"{ref_stem}.inband.dat").write_bytes(
                    (ref_run / f"{ref_stem}.inband.dat").read_bytes())
        (root / "reduction" / "summary.json").write_text(json.dumps(
            {"control_comparison": {"unresolved": unresolved}}))
        (self.snapshot / "campaign-manifest.json").write_text(json.dumps(
            {"schema": "core-envelope-campaign/1", "record_id": "synthetic-record", "git_sha": "deadbee",
             "requests": self.requests}))

    def write_report(self, stem, label, temp, vdd, values):
        doc = {"corners": [{"process": label, "temperature_c": temp, "supply_v": {"vdd": vdd},
                            "measurements": [{"name": k, "value": v} for k, v in values.items()]}],
               "environment": {"netlist_sha256": self.requests[-1]["netlist_sha256"],
                   "staged_model_inputs": [
                       {"name": f.name, "source_sha256": sha(f.read_text()), "rewritten": True}
                       for f in sorted((self.pdk / "models").iterdir())],
                   "remote": {"job_id": "klt-sim-SYNTHETIC",
                              "runner_osdi_preload": [
                                  {"name": f.name, "sha256": sha(f.read_text())}
                                  for f in sorted((self.pdk / "osdi").iterdir())],
                              "worker_environment": {"simulator": {
                                  "version_banner": "** ngspice-47 synthetic", "binary_sha256": "0" * 64}}}}}
        (self.corners / f"{stem}.report.json").write_text(json.dumps(doc))

    def args(self, out, *extra):
        return ["--reduction", str(self.root / "reduction" / "summary.json"),
                "--snapshot-dir", str(self.snapshot), "--corners-dir", str(self.corners),
                "--reference-snapshots", str(self.ref_snapshots), "--reference-corners", str(self.ref_corners),
                "--pdk-root", str(self.pdk_root), "--out-dir", str(out), *extra]


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.fx = Fixture(Path(tmp.name))
        self.out = self.fx.root / "out"
        self.fake = FakeNgspice()

    def run_main(self, *extra, fake=None):
        out, err = io.StringIO(), io.StringIO()
        engine = {"binary": "/synthetic/ngspice", "banner": "** ngspice-47", "sha256": "1" * 64}
        with patch.object(F, "real_solver", fake or self.fake), patch.object(
                F.shutil, "which", lambda name: "/synthetic/ngspice"), patch.object(
                F, "engine_identity", lambda: engine), contextlib.redirect_stdout(out), \
                contextlib.redirect_stderr(err):
            rc = F.main(self.fx.args(self.out, *extra))
        self.stdout, self.stderr = out.getvalue(), err.getvalue()
        return rc

    def results(self):
        return json.loads((self.out / "results.json").read_text())


class EndToEnd(Base):
    def test_every_unresolved_value_is_judged_and_all_checks_hold(self):
        self.assertEqual(self.run_main(), 0, self.stderr)
        doc = self.results()
        self.assertEqual((doc["schema"], doc["record_id"], doc["n_decks"]), (F.SCHEMA, "synthetic-record", 23))
        self.assertEqual(doc["summary"], {"convergence_explains": 2, "not_explained": 0, "undetermined": 0,
                                          "invalid": 0})
        self.assertEqual(len(self.fake.calls), 23)
        self.assertTrue((self.out / "summary.md").is_file())
        s21, nf = doc["entries"]
        for e in doc["entries"]:
            self.assertTrue(e["checks_passed"], e["checks"])
            self.assertEqual(e["job_id"], "klt-sim-SYNTHETIC")
            self.assertTrue(e["fleet_agreement"]["reproduced"])
            for r in e["runs"]:
                d = self.out / r["dir"]
                self.assertEqual(sha((d / "corner.cir").read_text()), r["deck_sha256"])
                self.assertTrue((d / "ngspice.log").is_file() and (d / ".spiceinit").is_file())
        self.assertEqual((s21["column"], s21["verdict"]), ("s21_db_min", "convergence_explains"))
        self.assertAlmostEqual(s21["default_tolerance"]["difference_db"], 1.0e-6, places=12)
        self.assertAlmostEqual(s21["residuals_db"]["reference_to_converged"], -1.3e-6, places=12)
        self.assertAlmostEqual(s21["residuals_db"]["replay_to_converged"], -3.0e-7, places=12)
        self.assertEqual((s21["tight"]["converged"]["level"], s21["tight"]["converged"]["solver"],
                          s21["tight"]["converged"]["deck_agreement_db"]), ("1e-8", "klu", 0.0))
        self.assertEqual(s21["default_tolerance"]["reference_reproduced_on_campaign_deck_by"],
                         ["op-first", "source-stepping"])
        self.assertEqual((s21["op_paths"]["reference"], s21["op_paths"]["replay"]),
                         (["dynamic_gmin"] * 9, ["dynamic_gmin"]))
        self.assertEqual((nf["column"], nf["verdict"]), ("nf290_db_3pt_worst", "convergence_explains"))
        self.assertAlmostEqual(nf["residuals_db"]["reference_to_converged"], 6.0e-6, places=12)
        self.assertEqual(nf["tight"]["converged"]["comparison"], "campaign_levels")
        self.assertIn("the reference deck has no converged solve", (self.out / "summary.md").read_text())
        self.assertEqual(nf["default_tolerance"]["reference_reproduced_on_campaign_deck_by"],
                         ["source-stepping"])
        self.assertEqual(nf["tight"]["not_converged_runs"],
                         ["ref__sparse__1e-6__as-run", "ref__sparse__1e-8__as-run",
                          "camp__sparse__1e-6__as-run", "camp__sparse__1e-8__as-run"])

    def test_noise_uses_paired_results_when_the_reference_converges(self):
        keys = [("ref", "sparse", lv, "as-run") for lv in F.SP_SPARSE_LEVELS]
        notes = dict.fromkeys(keys + [("camp", "sparse", lv, "as-run")
                                     for lv in F.SP_SPARSE_LEVELS], GMIN)
        # Both references are usable, but the decks disagree at both shared levels.
        fake = FakeNgspice(values=dict.fromkeys(keys, 2.1000044), notes=notes)
        self.assertEqual(self.run_main(fake=fake), 0, self.stderr)
        nf = self.results()["entries"][1]
        self.assertEqual(nf["verdict"], "undetermined")
        self.assertIsNone(nf["tight"]["converged"])
        self.assertTrue(nf["checks_passed"])

        # Only the looser shared level agrees. A tighter campaign-only pair
        # must not override a usable reference.
        self.out = self.fx.root / "out-paired"
        fake = FakeNgspice(values={keys[0]: 2.0999984, keys[1]: 2.1000044}, notes=notes)
        self.assertEqual(self.run_main(fake=fake), 0, self.stderr)
        nf = self.results()["entries"][1]
        conv = nf["tight"]["converged"]
        self.assertEqual((nf["verdict"], conv["comparison"], conv["level"], conv["comparison_level"]),
                         ("convergence_explains", "paired_decks", "1e-6", "1e-6"))
        self.assertEqual(conv["deck_agreement_db"], 0.0)
        md = (self.out / "summary.md").read_text().split("## `nf290_db_3pt_worst`")[1]
        self.assertIn("the two decks agree", md)
        self.assertNotIn("the reference deck has no converged solve", md)

    def test_campaign_only_noise_fallback_needs_a_usable_default_path_match(self):
        source = ("camp", "sparse", None, "source-stepping")
        cases = (
            FakeNgspice(values={source: 2.1000004}),
            FakeNgspice(notes={source: TRANSIENT}),
            FakeNgspice(notes={("ref", "sparse", None, "as-run"): TRANSIENT}),
        )
        for i, fake in enumerate(cases):
            with self.subTest(case=i):
                self.out = self.fx.root / f"out-unmatched-{i}"
                # For the transient reference case retain its committed log
                # echoes, so the absence of usable path evidence drives the verdict.
                def solve(run_dir):
                    rc, log = fake(run_dir)
                    return rc, log.replace(OP_LINE_MOVED, OP_LINE)

                self.assertEqual(self.run_main(fake=solve), 0, self.stderr)
                nf = self.results()["entries"][1]
                self.assertTrue(nf["checks_passed"])
                self.assertEqual(nf["default_tolerance"]["reference_reproduced_on_campaign_deck_by"], [])
                self.assertEqual(nf["verdict"], "undetermined")
                self.assertIsNone(nf["tight"]["converged"])
                self.assertIsNone(nf["residuals_db"]["reference_to_converged"])
                self.assertEqual(nf["tight"]["campaign_deck_db"]["sparse/1e-7"], 2.0999984)
                self.assertEqual(nf["tight"]["campaign_deck_db"]["sparse/1e-5"], 2.0999984)

    def test_interrupted_tight_campaign_runs_are_retained_but_never_usable(self):
        for status in (-9, 1, None):
            with self.subTest(status=status):
                def interrupted(run_dir):
                    rc, log = self.fake(run_dir)
                    kind, _, level, _, _ = deck_key((run_dir / "corner.cir").read_text())
                    return (status if kind == "camp" and level else rc), log

                self.out = self.fx.root / f"out-interrupted-{status}"
                self.assertEqual(self.run_main(fake=interrupted), 0, self.stderr)
                for entry in self.results()["entries"]:
                    self.assertEqual(entry["verdict"], "undetermined")
                    tight = [r for r in entry["runs"] if r["deck"] == "camp" and r["level"]]
                    self.assertTrue(any(r["quantity_db"] is not None for r in tight))
                    for row in tight:
                        self.assertEqual(row["exit_code"], status)
                        self.assertFalse(row["usable"])
                        self.assertNotIn("note", row)
                        self.assertTrue((self.out / row["dir"] / "ngspice.log").is_file())

    def test_interrupted_default_runs_invalidate_reproduction(self):
        for deck in ("ref", "camp"):
            with self.subTest(deck=deck):
                def interrupted(run_dir):
                    rc, log = self.fake(run_dir)
                    kind, _, level, sequence, _ = deck_key((run_dir / "corner.cir").read_text())
                    return (-9 if kind == deck and level is None and sequence == "as-run" else rc), log

                self.out = self.fx.root / f"out-default-{deck}"
                self.assertEqual(self.run_main(fake=interrupted), 3, self.stderr)
                for entry in self.results()["entries"]:
                    self.assertFalse(entry["checks"]["default_runs_completed"])
                    self.assertEqual(entry["verdict"], "invalid")

    def test_klu_reference_exception_requires_the_documented_noise_error(self):
        for status, error, before in ((1, "Error: unrelated solver error", False),
                                      (-9, F.KLU_NOISE_ERROR, False),
                                      (1, F.KLU_NOISE_ERROR, True)):
            with self.subTest(status=status, error=error, before=before):
                def interrupted(run_dir):
                    rc, log = self.fake(run_dir)
                    kind, solver, level, _, _ = deck_key((run_dir / "corner.cir").read_text())
                    if kind == "ref" and solver == "klu" and level:
                        if before:
                            return status, error + "\n" + log.replace(F.KLU_NOISE_ERROR, "")
                        return status, log.replace(F.KLU_NOISE_ERROR, error)
                    return rc, log

                self.out = self.fx.root / f"out-unsupported-{status}-{before}"
                self.assertEqual(self.run_main(fake=interrupted), 0, self.stderr)
                s21 = self.results()["entries"][0]
                self.assertEqual(s21["verdict"], "undetermined")
                ref = next(r for r in s21["runs"] if r["name"] == "ref__klu__1e-8__as-run")
                self.assertFalse(ref["usable"])
                self.assertNotIn("note", ref)
                self.assertIn(error, (self.out / ref["dir"] / "ngspice.log").read_text())

    def test_two_columns_at_the_same_cell_have_distinct_run_directories(self):
        self.fx = Fixture(self.fx.root / "same-cell", same_cell=True)
        self.assertEqual(self.run_main(), 0, self.stderr)
        entries = self.results()["entries"]
        self.assertEqual({e["corner_label"] for e in entries}, {"typ"})
        self.assertTrue(all(e["checks_passed"] for e in entries))
        paths = [r["dir"] for e in entries for r in e["runs"]]
        self.assertEqual(len(paths), 23)
        self.assertEqual(len(set(paths)), 23)
        for entry in entries:
            for row in entry["runs"]:
                self.assertIn(entry["column"], Path(row["dir"]).parts)
                self.assertTrue((self.out / row["dir"] / "ngspice.log").is_file())

    def test_runs_that_came_through_the_pseudo_transient_are_kept_and_flagged(self):
        self.assertEqual(self.run_main(), 0, self.stderr)
        s21 = self.results()["entries"][0]
        by = {r["name"]: r for r in s21["runs"]}
        transient = by["ref__klu__1e-6__as-run"]
        self.assertEqual((transient["op_paths"], transient["usable"]), (["transient_op"] * 9, False))
        self.assertAlmostEqual(transient["quantity_db"], 10.5000030, places=12)
        self.assertIsNone(by["camp__sparse__1e-8__as-run"]["quantity_db"])
        self.assertFalse(by["camp__sparse__1e-8__as-run"]["usable"])       # failed: no value at all
        klu_ref = by["ref__klu__1e-8__as-run"]
        self.assertEqual((klu_ref["exit_code"], klu_ref["usable"]), (1, True))
        self.assertIn("does not run under KLU", klu_ref["note"])
        moved = s21["tight"]["not_converged_reference_runs"]
        self.assertEqual(moved["n"], 2)
        self.assertAlmostEqual(moved["value_movement_db_max"], 3.5e-6, places=12)
        self.assertAlmostEqual(moved["printed_op_movement_rel_max"], 9.045e-5, places=8)
        md = (self.out / "summary.md").read_text()
        self.assertIn("convergence_explains 2", md)
        self.assertIn("dynamic_gmin x9", md)

    def test_the_verdict_follows_the_reference_residual_not_the_size_of_the_difference(self):
        # Both decks converge to 10.4999999: the reference moves 4e-7 dB of a 1e-6 dB difference.
        fake = FakeNgspice(values={("ref", "klu", "1e-8", "as-run"): 10.4999999,
                                   ("camp", "klu", "1e-8", "as-run"): 10.4999999})
        self.assertEqual(self.run_main(fake=fake), 0, self.stderr)
        e = self.results()["entries"][0]
        self.assertEqual(e["verdict"], "not_explained")
        self.assertTrue(e["checks_passed"])
        self.assertAlmostEqual(e["residuals_db"]["reference_to_converged"], -4e-7, places=13)
        # The reference deck does not converge at any tight level: nothing to measure a residual to.
        nowhere = {("ref", "klu", lv, "as-run"): TRANSIENT for lv in F.SP_KLU_LEVELS}
        self.out = self.fx.root / "out-undetermined"
        self.assertEqual(self.run_main(fake=FakeNgspice(notes=nowhere)), 0, self.stderr)
        e = self.results()["entries"][0]
        self.assertEqual(e["verdict"], "undetermined")
        self.assertIsNone(e["residuals_db"]["reference_to_converged"])
        self.assertEqual(self.results()["summary"]["undetermined"], 1)

    def test_plan_solves_nothing(self):
        with contextlib.redirect_stdout(io.StringIO()) as out:
            rc = F.main(self.fx.args(self.out, "--plan"))
        self.assertEqual(rc, 0)
        plan = json.loads(out.getvalue())
        self.assertEqual([p["column"] for p in plan], ["s21_db_min", "nf290_db_3pt_worst"])
        self.assertEqual([len(p["decks"]) for p in plan], [12, 11])
        self.assertEqual(self.fake.calls, [])
        self.assertFalse(self.out.exists())

    def test_a_tampered_reference_log_leaves_no_valid_verdict(self):
        log = self.fx.ref_corners / "sp_typ_-40c_vdd1.62v.log"
        log.write_text(log.read_text().replace("NF lo 2.1", "NF lo 2.2"))
        self.assertEqual(self.run_main(), 3)
        e = self.results()["entries"][0]
        self.assertFalse(e["checks"]["reference_log_lines_identical"])
        self.assertEqual(e["verdict"], "invalid")
        self.assertEqual(self.results()["summary"]["invalid"], 1)

    def test_a_tampered_reference_table_leaves_no_valid_verdict(self):
        p = self.fx.ref_corners / "sp_typ_-40c_vdd1.62v.inband.dat"
        p.write_text(p.read_text().replace("7.00000000e-01", "7.10000000e-01", 1))
        self.assertEqual(self.run_main(), 3)
        e = self.results()["entries"][0]
        self.assertFalse(e["checks"]["reference_inband_table_identical"])
        self.assertEqual(e["verdict"], "invalid")

    def test_a_fleet_value_this_engine_does_not_reproduce_invalidates_the_pairing(self):
        class Off(FakeNgspice):
            def __call__(self, run_dir):
                rc, log = super().__call__(run_dir)
                return rc, log.replace("s21_db_min = 1.050000050000000e+01",
                                       "s21_db_min = 1.050000250000000e+01")
        self.assertEqual(self.run_main(fake=Off()), 3)
        e = self.results()["entries"][0]
        self.assertFalse(e["checks"]["fleet_log_values_reproduced"])
        self.assertFalse(e["checks"]["replay_value_identical"])
        self.assertTrue(e["checks"]["report_values_identical"])
        self.assertEqual(e["verdict"], "invalid")

    def test_a_snapshot_netlist_that_is_not_the_deck_the_fleet_solved_is_refused(self):
        p = self.fx.snapshot / "grid__s_ctrl_a8__ideal__sp_band.spice"
        p.write_text(p.read_text() + "* edited after the campaign\n")
        with self.assertRaises(SystemExit, msg="not the deck the fleet solved"):
            self.run_main()
        self.assertEqual(self.fake.calls, [])
        self.assertFalse(self.out.exists())

    def test_a_pdk_file_that_is_not_what_the_fleet_staged_is_refused(self):
        (self.fx.pdk / "models" / "cornerHBT.lib").write_text("* changed after the campaign\n")
        self.assertEqual(self.run_main(), 2)
        self.assertIn("not the one the fleet staged", self.stderr)
        self.assertEqual(self.fake.calls, [])
        self.assertFalse(self.out.exists())

    def test_each_report_must_identify_all_required_pdk_inputs(self):
        paths = sorted(self.fx.corners.glob("*.report.json"))
        original = [json.loads(p.read_text()) for p in paths]
        # The same omissions from both reports must fail just as an omission
        # from the first or last report fails.
        cases = (
            ("staged_model_inputs", None, "missing hash inventory"),
            ("staged_model_inputs", [], "cornerHBT.lib"),
            ("staged_model_inputs", "cornerMOShv.lib", "cornerMOShv.lib"),
            ("staged_model_inputs", "a_parm.lib", "a_parm.lib"),
            ("runner_osdi_preload", None, "missing hash inventory"),
            ("runner_osdi_preload", [], "psp103.osdi"),
            ("runner_osdi_preload", "mosvar.osdi", "mosvar.osdi"),
        )
        for selected in ((0,), (1,), (0, 1)):
            for field, missing, message in cases:
                with self.subTest(selected=selected, field=field, missing=missing):
                    for i, (path, report) in enumerate(zip(paths, original)):
                        doc = json.loads(json.dumps(report))
                        if i in selected:
                            env = doc["environment"]
                            target = env if field == "staged_model_inputs" else env["remote"]
                            if missing is None:
                                del target[field]
                            elif missing == []:
                                target[field] = []
                            else:
                                target[field] = [r for r in target[field] if r["name"] != missing]
                        path.write_text(json.dumps(doc))
                    self.assertEqual(self.run_main(), 2, self.stderr)
                    self.assertIn(field, self.stderr)
                    self.assertIn(message, self.stderr)
                    self.assertEqual(self.fake.calls, [])
                    self.assertFalse(self.out.exists())

    def test_non_utf8_model_comment_preserves_dependency_and_source_hash(self):
        models = self.fx.pdk / "models"
        parent = models / "a_mod.lib"
        child = models / "a_parm.lib"
        parent.write_bytes(b'* emitter area in \xb5m\xb2\n.include "a_parm.lib"\n')
        hashes = [{"name": p.name, "source_sha256": hashlib.sha256(p.read_bytes()).hexdigest()}
                  for p in (parent, child)]
        report = {"environment": {"staged_model_inputs": hashes, "remote": {"runner_osdi_preload": []}}}
        built = [{"runs": [{"text": f'.lib "{parent}" typ\n'}], "report": report}]

        self.assertEqual(F.pdk_identity(built, self.fx.pdk)["problems"], [])
        report["environment"]["staged_model_inputs"] = hashes[:1]  # omit the included file
        with self.assertRaisesRegex(ValueError, r"missing hashes for a_parm\.lib"):
            F.pdk_identity(built, self.fx.pdk)

    def test_pdk_inventory_rejects_missing_hashes_duplicates_and_inconsistent_reports(self):
        path = sorted(self.fx.corners.glob("*.report.json"))[0]
        original = json.loads(path.read_text())
        for case in ("missing_hash", "duplicate", "different_hash"):
            with self.subTest(case=case):
                doc = json.loads(json.dumps(original))
                entries = doc["environment"]["staged_model_inputs"]
                if case == "missing_hash":
                    entries[0]["source_sha256"] = None
                elif case == "duplicate":
                    entries.append(entries[0])
                else:
                    entries[0]["source_sha256"] = "0" * 64
                path.write_text(json.dumps(doc))
                self.assertEqual(self.run_main(), 2, self.stderr)
                self.assertEqual(self.fake.calls, [])
                self.assertFalse(self.out.exists())

    def test_output_is_written_once(self):
        self.assertEqual(self.run_main(), 0, self.stderr)
        before = (self.out / "results.json").read_bytes()
        self.assertEqual(self.run_main(), 2)
        self.assertEqual((self.out / "results.json").read_bytes(), before)
        self.assertIn("written once", self.stderr)

    def test_over_the_deck_cap_nothing_is_solved(self):
        with patch.object(F, "MAX_DECKS", 20):
            rc = self.run_main()
        self.assertEqual(rc, 2)
        self.assertIn("exceed the cap", self.stderr)
        self.assertEqual(self.fake.calls, [])

    def test_without_ngspice_nothing_is_solved(self):
        err = io.StringIO()
        with patch.object(F.shutil, "which", lambda name: None), contextlib.redirect_stderr(err):
            rc = F.main(self.fx.args(self.out))
        self.assertEqual((rc, self.fake.calls), (2, []))
        self.assertIn("ngspice not on PATH", err.getvalue())

    def test_no_unresolved_value_is_a_usage_error(self):
        (self.fx.root / "reduction" / "summary.json").write_text(json.dumps({"control_comparison": None}))
        with self.assertRaises(SystemExit, msg="lists no unresolved"):
            F.main(self.fx.args(self.out))


class Decks(Base):
    def setUp(self):
        super().setUp()
        self.src = self.fx.ref_snapshots / "sp_typ_-40c_vdd1.62v.spice"
        self.run = self.fx.root / "run"
        self.netlist = self.fx.snapshot / "grid__s_ctrl_a8__ideal__sp_band.spice"

    def test_reference_deck_edits_leave_the_committed_evidence_untouched(self):
        text = F.render_reference(self.src.read_text(), self.run, self.fx.pdk, "1e-8", "klu", "s21_db_min")
        lines = text.splitlines()
        self.assertNotIn(OLD_PDK, text)
        self.assertIn(f'.lib "{self.fx.pdk}/models/cornerHBT.lib" hbt_typ', lines)
        self.assertIn(f"pre_osdi {self.fx.pdk}/osdi/mosvar.osdi", lines)
        self.assertEqual(lines[lines.index(".options temp=-40 tnom=27 gmin=1e-10") + 1],
                         ".options klu reltol=1e-8 vntol=1e-11 abstol=1e-18")
        wr = [i for i, ln in enumerate(lines) if ln.startswith("wrdata ")]
        self.assertEqual(len(wr), 2)
        self.assertTrue(all(lines[i].startswith(f"wrdata {self.run}/") for i in wr))
        self.assertTrue(lines[wr[0]].endswith(" NF NFmin"))        # the committed vector list, unaltered
        self.assertEqual(lines[wr[0] + 1:wr[0] + 6], [
            "* rf_followup: full-precision echo of the replay column, read while the in-band",
            "* plot is still current. Everything above is the committed deck.", "set numdgt=15",
            "let fu_s21_db_min = vecmin(db(s_2_1))", "print fu_s21_db_min"])
        echoed = next(i for i, ln in enumerate(lines) if ln.startswith('echo "INBAND_DAT_WRITTEN'))
        self.assertLess(lines.index("set numdgt=15"), echoed)
        self.assertEqual([ln for ln in lines if ln.startswith("NF ")],
                         [ln for ln in REF_DECK.splitlines() if ln.startswith("NF ")])

    def test_reference_deck_at_default_tolerance_adds_only_the_echo(self):
        text = F.render_reference(self.src.read_text(), self.run, self.fx.pdk, None, "sparse",
                                  "nf290_db_3pt_worst")
        self.assertNotIn(".options klu", text)
        self.assertNotIn("reltol=", text)
        self.assertEqual(text.count("set numdgt=15"), 1)
        lines = text.splitlines()
        for var, f in (("nf290", "f290"), ("nf290m", "f290m"), ("nf290h", "f290h")):
            i = lines.index(f"let {var} = 10*log10({f})")
            self.assertEqual(lines[i + 1:i + 3], ["set numdgt=15", "print nf290"] if var == "nf290"
                             else [f"print {var}", lines[i + 2]])
        self.assertNotIn("fu_s21_db_min", text)

    def test_reference_deck_that_lost_its_lines_is_refused(self):
        broken = self.src.read_text().replace(".options temp=-40 tnom=27 gmin=1e-10", ".options temp=-40")
        with self.assertRaises(SystemExit, msg="reference deck options"):
            F.render_reference(broken, self.run, self.fx.pdk, None, "sparse", "s21_db_min")
        with self.assertRaises(SystemExit, msg="wrdata"):
            F.render_reference(self.src.read_text().replace("inband.dat", "band.dat"), self.run,
                               self.fx.pdk, None, "sparse", "s21_db_min")
        one = self.src.read_text().replace(
            "wrdata /old/sp_typ_-40c_vdd1.62v.stability.dat kfacb\n", "")   # a single wrdata line left
        with self.assertRaises(SystemExit, msg="wrdata"):
            F.render_reference(one, self.run, self.fx.pdk, None, "sparse", "s21_db_min")

    def test_campaign_deck_puts_the_staged_paths_back_and_applies_the_variant(self):
        corner = corner_deck(1.62, "mos_tt", False)
        text = F.render_campaign(corner, self.netlist, self.fx.pdk, "1e-6", "klu", "as-run")
        self.assertEqual(text.splitlines()[:6], [
            "* klt sim -- generated corner deck, do not edit",
            f".lib {self.fx.pdk}/models/cornerHBT.lib hbt_typ",
            f".lib {self.fx.pdk}/models/cornerMOShv.lib mos_tt", f".include {self.netlist}",
            ".options klu reltol=1e-6 vntol=1e-9 abstol=1e-15", ".temp -40"])
        self.assertNotIn(JOB, text)
        self.assertNotIn("/opt/pdk", text)
        self.assertEqual(text.count(f"pre_osdi {self.fx.pdk}/osdi/"), 3)
        self.assertIn("\nalter vdd=1.62\nsp lin 11", text)
        first = F.render_campaign(corner, self.netlist, self.fx.pdk, None, "sparse", "op-first")
        self.assertIn("\nalter vdd=1.62\nop\nsp lin 11", first)
        self.assertNotIn(".options", first)
        forced = F.render_campaign(corner, self.netlist, self.fx.pdk, None, "sparse", "source-stepping")
        self.assertIn("\n.options no-opiter gminsteps=0\n.temp -40\n", forced)
        self.assertNotIn("\nop\n", forced)
        both = F.render_campaign(corner, self.netlist, self.fx.pdk, "1e-8", "klu", "source-stepping")
        self.assertIn(".options klu reltol=1e-8 vntol=1e-11 abstol=1e-18 no-opiter gminsteps=0", both)
        noise = F.render_campaign(corner_deck(1.8, "mos_fs", True), self.netlist, self.fx.pdk, None,
                                  "sparse", "op-first")
        self.assertIn("\nalter vdd=1.8\nop\nnoise v(nfout)", noise)

    def test_campaign_deck_without_its_staged_paths_is_refused(self):
        corner = corner_deck(1.62, "mos_tt", False)
        for broken, why in ((corner.replace("/inputs/cornerHBT.lib", "/inputs/other.lib"), "cornerHBT"),
                            (corner.replace("/inputs/netlist.cir", "/inputs/other.cir"), "netlist"),
                            (corner.replace("pre_osdi ", "preload "), "osdi"),
                            (corner.replace("alter vdd=1.62\n", "alter vdd=1.62 "), "alter")):
            with self.subTest(why), self.assertRaises(SystemExit):
                F.render_campaign(broken, self.netlist, self.fx.pdk, None, "sparse",
                                  "op-first" if why == "alter" else "as-run")
        with self.assertRaises(SystemExit, msg="temp"):
            F.render_campaign(corner.replace(".temp -40", ".temperature -40"), self.netlist, self.fx.pdk,
                              "1e-8", "sparse", "as-run")

    def test_find_corner_reads_the_label_through_the_pdk_sections(self):
        art = self.fx.corners / "grid__s_ctrl_a8__ideal__sp_band.artifacts"
        self.assertEqual(F.find_corner(art, "typ", -40.0, 1.62).name, "typ_mos_tt")
        for label, temp, vdd in (("sf", -40.0, 1.62), ("bcs", -40.0, 1.62),   # sf shares typ's HBT
                                 ("typ", -40.0, 1.8), ("typ", 27.0, 1.62)):   # section, not its MOS one
            with self.subTest(msg=(label, temp, vdd)), self.assertRaises(SystemExit, msg="need exactly one"):
                F.find_corner(art, label, temp, vdd)
        self.assertEqual(F.sections(corner_deck(1.8, "mos_fs", True)), ("hbt_typ", "mos_fs"))
        self.assertEqual(F.sections(REF_DECK.replace("@@MOS@@", "mos_fs")), ("hbt_typ", "mos_fs"))

    def test_a_reference_deck_of_another_corner_is_refused(self):
        self.fx.ref_snapshots.joinpath("sp_typ_-40c_vdd1.62v.spice").write_text(
            ref_deck("typ", -40, 1.62, "mos_fs"))
        with self.assertRaises(SystemExit, msg="different PDK sections"):
            F.build({"corner_label": "typ", "temp_c": -40.0, "vdd_v": 1.62, "column": "s21_db_min",
                     "replay_value": 0.0, "reference_value": 0.0},
                    {"corners": self.fx.corners, "snapshot": self.fx.snapshot,
                     "ref_snapshots": self.fx.ref_snapshots, "ref_corners": self.fx.ref_corners,
                     "pdk": self.fx.pdk}, self.out)


class Logs(unittest.TestCase):
    def test_timeout_preserves_partial_output(self):
        timeout = subprocess.TimeoutExpired("ngspice", F.DECK_TIMEOUT_S,
                                            output=b"printed value\n", stderr=b"solver note\n")
        with patch.object(F.subprocess, "run", side_effect=timeout):
            rc, log = F.real_solver(Path("."))
        self.assertIsNone(rc)
        self.assertIn("printed value\nsolver note", log)
        self.assertIn("did not finish within", log)

    def test_every_way_an_operating_point_can_be_reached(self):
        self.assertEqual(F.op_paths("Circuit: x\nNo. of Data Rows : 1\n"), ["newton"])
        self.assertEqual(F.op_paths("\n".join(GMIN)), ["dynamic_gmin"])
        self.assertEqual(F.op_paths("\n".join(TRANSIENT)), ["transient_op"])
        self.assertEqual(F.op_paths("\n".join(FAILED)), ["failed"])       # both failure lines, one solve
        self.assertEqual(F.op_paths("\n".join(FAILED + FAILED)), ["failed", "failed"])
        self.assertEqual(F.op_paths("Note: Starting source stepping\n"), ["unfinished"])
        self.assertEqual(F.op_paths("\n".join(GMIN + TRANSIENT)), ["dynamic_gmin", "transient_op"])
        self.assertEqual(F.op_paths("Note: Starting dynamic gmin stepping\nWarning: Dynamic gmin stepping failed\n"
                                    "Note: Starting true gmin stepping\nNote: True gmin stepping completed\n"
                                    "Note: Starting source stepping\nNote: Source stepping completed\n"),
                         ["gmin", "source_stepping"])

    def test_printed_values_echoes_and_op_line(self):
        log = ("s21_db_min = 1.18455785e+01\ninoise_spectrum = noise1.inoise_spectrum\nx = nan\n"
               "OP ic1 0.00386969 ic2 1 pdc 2\nNF lo 2.15296 2.09517\n NF mid 2.1526 2.09482 \nGAIN lo 11.9667\n")
        vals = F.printed_values(log)
        self.assertEqual(vals["s21_db_min"], 11.8455785)
        self.assertTrue(math.isnan(vals["inoise_spectrum"]) and math.isnan(vals["x"]))
        self.assertEqual(F.reference_echoes(log), {"op": ["OP ic1 0.00386969 ic2 1 pdc 2"],
                                                   "nf": ["NF lo 2.15296 2.09517", "NF mid 2.1526 2.09482"]})
        self.assertEqual(F.op_values(log), {"ic1": 0.00386969, "ic2": 1.0, "pdc": 2.0})
        self.assertEqual(F.op_values("nothing"), {})

    def test_table_is_read_the_way_the_parser_stores_it(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "inband.dat"
            p.write_text(table(10.4999995))
            self.assertAlmostEqual(F.table_s21_min_db(p), 10.4999995, places=8)
            p.write_text(table(10.5).replace("2.40000000e+09", "x", 1))
            with self.assertRaises(ValueError):
                F.table_s21_min_db(p)
            p.write_text(table(10.5).rsplit("\n", 2)[0] + "\n")
            with self.assertRaises(ValueError):
                F.table_s21_min_db(p)

    def test_fleet_agreement_at_the_fleet_print_precision(self):
        fleet = {"a": 1.18455785, "b": -96.191699, "c": 1.0, "d": math.nan}
        mine = {"a": 1.184557850451354, "b": -96.1916986, "c": 1.000000004, "d": math.nan}
        got = F.fleet_agreement(mine, fleet)
        self.assertEqual((got["reproduced"], got["n"], got["n_identical_at_print_precision"]),
                         (True, 4, 3))
        self.assertAlmostEqual(got["max_abs_diff"], 4.0e-7, places=12)
        self.assertFalse(F.fleet_agreement({**mine, "e": 5.0}, fleet)["reproduced"])      # an extra value
        self.assertFalse(F.fleet_agreement({**mine, "d": 1.0}, fleet)["reproduced"])      # where the fleet
        self.assertFalse(F.fleet_agreement({k: v for k, v in mine.items() if k != "c"}, fleet)["reproduced"])
        self.assertFalse(F.fleet_agreement({**mine, "b": -96.19}, fleet)["reproduced"])   # 1.7e-3 dB off
        self.assertTrue(F.fleet_agreement({**mine, "b": -96.19169}, fleet)["reproduced"])   # 9e-5 dB: 1e-6
        self.assertFalse(F.fleet_agreement({}, fleet)["reproduced"])        # this engine printed nothing
        self.assertFalse(F.fleet_agreement({}, {})["reproduced"])           # and neither did the fleet
        self.assertEqual(F.fleet_print(1.5), "1.50000000e+00")
        self.assertIsNone(F.fleet_print(math.nan))


class PlanAndVerdict(unittest.TestCase):
    def row(self, deck, solver, level, value, usable=True):
        return {"deck": deck, "solver": solver, "level": level, "usable": usable, "quantity_db": value,
                "name": F.run_name(deck, solver, level, "as-run"), "op_paths": ["newton"], "sequence": "as-run"}

    def test_plan_per_column(self):
        sp = F.plan("s21_db_min")
        self.assertEqual(len(sp), 12)
        self.assertEqual(sp[0], ("ref", "sparse", None, "as-run"))
        self.assertIn(("ref", "klu", "1e-8", "as-run"), sp)
        self.assertIn(("camp", "sparse", None, "source-stepping"), sp)
        nf = F.plan("nf290_db_3pt_worst")
        self.assertEqual(len(nf), 11)
        self.assertNotIn(("camp", "klu", "1e-8", "as-run"), nf)
        self.assertEqual([lv for _, s, lv, _ in nf if s == "sparse" and lv],
                         list(F.SP_SPARSE_LEVELS) + list(F.NF_SPARSE_LEVELS))
        self.assertEqual(F.run_name("camp", "sparse", None, "op-first"), "camp__sparse__default__op-first")
        self.assertEqual(F.run_name("ref", "klu", "1e-8", "as-run"), "ref__klu__1e-8__as-run")
        with self.assertRaises(SystemExit, msg="unsupported"):
            F.plan("s11_db_worst")

    def test_converged_value_needs_the_decks_to_agree_at_a_tight_level(self):
        rows = [self.row("camp", "klu", "1e-6", 1.0), self.row("camp", "klu", "1e-7", 1.0),
                self.row("camp", "klu", "1e-8", 1.0), self.row("ref", "klu", "1e-6", 1.0),
                self.row("ref", "klu", "1e-8", 1.0)]
        got = F.converged_value("s21_db_min", rows)
        self.assertEqual((got["level"], got["value_db"], got["deck_agreement_db"]), ("1e-8", 1.0, 0.0))
        rows[4]["quantity_db"] = 1.0 + 1e-6                  # the decks disagree at 1e-8 only
        self.assertEqual(F.converged_value("s21_db_min", rows)["level"], "1e-6")
        rows[4]["usable"] = False                             # the reference deck did not converge there
        self.assertEqual(F.converged_value("s21_db_min", rows)["level"], "1e-6")
        rows[3]["usable"] = False
        self.assertIsNone(F.converged_value("s21_db_min", rows))
        self.assertIsNone(F.converged_value("s21_db_min", [self.row("camp", "klu", "1e-8", 1.0)]))
        self.assertIsNone(F.converged_value("s21_db_min", []))

    def test_converged_noise_value_needs_two_levels_to_agree(self):
        rows = [self.row("camp", "sparse", "1e-7", 2.0), self.row("camp", "sparse", "1e-8", 2.0 + 5e-10)]
        got = F.converged_value("nf290_db_3pt_worst", rows)
        self.assertEqual(got["level"], "1e-8")
        self.assertAlmostEqual(got["value_db"], 2.0 + 5e-10, places=15)
        self.assertAlmostEqual(got["deck_agreement_db"], 5e-10, places=15)
        rows[1]["quantity_db"] = 2.0 + 5e-9                  # no two levels agree that closely
        self.assertIsNone(F.converged_value("nf290_db_3pt_worst", rows))
        rows = [self.row("camp", "sparse", "1e-6", 2.0), self.row("camp", "sparse", "1e-7", 2.0),
                self.row("camp", "sparse", "1e-8", 2.0, usable=False)]
        self.assertEqual(F.converged_value("nf290_db_3pt_worst", rows)["level"], "1e-7")
        rows[0]["usable"] = False                             # one level alone proves nothing
        self.assertIsNone(F.converged_value("nf290_db_3pt_worst", rows))
        rows = [self.row("camp", "klu", "1e-8", 2.0), self.row("camp", "klu", "1e-7", 2.0)]
        self.assertIsNone(F.converged_value("nf290_db_3pt_worst", rows))   # KLU never runs the noise deck

    def test_not_converged_reference_runs_report_how_far_they_moved(self):
        ref = {"deck": "ref", "usable": True, "quantity_db": 10.0, "op": {"ic1": 1.0, "pdc": 2.0}}
        rows = [ref, {"deck": "ref", "usable": False, "quantity_db": 10.001,
                      "op": {"ic1": 1.0 + 5e-4, "pdc": 2.0}},
                {"deck": "ref", "usable": False, "quantity_db": math.nan, "op": {}},
                {"deck": "camp", "usable": False, "quantity_db": 9.0, "op": {}}]
        got = F.not_converged_reference(ref, rows)
        self.assertEqual(got["n"], 1)
        self.assertAlmostEqual(got["value_movement_db_max"], 1e-3, places=12)
        self.assertAlmostEqual(got["printed_op_movement_rel_max"], 5e-4, places=12)
        self.assertEqual(F.not_converged_reference(ref, rows[:1]),
                         {"n": 0, "value_movement_db_max": None, "printed_op_movement_rel_max": None})


class Output(unittest.TestCase):
    def test_results_are_strict_json(self):
        doc = F.jsonable({"a": math.nan, "b": [1.0, math.inf, {"c": -math.nan}], "d": "x", "e": None})
        self.assertEqual(json.loads(json.dumps(doc, allow_nan=False)),
                         {"a": None, "b": [1.0, None, {"c": None}], "d": "x", "e": None})

    def test_paths_are_compressed_and_missing_numbers_are_named(self):
        self.assertEqual(F.paths_text(["source_stepping"] * 9), "source_stepping x9")
        self.assertEqual(F.paths_text(["dynamic_gmin", "transient_op"]), "dynamic_gmin then transient_op")
        self.assertEqual((F.fmt(None), F.fmt(math.nan), F.fmt(1.5), F.sgn(None), F.sgn(1e-5)),
                         ("n/a", "n/a", "1.500000000", "n/a", "+1.0000e-05"))

    def test_the_converged_value_is_described_by_what_backs_it(self):
        conv = {"value_db": 1.0, "solver": "klu", "level": "1e-8", "deck_agreement_db": 0.0,
                "comparison": "paired_decks", "comparison_level": "1e-8"}
        self.assertIn("the two decks agree within 0.0e+00 dB",
                      F.converged_text({"column": "s21_db_min", "tight": {"converged": conv}}))
        self.assertIn("the two decks agree", F.converged_text(
            {"column": "nf290_db_3pt_worst", "tight": {"converged": conv}}))
        conv = {**conv, "solver": "sparse", "comparison": "campaign_levels", "comparison_level": "1e-7"}
        self.assertIn("the reference deck has no converged solve here",
                      F.converged_text({"column": "nf290_db_3pt_worst", "tight": {"converged": conv}}))
        self.assertEqual(F.converged_text({"column": "s21_db_min", "tight": {"converged": None}}),
                         "not established")
        self.assertEqual(F.not_converged_text({"n": 0}), "")
        self.assertIn("moved by up to 1.0e-03 dB", F.not_converged_text(
            {"n": 2, "value_movement_db_max": 1e-3, "printed_op_movement_rel_max": 4e-4}))


if __name__ == "__main__":
    unittest.main()
