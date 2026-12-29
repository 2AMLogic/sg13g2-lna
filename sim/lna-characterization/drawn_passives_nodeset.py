#!/usr/bin/env python3
"""Retry of the drawn-passive cells ngspice could not solve (issue #733).

The circuit, models, passive corners, analyses, measurements and limits are
those of the issue #707 campaign (drawn_passives.py): each retry deck is byte
for byte that campaign's deck. The only addition is a `.nodeset` STARTING
GUESS per corner (`options.nodeset`), read from the DC operating point of the
IDEAL-passive netlist at the same HBT/MOS corner, temperature and VDD. A
nodeset is not an initial condition and does not hold a node at a voltage.

  gen-hints  write the ideal-passive operating-point request (all DUT nodes)
  gen-retry  read its report; write the hints and the four retry requests
  gen-polish-nodes, gen-polish  the follow-up that resolves seeded/unseeded
             differences (below)
  reduce     validate, merge with the baseline and write the record

The unseeded solves mostly went through homotopy and, at ngspice's default
reltol, stop at slightly different values from the seeded ones. The follow-up
solves each EQUIVALENCE cell at reltol=POLISH_RELTOL twice: started from the
unseeded solution's own node voltages (`unseeded_nodes`: the baseline deck,
unseeded, also printing the nodes) and from the ideal hint. The same operating
point must come out of both, under the same comparison rule. Its results are a
diagnostic only: coverage and limits never use them.

Retried: every (cell, analysis) pair the baseline has no result for, plus all
four analyses of the EQUIVALENCE cells, which the baseline did solve and which
must come out the same with the starting guess (tolerance: the control replay
rule, relative 1e-6, absolute 1e-12, fixed before the retry ran).
"""
from __future__ import annotations

import argparse
import csv
import importlib.util
import json
import math
import sys
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
_spec = importlib.util.spec_from_file_location("drawn_passives", HERE / "drawn_passives.py")
D = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(D)
V = D.V

BASELINE_ID = "20261225-192446-5e07824a"
HINT_STEM = "ideal_nodes"
RETRY_STEMS = [f"retry_{an}" for an in D.ANALYSES]
# The instance of the DUT in each bench: its internal nodes are <inst>.<node>.
INSTANCE = {"op": "xa", "sp_band": "xa", "sp_stab": "xa", "noise": "xb"}
NODE_PREFIX = "nv_"
NODES_STEM = "unseeded_nodes"
STARTS = ["unseeded", "ideal"]
POLISH_STEMS = [f"tight_{s}_{an}" for s in STARTS for an in D.ANALYSES]
POLISH_RELTOL = "1e-7"
OPTIONS_LINE = ".options gmin=1e-10 tnom=27\n"
# Baseline-solved drawn cells re-run with the starting guess: one per
# resistor/capacitor combination, over all three HBT+MOS corners, temperatures
# and supplies, chosen before the retry ran.
EQUIVALENCE = [
    (("typ", "typ"), ("bcs", -40, 1.62)),
    (("typ", "bcs"), ("typ", 27, 1.80)),
    (("typ", "wcs"), ("wcs", -40, 1.62)),
    (("bcs", "typ"), ("typ", -40, 1.62)),
    (("bcs", "bcs"), ("wcs", 125, 1.62)),
    (("bcs", "wcs"), ("wcs", 27, 1.80)),
    (("wcs", "typ"), ("typ", 27, 1.62)),
    (("wcs", "bcs"), ("bcs", 125, 1.98)),
    (("wcs", "wcs"), ("wcs", -40, 1.80)),
]


def dut_nodes(dut_text: str) -> list[str]:
    """Internal nodes of the `.subckt lna` body (ports excluded), in card order."""
    ports, nodes, inside = set(), {}, False
    for line in dut_text.splitlines():
        tok = line.split()
        if not tok:
            continue
        head = tok[0].lower()
        if head == ".subckt":
            inside, ports = True, {t.lower() for t in tok[2:]}
        elif head == ".ends":
            inside = False
        elif inside and head[0] in "rlcx":
            count = 4 if head[0] == "x" else 2
            for node in tok[1:1 + count]:
                if node.lower() not in ports and node != "0":
                    nodes[node.lower()] = None
        elif inside and head[0] not in "*.+":
            raise SystemExit(f"nodeset retry: unsupported DUT card {line!r}")
    return list(nodes)


def nodes() -> list[str]:
    return dut_nodes(V.dut_subckt("design", None))


def cell_key(label, temp, vdd):
    return V.norm_key(label, temp, vdd)


def hint_inputs():
    """-> (deck, request) of the ideal-passive operating point: the #707
    control `op` bench with every DUT node voltage added to its measurements."""
    meas = V.measurements("op") + [
        {"name": NODE_PREFIX + n, "expr": f"v({INSTANCE['op']}.{n})", "unit": "V"} for n in nodes()]
    return V.netlist("matched", "op", ""), V.corner_request(
        f"{HINT_STEM}.spice", V.analysis_card("op"), meas, cells=D.GRADED)


def retry_cells(baseline: Path) -> dict:
    """{analysis: [((r, c), graded cell)]}: the baseline's missing results plus
    the equivalence cells."""
    keys = {(D.proc_name(k[0], r, c),) + k[1:]: ((r, c), k) for r, c in D.COMBOS for k in D.GRADED}
    issues: list[str] = []
    _, failed, solved = D.read_variant(baseline, "drawn", list(keys), issues, {})
    if issues:
        raise SystemExit("nodeset retry: baseline reports:\n" + "\n".join(issues[:20]))
    check = [(rc, cell_key(*k)) for rc, k in EQUIVALENCE]
    for rc, k in check:
        proc = (D.proc_name(k[0], *rc),) + k[1:]
        if any((proc, an) not in solved for an in D.ANALYSES):
            raise SystemExit(f"nodeset retry: equivalence cell {rc} {k} is not solved in the baseline")
    out = {}
    for an in D.ANALYSES:
        missing = [keys[k] for k, why in failed.items() if an in [a for a, _ in why]]
        out[an] = sorted(missing + check, key=str)
    return out


def retry_request(analysis: str, selected: list, hints: dict, stem: str | None = None) -> dict:
    """The #707 drawn request cut down to `selected`, one nodeset rule per cell.
    `hints` is keyed by graded cell, or by ((r, c), graded cell)."""
    stem = stem or f"retry_{analysis}"
    combos = sorted({rc for rc, _ in selected}, key=D.COMBOS.index)
    req = D.drawn_request(f"{stem}.spice", analysis, combos, D.GRADED)
    want = {(D.proc_name(k[0], *rc), k[1], k[2]): k for rc, k in selected}
    axes = req["corners"]
    used = {p for p, _, _ in want}
    axes["process"] = [p for p in axes["process"] if p["name"] in used]
    axes["temperature_c"] = sorted({int(t) for _, t, _ in want})
    axes["supply_v"]["vdd"] = sorted({v for _, _, v in want})
    exclude, rules = [], []
    by_cell = {(D.proc_name(k[0], *rc), k[1], k[2]): (rc, k) for rc, k in selected}
    for p in axes["process"]:
        for t in axes["temperature_c"]:
            for v in axes["supply_v"]["vdd"]:
                match = {"process": p["name"], "temperature_c": t, "supply_v": {"vdd": v}}
                k = want.get((p["name"], float(t), float(v)))
                cell = by_cell.get((p["name"], float(t), float(v)))
                if k is None:
                    exclude.append(match)
                    continue
                rules.append({"match": match, "values": {
                    f"{INSTANCE[analysis]}.{n}": x
                    for n, x in (hints[cell] if cell in hints else hints[k]).items()}})
    if exclude:
        req["exclude"] = exclude
    req["options"]["nodeset"] = rules
    return req


def equivalence_cells() -> list:
    return sorted([(rc, cell_key(*k)) for rc, k in EQUIVALENCE], key=str)


def nodes_inputs():
    """-> (deck, request): the baseline drawn op, unseeded, also printing the
    DUT nodes of the EQUIVALENCE cells."""
    real = json.loads(D.REALIZATION.read_text())
    selected = equivalence_cells()
    req = retry_request("op", selected, {c: {n: 0.0 for n in nodes()} for c in selected}, NODES_STEM)
    del req["options"]["nodeset"]
    req["measurements"] = req["measurements"] + [
        {"name": NODE_PREFIX + n, "expr": f"v({INSTANCE['op']}.{n})", "unit": "V"} for n in nodes()]
    return D.drawn_netlist("op", real), req


def tight_deck(deck: str) -> str:
    if deck.count(OPTIONS_LINE) != 1:
        raise SystemExit("nodeset retry: deck options line not found")
    return deck.replace(OPTIONS_LINE, OPTIONS_LINE + f".options reltol={POLISH_RELTOL}\n")


def read_nodes(report_path: Path, issues: list, raw: dict) -> tuple[dict, dict]:
    """-> ({cell: node volts}, {cell: op figures}) of the unseeded node solve."""
    keys = {(D.proc_name(k[0], *rc),) + k[1:]: (rc, k) for rc, k in equivalence_cells()}
    names = [m["name"] for m in nodes_inputs()[1]["measurements"]]
    valid, _ = D.read_report(report_path, list(keys), names, issues, raw)
    if len(valid) != len(keys):
        issues.append(f"{NODES_STEM}: incomplete")
    return ({keys[k]: {n: v[NODE_PREFIX + n] for n in nodes()} for k, v in valid.items()},
            {keys[k]: {n: x for n, x in v.items() if not n.startswith(NODE_PREFIX)} for k, v in valid.items()})


def polish_requests(ideal_hints: dict, unseeded_volts: dict):
    """-> {stem: (deck, request)} of the eight tight-tolerance solves."""
    real = json.loads(D.REALIZATION.read_text())
    hints = {"unseeded": unseeded_volts, "ideal": ideal_hints}
    return {f"tight_{s}_{an}": (tight_deck(D.drawn_netlist(an, real)),
                                retry_request(an, equivalence_cells(), hints[s], f"tight_{s}_{an}"))
            for s in STARTS for an in D.ANALYSES}


def write_input(out: Path, stem: str, deck: str, request: dict):
    (out / f"{stem}.spice").write_text(deck)
    (out / f"{stem}.request.json").write_text(json.dumps(request, indent=2) + "\n")


def cmd_gen_polish_nodes(a):
    write_input(Path(a.outdir), NODES_STEM, *nodes_inputs())


def cmd_gen_polish(a):
    cdir, issues = Path(a.corners_dir), []
    hints, _ = read_hints(cdir / f"{HINT_STEM}.report.json", issues, {})
    volts, _ = read_nodes(cdir / f"{NODES_STEM}.report.json", issues, {})
    if issues:
        raise SystemExit("gen-polish:\n" + "\n".join(issues[:20]))
    for stem, inputs in polish_requests(hints, volts).items():
        write_input(Path(a.outdir), stem, *inputs)


def expected_hints(request: dict) -> dict:
    """{report cell: {node: volts}} of a retry request."""
    return {V.norm_key(r["match"]["process"], r["match"]["temperature_c"], r["match"]["supply_v"]["vdd"]):
            r["values"] for r in request["options"]["nodeset"]}


def read_hints(report_path: Path, issues: list, raw: dict) -> tuple[dict, dict]:
    names = [m["name"] for m in hint_inputs()[1]["measurements"]]
    cells, unsolved = D.read_report(report_path, D.GRADED, names, issues, raw)
    for key, why in unsolved.items():
        issues.append(f"{HINT_STEM}: unsolved ideal cell {key}: {why}")
    hints = {k: {n: cells[k][NODE_PREFIX + n] for n in nodes()} for k in D.GRADED if k in cells}
    return hints, cells


def cmd_gen_hints(a):
    out = Path(a.outdir)
    deck, request = hint_inputs()
    (out / f"{HINT_STEM}.spice").write_text(deck)
    (out / f"{HINT_STEM}.request.json").write_text(json.dumps(request, indent=2) + "\n")
    print(f"gen-hints: {out / HINT_STEM}.request.json ({len(nodes())} DUT nodes, 27 corners)")


def hint_table(hints: dict) -> list:
    return [{"corner_label": k[0], "temp_c": k[1], "vdd_v": k[2], "volts": hints[k]} for k in D.GRADED]


def cmd_gen_retry(a):
    out = Path(a.outdir)
    issues: list[str] = []
    hints, _ = read_hints(Path(a.corners_dir) / f"{HINT_STEM}.report.json", issues, {})
    if issues or len(hints) != len(D.GRADED):
        raise SystemExit("gen-retry: ideal operating point incomplete:\n" + "\n".join(issues[:20]))
    baseline_snap = HERE / "netlist-snapshots" / BASELINE_ID
    selected = retry_cells(HERE / "corners" / BASELINE_ID)
    real = json.loads(D.REALIZATION.read_text())
    for an, cells in selected.items():
        deck = D.drawn_netlist(an, real)
        if deck != (baseline_snap / f"drawn_{an}.spice").read_text():
            raise SystemExit(f"gen-retry: drawn_{an} deck differs from the baseline's; evidence cannot be combined")
        (out / f"retry_{an}.spice").write_text(deck)
        (out / f"retry_{an}.request.json").write_text(json.dumps(retry_request(an, cells, hints), indent=2) + "\n")
        print(f"gen-retry: retry_{an}: {len(cells)} corners")
    (out / "hints.json").write_text(json.dumps(
        {"source": f"corners/{out.name}/{HINT_STEM}.report.json", "cells": hint_table(hints)}, indent=2) + "\n")


def compare(base: dict, seeded: dict) -> list:
    """-> [(name, baseline, seeded, relative difference, within tolerance)]."""
    out = []
    for name in sorted(set(base) | set(seeded)):
        a, b = base.get(name), seeded.get(name)
        if a is None or b is None:
            out.append((name, a, b, math.inf, False))
            continue
        rel = 0.0 if a == b else abs(a - b) / max(abs(a), abs(b))
        ok = math.isclose(a, b, rel_tol=D.CONTROL_REL_TOL, abs_tol=D.CONTROL_ABS_TOL)
        out.append((name, a, b, rel, ok))
    return out


def coverage(baseline: dict, retry: dict, unsolved: dict) -> dict:
    """Account for every (cell, analysis) of the 243-cell grid exactly once.

    baseline / retry: {(cell, analysis): values}; unsolved: {(cell, analysis):
    codes} of the retry. -> {(cell, analysis): (source, values, codes)}. A
    baseline result is retained; a retry only fills a gap."""
    out, lost = {}, []
    for rc, k in [(rc, k) for rc in D.COMBOS for k in D.GRADED]:
        for an in D.ANALYSES:
            key = ((rc, k), an)
            if key in baseline:
                out[key] = ("baseline", baseline[key], [])
            elif key in retry:
                out[key] = ("retry", retry[key], [])
            elif key in unsolved:
                out[key] = ("unsolved", {}, unsolved[key])
            else:
                lost.append(key)
    if lost:
        raise SystemExit(f"nodeset retry: {len(lost)} (cell, analysis) pairs not accounted for, first {lost[:3]}")
    return out


def merged_cells(cov: dict) -> dict:
    cells = {}
    for (cell, _), (_, values, _) in cov.items():
        cells.setdefault(cell, {}).update(values)
    return cells


def limit_counts(cells: dict) -> list:
    """[(column, text, passed, missed, unsolved)] over the 243 cells."""
    rows = []
    for col, text, passes in D.LIMITS:
        have = [v[col] for v in cells.values() if col in v]
        n_pass = sum(1 for x in have if passes(x))
        rows.append((col, text, n_pass, len(have) - n_pass, len(D.COMBOS) * len(D.GRADED) - len(have)))
    return rows


def read_analysis(path: Path, analysis: str, selected: list, issues: list, raw: dict):
    keys = {(D.proc_name(k[0], *rc),) + k[1:]: (rc, k) for rc, k in selected}
    names = [m["name"] for m in V.measurements(analysis)]
    valid, unsolved = D.read_report(path, list(keys), names, issues, raw)
    return ({(keys[k], analysis): v for k, v in valid.items()},
            {(keys[k], analysis): v for k, v in unsolved.items()})


def check_nodesets(report: dict, request: dict) -> list[str]:
    """Every corner of a retry report must carry exactly its own hint map."""
    want = expected_hints(request)
    problems = []
    seen = set()
    for c in report.get("corners") or []:
        key = V.norm_key(*V.corner_key(c))
        seen.add(key)
        if c.get("nodeset") != want.get(key):
            problems.append(f"corner {c.get('corner_id')}: applied nodeset differs from the requested hints")
    if seen != set(want):
        problems.append("report corners differ from the hinted cells")
    return problems


def cmd_reduce(a):
    rid = a.record_id
    cdir, snap = Path(a.corners_dir), Path(a.snapshots_dir)
    base_c, base_s = HERE / "corners" / BASELINE_ID, HERE / "netlist-snapshots" / BASELINE_ID
    issues: list[str] = D.check_sources(base_s)
    raw: dict = {}
    hints, hint_cells = read_hints(cdir / f"{HINT_STEM}.report.json", issues, raw)
    selected = retry_cells(base_c)
    full = [(rc, k) for rc in D.COMBOS for k in D.GRADED]
    baseline, retry, unsolved, base_raw = {}, {}, {}, {}
    control, control_unsolved, _ = D.read_variant(base_c, "control", D.GRADED, issues, {})
    requests = {}
    for an in D.ANALYSES:
        ok, _ = read_analysis(base_c / f"drawn_{an}.report.json", an, full, issues, base_raw)
        baseline.update(ok)
        ok, bad = read_analysis(cdir / f"retry_{an}.report.json", an, selected[an], issues, raw)
        retry.update(ok)
        unsolved.update(bad)
        requests[an] = json.loads((snap / f"retry_{an}.request.json").read_text())
        if len(hints) == len(D.GRADED):
            want = retry_request(an, selected[an], hints)
            have = {k: v for k, v in requests[an].items() if k != "backend"}
            if have != want:
                issues.append(f"retry_{an}.request.json differs from the request these hints generate")
        if (snap / f"retry_{an}.spice").read_text() != (base_s / f"drawn_{an}.spice").read_text():
            issues.append(f"retry_{an}.spice differs from the baseline deck")
        if f"retry_{an}" in raw:
            issues += [f"retry_{an}: {p}" for p in check_nodesets(raw[f"retry_{an}"], requests[an])]
    if (snap / f"{HINT_STEM}.spice").read_text() != (base_s / "control_op.spice").read_text():
        issues.append(f"{HINT_STEM}.spice is not the baseline's ideal-passive op deck")
    if issues or control_unsolved:
        print("\n".join(issues[:40]), file=sys.stderr)
        raise SystemExit(f"reduce: FAILED, {len(issues)} issue(s); no record written")

    # Provenance: the deck each job ran and the model bytes it loaded.
    identities = {}
    for stem, report in list(raw.items()) + [(f"baseline:{s}", r) for s, r in base_raw.items()]:
        if stem.startswith("baseline:"):
            kind, deck = "drawn", base_s / f"{stem.split(':')[1]}.spice"
        else:
            kind, deck = ("control" if stem == HINT_STEM else "drawn"), snap / f"{stem}.spice"
        libs, osdi = D.MODEL_INPUTS[f"{kind}_op"]
        if D.loaded_names(report, "libs") != libs or D.loaded_names(report, "osdi") != osdi:
            issues.append(f"{stem}: loaded model set differs from the request's")
        if D.deck_sha256(report) != V.sha256(deck):
            issues.append(f"{stem}: ran a deck other than {deck.name}")
        if not D.on_fleet(report) or not report["environment"]["remote"].get("job_id"):
            issues.append(f"{stem}: no batch worker evidence")
            continue
        for name, identity in D.fleet_model_hashes(f"{kind}_op", report["environment"]).items():
            if identities.setdefault(name, identity) != identity:
                issues.append(f"{stem}: {name} differs from the bytes another job loaded")
    if issues:
        print("\n".join(issues[:40]), file=sys.stderr)
        raise SystemExit("reduce: FAILED, provenance check; no record written")

    # The hint source must be the baseline's ideal operating point.
    hint_diff = [(k, row) for k in D.GRADED
                 for row in compare(control[k] and {n: control[k][n] for n in (m["name"] for m in V.measurements("op"))},
                                    {n: x for n, x in hint_cells[k].items() if not n.startswith(NODE_PREFIX)})
                 if not row[4]]
    if hint_diff:
        raise SystemExit(f"reduce: FAILED, the hint operating point differs from the baseline control: {hint_diff[:5]}")

    # Equivalence of the seeded and unseeded drawn measurements.
    eq_rows = []
    for rc, k in EQUIVALENCE:
        cell = (rc, cell_key(*k))
        for an in D.ANALYSES:
            key = (cell, an)
            for row in compare(baseline[key], retry.get(key, {})):
                eq_rows.append((cell, an) + row)
    mismatches = [r for r in eq_rows if not r[6]]
    worst = max((r[5] for r in mismatches), default=0.0)

    # Follow-up: the same cells at tight solver tolerance from both starts.
    volts, node_figs = read_nodes(cdir / f"{NODES_STEM}.report.json", issues, raw)
    for cell, values in node_figs.items():
        if not all(row[4] for row in compare(baseline[(cell, "op")], values)):
            issues.append(f"{NODES_STEM}: {cell} does not reproduce the baseline's unseeded op")
    tight = {}
    if not issues:
        for stem, (deck, request) in polish_requests(hints, volts).items():
            an = stem.split("_", 2)[2]
            ok, bad = read_analysis(cdir / f"{stem}.report.json", an, equivalence_cells(), issues, raw)
            tight.update({(stem.split("_")[1], key): v for key, v in ok.items()})
            issues += [f"{stem}: unsolved {k}" for k in bad]
            if (snap / f"{stem}.spice").read_text() != deck:
                issues.append(f"{stem}.spice differs from the generated deck")
            if {k: v for k, v in json.loads((snap / f"{stem}.request.json").read_text()).items()
                    if k != "backend"} != request:
                issues.append(f"{stem}.request.json differs from the generated request")
            if stem in raw:
                issues += [f"{stem}: {p}" for p in check_nodesets(raw[stem], request)]
    if (snap / f"{NODES_STEM}.spice").read_text() != (base_s / "drawn_op.spice").read_text():
        issues.append(f"{NODES_STEM}.spice differs from the baseline deck")
    for stem in [NODES_STEM] + POLISH_STEMS:
        if stem not in raw:
            issues.append(f"{stem}: no report")
            continue
        report = raw[stem]
        if D.deck_sha256(report) != V.sha256(snap / f"{stem}.spice"):
            issues.append(f"{stem}: ran a deck other than the snapshot")
        for name, identity in D.fleet_model_hashes("drawn_op", report["environment"]).items():
            if identities.setdefault(name, identity) != identity:
                issues.append(f"{stem}: {name} differs from the bytes another job loaded")
    if issues:
        print("\n".join(issues[:40]), file=sys.stderr)
        raise SystemExit("reduce: FAILED, follow-up check; no record written")
    tight_rows = []
    for cell in equivalence_cells():
        for an in D.ANALYSES:
            key = (cell, an)
            for row in compare(tight[("unseeded", key)], tight[("ideal", key)]):
                tight_rows.append((cell, an) + row)
    tight_bad = [r for r in tight_rows if not r[6]]
    # Largest relative difference of a value above the absolute floor.
    tight_worst = max((r[5] for r in tight_rows if abs(r[3] - r[4]) > D.CONTROL_ABS_TOL), default=0.0)

    # What the default-tolerance differences mean for the limit rows.
    spread, flips = {}, []
    for col, text, passes in D.LIMITS:
        for c, an, name, x, y, rel, ok in eq_rows:
            if name == col:
                spread[col] = max(spread.get(col, 0.0), abs(x - y))
                if passes(x) != passes(y):
                    flips.append((c, text, x, y))

    cov = coverage(baseline, retry, unsolved)
    cells = merged_cells(cov)
    before = merged_cells({k: ("baseline", v, []) for k, v in baseline.items()})
    before.update({c: before.get(c, {}) for c in full})
    gaps = [k for k in cov if k not in baseline]
    recovered = [k for k in gaps if cov[k][0] == "retry"]
    still = [k for k in gaps if cov[k][0] == "unsolved"]
    counts = limit_counts(cells)

    out = Path(a.records_dir)

    def write_csv(name, header, rows):
        with open(out / f"{rid}-{name}.csv", "w", newline="") as f:
            w = csv.writer(f, lineterminator="\n")
            w.writerow(header)
            w.writerows(rows)

    def ident(cell):
        (r, c), k = cell
        return [r, c, k[0], k[1], k[2]]

    head = ["res_corner", "cap_corner", "corner_label", "temp_c", "vdd_v"]
    run_of = {"baseline": BASELINE_ID, "retry": rid, "unsolved": ""}
    write_csv("coverage", head + ["analysis", "result", "record", "diagnostics"],
              [ident(c) + [an, "solved" if src != "unsolved" else "unsolved", run_of[src], ";".join(codes)]
               for (c, an), (src, _, codes) in cov.items()])
    with open(HERE / "records" / f"{BASELINE_ID}-summary.csv", newline="") as f:
        cols = next(csv.reader(f))[7:]
    write_csv("summary", head + [f"{an}_from" for an in D.ANALYSES] + cols,
              [ident(c) + [run_of[cov[(c, an)][0]] or "unsolved" for an in D.ANALYSES]
               + [cells[c].get(x, "") for x in cols] for c in full])
    write_csv("polish", head + ["analysis", "measurement", "from_unseeded", "from_ideal", "relative_difference",
                                "within"],
              [ident(c) + [an, n, x, y, f"{rel:.3g}", "yes" if ok else "no"]
               for c, an, n, x, y, rel, ok in tight_rows])
    write_csv("equivalence", head + ["analysis", "measurement", "unseeded", "seeded", "relative_difference", "within"],
              [ident(c) + [an, n, x, y, f"{rel:.3g}", "yes" if ok else "no"]
               for c, an, n, x, y, rel, ok in eq_rows])

    def label(cell):
        (r, c), k = cell
        return f"{V.cell_text(k)} | {r}/{c}"

    md = [f"# Record {rid} -- drawn-passive cells retried with ideal-circuit starting voltages", "",
          "**Derived variant, not the committed netlist** (as in record "
          f"`{BASELINE_ID}`). Issue #733. No design, limit, spec row or signoff citation changes.", "",
          "## Method", "",
          "- **Circuit, models, corners, analyses, measurements, limits**: those of the baseline. Every",
          f"  `retry_*.spice` deck is byte-identical to `netlist-snapshots/{BASELINE_ID}/drawn_*.spice`",
          "  (checked), and the loaded model bytes equal the baseline jobs' (checked).",
          "- **Added**: `options.nodeset`, one `.nodeset` map per corner. A starting guess only: no `.ic`,",
          "  forced voltage or circuit change.",
          f"- **Hint source**: `{HINT_STEM}.request.json`, the ideal-passive `op` deck (the baseline control's)",
          "  at the same HBT/MOS corner, temperature and VDD, measuring every internal DUT node",
          f"  ({len(nodes())} nodes). Its op figures match the baseline control at all 27 cells (checked).",
          "  `op`, `sp_band`, `sp_stab` hint `xa.<node>`; `noise` hints `xb.<node>`. Numbers:",
          f"  `netlist-snapshots/{rid}/hints.json` and each request. Every report corner echoes the map",
          "  requested for it (checked).", "",
          "## Jobs", ""]
    md += D.job_bullets(raw)
    md += ["", D.passive_bullet(identities).rstrip(";") + ".",
           f"- PDK identity: `{rid}.pdk-provenance.json`. Reduction on `{a.runner_version}`, "
           + datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ") + ".",
           "", "## Seeded against unseeded, cells the baseline solved", "",
           f"Rule, fixed before the retry: relative difference <= {D.CONTROL_REL_TOL:g} (absolute floor "
           f"{D.CONTROL_ABS_TOL:g}). {len(EQUIVALENCE)} drawn cells x 4 analyses,",
           f"**{len(eq_rows)} values compared, {len(mismatches)} outside the rule**; largest relative difference "
           f"outside it {worst:.3g}. Every value: `{rid}-equivalence.csv`.", "",
           "| Cell (HBT+MOS, T, VDD) | R/C corner |", "|---|---|"]
    md += [f"| {label((rc, cell_key(*k)))} |" for rc, k in EQUIVALENCE]
    if mismatches:
        md += ["", "**At the baseline's solver settings the equivalence check does NOT pass.** The cause is tested",
               "in the next section.", "",
               "| Cell | R/C | analysis | values outside the rule | largest relative difference (measurement) |",
               "|---|---|---|---|---|"]
        for c, an in dict.fromkeys((r[0], r[1]) for r in mismatches):
            group = [r for r in mismatches if (r[0], r[1]) == (c, an)]
            top = max(group, key=lambda r: r[5])
            md.append(f"| {label(c)} | {an} | {len(group)} | {top[5]:.3g} (`{top[2]}`) |")

    bounds = {"s21_db_min": 15, "nf290_db_worst": 1.5, "s11_db_worst": -10, "s22_db_worst": -10, "mu_min": 1,
              "s11_mag_max": 1, "s22_mag_max": 1, "ic1": 4.5e-3, "pdc": 10e-3}
    md += ["", "## Follow-up: cause of the differences", "",
           f"Each of the {len(EQUIVALENCE)} cells solved again with `.options reltol={POLISH_RELTOL}` added (the only",
           "deck change), twice: started from the unseeded solution's own node voltages (`unseeded_nodes`,",
           "which reproduces the baseline's unseeded op figures) and from the ideal-circuit hint.", "",
           f"**{len(tight_rows)} values compared under the same rule, {len(tight_bad)} outside it**; largest "
           f"relative difference above the absolute floor {tight_worst:.3g}. Every value: `{rid}-polish.csv`.", ""]
    if tight_bad:
        md += ["**The follow-up does not close the check.** Outside the rule:", "",
               "| Cell | R/C | analysis | measurement | from unseeded | from ideal |", "|---|---|---|---|---|---|"]
        md += [f"| {label(c)} | {an} | {n} | {x!r} | {y!r} |" for c, an, n, x, y, rel, ok in tight_bad[:60]]
    else:
        md += ["Both starts reach the same operating point. The default-tolerance differences are the solver's",
               "stopping error at ngspice's default `reltol` (which the baseline and the retry both use), not a",
               "different solution. This does not make the default-tolerance values agree to 1e-6."]
    md += ["", "Largest seeded-minus-unseeded difference per limit figure at default settings, and the number of",
           "cells (all 243) closer to their limit than that (units: dB, A, W, unitless):", "",
           "| Row | largest difference | cells within it of the limit |", "|---|---|---|"]
    for col, text, _ in D.LIMITS:
        near = sum(1 for v in cells.values() if col in v and abs(v[col] - bounds[col]) <= spread[col])
        md.append(f"| {text} | {spread[col]:.3g} | {near} |")
    md += ["", f"Limit verdicts that differ between seeded and unseeded at the {len(EQUIVALENCE)} cells: "
           f"**{len(flips)}**."]

    md += ["", "## Coverage of the 243 drawn cells x 4 analyses", "",
           "| Analysis | baseline solved | recovered by retry | still unsolved | total |", "|---|---|---|---|---|"]
    for an in D.ANALYSES:
        n = {s: sum(1 for (c, x), v in cov.items() if x == an and v[0] == s) for s in ("baseline", "retry", "unsolved")}
        md.append(f"| {an} | {n['baseline']} | {n['retry']} | {n['unsolved']} | {sum(n.values())} |")
    md += ["", f"The baseline lacked {len(gaps)} (cell, analysis) pairs on {len({c for c, _ in gaps})} cells: "
           f"**{len(recovered)} recovered, {len(still)} still unsolved.** Baseline values are retained; "
           f"`{rid}-coverage.csv` names the record each result comes from."]
    if still:
        md += ["", "| Cell (HBT+MOS, T, VDD) | R/C | analysis | diagnostics |", "|---|---|---|---|"]
        md += [f"| {label(c)} | {an} | {', '.join(cov[(c, an)][2])} |" for c, an in still]

    base_counts = {r[0]: r for r in limit_counts(before)}
    md += ["", "## Limits, all 243 drawn cells", "",
           "Unchanged ratified limits. A cell without the figure is unsolved, neither pass nor miss.", "",
           "| Row | pass | miss | unsolved | sum | baseline pass / miss / unsolved |", "|---|---|---|---|---|---|"]
    for col, text, n_pass, n_miss, n_un in counts:
        b = base_counts[col]
        md.append(f"| {text} | {n_pass} | {n_miss} | {n_un} | {n_pass + n_miss + n_un} | {b[2]} / {b[3]} / {b[4]} |")

    gap_cells = sorted({c for c, _ in gaps}, key=str)
    figs = [(col, lab, s) for col, lab, s in D.FIGURES]
    md += ["", "## The previously incomplete cells", "",
           "`*` marks a figure outside its limit. Partly solved cells keep the baseline figures.", "",
           "| Cell (HBT+MOS, T, VDD) | R/C | " + " | ".join(lab for _, lab, _ in figs) + " |",
           "|---|---|" + "---|" * len(figs)]
    limit = {col: passes for col, _, passes in D.LIMITS}
    for c in gap_cells:
        vals = []
        for col, _, s in figs:
            if col not in cells[c]:
                vals.append("unsolved")
                continue
            miss = col in limit and not limit[col](cells[c][col])
            vals.append(D._f(col, cells[c][col], s) + ("*" if miss else ""))
        md.append(f"| {label(c)} | " + " | ".join(vals) + " |")

    md += ["", "## Remaining limits of this evidence", "",
           "- A hinted solve shows that an operating point exists and is reachable from the ideal circuit's;",
           "  it does not show it is the only one, or the one a powered-up circuit settles to (no start-up",
           "  transient here).",
           f"- Equivalence was checked on {len(EQUIVALENCE)} of the baseline-solved cells, not on all of them.",
           "- The baseline's other limits stand: no layout parasitics, inductor tolerance, mismatch, IIP3 or yield.",
           "", f"Files: `netlist-snapshots/{rid}/`, `corners/{rid}/`, `records/{rid}-*.csv`. Commands: see",
           "`sim/lna-characterization/README.md`.", ""]
    (out / f"{rid}.md").write_text("\n".join(md))
    print(f"reduce: wrote {out / (rid + '.md')}: {len(recovered)} recovered, {len(still)} unsolved, "
          f"{len(mismatches)} default-tolerance mismatches, {len(tight_bad)} at reltol={POLISH_RELTOL}")
    if tight_bad:
        raise SystemExit("reduce: equivalence check FAILED (recorded in the record)")


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    g = sub.add_parser("gen-hints")
    g.add_argument("--outdir", required=True)
    g.set_defaults(fn=cmd_gen_hints)
    r = sub.add_parser("gen-retry")
    r.add_argument("--outdir", required=True)
    r.add_argument("--corners-dir", required=True)
    r.set_defaults(fn=cmd_gen_retry)
    n = sub.add_parser("gen-polish-nodes")
    n.add_argument("--outdir", required=True)
    n.set_defaults(fn=cmd_gen_polish_nodes)
    q = sub.add_parser("gen-polish")
    q.add_argument("--outdir", required=True)
    q.add_argument("--corners-dir", required=True)
    q.set_defaults(fn=cmd_gen_polish)
    d = sub.add_parser("reduce")
    for opt in ("--record-id", "--corners-dir", "--snapshots-dir", "--records-dir", "--runner-version"):
        d.add_argument(opt, required=True)
    d.set_defaults(fn=cmd_reduce)
    a = p.parse_args(argv)
    a.fn(a)


if __name__ == "__main__":
    main()
