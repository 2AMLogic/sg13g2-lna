#!/usr/bin/env python3
"""Output-match adjustment study for the capacitor corners (issue #740).

A DERIVED-VARIANT study. The circuit is the drawn-passive LNA of issue #707
(drawn_passives.py) with the `Rbleed` drawing recommended by issue #732
(`rhigh` w=0.5u l=33.715u) fixed, and only the output network changed.
Nothing under design/, layout/ or spec/ is changed.

  gen       stage 1: `replay_<analysis>` (the #707 drawn deck, unchanged),
            `base_<analysis>` (recommended bleed, network unchanged),
            `base243_sp_band` (the same over all 243 cells) and one
            `sweep_<option>` S-parameter request per network option
  select    reduce the sweeps and write `final.json` (rule: SELECTION_RULE)
  gen-final stage 2: `final_<analysis>`, the selected network on all 243 cells
  reduce    check everything and write the CSVs and the record
  collect-set / recover   validate and recover batch-set members
"""
from __future__ import annotations

import argparse
import csv
import fcntl
import gzip
import importlib.util
import io
import itertools
import json
import math
import os
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent


def _load(name):
    spec = importlib.util.spec_from_file_location(name, HERE / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


B = _load("drawn_bleed")
D = B.D
V = D.V

BLEED = "rhigh-w0p5"
RC = D.RC
ANALYSES = D.ANALYSES
BASELINE_ID = "20261225-192446-5e07824a"   # #707 drawn grid (unseeded)
MERGED_ID = "20261228-204443-283902a2"     # #733, the same grid completed; hint source
BLEED_ID = "20261228-201432-48dd4a83"      # #732 bleed comparison
RECORDS = HERE / "records"
HINTS = HERE / "netlist-snapshots" / MERGED_ID / "hints.json"

# The common cells of the replay, the baseline and every sweep: nominal and the
# two HBT/temperature/supply extremes the earlier records bind at, each at all
# three capacitor corners, typical resistor corner.
CELLS = [("typ", 27, 1.80), ("wcs", 125, 1.62), ("bcs", -40, 1.98)]
SUB_COMBOS = [("typ", c) for c in RC]

# The committed drawing of the two network capacitors (side of a square cmim, um).
CPO0, CSO0 = 18.28, 15.145
RDQ_W = 2.0     # um, rppd damping resistor
RSER_W = 4.0    # um, rsil series resistor

SWEEPS = {
    "retune": {"cpo": [10, 12, 14, 15.5, 16.25, 17, CPO0, 20],
               "cso": [CSO0, 16, 17, 17.75, 18.5, 19.5, 20.5, 22]},
    "damp": {"cpo": [14.5, 15.5, 16.25, 17], "cso": [18, 18.5, 19, 19.5, 20],
             "rdq": [600, 700, 800, 900, 1000, 1500]},
    "series": {"cpo": [12, 14.5, 16.25], "cso": [17, 19, 20.5, 22], "rser": [10, 20, 30, 40]},
}
OPTION_TEXT = {
    "retune": "existing network, `Cpout`/`Csout` sizes only",
    "damp": "retune plus a damping `rppd` resistor `Rdq` from `xout` to `vss`",
    "series": "retune plus a series `rsil` resistor `Rser` between `xout` and `Csout`",
}
# Fixed before the sweeps ran.
GAIN_GUARD_DB = 15.5
SELECTION_RULE = (
    f"Over every sweep point of every option, on the common cells: keep the points solved at all of them "
    f"with in-band gain >= {GAIN_GUARD_DB} dB everywhere (the ratified 15 dB plus a 0.5 dB guard for the "
    "cells and resistor corners the sweep does not run); of those take the lowest worst in-band S22.")
# Replay agreement: the repo's control rule. The replay decks are the baseline's
# own, unseeded, so nothing looser is needed.
REL_TOL, ABS_TOL = D.CONTROL_REL_TOL, D.CONTROL_ABS_TOL

SWEEP_MEAS = ("s22_db_worst", "s11_db_worst", "s21_db_min")


# The study starts from the pre-#739 layout source (`rppd` bleed), archived by
# #739; the live realization.json now carries the recommended bleed itself.
SOURCE = D.PRE739_REALIZATION


def original_inputs() -> dict:
    return json.loads(SOURCE.read_text())


def real_inputs() -> dict:
    return B.variant(original_inputs(), BLEED)


def netlist(analysis: str, real: dict) -> str:
    return D.drawn_netlist(analysis, real, SOURCE)


def rppd_length(r: float) -> float:
    """PyCell readout formula (realization.json notes): R = l/(w+lwd)*260 + 2*35/w."""
    return round((r - 70.0 / RDQ_W) * (RDQ_W + 0.006) / 260.0 / 0.005) * 0.005


def rsil_length(r: float) -> float:
    """Sheet value only (7 ohm/sq, end resistance ignored): the label of the sweep
    axis is nominal, the simulated resistance is the PDK model's."""
    return round(r * RSER_W / 7.0 / 0.005) * 0.005


def um(x: float) -> str:
    return f"{x:.6g}u"


def modify(deck: str, network: dict) -> str:
    """Apply a network {cpo, cso, rdq?, rser?} to a drawn deck. A value may be a
    number or a `.param` name (str), for the sweeps."""
    def side(x):
        return um(x) if not isinstance(x, str) else "{" + x + "*1u}"

    out, seen = [], set()
    for line in deck.splitlines():
        tok = line.split()
        name = tok[0] if tok else ""
        if name == "XCpout_0":
            seen.add(name)
            line = f"XCpout_0 xout vss cap_cmim w={side(network['cpo'])} l={side(network['cpo'])}"
        elif name == "XCsout_0":
            seen.add(name)
            top = "xout"
            if network.get("rser") is not None:
                top = "xrs"
                line_r = network["rser"]
                length = side(line_r) if isinstance(line_r, str) else um(rsil_length(line_r))
                out.append(f"XRser xout xrs vss rsil w={um(RSER_W)} l={length}")
            line = f"XCsout_0 {top} rfout cap_cmim w={side(network['cso'])} l={side(network['cso'])}"
        out.append(line)
        if name == "XRbleed":
            seen.add(name)
            if network.get("rdq") is not None:
                r = network["rdq"]
                length = side(r) if isinstance(r, str) else um(rppd_length(r))
                out.append(f"XRdq xout vss vss rppd w={um(RDQ_W)} l={length}")
    if seen != {"XCpout_0", "XCsout_0", "XRbleed"}:
        raise SystemExit(f"drawn-match: output-network cards not found (saw {sorted(seen)})")
    return "\n".join(out) + "\n"


def titled(deck: str, note: str) -> str:
    title, rest = deck.split("\n", 1)
    return f"{title}\n* Issue #740: {note}\n{rest}"


def cell_request(stem: str, analysis: str, cells=CELLS, combos=SUB_COMBOS) -> dict:
    """The #707 drawn request cut down to `cells` x `combos`."""
    req = D.drawn_request(f"{stem}.spice", analysis, combos, D.GRADED)
    want = {(D.proc_name(l, r, c), t, v) for l, t, v in cells for r, c in combos}
    ax = req["corners"]
    used = {p for p, _, _ in want}
    ax["process"] = [p for p in ax["process"] if p["name"] in used]
    ax["temperature_c"] = sorted({t for _, t, _ in want})
    ax["supply_v"]["vdd"] = sorted({v for _, _, v in want})
    exclude = [{"process": p["name"], "temperature_c": t, "supply_v": {"vdd": v}}
               for p in ax["process"] for t in ax["temperature_c"] for v in ax["supply_v"]["vdd"]
               if (p["name"], t, v) not in want]
    if exclude:
        req["exclude"] = exclude
    req["measurements"] = B.measurements(analysis)
    return req


def add_hints(req: dict, analysis: str, combos, cells) -> None:
    """One `.nodeset` STARTING GUESS per corner, from the ideal-passive operating
    point (record #733). The output network does not touch any DC node."""
    hints = {(c["corner_label"], int(c["temp_c"]), round(c["vdd_v"], 4)): c["volts"]
             for c in json.loads(HINTS.read_text())["cells"]}
    inst = "xb" if analysis == "noise" else "xa"
    req["options"]["nodeset"] = [
        {"match": {"process": D.proc_name(l, r, c), "temperature_c": t, "supply_v": {"vdd": v}},
         "values": {f"{inst}.{n}": x for n, x in hints[l, t, round(v, 4)].items()}}
        for r, c in combos for l, t, v in cells]


def graded_cells():
    return [(k[0], int(k[1]), k[2]) for k in D.GRADED]


def param_name(axis: str) -> str:
    """Resistor axes are swept as drawn lengths."""
    return {"rdq": "p_ldq", "rser": "p_lser"}.get(axis, f"p_{axis}")


def axis_value(axis: str, x: float) -> float:
    """The `.param` value of a sweep axis point: capacitor side or resistor length [um]."""
    return x if axis in ("cpo", "cso") else (rppd_length(x) if axis == "rdq" else rsil_length(x))


def sweep_inputs(option: str):
    stem = f"sweep_{option}"
    axes = SWEEPS[option]
    deck = modify(netlist("sp_band", real_inputs()), {a: param_name(a) for a in axes})
    params = "".join(f".param {param_name(a)}={axis_value(a, v[0])}\n" for a, v in axes.items())
    deck = deck.replace(".options gmin=1e-10 tnom=27\n", ".options gmin=1e-10 tnom=27\n" + params)
    req = cell_request(stem, "sp_band")
    req["measurements"] = [m for m in req["measurements"] if m["name"] in SWEEP_MEAS]
    # `corners.params` arrays are zipped by row, so the grid is expanded here.
    points = list(itertools.product(*axes.values()))
    req["corners"]["params"] = {param_name(a): [axis_value(a, p[i]) for p in points]
                                for i, a in enumerate(axes)}
    add_hints(req, "sp_band", SUB_COMBOS, CELLS)
    return stem, titled(deck, f"sweep of {option}: {OPTION_TEXT[option]}; bleed {BLEED}."), req


def stage1_inputs():
    real = original_inputs()
    for an in ANALYSES:
        stem = f"replay_{an}"
        yield stem, netlist(an, real), cell_request(stem, an)
    base = {"cpo": CPO0, "cso": CSO0}
    for an in ANALYSES:
        stem = f"base_{an}"
        yield stem, titled(netlist(an, real_inputs()), f"bleed {BLEED}, network unchanged."), \
            cell_request(stem, an)
    stem = "base243_sp_band"
    req = cell_request(stem, "sp_band", graded_cells(), D.COMBOS)
    add_hints(req, "sp_band", D.COMBOS, graded_cells())
    deck = modify(netlist("sp_band", real_inputs()), base)
    yield stem, titled(deck, f"bleed {BLEED}, network unchanged, all 243 cells."), req
    for option in SWEEPS:
        yield sweep_inputs(option)


def final_inputs(final: dict):
    network = final["network"]
    for an in ANALYSES:
        stem = f"final_{an}"
        req = cell_request(stem, an, graded_cells(), D.COMBOS)
        add_hints(req, an, D.COMBOS, graded_cells())
        deck = modify(netlist(an, real_inputs()), network)
        yield stem, titled(deck, f"selected network {json.dumps(network)} ({final['option']}), bleed {BLEED}."), req


STAGE1 = [f"{p}_{an}" for p in ("replay", "base") for an in ANALYSES] + ["base243_sp_band"] + \
         [f"sweep_{o}" for o in SWEEPS]
STAGE2 = [f"final_{an}" for an in ANALYSES]
D.MODEL_INPUTS.update({s: D.MODEL_INPUTS["drawn_op"] for s in STAGE1 + STAGE2})


def write_inputs(out: Path, inputs):
    inputs = list(inputs)
    out.mkdir(parents=True, exist_ok=True)
    outputs = {}
    for stem, deck, req in inputs:
        outputs[out / f"{stem}.spice"] = deck
        outputs[out / f"{stem}.request.json"] = json.dumps(req, indent=2) + "\n"
    write_new_outputs(outputs)
    for stem, _, _ in inputs:
        print(stem)


def write_new_outputs(outputs, *, published=False):
    """Verify every existing file before creating any missing files."""
    pending = {}
    for path, text in outputs.items():
        content = text.encode("utf-8")
        if path.exists():
            if path.read_bytes() != content:
                raise ValueError(f"{path} differs from the replay; no files written")
        elif published:
            raise ValueError(f"published record is missing {path}; no files written")
        else:
            pending[path] = content
    for path, content in pending.items():
        with tempfile.TemporaryDirectory(dir=path.parent) as temp:
            staged = Path(temp) / path.name
            staged.write_bytes(content)
            staged.replace(path)
    return bool(pending)


def report_path(cdir: Path, stem: str) -> Path:
    p = cdir / f"{stem}.report.json"
    return p if p.exists() else cdir / f"{stem}.report.json.gz"


def load_report(path: Path) -> dict:
    opener = gzip.open if path.suffix == ".gz" else open
    with opener(path, "rt") as f:
        return json.load(f)


def expected_corners(request: dict) -> set:
    """(process, temp, vdd, param items) of every corner a request asks for:
    the axis product less `exclude`, times the zipped `params` rows."""
    ax = request["corners"]
    out = {V.norm_key(p["name"], t, v) for p in ax["process"] for t in ax["temperature_c"]
           for v in ax["supply_v"]["vdd"]}
    out -= {V.norm_key(x["process"], x["temperature_c"], x["supply_v"]["vdd"])
            for x in request.get("exclude", [])}
    params = ax.get("params", {})
    rows = [tuple(sorted(zip(params, r))) for r in zip(*params.values(), strict=True)] if params else [()]
    return {cell + (row,) for cell in out for row in rows}


def corner_key(corner):
    if corner.get("status") is None:
        raise ValueError("missing cell status")
    params = corner.get("params")
    if params is None:
        params = {}
    if not isinstance(params, dict) or not all(V.is_finite_number(x) for x in params.values()):
        raise ValueError("invalid sweep parameters")
    return V.normalized_corner_key(corner) + (tuple(sorted(params.items())),)


def member_cells(stem, report, request):
    """Validate the request grid and return the solved and solver-aborted cells."""
    if not isinstance(report, dict) or not isinstance(report.get("corners"), list):
        raise ValueError(f"{stem}: missing report corners")
    problems = []

    def emit(kind, cell=None, measurement=None, detail=""):
        problems.append(f"{kind} {cell} {measurement or ''} {detail}".strip())

    keys = sorted(expected_corners(request))
    names = [m["name"] for m in request["measurements"]]
    solved, unsolved = D.report_cells(report, keys, names, emit, key_of=corner_key)
    if problems:
        raise ValueError(f"{stem}: {problems[0]} ({len(problems)} cell issue(s))")
    expected = set(names)
    for key, values in solved.items():
        if unexpected := values.keys() - expected:
            raise ValueError(f"{stem}: unexpected_measurement {key} {sorted(unexpected)}")
    return solved, unsolved


def validate_members(raw, snapshots, requests):
    cells = {stem: member_cells(stem, raw[stem], request) for stem, request in requests.items()}
    hashes, problems = D.model_evidence(raw, snapshots, require_fleet=True)
    if problems:
        raise ValueError("\n".join(problems))
    return hashes, cells


def complete_member(report, stem, snapshots):
    try:
        request = json.loads((snapshots / f"{stem}.request.json").read_text())
        validate_members({stem: report}, snapshots, {stem: request})
    except (OSError, KeyError, AttributeError, TypeError, ValueError, OverflowError):
        return False
    return True


def complete(stem, path, snapshots):
    return complete_member(D.read_artifact(path), stem, snapshots)


def check_snapshots(snapshots, inputs):
    requests = {}
    for stem, deck, req in inputs:
        if ((snapshots / f"{stem}.spice").read_bytes() != deck.encode("utf-8")
                or json.loads((snapshots / f"{stem}.request.json").read_text()) != req):
            raise ValueError(f"{stem}: snapshots differ from the generated deck or request")
        requests[stem] = req
    return requests


def read_members(cdir, snapshots, requests):
    raw = {stem: load_report(report_path(cdir, stem)) for stem in requests}
    hashes, cells = validate_members(raw, snapshots, requests)
    return raw, hashes, cells


def cmd_recover(a):
    snapshots = Path(a.snapshots_dir)
    inputs = (stage1_inputs() if a.stage == 1 else
              final_inputs(json.loads((snapshots / "final.json").read_text())))
    requests = check_snapshots(snapshots, inputs)
    for stem in D.recover_reports(Path(a.corners_dir), snapshots, stems=requests,
                                  validate=complete_member, existing_path=report_path):
        print(stem)


def cmd_missing(a):
    cdir, snapshots = Path(a.corners_dir), Path(a.snapshots_dir)
    for stem in (STAGE1 if a.stage == 1 else STAGE2):
        if not complete(stem, report_path(cdir, stem), snapshots):
            print(stem)


def cmd_collect_set(a):
    def accepted(stem, path):
        return stem in STAGE1 + STAGE2 and complete(stem, path, Path(a.snapshots_dir))

    for stem, rc in V.collect_batch_set(a.runner, a.envelope, a.corners_out, accepted):
        print(stem, rc)


# --- reduction --------------------------------------------------------------

def sweep_points(option: str, solved: dict) -> list[dict]:
    """One row per sweep point: {option, axes..., solved, per-cap-corner worst S22,
    per-cell S22, gain min, S11 worst}. Aborted cells have no solved values."""
    axes = SWEEPS[option]
    rows = []
    for point in itertools.product(*axes.values()):
        params = tuple(sorted((param_name(a), axis_value(a, x)) for a, x in zip(axes, point)))
        row = {"option": option, **dict(zip(axes, point))}
        s22, gain, s11, unsolved = {}, [], [], 0
        for r, cap in SUB_COMBOS:
            for l, t, v in CELLS:
                key = V.norm_key(D.proc_name(l, r, cap), t, v) + (params,)
                vals = solved.get(key)
                if vals is None:
                    unsolved += 1
                    continue
                s22[cap, (l, t, v)] = vals["s22_db_worst"]
                gain.append(vals["s21_db_min"])
                s11.append(vals["s11_db_worst"])
        row["unsolved"] = unsolved
        for cap in RC:
            xs = [x for (c, _), x in s22.items() if c == cap]
            row[f"s22_cap_{cap}"] = max(xs) if xs else None
        row["s22_worst"] = max(s22.values()) if s22 else None
        spans = [max(s22[c, k] for c in RC) - min(s22[c, k] for c in RC)
                 for k in CELLS if all((c, k) in s22 for c in RC)]
        row["s22_cap_spread"] = max(spans) if spans else None
        row["gain_min"] = min(gain) if gain else None
        row["s11_worst"] = max(s11) if s11 else None
        rows.append(row)
    return rows


def feasible(row: dict) -> bool:
    return row["unsolved"] == 0 and row["gain_min"] >= GAIN_GUARD_DB


def sweep_rows(members) -> list[dict]:
    return [row for option in SWEEPS for row in sweep_points(option, members[f"sweep_{option}"][0])]


def pick(rows: list[dict]) -> dict:
    ok = [r for r in rows if feasible(r)]
    if not ok:
        raise SystemExit("select: no sweep point meets the gain guard")
    return min(ok, key=lambda r: r["s22_worst"])


def selected_final(rows):
    best = pick(rows)
    network = {k: best[k] for k in ("cpo", "cso", "rdq", "rser") if k in best}
    return {"option": best["option"], "network": network, "rule": SELECTION_RULE, "sweep_point": best}


def cmd_select(a):
    out = Path(a.out)
    snapshots = Path(a.snapshots_dir) if a.snapshots_dir else out.parent
    requests = check_snapshots(snapshots, (sweep_inputs(option) for option in SWEEPS))
    _, _, members = read_members(Path(a.corners_dir), snapshots, requests)
    final = selected_final(sweep_rows(members))
    write_new_outputs({out: json.dumps(final, indent=2) + "\n"})
    print(json.dumps(final, indent=2))


def cmd_gen(a):
    write_inputs(Path(a.outdir), stage1_inputs())


def cmd_gen_final(a):
    out = Path(a.outdir)
    write_inputs(out, final_inputs(json.loads((out / "final.json").read_text())))


def read_group(members, prefix: str, cells, combos, analyses):
    """-> ({((r, c), cell): values}, {((r, c), cell): [analyses unsolved]})."""
    keys = {V.norm_key(D.proc_name(l, r, c), t, v) + ((),): ((r, c), V.norm_key(l, t, v))
            for r, c in combos for l, t, v in cells}
    values, unsolved = {}, {}
    for an in analyses:
        valid, failed = members[f"{prefix}_{an}"]
        for k, v in valid.items():
            values.setdefault(keys[k], {}).update(v)
        for k in failed:
            unsolved.setdefault(keys[k], []).append(an)
    return values, unsolved


def record_values(path: Path, row_filter) -> dict:
    """{((r, c), cell): {column: value}} from an earlier record's summary CSV."""
    out = {}
    with open(path, newline="") as f:
        for row in csv.DictReader(f):
            key = row_filter(row)
            if key is None:
                continue
            vals = {}
            for name, x in row.items():
                try:
                    vals[name] = float(x)
                except (TypeError, ValueError):
                    pass
            for meta in ("temp_c", "vdd_v"):
                vals.pop(meta, None)
            out[key] = vals
    return out


def compare(now: dict, ref: dict):
    """-> (cells compared, values, bad list, largest relative difference)."""
    n, cells, bad, worst = 0, 0, [], 0.0
    for key, vals in now.items():
        shared = [x for x in vals if x in ref.get(key, {})]
        cells += bool(shared)
        for name in shared:
            want, got = ref[key][name], vals[name]
            n += 1
            if not math.isclose(got, want, rel_tol=REL_TOL, abs_tol=ABS_TOL):
                bad.append((key, name, want, got))
            if abs(got - want) > ABS_TOL:
                worst = max(worst, abs(got - want) / max(abs(want), abs(got)))
    return cells, n, bad, worst


def fmt(x, digits=4):
    return "-" if x is None else f"{x:.{digits}f}"


def cell_name(rc, k):
    return f"{V.cell_text(k)} R {rc[0]} / C {rc[1]}"


# (column, header, ratified limit text, passes, worst picks)
FINAL_ROWS = [
    ("s22_db_worst", "S22 worst [dB]", "S22 < -10 dB", lambda x: x < -10, max),
    ("s11_db_worst", "S11 worst [dB]", "S11 < -10 dB", lambda x: x < -10, max),
    ("s21_db_min", "gain min [dB]", "gain > 15 dB", lambda x: x > 15, min),
    ("nf290_db_worst", "NF 290 K max [dB]", "NF < 1.5 dB", lambda x: x < 1.5, max),
    ("mu_min", "mu min 10M-30G", "mu > 1", lambda x: x > 1, min),
    ("k_min", "k min 10M-30G", "k > 1", lambda x: x > 1, min),
    ("delta_mag_max", "max abs(Delta)", "abs(Delta) < 1", lambda x: x < 1, max),
    ("s11_mag_max", "max abs(S11)", "max abs(S11) < 1", lambda x: x < 1, max),
    ("s22_mag_max", "max abs(S22)", "max abs(S22) < 1", lambda x: x < 1, max),
    ("ic1", "I_C1 [A]", "I_C1 <= 4.5 mA", lambda x: x <= 4.5e-3, max),
    ("pdc", "Pdc [W]", "Pdc < 10 mW", lambda x: x < 10e-3, max),
]


def tally(data, keys, column, passes, worst_of):
    measured = [(data[k][column], k) for k in keys if column in data.get(k, {})]
    passed = sum(passes(value) for value, _ in measured)
    worst = worst_of(measured, key=lambda result: result[0], default=None)
    return passed, len(measured) - passed, len(keys) - len(measured), worst


def cmd_reduce(a):
    cdir, snapshots, out, rid = Path(a.corners_dir), Path(a.snapshots_dir), Path(a.records_dir), a.record_id
    final = json.loads((snapshots / "final.json").read_text())
    requests = check_snapshots(snapshots, itertools.chain(stage1_inputs(), final_inputs(final)))
    raw, hashes, members = read_members(cdir, snapshots, requests)
    rows = sweep_rows(members)
    if selected_final(rows) != final:
        raise ValueError("final.json differs from the selection rule's result")

    replay, replay_uns = read_group(members, "replay", CELLS, SUB_COMBOS, ANALYSES)
    base, base_uns = read_group(members, "base", CELLS, SUB_COMBOS, ANALYSES)
    base243, base243_uns = read_group(members, "base243", graded_cells(), D.COMBOS, ["sp_band"])
    fin, fin_uns = read_group(members, "final", graded_cells(), D.COMBOS, ANALYSES)

    # Replay against the completed drawn record (#733: merged) and base against #732.
    def merged_row(row):
        return ((row["res_corner"], row["cap_corner"]),
                V.norm_key(row["corner_label"], row["temp_c"], row["vdd_v"]))

    def seeded(row):
        return any(row[f"{an}_from"] == MERGED_ID for an in ANALYSES)

    ref = record_values(RECORDS / f"{MERGED_ID}-summary.csv", lambda r: None if seeded(r) else merged_row(r))
    ref_retry = record_values(RECORDS / f"{MERGED_ID}-summary.csv", lambda r: merged_row(r) if seeded(r) else None)
    bleed_ref = record_values(
        RECORDS / f"{BLEED_ID}-summary.csv",
        lambda r: (("typ", "typ"), V.norm_key(r["corner_label"], r["temp_c"], r["vdd_v"]))
        if r["drawing"] == BLEED else None)
    rep = compare(replay, ref)
    bl = compare(base, bleed_ref)
    keys_sub = [((r, c), V.norm_key(*k)) for r, c in SUB_COMBOS for k in CELLS]
    for name, result in (("replay", rep), ("baseline", bl)):
        if not result[1]:
            raise SystemExit(f"reduce: {name}: nothing to compare")
    if rep[2]:
        print(rep[2][:20], file=sys.stderr)
        raise SystemExit("reduce: the replay does not reproduce the drawn-passive record; no record written")

    provenance_file = snapshots / "provenance.md"
    pdk_json = out / f"{rid}.pdk-provenance.json"
    record = out / f"{rid}.md"
    if provenance_file.is_file():
        provenance = provenance_file.read_text()
        if [line for line in provenance.splitlines() if ": job `" in line] != D.job_bullets(raw):
            raise ValueError("stored fleet job list differs from the reports; no files written")
        if D.passive_bullet(hashes) not in provenance.splitlines():
            raise ValueError("stored passive model hashes differ from the reports; no files written")
    elif record.exists():
        raise ValueError(f"published record is missing {provenance_file}; no files written")
    else:
        provenance = D.runner_provenance(raw, hashes, pdk_json, a.runner_version).replace("issue #707", "issue #740")

    outputs = {provenance_file: provenance}

    def put_csv(name, fields, data):
        s = io.StringIO(newline="")
        w = csv.writer(s, lineterminator="\n")
        w.writerow(fields)
        w.writerows(data)
        outputs[out / f"{rid}-{name}.csv"] = s.getvalue()

    sweep_cols = ["option", "cpo", "cso", "rdq", "rser", "unsolved", "s22_cap_bcs", "s22_cap_typ", "s22_cap_wcs",
                  "s22_worst", "s22_cap_spread", "gain_min", "s11_worst"]
    put_csv("sweep", sweep_cols + ["feasible"],
            [[r.get(c, "") if r.get(c) is not None else "" for c in sweep_cols] + [int(feasible(r))] for r in rows])
    cols = [c for c, *_ in FINAL_ROWS] + ["mu_band_min", "k_band_min"]
    for name, data, uns, cells, combos in (
            ("replay", replay, replay_uns, CELLS, SUB_COMBOS), ("baseline", base, base_uns, CELLS, SUB_COMBOS),
            ("baseline243", base243, base243_uns, graded_cells(), D.COMBOS),
            ("summary", fin, fin_uns, graded_cells(), D.COMBOS)):
        put_csv(name, ["res_corner", "cap_corner", "corner_label", "temp_c", "vdd_v", "unsolved_analyses"] + cols,
                [[r, c, *V.norm_key(*k), ";".join(uns.get(((r, c), V.norm_key(*k)), []))]
                 + [data.get(((r, c), V.norm_key(*k)), {}).get(x, "") for x in cols]
                 for r, c in combos for k in cells])

    def net_text(row):
        t = f"Cpout {row['cpo']} um, Csout {row['cso']} um"
        if row.get("rdq") is not None:
            t += f", Rdq {row['rdq']} ohm"
        if row.get("rser") is not None:
            t += f", Rser {row['rser']} ohm"
        return t

    def cap_f(side):
        return (side ** 2 * 1.5 + 4 * side * 0.04)   # fF at cap_typ

    base_point = next(r for r in rows if r["option"] == "retune" and r["cpo"] == CPO0 and r["cso"] == CSO0)
    chosen = final["sweep_point"]
    per_option = {o: [r for r in rows if r["option"] == o] for o in SWEEPS}
    table = [("baseline (unchanged)", base_point)]
    for o, rs in per_option.items():
        ok = [r for r in rs if feasible(r)]
        solved = [r for r in rs if not r["unsolved"]]
        if ok:
            table.append((f"{o}: best with gain >= {GAIN_GUARD_DB} dB", min(ok, key=lambda r: r["s22_worst"])))
        lowest = min(solved, key=lambda r: r["s22_worst"], default=None)
        if lowest is not None and (not ok or lowest is not table[-1][1]):
            table.append((f"{o}: lowest S22, gain ignored", lowest))

    md = [f"# Record {rid} -- DERIVED VARIANT: output-match adjustment at the capacitor corners", "",
          "**Derived variants, not the committed netlist or layout.** No figure here is evidence for",
          "`design/netlist/lna.spice`. Issue #740. No design, layout, limit, spec row or signoff citation changes.", "",
          "## Method", "",
          f"- **Circuit**: the drawn-passive LNA (`drawn_passives.py`) with `Rbleed` drawn as `{BLEED}`",
          "  (`rhigh` w=0.5u l=33.715u, record " f"`{BLEED_ID}`) fixed. Only the output network changes.",
          f"- **DUT sources**: `design/netlist/lna.spice` sha256 `{V.sha256(V.LIVE_NETLIST)}`,",
          f"  `sim/pre739-layout/realization.json` sha256 `{V.sha256(SOURCE)}` (the pre-#739 layout source).",
          "- **Benches**: variant `matched` of `lna_variant_campaign.py` (`op`, `sp_band`, `sp_stab`, `noise`; 50 Ohm",
          "  ports; in-band figures are the worst of 11 samples, 2.400-2.4835 GHz; NF at 290 K).",
          "- **Added elements**: PDK models. `Rdq` = `rppd` w=2u, `Rser` = `rsil` w=4u; their resistor corner and",
          "  temperature dependence is simulated. Capacitors are square `cap_cmim` of the side given.",
          "- **Starting guesses**: the sweeps, `base243` and the final grid carry the ideal-passive `.nodeset`",
          f"  hints of record `{MERGED_ID}` (a starting guess only). Replay and 9-cell baseline are unseeded.",
          "- **Common cells** (replay, baseline, every sweep point): " +
          ", ".join(V.cell_text(V.norm_key(*k)) for k in CELLS) + " x `cap_bcs/typ/wcs`, `res_typ` (9 cells).",
          "- **Bench**: `drawn_match.py`, `run_lna_drawn_match.sh`; requests and decks in",
          f"  `netlist-snapshots/{rid}/`, reports in `corners/{rid}/` (gzipped).",
          provenance.strip(), "",
          "## 1. Replay and baseline", "",
          f"Agreement rule: relative difference <= {REL_TOL:g} (absolute floor {ABS_TOL:g}) on every shared value.", "",
          f"- **Replay** (original circuit, `rppd` bleed) against record `{MERGED_ID}`: {rep[0]} of "
          f"{len(keys_sub)} cells have unseeded results there; {rep[1]} values compared, **{len(rep[2])} outside**,",
          f"  largest relative difference {rep[3]:.3g}."]
    if replay_uns:
        md.append("  Unsolved in the replay: " + "; ".join(cell_name(*k) + f" ({', '.join(v)})"
                                                           for k, v in replay_uns.items()) + ".")
    skipped = [k for k in keys_sub if k in ref_retry]
    if skipped:
        md.append("  Cells that record only completed with starting guesses, not compared: "
                  + "; ".join(cell_name(*k) for k in skipped) + ".")
    md += [f"- **Baseline** (`{BLEED}`, network unchanged) against record `{BLEED_ID}`, the overlapping typical-passive",
           f"  cells: {bl[0]} cells, {bl[1]} values, **{len(bl[2])} outside**, largest relative difference {bl[3]:.3g}."]
    for key, name, want, got in bl[2][:40]:
        md.append(f"  - {cell_name(*key)} `{name}`: record {want!r}, now {got!r}")
    if base_uns:
        md.append("  Unsolved in the baseline: " + "; ".join(cell_name(*k) + f" ({', '.join(v)})"
                                                             for k, v in base_uns.items()) + ".")
    md += ["", "| Cell | original S22 / S11 [dB], gain [dB] | with `rhigh` bleed S22 / S11 [dB], gain [dB] |",
           "|---|---|---|"]
    for k in keys_sub:
        cell = lambda d: (f"{fmt(d[k].get('s22_db_worst'), 3)} / {fmt(d[k].get('s11_db_worst'), 3)}, "
                          f"{fmt(d[k].get('s21_db_min'), 3)}") if k in d else "unsolved"
        md.append(f"| {cell_name(*k)} | {cell(replay)} | {cell(base)} |")

    md += ["", "## 2. Output-network sweep", "",
           "Unchanged network: `Cpout` 18.28 um (%.1f fF), `Csout` 15.145 um (%.1f fF) at `cap_typ`."
           % (cap_f(CPO0), cap_f(CSO0)), "",
           "| Option | what changes | swept | points | feasible |", "|---|---|---|---|---|"]
    for o, axes in SWEEPS.items():
        md.append(f"| {o} | {OPTION_TEXT[o]} | " + "; ".join(f"{k} {v}" for k, v in axes.items())
                  + f" | {len(per_option[o])} | {sum(feasible(r) for r in per_option[o])} |")
    md += ["", "`cpo`/`cso` are cmim side lengths in um; `rdq`/`rser` nominal ohms. Spread = largest, over the",
           "three HBT/temperature/supply cells, of (highest minus lowest worst-S22 across the capacitor corners).", "",
           "| Point | network | S22 `cap_bcs` | `cap_typ` | `cap_wcs` | cap spread [dB] | gain min [dB] | S11 worst [dB] |",
           "|---|---|---|---|---|---|---|---|"]
    for label, r in table:
        md.append(f"| {label} | {net_text(r)} | {fmt(r['s22_cap_bcs'], 3)} | {fmt(r['s22_cap_typ'], 3)} | "
                  f"{fmt(r['s22_cap_wcs'], 3)} | {fmt(r['s22_cap_spread'], 3)} | {fmt(r['gain_min'], 3)} | "
                  f"{fmt(r['s11_worst'], 3)} |")
    md += ["", f"**Selection rule** (fixed before the sweeps): {SELECTION_RULE}", "",
           f"**Selected: `{chosen['option']}`, {net_text(chosen)}.** Capacitances at `cap_typ`: "
           f"Cpout {cap_f(chosen['cpo']):.1f} fF, Csout {cap_f(chosen['cso']):.1f} fF."
           + (f" Rdq drawn length {rppd_length(chosen['rdq']):.3f} um." if chosen.get("rdq") is not None else ""),
           "", f"Every point: `{rid}-sweep.csv`.", ""]

    n = len(D.COMBOS) * len(D.GRADED)
    allk = [((r, c), k) for r, c in D.COMBOS for k in D.GRADED]

    md += [f"## 3. Selected network on all {n} cells", "",
           "Ratified limits unchanged (k and |Delta| are shown beside mu). A cell without a figure is unsolved.", "",
           f"Unsolved (cell, analysis) pairs: **{sum(map(len, fin_uns.values()))}**"
           + (": " + "; ".join(cell_name(*k) + f" ({', '.join(v)})" for k, v in fin_uns.items()) if fin_uns else "")
           + ".", "",
           "| Row | pass | miss | unsolved | worst value | at |", "|---|---|---|---|---|---|"]
    for col, _, text, passes, worst_of in FINAL_ROWS:
        passed, missed, unsolved, worst = tally(fin, allk, col, passes, worst_of)
        at = f"{worst[0]:.9g} | {cell_name(*worst[1])}" if worst else "- | -"
        md.append(f"| {text} | {passed} | {missed} | {unsolved} | {at} |")
    md += ["", "### S22 < -10 dB by capacitor corner (all resistor corners)", "",
           "Each entry gives pass / miss / unsolved, followed by the worst measured value and its cell.", "",
           "| Capacitor corner | original (`" + MERGED_ID + "`) | `rhigh` bleed, network unchanged | selected |",
           "|---|---|---|---|"]
    orig = record_values(RECORDS / f"{MERGED_ID}-summary.csv", merged_row)

    col, _, _, passes, worst_of = FINAL_ROWS[0]
    for cap in RC:
        cap_keys = [k for k in allk if k[0][1] == cap]
        texts = []
        for data in (orig, base243, fin):
            passed, missed, unsolved, worst = tally(data, cap_keys, col, passes, worst_of)
            where = f"{worst[0]:.9g} dB at {cell_name(*worst[1])}" if worst else "-"
            texts.append(f"{passed} / {missed} / {unsolved}, {where}")
        md.append(f"| `cap_{cap}` | " + " | ".join(texts) + " |")

    md += ["", "### Sensitivity to capacitor variation, all cells", "",
           "Per resistor corner x HBT/temperature/supply cell: highest minus lowest worst-S22 across the three",
           "capacitor corners.", "", "| Circuit | spread min .. max [dB] |", "|---|---|"]
    for label, data in (("original", orig), ("`rhigh` bleed, network unchanged", base243), ("selected", fin)):
        sp = []
        for r in RC:
            for k in D.GRADED:
                xs = [data.get(((r, c), k), {}).get("s22_db_worst") for c in RC]
                if None not in xs:
                    sp.append(max(xs) - min(xs))
        span = f"{min(sp):.3f} .. {max(sp):.3f}" if sp else "-"
        md.append(f"| {label} | {span} |")

    md += ["", "### Tradeoffs: selected minus original, same cell, over all cells solved in both", "",
           "| Figure | change min .. max |", "|---|---|"]
    for col, label, *_ in FINAL_ROWS:
        d = [fin[k][col] - orig[k][col] for k in allk if col in fin.get(k, {}) and col in orig.get(k, {})]
        if d:
            md.append(f"| {label} | {min(d):.6g} .. {max(d):.6g} |")
    orig_gain = min((v["s21_db_min"] for v in orig.values() if "s21_db_min" in v), default=None)
    fin_gain = min((v["s21_db_min"] for v in fin.values() if "s21_db_min" in v), default=None)
    md += ["", f"Lowest measured gain [dB]: original {fmt(orig_gain)}, selected {fmt(fin_gain)} "
           "(ratified limit 15 dB).", ""]

    missed = [k for k in allk if "s22_db_worst" in fin.get(k, {}) and fin[k]["s22_db_worst"] >= -10]
    md += ["## Where S22 still misses", ""]
    if not missed:
        if any("s22_db_worst" in values for values in fin.values()):
            md.append("No solved cell misses S22 < -10 dB with the selected network.")
        else:
            md.append("S22 was unsolved in every cell.")
    else:
        md += [f"{len(missed)} cells. Count by (resistor corner, capacitor corner, HBT+MOS corner):", "",
               "| R | C | HBT+MOS | cells | worst [dB] |", "|---|---|---|---|---|"]
        groups = {}
        for k in missed:
            groups.setdefault((k[0][0], k[0][1], k[1][0]), []).append(fin[k]["s22_db_worst"])
        md += [f"| {r} | {c} | {l} | {len(x)} | {max(x):.3f} |" for (r, c, l), x in sorted(groups.items())]

    md += ["", f"## Per-cell figures, all {n} cells", "",
           "`*` marks a figure outside its limit. I_C1, Pdc and the in-band mu/k are in "
           f"`{rid}-summary.csv`.", ""]
    shown = [r for r in FINAL_ROWS if r[0] not in ("ic1", "pdc")]
    md += ["| R | C | HBT+MOS, T, VDD | " + " | ".join(h for _, h, *_ in shown) + " |",
           "|---|---|---|" + "---|" * len(shown)]
    for k in allk:
        vals = []
        for col, _, _, passes, _ in shown:
            x = fin.get(k, {}).get(col)
            vals.append("unsolved" if x is None else f"{x:.7g}" + ("" if passes(x) else "*"))
        md.append(f"| {k[0][0]} | {k[0][1]} | {V.cell_text(k[1])} | " + " | ".join(vals) + " |")

    md += ["", "## Limits of this record", "",
           "- Schematic-level PDK passive models: no wiring, pad or coupling parasitics (extraction, #232), and the",
           "  output match is narrow enough that tens of fF matter.",
           "- Inductors are the netlist's ideal L with Q=10 loss; inductor tolerance is not varied.",
           "- Capacitor corners are the PDK's +/-10 % global shift. Mismatch, statistics, IIP3 and yield are not run.",
           "- The sweep is a grid on 9 cells: it is not a global optimum, and only these three topologies were tried",
           "  (no added inductor, no switched or tunable capacitor).",
           "- The added resistor is not drawn or DRC/LVS checked."]
    outputs[record] = "\n".join(md) + "\n"

    # The Markdown is the publication marker and is created last. A retry
    # can finish an interrupted write only when every existing file agrees.
    out.mkdir(parents=True, exist_ok=True)
    fd = os.open(out, os.O_RDONLY)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        wrote = write_new_outputs(outputs, published=record.exists())
    finally:
        os.close(fd)
    print(f"reduce: {'wrote' if wrote else 'verified'} {record}")


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    g = sub.add_parser("gen")
    g.add_argument("--outdir", required=True)
    g.set_defaults(fn=cmd_gen)
    s = sub.add_parser("select")
    s.add_argument("--corners-dir", required=True)
    s.add_argument("--snapshots-dir")
    s.add_argument("--out", required=True)
    s.set_defaults(fn=cmd_select)
    f = sub.add_parser("gen-final")
    f.add_argument("--outdir", required=True)
    f.set_defaults(fn=cmd_gen_final)
    c = sub.add_parser("collect-set")
    for flag in ("--snapshots-dir", "--runner", "--envelope", "--corners-out"):
        c.add_argument(flag, required=True)
    c.set_defaults(fn=cmd_collect_set)
    for name, fn in (("missing", cmd_missing), ("recover", cmd_recover)):
        m = sub.add_parser(name)
        m.add_argument("--corners-dir", required=True)
        m.add_argument("--snapshots-dir", required=True)
        m.add_argument("--stage", type=int, choices=(1, 2), default=1)
        m.set_defaults(fn=fn)
    r = sub.add_parser("reduce")
    for flag in ("--corners-dir", "--snapshots-dir", "--records-dir", "--record-id"):
        r.add_argument(flag, required=True)
    r.add_argument("--runner-version", default="")
    r.set_defaults(fn=cmd_reduce)
    a = p.parse_args()
    try:
        a.fn(a)
    except (OSError, EOFError, KeyError, AttributeError, TypeError, ValueError, OverflowError) as exc:
        raise SystemExit(f"{a.cmd}: {exc}") from exc


if __name__ == "__main__":
    main()
