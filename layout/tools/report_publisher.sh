# Source me with the caller's identity (issue #719):
#
#   source "${LAYOUT_DIR}/tools/report_publisher.sh" <runner-name>
#
# run_flow.sh and the two PDK-runset runners stage klt stdout in a sibling
# .tmp file. Exits 0 and 3 are completed checks. For LVS, bind the staged
# bytes to the inputs before publishing the report and any generated
# request. On a tool failure, leave its stdout in .tmp and return its status.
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

# The three runners share the sidecar and the staging names. Hold the cell
# directory lock from input generation through publication.
exec {layout_lock_fd}<"${CELL_DIR}"
flock "${layout_lock_fd}"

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
  if [[ "$1" == lvs ]]; then
    if ! drop_timing "${out}.tmp"; then
      echo "${LAYOUT_SCRIPT_NAME}: dropping the timing block failed; ${named} not replaced" >&2
      exit 1
    fi
    python3 -I "${LAYOUT_DIR}/lvs_identity.py" "${CELL_DIR}" "$2" "${out##*/}" --publish
  else
    mv "${out}.tmp" "${out}"
  fi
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

# run_lvs <report.json> <request.json>: run_klt, which on a successful
# invocation (exit 0 or recorded mismatch 3) normalizes the staged report and
# binds it to the GDS / reference / request bytes it was produced from before
# publishing (issue #130). A generated request uses its .tmp sibling so klt
# resolves relative GDS and netlist paths exactly as it does when replaying
# the published request.
run_lvs() {
  run_klt "$1" lvs "$2"
}
