#!/usr/bin/env bash
# run_lvs_committed.sh -- regenerate the LVS evidence against the committed
# design netlist through the PDK's own runset (issue #230).
#
#   LVS_RUNSET_DECK=/path/to/ihp-sg13g2/libs.tech/klayout/tech/lvs/sg13g2.lvs \
#     layout/run_lvs_committed.sh
#
# T1 item 4 is defined against item 1's netlist. run_lvs_runset.sh compares
# the layout with a projection of that netlist (uncited evidence); this
# runner compares it with design/netlist/lna.spice exactly as committed:
# the request is the only thing between the schematic and the runset.
#
# Steps:
#   1. layout/lvs_committed_request.py   lvs_committed_request.json.tmp
#                                       (reference = the committed netlist,
#                                       form subckt-call; every value-only
#                                       R/C/L bound or dropped through
#                                       reference.ideal_passives, derived
#                                       from realization.json)
#   2. klt lvs lvs_committed_request.json.tmp    lvs_committed_report.json
#      On exit 0 or 3, bind the staged report to the GDS, committed netlist,
#      request and runset file, then publish it with the request and
#      lvs_inputs.json through the shared report publisher (#719).
#
# Kept beside run_lvs_runset.sh, not inside it, because the two reports pin
# different klt releases: this one needs reference.ideal_passives drops
# (klayout-tools#11087), first released in 0.10.13; the projected report
# was made under 0.10.10 and is unchanged. Like that runner it needs the
# standalone KLayout application on PATH and the IHP PDK install; a host
# without either fails loudly at step 2 (klt exit 1) rather than publishing.
#
# The request sets `deck_vars.run_mode: deep` and nothing else, for the
# reason run_lvs_runset.sh gives (the inductor2 PyCell's own LA/LB texts).
# Strict port mode stays on; ignore_top_ports_mismatch is not set. Exit 3
# ("ran, found mismatch") is a recorded run, not a failure; any other
# non-zero exit is. The drawn ties are asserted through
# hints.layout_short_nets (issue #743, klayout-tools#11557); see
# layout/README.md, "LVS via the PDK's own runset against the committed
# netlist".
set -euo pipefail

LAYOUT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
CELL_DIR="${LAYOUT_DIR}/lna_core"
KLT_RELEASE="0.10.15"
KLAYOUT_PIN="0.30.12"
# The PDK's own runset: a host install, so the fleet's path is the default
# and the environment names any other.
DECK_FILE="${LVS_RUNSET_DECK:-${PDK_ROOT:-$HOME/share/pdk}/ihp-sg13g2/libs.tech/klayout/tech/lvs/sg13g2.lvs}"
# shellcheck disable=SC2034  # read by the sourced tools/report_publisher.sh
read -r -a KLT_CMD <<< "${KLT:-uvx --isolated --from klayout-tools==${KLT_RELEASE} --with klayout==${KLAYOUT_PIN} klt}"
REQUEST="lvs_committed_request.json"
REPORT="lvs_committed_report.json"

[ -f "${DECK_FILE}" ] || { echo "run_lvs_committed: no runset at ${DECK_FILE} (set LVS_RUNSET_DECK)" >&2; exit 1; }

# shellcheck source-path=SCRIPTDIR
# shellcheck source=tools/report_publisher.sh
source "${LAYOUT_DIR}/tools/report_publisher.sh" run_lvs_committed

python3 -I "${LAYOUT_DIR}/lvs_committed_request.py" "${CELL_DIR}" --deck-file "${DECK_FILE}" \
  --request-out "${CELL_DIR}/${REQUEST}.tmp"
run_lvs "${REPORT}" "${REQUEST}.tmp"
