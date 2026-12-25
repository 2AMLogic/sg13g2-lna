"""Drawn-passive variant generator and reducer checks (issue #707)."""
import copy
import importlib.util
import json
import unittest
from pathlib import Path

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
        self.assertIn("XRseed vdd nc_a vss rhigh w=0.5u l=98.82u b=33", text)
        self.assertIn("XCpin_0 xin vss cap_cmim w=20.375u l=20.375u", text)
        self.assertIn("XCin_0 b1 xin cap_cmim", text)  # mim_top first (PLUS)
        kept = [l for l in DUT.splitlines() if l[:1] not in ("R", "C")]
        self.assertTrue(set(kept) <= set(text.splitlines()))

    def test_netlist_card_listed_nowhere_fails(self):
        real = copy.deepcopy(REAL)
        del real["in_scope"]["Rtail"]
        with self.assertRaisesRegex(SystemExit, "Rtail is listed in none"):
            D.drawn_dut(DUT, real)

    def test_entry_without_netlist_card_fails(self):
        for section, name in (("in_scope", "Cpin"), ("modeled_in_device", "Rlc")):
            dut = "\n".join(l for l in DUT.splitlines() if not l.startswith(name + " "))
            with self.assertRaisesRegex(SystemExit, f"{section} entry {name} has no netlist card"):
                D.drawn_dut(dut, REAL)

    def test_requests_carry_passive_sections_and_resistor_osdi(self):
        req = D.drawn_request("x.spice", "op", D.COMBOS, D.GRADED)
        procs = req["corners"]["process"]
        self.assertEqual(len(procs), 27)
        self.assertNotIn("exclude", req)
        for p in procs:
            libs = [s["section"].split("_")[0] for s in p["sections"]]
            self.assertEqual(libs, ["hbt", "mos", "res", "cap"])
        self.assertIn(D.R3_OSDI, req["options"]["osdi_preload"])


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


if __name__ == "__main__":
    unittest.main()
