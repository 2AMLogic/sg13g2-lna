"""Unit tests for layout/lvs_reference.py (issue #109).

Pins the scope-partition check, the m>1 rejection and the per-class card
rewrites. Stdlib only: no klayout, klt, PDK or ngspice. Fixtures are tiny
inline netlists / realization.json files written to a temp repo root and fed
through build(cell_dir, repo=...).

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

NETLIST = """\
* test netlist
XQ1 c b e s npn13G2 Nx=2
XM1 d g s bb sg13_hv_pmos w=1.005u l=0.45u ng=1 m=1
R1 a b 330 m=1
C1 a c 100p m=1
.end
"""

SPEC = {
    "XQ1": {"pcell": "npn13G2"},
    "XM1": {"pcell": "pmosHV"},
    "R1": {"pcell": "rppd", "params": {"l": "2u", "w": "0.5u"}},
    "C1": {"pcell": "cmim"},
}


class Base(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.repo = Path(self._tmp.name)
        self.cell = self.repo / "cellx"
        self.cell.mkdir()

    def run_build(self, netlist=NETLIST, in_scope=None, out_of_scope=(), spec=None, modeled=()):
        (self.repo / "n.spice").write_bytes(netlist.encode())
        names = list(SPEC) if in_scope is None else in_scope
        spec = spec or SPEC
        rz = {
            "top_cell": "top",
            "netlist": "n.spice",
            "in_scope": {k: spec[k] for k in names},
            "out_of_scope": list(out_of_scope),
        }
        if modeled:
            rz["modeled_in_device"] = {k: {"of": "X", "reason": "t"} for k in modeled}
        (self.cell / "realization.json").write_text(json.dumps(rz))
        out = lvs_reference.build(self.cell, repo=self.repo)
        return out.read_text().splitlines()


class TestCards(Base):
    def test_named_passive_values(self):
        for card in ("R1 a b r=330 m=1", "C1 a b C=100p m=1", "L1 a b l=1n m=1"):
            with self.subTest(card=card):
                tokens = card.split()
                self.assertEqual(lvs_reference.parse_netlist_text(card), {tokens[0]: tokens})

    def test_minimal_cell_cards(self):
        netlist = NETLIST.replace("\n", "\r\n")  # source hash includes the original line endings
        lines = self.run_build(netlist)
        sha = hashlib.sha256(netlist.encode()).hexdigest()
        self.assertEqual(lines[1], f"* source: n.spice sha256:{sha}")
        self.assertEqual(
            lines[5:],
            [
                "QQ1 c b e s npn13G2 NE=2",
                "MM1 d g s bb pfet L=0.45U W=1.005U",
                "RR1 a b 330 rppd L=2U W=0.5U",
                "CC1 a c 100P cap_cmim",
                ".END",
            ],
        )

    def test_nmos_class_and_letter_prefix(self):
        nl = "XM2 d g s b sg13_hv_nmos w=2u l=0.5u m=1\nR1 a b 1k\n"
        lines = self.run_build(nl, ["XM2", "R1"], spec=SPEC | {"XM2": {"pcell": "nmosHV"}})
        self.assertEqual(lines[5], "MM2 d g s b nfet L=0.5U W=2U")
        self.assertTrue(lines[6].startswith("RR1 a b 1k rppd"))

    def test_rhigh_meander_card(self):
        # issue #346: a 10 MOhm seed resistor is an rhigh meander, class rhigh
        nl = "Rseed vdd nc_a 10meg m=1\n"
        spec = {"Rseed": {"pcell": "rhigh", "params": {"l": "98.82u", "w": "0.5u", "b": "33"}}}
        lines = self.run_build(nl, ["Rseed"], spec=spec)
        self.assertEqual(lines[5], "RRseed vdd nc_a 10meg rhigh L=98.82U W=0.5U")

    def test_nx_defaults_to_one(self):
        lines = self.run_build("XQ1 c b e s npn13G2\n", ["XQ1"])
        self.assertEqual(lines[5], "QQ1 c b e s npn13G2 NE=1")

    def test_renamed_bjt_uses_its_declared_class(self):
        nl = "XMIRROR c b e s npn13G2 Nx=8 // Nx=1\n"
        lines = self.run_build(nl, ["XMIRROR"], spec={"XMIRROR": SPEC["XQ1"]})
        self.assertEqual(lines[5], "QMIRROR c b e s npn13G2 NE=8")

    def test_renamed_mos_requires_both_dimensions(self):
        for name in ("Xamp", "XQcustom"):
            nl = f"{name} d g s b sg13_hv_pmos w=1u\n"
            with self.subTest(name=name), self.assertRaisesRegex(SystemExit, f"{name}: expected MOS parameters"):
                self.run_build(nl, [name], spec={name: SPEC["XM1"]})

    def test_parse_without_realization_uses_the_subcircuit_model(self):
        nl = "XMIRROR c b e s NPN13G2 Nx=8\nXamp a b filter\n"
        self.assertEqual(list(lvs_reference.parse_netlist_text(nl)), ["XMIRROR", "Xamp"])
        with self.assertRaisesRegex(SystemExit, "Xamp: expected MOS parameters"):
            lvs_reference.parse_netlist_text("Xamp d g s b SG13_HV_NMOS l=1u\n")

    def test_non_u_length_rejected(self):
        nl = "XM1 d g s b sg13_hv_pmos w=1m l=0.45u\n"
        with self.assertRaises(SystemExit):
            self.run_build(nl, ["XM1"])

    def test_duplicate_instance_rejected(self):
        with self.assertRaises(SystemExit) as cm:
            self.run_build(NETLIST + "R1 x y 1k\n")
        self.assertIn("duplicate", str(cm.exception))


class TestPartition(Base):
    def test_name_in_both_rejected(self):
        with self.assertRaises(SystemExit) as cm:
            self.run_build(out_of_scope=["R1"])
        self.assertIn("in both=['R1']", str(cm.exception))

    def test_unassigned_instance_rejected(self):
        with self.assertRaises(SystemExit) as cm:
            self.run_build(NETLIST + "R9 p q 1k\n")
        self.assertIn("unassigned=['R9']", str(cm.exception))

    def test_stale_name_rejected(self):
        spec = SPEC | {"R7": {"pcell": "rppd", "params": {"l": "1u", "w": "1u"}}}
        with self.assertRaises(SystemExit) as cm:
            self.run_build(in_scope=list(SPEC) + ["R7"], spec=spec)
        self.assertIn("not-in-netlist=['R7']", str(cm.exception))

    def test_stale_out_of_scope_rejected(self):
        with self.assertRaises(SystemExit) as cm:
            self.run_build(out_of_scope=["Rgone"])
        self.assertIn("not-in-netlist=['Rgone']", str(cm.exception))

    def test_out_of_scope_instance_omitted(self):
        lines = self.run_build(in_scope=["XQ1", "XM1", "C1"], out_of_scope=["R1"])
        self.assertFalse(any(l.startswith("RR1") for l in lines))


class TestModeledInDevice(Base):
    """Issue #347: the third partition category."""

    def test_modeled_instance_omitted_and_listed(self):
        lines = self.run_build(in_scope=["XQ1", "XM1", "C1"], modeled=["R1"])
        self.assertFalse(any(l.startswith("RR1") for l in lines))
        self.assertIn("* modeled_in_device (no card): R1", lines)

    def test_in_scope_and_modeled_rejected(self):
        with self.assertRaises(SystemExit) as cm:
            self.run_build(modeled=["R1"])
        self.assertIn("in both=['R1']", str(cm.exception))

    def test_modeled_and_out_of_scope_rejected(self):
        with self.assertRaises(SystemExit) as cm:
            self.run_build(in_scope=["XQ1", "XM1", "C1"], modeled=["R1"], out_of_scope=["R1"])
        self.assertIn("in both=['R1']", str(cm.exception))

    def test_unassigned_with_modeled_present_rejected(self):
        with self.assertRaises(SystemExit) as cm:
            self.run_build(NETLIST + "R9 p q 1k\n", in_scope=["XQ1", "XM1", "C1"], modeled=["R1"])
        self.assertIn("unassigned=['R9']", str(cm.exception))

    def test_stale_modeled_rejected(self):
        with self.assertRaises(SystemExit) as cm:
            self.run_build(in_scope=list(SPEC), modeled=["Rgone"])
        self.assertIn("not-in-netlist=['Rgone']", str(cm.exception))


    def test_inductor_drawn_but_no_card(self):
        nl = NETLIST + "L1 p q 1n m=1\n"
        spec = SPEC | {"L1": {"pcell": "inductor2", "params": {}}}
        lines = self.run_build(nl, list(SPEC) + ["L1"], spec=spec)
        self.assertFalse(any(l.split()[0] in ("L1", "LL1") for l in lines if not l.startswith("*")))
        self.assertIn("L1", lines[2])


class TestMos(Base):
    def test_m_gt_1_rejected(self):
        nl = "XM1 d g s b sg13_hv_pmos w=1u l=0.45u ng=1 m=2\n"
        with self.assertRaises(SystemExit) as cm:
            self.run_build(nl, ["XM1"])
        self.assertIn("m>1", str(cm.exception))


class TestOrdering(Base):
    def test_netlist_order_not_realization_order(self):
        lines = self.run_build(in_scope=list(reversed(list(SPEC))))
        names = [l.split()[0] for l in lines[5:-1]]
        self.assertEqual(names, ["QQ1", "MM1", "RR1", "CC1"])
        # (letter is prepended after the X is stripped: XQ1 -> QQ1, R1 -> RR1)
        # the scope header echoes realization order, proving the input was reversed
        self.assertIn("in_scope: C1, R1, XM1, XQ1", lines[2])


if __name__ == "__main__":
    unittest.main()
