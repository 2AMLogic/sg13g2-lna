#!/usr/bin/env bash
# Lint the tracked first-party Bash with ShellCheck (issue #105).
#
# The one ShellCheck command shared by the `shell-lint` job of
# .github/workflows/signoff.yml, .github/scripts/run-local-checks.sh and the
# README (issue #672). Takes no arguments; callers own the tool pin: CI
# installs ShellCheck 0.10.0 and verifies it, the local runner SKIPs unless
# exactly that version is on PATH.
#
# Scope and flags, unchanged from the workflow block this replaces: tracked
# *.sh under sim/, layout/ and .github/scripts/, plus the extensionless files
# under .github/scripts/ whose first line is a Bash shebang (Python checks
# are excluded). NUL-safe discovery, sorted and de-duplicated. Explicit Bash
# dialect (covers the source-only sim/env.sh), warning threshold, no -x (no
# host-dependent source following), no suppressions added here. Serial, one
# process. Prints the ordered file list, then lints.
#
# Exit status: ShellCheck's own (1 on any lint finding); 1 when discovery
# comes back empty, so a lint over nothing never passes.
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(cd "$HERE/../.." && pwd)"
cd "$ROOT"

files=()
mapfile -d '' -t files < <(
  {
    git ls-files -z -- 'sim/*.sh' 'layout/*.sh' '.github/scripts/*.sh'
    git ls-files -z -- '.github/scripts/*' | while IFS= read -r -d '' f; do
      case "${f##*/}" in *.*) continue ;; esac
      if head -n 1 "$f" | grep -Eq '^#![[:space:]]*(/usr/bin/env[[:space:]]+)?(/[^[:space:]]*/)?bash([[:space:]]|$)'; then
        printf '%s\0' "$f"
      fi
    done
  } | sort -z -u
)
if [ "${#files[@]}" -eq 0 ]; then
  echo "ERROR: no shell scripts discovered; refusing to pass an empty lint" >&2
  exit 1
fi
printf '%s\n' "${files[@]}"
shellcheck --shell=bash --severity=warning "${files[@]}"
