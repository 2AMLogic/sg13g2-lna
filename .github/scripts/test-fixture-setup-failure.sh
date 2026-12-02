#!/usr/bin/env bash
# Exercise fixture allocation failures without giving the self-tests a real
# checkout, copy command, or Git index to modify.
set -eu
here="$(cd "$(dirname "$0")" && pwd)"
scratch="$(mktemp -d)"
cd "$scratch"
scratch="$PWD"
trap 'rm -rf -- "$scratch"' EXIT
mkdir -p .github/scripts bin writable
cp "$here"/test-check-{testbench-inventory,repo-hygiene}.sh .github/scripts/
touch .github/scripts/check-testbench-inventory.py

real_mktemp="$(command -v mktemp)"
export real_mktemp
# Child Bash reads these functions even when the scratch mount is noexec.
cat > shims.bash <<'SH'
mktemp() {
  # Allow a real base allocation, then fail the per-case allocation.
  if [ "$#" -eq 1 ] && "$real_mktemp" "$@"; then return 0; fi
  : > "$scratch/allocation-failed"
  return 1
}
record() {
  if [ ! -d "$TMPDIR" ] || [ -f "$scratch/allocation-failed" ]; then
    echo "$1" >> "$scratch/calls"
    # A regression must stop here, even if the caller ignores our exit code.
    kill -TERM "$suite_pid"
    return 1
  fi
}
cp()      { record cp; }
git()     { record git; }
python3() { record python3; }
mkdir()   { record mkdir; }
find()    { record find; }
env() {
  # Stand in for the pristine check before the first per-case allocation.
  record env && echo 'OK: repo-hygiene inventory is fresh'
}
rm() {
  if [ ! -d "$TMPDIR" ]; then record rm; return; fi
  for arg do
    case "$arg" in -rf|--|"$TMPDIR"/*) continue ;; esac
    echo "unexpected cleanup: $arg" >> "$scratch/calls"
  done
}
SH
for cmd in bash dirname grep; do ln -s "$(command -v "$cmd")" "bin/$cmd"; done

export scratch
for suite in .github/scripts/test-check-*.sh; do
  for phase in base case; do
    rm -f allocation-failed
    : > calls
    tempdir="$scratch/missing"
    if [ "$phase" = case ]; then tempdir="$scratch/writable"; fi
    if (
      export BASH_ENV="$scratch/shims.bash" PATH="$scratch/bin" TMPDIR="$tempdir" suite_pid="$BASHPID"
      exec bash "$suite"
    ) >stdout 2>stderr; then
      echo "FAIL: $suite succeeded after $phase allocation failed" >&2
      exit 1
    fi
    if [ ! -f allocation-failed ] || [ -s calls ] || [ "$(cat stderr)" != "FAIL: cannot create fixture $phase in $tempdir" ]; then
      echo "FAIL: $suite did not stop at the failed $phase allocation" >&2
      cat calls stderr >&2
      exit 1
    fi
    echo "PASS: $suite stopped at the failed $phase allocation"
  done
done
