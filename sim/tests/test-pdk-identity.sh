#!/usr/bin/env bash
# PDK-free tests for the installed-PDK identity preflight (issue #118).
# Fixture PDK trees and a stub ngspice live in a mktemp dir; no real PDK,
# network or simulator is used. With klt installed, its real validator also
# checks both campaign requests before a recording stub stops the submission;
# without a resolvable klt interpreter those two cases SKIP, unless
# SIM_REQUIRE_KLT is set (the CI step), which makes that SKIP a FAIL (#588).
# Set TMPDIR to an executable filesystem if /tmp is mounted noexec.
set -u
HERE="$(cd "$(dirname "$0")" && pwd)"
ENV_SH="$(cd "$HERE/.." && pwd)/env.sh"
TMP="$(mktemp -d)" || exit 1
trap 'rm -rf "$TMP"' EXIT
pass=0; fail=0
ok() { echo "PASS: $1"; pass=$((pass+1)); }
bad() { echo "FAIL: $1"; fail=$((fail+1)); }

STUBS="$TMP/stubs"; mkdir -p "$STUBS"
printf '#!/bin/sh\n[ "$1" = -v ] || exit 2\necho "stub"\necho "ngspice-46 stub"\n' > "$STUBS/ngspice"
chmod +x "$STUBS/ngspice"

# mkpdk <root>: fixture install with a transitive model include
mkpdk() {
  local m="$1/ihp-sg13g2/libs.tech/ngspice/models"
  mkdir -p "$m" "$1/ihp-sg13g2/libs.tech/ngspice/osdi"
  printf '.lib cur\n.include sg13g2_hbt_mod.lib\n.endl\n' > "$m/cornerHBT.lib"
  printf '* hbt model\n.include sub/extra.lib\n' > "$m/sg13g2_hbt_mod.lib"
  mkdir -p "$m/sub"; echo '* extra' > "$m/sub/extra.lib"
  echo '* mos' > "$m/cornerMOShv.lib"
  for f in psp103 psp103_nqs mosvar; do echo x > "$1/ihp-sg13g2/libs.tech/ngspice/osdi/$f.osdi"; done
}

# preflight <root> [args]: prints "rc=<n>" ; stderr -> $TMP/err
preflight() {
  local root="$1"; shift
  (
    PATH="$STUBS:$PATH"; PDK_ROOT="$root"; export PDK_ROOT
    # shellcheck disable=SC1090
    source "$ENV_SH" >/dev/null 2>&1
    sim_require_pdk t.sh "$@"
    echo "OK ${SIM_PDK_RELEASE} ${SIM_PDK_ID_ROUTE}"
  ) 2>"$TMP/err"
  echo "rc=$?"
}

# 1. tarball marker, normalization both ways
R1="$TMP/r1"; mkpdk "$R1"; echo "0.3.0" > "$R1/ihp-sg13g2/.fetched-version"
out="$(preflight "$R1" --osdi)"
if [[ "$out" == *"OK 0.3.0 tarball-marker"* && "$out" == *rc=0 ]]; then ok "marker 0.3.0 matches pin v0.3.0"; else bad "marker match: $out"; fi
echo "v0.3.0" > "$R1/ihp-sg13g2/.fetched-version"
out="$(preflight "$R1")"
[[ "$out" == *rc=0 ]] && ok "marker v0.3.0 normalized" || bad "marker v-prefix: $out"

# 2. mismatch -> named error, exit 3
echo "0.3.1" > "$R1/ihp-sg13g2/.fetched-version"
out="$(preflight "$R1")"
if [[ "$out" == *rc=3 ]] && grep -q PDK_IDENTITY_MISMATCH "$TMP/err"; then ok "wrong release -> PDK_IDENTITY_MISMATCH exit 3"; else bad "mismatch: $out"; fi

# 3. no marker, no git -> unverifiable
rm "$R1/ihp-sg13g2/.fetched-version"
out="$(preflight "$R1")"
if [[ "$out" == *rc=3 ]] && grep -q PDK_IDENTITY_UNVERIFIABLE "$TMP/err"; then ok "no identity route -> PDK_IDENTITY_UNVERIFIABLE"; else bad "unverifiable: $out"; fi

# 4. source checkout at exact tag / wrong tag / untagged
R2="$TMP/r2"; mkpdk "$R2"
G=(git -C "$R2/ihp-sg13g2" -c user.name=t -c user.email=t@t)
"${G[@]}" init -q . 2>/dev/null && "${G[@]}" add -A && "${G[@]}" commit -q -m x && "${G[@]}" tag v0.3.0
out="$(preflight "$R2" --osdi)"
if [[ "$out" == *"OK v0.3.0 source-checkout"* && "$out" == *rc=0 ]]; then ok "source checkout at v0.3.0"; else bad "checkout match: $out"; fi
"${G[@]}" tag -d v0.3.0 >/dev/null; "${G[@]}" tag v0.2.9
out="$(preflight "$R2")"
if [[ "$out" == *rc=3 ]] && grep -q PDK_IDENTITY_MISMATCH "$TMP/err"; then ok "source checkout at wrong tag rejected"; else bad "checkout mismatch: $out"; fi
"${G[@]}" tag -d v0.2.9 >/dev/null
out="$(preflight "$R2")"
if [[ "$out" == *rc=3 ]] && grep -q PDK_IDENTITY_UNVERIFIABLE "$TMP/err"; then ok "untagged checkout rejected"; else bad "untagged: $out"; fi

# 5. missing transitive include
R3="$TMP/r3"; mkpdk "$R3"; echo 0.3.0 > "$R3/ihp-sg13g2/.fetched-version"
rm "$R3/ihp-sg13g2/libs.tech/ngspice/models/sub/extra.lib"
out="$(preflight "$R3")"
if [[ "$out" == *rc=3 ]] && grep -q PDK_MODEL_INPUT_MISSING "$TMP/err"; then ok "missing transitive include rejected"; else bad "missing include: $out"; fi

# 6. failure happens before record reservation; success writes sidecar
E="$TMP/exp"; mkdir -p "$E"
run_full() {
  (
    PATH="$STUBS:$PATH"; PDK_ROOT="$1"; export PDK_ROOT
    # shellcheck disable=SC1090
    source "$ENV_SH" >/dev/null 2>&1
    # shellcheck disable=SC2034  # read by sim_record_paths (sourced env.sh) as the experiment dir
    SCRIPT_DIR="$E"
    sim_require_pdk t.sh --osdi
    sim_record_paths
    echo "ID ${RECORD_ID}"
  ) 2>"$TMP/err"
}
echo 9.9 > "$R1/ihp-sg13g2/.fetched-version"
run_full "$R1" >/dev/null; rc=$?
if [[ $rc -eq 3 && -z "$(ls -A "$E")" ]]; then ok "mismatch exits before any record dir is created"; else bad "reservation leak rc=$rc: $(ls "$E")"; fi
echo 0.3.0 > "$R1/ihp-sg13g2/.fetched-version"
out="$(run_full "$R1")"; rc=$?
id="${out#ID }"
side="$E/records/$id.pdk-provenance.json"
check_sidecar() {
  python3 -I - "$1" <<'PY'
import hashlib, json, sys
from pathlib import Path
d = json.load(open(sys.argv[1]))
assert d["verified"] and d["identity_route"] == "tarball-marker"
assert d["installed_release_raw"] == "0.3.0"
assert {Path(m["path"]).name for m in d["model_inputs"]} == {
    "cornerHBT.lib", "sg13g2_hbt_mod.lib", "extra.lib", "cornerMOShv.lib",
    "psp103.osdi", "psp103_nqs.osdi", "mosvar.osdi",
}
for m in d["model_inputs"]:
    assert hashlib.sha256(Path(m["path"]).read_bytes()).hexdigest() == m["sha256"], m["path"]
PY
}
if [[ $rc -eq 0 && -f "$side" ]] && check_sidecar "$side"
then ok "sidecar records verified identity and transitive model hashes"; else bad "sidecar rc=$rc"; fi

# 7. Drive the actual runners in fresh experiment directories, even on hosts
# with ngspice installed. Only the named host tools are visible on this PATH.
SIM_SRC="$(dirname "$ENV_SH")"
BIN="$TMP/bin"
mkdir -p "$TMP/sim" "$BIN" || exit 1
ln -s "$SIM_SRC"/{env.sh,pdk.json,tools} "$TMP/sim/" || exit 1
for tool in awk bash basename date dirname git head mkdir python3 sed sha256sum; do
  ln -s "$(command -v "$tool")" "$BIN/$tool" || exit 1
done
klt_py=""
if klt_bin="$(command -v klt)"; then
  # A Python entry point names its interpreter on line one. A relocatable
  # uv launcher runs the Python executable beside the resolved entry point.
  klt_bin="$(realpath "$klt_bin")"
  for candidate in "$(sed -n '1s/^#!//p' "$klt_bin")" "${klt_bin%/*}/python"; do
    if [[ -x "$candidate" ]] && "$candidate" -I -c 'import klayout_tools' >/dev/null 2>&1; then
      klt_py="$candidate"
      break
    fi
  done
fi
{
  printf '#!%s\n' "${klt_py:-$(command -v python3)}"
  cat <<'PY'
import os, sys
if sys.argv[1:] == ["--version"]:
    print("klt submission stub")
    sys.exit(0)
with open(os.environ["CALLS"], "a") as log:
    print(*sys.argv[1:], sep="\n", file=log)
sys.exit(42)
PY
} > "$BIN/klt"
chmod +x "$BIN/klt"

run_fixture() {
  local runner="$1" case_name="$2"
  bench="$TMP/sim/$case_name"
  mkdir "$bench" || exit 1
  ln -s "$SIM_SRC/lna-bias-pvt/"{"$runner",mc_campaign.py} "$bench/" || exit 1
  rc=0
  PATH="$BIN" PDK_ROOT="$R1" PDK=ihp-sg13g2 MC_BACKEND=batch CALLS="$bench/calls" \
    bash "$bench/$runner" > "$bench/log" 2>&1 || rc=$?
}
expect_preflight_failure() {
  if [[ $rc -eq 3 && ! -e "$bench/calls" && ! -e "$bench/netlist-snapshots" &&
        ! -e "$bench/corners" && ! -e "$bench/records" ]] && grep -Fq "$1" "$bench/log"; then
    ok "${bench##*/} exits 3 before reserving a record or submitting"
  else
    bad "${bench##*/}: expected '$1', rc=$rc ($(cat "$bench/log"))"
  fi
}
echo 0.3.1 > "$R1/ihp-sg13g2/.fetched-version"
run_fixture run_mc_campaign.sh wrong-release
expect_preflight_failure PDK_IDENTITY_MISMATCH
echo 0.3.0 > "$R1/ihp-sg13g2/.fetched-version"
osdi="$R1/ihp-sg13g2/libs.tech/ngspice/osdi/psp103.osdi"
mv "$osdi" "$osdi.saved"
run_fixture run_mc_campaign.sh missing-osdi
expect_preflight_failure "$osdi not found"
mv "$osdi.saved" "$osdi"
run_fixture run_biasop_sweep.sh local-sweep
expect_preflight_failure "run_biasop_sweep.sh: ngspice not on PATH."

check_batch_submission() {
  local version="$2" snapshots snap id corners
  run_fixture run_mc_campaign.sh "$1"
  snapshots=("$bench"/netlist-snapshots/*)
  snap="${snapshots[0]}"; id="${snap##*/}"
  corners="$bench/corners/$id"
  if [[ $rc -eq 4 ]] &&
     grep -Fxq "local_ngspice=$version (not used for any campaign unit)" "$corners/run-provenance.txt" &&
     diff -u <(printf '%s\n' sim "$snap/mc_mismatch.request.json" --backend batch -o \
                       "$corners/mc_mismatch.artifacts" --format json) "$bench/calls" &&
     check_sidecar "$bench/records/$id.pdk-provenance.json" &&
     python3 -I - "$snap/request-validation.json" <<'PY'
import json, sys
validation = json.load(open(sys.argv[1]))
assert validation["problems"] == []
assert set(validation["requests"]) == {"mc_mismatch", "negctl_nominal"}
PY
  then ok "batch validates both requests and submits with local_ngspice=$version"
  else bad "batch with local_ngspice=$version: rc=$rc ($(cat "$bench/log"))"; fi
}
if [[ -n "$klt_py" ]]; then
  check_batch_submission without-ngspice unavailable
  ln -s "$STUBS/ngspice" "$BIN/ngspice" || exit 1
  check_batch_submission with-ngspice "ngspice-46 stub"
elif [[ -n "${SIM_REQUIRE_KLT:-}" ]]; then
  klt_seen="$(command -v klt || echo none)"
  bad "SIM_REQUIRE_KLT is set but no klt interpreter could be resolved (klt on PATH: $klt_seen); batch request validation and submission checks did not run"
else
  echo "SKIP: batch request validation and submission checks require the installed klt interpreter"
fi

echo "$pass passed, $fail failed"
[ "$fail" -eq 0 ]
