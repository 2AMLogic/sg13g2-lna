#!/usr/bin/env python3
"""Report drawn inductance vs netlist value for every inductor in a cell.

    python3 layout/inductance_report.py layout/lna_core

Writes ``<cell-dir>/inductance_report.json`` (issue #347). For each
``inductor2`` instance in ``realization.json`` it

* reads the drawn GDS back and **measures the spiral from its metal**:
  the turn count is the number of merged TopMetal2 pieces inside the IND
  marker, the width the pin width, and the diameter follows from the
  metal's outer span (issue #703). The PyCell's parameter label
  (``width= space= diameter= turns=``) is not read: it carries the
  *requested* diameter even when the PyCell clamps ``d`` to its minimum,
  so it cannot say what was drawn;
* evaluates the inductance of that geometry with ``l_lowfreq``, loaded by
  path from ``.github/scripts/inductance_lowfreq.py`` (issue #647): a
  transcription of ``em_ltot`` (``kem_l * ind_lmw``) in
  ``sim/models/sg13g2_inductor_em.spice``;
* reports it against the netlist value.

**Method and its limits (stated in the report too).** ``l_lowfreq`` is the
low-frequency series inductance of the *vendored analytic-plus-EM-correction
model*, not a field solve of the drawn GDS: it is evaluated from the drawn
w/s/d/turns, so it says the drawing matches the model's geometry, not that
silicon would. The EM correction (``kem_l``) is a fit at three extracted
geometries (1, 4, 5 turns; sim/models/SOURCE.md); a geometry not on one of
them is an unvalidated interpolation and is flagged ``em_verified: false``.
klt ``mom`` is not used: it is a static capacitance solve for the MOM/MIM
stack, not an inductance extractor, and the klt sg13g2 extraction deck has no
inductor device class (layout/README.md).

**What the measurement can and cannot see.** Turns, width and diameter are
the metal's own. The space is not measured: it enters through the
realization, and a spiral drawn with a different space has a different
outer span, so it fails the diameter match below. The match is per spiral
geometry, not per placement: an instance counts as drawn when a spiral with
its turns, width and diameter is in the GDS, wherever it sits.
"""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

# The low-frequency inductor model lives once, in
# .github/scripts/inductance_lowfreq.py beside the freshness gate (operator
# ruling, rjwalters 2026-11-17, issue #359; applied here by issue #647): the
# gate executes only code from its own directory and must not import from
# layout/, so layout/ loads that module by explicit path instead of each
# side keeping a copy. Works under `python3 -I`, which does not put a
# script's directory on sys.path; stdlib only. dont_write_bytecode first: a
# __pycache__/ write under .github/scripts/ would dirty the tree. Registered
# in sys.modules so several consumers in one process (the test suite)
# execute and re-export one module object.
sys.dont_write_bytecode = True
if "inductance_lowfreq" in sys.modules:
    inductance_lowfreq = sys.modules["inductance_lowfreq"]
else:
    _lowfreq_path = (Path(__file__).resolve().parent.parent
                     / ".github" / "scripts" / "inductance_lowfreq.py")
    _lowfreq_spec = importlib.util.spec_from_file_location("inductance_lowfreq",
                                                           str(_lowfreq_path))
    inductance_lowfreq = importlib.util.module_from_spec(_lowfreq_spec)
    sys.modules["inductance_lowfreq"] = inductance_lowfreq
    _lowfreq_spec.loader.exec_module(inductance_lowfreq)
l_lowfreq = inductance_lowfreq.l_lowfreq

#: EM points the vendored model was fitted at: nr_r -> (w, s, d) in um
#: (sim/models/sg13g2_inductor_em.spice header, "Extracted").
EM_POINTS = {
    "p1": (1, 8.22, 3.29, 47.65),
    "p11": (4, 8.22, 3.74, 141.975),
    "p13": (5, 6.1, 3.29, 110.11),
}

#: GDS layers of the inductor2 PyCell (inductors_code.py): its IND marker,
#: the spiral metal, and its pins (TopMetal1 for two or more turns,
#: TopMetal2 for one).
IND = (27, 0)
TOPMETAL2 = (134, 0)
INDUCTOR_PINS = ((126, 2), (134, 2))
#: The PyCell's name for the two-terminal spiral; other inductors are not
#: this report's.
INDUCTOR_CELL = "inductor2"
#: The inductor2 PyCell floors w and d to 0.01 um (genLayout), and the GDS
#: quantizes its vertices to 1 nm: a measured width or diameter this close
#: to the realization's is that spiral. A clamp moves d by far more.
PCELL_GRID_UM = 0.01
#: Slack for the float arithmetic around that grid comparison (1 pm).
_PCELL_GRID_EPS = 1e-9


def _same(a: float, b: float) -> bool:
    return abs(a - b) <= PCELL_GRID_UM + _PCELL_GRID_EPS


def _um(v: str) -> float:
    v = v.strip().lower()
    if not v.endswith("u"):
        raise SystemExit(f"inductance_report: expected a 'u'-suffixed length, got {v!r}")
    return float(v[:-1])


def _nearest_em_point(nr_r: int, w: float, s: float, d: float) -> dict:
    cands = [(k, v) for k, v in EM_POINTS.items() if v[0] == nr_r and v[1] == w and v[2] == s]
    on_grid = [k for k, v in cands if abs(v[3] - d) < 0.5]
    return {
        "same_turns_w_s_point": [k for k, _ in cands],
        "within_0p5um_of_extracted_d": on_grid,
    }


def spiral_diameter(dout_um: float, nr_r: int, w: float, s: float) -> float:
    """The inner diameter of a spiral whose metal spans ``dout_um`` in x.
    The PyCell stacks ``nr_r`` turns of width ``w`` at the pitch ``s + w +
    0.01`` (its turn grid, the model's own ``GRID``) around the inner
    diameter, so the span is ``d + 2 (nr_r - 1) (s + w + 0.01) + 2 w`` --
    the ``dout`` of ``l_lowfreq`` -- and this inverts it."""
    pitch = s + w + inductance_lowfreq.GRID * 1e6
    return dout_um - 2 * (nr_r - 1) * pitch - 2 * w


def _drawn_inductors(gds: Path) -> list[dict]:
    """Every inductor2 PyCell in the GDS, measured from its metal: the
    number of merged TopMetal2 pieces inside the IND marker (the turn count
    IHP's LVS runset reads), the pin width, and the x-extent of that metal.
    Nothing comes from the PyCell's parameter label (#703)."""
    import klayout.db as pya

    ly = pya.Layout()
    ly.read(str(gds))
    top = ly.top_cell()
    ind, tm2 = ly.layer(*IND), ly.layer(*TOPMETAL2)
    pins = [ly.layer(*ld) for ld in INDUCTOR_PINS]
    out = []
    for ci in [*top.called_cells(), top.cell_index()]:
        cell = ly.cell(ci)
        if not cell.name.startswith(INDUCTOR_CELL):
            continue
        spiral = (pya.Region(cell.begin_shapes_rec(tm2)).merged()
                  & pya.Region(cell.begin_shapes_rec(ind)).merged())
        widths = [sh.bbox().width() * ly.dbu for li in pins for sh in cell.shapes(li).each()]
        if spiral.is_empty() or not widths:
            raise SystemExit(f"inductance_report: {cell.name} has no spiral inside its IND marker, or no pin")
        out.append({
            "cell": cell.name,
            "turns": spiral.count(),
            "w": min(widths),
            "dout": spiral.bbox().width() * ly.dbu,
        })
    return out


def _match_spiral(drawn: list[dict], w: float, s: float, d: float, nr_r: int) -> list[dict]:
    """The drawn spirals that are the realization's: same turn count, width
    within the PyCell's grid, and -- from the metal's span, with the
    realization's space -- the same diameter within the same grid. The
    matched rows carry the measured diameter ``d``."""
    out = []
    for x in drawn:
        if x["turns"] != nr_r or not _same(x["w"], w):
            continue
        meas = dict(x, d=spiral_diameter(x["dout"], nr_r, w, s))
        if _same(meas["d"], d):
            out.append(meas)
    return out


def _describe(drawn: list[dict], nr_r: int, w: float, s: float) -> str:
    """The drawn spirals for a failure message: the diameter a spiral of the
    request's turns and width has at the request's space, else its span."""
    out = []
    for x in drawn:
        if x["turns"] == nr_r and _same(x["w"], w):
            out.append(f"{x['cell']} (turns={x['turns']} w={x['w']:g} d={spiral_diameter(x['dout'], nr_r, w, s):g})")
        else:
            out.append(f"{x['cell']} (turns={x['turns']} w={x['w']:g} outer_span={x['dout']:g})")
    return ", ".join(out) or "no inductor2 cell"


def _netlist_values(text: str, names) -> dict:
    """Henries of each named card: token 3, lowercased, trailing ``n`` -> 1e-9, else float.

    Raises ValueError on an unparsable value (and IndexError on a card shorter
    than 4 tokens); the gate copy in .github/scripts/inductance_lowfreq.py skips
    those instead (pinned in TestGateCopy).
    """
    out = {}
    for line in text.splitlines():
        t = line.split()
        if t and t[0] in names:
            v = t[3].lower()
            out[t[0]] = float(v.rstrip("n")) * 1e-9 if v.endswith("n") else float(v)
    return out


def build(cell_dir: Path) -> Path:
    rz = json.loads((cell_dir / "realization.json").read_text())
    netlist = (Path(__file__).resolve().parent.parent / rz["netlist"]).read_text()
    inductors = {n for n, sp in rz["in_scope"].items() if sp["pcell"] == "inductor2"}
    nl_val = _netlist_values(netlist, inductors)
    drawn = _drawn_inductors(cell_dir / f"{rz['top_cell']}.gds")
    rows = {}
    for inst, spec in rz["in_scope"].items():
        if spec["pcell"] != "inductor2":
            continue
        p = spec["params"]
        n, w, s, d = int(p["nr_r"]), _um(p["w"]), _um(p["s"]), _um(p["d"])
        match = _match_spiral(drawn, w, s, d, n)
        if not match:
            raise SystemExit(
                f"inductance_report: {inst}: no drawn spiral is w={w:g} s={s:g} d={d:g} turns={n}; "
                f"the GDS carries {_describe(drawn, n, w, s)}. "
                "inductor2 clamps d to the minimum it draws and labels the spiral with the requested "
                "value (#703); fix realization.json and rerun layout/run_flow.sh."
            )
        lval = l_lowfreq(n, w, s, d)
        em = _nearest_em_point(n, w, s, d)
        m = match[0]
        rows[inst] = {
            "netlist_H": nl_val[inst],
            "drawn_lowfreq_H": lval,
            "drawn_over_netlist": round(lval / nl_val[inst], 5),
            "geometry_um": {"w": w, "s": s, "d": d, "turns": n},
            "drawn_cells_matching": len(match),
            "measured_um": {"turns": m["turns"], "w": round(m["w"], 5), "d": round(m["d"], 5), "outer_span": round(m["dout"], 5)},
            "em_verified": bool(em["within_0p5um_of_extracted_d"]),
            "em_point_relation": em,
        }
    rep = {
        "_comment": "Written by layout/inductance_report.py; regenerate with layout/run_flow.sh.",
        "method": "low-frequency series L of sim/models/sg13g2_inductor_em.spice (em_ltot = kem_l * ind_lmw) evaluated at the realization w/s/d/turns; turns, width and diameter measured from the GDS metal (merged TopMetal2 inside the IND marker, the pin width, the metal's outer span), not from the PyCell label, and required to equal the realization's",
        "limits": [
            "A model evaluation at the drawn geometry, not an EM or static solve of the GDS; it is a low-frequency figure (self-resonance and Q are not in it).",
            "kem_l is fitted at three extracted geometries (1, 4, 5 turns); em_verified=false marks a geometry away from them: an unvalidated interpolation.",
            "klt mom is a capacitance solve and the sg13g2 extraction deck has no inductor class, so klt cannot check these devices (layout/README.md).",
            "The space is not measured: it enters the diameter through the realization, so a spiral drawn with another space fails the diameter match rather than reporting that space.",
        ],
        "inductors": rows,
    }
    out = cell_dir / "inductance_report.json"
    out.write_text(json.dumps(rep, indent=2) + "\n")
    return out


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print(__doc__.split("\n\n")[0], file=sys.stderr)
        return 2
    print(f"inductance_report: wrote {build(Path(argv[1]).resolve())}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
