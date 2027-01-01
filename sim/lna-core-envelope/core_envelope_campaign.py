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

Base-resistance bracket (issue #693), sets prefixed `rb-`:
  rb-gate      3 requests at one nominal cell on the wrapped array at step 0.5:
               op, sp_band, noise. Proves the bench wrapper and its readback
               measurements on the actual client / runner / PDK; `verify-gate`
               also checks the loaded rbx/rbi against the card.
  rb-hot       72 requests: 2 sizings x 2 loss bases x 6 steps x 3 analyses, the
               15 cells at 125 C each.
  rb-cold      the other 30 cells, for the steps named with --rb-steps only.
  rb-negative  2 single-cell decks with one deliberate fault each (a misspelled
               scale; a scale applied outside the RF pair). `check-rb-negative`
               exits 0 only when the loaded-value readback rejects both.
"""
from __future__ import annotations

import argparse
import hashlib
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


# --- base-resistance bracket (issue #693) --------------------------------------
# A bench-only proxy for the lever DR-0005 names (a lower base resistance
# through a better emitter layout): scale the npn13G2 card's base-resistance
# parameters on the two RF devices only, and read how much hot-cell NF each
# step buys. It is a bound on the lever, not evidence about any layout.
#
# Parameter names are read from the PINNED card (sg13g2_hbt_mod.lib,
# IHP-Open-PDK v0.3.0, `.subckt npn13G2`): the card has no `rbm` (DR-0005's
# spelling); its base-resistance lines are
#   rbx = '6.93E+00*(4/Nx)**0.95*vbic_rbx'   (extrinsic)
#   rbi = '2.20E+01*(4/Nx)**0.95*vbic_rbx'   (intrinsic)
#   rbp = '5.5*(4/Nx)'                       (parasitic transistor; not corner-scaled)
# `vbic_rbx` is a global .param each cornerHBT.lib section sets, so it reaches
# every npn13G2, the bias-core HBTs included. The `.model` sits inside the PDK
# subckt, so "RF devices only" is done with a bench wrapper subckt that
# instantiates the PDK subckt UNEDITED inside a scope where `vbic_rbx` is
# `rbmult * vbic_rbx_corner`; `vbic_rbx_corner` is bound on the X line, in the
# DUT scope, to the corner section's global. The scale therefore multiplies the
# corner value (never replaces it), and a wrapper at rbmult = 1 is the PDK
# device. The PDK file is not edited. `m` is NOT propagated by ngspice through
# a nested subckt, so the wrapper passes it explicitly (measured: without it
# the array's I_C1 is 1/8 of the committed value).
RB_WRAPPER_NAME = "npn13g2_rbmult"
RB_MODEL_NAME = "npn13g2_nx_vbic"   # the card's `.model` inside `.subckt npn13G2`
RB_WRAPPER = (
    "* BENCH WRAPPER (issue #693, base-resistance bracket): the PDK npn13G2 subckt, unedited,\n"
    "*   instantiated inside a scope where vbic_rbx = rbmult * vbic_rbx_corner. The card's own\n"
    f"*   rbx and rbi expressions then scale by rbmult; nothing else in the card changes.\n"
    f".subckt {RB_WRAPPER_NAME} c b e bn\n"
    ".param Nx=1 m=1 rbmult=1 vbic_rbx_corner=1\n"
    ".param vbic_rbx='rbmult*vbic_rbx_corner'\n"
    "Xq c b e bn npn13G2 Nx=Nx m=m\n"
    f".ends {RB_WRAPPER_NAME}\n"
)
# step label -> scale on rbx and rbi of XQ1/XQ2 (1.0 = the card as committed).
RB_SCALE_STEPS = {"rb100": 1.0, "rb50": 0.5, "rb25": 0.25, "rb10": 0.1, "rb05": 0.05, "rb01": 0.01}
RB_SIZINGS = ("s_ctrl_a8", "s_fixi_a80")
RB_LOSSES = ("ideal", "lc_em")
RB_ANALYSES = ["op", "sp_band", "noise"]
# The card's base-resistance coefficients, with `vbic_rbx` of each cornerHBT.lib
# section, give the loaded value the record must read back.
RBX_COEF_OHM, RBI_COEF_OHM, RB_EXP, RBP_COEF_OHM = 6.93, 22.0, 0.95, 5.5
VBIC_RBX_BY_SECTION = {"hbt_typ": 1.0, "hbt_bcs": 0.88, "hbt_wcs": 1.12}
# RF pair (through the wrapper, scaled) and bias-core HBTs (direct PDK
# instances, must stay unscaled at every step): name -> (DUT ref, Nx source).
RB_SCALED_DEVICES = {"q1": ("XQ1", "rf"), "q2": ("XQ2", "rf")}
RB_BIAS_DEVICES = {"qb": ("XQb", 8), "qa": ("XQa", 1), "q3": ("XQ3", 1), "qc": ("XQc", 1)}
RB_INSTANCE_PATH = {"q1": "xa.xq1.xq", "q2": "xa.xq2.xq", "qb": "xa.xqb", "qa": "xa.xqa",
                    "q3": "xa.xq3", "qc": "xa.xqc"}
RB_READBACK = [  # name, expr, unit -- the LOADED model parameter, read in the op deck
    (f"{p}_{d}", f"@{RB_INSTANCE_PATH[d]}:{RB_MODEL_NAME}[{p}]", "ohm")
    for d in ("q1", "q2", "qb", "qa", "q3", "qc") for p in (("rbx", "rbi", "rbp") if d in RB_SCALED_DEVICES else ("rbx", "rbi"))
]


def rb_scale_text(scale: float) -> str:
    return repr(float(scale))


def rb_expected(nx: int, corner_label: str, scale: float) -> dict:
    """Loaded rbx/rbi/rbp the pinned card gives at `Nx`, the corner section's
    `vbic_rbx` and `scale` (1.0 for a device not instantiated through the wrapper)."""
    f = (4.0 / nx) ** RB_EXP
    s = VBIC_RBX_BY_SECTION[LVC.HBT[corner_label]] * scale
    return {"rbx": RBX_COEF_OHM * f * s, "rbi": RBI_COEF_OHM * f * s, "rbp": RBP_COEF_OHM * (4.0 / nx)}


def rb_expected_devices(sizing: str, corner_label: str, scale: float) -> dict:
    """{readback measurement name: loaded value} for the RF pair (scaled) and the bias-core HBTs (unscaled)."""
    nx = SIZING[sizing]["nx"] or 8
    out = {}
    for d in RB_SCALED_DEVICES:
        out.update({f"{p}_{d}": v for p, v in rb_expected(nx, corner_label, scale).items()})
    for d, (_, nx_bias) in RB_BIAS_DEVICES.items():
        out.update({f"{p}_{d}": v for p, v in rb_expected(nx_bias, corner_label, 1.0).items() if p != "rbp"})
    return out


# A readback is the loaded model parameter printed at numdgt = 8 (9 significant
# digits), so 1e-6 relative is a tight bound on print rounding alone.
RB_READBACK_REL_TOL = 1e-6


def rb_readback_problems(values: dict, sizing: str, corner_label: str, scale: float, cell: str) -> list:
    """Loaded base-resistance parameters against the card's values. Empty = ok.
    A scale that did not load (a misspelled parameter leaves the card's value
    in place and ngspice only warns) and a scale that leaked into the bias core
    are both reported here, so neither can pass as a zero-effect result."""
    want = rb_expected_devices(sizing, corner_label, scale)
    out = []
    for name, w in want.items():
        g = values.get(name)
        if g is None or not LVC.is_finite_number(g):
            out.append(f"{cell} {name}: no loaded value read back (expected {w:.8g})")
        elif abs(g - w) > RB_READBACK_REL_TOL * abs(w):
            out.append(f"{cell} {name}: loaded {g!r} != card value {w:.8g} (scale {rb_scale_text(scale)})")
    return out


def q_device_line(ref: str, sizing: str) -> str:
    """The XQ1/XQ2 line of `sizing` before any base-resistance edit."""
    old, s = Q_LINES[ref], SIZING[sizing]
    return old if s["nx"] is None else f"{old.rsplit(' Nx=', 1)[0]} Nx={s['nx']} m={s['m']}"


def dut_text(sizing: str, loss: str, divider_k: int = 0, rb_scale: float | None = None) -> str:
    """The committed subckt with exactly the named edits: loss (from the shared
    #56 helper), sizing (XQ1, XQ2, XMis only), divider (R2a, R2b only) and, when
    `rb_scale` is given, the RF pair through the bench wrapper."""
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
    if rb_scale is not None:
        for ref in Q_LINES:
            cur = q_device_line(ref, sizing)
            body = _replace_line_once(
                body, cur,
                f"* VARIANT EDIT (rb bracket, issue #693; was '{Q_LINES[ref]}'): RF device through {RB_WRAPPER_NAME}\n"
                f"{cur.rsplit(' npn13G2', 1)[0]} {RB_WRAPPER_NAME} "
                f"{cur.rsplit(' npn13G2', 1)[1].strip()} rbmult=rb_scale vbic_rbx_corner=vbic_rbx")
    return body


def rb_header(scale: float) -> str:
    return (RB_WRAPPER
            + f"* Base-resistance scale (issue #693): rb_scale = {rb_scale_text(scale)}\n"
            f".param rb_scale={rb_scale_text(scale)}\n")


def netlist(case: dict, analysis: str, rel_model: str) -> str:
    lc, le_q, ldesc = LOSS_CASES[case["loss"]]
    sz = SIZING[case["sizing"]]
    rb = case.get("rb_scale")
    div = ("committed R2a/R2b = 1k/11k" if case["divider_k"] == 0 else
           "R2a/R2b = %d/%d Ohm (%s)" % (*divider_ohms(case["divider_k"]), divider_label(case["divider_k"])))
    rb_note = ("" if rb is None else
               f"* Base resistance (issue #693): XQ1/XQ2 rbx and rbi = {rb_scale_text(rb)} x the card value at this\n"
               "*   corner (bench wrapper npn13g2_rbmult around the unedited PDK subckt); every other HBT unscaled.\n")
    head = (
        f"* sg13g2-lna core-envelope campaign bench (issue #58): case={case['id']} analysis={analysis}\n"
        "* Generated by sim/lna-core-envelope/core_envelope_campaign.py (gen) -- do not edit.\n"
        f"* Sizing: {case['sizing']} -- {sz['desc']}\n"
        f"* Loss basis: {case['loss']} -- {ldesc}\n"
        f"* Divider: {div}\n"
        + rb_note +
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
    if rb is not None and case["kind"] == "rb-negative":
        parts.append(rb_negative_text(case))
    elif rb is not None:
        parts.append(rb_header(rb))
        parts.append(dut_text(case["sizing"], case["loss"], case["divider_k"], rb))
    else:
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


def make_case(kind, sizing, loss, divider_k=0, cells=None, analyses=None, solver=None, level=None,
              rb_label=None):
    if kind == "grid":
        cid = f"grid__{sizing}__{loss}"
    elif kind == "split":
        cid = f"split__{sizing}__{divider_label(divider_k)}"
    elif kind == "probe":
        cid = f"probe__{sizing}__{loss}__{solver}_r{level}"
    elif kind == "rb":
        if rb_label not in RB_SCALE_STEPS:
            raise SystemExit(f"unknown base-resistance step {rb_label!r}")
        cid = f"rb__{sizing}__{loss}__{rb_label}"
    else:
        cid = f"gate__{sizing}__{loss}"
    return {"id": cid, "kind": kind, "sizing": sizing, "loss": loss, "divider_k": divider_k,
            "cells": cells, "analyses": analyses, "solver": solver, "level": level,
            "rb_label": (rb_label if kind == "rb" else None),
            "rb_scale": (RB_SCALE_STEPS[rb_label] if kind == "rb" else None)}


def hot_grid_cells():
    """Every grid cell at 125 C (5 labels x 3 supplies): the 15 hot cells of DR-0004."""
    return [LVC.norm_key(lab, RED_HOT_TEMP_C, v) for lab in LABELS for v in VDDS]


def cold_grid_cells():
    """The other 30 grid cells (-40 C and 27 C)."""
    return [LVC.norm_key(lab, t, v) for lab in LABELS for t in TEMPS if t != RED_HOT_TEMP_C for v in VDDS]


# The hot-cell temperature of the #58 reducer (decision record 0004).
RED_HOT_TEMP_C = 125


def rb_hot_cases(steps=None, sizings=RB_SIZINGS, losses=RB_LOSSES):
    return [make_case("rb", s, l, 0, hot_grid_cells(), RB_ANALYSES, rb_label=step)
            for step in (steps or list(RB_SCALE_STEPS)) for l in losses for s in sizings]


def rb_cold_cases(steps, sizings=RB_SIZINGS, losses=RB_LOSSES):
    """The cold and nominal cells, for the steps named (those that pass at some hot cell)."""
    if not steps:
        raise SystemExit("the rb-cold set needs the steps that passed at some hot cell (--rb-steps)")
    return [make_case("rb", s, l, 0, cold_grid_cells(), RB_ANALYSES, rb_label=step)
            for step in steps for l in losses for s in sizings]


def rb_gate_cases():
    """One nominal cell per analysis on the wrapped array at a scaled step: proves the
    wrapper and its readback measurements work on the client / runner / PDK."""
    return [make_case("rb", "s_fixi_a80", "ideal", 0, [LVC.norm_key(*NOMINAL)], RB_ANALYSES, rb_label="rb50")]


# Negative controls (issue #693): two decks that LOOK scaled and are not what they
# claim. ngspice only warns on a misspelled model parameter and carries on, so
# neither can be told from a zero-effect result by its exit status; the loaded
# values read back from the simulator tell them apart.
#   neg_misspell  the wrapper scales `vbic_rbm`, the name DR-0005 uses. The card
#                 has no such parameter: XQ1/XQ2 keep the card's rbx/rbi.
#   neg_leak      XQb of the bias core goes through the wrapper as well, so the
#                 scale reaches a device outside the RF pair.
RB_NEGATIVE_KINDS = ("neg_misspell", "neg_leak")


def rb_negative_cases():
    return [{"id": f"rbneg__s_fixi_a80__ideal__rb50__{k}", "kind": "rb-negative", "negative": k,
             "sizing": "s_fixi_a80", "loss": "ideal", "divider_k": 0,
             "cells": [LVC.norm_key(*NOMINAL)], "analyses": ["op"], "solver": None, "level": None,
             "rb_label": "rb50", "rb_scale": RB_SCALE_STEPS["rb50"]}
            for k in RB_NEGATIVE_KINDS]


def rb_negative_text(case: dict) -> str:
    """The scaled deck with exactly one deliberate fault, named in a comment."""
    good = rb_header(case["rb_scale"]) + dut_text(case["sizing"], case["loss"], case["divider_k"], case["rb_scale"])
    if case["negative"] == "neg_misspell":
        return (good.replace(".param vbic_rbx='rbmult*vbic_rbx_corner'",
                             ".param vbic_rbm='rbmult*vbic_rbx_corner'  * NEGATIVE CONTROL: misspelled")
                    .replace(".subckt npn13g2_rbmult c b e bn",
                             "* NEGATIVE CONTROL (issue #693): the wrapper scales vbic_rbm, a name the card\n"
                             "*   does not have. Expected: XQ1/XQ2 keep the card's rbx/rbi and the readback rejects it.\n"
                             ".subckt npn13g2_rbmult c b e bn", 1))
    if case["negative"] == "neg_leak":
        return good.replace("XQb nc_b nc_a nc_e vss npn13G2 Nx=8",
                            "* NEGATIVE CONTROL (issue #693): the scale is applied outside the RF pair.\n"
                            "XQb nc_b nc_a nc_e vss npn13g2_rbmult Nx=8 rbmult=rb_scale vbic_rbx_corner=vbic_rbx", 1)
    raise SystemExit(f"unknown negative control {case['negative']!r}")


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
        "control-tight": control_tight_cases,
        "rb-gate": rb_gate_cases, "rb-hot": rb_hot_cases, "rb-cold": rb_cold_cases,
        "rb-negative": rb_negative_cases}
GATE_SETS = ("gate", "rb-gate")
RB_SETS = ("rb-gate", "rb-hot", "rb-cold", "rb-negative")


# =============================================================================
# Requests
# =============================================================================

def measurements(analysis: str, rb: bool = False):
    if analysis == "op":
        # Through the wrapper the PDK instance is one level deeper (xa.xq1.xq).
        ops = ([{"name": n, "expr": e.replace(".xq1.qnpn13g2", ".xq1.xq.qnpn13g2").replace(
            ".xq2.qnpn13g2", ".xq2.xq.qnpn13g2"), "unit": u} for n, e, u in OP_MEASUREMENTS]
               if rb else [{"name": n, "expr": e, "unit": u} for n, e, u in OP_MEASUREMENTS])
        if rb:
            ops += [{"name": n, "expr": e, "unit": u} for n, e, u in RB_READBACK]
        return ops
    # stab_trace=False: the committed control replay (control-20261207-070842)
    # was collected with the 11-measurement sp_stab list, before issue #679
    # retained |Delta| at every point; this campaign keeps that list.
    m = LVC.measurements(analysis, stab_trace=False)
    if analysis == "sp_band":
        m = m + [{"name": n, "expr": e, "unit": u} for n, e, u in SP_BAND_EXTRA]
    return m


def measurement_names(analysis: str, rb: bool = False):
    return [m["name"] for m in measurements(analysis, rb=rb)]


def request(case: dict, analysis: str, netlist_name: str, backend: str | None) -> dict:
    meas = measurements(analysis, rb=case.get("rb_scale") is not None)
    if case.get("negative") == "neg_leak":
        # XQb sits one level deeper in this deck, so its readback reads that instance.
        meas = [dict(m, expr=m["expr"].replace("@xa.xqb:", "@xa.xqb.xq:")) if m["name"] in ("rbx_qb", "rbi_qb")
                else m for m in meas]
    return LVC.corner_request(netlist_name, LVC.analysis_card(analysis), meas,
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
             git_sha: str = "unknown", rb_steps: list | None = None) -> Path:
    if not RECORD_ID_RE.match(record_id):
        raise SystemExit(f"invalid record id {record_id!r} (letters, digits, . _ - only)")
    if which not in SETS:
        raise SystemExit("set must be 'gate', 'control', 'control-tight', 'campaign', "
                         "'rb-gate', 'rb-hot', 'rb-cold' or 'rb-negative'")
    if which != "rb-cold" and rb_steps:
        raise SystemExit("--rb-steps applies to the rb-cold set only")
    root = Path(root) if root else HERE
    out = root / "netlist-snapshots" / record_id
    if out.exists():
        raise SystemExit(f"{out} already exists: request snapshots are append-only; mint a new record id")
    cases = (SETS[which](rb_steps) if which == "rb-cold" else SETS[which]())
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
                "rb_label": case["rb_label"], "rb_scale": case["rb_scale"],
                "negative": case.get("negative"),
                "analysis": an, "netlist": nl.name, "netlist_sha256": sha256_file(nl),
                "request": rq_path.name, "request_sha256": sha256_file(rq_path),
                "expected_cells": [list(c) for c in case["cells"]],
                "expected_measurements": measurement_names(an, rb=case["rb_scale"] is not None),
            })
    pdk = json.loads(PDK_JSON.read_text())
    manifest = {
        "schema": SCHEMA, "record_id": record_id, "set": which,
        "status": "request-set-not-run",
        "note": "Generated requests only. Contains no measured result; a record of results exists "
                "only once reports are collected under corners/<record-id>/ and reduced.",
        "issue": 58 if which not in RB_SETS else 693, "git_sha": git_sha,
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
        "rb_bracket": {
            "steps": dict(RB_SCALE_STEPS),
            "steps_requested": [s for s in RB_SCALE_STEPS if any(r["rb_label"] == s for r in reqs)],
            "sizings": list(RB_SIZINGS), "losses": list(RB_LOSSES), "analyses": list(RB_ANALYSES),
            "wrapper": RB_WRAPPER_NAME, "scaled_devices": ["XQ1", "XQ2"],
            "scaled_parameters": ["rbx", "rbi"], "model": RB_MODEL_NAME,
            "card": {"rbx": f"{RBX_COEF_OHM:g}*(4/Nx)**{RB_EXP:g}*vbic_rbx",
                     "rbi": f"{RBI_COEF_OHM:g}*(4/Nx)**{RB_EXP:g}*vbic_rbx",
                     "rbp": f"{RBP_COEF_OHM:g}*(4/Nx)",
                     "source": "sg13g2_hbt_mod.lib .subckt npn13G2 (IHP-Open-PDK "
                               + str(pdk.get("release_tag")) + ")"},
            "vbic_rbx_by_section": dict(VBIC_RBX_BY_SECTION),
            "readback_measurements": [n for n, _, _ in RB_READBACK],
            "readback_rel_tol": RB_READBACK_REL_TOL,
            "hot_temp_c": RED_HOT_TEMP_C,
        },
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
        request_bytes = None
        for kind in ("request", "netlist"):
            fname = r[kind]
            p = snapshot_dir / fname
            if not p.is_file():
                problems.append(f"missing {fname}")
                continue
            if kind == "request":
                request_bytes = p.read_bytes()
                digest = hashlib.sha256(request_bytes).hexdigest()
            else:
                digest = sha256_file(p)
            if digest != r[f"{kind}_sha256"]:
                problems.append(f"{fname} sha256 differs from the manifest (edited after generation)")
        if request_bytes is not None:
            got = sorted(expand_request_cells(json.loads(request_bytes.decode("utf-8"))))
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


def check_rb_negative(snapshot_dir: Path, corners_dir: Path) -> dict:
    """Do the negative-control decks get rejected by the loaded-value readback?
    Each deck asks for scale 0.5 on XQ1/XQ2 and carries one deliberate fault; the
    readback must report a mismatch for every deck. Reads whatever report is on
    disk (a local single-cell run or a batch one) and judges the loaded values
    only: `pass` is True only when every deck is rejected."""
    m = load_manifest(snapshot_dir)
    out = {"schema": "rb-negative-control/1", "record_id": m["record_id"], "pass": True, "decks": {}}
    for r in m["requests"]:
        if r.get("negative") is None:
            continue
        env = load_report_envelope(Path(corners_dir) / f"{r['stem']}.report.json")
        entry = {"negative": r["negative"], "rb_scale": r["rb_scale"], "rejected": False, "problems": [],
                 "cell_status": [], "engine": env["environment"].get("engine_version")}
        corners = env["corners"] or []
        for c in corners:
            try:
                key = LVC.norm_key(*LVC.corner_key(c))
                entry["cell_status"].append(str(c.get("status")))
                probs = rb_readback_problems(LVC.corner_values(c), r["sizing"], key[0], r["rb_scale"],
                                             LVC.cell_text(key))
            except Exception as e:  # noqa: BLE001
                probs = [f"unreadable corner: {e}"]
            entry["problems"] += probs
        entry["rejected"] = (bool(corners) and all(LVC.cell_status_ok(c)[0] for c in corners)
                             and bool(entry["problems"]))
        entry["synthetic_fixture"] = env["synthetic"]
        out["pass"] = out["pass"] and entry["rejected"]
        out["decks"][r["stem"]] = entry
    return out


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


def an_is_op(request_entry: dict) -> bool:
    return request_entry["analysis"] == "op"


def verify_gate(snapshot_dir: Path, corners_dir: Path, client_version: str) -> dict:
    """Judge the one-cell gate. Returns a verdict dict with `pass`, `problems` and
    `provenance` ('live' | 'synthetic' | 'mixed' | 'unknown'). A pass establishes
    plumbing only; only provenance 'live' may authorize a campaign."""
    m = load_manifest(snapshot_dir)
    problems, jobs, prov = [], {}, set()
    if m["set"] not in GATE_SETS:
        problems.append(f"manifest set is {m['set']!r}, not one of {GATE_SETS}")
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
        if r.get("rb_scale") is not None and an_is_op(r):
            for c in corners:
                try:
                    key = LVC.norm_key(*LVC.corner_key(c))
                except (TypeError, ValueError):
                    continue
                for text in rb_readback_problems(LVC.corner_values(c), r["sizing"], key[0], r["rb_scale"],
                                                 LVC.cell_text(key)):
                    emit("rb_readback", cell=key, detail=text)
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
    g.add_argument("--set", choices=["gate", "control", "control-tight", "campaign",
                                     "rb-gate", "rb-hot", "rb-cold", "rb-negative"], required=True)
    g.add_argument("--root", default="", help="parent of netlist-snapshots/ (default: this directory)")
    g.add_argument("--backend", default="", help="optional `backend` field to embed in each request")
    g.add_argument("--git-sha", default="unknown")
    g.add_argument("--rb-steps", default="",
                   help="rb-cold only: comma-separated step labels that passed at some hot cell")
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
    neg = sub.add_parser("check-rb-negative",
                         help="exit nonzero unless every negative-control deck is rejected by its readback")
    neg.add_argument("--snapshot-dir", required=True)
    neg.add_argument("--corners-dir", required=True)
    neg.add_argument("--out", default="")
    a = p.parse_args(argv)
    if a.cmd == "gen":
        steps = [s for s in a.rb_steps.split(",") if s] or None
        out = generate(a.record_id, a.set, Path(a.root) if a.root else None, a.backend or None, a.git_sha,
                       rb_steps=steps)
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
    if a.cmd == "check-rb-negative":
        v = check_rb_negative(Path(a.snapshot_dir), Path(a.corners_dir))
        text = json.dumps(v, indent=2, sort_keys=True) + "\n"
        if a.out:
            Path(a.out).write_text(text)
        print(text, end="")
        return 0 if v["pass"] else 2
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
