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
# .tmp file as the caller named <out>.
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
    python3 -I "${LAYOUT_DIR}/lvs_identity.py" "${CELL_DIR}" "$2" "${out##*/}" --publish
  else
    mv "${out}.tmp" "${out}"
  fi
  echo "${LAYOUT_SCRIPT_NAME}: klt $1 -> $(basename "${out}") (exit ${rc})"
}

# A generated request uses its .tmp sibling so klt resolves relative GDS
# and netlist paths exactly as it does when replaying the published request.
run_lvs() {
  run_klt "$1" lvs "$2"
}
