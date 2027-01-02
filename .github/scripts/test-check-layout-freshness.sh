#!/usr/bin/env bash
# Self-test for check-layout-freshness: prove the gate can fail.
# Each case works on a throwaway copy of the layout inputs.
#   1. matching tree                      -> passes
#   2. mutated provenance gds_sha256      -> FAILS
#   3. netlist with an extra device       -> FAILS
#   4. mutated committed LVS reference    -> FAILS
#   5. mutated drc_report content_hash    -> FAILS
#   6. mutated lvs_full_report content_hash -> FAILS
#   7. missing content_hash field         -> FAILS
#   9. lvs_inputs.json (issue #130): missing, malformed, and independent
#      mutation of each reference / request / report -> FAIL, naming it
#   8. extract_report / lvs_report (scoped LVS): mutated hash, missing
#      report, missing provenance.input, wrong role, malformed hash -> FAIL
#   9. native DRC pair (issue #185): absent passes; one-sided, mutated
#      report/GDS/deck/pdk/status bindings, or an executable below its
#      recorded minimum -> FAIL, naming the relationship
#      (issue #386 adds: non-dict provenance and null / object-less
#      deck/pdk bindings -> FAIL with a message, not a traceback;
#      issue #649 adds: a non-layout role, a malformed content_hash and
#      both at once on the native report -> FAIL, the gate naming every
#      finding where the recorder stops at the first)
#  10. inductance_report.json (issue #400): mutated realization geometry,
#      stale drawn_lowfreq_H, missing / malformed report, missing or extra
#      inductor -> FAIL, naming inductance_report.json
#  11. extract_report.json connectivity (issue #424): restored historical
#      split, unexpected merge, missing expected merge, missing / malformed
#      fields, malformed merge entry -> FAIL, naming the report, the field
#      and the offending or missing group or split; reordered merge rows
#      still pass
#  12. ERC supply evidence (issue #35): missing ERC report or spec, spec
#      edited after the run (provenance.spec hash), wrong file/spec paths,
#      a not-clean committed verdict, wrong declared supplies, or a
#      missing, duplicate or misidentified contact control -> FAIL, naming the file
#  13. the curated deck reports' input pin (issue #651), decided by the pair
#      module's role_is_layout / content_hash_problem: a wrong role and
#      another GDS pinned at once -> FAIL naming both; GDS missing -> only
#      the digest comparison skipped; and an object-replacement proof that
#      step 3 decides by the shared predicates (as for the recorder, #649)
set -u
HERE="$(cd "$(dirname "$0")" && pwd)"
CHECKER="$HERE/check-layout-freshness"
SRC="$(cd "$HERE/../.." && pwd)"
[ -x "$CHECKER" ] || { echo "FAIL: $CHECKER not executable" >&2; exit 1; }
while [ $# -gt 0 ]; do
  case "$1" in --root) SRC="$2"; shift 2 ;; *) echo "usage: $0 [--root DIR]" >&2; exit 2 ;; esac
done
scratch="$(mktemp -d)" || exit 1
trap 'rm -rf -- "${scratch:?}"' EXIT
# Exercise a symlink with a quote in its target even when TMPDIR is plain.
target='real"dir/fixtures'
mkdir -p "$scratch/$target" || exit 1
ln -s "$target" "$scratch/link" || exit 1
TMP="$(cd -- "$scratch/link" && pwd -P)" || exit 1
pass=0; fail=0
C=layout/lna_core

_init_base() {
  local d="$TMP/_base"
  mkdir -p "$d/$C" "$d/design/netlist"
  cp "$SRC/layout/lvs_reference.py" "$d/layout/"
  cp "$SRC/$C"/{lna_core.gds,lna_core.provenance.json,lna_core.lvs_reference.spice,realization.json,drc_report.json,lvs_full_report.json,extract_report.json,lvs_report.json,lna_core.extracted.spice,inductance_report.json,erc_spec.json,erc_report.json,erc_control.json} "$d/$C/"
  cp "$SRC/design/netlist/lna.spice" "$d/design/netlist/"
  cp "$SRC/$C"/{lvs_request.json,lvs_full_request.json} "$d/$C/"
  cp "$SRC/layout/lvs_identity.py" "$d/layout/"
  # fixture sidecar: what run_flow.sh would record after each klt lvs run
  # (the committed tree's own sidecar is produced only by a real local run)
  python3 -I "$d/layout/lvs_identity.py" "$d/$C" lvs_request.json lvs_report.json >/dev/null
  python3 -I "$d/layout/lvs_identity.py" "$d/$C" lvs_full_request.json lvs_full_report.json >/dev/null
}
_init_base
mk() { # mk <name>: repo-shaped copy of the inputs
  rm -rf "${TMP:?}/$1"
  cp -a "$TMP/_base" "$TMP/$1"
}
run() { # run <name> <expect 0|1> <label>
  if "$CHECKER" --root "$TMP/$1" >"$TMP/$1.out" 2>&1; then got=0; else got=1; fi
  if [ "$got" -eq "$2" ]; then echo "PASS: $3"; pass=$((pass+1))
  else echo "FAIL: $3 (exit-class $got, wanted $2)"; fail=$((fail+1)); fi
}
sub() { sed -i "$1" "$2"; }

mk ok; run ok 0 "matching tree"
mk prov; sub 's/\("gds_sha256": "\)./\10/' "$TMP/prov/$C/lna_core.provenance.json"
if cmp -s "$TMP/prov/$C/lna_core.provenance.json" "$SRC/$C/lna_core.provenance.json"; then
  sub 's/\("gds_sha256": "\)./\11/' "$TMP/prov/$C/lna_core.provenance.json"
fi
run prov 1 "mutated provenance gds_sha256"
mk net; sub '/^\*\*\.ends/i XQ99 a b c vss npn13G2 Nx=2' "$TMP/net/design/netlist/lna.spice"
run net 1 "netlist with an extra device"
mk ref; echo "* tampered" >> "$TMP/ref/$C/lna_core.lvs_reference.spice"
run ref 1 "mutated committed reference"
for r in drc_report lvs_full_report; do
  mk $r; python3 -I - "$TMP/$r/$C/$r.json" <<'PY'
import json, sys
p = sys.argv[1]; d = json.load(open(p))
d["provenance"]["input"]["content_hash"] = "sha256:" + "0" * 64
json.dump(d, open(p, "w"))
PY
  run $r 1 "mutated $r content_hash"
done
mk nofield; python3 -I - "$TMP/nofield/$C/drc_report.json" <<'PY'
import json, sys
p = sys.argv[1]; d = json.load(open(p))
del d["provenance"]["input"]["content_hash"]
json.dump(d, open(p, "w"))
PY
run nofield 1 "missing content_hash field"

mut() { python3 -I - "$TMP/$1/$C/$2.json" "$3" <<'PY'
import json, sys
p, how = sys.argv[1], sys.argv[2]; d = json.load(open(p))
i = d["provenance"]["input"]
if how == "hash": i["content_hash"] = "sha256:" + "0" * 64
elif how == "malformed": i["content_hash"] = "deadbeef"
elif how == "role": i["role"] = "netlist"
elif how == "noinput": del d["provenance"]["input"]
json.dump(d, open(p, "w"))
PY
}
for r in extract_report lvs_report; do
  mk $r-hash; mut $r-hash $r hash
  run $r-hash 1 "mutated $r content_hash"
  for how in malformed role noinput; do
    mk $r-$how; mut $r-$how $r $how
    run $r-$how 1 "$r $how"
  done
  mk $r-missing; rm "$TMP/$r-missing/$C/$r.json"
  run $r-missing 1 "missing $r.json"
  # failure must name the offending report
  if grep -q -- "$r.json" "$TMP/$r-hash.out"; then
    echo "PASS: $r failure names report"; pass=$((pass+1))
  else echo "FAIL: $r failure does not name report"; fail=$((fail+1)); fi
done

# --- issue #130: LVS input identity ---
named() { # named <case> <substring>: failure output must contain it
  local out="$TMP/$1.out"
  [ -f "$out" ] || "$CHECKER" --root "$TMP/$1" >"$out" 2>&1 || true
  if grep -q -- "$2" "$out"; then
    echo "PASS: $1 failure names '$2'"; pass=$((pass+1))
  else echo "FAIL: $1 failure does not name '$2'"; fail=$((fail+1)); fi
}
not_named() { # not_named <case> <substring>: failure output must not contain it
  local out="$TMP/$1.out"
  [ -f "$out" ] || "$CHECKER" --root "$TMP/$1" >"$out" 2>&1 || true
  if grep -q -- "$2" "$out"; then
    echo "FAIL: $1 failure unexpectedly contains '$2'"; fail=$((fail+1))
  else echo "PASS: $1 failure omits '$2'"; pass=$((pass+1)); fi
}
mk id-nosidecar; rm "$TMP/id-nosidecar/$C/lvs_inputs.json"
run id-nosidecar 1 "missing lvs_inputs.json"; named id-nosidecar "lvs_inputs.json"
mk id-badjson; echo '{not json' > "$TMP/id-badjson/$C/lvs_inputs.json"
run id-badjson 1 "unparseable lvs_inputs.json"
mk id-schema; echo '{"schema":"x","reports":{}}' > "$TMP/id-schema/$C/lvs_inputs.json"
run id-schema 1 "wrong-schema lvs_inputs.json"
mk id-noentry; python3 -I - "$TMP/id-noentry/$C/lvs_inputs.json" <<'PY'
import json, sys
p = sys.argv[1]; d = json.load(open(p)); del d["reports"]["lvs_full_report.json"]
json.dump(d, open(p, "w"))
PY
run id-noentry 1 "missing full-LVS sidecar entry"
mk id-nofield; python3 -I - "$TMP/id-nofield/$C/lvs_inputs.json" <<'PY'
import json, sys
p = sys.argv[1]; d = json.load(open(p)); del d["reports"]["lvs_report.json"]["reference_sha256"]
json.dump(d, open(p, "w"))
PY
run id-nofield 1 "missing reference_sha256 field"
# independent mutations (each leaves the GDS hash and every other input alone)
mk id-ok2; run id-ok2 0 "sidecar-bearing tree"
mk id-ref-scoped   # scoped reference: also trips check 2, so assert the sidecar names it
echo "* tampered" >> "$TMP/id-ref-scoped/$C/lna_core.lvs_reference.spice"
run id-ref-scoped 1 "mutated scoped reference"; named id-ref-scoped "reference netlist"
mk id-ref-full; echo "* tampered" >> "$TMP/id-ref-full/design/netlist/lna.spice"
run id-ref-full 1 "mutated full-LVS reference netlist"
named id-ref-full "lvs_full_report.json\].*reference netlist"
mk id-req; python3 -I - "$TMP/id-req/$C/lvs_request.json" <<'PY'
import json, sys
p = sys.argv[1]; d = json.load(open(p)); d["options"]["combine_devices"] = False
json.dump(d, open(p, "w"), indent=2)
PY
run id-req 1 "mutated scoped request"; named id-req "lvs_report.json\].*request lvs_request.json"
mk id-freq; python3 -I - "$TMP/id-freq/$C/lvs_full_request.json" <<'PY'
import json, sys
p = sys.argv[1]; d = json.load(open(p)); d["options"]["combine_devices"] = False
json.dump(d, open(p, "w"), indent=2)
PY
run id-freq 1 "mutated full request"; named id-freq "lvs_full_report.json\].*request lvs_full_request.json"
mk id-rep; echo " " >> "$TMP/id-rep/$C/lvs_report.json"
run id-rep 1 "mutated scoped report bytes"; named id-rep "lvs_report.json\].*report lvs_report.json"
mk id-frep; echo " " >> "$TMP/id-frep/$C/lvs_full_report.json"
run id-frep 1 "mutated full report bytes"; named id-frep "lvs_full_report.json\].*report lvs_full_report.json"
mk id-repath; python3 -I - "$TMP/id-repath/$C/lvs_full_request.json" <<'PY'
import json, sys
p = sys.argv[1]; d = json.load(open(p)); d["reference"]["netlist"] = "lna_core.lvs_reference.spice"
json.dump(d, open(p, "w"), indent=2)
PY
run id-repath 1 "request repointed at another reference"

# --- issue #176: extraction output vs netlist_sha256 ---
exmut() { # exmut <case> <python statement on d> [arguments ...]
  python3 -I - "$TMP/$1/$C/extract_report.json" "${@:2}" <<'PY'
import json, sys
p = sys.argv[1]; d = json.load(open(p)); exec(sys.argv[2])
json.dump(d, open(p, "w"))
PY
}
mk ex-ok; run ex-ok 0 "pristine extraction output"
mk ex-bytes; echo "* tampered" >> "$TMP/ex-bytes/$C/lna_core.extracted.spice"
run ex-bytes 1 "changed extraction output bytes"; named ex-bytes "extraction output .* != netlist_sha256"
mk ex-ws; sed -i '1s/$/ /' "$TMP/ex-ws/$C/lna_core.extracted.spice"
run ex-ws 1 "whitespace-only change to extraction output"
mk ex-del; rm "$TMP/ex-del/$C/lna_core.extracted.spice"
run ex-del 1 "deleted extraction output"; named ex-del "extraction output .* missing"
mk ex-nopath; exmut ex-nopath 'del d["netlist_path"]'
run ex-nopath 1 "missing netlist_path"; named ex-nopath "netlist_path missing or malformed"
mk ex-badpath; exmut ex-badpath 'd["netlist_path"] = 5'
run ex-badpath 1 "non-string netlist_path"
mk ex-nohash; exmut ex-nohash 'del d["netlist_sha256"]'
run ex-nohash 1 "missing netlist_sha256"; named ex-nohash "netlist_sha256 missing or malformed"
mk ex-badhash; exmut ex-badhash 'd["netlist_sha256"] = "sha256:" + d["netlist_sha256"]'
run ex-badhash 1 "malformed netlist_sha256"; named ex-badhash "netlist_sha256 missing or malformed"
mk ex-esc; cp "$TMP/ex-esc/$C/lna_core.extracted.spice" "$TMP/outside.spice"
exmut ex-esc 'd["netlist_path"] = "../../../outside.spice"'
run ex-esc 1 "netlist_path escaping the repository"; named ex-esc "escapes the repository"
mk ex-abs; exmut ex-abs 'd["netlist_path"] = sys.argv[3]' "$TMP/outside.spice"
run ex-abs 1 "absolute netlist_path"; named ex-abs "absolute"
# a repo-local output in a subdirectory of the report dir resolves relative to it
mk ex-sub; mkdir "$TMP/ex-sub/$C/sub"; mv "$TMP/ex-sub/$C/lna_core.extracted.spice" "$TMP/ex-sub/$C/sub/"
exmut ex-sub 'd["netlist_path"] = "sub/lna_core.extracted.spice"'
run ex-sub 0 "output resolved relative to report directory"

# --- issue #424: extraction connectivity (split / merged net labels) ---
# The historical gsvo split row is the pre-assembly report's own, verbatim
# (label + net ids), as committed before the #228 assembly joined the nets.
mk con-split; exmut con-split 'd["split_net_labels"] = [{"label": "gsvo", "nets": [19, 29], "count": 2}]'
run con-split 1 "restored historical gsvo split"
named con-split "split_net_labels non-empty.*gsvo"
mk con-extra; exmut con-extra 'd["merged_net_labels"].append({"net": "b1|vb2", "labels": ["b1", "vb2"]})'
run con-extra 1 "unexpected merge group"
named con-extra "unexpected merge group.*b1|vb2"
mk con-miss; exmut con-miss 'd["merged_net_labels"] = [e for e in d["merged_net_labels"] if e["net"] != "e1|sub|vss"]'
run con-miss 1 "missing expected merge group"
named con-miss "missing expected merge group.*e1|sub|vss"
mk con-nosplit; exmut con-nosplit 'del d["split_net_labels"]'
run con-nosplit 1 "missing split_net_labels"
named con-nosplit "split_net_labels missing or malformed"
mk con-nomerge; exmut con-nomerge 'del d["merged_net_labels"]'
run con-nomerge 1 "missing merged_net_labels"
named con-nomerge "merged_net_labels missing or malformed"
mk con-badsplit; exmut con-badsplit 'd["split_net_labels"] = "none"'
run con-badsplit 1 "non-list split_net_labels"
mk con-badmerge; exmut con-badmerge 'd["merged_net_labels"] = ["e1|vss"]'
run con-badmerge 1 "string merge entry"
named con-badmerge "merged_net_labels entry malformed"
mk con-order; exmut con-order 'd["merged_net_labels"] = list(reversed(d["merged_net_labels"]))'
run con-order 0 "reordered merge rows"

# --- issue #185: native DRC report/sidecar pair ---
# Fixture pairs are built by the real recorder (layout/native_drc_identity.py)
# over a synthetic native report, in the throwaway copy only. No fabricated
# native report is ever committed to the tree (issue #201 owns the real run).
_init_base_native() {
  local d="$TMP/_base_native"
  cp -a "$TMP/_base" "$d"
  python3 -I - "$d/$C/lna_core.gds" "$d/$C/native_drc_report.json" <<'PY'
import hashlib, json, sys
gds_sha = hashlib.sha256(open(sys.argv[1], "rb").read()).hexdigest()
rep = {
  "schema_version": 2, "file": "lna_core.gds", "deck": "ihp-sg13g2-native",
  "dbu_um": 0.001, "status": "violations", "violation_count": 1,
  "rule_counts": {"m1.width.1": 1}, "metrics": {"drc__error__count": 1},
  "violations": [{"rule": "m1.width.1"}],
  "coverage": {"schema_version": 1, "known": True},
  "provenance": {
    "klt_version": "0.7.0", "klayout_version": "0.30.30",
    "pdk": {"name": "ihp-sg13g2", "version": "0.3.0"},
    "deck": {"name": "ihp-sg13g2-native",
             "content_hash": "sha256:" + "d" * 64, "released": True},
    "input": {"role": "layout", "content_hash": "sha256:" + gds_sha},
  },
}
json.dump(rep, open(sys.argv[2], "w"), indent=2)
PY
  python3 -I "$SRC/layout/native_drc_identity.py" record "$d/$C" \
    native_drc_report.json --gds "$d/$C/lna_core.gds" \
    --klayout-exe klayout --klayout-exe-resolved /usr/local/bin/klayout \
    --klayout-exe-version "KLayout 0.30.30 (2026-01-01) deadbee" \
    --min-klayout-version 0.29.0 --pdk ihp-sg13g2 \
    --klt-version-json '{"schema_version":1,"version":"0.7.0","is_release":true}' \
    --argv '["klt","drc","--engine","klayout","--pdk","ihp-sg13g2"]' >/dev/null
}
_init_base_native
mknative() { # mknative <name>: consistent native pair on top of a fresh copy
  rm -rf "${TMP:?}/$1"
  cp -a "$TMP/_base_native" "$TMP/$1"
}
natmut() { # natmut <case> <python statement on d (the sidecar doc)>
  python3 -I - "$TMP/$1/$C/native_drc_inputs.json" "$2" <<'PY'
import json, sys
p, stmt = sys.argv[1], sys.argv[2]
d = json.load(open(p)); exec(stmt)
json.dump(d, open(p, "w"), indent=2)
PY
}
mk nat-absent; run nat-absent 0 "absent native pair passes"
mknative nat-ok; run nat-ok 0 "consistent native pair"
mknative nat-reponly; rm "$TMP/nat-reponly/$C/native_drc_inputs.json"
run nat-reponly 1 "native report without sidecar"
named nat-reponly "native_drc_inputs.json missing"
mknative nat-sideonly; rm "$TMP/nat-sideonly/$C/native_drc_report.json"
run nat-sideonly 1 "native sidecar without report"
named nat-sideonly "native_drc_report.json missing"
mknative nat-repbytes; echo " " >> "$TMP/nat-repbytes/$C/native_drc_report.json"
run nat-repbytes 1 "mutated native report bytes"
named nat-repbytes "report changed since this native run"
mknative nat-sidesha; natmut nat-sidesha \
  'd["report_sha256"] = "0" * 64'
run nat-sidesha 1 "mutated recorded report digest"
named nat-sidesha "report changed since this native run"
mknative nat-gdssha; natmut nat-gdssha 'd["gds_sha256"] = "0" * 64'
run nat-gdssha 1 "mutated recorded GDS digest"
named nat-gdssha "GDS changed since this native run"
mknative nat-gdsbytes; echo " " >> "$TMP/nat-gdsbytes/$C/lna_core.gds"
run nat-gdsbytes 1 "mutated GDS bytes"
named nat-gdsbytes "GDS changed since this native run"
mknative nat-deck; natmut nat-deck 'd["deck_binding"] = {"name": "other"}'
run nat-deck 1 "mutated deck binding"
named nat-deck "deck_binding differs"
mknative nat-pdk; natmut nat-pdk 'd["pdk_binding"] = {"name": "other-pdk"}'
run nat-pdk 1 "mutated pdk binding"
named nat-pdk "pdk_binding differs"
mknative nat-status; natmut nat-status 'd["status"] = "clean"'
run nat-status 1 "sidecar status != report status"
named nat-status "status 'clean' != report status 'violations'"
mknative nat-repstatus; python3 -I - "$TMP/nat-repstatus/$C/native_drc_report.json" <<'PY'
import json, sys
p = sys.argv[1]; d = json.load(open(p)); d["status"] = "bananas"
json.dump(d, open(p, "w"), indent=2)
PY
run nat-repstatus 1 "report status outside the completed set"
named nat-repstatus "want one of"
mknative nat-repinput; python3 -I - "$TMP/nat-repinput/$C/native_drc_report.json" <<'PY'
import json, sys
p = sys.argv[1]; d = json.load(open(p))
d["provenance"]["input"]["content_hash"] = "sha256:" + "0" * 64
json.dump(d, open(p, "w"), indent=2)
PY
run nat-repinput 1 "native report repinned at other bytes"
named nat-repinput "provenance.input.content_hash"
mknative nat-oldexe; natmut nat-oldexe 'd["klayout_exe_version"] = "KLayout 0.28.16 (2023-12-30) old"'
run nat-oldexe 1 "executable below its recorded minimum"
named nat-oldexe "below min_klayout_version"
mknative nat-badmin; natmut nat-badmin 'd["min_klayout_version"] = "banana"'
run nat-badmin 1 "unparseable recorded minimum"
named nat-badmin "min_klayout_version 'banana' unparseable"
mknative nat-badschema; natmut nat-badschema 'd["schema"] = "x"'
run nat-badschema 1 "wrong-schema native sidecar"
mknative nat-noklt; natmut nat-noklt 'del d["klt"]'
run nat-noklt 1 "native sidecar without klt identity"
named nat-noklt "klt identity"
mknative nat-noargv; natmut nat-noargv 'del d["argv"]'
run nat-noargv 1 "native sidecar without argv"
named nat-noargv "argv"
mknative nat-nodeck; natmut nat-nodeck 'del d["deck_binding"]'
run nat-nodeck 1 "native sidecar without deck binding"
named nat-nodeck "missing deck_binding"

# --- issue #386: non-dict provenance, and null deck/pdk bindings ---
# Report mutations resync the sidecar's recorded digest, so the provenance
# defect under test is the pair's only fault (mirrors natmut, on the report).
natrep() { # natrep <case> <python statement on d (the native report)>
  python3 -I - "$TMP/$1/$C/native_drc_report.json" \
    "$TMP/$1/$C/native_drc_inputs.json" "$2" <<'PY'
import hashlib, json, sys
rp, sp, stmt = sys.argv[1], sys.argv[2], sys.argv[3]
d = json.load(open(rp)); exec(stmt)
json.dump(d, open(rp, "w"), indent=2)
s = json.load(open(sp))
s["report_sha256"] = hashlib.sha256(open(rp, "rb").read()).hexdigest()
json.dump(s, open(sp, "w"), indent=2)
PY
}
mknative nat-provstr; natrep nat-provstr 'd["provenance"] = "x"'
run nat-provstr 1 "non-dict provenance (string)"
named nat-provstr "missing provenance.input"
mknative nat-provlist; natrep nat-provlist 'd["provenance"] = [1]'
run nat-provlist 1 "non-dict provenance (list)"
named nat-provlist "missing provenance.input"
mknative nat-provnum; natrep nat-provnum 'd["provenance"] = 7'
run nat-provnum 1 "non-dict provenance (number)"
named nat-provnum "missing provenance.input"
mknative nat-provnull; natrep nat-provnull 'd["provenance"] = None'
run nat-provnull 1 "null provenance"
named nat-provnull "missing provenance.input"
mknative nat-nullboth; natmut nat-nullboth \
  'd["deck_binding"] = None; d["pdk_binding"] = None'
run nat-nullboth 1 "null deck and pdk bindings"
named nat-nullboth "deck_binding missing or malformed"
mknative nat-nulldeck; natmut nat-nulldeck 'd["deck_binding"] = None'
run nat-nulldeck 1 "null deck binding only"
named nat-nulldeck "deck_binding missing or malformed"
mknative nat-nodeckobj; natrep nat-nodeckobj 'del d["provenance"]["deck"]'
run nat-nodeckobj 1 "report without a deck object"
named nat-nodeckobj "report provenance has no deck object"
mknative nat-nopdkobj; natrep nat-nopdkobj 'del d["provenance"]["pdk"]'
run nat-nopdkobj 1 "report without a pdk object"
named nat-nopdkobj "no pdk object (--pdk must be given)"

# --- issue #649: the native report's role / content_hash pin. The recorder
# stops at the first defect when it binds a report; the gate keeps naming
# every finding, so a report with both is reported with both.
mknative nat-reprole; natrep nat-reprole \
  'd["provenance"]["input"]["role"] = "netlist"'
run nat-reprole 1 "native report with a non-layout input role"
named nat-reprole "native_drc_report.json: provenance.input.role is 'netlist', want 'layout'"
named nat-reprole "FAILED (1 problem(s))"
not_named nat-reprole "committed GDS"
mknative nat-rephash; natrep nat-rephash \
  'd["provenance"]["input"]["content_hash"] = "deadbeef"'
run nat-rephash 1 "native report with a malformed input content_hash"
named nat-rephash "native_drc_report.json: provenance.input.content_hash missing or malformed ('deadbeef')"
named nat-rephash "FAILED (1 problem(s))"
not_named nat-rephash "committed GDS"
mknative nat-reprolehash; natrep nat-reprolehash \
  'd["provenance"]["input"]["role"] = "netlist"; d["provenance"]["input"]["content_hash"] = "sha256:" + "0" * 64'
run nat-reprolehash 1 "native report with a wrong role and another GDS pinned"
named nat-reprolehash "native_drc_report.json: provenance.input.role is 'netlist', want 'layout'"
named nat-reprolehash "native_drc_report.json: provenance.input.content_hash sha256:0000000000000000000000000000000000000000000000000000000000000000 != sha256:"
named nat-reprolehash "FAILED (2 problem(s))"

# --- issue #400: inductance report vs realization geometry ---
indmut() { # indmut <case> <python statement on d (the report)>
  python3 -I - "$TMP/$1/$C/inductance_report.json" "$2" <<'PY'
import json, sys
p, stmt = sys.argv[1], sys.argv[2]
d = json.load(open(p)); exec(stmt)
json.dump(d, open(p, "w"), indent=2)
PY
}
mk ind-geom; python3 -I - "$TMP/ind-geom/$C/realization.json" <<'PY'
import json, sys
p = sys.argv[1]; d = json.load(open(p))
d["in_scope"]["Lb"]["params"]["d"] = "99.5u"
json.dump(d, open(p, "w"), indent=2)
PY
run ind-geom 1 "inductor geometry changed, report not regenerated"
named ind-geom "inductance_report.json"
mk ind-stale; indmut ind-stale 'd["inductors"]["Lb"]["drawn_lowfreq_H"] *= 1.01'
run ind-stale 1 "stale drawn_lowfreq_H"
named ind-stale "drawn_lowfreq_H"
mk ind-missing; rm "$TMP/ind-missing/$C/inductance_report.json"
run ind-missing 1 "missing inductance_report.json"
named ind-missing "inductance_report.json"
mk ind-badjson; echo '{not json' > "$TMP/ind-badjson/$C/inductance_report.json"
run ind-badjson 1 "unparseable inductance_report.json"
mk ind-noobj; echo '{"inductors": 3}' > "$TMP/ind-noobj/$C/inductance_report.json"
run ind-noobj 1 "report without inductors object"
mk ind-dropped; indmut ind-dropped 'del d["inductors"]["Lb"]'
run ind-dropped 1 "inductor missing from report"
named ind-dropped "inductance_report.json"
mk ind-extra; indmut ind-extra 'd["inductors"]["Lx"] = d["inductors"]["Lb"]'
run ind-extra 1 "extra inductor in report"
mk ind-nogeo; indmut ind-nogeo 'del d["inductors"]["Lb"]["geometry_um"]'
run ind-nogeo 1 "inductor row without geometry_um"
mk ind-nonnum; indmut ind-nonnum 'd["inductors"]["Lb"]["drawn_lowfreq_H"] = "x"'
run ind-nonnum 1 "non-numeric drawn_lowfreq_H"
mk ind-nlH; indmut ind-nlH 'd["inductors"]["Lb"]["netlist_H"] *= 2'
run ind-nlH 1 "doubled netlist_H"
named ind-nlH "netlist_H"
mk ind-ratio; indmut ind-ratio 'd["inductors"]["Lb"]["drawn_over_netlist"] = 999.0'
run ind-ratio 1 "drawn_over_netlist = 999.0"
named ind-ratio "drawn_over_netlist"
# netlist inductor value edited, report not regenerated (issue #403)
mk ind-nledit; sub 's/^\(Lb [^ ]* [^ ]* \)[^ ]*/\1 5.5n/' "$TMP/ind-nledit/design/netlist/lna.spice"
run ind-nledit 1 "netlist inductor edit without regeneration"
named ind-nledit "inductance_report.json"

# --- 12. ERC supply evidence (issue #35) --------------------------------
ercmut() { # ercmut <fixture> <expr> [report|control]
  python3 -I - "$TMP/$1/$C/erc_${3:-report}.json" "$2" <<'PY'
import json, sys
p = sys.argv[1]; d = json.load(open(p)); exec(sys.argv[2])
json.dump(d, open(p, "w"), indent=2)
PY
}
mk erc-ok; run erc-ok 0 "matching tree (erc evidence present)"
mk erc-missing; rm "$TMP/erc-missing/$C/erc_report.json"
run erc-missing 1 "missing erc_report.json"
named erc-missing "erc_report.json"
mk erc-nospec; rm "$TMP/erc-nospec/$C/erc_spec.json"
run erc-nospec 1 "missing erc_spec.json"
named erc-nospec "erc_spec.json"
mk erc-specedited; ercmut erc-specedited 'd["provenance"]["spec"]["content_hash"] = "sha256:" + "0" * 64'
run erc-specedited 1 "spec edited after the erc run"
named erc-specedited "erc_report.json"
mk erc-badpath; ercmut erc-badpath 'd["file"] = {"path": "lna_core.gds", "scope": "repo"}'
run erc-badpath 1 "erc envelope with non-repo-relative file path"
mk erc-dirty; ercmut erc-dirty 'd["erc_status"] = "violations"'
run erc-dirty 1 "committed erc run not clean"
named erc-dirty "erc_status"
mk erc-specnets; python3 -I - "$TMP/erc-specnets/$C/erc_spec.json" <<'PY'
import json, sys
p = sys.argv[1]; d = json.load(open(p)); d["nets"][0]["name"] = "VDD"
json.dump(d, open(p, "w"), indent=2)
PY
run erc-specnets 1 "spec supply names do not match the netlist ports"
named erc-specnets "erc_spec.json"
mk erc-noties; python3 -I - "$TMP/erc-noties/$C/erc_spec.json" <<'PY'
import json, sys
p = sys.argv[1]; d = json.load(open(p)); d["ties"] = []
json.dump(d, open(p, "w"), indent=2)
PY
run erc-noties 1 "spec without ties[]"
mk erc-ctrlmissing; rm "$TMP/erc-ctrlmissing/$C/erc_control.json"
run erc-ctrlmissing 1 "missing erc_control.json"
named erc-ctrlmissing "erc_control.json"
mk erc-ctrlpass; python3 -I - "$TMP/erc-ctrlpass/$C/erc_control.json" <<'PY'
import json, sys
p = sys.argv[1]; d = json.load(open(p)); d["rejected"] = False
json.dump(d, open(p, "w"), indent=2)
PY
run erc-ctrlpass 1 "control record that did not reject"
named erc-ctrlpass "rejected"
mk erc-ctrlok; python3 -I - "$TMP/erc-ctrlok/$C/erc_control.json" <<'PY'
import json, sys
p = sys.argv[1]; d = json.load(open(p)); d["controls"][0]["rejected"] = False
json.dump(d, open(p, "w"), indent=2)
PY
run erc-ctrlok 1 "one control stayed clean"
mk erc-duplicate; ercmut erc-duplicate 'd["controls"][1] = d["controls"][0]' control
run erc-duplicate 1 "duplicate substrate control in place of the well control"
named erc-duplicate "well_tie_severed"
mk erc-reordered; ercmut erc-reordered 'd["controls"].reverse()' control
run erc-reordered 0 "both contact controls in reverse record order"
for pair in 'rule erc.unconnected_net' 'tie substrate_vss' 'net vss'; do
  read -r field wrong <<< "$pair"
  name="erc-wrong-$field"
  mk "$name"
  ercmut "$name" "d['controls'][1]['verdict']['tie_findings'][0]['$field'] = '$wrong'" control
  run "$name" 1 "wrong $field in the well contact finding"
  named "$name" "well_tie_severed"
done
mk erc-oldbreak; ercmut erc-oldbreak 'd["controls"][0]["break_layer"] = "1/0"' control
run erc-oldbreak 1 "substrate control removed diffusion instead of contacts"

# Regeneration must reject unsafe paths before writing, even when rewriting
# the same bytes would leave the netlist digest unchanged.
mk regen-absolute
netlist="$TMP/regen-absolute/design/netlist/lna.spice"
python3 -I - "$TMP/regen-absolute/$C/realization.json" "$netlist" <<'PY'
import json, sys
from pathlib import Path
realization = Path(sys.argv[1])
data = json.loads(realization.read_bytes())
data["netlist"] = str(Path(sys.argv[2]).resolve())
realization.write_text(json.dumps(data))
PY
touch -t 200001010000 "$netlist" "$TMP/before-regen"
run regen-absolute 1 "absolute regeneration netlist"
named regen-absolute "realization.json.*absolute path"
if cmp -s "$netlist" "$TMP/_base/design/netlist/lna.spice" && [[ ! "$netlist" -nt "$TMP/before-regen" ]]; then
  echo "PASS: regeneration preserved netlist bytes and mtime"; pass=$((pass+1))
else
  echo "FAIL: regeneration rewrote the source netlist"; fail=$((fail+1))
fi

# A repository-relative netlist spelled through an intermediate directory
# (design/extra/../netlist/lna.spice) is valid: the generator opens it as spelled and
# records that spelling, so the staged copy must keep the traversed directories.
mk regen-dotdot
sub 's#"netlist": *"[^"]*"#"netlist": "design/extra/../netlist/lna.spice"#' "$TMP/regen-dotdot/$C/realization.json"
mkdir "$TMP/regen-dotdot/design/extra"  # only so the generator can open the spelling
python3 -I "$TMP/regen-dotdot/layout/lvs_reference.py" "$TMP/regen-dotdot/$C" >/dev/null
rmdir "$TMP/regen-dotdot/design/extra"
# Re-record the LVS identity of the regenerated reference.
python3 -I - "$TMP/regen-dotdot" "$C" <<'PY'
import hashlib, json, sys
from pathlib import Path
root, cell = Path(sys.argv[1]), Path(sys.argv[2])
assert json.loads((root / cell / "realization.json").read_text())["netlist"] == "design/extra/../netlist/lna.spice"
ident = root / cell / "lvs_inputs.json"
d = json.loads(ident.read_text())
ref = root / cell / f"{cell.name}.lvs_reference.spice"
d["reports"]["lvs_report.json"]["reference_sha256"] = hashlib.sha256(ref.read_bytes()).hexdigest()
ident.write_text(json.dumps(d, indent=2, sort_keys=True) + "\n")
PY
run regen-dotdot 0 "in-repository netlist spelled through an intermediate directory"
not_named regen-dotdot "cannot regenerate"

# The spelling may not climb out of the repository, even if it comes back in.
mk regen-climb
sub 's#"netlist": *"[^"]*"#"netlist": "../'"$(basename "$TMP")"'/regen-climb/design/netlist/lna.spice"#' "$TMP/regen-climb/$C/realization.json"
run regen-climb 1 "netlist spelling leaves the repository and returns"
named regen-climb "realization.json.*resolves outside"

mk regen-symlink
ln -sf "$TMP/_base/layout/lvs_reference.py" "$TMP/regen-symlink/layout/lvs_reference.py"
run regen-symlink 1 "regeneration script resolves outside the fixture repository"
named regen-symlink "lvs_reference.py.*resolves outside"

mk regen-top
sub 's/"top_cell": "lna_core"/"top_cell": "another_cell"/' "$TMP/regen-top/$C/realization.json"
run regen-top 1 "regeneration output names a different cell"
named regen-top "realization.json.*top_cell"

# --- issue #573: single-open audit, single-diagnostic corrupt JSON, non-dict JSON ---
if python3 -I - "$CHECKER" "$TMP/nat-ok" "$HERE" >/dev/null <<'PY'
import collections, os, sys
from pathlib import Path

checker = Path(sys.argv[1]).read_text()
start = checker.index("<<'PY'\n") + len("<<'PY'\n")
end = checker.rindex("\nPY")
body = checker[start:end]

target_root = Path(sys.argv[2]).resolve()
here = Path(sys.argv[3]).resolve()
counts = collections.Counter()

def hook(event, args):
    if event != "open":
        return
    path = args[0]
    if not isinstance(path, (str, bytes, os.PathLike)):
        return
    p = Path(os.fsdecode(path)).resolve()
    if p.is_relative_to(target_root):
        counts[p.relative_to(target_root)] += 1

sys.addaudithook(hook)
sys.argv = [sys.argv[1], str(target_root), "lna_core", str(here)]
exec(compile(body, sys.argv[1], "exec"), {"__name__": "__main__"})

if len(counts) < 20:
    print(f"expected >=20 opened repo files, observed {len(counts)}", file=sys.stderr)
    sys.exit(1)
dups = {str(k): v for k, v in sorted(counts.items()) if v > 1}
if dups:
    print(f"repo files opened more than once: {dups}", file=sys.stderr)
    sys.exit(1)
PY
then
  echo "PASS: single-open audit (every repo file opened at most once)"; pass=$((pass+1))
else
  echo "FAIL: single-open audit (redundant file opens detected)"; fail=$((fail+1))
fi

for f in extract_report.json erc_report.json erc_control.json; do
  case_name="corrupt-${f%.json}"
  mk "$case_name"
  echo '{not json' > "$TMP/$case_name/$C/$f"
  run "$case_name" 1 "corrupt $f"
  named "$case_name" "unreadable JSON"
  named "$case_name" "FAILED (1 problem(s))"
  not_named "$case_name" "missing"
done

for f in lna_core.provenance.json realization.json drc_report.json erc_report.json erc_control.json; do
  case_name="nondict-${f%.json}"
  mk "$case_name"
  echo '[]' > "$TMP/$case_name/$C/$f"
  run "$case_name" 1 "non-dict JSON in $f"
  named "$case_name" "expected a JSON object"
  not_named "$case_name" "Traceback"
  not_named "$case_name" "AttributeError"
done

mk nondict-drc-prov; python3 -I - "$TMP/nondict-drc-prov/$C/drc_report.json" <<'PY'
import json, sys
p = sys.argv[1]; d = json.load(open(p)); d["provenance"] = [1]
json.dump(d, open(p, "w"))
PY
run nondict-drc-prov 1 "non-dict provenance in drc_report.json"
named nondict-drc-prov "missing provenance.input"
not_named nondict-drc-prov "Traceback"

mk nondict-erc-prov; ercmut nondict-erc-prov 'd["provenance"] = [1]'
run nondict-erc-prov 1 "non-dict provenance in erc_report.json"
named nondict-erc-prov "missing provenance.spec"
not_named nondict-erc-prov "Traceback"

mk nondict-erc-committed; ercmut nondict-erc-committed 'd["committed_layout"] = [1]' control
run nondict-erc-committed 1 "non-dict committed_layout in erc_control.json"
named nondict-erc-committed "committed_layout.erc_status is not 'clean'"
not_named nondict-erc-committed "Traceback"

# --- 13. the curated deck reports' input pin (issue #651) -----------------
# Step 3 decides each curated report's role / content_hash pin by the pair
# module's role_is_layout and content_hash_problem (issue #649), the ones
# check_input_pin applies to the native report, and keeps the gate's
# every-finding wording: a report with both defects is named with both.
curmut() { # curmut <case> <report name> <python statement on d (the report)>
  python3 -I - "$TMP/$1/$C/$2" "$3" <<'PY'
import json, sys
p, stmt = sys.argv[1], sys.argv[2]
d = json.load(open(p)); exec(stmt)
json.dump(d, open(p, "w"))
PY
}
WRONG_ROLE='d["provenance"]["input"]["role"] = "netlist"'
OTHER_GDS='d["provenance"]["input"]["content_hash"] = "sha256:" + "0" * 64'
OTHER_PIN="provenance.input.content_hash sha256:0000000000000000000000000000000000000000000000000000000000000000 != sha256:"
for r in drc_report.json lvs_full_report.json extract_report.json lvs_report.json erc_report.json; do
  mk cur-both-$r; curmut cur-both-$r $r "$WRONG_ROLE; $OTHER_GDS"
  run cur-both-$r 1 "$r with a wrong role and another GDS pinned"
  named cur-both-$r "$r: provenance.input.role is 'netlist', want 'layout'"
  named cur-both-$r "$r: $OTHER_PIN"
done
# the LVS reports are also bound by their bytes (step 4); for the other
# three the two pin findings are the whole problem list
for r in drc_report.json extract_report.json erc_report.json; do
  named cur-both-$r "FAILED (2 problem(s))"
done

# GDS missing: only the digest comparison is skipped. A well-formed pin is
# accepted unchecked; the role and the malformed-hash findings still fire.
for how in ok other role malformed; do
  mk cur-nogds-$how; rm "$TMP/cur-nogds-$how/$C/lna_core.gds"
  case $how in
    other) curmut cur-nogds-$how drc_report.json "$OTHER_GDS" ;;
    role) curmut cur-nogds-$how drc_report.json "$WRONG_ROLE" ;;
    malformed) curmut cur-nogds-$how drc_report.json \
      'd["provenance"]["input"]["content_hash"] = "deadbeef"' ;;
  esac
  run cur-nogds-$how 1 "missing GDS ($how)"
  named cur-nogds-$how "lna_core.gds: missing"
done
not_named cur-nogds-ok "provenance.input"
not_named cur-nogds-other "provenance.input"
named cur-nogds-role "drc_report.json: provenance.input.role is 'netlist', want 'layout'"
not_named cur-nogds-role "committed GDS"
named cur-nogds-malformed "drc_report.json: provenance.input.content_hash missing or malformed ('deadbeef')"

# Step 3 decides by the shared predicates, not by a copy of them: the
# recorder's object-replacement proof (layout/tests/test_native_drc.py, issue
# #649) applied to the gate's curated loop. With the pair module's two
# predicates replaced by permissive stand-ins that record their calls, a tree
# whose drc, extract and ERC reports each carry a netlist role pinning other
# bytes passes, and both stand-ins saw every one of the five reports.
mk cur-predicates
for r in drc_report.json extract_report.json erc_report.json; do
  curmut cur-predicates $r "$WRONG_ROLE; $OTHER_GDS"
done
run cur-predicates 1 "drc, extract and ERC reports each with a wrong role and another GDS pinned"
named cur-predicates "FAILED (6 problem(s))"
if python3 -I - "$CHECKER" "$TMP/cur-predicates" "$HERE" >"$TMP/cur-predicates.proof" 2>&1 <<'PY'
import hashlib, importlib.util, json, sys
from pathlib import Path

checker, target_root, here = sys.argv[1], Path(sys.argv[2]).resolve(), Path(sys.argv[3]).resolve()
text = Path(checker).read_text()
body = text[text.index("<<'PY'\n") + len("<<'PY'\n"):text.rindex("\nPY")]

sys.dont_write_bytecode = True
spec = importlib.util.spec_from_file_location("native_drc_pair", here / "native_drc_pair.py")
pair = importlib.util.module_from_spec(spec)
sys.modules["native_drc_pair"] = pair
spec.loader.exec_module(pair)
calls = []
pair.role_is_layout = lambda inp: calls.append(("role", inp)) or True
pair.content_hash_problem = lambda ch, gds_sha: calls.append(("hash", ch, gds_sha)) or None

sys.argv = [checker, str(target_root), "lna_core", str(here)]
code = 0
try:
    exec(compile(body, checker, "exec"), {"__name__": "__main__"})
except SystemExit as e:
    code = e.code
if code not in (0, None):
    print(f"gate still refused the tree with permissive predicates (exit {code})", file=sys.stderr)
    sys.exit(1)
cd = target_root / "layout" / "lna_core"
gds_sha = hashlib.sha256((cd / "lna_core.gds").read_bytes()).hexdigest()
want = []
for name in ("drc_report.json", "lvs_full_report.json", "extract_report.json",
             "lvs_report.json", "erc_report.json"):
    inp = json.loads((cd / name).read_text())["provenance"]["input"]
    want += [("role", inp), ("hash", inp["content_hash"], gds_sha)]
if calls != want:
    print("predicate calls differ from the five reports' pins:",
          f"got  {calls!r}", f"want {want!r}", sep="\n  ", file=sys.stderr)
    sys.exit(1)
PY
then
  echo "PASS: curated-deck loop decides by the shared predicates (object replacement)"; pass=$((pass+1))
else
  echo "FAIL: curated-deck loop decides by the shared predicates (object replacement)"; fail=$((fail+1))
  sed 's/^/    /' "$TMP/cur-predicates.proof" >&2
fi

# --- issue #230: the PDK-runset LVS evidence (request + reference + report,
# bound by layout/lvs_identity.py). Built from the committed runset files over
# a stand-in runset file inside the throwaway copy: the committed request
# names the fleet's PDK install, which CI does not carry. Absent passes (no
# runset evidence); one-sided, stale, mutated, or a sidecar runset digest
# that disagrees with the report's own provenance.runset -> FAIL.
_init_base_runset() {
  local d="$TMP/_base_runset"
  rm -rf "$d"
  cp -a "$TMP/_base" "$d"
  cp "$SRC/layout/lvs_runset_reference.py" "$d/layout/"
  cp "$SRC/$C"/{lvs_runset_request.json,lvs_runset_report.json,lna_core.lvs_runset_reference.spice} "$d/$C/"
  # A versioned install has a second ihp-sg13g2 above the actual PDK root.
  local pdk_root="$d/kits/ihp-sg13g2/versions/v0.3.0"
  python3 -I - "$d/$C/lvs_runset_request.json" "$d/$C/lvs_runset_report.json" "$pdk_root" <<'PY'
import hashlib, json, sys
from pathlib import Path
req_p, rep_p, pdk_root = sys.argv[1:4]
req = json.load(open(req_p))
deck = Path(pdk_root) / "ihp-sg13g2" / "libs.tech/klayout/tech/lvs/sg13g2.lvs"
deck.parent.mkdir(parents=True)
deck.write_text("* stand-in for the PDK LVS runset\n")
deck = str(deck)
req["deck_file"] = deck
open(req_p, "w").write(json.dumps(req, indent=2) + "\n")
rep = json.load(open(rep_p))
digest = "sha256:" + hashlib.sha256(open(deck, "rb").read()).hexdigest()
rep["provenance"]["runset"]["content_hash"] = digest
rep["provenance"]["runset"]["deck_file"] = deck
rep["provenance"]["deck"]["content_hash"] = digest
open(rep_p, "w").write(json.dumps(rep, indent=2) + "\n")
PY
  python3 -I "$d/layout/lvs_identity.py" "$d/$C" lvs_runset_request.json lvs_runset_report.json >/dev/null
}
_init_base_runset
mkrs() { # mkrs <name>: consistent runset evidence on top of a fresh copy
  rm -rf "${TMP:?}/$1"
  cp -a "$TMP/_base_runset" "$TMP/$1"
}
rsmut() { # rsmut <case> <file> <python statement on d (the parsed document)>
  python3 -I - "$TMP/$1/$C/$2" "$3" <<'PY'
import json, sys
p, stmt = sys.argv[1], sys.argv[2]
d = json.load(open(p)); exec(stmt)
json.dump(d, open(p, "w"), indent=2)
PY
}
mk rs-absent; run rs-absent 0 "no runset LVS evidence in the tree passes"
mkrs rs-ok; run rs-ok 0 "consistent runset LVS evidence"
for f in lvs_runset_request.json lna_core.lvs_runset_reference.spice lvs_runset_report.json; do
  mkrs "rs-no-${f%%.*}"; rm "$TMP/rs-no-${f%%.*}/$C/$f"
  run "rs-no-${f%%.*}" 1 "runset evidence without $f"
  named "rs-no-${f%%.*}" "$f.*missing"
done
mkrs rs-sideonly; for f in lvs_runset_request.json lna_core.lvs_runset_reference.spice lvs_runset_report.json; do rm "$TMP/rs-sideonly/$C/$f"; done
run rs-sideonly 1 "runset sidecar entry without the runset files"
named rs-sideonly "one-sided"
mkrs rs-refstale; echo "* tampered" >> "$TMP/rs-refstale/$C/lna_core.lvs_runset_reference.spice"
run rs-refstale 1 "stale runset reference"
named rs-refstale "lna_core.lvs_runset_reference.spice.*stale"
mkrs rs-rep; echo " " >> "$TMP/rs-rep/$C/lvs_runset_report.json"
run rs-rep 1 "mutated runset report bytes"
named rs-rep "lvs_runset_report.json\].*report lvs_runset_report.json"
mkrs rs-req; echo " " >> "$TMP/rs-req/$C/lvs_runset_request.json"
run rs-req 1 "mutated runset request bytes"
named rs-req "lvs_runset_report.json\].*request lvs_runset_request.json"
mkrs rs-noentry
python3 -I - "$TMP/rs-noentry/$C/lvs_inputs.json" <<'PY'
import json, sys
p = sys.argv[1]; d = json.load(open(p)); del d["reports"]["lvs_runset_report.json"]
json.dump(d, open(p, "w"), indent=2)
PY
run rs-noentry 1 "runset evidence without its sidecar entry"
named rs-noentry "lvs_runset_report.json\].*missing or malformed entry"
mkrs rs-deckhash; rsmut rs-deckhash lvs_inputs.json 'd["reports"]["lvs_runset_report.json"]["deck_sha256"] = "0" * 64'
run rs-deckhash 1 "sidecar runset digest disagrees with the report"
named rs-deckhash "runset digest"
mkrs rs-deckpath; rsmut rs-deckpath lvs_inputs.json 'd["reports"]["lvs_runset_report.json"]["deck_file"] = "/elsewhere/sg13g2.lvs"'
run rs-deckpath 1 "sidecar runset path disagrees with the request"
named rs-deckpath "runset binding"
mkrs rs-nodeck; rsmut rs-nodeck lvs_inputs.json 'd["reports"]["lvs_runset_report.json"].pop("deck_sha256")'
run rs-nodeck 1 "runset sidecar entry without a runset digest"
named rs-nodeck "runset binding missing"
mkrs rs-rephash; rsmut rs-rephash lvs_runset_report.json 'd["provenance"]["runset"]["content_hash"] = "sha256:" + "1" * 64'
python3 -I "$TMP/rs-rephash/layout/lvs_identity.py" "$TMP/rs-rephash/$C" lvs_runset_request.json lvs_runset_report.json >/dev/null
run rs-rephash 1 "report's own runset digest re-recorded over a stand-in file"
named rs-rephash "runset digest"
mkrs rs-notrunset; rsmut rs-notrunset lvs_runset_report.json 'd["engine"] = "klayout"'
python3 -I "$TMP/rs-notrunset/layout/lvs_identity.py" "$TMP/rs-notrunset/$C" lvs_runset_request.json lvs_runset_report.json >/dev/null
run rs-notrunset 1 "a request naming a runset beside a curated-engine report"
named rs-notrunset "not a klayout-runset report"
# klt 0.10.10 spells a runset inside a PDK install as $PDK_ROOT/<relative>.
rstoken() { # rstoken <name> <token path>: report records it, sidecar re-recorded
  mkrs "$1"
  rsmut "$1" lvs_runset_report.json "d['provenance']['runset']['deck_file'] = '$2'"
  python3 -I "$TMP/$1/layout/lvs_identity.py" "$TMP/$1/$C" lvs_runset_request.json lvs_runset_report.json >/dev/null
}
rstoken rs-token '$PDK_ROOT/ihp-sg13g2/libs.tech/klayout/tech/lvs/sg13g2.lvs'
run rs-token 0 "runset token relative to the versioned PDK root"
rstoken rs-outer-root '$PDK_ROOT/ihp-sg13g2/versions/v0.3.0/ihp-sg13g2/libs.tech/klayout/tech/lvs/sg13g2.lvs'
run rs-outer-root 1 "runset token relative to an ancestor of the versioned PDK root"
named rs-outer-root "runset path"
rstoken rs-basename '$PDK_ROOT/sg13g2.lvs'
run rs-basename 1 "report naming only the runset basename under \$PDK_ROOT"
named rs-basename "runset path"
rstoken rs-subdir '$PDK_ROOT/libs.tech/klayout/tech/lvs/sg13g2.lvs'
run rs-subdir 1 "report omitting the PDK directory under \$PDK_ROOT"
named rs-subdir "runset path"
rstoken rs-tokenother '$PDK_ROOT/other/sg13g2.lvs'
run rs-tokenother 1 "report naming a different runset under \$PDK_ROOT"
named rs-tokenother "runset path"
rstoken rs-tokenbare '$PDK_ROOT/'
run rs-tokenbare 1 "report naming a bare \$PDK_ROOT/"
named rs-tokenbare "runset path"

# --- issue #230: the PDK-runset compare against the committed netlist
# (generated request + report, bound by layout/lvs_identity.py), layered on
# the runset evidence above. The request is a generated file, so a stale one
# (regeneration differs) fails like a stale reference; one-sided, mutated,
# unpinned-to-GDS, or a sidecar runset binding that disagrees -> FAIL.
_init_base_committed() {
  local d="$TMP/_base_committed"
  rm -rf "$d"
  cp -a "$TMP/_base_runset" "$d"
  cp "$SRC/layout/lvs_committed_request.py" "$d/layout/"
  cp "$SRC/$C"/{lvs_committed_request.json,lvs_committed_report.json} "$d/$C/"
  local deck="$d/kits/ihp-sg13g2/versions/v0.3.0/ihp-sg13g2/libs.tech/klayout/tech/lvs/sg13g2.lvs"
  python3 -I - "$d/$C/lvs_committed_request.json" "$d/$C/lvs_committed_report.json" "$deck" <<'PY'
import hashlib, json, sys
req_p, rep_p, deck = sys.argv[1:4]
digest = "sha256:" + hashlib.sha256(open(deck, "rb").read()).hexdigest()
req = json.load(open(req_p)); req["deck_file"] = deck
open(req_p, "w").write(json.dumps(req, indent=2) + "\n")
rep = json.load(open(rep_p))
rep["provenance"]["runset"]["content_hash"] = digest
rep["provenance"]["runset"]["deck_file"] = deck
rep["provenance"]["deck"]["content_hash"] = digest
open(rep_p, "w").write(json.dumps(rep, indent=2) + "\n")
PY
  python3 -I "$d/layout/lvs_committed_request.py" "$d/$C" --deck-file "$deck" >/dev/null
  python3 -I "$d/layout/lvs_identity.py" "$d/$C" lvs_committed_request.json lvs_committed_report.json >/dev/null
}
_init_base_committed
mkcm() { # mkcm <name>: consistent committed-netlist evidence on a fresh copy
  rm -rf "${TMP:?}/$1"
  cp -a "$TMP/_base_committed" "$TMP/$1"
}
mkcm cm-ok; run cm-ok 0 "consistent committed-netlist runset evidence"
mkcm cm-onlyreq; rm "$TMP/cm-onlyreq/$C/lvs_committed_report.json"
run cm-onlyreq 1 "committed-netlist request without its report"
named cm-onlyreq "one-sided"
mkcm cm-onlyrep; rm "$TMP/cm-onlyrep/$C/lvs_committed_request.json"
run cm-onlyrep 1 "committed-netlist report without its request"
named cm-onlyrep "one-sided"
mkcm cm-reqstale
rsmut cm-reqstale lvs_committed_request.json 'd["deck_vars"]["run_mode"] = "flat"'
run cm-reqstale 1 "committed-netlist request that regeneration does not reproduce"
named cm-reqstale "lvs_committed_request.json.*stale"
mkcm cm-binding; rsmut cm-binding lvs_committed_request.json 'd["reference"]["ideal_passives"][".TOP"]["Rle"] = {"drop": "short"}'
run cm-binding 1 "committed-netlist request with a binding realization.json does not derive"
named cm-binding "stale"
mkcm cm-rep; echo " " >> "$TMP/cm-rep/$C/lvs_committed_report.json"
run cm-rep 1 "mutated committed-netlist report bytes"
named cm-rep "lvs_committed_report.json\].*report lvs_committed_report.json"
mkcm cm-noentry
rsmut cm-noentry lvs_inputs.json 'del d["reports"]["lvs_committed_report.json"]'
run cm-noentry 1 "committed-netlist evidence without its sidecar entry"
named cm-noentry "lvs_committed_report.json\].*missing or malformed entry"
mkcm cm-deckhash; rsmut cm-deckhash lvs_inputs.json 'd["reports"]["lvs_committed_report.json"]["deck_sha256"] = "0" * 64'
run cm-deckhash 1 "sidecar runset digest disagrees with the committed-netlist report"
named cm-deckhash "runset digest"
mkcm cm-nodeck; rsmut cm-nodeck lvs_inputs.json 'd["reports"]["lvs_committed_report.json"].pop("deck_sha256")'
run cm-nodeck 1 "committed-netlist sidecar entry without a runset digest"
named cm-nodeck "runset binding missing"
mkcm cm-notrunset; rsmut cm-notrunset lvs_committed_report.json 'd["engine"] = "klayout"'
python3 -I "$TMP/cm-notrunset/layout/lvs_identity.py" "$TMP/cm-notrunset/$C" lvs_committed_request.json lvs_committed_report.json >/dev/null
run cm-notrunset 1 "a committed-netlist request naming a runset beside a curated-engine report"
named cm-notrunset "not a klayout-runset report"
mkcm cm-gds; rsmut cm-gds lvs_committed_report.json 'd["provenance"]["input"]["content_hash"] = "sha256:" + "1" * 64'
python3 -I "$TMP/cm-gds/layout/lvs_identity.py" "$TMP/cm-gds/$C" lvs_committed_request.json lvs_committed_report.json >/dev/null
run cm-gds 1 "committed-netlist report not pinned to the committed GDS"
named cm-gds "committed GDS"
mkcm cm-nodeckarg; rsmut cm-nodeckarg lvs_committed_request.json 'd.pop("deck_file")'
run cm-nodeckarg 1 "committed-netlist request naming no runset"
named cm-nodeckarg "deck_file missing"
# The runset trio without the committed pair still passes.
mkcm cm-absent; rm "$TMP/cm-absent/$C"/{lvs_committed_request.json,lvs_committed_report.json}
rsmut cm-absent lvs_inputs.json 'del d["reports"]["lvs_committed_report.json"]'
run cm-absent 0 "runset evidence without the committed-netlist compare passes"

echo "$pass passed, $fail failed"
[ "$fail" -eq 0 ]
