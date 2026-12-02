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

# Allow the base allocation to succeed only with a writable TMPDIR. Fail the
# per-case allocation deterministically and remember when setup must stop.
real_mktemp="$(command -v mktemp)"
export real_mktemp
cat > bin/mktemp <<'SH'
#!/bin/sh
if [ "$#" -eq 1 ] && "$real_mktemp" "$@"; then exit 0; fi
: > "$scratch/allocation-failed"
exit 1
SH
cat > bin/record <<'SH'
#!/bin/sh
cmd=${0##*/}
if [ "$cmd" = rm ] && [ -d "$TMPDIR" ]; then
  for arg do
    case "$arg" in -rf|--|"$TMPDIR"/*) continue ;; esac
    echo "unexpected cleanup: $arg" >> "$scratch/calls"
  done
  exit 0
fi
if [ ! -d "$TMPDIR" ] || [ -f "$scratch/allocation-failed" ]; then
  echo "$cmd" >> "$scratch/calls"
  # A regression must stop here, even if the caller ignores our exit code.
  kill -TERM "$suite_pid"
  exit 1
fi
# Stand in for the pristine check before the first per-case allocation.
if [ "$cmd" = env ]; then echo 'OK: repo-hygiene inventory is fresh'; fi
SH
chmod +x bin/{record,mktemp}
for cmd in cp git python3 mkdir rm env find; do ln -s record "bin/$cmd"; done
for cmd in bash dirname grep; do ln -s "$(command -v "$cmd")" "bin/$cmd"; done

export scratch
for suite in .github/scripts/test-check-*.sh; do
  for phase in base case; do
    rm -f allocation-failed
    : > calls
    tempdir="$scratch/missing"
    if [ "$phase" = case ]; then tempdir="$scratch/writable"; fi
    if (
      export PATH="$scratch/bin" TMPDIR="$tempdir" suite_pid="$BASHPID"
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
