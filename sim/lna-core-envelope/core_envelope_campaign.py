#!/usr/bin/env python3
"""Emitter-array / cascode-split campaign generator (issue #58, milestone A).

OFFLINE ONLY. This module writes `klt sim` request files, bench netlists and a
provenance manifest. It never launches a simulation and never reads a
measured result as evidence; the reducer (reduce_core_envelope_campaign.py)
and the runner (run_core_envelope_campaign.sh) are the other two parts.

What it generates (all sets under netlist-snapshots/<record-id>/):

  gate      5 single-cell requests (typ / 27 C / 1.80 V): one per analysis kind
            for the larger-array variant on the ideal-passive basis, plus one
            sp_band request on the lc_em basis (its relative `.include` of the EM
            inductor model must be staged by the batch runner). This is the
            "one-cell gate": a live nominal probe that must succeed on the
            actual client / runner / PDK before the campaign is launched. It
            validates plumbing only, never the 45-cell specification.
  campaign  * grid: 2 sizing variants x 5 loss bases x 45 cells (5 process
              labels x 3 temperatures x 3 supplies) x 4 analyses
              (op, sp_band, sp_stab, noise);
            * split: 2 sizing variants x 7 divider points x the 3 named hot
              cells x 3 analyses (op, sp_band, noise), ideal-passive basis.
  control   4 requests: the campaign's own `grid__s_ctrl_a8__ideal` case
            (the committed core, ideal passives, all 45 cells, the 4 grid
            analyses), byte for byte. The control replay alone, so the
            committed-reference check can be re-run for 4 requests instead
            of 82. Never published: a control-only set is not campaign
            evidence.
  control-tight   4 requests: the control core's `op`, all 45 cells, solved
            once per linear solver (SPARSE 1.3, KLU) at each of two
            tolerances (reltol 1e-8 and 1e-6) instead of ngspice's default
            1e-3. A convergence probe, read by attribute_control_drift.py: it
            says where the converged operating point of each cell is, so a
            control-replay difference can be read against it. A cell where a
            solver does not converge is the probe's finding, not a failed
            request. Diagnostic only; never reduced as a case, never published.

Sizing variants (device targeting verified against run_core_envelope.sh's
variant table, and re-checked by a test that parses that table):

  s_ctrl_a8   the committed netlist, byte-identical device lines (control).
  s_fixi_a80  RF cascode pair only: XQ1 and XQ2 get `Nx=10 m=8`; island mirror
              XMis gets w=51.2u. The bias-core HBTs (XQb Nx=8, XQa, XQ3, XQc)
              are NOT touched -- a blanket `Nx=8` substitution would hit XQb.

Loss bases (each stated separately, never combined with another):

  ideal     as committed (ideal Le, Lc)
  lc_em     Lc = EM-extracted 5-turn model (sim/models/sg13g2_inductor_em.spice),
            Le ideal
  le_q20/10/5   Le in series with R giving Q = wL/R at 2.44175 GHz; Lc ideal.
            This is a resistance BRACKET, used because a validated extracted
            Le is unavailable (#56). It does not solve runner compatibility.

Divider sweep: R2a + R2b is held at the committed 12 kOhm; R2a = 1000 - 250 k,
k = -3..+3 (k > 0 raises vb2). Holding the sum constant keeps the divider's
resistive loading of the Q2 base the same order across points; V_CE1 / V_CE2 are
nonetheless MEASURED (op analysis) and classified, never inferred from the ratio.

Idempotence / immutability: `gen` refuses to write into an existing record
directory (evidence and its request set are append-only).
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import math
import os
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SIM_DIR = HERE.parent
REPO = SIM_DIR.parent

# --- reuse (not copy) the established characterization helpers ---------------
_LVC_PATH = SIM_DIR / "lna-characterization" / "lna_variant_campaign.py"
_spec = importlib.util.spec_from_file_location("lna_variant_campaign", _LVC_PATH)
LVC = importlib.util.module_from_spec(_spec)
sys.path.insert(0, str(_LVC_PATH.parent))
_spec.loader.exec_module(LVC)

DESIGN_NETLIST = LVC.DESIGN_NETLIST  # the frozen pre-match core, not the live design/ netlist
DUT_LABEL = DESIGN_NETLIST.relative_to(LVC.REPO).as_posix()
EM_MODEL = LVC.EM_MODEL
LABELS = LVC.LABELS
TEMPS, VDDS = LVC.TEMPS, LVC.VDDS
NOMINAL = LVC.NOMINAL
RUN_SCRIPT = HERE / "run_core_envelope.sh"
PDK_JSON = SIM_DIR / "pdk.json"

RECORD_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
SCHEMA = "core-envelope-campaign/1"

# --- sizing variants ---------------------------------------------------------
# id -> dict(nx, m, xmis_w_um). None => leave the committed text verbatim.
SIZING = {
    "s_ctrl_a8": {"nx": None, "m": None, "xmis_w_um": None,
                  "desc": "committed core (control): Nx=8, XMis w=512u, no edit"},
    "s_fixi_a80": {"nx": 10, "m": 8, "xmis_w_um": "51.2",
                   "desc": "larger emitter array: RF cascode pair Nx=10 m=8, XMis w=51.2u"},
}
RUN_SCRIPT_ROWS = {  # the run_core_envelope.sh VARIANTS rows these must equal
    "s_ctrl_a8": "s_ctrl_a8|1stage|8|1|-|-|512|",
    "s_fixi_a80": "s_fixi_a80|1stage|10|8|-|-|51.2|",
}
# Committed device lines, matched whole-line and exactly once.
Q_LINES = {
    "XQ2": "XQ2 outn vb2 casc vss npn13G2 Nx=8",
    "XQ1": "XQ1 casc b1 e1 vss npn13G2 Nx=8",
}
XMIS_LINE = "XMis bref gsvo vdd vdd sg13_hv_pmos w=512u l=1u ng=1 m=1"
R2A_LINE = "R2a vdd vb2 1k m=1"
R2B_LINE = "R2b vb2 vss 11k m=1"
# Lines of the committed netlist a sizing variant must leave alone (bias core).
BIAS_HBT_PREFIXES = ("XQb ", "XQa ", "XQ3 ", "XQc ")

# --- loss bases --------------------------------------------------------------
LOSS_CASES = {  # id -> (Lc model, Le Q or None, description)
    "ideal": ("ideal", None, "ideal Le and Lc (as committed)"),
    "lc_em": ("em", None, "Lc = EM-extracted 5-turn model; Le ideal"),
    "le_q20": ("ideal", 20, "Le + series R, Q=20 at 2.44175 GHz (bracket); Lc ideal"),
    "le_q10": ("ideal", 10, "Le + series R, Q=10 at 2.44175 GHz (bracket); Lc ideal"),
    "le_q5": ("ideal", 5, "Le + series R, Q=5 at 2.44175 GHz (bracket); Lc ideal"),
}

# --- divider sweep -----------------------------------------------------------
R2_SUM_OHM = 12000
R2A_BASE_OHM = 1000
R2_STEP_OHM = 250
SPLIT_K = [-3, -2, -1, 0, 1, 2, 3]
HOT_CELLS = [("wcs", 125, 1.62), ("typ", 125, 1.80), ("bcs", 125, 1.98)]

# --- analyses ----------------------------------------------------------------
GRID_ANALYSES = ["op", "sp_band", "sp_stab", "noise"]
SPLIT_ANALYSES = ["op", "sp_band", "noise"]
GATE_ANALYSES = ["op", "sp_band", "sp_stab", "noise"]
GATE_EM_ANALYSES = ["sp_band"]   # one lc_em request: validates EM-model include staging

OP_MEASUREMENTS = [
    # name, expr, unit.  Instance Xa is the DUT in every op netlist.
    ("ic1", "@q.xa.xq1.qnpn13g2[ic]", "A"),
    ("ic2", "@q.xa.xq2.qnpn13g2[ic]", "A"),
    ("ib1", "@q.xa.xq1.qnpn13g2[ib]", "A"),
    ("ib2", "@q.xa.xq2.qnpn13g2[ib]", "A"),
    ("vb2", "v(xa.vb2)", "V"),
    ("vce1", "v(xa.casc) - v(xa.e1)", "V"),
    ("vce2", "v(xa.outn) - v(xa.casc)", "V"),
    ("vbe1", "v(xa.b1) - v(xa.e1)", "V"),
    ("vbe2", "v(xa.vb2) - v(xa.casc)", "V"),
    ("vbc1", "v(xa.b1) - v(xa.casc)", "V"),
    ("vbc2", "v(xa.vb2) - v(xa.outn)", "V"),
    ("idd", "-i(vdd)", "A"),
    ("pdc", "v(vdd)*(-i(vdd))", "W"),
]
F_MID = LVC.F_MID
# Extra sp_band observables the campaign needs beyond lna_variant_campaign's list
# (kept here so the shared module is not modified).
SP_BAND_EXTRA = [
    # NFmin at the band bottom (replay column of the committed reference) and worst.
    ("nfmin_sp_db_lo", "real(NFmin[0])", "dB"),
    ("nfmin_sp_db_worst", "vecmax(real(NFmin))", "dB"),
    # Input capacitance proxy Im(Y11)/w at the band centre, from the S-parameters
    # (50 Ohm reference), in fF.
    ("cin_ff_mid",
     "1e15*imag(((1-s_1_1)*(1+s_2_2)+s_1_2*s_2_1)/((1+s_1_1)*(1+s_2_2)-s_1_2*s_2_1))"
     f"[{LVC.MID}]/(50*{2 * math.pi * F_MID:.10g})", "fF"),
]


sha256_file = LVC.sha256


# =============================================================================
# DUT text
# =============================================================================

def _replace_line_once(body: str, old: str, new: str) -> str:
    lines = body.split("\n")
    hits = [i for i, ln in enumerate(lines) if ln == old]
    if len(hits) != 1:
        raise SystemExit(f"design netlist no longer carries the exact line {old!r} once "
                         f"(found {len(hits)}); refusing to guess a variant edit")
    lines[hits[0]] = new
    return "\n".join(lines)


def divider_ohms(k: int) -> tuple[int, int]:
    r2a = R2A_BASE_OHM - R2_STEP_OHM * k
    return r2a, R2_SUM_OHM - r2a


def divider_label(k: int) -> str:
    return "d0" if k == 0 else (f"dp{k}" if k > 0 else f"dm{-k}")


def dut_text(sizing: str, loss: str, divider_k: int = 0) -> str:
    """The committed subckt with exactly the named edits: loss (from the shared
    #56 helper), sizing (XQ1, XQ2, XMis only) and divider (R2a, R2b only)."""
    if sizing not in SIZING:
        raise SystemExit(f"unknown sizing variant {sizing!r}")
    if loss not in LOSS_CASES:
        raise SystemExit(f"unknown loss case {loss!r}")
    if divider_k not in SPLIT_K:
        raise SystemExit(f"unknown divider point {divider_k!r}")
    lc, le_q, _ = LOSS_CASES[loss]
    body = LVC.dut_subckt(lc, le_q)
    s = SIZING[sizing]
    if s["nx"] is not None:
        for ref, old in Q_LINES.items():
            body = _replace_line_once(
                body, old,
                f"* VARIANT EDIT (sizing {sizing}): was '{old}'\n"
                f"{old.rsplit(' Nx=', 1)[0]} Nx={s['nx']} m={s['m']}")
        body = _replace_line_once(
            body, XMIS_LINE,
            f"* VARIANT EDIT (sizing {sizing}): was '{XMIS_LINE}'\n"
            + XMIS_LINE.replace("w=512u", f"w={s['xmis_w_um']}u"))
    if divider_k != 0:
        r2a, r2b = divider_ohms(divider_k)
        body = _replace_line_once(
            body, R2A_LINE,
            f"* VARIANT EDIT (divider {divider_label(divider_k)}): was '{R2A_LINE}'\n"
            f"R2a vdd vb2 {r2a} m=1")
        body = _replace_line_once(
            body, R2B_LINE,
            f"* VARIANT EDIT (divider {divider_label(divider_k)}): was '{R2B_LINE}'\n"
            f"R2b vb2 vss {r2b} m=1")
    return body


def netlist(case: dict, analysis: str, rel_model: str) -> str:
    lc, le_q, ldesc = LOSS_CASES[case["loss"]]
    sz = SIZING[case["sizing"]]
    div = ("committed R2a/R2b = 1k/11k" if case["divider_k"] == 0 else
           "R2a/R2b = %d/%d Ohm (%s)" % (*divider_ohms(case["divider_k"]), divider_label(case["divider_k"])))
    head = (
        f"* sg13g2-lna core-envelope campaign bench (issue #58): case={case['id']} analysis={analysis}\n"
        "* Generated by sim/lna-core-envelope/core_envelope_campaign.py (gen) -- do not edit.\n"
        f"* Sizing: {case['sizing']} -- {sz['desc']}\n"
        f"* Loss basis: {case['loss']} -- {ldesc}\n"
        f"* Divider: {div}\n"
        f"* DUT: {DUT_LABEL} (frozen pre-match) sha256 {sha256_file(DESIGN_NETLIST)}, inlined verbatim\n"
        "*   except the edits marked 'VARIANT EDIT'. design/ is not modified.\n"
        "* Port convention: 50 Ohm at both ports; VDD per corner via klt sim `alter vdd`.\n"
        "* op: DC operating point only. sp_band/sp_stab: sp with portnum/z0 sources.\n"
        "*   noise: 50 Ohm Thevenin source, noiseless Rs/RL, NF re-referenced to T0 = 290 K.\n"
        "* Analysis, corners, model sections: see the sibling <case>__<analysis>.request.json.\n"
        "* Bench definitions in full: sim/lna-core-envelope/README.md.\n"
    )
    parts = [head, ".options gmin=1e-10 tnom=27\n"]
    if case["kind"] == "probe":
        opt = probe_options(case["solver"], case["level"])
        parts.insert(1, f"* Convergence probe (diagnostic): solver {case['solver']}, reltol "
                        f"{case['level']}; everything else is the control replay's netlist.\n")
        parts.append(opt + "\n")
    if lc == "em":
        parts.append(f'.include "{rel_model}"\n')
    parts.append(dut_text(case["sizing"], case["loss"], case["divider_k"]))
    parts.append("\nVdd vdd 0 dc 1.8\n")
    if analysis == "noise":
        parts.append("Vin vin 0 dc 0 ac 1\nRs vin nfin 50 noisy=0\nRL nfout 0 50 noisy=0\n"
                     "Xb vdd 0 nfin nfout lna\n")
    else:  # op, sp_band, sp_stab share the sp-style two-port bench
        parts.append("Vp1 pin 0 dc 0 ac 1 portnum 1 z0 50\nVp2 pout 0 dc 0 ac 0 portnum 2 z0 50\n"
                     "Xa vdd 0 pin pout lna\n")
    return "".join(parts)


# =============================================================================
# Cases
# =============================================================================

def grid_cells():
    return [LVC.norm_key(lab, t, v) for lab in LABELS for t in TEMPS for v in VDDS]


def hot_cells():
    return [LVC.norm_key(*c) for c in HOT_CELLS]


def case_stem(case_id: str, analysis: str) -> str:
    return f"{case_id}__{analysis}"


def make_case(kind, sizing, loss, divider_k=0, cells=None, analyses=None, solver=None, level=None):
    if kind == "grid":
        cid = f"grid__{sizing}__{loss}"
    elif kind == "split":
        cid = f"split__{sizing}__{divider_label(divider_k)}"
    elif kind == "probe":
        cid = f"probe__{sizing}__{loss}__{solver}_r{level}"
    else:
        cid = f"gate__{sizing}__{loss}"
    return {"id": cid, "kind": kind, "sizing": sizing, "loss": loss, "divider_k": divider_k,
            "cells": cells, "analyses": analyses, "solver": solver, "level": level}


def campaign_cases():
    cases = []
    for sizing in SIZING:
        for loss in LOSS_CASES:
            cases.append(make_case("grid", sizing, loss, 0, grid_cells(), GRID_ANALYSES))
    for sizing in SIZING:
        for k in SPLIT_K:
            cases.append(make_case("split", sizing, "ideal", k, hot_cells(), SPLIT_ANALYSES))
    return cases


def gate_cases():
    nom = [LVC.norm_key(*NOMINAL)]
    return [make_case("gate", "s_fixi_a80", "ideal", 0, nom, GATE_ANALYSES),
            # One lc_em request: its netlist carries a relative `.include` of the EM
            # inductor model, so the gate proves the batch runner stages that file
            # before the 82-request campaign depends on it.
            make_case("gate", "s_fixi_a80", "lc_em", 0, nom, GATE_EM_ANALYSES)]


def control_cases():
    """The control replay set: the campaign's `grid__s_ctrl_a8__ideal` case and
    nothing else. Same case id, cells, analyses, netlist text and request fields
    as in the campaign set, so its reports reduce through the same reducer and
    the same control replay; a result here says nothing about the larger array."""
    return [make_case("grid", "s_ctrl_a8", "ideal", 0, grid_cells(), GRID_ANALYSES)]


# --- op-convergence probe ------------------------------------------------------
# The committed reference and every request above solve the DC operating point
# at ngspice's default tolerances (reltol 1e-3), so each deck's op is converged
# only to about the 1e-4 the Newton loop stops at. The probe re-solves the
# control core's op at tolerances that remove that residual, once per linear
# solver: two solvers agreeing at a level is what makes that level's value the
# converged point rather than one more place the iteration stopped.
# Two levels, because the tightest one does not converge everywhere: on the
# fleet (2026-12-07) reltol 1e-8 failed at 7 of the 45 cells for at least one
# solver (KLU at bcs/125 C/1.62 V and wcs/-40 C/1.62 and 1.80 V; SPARSE 1.3 at
# -40 C on the low rails for typ, sf, fs and wcs). Every cell therefore also
# gets the 1e-6 solve.
# `op` only: under `.option klu` ngspice-47's `sp` NFmin is not the SPARSE 1.3
# value for the same deck and cell (observed 1.27 vs 2.47 dB at sf/125 C/1.80 V,
# S-parameters agreeing), so nothing from a `sp` analysis is probed here.
PROBE_ANALYSES = ["op"]
PROBE_LEVELS = {  # tightest first
    "1e-8": ".options reltol=1e-8 vntol=1e-11 abstol=1e-18",
    "1e-6": ".options reltol=1e-6 vntol=1e-9 abstol=1e-15",
}
PROBE_SOLVERS = ("sparse", "klu")


def probe_options(solver: str, level: str) -> str:
    if solver not in PROBE_SOLVERS or level not in PROBE_LEVELS:
        raise SystemExit(f"unknown probe solver/level {solver!r}/{level!r}")
    return (".option klu\n" if solver == "klu" else "") + PROBE_LEVELS[level]


def control_tight_cases():
    """The convergence probe: the control core's `op` over the 45-cell box, one
    case per (linear solver, tolerance level). Everything but the solver and
    the tolerance lines is the control replay's own netlist text."""
    return [make_case("probe", "s_ctrl_a8", "ideal", 0, grid_cells(), PROBE_ANALYSES,
                      solver=solver, level=level)
            for level in PROBE_LEVELS for solver in PROBE_SOLVERS]


SETS = {"gate": gate_cases, "control": control_cases, "campaign": campaign_cases,
        "control-tight": control_tight_cases}


# =============================================================================
# Requests
# =============================================================================

def measurements(analysis: str):
    if analysis == "op":
        return [{"name": n, "expr": e, "unit": u} for n, e, u in OP_MEASUREMENTS]
    # stab_trace=False: the committed control replay (control-20261207-070842)
    # was collected with the 11-measurement sp_stab list, before issue #679
    # retained |Delta| at every point; this campaign keeps that list.
    m = LVC.measurements(analysis, stab_trace=False)
    if analysis == "sp_band":
        m = m + [{"name": n, "expr": e, "unit": u} for n, e, u in SP_BAND_EXTRA]
    return m


def measurement_names(analysis: str):
    return [m["name"] for m in measurements(analysis)]


def request(case: dict, analysis: str, netlist_name: str, backend: str | None) -> dict:
    return LVC.corner_request(netlist_name, LVC.analysis_card(analysis), measurements(analysis),
                              cells=case["cells"], backend=backend)


def expand_request_cells(req: dict):
    """Re-derive the (label, temp, vdd) cells a request will simulate, with klt's
    own odometer semantics (process x supply x temperature minus `exclude`)."""
    cs = req["corners"]
    out = []
    for p in cs["process"]:
        lab = p["name"] if isinstance(p, dict) else p
        for v in cs["supply_v"]["vdd"]:
            for t in cs["temperature_c"]:
                if any(e.get("process") == lab and e["supply_v"]["vdd"] == v
                       and e["temperature_c"] == t for e in req.get("exclude", [])):
                    continue
                out.append(LVC.norm_key(lab, t, v))
    return out


# =============================================================================
# gen
# =============================================================================

def generate(record_id: str, which: str, root: Path | None = None, backend: str | None = None,
             git_sha: str = "unknown") -> Path:
    if not RECORD_ID_RE.match(record_id):
        raise SystemExit(f"invalid record id {record_id!r} (letters, digits, . _ - only)")
    if which not in SETS:
        raise SystemExit("set must be 'gate', 'control', 'control-tight' or 'campaign'")
    root = Path(root) if root else HERE
    out = root / "netlist-snapshots" / record_id
    if out.exists():
        raise SystemExit(f"{out} already exists: request snapshots are append-only; mint a new record id")
    cases = SETS[which]()
    out.mkdir(parents=True)
    rel_model = os.path.relpath(EM_MODEL, out)
    reqs = []
    for case in cases:
        for an in case["analyses"]:
            stem = case_stem(case["id"], an)
            nl = out / f"{stem}.spice"
            nl.write_text(netlist(case, an, rel_model))
            rq = request(case, an, nl.name, backend)
            rq_path = out / f"{stem}.request.json"
            rq_path.write_text(json.dumps(rq, indent=2) + "\n")
            reqs.append({
                "stem": stem, "case": case["id"], "kind": case["kind"], "sizing": case["sizing"],
                "loss": case["loss"], "divider_k": case["divider_k"],
                "divider_ohm": list(divider_ohms(case["divider_k"])),
                "solver": case["solver"], "probe_level": case["level"],
                "analysis": an, "netlist": nl.name, "netlist_sha256": sha256_file(nl),
                "request": rq_path.name, "request_sha256": sha256_file(rq_path),
                "expected_cells": [list(c) for c in case["cells"]],
                "expected_measurements": measurement_names(an),
            })
    pdk = json.loads(PDK_JSON.read_text())
    manifest = {
        "schema": SCHEMA, "record_id": record_id, "set": which,
        "status": "request-set-not-run",
        "note": "Generated requests only. Contains no measured result; a record of results exists "
                "only once reports are collected under corners/<record-id>/ and reduced.",
        "issue": 58, "git_sha": git_sha,
        "design_netlist_sha256": sha256_file(DESIGN_NETLIST),
        "em_model_sha256": sha256_file(EM_MODEL),
        "generator_sha256": sha256_file(Path(__file__)),
        "pdk_pin": pdk.get("release_tag"),
        "min_klt_version": pdk["klt_variant_campaign"]["min_version"],
        "backend_field": backend or None,
        "grid": {"labels": LABELS, "temps_c": TEMPS, "vdds_v": VDDS, "n_cells": len(grid_cells())},
        "hot_cells": [list(c) for c in hot_cells()],
        "sizing": {k: {kk: v for kk, v in s.items()} for k, s in SIZING.items()},
        "loss_cases": {k: {"lc": v[0], "le_q": v[1], "desc": v[2]} for k, v in LOSS_CASES.items()},
        "divider": {"sum_ohm": R2_SUM_OHM, "r2a_base_ohm": R2A_BASE_OHM, "step_ohm": R2_STEP_OHM,
                    "points": {divider_label(k): list(divider_ohms(k)) for k in SPLIT_K}},
        "requests": reqs,
    }
    (out / "campaign-manifest.json").write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n")
    return out


def load_manifest(snapshot_dir: Path) -> dict:
    m = json.loads((Path(snapshot_dir) / "campaign-manifest.json").read_text())
    if m.get("schema") != SCHEMA:
        raise SystemExit(f"unsupported manifest schema {m.get('schema')!r}")
    return m


def verify_snapshot(snapshot_dir: Path) -> list[str]:
    """Problems with an on-disk request set (hash drift, cell drift). Empty = ok."""
    snapshot_dir = Path(snapshot_dir)
    m = load_manifest(snapshot_dir)
    problems = []
    for r in m["requests"]:
        for key, fname in (("request_sha256", r["request"]), ("netlist_sha256", r["netlist"])):
            p = snapshot_dir / fname
            if not p.is_file():
                problems.append(f"missing {fname}")
            elif sha256_file(p) != r[key]:
                problems.append(f"{fname} sha256 differs from the manifest (edited after generation)")
        p = snapshot_dir / r["request"]
        if p.is_file():
            got = sorted(expand_request_cells(json.loads(p.read_text())))
            want = sorted(LVC.norm_key(*c) for c in r["expected_cells"])
            if got != want:
                problems.append(f"{r['request']} expands to {len(got)} cells != manifest {len(want)}")
    return problems


# =============================================================================
# gate verification (reads reports; writes a verdict, not evidence)
# =============================================================================

# A probe request exits non-zero when a corner did not converge. That is a
# finding only when the report itself shows the solver failing at the corner;
# a missing report, a runner/client mismatch, a fleet job error or an errored
# corner with no solver diagnostic is an infrastructure failure.
SOLVER_DIAG_CODES = frozenset(("nonconvergence", "singular_matrix", "timestep_too_small"))


def validate_probe_report(path: str | Path, expected_cells, client_version: str | None,
                          expected_netlist_sha256: str, *, nonzero_exit: bool) -> tuple[set, str]:
    """Return the solver-failed cells and any reason the report cannot explain the exit."""
    env = load_report_envelope(path, expected_netlist_sha256=expected_netlist_sha256)
    if env["error"]:
        return set(), f"{env['error']}: {env['detail'] or Path(path).name}"
    if env["malformed"] or not env["corners"]:
        return set(), "report has no usable corners list"
    remote = env["remote"]
    if not remote:
        return set(), "report carries no environment.remote (the job did not reach the fleet)"
    if remote.get("runner_compatibility") not in (None, "match"):
        return set(), f"runner_compatibility is {remote.get('runner_compatibility')!r}"
    if client_version is not None and not versions_match(remote.get("runner_klt_version"), client_version):
        return set(), f"runner klt {remote.get('runner_klt_version')!r} != client klt {client_version}"
    if env["corner_count"] not in (None, len(expected_cells)):
        return set(), f"corner_count {env['corner_count']} != {len(expected_cells)} requested cells"
    expected = set(expected_cells)
    seen = set()
    cells, other = set(), []
    for c in env["corners"]:
        if not isinstance(c, dict):
            return set(), "a corner is not an object"
        try:
            key = LVC.norm_key(*LVC.corner_key(c))
            if key not in expected or key in seen:
                return set(), f"unexpected or duplicate corner {key}"
            seen.add(key)
        except (TypeError, ValueError) as exc:
            return set(), f"malformed corner: {exc}"
        if LVC.cell_status_ok(c)[0]:
            continue
        diags = [d for d in (c.get("diagnostics") or []) if isinstance(d, dict)]
        solver = [d for d in diags if d.get("severity") == "error" and d.get("code") in SOLVER_DIAG_CODES]
        if not solver or c.get("engine_killed_by_signal") or any(
                str(d.get("code", "")).startswith("batch_") for d in diags):
            other.append(str(c.get("corner_id")))
            continue
        cells.add(LVC.cell_text(key))
    if seen != expected:
        return set(), f"missing {len(expected - seen)} requested corner(s)"
    if other:
        return set(), f"non-passing corner(s) without a solver convergence diagnostic: {', '.join(other)}"
    if nonzero_exit and not cells:
        return set(), "non-zero exit but every corner passed"
    if cells and not nonzero_exit:
        return set(), "zero exit with non-passing corners"
    return cells, ""


GATE_SCHEMA = "core-envelope-gate/2"


def report_identity_problem(environment: dict, remote: dict, expected_netlist_sha256: str) -> str:
    digest = environment.get("netlist_sha256")
    if digest != expected_netlist_sha256:
        return f"environment.netlist_sha256 {digest!r} differs from the requested netlist {expected_netlist_sha256}"
    worker = remote.get("worker_environment", {})
    if not isinstance(worker, dict):
        return "worker_environment is not an object"
    comparison = worker.get("pdk_stamp_comparison", {})
    if not isinstance(comparison, dict):
        return "pdk_stamp_comparison is not an object"
    if comparison.get("status") == "mismatch":
        return "pdk_stamp_comparison reports a mismatch between the staged PDK and worker"
    return ""


def load_report_envelope(path: str | Path, *, expected_netlist_sha256: str | None = None) -> dict:
    """Read the envelope of one `klt sim` report: the parts every report consumer
    must judge the same way, whoever reads it. verify_gate() and the reducer's
    read_requests() both delegate here so their defensive checks cannot drift
    apart. Never raises on a bad file. Keys:

      error      None | "no_report" | "unreadable_report" | "malformed_report" | "invalid_report_identity"
      detail     the reason for the error, or ""
      synthetic  True unless `synthetic_fixture` is absent or False
      environment  report environment, or {} when absent or not a dict
      remote     environment.remote, or {} when absent or not a dict
      malformed  "" | "environment" | "remote" -- present but not a dict
      job        job_id / instance_type / runner_klt_version / state from remote
      corners    the `corners` list, or None when it is not a list
    """
    env = {"error": None, "detail": "", "synthetic": False, "environment": {}, "remote": {},
           "malformed": "", "job": {}, "corners": None, "corner_count": None}
    p = Path(path)
    if not p.is_file():
        env["error"] = "no_report"
        return env
    try:
        doc = json.loads(p.read_text())
    except Exception as e:  # noqa: BLE001
        env.update(error="unreadable_report", detail=str(e))
        return env
    if not isinstance(doc, dict):
        env.update(error="malformed_report", detail=f"top level is {type(doc).__name__}")
        return env
    # Anything other than an absent/false flag is treated as synthetic.
    env["synthetic"] = doc.get("synthetic_fixture") not in (None, False)
    environment = doc.get("environment", {})
    if not isinstance(environment, dict):
        env["malformed"] = "environment"
        environment = {}
    env["environment"] = environment
    remote = environment.get("remote", {})
    if not isinstance(remote, dict):
        env["malformed"] = "remote"
        remote = {}
    env["remote"] = remote
    if expected_netlist_sha256 is not None:
        why = report_identity_problem(environment, remote, expected_netlist_sha256)
        if why:
            env.update(error="invalid_report_identity", detail=why)
            return env
    env["job"] = {k: remote.get(k) for k in ("job_id", "instance_type", "runner_klt_version", "state")}
    corners = doc.get("corners")
    env["corners"] = corners if isinstance(corners, list) else None
    env["corner_count"] = doc.get("corner_count")
    return env


def verify_gate(snapshot_dir: Path, corners_dir: Path, client_version: str) -> dict:
    """Judge the one-cell gate. Returns a verdict dict with `pass`, `problems` and
    `provenance` ('live' | 'synthetic' | 'mixed' | 'unknown'). A pass establishes
    plumbing only; only provenance 'live' may authorize a campaign."""
    m = load_manifest(snapshot_dir)
    problems, jobs, prov = [], {}, set()
    if m["set"] != "gate":
        problems.append(f"manifest set is {m['set']!r}, not 'gate'")
    for r in m["requests"]:
        env = load_report_envelope(Path(corners_dir) / f"{r['stem']}.report.json")
        if env["error"]:
            what = {"no_report": "no report", "unreadable_report": "unreadable report",
                    "malformed_report": "malformed report"}[env["error"]]
            problems.append(f"{r['stem']}: {what}" + (f" ({env['detail']})" if env["detail"] else ""))
            continue
        prov.add("synthetic" if env["synthetic"] else "live")
        remote = env["remote"]
        if not remote.get("job_id"):
            problems.append(f"{r['stem']}: no environment.remote.job_id (not a batch run)")
        rv = remote.get("runner_klt_version")
        if not rv:
            problems.append(f"{r['stem']}: runner_klt_version not reported")
        elif not versions_match(rv, client_version):
            problems.append(f"{r['stem']}: runner klt {rv} != client klt {client_version}")
        if remote.get("state") not in (None, "done"):
            problems.append(f"{r['stem']}: remote state {remote.get('state')!r}")
        want = sorted(LVC.norm_key(*c) for c in r["expected_cells"])
        if len(want) != 1:
            problems.append(f"{r['stem']}: manifest expects {len(want)} cells, gate needs exactly 1")
            continue
        corners = env["corners"]
        if corners is None:
            problems.append(f"{r['stem']}: 'corners' is not a list")
            continue

        def emit(kind, cell=None, measurement=None, detail=""):
            parts = [f"{r['stem']}: {kind}",
                     f"cell={LVC.cell_text(cell) if isinstance(cell, tuple) else cell}"]
            if measurement:
                parts.append(f"measurement={measurement}")
            if detail:
                parts.append(detail)
            problems.append(" ".join(parts))

        LVC.validate_report_cells(corners, want, r["expected_measurements"], emit)
        jobs[r["stem"]] = env["job"]
        jobs[r["stem"]].update({k: v for k, v in remote.items() if "image" in k.lower()})
    provenance = (next(iter(prov)) if len(prov) == 1 else "mixed" if prov else "unknown")
    return {
        "schema": GATE_SCHEMA, "gate_record_id": m["record_id"],
        "client_klt_version": client_version, "pdk_pin": m["pdk_pin"],
        "provenance": provenance,
        "pass": not problems, "problems": problems, "jobs": jobs,
        "scope": "plumbing only: one nominal cell per analysis; says nothing about the 45-cell "
                 "specification or NF performance",
    }


def authorizes_campaign(verdict, client_version: str) -> str:
    """Production campaign-authorization predicate. Returns '' if the verdict
    authorizes a campaign, else a reason. Legacy (/1) verdicts, synthetic or
    mixed provenance, and client-version drift all refuse."""
    if not isinstance(verdict, dict) or verdict.get("schema") != GATE_SCHEMA:
        got = verdict.get("schema") if isinstance(verdict, dict) else None
        return f"gate verdict schema is {got!r}, need {GATE_SCHEMA}; rerun the gate"
    if verdict.get("pass") is not True:
        return f"gate verdict is not a passing {GATE_SCHEMA} document"
    if verdict.get("provenance") != "live":
        return f"gate verdict provenance is {verdict.get('provenance')!r}, not 'live'"
    if verdict.get("client_klt_version") != client_version:
        return (f"gate verdict was produced by client {verdict.get('client_klt_version')!r}, "
                f"current client is {client_version!r}; rerun the gate")
    return ""


def _semver(s):
    if not isinstance(s, str):
        return None
    mt = re.search(r"(\d+)\.(\d+)\.(\d+)", s)
    return tuple(int(x) for x in mt.groups()) if mt else None


def versions_match(runner_version, client_version) -> bool:
    """True only when BOTH sides carry a parseable x.y.z and they are equal: a
    non-string or unparseable version on either side is never a match, so two
    unparseable values cannot pass as 'the same version'."""
    rv, cv = _semver(runner_version), _semver(client_version)
    return rv is not None and rv == cv


def check_client_floor(version_text: str) -> None:
    # The ONE shared client version-floor preflight lives in
    # lna_variant_campaign.check_client_floor (issue #475): same floor, same
    # feature diagnostic, same comparison as run_lna_variant.sh and
    # run_lna_iip3.sh. The runner label names this campaign's shell entry
    # point, which maps the nonzero exit to exit 3 before request generation.
    LVC.check_client_floor(version_text, "run_core_envelope_campaign.sh")


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    g = sub.add_parser("gen", help="write the request set for one record id (offline)")
    g.add_argument("--record-id", required=True)
    g.add_argument("--set", choices=["gate", "control", "control-tight", "campaign"], required=True)
    g.add_argument("--root", default="", help="parent of netlist-snapshots/ (default: this directory)")
    g.add_argument("--backend", default="", help="optional `backend` field to embed in each request")
    g.add_argument("--git-sha", default="unknown")
    v = sub.add_parser("verify-snapshot", help="check an on-disk request set against its manifest")
    v.add_argument("--snapshot-dir", required=True)
    gv = sub.add_parser("verify-gate", help="judge the one-cell gate reports; write a verdict JSON")
    gv.add_argument("--snapshot-dir", required=True)
    gv.add_argument("--corners-dir", required=True)
    gv.add_argument("--client-version", required=True, help="output of `klt --version`")
    gv.add_argument("--out", required=True)
    ag = sub.add_parser("check-gate-verdict", help="exit nonzero unless the verdict authorizes a campaign")
    ag.add_argument("verdict")
    ag.add_argument("client_version")
    pc = sub.add_parser("check-probe-report", aliases=["check-probe-failure"],
                        help="check the probe report against the submitted request and its exit status")
    pc.add_argument("report")
    pc.add_argument("request", type=Path)
    pc.add_argument("client_version", help="output of the submitting client's klt --version")
    pc.add_argument("--exit-code", type=int, default=1, help="klt exit code (defaults to a failed submission)")
    cf = sub.add_parser("check-client", help="exit nonzero if `klt --version` text is below the floor")
    cf.add_argument("version_text")
    a = p.parse_args(argv)
    if a.cmd == "gen":
        out = generate(a.record_id, a.set, Path(a.root) if a.root else None, a.backend or None, a.git_sha)
        n = len(load_manifest(out)["requests"])
        print(f"gen: wrote {n} request/netlist pairs and campaign-manifest.json in {out}")
        return 0
    if a.cmd == "verify-snapshot":
        probs = verify_snapshot(Path(a.snapshot_dir))
        for x in probs:
            print("verify-snapshot: " + x, file=sys.stderr)
        return 1 if probs else 0
    if a.cmd == "check-gate-verdict":
        try:
            v = json.loads(Path(a.verdict).read_text())
        except Exception as e:  # noqa: BLE001
            print(f"check-gate-verdict: unreadable verdict ({e})", file=sys.stderr)
            return 1
        why = authorizes_campaign(v, a.client_version)
        if why:
            print("check-gate-verdict: " + why, file=sys.stderr)
        return 1 if why else 0
    if a.cmd in ("check-probe-report", "check-probe-failure"):
        try:
            req = json.loads(a.request.read_text())
            expected = expand_request_cells(req)
            digest = sha256_file(a.request.parent / req["netlist"])
        except (OSError, ValueError, KeyError, TypeError) as exc:
            print(f"{a.cmd}: cannot read the requested netlist or corner grid: {exc}", file=sys.stderr)
            return 1
        cells, why = validate_probe_report(a.report, expected, a.client_version, digest, nonzero_exit=a.exit_code != 0)
        if why:
            print(f"{a.cmd}: {why}", file=sys.stderr)
        else:
            print(f"{a.cmd}: {len(cells)} corner(s) failed in the solver")
        return 1 if why else 0
    if a.cmd == "check-client":
        check_client_floor(a.version_text)
        return 0
    verdict = verify_gate(Path(a.snapshot_dir), Path(a.corners_dir), a.client_version)
    Path(a.out).write_text(json.dumps(verdict, indent=2, sort_keys=True) + "\n")
    for x in verdict["problems"]:
        print("verify-gate: " + x, file=sys.stderr)
    print(f"verify-gate: {'PASS (plumbing only)' if verdict['pass'] else 'FAIL'}; "
          f"provenance {verdict['provenance']}"
          + ("" if verdict["provenance"] == "live" else " (will NOT authorize a campaign)"))
    return 0 if verdict["pass"] else 2


if __name__ == "__main__":
    sys.exit(main())
