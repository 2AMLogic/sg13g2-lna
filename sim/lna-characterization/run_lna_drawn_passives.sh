#!/usr/bin/env bash
# Drawn-passive variant campaign (issue #707): the matched LNA with its drawn
# rppd/rhigh/cap_cmim devices, over the 27 graded corners x resistor and
# capacitor corners, plus the unmodified netlist as control.
#
#   sim/lna-characterization/run_lna_drawn_passives.sh
#
# Requests go to the Spot batch fleet when KLT_SIM_BACKEND=batch; a failed
# submit is reported, never replaced by a local grid.
#   LNA_DRAWN_SMOKE=1   nominal cell, typ/typ only (plumbing check, no record)
#   LNA_DRAWN_CAPACITY_WAIT_S=<s>  batch capacity wait (default 600)
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SIM_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"
# shellcheck source-path=SCRIPTDIR
# shellcheck source=../env.sh
source "${SIM_DIR}/env.sh"
# shellcheck source=campaign_requests.sh
source "${SCRIPT_DIR}/campaign_requests.sh"

sim_require_pdk run_lna_drawn_passives.sh --osdi
MODELS="${SG13G2_NGSPICE_MODELS}"
PASSIVE_INPUTS=("${MODELS}/cornerRES.lib" "${MODELS}/resistors_mod.lib" "${MODELS}/cornerCAP.lib"
  "${MODELS}/capacitors_mod.lib" "${OSDI_DIR}/r3_cmc.osdi")
for f in "${PASSIVE_INPUTS[@]}"; do
  [[ -f "${f}" ]] || { echo "run_lna_drawn_passives.sh: ${f} not found" >&2; exit 3; }
done

KLT_VERSION="$(klt --version 2>&1 | head -1)"
python3 -I "${SCRIPT_DIR}/lna_variant_campaign.py" check-client \
  --runner run_lna_drawn_passives.sh -- "${KLT_VERSION}" || exit 3

sim_record_paths
GEN_ARGS=(--outdir "${SNAPSHOTS_OUT}")
[[ -n "${LNA_DRAWN_SMOKE:-}" ]] && GEN_ARGS+=(--smoke)
python3 -I "${SCRIPT_DIR}/drawn_passives.py" gen "${GEN_ARGS[@]}"

EFFECTIVE_BACKEND="${KLT_SIM_BACKEND:-local}"
CAPACITY_WAIT="${LNA_DRAWN_CAPACITY_WAIT_S:-600}"
echo "run_lna_drawn_passives.sh: record ${RECORD_ID}; klt ${KLT_VERSION}; backend ${EFFECTIVE_BACKEND}"
lna_run_requests "" 7 3
if [[ ${#FAILED[@]} -gt 0 ]]; then
  echo "run_lna_drawn_passives.sh: failed requests: ${FAILED[*]}" >&2
  exit 1
fi
[[ -n "${LNA_DRAWN_SMOKE:-}" ]] && { echo "run_lna_drawn_passives.sh: smoke done (no record)"; exit 0; }

PROVENANCE="- **PDK**: \`${PDK}\` release \`${SIM_PDK_RELEASE}\` (${SIM_PDK_ID_ROUTE}); HBT/MOS hashes in \`${RECORD_ID}.pdk-provenance.json\`.
- **Passive model inputs** (sha256): $(for f in "${PASSIVE_INPUTS[@]}"; do printf '`%s` `%s`; ' "$(basename "${f}")" "$(sha256sum "${f}" | cut -c1-64)"; done)
- **Runner**: client \`${KLT_VERSION}\`; backend \`${EFFECTIVE_BACKEND}\` (--wait-for-capacity ${CAPACITY_WAIT} s). Jobs:
$(lna_job_bullets "${CORNERS_OUT}")
- **Timestamp**: $(date -u +%Y-%m-%dT%H:%M:%SZ), Loom Builder (agent), issue #707."

python3 -I "${SCRIPT_DIR}/drawn_passives.py" reduce --corners-dir "${CORNERS_OUT}" \
  --records-dir "${RECORDS_DIR}" --record-id "${RECORD_ID}" --provenance "${PROVENANCE}"
