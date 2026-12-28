#!/usr/bin/env bash
# Self-test for check-repo-hygiene.py (issue #217) -- a freshness check that
# cannot fail is no check at all. Every case runs in a throwaway git
# repository holding only the files the checker reads; the real tree is only
# read. No klt, ngspice, PDK or network is involved.
#
# Cases:
#   1. pristine fixture                                  -> passes
#   2. check mode writes nothing                         -> tree unchanged
#   3. hygiene file missing / untracked (README,
#      LICENSE, spec, workflow, a command script)        -> FAILS
#   4. README lacks spec section / reproduction index /
#      block name; spec has no table; LICENSE empty      -> FAILS, --write refuses
#   5. declared command no longer run by its CI job      -> FAILS, --write refuses
#      blank lines in a run: block never drop the next
#      command; a real dedent after one still ends it    -> passes / FAILS
#   6. hygiene file changed without refreshing           -> FAILS (stale hash)
#   7. stale envelope (named field), missing envelope, unparsable envelope,
#      an envelope naming another records file, a fresh inventory under an
#      envelope pinning the old declaration (issue #310) -> FAILS; a
#      covered-file edit leaves the envelope byte-identical
#   8. --write on a pristine fixture then check          -> passes after rebind
#   9. the shared helper module is inventoried and
#      stale-checked like any other hygiene file         -> FAILS when changed
#  10. record format (issue #310): two branches that each edit a different
#      covered file (LICENSE and README.md) and rebind merge with plain
#      `git merge`, pass without regenerating, and carry a byte-identical
#      envelope on both sides

set -u

HERE="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(cd "$HERE/../.." && pwd)"

pass=0
fail=0

ok()  { echo "PASS: $1"; pass=$((pass + 1)); }
bad() { echo "FAIL: $1" >&2; fail=$((fail + 1)); }

run_check() { # run_check <tree> [args...] -> sets OUT, RC
  local tree="$1"; shift
  OUT="$(cd "$tree" && env -i PATH=/usr/bin:/bin python3 -I "$tree/.github/scripts/check-repo-hygiene.py" "$@" 2>&1)"
  RC=$?
}

# expect <name> <0|1> <tree> [pattern ...]
expect() {
  local name="$1" want="$2" tree="$3"; shift 3
  run_check "$tree"
  local good=1 pat
  [ "$RC" -eq "$want" ] || good=0
  for pat in "$@"; do
    printf '%s' "$OUT" | grep -q -- "$pat" || good=0
  done
  if [ "$good" -eq 1 ]; then ok "$name"; else
    bad "$name (rc=$RC, wanted $want; patterns: $*)"; printf '%s\n' "$OUT" | head -8 >&2
  fi
}

# Set T in the calling shell so a failed setup stops the suite.
case_tree() {
  T="$(mktemp -d "$BASE.case.XXXXXX" 2>/dev/null)" || {
    echo "FAIL: cannot create fixture case in ${TMPDIR:-/tmp}" >&2
    exit 1
  }
  cp -a "$BASE/." "$T/" || { echo "FAIL: cannot copy fixture case" >&2; exit 1; }
}

commit_all() { (cd "$1" && git add -A && git -c user.email=t@t -c user.name=t commit -q -m fixture --allow-empty); }

build_base() {
  local f files
  # Every tracked file the checker reads or hashes: the hygiene files (which
  # include the shared helper module), every declared-command script, and the
  # inventory plus its envelope.
  files="$(python3 -I - "$ROOT" <<'PY'
import importlib.util, sys
spec = importlib.util.spec_from_file_location("h", sys.argv[1] + "/.github/scripts/check-repo-hygiene.py")
h = importlib.util.module_from_spec(spec)
spec.loader.exec_module(h)
paths = set(h.HYGIENE_FILES) | {h.INVENTORY, h.ENVELOPE}
for _, cmd, _ in h.DECLARED_COMMANDS:
    paths.update(t for t in cmd.split() if t.startswith((".github/", "sim/")))
print("\n".join(sorted(paths)))
PY
  )" || return 1
  while IFS= read -r f; do
    [ -n "$f" ] || continue
    mkdir -p "$BASE/$(dirname "$f")" || return 1
    cp -p "$ROOT/$f" "$BASE/$f" || return 1
  done <<< "$files"
  (cd "$BASE" && git init -q && git add -A && git -c user.email=t@t -c user.name=t commit -q -m base)
}

# edit <tree> <file> <python expression on string s> ; then commit
edit() {
  python3 -I - "$1/$2" "$3" <<'PY'
import sys
p, expr = sys.argv[1], sys.argv[2]
s = open(p).read()
try:
    s = eval(expr)
except SyntaxError:  # statement form: must leave the new text in `s`
    ns = {"s": s}
    exec(expr, ns)
    s = ns["s"]
open(p, "w").write(s)
PY
  commit_all "$1"
}

BASE="$(mktemp -d 2>/dev/null)" || {
  echo "FAIL: cannot create fixture base in ${TMPDIR:-/tmp}" >&2
  exit 1
}
trap 'rm -rf -- "$BASE" "$BASE".case.*' EXIT
build_base || { echo "FAIL: could not build the fixture" >&2; exit 1; }

# 1. pristine
expect "pristine fixture passes" 0 "$BASE" "OK: repo-hygiene inventory is fresh"

# 2. check mode writes nothing
case_tree
before="$(cd "$T" && find . -path ./.git -prune -o -type f -print0 | sort -z | xargs -0 sha256sum | sha256sum)"
run_check "$T"
after="$(cd "$T" && find . -path ./.git -prune -o -type f -print0 | sort -z | xargs -0 sha256sum | sha256sum)"
if [ "$before" = "$after" ] && [ "$RC" -eq 0 ]; then ok "check mode leaves the tree unchanged"; else bad "check mode modified the tree or failed (rc=$RC)"; fi

# 3. missing / untracked hygiene files
for f in README.md LICENSE spec/target-spec.md .github/workflows/signoff.yml \
         .github/scripts/check-signoff.sh sim/models/check_sources.sh; do
  case_tree; (cd "$T" && git rm -q "$f" && git -c user.email=t@t -c user.name=t commit -q -m rm)
  expect "missing $f fails" 1 "$T" "AUDIT:.*$f"
  case_tree; (cd "$T" && git rm -q --cached "$f" && git -c user.email=t@t -c user.name=t commit -q -m untrack)
  expect "untracked $f fails" 1 "$T" "AUDIT:.*$f.*not tracked"
done

# 4. content structure defects
case_tree; : > "$T/README.md"
expect "empty README fails the block-name check" 1 "$T" "AUDIT: README first line does not name the block"

case_tree; edit "$T" README.md 's.replace("## Target specification", "## Specs")'
expect "README without spec section fails" 1 "$T" "Target specification"
run_check "$T" --write
[ "$RC" -eq 1 ] && ok "--write refuses README without spec section" || bad "--write accepted README without spec section"

case_tree; edit "$T" README.md 's.replace("## Reproducing the results", "## Other")'
expect "README without reproduction index fails" 1 "$T" "Reproducing the results"

case_tree; edit "$T" README.md 's.replace("# sg13g2-lna", "# something-else", 1)'
expect "README not naming the block fails" 1 "$T" "does not name the block"

case_tree; edit "$T" spec/target-spec.md 's.replace("|", "/")'
expect "spec without a table fails" 1 "$T" "contains no markdown table"

case_tree; edit "$T" LICENSE '""'
expect "empty LICENSE fails" 1 "$T" "LICENSE is empty"

# 5. declared command not run by CI. Issue #446 moved the checker into an
# event-selected run block; the declared command is the bare no-base body
# line (the push-to-main branch), so the mutation drops that line.
case_tree; edit "$T" .github/workflows/signoff.yml 's.replace("\n            .github/scripts/check-signoff.sh\n", "\n            true\n")'
expect "declared command dropped from CI fails" 1 "$T" "not run by CI job 'signoff'"
run_check "$T" --write
[ "$RC" -eq 1 ] && ok "--write refuses a declared command CI does not run" || bad "--write accepted a dropped CI command"

case_tree; edit "$T" .github/workflows/signoff.yml 's.replace("run: sim/models/check_sources.sh", "run: sim/models/check_sources.sh --skip")'
expect "declared command altered in CI fails" 1 "$T" "not run by CI job 'model-provenance'"

# 5a. a blank line inside a block-scalar run: body does not end the block
# (issue #395): the declared sim-append-only command, preceded in its run:
# body by an empty line and a whitespace-only line, is still collected --
# --write rebinds the workflow hash and check mode then passes.
case_tree
edit "$T" .github/workflows/signoff.yml 's.replace("\n          .github/scripts/check-sim-append-only", "\n\n          \n          .github/scripts/check-sim-append-only")'
run_check "$T" --write
[ "$RC" -eq 0 ] && ok "--write accepts blank lines inside a run: block" || bad "--write refused after blank lines inside a run: block (rc=$RC)"
run_check "$T"
[ "$RC" -eq 0 ] && ok "declared command after blank lines is still found" || bad "blank line truncated the run: block (rc=$RC)"

# 5b. a real dedent still ends the block even right after a blank line
# (issue #395): skipping blank lines must not make them transparent to
# the dedent rule.
case_tree
edit "$T" .github/workflows/signoff.yml 's.replace("\n          if [ \"$EVENT\"", "\n\n      if [ \"$EVENT\"")'
expect "dedent after a blank line still ends the run: block" 1 "$T" "not run by CI job 'sim-append-only'"

# 6. stale hash: any inventoried file or command script changed
for f in README.md LICENSE spec/target-spec.md .github/scripts/check-signoff.sh \
         .github/scripts/shell-lint.sh sim/models/check_sources.sh; do
  case_tree; edit "$T" "$f" 's + "\n# touched\n"'
  expect "changed $f without refresh is stale" 1 "$T" "STALE: $f" "is stale"
done
case_tree; edit "$T" .github/workflows/signoff.yml 's + "\n# touched\n"'
expect "changed workflow without refresh is stale" 1 "$T" "STALE: .github/workflows/signoff.yml"

# 7. outer bindings (record format, issue #310: the envelope pins this audit
#    script -- the declaration -- and names the inventory as its records)
for value in '[]' '{"files":[]}' '{"command_scripts":[]}'; do
  case_tree
  printf '%s\n' "$value" > "$T/signoff/repo-hygiene/inventory.json"
  expect "malformed inventory $value is stale" 1 "$T" "FAIL: signoff/repo-hygiene/inventory.json is stale"
done

case_tree; edit "$T" signoff/repo-hygiene/envelope.json 's.replace("\"pass\"", "\"fail\"")'
expect "stale envelope fails" 1 "$T" "stale envelope: field 'status' differs"

case_tree; (cd "$T" && git rm -q signoff/repo-hygiene/envelope.json \
  && git -c user.email=t@t -c user.name=t commit -q -m rm)
expect "missing envelope fails" 1 "$T" "envelope .* is missing"

case_tree; edit "$T" signoff/repo-hygiene/envelope.json '"{nope"'
expect "unparsable envelope fails" 1 "$T" "is not valid JSON"

case_tree; edit "$T" signoff/repo-hygiene/envelope.json 's.replace("\"records\": \"signoff/repo-hygiene/inventory.json\"", "\"records\": \"signoff/other.json\"")'
expect "envelope naming another records file fails" 1 "$T" "stale envelope: field 'provenance' differs"

# The binding is load-bearing in the new shape: a declaration (this audit
# script) edit that was regenerated into a fresh inventory, with the envelope
# left at the old declaration, must fail on BINDING alone.
case_tree; edit "$T" .github/scripts/check-repo-hygiene.py 's + "\n# touched\n"'
run_check "$T" --write
cp "$BASE/signoff/repo-hygiene/envelope.json" "$T/signoff/repo-hygiene/envelope.json"; commit_all "$T"
expect "fresh inventory under an envelope pinning the old declaration is rejected" 1 "$T" \
  "stale envelope: field 'provenance' differs" "FAIL: item 10 outer bindings are stale"
# ...and a covered-file edit leaves the envelope byte-identical, since the
# declaration did not move: that is what lets two such PRs merge.
case_tree; edit "$T" LICENSE 's + "\n"'
run_check "$T" --write
if cmp -s "$T/signoff/repo-hygiene/envelope.json" "$BASE/signoff/repo-hygiene/envelope.json"; then
  ok "a covered-file edit leaves the envelope byte-identical"; else bad "a covered-file edit rewrote the envelope"; fi

# 8. --write rebinds after a legitimate change
case_tree; edit "$T" README.md 's + "\n"'
run_check "$T" --write
if [ "$RC" -eq 0 ]; then ok "--write regenerates after a change"; else bad "--write failed (rc=$RC)"; fi
run_check "$T"
if [ "$RC" -eq 0 ]; then ok "after --write the check passes"; else bad "check fails after --write (rc=$RC)"; printf '%s\n' "$OUT" | head -5 >&2; fi

# 9. the shared helper module is hashed like any other hygiene file (issue #274):
#    if it ever leaves HYGIENE_FILES, logic moves out of the self-hashed set.
case_tree; edit "$T" .github/scripts/signoff_common.py 's + "\n# touched\n"'
expect "changed shared helper module without refresh is stale" 1 "$T" \
  "STALE: .github/scripts/signoff_common.py" "is stale"

# 10. record format (issue #310), the scratch-merge acceptance test on the
#     issue's own reproduction: branch A edits LICENSE, branch B edits
#     README.md, each rebinding on its own branch. Before the record format
#     the inventory auto-merged and the envelope conflicted on its one
#     whole-inventory digest line; now nothing in the envelope is derived
#     from the covered files, so the merge is clean and the merged tree
#     passes as it stands.
case_tree
trunk="$(git -C "$T" symbolic-ref --short HEAD)"
git -C "$T" checkout -q -b side-a
printf '\n' >> "$T/LICENSE"; run_check "$T" --write; commit_all "$T"
env_a="$(sha256sum "$T/signoff/repo-hygiene/envelope.json" | cut -d' ' -f1)"
git -C "$T" checkout -q "$trunk"; git -C "$T" checkout -q -b side-b
printf '\n' >> "$T/README.md"; run_check "$T" --write; commit_all "$T"
env_b="$(sha256sum "$T/signoff/repo-hygiene/envelope.json" | cut -d' ' -f1)"
env_base="$(sha256sum "$BASE/signoff/repo-hygiene/envelope.json" | cut -d' ' -f1)"
git -C "$T" checkout -q side-a
if git -C "$T" -c user.email=t@t -c user.name=t merge -q --no-edit side-b >/dev/null 2>&1; then merged=1; else merged=0; fi
run_check "$T"
if [ "$merged" -eq 1 ] && [ "$RC" -eq 0 ] && [ "$env_a" = "$env_base" ] && [ "$env_b" = "$env_base" ] \
   && cmp -s "$T/signoff/repo-hygiene/envelope.json" "$BASE/signoff/repo-hygiene/envelope.json"; then
  ok "LICENSE and README.md branches merge and pass without regenerating"
else
  bad "scratch merge of LICENSE and README.md edits (merged=$merged rc=$RC env_a=$env_a env_b=$env_b base=$env_base)"
  printf '%s\n' "$OUT" | head -8 >&2
fi
echo
echo "pass=$pass fail=$fail"
[ "$fail" -eq 0 ]
