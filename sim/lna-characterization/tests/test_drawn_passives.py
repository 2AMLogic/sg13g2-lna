"""Drawn-passive variant generator and reducer checks (issue #707)."""
import argparse
import contextlib
import copy
import csv
import importlib.util
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

HERE = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location("drawn_passives", HERE / "drawn_passives.py")
D = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(D)

REAL = json.loads(D.REALIZATION.read_text())
DUT = D.V.dut_subckt("design", None)


class Generator(unittest.TestCase):
    def test_every_drawn_rc_is_replaced_and_nothing_else(self):
        text = D.drawn_dut(DUT, REAL)
        left = [l.split()[0] for l in text.splitlines() if l[:1] in ("R", "C")]
        self.assertEqual(left, ["Rle", "Rlc", "Rlb"])
        self.assertEqual(sum(l.startswith("XCin_") for l in text.splitlines()), 16)
        self.assertIn("XRbleed xout vss vss rhigh w=0.5u l=33.715u", text)
        self.assertIn("XRseed vdd nc_a vss rhigh w=0.5u l=98.82u b=33", text)
        self.assertIn("XCpin_0 xin vss cap_cmim w=20.375u l=20.375u", text)
        self.assertIn("XCin_0 b1 xin cap_cmim", text)  # mim_top first (PLUS)
        kept = [l for l in DUT.splitlines() if l[:1] not in ("R", "C")]
        self.assertTrue(set(kept) <= set(text.splitlines()))

    def test_bleed_comparison_accounts_for_partial_cells_and_resistor_corners(self):
        with (D.RECORDS / "20261228-201432-48dd4a83-summary.csv").open(newline="") as stream:
            rows = [r for r in csv.DictReader(stream) if r["drawing"] == "rhigh-w0p5"]
        reference = {D.V.norm_key(r["corner_label"], r["temp_c"], r["vdd_v"]): float(r["s22_db_worst"])
                     for r in rows if r["s22_db_worst"]}
        cells = {rc: {} for rc in D.COMBOS}
        for k, value in reference.items():
            cells["typ", "typ"][k] = {"s22_db_worst": value + 1e-5, "ic1": 0.003}
        k = D.GRADED[0]
        cells["typ", "typ"][k]["s22_db_worst"] += 0.001
        cells["bcs", "typ"][k] = {"ic1": 0.004}
        cells["wcs", "typ"][k] = {"s22_db_worst": -15}
        output = D.bleed_comparison(cells)
        data = [line for line in output if line.startswith(tuple(f"| {c}/" for c in D.GRADED_LABELS))]
        self.assertEqual(len(data), 27)
        self.assertIn(" | no | 4 / 3 / unsolved |", data[0])
        self.assertIn("unsolved / ", data[0])
        self.assertIn(" / -15 |", data[0])
        self.assertEqual(sum(" | yes | " in line for line in data), 25)
        self.assertEqual(sum(" | — | — | " in line for line in data), 1)

    def test_indented_card_is_still_partition_checked(self):
        dut = DUT.replace("\nRle ", "\n  Rextra rfin vss 10k m=1\nRle ")
        self.assertNotEqual(dut, DUT)
        with self.assertRaisesRegex(SystemExit, "Rextra is listed in none"):
            D.drawn_dut(dut, REAL)

    def test_netlist_card_listed_nowhere_fails(self):
        real = copy.deepcopy(REAL)
        del real["in_scope"]["Rtail"]
        with self.assertRaisesRegex(SystemExit, "Rtail is listed in none"):
            D.drawn_dut(DUT, real)

    def test_entry_without_netlist_card_fails(self):
        for section, name in (("in_scope", "Cpin"), ("modeled_in_device", "Rlc"), ("in_scope", "rnew")):
            real = copy.deepcopy(REAL)
            if name == "rnew":
                real[section][name] = real[section]["Rbleed"]
            dut = "\n".join(l for l in DUT.splitlines() if not l.startswith(name + " "))
            with self.assertRaisesRegex(SystemExit, f"{section} entry {name} has no netlist card"):
                D.drawn_dut(dut, real)

    def test_lowercase_resistor_drives_a_resistance_probe(self):
        real = copy.deepcopy(REAL)
        real["in_scope"]["rbleed"] = real["in_scope"].pop("Rbleed")
        dut = DUT.replace("Rbleed ", "rbleed ")
        self.assertIn("Xrbleed ", D.drawn_dut(dut, real))
        with patch.object(D.V, "dut_subckt", return_value=dut):
            _, measurements = D.probe_inputs(real)
        self.assertIn({"name": "r_rbleed", "expr": "-1/real(i(vrbleed))", "unit": "Ohm"}, measurements)
        self.assertNotIn("c_rbleed", {entry["name"] for entry in measurements})

    def test_requests_carry_passive_sections_and_resistor_osdi(self):
        req = D.drawn_request("x.spice", "op", D.COMBOS, D.GRADED)
        procs = req["corners"]["process"]
        self.assertEqual(len(procs), 27)
        self.assertNotIn("exclude", req)
        for p in procs:
            libs = [s["section"].split("_")[0] for s in p["sections"]]
            self.assertEqual(libs, ["hbt", "mos", "res", "cap"])
        self.assertIn(D.R3_OSDI, req["options"]["osdi_preload"])

    def test_smoke_selects_one_cell_in_every_request(self):
        inputs = {stem: req for stem, _, req in D.campaign_inputs(smoke=True)}
        self.assertEqual(set(inputs), set(D.STEMS))
        for stem, req in inputs.items():
            with self.subTest(stem=stem):
                axes = req["corners"]
                self.assertEqual(len(axes["process"]), 1)
                self.assertEqual(axes["supply_v"], {"vdd": [1.8]})
                self.assertEqual(axes["temperature_c"], [27])
                self.assertFalse(req.get("exclude"))
        self.assertEqual(inputs["probe"]["corners"]["process"],
                         [{"name": "r-typ_c-typ", "sections": D.rc_sections("typ", "typ")}])


class Reducer(unittest.TestCase):
    def test_control_rule(self):
        key = D.GRADED[0]
        n, bad, _ = D.compare_control({key: {"a": 1.0 + 1e-8, "b": 0.0}}, {key: {"a": 1.0, "b": 0.0}})
        self.assertEqual((n, bad), (2, []))
        self.assertEqual(len(D.compare_control({key: {"a": 1.001}}, {key: {"a": 1.0}})[1]), 1)

    def test_probe_check_detects_a_corner_that_did_not_arrive(self):
        step = {"bcs": 0.9, "typ": 1.0, "wcs": 1.1}
        probe = {D.V.norm_key(D.combo_name(r, c), t, 1.8): {"r_x": step[r], "c_x": step[c]}
                 for r, c in D.COMBOS for t in D.V.TEMPS}
        self.assertEqual(D.check_probe(probe, ["r_x", "c_x"]), [])
        for v in probe.values():
            v["r_x"] = 1.0
        self.assertTrue(D.check_probe(probe, ["r_x"]))

    def test_reference_covers_the_graded_box(self):
        ref = D.load_reference()
        self.assertTrue(set(D.GRADED) <= set(ref))
        self.assertAlmostEqual(ref[D.V.norm_key("bcs", -40, 1.98)]["s11_db_worst"], -11.11244, places=4)


class ReduceEndToEnd(unittest.TestCase):
    """cmd_reduce on a synthetic campaign in klt sim's report shape: the
    committed ideal values as the control, a slightly shifted copy as the
    drawn variant, an ordered probe."""

    RID = "20990101-000000-abcdef0"

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.cdir = root / "corners" / self.RID
        self.sdir = root / "netlist-snapshots" / self.RID
        self.rec = root / "records"
        for d in (self.cdir, self.sdir, self.rec):
            d.mkdir(parents=True)
        for stem in D.STEMS:
            sources = "".join(f"* {p.relative_to(D.REPO).as_posix()} sha256 {D.V.sha256(p)}\n"
                              for p in (D.V.LIVE_NETLIST, D.REALIZATION))
            (self.sdir / f"{stem}.spice").write_text(f"* deck {stem}\n{sources}")
        self.ref = D.load_reference()
        self.reports = {stem: self.build(stem) for stem in D.STEMS}
        self.nominal = D.V.norm_key("typ", 27, 1.80)
        # One S22 miss: the nominal cell at the worst capacitor and resistor corners.
        worst = self.reports["drawn_sp_band"]
        for m in self.corner("drawn_sp_band", D.proc_name("typ", "wcs", "wcs"))["measurements"]:
            if m["name"] == "s22_db_worst":
                m["value"] = -9.5
        self.write_all()

    def ideal(self, an, key):
        """The committed value of every measurement; op at 125 C (the committed
        slice ran no op request) borrows the 27 C one, as the reducer's control does."""
        out = {}
        for m in D.V.measurements(an):
            out[m["name"]] = self.ref.get(key, {}).get(m["name"], self.ref.get((key[0], 27.0, key[2]), {}).get(m["name"], 0.5))
        return out

    def build(self, stem):
        if stem == "probe":
            names = [m["name"] for m in D.probe_inputs(REAL)[1]]
            step = {"bcs": 0.9, "typ": 1.0, "wcs": 1.1}
            cells = {(D.combo_name(r, c), float(t), 1.8): {n: (1e3 if n[0] == "r" else 1e-10) * step[r if n[0] == "r" else c]
                                                         for n in names}
                     for r, c in D.COMBOS for t in D.V.TEMPS}
        else:
            an = stem.split("_", 1)[1]
            cells = {k: self.ideal(an, k) for k in D.GRADED} if stem.startswith("control_") else {}
            if not cells:
                for r, c in D.COMBOS:
                    for k in D.GRADED:
                        vals = self.ideal(an, k)
                        if "ic1" in vals:  # bias up with both corners, drawn typ/typ included
                            vals["ic1"] *= 1 + 1e-4 + 1e-3 * D.RC.index(r) + 5e-4 * D.RC.index(c)
                        if "s22_db_worst" in vals:
                            vals["s22_db_worst"] += 0.3 * D.RC.index(r) + 0.6 * D.RC.index(c)
                        cells[(D.proc_name(k[0], r, c),) + k[1:]] = vals
        libs, osdi = D.MODEL_INPUTS[stem]
        return {
            "schema_version": 4, "status": "pass",
            "environment": {"backend": {"resolved": "local", "source": "flag", "requested": "local"},
                            "netlist_closure": [{"sha256": D.V.sha256(self.sdir / f"{stem}.spice"), "scope": "external"}],
                            "corner_section_libs": [{"name": n, "sha256": "0" * 64} for n in sorted(libs)],
                            "osdi_preload": [{"name": n, "sha256": "0" * 64} for n in sorted(osdi)]},
            "diagnostics": [{"severity": "warning", "code": "model_bin_range_preflight"}],
            "corners": [{"corner_id": f"{p}/{v}V/{t}C", "process": p, "supply_v": {"vdd": v}, "temperature_c": t,
                         "status": "pass",
                         "measurements": [{"name": n, "value": x, "unit": "", "status": "pass"} for n, x in vals.items()],
                         "diagnostics": [{"severity": "info", "code": "dc_homotopy_recovery"}] if vals.get("ic1", 0) > 4e-3 else []}
                        for (p, t, v), vals in cells.items()],
        }

    def write(self, stem):
        (self.cdir / f"{stem}.report.json").write_text(json.dumps(self.reports[stem]))

    def write_all(self):
        for stem in D.STEMS:
            self.write(stem)

    def corner(self, stem, proc, temp=27, vdd=1.8):
        return next(c for c in self.reports[stem]["corners"] if c["process"] == proc and c["temperature_c"] == temp
                    and c["supply_v"]["vdd"] == vdd)

    def reduce(self):
        D.cmd_reduce(argparse.Namespace(corners_dir=str(self.cdir), records_dir=str(self.rec), record_id=self.RID,
                                        provenance="- **Runner**: synthetic test", runner_version=None, snapshots_dir=None))

    def md(self):
        return (self.rec / f"{self.RID}.md").read_text()

    def rows(self, name):
        with open(self.rec / f"{self.RID}-{name}.csv", newline="") as f:
            return list(csv.DictReader(f))

    def test_complete_campaign_writes_the_record(self):
        self.reduce()
        md = self.md()
        self.assertIn("DERIVED VARIANT: drawn PDK resistors and MIM capacitors", md)
        self.assertIn("**REPRODUCED**: 27 cells", md)
        self.assertIn("deck hash equal to its `netlist-snapshots/%s/` deck): **PASS**" % self.RID, md)
        self.assertIn("capacitors the converse), at -40, 27 and 125 C: **PASS**", md)
        self.assertIn("- **Runner**: synthetic test", md)
        self.assertIn("| `Cin` | cmim w=64.5u l=64.5u x16 | 90 pF | 100 pF | 110 pF |", md)
        self.assertIn("| `R3b` | rppd w=1u l=1.005u x1 | 900 Ohm | 1000 Ohm | 1100 Ohm |", md)
        for title, key in D.KEY_CELLS:
            self.assertIn(f"### {title}: {D.V.cell_text(key)}", md)
        self.assertIn("| mu min 10M-30G | 27 | 1.00000037 .. 1.00000037 |", md)  # the margin over 1 stays visible
        # limit rows: a miss is counted as it stands, the negative-resistance check included
        self.assertIn("| S22 < -10 dB | 0 | 0 / 27 | **1 MISS** / 243 | 0 | -9.5 (typ/27C/1.80V, wcs/wcs) |", md)
        self.assertIn("| max abs(S22) < 1 | 0 | 0 / 27 | 0 / 243 | 0 | 0.999999631 (typ/-40C/1.62V, typ/typ) |", md)
        self.assertIn("| I_C1 <= 4.5 mA | 0 | 0 / 27 | 0 / 243 | 0 | 4.16384 mA (bcs/-40C/1.98V, wcs/wcs) |", md)
        self.assertIn("**0 of the 243 drawn cells**: every analysis returned every cell.", md)
        self.assertIn("The ideal-passive reference already misses cells of `NF < 1.5 dB` (27 of 27): those rows' drawn counts", md)
        self.assertIn("| `drawn_op` | 243 | 243 | 88 | {\"dc_homotopy_recovery\": 88} | model_bin_range_preflight |", md)
        self.assertIn("- `cap_cmim` has no substrate terminal", md)
        self.assertIn("Ideal values for `ic1`, `pdc` come from the same-campaign control", md)

        summary, compare, probe = self.rows("summary"), self.rows("compare"), self.rows("probe")
        self.assertEqual((len(summary), len(compare), len(probe)), (27 + 243, 243, 27))
        self.assertEqual(summary[0]["variant"], "control_ideal_passives")
        self.assertEqual(summary[0]["status"], "pass")
        self.assertEqual({r["status"] for r in summary[27:]}, {"op=pass;sp_band=pass;sp_stab=pass;noise=pass"})
        row = next(r for r in compare if (r["res_corner"], r["cap_corner"], r["corner_label"], r["temp_c"], r["vdd_v"])
                   == ("typ", "typ", "typ", "27.0", "1.8"))
        self.assertAlmostEqual(float(row["d_ic1"]), 1e-4 * float(row["ideal_ic1"]), places=15)
        self.assertEqual(float(row["d_s22_db_worst"]), 0.0)
        # the 125 C slice carries no op columns: the ideal there is the same-campaign control's
        hot = next(r for r in compare if (r["res_corner"], r["cap_corner"], r["temp_c"]) == ("typ", "typ", "125.0"))
        self.assertNotEqual(hot["ideal_pdc"], "")
        self.assertEqual({(r["res_corner"], r["cap_corner"], r["temp_c"]) for r in probe},
                         {(r, c, str(t)) for r, c in D.COMBOS for t in D.V.TEMPS})

    def refused(self, message):
        """The reduction fails, says why on stderr and publishes nothing."""
        err = io.StringIO()
        with contextlib.redirect_stderr(err), self.assertRaisesRegex(SystemExit, "no record written"):
            self.reduce()
        self.assertIn(message, err.getvalue())
        self.assertEqual(list(self.rec.iterdir()), [])

    def test_changed_design_source_is_refused(self):
        deck = self.sdir / "drawn_op.spice"
        deck.write_text(deck.read_text().replace(D.V.sha256(D.REALIZATION), "0" * 64))
        self.refused("drawn_op.spice: not generated from the current layout/lna_core/realization.json")

    def test_batch_report_without_worker_evidence_is_refused(self):
        env = self.reports["drawn_op"]["environment"]
        env["backend"] = {"resolved": "batch"}
        env["remote"] = {}  # the client's own lists and closure are still there
        self.write("drawn_op")
        self.refused("drawn_op: corner-section libs loaded []")
        self.assertIsNone(D.deck_sha256(self.reports["drawn_op"]))

    def test_control_outside_the_rule_fails_the_record(self):
        next(m for m in self.corner("control_noise", "typ")["measurements"] if m["name"] == "nf290_db_mid")["value"] += 1e-3
        self.write("control_noise")
        self.refused("control differs from the committed reference")

    def test_unordered_probe_fails_the_record(self):
        for c in self.reports["probe"]["corners"]:
            for m in c["measurements"]:
                if m["name"].startswith("r_"):
                    m["value"] = 1.0
        self.write("probe")
        self.refused("own-axis corners not ordered bcs<typ<wcs")

    def test_missing_drawn_cell_writes_nothing(self):
        report = self.reports["drawn_noise"]
        report["corners"].remove(self.corner("drawn_noise", D.proc_name("wcs", "bcs", "wcs"), -40, 1.62))
        self.write("drawn_noise")
        with self.assertRaisesRegex(SystemExit, "no record written"):
            self.reduce()
        self.assertFalse((self.rec / f"{self.RID}.md").exists())

    def test_wrong_models_or_deck_fails_the_record(self):
        env = self.reports["drawn_op"]["environment"]
        env["corner_section_libs"] = [x for x in env["corner_section_libs"] if x["name"] != "cornerCAP.lib"]
        env["netlist_closure"][0]["sha256"] = "f" * 64
        self.write("drawn_op")
        self.refused("drawn_op: corner-section libs loaded ['cornerHBT.lib', 'cornerMOShv.lib', 'cornerRES.lib'], "
                     "expected ['cornerCAP.lib', 'cornerHBT.lib', 'cornerMOShv.lib', 'cornerRES.lib']")
        self.refused("drawn_op: ran deck sha256 " + "f" * 64)

    def abort(self, stem, proc, temp=27, vdd=1.8, codes=("nonconvergence", "singular_matrix", "timestep_too_small")):
        """Mark a corner the way klt reports an analysis ngspice aborted."""
        self.abort_corner(self.corner(stem, proc, temp, vdd), codes)
        self.write(stem)

    @staticmethod
    def abort_corner(corner, codes):
        corner["status"] = "error"
        corner["diagnostics"] = [{"severity": "error", "code": c} for c in codes + ("analysis_aborted",)]
        for m in corner["measurements"]:
            m["value"], m["status"] = None, "error"

    def test_unsolved_drawn_cells_are_reported_not_counted(self):
        self.abort("drawn_op", D.proc_name("wcs", "bcs", "typ"), 27, 1.62)
        self.abort("drawn_sp_band", D.proc_name("wcs", "bcs", "typ"), 27, 1.62)
        self.abort("drawn_noise", D.proc_name("typ", "typ", "typ"), -40, 1.8)
        self.reduce()  # no exit: an unsolved drawn cell is a finding, not a failed reduction
        md = self.md()
        self.assertIn("**2 of the 243 drawn cells** have no result in at least one analysis.", md)
        self.assertIn("A figure from an aborted analysis is not a miss and is not counted as one", md)
        self.assertIn("| wcs/27C/1.62V | bcs/typ | op, sp_band |", md)
        self.assertIn("| typ/-40C/1.80V | typ/typ | noise |", md)
        self.assertIn("(VDD 1.62/1.8 V, -40/27 C, HBT+MOS typ/wcs) and on 2 of 9 resistor/capacitor combinations.", md)
        self.assertIn("| S22 < -10 dB | 0 | 0 / 27 | **1 MISS** / 242 | 1 | -9.5 (typ/27C/1.80V, wcs/wcs) |", md)
        self.assertIn("| NF < 1.5 dB | 27 | 26 / 26 | **242 MISS** / 242 | 1 | 4.37794 (wcs/125C/1.98V, typ/typ) |", md)
        self.assertIn("typ/typ: 26 of 27 cells solved in every analysis; 2 of 9 combinations have a cell missing a result.", md)
        self.assertIn("(26 of 27 cells solved in every analysis).", md)
        self.assertIn("| `drawn_op` | 243 | 242 | 89 |", md)
        self.assertIn("| `drawn_sp_band` | 243 | 242 |", md)
        binding = md[md.index("### binding S22 and gain: wcs/125C/1.62V"):]
        binding = binding[:binding.index("### binding NF")]
        self.assertNotIn("not solved", binding)  # a hot cell: every combination solved there
        summary = {r["status"] for r in self.rows("summary")[27:]}
        self.assertIn("op=unsolved;sp_band=unsolved;sp_stab=pass;noise=pass", summary)
        self.assertIn("op=pass;sp_band=pass;sp_stab=pass;noise=unsolved", summary)
        row = next(r for r in self.rows("compare") if (r["corner_label"], r["temp_c"], r["vdd_v"], r["res_corner"]) == ("wcs", "27.0", "1.62", "bcs"))
        self.assertEqual((row["status"], row["ic1"], row["d_ic1"]), ("op=unsolved;sp_band=unsolved;sp_stab=pass;noise=pass", "", ""))
        self.assertTrue(row["ideal_ic1"])  # the ideal column stands even where the drawn cell has no result
        self.assertEqual(len(self.rows("compare")), 243)
        self.assertEqual(len(self.rows("summary")), 27 + 243)  # one row per cell, partial ones included
        # an analysis that solved keeps its figures at a cell where another did not
        partial = next(r for r in self.rows("compare") if (r["corner_label"], r["temp_c"], r["vdd_v"], r["res_corner"], r["cap_corner"])
                       == ("typ", "-40.0", "1.8", "typ", "typ"))
        self.assertEqual((partial["nf290_db_worst"], partial["d_nf290_db_worst"]), ("", ""))
        self.assertTrue(partial["s22_db_worst"] and partial["ic1"] and partial["mu_min"])

    def test_zero_measured_cells_render_unavailable_ranges_and_worst(self):
        corners = self.reports["drawn_noise"]["corners"]
        for corner in corners:
            if corner["process"].endswith("_r-typ_c-typ"):
                self.abort_corner(corner, ("nonconvergence",))
        self.write("drawn_noise")
        self.reduce()
        self.assertIn("| NF 290 K, worst [dB] | 0 | unavailable | unavailable | unavailable |", self.md())
        self.assertIn("| NF < 1.5 dB | 27 | 0 / 0 | **216 MISS** / 216 | 27 |", self.md())
        for corner in corners:
            self.abort_corner(corner, ("nonconvergence",))
        self.write("drawn_noise")
        self.reduce()
        self.assertIn("| NF < 1.5 dB | 27 | 0 / 0 | 0 / 0 | 243 | unavailable |", self.md())
        self.assertEqual(len(self.rows("compare")), 243)
        self.assertTrue(all(row["nf290_db_worst"] == "" and row["s22_db_worst"] for row in self.rows("compare")))

    def test_render_failure_keeps_existing_outputs(self):
        self.reduce()
        before = {path.name: path.read_bytes() for path in self.rec.iterdir()}
        self.abort("drawn_noise", D.proc_name("typ", "typ", "typ"))
        with patch.object(D, "_f", side_effect=ValueError("cannot format measurement")):
            with self.assertRaisesRegex(ValueError, "cannot format measurement"):
                self.reduce()
        self.assertEqual({path.name: path.read_bytes() for path in self.rec.iterdir()}, before)

    def test_unsolved_control_cell_or_other_failure_writes_nothing(self):
        self.abort("control_op", "typ")
        err = io.StringIO()
        with contextlib.redirect_stderr(err), self.assertRaisesRegex(SystemExit, "no record written"):
            self.reduce()
        self.assertIn("control: unsolved cell", err.getvalue())  # the control must be complete
        self.assertFalse((self.rec / f"{self.RID}.md").exists())

    def test_errored_cell_without_a_solver_abort_writes_nothing(self):
        corner = self.corner("drawn_op", D.proc_name("typ", "typ", "typ"))
        corner["status"] = "error"
        corner["diagnostics"] = [{"severity": "error", "code": "engine_killed"}]
        self.write("drawn_op")
        with self.assertRaisesRegex(SystemExit, "no record written"):
            self.reduce()
        self.assertFalse((self.rec / f"{self.RID}.md").exists())

    def test_recovered_cell_keeps_its_warning_and_is_solved(self):
        corner = self.corner("control_op", "typ")
        corner["diagnostics"] = [{"severity": "warning", "code": "nonconvergence"},
                                 {"severity": "info", "code": "dc_homotopy_recovery"}]
        self.write("control_op")
        self.reduce()
        self.assertIn("**0 of the 243 drawn cells**", self.md())

    def test_fleet_report_is_read_from_the_runner(self):
        """A fleet report names what the runner loaded under environment.remote;
        the runner's list is the one checked, not the client's request."""
        report = self.reports["drawn_sp_stab"]
        env = report["environment"]
        libs, osdi = D.MODEL_INPUTS["drawn_sp_stab"]
        env["backend"] = {"resolved": "batch", "source": "flag", "requested": "batch"}
        env["remote"] = {"runner_corner_section_libs": [{"name": n, "sha256": "1" * 64} for n in sorted(libs)],
                         "runner_osdi_preload": [{"name": n, "sha256": "1" * 64} for n in sorted(osdi - {"r3_cmc.osdi"})],
                         "runner_netlist_closure": [{"sha256": D.V.sha256(self.sdir / "drawn_sp_stab.spice")}],
                         "netlist_closure_verified_by": "worker"}
        self.assertEqual(D.loaded_names(report, "libs"), libs)
        self.assertEqual(D.deck_sha256(report), D.V.sha256(self.sdir / "drawn_sp_stab.spice"))
        self.write("drawn_sp_stab")
        self.refused("drawn_sp_stab: OSDI models preloaded ['mosvar.osdi', 'psp103.osdi', 'psp103_nqs.osdi'], "
                     "expected ['mosvar.osdi', 'psp103.osdi', 'psp103_nqs.osdi', 'r3_cmc.osdi']")


if __name__ == "__main__":
    unittest.main()
