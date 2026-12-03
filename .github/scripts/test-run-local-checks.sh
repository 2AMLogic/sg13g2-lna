#!/usr/bin/env bash
# Drift self-test for run-local-checks.sh (issue #108).
#
# Compares whole commands, not tokens. The workflow's single-line `run:`
# commands (with "origin/${{ github.base_ref }}" read as the runner's
# "$base") must equal, in order and exactly once each, the commands the
# runner passes to `step` (text after the quoted label, `\` continuations
# joined; comments and `skip` lines never count).
#
# Block-scalar steps (`run: |` / `run: >`) are matched by step name and each
# one must be handled explicitly below; an unknown one FAILS loudly:
#   - "Install pinned ShellCheck 0.10.0" / "Install pinned klt": CI installs.
#   - "Install xschem" / "Fetch pinned IHP-Open-PDK v0.3.0": installs, never
#     mirrored (the runner probes for xschem + the PDK and SKIPs when absent).
#   - "Installed ShellCheck is exactly 0.10.0": runner must probe the same
#     `shellcheck --version | grep -qx 'version: 0.10.0'`.
#   - "No committed sim/ evidence modified, deleted or renamed" (issue #391):
#     CI resolves the base from the event (PR: origin/<base_ref>;
#     merge_group: the trial-merge merge_group.base_sha) and the block must
#     end in `check-sim-append-only --base "$BASE"`; the runner is
#     event-agnostic and plays the event's role with its own `--base <ref>`
#     flag, so the mirrored step is `check-sim-append-only --base "$base"`.
#   - "T1 verdict of record is current" (issue #446): the same event
#     selection (merge_group: merge_group.base_sha; pull_request:
#     origin/<base_ref>), and the block must carry all three invocations —
#     `--base "$MG_BASE"`, `--base "$PR_BASE"` and the bare no-base form
#     for pushes to main that check-repo-hygiene.py pins verbatim; the
#     runner mirrors with its `--base` step plus the bare no-base step.
#   - "Lint tracked first-party Bash": body (minus `set -euo pipefail`,
#     `exit 1` read as `return 1`) must equal the runner's shell_lint()
#     body line for line, and the runner must run `step ... shell_lint`.
# Single-line install steps ("Install pinned klt") are likewise never mirrored.
#
# Cases:
#   1. the committed runner matches the workflow               -> passes
#   2. each `step` statement deleted, one at a time, from a copy -> FAILS
#   3. a line removed from the copied shell-lint discovery       -> FAILS
#   4. an unhandled `run: |` step added to a workflow copy       -> FAILS
#   5. extraction found a sane number of commands (no vacuous pass)
#   6. an attest step (items 1, 9, 10) removed from a copy       -> FAILS;
#      the runner must also keep a pinned-klt fallback for the gated
#      attest/signoff steps (issue #357: without one they are always
#      skipped on dev-build hosts, the #355 failure shape)
set -u
HERE="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(cd "$HERE/../.." && pwd)"
WF="$ROOT/.github/workflows/signoff.yml"
RUNNER="$HERE/run-local-checks.sh"
[ -f "$WF" ] || { echo "FAIL: $WF missing" >&2; exit 1; }
[ -f "$RUNNER" ] || { echo "FAIL: $RUNNER missing" >&2; exit 1; }
TMP="$(mktemp -d)"; trap 'rm -rf "$TMP"' EXIT
pass=0; fail=0
ok() { echo "PASS: $1"; pass=$((pass+1)); }
bad() { echo "FAIL: $1"; fail=$((fail+1)); }
# Literal strings (no expansion intended): the workflow's base-ref argument
# and the runner's equivalent.
# shellcheck disable=SC2016
BASE_WF='"origin/${{ github.base_ref }}"'
# shellcheck disable=SC2016
BASE_RN='"$base"'
# Literal string: the runner's sim-append-only step command (issue #391) —
# the mirror of the workflow block, filtered from the whole-command diff
# like `shell_lint` is.
# shellcheck disable=SC2016
SIM_RN='.github/scripts/check-sim-append-only --base "$base"'
# Literal strings: the runner's two check-signoff.sh step commands
# (issue #446) — the --base mirror of the workflow block's event-selected
# invocations and the bare push-to-main form. Both are filtered from the
# whole-command diff (the block's event plumbing has no single-command
# equivalent) and asserted explicitly below.
# shellcheck disable=SC2016
SIGN_RN='.github/scripts/check-signoff.sh --base "$base"'
# shellcheck disable=SC2016
SIGN_BARE='.github/scripts/check-signoff.sh'

# Workflow -> records, one per line:
#   CMD<TAB><step name><TAB><command>      single-line run:
#   BLOCK<TAB><step name>                  run: | or run: >, then
#   BODY<TAB><line>                        its body, leading whitespace trimmed
wf_records() {
  awk '
    function trim(s) { sub(/^[[:space:]]+/, "", s); sub(/[[:space:]]+$/, "", s); return s }
    inblock {
      if ($0 ~ /^[[:space:]]*$/) next
      match($0, /^[[:space:]]*/)
      if (RLENGTH > runind) { print "BODY\t" trim($0); next }
      inblock = 0
    }
    /^[[:space:]]*- / {
      name = ""
      if ($0 ~ /^[[:space:]]*- name:/) { name = $0; sub(/^[[:space:]]*- name:[[:space:]]*/, "", name) }
    }
    /^[[:space:]]*(- )?run:/ {
      match($0, /^[[:space:]]*(- )?/); runind = RLENGTH
      v = $0; sub(/^[[:space:]]*(- )?run:[[:space:]]*/, "", v); v = trim(v)
      if (v ~ /^[|>]/) { inblock = 1; print "BLOCK\t" name; next }
      print "CMD\t" name "\t" v
    }
  ' "$1"
}

# Runner -> "<line no><TAB><command>" for every `step` statement.
runner_steps() {
  awk '
    function trim(s) { sub(/^[[:space:]]+/, "", s); sub(/[[:space:]]+$/, "", s); return s }
    function take(s) {
      s = trim(s)
      if (s ~ /\\$/) { sub(/[[:space:]]*\\$/, "", s); more = 1 } else more = 0
      cur = (cur == "" ? s : cur " " s)
      if (!more) { print start "\t" cur; cur = ""; cont = 0 } else cont = 1
    }
    cont { take($0); next }
    /^[[:space:]]*step "[^"]*"/ {
      start = NR; cur = ""; s = $0
      sub(/^[[:space:]]*step "[^"]*"/, "", s); take(s)
    }
  ' "$1"
}

# check <workflow> <runner>: print every drift problem; return 1 if any.
check() {
  local wf="$1" rn="$2" d kind name cmd line probs=0 inlint=0 insim=0 insign=0
  d="$(mktemp -d -p "$TMP")"
  : > "$d/wf"; : > "$d/lint"; : > "$d/simblock"; : > "$d/signblock"
  wf_records "$wf" > "$d/rec"
  while IFS=$'\t' read -r kind name cmd; do
    case "$kind" in
      CMD)
        inlint=0; insim=0; insign=0
        case "$name" in "Install pinned klt") continue ;; esac
        printf '%s\n' "${cmd//"$BASE_WF"/"$BASE_RN"}" >> "$d/wf" ;;
      BLOCK)
        inlint=0; insim=0; insign=0
        case "$name" in
          "Install pinned ShellCheck 0.10.0") ;;
          "Install pinned klt") ;;
          "Install xschem") ;;
          "Fetch pinned IHP-Open-PDK v0.3.0") ;;
          "Installed ShellCheck is exactly 0.10.0")
            grep -qF "shellcheck --version | grep -qx 'version: 0.10.0'" "$rn" \
              || { echo "runner does not probe for ShellCheck exactly 0.10.0"; probs=1; } ;;
          "Pinned xschem is on PATH")
            grep -qF 'XSCHEM V3\.4\.7' "$rn" \
              || { echo "runner does not probe for the pinned xschem version"; probs=1; } ;;
          "No committed sim/ evidence modified, deleted or renamed") insim=1 ;;
          "T1 verdict of record is current") insign=1 ;;
          "Lint tracked first-party Bash") inlint=1 ;;
          *) echo "unhandled block-scalar step '$name' (teach this test how the runner mirrors it)"; probs=1 ;;
        esac ;;
      BODY)
        line="$name"
        if [ "$insim" -eq 1 ]; then printf '%s\n' "$line" >> "$d/simblock"; fi
        if [ "$insign" -eq 1 ]; then printf '%s\n' "$line" >> "$d/signblock"; fi
        if [ "$inlint" -eq 1 ] && [ "$line" != "set -euo pipefail" ]; then
          [ "$line" = "exit 1" ] && line="return 1"
          printf '%s\n' "$line" >> "$d/lint"
        fi ;;
    esac
  done < "$d/rec"

  # sim-append-only mirror (issue #391): the workflow block must still
  # select the merge-group base from the event and end in the checker
  # invocation (`--base "$BASE"`), and the runner must run the same
  # invocation with its `--base` flag (`--base "$base"`). That runner step
  # is then excluded from the whole-command diff below (as `shell_lint` is):
  # the block's CI event plumbing has no local equivalent, the runner's
  # `--base` option is the stand-in documented in its header. Every drift
  # direction still fails loudly: block edits fail the two checks above,
  # a runner-side deletion fails the rn_all check, and a workflow-side
  # revert to a single-line `run:` re-adds the command to $d/wf while it
  # stays filtered from $d/rn ("runner has no step running").
  grep -qxF 'if [ "$EVENT" = "merge_group" ]; then' "$d/simblock" \
    || { echo "workflow sim-append-only block no longer selects the merge-group base"; probs=1; }
  [ "$(tail -n 1 "$d/simblock")" = '.github/scripts/check-sim-append-only --base "$BASE"' ] \
    || { echo "workflow sim-append-only block does not end in the checker invocation with the event-selected base"; probs=1; }

  # check-signoff.sh base mirror (issue #446): the workflow block must keep
  # the event selection (merge_group: merge_group.base_sha; pull_request:
  # origin/<base_ref>) and all three invocations — both --base forms and the
  # bare no-base form for pushes to main (which check-repo-hygiene.py pins
  # verbatim as a declared command). The runner mirrors with its --base step
  # plus the bare step; both are excluded from the whole-command diff below
  # because the block's event plumbing has no single-command equivalent. A
  # deletion on either side still fails loudly: workflow edits fail these
  # greps, runner deletions fail the rn_all greps.
  grep -qxF 'if [ "$EVENT" = "merge_group" ]; then' "$d/signblock" \
    || { echo "workflow check-signoff block no longer selects the merge-group base"; probs=1; }
  grep -qxF '.github/scripts/check-signoff.sh --base "$MG_BASE"' "$d/signblock" \
    || { echo "workflow check-signoff block lost the merge-group base invocation"; probs=1; }
  grep -qxF '.github/scripts/check-signoff.sh --base "$PR_BASE"' "$d/signblock" \
    || { echo "workflow check-signoff block lost the pull-request base invocation"; probs=1; }
  grep -qxF '.github/scripts/check-signoff.sh' "$d/signblock" \
    || { echo "workflow check-signoff block lost the no-base (push to main) invocation"; probs=1; }

  runner_steps "$rn" | cut -f2- > "$d/rn_all"
  grep -qxF -- "$SIM_RN" "$d/rn_all" \
    || { echo "runner has no step running the sim-append-only check with --base"; probs=1; }
  grep -qxF -- "$SIGN_RN" "$d/rn_all" \
    || { echo "runner has no step running check-signoff.sh with --base"; probs=1; }
  grep -qxF -- "$SIGN_BARE" "$d/rn_all" \
    || { echo "runner has no step running the no-base check-signoff.sh (pushes to main)"; probs=1; }
  grep -vxF shell_lint "$d/rn_all" | grep -vxF -- "$SIM_RN" \
    | grep -vxF -- "$SIGN_RN" | grep -vxF -- "$SIGN_BARE" > "$d/rn"
  while IFS= read -r cmd; do
    grep -qxF -- "$cmd" "$d/rn" || { echo "runner has no step running: $cmd"; probs=1; }
  done < "$d/wf"
  if ! diff -q "$d/wf" "$d/rn" >/dev/null; then
    echo "runner step commands differ from the workflow's (order/duplicates/extras):"
    diff "$d/wf" "$d/rn" | sed 's/^/  /'
    probs=1
  fi
  [ "$(grep -cxF shell_lint "$d/rn_all")" -eq 1 ] \
    || { echo "runner must run exactly one 'step ... shell_lint'"; probs=1; }

  awk '/^shell_lint\(\) \{/ {f=1; next} f && /^\}/ {f=0} f' "$rn" \
    | sed -e 's/^[[:space:]]*//' -e 's/[[:space:]]*$//' \
    | grep -vE '^(local |$)' > "$d/fn"
  if [ ! -s "$d/lint" ] || ! diff -q "$d/lint" "$d/fn" >/dev/null; then
    echo "runner shell_lint() differs from the workflow lint block:"
    diff "$d/lint" "$d/fn" | sed 's/^/  /'
    probs=1
  fi
  [ "$probs" -eq 0 ]
}

# 5. sanity: extraction is not vacuous.
n="$(wf_records "$WF" | grep -c '^CMD')"
s="$(runner_steps "$RUNNER" | wc -l)"
if [ "$n" -ge 17 ] && [ "$s" -ge 18 ]; then ok "extracted $n workflow run: commands, $s runner steps"
else bad "only $n workflow commands / $s runner steps extracted (extraction broken?)"; fi

# 1. committed runner matches.
if out="$(check "$WF" "$RUNNER")"; then ok "runner invokes every workflow command exactly as CI does"
else bad "runner drifted from the workflow:"; echo "$out"; fi

# 2. delete each step statement (with its continuation lines), one at a time.
while IFS=$'\t' read -r lno cmd; do
  awk -v n="$lno" 'NR == n {skip = 1} skip {c = /\\[[:space:]]*$/; if (!c) skip = 0; next} 1' \
    "$RUNNER" > "$TMP/mutant.sh"
  if cmp -s "$RUNNER" "$TMP/mutant.sh"; then bad "mutant for line $lno is identical (bug in test)"
  elif check "$WF" "$TMP/mutant.sh" >/dev/null; then bad "deleting step at line $lno ($cmd) was not detected"
  else ok "drift detected when step at line $lno is deleted: $cmd"; fi
done < <(runner_steps "$RUNNER")

# 3. drop one line of the copied discovery snippet.
grep -vF "sort -z -u" "$RUNNER" > "$TMP/mutant.sh"
if check "$WF" "$TMP/mutant.sh" >/dev/null; then bad "editing the shell_lint discovery snippet was not detected"
else ok "drift detected when the shell_lint discovery snippet is edited"; fi

# 4. an unhandled block-scalar step must fail loudly, not be skipped.
{ cat "$WF"; printf '      - name: Some future multi-line step\n        run: |\n          ./new-check\n'; } > "$TMP/wf.yml"
if out="$(check "$TMP/wf.yml" "$RUNNER")"; then bad "unhandled 'run: |' step was silently ignored"
elif echo "$out" | grep -qF "unhandled block-scalar step 'Some future multi-line step'"; then
  ok "unhandled 'run: |' step fails loudly"
else bad "unhandled 'run: |' step failed for the wrong reason: $out"; fi

# 6. attest coverage (issue #357): the drift gate had no attest-specific
# case, so nothing failed loudly when the three attest steps went missing
# from the runner. Each must be removable only at the cost of a FAIL, and
# the runner must keep a pinned-klt (uvx) fallback so the steps actually
# run on dev-build-klt hosts instead of always skipping.
for n in 1 9 10; do
  grep -vF -- "klt signoff --attest $n --inventory signoff/attest/item$n.json --check signoff/attest/item$n.envelope.json" \
    "$RUNNER" > "$TMP/mutant.sh"
  if check "$WF" "$TMP/mutant.sh" >/dev/null; then
    bad "removing the attest item $n step from the runner was not detected"
  else
    ok "drift detected when the attest item $n step is removed"
  fi
done
if grep -qF 'uvx --from' "$RUNNER"; then
  ok "runner keeps a pinned-uvx fallback for the gated attest/signoff steps"
else
  bad "runner lost the pinned-uvx fallback for the attest/signoff steps (steps present but always skipped on dev-build klt hosts; teach this test the new fallback mechanism if the mechanism changed)"
fi

echo "passed=$pass failed=$fail"
[ "$fail" -eq 0 ]
