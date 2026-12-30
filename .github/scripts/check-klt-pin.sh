#!/usr/bin/env bash
# check-klt-pin.sh — keep every klt pin consistent across the sites that
# share it, so the skew of issue #100 cannot recur silently.
#
# Two pins (issue #310), each the release one part of the evidence chain
# depends on:
#
#   signoff  the release that grades the signoff: the pip install in
#            .github/workflows/signoff.yml (its home; run-local-checks.sh and
#            check-testbench-inventory.py read it there) and the klt-backed
#            self-tests that workflow runs. Restated by check-signoff.sh,
#            signoff/README.md and the signoff rows of README.md.
#   layout   the release that mints the cited layout evidence:
#            layout/run_flow.sh KLT_RELEASE (its home). Restated by
#            layout/run_native_drc.py (issue #185) and layout/README.md.
#
# They may differ, and do: the signoff pin moved to the first release with
# `--records` (0.10.14, issue #310) while the layout pin stays where the #680
# evaluation left it. So instead of one equality each pin is tied to the
# evidence that depends on it:
#   - the layout pin must be the release the committed layout evidence
#     records in layout/lna_core/klt_version.json (written by run_flow.sh) and
#     in the provenance.klt_version of every report that pin governs;
#   - the signoff pin must be the one the item-9 attestation inventory
#     declares (signoff/attest/item9.json pins.tools.klt), which
#     `klt signoff --attest 9` itself enforces against the running build.
#
# Every other site must name its own pin and no other. README.md names both,
# one per role: a line carrying a pin belongs to the layout pin when it names
# a `layout/` path, and to the signoff pin otherwise.
#
# The two PDK-runset compares (#230) each mint one report with their own
# release, KLT_RELEASE in layout/run_lvs_{runset,committed}.sh. It must equal
# that report's provenance.klt_version and the release README.md gives beside
# the script ("…run_lvs_….sh) produces with klt X").
#
# Also checks the KLayout engine pin KLAYOUT_PIN (issue #294) and the prose
# klayout-tools==/klayout== pins in README.md and layout/README.md (#320).
set -u
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
[ "${1:-}" = "--root" ] && [ -n "${2:-}" ] && ROOT="$2"
cd "$ROOT" || exit 1

# pins_of <file>: the distinct klayout-tools== pins a file names, one per line.
pins_of() { grep -o 'klayout-tools==[0-9][0-9.]*' "$1" 2>/dev/null | sort -u; }

# expect_pins <label> <file> <pin>: the file names exactly <pin>, or FAIL.
expect_pins() {
  local label="$1" file="$2" pin="$3" pins
  pins="$(pins_of "$file" | tr '\n' ' ')"
  [ "$pins" = "klayout-tools==$pin " ] || {
    echo "FAIL: $label pins '${pins:-nothing}', the $4 pin is $pin" >&2
    rc=1
  }
}

rc=0
# --- the layout pin: home, then the sites that restate it (issues #185, #294)
layout="$(sed -n 's/^KLT_RELEASE="\([0-9][0-9.]*\)"$/\1/p' layout/run_flow.sh)"
[ -n "$layout" ] || { echo "FAIL: no KLT_RELEASE in layout/run_flow.sh" >&2; exit 1; }
runner="$(sed -n 's/^KLT_RELEASE = "\([0-9][0-9.]*\)".*$/\1/p' layout/run_native_drc.py)"
[ -n "$runner" ] || { echo "FAIL: no KLT_RELEASE in layout/run_native_drc.py" >&2; rc=1; }
[ "$runner" = "$layout" ] || { echo "FAIL: layout/run_native_drc.py pins '${runner:-nothing}', layout/run_flow.sh KLT_RELEASE is $layout" >&2; rc=1; }
kflow="$(sed -n 's/^KLAYOUT_PIN="\([0-9][0-9.]*\)"$/\1/p' layout/run_flow.sh)"
[ -n "$kflow" ] || { echo "FAIL: no KLAYOUT_PIN in layout/run_flow.sh" >&2; rc=1; }
krunner="$(sed -n 's/^KLAYOUT_PIN = "\([0-9][0-9.]*\)".*$/\1/p' layout/run_native_drc.py)"
[ -n "$krunner" ] || { echo "FAIL: no KLAYOUT_PIN in layout/run_native_drc.py" >&2; rc=1; }
[ "$krunner" = "$kflow" ] || { echo "FAIL: layout/run_native_drc.py pins KLayout '${krunner:-nothing}', layout/run_flow.sh KLAYOUT_PIN is ${kflow:-nothing}" >&2; rc=1; }
# issue #339: the docstring restates the pin the same way; its f-string
# (klayout-tools=={KLT_RELEASE}) carries no literal version, so it registers
# no pin here.
expect_pins "layout/run_native_drc.py" layout/run_native_drc.py "$layout" layout
expect_pins "layout/README.md" layout/README.md "$layout" layout

# --- the signoff pin: home, then the sites that restate it (issues #320, #341)
signoff="$(grep -o 'klayout-tools==[0-9][0-9.]*' .github/workflows/signoff.yml 2>/dev/null | head -n 1 | sed 's/^klayout-tools==//')"
[ -n "$signoff" ] || { echo "FAIL: no klayout-tools== pin in .github/workflows/signoff.yml" >&2; exit 1; }
expect_pins ".github/workflows/signoff.yml" .github/workflows/signoff.yml "$signoff" signoff
expect_pins ".github/scripts/check-signoff.sh" .github/scripts/check-signoff.sh "$signoff" signoff
expect_pins "signoff/README.md" signoff/README.md "$signoff" signoff

# --- the runset runners' own pins: home, README.md prose (report: below)
declare -A own
for name in runset committed; do
  script="layout/run_lvs_$name.sh"
  own[$name]="$(sed -n 's/^KLT_RELEASE="\([0-9][0-9.]*\)"$/\1/p' "$script")"
  [ -n "${own[$name]}" ] || { echo "FAIL: no KLT_RELEASE in $script" >&2; rc=1; }
  said="$(grep -o "run_lvs_$name\.sh) produces with klt [0-9][0-9.]*" README.md | sed 's/.* //' | sort -u | tr '\n' ' ')"
  [ "$said" = "${own[$name]} " ] || {
    echo "FAIL: README.md says $script produces with klt '${said:-nothing}', its KLT_RELEASE is ${own[$name]:-nothing}" >&2
    rc=1
  }
done

# Check the fields the tools write and consume, including their JSON types.
python3 -I - "$layout" "$signoff" "${own[runset]}" "${own[committed]}" <<'PY' || rc=1
import json
import sys
from pathlib import Path

layout, signoff, runset, committed = sys.argv[1:]
cell = Path("layout/lna_core")
records = {
    cell / "klt_version.json": {
        "version": layout,
        "package_version": layout,
        "git_tag": f"v{layout}",
        "is_release": True,
        "reinstall_spec": f"klayout-tools=={layout}",
    },
    Path("signoff/attest/item9.json"): {"pins.tools.klt": signoff},
}
# The flow writes klt_version.json first. A partial run can leave the reports
# at an older release. Runset and committed-reference LVS have separate pins.
records[cell / "lvs_runset_report.json"] = {"provenance.klt_version": runset}
records[cell / "lvs_committed_report.json"] = {"provenance.klt_version": committed}
for report in ("drc", "extract", "lvs", "lvs_full", "erc", "native_drc"):
    records[cell / f"{report}_report.json"] = {"provenance.klt_version": layout}

errors = []
for path, fields in records.items():
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        errors.append(f"{path}: cannot read JSON: {exc}")
        continue
    for field, expected in fields.items():
        value = data
        for key in field.split("."):
            value = value.get(key) if isinstance(value, dict) else None
        if type(value) is not type(expected) or value != expected:
            errors.append(f"{path}: {field} is {value!r}, expected {expected!r}")

for error in errors:
    print(f"FAIL: {error}", file=sys.stderr)
sys.exit(bool(errors))
PY

# --- README.md names both pins, one per role (issues #320, #341). A line that
# carries a pin belongs to the layout pin when it names a `layout/` path, and
# to the signoff pin otherwise; both roles must appear, so the README cannot
# silently stop documenting either pin.
saw_signoff=0; saw_layout=0
while IFS= read -r line; do
  case "$line" in
    *klayout-tools==*) ;;
    *) continue ;;
  esac
  if printf '%s\n' "$line" | grep -q 'layout/'; then
    saw_layout=1; want="$layout"; role="layout"
  else
    saw_signoff=1; want="$signoff"; role="signoff"
  fi
  got="$(printf '%s\n' "$line" | grep -o 'klayout-tools==[0-9][0-9.]*' | sort -u | tr '\n' ' ')"
  [ "$got" = "klayout-tools==$want " ] || {
    echo "FAIL: README.md names '$got' in a $role line; the $role pin is $want" >&2
    rc=1
  }
done < README.md
[ "$saw_signoff" -eq 1 ] || { echo "FAIL: README.md does not name the signoff klt pin" >&2; rc=1; }
[ "$saw_layout" -eq 1 ] || { echo "FAIL: README.md does not name the layout klt pin" >&2; rc=1; }
# The two READMEs also carry the KLayout engine pin in prose (…pip install
# klayout==…). 'klayout==' never matches 'klayout-tools==', so this loop is
# independent of the pin loops above.
for f in README.md layout/README.md; do
  kpins="$(grep -o 'klayout==[0-9][0-9.]*' "$f" | sort -u | tr '\n' ' ')"
  [ "$kpins" = "klayout==$kflow " ] || {
    echo "FAIL: $f pins KLayout '${kpins:-nothing}', layout/run_flow.sh KLAYOUT_PIN is $kflow" >&2
    rc=1
  }
done
[ "$rc" -eq 0 ] && echo "ok: klt pins are consistent (signoff $signoff, layout $layout)"
exit "$rc"
