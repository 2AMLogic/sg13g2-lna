#!/usr/bin/env bash
# PDK-free tests for the shared matching-study preflight (issues #450, #521):
# the startup block sim/lna-matching-feasibility/study_prelude.sh that the
# feed (#193), Le (#198) and Q (#200) runners source with their study identity
# (three arguments) and the matching (#186) and DC-reference (#190) runners
# with their name alone (one argument).
#
# Everything runs in a mktemp fixture: a stub ngspice on PATH (version banner
# driven by SDT_VER), a fixture open_pdks-shaped PDK tree, and a mirror of the
# sim/ subtree the preflight touches (env.sh, pdk.json, tools/pdk_identity.py,
# models/, design/netlist/lna.spice). No simulator, PDK, klt or network is
# used and nothing under the real sim/ tree is written.
#
# Cases:
#   1. each real runner, invalid MATCH_NGSPICE -> exit 3, its own script name
#      on stderr, nothing on stdout, no record artifact created
#   2. ngspice version floor: an ngspice-42 banner and an unparseable banner
#      both exit 3 with the exact floor message, before any record dir exists
#   3. each real runner, only its declaration stale -> exit 3 naming its own
#      module and declaration, no record dirs created
#   4. missing cornerCAP.lib -> exit 3 with the exact cap-model message
#   5. edited vendored model (check_sources.sh fails) -> exit 3
#   6. valid inputs: for each of the three identities, the prelude's output
#      and full post-state (selected simulator, all six SHA-256 values, the
#      sim_require_pdk results) are byte-identical to the ORIGINAL startup
#      block, embedded below as the differential baseline (the pre-#450
#      run_feed_study.sh:39-73 sequence, study names parameterized)
#   7. MATCH_NGSPICE override: baseline and prelude still byte-identical, and
#      both select the override's ngspice binary
#   8. the one-argument runners, invalid MATCH_NGSPICE -> exit 3, own name on
#      stderr, no record created; a bad DCREF_STAGE still exits 2 first
#   9. one-argument form with the cap models absent -> succeeds, while the
#      three-argument form still refuses (the cap check stays scoped)
#  10. two- and four-argument calls -> refused, exit 3
#  11. one-argument differential: stub and MATCH_NGSPICE, the post-state is
#      byte-identical to the ORIGINAL core block of run_matching_study.sh /
#      run_dc_reference_study.sh, embedded as a second baseline
set -u
unset MATCH_NGSPICE SDT_VER
HERE="$(cd "$(dirname "$0")" && pwd)"
SIM_REAL="$(cd "$HERE/.." && pwd)"
REPO_REAL="$(cd "$SIM_REAL/.." && pwd)"
RUNNERS_DIR="$SIM_REAL/lna-matching-feasibility"
TMP="$(mktemp -d)" || exit 1
trap 'rm -rf "$TMP"' EXIT
pass=0; fail=0
ok() { echo "PASS: $1"; pass=$((pass+1)); }
bad() { echo "FAIL: $1"; fail=$((fail+1)); }

# --- fixture repo mirror + fixture PDK + stub ngspice ---------------------
STUBS="$TMP/stubs"; mkdir -p "$STUBS"
cat > "$STUBS/ngspice" <<'STUB'
#!/bin/sh
# Stub ngspice: `ngspice -v` line 2 (the version banner the preflight reads)
# comes from $SDT_VER. Arguments are ignored.
echo "stub ngspice"
echo "${SDT_VER:-ngspice-46 stub}"
STUB
chmod +x "$STUBS/ngspice"
OVR="$TMP/ovr"; mkdir -p "$OVR"
printf '#!/bin/sh\necho "stub override"\necho "ngspice-46 override"\n' > "$OVR/ngspice"
chmod +x "$OVR/ngspice"

REPO="$TMP/repo"
STUDY="$REPO/sim/lna-matching-feasibility"
mkdir -p "$STUDY" "$REPO/sim/tools" "$REPO/sim/models" "$REPO/design/netlist"
cp "$SIM_REAL/env.sh" "$REPO/sim/env.sh"
cp "$SIM_REAL/pdk.json" "$REPO/sim/pdk.json"
cp "$SIM_REAL/tools/pdk_identity.py" "$SIM_REAL/tools/artifact_store.py" "$REPO/sim/tools/"
cp "$SIM_REAL/models/check_sources.sh" "$SIM_REAL/models/SOURCE.md" \
   "$SIM_REAL/models/sg13g2_inductor_em.spice" "$REPO/sim/models/"
cp "$REPO_REAL/design/netlist/lna.spice" "$REPO/design/netlist/lna.spice"
cp "$RUNNERS_DIR/study_prelude.sh" "$RUNNERS_DIR"/run_{feed,le,q,matching,dc_reference}_study.sh "$STUDY/"

# Three fixture study identities: a module whose `declare` output is fixed,
# committed as the matching declaration.
mkstudy() { # <module-stem> <declaration-file>
  printf '#!/usr/bin/env python3\nimport sys\nDECL = "fixture %s declaration\\n"\nif len(sys.argv) > 1 and sys.argv[1] == "declare":\n    sys.stdout.write(DECL)\n' "$1" \
    > "$STUDY/$1.py"
  python3 -I "$STUDY/$1.py" declare > "$STUDY/$2"
}
mkstudy feed_study feed-study-declaration.md
mkstudy le_study le-study-declaration.md
mkstudy q_study q-study-declaration.md

# Fixture PDK install (the test-pdk-identity.sh tree, plus the cap models
# the preflight checks) at the pinned release 0.3.0.
PDKF="$TMP/pdk"
mkpdk() {
  local m="$PDKF/ihp-sg13g2/libs.tech/ngspice/models"
  mkdir -p "$m/sub" "$PDKF/ihp-sg13g2/libs.tech/ngspice/osdi"
  printf '.lib cur\n.include sg13g2_hbt_mod.lib\n.endl\n' > "$m/cornerHBT.lib"
  printf '* hbt model\n.include sub/extra.lib\n' > "$m/sg13g2_hbt_mod.lib"
  echo '* extra' > "$m/sub/extra.lib"
  echo '* mos' > "$m/cornerMOShv.lib"
  echo '* cap corner' > "$m/cornerCAP.lib"
  echo '* cap mod' > "$m/capacitors_mod.lib"
  local f
  for f in psp103 psp103_nqs mosvar; do echo x > "$PDKF/ihp-sg13g2/libs.tech/ngspice/osdi/$f.osdi"; done
  echo 0.3.0 > "$PDKF/ihp-sg13g2/.fetched-version"
}
mkpdk
export PATH="$STUBS:$PATH" PDK_ROOT="$PDKF" PDK=ihp-sg13g2

# --- the differential baseline: the ORIGINAL startup block, verbatim ------
# Pre-#450 run_feed_study.sh:39-73 (equivalently run_le_study.sh:39-72 /
# run_q_study.sh:43-76) with only the three study-specific names
# parameterized. Sourced at top level exactly like the prelude, so the
# comparison exercises the real scoping of both.
cat > "$TMP/baseline.sh" <<'BASEEOF'
_bl_name="${1:?baseline: <script-name> is required}"
_bl_module="${2:?baseline: <study-module> is required}"
_bl_decl="${3:?baseline: <declaration-file> is required}"

if [[ -n "${MATCH_NGSPICE:-}" ]]; then
  if [[ ! -x "${MATCH_NGSPICE}" ]]; then
    echo "${_bl_name}: MATCH_NGSPICE=${MATCH_NGSPICE} is not executable." >&2
    exit 3
  fi
  PATH="$(cd "$(dirname "${MATCH_NGSPICE}")" && pwd):${PATH}"
  export PATH
fi

SIM_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"
source "${SIM_DIR}/env.sh"

sim_require_pdk "${_bl_name}" --osdi
command -v python3 >/dev/null 2>&1 || { echo "${_bl_name}: python3 not on PATH." >&2; exit 3; }
NGSPICE_MAJOR="$(printf '%s\n' "${NGSPICE_VERSION}" | sed -n 's/.*ngspice-\([0-9][0-9]*\).*/\1/p')"
if [[ -z "${NGSPICE_MAJOR}" ]] || (( NGSPICE_MAJOR < 46 )); then
  echo "${_bl_name}: need ngspice >= 46 (found '${NGSPICE_VERSION}'); set MATCH_NGSPICE." >&2
  exit 3
fi
CAP_LIB="${SG13G2_NGSPICE_MODELS}/cornerCAP.lib"
CAP_MOD="${SG13G2_NGSPICE_MODELS}/capacitors_mod.lib"
[[ -f "${CAP_LIB}" && -f "${CAP_MOD}" ]] || { echo "${_bl_name}: ${CAP_LIB} / capacitors_mod.lib missing." >&2; exit 3; }
"${SIM_DIR}/models/check_sources.sh" || { echo "${_bl_name}: sim/models hash check failed." >&2; exit 3; }
python3 -I "${SCRIPT_DIR}/${_bl_module}" declare | cmp -s - "${SCRIPT_DIR}/${_bl_decl}" \
  || { echo "${_bl_name}: ${_bl_decl} is stale vs ${_bl_module} declare." >&2; exit 3; }

NGSPICE_BIN="$(command -v ngspice)"
NGSPICE_SHA="$(sha256sum "${NGSPICE_BIN}" | awk '{print $1}')"
DESIGN_NETLIST_SHA="$(sha256sum "${REPO_ROOT}/design/netlist/lna.spice" | awk '{print $1}')"
EM_SHA="$(sha256sum "${SIM_DIR}/models/sg13g2_inductor_em.spice" | awk '{print $1}')"
CAP_LIB_SHA="$(sha256sum "${CAP_LIB}" | awk '{print $1}')"
CAP_MOD_SHA="$(sha256sum "${CAP_MOD}" | awk '{print $1}')"
DECL_SHA="$(sha256sum "${SCRIPT_DIR}/${_bl_decl}" | awk '{print $1}')"

unset _bl_name _bl_module _bl_decl
BASEEOF

# --- the one-argument differential baseline: the ORIGINAL core block ------
# Pre-#521 run_matching_study.sh:45-72 (equivalently the startup block of
# run_dc_reference_study.sh:55-75) minus the study-specific NF_NPTS, plus that
# runner's finish-stage NGSPICE_SHA (run_dc_reference_study.sh:146), with the
# script name parameterized. No cap-model or declaration check: neither runner
# ever had one. Sourced at top level exactly like the prelude.
cat > "$TMP/baseline-core.sh" <<'BASEEOF'
_bl_name="${1:?baseline-core: <script-name> is required}"

if [[ -n "${MATCH_NGSPICE:-}" ]]; then
  if [[ ! -x "${MATCH_NGSPICE}" ]]; then
    echo "${_bl_name}: MATCH_NGSPICE=${MATCH_NGSPICE} is not executable." >&2
    exit 3
  fi
  PATH="$(cd "$(dirname "${MATCH_NGSPICE}")" && pwd):${PATH}"
  export PATH
fi

SIM_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"
source "${SIM_DIR}/env.sh"

sim_require_pdk "${_bl_name}" --osdi
command -v python3 >/dev/null 2>&1 || { echo "${_bl_name}: python3 not on PATH." >&2; exit 3; }
NGSPICE_MAJOR="$(printf '%s\n' "${NGSPICE_VERSION}" | sed -n 's/.*ngspice-\([0-9][0-9]*\).*/\1/p')"
if [[ -z "${NGSPICE_MAJOR}" ]] || (( NGSPICE_MAJOR < 46 )); then
  echo "${_bl_name}: need ngspice >= 46 (found '${NGSPICE_VERSION}'); set MATCH_NGSPICE." >&2
  exit 3
fi
NGSPICE_BIN="$(command -v ngspice)"

"${SIM_DIR}/models/check_sources.sh" || { echo "${_bl_name}: sim/models hash check failed." >&2; exit 3; }

DESIGN_NETLIST_SHA="$(sha256sum "${REPO_ROOT}/design/netlist/lna.spice" | awk '{print $1}')"
EM_SHA="$(sha256sum "${SIM_DIR}/models/sg13g2_inductor_em.spice" | awk '{print $1}')"
NGSPICE_SHA="$(sha256sum "$(command -v ngspice)" | awk '{print $1}')"

unset _bl_name
BASEEOF

dump_state() {
  # The full post-preflight state a runner consumes, one key per line.
  printf 'SIM_SCRIPT_NAME=%s\nNGSPICE_VERSION=%s\nNGSPICE_MAJOR=%s\nNGSPICE_BIN=%s\nNGSPICE_SHA=%s\nDESIGN_NETLIST_SHA=%s\nEM_SHA=%s\nCAP_LIB=%s\nCAP_LIB_SHA=%s\nCAP_MOD=%s\nCAP_MOD_SHA=%s\nDECL_SHA=%s\nMODELS_LIB=%s\n' \
    "${SIM_SCRIPT_NAME}" "${NGSPICE_VERSION}" "${NGSPICE_MAJOR}" "${NGSPICE_BIN}" \
    "${NGSPICE_SHA}" "${DESIGN_NETLIST_SHA}" "${EM_SHA}" "${CAP_LIB}" "${CAP_LIB_SHA}" \
    "${CAP_MOD}" "${CAP_MOD_SHA}" "${DECL_SHA}" "${MODELS_LIB}"
}

# run_impl <prelude|baseline> <name> <module> <decl>: source one
# implementation of the startup block in a fresh subshell with the stubbed
# PATH and fixture PDK, then dump the state it left behind.
run_impl() {
  (
    set -euo pipefail
    cd "$TMP"
    SCRIPT_DIR="$STUDY"
    export SCRIPT_DIR
    if [ "$1" = prelude ]; then
      # shellcheck disable=SC1090
      source "$STUDY/study_prelude.sh" "$2" "$3" "$4"
    else
      # shellcheck disable=SC1090
      source "$TMP/baseline.sh" "$2" "$3" "$4"
    fi
    dump_state
  )
}

dump_state_core() {
  # The post-preflight state the one-argument callers consume, one key per
  # line: the core hashes plus the sim_require_pdk resolution and identity.
  printf 'SIM_SCRIPT_NAME=%s\nNGSPICE_VERSION=%s\nNGSPICE_MAJOR=%s\nNGSPICE_BIN=%s\nNGSPICE_SHA=%s\nDESIGN_NETLIST_SHA=%s\nEM_SHA=%s\nMODELS_LIB=%s\nMOS_LIB=%s\nOSDI_DIR=%s\nSIM_PDK_RELEASE=%s\nSIM_PDK_ID_ROUTE=%s\n' \
    "${SIM_SCRIPT_NAME}" "${NGSPICE_VERSION}" "${NGSPICE_MAJOR}" "${NGSPICE_BIN}" \
    "${NGSPICE_SHA}" "${DESIGN_NETLIST_SHA}" "${EM_SHA}" "${MODELS_LIB}" "${MOS_LIB}" \
    "${OSDI_DIR}" "${SIM_PDK_RELEASE}" "${SIM_PDK_ID_ROUTE}"
}

# run_core <prelude|baseline-core> <args...>: source one implementation of
# the core startup block with exactly the arguments given (so the refused
# counts can be exercised too), then dump the one-argument post-state.
run_core() {
  local impl="$1"; shift
  (
    set -euo pipefail
    cd "$TMP"
    SCRIPT_DIR="$STUDY"
    export SCRIPT_DIR
    if [ "$impl" = prelude ]; then
      # shellcheck disable=SC1090
      source "$STUDY/study_prelude.sh" "$@"
    else
      # shellcheck disable=SC1090
      source "$TMP/baseline-core.sh" "$@"
    fi
    dump_state_core
  )
}

# no_record_dirs: a refused preflight must leave no record reservation.
no_record_dirs() {
  [ ! -e "$STUDY/records" ] && [ ! -e "$STUDY/corners" ] && [ ! -e "$STUDY/netlist-snapshots" ]
}

# --- 1. invalid MATCH_NGSPICE, against the real runners in the fixture ----
NOPE="$TMP/nope-ngspice"
for r in run_feed_study.sh run_le_study.sh run_q_study.sh; do
  out="$(MATCH_NGSPICE="$NOPE" bash "$STUDY/$r" 2>"$TMP/e-$r")"; rc=$?
  expect="${r}: MATCH_NGSPICE=${NOPE} is not executable."
  if [ "$rc" -eq 3 ] && [ -z "$out" ] && [ "$(cat "$TMP/e-$r")" = "$expect" ] && no_record_dirs; then
    ok "invalid MATCH_NGSPICE ($r): exit 3, own name on stderr, no record created"
  else bad "invalid MATCH_NGSPICE $r (rc=$rc out=[$out] err=[$(cat "$TMP/e-$r")])"; fi
done

# --- 2. ngspice version floor ---------------------------------------------
out="$(SDT_VER="ngspice-42 old" run_impl prelude t.sh feed_study.py feed-study-declaration.md 2>"$TMP/e2a")"; rc=$?
expect="t.sh: need ngspice >= 46 (found 'ngspice-42 old'); set MATCH_NGSPICE."
if [ "$rc" -eq 3 ] && [ "$(cat "$TMP/e2a")" = "$expect" ] && no_record_dirs; then
  ok "version floor: ngspice-42 banner refused, exit 3, no record dirs"
else bad "version floor 42 (rc=$rc err=[$(cat "$TMP/e2a")])"; fi
out="$(SDT_VER="development snapshot" run_impl prelude t.sh feed_study.py feed-study-declaration.md 2>"$TMP/e2b")"; rc=$?
expect="t.sh: need ngspice >= 46 (found 'development snapshot'); set MATCH_NGSPICE."
if [ "$rc" -eq 3 ] && [ "$(cat "$TMP/e2b")" = "$expect" ] && no_record_dirs; then
  ok "version floor: unparseable banner refused, exit 3"
else bad "version floor unparseable (rc=$rc err=[$(cat "$TMP/e2b")])"; fi

# --- 3. stale declaration, per study identity ------------------------------
for triple in \
  "run_feed_study.sh feed_study.py feed-study-declaration.md" \
  "run_le_study.sh le_study.py le-study-declaration.md" \
  "run_q_study.sh q_study.py q-study-declaration.md"; do
  set -- $triple
  name="$1"; module="$2"; decl="$3"
  printf 'tampered\n' >> "$STUDY/$decl"
  bash "$STUDY/$name" > /dev/null 2>"$TMP/e3-$name"; rc=$?
  expect="${name}: ${decl} is stale vs ${module} declare."
  if [ "$rc" -eq 3 ] && cmp -s "$TMP/e3-$name" <(printf '%s\n' "$expect") && no_record_dirs; then
    ok "stale declaration ($name): exit 3 naming its own module and declaration"
  else bad "stale declaration $name (rc=$rc err=[$(cat "$TMP/e3-$name")])"; fi
  python3 -I "$STUDY/$module" declare > "$STUDY/$decl"   # restore
done

# --- 4. missing cap model ---------------------------------------------------
mv "$PDKF/ihp-sg13g2/libs.tech/ngspice/models/cornerCAP.lib" "$TMP/cap.bak"
out="$(run_impl prelude t.sh feed_study.py feed-study-declaration.md 2>"$TMP/e4")"; rc=$?
capmod="$PDKF/ihp-sg13g2/libs.tech/ngspice/models/cornerCAP.lib"
expect="t.sh: ${capmod} / capacitors_mod.lib missing."
if [ "$rc" -eq 3 ] && [ "$(cat "$TMP/e4")" = "$expect" ] && no_record_dirs; then
  ok "missing cornerCAP.lib: exit 3 with the exact cap-model message"
else bad "missing cap (rc=$rc err=[$(cat "$TMP/e4")])"; fi
mv "$TMP/cap.bak" "$capmod"

# --- 5. edited vendored model (check_sources.sh fails) ----------------------
printf '* edited\n' >> "$REPO/sim/models/sg13g2_inductor_em.spice"
out="$(run_impl prelude t.sh feed_study.py feed-study-declaration.md 2>"$TMP/e5")"; rc=$?
if [ "$rc" -eq 3 ] && grep -q '^t.sh: sim/models hash check failed\.$' "$TMP/e5" && no_record_dirs; then
  ok "edited vendored model: exit 3 via the sim/models hash check"
else bad "model hash (rc=$rc err=[$(cat "$TMP/e5")])"; fi
git -C "$REPO_REAL" show HEAD:sim/models/sg13g2_inductor_em.spice > "$REPO/sim/models/sg13g2_inductor_em.spice"

# --- 6./7. differential vs the original block -------------------------------
for triple in \
  "run_feed_study.sh feed_study.py feed-study-declaration.md" \
  "run_le_study.sh le_study.py le-study-declaration.md" \
  "run_q_study.sh q_study.py q-study-declaration.md"; do
  set -- $triple
  base_out="$(run_impl baseline "$1" "$2" "$3" 2>"$TMP/be6")"; base_rc=$?
  pre_out="$(run_impl prelude "$1" "$2" "$3" 2>"$TMP/pe6")"; pre_rc=$?
  if [ "$base_rc" -eq 0 ] && [ "$pre_rc" -eq 0 ] \
     && [ "$base_out" = "$pre_out" ] \
     && cmp -s "$TMP/be6" "$TMP/pe6" \
     && grep -q "^SIM_SCRIPT_NAME=$1\$" <<<"$pre_out" \
     && grep -q "^DECL_SHA=$(sha256sum "$STUDY/$3" | awk '{print $1}')\$" <<<"$pre_out"; then
    ok "differential ($1): stdout/stderr and the full post-state byte-identical to the original block"
  else
    bad "differential $1 (base_rc=$base_rc pre_rc=$pre_rc)"
    diff <(printf '%s\n' "$base_out") <(printf '%s\n' "$pre_out") | head -10 >&2 || true
  fi
done

# MATCH_NGSPICE override: same differential, plus the selected binary.
base_out="$(MATCH_NGSPICE="$OVR/ngspice" run_impl baseline run_q_study.sh q_study.py q-study-declaration.md 2>"$TMP/be7")"; base_rc=$?
pre_out="$(MATCH_NGSPICE="$OVR/ngspice" run_impl prelude run_q_study.sh q_study.py q-study-declaration.md 2>"$TMP/pe7")"; pre_rc=$?
if [ "$base_rc" -eq 0 ] && [ "$pre_rc" -eq 0 ] && [ "$base_out" = "$pre_out" ] \
   && cmp -s "$TMP/be7" "$TMP/pe7" \
   && grep -q "^NGSPICE_BIN=$(cd "$OVR" && pwd)/ngspice\$" <<<"$pre_out" \
   && grep -q '^NGSPICE_VERSION=ngspice-46 override$' <<<"$pre_out"; then
  ok "MATCH_NGSPICE override: byte-identical, and the override binary is the selected simulator"
else bad "override differential (base_rc=$base_rc pre_rc=$pre_rc out=[$pre_out])"; fi

# --- 8. the one-argument runners, against the real runners in the fixture --
for r in run_matching_study.sh run_dc_reference_study.sh; do
  out="$(MATCH_NGSPICE="$NOPE" bash "$STUDY/$r" 2>"$TMP/e8-$r")"; rc=$?
  expect="${r}: MATCH_NGSPICE=${NOPE} is not executable."
  if [ "$rc" -eq 3 ] && [ -z "$out" ] && [ "$(cat "$TMP/e8-$r")" = "$expect" ] && no_record_dirs; then
    ok "invalid MATCH_NGSPICE ($r): exit 3, own name on stderr, no record created"
  else bad "invalid MATCH_NGSPICE $r (rc=$rc out=[$out] err=[$(cat "$TMP/e8-$r")])"; fi
done
# The stage check stays ahead of the prelude: a bad stage exits 2 even when
# the simulator override would otherwise refuse with 3.
out="$(DCREF_STAGE=bogus MATCH_NGSPICE="$NOPE" bash "$STUDY/run_dc_reference_study.sh" 2>"$TMP/e8s")"; rc=$?
expect="run_dc_reference_study.sh: bad DCREF_STAGE=bogus"
if [ "$rc" -eq 2 ] && [ -z "$out" ] && [ "$(cat "$TMP/e8s")" = "$expect" ] && no_record_dirs; then
  ok "bad DCREF_STAGE: exit 2 ahead of the preflight, even with an invalid MATCH_NGSPICE"
else bad "bad DCREF_STAGE (rc=$rc out=[$out] err=[$(cat "$TMP/e8s")])"; fi

# --- 9. one-argument form needs no cap model; three arguments still do -----
CAPM="$PDKF/ihp-sg13g2/libs.tech/ngspice/models"
mv "$CAPM/cornerCAP.lib" "$TMP/cap.bak"; mv "$CAPM/capacitors_mod.lib" "$TMP/capmod.bak"
out="$(run_core prelude t.sh 2>"$TMP/e9a")"; rc=$?
if [ "$rc" -eq 0 ] && [ -z "$(cat "$TMP/e9a")" ] && grep -q "^SIM_SCRIPT_NAME=t.sh$" <<<"$out" \
   && grep -q "^NGSPICE_BIN=$STUBS/ngspice$" <<<"$out"; then
  ok "one-argument form with cornerCAP.lib / capacitors_mod.lib absent: succeeds"
else bad "one-argument without cap models (rc=$rc out=[$out] err=[$(cat "$TMP/e9a")])"; fi
out="$(run_impl prelude t.sh feed_study.py feed-study-declaration.md 2>"$TMP/e9b")"; rc=$?
if [ "$rc" -eq 3 ] && grep -q '^t.sh: .*cornerCAP\.lib / capacitors_mod\.lib missing\.$' "$TMP/e9b"; then
  ok "three-argument form with the same models absent: still refuses, exit 3"
else bad "three-argument without cap models (rc=$rc err=[$(cat "$TMP/e9b")])"; fi
mv "$TMP/cap.bak" "$CAPM/cornerCAP.lib"; mv "$TMP/capmod.bak" "$CAPM/capacitors_mod.lib"

# --- 10. every other argument count is refused -------------------------------
for args in "t.sh feed_study.py" "t.sh feed_study.py feed-study-declaration.md extra"; do
  set -- $args
  n=$#
  out="$(run_core prelude "$@" 2>"$TMP/e10")"; rc=$?
  expect="t.sh: study_prelude.sh needs 1 or 3 arguments (<script-name> [<study-module> <declaration-file>]), got ${n}."
  if [ "$rc" -eq 3 ] && [ -z "$out" ] && [ "$(cat "$TMP/e10")" = "$expect" ] && no_record_dirs; then
    ok "${n}-argument call refused: exit 3, no check skipped silently"
  else bad "${n}-argument call (rc=$rc out=[$out] err=[$(cat "$TMP/e10")])"; fi
done

# --- 11. one-argument differential vs the original core block ---------------
base_out="$(run_core baseline-core t.sh 2>"$TMP/be11")"; base_rc=$?
pre_out="$(run_core prelude t.sh 2>"$TMP/pe11")"; pre_rc=$?
if [ "$base_rc" -eq 0 ] && [ "$pre_rc" -eq 0 ] && [ "$base_out" = "$pre_out" ] && cmp -s "$TMP/be11" "$TMP/pe11" \
   && grep -q "^SIM_SCRIPT_NAME=t.sh$" <<<"$pre_out" \
   && grep -q "^NGSPICE_BIN=$STUBS/ngspice$" <<<"$pre_out" \
   && grep -q "^EM_SHA=$(sha256sum "$REPO/sim/models/sg13g2_inductor_em.spice" | awk '{print $1}')$" <<<"$pre_out"; then
  ok "one-argument differential: stdout/stderr and the post-state byte-identical to the original core block"
else
  bad "one-argument differential (base_rc=$base_rc pre_rc=$pre_rc)"
  diff <(printf '%s\n' "$base_out") <(printf '%s\n' "$pre_out") | head -10 >&2 || true
fi

# MATCH_NGSPICE override: the same one-argument differential, plus the selected binary.
base_out="$(MATCH_NGSPICE="$OVR/ngspice" run_core baseline-core t.sh 2>"$TMP/be12")"; base_rc=$?
pre_out="$(MATCH_NGSPICE="$OVR/ngspice" run_core prelude t.sh 2>"$TMP/pe12")"; pre_rc=$?
if [ "$base_rc" -eq 0 ] && [ "$pre_rc" -eq 0 ] && [ "$base_out" = "$pre_out" ] && cmp -s "$TMP/be12" "$TMP/pe12" \
   && grep -q "^NGSPICE_BIN=$(cd "$OVR" && pwd)/ngspice$" <<<"$pre_out" \
   && grep -q "^NGSPICE_SHA=$(sha256sum "$OVR/ngspice" | awk '{print $1}')$" <<<"$pre_out" \
   && grep -q '^NGSPICE_VERSION=ngspice-46 override$' <<<"$pre_out"; then
  ok "one-argument MATCH_NGSPICE override: byte-identical, and the override binary is the selected simulator"
else bad "one-argument override differential (base_rc=$base_rc pre_rc=$pre_rc out=[$pre_out])"; fi

echo "$pass passed, $fail failed"
[ "$fail" -eq 0 ] && [ "$pass" -ge 20 ]
