"""Unit tests for layout/lvs_runset_reference.py (issue #230).

Pins the runset-dialect projection: every node is the schematic's, the
modeled losses leave no card (a series loss shorts its inner node onto the
outer one), substrate-tied terminals and pmosHV bulks sit on the physical
nets the ties close, the MIM orientation is the drawn one, the rhigh card
carries the extractor's geometry, and every malformed physical_only /
mim_top / lvs_runset statement fails loudly. Stdlib only: no klayout, klt,
PDK or ngspice. Fixtures are tiny inline netlists / realization.json files
written to a temp repo root and fed through build(cell_dir, repo=...).

Run from the repo root:
    python3 -I -m unittest discover -s layout/tests -v
"""

from __future__ import annotations

import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import lvs_reference  # noqa: E402
import lvs_runset_reference as lrs  # noqa: E402

NETLIST = """\
** sch_path: /x/design/lna.sch
**.subckt lna vdd vss rfin rfout
*.iopin vdd
XQ1 casc b1 e1 vss npn13G2 Nx=@UNIT
XM1 d g vdd vdd sg13_hv_pmos w=10u l=1u ng=1 m=1
XM2 d g vdd vdd sg13_hv_pmos w=10u l=1u ng=1 m=1
XM3 es vbg vss vss sg13_hv_nmos w=10u l=1u ng=1 m=1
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
    "XM2": {"pcell": "pmosHV", "params": {"w": "10u", "l": "1u", "ng": "1"}},
    "XM3": {"pcell": "nmosHV", "params": {"w": "10u", "l": "1u", "ng": "1"}},
    "Lc": {"pcell": "inductor2", "params": {"w": "6.1u", "s": "3.29u", "d": "110.11u", "nr_r": 5}},
    "Le": {"pcell": "inductor2", "params": {"w": "8.22u", "s": "3.74u", "d": "123.12u", "nr_r": 2}},
    "Cin": {"pcell": "cmim", "params": {"w": "64.5u", "l": "64.5u"}, "count": 16, "mim_top": "b1"},
    "Rseed": {"pcell": "rhigh", "params": {"w": "0.5u", "l": "98.82u", "b": "33"},
              "lvs_runset": {"w": "0.5u", "l": "99.975u", "ps": "0.18u", "b": "33"}},
    "Rp": {"pcell": "rppd", "params": {"w": "1u", "l": "12.885u"}},
}
PHYSICAL = {
    "substrate_net": "sub",
    "wells": {"nw_a": ["XM1"], "nw_b": ["XM2"]},
    "taps": [
        {"cell": "ptap1", "params": {"w": "80.950u", "l": "0.78u"}, "tie": "vss", "body": "sub"},
        {"cell": "ntap1", "params": {"w": "44.46u", "l": "0.78u"}, "tie": "vdd", "body": "nw_a"},
    ],
}


class Base(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.repo = Path(self._tmp.name)
        self.cell = self.repo / "cellx"
        self.cell.mkdir()
        (self.repo / "n.spice").write_text(NETLIST)
        (self.cell / "cellx.provenance.json").write_text(json.dumps({"nx": 8}))

    def rz(self, modeled=None, physical=PHYSICAL, spec=None):
        return {
            "top_cell": "cellx",
            "netlist": "n.spice",
            "in_scope": json.loads(json.dumps(spec or SPEC)),
            "modeled_in_device": modeled if modeled is not None else {
                "Rlc": {"of": "Lc", "topology": "series", "reason": "t"},
                "Rle": {"of": "Le", "topology": "parallel", "reason": "t"},
            },
            "out_of_scope": {},
            "physical_only": json.loads(json.dumps(physical)),
        }

    def build(self, rz):
        (self.cell / "realization.json").write_text(json.dumps(rz))
        return lrs.build(self.cell, self.repo)

    def cards(self, text):
        return {l.split()[0]: l.split() for l in text.splitlines()
                if l and not l.startswith((".", "*"))}

    def assertDies(self, rz, fragment):
        (self.cell / "realization.json").write_text(json.dumps(rz))
        with self.assertRaises(SystemExit) as cm:
            lrs.build(self.cell, self.repo)
        self.assertIn(fragment, str(cm.exception))


class Projection(Base):
    def test_cards_follow_the_runset_dialect(self):
        c = self.cards(self.build(self.rz()).read_text())
        self.assertEqual(c["QQ1"], "QQ1 casc b1 e1 sub npn13G2 le=900n we=70n m=1 nx=8".split())
        self.assertEqual(c["MM1"], "MM1 d g vdd nw_a sg13_hv_pmos w=10u l=1u ng=1 m=1".split())
        self.assertEqual(c["MM3"], "MM3 es vbg vss sub sg13_hv_nmos w=10u l=1u ng=1 m=1".split())
        self.assertEqual(c["RRp"], "RRp nc_e vss sub rppd w=1u l=12.885u m=1".split())
        self.assertEqual(c["RRseed"],
                         "RRseed vdd nc_a sub rhigh w=0.5u l=99.975u ps=0.18u b=33 m=1".split())
        self.assertEqual(c["CCin"], "CCin b1 xin cap_cmim w=64.5u l=64.5u m=16".split())
        self.assertEqual(c["LLc"], "LLc vdd outn sub inductor w=6.1u s=3.29u d=110.11u nr_r=5".split())
        self.assertEqual(c["LLe"], "LLe e1 vss sub inductor w=8.22u s=3.74u d=123.12u nr_r=2".split())
        self.assertEqual(c["RPTAP1"], "RPTAP1 vss sub ptap1 w=80.950u l=0.78u".split())
        self.assertEqual(c["RNTAP2"], "RNTAP2 vdd nw_a ntap1 w=44.46u l=0.78u".split())

    def test_modeled_losses_emit_no_card(self):
        c = self.cards(self.build(self.rz()).read_text())
        self.assertNotIn("Rlc", c)
        self.assertNotIn("Rle", c)
        self.assertNotIn("lc_x", " ".join(" ".join(v) for v in c.values()))

    def test_series_loss_inner_node_is_renamed_everywhere(self):
        c = self.cards(self.build(self.rz()).read_text())
        self.assertEqual(c["LLc"][1:3], ["vdd", "outn"])

    def test_header_names_source_digest_and_runset(self):
        text = self.build(self.rz()).read_text()
        digest = hashlib.sha256(NETLIST.encode()).hexdigest()
        self.assertIn(f"* source: n.spice sha256:{digest}", text)
        self.assertIn("libs.tech/klayout/tech/lvs/sg13g2.lvs", text)
        self.assertIn(".SUBCKT lna vdd vss rfin rfout", text)
        self.assertTrue(text.rstrip().endswith(".ENDS lna"))

    def test_every_schematic_node_survives_except_the_shorted_inner_node(self):
        models = {"npn13G2", "sg13_hv_pmos", "sg13_hv_nmos", "rhigh", "rppd", "cap_cmim",
                  "inductor", "ptap1", "ntap1"}
        nodes = {t for v in self.cards(self.build(self.rz()).read_text()).values()
                 for t in v[1:] if "=" not in t} - models
        self.assertEqual(nodes, {"vdd", "vss", "casc", "b1", "e1", "d", "g",
                                 "outn", "xin", "nc_a", "nc_e", "vbg", "es",
                                 "sub", "nw_a", "nw_b"})

    def test_cap_orientation_follows_mim_top(self):
        rz = self.rz()
        rz["in_scope"]["Cin"]["mim_top"] = "xin"
        c = self.cards(self.build(rz).read_text())
        self.assertEqual(c["CCin"][1:3], ["xin", "b1"])

    def test_is_deterministic(self):
        self.assertEqual(self.build(self.rz()).read_bytes(), self.build(self.rz()).read_bytes())


class Rejections(Base):
    def test_missing_physical_only_block(self):
        self.assertDies(self.rz(physical=None), "physical_only")

    def test_well_naming_an_undrawn_or_non_pmos_instance(self):
        rz = self.rz()
        rz["physical_only"]["wells"]["nw_c"] = ["XM3"]
        self.assertDies(rz, "not a drawn pmosHV")

    def test_pmos_outside_every_well(self):
        rz = self.rz()
        rz["physical_only"]["wells"]["nw_b"] = []
        self.assertDies(rz, "exactly one well")

    def test_pmos_in_two_wells(self):
        rz = self.rz()
        rz["physical_only"]["wells"]["nw_a"].append("XM2")
        self.assertDies(rz, "exactly one well")

    def test_well_net_colliding_with_a_schematic_instance(self):
        rz = self.rz()
        rz["physical_only"]["wells"]["Rp"] = ["XM2"]
        self.assertDies(rz, "bad well net")

    def test_well_net_colliding_with_a_schematic_node(self):
        rz = self.rz()
        rz["physical_only"]["wells"]["d"] = rz["physical_only"]["wells"].pop("nw_a")
        self.assertDies(rz, "bad well net")

    def test_substrate_net_colliding_with_a_schematic_node(self):
        rz = self.rz()
        rz["physical_only"]["substrate_net"] = "vss"
        self.assertDies(rz, "substrate_net must be a net name that is no schematic node")

    def test_substrate_net_colliding_with_a_schematic_instance(self):
        rz = self.rz()
        rz["physical_only"]["substrate_net"] = "Rp"
        self.assertDies(rz, "substrate_net must be a net name that is no schematic node")

    def test_tap_tying_the_wrong_body(self):
        rz = self.rz()
        rz["physical_only"]["taps"][0]["body"] = "nw_a"
        self.assertDies(rz, "a ptap1 ties 'sub'")

    def test_tap_tie_net_not_a_schematic_node(self):
        rz = self.rz()
        rz["physical_only"]["taps"][0]["tie"] = "gnd"
        self.assertDies(rz, "not a schematic node")

    def test_tap_without_geometry(self):
        rz = self.rz()
        del rz["physical_only"]["taps"][0]["params"]["l"]
        self.assertDies(rz, "params must carry w and l")

    def test_mim_top_not_one_of_the_schematic_nodes(self):
        rz = self.rz()
        rz["in_scope"]["Cin"]["mim_top"] = "outn"
        self.assertDies(rz, "mim_top")

    def test_series_loss_on_a_node_other_devices_use(self):
        rz = self.rz()
        (self.repo / "n.spice").write_text(NETLIST.replace("Rlc lc_x outn", "Rlc vdd outn"))
        self.assertDies(rz, "only a private node can be shorted")

    def test_series_loss_sharing_no_node_with_its_device(self):
        rz = self.rz()
        (self.repo / "n.spice").write_text(NETLIST.replace("Rlc lc_x outn", "Rlc xin outn"))
        self.assertDies(rz, "exactly one shared node")

    def test_series_loss_of_a_non_inductor(self):
        rz = self.rz(modeled={
            "Rp": {"of": "Rseed", "topology": "series", "reason": "t"},
            "Rlc": {"of": "Lc", "topology": "series", "reason": "t"},
            "Rle": {"of": "Le", "topology": "parallel", "reason": "t"},
        })
        rz["in_scope"].pop("Rp")
        (self.repo / "n.spice").write_text(NETLIST.replace("Rp nc_e vss", "Rp nc_a nc_e"))
        self.assertDies(rz, "must be 'of' an inductor card")

    def test_partition_violation_still_fails(self):
        rz = self.rz()
        del rz["modeled_in_device"]["Rle"]
        self.assertDies(rz, "does not partition")

    def test_pyCell_without_a_runset_device(self):
        rz = self.rz()
        rz["in_scope"]["Rp"]["pcell"] = "via_stack"
        self.assertDies(rz, "no runset device")


class SubcktHeader(unittest.TestCase):
    def test_commented_xschem_export(self):
        self.assertEqual(lrs._subckt_header("**.subckt lna a b\n**.ends\n.end", "cellx"),
                         [".subckt", "lna", "a", "b"])

    def test_plain_directive(self):
        self.assertEqual(lrs._subckt_header(".SUBCKT top x\n", "cellx"), [".subckt", "top", "x"])

    def test_iopin_fallback_names_the_top_cell(self):
        self.assertEqual(lrs._subckt_header("*.iopin vdd\n*.iopin vss\n", "cellx"),
                         [".subckt", "cellx", "vdd", "vss"])

    def test_no_ports_at_all(self):
        with self.assertRaises(SystemExit):
            lrs._subckt_header("R1 a b 1k\n", "cellx")


class SharedParams(unittest.TestCase):
    """Card parameters are decoded by the one parser lvs_reference.py
    validates with (issue #728); a local copy could read a card differently."""

    def test_is_the_shared_parser(self):
        self.assertIs(lrs._params, lvs_reference._params)


class CommittedRequest(unittest.TestCase):
    """The one deck var the committed runset request may set is the run mode:
    switches that relax the compare (ignore_top_ports_mismatch among them) are
    the signoff owner's call."""

    def test_deck_vars_are_the_run_mode_only(self):
        path = Path(__file__).resolve().parent.parent / "lna_core" / "lvs_runset_request.json"
        self.assertEqual(json.loads(path.read_text()).get("deck_vars"), {"run_mode": "deep"})


if __name__ == "__main__":
    unittest.main()
