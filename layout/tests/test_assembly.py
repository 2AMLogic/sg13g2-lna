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
* the channel geometry: TopMetal2 spine spacing (2*half_width + 2.0 um) and
  the landing-guard window covering the measured via-stack pads;
* the inductor terminals (issue #698): a landing on a TopMetal1 stub south
  of the spiral's IND marker, and the guard that refuses top-level metal
  inside a marker;
* the inductor diameter (issue #703): a ``d`` below the minimum the
  ``inductor2`` PyCell draws is refused before anything is drawn, and every
  committed inductor is drawable;
* the cmim bank grid (issue #724): the five 16-unit banks share one
  placement, Metal5 sheet and row-strap implementation, Cbref's own feed
  sits between the sheet and the straps as the committed GDS records it,
  and a partial grid is refused before anything is drawn.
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
            stub_metal="TopMetal2",
            trunk_metal="TopMetal1",
            half_width=generate.ASSEMBLY_HALF,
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

    def test_two_terminal_net_lands_on_spines_and_joins_trunk(self):
        cv, rt = self._router([("a", 0.0), ("a", 50.0)])
        rt.route()
        self.assertCountEqual(cv.vias, [
            (0.0, 0.0, "Metal1", "TopMetal2"),
            (50.0, 0.0, "Metal1", "TopMetal2"),
            (0.0, -440.0, "TopMetal1", "TopMetal2"),
            (50.0, -440.0, "TopMetal1", "TopMetal2"),
        ])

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
    """The sliver of the pya API that Canvas, ``inductor`` and the IND-marker
    guard touch, as integer rectangles (the tests run without klayout): a
    cell records the shapes inserted per layer, an instance is one level
    deep, and a Region is a list of boxes."""

    class Box(tuple):
        def __new__(cls, l, b, r, t):
            return tuple.__new__(cls, (l, b, r, t))

        left = property(lambda s: s[0])
        bottom = property(lambda s: s[1])
        right = property(lambda s: s[2])
        top = property(lambda s: s[3])

        def empty(self):
            return self[0] > self[2] or self[1] > self[3]

        def width(self):
            return self[2] - self[0]

        def bbox(self):
            return self

        def center(self):
            return _Pya.Point((self[0] + self[2]) // 2, (self[1] + self[3]) // 2)

    class Point(tuple):
        def __new__(cls, x, y):
            return tuple.__new__(cls, (x, y))

        x = property(lambda s: s[0])
        y = property(lambda s: s[1])

    class Text(tuple):
        def __new__(cls, text, x, y):
            return tuple.__new__(cls, (text, x, y))

    class Shapes(list):
        def insert(self, shape):
            self.append(shape)

        def each(self):
            return iter(self)

    class Region(list):
        """Boxes (dbu); ``&`` keeps every positive-area box overlap."""

        def __and__(self, other):
            return _Pya.Region(
                _Pya.Box(max(a.left, b.left), max(a.bottom, b.bottom), min(a.right, b.right), min(a.top, b.top))
                for a in self for b in other
                if min(a.right, b.right) > max(a.left, b.left) and min(a.top, b.top) > max(a.bottom, b.bottom)
            )

        def is_empty(self):
            return not self

        def area(self):
            return sum(b.width() * (b.top - b.bottom) for b in self)

        def bbox(self):
            return _Pya.Box(min(b.left for b in self), min(b.bottom for b in self),
                            max(b.right for b in self), max(b.top for b in self))

    class Layout:
        def __init__(self):
            self.dbu = 0.001
            self.placed = []
            self.cells = []

        def create_cell(self, name, lib=None, params=None):
            self.placed.append(name)
            cell = _Pya.Cell(self, name)
            self.cells.append(cell)
            return cell

        def layer(self, a, b):
            return a * 1024 + b

    class Cell:
        def __init__(self, ly, name):
            self.ly, self.by_layer, self.insts = ly, {}, []

        def bbox(self):
            return _Pya.Box(0, 0, 1000, 1000)

        def cell_index(self):
            return self.ly.cells.index(self)

        def shapes(self, layer):
            return self.by_layer.setdefault(layer, _Pya.Shapes())

        def insert(self, inst):
            self.insts.append(inst)

        def begin_shapes_rec(self, layer):
            out = _Pya.Shapes(self.shapes(layer))
            for inst in self.insts:
                out += self.ly.cells[inst[0]].shapes(layer)
            return out

    class Trans(tuple):
        def __new__(cls, *a):
            return tuple.__new__(cls, a)

    class CellInstArray(tuple):
        def __new__(cls, *a):
            return tuple.__new__(cls, a)


class _InductorPya(_Pya):
    """An ``inductor2`` PyCell with two TopMetal1 pins of 8.22 um straddling
    the bottom edge of its IND marker, and its own terminal metal inside it."""

    PIN_HALF, PIN_Y = 4110, 1000

    class Layout(_Pya.Layout):
        def create_cell(self, name, lib=None, params=None):
            cell = super().create_cell(name, lib, params)
            if name == "inductor2":
                for x in (-25315, 25315):
                    cell.shapes(self.layer(126, 2)).insert(_Pya.Box(x - _InductorPya.PIN_HALF, -_InductorPya.PIN_Y, x + _InductorPya.PIN_HALF, _InductorPya.PIN_Y))
                    cell.shapes(self.layer(126, 0)).insert(_Pya.Box(x - _InductorPya.PIN_HALF, -_InductorPya.PIN_Y, x + _InductorPya.PIN_HALF, 74000))
                cell.shapes(self.layer(27, 0)).insert(_Pya.Box(-145000, 0, 145000, 290000))
            return cell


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


#: The 100 pF banks' unit (Cbref, Cin, Cout, Cbyp2 and Cvdd in
#: realization.json): 16 parallel 64.5 x 64.5 um cmim.
_CP100 = {"w": "64.5u", "l": "64.5u"}


class _LogCanvas(generate.Canvas):
    """A Canvas that also logs every draw call in order across layers: the
    GDS carries shapes in insertion order, so the order is part of the
    committed bytes."""

    def __init__(self):
        super().__init__(_Pya, "top")
        self.log = []

    def box(self, ld, *box):
        self.log.append(("box", ld))
        super().box(ld, *box)

    def label(self, ld, text, x, y):
        self.log.append(("label", ld, text))
        super().label(ld, text, x, y)

    def pcell(self, name, params, x, y, rot=0, **tie):
        self.log.append(("pcell", name, x, y))
        return super().pcell(name, params, x, y, rot, **tie)


class SharedCapGrid(unittest.TestCase):
    """Issue #724: Cbref, Cin, Cout, Cbyp2 and Cvdd are one 16-unit cmim
    geometry. ``cap_grid`` places the PyCells and draws the merged Metal5
    sheet, ``cap_row_straps`` straps the top plates, and nothing else places
    a cmim bank. The feed, the first-column strap and the landings are the
    caller's, drawn between the two in the order the committed GDS records:
    grid, sheet, feed, row straps."""

    def _shapes(self, cv, ld):
        return [tuple(b) for b in cv.top.shapes(cv.layer(ld))]

    def test_grid_places_the_units_then_the_sheet(self):
        cv = _LogCanvas()
        grid = generate.cap_grid(cv, _CP100, 16, -140.0, -14.0)
        units = [c[2:] for c in cv.log if c[0] == "pcell"]
        self.assertEqual(units, [(-140.0, -78.5), (-73.5, -78.5), (-7.0, -78.5), (59.5, -78.5),
                                 (-140.0, -145.0), (-73.5, -145.0), (-7.0, -145.0), (59.5, -145.0),
                                 (-140.0, -211.5), (-73.5, -211.5), (-7.0, -211.5), (59.5, -211.5),
                                 (-140.0, -278.0), (-73.5, -278.0), (-7.0, -278.0), (59.5, -278.0)])
        self.assertEqual(cv.log[-1], ("box", generate.METAL5))
        # one sheet enclosing the 4x4 grid by 0.6 um on every side (dbu)
        self.assertEqual(self._shapes(cv, generate.METAL5), [(-140600, -278600, 124600, -13400)])
        self.assertEqual(grid["centers"][0], (-107.75, -46.25))
        self.assertEqual(grid["centers"][-1], (91.75, -245.75))
        self.assertEqual((grid["ncol"], grid["x0"], grid["y0"], grid["ytop"]), (4, -140.0, -278.0, -14.0))

    def test_a_partial_last_row_is_refused_before_anything_is_drawn(self):
        cv = _LogCanvas()
        with self.assertRaises(SystemExit) as cm:
            generate.cap_grid(cv, _CP100, 15, -140.0, -14.0)
        self.assertIn("full ncol grid", str(cm.exception))
        self.assertEqual((cv.log, cv.ly.placed), ([], ["top"]))

    def test_row_straps_join_each_row_to_the_first_column(self):
        cv = _LogCanvas()
        grid = generate.cap_grid(cv, _CP100, 16, -140.0, -14.0)
        cv.log.clear()
        generate.cap_row_straps(cv, grid)
        # first to last plate centre of each row, 4 um wide (dbu)
        self.assertEqual(self._shapes(cv, generate.TOPMETAL1), [
            (-107750, -48250, 91750, -44250),
            (-107750, -114750, 91750, -110750),
            (-107750, -181250, 91750, -177250),
            (-107750, -247750, 91750, -243750),
        ])
        self.assertEqual(cv.log, [("box", generate.TOPMETAL1)] * 4)

    def test_cap_bank_feeds_the_shared_grid_from_the_west_and_straps_it(self):
        M5, M1, M1T, TM1, TM1T = (generate.METAL5, generate.METAL1, generate.METAL1_TEXT,
                                  generate.TOPMETAL1, generate.TOPMETAL1_TEXT)
        cv = _LogCanvas()
        pins = generate.cap_bank(cv, _CP100, 16, 160.0, -14.0, "b1", "xin")
        after_units = cv.log[16:]
        self.assertEqual(after_units, [
            ("box", M5),                                 # the sheet
            ("box", M5),                                 # west stub
            ("pcell", "via_stack", 156.0, -146.0),       # Metal1 -> Metal5 on it
            ("box", M1),                                 # the west pad
            ("label", M1T, "xin"),
            ("box", TM1), ("box", TM1), ("box", TM1), ("box", TM1),  # row straps
            ("box", TM1),                                # first column
            ("label", TM1T, "b1"),
        ])
        self.assertEqual(pins, {"bot": (156.0, -146.0), "bot_assembly": (151.0, -146.0),
                                "top_strap": (192.25, -46.25)})

    def test_a_wired_bank_adds_the_north_landing_after_its_label(self):
        TM1 = generate.TOPMETAL1
        cv = _LogCanvas()
        pins = generate.cap_bank(cv, _CP100, 16, 160.0, -14.0, "b1", "xin", wire=True)
        self.assertEqual(cv.log[-3:], [("label", generate.TOPMETAL1_TEXT, "b1"),
                                       ("box", TM1), ("pcell", "via_stack", 192.25, -4.0)])
        self.assertEqual(pins["top"], (192.25, -4.0))

    def test_cbref_is_the_shared_grid_with_its_own_feed_between_sheet_and_straps(self):
        src = inspect.getsource(generate.draw)
        feed = 'via_stack(cv, -50.0, -8.0, "Metal5"'
        self.assertLess(src.index("cap_grid("), src.index(feed))
        self.assertLess(src.index(feed), src.index("cap_row_straps(cv, grid)"))
        self.assertLess(src.index("cap_row_straps(cv, grid)"), src.index('cv.label(TOPMETAL1_TEXT, "bref"'))

    def test_nothing_else_places_a_cmim_bank(self):
        placers = sorted(name for name, fn in vars(generate).items()
                         if inspect.isfunction(fn) and 'cv.pcell("cmim"' in inspect.getsource(fn))
        self.assertEqual(placers, ["cap_grid", "small_cap"])
        for fn in (generate.cap_bank, generate.draw):
            self.assertEqual(inspect.getsource(fn).count("cap_row_straps(cv, "), 1)


class InductorTerminals(unittest.TestCase):
    """Issue #698: an inductor pin sits on the edge of the spiral's IND
    marker, which IHP's LVS runset measures the spiral from, so the assembly
    lands below the marker on a TopMetal1 stub off the pin."""

    def test_terminal_is_a_landing_south_of_the_pin_on_a_topmetal1_stub(self):
        y0, dy = 50.0, generate.IND_LANDING_DY
        cv = generate.Canvas(_InductorPya, "top")
        # a drawable 4-turn request (Lb's geometry; the fake's pins sit where
        # the PyCell puts a 4-turn spiral's)
        lb = {"params": {"w": "8.22u", "s": "3.74u", "d": "151.95u", "nr_r": 4}}
        terms = generate.inductor(cv, "Lb", lb, -250.0, y0, "e1", "vss")
        self.assertEqual(terms, {"e1": (-275.315, y0 - dy), "vss": (-224.685, y0 - dy)})
        stubs = sorted((tuple(b) for b in cv.top.shapes(cv.layer(generate.TOPMETAL1))), key=lambda b: b[0])
        top = generate._snap(y0 - generate.IND_STUB_SHORT_OF_PIN)
        bottom = generate._snap(y0 - dy - generate.IND_STUB_BELOW)
        self.assertEqual(stubs, [(-279425, bottom, -271205, top), (-228795, bottom, -220575, top)])
        # as wide as the pin; joined to the pin's own TopMetal1, which ends
        # 1 um below the marker; enclosing the 1x1 via pad (+-0.95 um)
        self.assertEqual(stubs[0][2] - stubs[0][0], 2 * _InductorPya.PIN_HALF)
        self.assertGreater(top, generate._snap(y0 - 1.0))
        self.assertLessEqual(bottom, generate._snap(y0 - dy - 0.95))
        self.assertGreaterEqual(top, generate._snap(y0 - dy + 0.95))

    def test_nothing_the_assembly_puts_on_the_landing_reaches_the_marker(self):
        dy = generate.IND_LANDING_DY
        self.assertGreaterEqual(dy, generate.ASSEMBLY_HALF)  # the spine's / pad run's half-width
        self.assertGreaterEqual(dy, generate._LANDING_HALF)  # the landing guard window


#: The pre-#703 realization.json inductor entries: what the PyCell clamped.
LE_BEFORE_703 = {"params": {"w": "8.22u", "s": "3.74u", "d": "30.13u", "nr_r": 4}}
LC_BEFORE_703 = {"params": {"w": "6.1u", "s": "3.29u", "d": "109.15u", "nr_r": 5}}


class InductorMinimumDiameter(unittest.TestCase):
    """Issue #703: ``inductor2`` draws ``max(d, inductor_minD(w, s, nr_r))``
    and labels the spiral with the requested ``d``, so a clamped request
    puts a spiral in the GDS that nothing else describes.
    ``generate.inductor_min_d`` transcribes the PDK's function and
    ``inductor`` refuses such a request before anything is drawn."""

    def test_transcription_is_the_pdk_s_own_minimum(self):
        # utility_functions.inductor_minD(w, s, nr, 0.01) of the installed
        # PDK (IHP-Open-PDK 0.3.0), evaluated with its GridFix on w and s as
        # genLayout rounds them (#703)
        for w, s, n, want in [
            (8.22, 3.74, 4, 141.975), (6.1, 3.29, 5, 110.11), (8.22, 3.74, 2, 84.335),
            (8.22, 3.29, 1, 47.67), (2.0, 2.1, 1, 14.76), (6.1, 3.29, 2, 64.875),
            (5.0, 2.0, 3, 83.82), (3.3, 2.1, 6, 62.525), (8.22, 3.74, 3, 141.975),
        ]:
            with self.subTest(w=w, s=s, n=n):
                self.assertAlmostEqual(generate.inductor_min_d(w, s, n), want, places=9)

    def test_w_and_s_are_taken_as_the_pycell_rounds_them(self):
        # genLayout floors w to 0.01 um and s to 0.005 um before it compares
        self.assertEqual(generate.inductor_min_d(8.2249, 3.7449, 4), 141.975)
        self.assertEqual(generate.inductor_min_d(8.2251, 3.7451, 4), generate.inductor_min_d(8.22, 3.745, 4))
        self.assertNotEqual(generate.inductor_min_d(8.2251, 3.7451, 4), 141.975)  # s moved to 3.745
        self.assertEqual(generate.inductor_min_d(8.231, 3.7451, 4), generate.inductor_min_d(8.23, 3.745, 4))

    def test_every_committed_inductor_is_drawable(self):
        rz = _rz()
        for inst, spec in rz["in_scope"].items():
            if spec["pcell"] == "inductor2":
                p = spec["params"]
                self.assertGreaterEqual(float(p["d"].rstrip("u")), generate.inductor_min_d(
                    float(p["w"].rstrip("u")), float(p["s"].rstrip("u")), int(p["nr_r"])), inst)

    def test_the_minimum_itself_is_accepted(self):
        generate.check_inductor_diameter("Lc", {"w": "6.1u", "s": "3.29u", "d": "110.11u", "nr_r": 5})

    def test_the_pre_703_le_is_refused_before_anything_is_drawn(self):
        cv = generate.Canvas(_InductorPya, "top")
        with self.assertRaises(SystemExit) as cm:
            generate.inductor(cv, "Le", LE_BEFORE_703, -250.0, 50.0, "e1", "vss")
        msg = str(cm.exception)
        self.assertIn("Le", msg)
        self.assertIn("d=30.13", msg)
        self.assertIn("141.975", msg)
        self.assertIn("#703", msg)
        self.assertEqual(cv.ly.placed, ["top"])  # no PCell was created

    def test_the_pre_703_lc_is_refused_too(self):
        with self.assertRaises(SystemExit) as cm:
            generate.check_inductor_diameter("Lc", LC_BEFORE_703["params"])
        self.assertIn("d=109.15", str(cm.exception))
        self.assertIn("110.11", str(cm.exception))

    def test_a_d_the_pycell_floors_below_its_minimum_is_refused(self):
        # 141.975 is the 4-turn minimum but off the PyCell's 0.01 um d grid:
        # genLayout floors it to 141.97 and then clamps it back
        with self.assertRaises(SystemExit):
            generate.check_inductor_diameter("X", {"w": "8.22u", "s": "3.74u", "d": "141.975u", "nr_r": 4})
        generate.check_inductor_diameter("X", {"w": "8.22u", "s": "3.74u", "d": "141.98u", "nr_r": 4})

    def test_the_guard_runs_before_the_pycell_is_created(self):
        src = inspect.getsource(generate.inductor)
        self.assertLess(src.index("check_inductor_diameter("), src.index("cv.pcell("))
        self.assertEqual(src.count("check_inductor_diameter("), 1)


class InductorMarkerGuard(unittest.TestCase):
    """``generate.check_inductor_markers``: the GDS is refused when
    top-level TopMetal1 / TopMetal2 has area inside an IND marker, and only
    then -- the PCell's own metal and edge contact at the pin are fine."""

    def _cv(self):
        cv = generate.Canvas(_InductorPya, "top")
        cv.pcell("inductor2", {"params": {}}, 0.0, 0.0)  # marker edge at y = 0
        return cv

    def test_the_pcell_s_own_metal_inside_its_marker_is_no_intrusion(self):
        generate.check_inductor_markers(self._cv())

    def test_a_top_level_landing_in_the_marker_is_refused(self):
        cv = self._cv()
        cv.box(generate.TOPMETAL2, -2.0, 0.0, 2.0, 2.0)  # the pre-#698 spine top
        with self.assertRaises(SystemExit) as cm:
            generate.check_inductor_markers(cv)
        self.assertIn("TopMetal2", str(cm.exception))
        self.assertIn("#698", str(cm.exception))

    def test_topmetal1_in_the_marker_is_refused_too(self):
        cv = self._cv()
        cv.box(generate.TOPMETAL1, 30.0, 0.0, 32.0, 2.0)
        with self.assertRaises(SystemExit) as cm:
            generate.check_inductor_markers(cv)
        self.assertIn("TopMetal1", str(cm.exception))

    def test_edge_contact_at_the_marker_edge_is_allowed(self):
        cv = self._cv()
        cv.box(generate.TOPMETAL1, -29.425, -5.5, -21.205, 0.0)  # the stub, on the edge
        cv.box(generate.TOPMETAL2, -2.0, -470.0, 2.0, 0.0)  # a spine ending on the edge
        generate.check_inductor_markers(cv)

    def test_the_guard_runs_after_the_assembly(self):
        src = inspect.getsource(generate.draw)
        self.assertLess(src.index("draw_assembly(cv, terms, ports)"), src.index("check_inductor_markers(cv)"))
        self.assertEqual(src.count("check_inductor_markers(cv)"), 1)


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
