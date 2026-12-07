#!/usr/bin/env python3
"""Attribute the control-replay differences of a core-envelope replay set.

Diagnostic companion of reduce_core_envelope_campaign.py. The reducer's
control replay compares the control case (`grid__s_ctrl_a8__ideal`) cell by
cell with the committed reference summary and exits 3 on any relative
difference above REPLAY_REL_TOL (1e-6). This tool takes the same rows and the
same reference and says what each compared difference is made of. It changes
neither the tolerance nor the reference, writes nothing under records/, and is
not a gate: the reducer's verdict stands exactly as it is, whatever this tool
prints.

Findings, one per compared value (45 cells x 6 columns for a full replay):

  within_tolerance       relative difference <= REPLAY_REL_TOL.
  agrees_at_stored_precision
                         The replay value, rounded the way the reference is
                         stored, equals the stored value. The committed summary
                         is written by parse_lna_sweep.py: every dB column is
                         stored with 4 decimals, and the operating-point
                         currents and P_dc, and the echo-printed nf290, are
                         printed by ngspice with 6 significant digits first.
                         This is agreement AT THE STORED PRECISION only. It is
                         not a cause: the unrounded reference value is not
                         stored, so the difference before rounding can be
                         larger than 1e-6 relative (for S21 it has been shown
                         to be, from the retained in-band tables), and this
                         finding says nothing about why.
  op_convergence         (op columns; needs the probe) a DC operating-point
                         convergence residual. The reference bench and this one
                         both solve the op at ngspice's default reltol 1e-3, so
                         each stops its Newton loop short of the converged
                         point, by an amount that depends on the deck (the
                         reference deck carries two DUT copies, a request here
                         one). The probe (`gen --set control-tight`) re-solves
                         the control core's op at reltol 1e-8 and 1e-6 with
                         both linear solvers. The difference is attributed when
                         the replay deck's or the reference's distance from
                         that converged point exceeds RESIDUAL_FACTOR x the
                         probe's own uncertainty; both distances are reported.
  below_probe_resolution (op columns) real at the reference's stored
                         resolution, but no larger than the probe can resolve:
                         consistent with a convergence residual, not shown to
                         be one.
  unattributed           none of the above: an RF/noise column beyond the
                         reference's stored resolution, or an op column whose
                         cell has no converged probe.

Exit codes: 0 every difference carries one of the first three findings (this
does NOT mean the replay holds, and agrees_at_stored_precision names no cause), 3 at least one is below_probe_resolution or
unattributed, 2 the inputs cannot be read (missing reference, no control case,
a probe set that is not `control-tight`, any validation error in the control
case's own reports, an incomplete control grid, a probe cell that failed for a
reason other than a solver convergence failure).

Reports carrying `"synthetic_fixture": true` are test fixtures: the output is
stamped SYNTHETIC and is never evidence.
"""
from __future__ import annotations

import argparse
import csv
import importlib.util
import json
import math
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent

_spec = importlib.util.spec_from_file_location("reduce_core_envelope_campaign", HERE / "reduce_core_envelope_campaign.py")
RED = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(RED)
CAMP, LVC = RED.CAMP, RED.LVC
finite = RED.finite

SCHEMA = "core-envelope-drift-attribution/1"
CONTROL_CASE = "grid__s_ctrl_a8__ideal"

# --- how the committed reference stores each compared value --------------------
# The per-cell dict parse_lna_sweep.py writes: dB columns from the in-band
# wrdata with 4 decimals (`:.4f`); the op currents and P_dc as ngspice printed
# them on the `OP` echo line, 6 significant digits (`:.6e` of that token); the
# echo-printed nf290 with 4 decimals of that 6-digit print.
DECIMALS_DB = 4
SIG_FIGS_PRINT = 6


def _db4(x: float) -> float:
    return float(f"{x:.4f}")


def _printed(x: float) -> float:
    return float(f"{x:.6g}")


def _db4_of_printed(x: float) -> float:
    return _db4(_printed(x))


REFERENCE_STORAGE = {  # reference-summary column -> stored value of a full-precision one
    "s21_db_min": _db4,
    "s11_db_worst": _db4,
    "nfmin_sp_db_at_band_lo": _db4,
    "nf290_db_worst": _db4_of_printed,
    "pdc_w": _printed,
    "ic1_a": _printed,
}
OP_REFERENCE = ("pdc_w", "ic1_a")   # the columns the op probe can speak for

# --- the probe ------------------------------------------------------------------
PROBE_SET = "control-tight"
PROBE_LEVELS = tuple(CAMP.PROBE_LEVELS)   # tightest first
PROBE_SOLVERS = tuple(CAMP.PROBE_SOLVERS)
PROBE_AGREE_FACTOR = 100.0   # two solvers agree when within this x the level's reltol
RESIDUAL_FACTOR = 3.0        # a residual must exceed this x the probe's uncertainty

FINDINGS = ("within_tolerance", "agrees_at_stored_precision", "op_convergence",
            "below_probe_resolution", "unattributed")
ATTRIBUTED = FINDINGS[:3]

ENTRY_COLS = ("cell", "corner_label", "temp_c", "vdd_v", "column", "reference_column",
              "replay_value", "reference_value", "rel_diff", "finding",
              "stored_resolution_abs", "probe_level", "probe_solvers", "probe_value",
              "probe_spread_rel", "probe_uncertainty_rel", "replay_residual_rel",
              "reference_residual_rel", "note")


def stored_resolution(column: str, value: float) -> float:
    """Absolute half-unit of the reference's last stored digit at `value`."""
    if REFERENCE_STORAGE[column] is _db4:
        return 0.5 * 10 ** -DECIMALS_DB
    half = 0.5 * 10 ** (math.floor(math.log10(abs(value))) - (SIG_FIGS_PRINT - 1))
    if REFERENCE_STORAGE[column] is _db4_of_printed:
        half = max(half, 0.5 * 10 ** -DECIMALS_DB)
    return half


def probe_uncertainty(level: str, spread: float | None) -> float:
    """Relative uncertainty credited to a probe value: the measured disagreement
    of the two solvers (never less than the level's reltol), or the level's
    agreement bound when only one solver converged."""
    reltol = float(level)
    return PROBE_AGREE_FACTOR * reltol if spread is None else max(spread, reltol)


def converged(probe: dict, column: str, key) -> dict | None:
    """The probe's converged value of one op column at one cell, or None.
    Takes the tightest level at which both solvers converged and agree; when no
    level does, the tightest level at which one solver converged. A single
    solver that converged at a tighter level than the chosen one widens the
    uncertainty to cover it: whatever that solver found is evidence about the
    converged point too."""
    single, tighter = None, []
    for level in PROBE_LEVELS:
        got = {}
        for s in PROBE_SOLVERS:
            v = (probe.get((s, level)) or {}).get(key, {}).get(column)
            if finite(v) and v != 0:  # a relative residual needs a non-zero point
                got[s] = v
        if len(got) == len(PROBE_SOLVERS):
            c = sum(got.values()) / len(got)
            if c == 0:
                continue
            spread = max(abs(v - c) for v in got.values()) / abs(c)
            if spread <= PROBE_AGREE_FACTOR * float(level):
                deviations = [probe_uncertainty(level, spread)] + [abs(v - c) / abs(c) for v in tighter]
                return {"value": c, "level": level, "solvers": "+".join(PROBE_SOLVERS),
                        "spread": spread, "uncertainty": max(deviations)}
        elif got:
            v = next(iter(got.values()))
            tighter.append(v)
            if single is None:
                s = next(iter(got))
                single = {"value": v, "level": level, "solvers": s, "spread": None,
                          "uncertainty": probe_uncertainty(level, None)}
    return single


def attribution_manifest(snapshot_dir: Path, *, probe: bool) -> dict:
    """Select the reports used for attribution and check their independent design grid."""
    man = CAMP.load_manifest(snapshot_dir)
    if probe:
        if man.get("set") != PROBE_SET:
            raise ValueError(f"probe manifest set is {man.get('set')!r}, not {PROBE_SET!r}")
        cases = CAMP.control_tight_cases()
        requests = man["requests"]
    else:
        if man.get("set") not in ("control", "campaign"):
            raise ValueError(f"expected control or campaign manifest, got {man.get('set')!r}")
        cases = CAMP.control_cases()
        requests = [r for r in man["requests"] if r["case"] == CONTROL_CASE]

    expected = {CAMP.case_stem(case["id"], analysis): (case, analysis)
                for case in cases for analysis in case["analyses"]}
    if sorted(r["stem"] for r in requests) != sorted(expected):
        raise ValueError(f"{man['set']} manifest must contain one request per required analysis: "
                         + ", ".join(sorted(expected)))
    for r in requests:
        case, analysis = expected[r["stem"]]
        if (r["case"], r["kind"], r["analysis"], r.get("solver"), r.get("probe_level")) != (
                case["id"], case["kind"], analysis, case["solver"], case["level"]):
            raise ValueError(f"{r['stem']}: manifest request does not match the generated case")
        if sorted(LVC.norm_key(*c) for c in r["expected_cells"]) != sorted(case["cells"]):
            raise ValueError(f"{r['stem']}: expected_cells differ from the generated grid")
        if sorted(r["expected_measurements"]) != sorted(CAMP.measurement_names(analysis)):
            raise ValueError(f"{r['stem']}: expected_measurements differ from the generated analysis")
        deck = snapshot_dir / f"{r['stem']}.spice"
        if r["netlist"] != deck.name or CAMP.sha256_file(deck) != r["netlist_sha256"]:
            raise ValueError(f"{r['stem']}: snapshot netlist does not match the manifest")
    return {**man, "requests": requests}


def read_probe(man: dict, snapshot_dir: Path, corners_dir: Path, client_version: str | None):
    """-> (probe, problems, synthetic). probe[(solver, level)][cell] = the
    measurements of the cells that converged; a non-converged cell is simply
    absent (that absence is the probe's finding, not a problem)."""
    _, data, issues, synthetic, _jobs = RED.read_requests(snapshot_dir, corners_dir, client_version,
                                                          manifest=man, verify_report_identity=True)
    nonconverged = {"failed_cell", "missing_measurement", "non_finite_value"}
    problems = [f"probe {i['stem']}: {i['kind']} cell={i['cell']} meas={i['measurement']} {i['detail']}"
                for i in issues if i["kind"] not in nonconverged]
    # A non-converged cell is the probe's finding only when the report shows the
    # solver failing at that cell; any other cause (fleet error, runner
    # mismatch, a corner without a solver diagnostic) is an input problem.
    stems = {i["stem"] for i in issues if i["kind"] in nonconverged}
    for r in man["requests"]:
        stem = r["stem"]
        if stem not in stems:
            continue
        expected = [LVC.norm_key(*c) for c in r["expected_cells"]]
        solver_cells, why = CAMP.validate_probe_report(
            corners_dir / f"{stem}.report.json", expected, client_version, r["netlist_sha256"], nonzero_exit=True)
        if why:
            problems.append(f"probe {stem}: non-converged cells but the report is not a solver convergence "
                            f"failure: {why}")
            continue
        for i in issues:
            if i["stem"] == stem and i["kind"] in nonconverged and i["cell"] not in solver_cells:
                problems.append(f"probe {stem}: {i['kind']} cell={i['cell']} meas={i['measurement']} "
                                f"without a solver convergence diagnostic at that cell")
    probe = {}
    for r in man["requests"]:
        probe[(r["solver"], r["probe_level"])] = {k: e["values"] for k, e in (data.get(r["stem"]) or {}).items()
                                                  if e["valid"]}
    return probe, problems, synthetic


def classify(a: float, b: float, column: str, ref_column: str, key, conv: dict | None) -> dict:
    """One compared value: replay `a`, reference `b`."""
    rel = abs(a - b) / max(abs(b), 1e-30)
    e = {"cell": LVC.cell_text(key), "corner_label": key[0], "temp_c": key[1], "vdd_v": key[2],
         "column": column, "reference_column": ref_column, "replay_value": a, "reference_value": b,
         "rel_diff": rel, "finding": None, "stored_resolution_abs": None, "probe_level": None,
         "probe_solvers": None, "probe_value": None, "probe_spread_rel": None,
         "probe_uncertainty_rel": None, "replay_residual_rel": None, "reference_residual_rel": None,
         "note": ""}
    if rel <= RED.REPLAY_REL_TOL:
        e["finding"] = "within_tolerance"
        return e
    if REFERENCE_STORAGE[ref_column](a) == b:
        e["finding"] = "agrees_at_stored_precision"
        e["stored_resolution_abs"] = stored_resolution(ref_column, b)
        return e
    if ref_column in OP_REFERENCE:
        if conv is None:
            e["finding"] = "unattributed"
            e["note"] = "op column beyond the reference's stored digits; no converged probe for this cell"
            return e
        c = conv["value"]
        e.update(probe_level=conv["level"], probe_solvers=conv["solvers"], probe_value=c,
                 probe_spread_rel=conv["spread"], probe_uncertainty_rel=conv["uncertainty"],
                 replay_residual_rel=abs(a - c) / abs(c), reference_residual_rel=abs(b - c) / abs(c))
        residual = max(e["replay_residual_rel"], e["reference_residual_rel"])
        e["finding"] = ("op_convergence" if residual > RESIDUAL_FACTOR * conv["uncertainty"]
                        else "below_probe_resolution")
        return e
    e["finding"] = "unattributed"
    e["note"] = "RF/noise column beyond the resolution the reference is stored at"
    return e


def attribute(rows, ref: dict, probe: dict | None):
    """-> (entries, problems, probe_cells). One entry per complete control cell x
    REPLAY_COLUMNS, in the reducer's own row order and with its own values."""
    entries, problems, probe_cells = [], [], {}
    for r in rows:
        if r["case"] != CONTROL_CASE or not r["complete"]:
            continue
        key = (r["corner_label"], float(r["temp_c"]), round(float(r["vdd_v"]), 4))
        if key not in ref:
            problems.append(f"control cell {key} absent from the reference summary")
            continue
        conv = ({mine: converged(probe, mine, key) for mine, theirs in RED.REPLAY_COLUMNS
                 if theirs in OP_REFERENCE} if probe is not None else {})
        probe_cells[key] = conv
        for mine, theirs in RED.REPLAY_COLUMNS:
            a, b = r.get(mine), float(ref[key][theirs])
            if not finite(a):
                problems.append(f"control cell {key} column {mine} not finite")
                continue
            if not finite(b):
                problems.append(f"reference cell {key} column {theirs} not finite")
                continue
            entries.append(classify(a, b, mine, theirs, key, conv.get(mine)))
    return entries, problems, probe_cells


def _worst(es):
    return max(es, key=lambda e: e["rel_diff"]) if es else None


def summarize(entries, probe_cells, probe_id):
    by = Counter(e["finding"] for e in entries)
    out = {"n_entries": len(entries), "n_cells": len({e["cell"] for e in entries}),
           "findings": {f: by.get(f, 0) for f in FINDINGS}, "columns": {}}
    for col, _ in RED.REPLAY_COLUMNS:
        es = [e for e in entries if e["column"] == col]
        w = _worst(es)
        out["columns"][col] = {"n": len(es), **{f: sum(1 for e in es if e["finding"] == f) for f in FINDINGS},
                               "worst_rel_diff": w["rel_diff"] if w else None,
                               "worst_cell": w["cell"] if w else None}
    for f in FINDINGS:
        w = _worst([e for e in entries if e["finding"] == f])
        out[f"{f}_worst"] = ({"rel_diff": w["rel_diff"], "column": w["column"], "cell": w["cell"]} if w else None)
    conv = [e for e in entries if e["finding"] in ("op_convergence", "below_probe_resolution")]
    for name, fld in (("max_replay_residual_rel", "replay_residual_rel"),
                      ("max_reference_residual_rel", "reference_residual_rel")):
        w = max(conv, key=lambda e: e[fld]) if conv else None
        out[name] = ({"value": w[fld], "column": w["column"], "cell": w["cell"], "finding": w["finding"]}
                     if w else None)
    if probe_id is not None:
        kinds, spreads = Counter(), []
        for convs in probe_cells.values():
            p = next((v for v in convs.values() if v), None)
            kinds[f"{p['level']}/{p['solvers']}" if p else "none"] += 1
            spreads += [v["spread"] for v in convs.values() if v and v["spread"] is not None]
        out["probe"] = {"record_id": probe_id, "cells_by_level_and_solvers": dict(sorted(kinds.items())),
                        "max_spread_rel": max(spreads, default=None)}
    return out


def engine_identity(corners_dir: Path, stems) -> list[dict]:
    """(engine version, binary sha256, AMI) -> job ids over a set of reports."""
    seen = {}
    for stem in stems:
        p = Path(corners_dir) / f"{stem}.report.json"
        if not p.is_file():
            continue
        env = (json.loads(p.read_text()).get("environment") or {})
        if not env.get("engine_version"):
            continue  # a synthetic fixture carries no simulator identity
        build, remote = env.get("engine_build") or {}, env.get("remote") or {}
        k = (env.get("engine_version"), build.get("binary_sha256"), remote.get("ami_id"))
        seen.setdefault(k, []).append(remote.get("job_id"))
    return [{"engine_version": k[0], "binary_sha256": k[1], "ami_id": k[2], "jobs": sorted(v)}
            for k, v in sorted(seen.items(), key=lambda kv: str(kv[0]))]


def merge_engines(groups) -> list[dict]:
    seen = {}
    for g in groups:
        for e in g:
            k = (e["engine_version"], e["binary_sha256"], e["ami_id"])
            seen.setdefault(k, []).extend(e["jobs"])
    return [{"engine_version": k[0], "binary_sha256": k[1], "ami_id": k[2], "jobs": sorted(v)}
            for k, v in sorted(seen.items(), key=lambda kv: str(kv[0]))]


def markdown(rid, man_set, reference_name, replay_note, s, probe_note, engines, synthetic):
    L = [f"# Control-replay drift attribution: {rid} (set `{man_set}`)", ""]
    if synthetic:
        L += ["**SYNTHETIC FIXTURE OUTPUT. Invented numbers, never evidence.**", ""]
    L += ["Diagnostic output of `attribute_control_drift.py`. Not a gate: the reducer's control replay "
          "and its 1e-6 relative tolerance are unchanged, and nothing here is published.", "",
          f"- Replay: {replay_note}.",
          f"- Reference: `{reference_name}`, stored by `parse_lna_sweep.py` with 4 decimals on dB columns "
          f"and 6 significant digits on the op currents, P_dc and the echo-printed nf290."]
    if probe_note:
        L.append(f"- Probe: {probe_note}.")
    else:
        L.append("- Probe: none given; op columns beyond the reference's stored digits cannot be attributed.")
    L += ["", "| Finding | Values | Worst relative difference | Where |", "|---|---|---|---|"]
    for f in FINDINGS:
        w = s[f"{f}_worst"]
        L.append(f"| {f} | {s['findings'][f]} | {w['rel_diff']:.3e} | {w['column']} at {w['cell']} |" if w
                 else f"| {f} | 0 | - | - |")
    L += ["", f"{s['n_entries']} values compared over {s['n_cells']} control cells.", "",
          "| Column | Values | " + " | ".join(FINDINGS) + " | Worst relative difference |",
          "|---|---|" + "---|" * (len(FINDINGS) + 1)]
    for col, c in s["columns"].items():
        L.append(f"| {col} | {c['n']} | " + " | ".join(str(c[f]) for f in FINDINGS)
                 + (f" | {c['worst_rel_diff']:.3e} ({c['worst_cell']}) |" if c["n"] else " | - |"))
    a, b = s["max_replay_residual_rel"], s["max_reference_residual_rel"]
    if a or b:
        L += ["", "Operating-point convergence (op columns beyond the reference's stored digits, "
              "distance from the probe's converged value):"]
        if a:
            L.append(f"- largest on the replay deck: {a['value']:.3e} relative on {a['column']} at {a['cell']} "
                     f"({a['finding']}).")
        if b:
            L.append(f"- largest on the reference side: {b['value']:.3e} relative on {b['column']} at {b['cell']} "
                     f"({b['finding']}).")
    if engines:
        L += ["", "Simulator identity on every report read (engine version, binary sha256, AMI):"]
        L += [f"- {e['engine_version']}, `{(e['binary_sha256'] or '?')[:16]}`, {e['ami_id']} "
              f"({len(e['jobs'])} job(s))" for e in engines]
    L.append("")
    return "\n".join(L)


def run(snapshot_dir, corners_dir, reference_csv, out_dir, probe_snapshot_dir=None,
        probe_corners_dir=None, client_version=None) -> int:
    snapshot_dir, corners_dir, out_dir = Path(snapshot_dir), Path(corners_dir), Path(out_dir)
    probe_snapshot_dir = Path(probe_snapshot_dir) if probe_snapshot_dir else None
    probe_corners_dir = Path(probe_corners_dir) if probe_corners_dir else None
    problems = []
    if (probe_snapshot_dir is None) != (probe_corners_dir is None):
        problems.append("give both --probe-snapshot-dir and --probe-corners-dir, or neither")
    try:
        man = attribution_manifest(snapshot_dir, probe=False)
        probe_man = attribution_manifest(probe_snapshot_dir, probe=True) if probe_snapshot_dir else None
    except (OSError, KeyError, TypeError, ValueError) as exc:
        print(f"attribute: invalid manifest: {exc}", file=sys.stderr)
        return 2
    _, data, issues, synthetic, _jobs = RED.read_requests(snapshot_dir, corners_dir, client_version,
                                                          manifest=man, verify_report_identity=True)
    problems += [f"control case {i['stem']}: {i['kind']} cell={i['cell']} meas={i['measurement']} {i['detail']}"
                 for i in issues]
    try:
        ref = RED.load_reference(Path(reference_csv))
        rows = RED.reduce_cells(man, data)
        replay_note, drift = RED.control_replay(rows, Path(reference_csv))
    except (OSError, KeyError, TypeError, ValueError) as exc:
        print(f"attribute: cannot read the reference summary {reference_csv}: {exc}", file=sys.stderr)
        return 2
    probe, p_synthetic = None, False
    if probe_man is not None and not problems:
        probe, p_problems, p_synthetic = read_probe(probe_man, probe_snapshot_dir, probe_corners_dir, client_version)
        problems += p_problems
    entries, e_problems, probe_cells = attribute(rows, ref, probe)
    problems += e_problems
    synthetic = synthetic or p_synthetic
    rid = man["record_id"]
    targets = [out_dir / f"{rid}-drift-attribution.{x}" for x in ("csv", "json", "md")]
    for t in targets:
        if t.exists():
            print(f"attribute: {t} exists; outputs are append-only (mint a new record id)", file=sys.stderr)
            return 2
    if problems:
        # Nothing is written: the inputs, not the replay, are what cannot be judged.
        for p in problems:
            print("attribute: " + p, file=sys.stderr)
        return 2
    s = summarize(entries, probe_cells, probe_id=probe_man["record_id"] if probe_man else None)
    engines = [engine_identity(corners_dir, [r["stem"] for r in man["requests"]])]
    if probe_man is not None:
        engines.append(engine_identity(probe_corners_dir, [r["stem"] for r in probe_man["requests"]]))
    engines = merge_engines(engines)
    probe_note = ""
    if probe is not None:
        cells = s["probe"]["cells_by_level_and_solvers"]
        probe_note = (f"`{probe_man['record_id']}`; per cell, "
                      + (", ".join(f"{v} at {k}" for k, v in cells.items()) or "no cell with a converged value")
                      + " (reltol level / solvers that converged and agree)")
    doc = {"schema": SCHEMA, "record_id": rid, "set": man["set"], "synthetic_fixture": synthetic,
           "not_a_gate": "the reducer's control replay and its 1e-6 tolerance are unchanged",
           "replay_rel_tol": RED.REPLAY_REL_TOL, "reference_summary": Path(reference_csv).name,
           "replay": replay_note, "reducer_drift_entries": len(drift),
           "probe_record_id": probe_man["record_id"] if probe_man else None,
           "probe_model": {"levels": list(PROBE_LEVELS), "solvers": list(PROBE_SOLVERS),
                           "agree_factor": PROBE_AGREE_FACTOR, "residual_factor": RESIDUAL_FACTOR},
           "summary": s, "engines": engines, "problems": [], "entries": entries}
    out_dir.mkdir(parents=True, exist_ok=True)
    with open(targets[0], "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=ENTRY_COLS)
        w.writeheader()
        w.writerows(entries)
    targets[1].write_text(json.dumps(doc, indent=2, sort_keys=True) + "\n")
    targets[2].write_text(markdown(rid, man["set"], Path(reference_csv).name, replay_note, s, probe_note,
                                   engines, synthetic))
    print(f"attribute: wrote {targets[0].name}, .json, .md in {out_dir}"
          + ("  [SYNTHETIC]" if synthetic else ""))
    print(f"attribute: {s['n_entries']} values over {s['n_cells']} cells: "
          + ", ".join(f"{f} {s['findings'][f]}" for f in FINDINGS))
    unattributed = s["findings"]["below_probe_resolution"] + s["findings"]["unattributed"]
    if unattributed:
        print(f"attribute: {unattributed} value(s) not attributed (see the table)", file=sys.stderr)
        return 3
    return 0


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--snapshot-dir", required=True, help="the replay set (control or campaign)")
    p.add_argument("--corners-dir", required=True)
    p.add_argument("--reference-summary", required=True,
                   help="committed control reference (lna-characterization *-summary.csv)")
    p.add_argument("--out-dir", required=True)
    p.add_argument("--client-version", default="", help="`klt --version` text; enables the runner/client check")
    p.add_argument("--probe-snapshot-dir", default="", help="a `control-tight` set (optional)")
    p.add_argument("--probe-corners-dir", default="")
    a = p.parse_args(argv)
    return run(a.snapshot_dir, a.corners_dir, a.reference_summary, a.out_dir,
               a.probe_snapshot_dir or None, a.probe_corners_dir or None, a.client_version or None)


if __name__ == "__main__":
    sys.exit(main())
