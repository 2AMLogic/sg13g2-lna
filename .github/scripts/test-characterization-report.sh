#!/usr/bin/env bash
# Self-test for characterization-report (issue #233) — a freshness check
# that cannot fail is no check at all. Mutations run in throwaway fixture
# trees. The single-open audit also runs the checker on the committed inputs.
#
# The fixture mirrors the real generator inputs: a manifest whose item-5
# citations point at synthesized `klt sim` report envelopes (each binding a
# netlist stub by the same provenance.input / netlist_closure shape the
# grader reads), a coverage index with one claim per record, and the
# manifest's item-8 citation pinning the generated report. No klt, ngspice,
# PDK, git or network is involved; nothing outside the fixture tree is
# written.
#
# Cases:
#   1. pristine all-pass fixture   -> --write emits envelope status pass;
#                                     check passes; --write is byte-identical
#   2. pristine nf-fail fixture    -> envelope status fail (the honest
#                                     verdict); check passes
#   3. hand-edited report          -> FAILS (stale)
#   4. hand-set envelope status    -> FAILS (status is never hand-set)
#   5. stale item-8 manifest pin   -> FAILS
#   6. superseded record cited     -> FAILS, --write refuses
#   7. uncovered row, no gap       -> FAILS, --write refuses
#   8. citation rows vs the bench  -> FAILS, --write refuses
#   9. item 8 uncited              -> note, check passes (unciting is legal)
#  10. committed and fixture trees -> one open per file, including shared inputs
#  11. malformed JSON shapes       -> FAIL diagnostic and exit 1

set -u

HERE="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(cd "$HERE/../.." && pwd)"

pass=0
fail=0

ok()  { echo "PASS: $1"; pass=$((pass + 1)); }
bad() { echo "FAIL: $1" >&2; fail=$((fail + 1)); }

run() { # run <mode> <tree> [extra args...] -> sets OUT, RC
  # mode "" means the default check mode: no flag is passed at all.
  local mode="$1" tree="$2" checker; shift 2
  checker="$tree/.github/scripts/characterization-report"
  if [ -n "$mode" ]; then
    OUT="$(cd "$tree" && env -i PATH=/usr/bin:/bin python3 -I "$checker" "$mode" "$@" 2>&1)"
  else
    OUT="$(cd "$tree" && env -i PATH=/usr/bin:/bin python3 -I "$checker" "$@" 2>&1)"
  fi
  RC=$?
}

# expect <name> <want-rc> <mode> <tree> [pattern ...]
expect() {
  local name="$1" want="$2" mode="$3" tree="$4"; shift 4
  run "$mode" "$tree"
  local good=1 pat
  [ "$RC" -eq "$want" ] || good=0
  for pat in "$@"; do
    printf '%s' "$OUT" | grep -q -- "$pat" || good=0
  done
  if [ "$good" -eq 1 ]; then ok "$name"; else
    bad "$name (rc=$RC, wanted $want; patterns: $*)"; printf '%s\n' "$OUT" | head -8 >&2
  fi
}

envelope_status() { # envelope_status <tree> -> prints the committed status
  python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["status"])' \
    "$1/signoff/characterization.envelope.json"
}

cite_item8() { # cite_item8 <tree>: pin evidence."8" to the generated report
  python3 -I - "$1" <<'PY'
import json, sys
root = sys.argv[1]
h = json.load(open(root + "/signoff/characterization.envelope.json"))["provenance"]["input"]["content_hash"]
p = root + "/signoff/manifest.json"
m = json.load(open(p))
m.setdefault("evidence", {})["8"] = {
    "file": "signoff/characterization.envelope.json", "content_hash": h}
with open(p, "w") as fh:
    json.dump(m, fh, indent=2, sort_keys=True)
    fh.write("\n")
PY
}

build_fixture() { # build_fixture <dest> <nf-status: pass|fail>
  env -i PATH=/usr/bin:/bin python3 -I - "$ROOT" "$1" "$2" <<'PY'
import hashlib, json, os, shutil, sys

root, dst, nf_status = sys.argv[1], sys.argv[2], sys.argv[3]
REC = "20260101-000000-abcdef0"

def write(rel, data):
    path = os.path.join(dst, rel)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as fh:
        fh.write(data)
    return "sha256:" + hashlib.sha256(data).hexdigest()

for d in (".github/scripts", "spec", "sim/lna-characterization"):
    os.makedirs(os.path.join(dst, d), exist_ok=True)
shutil.copy2(os.path.join(root, ".github/scripts/characterization-report"),
             os.path.join(dst, ".github/scripts/characterization-report"))
shutil.copy2(os.path.join(root, "spec/ratified-rows.json"),
             os.path.join(dst, "spec/ratified-rows.json"))
shutil.copy2(os.path.join(root, "sim/lna-characterization/reduce_spec_envelopes.py"),
             os.path.join(dst, "sim/lna-characterization/reduce_spec_envelopes.py"))

# Synthesize the bench: one netlist stub + one report envelope per stem,
# with the rollup fields the reducer reads and the provenance/netlist-
# closure binding the grader verifies.
import importlib.util
spec = importlib.util.spec_from_file_location(
    "reduce_spec_envelopes",
    os.path.join(dst, "sim/lna-characterization/reduce_spec_envelopes.py"))
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)

# Every simulated envelope also cites an include shared by all four netlists,
# under equivalent relative spellings to exercise input cache normalization.
shared_path = "sim/shared.inc"
shared_hash = write(shared_path, b"* shared fixture include\n")
shared_spellings = {
    "matched_op": shared_path,
    "matched_sp_band": "./" + shared_path,
    "matched_sp_stab": "sim/./shared.inc",
    "matched_noise": "sim/lna-characterization/../shared.inc",
}
op_closure_entry = None
citations = []
for stem in mod.STEMS:
    graded = [(m, r, e) for (m, r, e) in mod.GRADED[stem]]
    netlist_rel = "sim/lna-characterization/netlist-snapshots/%s/%s.spice" % (REC, stem)
    netlist_hash = write(netlist_rel, ("* %s synthesized netlist stub\n.end\n" % stem).encode())
    if stem == "matched_op":
        op_closure_entry = {"path": "./" + netlist_rel, "scope": "repo",
                            "sha256": netlist_hash}
    closure = [{"path": netlist_rel, "scope": "repo", "sha256": netlist_hash},
               {"path": shared_spellings[stem], "sha256": shared_hash}]
    if stem == "matched_noise":
        closure.append(op_closure_entry)
    meas, corner_meas = [], []
    for name, row, extreme in graded:
        status = nf_status if row == "nf" else "pass"
        value = {"s21_db_min": 18.7162981, "s11_db_worst": -11.11244,
                 "s22_db_worst": -14.965332, "mu_min": 1.00000037,
                 "s11_mag_max": 0.998995826, "s22_mag_max": 0.999999631,
                 "ic1": 0.00415097376, "pdc": 0.0097681213,
                 "nf290_db_worst": 4.37793746}[name]
        unit = {"s21_db_min": "dB", "s11_db_worst": "dB", "s22_db_worst": "dB",
                "nf290_db_worst": "dB", "ic1": "A", "pdc": "W"}.get(name)
        limits = {"gain": {"min": 15.0}, "s11": {"max": -10.0}, "s22": {"max": -10.0},
                  "mu": {"min": 1.0}, "negres": {"max": 1.0}, "ic1": {"max": 0.0045},
                  "power": {"max": 0.01}, "nf": {"max": 1.5}}[row]
        margin = 0.0 if status == "pass" else -2.87793746
        meas.append({"name": name, "spec_row": row, "status": status, "unit": unit,
                     "limits": limits, extreme: {"corner_id": "typ/1.800V/27C",
                                                 "value": value, "margin": margin},
                     "worst_case": {"corner_id": "typ/1.800V/27C",
                                    "value": value, "margin": margin}})
        corner_meas.append({"name": name, "value": value, "unit": unit,
                            "status": status, "margin": margin})
    report = {
        "schema_version": 3,
        "netlist": {"path": netlist_rel, "scope": "repo"},
        "status": "pass" if nf_status == "pass" or stem != "matched_noise" else "fail",
        "corner_count": 1, "passed": 1, "failed": 0, "errored": 0, "inconclusive": 0,
        "measurements": meas,
        "corners": [{"corner_id": "typ/1.800V/27C", "measurements": corner_meas,
                     "status": "pass"}],
        "environment": {"netlist_sha256": netlist_hash,
                        "netlist_closure": closure},
        "provenance": {"input": {"content_hash": netlist_hash, "role": "netlist"}},
    }
    rel = "sim/lna-characterization/netlist-snapshots/%s/reports/%s.report.json" % (REC, stem)
    write(rel, (json.dumps(report, indent=2, sort_keys=True) + "\n").encode())
    citations.append({"file": rel, "content_hash": netlist_hash,
                      "rows": sorted({r for (_m, r, _e) in graded})})

rows = json.load(open(os.path.join(dst, "spec/ratified-rows.json")))["rows"]
spec_rows = [{"id": r["id"]} for r in rows if r["id"] not in ("iip3", "supply")]
spec_rows += [
    {"id": "iip3", "gap": "numeric target NOT ratified (fixture gap text)"},
    {"id": "supply", "gap": "context row realized by the ratified corner axis (fixture gap text)"},
]
other_file = "signoff/other.envelope.json"
other = {"status": "fail", "provenance": {"input": {"path": shared_path,
                                                   "content_hash": shared_hash}}}
write(other_file, json.dumps(other).encode())
other_cite = {"file": other_file, "content_hash": shared_hash}
manifest = {
    "block": "fixture-lna", "kind": "analog",
    "evidence": {"5": citations, "6": other_cite, "7": [other_cite]},
    "spec_rows": {"5": spec_rows},
}
write("signoff/manifest.json", (json.dumps(manifest, indent=2, sort_keys=True) + "\n").encode())
coverage = {"claims": [{"id": "lna-char-spec-envelope-" + REC,
                        "classification": "present-dut",
                        "result_status": "published"}]}
write("signoff/testbench-coverage.json",
      (json.dumps(coverage, indent=2, sort_keys=True) + "\n").encode())
PY
  run --write "$1"
  if [ "$RC" -ne 0 ]; then bad "fixture build ($1) --write failed"; printf '%s\n' "$OUT" | head -8 >&2; return 1; fi
  cite_item8 "$1"
}

new_case() { # independent copy of the pristine nf-fail fixture
  local c
  c="$(mktemp -d "$BASE/case.XXXXXX")" && cp -a "$BASE/fail/." "$c/" || return 1
  echo "$c"
}

scratch="$(mktemp -d)" || exit 1
trap 'rm -rf -- "${scratch:?}"' EXIT
BASE="$(cd -- "$scratch" && pwd -P)" || exit 1
build_fixture "$BASE/fail" fail || exit 1

# --- case 1: all-pass fixture; mechanical derivation, byte identity
C1="$BASE/pass"
build_fixture "$C1" pass || exit 1
if [ "$(envelope_status "$C1")" = "pass" ]; then
  ok "all-pass fixture derives envelope status pass"
else
  bad "all-pass fixture derives envelope status pass (found $(envelope_status "$C1"))"
fi
expect "all-pass fixture check passes" 0 "" "$C1" "OK:"
sha256sum "$C1/measurements/characterization-report.json" \
          "$C1/signoff/characterization.envelope.json" > "$BASE/sums"
run --write "$C1"
if sha256sum -c "$BASE/sums" >/dev/null 2>&1; then
  ok "--write is byte-identical across runs"
else
  bad "--write is byte-identical across runs"
fi

# --- case 2: nf-fail fixture; the honest fail verdict
C2="$(new_case)" || exit 1
if [ "$(envelope_status "$C2")" = "fail" ]; then
  ok "nf-fail fixture derives envelope status fail"
else
  bad "nf-fail fixture derives envelope status fail (found $(envelope_status "$C2"))"
fi
expect "nf-fail fixture check passes (fail is a correct verdict)" 0 "" "$C2" "OK:" "envelope status fail"

# --- case 3: hand-edited report -> stale
C3="$(new_case)" || exit 1
python3 - "$C3" <<'PY'
import json, sys
p = sys.argv[1] + "/measurements/characterization-report.json"
r = json.load(open(p))
for row in r["rows"]:
    if row["id"] == "nf":
        row["measurements"][0]["worst_value"] = "0.9"
with open(p, "w") as fh:
    json.dump(r, fh, indent=2, sort_keys=True); fh.write("\n")
PY
expect "hand-edited report fails check" 1 "" "$C3" "does not match a fresh generation"

# --- case 4: hand-set envelope status over a failing row -> stale
C4="$(new_case)" || exit 1
python3 - "$C4" <<'PY'
import json, sys
p = sys.argv[1] + "/signoff/characterization.envelope.json"
e = json.load(open(p))
e["status"] = "pass"
with open(p, "w") as fh:
    json.dump(e, fh, indent=2, sort_keys=True); fh.write("\n")
PY
expect "hand-set envelope status fails check" 1 "" "$C4" \
  "signoff/characterization.envelope.json does not match a fresh generation"

# --- case 5: stale item-8 pin -> FAIL
C5="$(new_case)" || exit 1
python3 - "$C5" <<'PY'
import json, sys
p = sys.argv[1] + "/signoff/manifest.json"
m = json.load(open(p))
m["evidence"]["8"]["content_hash"] = "sha256:" + "0" * 64
with open(p, "w") as fh:
    json.dump(m, fh, indent=2, sort_keys=True); fh.write("\n")
PY
expect "stale item-8 manifest pin fails check" 1 "" "$C5" "pins sha256:"

# --- case 6: superseded record cited -> refuse everywhere
C6="$(new_case)" || exit 1
python3 - "$C6" <<'PY'
import json, sys
p = sys.argv[1] + "/signoff/testbench-coverage.json"
c = json.load(open(p))
c["claims"][0]["classification"] = "historical-dut"
with open(p, "w") as fh:
    json.dump(c, fh, indent=2, sort_keys=True); fh.write("\n")
PY
expect "superseded record refuses --write" 1 "--write" "$C6" "superseded DUT"
expect "superseded record refuses check" 1 "" "$C6" "superseded DUT"

# --- case 7: uncovered row with no declared gap -> refuse
C7="$(new_case)" || exit 1
python3 - "$C7" <<'PY'
import json, sys
p = sys.argv[1] + "/signoff/manifest.json"
m = json.load(open(p))
m["spec_rows"]["5"] = [e for e in m["spec_rows"]["5"] if e["id"] != "iip3"]
with open(p, "w") as fh:
    json.dump(m, fh, indent=2, sort_keys=True); fh.write("\n")
PY
expect "uncovered row without a gap refuses --write" 1 "--write" "$C7" \
  "neither a covering envelope nor a declared gap"

# --- case 8: citation rows disagreeing with the bench mapping -> refuse
C8="$(new_case)" || exit 1
python3 - "$C8" <<'PY'
import json, sys
p = sys.argv[1] + "/signoff/manifest.json"
m = json.load(open(p))
for c in m["evidence"]["5"]:
    if "matched_sp_stab" in c["file"]:
        c["rows"] = ["mu"]
with open(p, "w") as fh:
    json.dump(m, fh, indent=2, sort_keys=True); fh.write("\n")
PY
expect "citation rows disagreeing with the reducer refuse --write" 1 "--write" "$C8" \
  "declared rows"

# --- case 9: item 8 uncited -> note, check still passes
C9="$(new_case)" || exit 1
python3 - "$C9" <<'PY'
import json, sys
p = sys.argv[1] + "/signoff/manifest.json"
m = json.load(open(p))
del m["evidence"]["8"]
with open(p, "w") as fh:
    json.dump(m, fh, indent=2, sort_keys=True); fh.write("\n")
PY
expect "uncited item 8 passes check with a note" 0 "" "$C9" "OK:" "not cited"

# Audit both committed data and the fixture with shared inputs and item-6/7 citations.
if python3 -I - "$ROOT" "$C2" "$C9" <<'PY'
import collections, hashlib, json, os, runpy, sys
from pathlib import Path

main = runpy.run_path(sys.argv[1] + "/.github/scripts/characterization-report")["main"]
opens = collections.Counter()

def audit(event, args):
    if event == "open" and isinstance(args[0], str):
        path = Path(os.path.abspath(args[0]))
        if root in path.parents and "__pycache__" not in path.parts:
            opens[path.relative_to(root)] += 1

sys.addaudithook(audit)
for tree in sys.argv[1:3]:
    root = Path(tree)
    opens.clear()
    assert main(["--root", tree]) == 0
    assert opens[Path("signoff/manifest.json")], opens
    duplicates = {str(p): n for p, n in opens.items() if n > 1}
    assert not duplicates, duplicates
    print(f"{tree}: {len(opens)} files opened once each")
assert opens[Path("sim/shared.inc")] == 1, opens
assert opens[Path("sim/lna-characterization/netlist-snapshots/20260101-000000-abcdef0/matched_op.spice")] == 1, opens
assert opens[Path("signoff/other.envelope.json")] == 1, opens

# Cite each graded report's exact bytes as provenance for another envelope.
# Keep the shared envelope under both spellings to exercise the document cache.
c9 = Path(sys.argv[3])
m_path = c9 / "signoff/manifest.json"
m_doc = json.loads(m_path.read_text())
m_doc["evidence"]["7"][0]["file"] = "./signoff/other.envelope.json"
for citation in m_doc["evidence"]["5"]:
    rel = citation["file"]
    pin = "sha256:" + hashlib.sha256((c9 / rel).read_bytes()).hexdigest()
    other = "signoff/" + Path(rel).name
    provenance = {"input": {"path": rel, "content_hash": pin}}
    (c9 / other).write_text(json.dumps({"provenance": provenance}))
    m_doc["evidence"]["7"].append({"file": other, "content_hash": pin})
m_path.write_text(json.dumps(m_doc))
assert main(["--root", str(c9), "--write"]) == 0
root = c9
opens.clear()
assert main(["--root", str(c9)]) == 0
duplicates = {str(p): n for p, n in opens.items() if n > 1}
assert not duplicates, duplicates
assert opens[Path("signoff/other.envelope.json")] == 1, opens
assert all(opens[Path(c["file"])] == 1 for c in m_doc["evidence"]["5"]), opens
print(f"{c9}: {len(opens)} files opened once each, including all four graded provenance inputs")
PY
then ok "each input opens once, including shared closure and item-6/7 evidence"
else bad "single-open audit"; fi

if python3 -I - "$C2" <<'PY'
import contextlib, io, json, runpy, sys
from pathlib import Path

root = Path(sys.argv[1])
main = runpy.run_path(str(root / ".github/scripts/characterization-report"))["main"]
manifest = root / "signoff/manifest.json"
coverage = root / "signoff/testbench-coverage.json"
ratified = root / "spec/ratified-rows.json"
other_env = root / "signoff/other.envelope.json"
evidence = json.loads(manifest.read_text())["evidence"]
envelope_rel = evidence["5"][0]["file"]
envelope = root / envelope_rel
netlist = json.loads(envelope.read_text())["environment"]["netlist_closure"][0]["path"]
report = json.loads((root / "measurements/characterization-report.json").read_text())
expected = dict(evidence["6"], envelope_status="fail")
assert report["other_cited_evidence"] == {"6": [expected], "7": [expected]}

# Mutate one input at a time. Every invocation must see the current file.
missing = object()
for path, keys, value in [
    (manifest, (), []), (ratified, (), []), (coverage, (), []), (envelope, (), []),
    (manifest, ("evidence",), None), (manifest, ("spec_rows",), None),
    (manifest, ("evidence", "5", 0), None), (manifest, ("evidence", "7", 0), "bad"),
    (manifest, ("evidence", "7", 0, "content_hash"), "stale"),
    (manifest, ("spec_rows", "5", 0), []), (ratified, ("rows", 0), None),
    (coverage, ("claims", 0), None), (envelope, ("provenance",), "bad"),
    (envelope, ("provenance", "input"), []), (envelope, ("environment",), []),
    (envelope, ("provenance", "input", "path"), ""),
    (other_env, ("provenance", "input", "path"), "../escape"),
    (envelope, ("environment", "netlist_closure", 0), None),
    (envelope, ("environment", "netlist_closure", 0, "path"), missing),
    (envelope, ("environment", "netlist_closure", 0, "sha256"), missing),
    (envelope, ("environment", "netlist_closure", 0, "path"), ""),
    (envelope, ("environment", "netlist_closure", 0, "path"), "../escape.spice"),
    (envelope, ("environment", "netlist_closure", 0, "path"), "/abs.spice"),
    (envelope, ("environment", "netlist_closure", 0, "path"), ["bad"]),
    (envelope, ("environment", "netlist_closure", 0, "path"), netlist + "/."),
    (envelope, ("environment", "netlist_closure", 0, "path"), "absent/../" + netlist),
    (other_env, ("provenance", "input", "path"), "sim/shared.inc/."),
    (other_env, ("provenance", "input", "path"), "sim/absent/../shared.inc"),
    (manifest, ("evidence", "7", 0, "file"), "signoff/other.envelope.json/."),
    (manifest, ("evidence", "7", 0, "file"), "absent/../signoff/other.envelope.json"),
    (envelope, ("environment", "netlist_closure", 0, "sha256"), None),
    (envelope, ("environment", "netlist_closure", 0, "scope"), "bogus"),
    (envelope, ("environment", "netlist_closure", 1, "path"), missing),
    (envelope, ("environment", "netlist_closure", 1, "sha256"), missing),
    (envelope, ("environment", "netlist_closure", 1, "sha256"), "stale"),
    (envelope, ("measurements",), missing), (envelope, ("corners",), missing),
]:
    original = path.read_bytes()
    doc = json.loads(original)
    parent = doc
    for key in keys[:-1]:
        parent = parent[key]
    if not keys:
        doc = value
    elif value is missing:
        del parent[keys[-1]]
    else:
        parent[keys[-1]] = value
    path.write_text(json.dumps(doc))
    errors = io.StringIO()
    try:
        with contextlib.redirect_stderr(errors):
            rc = main(["--root", str(root), "--write"])
        message = errors.getvalue()
        assert rc == 1 and message.startswith("FAIL:") and "Traceback" not in message, (
            path, keys, rc, message)
        if path == envelope and keys[:3] == ("environment", "netlist_closure", 0) and value is missing:
            assert envelope_rel in message and "netlist_closure[0]" in message, message
    finally:
        path.write_bytes(original)

# A deleted netlist with an incomplete repo closure entry must also fail check mode
# and name both the envelope and the offending closure entry.
env_orig = envelope.read_bytes()
env_doc = json.loads(env_orig)
netlist_path = root / env_doc["environment"]["netlist_closure"][0]["path"]
netlist_orig = netlist_path.read_bytes()
try:
    netlist_path.unlink()
    for field in ("path", "sha256"):
        mutated = json.loads(env_orig)
        del mutated["environment"]["netlist_closure"][0][field]
        envelope.write_text(json.dumps(mutated))
        errors = io.StringIO()
        with contextlib.redirect_stderr(errors):
            rc = main(["--root", str(root)])
        message = errors.getvalue()
        assert rc == 1 and message.startswith("FAIL:") and "Traceback" not in message, (
            field, rc, message)
        assert envelope_rel in message and "netlist_closure[0]" in message, (
            field, message)
finally:
    netlist_path.write_bytes(netlist_orig)
    envelope.write_bytes(env_orig)
PY
then ok "other evidence reports its status and malformed inputs produce FAIL diagnostics"
else bad "other evidence or malformed input handling"; fi

echo ""
echo "passed: $pass  failed: $fail"
[ "$fail" -eq 0 ]
