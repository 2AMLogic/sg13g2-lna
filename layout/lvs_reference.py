#!/usr/bin/env python3
"""Derive a scoped, plain-element LVS reference from design/netlist/lna.spice.

    python3 layout/lvs_reference.py layout/lna_core

Reads ``<cell-dir>/realization.json`` (which netlist instances the cell
draws, and with which PDK device) and writes
``<cell-dir>/<top>.lvs_reference.spice``: the in-scope subset of the design
netlist, one plain ``Q``/``M``/``R``/``C`` card per schematic instance, in
the class vocabulary klt's ``sg13g2`` extraction deck emits.

Why a derived reference beside the full-netlist compare: ``klt lvs`` is
also run against ``design/netlist/lna.spice`` itself (``lvs_full_request.json``)
and that compare cannot pair the two top circuits at all -- most of the
netlist is deliberately not drawn yet -- so it reports topology failures and
no per-device diagnosis. This reference restricts the compare to what was
drawn, so the remaining mismatches are about the drawn devices, not about
scope. It is a projection of the design netlist, never a hand-edited one:

* every in-scope instance keeps its own nodes and its own schematic value;
* the partition is exact -- every netlist instance must appear in exactly one
  of ``in_scope``/``modeled_in_device``/``out_of_scope`` in realization.json
  (``modeled_in_device``: bench-model loss elements with no physical device,
  issue #347), or this script fails (a new netlist device cannot silently fall out of both);
* the only things taken from realization.json are the device *class* each
  ideal element is realized as (330 ohm -> ``rppd``, 100 pF -> ``cap_cmim``)
  and that realization's drawn geometry (``rppd`` L/W).
"""

from __future__ import annotations

import hashlib
import json
import sys
from itertools import takewhile
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent

#: PDK PyCell -> (SPICE element letter, klt sg13g2 extraction-deck class).
#: pmosHV/nmosHV: the deck reports thick-oxide MOS under the plain
#: ``pfet``/``nfet`` classes (its MOS flavour lives only in the --pdk model
#: binding, not the class name -- klt docs/cli/lvs.md), so HV-vs-LV is not
#: something this compare can see.
PCELL_CLASS = {
    "npn13G2": ("Q", "npn13G2"),
    "pmosHV": ("M", "pfet"),
    "nmosHV": ("M", "nfet"),
    "rppd": ("R", "rppd"),
    "rhigh": ("R", "rhigh"),
    "cmim": ("C", "cap_cmim"),
    # inductor2: klt 0.9.2's sg13g2 extraction deck has no inductor device
    # class (the spiral extracts as plain TopMetal wire), so there is no class
    # to compare against; the instance is drawn and reported
    # (inductance_report.json) but emits no reference card. See layout/README.md.
    "inductor2": None,
}


def _um(value: str) -> str:
    """'1.005u' / '512u' -> '1.005U' (explicit micrometre suffix)."""
    v = value.strip().lower()
    if not v.endswith("u"):
        raise SystemExit(f"lvs_reference: expected a 'u'-suffixed length, got {value!r}")
    return v[:-1] + "U"


def _params(tokens: list[str]) -> dict[str, str]:
    out = {}
    for t in tokens:
        if "=" in t:
            k, v = t.split("=", 1)
            out[k.lower()] = v
    return out


def parse_netlist(path: Path, in_scope: dict | None = None) -> dict[str, list[str]]:
    return parse_netlist_text(Path(path).read_text(), in_scope)


def _subcircuit_kind(tokens: list[str], in_scope: dict) -> str:
    """Use the drawn device class, or the model for cards without a realization."""
    instance = tokens[0]
    if instance in in_scope:
        device = PCELL_CLASS[in_scope[instance]["pcell"]]
        return device[0] if device is not None else "X"
    # For a subcircuit call the last positional argument is the model.
    fields = list(takewhile(lambda t: "=" not in t, tokens[1:]))
    model = fields[-1].lower() if fields else ""
    return {"npn13g2": "Q", "sg13_hv_pmos": "M", "sg13_hv_nmos": "M"}.get(model, "X")


def _check_card(tokens: list[str], in_scope: dict) -> None:
    """Check the required fields of the device cards emitted by the schematic."""
    instance = tokens[0]
    kind = instance[0].upper()
    if kind == "X":
        kind = _subcircuit_kind(tokens, in_scope)
    elif kind not in ("R", "C", "L"):
        return
    if kind in ("R", "C", "L"):
        count, expected = 3, "two nodes and a value"
        if len(tokens) > 3:
            key, _, value = tokens[3].partition("=")
            if key.upper() == kind and value:
                count = 2  # With a named value, only the two nodes are positional.
    elif kind in ("Q", "M"):
        count, expected = 5, "four nodes and a model"
    else:
        count, expected = 1, "a subcircuit name"

    fields = tokens[1:1 + count]
    if len(fields) < count or any("=" in field for field in fields):
        raise SystemExit(f"lvs_reference: {instance}: expected {expected}")
    params = _params(tokens[1 + count:])
    for key, value in params.items():
        if not value:
            raise SystemExit(f"lvs_reference: {instance}: missing value for {key}")
    if kind == "M" and not {"w", "l"} <= params.keys():
        raise SystemExit(f"lvs_reference: {instance}: expected MOS parameters w and l")


def parse_netlist_text(text: str, in_scope: dict | None = None) -> dict[str, list[str]]:
    cards: dict[str, list[str]] = {}
    if in_scope is None:
        in_scope = {}
    for raw in text.splitlines():
        # Inline comments cannot supply a missing value, model, or parameter.
        code = raw.partition("//")[0].partition(";")[0]
        toks = list(takewhile(lambda t: not t.startswith("$"), code.split()))
        if not toks or toks[0].startswith(("*", ".")):
            continue
        if toks[0] in cards:
            raise SystemExit(f"lvs_reference: duplicate instance {toks[0]}")
        _check_card(toks, in_scope)
        cards[toks[0]] = toks
    return cards


def partition_diff(rz: dict, cards: dict) -> tuple[list[str], list[str], list[str]]:
    """Instance names in multiple groups, unassigned, or absent from the netlist."""
    in_scope = rz["in_scope"]
    modeled = rz.get("modeled_in_device", {})
    out_scope = rz["out_of_scope"]
    if not isinstance(in_scope, dict) or not isinstance(modeled, dict):
        raise ValueError("realization.json in_scope and modeled_in_device must be objects")
    if not isinstance(out_scope, (dict, list)):
        raise ValueError("realization.json out_of_scope must be an object or list")
    drawn, losses, omitted = set(in_scope), set(modeled), set(out_scope)
    both = (drawn & losses) | (drawn & omitted) | (losses & omitted)
    assigned = drawn | losses | omitted
    return sorted(both), sorted(cards.keys() - assigned), sorted(assigned - cards.keys())


def check_partition(rz: dict, cards: dict) -> None:
    both, missing, stale = partition_diff(rz, cards)
    if both or missing or stale:
        raise ValueError(
            "realization.json does not partition the netlist: "
            f"in both={both} unassigned={missing} not-in-netlist={stale}"
        )


def build(cell_dir: Path, repo: Path = REPO) -> Path:
    """``repo`` is the root ``realization.json``'s ``netlist`` resolves against
    (overridable so unit tests can point at a temp netlist)."""
    rz = json.loads((cell_dir / "realization.json").read_text())
    raw = (repo / rz["netlist"]).read_bytes()
    cards = parse_netlist_text(raw.decode(), rz["in_scope"])
    try:
        check_partition(rz, cards)
    except ValueError as exc:
        raise SystemExit(f"lvs_reference: {exc}") from exc

    in_scope = rz["in_scope"]
    modeled = rz.get("modeled_in_device", {})
    sha = hashlib.sha256(raw).hexdigest()
    out_lines = [
        f"* {rz['top_cell']} LVS reference -- GENERATED by layout/lvs_reference.py; do not edit.",
        f"* source: {rz['netlist']} sha256:{sha}",
        f"* scope:  {cell_dir.name}/realization.json (in_scope: {', '.join(in_scope)})",
        "* Plain-element form, klt sg13g2 extraction-deck classes. Values are the",
        "* schematic's own; drawn geometry (rppd L/W) is the realization's.",
    ]
    if modeled:
        out_lines.insert(3, f"* modeled_in_device (no card): {', '.join(modeled)}")
    for inst in cards:  # netlist order
        if inst not in in_scope:
            continue
        toks = cards[inst]
        spec = in_scope[inst]
        if PCELL_CLASS[spec["pcell"]] is None:
            continue  # drawn but not extractable as a device class
        letter, cls = PCELL_CLASS[spec["pcell"]]
        name = letter + (inst[1:] if inst[0].upper() == "X" else inst)
        p = _params(toks)
        if letter == "Q":
            # XQn c b e s npn13G2 Nx=N  ->  Qn c b e s npn13G2 NE=N
            nodes = toks[1:5]
            out_lines.append(f"{name} {' '.join(nodes)} {cls} NE={int(p.get('nx', '1'))}")
        elif letter == "M":
            # XMn d g s b sg13_hv_pmos w= l= ng= m=  ->  Mn d g s b pfet L= W=
            nodes = toks[1:5]
            if int(p.get("m", "1")) != 1:
                raise SystemExit(f"lvs_reference: {inst}: m>1 not supported")
            out_lines.append(f"{name} {' '.join(nodes)} {cls} L={_um(p['l'])} W={_um(p['w'])}")
        elif letter == "R":
            # Rn a b <ohms> m=1  ->  Rn a b <ohms> rppd L= W=
            nodes, value = toks[1:3], toks[3]
            rp = spec["params"]
            out_lines.append(f"{name} {' '.join(nodes)} {value} {cls} L={_um(rp['l'])} W={_um(rp['w'])}")
        elif letter == "C":
            # Cn a b <farads> m=1  ->  Cn a b <farads> cap_cmim
            nodes, value = toks[1:3], toks[3]
            out_lines.append(f"{name} {' '.join(nodes)} {value.upper()} {cls}")
    out_lines.append(".END")
    out = cell_dir / f"{rz['top_cell']}.lvs_reference.spice"
    out.write_text("\n".join(out_lines) + "\n")
    return out


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print(__doc__.split("\n\n")[1], file=sys.stderr)
        return 2
    out = build(Path(argv[1]).resolve())
    print(f"lvs_reference: wrote {out.relative_to(REPO)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
