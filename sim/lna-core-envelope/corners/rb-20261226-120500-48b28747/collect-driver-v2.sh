#!/usr/bin/env bash
# Scratch collection driver, v2 (resume-capable), for the issue-#693 hot set
# (record rb-20261226-120500-48b28747). v1 (collect-driver.sh, 12:00 to 12:25
# UTC) ran six submit lanes at once and aborted on its own first launched job:
# it read the empty stdout file of a still-running --attach as "a report that
# shows another runner klt". v2 fixes that (a report counts only once it
# parses), resumes from <corners>/ledger/, and runs RB_K lanes (default 2)
# over one shared queue so this record's own launch evaluations rarely
# overlap: six at once counted 192 vCPU against every launch, their own
# included (the 12:27 UTC refusal of a probe: "192 vCPU held by 6 other
# launch(es) with unconfirmed admission"). Its first run (12:35 to 12:53 UTC)
# stopped lane 1 on a second fault of the same check: it compared the report's
# runner version "0.10.0" with `klt --version`'s text "klt 0.10.0", so the
# first good report read as another runner. Nothing was cancelled for it; the
# comparison and the restart (the ledger, not the queue pointer, says what is
# done) are fixed below.
#
# Restarting is safe: the ledger is written before each submit, earlier jobs of
# a member are looked up before a new one is launched, and a member whose job
# state cannot be established is held (exit 1) instead of resubmitted. A report
# is accepted only from the attached job, done, on the client's klt.
#
# It repeats the `hot` steps of run_rb_bracket.sh (same preconditions, same
# `gen --set rb-hot` or a verified existing snapshot, same client and gate
# checks) and changes ONLY how the requests reach the fleet:
#   * order: the array `s_fixi_a80` first (the sizing the bracket was filed
#     for), then the committed core `s_ctrl_a8`; steps rb100 (scale 1.0) and
#     rb01 (near-zero limit) first;
#   * one `klt sim --submit-only` + `--attach` per request instead of one
#     `--batch-set`, because a batch-set stops submitting once an abandoned
#     member still holds a pending job (klayout-tools#5849);
#   * the request -> job id mapping is in <corners>/ledger/<stem> as each job
#     is accepted, so a later `--attach` can finish the collection.
#
# Nothing is run locally. Not part of the tooling; kept with the evidence.
#   collect-driver-v2.sh plan   -> print the collection order and exit
set -uo pipefail

WT="${WT:-$(cd "$(dirname "${BASH_SOURCE[0]}")/../../../.." && pwd)}"
ENV="${WT}/sim/lna-core-envelope"
GEN="${ENV}/core_envelope_campaign.py"
VERDICT="${RB_GATE_VERDICT:-${ENV}/corners/rbgate-20261225-060314-574b12a2/gate-verdict.json}"
ID="${RB_RECORD_ID:-rb-20261226-120500-48b28747}"
K="${RB_K:-2}"
WAIT="${RB_WAIT:-600}"
ATTACH_TRIES="${RB_ATTACH_TRIES:-12}"
SNAP="${ENV}/netlist-snapshots/${ID}"
CORN="${ENV}/corners/${ID}"
LEDGER="${CORN}/ledger"
QUEUE="${CORN}/queue.next"
# job ids that ended without an acceptable result; never adopted again
REJECTED="${CORN}/rejected-jobs"
export KLT_SIM_BACKEND=batch
export PDK_ROOT="${PDK_ROOT:-/home/ubuntu/share/pdk}"
export TMPDIR="${RB_TMPDIR:-/tmp/rb693-collect/tmp}"

note() { printf '%s %s\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$*" >> "${CORN}/collection.log"; }

order() {
  local pair sz loss step an
  for pair in s_fixi_a80:ideal s_fixi_a80:lc_em s_ctrl_a8:lc_em s_ctrl_a8:ideal; do
    sz="${pair%%:*}"; loss="${pair##*:}"
    for step in rb100 rb01 rb50 rb25 rb10 rb05; do
      for an in op noise sp_band; do
        echo "rb__${sz}__${loss}__${step}__${an}"
      done
    done
  done
}

# -> "<verdict>|<status>|<remote state>|<remote exit_code>|<runner klt>|<job id>"
# of one report file against job $2 and the client's klt. verdict: ok, rejected
# (terminal, no usable result), mismatch (another runner klt), foreign (another
# job's report) or waiting (nothing terminal yet). `klt --version` prints
# "klt x.y.z"; the report carries "x.y.z".
report_facts() {
  python3 -I - "$1" "$2" "${KLT_VERSION##* }" <<'PYEOF'
import json, sys
path, job, client = sys.argv[1:]
try:
    d = json.load(open(path))
    status = d["status"]
    d["corners"]
    r = d["environment"]["remote"]
    state, code = r.get("state"), r.get("exit_code")
    runner, got = r.get("runner_klt_version"), r.get("job_id")
except Exception:
    print("waiting"); sys.exit(0)
if state in (None, "pending", "running", "interrupted"):
    verdict = "waiting"
elif got != job:
    verdict = "foreign"
elif runner is not None and runner != client:
    verdict = "mismatch"
elif state == "done" and runner == client and status in ("pass", "fail"):
    verdict = "ok"
else:
    verdict = "rejected"
print("|".join(str(x) for x in (verdict, status, state, code, runner, got)))
PYEOF
}

set_state() { printf '%s %s\n' "$2" "${3:-}" > "${CORN}/.ledger.$1" && mv "${CORN}/.ledger.$1" "${LEDGER}/$1"; }
state_of() { read -r st job <<< "$(cat "${LEDGER}/$1" 2>/dev/null)"; echo "${st:-none} ${job:-}"; }

job_state() {
  klt sim "${SNAP}/$1.request.json" --backend batch --job-status "$2" --format json 2>/dev/null \
    | python3 -I -c 'import json,sys
try:
    d = json.load(sys.stdin); print(d.get("state") or (d.get("error") or {}).get("code") or "?")
except Exception:
    print("?")'
}

# klt's operational JSON includes the storage location even though its reports
# omit it. Keep the object path and job id for recovery. Read each small JSON
# receipt as a whole (-z) and stream human diagnostics line by line (-u).
redact_batch_location() {
  LC_ALL=C sed "$1" -E \
    -e 's#("bucket"[[:space:]]*:[[:space:]]*")[^"]*"#\1<bucket>"#g' \
    -e 's#s3://[[:alnum:]._-]+#s3://<bucket>#g'
}

save_receipt() {
  local out="$1"
  shift
  local -a status
  {
    klt sim "$@" | redact_batch_location -z > "${out}.json"
    status=("${PIPESTATUS[@]}")
    (( status[1] == 0 )) || return 74
    return "${status[0]}"
  } 2>&1 | redact_batch_location -u > "${out}.stderr.log"
  status=("${PIPESTATUS[@]}")
  (( status[1] == 0 )) || return 74
  return "${status[0]}"
}

cancel_job() {
  local out
  out="${CORN}/$1.cancel.$(date -u +%H%M%S)"
  if ! save_receipt "${out}" "${SNAP}/$1.request.json" --backend batch --cancel "$2" --format json; then
    note "$1: could not confirm cancellation of job $2"
    return 1
  fi
  note "$1: cancelled job $2"
}

# wait for one job to end and collect its report. Every attach writes into a
# directory of its own, so only what this job returned can be published, and a
# rejected result stays there for diagnosis. 9 = another runner klt.
attach_job() {
  local stem="$1" req="${SNAP}/$1.request.json" job="$2" a=0 rc facts st dir src
  while (( a < ATTACH_TRIES )); do
    a=$((a + 1))
    mkdir -p "${CORN}/${stem}"
    dir="$(mktemp -d "${CORN}/${stem}/attach.${job}.XXXXXX")" || return 1
    klt sim "${req}" --backend batch --attach "${job}" --format json -o "${dir}" \
      2> >(redact_batch_location -u > "${dir}/attach.stderr.log") > "${dir}/attach.stdout.json"
    rc=$?
    # klt writes the member report under -o as the batch-set does; it wins over stdout
    src="${dir}/report.json"
    [[ -s "${src}" ]] || src="${dir}/attach.stdout.json"
    facts="$(report_facts "${src}" "${job}")"
    case "${facts%%|*}" in
      ok)
        cp "${src}" "${CORN}/${stem}.report.json.part" \
          && mv "${CORN}/${stem}.report.json.part" "${CORN}/${stem}.report.json" || return 1
        note "${stem}: collected job ${job} (attach exit ${rc}; ${facts})"
        set_state "${stem}" collected "${job}"
        return 0 ;;
      rejected|mismatch)
        echo "${job}" >> "${REJECTED}"
        note "${stem}: rejected the result of job ${job} (attach exit ${rc}; ${facts}); kept in ${dir#"${CORN}/"}"
        set_state "${stem}" job_failed "${job}"
        if [[ "${facts%%|*}" == mismatch ]]; then : > "${MISMATCH}"; return 9; fi
        return 1 ;;
    esac
    st="$(job_state "${stem}" "${job}")"
    note "${stem}: attach ${a} exit ${rc}, facts '${facts}', job state ${st}"
    case "${st}" in
      done|pending|running|interrupted|"?") sleep 30 ;;
      *) break ;;
    esac
  done
  note "${stem}: not collected after ${a} attach(es); job ${job} stays recoverable with --attach"
  set_state "${stem}" uncollected "${job}"
  return 1
}

# job ids klt reported in the submit/cancel receipts whose names start with $1
receipt_jobs() {
  grep -ohE '(batch job klt-sim-[0-9a-f]{12} submitting|"job_id"[[:space:]]*:[[:space:]]*"klt-sim-[0-9a-f]{12}")' \
    "$1"*json "$1"*stderr.log 2>/dev/null | grep -oE 'klt-sim-[0-9a-f]{12}' | sort -u
}

# What may be done with a member that has no accepted report. Prints "submit",
# "adopt <job>" or "hold <why>": a new job is launched only when every earlier
# one is known to have ended.
reconcile() {
  local stem="$1" st ref id js live="" n=0
  read -r st ref <<< "$(state_of "$1")"
  if [[ "${st}" == submitting && -z "$(receipt_jobs "${CORN}/${ref}.")" ]]; then
    echo "hold the interrupted submit ${ref} names no job; check klt sim --list-jobs, then remove ledger/${stem}"
    return
  fi
  case "${st}" in submitted|uncollected) ;; *) ref="" ;; esac
  for id in $({ receipt_jobs "${CORN}/${stem}.submit."; [[ -z "${ref}" ]] || echo "${ref}"; } | sort -u); do
    grep -qxF "${id}" "${REJECTED}" 2>/dev/null && continue
    js="$(job_state "${stem}" "${id}")"
    case "${js}" in
      done|pending|running|interrupted) live="${id}"; n=$((n + 1)) ;;
      failed|timeout|cancelled) ;;
      *) echo "hold job ${id} has unknown state ${js}"; return ;;
    esac
  done
  case "${n}" in
    0) echo submit ;;
    1) echo "adopt ${live}" ;;
    *) echo "hold ${n} earlier jobs are still live" ;;
  esac
}

submit_member() {
  local stem="$1" req="${SNAP}/$1.request.json" tries=0 rc job out
  while :; do
    [[ -e "${MISMATCH}" ]] && return 9
    tries=$((tries + 1))
    out="${CORN}/${stem}.submit.$(date -u +%H%M%S).$$-${tries}"
    note "${stem}: submit attempt ${tries} (--submit-only, --wait-for-capacity ${WAIT})"
    # written before the launch, so an interrupted submit is never forgotten
    set_state "${stem}" submitting "${out##*/}"
    save_receipt "${out}" "${req}" --backend batch --submit-only --wait-for-capacity "${WAIT}" \
      --format json -o "${CORN}/${stem}"
    rc=$?
    if (( rc == 74 )); then
      note "${stem}: could not save the submit receipt or diagnostics; check the job before retrying"
      return 1
    fi
    job="$(receipt_jobs "${out}." | head -1)"
    if (( rc == 0 )); then break; fi
    note "${stem}: submit attempt ${tries} refused, exit ${rc}: $(tail -c 300 "${out}.stderr.log" | tr '\n' ' ')"
    # A refused attempt leaves an accepted job that nobody launches: cancel it.
    if [[ -n "${job}" ]]; then
      if ! cancel_job "${stem}" "${job}"; then
        set_state "${stem}" submitted "${job}"
        return 1
      fi
    elif (( rc >= 128 )); then
      note "${stem}: submit was killed before it named a job; holding the member"
      return 1
    fi
    set_state "${stem}" refused "${rc}"
    sleep $((40 + RANDOM % 40))
  done
  if [[ -z "${job}" ]]; then
    note "${stem}: submit exit 0 without a job id; holding the member"
    return 1
  fi
  note "${stem}: job ${job} submitted and launched (attempt ${tries})"
  set_state "${stem}" submitted "${job}"
  attach_job "${stem}" "${job}" &
  attach_pids+=("$!")
  return 0
}

lane() {
  local i stem st job what arg rc pid result=0
  local -a attach_pids=()
  while [[ ! -e "${MISMATCH}" ]]; do
    i="$(take)"
    (( i >= ${#ORDER[@]} )) && break
    stem="${ORDER[$i]}"
    read -r st job <<< "$(state_of "${stem}")"
    [[ "${st}" == collected ]] && continue
    read -r what arg <<< "$(reconcile "${stem}")"
    case "${what}" in
      submit) submit_member "${stem}"; rc=$? ;;
      adopt)
        note "${stem}: resuming job ${arg}"
        set_state "${stem}" submitted "${arg}"
        attach_job "${stem}" "${arg}"; rc=$? ;;
      *) note "${stem}: held, not resubmitted: ${arg}"; rc=1 ;;
    esac
    (( rc == 0 )) || result=1
  done
  for pid in "${attach_pids[@]}"; do wait "${pid}" || result=1; done
  [[ -e "${MISMATCH}" ]] && return 9
  return "${result}"
}

take() {
  (
    flock 9
    n="$(cat "${QUEUE}" 2>/dev/null || echo 0)"
    echo $((n + 1)) > "${QUEUE}"
    echo "${n}"
  ) 9>"${CORN}/queue.lock"
}

# ---- preconditions: the runner's `hot` (run_rb_bracket.sh), unchanged ----------
ORDER=()
while IFS= read -r s; do ORDER+=("$s"); done < <(order)
if [[ "${1:-}" == plan ]]; then echo "${ORDER[@]}"; exit 0; fi
command -v klt >/dev/null 2>&1 || { echo "klt not on PATH" >&2; exit 3; }
KLT_VERSION="$(klt --version 2>&1 | head -1)"
python3 -I "${GEN}" check-client -- "${KLT_VERSION}" || exit 3
[[ -f "${VERDICT}" ]] || { echo "RB_GATE_VERDICT missing" >&2; exit 3; }
python3 -I "${GEN}" check-gate-verdict -- "${VERDICT}" "${KLT_VERSION}" || exit 3
for sfx in cells.csv readback.csv summary.json summary.md; do
  [[ -e "${ENV}/records/${ID}-${sfx}" ]] && { echo "records/${ID}-${sfx} exists" >&2; exit 4; }
done
mkdir -p "${TMPDIR}" "${LEDGER}"
if [[ -f "${SNAP}/campaign-manifest.json" ]]; then
  python3 -I "${GEN}" verify-snapshot --snapshot-dir "${SNAP}" || exit 4
  # the ledger, not the queue pointer, says what is done: walk the order again
  echo 0 > "${QUEUE}"
else
  [[ -e "${SNAP}" || -e "${CORN}/client-version" ]] && { echo "${SNAP} or a started ${CORN} exists without a snapshot" >&2; exit 4; }
  SHA="$(cd "${WT}" && git rev-parse --short HEAD)"
  python3 -I "${GEN}" gen --record-id "${ID}" --set rb-hot --backend batch --git-sha "${SHA}" || exit 4
  python3 -I "${GEN}" verify-snapshot --snapshot-dir "${SNAP}" || exit 4
  echo "${KLT_VERSION}" > "${CORN}/client-version"
  echo 0 > "${QUEUE}"
fi
want="$(python3 -I -c 'import json,sys; print(len(json.load(open(sys.argv[1]))["requests"]))' "${SNAP}/campaign-manifest.json")"
if [[ "${#ORDER[@]}" != "${want}" ]] \
   || ! printf '%s\n' "${ORDER[@]}" | sort | diff -u - <(ls "${SNAP}" | sed -n 's/\.request\.json$//p' | grep '^rb__' | sort) >/dev/null; then
  echo "collect-driver: the ordered list is not the snapshot's ${want} requests" >&2
  exit 4
fi
MISMATCH="$(mktemp -u "${TMPDIR}/runner-mismatch.XXXXXX")"
note "$(basename "$0") start: ${#ORDER[@]} members, K=${K} lanes over one queue, capacity wait ${WAIT}s, client ${KLT_VERSION}, next index $(cat "${QUEUE}" 2>/dev/null || echo 0); ledger: $(python3 -I - "${LEDGER}" <<'PYEOF'
import sys, os, collections
d = sys.argv[1]
c = collections.Counter(open(os.path.join(d, f)).read().split()[0] for f in os.listdir(d))
print(", ".join(f"{k} {v}" for k, v in sorted(c.items())) or "empty")
PYEOF
)"

PIDS=()
for ((l = 0; l < K; l++)); do
  lane & PIDS+=("$!")
  (( l + 1 < K )) && sleep 50
done
rc=0
for p in "${PIDS[@]}"; do
  wait "${p}"; lane_rc=$?
  # A runner mismatch still triggers cancellation if another lane also failed.
  if (( rc == 0 || lane_rc == 9 )); then rc=${lane_rc}; fi
done
if (( rc == 9 )); then
  note "ABORT: a parsed report shows another runner klt than the client ${KLT_VERSION}; cancel what this record still holds"
  for f in "${LEDGER}"/*; do
    stem="$(basename "${f}")"; read -r st job <<< "$(cat "${f}")"
    case "${st}" in submitted|uncollected) cancel_job "${stem}" "${job}" ;; esac
  done
  exit 3
fi
note "lanes finished: $(python3 -I - "${LEDGER}" <<'PYEOF'
import sys, os, collections
d = sys.argv[1]
c = collections.Counter(open(os.path.join(d, f)).read().split()[0] for f in os.listdir(d))
print(", ".join(f"{k} {v}" for k, v in sorted(c.items())))
PYEOF
)"
exit "${rc}"
