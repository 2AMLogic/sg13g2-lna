# Source me with the caller's identity (issue #719):
#
#   source "${LAYOUT_DIR}/tools/report_publisher.sh" <runner-name>
#
# How a klt report becomes layout evidence, stated once for the two LVS
# entry points: layout/run_flow.sh (the curated deck's DRC, extraction and
# scoped and full LVS compares) and layout/run_lvs_runset.sh (the PDK's own
# KLayout runset, issue #230). Each used to carry its own copy of the
# sequence -- stage `klt <check> --format json` in a sibling .tmp file,
# record exit 3 ("ran, found violations/mismatch") like exit 0, rename the
# report into place, and for LVS bind its bytes to the inputs -- so a change
# to when a report becomes visible, or to which exits are recorded, needed
# the same edit in both. On any other exit the runner exits with klt's own
# status: nothing is published, the previous report and its sidecar entry
# stand, and the new output stays in the .tmp file.
#
# The caller must have set, and runs under `set -euo pipefail`, as the
# sourcing runners do:
#   LAYOUT_DIR   this layout/ directory, where lvs_identity.py lives
#   CELL_DIR     where klt runs and the reports are published
#   KLT_CMD      the klt invocation, as an array
# Each runner keeps its own prerequisites, klt release and KLayout pin, the
# KLT override, and the reference-generation step before its compare.
# <runner-name> prefixes every diagnostic.
#
# This file is sourced, not executed, so it has no shebang; the directive
# below tells shellcheck which dialect to assume.
# shellcheck shell=bash

LAYOUT_SCRIPT_NAME="${1:?report_publisher.sh: <runner-name> is required}"

# run_klt <out.json> <args...>: exit 0 and 3 are recorded runs. klt runs in
# CELL_DIR; a relative <out> is resolved against it, and a failure names the
# .tmp file as the caller named <out>. An LVS report is normalized while still
# staged, so the published path only ever receives the complete final bytes,
# in one rename.
run_klt() {
  local out="$1" named="$1"
  shift
  local rc=0
  [[ "${out}" == /* ]] || out="${CELL_DIR}/${out}"
  (cd "${CELL_DIR}" && "${KLT_CMD[@]}" "$@" --format json) > "${out}.tmp" || rc=$?
  if [[ ${rc} -ne 0 && ${rc} -ne 3 ]]; then
    echo "${LAYOUT_SCRIPT_NAME}: klt $1 failed (exit ${rc}); output left in ${named}.tmp" >&2
    exit "${rc}"
  fi
  if [[ "$1" == lvs ]] && ! drop_timing "${out}.tmp"; then
    echo "${LAYOUT_SCRIPT_NAME}: dropping the timing block failed; ${named} not replaced" >&2
    exit 1
  fi
  mv "${out}.tmp" "${out}"
  echo "${LAYOUT_SCRIPT_NAME}: klt $1 -> $(basename "${out}") (exit ${rc})"
}

# drop_timing <report.json>: remove the top-level wall-clock `timing` block
# klt writes from 0.10.15 on. klt's own --check and canonical view ignore it
# ("a measurement, never evidence"), and it would make two runs of one request
# differ byte for byte. A report without the block, or output that is not a
# JSON object, is left untouched. It rewrites in place, so run it on a staged
# file only, never on published evidence.
drop_timing() {
  local out="$1"
  [[ "${out}" == /* ]] || out="${CELL_DIR}/${out}"
  python3 -I -c '
import json, sys
path = sys.argv[1]
try:
    with open(path, encoding="utf-8") as fh:
        report = json.load(fh)
except ValueError:
    sys.exit(0)
if isinstance(report, dict) and report.pop("timing", None) is not None:
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(json.dumps(report, indent=2) + "\n")
' "${out}"
}

# run_lvs <report.json> <request.json>: run_klt, then (only on a successful
# invocation, exit 0 or recorded mismatch 3) bind the published report to the
# GDS / reference / request bytes it was produced from (issue #130).
run_lvs() {
  run_klt "$1" lvs "$2"
  python3 -I "${LAYOUT_DIR}/lvs_identity.py" "${CELL_DIR}" "$2" "$(basename "$1")"
}
