#!/usr/bin/env bash
# RETIRED: evidence of how the reports in this record were collected, not a
# tool. It cannot be rerun safely (an ambiguous submit can cancel a running job
# or launch a second one, a ledger entry is trusted without its report, and its
# receipts are not redacted), so it refuses to run. To finish the hot set, run
# run_rb_bracket.sh hot under a new record id.
echo "collect-driver-v2.sh: retired evidence; use run_rb_bracket.sh hot under a new record id" >&2
exit 2
#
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

WT="${WT:-/home/ubuntu/GitHub/sg13g2-lna/.loom/worktrees/issue-693}"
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

# -> "<status>|<remote state>|<remote exit_code>|<runner klt>" of one report file, or "invalid"
report_facts() {
  python3 -I - "$1" <<'PYEOF'
import json, sys
try:
    d = json.load(open(sys.argv[1]))
except Exception:
    print("invalid"); sys.exit(0)
if not isinstance(d, dict) or "status" not in d or "corners" not in d:
    print("invalid"); sys.exit(0)
r = ((d.get("environment") or {}).get("remote")) or {}
print("|".join(str(x) for x in (d.get("status"), r.get("state"), r.get("exit_code"), r.get("runner_klt_version"))))
PYEOF
}

# 0 a parsed report shows the client's klt on the runner; 1 a parsed report shows another; 2 none yet.
# `klt --version` prints "klt x.y.z"; the report carries "x.y.z".
runner_verdict() {
  local f rv cv="${KLT_VERSION##* }"
  for f in "${CORN}"/*.report.json; do
    [[ -s "${f}" ]] || continue
    rv="$(report_facts "${f}" | cut -d'|' -f4)"
    [[ "${rv}" == "${cv}" ]] && return 0
    case "${rv}" in ""|invalid|None) continue ;; esac
    return 1
  done
  return 2
}

set_state() { printf '%s %s\n' "$2" "${3:-}" > "${LEDGER}/$1"; }
state_of() { read -r st job <<< "$(cat "${LEDGER}/$1" 2>/dev/null)"; echo "${st:-none} ${job:-}"; }

job_state() {
  klt sim "${SNAP}/$1.request.json" --backend batch --job-status "$2" --format json 2>/dev/null \
    | python3 -I -c 'import json,sys
try:
    d = json.load(sys.stdin); print(d.get("state") or (d.get("error") or {}).get("code") or "?")
except Exception:
    print("?")'
}
cancel_job() {
  klt sim "${SNAP}/$1.request.json" --backend batch --cancel "$2" --format json > "${CORN}/$1.cancel.$(date -u +%H%M%S).json" 2>&1 || true
  note "$1: cancelled job $2"
}

# wait for a job to end and collect its report; the report is published under
# its final name only once it parses
attach_job() {
  local stem="$1" req="${SNAP}/$1.request.json" job="$2" a=0 rc facts st
  while (( a < ATTACH_TRIES )); do
    a=$((a + 1))
    klt sim "${req}" --backend batch --attach "${job}" --format json \
      -o "${CORN}/${stem}" > "${CORN}/${stem}.attach.stdout.json" 2> "${CORN}/${stem}.attach.stderr.log"
    rc=$?
    # klt writes the member report under -o as the batch-set does; it wins over stdout
    if [[ -s "${CORN}/${stem}/report.json" ]]; then
      cp "${CORN}/${stem}/report.json" "${CORN}/${stem}.report.json.part"
    elif [[ -s "${CORN}/${stem}.attach.stdout.json" ]]; then
      cp "${CORN}/${stem}.attach.stdout.json" "${CORN}/${stem}.report.json.part"
    fi
    facts="invalid"
    if [[ -s "${CORN}/${stem}.report.json.part" ]]; then facts="$(report_facts "${CORN}/${stem}.report.json.part")"; fi
    rm -f "${CORN}/${stem}.report.json.part"
    st="${facts#*|}"; st="${st%%|*}"
    case "${facts}" in
      invalid|"") ;;
      *)
        case "${st}" in
          pending|running|interrupted|None) ;;
          *)
            if [[ -s "${CORN}/${stem}/report.json" ]]; then cp "${CORN}/${stem}/report.json" "${CORN}/${stem}.report.json"
            else cp "${CORN}/${stem}.attach.stdout.json" "${CORN}/${stem}.report.json"; fi
            note "${stem}: collected job ${job} (attach exit ${rc}; ${facts})"
            case "${st}" in done) set_state "${stem}" collected "${job}" ;; *) set_state "${stem}" job_${st} "${job}" ;; esac
            return 0 ;;
        esac ;;
    esac
    st="$(job_state "${stem}" "${job}")"
    note "${stem}: attach ${a} exit ${rc}, facts '${facts}', job state ${st}"
    case "${st}" in
      pending|running|interrupted|"?"|launched|submitted) sleep 30 ;;
      *) set_state "${stem}" uncollected "${job}"; return 1 ;;
    esac
  done
  note "${stem}: attach gave up after ${ATTACH_TRIES} tries; job ${job} stays recoverable with --attach"
  set_state "${stem}" uncollected "${job}"
  return 1
}

submit_member() {
  local stem="$1" req="${SNAP}/$1.request.json" tries=0 rc job out
  while :; do
    if (( confirmed == 0 )); then
      runner_verdict; v=$?
      (( v == 1 )) && return 9
      (( v == 0 )) && confirmed=1
    fi
    tries=$((tries + 1))
    out="${CORN}/${stem}.submit.$(date -u +%H%M%S).$tries"
    note "${stem}: submit attempt ${tries} (--submit-only, --wait-for-capacity ${WAIT})"
    klt sim "${req}" --backend batch --submit-only --wait-for-capacity "${WAIT}" --format json \
      -o "${CORN}/${stem}" > "${out}.json" 2> "${out}.stderr.log"
    rc=$?
    if (( rc == 0 )); then break; fi
    note "${stem}: submit attempt ${tries} refused, exit ${rc}: $(tail -c 300 "${out}.stderr.log" | tr '\n' ' ')"
    # A refused attempt leaves an accepted job that nobody launches: cancel it.
    job="$(grep -ohE 'klt-sim-[0-9a-f]{12}' "${out}.stderr.log" "${out}.json" 2>/dev/null | head -1 || true)"
    if [[ -n "${job}" ]]; then cancel_job "${stem}" "${job}"; fi
    set_state "${stem}" refused "${rc}"
    sleep $((40 + RANDOM % 40))
  done
  job="$(python3 -I -c 'import json,sys; d=json.load(open(sys.argv[1])); print(d.get("job_id") or "")' "${out}.json" 2>/dev/null || true)"
  if [[ -z "${job}" ]]; then
    note "${stem}: submit exit 0 without a job id; STOPPING this member"
    set_state "${stem}" submit_noid ""
    return 1
  fi
  note "${stem}: job ${job} submitted and launched (attempt ${tries})"
  set_state "${stem}" submitted "${job}"
  attach_job "${stem}" "${job}" &
  ATTACH_PIDS+=("$!")
  return 0
}

lane() {
  local i stem st job
  while :; do
    i="$(take)"
    (( i >= ${#ORDER[@]} )) && break
    stem="${ORDER[$i]}"
    read -r st job <<< "$(state_of "${stem}")"
    case "${st}" in
      collected|job_*) continue ;;
      submitted|uncollected)
        js="$(job_state "${stem}" "${job}")"
        case "${js}" in
          done|pending|running|interrupted)
            note "${stem}: resuming job ${job} (state ${js})"
            attach_job "${stem}" "${job}" && continue
            st=resubmit ;;
          *) note "${stem}: job ${job} is ${js}; submitting again" ; st=resubmit ;;
        esac ;;
    esac
    submit_member "${stem}"; rc=$?
    (( rc == 9 )) && { note "lane $$ stops: a parsed report shows another runner klt than the client ${KLT_VERSION}"; return 9; }
  done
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
confirmed=0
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
for p in "${PIDS[@]}"; do wait "${p}" || rc=$?; done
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
