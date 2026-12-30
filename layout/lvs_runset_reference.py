#!/usr/bin/env python3
"""Derive an LVS reference in the IHP SG13G2 runset's own dialect (issue #230).

    python3 -I layout/lvs_runset_reference.py layout/lna_core [--deck-file PATH [--request-out PATH]]

Writes ``<cell-dir>/<top>.lvs_runset_reference.spice``: the design netlist
projected onto the native SPICE cards IHP's own KLayout LVS runset
(``libs.tech/klayout/tech/lvs/sg13g2.lvs``) reads, so ``klt lvs`` with
``"engine": "klayout-runset"`` recognises every drawn device -- the six
``npn13G2`` HBTs and the three ``inductor`` spirals among them, which klt's
curated ``sg13g2`` deck cannot recognise (layout/README.md, "Extraction").

Why a second derived reference beside ``lvs_reference.py``: that one speaks
the curated deck's plain-element classes; the runset's reader accepts only
its own cards (``Q c b e s npn13G2 le= we= m= nx=``, ``M d g s b model w= l=
ng= m=``, ``R a b sub rppd w= l=``, ``C top btm cap_cmim w= l= m=``, ``L a b
sub inductor w= s= d= nr_r=``), and ``design/netlist/lna.spice`` itself
cannot be that reference under the pinned klt 0.9.2: its ``subckt-call``
conversion emits generic cards the runset rejects, and the schematic carries
elements with no physical counterpart. Like ``lvs_reference.py`` this is a
projection of the design netlist, never a hand-edited one. Every node comes
from the schematic; the realization (``realization.json``) supplies only
what the drawn devices add, each as a structured field the generator draws
and cross-checks:

* ``modeled_in_device`` elements emit no card. A ``series`` loss (``Rlc``,
  ``Rlb``) is a short, so its inner node is renamed to the outer one
  (``Lc vdd lc_x`` + ``Rlc lc_x outn`` becomes ``Lc vdd outn``); a
  ``parallel`` loss (``Rle``) is simply absent.
* ``physical_only``: the well/substrate ties the runset extracts as
  ``ptap1``/``ntap1`` devices (IHP's own schematic flow instantiates them;
  this schematic does not), one card per tie, and the well nets the
  ``pmosHV`` bulks sit on. In the layout the substrate is its own net, tied
  to ``vss`` through the ``ptap1`` devices, and each NWell is its own net
  tied to ``vdd`` through an ``ntap1``: the schematic ties those terminals
  to the rails directly, so every substrate-tied terminal (HBT ``S``, nmosHV
  bulk, resistor and inductor substrate) is written on ``substrate_net`` and
  every pmosHV bulk on its well, and the tie cards close the loop.
* ``mim_top`` per ``cmim``: which net the drawn top plate carries. The runset
  compares a MIM cap's ``mim_top``/``mim_btm`` terminals with no
  equivalence, so the card states the drawn orientation.
* ``lvs_runset`` per ``rhigh``: the geometry the runset's extractor measures
  on the drawn meander (segment length and notch), which is not the PyCell's
  ``l`` parameter for that geometry.

It only attests what the reference is; the verdict is ``klt lvs``'s.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from lvs_reference import _params, check_partition, parse_netlist_text  # noqa: E402

REPO = HERE.parent

#: IHP SG13G2 runset device per PyCell. The MOS model is the schematic call's.
PCELL_MODEL = {
    "npn13G2": "npn13G2",
    "pmosHV": None,
    "nmosHV": None,
    "rppd": "rppd",
    "rhigh": "rhigh",
    "cmim": "cap_cmim",
    "inductor2": "inductor",
}
#: Tie card name prefixes (one card per physical_only.taps row).
TAP_PREFIX = {"ptap1": "PTAP", "ntap1": "NTAP"}
#: The npn13G2 PyCell's emitter: the constants its xschem symbol's LVS
#: format writes (``le=900e-9 we=70.0n``); Nx is the emitter count.
NPN_LE, NPN_WE = "900n", "70n"


def _die(msg: str) -> None:
    raise SystemExit(f"lvs_runset_reference: {msg}")


def _subckt_header(text: str, top_cell: str) -> list[str]:
    """``[".subckt", name, *ports]``. The committed netlist is an xschem export
    whose body is commented (``**.subckt lna vdd vss rfin rfout``), so the
    leading ``*`` of a directive line is tolerated."""
    for raw in text.splitlines():
        t = raw.split()
        if t and t[0].lstrip("*").lower() == ".subckt":
            return [".subckt", *t[1:]]
    ports = [t[1] for t in (r.split() for r in text.splitlines()) if t and t[0].lstrip("*").lower() == ".iopin"]
    if not ports:
        _die("netlist has no .subckt or .iopin lines")
    return [".subckt", top_cell, *ports]


def _modeled_renames(cards: dict[str, list[str]], modeled: dict) -> dict[str, str]:
    """Series-modeled losses: inner node -> the loss element's outer node."""
    short: dict[str, str] = {}
    for inst, m in modeled.items():
        if m.get("topology") != "series":
            continue
        dev = cards.get(m.get("of"))
        if dev is None or dev[0][0].upper() != "L":
            _die(f"{inst}: a series loss must be 'of' an inductor card")
        rnodes, lnodes = set(cards[inst][1:3]), set(dev[1:3])
        shared, outer = rnodes & lnodes, rnodes - lnodes
        if len(shared) != 1 or len(outer) != 1 or len(rnodes) != 2 or len(lnodes) != 2:
            _die(f"{inst}: not in series with {m['of']} on exactly one shared node")
        inner = shared.pop()
        users = [c[0] for c in cards.values() if inner in c[1:] and c[0] not in (inst, m["of"])]
        if users:
            _die(f"{inst}: inner node {inner!r} also used by {users}; only a private node can be shorted")
        short[inner] = outer.pop()
    return short


def _physical(rz: dict, cards: dict[str, list[str]]) -> tuple[str, dict[str, list[str]], list[dict]]:
    """The substrate net, the well -> pmosHV map and the tie rows, validated."""
    po = rz.get("physical_only")
    if not isinstance(po, dict):
        _die("realization.json has no physical_only block (substrate net, wells, ties)")
    sub, wells, taps = po.get("substrate_net"), po.get("wells"), po.get("taps")
    nodes = {t for c in cards.values() for t in c[1:] if "=" not in t}
    if not isinstance(sub, str) or not sub or sub in cards or sub in nodes:
        _die("physical_only.substrate_net must be a net name that is no schematic node and no instance")
    if not isinstance(wells, dict) or not wells or not all(isinstance(v, list) for v in wells.values()):
        _die("physical_only.wells must map well net -> [pmosHV instances]")
    for well, members in wells.items():
        if not isinstance(well, str) or not well or well in (sub, *cards) or well in nodes:
            _die(f"physical_only.wells: bad well net {well!r}")
        for inst in members:
            spec = rz["in_scope"].get(inst)
            if spec is None or spec.get("pcell") != "pmosHV":
                _die(f"physical_only.wells[{well!r}] names {inst!r}, not a drawn pmosHV")
    pmos = sorted(i for i, s in rz["in_scope"].items() if s.get("pcell") == "pmosHV")
    if sorted(i for v in wells.values() for i in v) != pmos:
        _die("physical_only.wells must place every pmosHV instance in exactly one well")
    if not isinstance(taps, list) or not taps:
        _die("physical_only.taps must list the drawn ties")
    rows = []
    for k, tap in enumerate(taps):
        cell, tie, body, params = tap.get("cell"), tap.get("tie"), tap.get("body"), tap.get("params")
        if cell not in TAP_PREFIX:
            _die(f"physical_only.taps[{k}]: cell must be ptap1 or ntap1")
        if not isinstance(tie, str) or not isinstance(body, str) or not isinstance(params, dict):
            _die(f"physical_only.taps[{k}]: needs tie, body and params")
        if not {"w", "l"} <= params.keys():
            _die(f"physical_only.taps[{k}]: params must carry w and l")
        if tie not in nodes:
            _die(f"physical_only.taps[{k}]: tie net {tie!r} is not a schematic node")
        if (cell == "ptap1" and body != sub) or (cell == "ntap1" and body not in wells):
            _die(f"physical_only.taps[{k}]: a ptap1 ties {sub!r}, an ntap1 ties a well")
        rows.append({"name": f"R{TAP_PREFIX[cell]}{k + 1}", "cell": cell, "tie": tie,
                     "body": body, "params": params})
    return sub, wells, rows




def build(cell_dir: Path, repo: Path = REPO) -> Path:
    """``repo`` is the root ``realization.json``'s ``netlist`` resolves against."""
    rz = json.loads((cell_dir / "realization.json").read_text())
    raw = (repo / rz["netlist"]).read_bytes()
    text = raw.decode()
    cards = parse_netlist_text(text, rz["in_scope"])
    try:
        check_partition(rz, cards)
    except ValueError as exc:
        _die(str(exc))
    modeled = rz.get("modeled_in_device", {})
    prov = json.loads((cell_dir / f"{rz['top_cell']}.provenance.json").read_text())
    nx = int(prov["nx"])

    def param(spec: dict, key: str) -> str:
        v = spec["params"][key]
        return str(nx) if v == "@nx" else str(v)

    sub, wells, taps = _physical(rz, cards)
    short = _modeled_renames(cards, modeled)

    def node(n: str) -> str:
        while n in short:
            n = short[n]
        return n

    bulk_of = {inst: well for well, members in wells.items() for inst in members}
    header = _subckt_header(text, rz["top_cell"])
    out = [
        f"* {rz['top_cell']} LVS reference, IHP SG13G2 runset dialect -- GENERATED by",
        "* layout/lvs_runset_reference.py; do not edit.",
        f"* source: {rz['netlist']} sha256:{hashlib.sha256(raw).hexdigest()}",
        f"* runset: ihp-sg13g2 libs.tech/klayout/tech/lvs/sg13g2.lvs (klt lvs, engine klayout-runset)",
        "* Every node is the schematic's own. What the drawn devices add, all from",
        f"* realization.json: modeled_in_device (no card): {', '.join(modeled)};",
        f"*   series losses shorted: {', '.join(f'{a}->{b}' for a, b in short.items()) or 'none'};",
        f"*   substrate-tied terminals on {sub!r}, pmosHV bulks on their well, closed by",
        f"*   the {len(taps)} tie cards below (physical_only); cmim orientation (mim_top);",
        "*   rhigh geometry as the runset's extractor measures it (lvs_runset).",
        f".SUBCKT {header[1]} {' '.join(header[2:])}",
    ]
    for t in taps:
        p = t["params"]
        out.append(f"{t['name']} {t['tie']} {t['body']} {t['cell']} w={p['w']} l={p['l']}")
    for inst, toks in cards.items():  # netlist order
        if inst in modeled or inst not in rz["in_scope"]:
            continue
        spec = rz["in_scope"][inst]
        pc = spec["pcell"]
        if pc not in PCELL_MODEL:
            _die(f"{inst}: no runset device for PyCell {pc!r}")
        p = _params(toks)
        nodes = [node(t) for t in toks[1:] if "=" not in t]
        base = inst[1:] if inst[0].upper() == "X" else inst
        if pc == "npn13G2":
            c, b, e = nodes[:3]
            out.append(f"Q{base} {c} {b} {e} {sub} npn13G2 le={NPN_LE} we={NPN_WE} m=1 nx={param(spec, 'Nx')}")
        elif pc in ("pmosHV", "nmosHV"):
            d, g, s = nodes[:3]
            out.append(f"M{base} {d} {g} {s} {bulk_of[inst] if pc == 'pmosHV' else sub} {nodes[4]} "
                       f"w={p['w']} l={p['l']} ng={p['ng']} m={p.get('m', '1')}")
        elif pc in ("rppd", "rhigh"):
            a, b = nodes[:2]
            geo = spec["lvs_runset"] if pc == "rhigh" else spec["params"]
            extra = f" ps={geo['ps']} b={geo['b']}" if pc == "rhigh" else ""
            out.append(f"R{inst} {a} {b} {sub} {PCELL_MODEL[pc]} w={geo['w']} l={geo['l']}{extra} m=1")
        elif pc == "cmim":
            top = spec.get("mim_top")
            a, b = nodes[:2]
            if top not in (a, b):
                _die(f"{inst}: mim_top {top!r} is not one of its schematic nodes")
            btm = b if top == a else a
            q = int(spec.get("count", 1))
            out.append(f"C{inst} {top} {btm} {PCELL_MODEL[pc]} w={spec['params']['w']} l={spec['params']['l']} m={q}")
        else:  # inductor2
            a, b = nodes[:2]
            pr = spec["params"]
            out.append(f"L{inst} {a} {b} {sub} {PCELL_MODEL[pc]} w={pr['w']} s={pr['s']} d={pr['d']} nr_r={pr['nr_r']}")
    out.append(f".ENDS {header[1]}")
    out_path = cell_dir / f"{rz['top_cell']}.lvs_runset_reference.spice"
    out_path.write_text("\n".join(out) + "\n")
    return out_path


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("cell_dir", type=Path)
    parser.add_argument("--deck-file", type=Path, help="record this installed PDK runset in the request")
    parser.add_argument("--request-out", type=Path, help="write the host-specific request here")
    args = parser.parse_args(argv[1:])
    if args.request_out is not None and args.deck_file is None:
        parser.error("--request-out requires --deck-file")
    cell_dir = args.cell_dir.resolve()
    if args.deck_file is not None:
        if not args.deck_file.is_file():
            parser.error(f"no runset at {args.deck_file}")
        request = cell_dir / "lvs_runset_request.json"
        spec = json.loads(request.read_text())
        spec["deck_file"] = str(args.deck_file.resolve())
        output = args.request_out or request
        output.write_text(json.dumps(spec, indent=2) + "\n")
    out = build(cell_dir)
    print(f"lvs_runset_reference: wrote {out.relative_to(REPO)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
