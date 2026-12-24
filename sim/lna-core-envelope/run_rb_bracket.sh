#!/usr/bin/env bash
# Fleet runner for the issue-#693 base-resistance bracket.
#
#   sim/lna-core-envelope/run_rb_bracket.sh gate
#   RB_GATE_VERDICT=sim/lna-core-envelope/corners/<gate-id>/gate-verdict.json \
#     sim/lna-core-envelope/run_rb_bracket.sh hot
#   RB_GATE_VERDICT=... sim/lna-core-envelope/run_rb_bracket.sh cold <record-id> rb100,rb50
#   sim/lna-core-envelope/run_rb_bracket.sh reduce <record-id>
#   sim/lna-core-envelope/run_rb_bracket.sh publish <record-id>
#
# Same hard rules as run_core_envelope_campaign.sh (which this complements; it
# does not replace it):
#   * batch backend only (KLT_SIM_BACKEND=batch or RB_BACKEND=batch), else exit 3;
#     no local fallback, ever. The whole grid is a `klt sim` request set.
#   * the client meets the floor in sim/pdk.json; `hot` and `cold` refuse to
#     start without a PASSING `rb-gate` verdict from the same client version
#     (the rb gate proves the bench wrapper and its readback measurements on
#     the actual client / runner / PDK).
#   * one `klt sim --batch-set` submits a set: at most RB_MAX_IN_FLIGHT requests
#     (default 4) run at once, each waiting up to RB_CAPACITY_WAIT_S (default
#     600) for fleet capacity, and, when RB_CAPACITY_RETRIES=<N> is set, each is
#     re-submitted up to N more times with doubling backoff when the fleet still
#     refuses it (`--capacity-retries`; off by default). A submit that still
#     fails stops the run (exit 4) and nothing is published. A member that
#     ends `not_launched` leaves a pending job on the fleet per pass (the
#     provisioner has no cancel-queued, klayout-tools#10053); every id is in
#     <corners>/<id>/batch-set.stderr.log and `klt sim --cancel <job-id>`
#     removes it.
#   * `cold` runs the cold and nominal cells for the steps named, and only for
#     those: the issue asks for them only where a step passes at some hot cell.
#   * `publish` is the offline release: it reduces the collected reports again
#     and copies to records/ only when the reduction is complete, both controls
#     hold, nothing is synthetic, and no records/<id>-* exists.
# Exit codes: 0 finished; 2 usage or incomplete reduction; 3 refused before any
# submit, or a control that does not hold; 4 submit error or existing record id.
set -euo pipefail

MODE="${1:-}"
case "${MODE}" in gate|hot|cold|reduce|publish|negative) ;;
  *) echo "usage: run_rb_bracket.sh gate|hot|cold <record-id> <steps>|reduce <record-id>|publish <record-id>|negative" >&2; exit 2;; esac

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SIM_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"
REPO_ROOT="$(cd "${SIM_DIR}/.." && pwd)"
GEN="${SCRIPT_DIR}/core_envelope_campaign.py"
RED="${SCRIPT_DIR}/reduce_rb_bracket.py"
RECORDS="${SCRIPT_DIR}/records"
SUFFIXES=(cells.csv readback.csv summary.json summary.md)
MAX_IN_FLIGHT="${RB_MAX_IN_FLIGHT:-4}"
CAPACITY_WAIT="${RB_CAPACITY_WAIT_S:-600}"
CAPACITY_RETRIES="${RB_CAPACITY_RETRIES:-}"

command -v python3 >/dev/null 2>&1 || { echo "run_rb_bracket.sh: python3 not on PATH." >&2; exit 3; }
if [[ -n "${CAPACITY_RETRIES}" && ! "${CAPACITY_RETRIES}" =~ ^[0-9]+$ ]]; then
  echo "run_rb_bracket.sh: RB_CAPACITY_RETRIES='${CAPACITY_RETRIES}' is not a non-negative integer." >&2
  exit 3
fi

collect_members() {
  # A batch-set member writes <corners>/<stem>/report.json; the reducer reads
  # <corners>/<stem>.report.json. A member without a report stays missing.
  local corn="$1" d stem
  for d in "${corn}"/*/; do
    [[ -f "${d}report.json" ]] || continue
    stem="$(basename "${d}")"
    if [[ ! -e "${corn}/${stem}.report.json" ]]; then
      cp "${d}report.json" "${corn}/${stem}.report.json"
    fi
  done
}

submit_set() {
  local snap="$1" corn="$2" rc=0
  mkdir -p "${corn}"
  # shellcheck disable=SC2086
  klt sim --batch-set "${snap}"/*.request.json --max-in-flight "${MAX_IN_FLIGHT}" \
    --wait-for-capacity "${CAPACITY_WAIT}" ${CAPACITY_RETRIES:+--capacity-retries "${CAPACITY_RETRIES}"} \
    -o "${corn}" --format json \
    > "${corn}/batch-set-envelope.json" 2> "${corn}/batch-set.stderr.log" || rc=$?
  collect_members "${corn}"
  return "${rc}"
}

refuse_unpublishable() {
  python3 -I - "$1" <<'PYEOF' || return 2
import json, sys
s = json.load(open(sys.argv[1]))
if s.get("synthetic_fixture") is not False:
    sys.exit("run_rb_bracket.sh: summary.json synthetic_fixture is not false; NOT publishing.")
if s.get("complete") is not True:
    sys.exit("run_rb_bracket.sh: summary.json is not complete; NOT publishing.")
if s.get("controls_hold") is not True:
    sys.exit("run_rb_bracket.sh: a scale-1.0 control does not hold; NOT publishing.")
PYEOF
}

publish_outputs() {
  local dir="$1" rid="$2" sfx
  for sfx in "${SUFFIXES[@]}"; do
    [[ -f "${dir}/${rid}-${sfx}" ]] || { echo "run_rb_bracket.sh: reduction lacks ${rid}-${sfx}; NOT publishing." >&2; return 2; }
    if [[ -e "${RECORDS}/${rid}-${sfx}" || -L "${RECORDS}/${rid}-${sfx}" ]]; then
      echo "run_rb_bracket.sh: ${RECORDS}/${rid}-${sfx} exists; records are append-only. Nothing published." >&2
      return 4
    fi
  done
  mkdir -p "${RECORDS}"
  for sfx in "${SUFFIXES[@]}"; do
    ( set -o noclobber; cat "${dir}/${rid}-${sfx}" > "${RECORDS}/${rid}-${sfx}" ) || return 4
  done
}

reduce_record() {
  # -> the reducer's exit code. Writes <corners>/reduction (archiving a prior one).
  local rid="$1" rc=0
  local snap="${SCRIPT_DIR}/netlist-snapshots/${rid}" corn="${SCRIPT_DIR}/corners/${rid}"
  local out="${corn}/reduction"
  if [[ -e "${out}" ]]; then
    mkdir -p "${corn}/superseded"
    mv "${out}" "$(mktemp -d "${corn}/superseded/attempt-XXXXXXXX")/reduction"
  fi
  local args=(--snapshot-dir "${snap}" --corners-dir "${corn}")
  if [[ -f "${SCRIPT_DIR}/netlist-snapshots/${rid}__cold/campaign-manifest.json" ]]; then
    args+=(--snapshot-dir "${SCRIPT_DIR}/netlist-snapshots/${rid}__cold" --corners-dir "${SCRIPT_DIR}/corners/${rid}__cold")
  fi
  python3 -I "${RED}" "${args[@]}" --out-dir "${out}" --client-version "$(cat "${corn}/client-version")" || rc=$?
  return "${rc}"
}

if [[ "${MODE}" == publish ]]; then
  [[ $# -ge 2 && "$2" =~ ^[A-Za-z0-9][A-Za-z0-9._-]*$ ]] || { echo "usage: run_rb_bracket.sh publish <record-id>" >&2; exit 2; }
  RID="$2"
  CORN="${SCRIPT_DIR}/corners/${RID}"
  if [[ ! -f "${SCRIPT_DIR}/netlist-snapshots/${RID}/campaign-manifest.json" || ! -f "${CORN}/client-version" ]]; then
    echo "run_rb_bracket.sh: publish: ${RID} is not a collected rb-bracket record. Nothing published." >&2
    exit 4
  fi
  PUB="${CORN}/publication"
  if [[ -e "${PUB}" ]]; then
    mkdir -p "${CORN}/superseded"
    mv "${PUB}" "$(mktemp -d "${CORN}/superseded/attempt-XXXXXXXX")/publication"
  fi
  RC=0
  PUB_ARGS=(--snapshot-dir "${SCRIPT_DIR}/netlist-snapshots/${RID}" --corners-dir "${CORN}")
  if [[ -f "${SCRIPT_DIR}/netlist-snapshots/${RID}__cold/campaign-manifest.json" ]]; then
    PUB_ARGS+=(--snapshot-dir "${SCRIPT_DIR}/netlist-snapshots/${RID}__cold" --corners-dir "${SCRIPT_DIR}/corners/${RID}__cold")
  fi
  python3 -I "${RED}" "${PUB_ARGS[@]}" \
    --out-dir "${PUB}" --client-version "$(cat "${CORN}/client-version")" || RC=$?
  if (( RC != 0 )); then
    echo "run_rb_bracket.sh: publish: re-reduction exited ${RC}; NOT published (see ${PUB})." >&2
    exit "${RC}"
  fi
  refuse_unpublishable "${PUB}/${RID}-summary.json" || exit 2
  publish_outputs "${PUB}" "${RID}" || exit $?
  echo "run_rb_bracket.sh: published ${RECORDS}/${RID}-{cells.csv,readback.csv,summary.json,summary.md}"
  exit 0
fi

if [[ "${MODE}" == reduce ]]; then
  [[ $# -ge 2 ]] || { echo "usage: run_rb_bracket.sh reduce <record-id>" >&2; exit 2; }
  reduce_record "$2" || exit $?
  echo "run_rb_bracket.sh: reduction of $2 is complete and both controls hold (corners/$2/reduction)"
  exit 0
fi

command -v klt >/dev/null 2>&1 || { echo "run_rb_bracket.sh: klt not on PATH." >&2; exit 3; }
GIT_SHA="$(cd "${REPO_ROOT}" && git rev-parse --short HEAD 2>/dev/null || echo unknown)"
STAMP="$(date -u +%Y%m%d-%H%M%S)"

# negative: the two single-cell negative-control decks, on the LOCAL backend.
# This is the one sanctioned local run (a debug probe of ONE cell per deck), so
# it is walled off here: it refuses any request that expects more than one cell
# and never touches a record. `check-rb-negative` judges the loaded values.
if [[ "${MODE}" == negative ]]; then
  RECORD_ID="${RB_RECORD_ID:-rbneg-${STAMP}-${GIT_SHA}}"
  [[ "${RECORD_ID}" =~ ^[A-Za-z0-9][A-Za-z0-9._-]*$ ]] || { echo "invalid record id '${RECORD_ID}'" >&2; exit 2; }
  SNAP="${SCRIPT_DIR}/netlist-snapshots/${RECORD_ID}"
  CORN="${SCRIPT_DIR}/corners/${RECORD_ID}"
  if [[ -e "${SNAP}" || -e "${CORN}" ]]; then
    echo "run_rb_bracket.sh: ${SNAP} or ${CORN} exists; evidence is append-only, mint a new RB_RECORD_ID." >&2
    exit 4
  fi
  python3 -I "${GEN}" gen --record-id "${RECORD_ID}" --set rb-negative --git-sha "${GIT_SHA}"
  python3 -I "${GEN}" verify-snapshot --snapshot-dir "${SNAP}"
  python3 -I - "${SNAP}/campaign-manifest.json" <<'PYEOF' || exit 3
import json, sys
m = json.load(open(sys.argv[1]))
bad = [r["stem"] for r in m["requests"] if len(r["expected_cells"]) != 1 or r.get("negative") is None]
sys.exit("run_rb_bracket.sh: negative: refusing a request that is not a single-cell negative-control deck: "
         + ", ".join(bad) if bad else 0)
PYEOF
  mkdir -p "${CORN}"
  echo "${STAMP} negative record ${RECORD_ID} backend local (one cell per deck)" >> "${CORN}/collection.log"
  for req in "${SNAP}"/*.request.json; do
    stem="$(basename "${req}" .request.json)"
    rc=0
    klt sim "${req}" -o "${CORN}/${stem}.artifacts" --backend local --format json > "${CORN}/${stem}.report.json" 2> "${CORN}/${stem}.stderr.log" || rc=$?
    if (( rc != 0 )) && [[ ! -s "${CORN}/${stem}.report.json" ]]; then
      echo "run_rb_bracket.sh: ${stem} exited ${rc} with no report (see ${CORN}/${stem}.stderr.log); STOPPING." >&2
      exit 4
    fi
  done
  python3 -I "${GEN}" check-rb-negative --snapshot-dir "${SNAP}" --corners-dir "${CORN}" --out "${CORN}/negative-verdict.json"
  echo "run_rb_bracket.sh: negative control verdict ${CORN}/negative-verdict.json (every deck must be rejected)"
  exit 0
fi

BACKEND="${RB_BACKEND:-${KLT_SIM_BACKEND:-}}"
if [[ "${BACKEND}" != "batch" ]]; then
  echo "run_rb_bracket.sh: backend is '${BACKEND:-<unset>}', must be 'batch' (export KLT_SIM_BACKEND=batch). Refusing: no local fallback." >&2
  exit 3
fi
KLT_VERSION="$(klt --version 2>&1 | head -1)"
python3 -I "${GEN}" check-client -- "${KLT_VERSION}" || exit 3
case "${MODE}" in
  gate) RECORD_ID="${RB_RECORD_ID:-rbgate-${STAMP}-${GIT_SHA}}"; SET="rb-gate"; STEPS="" ;;
  hot)  RECORD_ID="${RB_RECORD_ID:-rb-${STAMP}-${GIT_SHA}}"; SET="rb-hot"; STEPS="" ;;
  cold) RECORD_ID="${RB_RECORD_ID:-$2}__cold"; SET="rb-cold"; STEPS="$3" ;;
esac
[[ "${RECORD_ID}" =~ ^[A-Za-z0-9][A-Za-z0-9._-]*$ ]] || { echo "invalid record id '${RECORD_ID}'" >&2; exit 2; }
if [[ "${MODE}" == cold && ( -z "${STEPS}" || ! -f "${SCRIPT_DIR}/netlist-snapshots/$2/campaign-manifest.json" ) ]]; then
  echo "usage: run_rb_bracket.sh cold <hot-record-id> <step>[,<step>...] (the steps that pass at some hot cell)" >&2; exit 2
fi
if [[ "${MODE}" != gate ]]; then
  V="${RB_GATE_VERDICT:-}"
  [[ -f "${V}" ]] || { echo "run_rb_bracket.sh: ${MODE} needs RB_GATE_VERDICT=<gate-verdict.json> from a passing rb gate." >&2; exit 3; }
  python3 -I "${GEN}" check-gate-verdict -- "${V}" "${KLT_VERSION}" || exit 3
fi
for sfx in "${SUFFIXES[@]}"; do
  [[ -e "${RECORDS}/${RECORD_ID}-${sfx}" ]] && { echo "run_rb_bracket.sh: ${RECORDS}/${RECORD_ID}-${sfx} exists; a record is published once. Nothing submitted." >&2; exit 4; }
done
SNAP="${SCRIPT_DIR}/netlist-snapshots/${RECORD_ID}"
CORN="${SCRIPT_DIR}/corners/${RECORD_ID}"
if [[ -e "${SNAP}" || -e "${CORN}" ]]; then
  echo "run_rb_bracket.sh: ${SNAP} or ${CORN} exists; evidence is append-only, mint a new RB_RECORD_ID." >&2
  exit 4
fi
python3 -I "${GEN}" gen --record-id "${RECORD_ID}" --set "${SET}" ${STEPS:+--rb-steps "${STEPS}"} --backend batch --git-sha "${GIT_SHA}"
python3 -I "${GEN}" verify-snapshot --snapshot-dir "${SNAP}"
mkdir -p "${CORN}"
echo "${KLT_VERSION}" > "${CORN}/client-version"
echo "${STAMP} ${MODE} record ${RECORD_ID} client ${KLT_VERSION} backend batch" >> "${CORN}/collection.log"
RC=0
submit_set "${SNAP}" "${CORN}" || RC=$?
echo "${STAMP} batch-set exited ${RC}" >> "${CORN}/collection.log"
if (( RC != 0 )); then
  echo "run_rb_bracket.sh: klt sim --batch-set exited ${RC} (see ${CORN}/batch-set.stderr.log); STOPPING. Nothing is published; no local fallback." >&2
  exit 4
fi
if [[ "${MODE}" == gate ]]; then
  python3 -I "${GEN}" verify-gate --snapshot-dir "${SNAP}" --corners-dir "${CORN}" \
    --client-version "${KLT_VERSION}" --out "${CORN}/gate-verdict.json"
  echo "run_rb_bracket.sh: rb gate verdict ${CORN}/gate-verdict.json (plumbing and readback only)"
  exit 0
fi
if [[ "${MODE}" == cold ]]; then
  echo "run_rb_bracket.sh: cold set collected under ${CORN}; reduce the record with: $0 reduce $2"
  exit 0
fi
reduce_record "${RECORD_ID}" || RC=$?
if (( RC != 0 )); then
  echo "run_rb_bracket.sh: reduction exit ${RC}; NOT published to records/ (see ${CORN}/reduction)." >&2
  exit "${RC}"
fi
echo "run_rb_bracket.sh: hot set of ${RECORD_ID} is reduced under ${CORN}/reduction; read its ladders, then run the cold set for the steps that pass at some hot cell, or publish ${RECORD_ID}."
