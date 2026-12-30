"""Unit tests for layout/lvs_committed_request.py (issue #230).

Pins the request that compares the layout with the committed design netlist
through the PDK's own runset: the reference is the netlist file itself
(as committed, `subckt-call` form), every value-only R/C/L card is bound to
its drawn PDK device with the realization's geometry or dropped as a
modeled loss, the substrate node is the ptap1 ties' rail, the bindings are
filed under the circuit klt's scan sees (`.TOP` for a commented xschem
wrapper), deck_vars is the run mode alone, and every malformed realization
fails loudly. Stdlib only: no klayout, klt, PDK or ngspice. Fixtures are
tiny inline netlists / realization.json files written to a temp repo root
and fed through build(cell_dir, deck, repo=...).

Run from the repo root:
    python3 -I -m unittest discover -s layout/tests -v
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import lvs_committed_request as lcr  # noqa: E402

NETLIST = """\
** sch_path: /x/design/lna.sch
**.subckt lna vdd vss rfin rfout
*.iopin vdd
XQ1 casc b1 e1 vss npn13G2 Nx=@UNIT
XM1 d g vdd vdd sg13_hv_pmos w=10u l=1u ng=1 m=1
Lc vdd lc_x 5n m=1
Rlc lc_x outn 7.67098 m=1
Le e1 vss 1n m=1
Rle e1 vss 153.42 m=1
Cin xin b1 100p m=1
Rseed vdd nc_a 10meg m=1
Rp nc_e vss 3.4k m=1
**.ends
.end
"""
SPEC = {
    "XQ1": {"pcell": "npn13G2", "params": {"Nx": "@nx"}},
    "XM1": {"pcell": "pmosHV", "params": {"w": "10u", "l": "1u", "ng": "1"}},
    "Lc": {"pcell": "inductor2", "params": {"w": "6.1u", "s": "3.29u", "d": "110.11u", "nr_r": 5}},
    "Le": {"pcell": "inductor2", "params": {"w": "8.22u", "s": "3.74u", "d": "123.12u", "nr_r": 2}},
    "Cin": {"pcell": "cmim", "params": {"w": "64.5u", "l": "64.5u"}, "count": 16, "mim_top": "b1"},
    "Rseed": {"pcell": "rhigh", "params": {"w": "0.5u", "l": "98.82u", "b": "33"},
              "lvs_runset": {"w": "0.5u", "l": "99.975u", "ps": "0.18u", "b": "33"}},
    "Rp": {"pcell": "rppd", "params": {"w": "1u", "l": "12.885u"}},
}
PHYSICAL = {
    "substrate_net": "sub",
    "wells": {"nw_a": ["XM1"]},
    "taps": [
        {"cell": "ptap1", "params": {"w": "80.950u", "l": "0.78u"}, "tie": "vss", "body": "sub"},
        {"cell": "ptap1", "params": {"w": "87.000u", "l": "0.78u"}, "tie": "vss", "body": "sub"},
        {"cell": "ntap1", "params": {"w": "44.46u", "l": "0.78u"}, "tie": "vdd", "body": "nw_a"},
    ],
}
DECK = "/pdk/ihp-sg13g2/libs.tech/klayout/tech/lvs/sg13g2.lvs"


class Base(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.repo = Path(self._tmp.name)
        self.cell = self.repo / "layout" / "cellx"
        self.cell.mkdir(parents=True)
        (self.repo / "design" / "netlist").mkdir(parents=True)
        (self.repo / "design/netlist/n.spice").write_text(NETLIST)

    def rz(self, spec=None, physical=PHYSICAL, modeled=None):
        return {
            "top_cell": "cellx",
            "netlist": "design/netlist/n.spice",
            "in_scope": json.loads(json.dumps(spec or SPEC)),
            "modeled_in_device": modeled if modeled is not None else {
                "Rlc": {"of": "Lc", "topology": "series", "reason": "t"},
                "Rle": {"of": "Le", "topology": "parallel", "reason": "t"},
            },
            "out_of_scope": {},
            "physical_only": json.loads(json.dumps(physical)),
        }

    def build(self, rz, deck=DECK, text=NETLIST):
        (self.repo / "design/netlist/n.spice").write_text(text)
        (self.cell / "realization.json").write_text(json.dumps(rz))
        return lcr.build(self.cell, deck, self.repo)

    def request(self, rz, **kw):
        return json.loads(self.build(rz, **kw).read_text())

    def assertDies(self, rz, fragment, **kw):
        (self.cell / "realization.json").write_text(json.dumps(rz))
        with self.assertRaises(SystemExit) as cm:
            lcr.build(self.cell, DECK, self.repo)
        self.assertIn(fragment, str(cm.exception))


class Request(Base):
    def test_reference_is_the_committed_netlist_itself(self):
        req = self.request(self.rz())
        self.assertEqual(req["schema"], "klt.lvs.request/1")
        self.assertEqual(req["engine"], "klayout-runset")
        self.assertEqual(req["layout"], {"file": "cellx.gds", "top": "cellx"})
        ref = req["reference"]
        self.assertEqual(ref["netlist"], os.path.relpath(self.repo / "design/netlist/n.spice", self.cell))
        self.assertEqual(ref["top"], "lna")
        self.assertEqual(ref["form"], "subckt-call")
        self.assertEqual(req["deck_file"], DECK)
        self.assertEqual(req["deck_vars"], {"run_mode": "deep"})
        self.assertNotIn("ignore_top_ports_mismatch", json.dumps(req))
        self.assertEqual(sorted(req), ["deck_file", "deck_vars", "engine", "hints", "layout", "reference", "schema"])
        self.assertEqual(sorted(ref), ["form", "ideal_passives", "netlist", "top"])

    def test_bindings_follow_the_drawn_geometry_in_netlist_order(self):
        b = self.request(self.rz())["reference"]["ideal_passives"][".TOP"]
        self.assertEqual(list(b), ["Lc", "Rlc", "Le", "Rle", "Cin", "Rseed", "Rp"])
        self.assertEqual(b["Lc"], {"model": "inductor", "substrate": "vss", "w": "6.1u", "s": "3.29u",
                                   "d": "110.11u", "nr_r": "5"})
        self.assertEqual(b["Cin"], {"model": "cap_cmim", "w": "64.5u", "l": "64.5u",
                                    "top": "b1", "m": 16})
        self.assertEqual(b["Rseed"], {"model": "rhigh", "substrate": "vss", "w": "0.5u", "l": "99.975u",
                                      "ps": "0.18u", "b": "33"})
        self.assertEqual(b["Rp"], {"model": "rppd", "substrate": "vss", "w": "1u", "l": "12.885u"})

    def test_a_single_unit_cap_states_its_plate_and_keeps_the_card_m(self):
        spec = json.loads(json.dumps(SPEC))
        del spec["Cin"]["count"]
        spec["Cin"]["mim_top"] = "xin"
        b = self.request(self.rz(spec=spec))["reference"]["ideal_passives"][".TOP"]
        self.assertEqual(b["Cin"], {"model": "cap_cmim", "w": "64.5u", "l": "64.5u", "top": "xin"})

    def test_modeled_losses_are_dropped_by_topology(self):
        b = self.request(self.rz())["reference"]["ideal_passives"][".TOP"]
        self.assertEqual(b["Rle"], {"drop": "open"})
        self.assertEqual(b["Rlc"], {"drop": "short"})

    def test_substrate_is_the_ptap1_tie_rail(self):
        phys = json.loads(json.dumps(PHYSICAL))
        for t in phys["taps"]:
            if t["cell"] == "ptap1":
                t["tie"] = "vdd"
        # the netlist must carry the rail for the binding to name it
        b = self.request(self.rz(physical=phys))["reference"]["ideal_passives"][".TOP"]
        self.assertEqual(b["Rp"]["substrate"], "vdd")

    def test_binding_scope_is_the_active_subckt_else_top(self):
        self.assertIn(".TOP", self.request(self.rz())["reference"]["ideal_passives"])
        active = NETLIST.replace("**.subckt", ".subckt").replace("**.ends", ".ends")
        self.assertIn("lna", self.request(self.rz(), text=active)["reference"]["ideal_passives"])

    def test_calls_and_mos_cards_are_left_to_the_conversion(self):
        b = self.request(self.rz())["reference"]["ideal_passives"][".TOP"]
        self.assertNotIn("XQ1", b)
        self.assertNotIn("XM1", b)

    def test_output_is_deterministic_and_newline_terminated(self):
        one = self.build(self.rz()).read_bytes()
        two = self.build(self.rz()).read_bytes()
        self.assertEqual(one, two)
        self.assertTrue(one.endswith(b"\n"))

    def test_relative_deck_path_refused(self):
        with self.assertRaises(SystemExit):
            self.build(self.rz(), deck="sg13g2.lvs")


class Ties(Base):
    PAIRS = [["vdd", "nw_a"], ["vss", "sub"]]

    def pairs(self, physical):
        return self.request(self.rz(physical=physical))["hints"]["layout_short_nets"]["nets"]

    def test_one_pair_per_distinct_tie_and_body(self):
        self.assertEqual(self.pairs(PHYSICAL), self.PAIRS)

    def test_row_order_and_a_repeated_row_do_not_change_the_pairs(self):
        phys = json.loads(json.dumps(PHYSICAL))
        phys["taps"] = list(reversed(phys["taps"])) + [phys["taps"][0], phys["taps"][2]]
        self.assertEqual(self.pairs(phys), self.PAIRS)

    def test_removing_a_pair_removes_its_assertion(self):
        phys = json.loads(json.dumps(PHYSICAL))
        phys["taps"] = [t for t in phys["taps"] if t["body"] != "nw_a"]
        self.assertEqual(self.pairs(phys), [["vss", "sub"]])

    def test_a_row_without_a_body_is_refused(self):
        phys = json.loads(json.dumps(PHYSICAL))
        del phys["taps"][2]["body"]
        self.assertDies(self.rz(physical=phys), "needs a tie and a different body")


class Refusals(Base):
    def test_no_taps_block(self):
        rz = self.rz(physical={"substrate_net": "sub", "wells": {"nw_a": ["XM1"]}, "taps": []})
        self.assertDies(rz, "physical_only.taps is missing")

    def test_ptap_rows_on_two_rails(self):
        phys = json.loads(json.dumps(PHYSICAL))
        phys["taps"][1]["tie"] = "vdd"
        self.assertDies(self.rz(physical=phys), "must tie one rail")

    def test_tie_rail_not_a_schematic_node(self):
        phys = json.loads(json.dumps(PHYSICAL))
        for t in phys["taps"]:
            if t["cell"] == "ptap1":
                t["tie"] = "gnd"
        self.assertDies(self.rz(physical=phys), "is not a schematic node")

    def test_passive_neither_drawn_nor_modeled(self):
        spec = json.loads(json.dumps(SPEC))
        del spec["Rp"]
        rz = self.rz(spec=spec)
        rz["out_of_scope"] = {"Rp": "left to a later issue"}
        self.assertDies(rz, "neither drawn nor modeled_in_device")

    def test_drawn_passive_without_a_binding(self):
        spec = json.loads(json.dumps(SPEC))
        spec["Rp"]["pcell"] = "res_metal"
        self.assertDies(self.rz(spec=spec), "no ideal_passives binding")

    def test_modeled_loss_with_an_unknown_topology(self):
        rz = self.rz(modeled={"Rlc": {"of": "Lc", "topology": "shunt", "reason": "t"},
                              "Rle": {"of": "Le", "topology": "parallel", "reason": "t"}})
        self.assertDies(rz, "topology must be parallel or series")

    def test_cap_without_a_drawn_top_plate(self):
        spec = json.loads(json.dumps(SPEC))
        del spec["Cin"]["mim_top"]
        self.assertDies(self.rz(spec=spec), "a cmim without mim_top")

    def test_partition_violation_still_fails(self):
        rz = self.rz()
        rz["modeled_in_device"] = {}
        self.assertDies(rz, "does not partition the netlist")


class Committed(unittest.TestCase):
    """The committed request, as the gate regenerates it."""

    def test_committed_request_deck_vars_are_the_run_mode_only(self):
        path = Path(__file__).resolve().parent.parent / "lna_core" / "lvs_committed_request.json"
        req = json.loads(path.read_text())
        self.assertEqual(req["deck_vars"], {"run_mode": "deep"})
        self.assertEqual(req["engine"], "klayout-runset")
        self.assertEqual(req["reference"]["form"], "subckt-call")
        self.assertEqual(req["reference"]["netlist"], "../../design/netlist/lna.spice")
        self.assertTrue(Path(req["deck_file"]).is_absolute())
        self.assertEqual(req["hints"], {"layout_short_nets": {"nets": [
            ["vdd", "nw_bias"], ["vdd", "nw_mis"], ["vss", "sub"]]}})


if __name__ == "__main__":
    unittest.main()
