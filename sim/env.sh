# Source me:  source sim/env.sh
#
# Resolves the SG13G2 PDK environment (PDK_ROOT/PDK env vars, falling back
# to the usual open_pdks install prefixes: /usr/share/pdk,
# /usr/local/share/pdk, ~/share/pdk, ~/.ciel, ~/.volare), so an interactive
# ngspice session and every sim/*/run_*.sh script agree on which PDK
# install is in use. Follows sg13g2-bandgap/sim/env.sh's and
# sg13g2-opamp/sim/env.sh's shape (same PDK, same resolution order) --
# see sim/README.md "PDK pin" for why this repo reuses that convention
# rather than inventing its own.
#
# It also carries the small shell surface every sim/*/run_*_sweep.sh needs
# and used to copy-paste: sim_require_pdk (the preflight and its exit-3
# contract), sim_record_paths (mint a <record-id>, create its append-only
# output dirs), sim_jobs / sim_pool_init / sim_pool_spawn (the ngspice job
# pool), sim_render (deck rendering), sim_prepare_lna_subckt (xschem
# export -> instantiable DUT), sim_check_log (the concurrent
# runners' per-point pass/fail gate) and sim_run_deck (the sequential
# matching-feasibility runners' per-deck pass/fail gate, issue #300) and
# the canonical corner-label -> PDK-section maps
# SIM_HBT_SECTION_OF / SIM_MOS_SECTION_OF with their sim_grid_desc
# formatter (issue #283: that is one PDK fact, not a per-bench choice, and
# it has already taken one cross-repo correction). See sim/README.md
# "Shared runner surface (sim/env.sh)" for what each one contracts to do.
# Bench definitions -- the sweep grids themselves, including each runner's
# own CORNER_LABELS, per-experiment template substitutions, SMOKE
# overrides, bespoke failure criteria -- deliberately stay in each runner.
#
# Safe to source from any directory; does not require `klt` to be
# installed (this repo's testbenches must remain runnable in a sandbox
# that has ngspice but not klayout-tools).
#
# This file is sourced, not executed, so it has no shebang; the directive
# below tells shellcheck which dialect to assume.
# shellcheck shell=bash

export PDK="${PDK:-ihp-sg13g2}"

if [[ -z "${PDK_ROOT:-}" ]]; then
  for _sg13g2_candidate in /usr/share/pdk /usr/local/share/pdk \
                           "${HOME}/share/pdk" "${HOME}/.ciel" "${HOME}/.volare"; do
    if [[ -d "${_sg13g2_candidate}/${PDK}/libs.tech/ngspice" ]]; then
      export PDK_ROOT="${_sg13g2_candidate}"
      break
    fi
  done
fi

if [[ -n "${PDK_ROOT:-}" && -d "${PDK_ROOT}/${PDK}/libs.tech/ngspice" ]]; then
  export SG13G2_NGSPICE_MODELS="${PDK_ROOT}/${PDK}/libs.tech/ngspice/models"
  echo "sg13g2-lna: PDK_ROOT=${PDK_ROOT} PDK=${PDK}"
else
  echo "sg13g2-lna: no ${PDK} install found under PDK_ROOT or the usual prefixes." >&2
  echo "sg13g2-lna: set PDK_ROOT to an open_pdks-shaped IHP-Open-PDK checkout and re-source," >&2
  echo "sg13g2-lna: e.g. via klayout-tools' scripts/fetch-ihp-sg13g2.sh, then:" >&2
  echo "sg13g2-lna:   export PDK_ROOT=/path/to/ihp-open-pdk PDK=ihp-sg13g2" >&2
  echo "sg13g2-lna: see sim/pdk.json for the pinned release this repo's evidence records target." >&2
fi

unset _sg13g2_candidate

# --- Repo-relative anchors ------------------------------------------------
# Derived from THIS file's own location, so they are identical whichever
# runner (or interactive shell) sources it. A runner still resolves its own
# SCRIPT_DIR before sourcing: that is the experiment directory, which only
# the runner knows.
SIM_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SIM_DIR}/.." && pwd)"

# --- Shared runner surface -----------------------------------------------
# State the helpers below share with their caller, declared here so every
# helper is safe to call under `set -u` no matter which subset a runner uses.
SIM_SCRIPT_NAME=""        # set by sim_require_pdk; prefixes every message
SIM_LOG_FAIL_PATTERNS=""  # extra egrep alternation for sim_check_log
SIM_DUT_SUBCKT=""         # file spliced in at a deck's @@LNA_SUBCKT@@
SIM_POOL_JOBS=1           # set by sim_pool_init
SIM_POOL_SPAWNED=0        # how many points sim_pool_spawn has scheduled
SIM_PDK_PROVENANCE_JSON="" # set by sim_require_pdk: verified PDK identity + model hashes
SIM_PDK_RELEASE=""        # set by sim_require_pdk: verified installed release (raw)
SIM_PDK_PROVENANCE_FILE="" # set by sim_record_paths: records/<id>.pdk-provenance.json
SIM_PDK_ID_ROUTE=""       # set by sim_require_pdk: tarball-marker | source-checkout

# --- Corner label -> PDK section maps ------------------------------------
# One PDK fact, stated once (issue #283). `cornerHBT.lib` ships three REAL
# HBT sections -- `hbt_typ`, `hbt_bcs`, `hbt_wcs` -- so the fleet's
# five-label PVT grid maps its two skewed labels (`sf`, `fs`) back onto
# `hbt_typ`: no skewed HBT section exists in this PDK. `cornerMOShv.lib`
# does ship all five real MOS sections, so the MOS side maps straight
# through. See sim/README.md "Corner-label convention: `cornerHBT.lib` has
# three sections, not five" for the verification behind that, and
# WORK_LOG.md's issue #41 entry for the cross-repo correction that is
# exactly why the fact now lives in one place instead of six.
#
# These are the resolved-section maps ONLY. Each runner still owns its own
# CORNER_LABELS, which is a bench definition and differs per experiment
# (`biasref-topology` deliberately runs three labels;
# `hbt-characterization` makes the axis env-overridable so an earlier
# record's narrower grid stays reproducible). Every consumer is a keyed
# lookup on a CORNER_LABELS entry, never an iteration over these keys, so
# the five-key maps serve a three-label grid unchanged.
declare -A SIM_HBT_SECTION_OF=( [typ]=hbt_typ [bcs]=hbt_bcs [wcs]=hbt_wcs [sf]=hbt_typ [fs]=hbt_typ )
declare -A SIM_MOS_SECTION_OF=( [typ]=mos_tt [bcs]=mos_ff [wcs]=mos_ss [sf]=mos_sf [fs]=mos_fs )

sim_grid_desc() {
  # sim_grid_desc [--hbt-only]
  #
  # Emits this run's RESOLVED corner -> PDK section map, in CORNER_LABELS
  # order, as a `;`-joined list of `<label>=<hbt_section>,<mos_section>`
  # -- or of `<label>=<hbt_section>` with --hbt-only, for the HBT-only
  # benches (`hbt-characterization`, `breakdown-extraction`) whose decks
  # never load `cornerMOShv.lib`. No leading or trailing separator.
  #
  # This is what keeps a record self-describing now that the maps are
  # shared rather than restated in each runner: the record states the
  # sections the run ACTUALLY resolved, instead of the reader having to
  # trust that the runner's inline copy of the map was the current one.
  # Generalized from `run_core_envelope.sh`'s own GRID_DESC line, whose
  # output it reproduces byte-for-byte (issue #283).
  #
  # Reads CORNER_LABELS from the caller's scope. A label with no entry in
  # the canonical maps is an unresolvable grid, so it fails loudly (exit
  # status 2, message on stderr) rather than emitting an empty section --
  # under the runners' `set -e` that aborts the run before any record is
  # written.
  local __sgd_hbt_only=0
  case "${1:-}" in
    --hbt-only) __sgd_hbt_only=1 ;;
    "") ;;
    *)
      echo "${SIM_SCRIPT_NAME:+${SIM_SCRIPT_NAME}: }sim_grid_desc: unknown argument '$1' (expected --hbt-only or no argument)" >&2
      return 2 ;;
  esac

  local __sgd_out="" __sgd_c
  for __sgd_c in "${CORNER_LABELS[@]}"; do
    if [[ -z "${SIM_HBT_SECTION_OF[${__sgd_c}]:-}" ]]; then
      echo "${SIM_SCRIPT_NAME:+${SIM_SCRIPT_NAME}: }sim_grid_desc: corner label '${__sgd_c}' has no cornerHBT.lib section in SIM_HBT_SECTION_OF (sim/env.sh)" >&2
      return 2
    fi
    __sgd_out+="${__sgd_out:+;}${__sgd_c}=${SIM_HBT_SECTION_OF[${__sgd_c}]}"
    if [[ "${__sgd_hbt_only}" -eq 0 ]]; then
      if [[ -z "${SIM_MOS_SECTION_OF[${__sgd_c}]:-}" ]]; then
        echo "${SIM_SCRIPT_NAME:+${SIM_SCRIPT_NAME}: }sim_grid_desc: corner label '${__sgd_c}' has no cornerMOShv.lib section in SIM_MOS_SECTION_OF (sim/env.sh)" >&2
        return 2
      fi
      __sgd_out+=",${SIM_MOS_SECTION_OF[${__sgd_c}]}"
    fi
  done
  printf '%s\n' "${__sgd_out}"
}

sim_require_pdk() {
  # sim_require_pdk <script-name> [--osdi] [--optional-ngspice]
  #
  # A missing prerequisite prints "<script-name>: <what is missing>" on
  # stderr and exits 3. The batch Monte Carlo runner uses --optional-ngspice
  # to record NGSPICE_VERSION=unavailable on a submit host without ngspice.
  #
  # Sets, in the caller: SIM_SCRIPT_NAME, NGSPICE_VERSION, MODELS_LIB and --
  # with --osdi, for the benches that instantiate a MOS/PSP103 device --
  # MOS_LIB and OSDI_DIR, each checked to exist.
  local want_osdi=0 optional_ngspice=0
  SIM_SCRIPT_NAME="${1:?sim_require_pdk: <script-name> is required}"
  shift
  while (( $# > 0 )); do
    case "$1" in
      --osdi) want_osdi=1 ;;
      --optional-ngspice) optional_ngspice=1 ;;
      *) echo "sim_require_pdk: unknown option '$1'" >&2; exit 2 ;;
    esac
    shift
  done

  if [[ -z "${PDK_ROOT:-}" || ! -d "${PDK_ROOT}/${PDK}/libs.tech/ngspice" ]]; then
    echo "${SIM_SCRIPT_NAME}: no resolvable ${PDK:-ihp-sg13g2} install -- see sim/env.sh output above." >&2
    exit 3
  fi

  if command -v ngspice >/dev/null 2>&1; then
    NGSPICE_VERSION="$(ngspice -v 2>&1 | sed -n '2p')"
  elif (( optional_ngspice )); then
    # shellcheck disable=SC2034  # consumed by the sourcing runner's record
    NGSPICE_VERSION=unavailable
  else
    echo "${SIM_SCRIPT_NAME}: ngspice not on PATH." >&2
    exit 3
  fi

  # SG13G2_NGSPICE_MODELS is exported above by the same resolution the
  # guard just re-checked; the runners consume it from here instead of each
  # rebuilding the models path out of PDK_ROOT.
  MODELS_LIB="${SG13G2_NGSPICE_MODELS}/cornerHBT.lib"
  if [[ ! -f "${MODELS_LIB}" ]]; then
    echo "${SIM_SCRIPT_NAME}: cornerHBT.lib not found at ${MODELS_LIB}" >&2
    exit 3
  fi

  if (( want_osdi )); then
    MOS_LIB="${SG13G2_NGSPICE_MODELS}/cornerMOShv.lib"
    OSDI_DIR="${PDK_ROOT}/${PDK}/libs.tech/ngspice/osdi"
    local f
    for f in "${MOS_LIB}" "${OSDI_DIR}/psp103.osdi" \
             "${OSDI_DIR}/psp103_nqs.osdi" "${OSDI_DIR}/mosvar.osdi"; do
      if [[ ! -f "${f}" ]]; then
        echo "${SIM_SCRIPT_NAME}: ${f} not found -- if the .osdi models are missing, run sim/tools/build-osdi.sh (see sim/README.md 'OSDI device models'); the MOS devices this bench instantiates will not simulate without them." >&2
        exit 3
      fi
    done
  fi

  # Installed-PDK identity (issue #118): compare the install's verified
  # release with the sim/pdk.json pin, and hash the model inputs. Offline;
  # runs BEFORE any runner calls sim_record_paths, so a mismatch or an
  # unverifiable install exits 3 with a named error and no record is
  # reserved. A path / ngspice version alone does not identify the models.
  local -a __srp_extra=()
  if (( want_osdi )); then
    __srp_extra=("${MOS_LIB}" "${OSDI_DIR}/psp103.osdi" \
                 "${OSDI_DIR}/psp103_nqs.osdi" "${OSDI_DIR}/mosvar.osdi")
  fi
  command -v python3 >/dev/null 2>&1 || {
    echo "${SIM_SCRIPT_NAME}: PDK_IDENTITY_UNVERIFIABLE: python3 not on PATH." >&2
    exit 3
  }
  local __srp_json
  if ! __srp_json="$(python3 -I "${SIM_DIR}/tools/pdk_identity.py" \
        "${SIM_DIR}/pdk.json" "${PDK_ROOT}/${PDK}" "${MODELS_LIB}" \
        "${__srp_extra[@]}")"; then
    echo "${SIM_SCRIPT_NAME}: PDK identity preflight failed (see above); no record reserved." >&2
    exit 3
  fi
  SIM_PDK_PROVENANCE_JSON="${__srp_json}"
  # shellcheck disable=SC2034  # consumed by the sourcing runner's record prose
  SIM_PDK_RELEASE="$(printf '%s' "${__srp_json}" | python3 -I -c 'import json,sys; print(json.load(sys.stdin)["installed_release_raw"])')"
  # shellcheck disable=SC2034  # consumed by the sourcing runner's record prose
  SIM_PDK_ID_ROUTE="$(printf '%s' "${__srp_json}" | python3 -I -c 'import json,sys; print(json.load(sys.stdin)["identity_route"])')"
}

sim_record_paths() {
  # sim_record_paths   (the experiment dir is the caller's ${SCRIPT_DIR})
  #
  # Mints this run's <record-id> -- <YYYYMMDD>-<HHMMSS>-<short-git-sha>,
  # UTC, per sim/README.md "Directory / naming convention" -- and reserves
  # the three append-only output locations a record is written into.
  # Sets, in the caller: REPO_GIT_SHA, RECORD_ID, EXPERIMENT_DIR,
  # SNAPSHOTS_OUT, CORNERS_OUT, RECORDS_DIR -- only on success.
  #
  # The ID has one-second resolution, so two runs can mint the same one.
  # The reservation is the exclusive creation of netlist-snapshots/<id>
  # (plain `mkdir`, no -p: exactly one concurrent caller succeeds) and is
  # monotonic through the output-directory steps below: once won it is
  # never released while corners/<id> and records/ are created, so a mint
  # failing there leaves its empty netlist-snapshots/<id> behind -- an
  # append-only record that the id was taken; it wedges nothing, because
  # the candidate-ID pre-check gates on corners/<id> and records/<id>*,
  # never on netlist-snapshots/<id>. No reservation-rejection path contains
  # a removal, so a loser structurally cannot touch the winner's
  # reservation (the sole release point left is the PDK-provenance rollback
  # at the end, which removes only the directories THIS caller created
  # while still holding the reservation). A candidate ID is rejected, with
  # a message on stderr and exit 4 BEFORE any path is returned, if
  # corners/<id> or any records/<id>* already exists, or if the reservation
  # is lost. Existing artifacts are never modified or removed. Rejected?
  # Wait for the next second and rerun.
  local __srp_dir="${SCRIPT_DIR}"
  local __srp_sha __srp_id __srp_snap __srp_corn __srp_rec __srp_err
  __srp_sha="$(cd "${REPO_ROOT}" && git rev-parse --short HEAD 2>/dev/null || echo unknown)"
  __srp_id="$(date -u +%Y%m%d-%H%M%S)-${__srp_sha}"
  __srp_snap="${__srp_dir}/netlist-snapshots/${__srp_id}"
  __srp_corn="${__srp_dir}/corners/${__srp_id}"
  __srp_rec="${__srp_dir}/records"

  if [[ -e "${__srp_corn}" ]] || [[ -L "${__srp_corn}" ]] \
     || compgen -G "${__srp_rec}/${__srp_id}*" >/dev/null; then
    echo "${SIM_SCRIPT_NAME:-sim_record_paths}: record id ${__srp_id} already has artifacts under ${__srp_dir} (corners/ or records/); refusing to reuse it. Wait for the next second and rerun." >&2
    exit 4
  fi

  if ! mkdir -p "${__srp_dir}/netlist-snapshots"; then
    echo "${SIM_SCRIPT_NAME:-sim_record_paths}: cannot create output directories under ${__srp_dir}" >&2
    exit 4
  fi
  # The reservation: exclusive, atomic, monotonic (never released). Failure
  # means someone else owns it (or it cannot be created); either way we
  # remove nothing. The caller PID and the failing mkdir's stderr are kept
  # in the message so a recurrence can tell a lost race (EEXIST from
  # another holder) from a non-exclusive mkdir (issue #311).
  __srp_err="$(mkdir "${__srp_snap}" 2>&1)" || {
    echo "${SIM_SCRIPT_NAME:-sim_record_paths}: record id ${__srp_id} is already reserved or cannot be reserved (${__srp_snap}) [pid ${BASHPID:-$$}]: ${__srp_err:-unknown mkdir failure}. Wait for the next second and rerun." >&2
    exit 4
  }
  if ! __srp_err="$(mkdir -p "${__srp_dir}/corners" "${__srp_rec}" 2>&1)"; then
    echo "${SIM_SCRIPT_NAME:-sim_record_paths}: cannot create shared record parents ${__srp_dir}/corners ${__srp_rec} for record id ${__srp_id} [pid ${BASHPID:-$$}]: ${__srp_err:-unknown mkdir failure}; reservation for this id is retained. Wait for the next second and rerun." >&2
    exit 4
  fi
  if ! __srp_err="$(mkdir "${__srp_corn}" 2>&1)"; then
    echo "${SIM_SCRIPT_NAME:-sim_record_paths}: cannot exclusively create ${__srp_corn} for record id ${__srp_id} [pid ${BASHPID:-$$}]: ${__srp_err:-unknown mkdir failure}; reservation for this id is retained. Wait for the next second and rerun." >&2
    exit 4
  fi

  # shellcheck disable=SC2034  # consumed by the sourcing runner
  EXPERIMENT_DIR="${__srp_dir}"
  # shellcheck disable=SC2034
  REPO_GIT_SHA="${__srp_sha}"
  # shellcheck disable=SC2034
  RECORD_ID="${__srp_id}"
  # shellcheck disable=SC2034
  SNAPSHOTS_OUT="${__srp_snap}"
  # shellcheck disable=SC2034
  CORNERS_OUT="${__srp_corn}"
  # shellcheck disable=SC2034
  RECORDS_DIR="${__srp_rec}"

  # Per-record provenance sidecar (issue #118): verified PDK identity and
  # model-input hashes, from sim_require_pdk. Skipped when no preflight ran.
  if [[ -n "${SIM_PDK_PROVENANCE_JSON}" ]]; then
    SIM_PDK_PROVENANCE_FILE="${__srp_rec}/${__srp_id}.pdk-provenance.json"
    if ! ( set -o noclobber; printf '%s\n' "${SIM_PDK_PROVENANCE_JSON}" > "${SIM_PDK_PROVENANCE_FILE}" ) 2>/dev/null; then
      rmdir "${__srp_snap}" "${__srp_corn}" 2>/dev/null
      echo "${SIM_SCRIPT_NAME:-sim_record_paths}: cannot write ${SIM_PDK_PROVENANCE_FILE}; reservation released." >&2
      exit 4
    fi
  fi
}

sim_jobs() {
  # sim_jobs <var-name>
  #
  # Sets <var-name> to this host's default concurrency -- min(6, ncpu/3),
  # floor 1 -- unless it is already set, in which case the explicit knob
  # wins. Every scheduled point is an independent `ngspice -b` writing only
  # files named after that point, so concurrency is a pure wall-clock
  # choice: it changes nothing about any recorded number.
  local __sim_jobs_var="${1:?sim_jobs: <var-name> is required}"
  local __sim_jobs_ncpu __sim_jobs_n
  if [[ -n "${!__sim_jobs_var:-}" ]]; then
    return 0
  fi
  # `getconf _NPROCESSORS_ONLN` is the portable probe; `sysctl -n hw.ncpu`
  # is the macOS spelling of the same number (NOT `sysctl -n ncpu`, which
  # is not a sysctl OID and fails on every host).
  __sim_jobs_ncpu="$( (getconf _NPROCESSORS_ONLN 2>/dev/null \
                       || sysctl -n hw.ncpu 2>/dev/null \
                       || echo 4) | head -1 )"
  __sim_jobs_n=$(( __sim_jobs_ncpu / 3 ))
  if (( __sim_jobs_n < 1 )); then __sim_jobs_n=1; fi
  if (( __sim_jobs_n > 6 )); then __sim_jobs_n=6; fi
  printf -v "${__sim_jobs_var}" '%s' "${__sim_jobs_n}"
}

sim_pool_init() {
  # sim_pool_init <jobs> -- arm sim_pool_spawn's concurrency limit and
  # reset its scheduled-point counter.
  SIM_POOL_JOBS="${1:?sim_pool_init: <jobs> is required}"
  SIM_POOL_SPAWNED=0
}

sim_pool_spawn() {
  # sim_pool_spawn <fn> <args...> -- run <fn> in the background, at most
  # SIM_POOL_JOBS at a time, counting it in SIM_POOL_SPAWNED. `trap - EXIT`
  # in the child keeps the child's exit from deleting the parent's shared
  # temp files. Uses bash 4.3's `wait -n`, which every caller guards for.
  while (( $(jobs -rp | wc -l) >= SIM_POOL_JOBS )); do
    wait -n 2>/dev/null || true
  done
  SIM_POOL_SPAWNED=$(( SIM_POOL_SPAWNED + 1 ))
  ( trap - EXIT; "$@" ) &
}

sim_render() {
  # sim_render <template> <outfile> <extra sed-args...>
  #
  # Renders one deck: the caller's own per-experiment substitutions (bench
  # definitions, which stay in the runner) are applied first, then the PDK
  # paths every deck needs. When SIM_DUT_SUBCKT names a file, that file is
  # spliced in at the deck's @@LNA_SUBCKT@@ marker (the committed-DUT
  # benches).
  local tmpl="$1" out="$2"; shift 2
  if [[ -n "${SIM_DUT_SUBCKT}" ]]; then
    sed "$@" \
      -e "s|@@MODELS_LIB@@|${MODELS_LIB}|g" \
      -e "s|@@MOS_LIB@@|${MOS_LIB:-}|g" \
      -e "s|@@OSDI_DIR@@|${OSDI_DIR:-}|g" \
      "${tmpl}" \
      | sed -e "/@@LNA_SUBCKT@@/r ${SIM_DUT_SUBCKT}" -e "/@@LNA_SUBCKT@@/d" > "${out}"
  else
    sed "$@" \
      -e "s|@@MODELS_LIB@@|${MODELS_LIB}|g" \
      -e "s|@@MOS_LIB@@|${MOS_LIB:-}|g" \
      -e "s|@@OSDI_DIR@@|${OSDI_DIR:-}|g" \
      "${tmpl}" > "${out}"
  fi
}

sim_prepare_lna_subckt() {
  # sim_prepare_lna_subckt <source-netlist> <destination>
  #
  # Turns xschem's flat netlist of design/lna.sch into an instantiable DUT.
  # xschem comments out the top-level markers ("**.subckt" / "**.ends")
  # because the schematic is netlisted directly rather than instantiated.
  # The byte-level rule, and the whole of it:
  #   - a line-start "**.subckt" becomes ".subckt"
  #   - a line-start "**.ends" becomes ".ends"
  #   - a line that is exactly ".end" is deleted
  # Every other byte is copied through, so device lines stay verbatim.
  #
  # Returns non-zero unless <destination> was written and holds a line
  # starting ".subckt lna ". Silent and never exits: the diagnostic, the
  # exit status and the lifetime of <destination> belong to the caller.
  local src="$1" dst="$2"
  sed -e 's|^\*\*\.subckt|.subckt|' \
      -e 's|^\*\*\.ends|.ends|' \
      -e '/^\.end$/d' \
      "${src}" > "${dst}" || return
  grep -q '^\.subckt lna ' "${dst}"
}

sim_check_log() {
  # sim_check_log <point-id> <log> <rc>
  #
  # The per-point pass/fail gate the concurrent runners share: a non-zero
  # ngspice exit, any bench-specific pattern the runner put in
  # SIM_LOG_FAIL_PATTERNS (an egrep alternation; empty = none), or a
  # missing "BENCH_COMPLETE" marker fails the point. Failed point ids are
  # appended to ${FAILED_LIST} -- a file, not a shell array, because each
  # point runs in its own background subshell whose variable writes cannot
  # propagate back to the parent.
  #
  # Benches whose failure criterion is genuinely bespoke
  # (sim/hbt-characterization, sim/breakdown-extraction: count the emitted
  # "PT " lines against an expected N_POINTS) deliberately do NOT use this.
  local point_id="$1" log="$2" rc="$3"
  if [[ "${rc}" -ne 0 ]] \
    || { [[ -n "${SIM_LOG_FAIL_PATTERNS}" ]] && grep -qiE "${SIM_LOG_FAIL_PATTERNS}" "${log}"; } \
    || ! grep -q "^BENCH_COMPLETE" "${log}"; then
    echo "${SIM_SCRIPT_NAME}: FAILED ${point_id} (rc=${rc}) -- see ${log}" >&2
    echo "${point_id}" >> "${FAILED_LIST}"
    return 1
  fi
  return 0
}

sim_run_deck() {
  # sim_run_deck <stem> <log> <see-path>
  #
  # The per-deck pass/fail gate the sequential matching-feasibility
  # runners share: run one ngspice -b with cwd = ${CORNERS_OUT}, stdout
  # and stderr redirected into <log>, and fail unless the exit code is 0
  # and the log carries a line-start "BENCH_COMPLETE" marker. On failure
  # it prints the runner-format line
  #   ${SIM_SCRIPT_NAME}: <stem> FAILED (rc=<rc>) -- see <see-path>
  # to stderr and returns 1; on success it returns 0 silently.
  #
  # It returns a status and never exits, so each runner keeps its own
  # failure policy -- fatal exit for feed/le/q, return 1 into
  # || FAILED+=(...) for dc_reference/matching -- and the N_RUN counter
  # and BUDGET caps stay in the runner wrappers. sim_check_log above is
  # the concurrent runners' variant of this gate and is deliberately
  # untouched (different message format, FAILED_LIST file,
  # SIM_LOG_FAIL_PATTERNS).
  local stem="$1" log="$2" see="$3" rc=0
  ( cd "${CORNERS_OUT}" && ngspice -b "${SNAPSHOTS_OUT}/${stem}.spice" > "${log}" 2>&1 ) || rc=$?
  if (( rc != 0 )) || ! grep -q '^BENCH_COMPLETE' "${log}"; then
    echo "${SIM_SCRIPT_NAME}: ${stem} FAILED (rc=${rc}) -- see ${see}" >&2
    return 1
  fi
  return 0
}

sim_artifact_put() {
  # sim_artifact_put <bench> <file>...
  #
  # Moves a run's raw outputs into the artifact store (issue #222) and leaves
  # only a manifest in git: stages the files in the git-ignored
  # sim/artifact-scratch/<bench>-<RECORD_ID>/, runs sim/tools/artifact_store.py
  # (klt artifact put), and writes manifests/artifacts/<bench>-<RECORD_ID>.
  # {manifest.json,summary.md}. Needs RECORD_ID (sim_record_paths). Fails
  # closed (nonzero, nothing under manifests/) if the broker, klt or the
  # upload is unavailable; the source files are removed only on success, so
  # they are never lost. Files must be new, uncommitted run outputs.
  local __sap_bench="${1:?sim_artifact_put: <bench> is required}"; shift
  [[ $# -gt 0 ]] || { echo "sim_artifact_put: no files given" >&2; return 2; }
  local __sap_scratch="${SIM_DIR}/artifact-scratch/${__sap_bench}-${RECORD_ID:?sim_artifact_put: RECORD_ID unset (call sim_record_paths)}"
  local __sap_f __sap_rc=0
  mkdir -p "${__sap_scratch}" || return 4
  for __sap_f in "$@"; do
    cp -p -- "${__sap_f}" "${__sap_scratch}/" || { rm -rf "${__sap_scratch}"; return 4; }
  done
  python3 -I "${SIM_DIR}/tools/artifact_store.py" put --bench "${__sap_bench}" \
    --run-id "${RECORD_ID}" --scratch "${__sap_scratch}" || __sap_rc=$?
  if (( __sap_rc == 0 )); then
    rm -f -- "$@"
  fi
  rm -rf "${__sap_scratch}"
  return "${__sap_rc}"
}
