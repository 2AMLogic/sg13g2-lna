#!/usr/bin/env python3
"""Audit and freshness check for the T1 item-10 repo-hygiene inventory (issue #217).

T1 item 10 ("Repo hygiene") asks for a README stating what the block is, its
spec table, and how to reproduce every result; a license; and CI that at
minimum keeps the harness and evidence formats valid. `klt` accepts item 10 as
an artifact-anchored generic envelope bound to an audited artifact. That
artifact is `signoff/repo-hygiene/inventory.json`, derived here from the
tracked tree.

Modes
-----
(default) check   Read-only. Recompute the inventory from the tracked tree and
                  fail on any divergence from the committed inventory or
                  envelope. Needs only python3 (stdlib) and `git ls-files`; no klt, PDK or network.
--write           Regenerate the inventory. The envelope for item 10 is
                  emitted only when the audit is complete. An incomplete audit writes nothing and exits 1.

Record format (issue #310): the inventory holds one entry per covered file and
the envelope pins this script -- the hand-maintained declaration of what the
audit covers -- naming the inventory as its records file. Nothing commits a
digest over the whole inventory, so two PRs that each change a different
covered file merge without touching the envelope. See signoff_common.py.

What is checked mechanically is listed in MECHANICAL_CHECKS and is copied into
the inventory. What is NOT checked (that a declared command exits 0, that the
README prose is accurate) is listed in NOT_CHECKED. A command passes or fails
in its own CI job on each commit; this audit attests only that it is declared,
tracked, and run by CI.

Exit status: 0 ok, 1 audit/freshness failure, 2 usage error.
"""

import importlib.util
import os
import re
import sys

# Shared signoff-checker helpers, loaded by explicit path so `python3 -I` works
# (isolated mode does not put the script directory on sys.path). Issues #274
# and #302: check_bindings and the whole main() protocol live in the shared
# module. dont_write_bytecode first: a __pycache__/ write would break this
# checker's own "check mode leaves the tree unchanged" guarantee.
sys.dont_write_bytecode = True
_spec = importlib.util.spec_from_file_location(
    "signoff_common",
    os.path.join(os.path.dirname(os.path.abspath(__file__)), "signoff_common.py"))
_sc = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_sc)
run_item_check, read_bytes, sha256_bytes, tracked = (
    _sc.run_item_check, _sc.read_bytes, _sc.sha256_bytes, _sc.tracked)

ITEM = 10
INVENTORY = "signoff/repo-hygiene/inventory.json"
ENVELOPE = "signoff/repo-hygiene/envelope.json"
# The hand-maintained declaration the envelope pins (issue #310): the tables
# and check lists below live in this script, so the script is the audit's
# declaration, and the inventory is its per-file records.
DECLARATION = ".github/scripts/check-repo-hygiene.py"
WORKFLOW = ".github/workflows/signoff.yml"
README = "README.md"
SPEC = "spec/target-spec.md"
LICENSE = "LICENSE"
BLOCK = "sg13g2-lna"

HYGIENE_FILES = {
    README: "README stating the block, its spec table pointer and the reproduction index",
    LICENSE: "license",
    SPEC: "source of the spec table the README points to",
    WORKFLOW: "CI workflow",
    ".github/scripts/check-repo-hygiene.py": "this audit",
    ".github/scripts/signoff_common.py": "shared helpers this audit and the item-9 audit load",
    ".github/scripts/native_drc_pair.py":
        "the one native-DRC pair check: loaded by path by the layout-freshness "
        "gate and the layout scripts (issue #359), so it is hashed like the "
        "gate that executes it",
    ".github/scripts/inductance_lowfreq.py":
        "the low-frequency inductance extraction: loaded by path by the "
        "layout-freshness gate (issue #359 ruling), so it is hashed like the "
        "gate that executes it",
    ".github/scripts/test-check-repo-hygiene.sh": "this audit's self-test",
}

# (job, exact single-line `run:` command, what it keeps valid)
DECLARED_COMMANDS = [
    ("signoff", ".github/scripts/test-check-signoff.sh", "drift-checker self-test"),
    ("signoff", ".github/scripts/check-signoff.sh", "T1 verdict-of-record format and drift"),
    ("record-citations", ".github/scripts/check-record-citations", "evidence record citations resolve"),
    ("testbench-inventory", "python3 -I .github/scripts/check-testbench-inventory.py", "item-9 inventory freshness"),
    ("netlist-freshness", "python3 -I .github/scripts/check-netlist-freshness", "netlist matches schematic inventory"),
    ("layout-freshness", ".github/scripts/check-layout-freshness", "layout evidence agrees with its provenance"),
    ("layout-freshness", ".github/scripts/test-check-layout-freshness.sh", "layout-freshness gate self-test"),
    ("model-provenance", "sim/models/check_sources.sh", "vendored models match recorded sha256"),
    ("sim-append-only", '.github/scripts/check-sim-append-only --base "$BASE"',
     "committed sim/ evidence is append-only (pull_request and merge_group)"),
    ("signoff", ".github/scripts/test-check-klt-pin.sh", "klt pin checker self-test"),
    ("record-citations", ".github/scripts/test-check-record-citations.sh", "record-citations gate self-test"),
    ("testbench-inventory", ".github/scripts/test-check-testbench-inventory.sh", "testbench-inventory gate self-test"),
    ("characterization-report", ".github/scripts/test-characterization-report.sh", "characterization-report gate self-test"),
    ("artifact-manifests", ".github/scripts/test-check-artifact-manifests.sh", "artifact-manifests gate self-test"),
    ("netlist-freshness", ".github/scripts/test-check-netlist-freshness.sh", "netlist-freshness gate self-test"),
    ("netlist-freshness", ".github/scripts/test-check-floating-nodes.sh", "floating-nodes gate self-test"),
    ("netlist-regen", ".github/scripts/test-check-netlist-regen.sh --require-tools", "netlist-regen gate self-test"),
    ("design-source-audit", ".github/scripts/test-design-source-audit.sh", "design-source audit self-test"),
    ("sim-append-only", ".github/scripts/test-check-sim-append-only.sh", "sim append-only gate self-test"),
    ("model-provenance", ".github/scripts/test-check-model-sources.sh", "model-provenance gate self-test"),
    ("local-checks-drift", ".github/scripts/test-run-local-checks.sh", "local runner mirrors the workflow"),
    ("shell-lint", ".github/scripts/shell-lint.sh", "ShellCheck lint for tracked first-party Bash"),
    ("repo-hygiene", ".github/scripts/test-fixture-setup-failure.sh", "fixture allocation failure self-test"),
    ("repo-hygiene", ".github/scripts/test-check-repo-hygiene.sh", "this audit's self-test"),
    ("repo-hygiene", "python3 -I .github/scripts/check-repo-hygiene.py", "this audit"),
]

MECHANICAL_CHECKS = [
    "every hygiene file (README, LICENSE, spec source, workflow, this audit) is tracked and present, and is hashed",
    "README names the block, has a 'Target specification' section linking spec/target-spec.md and a 'Reproducing the results' section",
    "spec/target-spec.md contains a markdown table with a header, a separator and at least one data row",
    "LICENSE is non-empty",
    "every declared command's script is tracked and present, and is hashed",
    "every declared command appears verbatim as a `run:` command (a single-line `run:` or a block-scalar body line) in its named CI job",
    "the committed inventory equals the recomputed one; the envelope pins this audit's hash and names the inventory as its records file (no digest over the whole inventory is committed, so edits to different covered files merge)",
]

NOT_CHECKED = [
    "that any declared command exits 0: each runs in its own CI job on every commit, and the envelope does not encode that outcome",
    "that README prose is accurate or complete beyond the structural checks above",
    "that CI covers every evidence format the repo holds",
]


def workflow_runs(text):
    """Map job id -> list of `run:` commands. A single-line `run:` contributes
    its command; a block scalar (`run: |` / `run: >`) contributes its
    non-blank, non-comment body lines, trimmed (issue #391: the
    sim-append-only gate resolves its base from the event in a short block
    and ends in the checker invocation). Blank lines inside the block never
    end it (issue #395); only a non-blank dedent does."""
    jobs, cur, in_jobs = {}, None, False
    block_indent = -1
    for line in text.splitlines():
        if re.match(r"^jobs:\s*$", line):
            in_jobs = True
            continue
        if not in_jobs:
            continue
        indent = len(line) - len(line.lstrip(" "))
        if block_indent >= 0:
            if not line.strip():
                continue
            if indent <= block_indent:
                block_indent = -1
            elif not line.strip().startswith("#"):
                jobs[cur].append(line.strip())
                continue
        m = re.match(r"^  ([A-Za-z0-9_-]+):\s*$", line)
        if m:
            cur = m.group(1)
            jobs[cur] = []
            continue
        m = re.match(r"^\s+(?:- )?run:\s+(\S.*?)\s*$", line)
        if m and cur:
            if m.group(1) in ("|", ">", "|-", ">-"):
                block_indent = indent
            else:
                jobs[cur].append(m.group(1))
    return jobs


def has_spec_table(text):
    lines = text.splitlines()
    for i in range(len(lines) - 2):
        if (lines[i].lstrip().startswith("|")
                and re.match(r"^\s*\|[\s:|-]*-[\s:|-]*\|\s*$", lines[i + 1])
                and lines[i + 2].lstrip().startswith("|")):
            return True
    return False


def build(root, audit):
    trk = tracked(root)
    files, scripts = {}, {}
    contents = {}

    def hash_file(rel, why):
        if rel not in trk:
            audit.err("%s is not tracked (%s)" % (rel, why))
            return None
        if not os.path.isfile(os.path.join(root, rel)):
            audit.err("%s is tracked but missing from the checkout (%s)" % (rel, why))
            return None
        if rel not in contents:
            raw = read_bytes(root, rel)
            contents[rel] = (raw, sha256_bytes(raw))
        data, digest = contents[rel]
        return {"sha256": digest, "bytes": len(data), "role": why}

    for rel, why in sorted(HYGIENE_FILES.items()):
        rec = hash_file(rel, why)
        if rec:
            files[rel] = rec

    if README in files:
        text = contents[README][0].decode()
        lines = text.splitlines()
        if not lines or BLOCK not in lines[0]:
            audit.err("README first line does not name the block %r" % BLOCK)
        if not re.search(r"^## Target specification\s*$", text, re.M) or "spec/target-spec.md" not in text:
            audit.err("README lacks a 'Target specification' section linking spec/target-spec.md")
        if not re.search(r"^## Reproducing the results\s*$", text, re.M):
            audit.err("README lacks a 'Reproducing the results' section")
    if SPEC in files and not has_spec_table(contents[SPEC][0].decode()):
        audit.err("%s contains no markdown table (header, separator, data row)" % SPEC)
    if LICENSE in files and not contents[LICENSE][0].decode().strip():
        audit.err("LICENSE is empty")

    jobs = {}
    if WORKFLOW in files:
        jobs = workflow_runs(contents[WORKFLOW][0].decode())
    commands = []
    for job, cmd, keeps in DECLARED_COMMANDS:
        script = next(t for t in cmd.split() if t.startswith((".github/", "sim/")))
        rec = hash_file(script, "script of a declared CI command")
        if rec:
            scripts[script] = rec
        if cmd not in jobs.get(job, []):
            audit.err("declared command %r is not run by CI job %r in %s" % (cmd, job, WORKFLOW))
        commands.append({"job": job, "command": cmd, "script": script, "keeps_valid": keeps})

    if audit.errors:
        return None
    return {
        "schema_version": 1,
        "t1_item": ITEM,
        "block": BLOCK,
        "files": files,
        "command_scripts": dict(sorted(scripts.items())),
        "declared_commands": commands,
        "audit": {
            "verdict": "complete",
            "mechanical_checks": MECHANICAL_CHECKS,
            "not_checked": NOT_CHECKED,
        },
    }


def envelope_for(decl_hash):
    """The item-10 binding envelope (CI-only, see signoff_common.py) for an audit whose declaration hashes to
    `decl_hash` (record format, issue #310): a judgment that pins the audit
    script and names the inventory as its records file. It carries no
    digest of the inventory, which git merges entry by entry."""
    return {
        "kind": "repo-inventory-binding",
        "provenance": {
            "input": {"content_hash": decl_hash, "path": DECLARATION},
            "records": INVENTORY,
        },
        "schema_version": 1,
        "source": "%s via %s" % (INVENTORY, DECLARATION),
        "status": "pass",
        "summary": ("Audited repo-hygiene inventory: README (block, spec-table pointer, reproduction "
                    "index), license and CI workflow are tracked and hashed, and the declared harness "
                    "and evidence-format checks are tracked scripts run by CI. Establishes presence "
                    "and wiring only: not that any command exits 0, not RF compliance, not overall T1."),
        "t1_item": ITEM,
    }


def main(argv):
    # Per-item parts only (issue #302): the audit-freshness-binding protocol
    # is run_item_check in signoff_common.py. Item 10's build converts every
    # late finding into a None return, so it needs no verdict gate of its own.
    return run_item_check(
        argv, item=ITEM, inventory=INVENTORY, envelope=ENVELOPE,
        declaration=DECLARATION, build=build, envelope_for=envelope_for,
        sections=("files", "command_scripts"),
        audit_label="repo-hygiene",
        ok_line=lambda inv, declaration, decl_hash: (
            "OK: repo-hygiene inventory is fresh and bound to item %d (%s pins %s %s)"
            % (ITEM, ENVELOPE, declaration, decl_hash)),
        description=__doc__.split("\n")[0])


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
