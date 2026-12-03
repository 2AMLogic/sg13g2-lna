#!/usr/bin/env python3
"""Generate the issue-231 ratified-row `klt sim` corner-envelope requests.

Reads the ratified row limits from ``spec/ratified-rows.json`` (never
retyped into this script) and the committed matched-DUT benches from a
reference ``netlist-snapshots`` record, then emits into a snapshot directory
that is new, empty, or contains only identical decks (``sim/`` is append-only):

===========================  =========================================
request                      ratified rows graded (measurement, limits)
===========================  =========================================
``matched_op.request``       ``power`` (pdc < 10 mW), ``ic1`` (<= 4.5 mA)
``matched_sp_band.request``  ``gain`` (S21 > 15 dB), ``s11`` (< -10 dB), ``s22`` (< -10 dB)
``matched_sp_stab.request``  ``mu`` (mu > 1), ``negres`` (max|S11|, max|S22| < 1)
``matched_noise.request``    ``nf`` (nf290 < 1.5 dB)
===========================  =========================================

The corner box is the full ratified box of ``spec/target-spec.md``
"Verification corners" narrowed to its three real HBT sections --
process ``{typ, bcs, wcs}`` x temperature ``{-40, 27, 125}`` C x supply
``{1.62, 1.80, 1.98}`` V = 27 cells per analysis. The ratified ``sf``/``fs``
labels are documented duplicates of ``typ`` at the HBT (the binding device
here) and are not separate corners in these envelopes; the mos-section-only
difference they carry is covered by the committed 45-cell records.

Every measurement expression, analysis and option is copied verbatim from
the reference request; the generator only replaces the corner box and
injects ``limits`` / ``spec_row`` on the graded measurements, validating
every injected limit against the parsed ratified row (comparator, limit,
unit) with exact decimal arithmetic. ``nf290_db_worst`` carries its limit
but no ``spec_row`` tag: the row is expected to fail (issue #58), and the
tag would be redundant here, not protective. ``klt signoff``'s
derived-coverage path does drop a *failing* tagged measurement from
``row_sources``, but the row's coverage comes from the manifest
citation's ``rows`` declaration (``rows: ["nf"]``), not from the
measurement tag -- verified with the pinned ``klayout-tools==0.9.2``
render (issue #363): the ``signoff`` output is byte-identical with and
without the tag, ``uncovered_rows`` stays empty either way, and the
failing envelope keeps item 5 ``unmet`` either way.

Usage::

    python3 -I sim/lna-characterization/gen_spec_envelopes.py \
        --ref-dir sim/lna-characterization/netlist-snapshots/<record-id> \
        --out-dir sim/lna-characterization/netlist-snapshots/<new-record-id>

Exit 0 on success, 1 on any validation or refusal.
"""

import argparse
import copy
import json
import math
import sys
from decimal import Decimal, DecimalException
from pathlib import Path

# Analysis stem -> [(measurement name, ratified row id, spec_row tag or None,
# expected measurement unit as declared in the reference request)].
GRADED = {
    "matched_op": [
        ("pdc", "power", "power", "W"),
        ("ic1", "ic1", "ic1", "A"),
    ],
    "matched_sp_band": [
        ("s21_db_min", "gain", "gain", "dB"),
        ("s11_db_worst", "s11", "s11", "dB"),
        ("s22_db_worst", "s22", "s22", "dB"),
    ],
    "matched_sp_stab": [
        ("mu_min", "mu", "mu", None),
        ("s11_mag_max", "negres", "negres", None),
        ("s22_mag_max", "negres", "negres", None),
    ],
    "matched_noise": [
        # Honest limit, no spec_row tag (redundant here; see module
        # docstring).
        ("nf290_db_worst", "nf", None, "dB"),
    ],
}

REQUEST_STEMS = ("matched_op", "matched_sp_band", "matched_sp_stab", "matched_noise")

PROCESS_NAMES = ("typ", "bcs", "wcs")
SUPPLY_V = [1.62, 1.80, 1.98]
TEMPERATURE_C = [-40, 27, 125]

# Unit the ratified limit is written in -> (Decimal scale, measurement unit).
# dB and the dimensionless stability rows pass through unscaled.
UNIT_SCALE = {
    "dB": (Decimal("1"), None),
    "1": (Decimal("1"), None),
    "mW": (Decimal("1e-3"), "W"),
    "mA": (Decimal("1e-3"), "A"),
}


def read_object(path):
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise SystemExit(f"{path}: {exc}")
    if not isinstance(data, dict):
        raise SystemExit(f"{path}: expected a JSON object")
    return data


def index_entries(entries, key, label):
    if not isinstance(entries, list):
        raise SystemExit(f"{label}: expected an array")
    indexed = {}
    for entry in entries:
        if not isinstance(entry, dict) or not isinstance(entry.get(key), str):
            raise SystemExit(f"{label}: expected an object with a string {key}")
        indexed[entry[key]] = entry
    return indexed


def load_ratified(root):
    """spec/ratified-rows.json -> {row_id: row dict}."""
    path = root / "spec" / "ratified-rows.json"
    return index_entries(read_object(path).get("rows"), "id", f"{path}: rows")


def limits_for(row):
    """Ratified comparator/limit/unit -> (klt sim limits dict, measurement unit)."""
    comparator, unit = row.get("comparator"), row.get("unit")
    if not isinstance(unit, str) or unit not in UNIT_SCALE:
        raise SystemExit(f"ratified row {row['id']}: unsupported unit {unit!r}")
    scale, measured_unit = UNIT_SCALE[unit]
    try:
        value = float(Decimal(str(row.get("limit"))) * scale)
    except DecimalException:
        raise SystemExit(f"ratified row {row['id']}: invalid limit {row.get('limit')!r}")
    if not math.isfinite(value):
        raise SystemExit(f"ratified row {row['id']}: non-finite limit {row.get('limit')!r}")
    if comparator == ">":
        key = "min"
    elif comparator in ("<", "≤"):
        key = "max"
    else:
        raise SystemExit(f"ratified row {row['id']}: unsupported comparator {comparator!r}")
    return {"limits": {key: value}}, measured_unit


def build_request(ref_req, rows, stem):
    """One reference request -> the envelope request (validated, deep-copied)."""
    req = copy.deepcopy(ref_req)
    source = f"{stem}.request.json"
    if not isinstance(req, dict) or not isinstance(req.get("corners"), dict):
        raise SystemExit(f"{source}: expected a corners object")
    process = index_entries(req["corners"].get("process"), "name", f"{source}: corners.process")
    missing = [n for n in PROCESS_NAMES if n not in process]
    if missing:
        raise SystemExit(f"reference request lacks ratified process corners: {missing}")
    req["corners"] = {
        "process": [process[n] for n in PROCESS_NAMES],
        "supply_v": {"vdd": list(SUPPLY_V)},
        "temperature_c": list(TEMPERATURE_C),
    }
    by_name = index_entries(req.get("measurements"), "name", f"{source}: measurements")
    for meas_name, row_id, tag, expect_unit in GRADED[stem]:
        if row_id not in rows:
            raise SystemExit(f"ratified-rows.json: missing row {row_id}")
        row = rows[row_id]
        if row.get("status") != "ratified":
            raise SystemExit(f"row {row_id}: not ratified, refusing to grade it")
        meas = by_name.get(meas_name)
        if meas is None:
            raise SystemExit(f"{stem}: reference request has no measurement {meas_name}")
        if meas.get("unit") != expect_unit:
            raise SystemExit(
                f"{stem}.{meas_name}: unit {meas.get('unit')!r} != expected {expect_unit!r}")
        limits, measured_unit = limits_for(row)
        if measured_unit is not None and expect_unit != measured_unit:
            raise SystemExit(
                f"row {row_id}: ratified unit {row['unit']} scales to {measured_unit}, "
                f"measurement declares {expect_unit}")
        if "limits" in meas or "spec_row" in meas:
            raise SystemExit(f"{stem}.{meas_name}: reference measurement already graded")
        meas.update(limits)
        if tag is not None:
            meas["spec_row"] = tag
    return req


def generate(root, ref, out):
    if not ref.is_dir():
        raise SystemExit(f"ref dir not found: {ref}")
    expected = {f"{s}.spice" for s in REQUEST_STEMS} | {f"{s}.request.json" for s in REQUEST_STEMS}
    if out.exists():
        strays = sorted(p.name for p in out.iterdir() if p.name not in expected)
        if strays:
            raise SystemExit(f"refusing out dir {out}: unrelated entries {strays} (sim/ is append-only)")
    rows = load_ratified(root)
    new_decks = {}
    requests = {}
    for stem in REQUEST_STEMS:
        deck, request = out / f"{stem}.spice", out / f"{stem}.request.json"
        if request.exists() or request.is_symlink():
            raise SystemExit(f"refusing to overwrite {request} (sim/ is append-only)")
        deck_bytes = (ref / deck.name).read_bytes()
        if deck.exists() or deck.is_symlink():
            if deck.read_bytes() != deck_bytes:
                raise SystemExit(f"refusing to replace non-identical deck {deck}")
        else:
            new_decks[deck] = deck_bytes
        requests[request] = build_request(read_object(ref / request.name), rows, stem)

    out.mkdir(parents=True, exist_ok=True)
    for path, deck_bytes in new_decks.items():
        with path.open("xb") as deck_file:
            deck_file.write(deck_bytes)
    for path, req in requests.items():
        with path.open("x", encoding="utf-8") as request_file:
            request_file.write(json.dumps(req, indent=2) + "\n")
        print(f"wrote {path}")

    n_cells = len(PROCESS_NAMES) * len(SUPPLY_V) * len(TEMPERATURE_C)
    print(f"corner box: {len(PROCESS_NAMES)} process x {len(SUPPLY_V)} supply x "
          f"{len(TEMPERATURE_C)} temperature = {n_cells} cells per analysis")
    print("limits source: spec/ratified-rows.json (validated, not retyped)")


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--ref-dir", required=True, type=Path,
                    help="reference netlist-snapshots record dir (committed matched decks+requests)")
    ap.add_argument("--out-dir", required=True, type=Path,
                    help="new snapshot directory (may contain identical decks)")
    args = ap.parse_args()
    try:
        generate(Path(__file__).resolve().parents[2], args.ref_dir, args.out_dir)
    except OSError as exc:
        raise SystemExit(str(exc))
    return 0


if __name__ == "__main__":
    sys.exit(main())
