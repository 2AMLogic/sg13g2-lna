# Source me with the caller's identity (issue #450; one-argument form #521):
#
#   source "${SCRIPT_DIR}/study_prelude.sh" <script-name>
#   source "${SCRIPT_DIR}/study_prelude.sh" <script-name> <study-module> <declaration-file>
#
# The shared matching-study preflight. run_feed_study.sh (#193), run_le_study.sh
# (#198) and run_q_study.sh (#200) each carried a byte-identical copy of the
# same startup sequence -- MATCH_NGSPICE override through the declaration hash
# -- and run_matching_study.sh (#186) and run_dc_reference_study.sh (#190) a
# copy of its core, so a change to the simulator floor, a model check or a
# provenance hash needed an edit in every runner. The sequence is stated once
# here. This follows the shared-runner work of #300 (sim_run_deck, which took
# deck execution); record creation, deck sequencing, budgets and report
# formatting stay in each runner.
#
# Two forms. With three arguments the caller is one of the feed / Le / Q
# runners: it passes its python module and committed declaration in, and gets
# the common preflight plus the cornerCAP.lib / capacitors_mod.lib model check
# (before check_sources.sh), its own declaration freshness check and the
# CAP_LIB_SHA / CAP_MOD_SHA / DECL_SHA they hash. With one argument the caller
# gets the common preflight alone: MATCH_NGSPICE override, sim/env.sh,
# sim_require_pdk --osdi, python3, the ngspice floor, sim/models/check_sources.sh
# and the NGSPICE_BIN / NGSPICE_SHA / DESIGN_NETLIST_SHA / EM_SHA hashes. That
# is all run_matching_study.sh and run_dc_reference_study.sh ever carried:
# neither renders a deck from the cap models nor holds a declaration, so the
# cap-model and declaration checks stay scoped to the three-argument callers.
# Any other argument count is refused, so a two-argument call cannot silently
# skip the declaration check.
#
# The caller must have set SCRIPT_DIR (its own experiment directory) and runs
# under `set -euo pipefail`, as the sourcing runners do. On success the caller
# sees exactly the state its own copy used to leave behind: sim/env.sh sourced
# (SIM_DIR, REPO_ROOT, the sim_* helpers and, via sim_require_pdk, the PDK /
# ngspice resolution and identity results), the selected NGSPICE_BIN and the
# record-prose hashes NGSPICE_SHA / DESIGN_NETLIST_SHA / EM_SHA, plus
# CAP_LIB / CAP_MOD / CAP_LIB_SHA / CAP_MOD_SHA / DECL_SHA with three
# arguments. Every failure prints "<script-name>: <what failed>" on stderr and
# exits 3, before sim_record_paths is ever called, so a refused run reserves
# no record.
#
# This file runs at source time, not inside a function: sim/env.sh declares
# its shared state at top level, and a function scope would make those
# declarations local to the call and silently drop them (SIM_SCRIPT_NAME,
# SIM_PDK_PROVENANCE_JSON, ...) on return.
#
# This file is sourced, not executed, so it has no shebang; the directive
# below tells shellcheck which dialect to assume.
# shellcheck shell=bash

_sp_name="${1:?study_prelude: <script-name> is required}"
if (( $# != 1 && $# != 3 )); then
  echo "${_sp_name}: study_prelude.sh needs 1 or 3 arguments (<script-name> [<study-module> <declaration-file>]), got ${#}." >&2
  exit 3
fi
if (( $# == 3 )); then
  _sp_module="$2"
  _sp_decl="$3"
fi

if [[ -n "${MATCH_NGSPICE:-}" ]]; then
  if [[ ! -x "${MATCH_NGSPICE}" ]]; then
    echo "${_sp_name}: MATCH_NGSPICE=${MATCH_NGSPICE} is not executable." >&2
    exit 3
  fi
  PATH="$(cd "$(dirname "${MATCH_NGSPICE}")" && pwd):${PATH}"
  export PATH
fi

SIM_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"
# shellcheck source-path=SCRIPTDIR
# shellcheck source=../env.sh
source "${SIM_DIR}/env.sh"

sim_require_pdk "${_sp_name}" --osdi
command -v python3 >/dev/null 2>&1 || { echo "${_sp_name}: python3 not on PATH." >&2; exit 3; }
NGSPICE_MAJOR="$(printf '%s\n' "${NGSPICE_VERSION}" | sed -n 's/.*ngspice-\([0-9][0-9]*\).*/\1/p')"
if [[ -z "${NGSPICE_MAJOR}" ]] || (( NGSPICE_MAJOR < 46 )); then
  echo "${_sp_name}: need ngspice >= 46 (found '${NGSPICE_VERSION}'); set MATCH_NGSPICE." >&2
  exit 3
fi
if (( $# == 3 )); then
  CAP_LIB="${SG13G2_NGSPICE_MODELS}/cornerCAP.lib"
  CAP_MOD="${SG13G2_NGSPICE_MODELS}/capacitors_mod.lib"
  [[ -f "${CAP_LIB}" && -f "${CAP_MOD}" ]] || { echo "${_sp_name}: ${CAP_LIB} / capacitors_mod.lib missing." >&2; exit 3; }
fi
"${SIM_DIR}/models/check_sources.sh" || { echo "${_sp_name}: sim/models hash check failed." >&2; exit 3; }
if (( $# == 3 )); then
  # The declaration must match the code, or the run is not the declared study.
  python3 -I "${SCRIPT_DIR}/${_sp_module}" declare | cmp -s - "${SCRIPT_DIR}/${_sp_decl}" \
    || { echo "${_sp_name}: ${_sp_decl} is stale vs ${_sp_module} declare." >&2; exit 3; }
fi

NGSPICE_BIN="$(command -v ngspice)"
# shellcheck disable=SC2034  # consumed by the sourcing runner's record prose
NGSPICE_SHA="$(sha256sum "${NGSPICE_BIN}" | awk '{print $1}')"
# shellcheck disable=SC2034  # consumed by the sourcing runner's record prose
DESIGN_NETLIST_SHA="$(sha256sum "${REPO_ROOT}/design/netlist/lna.spice" | awk '{print $1}')"
# shellcheck disable=SC2034  # consumed by the sourcing runner's record prose
EM_SHA="$(sha256sum "${SIM_DIR}/models/sg13g2_inductor_em.spice" | awk '{print $1}')"
if (( $# == 3 )); then
  # shellcheck disable=SC2034  # consumed by the sourcing runner's record prose
  CAP_LIB_SHA="$(sha256sum "${CAP_LIB}" | awk '{print $1}')"
  # shellcheck disable=SC2034  # consumed by the sourcing runner's record prose
  CAP_MOD_SHA="$(sha256sum "${CAP_MOD}" | awk '{print $1}')"
  # shellcheck disable=SC2034  # consumed by the sourcing runner's record prose
  DECL_SHA="$(sha256sum "${SCRIPT_DIR}/${_sp_decl}" | awk '{print $1}')"
fi

unset _sp_name _sp_module _sp_decl
