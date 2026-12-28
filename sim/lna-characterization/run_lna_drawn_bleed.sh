#!/usr/bin/env bash
# Rbleed drawing comparison (issue #732): see drawn_bleed.py. The grid always
# goes to the Spot batch fleet; a failed submit is reported, never run locally.
#
#   run_lna_drawn_bleed.sh                  run + reduce
#   run_lna_drawn_bleed.sh --resume <id>    submit the members without a
#                                           complete report, then reduce
#   run_lna_drawn_bleed.sh --reduce <id>    reduce only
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
  python3 -I "${SCRIPT_DIR}/drawn_bleed.py" collect-set --snapshots-dir "${SNAPSHOTS_OUT}" "$@"
}

MODE=run
if [[ $# -eq 2 && ( "$1" == "--resume" || "$1" == "--reduce" ) && "$2" =~ ^[A-Za-z0-9][A-Za-z0-9._-]*$ ]]; then
  MODE="${1#--}"
  RECORD_ID="$2"
elif [[ $# -gt 0 ]]; then
  echo "usage: run_lna_drawn_bleed.sh [--resume <record-id> | --reduce <record-id>]" >&2
  exit 2
fi

KLT_VERSION="$(klt --version 2>&1 | head -1)"
python3 -I "${SCRIPT_DIR}/lna_variant_campaign.py" check-client --campaign klt_drawn_passives \
  --runner run_lna_drawn_bleed.sh -- "${KLT_VERSION}" || exit 3

export KLT_SIM_BACKEND=batch
# shellcheck disable=SC2034  # read by campaign_requests.sh
EFFECTIVE_BACKEND="batch"
# shellcheck disable=SC2034
CAPACITY_WAIT="${LNA_DRAWN_CAPACITY_WAIT_S:-600}"
FAILED=()

if [[ "${MODE}" == "run" ]]; then
  sim_require_pdk run_lna_drawn_bleed.sh --osdi
  sim_record_paths
  mkdir -p "${CORNERS_OUT}"
  python3 -I "${SCRIPT_DIR}/drawn_bleed.py" gen --outdir "${SNAPSHOTS_OUT}"
else
  SIM_SCRIPT_NAME=run_lna_drawn_bleed.sh
  SNAPSHOTS_OUT="${SCRIPT_DIR}/netlist-snapshots/${RECORD_ID}"
  CORNERS_OUT="${SCRIPT_DIR}/corners/${RECORD_ID}"
  RECORDS_DIR="${SCRIPT_DIR}/records"
  [[ -d "${SNAPSHOTS_OUT}" && -d "${CORNERS_OUT}" ]] || {
    echo "run_lna_drawn_bleed.sh: no campaign ${RECORD_ID}" >&2
    exit 4
  }
fi
echo "run_lna_drawn_bleed.sh: record ${RECORD_ID}; klt ${KLT_VERSION}; backend batch"

if [[ "${MODE}" != "reduce" ]]; then
  # One submitter per record.
  exec 9<"${CORNERS_OUT}"
  flock -n 9 || { echo "run_lna_drawn_bleed.sh: record ${RECORD_ID} is in use" >&2; exit 4; }
  missing="$(python3 -I "${SCRIPT_DIR}/drawn_bleed.py" missing \
    --corners-dir "${CORNERS_OUT}" --snapshots-dir "${SNAPSHOTS_OUT}")"
  REQUESTS=()
  while IFS= read -r stem; do
    [[ -z "${stem}" ]] || REQUESTS+=("${SNAPSHOTS_OUT}/${stem}.request.json")
  done <<< "${missing}"
  if [[ ${#REQUESTS[@]} -gt 0 ]]; then
    n=1
    EVIDENCE="set"
    while [[ -e "${CORNERS_OUT}/${EVIDENCE}.stderr.log" ]]; do
      n=$((n + 1))
      EVIDENCE="set${n}"
    done
    lna_run_batch_set "${CORNERS_OUT}/${EVIDENCE}" "${EVIDENCE}" 6 3 "${REQUESTS[@]}"
  fi
  if [[ ${#FAILED[@]} -gt 0 ]]; then
    echo "run_lna_drawn_bleed.sh: requests that exited non-zero: ${FAILED[*]} (reducing anyway)" >&2
  fi
fi

python3 -I "${SCRIPT_DIR}/drawn_bleed.py" reduce --corners-dir "${CORNERS_OUT}" \
  --snapshots-dir "${SNAPSHOTS_OUT}" --records-dir "${RECORDS_DIR}" --record-id "${RECORD_ID}" \
  --runner-version "${KLT_VERSION}"
