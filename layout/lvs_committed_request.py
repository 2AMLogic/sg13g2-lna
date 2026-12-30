#!/usr/bin/env python3
"""Derive the `klt lvs` request that compares the layout against the
committed design netlist through the PDK's own LVS runset (issue #230).

    python3 -I layout/lvs_committed_request.py layout/lna_core --deck-file <sg13g2.lvs> [--request-out PATH]

Writes ``<cell-dir>/lvs_committed_request.json``: a ``klt lvs`` request,
engine ``klayout-runset``, whose reference is ``design/netlist/lna.spice``
exactly as committed -- no projected copy, no edited netlist. Everything the
compare needs that the schematic does not say is a request field, so the
report's ``environment.reference_sha256`` hashes the schematic flow's own
file (T1 item 4: "checked against the netlist from item 1"):

* ``reference.form: "subckt-call"``: klt rewrites the ``npn13G2`` and
  ``sg13_hv_*mos`` subcircuit calls into the runset's own ``Q``/``M`` cards
  (klayout-tools#9437).
* ``reference.ideal_passives`` (klayout-tools#11087): every value-only
  ``R``/``C``/``L`` card is bound to the drawn PDK device with the geometry
  from ``realization.json``, or -- for the three ``modeled_in_device``
  losses, bench-model elements with no physical device -- dropped (a
  parallel loss ``open``, a series loss ``short``). A ``cap_cmim`` binding
  also states what a SPICE capacitor cannot: ``m``, the realization's unit
  ``count`` when the value is drawn as a bank, and ``top``, its ``mim_top``
  node (klayout-tools#11559). Without a ``count`` the schematic's own ``m``
  carries through.
* ``deck_vars.run_mode: deep`` and nothing else, as the projected compare
  (layout/run_lvs_runset.sh) runs it; ``ignore_top_ports_mismatch`` is not
  set.

* ``hints.layout_short_nets`` (klayout-tools#11557): the ties the layout
  draws as tap devices and the schematic states as one net -- the distinct
  ``[tie, body]`` pairs of ``physical_only.taps``, sorted, so neither row
  order nor a repeated strip changes the request (issue #743). klt accepts a
  pair only where an extracted tap bridges the two named layout nets; the GDS
  names the body nets (NWell.text in each well, one Metal1-labelled substrate
  contact).

The substrate node of every bound resistor and inductor is the rail the
layout's ``ptap1`` ties close (``physical_only.taps``): the schematic has no
substrate terminal on these cards at all.

It only states the request; the verdict is ``klt lvs``'s. What this request
cannot make the runset match is recorded in layout/README.md, "LVS via the
PDK's own runset against the committed netlist".
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from lvs_reference import check_partition, parse_netlist_text  # noqa: E402
from lvs_runset_reference import PCELL_MODEL, _subckt_header  # noqa: E402

REPO = HERE.parent

REQUEST_NAME = "lvs_committed_request.json"
#: The PyCells whose ideal card binds to a runset device.
BINDABLE = ("cmim", "rppd", "rhigh", "inductor2")
#: klt's name for cards outside every active `.subckt`.
TOP_SCOPE = ".TOP"


def _die(msg: str) -> None:
    raise SystemExit(f"lvs_committed_request: {msg}")


def _substrate_net(rz: dict, nodes: set[str]) -> str:
    """The rail the substrate ties close: every `ptap1` row's `tie`, one net."""
    taps = rz.get("physical_only", {}).get("taps")
    if not isinstance(taps, list) or not taps:
        _die("realization.json physical_only.taps is missing; no rail to bind substrates to")
    ties = {t.get("tie") for t in taps if t.get("cell") == "ptap1"}
    if len(ties) != 1 or None in ties:
        _die(f"physical_only.taps: the ptap1 rows must tie one rail, got {sorted(map(str, ties))}")
    tie = ties.pop()
    if tie not in nodes:
        _die(f"the ptap1 tie net {tie!r} is not a schematic node")
    return tie


def tie_pairs(rz: dict) -> list[list[str]]:
    """The distinct ``[tie, body]`` pairs of ``physical_only.taps``, sorted."""
    taps = rz.get("physical_only", {}).get("taps") or []
    pairs = set()
    for k, tap in enumerate(taps):
        tie, body = tap.get("tie"), tap.get("body")
        if not tie or not body or tie == body:
            _die(f"physical_only.taps[{k}]: needs a tie and a different body, got {tie!r}, {body!r}")
        pairs.add((tie, body))
    return [list(p) for p in sorted(pairs)]


def _scope(text: str) -> str:
    """The circuit klt's binding scan files each card under: an active
    `.subckt`'s name, else `.TOP` (an xschem export's `**.subckt` wrapper is
    a comment until klt's top handling promotes it, after the bindings)."""
    for raw in text.splitlines():
        code = raw.split(";", 1)[0]
        t = code.split()
        if t and t[0].lower() == ".subckt":
            return t[1]
    return TOP_SCOPE


def ideal_passives(rz: dict, text: str) -> dict[str, dict]:
    """`reference.ideal_passives` for every value-only R/C/L card, in netlist
    order, from realization.json alone."""
    cards = parse_netlist_text(text, rz["in_scope"])
    try:
        check_partition(rz, cards)
    except ValueError as exc:
        _die(str(exc))
    nodes = {t for c in cards.values() for t in c[1:] if "=" not in t}
    sub = _substrate_net(rz, nodes)
    modeled = rz.get("modeled_in_device", {})
    bindings: dict[str, dict] = {}
    for inst, toks in cards.items():
        if toks[0][0].upper() not in "RCL":
            continue
        if inst in modeled:
            topology = modeled[inst].get("topology")
            if topology not in ("parallel", "series"):
                _die(f"{inst}: modeled_in_device topology must be parallel or series")
            bindings[inst] = {"drop": "open" if topology == "parallel" else "short"}
            continue
        spec = rz["in_scope"].get(inst)
        if spec is None:
            _die(f"{inst}: a value-only passive neither drawn nor modeled_in_device")
        pc = spec.get("pcell")
        if pc not in BINDABLE:
            _die(f"{inst}: no ideal_passives binding for PyCell {pc!r}")
        p = spec["params"]
        if pc == "cmim":
            if "mim_top" not in spec:
                _die(f"{inst}: a cmim without mim_top")
            bindings[inst] = {"model": PCELL_MODEL[pc], "w": p["w"], "l": p["l"],
                              "top": spec["mim_top"]}
            if "count" in spec:
                bindings[inst]["m"] = spec["count"]
        elif pc == "rppd":
            bindings[inst] = {"model": PCELL_MODEL[pc], "substrate": sub, "w": p["w"], "l": p["l"]}
        elif pc == "rhigh":
            g = spec["lvs_runset"]
            bindings[inst] = {"model": PCELL_MODEL[pc], "substrate": sub, "w": g["w"], "l": g["l"],
                              "ps": g["ps"], "b": g["b"]}
        else:
            bindings[inst] = {"model": PCELL_MODEL[pc], "substrate": sub, "w": p["w"], "s": p["s"],
                              "d": p["d"], "nr_r": str(p["nr_r"])}
    return bindings


def build(cell_dir: Path, deck_file: str, repo: Path = REPO, *, request_out: Path | None = None) -> Path:
    """``repo`` is the root ``realization.json``'s ``netlist`` resolves against."""
    rz = json.loads((cell_dir / "realization.json").read_text())
    netlist = repo / rz["netlist"]
    text = netlist.read_text()
    if not Path(deck_file).is_absolute():
        _die(f"--deck-file must be an absolute path, got {deck_file!r}")
    reference = os.path.relpath(netlist, cell_dir)
    request = {
        "schema": "klt.lvs.request/1",
        "engine": "klayout-runset",
        "layout": {"file": f"{rz['top_cell']}.gds", "top": rz["top_cell"]},
        "reference": {
            "netlist": reference,
            "top": _subckt_header(text, rz["top_cell"])[1],
            "form": "subckt-call",
            "ideal_passives": {_scope(text): ideal_passives(rz, text)},
        },
        "deck_file": deck_file,
        "deck_vars": {"run_mode": "deep"},
        "hints": {"layout_short_nets": {"nets": tie_pairs(rz)}},
    }
    out = request_out or cell_dir / REQUEST_NAME
    out.write_text(json.dumps(request, indent=2) + "\n")
    return out


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="lvs_committed_request.py",
                                 description="Derive the committed-netlist runset LVS request (issue #230).")
    ap.add_argument("cell_dir")
    ap.add_argument("--deck-file", required=True,
                    help="the PDK's own LVS runset (sg13g2.lvs), an absolute path")
    ap.add_argument("--request-out", type=Path, help="write the generated request here")
    args = ap.parse_args(argv[1:])
    out = build(Path(args.cell_dir).resolve(), args.deck_file, request_out=args.request_out)
    print(f"lvs_committed_request: wrote {os.path.relpath(out, REPO)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
