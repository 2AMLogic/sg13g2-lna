#!/usr/bin/env python3
"""Drawn-passive variant of the matched LNA (issue #707): generator and reducer.

The variant is DERIVED, never hand-edited: every R and C of
design/netlist/lna.spice that layout/lna_core/realization.json draws
(`in_scope`) is replaced by its PDK device at the drawn geometry and unit
count. Inductors and their loss resistors (`modeled_in_device`) stay as they
are. The benches, ports, HBT/MOS corner map and measurement lists are
lna_variant_campaign.py's, variant `matched`.

  gen     write netlists and `klt sim` requests: `control_<analysis>` (the
          unmodified netlist), `drawn_<analysis>` (every
          resistor x capacitor corner on the process axis) and `probe` (each drawn geometry alone,
          to read R and C back from the loaded models)
  reduce  validate the reports and write the CSVs and the record
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import importlib.util
import json
import math
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
_spec = importlib.util.spec_from_file_location("lna_variant_campaign", HERE / "lna_variant_campaign.py")
V = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(V)

REALIZATION = REPO / "layout" / "lna_core" / "realization.json"
RECORDS = HERE / "records"

GRADED_LABELS = ["typ", "bcs", "wcs"]
GRADED = [V.norm_key(l, t, v) for l in GRADED_LABELS for t in V.TEMPS for v in V.VDDS]
RC = ["typ", "bcs", "wcs"]
COMBOS = [(r, c) for r in RC for c in RC]
ANALYSES = list(V.ANALYSES)
RES_LIB = "libs.tech/ngspice/models/cornerRES.lib"
CAP_LIB = "libs.tech/ngspice/models/cornerCAP.lib"
R3_OSDI = "$PDK_ROOT/ihp-sg13g2/libs.tech/ngspice/osdi/r3_cmc.osdi"
PROBE_F = 1e6

# The committed ideal-passive figures (DUT sha256 151aec66...), one slice per temperature.
REFERENCE_IDS = ["20261106-054735-64b37ae", "20261116-022647-eacd53a", "20261116-023212-eacd53a"]
# Control comparison: the strict replay rule the repo's envelope campaigns use
# (sim/lna-core-envelope, REPLAY_REL_TOL), with an absolute floor for exact zeros.
CONTROL_REL_TOL = 1e-6
CONTROL_ABS_TOL = 1e-12

# Figures the record states per cell: (column, label, scale)
FIGURES = [
    ("ic1", "I_C1 [mA]", 1e3), ("s21_db_min", "gain, in-band min [dB]", 1),
    ("nf290_db_worst", "NF 290 K, worst [dB]", 1), ("s11_db_worst", "S11 worst [dB]", 1),
    ("s22_db_worst", "S22 worst [dB]", 1), ("mu_min", "mu min 10M-30G", 1),
    ("mu_band_min", "mu in-band min", 1), ("s11_mag_max", "max abs(S11)", 1),
    ("s22_mag_max", "max abs(S22)", 1), ("pdc", "Pdc [mW]", 1e3),
]
# Ratified rows, unchanged: (column, text, passes)
LIMITS = [
    ("s21_db_min", "gain > 15 dB", lambda x: x > 15),
    ("nf290_db_worst", "NF < 1.5 dB", lambda x: x < 1.5),
    ("s11_db_worst", "S11 < -10 dB", lambda x: x < -10),
    ("s22_db_worst", "S22 < -10 dB", lambda x: x < -10),
    ("mu_min", "mu > 1 (10 MHz-30 GHz)", lambda x: x > 1),
    ("ic1", "I_C1 <= 4.5 mA", lambda x: x <= 4.5e-3),
    ("pdc", "Pdc < 10 mW", lambda x: x < 10e-3),
]
# Cells the record tabulates for every passive corner: nominal plus the committed
# binding cells (S11; S22 and gain share one; NF).
KEY_CELLS = [
    ("nominal", V.norm_key("typ", 27, 1.80)),
    ("binding S11", V.norm_key("bcs", -40, 1.98)),
    ("binding S22 and gain", V.norm_key("wcs", 125, 1.62)),
    ("binding NF", V.norm_key("wcs", 125, 1.98)),
]


# --- generator ------------------------------------------------------------

def rc_cards(netlist_text: str) -> dict:
    """name -> (node_a, node_b, value) for every R and C card."""
    cards = {}
    for line in netlist_text.splitlines():
        if line[:1] not in ("R", "C", "r", "c"):
            continue
        tok = line.split()
        if len(tok) != 5 or tok[4] != "m=1":
            raise SystemExit(f"drawn-passives: unsupported R/C card (expected '<name> a b value m=1'): {line!r}")
        if tok[0] in cards:
            raise SystemExit(f"drawn-passives: duplicate netlist card {tok[0]}")
        cards[tok[0]] = (tok[1], tok[2], tok[3])
    return cards


def check_partition(cards: dict, real: dict) -> None:
    """Every netlist R/C is listed in exactly one section; every in_scope and
    modeled_in_device R/C entry has a netlist card."""
    sections = ("in_scope", "modeled_in_device", "out_of_scope")
    problems = []
    for name in cards:
        hits = [s for s in sections if name in real.get(s, {})]
        if len(hits) != 1:
            problems.append(f"netlist card {name} is listed in {hits or 'none of ' + ', '.join(sections)}")
    for s in sections[:2]:
        for name in real.get(s, {}):
            if name[:1] in ("R", "C") and name not in cards:
                problems.append(f"{s} entry {name} has no netlist card")
    if problems:
        raise SystemExit("drawn-passives: netlist and realization.json disagree:\n  " + "\n  ".join(problems))


def substrate_tie(real: dict) -> str:
    """The netlist net the drawn substrate is tied to (resistor `bn` terminal)."""
    phys = real["physical_only"]
    ties = {t["tie"] for t in phys["taps"] if t["body"] == phys["substrate_net"]}
    if len(ties) != 1:
        raise SystemExit(f"drawn-passives: substrate tie is not unique: {sorted(ties)}")
    return ties.pop()


def device_cards(name: str, a: str, b: str, entry: dict, bn: str) -> list[str]:
    """The PDK instance line(s) replacing one ideal card."""
    cell, p, count = entry["pcell"], entry["params"], entry.get("count", 1)
    geom = " ".join(f"{k}={p[k]}" for k in ("w", "l", "b") if k in p)
    if set(p) - {"w", "l", "b"}:
        raise SystemExit(f"drawn-passives: {name}: unhandled device parameter(s) {sorted(set(p) - {'w', 'l', 'b'})}")
    if name[0] in "Rr" and cell in ("rppd", "rhigh") and count == 1:
        return [f"X{name} {a} {b} {bn} {cell} {geom}"]
    if name[0] in "Cc" and cell == "cmim":
        top = entry.get("mim_top")
        if top not in (a, b):
            raise SystemExit(f"drawn-passives: {name}: mim_top {top!r} is not one of its nodes {a}, {b}")
        bottom = b if top == a else a
        # cap_cmim pin order is PLUS (top, Metal3) MINUS (bottom).
        return [f"X{name}_{i} {top} {bottom} cap_cmim {geom}" for i in range(count)]
    raise SystemExit(f"drawn-passives: {name}: cannot realize pcell {cell!r} (count {count})")


def drawn_dut(netlist_text: str, real: dict) -> str:
    cards = rc_cards(netlist_text)
    check_partition(cards, real)
    bn = substrate_tie(real)
    out = []
    for line in netlist_text.splitlines():
        name = line.split()[0] if line.split() else ""
        if name in cards and name in real["in_scope"]:
            a, b, value = cards[name]
            out.append(f"* DRAWN PASSIVE: ideal {name} = {value}")
            out += device_cards(name, a, b, real["in_scope"][name], bn)
        else:
            out.append(line)
    return "\n".join(out) + "\n"


def drawn_netlist(analysis: str, real: dict) -> str:
    base = V.netlist("matched", analysis, "")
    dut = V.dut_subckt("design", None)
    _, tail = base.split(dut)
    return (
        f"* sg13g2-lna DERIVED VARIANT drawn-passives (issue #707) analysis={analysis}\n"
        "* Generated by sim/lna-characterization/drawn_passives.py -- do not edit.\n"
        "* NOT the committed netlist: drawn R and C are PDK devices; inductors unchanged.\n"
        f"* Source: design/netlist/lna.spice sha256 {V.sha256(V.LIVE_NETLIST)}\n"
        f"*         layout/lna_core/realization.json sha256 {V.sha256(REALIZATION)}\n"
        "* Port convention: 50 Ohm at both ports. Bias: VDD per corner via klt sim `alter vdd`.\n"
        ".options gmin=1e-10 tnom=27\n" + drawn_dut(dut, real) + tail
    )


def rc_sections(r: str, c: str) -> list[dict]:
    return [{"lib": RES_LIB, "section": f"res_{r}"}, {"lib": CAP_LIB, "section": f"cap_{c}"}]


def combo_name(r: str, c: str) -> str:
    return f"r-{r}_c-{c}"


def proc_name(label: str, r: str, c: str) -> str:
    """One `klt sim` process entry: an HBT+MOS corner with a passive combination."""
    return f"{label}_{combo_name(r, c)}"


def drawn_request(netlist_name: str, analysis: str, combos, cells, backend=None) -> dict:
    """One request (one fleet job) per analysis: its process axis is the product
    of the HBT+MOS corners and the passive combinations."""
    req = V.corner_request(netlist_name, V.analysis_card(analysis), V.measurements(analysis),
                           cells=cells, backend=backend)
    req["corners"]["process"] = [
        {"name": proc_name(p["name"], r, c), "sections": p["sections"] + rc_sections(r, c)}
        for r, c in combos for p in req["corners"]["process"]]
    req["options"]["timeout_s"] = 300
    req["options"]["osdi_preload"] = req["options"]["osdi_preload"] + [R3_OSDI]
    return req


def probe_devices(real: dict, cards: dict) -> list[tuple]:
    """One (first instance name, entry) per drawn R and C instance."""
    return [(n, real["in_scope"][n]) for n in cards if n in real["in_scope"]]


def probe_inputs(real: dict) -> tuple[str, list[dict]]:
    cards = rc_cards(V.dut_subckt("design", None))
    lines = ["* sg13g2-lna drawn-passive model probe (issue #707): each drawn R/C alone\n"
             "* Generated by sim/lna-characterization/drawn_passives.py -- do not edit.\n"
             ".options gmin=1e-12 tnom=27\n", "Vdd vdd 0 dc 1.8\n", "Rdd vdd 0 1k\n"]
    meas = []
    for name, entry in probe_devices(real, cards):
        node = f"p{name.lower()}"
        lines.append(f"V{name} {node} 0 dc 0.1 ac 1\n")
        # Same generator as the DUT; node b and the substrate are both ground.
        e = dict(entry, mim_top=node) if "mim_top" in entry else entry
        lines += [x + "\n" for x in device_cards(name, node, "0", e, "0")]
        if name[0] == "R":
            meas.append({"name": f"r_{name.lower()}", "expr": f"-1/real(i(v{name.lower()}))", "unit": "Ohm"})
        else:
            meas.append({"name": f"c_{name.lower()}",
                         "expr": f"-imag(i(v{name.lower()}))/(2*pi*{PROBE_F:g})", "unit": "F"})
    return "".join(lines), meas


def probe_request(netlist_name: str, meas: list[dict], backend=None) -> dict:
    req = {
        "netlist": netlist_name,
        "models": {"pdk": "ihp-sg13g2"},
        "corners": {
            "process": [{"name": combo_name(r, c), "sections": rc_sections(r, c)} for r, c in COMBOS],
            "supply_v": {"vdd": [1.8]}, "temperature_c": list(V.TEMPS),
        },
        "analysis": {"kind": "ac", "args": f"lin 1 {PROBE_F:g} {PROBE_F:g}"},
        "measurements": meas,
        "options": {"timeout_s": 900, "keep_artifacts": True, "osdi_preload": [R3_OSDI],
                    "stage_model_inputs": True, "ngspice_init": ["set numdgt=8"]},
    }
    if backend:
        req["backend"] = backend
    return req


def cmd_gen(a):
    out = Path(a.outdir)
    out.mkdir(parents=True, exist_ok=True)
    real = json.loads(REALIZATION.read_text())
    cells = [V.norm_key(*V.NOMINAL)] if a.smoke else GRADED
    combos = [("typ", "typ")] if a.smoke else COMBOS

    def put(stem, netlist_text, req):
        (out / f"{stem}.spice").write_text(netlist_text)
        (out / f"{stem}.request.json").write_text(json.dumps(req, indent=2) + "\n")

    for an in ANALYSES:
        stem = f"control_{an}"
        put(stem, V.netlist("matched", an, ""), V.corner_request(
            f"{stem}.spice", V.analysis_card(an), V.measurements(an), cells=cells, backend=a.backend))
        stem = f"drawn_{an}"
        put(stem, drawn_netlist(an, real), drawn_request(f"{stem}.spice", an, combos, cells, a.backend))
    text, meas = probe_inputs(real)
    put("probe", text, probe_request("probe.spice", meas, a.backend))
    print(f"gen: wrote {2 * len(ANALYSES) + 1} request/netlist pairs in {out}")


# --- reducer --------------------------------------------------------------

def read_report(path: Path, keys, names, issues: list) -> dict:
    """-> {cell: values} for the valid cells of one report."""
    def emit(kind, cell=None, measurement=None, detail=""):
        issues.append(f"{path.name}: {kind} {cell} {measurement or ''} {detail}".strip())
    if not path.exists():
        emit("missing_report")
        return {}
    cells, _ = V.validate_report_cells(json.loads(path.read_text()).get("corners", []), keys, names, emit)
    return {k: c["values"] for k, c in cells.items() if c.get("valid")}


def split_combos(cells: dict) -> dict:
    """Report cells keyed by proc_name() -> {(r, c): {graded cell: values}}."""
    return {(r, c): {k: cells[(proc_name(k[0], r, c),) + k[1:]] for k in GRADED
                     if (proc_name(k[0], r, c),) + k[1:] in cells}
            for r, c in COMBOS}


def read_variant(cdir: Path, variant: str, keys, issues: list) -> dict:
    """-> {cell: merged values over the four analyses}; a cell counts only if
    all four analyses are valid there."""
    merged, seen = {}, {}
    for an in ANALYSES:
        names = [m["name"] for m in V.measurements(an)]
        for key, values in read_report(cdir / f"{variant}_{an}.report.json", keys, names, issues).items():
            merged.setdefault(key, {}).update(values)
            seen[key] = seen.get(key, 0) + 1
    return {k: v for k, v in merged.items() if seen[k] == len(ANALYSES)}


def load_reference(records: Path = RECORDS) -> dict:
    ref = {}
    for rid in REFERENCE_IDS:
        with open(records / f"{rid}-summary.csv", newline="") as f:
            for row in csv.DictReader(f):
                if row["variant"] != "matched":
                    continue
                key = V.norm_key(row["corner_label"], row["temp_c"], row["vdd_v"])
                values = {}
                for k, x in row.items():
                    if k in ("variant", "corner_label", "temp_c", "vdd_v", "status") or x == "":
                        continue
                    values[k] = float(x)
                ref.setdefault(key, {}).update(values)
    return ref


def compare_control(control: dict, ref: dict) -> tuple[int, list, float]:
    """-> (values compared, mismatches, largest relative difference)."""
    n, bad, worst = 0, [], 0.0
    for key, values in control.items():
        for name, want in ref.get(key, {}).items():
            got = values.get(name)
            if got is None:
                continue
            n += 1
            if want != got:
                worst = max(worst, abs(got - want) / max(abs(want), abs(got)))
            if not math.isclose(got, want, rel_tol=CONTROL_REL_TOL, abs_tol=CONTROL_ABS_TOL):
                bad.append((key, name, want, got))
    return n, bad, worst


def check_probe(probe: dict, names: list[str]) -> list[str]:
    """The loaded models must show: each resistor ordered bcs < typ < wcs along
    the resistor axis and unchanged by the capacitor axis, and the converse."""
    problems = []
    for t in V.TEMPS:
        for name in names:
            is_r = name.startswith("r_")
            val = {(r, c): probe[V.norm_key(combo_name(r, c), t, 1.8)][name] for r, c in COMBOS}
            for other in RC:
                seq = [val[(x, other) if is_r else (other, x)] for x in ("bcs", "typ", "wcs")]
                if not seq[0] < seq[1] < seq[2]:
                    problems.append(f"{name} at {t} C: own-axis corners not ordered bcs<typ<wcs: {seq}")
            for own in RC:
                seq = [val[(own, x) if is_r else (x, own)] for x in RC]
                if not math.isclose(min(seq), max(seq), rel_tol=1e-6):
                    problems.append(f"{name} at {t} C: moved with the other passive axis: {seq}")
    return problems


def misses(cells: dict, column: str, passes) -> list:
    return [k for k, v in cells.items() if not passes(v[column])]


def _f(x, scale=1):
    return f"{x * scale:.6g}"


def cmd_reduce(a):
    cdir = Path(a.corners_dir)
    rid = a.record_id
    real = json.loads(REALIZATION.read_text())
    issues: list[str] = []
    control = read_variant(cdir, "control", GRADED, issues)
    dkeys = [(proc_name(k[0], r, c),) + k[1:] for r, c in COMBOS for k in GRADED]
    drawn = split_combos(read_variant(cdir, "drawn", dkeys, issues))
    _, pmeas = probe_inputs(real)
    pnames = [m["name"] for m in pmeas]
    pkeys = [V.norm_key(combo_name(r, c), t, 1.8) for r, c in COMBOS for t in V.TEMPS]
    probe = read_report(cdir / "probe.report.json", pkeys, pnames, issues)
    if issues:
        print("\n".join(issues[:40]), file=sys.stderr)
        raise SystemExit(f"reduce: FAILED, {len(issues)} report issue(s); no record written")
    ref = load_reference()
    n_cmp, bad, worst = compare_control(control, ref)
    probe_problems = check_probe(probe, pnames)

    out = Path(a.records_dir)
    keycols = ["variant", "res_corner", "cap_corner", "corner_label", "temp_c", "vdd_v"]
    rows = [("control_ideal_passives", "", "", k, v) for k, v in control.items()]
    rows += [("drawn_passives_derived", r, c, k, v) for (r, c), cells in drawn.items() for k, v in cells.items()]
    cols = [x for x in next(iter(drawn.values()))[GRADED[0]] if not x.startswith(("delta_mag_f", "nf290_db_f"))
            and not (len(x) > 4 and x[-4] == "f" and x[-3:].isdigit()) and not x.endswith("_hz")]

    def write(name, fields, data):
        with open(out / f"{rid}-{name}.csv", "w", newline="") as f:
            w = csv.writer(f, lineterminator="\n")
            w.writerow(fields)
            w.writerows(data)

    write("summary", keycols + cols,
          [[v, r, c, k[0], k[1], k[2]] + [vals[x] for x in cols] for v, r, c, k, vals in rows])
    write("compare", keycols[1:] + [x for col, _, _ in FIGURES for x in (col, f"ideal_{col}", f"d_{col}")],
          [[r, c, k[0], k[1], k[2]] + [y for col, _, _ in FIGURES
                                       for y in (vals[col], ref[k].get(col, ""),
                                                 vals[col] - ref[k][col] if col in ref[k] else "")]
           for (r, c), cells in drawn.items() for k, vals in cells.items()])
    write("probe", ["res_corner", "cap_corner", "temp_c"] + pnames,
          [[r, c, t] + [probe[V.norm_key(combo_name(r, c), t, 1.8)][n] for n in pnames]
           for r, c in COMBOS for t in V.TEMPS])

    # pdc / ic1 are absent from the 125 C ideal slice (it ran no op request):
    # the same-campaign control supplies the ideal value there.
    ideal = {k: {**control[k], **ref[k]} for k in GRADED}
    no_ref = sorted({col for col, _, _ in FIGURES for k in GRADED if col not in ref[k]})

    md = [f"# Record {rid} -- DERIVED VARIANT: drawn PDK resistors and MIM capacitors", ""]
    md += [
        "**This is a derived variant of the matched LNA, not the committed netlist.** No figure here is",
        "evidence for `design/netlist/lna.spice`. Issue #707. No limit, spec row or design value changes.",
        "",
        f"- **DUT source**: `design/netlist/lna.spice` sha256 `{V.sha256(V.LIVE_NETLIST)}` and",
        f"  `layout/lna_core/realization.json` sha256 `{V.sha256(REALIZATION)}`; every `in_scope` R and C",
        "  is its PDK device at the drawn geometry and unit count (`drawn_passives.py`).",
        "  Inductors and `Rle`/`Rlc`/`Rlb` are unchanged.",
        f"- **Substrate**: resistor `bn` -> `{substrate_tie(real)}` (the drawn `{real['physical_only']['substrate_net']}` net's tap tie).",
        "- **Benches**: variant `matched` of `lna_variant_campaign.py`: `op`, `sp_band`, `sp_stab`,",
        "  `noise` (50 Ohm ports; analysis lines in each request JSON); `r3_cmc.osdi` preloaded.",
        "- **Grid**: the 27 graded corners (typ/bcs/wcs HBT+MOS x -40/27/125 C x 1.62/1.80/1.98 V),",
        "  for all 9 combinations of resistor corner and capacitor corner (`res_*` x `cap_*`).",
        "- **Ideal-passive reference**: committed records " + ", ".join(f"`{x}`" for x in REFERENCE_IDS) + ".",
    ]
    md += [a.provenance.strip(), ""] if a.provenance else [""]

    md += ["## Control: unmodified netlist in the same campaign", "",
           f"Rule: relative difference <= {CONTROL_REL_TOL:g} (absolute floor {CONTROL_ABS_TOL:g}), the strict replay",
           "rule of `sim/lna-core-envelope`, on every column shared with the reference summaries.", "",
           f"**{'REPRODUCED' if not bad else 'NOT REPRODUCED'}**: {len(control)} cells, {n_cmp} values compared,",
           f"{len(bad)} outside the rule; largest relative difference {worst:.3g}.", ""]
    for key, name, want, got in bad[:20]:
        md.append(f"- {V.cell_text(key)} `{name}`: committed {want!r}, control {got!r}")

    md += ["", "## The corners reached the devices", "",
           "Read from the loaded models (`probe` request: each drawn device alone, AC at 1 MHz).",
           f"Check (resistors order bcs < typ < wcs on the resistor axis and ignore the capacitor axis;",
           f"capacitors the converse): **{'PASS' if not probe_problems else 'FAIL'}**. At 27 C:", "",
           "| Device | drawn geometry | bcs | typ | wcs |", "|---|---|---|---|---|"]
    md += [f"- {p}" for p in probe_problems]
    for name, entry in probe_devices(real, rc_cards(V.dut_subckt("design", None))):
        col = f"{name[0].lower()}_{name.lower()}"
        vals = [probe[V.norm_key(combo_name(x, "typ") if name[0] == "R" else combo_name("typ", x), 27, 1.8)][col]
                for x in ("bcs", "typ", "wcs")]
        geom = " ".join(f"{k}={v}" for k, v in entry["params"].items())
        unit, scale = ("Ohm", 1) if name[0] == "R" else ("pF", 1e12)
        md.append(f"| `{name}` | {entry['pcell']} {geom} x{entry.get('count', 1)} | "
                  + " | ".join(f"{_f(x, scale)} {unit}" for x in vals) + " |")

    typ = drawn[("typ", "typ")]
    md += ["", "## Device models alone: typical passives, 27 graded corners", "",
           "Change = drawn minus ideal at the same cell.", "",
           "| Figure | ideal range | drawn range | change range |", "|---|---|---|---|"]
    for col, label, s in FIGURES:
        i = [ideal[k][col] for k in GRADED]
        d = [typ[k][col] for k in GRADED]
        c = [typ[k][col] - ideal[k][col] for k in GRADED]
        md.append(f"| {label} | {_f(min(i), s)} .. {_f(max(i), s)} | {_f(min(d), s)} .. {_f(max(d), s)} "
                  f"| {min(c) * s:+.4g} .. {max(c) * s:+.4g} |")

    md += ["", "## Passive corners at the nominal and binding cells", "",
           "Each entry is `value (change from ideal)`. Columns are resistor/capacitor corner."]
    for title, key in KEY_CELLS:
        md += ["", f"### {title}: {V.cell_text(key)}", "",
               "| Figure | ideal | " + " | ".join(f"{r}/{c}" for r, c in COMBOS) + " |",
               "|---|---|" + "---|" * len(COMBOS)]
        for col, label, s in FIGURES:
            md.append(f"| {label} | {_f(ideal[key][col], s)} | " + " | ".join(
                f"{_f(drawn[rc][key][col], s)} ({(drawn[rc][key][col] - ideal[key][col]) * s:+.3g})"
                for rc in COMBOS) + " |")

    md += ["", "## Limits, over all 27 cells x 9 passive combinations", "",
           "| Row | ideal: cells missing (of 27) | drawn typ/typ: missing (of 27) | drawn all: missing (of 243) "
           "| worst drawn value (cell, R/C) |", "|---|---|---|---|---|"]
    every = {(rc, k): v for rc, cells in drawn.items() for k, v in cells.items()}
    for col, text, passes in LIMITS:
        # "worst" is the value nearest or furthest beyond the limit.
        pick = min if col in ("s21_db_min", "mu_min") else max
        where = pick(every, key=lambda x: every[x][col])
        n_all = len(misses(every, col, passes))
        md.append(f"| {text} | {len(misses(ideal, col, passes))} | {len(misses(typ, col, passes))} "
                  f"| **{n_all} MISS**" .replace("**0 MISS**", "0") + f" | {every[where][col]:.10g} "
                  f"({V.cell_text(where[1])}, {where[0][0]}/{where[0][1]}) |")
    for name, label in (("s11_mag_max", "max abs(S11)"), ("s22_mag_max", "max abs(S22)")):
        md.append(f"\nLargest broadband {label} over the 243 drawn cells: {max(v[name] for v in every.values()):.10g}.")

    md += ["", "## Limits of this variant", "",
           "- `cap_cmim` has no substrate terminal: bottom-plate capacitance to substrate and all wiring",
           "  parasitics are **not** in this variant (extraction, #232).",
           "- Inductor geometry and tolerance are unchanged; device mismatch, IIP3 and yield are not measured.",
           "- The `r3_cmc` resistors carry tempco and their own noise; the change at -40 / 125 C includes both.",
           f"- Ideal values for {', '.join(f'`{x}`' for x in no_ref) or '(none)'} come from the same-campaign control where a",
           "  committed slice carries no such column (the 125 C slice ran no `op` request).",
           "", f"Files: `{rid}-summary.csv`, `{rid}-compare.csv`, `{rid}-probe.csv`;",
           f"`netlist-snapshots/{rid}/`, `corners/{rid}/`.", ""]
    (out / f"{rid}.md").write_text("\n".join(md))
    print(f"reduce: wrote {out / (rid + '.md')}")
    if bad or probe_problems:
        raise SystemExit("reduce: control replay or probe check FAILED (see the record)")


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    g = sub.add_parser("gen")
    g.add_argument("--outdir", required=True)
    g.add_argument("--smoke", action="store_true", help="nominal cell, typ/typ only (plumbing check)")
    g.add_argument("--backend")
    g.set_defaults(fn=cmd_gen)
    r = sub.add_parser("reduce")
    r.add_argument("--corners-dir", required=True)
    r.add_argument("--records-dir", required=True)
    r.add_argument("--record-id", required=True)
    r.add_argument("--provenance", default="", help="markdown bullets appended to the record header")
    r.set_defaults(fn=cmd_reduce)
    a = p.parse_args(argv)
    a.fn(a)


if __name__ == "__main__":
    main()
