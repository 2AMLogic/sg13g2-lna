#!/usr/bin/env bash
# Retry of the drawn-passive cells with no solver result (issue #733), with
# `.nodeset` starting voltages from the ideal-passive operating point. See
# drawn_passives_nodeset.py.
#
#   sim/lna-characterization/run_lna_drawn_passives_nodeset.sh
#   sim/lna-characterization/run_lna_drawn_passives_nodeset.sh --resume <id>  submit
#                        only the requests of <id> that have no report, then reduce
#   sim/lna-characterization/run_lna_drawn_passives_nodeset.sh --reduce <id>  reduce only
#
# All fourteen requests go to the Spot batch fleet (capacity wait
# LNA_DRAWN_CAPACITY_WAIT_S, default 600 s); there is no local fallback.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SIM_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"
# shellcheck source-path=SCRIPTDIR
# shellcheck source=../env.sh
source "${SIM_DIR}/env.sh"
# shellcheck source=campaign_requests.sh
source "${SCRIPT_DIR}/campaign_requests.sh"
NODESET_PY="${SCRIPT_DIR}/drawn_passives_nodeset.py"

MODE=run
if [[ "${1:-}" == "--resume" || "${1:-}" == "--reduce" ]]; then
  [[ $# -eq 2 && "$2" =~ ^[A-Za-z0-9][A-Za-z0-9._-]*$ ]] || {
    echo "usage: run_lna_drawn_passives_nodeset.sh [--resume <record-id> | --reduce <record-id>]" >&2
    exit 2
  }
  MODE="${1#--}"
elif [[ $# -gt 0 ]]; then
  echo "usage: run_lna_drawn_passives_nodeset.sh [--resume <record-id> | --reduce <record-id>]" >&2
  exit 2
fi

KLT_VERSION="$(klt --version 2>&1 | head -1)"
python3 -I "${SCRIPT_DIR}/lna_variant_campaign.py" check-client --campaign klt_drawn_passives \
  --runner run_lna_drawn_passives_nodeset.sh -- "${KLT_VERSION}" || exit 3

export KLT_SIM_BACKEND=batch
# shellcheck disable=SC2034  # read by campaign_requests.sh
CAPACITY_WAIT="${LNA_DRAWN_CAPACITY_WAIT_S:-600}"
# shellcheck disable=SC2034  # appended to by campaign_requests.sh
FAILED=()

if [[ "${MODE}" != "reduce" ]]; then
  sim_require_pdk run_lna_drawn_passives_nodeset.sh --osdi
else
  SIM_SCRIPT_NAME=run_lna_drawn_passives_nodeset.sh
fi

if [[ "${MODE}" == "run" ]]; then
  sim_record_paths
else
  RECORD_ID="$2"
  SNAPSHOTS_OUT="${SCRIPT_DIR}/netlist-snapshots/${RECORD_ID}"
  CORNERS_OUT="${SCRIPT_DIR}/corners/${RECORD_ID}"
  RECORDS_DIR="${SCRIPT_DIR}/records"
  [[ -d "${SNAPSHOTS_OUT}" && -d "${CORNERS_OUT}" ]] || { echo "${SIM_SCRIPT_NAME}: no campaign ${RECORD_ID}" >&2; exit 4; }
fi

# submit <evidence-name> <stem>...: the requests that have no report yet.
submit() {
  local evidence=$1 stem n=1 name
  shift
  local -a requests=()
  for stem in "$@"; do
    [[ -f "${CORNERS_OUT}/${stem}.report.json" ]] || requests+=("${SNAPSHOTS_OUT}/${stem}.request.json")
  done
  [[ ${#requests[@]} -gt 0 ]] || return 0
  name="${evidence}"
  while compgen -G "${CORNERS_OUT}/${name}-*" >/dev/null || [[ -e "${CORNERS_OUT}/${name}.stderr.log" ]]; do
    n=$((n + 1))
    name="${evidence}${n}"
  done
  # A solver abort gives a member a non-zero exit with a complete report; the
  # reducer decides from the reports.
  lna_run_batch_set "${CORNERS_OUT}/${name}-set" "${name}" "${#requests[@]}" 3 "${requests[@]}"
}

if [[ "${MODE}" != "reduce" ]]; then
  echo "${SIM_SCRIPT_NAME}: record ${RECORD_ID}; klt ${KLT_VERSION}"
  [[ -f "${SNAPSHOTS_OUT}/ideal_nodes.request.json" ]] ||
    python3 -I "${NODESET_PY}" gen-hints --outdir "${SNAPSHOTS_OUT}"
  submit hints ideal_nodes
  [[ -f "${SNAPSHOTS_OUT}/retry_noise.request.json" ]] ||
    python3 -I "${NODESET_PY}" gen-retry --outdir "${SNAPSHOTS_OUT}" --corners-dir "${CORNERS_OUT}"
  submit retry retry_op retry_sp_band retry_sp_stab retry_noise
  # Follow-up: the comparison cells at tight solver tolerance from both starts.
  [[ -f "${SNAPSHOTS_OUT}/unseeded_nodes.request.json" ]] ||
    python3 -I "${NODESET_PY}" gen-polish-nodes --outdir "${SNAPSHOTS_OUT}"
  submit nodes unseeded_nodes
  [[ -f "${SNAPSHOTS_OUT}/tight_ideal_noise.request.json" ]] ||
    python3 -I "${NODESET_PY}" gen-polish --outdir "${SNAPSHOTS_OUT}" --corners-dir "${CORNERS_OUT}"
  submit tight tight_unseeded_{op,sp_band,sp_stab,noise} tight_ideal_{op,sp_band,sp_stab,noise}
fi

python3 -I "${NODESET_PY}" reduce --record-id "${RECORD_ID}" --corners-dir "${CORNERS_OUT}" \
  --snapshots-dir "${SNAPSHOTS_OUT}" --records-dir "${RECORDS_DIR}" --runner-version "${KLT_VERSION}"
