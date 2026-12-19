#!/usr/bin/env python3
"""Paired single-cell re-solves for a control replay's UNRESOLVED values (#58).

reduce_core_envelope_campaign.py lists, by name, every RF/noise value of the
control replay that differs from the committed reference once stored the same
way, but by no more than one stored unit, and asks for a single-cell follow-up
of each. This tool runs that follow-up. It is a DIAGNOSTIC: it changes no
tolerance, no reference number and no reduction, and its result is read beside
the reduction (the values stay UNRESOLVED there).

For each unresolved (cell, column) it renders single-cell decks and solves
them locally, ONE `ngspice -b` at a time: serial, one thread, a hard cap on
the number of decks, never a corner grid and never the fleet.

  ref    the committed reference deck of that cell (two DUT copies, an explicit
         `op` before its `sp`/`noise` analyses), its wrdata targets redirected
         into the run directory, plus full-precision echoes of the compared
         column. No analysis is added, removed or reordered.
  camp   the campaign's own corner deck for that cell and analysis, exactly as
         the batch runner solved it, with the staged job paths put back to
         this PDK's models and to the snapshot netlist.

Each deck is solved at ngspice's default tolerances and at tighter ones, on
the solver the fleet used (SPARSE 1.3) and, for S-parameters, with KLU. Every
run records the path by which ngspice reached each DC operating point (plain
Newton, a dynamic-gmin / gmin / source-stepping homotopy, the pseudo-transient
operating point, or failure). A run whose op came through the pseudo-transient,
or that failed, is retained and is never read as a converged value.

Checked before anything is judged (a failed check leaves no valid verdict):
  * this PDK is the one the fleet staged (each participating report records
    the hashes of the model library closure and the OSDI preloads)
  * the reference deck reproduces the committed reference evidence on this
    engine: its OP and NF log lines and its in-band table, digit for digit
  * the campaign deck reproduces the fleet's log values (identically at the
    fleet's print precision, or within one unit of its last printed decimal or
    ENGINE_REL_TOL: the fleet's ngspice is another build of the same version),
    and the reduction's replay value

Judged per value, with V the tightest converged value:
  difference          replay - reference, as the reduction lists it
  reference_residual  reference - V      replay_residual  replay - V
  convergence_explains the difference when V exists and the reference's
      default-tolerance value moves at least MIN_REFERENCE_SHARE of the
      difference to reach V.
  Where a usable tight reference solve exists, V requires agreement between
  the decks at a shared level (TIGHT_AGREEMENT_DB). For noise with no usable
  tight reference solve, the campaign deck must agree at two usable levels,
  and a usable default-tolerance campaign path must reproduce the usable
  reference value within PATH_REPRODUCTION_DB before V can be attributed
  to both decks.

Exit codes: 0 results written and every check held; 2 usage or a refusal
(unsupported column, PDK mismatch, existing output, over the deck cap); 3
results written but a reproduction check failed, so no verdict is valid.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import math
import os
import re
import shlex
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent

_spec = importlib.util.spec_from_file_location("reduce_core_envelope_campaign",
                                               HERE / "reduce_core_envelope_campaign.py")
RED = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(RED)

SCHEMA = "core-envelope-rf-followup/1"
MAX_DECKS = 60
DECK_TIMEOUT_S = 300
FLEET_DECIMALS = 8        # the batch runner's `set numdgt=8`: 8 decimals in every printed value
ENGINE_REL_TOL = 1e-7     # two builds of ngspice-47 agree to about 5e-8 relative here
FULL_DIGITS = 15
TIGHT_AGREEMENT_DB = 1e-9
PATH_REPRODUCTION_DB = 1e-10
MIN_REFERENCE_SHARE = 0.5

USABLE_PATHS = ("newton", "dynamic_gmin", "gmin", "source_stepping")
KLU_NOISE_ERROR = "Error: Noise simulation is not (yet) supported with 'option KLU'."
# level -> (reltol, the `.options` text); 1e-6 and 1e-8 are the fleet probe's levels
TOLS = {"1e-4": (1e-4, "reltol=1e-4 vntol=1e-7 abstol=1e-13"),
        "1e-5": (1e-5, "reltol=1e-5 vntol=1e-8 abstol=1e-14"),
        "1e-6": (1e-6, "reltol=1e-6 vntol=1e-9 abstol=1e-15"),
        "1e-7": (1e-7, "reltol=1e-7 vntol=1e-10 abstol=1e-16"),
        "1e-8": (1e-8, "reltol=1e-8 vntol=1e-11 abstol=1e-18")}
LEVELS_TIGHTEST_FIRST = sorted(TOLS, key=lambda lv: TOLS[lv][0])   # smallest reltol first
SP_KLU_LEVELS = ("1e-6", "1e-7", "1e-8")
SP_SPARSE_LEVELS = ("1e-6", "1e-8")
NF_SPARSE_LEVELS = ("1e-4", "1e-5", "1e-6", "1e-7", "1e-8")

COLUMNS = {  # reducer column -> how each deck carries it
    "s21_db_min": {"analysis": "sp_band", "converged_solver": "klu", "from_table": True,
                   "campaign": ("s21_db_min",), "reference_full": ("fu_s21_db_min",)},
    "nf290_db_3pt_worst": {"analysis": "noise", "converged_solver": "sparse", "from_table": False,
                           "campaign": ("nf290_db_lo", "nf290_db_mid", "nf290_db_hi"),
                           "reference_full": ("nf290", "nf290m", "nf290h")},
}
CAMPAIGN_CASE = "grid__s_ctrl_a8__ideal"
AS_RUN = "ref__sparse__default__as-run", "camp__sparse__default__as-run"

sha256_file = RED.CAMP.sha256_file
finite = RED.finite
db20 = lambda x: 20.0 * math.log10(x)  # noqa: E731


# =============================================================================
# decks
# =============================================================================

def _sub(text: str, pattern: str, repl, why: str, count: int = 1) -> str:
    """re.subn that insists on exactly `count` matches (0 = any number)."""
    new, n = re.subn(pattern, repl, text, flags=re.M)
    if (count and n != count) or (not count and n == 0):
        raise SystemExit(f"rf_followup: {why}: expected {count or 'at least one'} match(es) of "
                         f"{pattern!r}, found {n}")
    return new


def reference_stem(label: str, temp_c: float, vdd_v: float) -> str:
    return f"sp_{label}_{temp_c:g}c_vdd{vdd_v:.2f}v"


def cell_dir_name(label: str, temp_c: float, vdd_v: float) -> str:
    return f"{label}_{temp_c:g}c_vdd{vdd_v:.2f}v"


def options_line(level: str | None, solver: str, sequence: str) -> str:
    tokens = [] if solver == "sparse" else ["klu"]
    if level is not None:
        tokens.append(TOLS[level][1])
    if sequence == "source-stepping":
        tokens += ["no-opiter", "gminsteps=0"]
    return ".options " + " ".join(tokens) if tokens else ""


def relocate(src: str, pdk: Path, why: str) -> str:
    """Point a deck's `.lib` and `pre_osdi` lines at this PDK, whatever path the
    deck was generated with."""
    text = _sub(src, r'^(\.lib )"?\S*?/models/([^/"]+)"?(\s+\S+)$',
                lambda m: f'{m.group(1)}"{pdk}/models/{m.group(2)}"{m.group(3)}', f"{why} model path",
                count=0)
    text = _sub(text, r'^(pre_osdi )"?\S*?/osdi/([^/"]+)"?$',
                lambda m: f"{m.group(1)}{pdk}/osdi/{m.group(2)}", f"{why} osdi path", count=0)
    return text


def render_reference(src: str, run_dir: Path, pdk: Path, level: str | None, solver: str,
                     column: str) -> str:
    """The committed reference deck with: model paths on this PDK, wrdata targets
    inside `run_dir`, the tolerance/solver line after its own `.options` line,
    and a full-precision echo of the compared column. The echo reads the same
    analysis result the committed deck prints; it changes nothing before it."""
    text = relocate(src, pdk, "reference deck")
    if len(re.findall(r"^\.lib ", text, re.M)) != 2 or len(re.findall(r"^pre_osdi ", text, re.M)) != 3:
        raise SystemExit("rf_followup: the reference deck no longer loads two corner libraries and "
                         "three OSDI models")
    text = _sub(text, r"^(wrdata )(\S+)",
                lambda m: f"{m.group(1)}{run_dir / Path(m.group(2)).name}", "reference deck wrdata",
                count=2)
    extra = options_line(level, solver, "as-run")
    text = _sub(text, r"^(\.options temp=\S+ tnom=27 gmin=1e-10)$",
                lambda m: m.group(1) + (f"\n{extra}" if extra else ""), "reference deck options")
    # numdgt is raised only AFTER the deck's two wrdata lines: once it has been
    # set, wrdata no longer prints the 9 significant digits the committed
    # tables carry (and `unset numdgt` does not bring them back). The deck's
    # own `$&var` echo lines print 6 digits whatever numdgt is.
    hi = f"set numdgt={FULL_DIGITS}"
    if COLUMNS[column]["from_table"]:
        echo = (f"* rf_followup: full-precision echo of the replay column, read while the in-band\n"
                f"* plot is still current. Everything above is the committed deck.\n"
                f"{hi}\nlet fu_s21_db_min = vecmin(db(s_2_1))\nprint fu_s21_db_min")
        text = _sub(text, r"^(wrdata \S+inband\.dat.*)$", lambda m: m.group(1) + "\n" + echo,
                    "reference deck in-band wrdata")
    else:
        for i, var in enumerate(COLUMNS[column]["reference_full"]):
            text = _sub(text, rf"^(let {var} = 10\*log10\(f290\w*\))$",
                        lambda m: m.group(1) + "\n" + (f"{hi}\n" if i == 0 else "") + f"print {var}",
                        f"reference deck {var}")
    return text


def render_campaign(corner_src: str, netlist: Path, pdk: Path, level: str | None, solver: str,
                    sequence: str) -> str:
    """The batch runner's corner deck with its staged job paths put back to
    this PDK's models and to the snapshot netlist, plus the tolerance/solver
    line and the analysis sequence. `sequence`: `as-run`; `op-first`, the
    reference deck's explicit `op` before the analysis; `source-stepping`, the
    direct Newton attempt and both gmin homotopies skipped."""
    job = re.search(r"^\.lib (\S+)/inputs/cornerHBT\.lib ", corner_src, re.M)
    if not job:
        raise SystemExit("rf_followup: corner deck does not name its staged cornerHBT.lib")
    job = re.escape(job.group(1))
    text = _sub(corner_src, rf"^\.lib {job}/inputs/cornerHBT\.lib", f".lib {pdk}/models/cornerHBT.lib",
                "corner deck cornerHBT.lib")
    text = _sub(text, rf"^\.lib {job}/inputs/cornerMOShv\.lib", f".lib {pdk}/models/cornerMOShv.lib",
                "corner deck cornerMOShv.lib")
    text = _sub(text, rf"^\.include {job}/inputs/netlist\.cir", f".include {netlist}",
                "corner deck netlist")
    text = _sub(text, r"^(pre_osdi )\S+/osdi/([^/ ]+)$", lambda m: f"{m.group(1)}{pdk}/osdi/{m.group(2)}",
                "corner deck osdi", count=3)
    for name in ("cornerHBT.lib", "cornerMOShv.lib"):
        if not (pdk / "models" / name).is_file():
            raise SystemExit(f"rf_followup: {pdk / 'models' / name} not found in this PDK")
    extra = options_line(level, solver, sequence)
    if extra:
        text = _sub(text, r"^(\.temp \S+)$", lambda m: f"{extra}\n{m.group(1)}", "corner deck temp")
    if sequence == "op-first":
        text = _sub(text, r"^(alter vdd=\S+\n)", lambda m: m.group(1) + "op\n", "corner deck alter")
    return text


def _section(deck: str, lib: str) -> str | None:
    m = re.search(rf'^\.lib "?\S*{re.escape(lib)}"? (\S+)$', deck, re.M)
    return m.group(1) if m else None


def sections(deck: str) -> tuple:
    """(HBT section, MOS section) a deck loads; (None, None) when it loads neither."""
    return _section(deck, "cornerHBT.lib"), _section(deck, "cornerMOShv.lib")


def find_corner(artifacts: Path, label: str, temp_c: float, vdd_v: float) -> Path:
    """The corner directory whose deck solves this (process label, temperature,
    supply), the label read through the PDK sections the deck loads."""
    want = (RED.LVC.HBT[label], RED.LVC.MOS[label])
    hits = []
    for cir in sorted(artifacts.glob("*/corner.cir")):
        text = cir.read_text()
        t = re.search(r"^\.temp (\S+)$", text, re.M)
        v = re.search(r"^alter vdd=(\S+)$", text, re.M)
        if sections(text) == want and t and v \
                and math.isclose(float(t.group(1)), temp_c, abs_tol=1e-9) \
                and math.isclose(float(v.group(1)), vdd_v, abs_tol=1e-9):
            hits.append(cir.parent)
    if len(hits) != 1:
        raise SystemExit(f"rf_followup: {artifacts} has {len(hits)} corner deck(s) for {label} at "
                         f"{temp_c:g} C / {vdd_v:.2f} V, need exactly one")
    return hits[0]


# =============================================================================
# logs
# =============================================================================

COMPLETED = {"Dynamic gmin stepping completed": "dynamic_gmin", "True gmin stepping completed": "gmin",
             "gmin stepping completed": "gmin", "Source stepping completed": "source_stepping",
             "Transient op finished successfully": "transient_op"}
FAILED = ("Transient op failed", "The operating point could not be simulated successfully")


def op_paths(log: str) -> list[str]:
    """How each DC operating point of one run was reached, in order: newton (no
    homotopy was needed), dynamic_gmin, gmin, source_stepping, transient_op,
    failed or unfinished."""
    paths, started = [], False
    for line in log.splitlines():
        note = re.match(r"^(?:Note|Warning): (.*)$", line)
        if note and note.group(1).startswith("Starting "):
            started = True
        elif note and note.group(1) in COMPLETED:
            paths.append(COMPLETED[note.group(1)])
            started = False
        elif started and any(f in line for f in FAILED):
            paths.append("failed")          # a solve can print both failure lines
            started = False
    if started:
        paths.append("unfinished")
    return paths or ["newton"]


def printed_values(log: str) -> dict:
    """Every `name = value` line a deck printed (klt expressions and the
    reference deck's full-precision echoes)."""
    out = {}
    for name, text in re.findall(r"^(\w+) = (\S+)$", log, re.M):
        try:
            out[name] = float(text)
        except ValueError:
            out[name] = math.nan
    return out


def reference_echoes(log: str) -> dict:
    """The committed reference deck's own `OP ...` and `NF <tag> nf290 nf30015`
    echo lines, at the print precision its record was stored at."""
    lines = [ln.strip() for ln in log.splitlines()]
    return {"op": [ln for ln in lines if ln.startswith("OP ")],
            "nf": [ln for ln in lines if re.match(r"^NF (lo|mid|hi) \S+ \S+$", ln)]}


def op_values(log: str) -> dict:
    """The reference deck's `OP ic1 ... pdc ...` echo line as {name: value}."""
    m = re.search(r"^OP (.*)$", log, re.M)
    if not m:
        return {}
    toks = m.group(1).split()
    try:
        return {toks[i]: float(toks[i + 1]) for i in range(0, len(toks) - 1, 2)}
    except ValueError:
        return {}


def table_s21_min_db(path: Path) -> float:
    """`s21_db_min` the way parse_lna_sweep.py stores it: 20*log10 of the
    smallest |S21| over the 11 in-band rows of a wrdata table that prints the
    scale before each of its nine vectors."""
    rows = [[float(x) for x in line.split()] for line in path.read_text().splitlines() if line.strip()]
    if len(rows) != 11 or any(len(r) != 24 for r in rows):
        raise ValueError(f"{path.name}: not an 11-row, 9-vector wrdata table")
    return db20(min(math.hypot(r[4], r[5]) for r in rows))


def quantity(values: dict, names) -> float:
    """The compared column: one expression, or the worst of the three NF points."""
    got = [values.get(n) for n in names]
    return max(got) if all(finite(x) for x in got) else math.nan


def fleet_print(x: float) -> str | None:
    """A value the way the batch runner printed it (8 decimals)."""
    return None if not finite(x) else f"{x:.{FLEET_DECIMALS}e}"


def fleet_agreement(mine: dict, fleet: dict) -> dict:
    """How closely this engine's print of a corner deck matches the fleet's log
    of the same deck. The fleet's ngspice is another build of the same version:
    a value is reproduced when it prints identically, or lies within one unit
    of the fleet's last printed decimal, or within ENGINE_REL_TOL of it."""
    exact, within, worst, worst_rel, n = 0, 0, 0.0, 0.0, 0
    unit = 10.0 ** -FLEET_DECIMALS
    for k, b in fleet.items():
        a = mine.get(k, math.nan)
        n += 1
        if not finite(b):
            exact += not finite(a)
            within += not finite(a)
            continue
        if not finite(a):
            continue
        d = abs(a - b)
        worst = max(worst, d)
        worst_rel = max(worst_rel, d / max(abs(b), 1e-30))
        exact += fleet_print(a) == fleet_print(b)
        within += d <= max(unit, ENGINE_REL_TOL * abs(b)) * (1 + 1e-9)
    same = set(mine) == set(fleet)
    return {"n": n, "n_identical_at_print_precision": exact, "max_abs_diff": worst,
            "max_rel_diff": worst_rel, "same_names": same,
            "reproduced": same and n > 0 and within == n}


# =============================================================================
# identity
# =============================================================================

def required_pdk_inputs(built: list[dict], pdk: Path) -> tuple[set[str], set[str]]:
    """Find the PDK files loaded by the rendered decks.

    The fleet stages the library dependency closure across all sections.
    Follow file-bearing .lib and .include/.inc directives in the local
    PDK libraries, using the same flat model filenames as the reports.
    """
    models, preloads = set(), set()
    pending = []
    for b in built:
        for r in b["runs"]:
            for directive, args in re.findall(r"^\s*(\.lib|pre_osdi)\s+([^\n]+)$", r["text"], re.M | re.I):
                path = Path(shlex.split(args)[0])
                if directive.lower() == ".lib":
                    pending.append(path)
                elif path.parent == pdk / "osdi":
                    preloads.add(path.name)
                else:
                    raise ValueError(f"OSDI preload outside the local PDK: {path}")
    while pending:
        path = Path(os.path.abspath(pending.pop()))
        if path.parent != pdk / "models":
            raise ValueError(f"model library outside the local PDK models directory: {path}")
        if path.name in models:
            continue
        models.add(path.name)
        # The directives are ASCII, but comments in the SG13G2 model files contain non-UTF-8 bytes.
        source = path.read_text(encoding="utf-8", errors="surrogateescape")
        for directive, args in re.findall(r"^\s*(\.lib|\.include|\.inc)\s+([^\n]+)$",
                                           source, re.M | re.I):
            tokens = shlex.split(args)
            if directive.lower() == ".lib" and len(tokens) == 1:
                continue  # section definition
            if len(tokens) != (2 if directive.lower() == ".lib" else 1):
                raise ValueError(f"unsupported model directive in {path}: {directive} {args}")
            pending.append(path.parent / os.path.expandvars(tokens[0]))
    return models, preloads


def report_hashes(entries, digest_key: str, required: set[str], label: str) -> dict:
    """Validate a report's inventory before using it for identity checks."""
    if not isinstance(entries, list):
        raise ValueError(f"{label}: missing hash inventory")
    hashes = {}
    for entry in entries:
        name = entry.get("name") if isinstance(entry, dict) else None
        digest = entry.get(digest_key) if isinstance(entry, dict) else None
        if (not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9_.-]+", name)
                or name in (".", "..") or name in hashes
                or not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest)):
            raise ValueError(f"{label}: invalid or duplicate hash entry for {name!r}")
        hashes[name] = digest
    missing = required - hashes.keys()
    if missing:
        raise ValueError(f"{label}: missing hashes for {', '.join(sorted(missing))}")
    return hashes


def staged_inputs(reports: list[dict], required_libs: set[str], required_osdi: set[str]) -> tuple[dict, dict]:
    """Require complete inventories from each report before comparing them."""
    libs, osdi = {}, {}
    for i, report in enumerate(reports, 1):
        env = report["environment"]
        remote = env.get("remote") or {}
        if not isinstance(remote, dict):
            raise ValueError(f"campaign report {i}: invalid remote environment")
        label = f"campaign report {i} ({remote.get('job_id', 'unknown job')})"
        lib = report_hashes(env.get("staged_model_inputs"), "source_sha256", required_libs,
                            f"{label} staged_model_inputs")
        osd = report_hashes(remote.get("runner_osdi_preload"), "sha256", required_osdi,
                            f"{label} runner_osdi_preload")
        if i > 1 and (libs != lib or osdi != osd):
            raise ValueError("the campaign reports do not all stage the same PDK inputs")
        libs, osdi = lib, osd
    return libs, osdi


def pdk_identity(built: list[dict], pdk: Path) -> dict:
    """Compare this PDK's files with what each participating fleet report identifies."""
    required_libs, required_osdi = required_pdk_inputs(built, pdk)
    libs, osdi = staged_inputs([b["report"] for b in built], required_libs, required_osdi)
    out = {"pdk": str(pdk), "model_inputs": [], "osdi": [], "problems": []}
    for name, want in sorted(libs.items()):
        f = pdk / "models" / name
        got = sha256_file(f) if f.is_file() else None
        out["model_inputs"].append({"name": name, "sha256": got, "staged_source_sha256": want,
                                    "match": got == want})
        if got != want:
            out["problems"].append(f"models/{name} is not the file the fleet staged")
    for name, want in sorted(osdi.items()):
        f = pdk / "osdi" / name
        got = sha256_file(f) if f.is_file() else None
        out["osdi"].append({"name": name, "sha256": got, "runner_sha256": want, "match": got == want})
        if got != want:
            out["problems"].append(f"osdi/{name} is not the model the fleet runner loaded")
    return out


def engine_identity() -> dict:
    binary = shutil.which("ngspice")
    if not binary:
        return {"binary": None, "banner": "", "sha256": None}
    banner = subprocess.run([binary, "-v"], capture_output=True, text=True, timeout=60).stdout
    return {"binary": binary, "banner": banner.strip(), "sha256": sha256_file(binary)}


def real_solver(run_dir: Path) -> tuple:
    env = {k: v for k, v in os.environ.items() if not k.startswith("OMP_")}
    env["OMP_NUM_THREADS"] = "1"
    try:
        r = subprocess.run(["ngspice", "-b", "corner.cir"], cwd=run_dir, capture_output=True,
                           text=True, timeout=DECK_TIMEOUT_S, env=env)
    except subprocess.TimeoutExpired as exc:
        # TimeoutExpired carries partial output as bytes, even with text=True.
        log = b"".join(part or b"" for part in (exc.stdout, exc.stderr)).decode(errors="replace")
        return None, log + f"\nrf_followup: ngspice did not finish within {DECK_TIMEOUT_S} s"
    return r.returncode, r.stdout + r.stderr


# =============================================================================
# plan
# =============================================================================

def read_unresolved(reduction: Path) -> list[dict]:
    doc = json.loads(reduction.read_text())
    entries = (doc.get("control_comparison") or {}).get("unresolved")
    if not entries:
        raise SystemExit(f"rf_followup: {reduction} lists no unresolved control-replay value")
    return entries


def plan(column: str) -> list[tuple]:
    """(deck, solver, level, sequence) of every single-cell deck to solve for
    one unresolved value, in order."""
    if column not in COLUMNS:
        raise SystemExit(f"rf_followup: unsupported unresolved column {column!r} "
                         f"(supported: {', '.join(sorted(COLUMNS))})")
    sp = COLUMNS[column]["from_table"]
    runs = [("ref", "sparse", None, "as-run")]
    runs += [("ref", "klu", lv, "as-run") for lv in SP_KLU_LEVELS] if sp else \
            [("ref", "sparse", lv, "as-run") for lv in SP_SPARSE_LEVELS]
    runs += [("camp", "sparse", None, "as-run"), ("camp", "sparse", None, "op-first"),
             ("camp", "sparse", None, "source-stepping")]
    runs += [("camp", "sparse", lv, "as-run") for lv in (SP_SPARSE_LEVELS if sp else NF_SPARSE_LEVELS)]
    if sp:
        runs += [("camp", "klu", lv, "as-run") for lv in SP_KLU_LEVELS]
    return runs


def run_name(deck: str, solver: str, level: str | None, sequence: str) -> str:
    return "__".join((deck, solver, level or "default", sequence))


def build(entry: dict, ctx: dict, out_root: Path) -> dict:
    """Resolve every deck of one unresolved value: its text, its run directory
    and the committed and fleet evidence it must reproduce. Solves nothing."""
    label, temp, vdd = entry["corner_label"], float(entry["temp_c"]), float(entry["vdd_v"])
    column = entry["column"]
    stem = f"{CAMPAIGN_CASE}__{COLUMNS[column]['analysis']}"
    corner = find_corner(ctx["corners"] / f"{stem}.artifacts", label, temp, vdd)
    ref_stem = reference_stem(label, temp, vdd)
    ref_src = (ctx["ref_snapshots"] / f"{ref_stem}.spice").read_text()
    corner_src = (corner / "corner.cir").read_text()
    if sections(ref_src) != sections(corner_src):
        raise SystemExit(f"rf_followup: the reference deck and the corner deck load different PDK "
                         f"sections at {label}/{temp:g} C/{vdd:.2f} V: {sections(ref_src)} vs "
                         f"{sections(corner_src)}")
    if not re.search(rf"^\.options temp={temp:g} ", ref_src, re.M):
        raise SystemExit(f"rf_followup: reference deck {ref_stem} is not the {temp:g} C deck")
    report = json.loads((ctx["corners"] / f"{stem}.report.json").read_text())
    want = next(r["netlist_sha256"] for r in RED.CAMP.load_manifest(ctx["snapshot"])["requests"]
                if r["stem"] == stem)
    if sha256_file(ctx["snapshot"] / f"{stem}.spice") != want or report["environment"].get("netlist_sha256") != want:
        raise SystemExit(f"rf_followup: the snapshot netlist of {stem} is not the deck the fleet solved")
    cell = out_root / cell_dir_name(label, temp, vdd)
    runs = []
    for deck, solver, level, sequence in plan(column):
        run_dir = cell / column / run_name(deck, solver, level, sequence)
        if run_dir.exists():
            raise SystemExit(f"rf_followup: {run_dir} exists; a follow-up is written once (an "
                             "interrupted one leaves no results.json: remove its directory to rerun)")
        if deck == "ref":
            text = render_reference(ref_src, run_dir, ctx["pdk"], level, solver, column)
            init = "set num_threads=1\n"
        else:
            text = render_campaign(corner_src, ctx["snapshot"] / f"{stem}.spice", ctx["pdk"], level,
                                   solver, sequence)
            init = f"set num_threads=1\nset numdgt={FULL_DIGITS}\n"
        runs.append({"deck": deck, "solver": solver, "level": level, "sequence": sequence,
                     "name": run_name(deck, solver, level, sequence), "dir": run_dir, "text": text,
                     "init": init})
    ref_log = ctx["ref_corners"] / f"{ref_stem}.log"
    fleet_log = (corner / "ngspice.log").read_text()
    return {"entry": entry, "column": column, "cell": cell, "runs": runs, "ref_stem": ref_stem,
            "ref_dir": runs[0]["dir"], "report": report,
            "fleet_log": fleet_log, "fleet_values": printed_values(fleet_log),
            "committed": {"echoes": reference_echoes(ref_log.read_text()) if ref_log.is_file() else None,
                          "inband": ctx["ref_corners"] / f"{ref_stem}.inband.dat"}}


# =============================================================================
# solve and judge
# =============================================================================

def execute(built: dict, solver) -> list[dict]:
    """Solve one unresolved value's decks, one at a time."""
    rows = []
    names = COLUMNS[built["column"]]
    for r in built["runs"]:
        r["dir"].mkdir(parents=True)
        (r["dir"] / ".spiceinit").write_text(r["init"])
        (r["dir"] / "corner.cir").write_text(r["text"])
        rc, log = solver(r["dir"])
        (r["dir"] / "ngspice.log").write_text(log)
        vals = printed_values(log)
        q = quantity(vals, names["campaign"] if r["deck"] == "camp" else names["reference_full"])
        row = {k: r[k] for k in ("deck", "solver", "level", "sequence", "name")}
        paths = op_paths(log)
        if paths == ["newton"] and not finite(q):
            paths = ["no_result"]        # the deck printed no compared value and no homotopy note
        row.update(dir=r["dir"].relative_to(built["cell"].parent).as_posix(),
                   deck_sha256=hashlib.sha256(r["text"].encode()).hexdigest(),
                   exit_code=rc, op_paths=paths, quantity_db=q)
        if r["deck"] == "camp":
            row["values"] = vals
        else:
            row["echoes"] = reference_echoes(log)
            row["op"] = op_values(log)
        # ngspice-47 exits 1 after the reference deck's unsupported KLU noise
        # analysis. Its earlier S-parameter result is usable if it converged.
        before_error, marker, _ = log.partition(KLU_NOISE_ERROR)
        klu_noise_failure = (
            rc == 1 and r["deck"] == "ref" and r["solver"] == "klu"
            and names["from_table"] and marker
            and finite(printed_values(before_error).get("fu_s21_db_min")))
        row["usable"] = (finite(q) and all(p in USABLE_PATHS for p in row["op_paths"])
                         and (rc == 0 or bool(klu_noise_failure)))
        if row["usable"] and klu_noise_failure:
            row["note"] = ("exited non-zero after the compared value was printed: the noise analysis "
                           "does not run under KLU")
        rows.append(row)
    return rows


def stored_reference(built: dict, run: dict, inband: Path) -> float | None:
    """The reference deck's value for the column, stored the way the committed
    reference summary stores it; None when the deck did not produce it."""
    try:
        if COLUMNS[built["column"]]["from_table"]:
            return float(f"{table_s21_min_db(inband):.4f}")
        worst = max(float(line.split()[2]) for line in run["echoes"]["nf"])
        return float(RED._db4(RED._printed(worst)))
    except (OSError, ValueError, IndexError, ZeroDivisionError):
        return None


def reported_corner(report: dict, entry: dict) -> dict:
    """The report's corner object of one cell (its `process` is a label in
    fleet reports and an object in the offline fixtures)."""
    want = (entry["corner_label"], float(entry["temp_c"]), float(entry["vdd_v"]))
    for c in report["corners"]:
        label = c["process"]["name"] if isinstance(c["process"], dict) else c["process"]
        if (label, float(c["temperature_c"]), float(c["supply_v"]["vdd"])) == want:
            return c
    raise SystemExit(f"rf_followup: the campaign report has no corner {want[0]}/{want[1]:g} C/"
                     f"{want[2]:.2f} V")


def converged_value(column: str, rows: list[dict]) -> dict | None:
    """Choose the tightest agreeing pair of usable tight results.

    For noise only, if no usable tight reference exists, compare the
    campaign's usable levels with each other. The caller must also establish
    the default-path agreement before using that candidate for both decks.
    """
    solver = COLUMNS[column]["converged_solver"]
    camp = {r["level"]: r for r in rows if r["deck"] == "camp" and r["level"] and r["usable"]
            and r["solver"] == solver}
    ref = {r["level"]: r for r in rows if r["deck"] == "ref" and r["level"] and r["usable"]
           and r["solver"] == solver}
    paired = COLUMNS[column]["from_table"] or bool(ref)
    for lv in LEVELS_TIGHTEST_FIRST:
        c = camp.get(lv)
        if c is None:
            continue
        if paired:
            comparison = "paired_decks"
            other = ref.get(lv)
        else:
            comparison = "campaign_levels"
            other = min((r for level, r in camp.items() if level != lv),
                        key=lambda r: abs(r["quantity_db"] - c["quantity_db"]), default=None)
        if other is None:
            continue
        agreement = abs(other["quantity_db"] - c["quantity_db"])
        if agreement <= TIGHT_AGREEMENT_DB:
            return {"value_db": c["quantity_db"], "level": lv, "solver": solver,
                    "deck_agreement_db": agreement, "comparison": comparison,
                    "comparison_level": other["level"]}
    return None


def not_converged_reference(ref: dict, rows: list[dict]) -> dict:
    """Of the reference deck's runs that are not read as converged but printed
    a value: how far the compared value and the deck's own printed DC operating
    point moved from the default-tolerance run."""
    moved = [r for r in rows if r["deck"] == "ref" and not r["usable"] and finite(r["quantity_db"])]
    ops = []
    for r in moved:
        common = [k for k, v in ref["op"].items() if v and k in r["op"] and finite(r["op"][k])]
        if common:
            ops.append(max(abs(r["op"][k] - ref["op"][k]) / abs(ref["op"][k]) for k in common))
    return {"n": len(moved),
            "value_movement_db_max": max((abs(r["quantity_db"] - ref["quantity_db"]) for r in moved),
                                         default=None),
            "printed_op_movement_rel_max": max(ops, default=None)}


def judge(built: dict, rows: list[dict]) -> dict:
    entry, column = built["entry"], built["column"]
    names = COLUMNS[column]
    R = {r["name"]: r for r in rows}
    ref, camp = R[AS_RUN[0]], R[AS_RUN[1]]
    fleet = built["fleet_values"]
    replay = quantity(camp["values"], names["campaign"])
    inband = built["ref_dir"] / f"{built['ref_stem']}.inband.dat"
    committed = built["committed"]
    report_values = {m["name"]: m["value"]
                     for m in reported_corner(built["report"], entry)["measurements"]}
    checks = {
        "default_runs_completed": (ref["exit_code"] == 0 and camp["exit_code"] == 0
                                   and finite(ref["quantity_db"]) and finite(replay)),
        "reference_log_lines_identical": (committed["echoes"] is not None
                                          and ref["echoes"] == committed["echoes"]
                                          and len(ref["echoes"]["nf"]) == 3 and len(ref["echoes"]["op"]) == 1),
        "reference_value_at_stored_precision": stored_reference(built, ref, inband)
        == float(entry["reference_value"]),
        "fleet_log_values_reproduced": fleet_agreement(camp["values"], fleet)["reproduced"],
        "report_values_identical": (set(report_values) == set(fleet)
                                    and all(fleet_print(report_values[k]) == fleet_print(fleet[k])
                                            for k in fleet)),
        "replay_value_identical": fleet_print(replay) == fleet_print(float(entry["replay_value"])),
    }
    if names["from_table"]:
        checks["reference_inband_table_identical"] = (
            inband.is_file() and committed["inband"].is_file()
            and inband.read_bytes() == committed["inband"].read_bytes())
    tight = {f"{r['solver']}/{r['level']}": r["quantity_db"] for r in rows
             if r["deck"] == "camp" and r["level"]}
    out = {"corner_label": entry["corner_label"], "temp_c": entry["temp_c"], "vdd_v": entry["vdd_v"],
           "column": column, "replay_value": entry["replay_value"],
           "reference_value": entry["reference_value"],
           "job_id": built["report"]["environment"]["remote"].get("job_id"),
           "op_paths": {"reference": ref["op_paths"], "replay": camp["op_paths"]},
           "checks": checks, "checks_passed": all(checks.values()), "runs": rows,
           "fleet_agreement": fleet_agreement(camp["values"], fleet)}
    variants = {r["sequence"]: r for r in rows if r["deck"] == "camp" and not r["level"]}
    out["default_tolerance"] = {
        "reference_db": ref["quantity_db"], "replay_db": replay,
        "difference_db": replay - ref["quantity_db"],
        "campaign_deck_by_path_db": {k: r["quantity_db"] for k, r in variants.items()
                                     if finite(r["quantity_db"])},
        "reference_reproduced_on_campaign_deck_by": [
            sq for sq, r in variants.items() if sq != "as-run"
            and ref["usable"] and r["usable"]
            and abs(r["quantity_db"] - ref["quantity_db"]) <= PATH_REPRODUCTION_DB]}
    converged = converged_value(column, rows)
    if (converged and converged["comparison"] == "campaign_levels"
            and not out["default_tolerance"]["reference_reproduced_on_campaign_deck_by"]):
        converged = None
    out["tight"] = {"converged": converged, "campaign_deck_db": tight,
                    "reference_deck_db": {f"{r['solver']}/{r['level']}": r["quantity_db"] for r in rows
                                          if r["deck"] == "ref" and r["level"]},
                    "not_converged_runs": [r["name"] for r in rows if not r["usable"]],
                    "not_converged_reference_runs": not_converged_reference(ref, rows)}
    v = converged["value_db"] if converged else None
    out["residuals_db"] = {
        "reference_to_converged": None if v is None else ref["quantity_db"] - v,
        "replay_to_converged": None if v is None else replay - v}
    if not out["checks_passed"]:
        out["verdict"] = "invalid"
    elif converged is None:
        out["verdict"] = "undetermined"
    else:
        out["verdict"] = (
            "convergence_explains" if abs(out["residuals_db"]["reference_to_converged"])
            >= MIN_REFERENCE_SHARE * abs(out["default_tolerance"]["difference_db"]) else "not_explained")
    return out


# =============================================================================
# output
# =============================================================================

def fmt(x) -> str:
    return "n/a" if x is None or not finite(x) else f"{x:.9f}"


def sgn(x) -> str:
    return "n/a" if x is None or not finite(x) else f"{x:+.4e}"


def cell(e) -> str:
    return f"{e['corner_label']}/{e['temp_c']:g} C/{e['vdd_v']:.2f} V"


def paths_text(paths: list[str]) -> str:
    return f"{paths[0]} x{len(paths)}" if len(set(paths)) == 1 else " then ".join(paths)


def not_converged_text(x: dict) -> str:
    if not x["n"]:
        return ""
    return (f" In {x['n']} of them the reference deck still printed the compared value, moved by up to "
            f"{x['value_movement_db_max']:.1e} dB, while its own printed DC operating point moved by at "
            f"most {x['printed_op_movement_rel_max']:.1e} relative." if x["printed_op_movement_rel_max"]
            is not None else "")


def converged_text(e: dict) -> str:
    v = e["tight"]["converged"]
    if not v:
        return "not established"
    comparison = v.get("comparison", "paired_decks" if COLUMNS[e["column"]]["from_table"] else "campaign_levels")
    if comparison == "paired_decks":
        how = f"the two decks agree within {v['deck_agreement_db']:.1e} dB"
    else:
        level = (f" at reltol {v['comparison_level']}" if "comparison_level" in v else "")
        how = (f"another usable campaign level{level} agrees within {v['deck_agreement_db']:.1e} dB; "
               "the reference deck has no converged solve here")
    return f"**{fmt(v['value_db'])} dB** (`{v['solver']}`, reltol {v['level']}; {how})"


def jsonable(x):
    """`x` with every non-finite number replaced by null: results.json is strict
    JSON, and a deck that printed no value has none to report."""
    if isinstance(x, dict):
        return {k: jsonable(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [jsonable(v) for v in x]
    if isinstance(x, float) and not math.isfinite(x):
        return None
    return x


def markdown(doc: dict) -> str:
    eng = doc["engine"]
    L = [f"# Paired single-cell re-solves: {doc['record_id']}", "",
         "Diagnostic for the control replay's UNRESOLVED values (#58). One cell per deck, solved "
         "locally one at a time. No tolerance, reference number or reduction is changed, and the "
         "values stay UNRESOLVED in the reduction. Method: `sim/lna-core-envelope/rf_followup.py`.",
         "",
         f"Engine: {eng.get('version')} on the worker that ran this (binary sha256 "
         f"{(eng.get('sha256') or 'n/a')[:16]}); the fleet's binary sha256 is "
         f"{(eng.get('fleet', {}).get('sha256') or 'n/a')[:16]}"
         f"{'' if eng.get('binary_identical') else ' (a different build of the same version)'}. "
         f"PDK {doc['pdk']['pdk']}: {len(doc['pdk']['model_inputs'])} model inputs and "
         f"{len(doc['pdk']['osdi'])} OSDI models identical to those the fleet staged and loaded. "
         "SPARSE 1.3 unless a run is marked `klu`.", ""]
    for e in doc["entries"]:
        d, t, rr, fa = e["default_tolerance"], e["tight"], e["residuals_db"], e["fleet_agreement"]
        L += [f"## `{e['column']}` at {cell(e)} (batch job `{e['job_id']}`)", "",
              f"- Reference deck as committed: **{fmt(d['reference_db'])} dB** (stored "
              f"{e['reference_value']}); replay as the fleet solved it: **{fmt(d['replay_db'])} dB**; "
              f"difference replay - reference **{sgn(d['difference_db'])} dB**.",
              f"- DC operating point reached by: reference {paths_text(e['op_paths']['reference'])}; "
              f"replay {paths_text(e['op_paths']['replay'])}. At the same tolerance on the campaign "
              "deck: " + "; ".join(f"`{k}` {fmt(x)}" for k, x in d["campaign_deck_by_path_db"].items())
              + ". The reference value appears on the campaign deck with: "
              + (", ".join(d["reference_reproduced_on_campaign_deck_by"]) or "neither other path") + ".",
              "- Converged value V: " + converged_text(e) + ".",
              f"- Reference - V: **{sgn(rr['reference_to_converged'])} dB**; replay - V: "
              f"**{sgn(rr['replay_to_converged'])} dB**.",
              f"- Runs not read as converged (pseudo-transient op or failure), retained: "
              f"{len(t['not_converged_runs'])} of {len(e['runs'])}." + not_converged_text(
                  t["not_converged_reference_runs"]),
              f"- Verdict: **{e['verdict']}**.", "",
              "| run | how each op was reached | value (dB) | converged |", "|---|---|---:|---|"]
        for r in e["runs"]:
            L.append(f"| `{r['name']}` | {paths_text(r['op_paths'])} | {fmt(r['quantity_db'])} | "
                     f"{'yes' if r['usable'] else 'no'} |")
        L += ["", "Checks: " + "; ".join(f"{k} {v}" for k, v in e["checks"].items()) + ". "
              f"This engine prints {fa['n_identical_at_print_precision']} of the fleet's {fa['n']} "
              f"log values identically; the largest difference is {fa['max_abs_diff']:.1e} dB and the "
              f"largest relative one {fa['max_rel_diff']:.1e}. Every run directory holds its exact deck "
              "(`corner.cir`), `.spiceinit` and the full ngspice log.", ""]
    s = doc["summary"]
    L += [f"## Summary: convergence_explains {s['convergence_explains']}, not_explained "
          f"{s['not_explained']}, undetermined {s['undetermined']}, invalid {s['invalid']}", "",
          "Not claimed: a relaxed tolerance, a re-baselined reference, or any reading of a ratified "
          "row.", ""]
    return "\n".join(L)


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--reduction", required=True, help="a reduction summary.json listing unresolved values")
    p.add_argument("--snapshot-dir", required=True, help="campaign netlist-snapshots/<record-id>")
    p.add_argument("--corners-dir", required=True, help="campaign corners/<record-id>")
    p.add_argument("--reference-snapshots", required=True, help="lna-characterization netlist-snapshots/<id>")
    p.add_argument("--reference-corners", required=True, help="lna-characterization corners/<id>")
    p.add_argument("--pdk-root", required=True, help="directory holding ihp-sg13g2 (PDK_ROOT)")
    p.add_argument("--out-dir", required=True)
    p.add_argument("--plan", action="store_true", help="print the decks to solve and exit")
    a = p.parse_args(argv)
    out_dir = Path(a.out_dir).resolve()
    if (out_dir / "results.json").exists():
        print(f"rf_followup: {out_dir / 'results.json'} exists; a follow-up is written once",
              file=sys.stderr)
        return 2
    reduction = Path(a.reduction).resolve()
    ctx = {"snapshot": Path(a.snapshot_dir).resolve(), "corners": Path(a.corners_dir).resolve(),
           "ref_snapshots": Path(a.reference_snapshots).resolve(),
           "ref_corners": Path(a.reference_corners).resolve(),
           "pdk": Path(a.pdk_root).resolve() / "ihp-sg13g2" / "libs.tech" / "ngspice"}
    built = [build(e, ctx, out_dir) for e in read_unresolved(reduction)]
    n = sum(len(b["runs"]) for b in built)
    if n > MAX_DECKS:
        print(f"rf_followup: {n} single-cell decks exceed the cap of {MAX_DECKS}", file=sys.stderr)
        return 2
    if a.plan:
        print(json.dumps([{"cell": b["cell"].name, "column": b["column"], "decks": [r["name"] for r in b["runs"]]}
                          for b in built], indent=2))
        return 0
    if not shutil.which("ngspice"):
        print("rf_followup: ngspice not on PATH.", file=sys.stderr)
        return 2
    try:
        identity = pdk_identity(built, ctx["pdk"])
    except (OSError, ValueError) as exc:
        print(f"rf_followup: cannot verify PDK identity: {exc}", file=sys.stderr)
        return 2
    for x in identity["problems"]:
        print("rf_followup: this PDK is not the one the fleet staged: " + x, file=sys.stderr)
    if identity["problems"]:
        return 2
    engine = engine_identity()
    version = re.search(r"ngspice-\d+", engine["banner"])
    fleet = built[0]["report"]["environment"]["remote"]["worker_environment"]["simulator"]
    results = [judge(b, execute(b, real_solver)) for b in built]
    manifest = json.loads((ctx["snapshot"] / "campaign-manifest.json").read_text())
    doc = {"schema": SCHEMA, "record_id": manifest["record_id"], "manifest_git_sha": manifest["git_sha"],
           "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
           "engine": {**engine, "version": version.group(0) if version else None,
                      "fleet": {"version_banner": fleet["version_banner"],
                                "sha256": fleet["binary_sha256"]},
                      "binary_identical": engine["sha256"] == fleet["binary_sha256"]},
           "pdk": identity, "reduction": {"path": str(reduction), "sha256": sha256_file(reduction)},
           "n_decks": n, "entries": results}
    doc["summary"] = {v: sum(1 for e in results if e["verdict"] == v)
                      for v in ("convergence_explains", "not_explained", "undetermined", "invalid")}
    doc = jsonable(doc)          # the summary is rendered from exactly what results.json holds
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "results.json").write_text(json.dumps(doc, indent=2, sort_keys=True, allow_nan=False) + "\n")
    (out_dir / "summary.md").write_text(markdown(doc))
    for e in results:
        print(f"rf_followup: {e['column']} at {cell(e)}: {e['verdict']} (difference "
              f"{e['default_tolerance']['difference_db']:+.3e} dB)")
    print(f"rf_followup: wrote {out_dir / 'results.json'} and summary.md ({n} single-cell decks)")
    return 3 if doc["summary"]["invalid"] else 0


if __name__ == "__main__":
    sys.exit(main())
