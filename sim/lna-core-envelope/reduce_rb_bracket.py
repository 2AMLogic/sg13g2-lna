#!/usr/bin/env python3
"""Reducer for the issue-#693 base-resistance bracket.

Reads the `rb-hot` (and, when run, `rb-cold`) request sets that
core_envelope_campaign.py generates and the `klt sim` reports collected beside
them, and writes one record: <record-id>-cells.csv, -readback.csv,
-summary.json, -summary.md.

What it refuses to let through as a result (each is a recorded issue, the case
is marked INCOMPLETE, and no pass claim is printed for it):

  * every check the #58 reducer applies to a live report (report identity,
    runner/client version, successful batch exit, expected cells, finite
    measurements, snapshot drift);
  * a base-resistance scale that did not load: the loaded rbx/rbi of XQ1/XQ2
    (read back from the simulator as measurements) must equal the pinned card's
    value times the step's scale, and the bias-core HBTs' loaded rbx/rbi must
    equal the card's unscaled value. ngspice only warns on a misspelled model
    or .param name and carries on, so a misspelling shows up here as a loaded
    value that does not match, never as a zero-effect result.

Controls:
  * `s_ctrl_a8` at scale 1.0 against the committed reference
    (lna-characterization 20260926-122301-088c734-summary.csv) under the #58
    reducer's existing ruled comparison, whose 5e-4 op band is ratified for
    that replay (operator ruling 2026-12-10). Reused unchanged.
  * `s_fixi_a80` at scale 1.0 against the hot cells of record
    20261210-061700-7ce43348-cells.csv. That band was NOT ratified for this
    case, so no band is applied: a value is `within_tolerance` (1e-6 relative),
    `agrees_at_stored_precision` (equal to the record's stored 8 significant
    digits) or a `difference`, and every difference is reported by name. The
    comparison holds only when there is no difference at all.

A control is three-valued: `holds` is true only when all 15 hot cells were
compared without a discrepancy, false when any compared value or cell is a
discrepancy, and null (NOT EVALUATED) otherwise. A ladder verdict is given only
when complete steps covering the full hot grid settle it; else it reads
`insufficient_coverage`.

Exit codes: 0 complete and both controls hold; 2 incomplete or invalid input;
3 a control does not hold. Synthetic fixtures are stamped and refused under
records/.
"""
from __future__ import annotations

import argparse
import csv
import importlib.util
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SIM_DIR = HERE.parent


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


CAMP = _load("core_envelope_campaign", HERE / "core_envelope_campaign.py")
RED = _load("reduce_core_envelope_campaign", HERE / "reduce_core_envelope_campaign.py")
LVC = CAMP.LVC

NF_LIMIT_DB = RED.NF_LIMIT_DB
HOT_TEMP_C = CAMP.RED_HOT_TEMP_C
HOT_GRID = frozenset(CAMP.hot_grid_cells())
T0_K = RED.T0_K
SCHEMA = "rb-bracket-summary/1"
COMMITTED_REFERENCE = SIM_DIR / "lna-characterization" / "records" / "20260926-122301-088c734-summary.csv"
ARRAY_REFERENCE = HERE / "records" / "20261210-061700-7ce43348-cells.csv"
ARRAY_REFERENCE_CASE = "grid__s_fixi_a80__ideal"
RB_READBACK_NAMES = [n for n, _, _ in CAMP.RB_READBACK]
DELTA_COLUMNS = (("nf290_db_worst", "d_nf290_db_vs_rb100"), ("nfmin290_db_worst", "d_nfmin290_db_vs_rb100"),
                 ("s21_db_min", "d_s21_db_vs_rb100"))
finite = LVC.is_finite_number


def case_id(sizing, loss, label):
    return f"rb__{sizing}__{loss}__{label}"


# =============================================================================
# reading
# =============================================================================

def read_set(snapshot_dir: Path, corners_dir: Path, client_version):
    """One request set: the #58 reader's validation plus the base-resistance readback."""
    man, data, issues, synthetic, jobs = RED.read_requests(snapshot_dir, corners_dir, client_version,
                                                           require_batch_success=True)
    for p in CAMP.verify_snapshot(snapshot_dir):
        issues.append({"kind": "snapshot_drift", "case": "-", "analysis": "-", "stem": "-",
                       "cell": None, "measurement": None, "detail": p})
    issues += readback_issues(man, data)
    return man, data, issues, synthetic, jobs


def readback_issues(man, data):
    out = []
    for r in man["requests"]:
        if r.get("rb_scale") is None or r["analysis"] != "op":
            continue
        for c in r["expected_cells"]:
            key = LVC.norm_key(*c)
            ent = (data.get(r["stem"]) or {}).get(key)
            if ent is None:
                continue  # already recorded as a missing or failed cell
            for text in CAMP.rb_readback_problems(ent["values"], r["sizing"], key[0], r["rb_scale"],
                                                  LVC.cell_text(key)):
                out.append({"kind": "rb_readback", "case": r["case"], "analysis": "op", "stem": r["stem"],
                            "cell": LVC.cell_text(key), "measurement": None, "detail": text})
    return out


def load_sets(snapshot_dirs, corners_dirs, client_version):
    """Merge the request sets of one record. -> (manifest, data, issues, synthetic, jobs, sets)"""
    man, data, issues, synthetic, jobs, sets = None, {}, [], False, {}, []
    for snap, corn in zip(snapshot_dirs, corners_dirs):
        m, d, i, s, j = read_set(Path(snap), Path(corn), client_version)
        record_id = m["record_id"]
        if m["set"] not in ("rb-hot", "rb-cold"):
            raise SystemExit("this reducer reads the rb-hot and rb-cold sets only")
        if record_id in jobs:
            raise SystemExit(f"{snap}: each request set needs its own record id")
        sets.append(m["set"])
        if man is None:
            man = m
        else:
            if m["rb_bracket"]["steps"] != man["rb_bracket"]["steps"]:
                raise SystemExit(f"{snap}: request sets must use the same base-resistance steps")
            man["requests"].extend(m["requests"])
        # Hot and cold requests share stems but cover different cells. Keep
        # expected keys even when a report is missing so coverage stays visible.
        for r in m["requests"]:
            stem = r["stem"]
            cells = data.setdefault(stem, {})
            expected = dict.fromkeys(LVC.norm_key(*c) for c in r["expected_cells"])
            if cells.keys() & expected.keys():
                raise SystemExit(f"{snap}: overlapping request cells for {stem}")
            cells.update(expected)
            cells.update(d.get(stem, {}))
        issues += i
        synthetic = synthetic or s
        jobs[record_id] = j
    if man is None:
        raise SystemExit("at least one request set is required")
    # Preserve the single-set format; combined summaries identify each report
    # by its source record id and stem.
    if len(jobs) == 1:
        jobs = jobs[man["record_id"]]
    return man, data, issues, synthetic, jobs, sets


# =============================================================================
# reduction
# =============================================================================

def reduce_cells(man, data):
    """One row per (case, cell) with the loaded base resistances and the deltas against scale 1.0."""
    by_case = {}
    for r in man["requests"]:
        by_case.setdefault(r["case"], []).append(r)
    rows = []
    for cid, reqs in by_case.items():
        head = reqs[0]
        stems = dict.fromkeys(r["stem"] for r in reqs)
        keys = dict.fromkeys(key for stem in stems for key in data[stem])
        for key in keys:
            vals, complete = {}, True
            for stem in stems:
                ent = data[stem].get(key)
                if ent is None or not ent["valid"]:
                    complete = False
                    if ent is not None:
                        vals.update({k: v for k, v in ent["values"].items() if finite(v)})
                    continue
                vals.update(ent["values"])
            row = {"case": cid, "kind": head["kind"], "sizing": head["sizing"], "loss": head["loss"],
                   "rb_label": head["rb_label"], "rb_scale": head["rb_scale"],
                   "corner_label": key[0], "temp_c": int(key[1]), "vdd_v": key[2], "complete": complete}
            row.update(RED.derive(vals, key, complete))
            for n in RB_READBACK_NAMES:
                row[n] = vals.get(n)
            for n, v in CAMP.rb_expected_devices(head["sizing"], key[0], head["rb_scale"]).items():
                row["expected_" + n] = v
            row["readback_ok"] = not CAMP.rb_readback_problems(vals, head["sizing"], key[0], head["rb_scale"],
                                                               LVC.cell_text(key))
            rows.append(row)
    base = {(r["sizing"], r["loss"], r["corner_label"], r["temp_c"], r["vdd_v"]): r
            for r in rows if r["rb_scale"] == 1.0}
    for r in rows:
        b = base.get((r["sizing"], r["loss"], r["corner_label"], r["temp_c"], r["vdd_v"]))
        for col, name in DELTA_COLUMNS:
            r[name] = (r[col] - b[col] if b is not None and finite(r.get(col)) and finite(b.get(col)) else None)
        r["d_ic1_rel_vs_rb100"] = ((r["ic1"] - b["ic1"]) / b["ic1"] if b is not None and finite(r.get("ic1"))
                                   and finite(b.get("ic1")) and b["ic1"] else None)
    return rows


def _cell(r):
    return LVC.cell_text(LVC.norm_key(r["corner_label"], r["temp_c"], r["vdd_v"]))


def step_summary(rs, bad):
    """One step of one (sizing, loss) ladder over its hot cells."""
    hot = [r for r in rs if r["temp_c"] == HOT_TEMP_C]
    full_hot_grid = {LVC.norm_key(r["corner_label"], r["temp_c"], r["vdd_v"]) for r in hot} == HOT_GRID
    counted = [r for r in hot if r["counts_for_pass"]]
    s = {"rb_label": rs[0]["rb_label"], "rb_scale": rs[0]["rb_scale"], "case": rs[0]["case"],
         "campaign_complete": full_hot_grid and all(r["complete"] for r in rs) and rs[0]["case"] not in bad,
         "hot_cells_expected": len(HOT_GRID), "hot_cells_counted": len(counted),
         "hot_n_bias_invalid": sum(1 for r in hot if r["complete"] and not r["bias_valid"]),
         "hot_n_nf290_pass": sum(r["nf_pass"] for r in hot),
         "hot_n_nfmin290_pass": sum(r["nfmin_pass"] for r in hot),
         "hot_min_nf290_db": min((r["nf290_db_worst"] for r in counted if finite(r["nf290_db_worst"])), default=None),
         "hot_max_nf290_db": max((r["nf290_db_worst"] for r in counted if finite(r["nf290_db_worst"])), default=None)}
    for col, tag in (("nf290_db_worst", "nf290"), ("nfmin290_db_worst", "nfmin290")):
        hr = [r for r in counted if finite(r[col])]
        if hr:
            w = max(hr, key=lambda x: x[col])
            s[f"hot_worst_gap_{tag}_db"] = w[col] - NF_LIMIT_DB
            s[f"hot_worst_gap_{tag}_cell"] = _cell(w)
            s[f"hot_worst_{tag}_db"] = w[col]
    for name in ("d_nf290_db_vs_rb100", "d_nfmin290_db_vs_rb100", "d_s21_db_vs_rb100", "d_ic1_rel_vs_rb100"):
        vs = [r[name] for r in counted if finite(r.get(name))]
        s["hot_min_" + name] = min(vs) if vs else None
        s["hot_max_" + name] = max(vs) if vs else None
    ic = [r["ic1"] for r in hot if finite(r.get("ic1"))]
    pd = [r["pdc_mw"] for r in hot if finite(r.get("pdc_mw"))]
    s["hot_ic1_a_range"] = [min(ic), max(ic)] if ic else None
    s["hot_pdc_mw_range"] = [min(pd), max(pd)] if pd else None
    s["hot_all_pass"] = s["campaign_complete"] and s["hot_n_nf290_pass"] == len(HOT_GRID)
    s["hot_any_pass"] = s["hot_n_nf290_pass"] > 0
    return s


def step_result_text(s):
    """What one complete step measured."""
    text = (f"at {s['rb_label']} (rbx and rbi at {CAMP.rb_scale_text(s['rb_scale'])} of the card) "
            f"{s['hot_n_nf290_pass']} of {s['hot_cells_expected']} hot cells pass")
    if s.get("hot_worst_gap_nf290_cell"):
        text += f", worst gap {RED.fmtv(s['hot_worst_gap_nf290_db'])} dB at {s['hot_worst_gap_nf290_cell']}"
    return text


def ladder_verdict(steps, loss):
    """`steps` run from the largest scale to the smallest. "Passes at X" needs X and every larger
    scale complete; "no step passes" needs every step complete; anything else is not settled."""
    n = steps[0]["hot_cells_expected"]
    for s in steps:
        if not s["campaign_complete"]:
            break
        if s["hot_all_pass"]:
            return {"status": "passes", "all_hot_cells_pass_at": s["rb_label"], "rb_scale": s["rb_scale"],
                    "text": (f"the largest swept scale on rbx and rbi of the RF pair that passes all {n} hot "
                             f"cells on the {loss} basis is {CAMP.rb_scale_text(s['rb_scale'])} "
                             f"({s['rb_label']})")}
    else:
        return {"status": "no_step_passes", "all_hot_cells_pass_at": None, "rb_scale": None,
                "text": (f"no swept step passes all {n} hot cells on the {loss} basis: at the near-zero limit, "
                         + step_result_text(steps[-1])[3:])}
    missing = ", ".join(s["rb_label"] for s in steps if not s["campaign_complete"])
    measured = [step_result_text(s) for s in steps if s["campaign_complete"]]
    return {"status": "insufficient_coverage", "all_hot_cells_pass_at": None, "rb_scale": None,
            "text": (f"insufficient coverage on the {loss} basis, no verdict for the ladder (incomplete "
                     f"steps: {missing})" + (". Complete steps on their own: " + "; ".join(measured)
                                             if measured else ""))}


def ladders(rows, issues):
    """Per (sizing, loss): every step in order of scale, and what it says about the lever."""
    bad = {}
    for i in issues:
        bad.setdefault(i["case"], []).append(i)
    groups = {}
    for r in rows:
        groups.setdefault((r["sizing"], r["loss"]), {}).setdefault(r["rb_scale"], []).append(r)
    out = {}
    for (sizing, loss), by_scale in groups.items():
        steps = [step_summary(by_scale[k], bad) for k in sorted(by_scale, reverse=True)]
        any_pass = [s for s in steps if s["hot_any_pass"]]
        verdict = ladder_verdict(steps, loss)
        verdict["any_hot_cell_pass_at"] = (max((s["rb_scale"] for s in any_pass), default=None)
                                           if any_pass else None)
        verdict["steps"] = [s["rb_label"] for s in steps]
        verdict["swept_min_scale"] = steps[-1]["rb_scale"]
        verdict["incomplete_steps"] = [s["rb_label"] for s in steps if not s["campaign_complete"]]
        out[f"{sizing}__{loss}"] = {"sizing": sizing, "loss": loss, "steps": steps, "verdict": verdict}
    return out


# =============================================================================
# controls
# =============================================================================

def hot_compared(sub_rows, reference_keys):
    """The hot cells that are complete and present in the reference."""
    return len({(r["corner_label"], round(float(r["vdd_v"]), 4)) for r in sub_rows
                if r["complete"] and int(r["temp_c"]) == HOT_TEMP_C
                and (r["corner_label"], int(r["temp_c"]), round(float(r["vdd_v"]), 4)) in reference_keys})


def control_state(discrepancy, n_hot):
    """-> (holds, note suffix). False: a discrepancy; None: not evaluated; True: a measured pass."""
    expected = len(HOT_GRID)
    if discrepancy:
        return False, "; does NOT hold"
    if n_hot < expected:
        return None, f"; NOT EVALUATED ({n_hot} of {expected} hot cells compared)"
    return True, "; holds"


def control_committed_core(rows, reference_csv):
    """`s_ctrl_a8` at scale 1.0 under the #58 reducer's ruled comparison, unchanged."""
    sub = [dict(r, case="grid__s_ctrl_a8__ideal") for r in rows
           if r["case"] == case_id("s_ctrl_a8", "ideal", "rb100") and r["temp_c"] == HOT_TEMP_C]
    if not sub:
        return {"present": False, "holds": None, "note": "NOT EVALUATED: no s_ctrl_a8 scale-1.0 cell was reduced"}
    note, drift, detail = RED.control_replay_ruled(sub, Path(reference_csv))
    ref = {(k[0], int(k[1]), round(float(k[2]), 4)) for k in RED.load_reference(Path(reference_csv))}
    n_hot = hot_compared(sub, ref)
    holds, suffix = control_state(bool(drift), n_hot)
    return {"present": any(r["complete"] for r in sub), "holds": holds, "n_hot_compared": n_hot,
            "note": note + suffix, "drift": drift, "detail": detail,
            "rule": ("the #58 reducer's ruled comparison (stored precision plus the 5e-4 DC op band, "
                     "ratified 2026-12-10 for this replay), applied unchanged to the 15 hot cells")}


def load_array_reference(path: Path) -> dict:
    ref = {}
    with open(path, newline="") as fh:
        for rr in csv.DictReader(fh):
            if rr["case"] != ARRAY_REFERENCE_CASE:
                continue
            ref[(rr["corner_label"], int(float(rr["temp_c"])), round(float(rr["vdd_v"]), 4))] = rr
    return ref


ARRAY_STRICT_REL = 1e-6
# (reducer column, -cells.csv column of record 20261210-061700-7ce43348)
ARRAY_COLUMNS = [("s21_db_min", "s21_db_min"), ("s11_db_worst", "s11_db_worst"),
                 ("nf290_db_worst", "nf290_db_worst"), ("nfmin290_db_worst", "nfmin290_db_worst"),
                 ("pdc_mw", "pdc_mw"), ("ic1", "ic1")]
ARRAY_RULE = ("each value is within_tolerance at 1e-6 relative, or agrees_at_stored_precision when written "
              "with the record's own storage (8 significant digits, the #58 reducer's fmtv) it equals the "
              "stored text; anything else is a difference, reported by name. No op-convergence band is "
              "applied: the 5e-4 band is ratified for the s_ctrl_a8 replay against record "
              "20260926-122301-088c734 only, and its scope is not extended here. The comparison holds "
              "only when there is no difference.")


def classify_array_value(a: float, stored: str) -> str:
    b = float(stored)
    if abs(a - b) <= ARRAY_STRICT_REL * max(abs(b), 1e-30):
        return "within_tolerance"
    if RED.fmtv(a) == stored:
        return "agrees_at_stored_precision"
    return "difference"


def control_array(rows, reference_csv):
    """`s_fixi_a80` at scale 1.0 against the hot cells of record 20261210-061700-7ce43348."""
    sub = [r for r in rows if r["case"] == case_id("s_fixi_a80", "ideal", "rb100") and r["temp_c"] == HOT_TEMP_C]
    ref = load_array_reference(Path(reference_csv))
    counts = {"within_tolerance": 0, "agrees_at_stored_precision": 0, "op_difference": 0, "rf_noise_difference": 0}
    differences, problems, n = [], [], 0
    for r in sub:
        key = (r["corner_label"], int(r["temp_c"]), round(float(r["vdd_v"]), 4))
        if key not in ref:
            problems.append(f"array control cell {key} absent from {ARRAY_REFERENCE.name}")
            continue
        if not r["complete"]:
            continue
        n += 1
        for mine, theirs in ARRAY_COLUMNS:
            a, stored = r.get(mine), ref[key][theirs]
            if not finite(a):
                problems.append(f"array control cell {key} column {mine} not finite")
                continue
            f = classify_array_value(a, stored)
            counts["op_difference" if f == "difference" and mine in ("pdc_mw", "ic1") else
                   "rf_noise_difference" if f == "difference" else f] += 1
            if f == "difference":
                b = float(stored)
                differences.append({"corner_label": key[0], "temp_c": key[1], "vdd_v": key[2], "column": mine,
                                    "replay_value": a, "record_stored": stored,
                                    "rel_diff": abs(a - b) / max(abs(b), 1e-30),
                                    "kind": "op" if mine in ("pdc_mw", "ic1") else "rf_noise",
                                    "inside_milestone_b_band_magnitude": abs(a - b) / max(abs(b), 1e-30) <= RED.OP_CONVERGENCE_BAND_REL})
    n_hot = hot_compared(sub, ref)
    holds, suffix = control_state(bool(differences or problems), n_hot)
    note = (f"{n} array control cells x {len(ARRAY_COLUMNS)} columns compared with {ARRAY_REFERENCE.name}: "
            + ", ".join(f"{k} {v}" for k, v in counts.items())
            + suffix)
    return {"present": n > 0, "holds": holds, "note": note, "n_cells": n, "n_hot_compared": n_hot, "counts": counts,
            "differences": differences, "problems": problems, "rule": ARRAY_RULE,
            "reference": ARRAY_REFERENCE.name, "reference_case": ARRAY_REFERENCE_CASE}


# =============================================================================
# output
# =============================================================================

CELL_COLS = ["case", "kind", "sizing", "loss", "rb_label", "rb_scale", "corner_label", "temp_c", "vdd_v",
             "complete", "bias_class1", "bias_class2", "bias_class", "bias_valid", "vce_box_flag",
             "ic1", "ic2", "ib1", "ib2", "vce1", "vce2", "vbc1", "vbc2", "vbe1", "vbe2", "vb2", "idd", "pdc_mw",
             "s21_db_min", "s11_db_worst", "s22_db_worst", "nf290_db_worst", "nfmin290_db_worst", "cin_ff_mid",
             "nf_margin_db", "nfmin_budget_db", "gain_margin_db", "pdc_margin_mw", "counts_for_pass", "nf_pass",
             "nfmin_pass"] + [c[1] for c in DELTA_COLUMNS] + ["d_ic1_rel_vs_rb100", "readback_ok"] \
    + RB_READBACK_NAMES + ["expected_" + n for n in RB_READBACK_NAMES]


def write_csv(path, cols, rows):
    RED.write_csv(path, cols, rows)


CONTROL_LABEL = {True: "HOLDS", False: "DOES NOT HOLD", None: "NOT EVALUATED"}


def markdown(summary, lds, controls):
    L = []
    if summary["synthetic_fixture"]:
        L += ["**SYNTHETIC FIXTURE OUTPUT -- NOT EVIDENCE. Numbers are invented by a test.**", ""]
    rb = summary["rb_bracket"]
    L += [f"# Base-resistance bracket: {summary['record_id']} (sets {', '.join(summary['sets'])})", "",
          "**What this is.** A bound on a lever, measured on the bench: the `npn13G2` card's base-resistance "
          "parameters are scaled on the two RF devices (`XQ1`, `XQ2`) of the pre-match core "
          "(`sim/pre-match-dut/lna.pre27.spice`) and the hot-cell noise figure is read at each step. It is "
          "**not evidence about any layout** (no emitter layout is drawn, extracted or modelled here), it "
          "applies to the pre-match core and not to the matched DUT, and it **adopts nothing**: `design/`, "
          "every RATIFIED row and every earlier record are unchanged.", "",
          f"**Mechanism.** `{rb['wrapper']}` is a bench subckt that instantiates the PDK `npn13G2` subckt "
          "unedited inside a scope where `vbic_rbx = rbmult * vbic_rbx_corner`; the corner value is bound on "
          "the device line, so the scale multiplies the corner section's value rather than replacing it. "
          "The scaled parameters are named from the pinned card "
          f"({rb['card']['source']}): `rbx = '{rb['card']['rbx']}'` and `rbi = '{rb['card']['rbi']}'`. "
          "The card has no `rbm` (the name DR-0005 and the ROADMAP use); DR-0005 is append-only, so that "
          "correction is recorded here.", "",
          f"**Steps.** rbx and rbi of the RF pair at {', '.join(f'{k} = {CAMP.rb_scale_text(v)}' for k, v in rb['steps'].items())} "
          f"of the card value. Cells: the {summary['hot_cells_expected']} hot cells (125 C, 5 labels x 3 supplies) "
          "first; the cold and nominal cells only for steps that pass at some hot cell.", ""]
    if summary["complete"]:
        L += ["Coverage: COMPLETE (every expected request, cell and measurement present, finite, and every "
              "loaded base resistance equal to the card's value at that step).", ""]
    else:
        L += [f"**COVERAGE INCOMPLETE** -- {len(summary['issues'])} issue(s); no complete-campaign claim may be "
              "drawn from this reduction.", ""]
    L += ["## Controls", ""]
    for name, c in controls.items():
        L.append(f"- **{name}**: {CONTROL_LABEL[c.get('holds')]}. {c.get('note')}")
        L.append(f"  - Rule: {c.get('rule')}")
        for d in c.get("drift", []) or c.get("problems", []) or []:
            L.append(f"  - {d}")
        for d in c.get("differences", []):
            L.append(f"  - difference {d['column']} at {d['corner_label']}/{d['temp_c']:g} C/{d['vdd_v']:.2f} V: "
                     f"replay {d['replay_value']!r} vs record {d['record_stored']} (rel {d['rel_diff']:.3e}; "
                     f"{d['kind']}; {'within' if d['inside_milestone_b_band_magnitude'] else 'beyond'} the magnitude "
                     "of the 5e-4 band, which is not applied to this case)")
    L += ["", "## What each step buys (hot cells, 125 C)", ""]
    for key, ld in lds.items():
        v = ld["verdict"]
        L.append(f"### `{ld['sizing']}`, {ld['loss']} basis")
        L += ["", "| step | rbx, rbi scale | NF < 1.5 dB hot cells | NF290 hot range (dB) | dNF290 vs rb100, hot range (dB) "
               "| worst hot gap NF290 / NFmin@290 (dB) | I_C1 hot range (mA) | complete |",
              "|---|---|---|---|---|---|---|---|"]
        for s in ld["steps"]:
            g = (f"{RED.fmtv(s.get('hot_worst_gap_nf290_db', 'n/a'))} / {RED.fmtv(s.get('hot_worst_gap_nfmin290_db', 'n/a'))}"
                 if s.get("hot_worst_gap_nf290_db") is not None or s.get("hot_worst_gap_nfmin290_db") is not None else "n/a")
            ic_ma = [1e3 * a for a in s["hot_ic1_a_range"]] if s["hot_ic1_a_range"] else [None, None]
            L.append(f"| {s['rb_label']} | {CAMP.rb_scale_text(s['rb_scale'])} | {s['hot_n_nf290_pass']}/"
                     f"{s['hot_cells_expected']} ({s['hot_cells_counted']} counted) | "
                     f"{RED.fmtv(s['hot_min_nf290_db'])} to {RED.fmtv(s['hot_max_nf290_db'])} | "
                     f"{RED.fmtv(s['hot_min_d_nf290_db_vs_rb100'])} to {RED.fmtv(s['hot_max_d_nf290_db_vs_rb100'])} | "
                     f"{g} | {RED.fmtv(ic_ma[0])} to {RED.fmtv(ic_ma[1])} | "
                     f"{'yes' if s['campaign_complete'] else 'NO'} |")
        L += ["", f"**Base-resistance reduction needed to pass all hot cells ({ld['sizing']}, {ld['loss']}):** "
              f"{v['text']}.", ""]
    L += ["## Operating point", "",
          "Reported at every step in `-cells.csv` (`ic1`, `ic2`, `ib1`, `ib2`, `vce1`, `vce2`, `vbe1`, `vbe2`, "
          "`vb2`, `idd`, `pdc_mw`, and `d_ic1_rel_vs_rb100` against scale 1.0), so an NF change that comes from a "
          "bias shift is visible beside the NF change itself.", "",
          "## Loaded base resistances", "",
          "`-readback.csv` carries, per cell and step, the loaded `rbx`, `rbi` and `rbp` of `XQ1` and `XQ2` and the "
          "loaded `rbx`, `rbi` of `XQb`, `XQa`, `XQ3`, `XQc`, read back from the simulator, beside the card's "
          f"expected values. The RF pair scales; the bias core keeps its unscaled loaded value at every step. "
          f"A readback more than {rb['readback_rel_tol']:g} relative from the card's value is an issue and the "
          "case is INCOMPLETE.", ""]
    if summary["issues"]:
        L += ["## Issues", ""] + [f"- {i['kind']} {i['stem']} cell={i['cell']} meas={i['measurement']} "
                                  f"{i['detail']}".rstrip() for i in summary["issues"]] + [""]
    L += ["Not claimed: any layout or extraction; the matched DUT; broadband stability (not swept here); "
          "IIP3; matching-network performance; any specification change.", ""]
    return "\n".join(L)


def run(snapshot_dirs, corners_dirs, out_dir, client_version=None, reference_csv=COMMITTED_REFERENCE,
        array_reference=ARRAY_REFERENCE) -> int:
    out_dir = Path(out_dir)
    man, data, issues, synthetic, jobs, sets = load_sets(snapshot_dirs, corners_dirs, client_version)
    if synthetic and str(out_dir.resolve()).startswith(str((HERE / "records").resolve())):
        print("reduce: refusing to write synthetic-fixture output under records/", file=sys.stderr)
        return 2
    rid = man["record_id"]
    targets = [out_dir / f"{rid}-{s}" for s in ("cells.csv", "readback.csv", "summary.json", "summary.md")]
    for t in targets:
        if t.exists():
            print(f"reduce: {t} exists; outputs are append-only (mint a new record id)", file=sys.stderr)
            return 2
    rows = reduce_cells(man, data)
    lds = ladders(rows, issues)
    controls = {"s_ctrl_a8 at scale 1.0 against the committed reference": control_committed_core(rows, reference_csv),
                "s_fixi_a80 at scale 1.0 against record 20261210-061700-7ce43348": control_array(rows, array_reference)}
    complete = not issues and all(s["campaign_complete"] for ld in lds.values() for s in ld["steps"])
    holds = all(c.get("holds") for c in controls.values())
    summary = {"schema": SCHEMA, "record_id": rid, "sets": sets, "complete": complete, "controls_hold": holds,
               "synthetic_fixture": synthetic, "n_issues": len(issues), "issues": issues,
               "hot_cells_expected": len(HOT_GRID), "rb_bracket": man["rb_bracket"],
               "ladders": lds, "controls": controls, "jobs": jobs, "client_version_checked": client_version,
               "nf_limit_db": NF_LIMIT_DB, "t0_k": T0_K, "hot_temp_c": HOT_TEMP_C,
               "bias_thresholds": {"vbe_on_min_v": RED.VBE_ON_MIN_V, "vbc_fwd_max_v": RED.VBC_FWD_MAX_V,
                                   "vbc_sat_v": RED.VBC_SAT_V}}
    out_dir.mkdir(parents=True, exist_ok=True)
    write_csv(targets[0], CELL_COLS, rows)
    write_csv(targets[1], ["case", "rb_label", "rb_scale", "corner_label", "temp_c", "vdd_v", "readback_ok"]
              + RB_READBACK_NAMES + ["expected_" + n for n in RB_READBACK_NAMES], rows)
    targets[2].write_text(json.dumps(summary, indent=2, sort_keys=True, default=str) + "\n")
    targets[3].write_text(markdown(summary, lds, controls))
    print(f"reduce: wrote {targets[0].name}, readback.csv, summary.json, summary.md in {out_dir}")
    for i in issues:
        print(f"reduce: {i['kind']} {i['stem']} cell={i['cell']} meas={i['measurement']} {i['detail']}", file=sys.stderr)
    if not complete:
        print(f"reduce: COVERAGE INCOMPLETE: {len(issues)} issue(s)", file=sys.stderr)
        return 2
    if not holds:
        print("reduce: a control does not hold; NOT a record", file=sys.stderr)
        return 3
    return 0


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--snapshot-dir", action="append", required=True)
    p.add_argument("--corners-dir", action="append", required=True)
    p.add_argument("--out-dir", required=True)
    p.add_argument("--client-version", default="")
    p.add_argument("--reference-summary", default=str(COMMITTED_REFERENCE))
    p.add_argument("--array-reference", default=str(ARRAY_REFERENCE))
    a = p.parse_args(argv)
    if len(a.snapshot_dir) != len(a.corners_dir):
        p.error("--snapshot-dir and --corners-dir come in pairs")
    return run(a.snapshot_dir, a.corners_dir, a.out_dir, a.client_version or None, a.reference_summary,
               a.array_reference)


if __name__ == "__main__":
    sys.exit(main())
