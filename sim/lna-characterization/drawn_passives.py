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
  resume-check  validate the full-grid snapshots and recover archived reports
  reduce  validate the reports and write the CSVs and the record

The record is complete or it is not written (nothing is published before
every gate holds): the live design sources matching the ones the snapshot
decks were generated from, every report present, every
cell accounted for, the control solved at all 27 cells and reproducing the
committed ideal-passive slices, each report's own account of the models it
loaded matching its request, and the probe confirming the corners reached
the devices. A drawn cell whose analysis ngspice aborted is reported as
unsolved -- listed, never dropped. The figures of its analyses that did solve
are kept and counted; a figure it lacks is neither a pass nor a miss.
"""
from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import importlib.util
import io
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
_spec = importlib.util.spec_from_file_location("lna_variant_campaign", HERE / "lna_variant_campaign.py")
V = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(V)

REALIZATION = REPO / "layout" / "lna_core" / "realization.json"
# Layout source of the original drawn-passive, bleed-comparison and nodeset
# campaigns. Their SPICE headers identify the original path and exact bytes.
PRE739_REALIZATION = HERE.parent / "pre739-layout" / "realization.json"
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
# Ratified rows (spec/ratified-rows.json), unchanged: (column, text, passes).
# The Stability row reports the negative-resistance check beside mu, so its two
# broadband maxima are graded against the same < 1 the spec-envelope requests carry.
LIMITS = [
    ("s21_db_min", "gain > 15 dB", lambda x: x > 15),
    ("nf290_db_worst", "NF < 1.5 dB", lambda x: x < 1.5),
    ("s11_db_worst", "S11 < -10 dB", lambda x: x < -10),
    ("s22_db_worst", "S22 < -10 dB", lambda x: x < -10),
    ("mu_min", "mu > 1 (10 MHz-30 GHz)", lambda x: x > 1),
    ("s11_mag_max", "max abs(S11) < 1", lambda x: x < 1),
    ("s22_mag_max", "max abs(S22) < 1", lambda x: x < 1),
    ("ic1", "I_C1 <= 4.5 mA", lambda x: x <= 4.5e-3),
    ("pdc", "Pdc < 10 mW", lambda x: x < 10e-3),
]
# What each request must have loaded, from the request's own sections and
# osdi_preload: stem -> (corner-section libs, OSDI models).
MOS_LIBS = {"cornerHBT.lib", "cornerMOShv.lib"}
MOS_OSDI = {"psp103.osdi", "psp103_nqs.osdi", "mosvar.osdi"}
PASSIVE_LIBS = {"cornerRES.lib", "cornerCAP.lib"}
MODEL_INPUTS = {
    **{f"control_{an}": (MOS_LIBS, MOS_OSDI) for an in ANALYSES},
    **{f"drawn_{an}": (MOS_LIBS | PASSIVE_LIBS, MOS_OSDI | {"r3_cmc.osdi"}) for an in ANALYSES},
    "probe": (PASSIVE_LIBS, {"r3_cmc.osdi"}),
}
STEMS = list(MODEL_INPUTS)
# Cells the record tabulates for every passive corner: nominal plus the committed
# binding cells (S11; S22 and gain share one; NF).
KEY_CELLS = [
    ("nominal", V.norm_key("typ", 27, 1.80)),
    ("binding S11", V.norm_key("bcs", -40, 1.98)),
    ("binding S22 and gain", V.norm_key("wcs", 125, 1.62)),
    ("binding NF", V.norm_key("wcs", 125, 1.98)),
]


# --- generator ------------------------------------------------------------

def device_letter(name: str) -> str:
    return name[:1].lower()


def rc_cards(netlist_text: str) -> dict:
    """name -> (node_a, node_b, value) for every R and C card."""
    cards = {}
    for line in netlist_text.splitlines():
        tok = line.split()
        # SPICE accepts an indented card: take the device letter from the token.
        if not tok or device_letter(tok[0]) not in ("r", "c"):
            continue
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
            if device_letter(name) in ("r", "c") and name not in cards:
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
    if device_letter(name) == "r" and cell in ("rppd", "rhigh") and count == 1:
        return [f"X{name} {a} {b} {bn} {cell} {geom}"]
    if device_letter(name) == "c" and cell == "cmim":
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


def drawn_netlist(analysis: str, real: dict, source: Path = REALIZATION) -> str:
    base = V.netlist("matched", analysis, "")
    dut = V.dut_subckt("design", None)
    _, tail = base.split(dut)
    return (
        f"* sg13g2-lna DERIVED VARIANT drawn-passives (issue #707) analysis={analysis}\n"
        "* Generated by sim/lna-characterization/drawn_passives.py -- do not edit.\n"
        "* NOT the committed netlist: drawn R and C are PDK devices; inductors unchanged.\n"
        f"* Source: design/netlist/lna.spice sha256 {V.sha256(V.LIVE_NETLIST)}\n"
        f"*         layout/lna_core/realization.json sha256 {V.sha256(source)}\n"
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


def probe_column(name: str) -> str:
    return f"{device_letter(name)}_{name.lower()}"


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
        if device_letter(name) == "r":
            meas.append({"name": probe_column(name), "expr": f"-1/real(i(v{name.lower()}))", "unit": "Ohm"})
        else:
            meas.append({"name": probe_column(name),
                         "expr": f"-imag(i(v{name.lower()}))/(2*pi*{PROBE_F:g})", "unit": "F"})
    return "".join(lines), meas


def probe_request(netlist_name: str, meas: list[dict], combos, temps, backend=None) -> dict:
    req = {
        "netlist": netlist_name,
        "models": {"pdk": "ihp-sg13g2"},
        "corners": {
            "process": [{"name": combo_name(r, c), "sections": rc_sections(r, c)} for r, c in combos],
            "supply_v": {"vdd": [1.8]}, "temperature_c": temps,
        },
        "analysis": {"kind": "ac", "args": f"lin 1 {PROBE_F:g} {PROBE_F:g}"},
        "measurements": meas,
        "options": {"timeout_s": 900, "keep_artifacts": True, "osdi_preload": [R3_OSDI],
                    "stage_model_inputs": True, "ngspice_init": ["set numdgt=8"]},
    }
    if backend:
        req["backend"] = backend
    return req


def campaign_inputs(*, smoke=False, backend=None, source=REALIZATION):
    real = json.loads(source.read_text())
    cells = [V.norm_key(*V.NOMINAL)] if smoke else GRADED
    combos = [("typ", "typ")] if smoke else COMBOS
    temps = [V.NOMINAL[1]] if smoke else list(V.TEMPS)

    for an in ANALYSES:
        stem = f"control_{an}"
        yield stem, V.netlist("matched", an, ""), V.corner_request(
            f"{stem}.spice", V.analysis_card(an), V.measurements(an), cells=cells, backend=backend)
        stem = f"drawn_{an}"
        yield stem, drawn_netlist(an, real, source), drawn_request(f"{stem}.spice", an, combos, cells, backend)
    text, meas = probe_inputs(real)
    yield "probe", text, probe_request("probe.spice", meas, combos, temps, backend)


def cmd_gen(a):
    out = Path(a.outdir)
    out.mkdir(parents=True, exist_ok=True)
    for stem, deck, request in campaign_inputs(smoke=a.smoke, backend=a.backend):
        (out / f"{stem}.spice").write_text(deck)
        (out / f"{stem}.request.json").write_text(json.dumps(request, indent=2) + "\n")
    print(f"gen: wrote {len(STEMS)} request/netlist pairs in {out}")


# --- reducer --------------------------------------------------------------

# ngspice's own words for an operating point or sweep it could not solve.
SOLVER_FAILURES = ("nonconvergence", "singular_matrix", "timestep_too_small")


def unsolved_cells(report: dict, *, key_of=V.normalized_corner_key) -> dict:
    """{cell: codes} for the cells whose analysis ngspice aborted on a solver
    failure. A cell that recovered by homotopy keeps its `nonconvergence`
    warning and is not unsolved: `analysis_aborted` is what marks the ones
    with no result."""
    out = {}
    for c in report.get("corners") or []:
        if not isinstance(c, dict):
            continue
        codes = {d.get("code") for d in c.get("diagnostics") or [] if isinstance(d, dict)}
        if "analysis_aborted" in codes and codes & set(SOLVER_FAILURES):
            try:
                out[key_of(c)] = sorted((codes & set(SOLVER_FAILURES)) | {"analysis_aborted"})
            except Exception:  # noqa: BLE001 - an unindexable corner is reported by the validator
                pass
    return out


def read_report(path: Path, keys, names, issues: list, raw: dict) -> tuple[dict, dict]:
    """-> ({cell: values} of the solved cells, {cell: codes} of the unsolved
    ones); the report itself is kept in raw[stem] for the model-input and deck
    checks. Any other defect of a cell is an issue."""
    def emit(kind, cell=None, measurement=None, detail=""):
        issues.append(f"{path.name}: {kind} {cell} {measurement or ''} {detail}".strip())
    if not path.exists():
        emit("missing_report")
        return {}, {}
    report = json.loads(path.read_text())
    raw[path.name[: -len(".report.json")]] = report
    return report_cells(report, keys, names, emit)


def report_cells(report, keys, names, emit, *, key_of=V.normalized_corner_key):
    failed = unsolved_cells(report, key_of=key_of)

    def checked(kind, cell=None, measurement=None, detail=""):
        if not (cell in failed and kind in ("failed_cell", "missing_measurement")):
            emit(kind, cell, measurement, detail)

    cells, _ = V.validate_report_cells(report.get("corners", []), keys, names, checked, key_of=key_of)
    valid = {k: c["values"] for k, c in cells.items() if c.get("valid") and k not in failed}
    return valid, {k: v for k, v in failed.items() if k in cells}


def split_combos(cells: dict) -> dict:
    """Report cells keyed by proc_name() -> {(r, c): {graded cell: values}}."""
    return {(r, c): {k: cells[(proc_name(k[0], r, c),) + k[1:]] for k in GRADED
                      if (proc_name(k[0], r, c),) + k[1:] in cells}
            for r, c in COMBOS}


def read_variant(cdir: Path, variant: str, keys, issues: list, raw: dict) -> tuple[dict, dict, set]:
    """-> ({cell: values of the analyses that solved there}, {cell:
    [(analysis, codes)]} of the cells an analysis did not solve,
    {(cell, analysis)} solved). A cell with an entry in the second may still
    carry the other analyses' figures in the first."""
    merged, failed, solved = {}, {}, set()
    for an in ANALYSES:
        names = [m["name"] for m in V.measurements(an)]
        path = cdir / f"{variant}_{an}.report.json"
        valid, unsolved_cells = read_report(path, keys, names, issues, raw)
        for key, values in valid.items():
            merged.setdefault(key, {}).update(values)
            solved.add((key, an))
        for key, codes in unsolved_cells.items():
            failed.setdefault(key, []).append((an, codes))
    return merged, failed, solved


# The report's own account of what it loaded. A batch report must carry the
# runner's (worker-verified) lists under environment.remote: the client's copy
# is what was asked for, not what ran, so it never stands in. A local run has
# only the client's.

def on_fleet(report: dict) -> bool:
    env = report.get("environment") or {}
    return "remote" in env or (env.get("backend") or {}).get("resolved") == "batch"


def loaded_names(report: dict, field: str) -> set:
    env = report.get("environment") or {}
    if on_fleet(report):
        remote = env.get("remote") or {}
        lists = [remote.get({"libs": "runner_corner_section_libs", "osdi": "runner_osdi_preload"}[field])]
    else:
        lists = {"libs": [env.get("corner_section_libs")],
                 "osdi": [env.get("osdi_preload"), env.get("osdi_preload_runner_resolved")]}[field]
    names = set()
    for xs in lists:
        for x in xs or []:
            name = (x.get("name") or x.get("entry")) if isinstance(x, dict) else None
            if name:
                names.add(os.path.basename(name))
    return names


def deck_sha256(report: dict):
    """The deck hash the report carries: for a batch report the runner's own,
    and only if the worker verified it; else the client's netlist closure."""
    env = report.get("environment") or {}
    if on_fleet(report):
        remote = env.get("remote") or {}
        verified = remote.get("netlist_closure_verified_by") == "worker"
        closure = remote.get("runner_netlist_closure") if verified else None
    else:
        closure = env.get("netlist_closure")
    return closure[0].get("sha256") if closure and isinstance(closure[0], dict) else None


def replay_realization(snapshots: Path) -> Path:
    """Select the historical layout only for a deck bearing its source hash."""
    deck = snapshots / "drawn_op.spice"
    marker = f"layout/lna_core/realization.json sha256 {V.sha256(PRE739_REALIZATION)}"
    if deck.is_file() and f"*         {marker}" in deck.read_text().splitlines():
        return PRE739_REALIZATION
    return REALIZATION


def check_sources(snapshots: Path, source: Path = REALIZATION) -> list[str]:
    """Require the expected design and layout source hashes in every deck."""
    problems = []
    for an in ANALYSES:
        deck = snapshots / f"drawn_{an}.spice"
        text = deck.read_text() if deck.exists() else ""
        for name, path in ((V.LIVE_NETLIST, V.LIVE_NETLIST), (REALIZATION, source)):
            rel = name.relative_to(REPO).as_posix()
            if f"{rel} sha256 {V.sha256(path)}\n" not in text:
                problems.append(f"{deck.name}: not generated from the current {rel}")
    return problems


# The record quotes source bytes for libraries and loaded bytes for OSDI binaries.
PASSIVE_FILES = ("cornerRES.lib", "resistors_mod.lib", "cornerCAP.lib", "capacitors_mod.lib", "r3_cmc.osdi")


def named_hashes(entries, field="sha256"):
    if not isinstance(entries, list) or not entries:
        raise ValueError(f"missing model list for {field}")
    result = {}
    for item in entries:
        if not isinstance(item, dict):
            raise ValueError(f"invalid model entry for {field}")
        name, digest = item.get("name"), item.get(field)
        if (not isinstance(name, str) or not name or name in result
                or not isinstance(digest, str) or not re.fullmatch("[a-f0-9]{64}", digest)):
            raise ValueError(f"invalid or duplicate model identity {name!r} ({field})")
        result[name] = digest
    return result


def fleet_model_hashes(stem, env):
    """Bind original library bytes to the transformed closure the worker saw."""
    remote = env["remote"]
    staged = named_hashes(env.get("staged_model_inputs"))
    sources = named_hashes(env["staged_model_inputs"], "source_sha256")
    worker = named_hashes(remote.get("runner_model_inputs"))
    sections = named_hashes(remote.get("runner_corner_section_libs"))
    originals = named_hashes(env.get("corner_section_libs"))
    binaries = named_hashes(remote.get("runner_osdi_preload"))
    for item in env["staged_model_inputs"]:
        if not item.get("rewritten") and item["source_sha256"] != item["sha256"]:
            raise ValueError(f"{item['name']} source digest differs without a staging rewrite")
    if staged != worker:
        raise ValueError("staged model inputs differ from the worker's model inputs")
    if any(originals.get(n) != sources.get(n) or sections[n] != worker.get(n) for n in sections):
        raise ValueError("corner-section source or worker digest differs from staged library")
    if stem == "probe" or stem.startswith("drawn_"):
        if not set(PASSIVE_FILES[:-1]) <= sources.keys() or PASSIVE_FILES[-1] not in binaries:
            raise ValueError("passive model closure incomplete")
    return {**{n: (sources[n], digest) for n, digest in worker.items()},
            **{n: (digest, digest) for n, digest in binaries.items()}}


def model_evidence(raw: dict, snapshots: Path, *, require_fleet=False):
    """Every report must have loaded what its request names, and must have run
    the committed snapshot deck."""
    problems = []
    identities = {}
    closures = {}
    for stem in sorted(raw):
        want_libs, want_osdi = MODEL_INPUTS[stem]
        libs, osdi = loaded_names(raw[stem], "libs"), loaded_names(raw[stem], "osdi")
        if libs != want_libs:
            problems.append(f"{stem}: corner-section libs loaded {sorted(libs)}, expected {sorted(want_libs)}")
        if osdi != want_osdi:
            problems.append(f"{stem}: OSDI models preloaded {sorted(osdi)}, expected {sorted(want_osdi)}")
        deck = snapshots / f"{stem}.spice"
        want = V.sha256(deck) if deck.exists() else None
        got = deck_sha256(raw[stem])
        if got is None or got != want:
            problems.append(f"{stem}: ran deck sha256 {got}, expected the snapshot's {want}")
        if on_fleet(raw[stem]):
            if require_fleet and not (raw[stem]["environment"].get("remote") or {}).get("job_id"):
                problems.append(f"{stem}: missing batch job ID")
            try:
                hashes = fleet_model_hashes(stem, raw[stem]["environment"])
            except (KeyError, ValueError, TypeError) as exc:
                problems.append(f"{stem}: {exc}")
                continue
            group = stem.split("_", 1)[0]
            if closures.setdefault(group, set(hashes)) != set(hashes):
                problems.append(f"{stem}: model closure differs between {group} jobs")
            for name, identity in hashes.items():
                if identities.setdefault(name, identity) != identity:
                    problems.append(f"{stem}: {name} source or worker sha256 differs between jobs")
        elif require_fleet:
            problems.append(f"{stem}: missing batch worker evidence")
    if closures.keys() == {"control", "drawn", "probe"} and closures["drawn"] != closures["control"] | closures["probe"]:
        problems.append("drawn model closure differs from the combined control and probe inputs")
    return identities, problems


def check_model_inputs(raw: dict, snapshots: Path, *, require_fleet=False) -> list[str]:
    _, problems = model_evidence(raw, snapshots, require_fleet=require_fleet)
    return problems


def read_artifact(path: Path) -> dict:
    """Read optional recovery evidence. An interrupted write may be incomplete."""
    try:
        opener = gzip.open if path.suffix == ".gz" else open
        with opener(path, "rt") as stream:
            data = json.load(stream)
    except (OSError, EOFError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def complete_member(report, stem, snapshots):
    """Use the same cell, measurement and model checks as publication."""
    if not isinstance(report.get("corners"), list) or not report["corners"]:
        return False
    try:
        problems = check_model_inputs({stem: report}, snapshots, require_fleet=True)
        if problems:
            return False
        request = json.loads((snapshots / f"{stem}.request.json").read_text())
        axes = request["corners"]
        keys = [V.norm_key(p["name"], t, v) for p in axes["process"]
                for t in axes["temperature_c"] for v in axes["supply_v"]["vdd"]]
        names = [m["name"] for m in request["measurements"]]
        _, failed = report_cells(report, keys, names, lambda kind, *args, **kw: problems.append(kind))
    except (KeyError, AttributeError, IndexError, TypeError, ValueError):
        return False
    return not problems and (not failed or stem.startswith("drawn_"))


def attempt_members(corners, stem, deck_hash):
    """Find raw reports and jobs even when an archived path names another checkout."""
    request = f"{stem}.request.json"
    paths = sorted(corners.glob(f"*/{stem}/report.json")) + sorted(corners.glob(f"*/{stem}.request/report.json"))
    jobs = {}
    for receipt in sorted(corners.glob("*/*/batch-receipt.json")):
        data = read_artifact(receipt)
        if data.get("netlist_sha256") == deck_hash:
            paths.append(receipt.parent / "report.json")
            if data.get("job_id"):
                jobs[data["job_id"]] = receipt
    # Old retries overwrote the set manifest but preserved separate envelopes.
    manifests = sorted(corners.glob("*/set-manifest.json"))
    envelopes = sorted(corners.glob("*-report.json")) + sorted(corners.glob("*-report.json.gz"))
    for doc in manifests + envelopes:
        entries = read_artifact(doc).get("requests")
        if not isinstance(entries, list):
            continue
        for entry in entries:
            if not isinstance(entry, dict) or not isinstance(entry.get("request"), str):
                continue
            if Path(entry["request"]).name != request:
                continue
            if doc.name == "set-manifest.json" and isinstance(entry.get("dir"), str):
                dirname = Path(entry["dir"]).name
                if dirname and dirname not in (".", ".."):
                    paths.append(doc.parent / dirname / "report.json")
            for job in [entry.get("job_id"), *(entry.get("job_ids") or [])]:
                if job:
                    jobs.setdefault(job, None)
    # An interrupted attach can leave a complete report before promotion.
    paths.extend(sorted((corners / "attach" / stem).glob("*/report.json")))
    return list(dict.fromkeys(paths)), jobs


def reported_job(report, deck_hash):
    """Associate an incomplete report with a job only when the worker verified the deck."""
    try:
        if deck_sha256(report) == deck_hash:
            return report["environment"]["remote"].get("job_id")
    except (AttributeError, IndexError, KeyError, TypeError):
        pass
    return None


def collect_recorded_job(stem, job, receipt, snapshots, corners, *, validate=complete_member):
    """Return a complete report, or None for a confirmed lost job. Never launch here."""
    if not isinstance(job, str) or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._-]*", job):
        raise ValueError("invalid batch job ID")
    request_path = snapshots / f"{stem}.request.json"
    base = ["klt", "sim", str(request_path)]
    evidence = read_artifact(receipt) if receipt else {}
    state = evidence.get("state")
    if state not in ("done", "failed", "timeout", "cancelled"):
        status = subprocess.run([*base, "--job-status", job, "--format", "json"],
                                stdout=subprocess.PIPE, text=True, check=True)
        response = json.loads(status.stdout)
        if response.get("job_id") != job:
            raise ValueError("job-status returned another job ID")
        state = response["state"]
    if state in ("cancelled", "timeout"):
        return None
    if state not in ("done", "failed"):
        raise ValueError(f"job state {state!r}; resume again after it finishes")

    parent = corners / "attach" / stem
    parent.mkdir(parents=True, exist_ok=True)
    attempt = Path(tempfile.mkdtemp(prefix=f"{job}-", dir=parent))
    artifacts = attempt / "artifacts"
    artifacts.mkdir()
    cmd = [*base, "--backend", "batch", "--attach", job, "-o", str(artifacts), "--format", "json"]
    if receipt:
        shutil.copyfile(receipt, artifacts / "batch-receipt.json")
        # klt #9725 started forwarding the set's retry count into the member
        # request. Repeat the flag only if those are the exact submitted bytes.
        # klt itself checks the copied receipt before collection.
        request = json.loads(request_path.read_text())
        request["batch"] = {**request.get("batch", {}), "capacity_retries": 3}
        canonical = json.dumps(request, sort_keys=True, separators=(",", ":")).encode()
        if hashlib.sha256(canonical).hexdigest() == evidence.get("request_sha256"):
            cmd += ["--capacity-retries", "3"]
    report = attempt / "report.json"
    with report.open("w") as out, (attempt / "stderr.log").open("w") as err:
        result = subprocess.run(cmd, stdout=out, stderr=err)
    # ngspice solver aborts can give a complete drawn report a verdict exit of 4.
    collected = read_artifact(report)
    if reported_job(collected, V.sha256(snapshots / f"{stem}.spice")) == job:
        if validate(collected, stem, snapshots):
            return report
        problems = check_model_inputs({stem: collected}, snapshots, require_fleet=True)
        if not problems and collected.get("environment", {}).get("remote", {}).get("state") in ("done", "failed"):
            print(f"resume: terminal {job} returned an incomplete {stem} grid; retained {report}", file=sys.stderr)
            return None
    raise ValueError(f"attach exited {result.returncode} without a complete report; see {attempt}")


def recover_reports(corners, snapshots, *, stems=tuple(sorted(STEMS)), validate=complete_member, existing_path=None):
    """Promote complete members and reconcile known jobs before resubmitting."""
    missing = []
    for stem in stems:
        dest = corners / f"{stem}.report.json"
        promoted = read_artifact(existing_path(corners, stem) if existing_path else dest)
        if validate(promoted, stem, snapshots):
            continue
        deck_hash = V.sha256(snapshots / f"{stem}.spice")
        paths, jobs = attempt_members(corners, stem, deck_hash)
        if job := reported_job(promoted, deck_hash):
            jobs.setdefault(job, None)
        src = None
        for path in paths:
            candidate = read_artifact(path)
            if validate(candidate, stem, snapshots):
                src = path
                break
            if job := reported_job(candidate, deck_hash):
                jobs.setdefault(job, None)
        if src is None:
            errors = []
            for job, receipt in jobs.items():
                try:
                    src = collect_recorded_job(stem, job, receipt, snapshots, corners, validate=validate)
                except (ValueError, OSError, KeyError, subprocess.CalledProcessError) as exc:
                    errors.append(f"{stem}: {job}: {exc}")
                if src:
                    break
            if not src and errors:
                raise SystemExit("resume: cannot replace a recorded job:\n" + "\n".join(errors))
        if src:
            V.copy_set_report(src, dest)
            print(f"resume: recovered {stem} from {src}", file=sys.stderr)
        else:
            missing.append(stem)
    return missing


def cmd_collect_set(a):
    def accepted(stem, path):
        return stem in STEMS and complete_member(read_artifact(path), stem, Path(a.snapshots_dir))

    for stem, rc in V.collect_batch_set(a.runner, a.envelope, a.corners_out, accepted):
        print(stem, rc)


def cmd_resume_check(a):
    snapshots = Path(a.snapshots_dir)
    expected = {f"{stem}.request.json" for stem in STEMS}
    actual = {path.name for path in snapshots.glob("*.request.json")}
    if actual != expected:
        raise SystemExit("resume: expected the nine drawn-passive requests; "
                         f"missing {sorted(expected - actual)}, unexpected {sorted(actual - expected)}")

    for stem, deck, request in campaign_inputs(source=replay_realization(snapshots)):
        request_path = snapshots / f"{stem}.request.json"
        deck_path = snapshots / f"{stem}.spice"
        actual_request = read_artifact(request_path)
        if actual_request.get("backend") == "batch":
            del actual_request["backend"]
        if actual_request != request:
            raise SystemExit(f"resume: {request_path} differs from the generated full-grid request")
        if not deck_path.is_file() or deck_path.read_text() != deck:
            raise SystemExit(f"resume: {deck_path} differs from the deck generated from the current sources")
    for stem in recover_reports(Path(a.corners_dir), snapshots):
        print(stem)


def diagnostic_summary(report: dict) -> tuple[int, int, dict, list]:
    """(corners, corners with diagnostics, corner diagnostics by code, report-level codes)."""
    corners = report.get("corners") or []
    codes = Counter()
    with_diag = 0
    for c in corners:
        ds = c.get("diagnostics") or []
        with_diag += bool(ds)
        codes.update(d.get("code") for d in ds if isinstance(d, dict))
    top = sorted({d.get("code") for d in report.get("diagnostics") or [] if isinstance(d, dict)})
    return len(corners), with_diag, dict(sorted(codes.items())), top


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
    return [k for k, v in cells.items() if column in v and not passes(v[column])]


# Figures whose margin over their limit sits near numerical resolution keep
# more digits than the rest.
SIG = {"mu_min": 9, "s11_mag_max": 9, "s22_mag_max": 9}


def _f(col, x, scale=1):
    return f"{x * scale:.{SIG.get(col, 6)}g}"


# The limit rows' worst value at the figure's display scale.
LIMIT_SCALE = {"ic1": (1e3, "mA"), "pdc": (1e3, "mW")}


def bleed_comparison(drawn: dict) -> list[str]:
    """Compare each graded cell with the measured rhigh-w0p5 variant (#739)."""
    record = "20261228-201432-48dd4a83"
    previous = {}
    with (RECORDS / f"{record}-summary.csv").open(newline="") as stream:
        for row in csv.DictReader(stream):
            if row["drawing"] == "rhigh-w0p5":
                key = V.norm_key(row["corner_label"], row["temp_c"], row["vdd_v"])
                if key in previous:
                    raise ValueError(f"{record}: duplicate rhigh-w0p5 cell {key}")
                previous[key] = float(row["s22_db_worst"]) if row["s22_db_worst"] else None
    if previous.keys() != set(GRADED):
        raise ValueError(f"{record}: expected the 27 graded rhigh-w0p5 cells")

    tolerance_db = 1e-4
    lines = ["", "## Output bleed redraw", "",
             f"At cap_typ, compare worst in-band S22 at res_typ with rhigh-w0p5 in `{record}`. "
             f"Agreement requires an absolute difference of at most {tolerance_db:g} dB.",
             "The three resistor sections vary all drawn resistors together. Each column gives "
             "the circuit result at the same HBT/MOS corner, temperature and supply.", "",
             "| Cell | Prior S22 [dB] | S22 [dB] bcs / typ / wcs | Difference [dB] | "
             "Within tolerance | I_C1 [mA] bcs / typ / wcs |", "|---|---:|---|---:|---|---|"]
    for key in GRADED:
        cells = [drawn[r, "typ"].get(key, {}) for r in ("bcs", "typ", "wcs")]
        old, new = previous[key], cells[1].get("s22_db_worst")
        delta = new - old if old is not None and new is not None else None
        old_text = "unsolved" if old is None else f"{old:.8g}"
        delta_text = "—" if delta is None else f"{delta:+.8g}"
        agrees = "—" if delta is None else ("yes" if abs(delta) <= tolerance_db else "no")
        s22 = " / ".join(f"{v['s22_db_worst']:.8g}" if "s22_db_worst" in v else "unsolved" for v in cells)
        ic1 = " / ".join(f"{v['ic1'] * 1e3:.7g}" if "ic1" in v else "unsolved" for v in cells)
        lines.append(f"| {V.cell_text(key)} | {old_text} | {s22} | {delta_text} | {agrees} | {ic1} |")
    return lines


def passive_bullet(hashes):
    pairs = "; ".join(f"`{name}` `{hashes[name][0]}`" for name in PASSIVE_FILES)
    return f"- **Passive model inputs** (sha256): {pairs};"


def job_bullets(raw):
    lines = []
    for stem, report in sorted(raw.items()):
        remote = report["environment"]["remote"]
        lines.append(f"  - `{stem}`: job `{remote['job_id']}`, {remote.get('instance_type')}, "
                     f"runner klt `{remote.get('runner_klt_version')}`, state `{remote.get('state')}`, "
                     f"status `{report['status']}`, {len(report['corners'])} corners")
    return lines


def runner_provenance(raw, hashes, pdk_path, version):
    """Describe the jobs and the PDK identity saved when the record was reserved."""
    pdk = json.loads(pdk_path.read_text())
    clients = sorted({r["environment"]["remote"].get("client_klt_version") or "unreported" for r in raw.values()})
    client_text = ", ".join(f"`{v}`" for v in clients)
    lines = [
        f"- **PDK**: `{pdk['pinned_variant']}` release `{pdk['installed_release_raw']}` "
        f"({pdk['identity_route']}); submission-host HBT/MOS hashes in `{pdk_path.name}`.",
        passive_bullet(hashes),
        f"- **Runner**: client klt {client_text} (reported by the clients); reduction on `{version}`; backend `batch`. Jobs:",
    ]
    lines.extend(job_bullets(raw))
    failures = [f"{stem}: status {report['status']}" for stem, report in sorted(raw.items()) if report["status"] != "pass"]
    if failures:
        lines.append("- **Reports whose status is not `pass`**: " + "; ".join(failures)
                     + " (cells ngspice could not solve; listed in the record).")
    lines.append("- **Timestamp**: " + datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
                 + ", Loom Builder (agent), issue #707.")
    return "\n".join(lines) + "\n"


def cmd_reduce(a):
    cdir = Path(a.corners_dir)
    rid = a.record_id
    snapshots = Path(a.snapshots_dir) if a.snapshots_dir else cdir.parent.parent / "netlist-snapshots" / cdir.name
    source = replay_realization(snapshots)
    stale = check_sources(snapshots, source)
    if stale:
        print("\n".join(stale), file=sys.stderr)
        raise SystemExit("reduce: FAILED, the design sources differ from the campaign's; no record written")
    real = json.loads(source.read_text())
    issues: list[str] = []
    raw: dict = {}
    control, control_unsolved, _ = read_variant(cdir, "control", GRADED, issues, raw)
    for key, why in sorted(control_unsolved.items(), key=str):
        issues.append(f"control: unsolved cell {key}: {why}")
    dkeys = {(proc_name(k[0], r, c),) + k[1:]: ((r, c), k) for r, c in COMBOS for k in GRADED}
    solved, failed, ok_by = read_variant(cdir, "drawn", list(dkeys), issues, raw)
    drawn = split_combos(solved)
    unsolved = {dkeys[key]: why for key, why in failed.items()}
    _, pmeas = probe_inputs(real)
    pnames = [m["name"] for m in pmeas]
    pkeys = [V.norm_key(combo_name(r, c), t, 1.8) for r, c in COMBOS for t in V.TEMPS]
    probe, probe_unsolved = read_report(cdir / "probe.report.json", pkeys, pnames, issues, raw)
    for key, why in sorted(probe_unsolved.items(), key=str):
        issues.append(f"probe: unsolved cell {key}: {why}")
    if issues:
        print("\n".join(issues[:40]), file=sys.stderr)
        raise SystemExit(f"reduce: FAILED, {len(issues)} report issue(s); no record written")
    ref = load_reference()
    n_cmp, bad, worst = compare_control(control, ref)
    probe_problems = check_probe(probe, pnames)
    # pdc / ic1 are absent from the 125 C ideal slice (it ran no op request):
    # the same-campaign control supplies the ideal value there.
    ideal = {k: {**control[k], **ref[k]} for k in GRADED}
    no_ref = sorted({col for col, _, _ in FIGURES for k in GRADED if col not in ref[k]})
    version = a.runner_version
    hashes, input_problems = model_evidence(raw, snapshots, require_fleet=bool(version))
    failures = [f"control differs from the committed reference: {V.cell_text(k)} {n}: committed {w!r}, control {g!r}"
                for k, n, w, g in bad[:20]] + probe_problems + input_problems
    if failures:
        print("\n".join(failures), file=sys.stderr)
        raise SystemExit("reduce: control replay, model-input or probe check FAILED; no record written")

    out = Path(a.records_dir)
    saved = snapshots / "provenance.md"
    provenance = a.provenance
    save_provenance = False
    if version:
        if saved.is_file() and saved.stat().st_size:
            provenance = saved.read_text()
            if [line for line in provenance.splitlines() if ": job `" in line] != job_bullets(raw):
                raise SystemExit("reduce: stored job list differs from fleet reports; no record written")
        else:
            provenance = runner_provenance(raw, hashes, out / f"{rid}.pdk-provenance.json", version)
            save_provenance = True
    recorded = [line.rstrip() for line in provenance.splitlines() if line.startswith("- **Passive model inputs**")]
    if (version or recorded) and (not set(PASSIVE_FILES) <= hashes.keys() or recorded != [passive_bullet(hashes)]):
        raise SystemExit("reduce: published passive hashes differ from fleet reports; no record written")

    def status(rc, key):
        """Per-analysis state of one drawn cell, in the reference summaries' format."""
        proc = (proc_name(key[0], *rc),) + key[1:]
        return ";".join(f"{an}={'pass' if (proc, an) in ok_by else 'unsolved'}" for an in ANALYSES)

    keycols = ["variant", "res_corner", "cap_corner", "corner_label", "temp_c", "vdd_v", "status"]
    rows = [("control_ideal_passives", "", "", k, v, "pass") for k, v in control.items()]
    rows += [("drawn_passives_derived", r, c, k, v, status((r, c), k))
             for (r, c), cells in drawn.items() for k, v in cells.items()]
    rows += [("drawn_passives_derived", rc[0], rc[1], k, {}, status(rc, k)) for (rc, k) in sorted(unsolved, key=str)
             if k not in drawn[rc]]
    cols = [x for x in next(iter(control.values()))
            if not x.startswith(("delta_mag_f", "nf290_db_f"))
            and not (len(x) > 4 and x[-4] == "f" and x[-3:].isdigit()) and not x.endswith("_hz")]

    outputs = {}

    def render_csv(name, fields, data):
        stream = io.StringIO(newline="")
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(fields)
        writer.writerows(data)
        outputs[f"{rid}-{name}.csv"] = stream.getvalue()

    render_csv("summary", keycols + cols,
          [[v, r, c, k[0], k[1], k[2], st] + [vals.get(x, "") for x in cols] for v, r, c, k, vals, st in rows])
    render_csv("compare", keycols[1:] + [x for col, _, _ in FIGURES for x in (col, f"ideal_{col}", f"d_{col}")],
          [[rc[0], rc[1], k[0], k[1], k[2], status(rc, k)]
           + [y for col, _, _ in FIGURES
              for y in ((drawn[rc][k][col], ideal[k][col], drawn[rc][k][col] - ideal[k][col]) if col in drawn[rc].get(k, {})
                        else ("", ideal[k][col], ""))]
           for rc in COMBOS for k in GRADED])
    render_csv("probe", ["res_corner", "cap_corner", "temp_c"] + pnames,
          [[r, c, t] + [probe[V.norm_key(combo_name(r, c), t, 1.8)][n] for n in pnames]
           for r, c in COMBOS for t in V.TEMPS])

    def at(rc, key, col):
        """A drawn figure, or the reason it is not there."""
        return _f(col, drawn[rc][key][col], dict((c, s) for c, _, s in FIGURES)[col]) if col in drawn[rc].get(key, {}) \
            else "not solved"

    every = {(rc, k): v for rc, cells in drawn.items() for k, v in cells.items()}
    n_cells = len(COMBOS) * len(GRADED)
    typ = drawn[("typ", "typ")]
    n_typ_full = sum(1 for k in GRADED if (("typ", "typ"), k) not in unsolved)
    n_unsolved = len(unsolved)

    md = [f"# Record {rid} -- DERIVED VARIANT: drawn PDK resistors and MIM capacitors", ""]
    md += [
        "**This is a derived variant of the matched LNA, not the committed netlist.** No figure here is",
        "evidence for `design/netlist/lna.spice`. Issue #707. No limit, spec row or design value changes.",
        "",
        f"- **DUT source**: `design/netlist/lna.spice` sha256 `{V.sha256(V.LIVE_NETLIST)}` and",
        f"  `layout/lna_core/realization.json` sha256 `{V.sha256(source)}`; every `in_scope` R and C",
        "  is its PDK device at the drawn geometry and unit count (`drawn_passives.py`).",
        "  Inductors and `Rle`/`Rlc`/`Rlb` are unchanged.",
        f"- **Substrate**: resistor `bn` -> `{substrate_tie(real)}` (the drawn `{real['physical_only']['substrate_net']}` net's tap tie).",
        "- **Benches**: variant `matched` of `lna_variant_campaign.py`: `op`, `sp_band`, `sp_stab`,",
        "  `noise` (50 Ohm ports; analysis lines in each request JSON); `r3_cmc.osdi` preloaded.",
        "- **Grid**: the 27 graded corners (typ/bcs/wcs HBT+MOS x -40/27/125 C x 1.62/1.80/1.98 V),",
        "  for all 9 combinations of resistor corner and capacitor corner (`res_*` x `cap_*`).",
        "- **Ideal-passive reference**: committed records " + ", ".join(f"`{x}`" for x in REFERENCE_IDS) + ".",
    ]
    md += [provenance.strip(), ""] if provenance else [""]

    md += ["## Control: unmodified netlist in the same campaign", "",
           f"Rule: relative difference <= {CONTROL_REL_TOL:g} (absolute floor {CONTROL_ABS_TOL:g}), the strict replay",
           "rule of `sim/lna-core-envelope`, on every column shared with the reference summaries.", "",
           f"**REPRODUCED**: {len(control)} cells, {n_cmp} values compared,",
           f"{len(bad)} outside the rule; largest relative difference {worst:.3g}.", ""]

    md += ["", "## What each report loaded, and which deck it ran", "",
           "Read from the reports' own provenance: the corner-section libraries and preloaded OSDI models the",
           "runner resolved, and the deck hash it verified. Check (control: HBT and MOS sections and the MOS",
           "OSDI models only; drawn: also `cornerRES.lib`, `cornerCAP.lib` and `r3_cmc.osdi`; probe: those three",
           f"alone; every deck hash equal to its `netlist-snapshots/{rid}/` deck): **PASS**.", "",
           "| Report | corner-section libs | OSDI preloaded | deck sha256 |", "|---|---|---|---|"]
    for stem in STEMS:
        if stem in raw:
            sha = deck_sha256(raw[stem]) or ""
            md.append(f"| `{stem}` | {', '.join(sorted(loaded_names(raw[stem], 'libs')))} | "
                      f"{', '.join(sorted(loaded_names(raw[stem], 'osdi')))} | `{sha[:16]}` |")

    md += ["", "## The corners reached the devices", "",
           "Read from the loaded models (`probe` request: each drawn device alone, 0.1 V DC, AC at 1 MHz).",
           "Check (resistors order bcs < typ < wcs on the resistor axis and ignore the capacitor axis;",
           "capacitors the converse), at -40, 27 and 125 C: **PASS**. At 27 C:", "",
           "| Device | drawn geometry | bcs | typ | wcs |", "|---|---|---|---|---|"]
    for name, entry in probe_devices(real, rc_cards(V.dut_subckt("design", None))):
        col = probe_column(name)
        is_r = device_letter(name) == "r"
        vals = [probe[V.norm_key(combo_name(x, "typ") if is_r else combo_name("typ", x), 27, 1.8)][col]
                for x in ("bcs", "typ", "wcs")]
        geom = " ".join(f"{k}={v}" for k, v in entry["params"].items())
        unit, scale = ("Ohm", 1) if is_r else ("pF", 1e12)
        md.append(f"| `{name}` | {entry['pcell']} {geom} x{entry.get('count', 1)} | "
                  + " | ".join(f"{_f('', x, scale)} {unit}" for x in vals) + " |")
    md += ["", f"Every combination and temperature is in `{rid}-probe.csv`."]

    md += ["", "## Cells ngspice did not solve", ""]
    if n_unsolved:
        md += [f"**{n_unsolved} of the {n_cells} drawn cells** have no result in at least one analysis.",
               "Each is reported as it stands: the analysis was aborted after the DC operating point failed",
               "every homotopy (`nonconvergence`, a `singular_matrix` in source stepping, `Transient op failed`).",
               "A figure from an aborted analysis is not a miss and is not counted as one; the figures of the",
               "same cell's other analyses are kept and counted. That the drawn circuit has no operating",
               "point there is not established.", ""]
    else:
        md += [f"**0 of the {n_cells} drawn cells**: every analysis returned every cell.", ""]
    if n_unsolved:
        cells = sorted({key for _, key in unsolved}, key=lambda k: (k[2], k[1], k[0]))
        combos = sorted({rc for rc, _ in unsolved})
        order = lambda x: (x[0][1][2], x[0][1][1], x[0][1][0], x[0][0])  # noqa: E731
        md += [f"It falls on {len(cells)} graded cells (VDD "
               + "/".join(f"{v:g}" for v in sorted({k[2] for k in cells})) + " V, "
               + "/".join(f"{t:g}" for t in sorted({k[1] for k in cells})) + " C, HBT+MOS "
               + "/".join(sorted({k[0] for k in cells})) + f") and on {len(combos)} of {len(COMBOS)} "
               "resistor/capacitor combinations.", "",
               "| Cell (HBT+MOS, T, VDD) | resistor/capacitor corner | analyses without a result |", "|---|---|---|"]
        md += [f"| {V.cell_text(key)} | {rc[0]}/{rc[1]} | {', '.join(an for an, _ in why)} |"
               for (rc, key), why in sorted(unsolved.items(), key=order)]
        md.append("")
    bleed = real["in_scope"]["Rbleed"]
    if bleed["pcell"] == "rhigh" and bleed["params"] == {"w": "0.5u", "l": "33.715u"}:
        md.extend(bleed_comparison(drawn))
        md.append("")
    md += ["## Device models alone: typical passives, 27 graded corners", "",
           "Change = drawn minus ideal at the same cell, over the cells where that figure was solved "
           f"({n_typ_full} of {len(GRADED)} cells solved in every analysis).", "",
           "| Figure | cells | ideal range | drawn range | change range |", "|---|---|---|---|---|"]
    for col, label, s in FIGURES:
        ks = [k for k in GRADED if col in typ.get(k, {})]
        if not ks:
            md.append(f"| {label} | 0 | unavailable | unavailable | unavailable |")
            continue
        i = [ideal[k][col] for k in ks]
        d = [typ[k][col] for k in ks]
        c = [typ[k][col] - ideal[k][col] for k in ks]
        md.append(f"| {label} | {len(ks)} | {_f(col, min(i), s)} .. {_f(col, max(i), s)} | {_f(col, min(d), s)} .. {_f(col, max(d), s)} "
                  f"| {min(c) * s:+.4g} .. {max(c) * s:+.4g} |")

    md += ["", "## Passive corners at the nominal and binding cells", "",
           "Each entry is `value (change from ideal)`. Columns are resistor/capacitor corner; the ideal",
           f"value is the committed one at that cell. Every cell is in `{rid}-compare.csv`.", ""]
    for title, key in KEY_CELLS:
        md += [f"### {title}: {V.cell_text(key)}", "",
               "| Figure | ideal | " + " | ".join(f"{r}/{c}" for r, c in COMBOS) + " |",
               "|---|---|" + "---|" * len(COMBOS)]
        for col, label, s in FIGURES:
            md.append(f"| {label} | {_f(col, ideal[key][col], s)} | " + " | ".join(
                (f"{at(rc, key, col)} ({(drawn[rc][key][col] - ideal[key][col]) * s:+.3g})" if col in drawn[rc].get(key, {})
                 else at(rc, key, col))
                for rc in COMBOS) + " |")

    md += ["", "## Limits, over all 27 cells x 9 passive combinations", "",
           "A miss is a cell outside the ratified row's limit, counted as it stands; nothing is relaxed. Each row",
           "is counted over the cells where its own figure was solved; a figure without a result is neither a",
           "pass nor a miss.", "",
           "| Row | ideal: cells missing (of 27) | drawn typ/typ: missing / measured | drawn all: missing / measured "
           f"| drawn: not measured (of {n_cells}) | worst drawn value (cell, R/C) |",
           "|---|---|---|---|---|---|"]
    for col, text, passes in LIMITS:
        # "worst" is the value nearest or furthest beyond the limit.
        pick = min if col in ("s21_db_min", "mu_min") else max
        have = [x for x in every if col in every[x]]
        have_typ = [k for k in typ if col in typ[k]]
        n_all = len(misses(every, col, passes))
        n_all_text = f"**{n_all} MISS**" if n_all else "0"
        worst_value = "unavailable"
        if have:
            where = pick(have, key=lambda x: every[x][col])
            scale, unit = LIMIT_SCALE.get(col, (1, ""))
            value = f"{_f(col, every[where][col], scale)} {unit}".strip()
            (r, c), key = where
            worst_value = f"{value} ({V.cell_text(key)}, {r}/{c})"
        md.append(f"| {text} | {len(misses(ideal, col, passes))} | {len(misses(typ, col, passes))} / {len(have_typ)} | "
                  f"{n_all_text} / {len(have)} | {n_cells - len(have)} | {worst_value} |")
    md += ["", f"typ/typ: {n_typ_full} of {len(GRADED)} cells solved in every analysis; "
           f"{len({rc for rc, _ in unsolved})} of {len(COMBOS)} combinations have a cell missing a result."]
    already = [f"`{text}` ({len(misses(ideal, col, passes))} of 27)" for col, text, passes in LIMITS
               if misses(ideal, col, passes)]
    if already:
        md += ["", "The ideal-passive reference already misses cells of " + "; ".join(already)
               + ": those rows' drawn counts are not a passive effect."]

    md += ["", "## Solver diagnostics, by report", "",
           "Corner diagnostics are ngspice's own (for example a DC operating point recovered by homotopy, or",
           "the abort of an unsolved cell); none was suppressed.", "",
           "| Report | corners | solved | with diagnostics | corner codes | report-level codes |", "|---|---|---|---|---|---|"]
    for stem in STEMS:
        if stem in raw:
            n, n_diag, codes, top = diagnostic_summary(raw[stem])
            md.append(f"| `{stem}` | {n} | {n - len(unsolved_cells(raw[stem]))} | {n_diag} | {json.dumps(codes)} | "
                      f"{', '.join(top) or 'none'} |")

    md += ["", "## Limits of this variant", "",
           "- `cap_cmim` has no substrate terminal: bottom-plate capacitance to substrate and all wiring",
           "  parasitics are **not** in this variant (extraction, #232).",
           "- Inductor geometry and tolerance are unchanged; device mismatch, IIP3 and yield are not measured.",
           "- The `r3_cmc` resistors carry tempco and their own noise; the change at -40 / 125 C includes both.",
           "- An unsolved cell is a solver outcome at ngspice's default operating-point settings, the same",
           "  settings the control solves under; the campaign did not retry it with a convergence aid.",
           f"- Ideal values for {', '.join(f'`{x}`' for x in no_ref) or '(none)'} come from the same-campaign control where a",
           "  committed slice carries no such column (the 125 C slice ran no `op` request).",
           "", f"Files: `{rid}-summary.csv`, `{rid}-compare.csv`, `{rid}-probe.csv`;",
           f"`netlist-snapshots/{rid}/`, `corners/{rid}/`.", ""]
    outputs[f"{rid}.md"] = "\n".join(md)
    out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out) as temp:
        staging = Path(temp)
        for name, contents in outputs.items():
            (staging / name).write_text(contents)
        for name in outputs:
            (staging / name).replace(out / name)
    if save_provenance:
        with tempfile.TemporaryDirectory(dir=snapshots) as temp:
            pending = Path(temp) / saved.name
            pending.write_text(provenance)
            pending.replace(saved)
    print(f"reduce: wrote {out / (rid + '.md')}")
    if n_unsolved:
        print(f"reduce: {n_unsolved} drawn cells have no result in at least one analysis (reported in the record)",
              file=sys.stderr)

def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split("\\n")[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    g = sub.add_parser("gen")
    g.add_argument("--outdir", required=True)
    g.add_argument("--smoke", action="store_true", help="nominal cell, typ/typ only (plumbing check)")
    g.add_argument("--backend")
    g.set_defaults(fn=cmd_gen)
    collect = sub.add_parser("collect-set")
    collect.add_argument("--runner", required=True)
    collect.add_argument("--snapshots-dir", required=True)
    collect.add_argument("--corners-out", required=True)
    collect.add_argument("--envelope", required=True)
    collect.set_defaults(fn=cmd_collect_set)
    resume = sub.add_parser("resume-check")
    resume.add_argument("--snapshots-dir", required=True)
    resume.add_argument("--corners-dir", required=True)
    resume.set_defaults(fn=cmd_resume_check)
    r = sub.add_parser("reduce")
    r.add_argument("--corners-dir", required=True)
    r.add_argument("--records-dir", required=True)
    r.add_argument("--record-id", required=True)
    r.add_argument("--snapshots-dir", help="the campaign's netlist-snapshots/<record-id> (default: the corners dir's sibling)")
    r.add_argument("--runner-version", help="publish with the campaign PDK identity and job provenance")
    r.add_argument("--provenance", default="", help="markdown bullets appended to the record header")
    r.set_defaults(fn=cmd_reduce)
    a = p.parse_args(argv)
    a.fn(a)

if __name__ == "__main__":
    main()
