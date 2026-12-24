"""Top-level-assembly invariants (issue #228). Stdlib only; no PDK, no
KLayout -- generate.py and item2_envelope.py import clean without pya.

Run from the repo root:
    python3 -I -m unittest layout.tests.test_assembly -v

Covers the three things the assembly could get silently wrong:

* the port list: realization.json's ``ports.list`` must be exactly the
  netlist's ``*.iopin`` ports, so a renamed or added port fails here (and
  generate.py itself fails the same way at draw time);
* the partition: every netlist instance in exactly one of in_scope /
  modeled_in_device / out_of_scope, and out_of_scope empty (full scope --
  the precondition for the item-2 citation);
* the channel geometry: TopMetal2 spine spacing (2*stub_half + 2.0 um) and
  the landing-guard window covering the measured via-stack pads.
"""

from __future__ import annotations

import hashlib
import inspect
import io
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr
from pathlib import Path

LAYOUT = Path(__file__).resolve().parent.parent
REPO = LAYOUT.parent
sys.path[:0] = [str(LAYOUT), str(LAYOUT / "tests")]
import item2_envelope as item2  # noqa: E402
import lvs_reference  # noqa: E402
from lna_core import generate  # noqa: E402
from test_router_pin_collision import _Canvas  # noqa: E402


def _rz() -> dict:
    return json.loads((LAYOUT / "lna_core" / "realization.json").read_text())


class Ports(unittest.TestCase):
    def test_realization_ports_are_the_netlist_iopins(self):
        netlist = REPO / _rz()["netlist"]
        self.assertEqual(
            generate._netlist_ports(netlist), ["vdd", "vss", "rfin", "rfout"]
        )
        self.assertEqual(_rz()["ports"]["list"], ["vdd", "vss", "rfin", "rfout"])


class Partition(unittest.TestCase):
    def test_partition_is_exact_and_scope_is_full(self):
        rz = _rz()
        cards = lvs_reference.parse_netlist(REPO / rz["netlist"])
        self.assertEqual(lvs_reference.partition_diff(rz, cards), ([], [], []))
        # full scope: the item-2 / item-3 / item-4 scope guard's precondition
        self.assertFalse(rz["out_of_scope"])

    def test_modeled_entries_name_their_device_and_reason(self):
        for name, entry in _rz()["modeled_in_device"].items():
            self.assertIn(entry["of"], _rz()["in_scope"], f"{name}: loss of an undrawn device")
            self.assertIn(entry["topology"], ("series", "parallel"))
            self.assertTrue(entry["reason"].strip(), f"{name}: no reason recorded")


class AssemblyChannel(unittest.TestCase):
    """The Router instance draw_assembly builds (TopMetal2 spines over
    TopMetal1 trunks), on a recording canvas like the bias-channel tests."""

    def _router(self, pins):
        cv = _Canvas()
        rt = generate.Router(
            cv,
            -440.0,
            pitch=8.0,
            stub_ld=generate.TOPMETAL2,
            trunk_ld=generate.TOPMETAL1,
            stub_half=2.0,
            trunk_half=2.0,
            min_space=generate.TOPMETAL2_MIN_SPACE,
        )
        for net, x in pins:
            rt.pin(net, x, 0.0)
        return cv, rt

    def test_spines_closer_than_topmetal2_pitch_raise(self):
        cv, rt = self._router([("a", 0.0), ("a", 50.0), ("b", 5.9), ("b", 60.0)])
        with self.assertRaises(SystemExit) as cm:
            rt.route()
        self.assertEqual(cv.calls, 0)
        self.assertIn("collide", str(cm.exception))

    def test_spines_at_topmetal2_pitch_are_legal(self):
        _, rt = self._router([("a", 0.0), ("a", 50.0), ("b", 6.0), ("b", 60.0)])
        rt.route()

    def test_same_net_spines_may_share_x(self):
        _, rt = self._router([("a", 1.0), ("a", 1.0), ("b", 40.0), ("b", 60.0)])
        rt.route()

    def test_two_terminal_net_is_routed_not_rejected(self):
        _, rt = self._router([("a", 0.0), ("a", 50.0)])
        rt.route()

    def test_landing_guard_window_covers_measured_via_pads(self):
        # 2x2 via_stack pads measured +-1.93 um on TopMetal1/TopMetal2
        self.assertGreaterEqual(generate._LANDING_HALF, 1.93)
        # every assembly landing bottom layer sits below TopMetal2 in the chain
        chain = generate._STACK_CHAIN
        self.assertEqual(chain[0], "Metal1")
        self.assertEqual(chain[-1], "TopMetal2")
        for ld in ("Metal1", "Metal2", "Metal3", "Metal5", "TopMetal1"):
            self.assertLess(chain.index(ld), chain.index("TopMetal2"))


class _Pya:
    """The sliver of the pya API that Canvas.pcell touches (the tests run
    without klayout)."""

    class Layout:
        def __init__(self):
            self.dbu = 0.001
            self.placed = []

        def create_cell(self, name, lib=None, params=None):
            self.placed.append(name)
            return _Pya.Cell()

        def layer(self, a, b):
            return a * 1024 + b

    class Cell:
        def bbox(self):
            return _Pya.Box()

        def cell_index(self):
            return 0

        def shapes(self, layer):
            return []

        def insert(self, *args):
            pass

    class Box:
        def empty(self):
            return False

    class Trans:
        def __init__(self, *args):
            pass

    class CellInstArray:
        def __init__(self, *args):
            pass


class PhysicalRealization(unittest.TestCase):
    """generate.check_physical_realization (issue #230): realization.json's
    physical_only ties and the cmim mim_top fields must say exactly what the
    generator drew, or generate.py fails before the GDS is written -- the
    comparison is the last step of draw(), after the assembly. A tap PyCell is
    recorded by the very call that draws it (Canvas.pcell), cannot be drawn
    without the net it ties and the body it ties to, and is the only cell
    that takes them."""

    def setUp(self):
        self.rz = _rz()
        self.taps = [
            {"cell": t["cell"], "params": dict(t["params"]), "tie": t["tie"], "body": t["body"]}
            for t in self.rz["physical_only"]["taps"]
        ]
        self.caps = {i: s["mim_top"] for i, s in self.rz["in_scope"].items() if s.get("pcell") == "cmim"}

    def test_committed_realization_matches_its_own_statement(self):
        generate.check_physical_realization(self.rz, list(reversed(self.taps)), self.caps)

    def test_committed_ties_are_what_the_drawing_call_records(self):
        for t in self.rz["physical_only"]["taps"]:
            self.assertEqual(generate.tie_record(t["cell"], t["params"], t["tie"], t["body"]),
                             {k: t[k] for k in ("cell", "params", "tie", "body")})

    def test_canvas_records_a_tap_as_it_draws_it(self):
        cv = generate.Canvas(_Pya, "top")
        cv.pcell("ptap1", {"w": "80.950u", "l": "0.78u"}, 1.0, 2.0, tie="vss", body="sub")
        cv.pcell("nmosHV", {"w": "10u", "l": "1u"}, 0.0, 0.0)
        self.assertEqual(cv.taps, [{"cell": "ptap1", "params": {"w": "80.950u", "l": "0.78u"},
                                    "tie": "vss", "body": "sub"}])
        self.assertEqual(cv.ly.placed, ["top", "ptap1", "nmosHV"])

    def test_an_unstated_tap_is_refused_before_it_is_drawn(self):
        for cell in generate.TAP_CELLS:
            for tie, body in ((None, None), ("vdd", None), (None, "nw")):
                cv = generate.Canvas(_Pya, "top")
                with self.assertRaises(SystemExit) as cm:
                    cv.pcell(cell, {"w": "31.68u", "l": "0.78u"}, 0.0, 0.0, tie=tie, body=body)
                self.assertIn("is a tap", str(cm.exception))
                self.assertEqual(cv.ly.placed, ["top"])
                self.assertEqual(cv.taps, [])

    def test_a_tie_on_a_non_tap_cell_is_refused_before_it_is_drawn(self):
        for tie, body in (("vdd", None), (None, "sub"), ("vss", "sub")):
            cv = generate.Canvas(_Pya, "top")
            with self.assertRaises(SystemExit) as cm:
                cv.pcell("nmosHV", {"w": "10u", "l": "1u"}, 0.0, 0.0, tie=tie, body=body)
            self.assertIn("is no tap", str(cm.exception))
            self.assertEqual(cv.ly.placed, ["top"])
            self.assertEqual(cv.taps, [])

    def test_the_ties_are_compared_after_every_drawing_step(self):
        # Whatever records a tie, the comparison must come after it: the call
        # order inside draw() is what makes "every recorded tie was compared" true.
        src = inspect.getsource(generate.draw)
        self.assertLess(src.index("draw_assembly(cv, terms, ports)"), src.index("check_physical_realization("))
        self.assertEqual(src.count("check_physical_realization("), 1)

    def test_tap_width_disagreement_fails(self):
        self.taps[0]["params"]["w"] = "80.951u"
        with self.assertRaises(SystemExit) as cm:
            generate.check_physical_realization(self.rz, self.taps, self.caps)
        self.assertIn("physical_only.taps", str(cm.exception))

    def test_missing_tap_fails(self):
        with self.assertRaises(SystemExit):
            generate.check_physical_realization(self.rz, self.taps[1:], self.caps)

    def test_tap_on_the_wrong_rail_fails(self):
        self.taps[0]["tie"] = "vdd"
        with self.assertRaises(SystemExit):
            generate.check_physical_realization(self.rz, self.taps, self.caps)

    def test_mim_top_disagreement_fails(self):
        self.caps["Cin"] = "xin"
        with self.assertRaises(SystemExit) as cm:
            generate.check_physical_realization(self.rz, self.taps, self.caps)
        self.assertIn("Cin", str(cm.exception))

    def test_cmim_without_mim_top_fails(self):
        del self.caps["Cbref"]
        with self.assertRaises(SystemExit):
            generate.check_physical_realization(self.rz, self.taps, self.caps)

    def test_missing_physical_only_block_fails(self):
        del self.rz["physical_only"]
        with self.assertRaises(SystemExit):
            generate.check_physical_realization(self.rz, self.taps, self.caps)

    def test_every_cmim_and_pmos_is_stated(self):
        cmims = {i for i, s in self.rz["in_scope"].items() if s.get("pcell") == "cmim"}
        self.assertEqual(set(self.caps), cmims)
        pmos = {i for i, s in self.rz["in_scope"].items() if s.get("pcell") == "pmosHV"}
        wells = {i for v in self.rz["physical_only"]["wells"].values() for i in v}
        self.assertEqual(wells, pmos)
        nmos = {i for i, s in self.rz["in_scope"].items() if s.get("pcell") == "nmosHV"}
        self.assertTrue(nmos)  # bulks on the substrate net by rule, no well row


class Item2Envelope(unittest.TestCase):
    """item2_envelope.py derives its pass from the committed bytes."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        cell = self.tmp / "layout" / "lna_core"
        cell.mkdir(parents=True)
        for name in ("lna_core.gds", "lna_core.provenance.json", "realization.json"):
            shutil.copy(LAYOUT / "lna_core" / name, cell / name)
        netlist = Path(_rz()["netlist"])
        self.netlist = self.tmp / netlist
        self.netlist.parent.mkdir(parents=True)
        shutil.copy(REPO / netlist, self.netlist)
        self.cell = cell

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def assert_refuses(self, reason=None):
        with redirect_stderr(io.StringIO()) as err:
            self.assertEqual(item2.main(["item2_envelope.py", str(self.tmp)]), 1)
        self.assertRegex(err.getvalue(), r"^item2_envelope: \S")
        if reason is not None:
            self.assertIn(reason, err.getvalue())
        self.assertFalse((self.cell / "item2.envelope.json").exists())

    def test_envelope_pins_the_committed_gds(self):
        self.assertEqual(item2.main(["item2_envelope.py", str(self.tmp)]), 0)
        out = self.cell / "item2.envelope.json"
        self.assertEqual(out.read_bytes(), (LAYOUT / "lna_core" / out.name).read_bytes())
        env = json.loads(out.read_text())
        gds_sha = hashlib.sha256((self.cell / "lna_core.gds").read_bytes()).hexdigest()
        self.assertEqual(env["kind"], "generic")
        self.assertEqual(env["t1_item"], 2)
        self.assertEqual(env["status"], "pass")
        self.assertEqual(env["provenance"]["input"]["role"], "layout")
        self.assertEqual(env["provenance"]["input"]["content_hash"], f"sha256:{gds_sha}")
        self.assertEqual(
            env["provenance"]["regeneration"]["regenerated_hash"], f"sha256:{gds_sha}"
        )

    def test_stale_provenance_refuses_and_writes_nothing(self):
        prov = json.loads((self.cell / "lna_core.provenance.json").read_text())
        prov["gds_sha256"] = "0" * 64
        (self.cell / "lna_core.provenance.json").write_text(json.dumps(prov))
        self.assert_refuses("re-hashes")

    def test_partial_scope_refuses_and_writes_nothing(self):
        rz = json.loads((self.cell / "realization.json").read_text())
        rz["out_of_scope"]["XQ1"] = rz["in_scope"].pop("XQ1")
        (self.cell / "realization.json").write_text(json.dumps(rz))
        self.assert_refuses("1 out_of_scope")

    def test_unassigned_netlist_instance(self):
        with self.netlist.open("a") as f:
            f.write("Rextra a b 1k\n")
        self.assert_refuses("unassigned=['Rextra']")

    def test_cli_preserves_envelope_on_incomplete_device_card(self):
        original = self.netlist.read_text().splitlines()
        out = self.cell / "item2.envelope.json"
        out.write_bytes(b"prior envelope\n")
        for card in (
            "R3b", "Cin", "Le", "XQ1", "XMa",
            "Rle e1 vss m=1",
            "R3b bref b1 r= m=1",
            "Cin xin b1 r=100p",
            "Le e1 m=1 l=1n",
            "Cin xin b1 ; missing value",
            "XQ1 casc b1 e1 vss Nx=8",
            "XQ1 casc b1 e1 vss npn13G2 Nx=",
            "XMa nc_a nc_b vdd vdd sg13_hv_pmos w=10u $ l=1u",
            "R3b bref b1 // missing value",
            "Cin xin b1// missing value",
            "Le e1 vss // 1n",
            "XQ1 casc b1 e1 vss // npn13G2 Nx=8",
            "XMa nc_a nc_b vdd vdd sg13_hv_pmos w=10u // l=1u",
        ):
            instance = card.split()[0]
            with self.subTest(card=card):
                lines = [card if line.startswith(instance + " ") else line for line in original]
                self.netlist.write_text("\n".join(lines) + "\n")
                result = subprocess.run(
                    [sys.executable, "-I", str(LAYOUT / "item2_envelope.py"), str(self.tmp)],
                    capture_output=True, text=True,
                )
                self.assertEqual(result.returncode, 1)
                self.assertTrue(result.stderr.startswith("item2_envelope:"), result.stderr)
                self.assertIn(instance, result.stderr)
                self.assertEqual(out.read_bytes(), b"prior envelope\n")

    def test_renamed_mos_still_requires_dimensions(self):
        rz = _rz()
        rz["in_scope"]["XQcustom"] = rz["in_scope"].pop("XMa")
        (self.cell / "realization.json").write_text(json.dumps(rz))
        lines = self.netlist.read_text().splitlines()
        for i, line in enumerate(lines):
            if line.startswith("XMa "):
                lines[i] = line.replace("XMa ", "XQcustom ").replace(" l=1u", "")
        self.netlist.write_text("\n".join(lines) + "\n")
        self.assert_refuses("XQcustom: expected MOS parameters w and l")

    def test_summary_names_the_declared_netlist(self):
        rz = _rz()
        renamed = self.netlist.rename(self.netlist.with_name("rev2.spice"))
        rz["netlist"] = renamed.relative_to(self.tmp).as_posix()
        (self.cell / "realization.json").write_text(json.dumps(rz))
        self.assertEqual(item2.main(["item2_envelope.py", str(self.tmp)]), 0)
        summary = json.loads((self.cell / "item2.envelope.json").read_text())["summary"]
        self.assertIn(rz["netlist"], summary)
        self.assertNotIn(_rz()["netlist"], summary)

    def test_stale_and_overlapping_realization_entries(self):
        rz = _rz()
        rz["modeled_in_device"].update({"Rgone": {}, "XQ1": {}})
        (self.cell / "realization.json").write_text(json.dumps(rz))
        self.assert_refuses("in both=['XQ1'] unassigned=[] not-in-netlist=['Rgone']")

    def test_missing_input(self):
        for path in (self.netlist, self.cell / "lna_core.gds",
                     self.cell / "realization.json", self.cell / "lna_core.provenance.json"):
            backup = path.rename(path.with_suffix(".bak"))
            with self.subTest(path=path.name):
                self.assert_refuses(path.name)
            backup.rename(path)

    def test_invalid_json_inputs(self):
        for name in ("realization.json", "lna_core.provenance.json"):
            path = self.cell / name
            for invalid in ("{", "null", "{}"):
                with self.subTest(name=name, invalid=invalid):
                    path.write_text(invalid)
                    self.assert_refuses()
            shutil.copy(LAYOUT / "lna_core" / name, path)

    def test_malformed_scope(self):
        rz = _rz()
        for invalid in ("", []):
            with self.subTest(out_of_scope=invalid):
                rz["out_of_scope"] = invalid
                (self.cell / "realization.json").write_text(json.dumps(rz))
                self.assert_refuses("out_of_scope")

    def test_duplicate_netlist_instance(self):
        with self.netlist.open("a") as f:
            f.write("Rle a b 1k\n")
        self.assert_refuses("duplicate instance Rle")


if __name__ == "__main__":
    unittest.main()
