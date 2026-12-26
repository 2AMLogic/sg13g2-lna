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
# writes its envelope, log and failure list under the next free resume<N>-*
# name: sim/ is append-only, so no earlier submission's evidence is replaced.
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
elif [[ $# -gt 0 ]]; then
  usage
fi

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

# Only the single-cell smoke may run locally.
if [[ "${MODE}" != "run" || -z "${LNA_DRAWN_SMOKE:-}" ]]; then
  export KLT_SIM_BACKEND=batch
fi
EFFECTIVE_BACKEND="${KLT_SIM_BACKEND:-local}"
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
  # Only the members a refused launch left without a report go back to the fleet.
  MISSING=()
  for req in "${SNAPSHOTS_OUT}"/*.request.json; do
    stem="$(basename "${req}" .request.json)"
    [[ -s "${CORNERS_OUT}/${stem}.report.json" ]] || MISSING+=("${req}")
  done
  echo "run_lna_drawn_passives.sh: resuming record ${RECORD_ID} (${#MISSING[@]} request(s) without a report); klt ${KLT_VERSION}; backend ${EFFECTIVE_BACKEND}"
  if [[ ${#MISSING[@]} -gt 0 ]]; then
    # sim/ is append-only: each resume keeps its own envelope, log and failure
    # list (resume, resume2, ...), never over an earlier submission's.
    n=1
    while :; do
      EVIDENCE=resume
      (( n > 1 )) && EVIDENCE="resume${n}"
      if ! compgen -G "${CORNERS_OUT}/${EVIDENCE}-*" >/dev/null && [[ ! -e "${CORNERS_OUT}/${EVIDENCE}.stderr.log" ]]; then
        break
      fi
      n=$((n + 1))
    done
    RESUME_REPORT="${CORNERS_OUT}/${EVIDENCE}-report.json"
    echo "run_lna_drawn_passives.sh: submission evidence ${CORNERS_OUT}/${EVIDENCE}-*"
    klt sim --batch-set "${MISSING[@]}" -o "${CORNERS_OUT}/set" \
      --max-in-flight "${#MISSING[@]}" --capacity-retries 3 \
      --wait-for-capacity "${CAPACITY_WAIT}" --format json \
      > "${RESUME_REPORT}" 2> "${CORNERS_OUT}/${EVIDENCE}.stderr.log" || true
    python3 -I "${SCRIPT_DIR}/lna_variant_campaign.py" collect-set \
      --runner run_lna_drawn_passives.sh --envelope "${RESUME_REPORT}" \
      --corners-out "${CORNERS_OUT}" > "${CORNERS_OUT}/${EVIDENCE}-failures.txt" \
      || { echo "run_lna_drawn_passives.sh: cannot read the set envelope ${RESUME_REPORT}" >&2; exit 1; }
    while read -r stem rc; do
      [[ -z "${stem}" ]] && continue
      echo "run_lna_drawn_passives.sh: ${stem} exited ${rc} (see ${CORNERS_OUT}/${EVIDENCE}.stderr.log)" >&2
      FAILED+=("${stem}:${rc}")
    done < "${CORNERS_OUT}/${EVIDENCE}-failures.txt"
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

# The record's provenance is stored once, with the first record written from the
# complete report set, and reused by --reduce. Until then it is a draft.
# A report whose status is not `pass` is named: its cells that ngspice could
# not solve are listed in the record. The client klt is read from the reports:
# a resumed campaign is submitted by whichever client each submission ran.
PROVENANCE_FILE="${SNAPSHOTS_OUT}/provenance.md"
PROVENANCE_SOURCE="${PROVENANCE_FILE}"
if [[ ! -s "${PROVENANCE_FILE}" ]]; then
  PROVENANCE_SOURCE="$(mktemp)"
  trap 'rm -f "${PROVENANCE_SOURCE}"' EXIT
  PROVENANCE_FACTS="$(python3 -I - "${CORNERS_OUT}" <<'PYEOF'
import glob, json, sys
not_pass, clients = [], set()
for p in sorted(glob.glob(sys.argv[1] + "/*.report.json")):
    try:
        with open(p) as fh:
            d = json.load(fh)
    except (OSError, ValueError):
        continue
    if not isinstance(d, dict):
        continue
    if d.get("status") not in (None, "pass"):
        not_pass.append("%s: status %s" % (p.rsplit("/", 1)[-1][:-len(".report.json")], d.get("status")))
    remote = (d.get("environment") or {}).get("remote")
    if isinstance(remote, dict) and remote.get("client_klt_version"):
        clients.add(remote["client_klt_version"])
print("; ".join(not_pass))
print(", ".join("`%s`" % v for v in sorted(clients)))
PYEOF
)"
  NOT_PASS="${PROVENANCE_FACTS%%$'\n'*}"
  CLIENTS="${PROVENANCE_FACTS#*$'\n'}"
  PASSIVE_HASHES=""
  for f in "${PASSIVE_INPUTS[@]}"; do
    PASSIVE_HASHES+="\`$(basename "${f}")\` \`$(sha256sum "${f}" | cut -c1-64)\`; "
  done
  NOT_PASS_BULLET=""
  [[ -n "${NOT_PASS}" ]] && NOT_PASS_BULLET="- **Reports whose status is not \`pass\`**: ${NOT_PASS} (cells ngspice could not solve; listed in the record).
"
  printf '%s\n' "- **PDK**: \`${PDK}\` release \`${SIM_PDK_RELEASE}\` (${SIM_PDK_ID_ROUTE}); HBT/MOS hashes in \`${RECORD_ID}.pdk-provenance.json\`.
- **Passive model inputs** (sha256): ${PASSIVE_HASHES}
- **Runner**: client klt at submission ${CLIENTS:-\`${KLT_VERSION}\`} (each report's own \`client_klt_version\`); reduction on \`${KLT_VERSION}\`; backend \`${EFFECTIVE_BACKEND}\` (each job's own capacity wait is in its report). Jobs:
$(lna_job_bullets "${CORNERS_OUT}")
${NOT_PASS_BULLET}- **Timestamp**: $(date -u +%Y-%m-%dT%H:%M:%SZ), Loom Builder (agent), issue #707." > "${PROVENANCE_SOURCE}"
fi

REDUCE_RC=0
python3 -I "${SCRIPT_DIR}/drawn_passives.py" reduce --corners-dir "${CORNERS_OUT}" \
  --records-dir "${RECORDS_DIR}" --record-id "${RECORD_ID}" \
  --provenance "$(cat "${PROVENANCE_SOURCE}")" || REDUCE_RC=$?
if (( REDUCE_RC != 0 )); then
  echo "run_lna_drawn_passives.sh: reduction FAILED (exit ${REDUCE_RC}); no record written (see above)" >&2
  exit 1
fi
if [[ "${PROVENANCE_SOURCE}" != "${PROVENANCE_FILE}" ]]; then
  cat "${PROVENANCE_SOURCE}" > "${PROVENANCE_FILE}"
fi
if [[ ${#FAILED[@]} -gt 0 ]]; then
  echo "run_lna_drawn_passives.sh: failed requests: ${FAILED[*]}" >&2
  exit 1
fi
