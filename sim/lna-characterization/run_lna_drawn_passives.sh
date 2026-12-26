#!/usr/bin/env bash
# Drawn-passive variant campaign (issue #707): the matched LNA with its drawn
# rppd/rhigh/cap_cmim devices, over the 27 graded corners x resistor and
# capacitor corners, plus the unmodified netlist as control.
#
#   sim/lna-characterization/run_lna_drawn_passives.sh                  run + reduce
#   sim/lna-characterization/run_lna_drawn_passives.sh --resume <id>   resubmit the
#                       members that have no report (capacity refusals), then reduce
#   sim/lna-characterization/run_lna_drawn_passives.sh --reduce <id>   reduce only
#
# The full grid always goes to the Spot batch fleet, whatever KLT_SIM_BACKEND
# says (the smoke follows it, default local); a failed submit is reported, never
# replaced by a local grid. One process at a time works on a record (a lock on
# its corners directory, held to the end). --resume submits only
# what a refused launch left without a report, never a member already run, and
# keeps its own artifact directory, envelope, log and failure list under the
# next free resume<N>-* name. Completed member reports are recovered first.
#   LNA_DRAWN_SMOKE=1   nominal cell, typ/typ only (plumbing check, no record)
#   LNA_DRAWN_CAPACITY_WAIT_S=<s>  batch capacity wait (default 600)
#
# Reduction is not masked by a failed request: the reports and logs are kept and
# the reducer runs; it writes the record only if every gate holds (reporting
# drawn cells ngspice could not solve as such), and the script exits non-zero at
# the end. The provenance is stored only with a written record. --reduce rewrites a committed
# campaign's record from its reports with the provenance bullets the run
# stored in netlist-snapshots/<id>/provenance.md, so it reproduces them.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SIM_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"
# shellcheck source-path=SCRIPTDIR
# shellcheck source=../env.sh
source "${SIM_DIR}/env.sh"
# shellcheck source=campaign_requests.sh
source "${SCRIPT_DIR}/campaign_requests.sh"

# Only promote members that contain the requested grid and worker evidence.
lna_collect_set() {
  python3 -I "${SCRIPT_DIR}/drawn_passives.py" collect-set --snapshots-dir "${SNAPSHOTS_OUT}" "$@"
}

usage() {
  echo "usage: run_lna_drawn_passives.sh [--resume <record-id> | --reduce <record-id>]" >&2
  exit 2
}

MODE=run
REDUCE_ID=""
if [[ "${1:-}" == "--resume" || "${1:-}" == "--reduce" ]]; then
  [[ $# -eq 2 && -n "$2" ]] || usage
  MODE="${1#--}"
  REDUCE_ID="$2"
  [[ "${REDUCE_ID}" =~ ^[A-Za-z0-9][A-Za-z0-9._-]*$ ]] || {
    echo "run_lna_drawn_passives.sh: invalid record id: ${REDUCE_ID}" >&2
    exit 2
  }
elif [[ $# -gt 0 ]]; then
  usage
fi

KLT_VERSION="$(klt --version 2>&1 | head -1)"
python3 -I "${SCRIPT_DIR}/lna_variant_campaign.py" check-client --campaign klt_drawn_passives \
  --runner run_lna_drawn_passives.sh -- "${KLT_VERSION}" || exit 3

if [[ "${MODE}" != "reduce" ]]; then
  sim_require_pdk run_lna_drawn_passives.sh --osdi
  for f in "${SG13G2_NGSPICE_MODELS}"/{cornerRES,resistors_mod,cornerCAP,capacitors_mod}.lib "${OSDI_DIR}/r3_cmc.osdi"; do
    [[ -f "${f}" ]] || { echo "run_lna_drawn_passives.sh: ${f} not found" >&2; exit 3; }
  done
fi

# Only the single-cell smoke may run locally.
if [[ "${MODE}" != "run" || -z "${LNA_DRAWN_SMOKE:-}" ]]; then
  export KLT_SIM_BACKEND=batch
fi
EFFECTIVE_BACKEND="${KLT_SIM_BACKEND:-local}"
# shellcheck disable=SC2034  # read by campaign_requests.sh
CAPACITY_WAIT="${LNA_DRAWN_CAPACITY_WAIT_S:-600}"
FAILED=()

# Blocks until no other process holds this record; released when this one exits.
lock_record() {
  exec 9<"${CORNERS_OUT}"
  python3 -I -c 'import fcntl; fcntl.flock(9, fcntl.LOCK_EX)'
}

if [[ "${MODE}" != "run" ]]; then
  # An existing campaign's three reserved locations.
  RECORD_ID="${REDUCE_ID}"
  SNAPSHOTS_OUT="${SCRIPT_DIR}/netlist-snapshots/${RECORD_ID}"
  CORNERS_OUT="${SCRIPT_DIR}/corners/${RECORD_ID}"
  RECORDS_DIR="${SCRIPT_DIR}/records"
  for d in "${SNAPSHOTS_OUT}" "${CORNERS_OUT}"; do
    [[ -d "${d}" ]] || { echo "run_lna_drawn_passives.sh: no campaign at ${d}" >&2; exit 4; }
  done
  lock_record
fi

if [[ "${MODE}" == "resume" ]]; then
  # The lock covers validation, recovery, submission and record publication.
  missing_stems="$(python3 -I "${SCRIPT_DIR}/drawn_passives.py" resume-check \
    --snapshots-dir "${SNAPSHOTS_OUT}" --corners-dir "${CORNERS_OUT}")"
  MISSING=()
  while IFS= read -r stem; do
    [[ -z "${stem}" ]] || MISSING+=("${SNAPSHOTS_OUT}/${stem}.request.json")
  done <<< "${missing_stems}"
  echo "run_lna_drawn_passives.sh: resuming record ${RECORD_ID} (${#MISSING[@]} request(s) without a report); klt ${KLT_VERSION}; backend ${EFFECTIVE_BACKEND}"
  if [[ ${#MISSING[@]} -gt 0 ]]; then
    # Reserve the next attempt name, including artifact-only interrupted runs.
    n=1
    while :; do
      EVIDENCE=resume
      (( n > 1 )) && EVIDENCE="resume${n}"
      if ! compgen -G "${CORNERS_OUT}/${EVIDENCE}-*" >/dev/null && [[ ! -e "${CORNERS_OUT}/${EVIDENCE}.stderr.log" ]]; then
        break
      fi
      n=$((n + 1))
    done
    echo "run_lna_drawn_passives.sh: submission evidence ${CORNERS_OUT}/${EVIDENCE}-*"
    lna_run_batch_set "${CORNERS_OUT}/${EVIDENCE}-set" "${EVIDENCE}" "${#MISSING[@]}" 3 "${MISSING[@]}"
  fi
elif [[ "${MODE}" == "run" ]]; then
  sim_record_paths
  mkdir -p "${CORNERS_OUT}"
  lock_record
  GEN_ARGS=(--outdir "${SNAPSHOTS_OUT}")
  [[ -n "${LNA_DRAWN_SMOKE:-}" ]] && GEN_ARGS+=(--smoke)
  python3 -I "${SCRIPT_DIR}/drawn_passives.py" gen "${GEN_ARGS[@]}"

  echo "run_lna_drawn_passives.sh: record ${RECORD_ID}; klt ${KLT_VERSION}; backend ${EFFECTIVE_BACKEND}"
  lna_run_requests "" 7 3
  if [[ ${#FAILED[@]} -gt 0 ]]; then
    echo "run_lna_drawn_passives.sh: requests that exited non-zero: ${FAILED[*]} (reducing anyway; see the record)" >&2
  fi
  if [[ -n "${LNA_DRAWN_SMOKE:-}" ]]; then
    [[ ${#FAILED[@]} -gt 0 ]] && exit 1
    echo "run_lna_drawn_passives.sh: smoke done (no record)"
    exit 0
  fi
fi

python3 -I "${SCRIPT_DIR}/drawn_passives.py" reduce --corners-dir "${CORNERS_OUT}" \
  --snapshots-dir "${SNAPSHOTS_OUT}" --records-dir "${RECORDS_DIR}" --record-id "${RECORD_ID}" \
  --runner-version "${KLT_VERSION}" || exit 1
if [[ ${#FAILED[@]} -gt 0 ]]; then
  echo "run_lna_drawn_passives.sh: failed requests: ${FAILED[*]}" >&2
  exit 1
fi
