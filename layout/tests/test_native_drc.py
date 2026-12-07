"""Unit tests for the native DRC runner and its provenance binding
(issue #185).

Pins the runner's contract end to end with stub executables — no klayout,
klt or PDK: preflight version classes (missing executable, unparseable
`-v` output, below-minimum version), completed-run publication (klt exits
0/3/4 -> clean/clean_partial/violations/coverage_unknown/not_checked),
deck-crash refusal, refusal to
publish a report that does not pin the committed GDS, segregation of a
previous pair on every failure path, atomic pair publication and the
binding/validator's mutation classes. The role and hash predicates behind
that pin (native_drc_pair.role_is_layout / content_hash_problem, issue #649)
are pinned directly and proven to be what the gate's check and the recorder
both decide by. Stdlib only.

The stub `klt` records its argv and PATH so the tests can also pin that the
runner passes --min-klayout-version through to klt and prepends the
preflighted executable's directory to PATH.

Run from the repo root:
    python3 -I -m unittest discover -s layout/tests -v
"""

from __future__ import annotations

import contextlib
import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock
from pathlib import Path

LAYOUT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(LAYOUT))
import native_drc_identity  # noqa: E402
import run_native_drc  # noqa: E402

RUNNER = LAYOUT / "run_native_drc.py"
IDENTITY = LAYOUT / "native_drc_identity.py"


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


STUB_KLAYOUT = """#!/bin/sh
# test stub: emulates the standalone klayout application's `-v` probe
printf '%s\\n' "$STUB_KLAYOUT_V"
exit 0
"""

STUB_KLT = """#!/usr/bin/env python3
'''test stub: emulates `klt version` and `klt drc --engine klayout`.'''
import hashlib, json, os, sys
argv = sys.argv[1:]
rec = os.environ.get("STUB_RECORD")
if rec:
    with open(rec, "w") as f:
        json.dump({"argv": argv, "path": os.environ.get("PATH", "")}, f)
if argv[:1] == ["version"]:
    print(json.dumps({"schema_version": 1, "version": "0.7.0", "stub": True}))
    raise SystemExit(0)
if argv[:1] != ["drc"]:
    print(f"stub: unexpected invocation: {argv}", file=sys.stderr)
    raise SystemExit(99)
gds = next((a for a in argv if a.endswith(".gds")), "")
try:
    data = open(gds, "rb").read()
except OSError:
    data = b""
status = os.environ.get("STUB_STATUS", "violations")
wrong = os.environ.get("STUB_WRONG_INPUT") == "1"
rep = {
    "schema_version": 2, "file": os.path.basename(gds), "deck": "stub-native",
    "dbu_um": 0.001, "status": status,
    "violation_count": 1 if status == "violations" else 0,
    "rule_counts": {}, "metrics": {}, "violations": [],
    "coverage": {"schema_version": 1},
    "provenance": {
        "klt_version": "0.7.0", "klayout_version": "0.30.30",
        "pdk": {"name": os.environ.get("STUB_PDK", "stub-pdk")},
        "deck": {"name": "stub-native",
                 "content_hash": "sha256:" + "s" * 64},
        "input": {"role": "layout",
                  "content_hash": "sha256:"
                  + ("0" * 64 if wrong else hashlib.sha256(data).hexdigest())},
    },
}
malformed = os.environ.get("STUB_PROVENANCE")
if malformed is not None:
    rep["provenance"] = json.loads(malformed)
sys.stdout.write(json.dumps(rep, indent=2) + "\\n")
raise SystemExit(int(os.environ.get("STUB_RC", "3")))
"""

STUB_IDENTITY = '''#!/usr/bin/env python3
"""test stub: native_drc_identity.py stand-in with one injected failure.

The runner runs its identity helper as a subprocess (python3 -I <script>
record|validate ...), so a post-publication failure cannot be injected by
monkeypatching: copied_runner swaps this stub in as the helper of a runner
copy. The injected step ({fail}) exits 1 before doing anything; every other
step delegates to the real helper via os.execv, so the state the runner has
reached when it dies is the real one.
"""
import os, sys
argv = sys.argv[1:]
if argv[:1] == ["{fail}"]:
    print("stub: injected {fail} failure", file=sys.stderr)
    raise SystemExit(1)
os.execv(sys.executable, [sys.executable, "-I", "{real}"] + argv)
'''


def input_pin_defects(gds_sha):
    """(keys dropped, keys overridden, the recorder's first-failure refusal)
    for each provenance.input defect of a published report over a GDS with
    digest *gds_sha*. Wrong and missing roles, malformed hashes, mismatches,
    and both defects at once — which names the role alone (issue #649)."""
    other = "sha256:" + "0" * 64
    bare = "b" * 64
    return (
        ((), {"role": "netlist"},
         "report provenance.input.role is 'netlist', want 'layout'"),
        (("role",), {},
         "report provenance.input.role is None, want 'layout'"),
        ((), {"role": None},
         "report provenance.input.role is None, want 'layout'"),
        ((), {"role": "Layout"},
         "report provenance.input.role is 'Layout', want 'layout'"),
        ((), {"content_hash": "deadbeef"},
         "report provenance.input.content_hash missing or malformed "
         "('deadbeef')"),
        (("content_hash",), {},
         "report provenance.input.content_hash missing or malformed (None)"),
        ((), {"content_hash": None},
         "report provenance.input.content_hash missing or malformed (None)"),
        ((), {"content_hash": bare},
         "report provenance.input.content_hash missing or malformed "
         f"('{bare}')"),
        ((), {"content_hash": other},
         f"report pins input {other[:19]}…, not this GDS "
         f"(sha256:{gds_sha[:12]}…); refusing to bind"),
        ((), {"role": "netlist", "content_hash": other},
         "report provenance.input.role is 'netlist', want 'layout'"),
        (("role",), {"content_hash": "deadbeef"},
         "report provenance.input.role is None, want 'layout'"),
        ((), {"role": "schematic", "content_hash": "deadbeef"},
         "report provenance.input.role is 'schematic', want 'layout'"),
        (("role", "content_hash"), {},
         "report provenance.input.role is None, want 'layout'"),
    )


class VersionHelpersTest(unittest.TestCase):
    def test_runner_and_identity_expose_the_shared_pair_module(self):
        """The runner and the identity module load and re-export the one
        pair-check module, .github/scripts/native_drc_pair.py (operator
        ruling, issue #359: a single implementation beside the freshness
        gate, loaded by file path), so a vocabulary change is one edit and
        object identity — not a sync test — proves the copies are gone."""
        pair_path = str(LAYOUT.parent / ".github" / "scripts"
                        / "native_drc_pair.py")
        for mod in (native_drc_identity, run_native_drc):
            with self.subTest(module=mod.__name__):
                self.assertEqual(mod.native_drc_pair.__file__, pair_path)
                self.assertIs(mod.STATUSES, mod.native_drc_pair.STATUSES)
                self.assertIs(mod.version_tuple,
                              mod.native_drc_pair.version_tuple)
                self.assertIs(mod.version_at_least,
                              mod.native_drc_pair.version_at_least)
        self.assertIs(native_drc_identity.STATUSES, run_native_drc.STATUSES)

    def test_tuple(self):
        self.assertEqual(native_drc_identity.version_tuple(
            "KLayout 0.28.16 (2023-12-30) abc"), (0, 28, 16))
        self.assertEqual(native_drc_identity.version_tuple("0.29"), (0, 29))
        self.assertIsNone(native_drc_identity.version_tuple("no digits"))
        self.assertIsNone(native_drc_identity.version_tuple(None))

    def test_at_least_pads(self):
        at = native_drc_identity.version_at_least
        self.assertTrue(at("0.29", "0.29.0"))
        self.assertTrue(at("0.29", "0.29"))
        self.assertTrue(at("KLayout 0.30.30 (x)", "0.29"))
        self.assertFalse(at("KLayout 0.28.16 (x)", "0.29.0"))
        self.assertFalse(at("garbage", "0.29"))
        self.assertFalse(at("0.30", "garbage"))


class InputPinTest(unittest.TestCase):
    """The one input-pin check (native_drc_pair.check_input_pin, issue
    #624) that check_pair and layout/run_native_drc.py both call: its
    findings and its return value, pinned directly."""

    GDS_SHA = "a" * 64

    def pin(self, rep, gds_sha=GDS_SHA):
        found = []
        ok = run_native_drc.native_drc_pair.check_input_pin(
            rep, gds_sha, lambda rel, msg: found.append((rel, msg)), "r.json")
        return ok, found

    def test_pinning_report_passes(self):
        ok, found = self.pin({"provenance": {"input": {
            "role": "layout", "content_hash": "sha256:" + self.GDS_SHA}}})
        self.assertEqual((ok, found), (True, []))

    def test_non_dict_provenance_or_input_is_missing_input(self):
        reps = tuple({"provenance": v}
                     for v in ("x", ["invalid"], 7, None, [])) + (
            {}, {"provenance": {}}, {"provenance": {"input": "x"}},
            {"provenance": {"input": None}}, [], "x", None)
        for rep in reps:
            with self.subTest(rep=rep):
                self.assertEqual(
                    self.pin(rep),
                    (False, [("r.json", "missing provenance.input")]))

    def test_role_and_hash_findings_are_each_named_and_all_reported(self):
        ok, found = self.pin({"provenance": {"input": {
            "role": "schematic", "content_hash": "sha256:" + "b" * 64}}})
        self.assertFalse(ok)
        self.assertEqual(found, [
            ("r.json", "provenance.input.role is 'schematic', want 'layout'"),
            ("r.json", "provenance.input.content_hash sha256:" + "b" * 64
             + " != sha256:" + "a" * 64 + " (committed GDS)")])
        for ch in (None, 7, "", "b" * 64, "md5:" + "b" * 32):
            with self.subTest(content_hash=ch):
                self.assertEqual(self.pin({"provenance": {"input": {
                    "role": "layout", "content_hash": ch}}}), (False, [(
                        "r.json", "provenance.input.content_hash missing or "
                        f"malformed ({ch!r})")]))

    def test_unavailable_gds_digest_skips_only_the_comparison(self):
        # The freshness gate passes gds_sha=None when the GDS file is
        # missing (it reports that separately): a well-formed content_hash
        # is then accepted unchecked, and every other finding still fires.
        ok, found = self.pin({"provenance": {"input": {
            "role": "layout", "content_hash": "sha256:" + "b" * 64}}}, None)
        self.assertEqual((ok, found), (True, []))
        ok, found = self.pin({"provenance": {"input": {
            "role": "x", "content_hash": "sha256:" + "b" * 64}}}, None)
        self.assertEqual((ok, [m for _, m in found]), (False, [
            "provenance.input.role is 'x', want 'layout'"]))

    def test_gate_check_and_recorder_decide_by_the_shared_predicates(self):
        # issue #649: the recorder kept its own copy of the role and hash
        # predicates. A replacement of the pair module's is now what both
        # check_input_pin (runner, gate) and _report_facts (recorder) call
        # — the object-identity proof the module sharing uses, so the two
        # accept/reject sets cannot drift apart unnoticed: with the
        # predicates saying yes, a report both would otherwise refuse (a
        # netlist role pinning other bytes) passes both.
        pair = run_native_drc.native_drc_pair
        pin = "sha256:" + "b" * 64
        inp = {"role": "netlist", "content_hash": pin}
        rep_bytes = json.dumps({
            "status": "violations",
            "provenance": {"input": inp, "deck": {"name": "stub-native"},
                           "pdk": {"name": "stub-pdk"}}}).encode()
        calls = []

        def role(i):
            calls.append(("role", i))
            return True

        def content_hash(ch, gds_sha):
            calls.append(("hash", ch, gds_sha))
            return None

        with mock.patch.object(pair, "role_is_layout", role), \
                mock.patch.object(pair, "content_hash_problem", content_hash):
            self.assertEqual(self.pin({"provenance": {"input": inp}}),
                             (True, []))
            self.assertEqual(
                native_drc_identity._report_facts(rep_bytes, self.GDS_SHA),
                ("violations", {"name": "stub-native"},
                 {"name": "stub-pdk"}))
        want_calls = [("role", inp), ("hash", pin, self.GDS_SHA)]
        self.assertEqual(calls, want_calls * 2)


class InputPinPredicateTest(unittest.TestCase):
    """The role and hash predicates behind the input-pin check
    (native_drc_pair.role_is_layout and content_hash_problem, issue #649):
    the one implementation check_input_pin applies for the runner and the
    gate and _report_facts applies at record time. Pinned directly, so a
    change to the accept/reject set is a visible edit here."""

    GDS_SHA = "a" * 64
    MALFORMED = run_native_drc.native_drc_pair.HASH_MALFORMED
    MISMATCH = run_native_drc.native_drc_pair.HASH_MISMATCH

    def test_role_predicate_is_exactly_layout(self):
        is_layout = run_native_drc.native_drc_pair.role_is_layout
        self.assertTrue(is_layout({"role": "layout"}))
        for inp in ({"role": None}, {"role": "Layout"}, {"role": "layout "},
                    {"role": "netlist"}, {"role": 7}, {"role": ["layout"]},
                    {}, {"content_hash": "sha256:" + self.GDS_SHA}):
            with self.subTest(inp=inp):
                self.assertFalse(is_layout(inp))

    def test_hash_predicate_classifies_the_pin_against_the_gds_digest(self):
        problem = run_native_drc.native_drc_pair.content_hash_problem
        self.assertIsNone(problem("sha256:" + self.GDS_SHA, self.GDS_SHA))
        for ch in (None, 7, "", "b" * 64, "md5:" + "b" * 32, "sha256",
                   ["sha256:" + self.GDS_SHA], {"sha256": self.GDS_SHA}):
            with self.subTest(content_hash=ch):
                self.assertEqual(problem(ch, self.GDS_SHA), self.MALFORMED)
        # the `sha256:` prefix alone makes a pin well-formed: every other
        # digest behind it — empty, short, long, non-hex, upper-case — is a
        # mismatch, never a malformed value
        for ch in ("sha256:" + "b" * 64, "sha256:", "sha256:" + "a" * 63,
                   "sha256:" + "a" * 65, "sha256:" + "g" * 64,
                   "sha256:" + self.GDS_SHA.upper(),
                   "sha256:" + self.GDS_SHA + " "):
            with self.subTest(content_hash=ch):
                self.assertEqual(problem(ch, self.GDS_SHA), self.MISMATCH)

    def test_unavailable_gds_digest_skips_only_the_comparison(self):
        problem = run_native_drc.native_drc_pair.content_hash_problem
        self.assertIsNone(problem("sha256:" + "b" * 64, None))
        self.assertEqual(problem("deadbeef", None), self.MALFORMED)
        self.assertEqual(problem(None, None), self.MALFORMED)


class IdentityFixtureTest(unittest.TestCase):
    """Shared fixture: a repo-shaped temp root with a committed GDS and a
    published native report, plus the facts a runner invocation records."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.cd = self.root / "layout" / "lna_core"
        self.cd.mkdir(parents=True)
        self.gds = self.cd / "lna_core.gds"
        self.gds_bytes = b"GDS-standin-\x01"
        self.gds.write_bytes(self.gds_bytes)
        self.exe_version = "KLayout 0.30.30 (2026-01-01) deadbee"
        self.klt_json = json.dumps(
            {"schema_version": 1, "version": "0.7.0", "stub": True})
        self.argv = ["klt", "drc", "--engine", "klayout", "lna_core.gds"]

    def write_report(self, status="violations", input_hash=None,
                     deck=None, pdk=None, raw=None):
        if raw is None:
            body = {
                "schema_version": 2, "file": "lna_core.gds",
                "deck": "stub-native", "dbu_um": 0.001, "status": status,
                "violation_count": 1 if status == "violations" else 0,
                "rule_counts": {}, "metrics": {}, "violations": [],
                "coverage": {"schema_version": 1},
                "provenance": {
                    "klt_version": "0.7.0", "klayout_version": "0.30.30",
                    "pdk": pdk if pdk is not None else {"name": "stub-pdk"},
                    "deck": deck if deck is not None else
                    {"name": "stub-native", "content_hash": "sha256:" + "s" * 64},
                    "input": {"role": "layout",
                              "content_hash": input_hash
                              or "sha256:" + sha(self.gds_bytes)},
                },
            }
            raw = json.dumps(body, indent=2) + "\n"
        (self.cd / "native_drc_report.json").write_text(raw)
        return raw

    def write_report_input(self, drop=(), **over):
        """write_report() with the published report's provenance.input
        mutated: the keys in *drop* removed, **over overridden."""
        self.write_report()
        rep_path = self.cd / "native_drc_report.json"
        rep = json.loads(rep_path.read_text())
        for key in drop:
            rep["provenance"]["input"].pop(key)
        rep["provenance"]["input"].update(over)
        rep_path.write_text(json.dumps(rep))

    def record(self, **over):
        kwargs = dict(
            cell_dir=self.cd, report_name="native_drc_report.json",
            gds=self.gds, klayout_exe="klayout",
            klayout_exe_resolved="/usr/bin/klayout",
            klayout_exe_version=self.exe_version,
            min_klayout_version="0.29.0", pdk="stub-pdk",
            klt_version_json=self.klt_json, argv=json.dumps(self.argv))
        kwargs.update(over)
        return native_drc_identity.record(**kwargs)

    def seed_pair(self, status="violations"):
        self.write_report(status=status)
        return self.record()

    def sidecar(self):
        return json.loads(
            (self.cd / native_drc_identity.NAME).read_text())

    def resync_sidecar_digest(self):
        """Re-record the report digest after rewriting the report, so the
        defect under test is the pair's only fault (issue #386)."""
        side = self.sidecar()
        side["report_sha256"] = sha(
            (self.cd / "native_drc_report.json").read_bytes())
        (self.cd / native_drc_identity.NAME).write_text(json.dumps(side))

    def validate(self):
        return native_drc_identity.validate(self.cd, self.gds)


class IdentityRecordTest(IdentityFixtureTest):
    def test_binds_report_bytes_to_inputs(self):
        self.write_report()
        doc = self.record()
        self.assertEqual(doc["status"], "violations")
        self.assertEqual(doc["gds"], "layout/lna_core/lna_core.gds")
        self.assertEqual(doc["gds_sha256"], sha(self.gds_bytes))
        self.assertEqual(doc["report_sha256"],
                         sha((self.cd / "native_drc_report.json").read_bytes()))
        self.assertEqual(doc["deck_binding"]["name"], "stub-native")
        self.assertEqual(doc["pdk_binding"], {"name": "stub-pdk"})
        self.assertEqual(doc["klayout_exe_version"], self.exe_version)
        self.assertEqual(doc["min_klayout_version"], "0.29.0")
        self.assertEqual(doc["klt"]["version"], "0.7.0")
        self.assertEqual(doc["argv"], self.argv)
        self.assertFalse((self.cd / "native_drc_inputs.json.tmp").exists())

    def test_digest_binds_the_inspected_bytes_not_a_later_replacement(self):
        # issue #626: record() used to read the published report twice, once
        # for _report_facts and again for report_sha256, so a replacement
        # between the two reads was inspected as one report and hashed as
        # another. Replace the report (atomically, same status, GDS pin, deck
        # and PDK; only the violation count differs) immediately after the
        # first read has been inspected: the digest must be of the inspected
        # bytes, and the validator must then name the replacement.
        self.write_report()
        rep_path = self.cd / "native_drc_report.json"
        first_bytes = rep_path.read_bytes()
        replaced = json.loads(first_bytes)
        replaced["violation_count"] = 2
        replacement = self.cd / "replacement.json"
        replacement.write_text(json.dumps(replaced, indent=2) + "\n")
        real_facts = native_drc_identity._report_facts
        inspected = []

        def swap_after_inspection(rep_bytes, gds_sha):
            facts = real_facts(rep_bytes, gds_sha)
            inspected.append(rep_bytes)
            os.replace(replacement, rep_path)
            return facts

        native_drc_identity._report_facts = swap_after_inspection
        self.addCleanup(setattr, native_drc_identity, "_report_facts",
                        real_facts)
        doc = self.record()
        self.assertEqual(inspected, [first_bytes])
        self.assertEqual(doc["report_sha256"], sha(first_bytes))
        self.assertNotEqual(doc["report_sha256"], sha(rep_path.read_bytes()))
        problems = self.validate()
        self.assertEqual(len(problems), 1, problems)
        self.assertIn("report changed since this native run", problems[0])

    def test_refuses_report_pinning_other_bytes(self):
        self.write_report(input_hash="sha256:" + "0" * 64)
        with self.assertRaises(ValueError) as cm:
            self.record()
        self.assertIn("not this GDS", str(cm.exception))
        self.assertFalse((self.cd / native_drc_identity.NAME).exists())

    def test_input_pin_defects_keep_the_first_failure_wording(self):
        # issue #649: the role and hash decisions are the pair module's
        # predicates now, but the refusal wording stays the recorder's own
        # and stops at the first defect — a report with both a role and a
        # hash defect names the role alone — and nothing is ever written.
        side = self.cd / native_drc_identity.NAME
        for drop, over, want in input_pin_defects(sha(self.gds_bytes)):
            with self.subTest(drop=drop, over=over):
                side.unlink(missing_ok=True)
                self.write_report_input(drop, **over)
                with self.assertRaises(ValueError) as cm:
                    self.record()
                self.assertEqual(str(cm.exception),
                                 f"native_drc_identity: {want}")
                self.assertFalse(side.exists())
                self.assertFalse((self.cd / (native_drc_identity.NAME
                                             + ".tmp")).exists())

    def test_refuses_unknown_status(self):
        self.write_report(status="bananas")
        with self.assertRaises(ValueError):
            self.record()
        self.assertFalse((self.cd / native_drc_identity.NAME).exists())

    def test_refuses_unparseable_report(self):
        (self.cd / "native_drc_report.json").write_text("{not json")
        with self.assertRaises(ValueError):
            self.record()

    def test_refuses_report_without_deck_or_pdk(self):
        for key in ("pdk", "deck"):
            with self.subTest(key=key):
                (self.cd / "native_drc_report.json").unlink(missing_ok=True)
                self.write_report()
                rep_path = self.cd / "native_drc_report.json"
                rep = json.loads(rep_path.read_text())
                del rep["provenance"][key]
                rep_path.write_text(json.dumps(rep))
                with self.assertRaises(ValueError) as cm:
                    self.record()
                self.assertIn(f"no {key} object", str(cm.exception))
                self.assertFalse((self.cd / native_drc_identity.NAME).exists())

    def test_refuses_bad_klt_json_and_argv_and_min_version(self):
        self.write_report()
        for field, value, fragment in (
                ("klt_version_json", "{bad", "not"),
                ("klt_version_json", '{"nope": 1}', "version"),
                ("argv", "[]", "argv"),
                ("argv", '"klt"', "argv"),
                ("min_klayout_version", "banana", "dotted version")):
            with self.subTest(field=field):
                (self.cd / native_drc_identity.NAME).unlink(missing_ok=True)
                with self.assertRaises(ValueError) as cm:
                    self.record(**{field: value})
                self.assertIn(fragment, str(cm.exception))
                self.assertFalse(
                    (self.cd / native_drc_identity.NAME).exists())

    def test_refuses_exe_below_recorded_minimum(self):
        self.write_report()
        with self.assertRaises(ValueError) as cm:
            self.record(klayout_exe_version="KLayout 0.28.16 (old)")
        self.assertIn("below the required minimum", str(cm.exception))
        self.assertFalse((self.cd / native_drc_identity.NAME).exists())


class IdentityValidateTest(IdentityFixtureTest):
    def test_absent_pair_is_valid(self):
        self.assertEqual(self.validate(), [])

    def test_consistent_pair_is_valid(self):
        self.seed_pair()
        self.assertEqual(self.validate(), [])

    def test_one_sided_pairs_are_named(self):
        self.write_report()
        problems = self.validate()
        self.assertEqual(len(problems), 1)
        self.assertIn("native_drc_inputs.json missing", problems[0])
        (self.cd / "native_drc_report.json").unlink()
        (self.cd / native_drc_identity.NAME).write_text(
            json.dumps({"schema": native_drc_identity.SCHEMA}))
        problems = self.validate()
        self.assertEqual(len(problems), 1)
        self.assertIn("native_drc_report.json missing", problems[0])

    def test_mutated_report_bytes(self):
        self.seed_pair()
        with open(self.cd / "native_drc_report.json", "a") as f:
            f.write(" ")
        problems = self.validate()
        self.assertEqual(len(problems), 1)
        self.assertIn("report changed since this native run", problems[0])

    def test_mutated_gds_bytes(self):
        self.seed_pair()
        self.gds.write_bytes(self.gds_bytes + b"\x02")
        problems = self.validate()
        self.assertTrue(any("GDS changed since this native run" in p
                            for p in problems), problems)

    def test_mutated_gds_path(self):
        self.seed_pair()
        side = self.sidecar()
        side["gds"] = "layout/lna_core/other.gds"
        (self.cd / native_drc_identity.NAME).write_text(json.dumps(side))
        problems = self.validate()
        self.assertIn("gds path", problems[0])

    def test_mutated_deck_and_pdk_bindings(self):
        for key, mutated in (("deck_binding", {"name": "other"}),
                             ("pdk_binding", {"name": "other-pdk"})):
            with self.subTest(key=key):
                self.seed_pair()
                side = self.sidecar()
                side[key] = mutated
                (self.cd / native_drc_identity.NAME).write_text(
                    json.dumps(side))
                problems = self.validate()
                self.assertEqual(len(problems), 1)
                self.assertIn(f"{key} differs", problems[0])

    def test_non_dict_provenance_is_named_not_raised(self):
        # issue #386: a provenance that is not a JSON object used to crash
        # check_pair with AttributeError; every caller must reject it with
        # the shared "missing provenance.input" message instead.
        for value in ("x", [1], 7, None):
            with self.subTest(provenance=value):
                self.seed_pair()
                rep_path = self.cd / "native_drc_report.json"
                rep = json.loads(rep_path.read_text())
                rep["provenance"] = value
                rep_path.write_text(json.dumps(rep))
                self.resync_sidecar_digest()
                problems = self.validate()
                self.assertEqual(len(problems), 1, problems)
                self.assertIn("missing provenance.input", problems[0])

    def test_non_dict_sidecar_bindings_are_rejected(self):
        # issue #386: the sidecar field validation checked presence only,
        # so null bindings passed when the report lacked the objects too.
        for key in ("deck_binding", "pdk_binding"):
            with self.subTest(key=key):
                self.seed_pair()
                side = self.sidecar()
                side[key] = None
                (self.cd / native_drc_identity.NAME).write_text(
                    json.dumps(side))
                problems = self.validate()
                self.assertEqual(len(problems), 1, problems)
                self.assertIn(f"{key} missing or malformed", problems[0])

    def test_report_without_deck_or_pdk_object_is_named(self):
        # issue #386: a report whose provenance lacks a deck/pdk object must
        # be rejected with _report_facts' wording, not accepted because
        # None == None against a null binding.
        for key, want in (
                ("deck", "report provenance has no deck object"),
                ("pdk", "report provenance has no pdk object"
                        " (--pdk must be given)")):
            for mutate in (lambda d, k=key: d["provenance"].pop(k),
                           lambda d, k=key:
                           d["provenance"].__setitem__(k, "x")):
                with self.subTest(key=key, mutate=mutate):
                    self.seed_pair()
                    rep_path = self.cd / "native_drc_report.json"
                    rep = json.loads(rep_path.read_text())
                    mutate(rep)
                    rep_path.write_text(json.dumps(rep))
                    self.resync_sidecar_digest()
                    problems = self.validate()
                    self.assertEqual(len(problems), 1, problems)
                    self.assertIn(want, problems[0])

    def test_status_mismatch(self):
        self.seed_pair(status="violations")
        side = self.sidecar()
        side["status"] = "clean"
        (self.cd / native_drc_identity.NAME).write_text(json.dumps(side))
        problems = self.validate()
        self.assertEqual(len(problems), 1)
        self.assertIn("status 'clean' != report status 'violations'",
                      problems[0])

    def test_exe_below_recorded_minimum(self):
        self.seed_pair()
        side = self.sidecar()
        side["klayout_exe_version"] = "KLayout 0.28.16 (old)"
        (self.cd / native_drc_identity.NAME).write_text(json.dumps(side))
        problems = self.validate()
        self.assertEqual(len(problems), 1)
        self.assertIn("below min_klayout_version", problems[0])

    def test_malformed_recorded_minimum_is_named_unparseable(self):
        self.seed_pair()
        side = self.sidecar()
        side["min_klayout_version"] = "banana"
        (self.cd / native_drc_identity.NAME).write_text(json.dumps(side))
        problems = self.validate()
        self.assertEqual(len(problems), 1)
        self.assertIn("min_klayout_version 'banana' unparseable", problems[0])
        self.assertNotIn("is below", problems[0])

    def test_report_status_changed_to_unknown_value(self):
        self.seed_pair()
        rep_path = self.cd / "native_drc_report.json"
        rep = json.loads(rep_path.read_text())
        rep["status"] = "bananas"
        rep_path.write_text(json.dumps(rep))
        problems = self.validate()
        # the shared pair check's reference wording (issue #359 unified
        # validate() with the freshness gate's message text)
        self.assertTrue(any("want one of" in p for p in problems), problems)

    def test_report_input_repinned(self):
        self.seed_pair()
        rep_path = self.cd / "native_drc_report.json"
        rep = json.loads(rep_path.read_text())
        rep["provenance"]["input"]["content_hash"] = "sha256:" + "f" * 64
        rep_path.write_text(json.dumps(rep))
        problems = self.validate()
        self.assertTrue(any("committed GDS" in p for p in problems))

    def test_check_pair_reads_report_once(self):
        orig_open = Path.open
        for mutate in (False, True):
            with self.subTest(digest_mismatch=mutate):
                self.seed_pair()
                rep_path = (self.cd / "native_drc_report.json").resolve()
                if mutate:
                    with open(rep_path, "a") as f:
                        f.write(" ")
                reads = []

                def counting_open(p, *args, **kwargs):
                    if p.resolve() == rep_path:
                        reads.append(p)
                    return orig_open(p, *args, **kwargs)

                with mock.patch.object(Path, "open", counting_open):
                    problems = self.validate()
                self.assertEqual(
                    len(reads), 1,
                    f"expected 1 read of {rep_path.name}, got {len(reads)}",
                )
                if mutate:
                    self.assertEqual(len(problems), 1)
                    self.assertIn("report changed since this native run",
                                  problems[0])
                else:
                    self.assertEqual(problems, [])

    def test_malformed_and_missing_fields(self):
        self.seed_pair()
        (self.cd / native_drc_identity.NAME).write_text('{"schema": "x"}')
        self.assertIn("malformed (bad schema)", self.validate()[0])
        self.seed_pair()
        side = self.sidecar()
        del side["klt"]
        (self.cd / native_drc_identity.NAME).write_text(json.dumps(side))
        self.assertIn("klt identity missing", self.validate()[0])
        self.seed_pair()
        side = self.sidecar()
        del side["argv"]
        (self.cd / native_drc_identity.NAME).write_text(json.dumps(side))
        self.assertIn("argv missing or malformed", self.validate()[0])
        self.seed_pair()
        side = self.sidecar()
        del side["deck_binding"]
        (self.cd / native_drc_identity.NAME).write_text(json.dumps(side))
        self.assertIn("missing deck_binding", self.validate()[0])
        self.seed_pair()
        side = self.sidecar()
        del side["gds_sha256"]
        (self.cd / native_drc_identity.NAME).write_text(json.dumps(side))
        problems = self.validate()
        self.assertTrue(any("missing or malformed field" in p
                            for p in problems))
        self.seed_pair()
        side = self.sidecar()
        side["report"] = "other_report.json"
        (self.cd / native_drc_identity.NAME).write_text(json.dumps(side))
        self.assertIn("report is 'other_report.json'", self.validate()[0])


class IdentityCliTest(IdentityFixtureTest):
    def run_cli(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                rc = native_drc_identity.main(
                    ["native_drc_identity.py", *args])
            except SystemExit as e:
                rc = e.code
        return rc, out.getvalue(), err.getvalue()

    def test_record_cli(self):
        self.write_report()
        rc, out, _ = self.run_cli(
            "record", str(self.cd), "native_drc_report.json",
            "--gds", str(self.gds), "--klayout-exe", "klayout",
            "--klayout-exe-resolved", "/usr/bin/klayout",
            "--klayout-exe-version", self.exe_version,
            "--min-klayout-version", "0.29.0", "--pdk", "stub-pdk",
            "--klt-version-json", self.klt_json,
            "--argv", json.dumps(self.argv))
        self.assertEqual(rc, 0)
        self.assertIn("recorded", out)
        self.assertTrue((self.cd / native_drc_identity.NAME).is_file())

    def test_record_cli_refusal_exits_1_without_sidecar(self):
        self.write_report(input_hash="sha256:" + "0" * 64)
        rc, _, err = self.run_cli(
            "record", str(self.cd), "native_drc_report.json",
            "--gds", str(self.gds), "--klayout-exe", "klayout",
            "--klayout-exe-resolved", "/usr/bin/klayout",
            "--klayout-exe-version", self.exe_version,
            "--min-klayout-version", "0.29.0", "--pdk", "stub-pdk",
            "--klt-version-json", self.klt_json,
            "--argv", json.dumps(self.argv))
        self.assertEqual(rc, 1)
        self.assertIn("not this GDS", err)
        self.assertFalse((self.cd / native_drc_identity.NAME).exists())

    def record_cli(self):
        return self.run_cli(
            "record", str(self.cd), "native_drc_report.json",
            "--gds", str(self.gds), "--klayout-exe", "klayout",
            "--klayout-exe-resolved", "/usr/bin/klayout",
            "--klayout-exe-version", self.exe_version,
            "--min-klayout-version", "0.29.0", "--pdk", "stub-pdk",
            "--klt-version-json", self.klt_json,
            "--argv", json.dumps(self.argv))

    def test_record_cli_names_the_first_input_pin_defect_and_writes_nothing(
            self):
        # issue #649: wrong or missing roles, malformed hashes and mismatches
        # — alone and together — each exit 1 with the recorder's refusal
        # text (the first defect only) on stderr and leave no sidecar.
        side = self.cd / native_drc_identity.NAME
        for drop, over, want in input_pin_defects(sha(self.gds_bytes)):
            with self.subTest(drop=drop, over=over):
                side.unlink(missing_ok=True)
                self.write_report_input(drop, **over)
                rc, out, err = self.record_cli()
                self.assertEqual((rc, out), (1, ""))
                self.assertEqual(err, f"native_drc_identity: {want}\n")
                self.assertFalse(side.exists())
                self.assertFalse((self.cd / (native_drc_identity.NAME
                                             + ".tmp")).exists())
        # the same report with its pin intact records
        self.write_report()
        rc, out, err = self.record_cli()
        self.assertEqual((rc, err), (0, ""))
        self.assertIn("recorded", out)
        self.assertTrue(side.is_file())

    def test_validate_cli(self):
        rc, _, err = self.run_cli("validate", str(self.cd),
                                  "--gds", str(self.gds))
        self.assertEqual((rc, err), (0, ""))
        self.seed_pair()
        rc, out, _ = self.run_cli("validate", str(self.cd),
                                  "--gds", str(self.gds))
        self.assertEqual(rc, 0)
        with open(self.cd / "native_drc_report.json", "a") as f:
            f.write(" ")
        rc, _, err = self.run_cli("validate", str(self.cd),
                                  "--gds", str(self.gds))
        self.assertEqual(rc, 1)
        self.assertIn("report changed", err)

    def test_missing_arguments_exit_2(self):
        for args in ([], ["record"], ["validate"], ["bogus"]):
            with self.subTest(args=args):
                rc, _, err = self.run_cli(*args)
                self.assertEqual(rc, 2)


class RunnerTest(IdentityFixtureTest):
    def setUp(self):
        super().setUp()
        self.stub_klayout = self.root / "stub-klayout" / "klayout"
        self.stub_klayout.parent.mkdir()
        self.stub_klayout.write_text(STUB_KLAYOUT)
        os.chmod(self.stub_klayout, 0o755)
        self.stub_klt = self.root / "stub-klt" / "klt"
        self.stub_klt.parent.mkdir()
        self.stub_klt.write_text(STUB_KLT)
        os.chmod(self.stub_klt, 0o755)
        self.stub_record = self.root / "stub-record.json"

    def run_runner(self, *extra, env_extra=None, min_version="0.29.0",
                   klayout_exe=True, runner=RUNNER):
        env = dict(os.environ)
        env["KLT"] = f"{sys.executable} {self.stub_klt}"
        env["STUB_KLAYOUT_V"] = "KLayout 0.30.30 (2026-01-01) deadbee"
        env["STUB_RECORD"] = str(self.stub_record)
        env["STUB_PDK"] = "stub-pdk"
        for k in ("KLAYOUT_EXE", "PDK_ROOT"):
            env.pop(k, None)
        for k, v in (env_extra or {}).items():
            if v is None:
                env.pop(k, None)
            else:
                env[k] = v
        cmd = [sys.executable, "-I", str(runner), "--cell-dir", str(self.cd),
               "--pdk", "stub-pdk"]
        if klayout_exe:
            cmd += ["--klayout-exe", str(self.stub_klayout)]
        if min_version is not None:
            cmd += ["--min-klayout-version", min_version]
        return subprocess.run(cmd + list(extra), capture_output=True,
                              text=True, env=env, cwd=self.root)

    def pair_exists(self):
        return ((self.cd / "native_drc_report.json").is_file(),
                (self.cd / native_drc_identity.NAME).is_file())

    def report(self):
        return json.loads(
            (self.cd / "native_drc_report.json").read_text())

    def test_publishes_violating_run_with_binding(self):
        r = self.run_runner()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.pair_exists(), (True, True))
        rep = self.report()
        self.assertEqual(rep["status"], "violations")
        self.assertEqual(rep["violation_count"], 1)
        side = self.sidecar()
        self.assertEqual(side["status"], "violations")
        self.assertEqual(side["gds_sha256"], sha(self.gds_bytes))
        self.assertEqual(side["report_sha256"],
                         sha((self.cd / "native_drc_report.json").read_bytes()))
        self.assertIn("0.30.30", side["klayout_exe_version"])
        self.assertEqual(side["min_klayout_version"], "0.29.0")
        self.assertEqual(side["klt"]["version"], "0.7.0")
        self.assertEqual(side["klayout_exe_resolved"], str(self.stub_klayout))
        self.assertIn("--engine", side["argv"])
        self.assertIn("klayout", side["argv"])
        self.assertEqual(native_drc_identity.validate(self.cd, self.gds), [])
        rec = json.loads(self.stub_record.read_text())
        self.assertIn("--min-klayout-version", rec["argv"])
        self.assertEqual(rec["path"].split(os.pathsep)[0],
                         str(self.stub_klayout.parent))
        self.assertFalse((self.cd / "native_drc_report.json.tmp").exists())

    def test_publishes_clean_and_coverage_unknown_runs(self):
        self.assertEqual(run_native_drc.FULL_SCOPE_STATUSES,
                         ("clean", "violations"))
        for rc, status, noted in (("0", "clean", False),
                                  ("0", "clean_partial", True),
                                  ("3", "violations", False),
                                  ("4", "coverage_unknown", True),
                                  ("4", "not_checked", True)):
            with self.subTest(rc=rc, status=status):
                for p in ("native_drc_report.json", native_drc_identity.NAME):
                    (self.cd / p).unlink(missing_ok=True)
                r = self.run_runner(env_extra={"STUB_RC": rc,
                                               "STUB_STATUS": status})
                self.assertEqual(r.returncode, 0, r.stderr)
                self.assertEqual(self.report()["status"], status)
                self.assertEqual(
                    self.sidecar()["status"], status)
                note = "is not a full-scope DRC pass"
                if noted:
                    self.assertIn(note, r.stdout)
                else:
                    self.assertNotIn(note, r.stdout)

    def test_klayout_exe_env_fallback(self):
        r = self.run_runner(klayout_exe=False,
                            env_extra={"KLAYOUT_EXE": str(self.stub_klayout)})
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.pair_exists(), (True, True))

    def test_usage_errors(self):
        # Seed a previous pair first: against an empty cell dir the
        # no-archive assertion below is vacuous — nothing exists for
        # segregate_old_pair() to move (issue #452). A usage error must
        # leave the previous pair in place and never segregate it.

        def pair_untouched():
            self.assertEqual(self.pair_exists(), (True, True))
            self.assertEqual(self.seg(), [])  # usage errors never archive

        self.seed_pair()
        r = self.run_runner(min_version=None)
        self.assertEqual(r.returncode, 2)
        pair_untouched()
        r = self.run_runner(min_version="banana")
        self.assertEqual(r.returncode, 2)
        self.assertIn("not a dotted version", r.stderr)
        pair_untouched()
        self.gds.unlink()
        r = self.run_runner()
        self.assertEqual(r.returncode, 2)
        self.assertIn("never regenerates", r.stderr)
        pair_untouched()
        self.gds.write_bytes(self.gds_bytes)
        r = self.run_runner("--expect-rule-categories", "3",
                            "--expect-rule-categories-file", "f")
        self.assertEqual(r.returncode, 2)
        self.assertIn("mutually exclusive", r.stderr)
        pair_untouched()

    def test_usage_errors_publish_nothing(self):
        # The unseeded complement of test_usage_errors (issue #458): a
        # class-2 (E_USAGE) exit must never publish a pair. The seeded
        # test above pins that an existing pair is left in place; this
        # pins, against an empty cell dir, that nothing is created — a
        # regression guard for refactors that move die(E_USAGE) sites
        # past run_gate.

        def nothing_published():
            self.assertEqual(self.pair_exists(), (False, False))
            self.assertEqual(self.seg(), [])

        with self.subTest(case="missing --min-klayout-version"):
            r = self.run_runner(min_version=None)
            self.assertEqual(r.returncode, 2)
            nothing_published()
        with self.subTest(case="undotted --min-klayout-version"):
            r = self.run_runner(min_version="banana")
            self.assertEqual(r.returncode, 2)
            self.assertIn("not a dotted version", r.stderr)
            nothing_published()
        with self.subTest(case="missing committed GDS"):
            self.gds.unlink()
            r = self.run_runner()
            self.assertEqual(r.returncode, 2)
            self.assertIn("never regenerates", r.stderr)
            nothing_published()
            self.gds.write_bytes(self.gds_bytes)
        with self.subTest(case="mutually exclusive expect flags"):
            r = self.run_runner("--expect-rule-categories", "3",
                                "--expect-rule-categories-file", "f")
            self.assertEqual(r.returncode, 2)
            self.assertIn("mutually exclusive", r.stderr)
            nothing_published()

    def test_missing_executable_is_class_3(self):
        r = self.run_runner(
            klayout_exe=False,
            env_extra={"KLAYOUT_EXE": str(self.root / "nope" / "klayout")})
        self.assertEqual(r.returncode, 3)
        self.assertIn("not found", r.stderr)
        self.assertEqual(self.pair_exists(), (False, False))

    def test_missing_executable_on_path_is_class_3(self):
        empty_path = self.root / "empty-path-dir"
        empty_path.mkdir()
        r = self.run_runner(klayout_exe=False,
                            env_extra={"PATH": str(empty_path)})
        self.assertEqual(r.returncode, 3)
        self.assertIn("not found", r.stderr)
        self.assertEqual(self.pair_exists(), (False, False))

    def test_unparseable_version_output_is_class_4(self):
        r = self.run_runner(env_extra={"STUB_KLAYOUT_V": "klayout: confused"})
        self.assertEqual(r.returncode, 4)
        self.assertIn("cannot parse a version", r.stderr)
        self.assertIn("confused", r.stderr)
        self.assertEqual(self.pair_exists(), (False, False))

    def test_silent_version_probe_is_class_4(self):
        # issue #614: the empty-probe refusal carried the executable path
        # into the version parser, which searches the whole string for a
        # dotted number — a stub under a directory named 603.9 parsed as
        # version 603.9 and passed the 0.29.0 gate. The fixture owns that
        # directory, so the case holds whatever the caller's TMPDIR is
        # called; the refusal must land before klt is ever invoked.
        for stub_dir in ("plain", "603.9"):
            with self.subTest(stub_dir=stub_dir):
                silent = self.root / stub_dir / "klayout"
                silent.parent.mkdir(exist_ok=True)
                shutil.copyfile(self.stub_klayout, silent)
                os.chmod(silent, 0o755)
                self.stub_record.unlink(missing_ok=True)
                r = self.run_runner(klayout_exe=False, env_extra={
                    "KLAYOUT_EXE": str(silent), "STUB_KLAYOUT_V": ""})
                self.assertEqual(r.returncode, 4, r.stderr)
                self.assertIn("produced no output", r.stderr)
                self.assertIn(str(silent), r.stderr)
                self.assertFalse(self.stub_record.exists())
                self.assertEqual(self.pair_exists(), (False, False))

    def test_below_minimum_version_is_class_5(self):
        r = self.run_runner(
            env_extra={"STUB_KLAYOUT_V": "KLayout 0.28.16 (2023-12-30) old"})
        self.assertEqual(r.returncode, 5)
        self.assertIn("0.28.16", r.stderr)
        self.assertIn("0.29.0", r.stderr)
        self.assertIn("refusing", r.stderr)
        self.assertEqual(self.pair_exists(), (False, False))

    def test_deck_crash_is_class_6_and_keeps_staging(self):
        r = self.run_runner(env_extra={"STUB_RC": "7"})
        self.assertEqual(r.returncode, 6)
        self.assertIn("failed (exit 7)", r.stderr)
        self.assertEqual(self.pair_exists(), (False, False))
        self.assertTrue((self.cd / "native_drc_report.json.tmp").is_file())

    def test_report_not_pinning_gds_is_class_6(self):
        r = self.run_runner(env_extra={"STUB_WRONG_INPUT": "1"})
        self.assertEqual(r.returncode, 6)
        self.assertIn("does not pin this GDS", r.stderr)
        self.assertEqual(self.pair_exists(), (False, False))
        self.assertTrue((self.cd / "native_drc_report.json.tmp").is_file())

    def test_malformed_provenance_rerun_is_class_6_and_segregates(self):
        # issue #624: a completed-run report whose provenance is a non-empty
        # list or string crashed the runner's own pin check with
        # AttributeError — exit 1, no archival, the previous pair left in
        # place as if fresh. The runner now asks the shared input-pin check
        # (native_drc_pair.check_input_pin), so the rerun is a class-6
        # refusal that names the finding, keeps the malformed staged bytes
        # for inspection and archives both prior files byte for byte. The
        # falsy variants never crashed; they pin that the shared check
        # refuses them the same way.
        for raw in ('["invalid"]', '"invalid"', "[]", '""', "7", "null"):
            with self.subTest(provenance=raw):
                r = self.run_runner()
                self.assertEqual(r.returncode, 0, r.stderr)
                old_report = (self.cd / "native_drc_report.json").read_bytes()
                old_side = (self.cd / native_drc_identity.NAME).read_bytes()
                r = self.run_runner(env_extra={"STUB_PROVENANCE": raw})
                self.assertEqual(r.returncode, 6, r.stderr)
                self.assertNotIn("Traceback", r.stderr)
                self.assertIn("does not pin this GDS", r.stderr)
                self.assertIn("missing provenance.input", r.stderr)
                self.assertEqual(self.pair_exists(), (False, False))
                staged = self.cd / "native_drc_report.json.tmp"
                self.assertEqual(json.loads(staged.read_bytes())["provenance"],
                                 json.loads(raw))
                self.assertEqual(self.seg(),
                                 ["native_drc_inputs.json",
                                  "native_drc_report.json"])
                kept = sorted((self.cd / "native_drc_stale").rglob("*"))
                self.assertEqual({p.read_bytes() for p in kept if p.is_file()},
                                 {old_report, old_side})
                shutil.rmtree(self.cd / "native_drc_stale")

    def test_unknown_status_is_class_6_and_segregates(self):
        # An out-of-vocabulary status with a completed-run exit code is
        # refused before publication (issue #290's negative case), nothing
        # is published, and a previously published pair is segregated.
        self.seed_pair()
        r = self.run_runner(env_extra={"STUB_RC": "0",
                                       "STUB_STATUS": "banana"})
        self.assertEqual(r.returncode, 6)
        self.assertIn("'banana'", r.stderr)
        self.assertIn("not a completed-run token", r.stderr)
        self.assertEqual(self.pair_exists(), (False, False))
        self.assertEqual(self.seg(),
                         ["native_drc_inputs.json",
                          "native_drc_report.json"])

    def copied_runner(self, fail):
        """A byte-identical copy of run_native_drc.py inside this fixture's
        temp layout/ dir, with native_drc_identity.py swapped for a stub
        that fails the `fail` step.

        The runner resolves its identity helper as LAYOUT_DIR /
        native_drc_identity.py and runs it as a subprocess (python3 -I),
        and path-loads .github/scripts/native_drc_pair.py via REPO_ROOT —
        so the temp tree mirrors both (issue #443): the runner copy is
        shutil.copyfile of the committed one, the pair module is copied to
        the temp REPO_ROOT, and the helper is the STUB_IDENTITY stand-in
        that injects one failure and delegates everything else to the real
        helper. Nothing under the repo's own layout/ is touched."""
        copied_layout = self.root / "layout"
        shutil.copyfile(RUNNER, copied_layout / "run_native_drc.py")
        (copied_layout / "native_drc_identity.py").write_text(
            STUB_IDENTITY.format(fail=fail, real=str(IDENTITY)))
        pair_dst = self.root / ".github" / "scripts" / "native_drc_pair.py"
        pair_dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(LAYOUT.parent / ".github" / "scripts"
                        / "native_drc_pair.py", pair_dst)
        return copied_layout / "run_native_drc.py"

    def test_record_failure_after_publication_is_class_7(self):
        # The binding step runs after the report is published; its failure
        # must not archive the just-published report. The one-sided pair
        # stays in place on purpose, to fail the freshness gate loudly
        # (issue #185's property; coverage added by issue #443).
        runner = self.copied_runner(fail="record")
        r = self.run_runner(runner=runner)
        self.assertEqual(r.returncode, 7)
        self.assertIn("binding the published report failed", r.stderr)
        self.assertIn("injected record failure", r.stderr)
        self.assertEqual(self.pair_exists(), (True, False))
        self.assertEqual(self.seg(), [])
        rep = self.report()
        self.assertEqual(rep["status"], "violations")
        self.assertEqual(rep["provenance"]["input"]["content_hash"],
                         "sha256:" + sha(self.gds_bytes))
        self.assertFalse((self.cd / "native_drc_report.json.tmp").exists())

    def test_validate_failure_after_record_is_class_7(self):
        # record bound the real pair; the self-check failure that follows
        # must leave the just-published pair in place byte for byte — the
        # sidecar written by the delegated record still pins the report
        # exactly, and nothing is segregated (issue #443).
        runner = self.copied_runner(fail="validate")
        r = self.run_runner(runner=runner)
        self.assertEqual(r.returncode, 7)
        self.assertIn("published pair failed its self-check", r.stderr)
        self.assertIn("injected validate failure", r.stderr)
        self.assertEqual(self.pair_exists(), (True, True))
        self.assertEqual(self.seg(), [])
        self.assertEqual(self.sidecar()["status"], "violations")
        self.assertEqual(self.sidecar()["report_sha256"],
                         sha((self.cd / "native_drc_report.json").read_bytes()))
        self.assertEqual(self.validate(), [])

    def seg(self):
        stale = self.cd / "native_drc_stale"
        return sorted(p.name for d in stale.iterdir() for p in d.iterdir()) \
            if stale.is_dir() else []

    def test_failed_rerun_segregates_previous_pair(self):
        # Every pre-publication failure class archives the previous pair
        # byte for byte — including the klt identity probe: a missing $KLT
        # bypassed the branch-local archive calls (issue #435).
        cases = [
            ("deck-crash", {"STUB_RC": "7"}, 6, "failed (exit 7)", {}),
            ("old-version", {"STUB_KLAYOUT_V": "KLayout 0.28.16 x"}, 5,
             "below the required minimum", {}),
            ("missing-klt", {"KLT": str(self.root / "missing-klt")}, 6,
             "could not execute klt", {}),
            ("no-exe", {"KLAYOUT_EXE": str(self.root / "nope" / "klayout")},
             3, "not found", {"klayout_exe": False}),
        ]
        for tag, env, rc, err, kwargs in cases:
            with self.subTest(failure=tag):
                self.seed_pair()
                old_report = (self.cd / "native_drc_report.json").read_bytes()
                old_side = (self.cd / native_drc_identity.NAME).read_bytes()
                r = self.run_runner(env_extra=env, **kwargs)
                self.assertEqual(r.returncode, rc)
                self.assertIn(err, r.stderr)
                self.assertEqual(self.pair_exists(), (False, False))
                self.assertEqual(self.seg(),
                                 ["native_drc_inputs.json",
                                  "native_drc_report.json"])
                kept = sorted((self.cd / "native_drc_stale").rglob("*"))
                bytes_kept = {p.read_bytes() for p in kept if p.is_file()}
                self.assertEqual(bytes_kept, {old_report, old_side})
                shutil.rmtree(self.cd / "native_drc_stale")

    def test_successful_rerun_replaces_pair_without_stale_copies(self):
        self.seed_pair(status="coverage_unknown")
        old_side = self.sidecar()
        old_report = (self.cd / "native_drc_report.json").read_bytes()
        r = self.run_runner()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.pair_exists(), (True, True))
        self.assertEqual(self.sidecar()["report_sha256"],
                         sha((self.cd / "native_drc_report.json").read_bytes()))
        self.assertNotEqual(self.sidecar()["report_sha256"],
                            old_side["report_sha256"])
        self.assertNotEqual((self.cd / "native_drc_report.json").read_bytes(),
                            old_report)
        self.assertEqual(self.sidecar()["status"], "violations")
        self.assertFalse((self.cd / "native_drc_stale").exists())

    def test_stale_staging_is_cleaned_before_a_new_run(self):
        (self.cd / "native_drc_report.json.tmp").write_text("stale")
        r = self.run_runner()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertFalse((self.cd / "native_drc_report.json.tmp").exists())


if __name__ == "__main__":
    unittest.main()
