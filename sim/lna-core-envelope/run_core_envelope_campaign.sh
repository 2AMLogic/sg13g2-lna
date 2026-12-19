#!/usr/bin/env bash
# Fleet runner for the issue-#58 emitter-array / cascode-split campaign.
#
#   sim/lna-core-envelope/run_core_envelope_campaign.sh gate
#   CORE_ENV_GATE_VERDICT=sim/lna-core-envelope/corners/<gate-id>/gate-verdict.json \
#     sim/lna-core-envelope/run_core_envelope_campaign.sh campaign
#   CORE_ENV_GATE_VERDICT=sim/lna-core-envelope/corners/<gate-id>/gate-verdict.json \
#     sim/lna-core-envelope/run_core_envelope_campaign.sh control
#   CORE_ENV_GATE_VERDICT=sim/lna-core-envelope/corners/<gate-id>/gate-verdict.json \
#     sim/lna-core-envelope/run_core_envelope_campaign.sh control-tight
#   sim/lna-core-envelope/run_core_envelope_campaign.sh publish <record-id>
#
# This is NOT run_core_envelope.sh (the serial local ngspice grid of issue #52,
# which must not be executed on a shared dispatch worker). Every simulation
# here is a `klt sim` request submitted to the Spot batch fleet.
#
# HARD RULES (enforced below, not just documented):
#   * Backend must be `batch`: KLT_SIM_BACKEND=batch (the dispatch daemon exports
#     it) or CORE_ENV_BACKEND=batch. Anything else exits 3. There is no local
#     fallback, and a failed submit is never retried on another backend.
#   * The client must meet the floor in sim/pdk.json (klt_variant_campaign).
#   * `gate` submits ONE nominal cell per analysis kind on the ideal basis, plus
#     one lc_em sp_band request that exercises the EM-inductor `.include`
#     (5 requests, 1 cell each), and writes gate-verdict.json. A pass validates
#     plumbing only.
#   * `campaign`, `control` and `control-tight` refuse to start without a PASSING
#     gate verdict produced by the SAME client version (CORE_ENV_GATE_VERDICT).
#   * `control` runs the 4-request control replay set (the committed core over
#     the 45-cell box) and reduces it like the campaign, but NEVER copies
#     anything to records/: a control-only set is not campaign evidence. Its
#     exit code is the reducer's (0 replay holds, 2 incomplete, 3 drift).
#   * `control-tight` runs the 4-request convergence probe (the same core and
#     cells, `op` only, two linear solvers at each of reltol 1e-8 and 1e-6) and
#     stops there: it is not a case, is never reduced and never published.
#     A probe request exits non-zero when one of its corners did not converge;
#     that is the probe's finding, so it is recorded (corners/<id>/NONZERO-EXIT)
#     and the run goes on -- but only when its report shows the solver failing
#     (core_envelope_campaign.py check-probe-report). Each report must identify
#     the requested netlist and carry no staged-PDK mismatch before the runner
#     submits the next request. attribute_control_drift.py reads the probe next
#     to a replay set and says which cells have a usable one.
#   * Stop on the first error: ANY non-zero `klt sim` exit stops the run at once
#     (exit 4, corners/<id>/STOPPED), whether or not a report was written; no
#     further request is submitted and nothing is published. Failed, partial or
#     smoke-only results are never written under records/.
#   * PUBLICATION HOLD: the control-replay comparison rule judges the replay at
#     the reference's stored precision plus a DC op-convergence band whose value
#     (OP_CONVERGENCE_BAND_REL in reduce_core_envelope_campaign.py) the
#     operator ratified on 2026-12-10 (OP_BAND_RATIFICATION cites the ruling).
#     The hold stays in force for an unratified band: while the reducer reports
#     it unratified, `campaign` collects and reduces but never copies to
#     records/: it writes corners/<id>/HELD and exits 5. `publish <record-id>`
#     is the offline release, with no fleet run: it re-reduces the collected
#     reports and copies to records/ only when the band is ratified, the set is
#     a complete campaign, the control replay holds and nothing is synthetic.
#   * RESUME: an interrupted collection continues with CORE_ENV_RESUME=1 and the
#     same CORE_ENV_RECORD_ID. The request set must still verify against its
#     manifest; a request whose report is already collected and valid is not
#     re-submitted (reduce_core_envelope_campaign.py --list-complete), while one
#     listed in STOPPED is re-submitted whatever its report looks like.
#     STOPPED tracks each outstanding invocation across pauses and interruptions
#     until that request succeeds; publication refuses an active marker.
#     A report left by an interrupted or failed attempt is moved to
#     corners/<id>/superseded/attempt-*/, never overwritten. Rejected reduction
#     and publication attempts are also archived there before retry. Completed
#     reductions and any existing records/ files stay append-only.
#     CORE_ENV_MAX_REQUESTS=N and CORE_ENV_DEADLINE_S=S stop an invocation cleanly (exit 0, PAUSED) once it
#     has made N new submissions, or once S seconds have passed and at least one
#     request was submitted (no request starts after that), so a long campaign
#     is collected in bounded invocations; corners/<id>/collection.log is the
#     per-invocation ledger.
#
# Exit codes: 0 finished (or paused); 2 usage, or an incomplete reduction; 3
# refused before any submit (backend, client, gate), or control-replay drift;
# 4 stopped on an error, or an existing record id; 5 collected and reduced,
# publication held.
#
# Prerequisite (compatibility): the batch runner image must carry the same klt
# as the client (klt itself reports batch_runner_version_mismatch). The known
# blocker is 2AMLogic/klayout-tools#2851 (0.5.0 client cannot use the batch
# backend); an open ticket is not proof of a runtime failure, and its closure
# alone is not sufficient -- the gate is the proof.
set -euo pipefail

MODE="${1:-}"
case "${MODE}" in gate|control|control-tight|campaign|publish) ;; *)
  echo "usage: run_core_envelope_campaign.sh gate|control|control-tight|campaign|publish <record-id>" >&2; exit 2;; esac

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SIM_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"
REPO_ROOT="$(cd "${SIM_DIR}/.." && pwd)"
GEN="${SCRIPT_DIR}/core_envelope_campaign.py"
RED="${SCRIPT_DIR}/reduce_core_envelope_campaign.py"
REFERENCE="${SIM_DIR}/lna-characterization/records/20260926-122301-088c734-summary.csv"
RECORDS="${SCRIPT_DIR}/records"
SUFFIXES=(cells.csv split.csv summary.json summary.md)

command -v python3 >/dev/null 2>&1 || { echo "run_core_envelope_campaign.sh: python3 not on PATH." >&2; exit 3; }

# summary_field <summary.json> <field>: a top-level field of a reduction summary.
summary_field() {
  python3 -I -c 'import json, sys; d = json.load(open(sys.argv[1])); v = d.get(sys.argv[2]); print("" if v is None else v)' "$1" "$2"
}

# Never publish a synthetic fixture, an incomplete summary or a partial set.
# Returns 2 when the summary may not reach records/.
refuse_unpublishable() {
  python3 -I - "$1" <<'PYEOF' || return 2
import json, sys
s = json.load(open(sys.argv[1]))
if s.get("synthetic_fixture") is not False:
    sys.exit("run_core_envelope_campaign.sh: summary.json synthetic_fixture is not false; NOT publishing.")
if s.get("complete") is not True:
    sys.exit("run_core_envelope_campaign.sh: summary.json is not complete; NOT publishing.")
if s.get("control_drift"):
    sys.exit("run_core_envelope_campaign.sh: summary.json still lists control drift; NOT publishing.")
PYEOF
}

# A rejected or interrupted reduction may leave some or all diagnostic files.
# Only a complete, publishable reduction closes the collection, even while held.
reduction_ready() {
  local dir="$1" rid="$2" sfx
  for sfx in "${SUFFIXES[@]}"; do
    [[ -f "${dir}/${rid}-${sfx}" ]] || return 1
  done
  refuse_unpublishable "${dir}/${rid}-summary.json" >/dev/null 2>&1
}

# Any existing record file (including a partial publication) protects the id.
refuse_existing_records() {
  local rid="$1" sfx target
  for sfx in "${SUFFIXES[@]}"; do
    target="${RECORDS}/${rid}-${sfx}"
    if [[ -e "${target}" || -L "${target}" ]]; then
      echo "run_core_envelope_campaign.sh: ${target} exists; a record is published once (records are append-only). Nothing published." >&2
      return 4
    fi
  done
}

# Lock the immutable manifest for the lifetime of this shell. A second
# invocation must not archive a reduction or publication still being written.
# Python locks the inherited descriptor; it remains open in the runner.
lock_record() {
  exec 9< "$1/campaign-manifest.json" || return 4
  python3 -I - "$1" <<'PYEOF' || return 4
import fcntl, sys
try:
    fcntl.flock(9, fcntl.LOCK_EX | fcntl.LOCK_NB)
except OSError as exc:
    sys.exit(f"run_core_envelope_campaign.sh: cannot lock record {sys.argv[1]}: {exc}")
PYEOF
}

# Keep all superseded diagnostics from this invocation together. A unique
# directory also protects earlier attempts made within the same second.
SUPERSEDED_DIR=""
archive_superseded() {
  local corn="$1" path="$2" mode="${3:-move}"
  if [[ -z "${SUPERSEDED_DIR}" ]]; then
    mkdir -p "${corn}/superseded"
    SUPERSEDED_DIR="$(mktemp -d "${corn}/superseded/attempt-XXXXXXXX")"
  fi
  if [[ "${mode}" == copy ]]; then
    cp "${path}" "${SUPERSEDED_DIR}/"
  else
    mv "${path}" "${SUPERSEDED_DIR}/"
  fi
}

# STOPPED is the outstanding-request ledger, including a submission whose
# client result has not yet been observed. Change only the named entry and
# replace the file atomically under the manifest lock. An interrupted retry
# leaves the old or new pending entry in place, even with a complete report.
update_stopped() {
  local stem="$1" status="${2:-}" line
  local marker="${CORNERS}/STOPPED" tmp="${CORNERS}/.STOPPED.tmp"
  {
    if [[ -f "${marker}" ]]; then
      while IFS= read -r line || [[ -n "${line}" ]]; do
        if [[ "${line}" != "${stem}:"* ]]; then
          printf '%s\n' "${line}"
        fi
      done < "${marker}"
    fi
    if [[ -n "${status}" ]]; then
      printf '%s: %s\n' "${stem}" "${status}"
    fi
  } > "${tmp}"
  if [[ -s "${tmp}" ]]; then
    mv "${tmp}" "${marker}"
  else
    rm -f "${marker}" "${tmp}"
  fi
}

refuse_stopped() {
  local marker="$1/STOPPED"
  if [[ -e "${marker}" ]]; then
    echo "run_core_envelope_campaign.sh: outstanding requests in ${marker}; resume the collection to retry them. Nothing published." >&2
    return 4
  fi
}

publish_outputs() {
  local dir="$1" rid="$2" sfx
  for sfx in "${SUFFIXES[@]}"; do
    [[ -f "${dir}/${rid}-${sfx}" ]] || { echo "run_core_envelope_campaign.sh: reduction lacks ${rid}-${sfx}; NOT publishing." >&2; return 2; }
  done
  refuse_existing_records "${rid}" || return 4
  mkdir -p "${RECORDS}" || return 4
  for sfx in "${SUFFIXES[@]}"; do
    ( set -o noclobber; cat "${dir}/${rid}-${sfx}" > "${RECORDS}/${rid}-${sfx}" ) || return 4
  done
}

# publish <record-id>: the offline release of a collected campaign. No klt and
# no fleet: the reports already under corners/<record-id>/ are reduced again,
# so the published summary carries the ratification state in force now.
# The reducer checks each live report against its requested netlist and
# requires a matching runner version and successful batch result.
publish_record() {
  local rid="$1" snap corn red_out pub client rc=0
  snap="${SCRIPT_DIR}/netlist-snapshots/${rid}"
  corn="${SCRIPT_DIR}/corners/${rid}"
  red_out="${corn}/reduction"
  pub="${corn}/publication"
  refuse_existing_records "${rid}" || return 4
  if [[ ! -f "${snap}/campaign-manifest.json" || ! -f "${red_out}/${rid}-summary.json" ]]; then
    echo "run_core_envelope_campaign.sh: publish: ${rid} is not a collected and reduced record (need netlist-snapshots/${rid}/campaign-manifest.json and corners/${rid}/reduction/${rid}-summary.json). Nothing published." >&2
    return 4
  fi
  lock_record "${snap}" || return 4
  refuse_existing_records "${rid}" || return 4
  refuse_stopped "${corn}" || return 4
  if ! python3 -I "${RED}" --op-band-status >/dev/null; then
    echo "run_core_envelope_campaign.sh: publish: PUBLICATION HELD: the control-replay rule's op-convergence band is not operator-ratified: $(python3 -I "${RED}" --op-band-status). Nothing published." >&2
    return 5
  fi
  client="$(summary_field "${red_out}/${rid}-summary.json" client_version_checked)"
  if [[ -e "${pub}" ]]; then
    archive_superseded "${corn}" "${pub}"
  fi
  python3 -I "${RED}" --snapshot-dir "${snap}" --corners-dir "${corn}" --out-dir "${pub}" \
    --client-version "${client}" --reference-summary "${REFERENCE}" || rc=$?
  if (( rc != 0 )); then
    echo "run_core_envelope_campaign.sh: publish: re-reduction of the collected reports exited ${rc}; NOT published (see ${pub})." >&2
    return "${rc}"
  fi
  if [[ "$(summary_field "${pub}/${rid}-summary.json" set)" != campaign ]]; then
    echo "run_core_envelope_campaign.sh: publish: ${rid} is not a campaign set; a control-only or gate set is never published. Nothing published." >&2
    return 2
  fi
  refuse_unpublishable "${pub}/${rid}-summary.json" || return 2
  publish_outputs "${pub}" "${rid}" || return $?
  echo "run_core_envelope_campaign.sh: published ${RECORDS}/${rid}-{cells.csv,split.csv,summary.json,summary.md} (offline, from ${corn}; no fleet run)"
  return 0
}

if [[ "${MODE}" == publish ]]; then
  [[ $# -ge 2 && "$2" =~ ^[A-Za-z0-9][A-Za-z0-9._-]*$ ]] || { echo "usage: run_core_envelope_campaign.sh publish <record-id>" >&2; exit 2; }
  publish_record "$2"
  exit $?
fi

command -v klt >/dev/null 2>&1 || { echo "run_core_envelope_campaign.sh: klt not on PATH." >&2; exit 3; }

BACKEND="${CORE_ENV_BACKEND:-${KLT_SIM_BACKEND:-}}"
if [[ "${BACKEND}" != "batch" ]]; then
  echo "run_core_envelope_campaign.sh: backend is '${BACKEND:-<unset>}', must be 'batch' (export KLT_SIM_BACKEND=batch). Refusing: no local fallback." >&2
  exit 3
fi

# The batch fleet is vCPU-budgeted; wait with backoff for capacity instead of
# failing the step on batch_no_capacity (host rule). Never falls back to local.
CAPACITY_WAIT="${CORE_ENV_CAPACITY_WAIT_S:-600}"

KLT_VERSION="$(klt --version 2>&1 | head -1)"
python3 -I "${GEN}" check-client -- "${KLT_VERSION}" || exit 3

GIT_SHA="$(cd "${REPO_ROOT}" && git rev-parse --short HEAD 2>/dev/null || echo unknown)"
STAMP="$(date -u +%Y%m%d-%H%M%S)"
RECORD_ID="${CORE_ENV_RECORD_ID:-${STAMP}-${GIT_SHA}}"
[[ "${MODE}" == gate ]] && RECORD_ID="${CORE_ENV_RECORD_ID:-gate-${STAMP}-${GIT_SHA}}"
[[ "${MODE}" == control-tight ]] && RECORD_ID="${CORE_ENV_RECORD_ID:-control-tight-${STAMP}-${GIT_SHA}}"
[[ "${RECORD_ID}" =~ ^[A-Za-z0-9][A-Za-z0-9._-]*$ ]] || { echo "invalid record id '${RECORD_ID}'" >&2; exit 2; }

RESUME="${CORE_ENV_RESUME:-0}"
MAX_REQUESTS="${CORE_ENV_MAX_REQUESTS:-0}"
DEADLINE_S="${CORE_ENV_DEADLINE_S:-0}"
case "${RESUME}" in 0|1) ;; *) echo "usage: CORE_ENV_RESUME must be 0 or 1" >&2; exit 2;; esac
[[ "${MAX_REQUESTS}" =~ ^[0-9]+$ ]] || { echo "usage: CORE_ENV_MAX_REQUESTS must be a non-negative integer" >&2; exit 2; }
[[ "${DEADLINE_S}" =~ ^[0-9]+$ ]] || { echo "usage: CORE_ENV_DEADLINE_S must be a non-negative integer" >&2; exit 2; }
START_S="${SECONDS}"

SNAP="${SCRIPT_DIR}/netlist-snapshots/${RECORD_ID}"
CORNERS="${SCRIPT_DIR}/corners/${RECORD_ID}"
LEDGER="${CORNERS}/collection.log"

if [[ "${MODE}" != gate ]]; then
  V="${CORE_ENV_GATE_VERDICT:-}"
  [[ -f "${V}" ]] || { echo "run_core_envelope_campaign.sh: ${MODE} needs CORE_ENV_GATE_VERDICT=<gate-verdict.json> from a passing gate." >&2; exit 3; }
  python3 -I "${GEN}" check-gate-verdict -- "${V}" "${KLT_VERSION}" || exit 3
fi

# An existing record id is resumed only on request, and only when it is this
# mode's own unfinished collection. Anything else stays append-only.
refuse_existing_records "${RECORD_ID}" || exit 4
RESUMING=0
if [[ -e "${SNAP}" || -e "${CORNERS}" ]]; then
  why=""
  [[ "${RESUME}" == 1 ]] || why="evidence is append-only, mint a new CORE_ENV_RECORD_ID"
  [[ -z "${why}" && "${MODE}" == control-tight ]] && why="the convergence probe is diagnostic and not resumable; mint a new CORE_ENV_RECORD_ID"
  [[ -z "${why}" && ! -f "${SNAP}/campaign-manifest.json" ]] && why="no request set is recorded under ${SNAP}"
  if [[ -z "${why}" ]]; then
    python3 -I - "${SNAP}/campaign-manifest.json" "${MODE}" "${RECORD_ID}" <<'PYEOF' || why="the request set under ${SNAP} is another mode's or another record id's"
import json, sys
m = json.load(open(sys.argv[1]))
sys.exit(0 if (m.get("set"), m.get("record_id")) == (sys.argv[2], sys.argv[3]) else 1)
PYEOF
  fi
  if [[ -z "${why}" ]]; then
    lock_record "${SNAP}" || exit 4
    refuse_existing_records "${RECORD_ID}" || exit 4
  fi
  if [[ -z "${why}" && ! -e "${CORNERS}/STOPPED" ]] && reduction_ready "${CORNERS}/reduction" "${RECORD_ID}"; then
    why="its collection is already reduced; release it with: run_core_envelope_campaign.sh publish ${RECORD_ID}"
  fi
  [[ -z "${why}" && -f "${CORNERS}/gate-verdict.json" ]] && why="its gate already has a verdict"
  if [[ -n "${why}" ]]; then
    echo "run_core_envelope_campaign.sh: ${SNAP} or ${CORNERS} exists and ${why} (CORE_ENV_RESUME=1 continues an interrupted collection of the same record id)." >&2
    exit 4
  fi
  RESUMING=1
fi

DONE_TEXT=""
FAILED=" "
if (( RESUMING )); then
  echo "run_core_envelope_campaign.sh: resume ${MODE} record ${RECORD_ID}; client ${KLT_VERSION}"
  python3 -I "${GEN}" verify-snapshot --snapshot-dir "${SNAP}"
  DONE_TEXT="$(python3 -I "${RED}" --list-complete --snapshot-dir "${SNAP}" --corners-dir "${CORNERS}" --client-version "${KLT_VERSION}")" || {
    echo "run_core_envelope_campaign.sh: cannot tell which requests are already collected; STOPPING." >&2; exit 4; }
  mkdir -p "${CORNERS}/superseded"
  # All pending requests are re-submitted even if their reports look complete.
  # Archive the previous diagnostics without removing any outstanding entries.
  if [[ -f "${CORNERS}/STOPPED" ]]; then
    while IFS=: read -r failed rest; do
      failed="${failed//[[:space:]]/}"
      if [[ -n "${failed}" ]]; then FAILED="${FAILED}${failed} "; fi
    done < "${CORNERS}/STOPPED"
    archive_superseded "${CORNERS}" "${CORNERS}/STOPPED" copy
  fi
else
  python3 -I "${GEN}" gen --record-id "${RECORD_ID}" --set "${MODE}" --backend batch --git-sha "${GIT_SHA}"
  lock_record "${SNAP}" || exit 4
  refuse_existing_records "${RECORD_ID}" || exit 4
  if [[ -e "${CORNERS}" ]]; then
    echo "run_core_envelope_campaign.sh: collection ${RECORD_ID} already started; use CORE_ENV_RESUME=1." >&2
    exit 4
  fi
  python3 -I "${GEN}" verify-snapshot --snapshot-dir "${SNAP}"
  mkdir -p "${CORNERS}"
  echo "run_core_envelope_campaign.sh: ${MODE} record ${RECORD_ID}; client ${KLT_VERSION}; backend batch"
fi
RUN_KIND="started"
if (( RESUMING )); then RUN_KIND="resumed"; fi
echo "${STAMP} ${MODE} record ${RECORD_ID} client ${KLT_VERSION} backend batch ${RUN_KIND}" >> "${LEDGER}"

DONE_SET=" ${DONE_TEXT//$'\n'/ } "
submitted=0
for req in "${SNAP}"/*.request.json; do
  stem="$(basename "${req}" .request.json)"
  report="${CORNERS}/${stem}.report.json"
  errlog="${CORNERS}/${stem}.stderr.log"
  art="${CORNERS}/${stem}.artifacts"
  if (( RESUMING )) && [[ "${DONE_SET}" == *" ${stem} "* && "${FAILED}" != *" ${stem} "* ]]; then
    echo "run_core_envelope_campaign.sh: ${stem} already collected; not re-submitted"
    continue
  fi
  # Either bound pauses the invocation before its next submission; the time
  # bound never leaves an invocation that has submitted nothing.
  if (( MAX_REQUESTS > 0 && submitted >= MAX_REQUESTS )) || (( DEADLINE_S > 0 && submitted > 0 && SECONDS - START_S >= DEADLINE_S )); then
    echo "run_core_envelope_campaign.sh: PAUSED after ${submitted} request(s) and $((SECONDS - START_S)) s; ${RECORD_ID} is not complete and nothing is reduced or published. Continue with: CORE_ENV_RESUME=1 CORE_ENV_RECORD_ID=${RECORD_ID} CORE_ENV_GATE_VERDICT=${CORE_ENV_GATE_VERDICT:-<gate-verdict.json>} $0 ${MODE}"
    echo "${STAMP} paused after ${submitted} submission(s) and $((SECONDS - START_S)) s" >> "${LEDGER}"
    exit 0
  fi
  # A report left by an interrupted or failed attempt is kept, not overwritten.
  if [[ -e "${report}" || -e "${errlog}" || -e "${art}" ]]; then
    for old in "${report}" "${errlog}" "${art}"; do
      if [[ -e "${old}" ]]; then
        archive_superseded "${CORNERS}" "${old}"
      fi
    done
  fi
  # Mark before launching the client so even a complete report written just
  # before an interruption cannot be collected without a successful retry.
  update_stopped "${stem}" "in progress"
  echo "run_core_envelope_campaign.sh: klt sim ${stem}"
  echo "${STAMP} submitted ${stem}" >> "${LEDGER}"
  submitted=$((submitted + 1))
  rc=0
  klt sim "${req}" -o "${art}" --backend batch --wait-for-capacity "${CAPACITY_WAIT}" --format json > "${report}" 2> "${errlog}" || rc=$?
  if [[ "${MODE}" == control-tight ]]; then
    if ! python3 -I "${GEN}" check-probe-report "${report}" "${req}" "${KLT_VERSION}" --exit-code "${rc}" 2>> "${errlog}"; then
      echo "run_core_envelope_campaign.sh: ${stem} returned an invalid probe report (see ${errlog}); STOPPING." >&2
      update_stopped "${stem}" "rc=${rc} (invalid probe report)"
      exit 4
    fi
    if (( rc != 0 )); then
      echo "${stem}: rc=${rc}" >> "${CORNERS}/NONZERO-EXIT"
    fi
  elif (( rc != 0 )); then
    echo "run_core_envelope_campaign.sh: ${stem} exited ${rc} (see ${errlog}); STOPPING. Nothing is published; no local fallback." >&2
    update_stopped "${stem}" "rc=${rc}"
    exit 4
  fi
  update_stopped "${stem}"
done
refuse_stopped "${CORNERS}" || exit 4
echo "${STAMP} loop finished; ${submitted} submission(s) this invocation" >> "${LEDGER}"

if [[ "${MODE}" == gate ]]; then
  python3 -I "${GEN}" verify-gate --snapshot-dir "${SNAP}" --corners-dir "${CORNERS}" \
    --client-version "${KLT_VERSION}" --out "${CORNERS}/gate-verdict.json"
  echo "run_core_envelope_campaign.sh: gate verdict ${CORNERS}/gate-verdict.json (plumbing only)"
  exit 0
fi

if [[ "${MODE}" == control-tight ]]; then
  n_probe="0"; [[ -f "${CORNERS}/NONZERO-EXIT" ]] && n_probe="$(grep -c "" "${CORNERS}/NONZERO-EXIT")"
  echo "run_core_envelope_campaign.sh: convergence probe ${RECORD_ID} collected under ${CORNERS} (${n_probe} request(s) with a non-converged corner; diagnostic; not reduced, not published)."
  exit 0
fi

# Reduce into the corners dir first; records/ is reached only through the
# same live-report validation as offline publish, the never-publish guards
# and the publication hold below.
BAND_HELD=0
BAND="$(python3 -I "${RED}" --op-band-status)" || BAND_HELD=1
RED_OUT="${CORNERS}/reduction"
if [[ -e "${RED_OUT}" ]]; then
  archive_superseded "${CORNERS}" "${RED_OUT}"
fi
RC=0
python3 -I "${RED}" --snapshot-dir "${SNAP}" --corners-dir "${CORNERS}" --out-dir "${RED_OUT}" \
  --client-version "${KLT_VERSION}" --reference-summary "${REFERENCE}" || RC=$?
if (( RC != 0 )); then
  echo "run_core_envelope_campaign.sh: reduction exit ${RC}; NOT published to records/ (see ${CORNERS}/reduction/)." >&2
  exit "${RC}"
fi
if [[ "${MODE}" == control ]]; then
  if (( BAND_HELD )); then
    echo "run_core_envelope_campaign.sh: control replay holds under the ruled comparison, whose op-convergence band is NOT operator-ratified: not evidence until it is (reduction in ${CORNERS}/reduction/). A control-only set is never published to records/."
  else
    echo "run_core_envelope_campaign.sh: control replay holds under the ruled comparison (stored precision + ratified op band; reduction in ${CORNERS}/reduction/). A control-only set is never published to records/."
  fi
  exit 0
fi
refuse_unpublishable "${RED_OUT}/${RECORD_ID}-summary.json" || exit 2
if (( BAND_HELD )); then
  {
    echo "record_id=${RECORD_ID}"
    echo "held_at=$(date -u +%Y-%m-%dT%H:%M:%SZ)"
    echo "reason=the control-replay rule's op-convergence band is not operator-ratified (see OP_BAND_RATIFICATION)"
    echo "band=${BAND}"
    echo "release=once the operator's ruling is recorded in reduce_core_envelope_campaign.py (OP_BAND_RATIFIED): run_core_envelope_campaign.sh publish ${RECORD_ID}"
  } > "${CORNERS}/HELD"
  echo "${STAMP} collected and reduced; PUBLICATION HELD (op band not ratified)" >> "${LEDGER}"
  echo "run_core_envelope_campaign.sh: PUBLICATION HELD: campaign ${RECORD_ID} is collected and reduced under a comparison rule whose op-convergence band is not operator-ratified. Nothing is copied to records/ (see ${CORNERS}/HELD). Release after the ruling with: $0 publish ${RECORD_ID}"
  exit 5
fi
publish_outputs "${RED_OUT}" "${RECORD_ID}"
echo "${STAMP} published to records/" >> "${LEDGER}"
echo "run_core_envelope_campaign.sh: published ${RECORDS}/${RECORD_ID}-{cells.csv,split.csv,summary.json,summary.md}"
