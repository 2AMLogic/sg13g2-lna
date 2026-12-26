#!/usr/bin/env bash
# run_lvs_runset.sh -- regenerate the PDK-runset LVS evidence (issue #230).
#
#   layout/run_lvs_runset.sh
#
# The route T1 item 4 names for the device families klt's curated sg13g2
# deck cannot recognise (the npn13G2 HBTs, the inductor spirals): IHP's own
# KLayout LVS runset through `klt lvs`, engine `klayout-runset`.
#
# Steps:
#   1. layout/lvs_runset_reference.py     lna_core.lvs_runset_reference.spice
#                                         (the design netlist in the runset's
#                                         own card dialect; issue #230)
#   2. klt lvs lvs_runset_request.json    lvs_runset_report.json
#      after 2: layout/lvs_identity.py records the report in lvs_inputs.json,
#      binding its bytes to the GDS, the reference, the request and the
#      runset file (issue #130).
#
# Kept separate from run_flow.sh because its prerequisites differ (the
# native DRC runner's reason, issue #185): the runset runs in the standalone
# KLayout application on PATH (`klayout`, not the pip module generate.py
# uses), and the request names the IHP PDK install's runset by absolute path.
# A host without either fails loudly at step 2 (klt exit 1) rather than
# publishing a report.
#
# klt: the PyPI *release* named below, isolated through uvx, with klayout
# pinned as run_flow.sh pins it. This one report runs a newer release than the
# other layout evidence (0.9.2), which scores the runset's one-sided top-level
# pins as errors (klayout-tools#5664), so no runset compare can match under it.
#
# The request sets `deck_vars.run_mode: deep` and nothing else. Run flat (the
# runset's default), the inductor2 PyCell's own LA/LB texts join the top-level
# net names, so the runset's strict port check reads `LA,vdd` against `VDD`.
# Strict port mode stays on; ignore_top_ports_mismatch is not set. Exit 3 ("ran, found mismatch") is a
# recorded run, not a failure; any other non-zero exit is.
set -euo pipefail

LAYOUT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
CELL_DIR="${LAYOUT_DIR}/lna_core"
KLT_RELEASE="0.10.10"
KLAYOUT_PIN="0.30.12"
read -r -a KLT_CMD <<< "${KLT:-uvx --isolated --from klayout-tools==${KLT_RELEASE} --with klayout==${KLAYOUT_PIN} klt}"
REQUEST="lvs_runset_request.json"
REPORT="lvs_runset_report.json"

python3 -I "${LAYOUT_DIR}/lvs_runset_reference.py" "${CELL_DIR}"

rc=0
(cd "${CELL_DIR}" && "${KLT_CMD[@]}" lvs "${REQUEST}" --format json) > "${CELL_DIR}/${REPORT}.tmp" || rc=$?
if [[ ${rc} -ne 0 && ${rc} -ne 3 ]]; then
  echo "run_lvs_runset: klt lvs failed (exit ${rc}); output left in ${REPORT}.tmp" >&2
  exit "${rc}"
fi
mv "${CELL_DIR}/${REPORT}.tmp" "${CELL_DIR}/${REPORT}"
echo "run_lvs_runset: klt lvs -> ${REPORT} (exit ${rc})"
python3 -I "${LAYOUT_DIR}/lvs_identity.py" "${CELL_DIR}" "${REQUEST}" "${REPORT}"
