#!/usr/bin/env bash
# Output-match adjustment study at the capacitor corners (issue #740): see
# drawn_match.py. Every grid goes to the Spot batch fleet; a failed submit is
# reported, never run locally.
#
#   run_lna_drawn_match.sh                  stage 1, select, stage 2, reduce
#   run_lna_drawn_match.sh --resume <id>    submit only the members without a
#                                           complete report, then continue
#   run_lna_drawn_match.sh --reduce <id>    reduce only
#   LNA_DRAWN_CAPACITY_WAIT_S=<s>           batch capacity wait (default 600)
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SIM_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"
# shellcheck source-path=SCRIPTDIR
# shellcheck source=../env.sh
source "${SIM_DIR}/env.sh"
# shellcheck source=campaign_requests.sh
source "${SCRIPT_DIR}/campaign_requests.sh"

lna_collect_set() {
  python3 -I "${SCRIPT_DIR}/drawn_match.py" collect-set --snapshots-dir "${SNAPSHOTS_OUT}" "$@"
}

MODE=run
if [[ $# -eq 2 && ( "$1" == "--resume" || "$1" == "--reduce" ) && "$2" =~ ^[A-Za-z0-9][A-Za-z0-9._-]*$ ]]; then
  MODE="${1#--}"
  RECORD_ID="$2"
elif [[ $# -gt 0 ]]; then
  echo "usage: run_lna_drawn_match.sh [--resume <record-id> | --reduce <record-id>]" >&2
  exit 2
fi

KLT_VERSION="$(klt --version 2>&1 | head -1)"
python3 -I "${SCRIPT_DIR}/lna_variant_campaign.py" check-client --campaign klt_drawn_passives \
  --runner run_lna_drawn_match.sh -- "${KLT_VERSION}" || exit 3

export KLT_SIM_BACKEND=batch
# shellcheck disable=SC2034  # read by campaign_requests.sh
EFFECTIVE_BACKEND="batch"
# shellcheck disable=SC2034
CAPACITY_WAIT="${LNA_DRAWN_CAPACITY_WAIT_S:-600}"
FAILED=()

if [[ "${MODE}" == "run" ]]; then
  sim_require_pdk run_lna_drawn_match.sh --osdi
  sim_record_paths
  mkdir -p "${CORNERS_OUT}"
  python3 -I "${SCRIPT_DIR}/drawn_match.py" gen --outdir "${SNAPSHOTS_OUT}"
else
  SIM_SCRIPT_NAME=run_lna_drawn_match.sh
  SNAPSHOTS_OUT="${SCRIPT_DIR}/netlist-snapshots/${RECORD_ID}"
  CORNERS_OUT="${SCRIPT_DIR}/corners/${RECORD_ID}"
  RECORDS_DIR="${SCRIPT_DIR}/records"
  [[ -d "${SNAPSHOTS_OUT}" && -d "${CORNERS_OUT}" ]] || {
    echo "run_lna_drawn_match.sh: no campaign ${RECORD_ID}" >&2
    exit 4
  }
  # A campaign committed before its record carries no PDK sidecar: write it
  # from this submitting host (the reducer separately checks that every fleet
  # report loaded the same model files).
  if [[ ! -e "${RECORDS_DIR}/${RECORD_ID}.pdk-provenance.json" ]]; then
    sim_require_pdk run_lna_drawn_match.sh --osdi
    (set -o noclobber
     printf '%s\n' "${SIM_PDK_PROVENANCE_JSON}" > "${RECORDS_DIR}/${RECORD_ID}.pdk-provenance.json")
  fi
fi
echo "run_lna_drawn_match.sh: record ${RECORD_ID}; klt ${KLT_VERSION}; backend batch"

# submit_stage <1|2>: the stage's members that have no complete report.
submit_stage() {
  local missing stem n=1 evidence="stage$1"
  missing="$(python3 -I "${SCRIPT_DIR}/drawn_match.py" missing --stage "$1" \
    --corners-dir "${CORNERS_OUT}" --snapshots-dir "${SNAPSHOTS_OUT}")"
  local -a requests=()
  while IFS= read -r stem; do
    [[ -z "${stem}" ]] || requests+=("${SNAPSHOTS_OUT}/${stem}.request.json")
  done <<< "${missing}"
  [[ ${#requests[@]} -gt 0 ]] || return 0
  while [[ -e "${CORNERS_OUT}/${evidence}.stderr.log" ]]; do
    n=$((n + 1))
    evidence="stage$1-resume${n}"
  done
  lna_run_batch_set "${CORNERS_OUT}/${evidence}" "${evidence}" 6 3 "${requests[@]}"
}

if [[ "${MODE}" != "reduce" ]]; then
  # One submitter per record.
  exec 9<"${CORNERS_OUT}"
  flock -n 9 || { echo "run_lna_drawn_match.sh: record ${RECORD_ID} is in use" >&2; exit 4; }
  submit_stage 1
  if [[ ! -f "${SNAPSHOTS_OUT}/final.json" ]]; then
    python3 -I "${SCRIPT_DIR}/drawn_match.py" select --corners-dir "${CORNERS_OUT}" \
      --out "${SNAPSHOTS_OUT}/final.json"
  fi
  python3 -I "${SCRIPT_DIR}/drawn_match.py" gen-final --outdir "${SNAPSHOTS_OUT}"
  submit_stage 2
  if [[ ${#FAILED[@]} -gt 0 ]]; then
    echo "run_lna_drawn_match.sh: requests that exited non-zero: ${FAILED[*]} (reducing anyway)" >&2
  fi
fi

python3 -I "${SCRIPT_DIR}/drawn_match.py" reduce --corners-dir "${CORNERS_OUT}" \
  --snapshots-dir "${SNAPSHOTS_OUT}" --records-dir "${RECORDS_DIR}" --record-id "${RECORD_ID}" \
  --runner-version "${KLT_VERSION}"
