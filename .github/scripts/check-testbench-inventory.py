#!/usr/bin/env python3
"""Audit and freshness check for the T1 item-9 testbench inventory (issue #195).

T1 item 9 ("Testbenches shipped") asks that every claimed measurement's
testbench is committed, with a documented cold-start invocation and a pinned
PDK. The evidence the pinned klt can read for it is an artifact-anchored
generic envelope bound to an audited artifact. That artifact is
`signoff/testbench-inventory.json`, derived here from the hand-maintained
coverage index `signoff/testbench-coverage.json`.

Modes
-----
(default) check   Read-only. Recompute the inventory from the tracked tree and
                  the coverage index, and fail on any divergence from the
                  committed inventory or envelope. Needs only python3 (stdlib) and `git ls-files`; no
                  PDK, ngspice, klt or network, and it writes nothing.
--write           Regenerate the inventory. The envelope for item 9 is
                  emitted only when the audit is complete. An incomplete audit writes nothing and exits 1.

Record format (issue #310): the inventory holds one entry per covered file and
the envelope pins the coverage index -- the hand-maintained declaration of what
the audit covers -- naming the inventory as its records file. Nothing commits a
digest over the whole inventory, so two PRs that each change a different
covered file merge without touching the envelope. See signoff_common.py.

What is checked mechanically is listed in MECHANICAL_CHECKS below and is
copied into the inventory. What is NOT checked (that a documented command
actually runs, that the stated classification is right, that the index is not
under-inclusive about prose the scan cannot parse) is listed in the index's
`reviewer_checks` and is the audit reviewer's job. Command text in a README
does not prove execution succeeds.

Exit status: 0 ok, 1 audit/freshness failure, 2 usage error.
"""

import fnmatch
import hashlib
import importlib.util
import json
import os
import re
import shlex
import subprocess
import sys

# Shared signoff-checker helpers, loaded by explicit path so `python3 -I` works
# (isolated mode does not put the script directory on sys.path). Issues #274
# and #302: check_bindings and the whole main() protocol live in the shared
# module. dont_write_bytecode first: a __pycache__/ write would break this
# checker's own "check mode writes nothing" guarantee.
sys.dont_write_bytecode = True
_spec = importlib.util.spec_from_file_location(
    "signoff_common",
    os.path.join(os.path.dirname(os.path.abspath(__file__)), "signoff_common.py"))
_sc = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_sc)
run_item_check, read_bytes, sha256_bytes = (
    _sc.run_item_check, _sc.read_bytes, _sc.sha256_bytes)

ITEM = 9
INDEX = "signoff/testbench-coverage.json"
INVENTORY = "signoff/testbench-inventory.json"
ENVELOPE = "signoff/testbench-inventory.envelope.json"
# The hand-maintained declaration the envelope pins (issue #310): the coverage
# index declares what the audit covers; the inventory is its per-file records.
DECLARATION = INDEX
WORKFLOW = ".github/workflows/signoff.yml"
PDK_JSON = "sim/pdk.json"

CLASSIFICATIONS = {
    "present-dut": "measures the DUT committed today (design/netlist/lna.spice)",
    "historical-dut": "measures a superseded DUT; not reproducible from the current tree",
    "device-characterization": "model-card level device study, no LNA DUT",
    "variant-exploration": "PVT-grid study of non-committed DUT variants (probes)",
    "nominal-exploration": "single-PVT-cell study, not a PVT result",
    "data-only-derivation": "derived from committed data; no new simulation",
}
RESULT_STATUS = {"published", "superseded", "none-blocked", "none-unrun"}
ROLE_KEYS = (
    "bench_templates",
    "bench_generators",
    "runners",
    "reducers",
    "derivations",
    "replay_checks",
    "published_views",
    "docs",
)
EVIDENCE_DIRS = ("records", "corners", "netlist-snapshots", "views")
STD_ID = re.compile(r"(?<![0-9A-Za-z])\d{8}-\d{6}-[0-9a-f]{7,40}(?![0-9A-Za-z])")
# "sim/<slug>/" mentions; a sibling repo's path ("other-repo/sim/x/") is not ours.
SIM_MENTION = re.compile(r"(?<![A-Za-z0-9_-]/)(?<![A-Za-z0-9_.-])sim/([A-Za-z0-9_][A-Za-z0-9_.-]*)/")

MECHANICAL_CHECKS = [
    "the coverage index parses and every claim carries the required fields and a known classification",
    "every listed path is a tracked, existing file (a listed file invoked as "
    "a cold-start command's bare command word is mode 100755)",
    "every sim/<dir>/ is an indexed family or an explicitly named support directory",
    "every tracked non-evidence file in an indexed family is listed by a claim or excluded with a reason",
    "every tracked record, view, corners and netlist-snapshots id in an indexed family belongs to a claim",
    "sim/<slug>/ mentions and standard record ids in the declared claim sources resolve to the index",
    "no tracked bench-like file outside sim/ exists unless excluded with a reason",
    "each bench template is referenced by name from a listed runner, reducer or generator of its claim",
    "each cold-start command appears verbatim in its named document and names a listed runner, reducer, derivation or replay path",
    "each data-only derivation names source claims that exist and have records",
    "every listed input, shared input and record file is hashed (sha256); corner and snapshot trees get a git-blob digest",
    "the PDK pin and the grader pin are read from sim/pdk.json and the workflow",
    "the committed inventory equals the recomputed one byte for byte",
    "the envelope pins the coverage index by hash and names the inventory as its records file (no digest over the whole inventory is committed, so edits to different covered files merge)",
]


def git_ls_files(root):
    """Return {path: (mode, blob)} for the index, via `git ls-files -s -z`."""
    try:
        out = subprocess.run(
            ["git", "-C", root, "ls-files", "-s", "-z"],
            check=True,
            capture_output=True,
        ).stdout
    except (OSError, subprocess.CalledProcessError) as exc:
        raise SystemExit("ERROR: cannot list tracked files in %s: %s" % (root, exc))
    files = {}
    for rec in out.decode("utf-8", errors="surrogateescape").split("\0"):
        if not rec:
            continue
        meta, _, path = rec.partition("\t")
        mode, blob, _stage = meta.split()
        files[path] = (mode, blob)
    return files


def norm_ws(text):
    """Join backslash continuations and collapse whitespace."""
    text = re.sub(r"\\\s*\n", " ", text)
    return " ".join(text.split())


def command_word(cmd, *, normalized=False):
    """First word of a cold-start command, after skipping leading VAR=val
    environment assignments. Quote-aware: 'V="a b" prog' is one assignment
    token followed by the command, not a stray 'a' fragment between them
    (whitespace normalization would otherwise split the quoted value). The
    word returned is what a shell would exec, so a path here names the file
    directly; an interpreter word (python3, bash, ...) means the file after
    it is only an argument and need not carry the executable bit."""
    text = cmd if normalized else norm_ws(cmd)
    try:
        tokens = shlex.split(text)
    except ValueError:
        tokens = text.split()
    for tok in tokens:
        if re.match(r"[A-Za-z_][A-Za-z0-9_]*=", tok):
            continue
        return tok
    return None


def matching_paths(t, files):
    """Listed paths matching a command token: the one predicate every
    cold-start command check shares. An exact listed path, a directory
    prefix of one, or -- for a bare command word, which a shell resolves
    through PATH -- a listed path's basename."""
    return [
        f
        for f in files
        if f == t
        or f.startswith(t.rstrip("/") + "/")
        or ("/" not in t and f.endswith("/" + t))
    ]


def load_json(audit, rel, what, read_fn):
    try:
        return json.loads(read_fn(rel))
    except FileNotFoundError:
        audit.err("%s: missing %s" % (what, rel))
    except ValueError as exc:
        audit.err("%s: %s is not valid JSON (%s)" % (what, rel, exc))
    return None


def id_matches(basename, ident):
    return (
        basename == ident
        or basename.startswith(ident + ".")
        or basename.startswith(ident + "-")
    )


def index_tracked(tracked):
    """Partition tracked paths in one pass over the git index."""
    sim_dirs = set()
    by_family = {}
    evidence_text_ids = set()
    seen_evidence_segs = set()
    outside_sim = []
    for path in tracked:
        if path.startswith("sim/"):
            parts = path.split("/")
            if len(parts) < 3:
                continue
            fam = parts[1]
            sim_dirs.add(fam)
            bucket = by_family.setdefault(
                fam,
                {
                    "non_evidence": [],
                    "records": [],
                    "views": [],
                    "corners": {},
                    "netlist-snapshots": {},
                    "seen": set(),
                },
            )
            rest_parts = parts[2:]
            kind = rest_parts[0]
            if kind not in EVIDENCE_DIRS:
                bucket["non_evidence"].append((path, "/".join(rest_parts)))
            else:
                if len(rest_parts) >= 2 and rest_parts[1] not in seen_evidence_segs:
                    seen_evidence_segs.add(rest_parts[1])
                    evidence_text_ids.update(STD_ID.findall(rest_parts[1]))
                if kind in ("records", "views") and len(rest_parts) == 2:
                    bucket[kind].append((rest_parts[1], path))
                    bucket["seen"].add((kind, rest_parts[1]))
                elif kind in ("corners", "netlist-snapshots") and len(rest_parts) >= 3:
                    bucket[kind].setdefault(rest_parts[1], []).append(path)
                    bucket["seen"].add((kind, rest_parts[1]))
        elif not path.startswith((".loom/", ".agents/", ".claude/")):
            outside_sim.append(path)
    return {
        "sim_dirs": sorted(sim_dirs),
        "by_family": by_family,
        "evidence_text_ids": evidence_text_ids,
        "outside_sim": sorted(outside_sim),
    }


def evidence_files(by_family, family, ident):
    """Tracked evidence paths of one family that belong to one record id."""
    bucket = by_family.get(family)
    if bucket is None:
        return {"records": [], "views": [], "corners": [], "netlist-snapshots": []}
    return {
        "records": [path for base, path in bucket["records"] if id_matches(base, ident)],
        "views": [path for base, path in bucket["views"] if id_matches(base, ident)],
        "corners": list(bucket["corners"].get(ident, ())),
        "netlist-snapshots": list(bucket["netlist-snapshots"].get(ident, ())),
    }


def claim_paths(claim):
    paths = []
    for key in ROLE_KEYS:
        paths.extend(claim.get(key, []))
    return paths


def build(root, audit):
    """Recompute the inventory. Findings go to audit.errors."""
    raw_cache = {}
    text_cache = {}
    norm_doc_cache = {}

    def raw_of(rel):
        if rel not in raw_cache:
            raw_cache[rel] = read_bytes(root, rel)
        return raw_cache[rel]

    def text_of(rel):
        """Lenient decode: this audit scans prose documents for their documented
        invocations, so one undecodable byte must not abort it."""
        if rel not in text_cache:
            text_cache[rel] = raw_of(rel).decode("utf-8", errors="replace")
        return text_cache[rel]

    def norm_doc_of(rel):
        if rel not in norm_doc_cache:
            norm_doc_cache[rel] = norm_ws(text_of(rel))
        return norm_doc_cache[rel]

    tracked = git_ls_files(root)
    index = load_json(audit, INDEX, "coverage index", text_of)
    if index is None:
        return None
    if index.get("schema_version") != 1 or index.get("t1_item") != ITEM:
        audit.err("coverage index: need schema_version 1 and t1_item %d" % ITEM)
        return None

    for need in (
        "audit_scope",
        "claim_sources",
        "reviewer_checks",
        "open_gaps",
        "shared_input_groups",
        "support_dirs",
        "families",
        "claims",
        "excluded_bench_like_paths",
    ):
        if need not in index:
            audit.err("coverage index: missing top-level key %r" % need)
    if audit.errors:
        return None

    groups = index["shared_input_groups"]
    families = index["families"]
    claims = index["claims"]
    claim_ids = [c.get("id") for c in claims]
    if len(set(claim_ids)) != len(claim_ids):
        audit.err("coverage index: duplicate claim ids")
    by_id = {c.get("id"): c for c in claims}

    needed_files = set()  # paths hashed into the inventory

    def need_path(rel, owner):
        if rel not in tracked:
            audit.err("%s: %s is not a tracked file" % (owner, rel))
            return False
        if not os.path.isfile(os.path.join(root, rel)):
            audit.err("%s: %s is tracked but absent from the work tree" % (owner, rel))
            return False
        needed_files.add(rel)
        return True

    # ---- shared groups
    for gname, group in groups.items():
        if not group.get("why"):
            audit.err("shared group %s: needs a 'why'" % gname)
        for rel in group.get("paths", []):
            need_path(rel, "shared group %s" % gname)

    # ---- sim/ directory coverage
    idx = index_tracked(tracked)
    by_family = idx["by_family"]
    sim_dirs = idx["sim_dirs"]
    for d in sim_dirs:
        if d not in families and d not in index["support_dirs"]:
            audit.err(
                "sim/%s/ is neither an indexed measurement family nor a named support "
                "directory: a new measurement family must be classified in %s" % (d, INDEX)
            )
    for fam in families:
        if fam not in sim_dirs:
            audit.err("family %s is indexed but sim/%s/ has no tracked files" % (fam, fam))
    for d, reason in index["support_dirs"].items():
        if not reason:
            audit.err("support dir %s: needs a reason" % d)

    # ---- per-claim structure and paths
    claim_files = {}
    for claim in claims:
        cid = claim.get("id", "<no id>")
        for req in ("id", "family", "classification", "result_status", "summary",
                    "dut", "cold_start", "tool_pins", "limitations", "record_ids"):
            if req not in claim:
                audit.err("claim %s: missing field %r" % (cid, req))
        if claim.get("classification") not in CLASSIFICATIONS:
            audit.err("claim %s: unknown classification %r" % (cid, claim.get("classification")))
        if claim.get("result_status") not in RESULT_STATUS:
            audit.err("claim %s: unknown result_status %r" % (cid, claim.get("result_status")))
        if claim.get("family") not in families:
            audit.err("claim %s: family %r is not indexed" % (cid, claim.get("family")))
        for g in claim.get("shared", []):
            if g not in groups:
                audit.err("claim %s: unknown shared group %r" % (cid, g))
        for rel in claim_paths(claim):
            need_path(rel, "claim %s" % cid)
        claim_files[cid] = set(claim_paths(claim))
        if not claim.get("docs"):
            audit.err("claim %s: lists no documentation file" % cid)
        deriv = claim.get("classification") == "data-only-derivation"
        if deriv:
            if not claim.get("derives_from"):
                audit.err("claim %s: a data-only derivation must name derives_from claims" % cid)
            for src in claim.get("derives_from", []):
                if src not in by_id:
                    audit.err("claim %s: derives_from %r is not a claim" % (cid, src))
                elif not by_id[src].get("record_ids"):
                    audit.err("claim %s: source claim %s has no records" % (cid, src))
            if not (claim.get("derivations") or claim.get("reducers")):
                audit.err("claim %s: a derivation needs a derivation/reducer file" % cid)
        else:
            if not (claim.get("bench_templates") or claim.get("bench_generators")):
                audit.err("claim %s: no bench template or generator listed" % cid)
            if not claim.get("runners"):
                audit.err("claim %s: no runner listed" % cid)
        if claim.get("classification") == "historical-dut" and not claim.get("revision_note"):
            audit.err("claim %s: a historical DUT needs a revision_note (reproduction route)" % cid)
        if not claim.get("cold_start"):
            audit.err("claim %s: no cold-start command" % cid)
        else:
            want = "replay" if deriv else "run"
            if not any(c.get("kind") == want for c in claim["cold_start"]):
                audit.err("claim %s: needs a documented %r cold-start entry" % (cid, want))
        if claim.get("dut") not in ("present", "historical", "none"):
            audit.err("claim %s: dut must be present, historical or none" % cid)
        if claim.get("dut") == "present" and "dut-netlist" not in claim.get("shared", []):
            audit.err("claim %s: a present-DUT claim must hash the dut-netlist shared group" % cid)
        if claim.get("dut") == "historical" and claim.get("classification") != "historical-dut":
            audit.err("claim %s: dut=historical requires classification historical-dut" % cid)
        if claim.get("classification") == "historical-dut" and claim.get("dut") == "present":
            audit.err("claim %s: a historical-DUT claim cannot have dut=present" % cid)

    # ---- bench templates are referenced by a runner/reducer/generator of the claim
    for claim in claims:
        cid = claim.get("id", "<no id>")
        refs = []
        for key in ("runners", "reducers", "bench_generators", "derivations"):
            refs.extend(p for p in claim.get(key, []) if p in tracked and os.path.isfile(os.path.join(root, p)))
        ref_text = "\n".join(text_of(p) for p in refs)
        for tmpl in claim.get("bench_templates", []):
            if tmpl in tracked and os.path.basename(tmpl) not in ref_text:
                audit.err(
                    "claim %s: bench %s is not referenced by any listed runner/reducer/generator"
                    % (cid, tmpl)
                )

    # ---- cold-start commands
    for claim in claims:
        cid = claim.get("id", "<no id>")
        listed = claim_files[cid]
        for cs in claim.get("cold_start", []):
            cmd, doc = cs.get("command"), cs.get("doc")
            if not cmd or not doc or not cs.get("needs"):
                audit.err("claim %s: cold_start entries need command, doc and needs" % cid)
                continue
            if doc not in listed:
                audit.err("claim %s: cold-start doc %s is not among its listed docs" % (cid, doc))
            norm_cmd = norm_ws(cmd)
            if doc in tracked and os.path.isfile(os.path.join(root, doc)):
                if norm_cmd not in norm_doc_of(doc):
                    audit.err(
                        "claim %s: documented invocation not found in %s: %s" % (cid, doc, cmd)
                    )
            if cs.get("kind") not in ("run", "replay"):
                audit.err("claim %s: cold_start kind must be 'run' or 'replay'" % cid)
            cmd_paths = [
                t for t in norm_cmd.split()
                if "/" in t or t.endswith((".py", ".sh"))
            ]
            code = [f for f in listed if f not in claim.get("docs", [])]
            hits = [t for t in cmd_paths if matching_paths(t, code)]
            if not hits:
                audit.err(
                    "claim %s: cold-start command does not name a listed runner/reducer/"
                    "derivation/replay path: %s" % (cid, cmd)
                )
            # An `env VAR=val x.sh` wrapper leaves `env` as the command word,
            # which resolves to no listed file, so the wrapped file stays
            # unguarded here; no claim documents that form. A bare command
            # word resolves by basename (matching_paths): enforce the bit on
            # its unique listed match, skip when the basename is ambiguous.
            word = command_word(norm_cmd, normalized=True)
            resolved = matching_paths(word, code) if word else []
            if len(resolved) == 1:
                path = resolved[0]
                if path in tracked and tracked[path][0] != "100755":
                    audit.err(
                        "claim %s: %s is invoked directly but is not executable"
                        % (cid, path)
                    )

    # ---- family file accountability
    all_listed = set().union(*claim_files.values()) if claim_files else set()
    for fam, fmeta in families.items():
        globs = fmeta.get("unaccounted_ok", [])
        for g in globs:
            if not g.get("glob") or not g.get("reason"):
                audit.err("family %s: unaccounted_ok entries need glob and reason" % fam)
        readme = fmeta.get("readme")
        if readme not in all_listed:
            audit.err("family %s: readme %s is not listed in any claim's docs" % (fam, readme))
        bucket = by_family.get(fam)
        if bucket is None:
            continue
        for path, rest in sorted(bucket["non_evidence"]):
            if path in all_listed:
                continue
            if any(fnmatch.fnmatchcase(rest, g.get("glob", "")) for g in globs):
                continue
            audit.err(
                "family %s: tracked file %s is in no claim and not excluded: a new bench, "
                "runner or reducer must be indexed" % (fam, path)
            )

    # ---- evidence id accountability
    ids_by_family = {}
    for claim in claims:
        ids_by_family.setdefault(claim.get("family"), set()).update(claim.get("record_ids", []))
    for fam in families:
        bucket = by_family.get(fam)
        seen = bucket["seen"] if bucket is not None else ()
        for kind, name in sorted(seen):
            ok = any(
                id_matches(name, i) or (kind in ("corners", "netlist-snapshots") and name == i)
                for i in ids_by_family.get(fam, ())
            )
            if not ok:
                audit.err(
                    "family %s: %s/%s belongs to no claim's record_ids: a new record must be indexed"
                    % (fam, kind, name)
                )
    ev_by_key = {}
    for claim in claims:
        cid = claim.get("id", "<no id>")
        fam = claim.get("family")
        for ident in claim.get("record_ids", []):
            key = (fam, ident)
            if key not in ev_by_key:
                ev_by_key[key] = evidence_files(by_family, fam, ident)
            ev = ev_by_key[key]
            if not (ev["records"] or ev["views"] or ev["corners"] or ev["netlist-snapshots"]):
                audit.err("claim %s: record id %s has no tracked evidence" % (cid, ident))
            for rel in ev["records"] + ev["views"]:
                need_path(rel, "claim %s record" % cid)

    # ---- claim sources: sim/<slug>/ mentions and record ids
    known_slugs = set(families) | set(index["support_dirs"])
    all_ids = set()
    for ids in ids_by_family.values():
        all_ids |= ids
    evidence_text_ids = idx["evidence_text_ids"]
    for src in index["claim_sources"]:
        if not need_path(src, "claim source"):
            continue
        text = text_of(src)
        for slug in sorted(set(SIM_MENTION.findall(text))):
            if slug not in known_slugs and slug not in ("README.md", "pdk.json", "env.sh"):
                audit.err(
                    "claim source %s mentions sim/%s/, which is not an indexed family or support dir"
                    % (src, slug)
                )
        for ident in sorted(set(STD_ID.findall(text))):
            if ident in evidence_text_ids and ident not in all_ids:
                audit.err(
                    "claim source %s cites record %s, which exists in sim/ but no claim lists it"
                    % (src, ident)
                )

    # ---- bench-like files outside sim/
    excl = index["excluded_bench_like_paths"]
    for path in idx["outside_sim"]:
        base = os.path.basename(path)
        if (base.startswith("tb_") or base.endswith(".spice.tmpl") or base.startswith("run_")) \
                and path not in excl:
            audit.err(
                "tracked bench-like file %s is outside sim/ and not excluded in the index" % path
            )
    for path, reason in excl.items():
        if path not in tracked:
            audit.err("excluded bench-like path %s is not tracked" % path)
        if not reason:
            audit.err("excluded bench-like path %s: needs a reason" % path)

    # ---- pins
    pins = {}
    pdk = load_json(audit, PDK_JSON, "pdk pin", text_of)
    if pdk is not None:
        for k in ("release_tag", "variant", "source"):
            if not pdk.get(k):
                audit.err("%s lacks %r" % (PDK_JSON, k))
        pins["pdk"] = {
            "file": PDK_JSON,
            "release_tag": pdk.get("release_tag"),
            "variant": pdk.get("variant"),
            "source": pdk.get("source"),
            "ngspice_actually_used": (pdk.get("device_models_used_by_this_repo_so_far") or {}).get(
                "ngspice_actually_used"
            ),
        }
        needed_files.add(PDK_JSON)
    try:
        m = re.search(r"klayout-tools==([0-9][0-9.]*)", text_of(WORKFLOW))
    except FileNotFoundError:
        m = None
    if m is None:
        audit.err("cannot read the pinned klt release from %s" % WORKFLOW)
    else:
        pins["grader"] = {"tool": "klayout-tools", "version": m.group(1), "source": WORKFLOW}

    # ---- hashes
    files = {}
    for rel in sorted(needed_files):
        if rel in tracked and os.path.isfile(os.path.join(root, rel)):
            files[rel] = sha256_bytes(raw_of(rel))

    def tree_digest(paths):
        rows = sorted((p, tracked[p][1]) for p in paths)
        h = hashlib.sha256()
        for p, blob in rows:
            h.update(("%s %s\n" % (blob, p)).encode())
        return {"files": len(rows), "git_blob_digest": "sha256:" + h.hexdigest()}

    out_claims = []
    for claim in claims:
        fam = claim.get("family")
        entry = {
            k: claim[k]
            for k in sorted(claim)
            if k not in ("record_ids",)
        }
        entry["records"] = []
        for ident in claim.get("record_ids", []):
            ev = ev_by_key[(fam, ident)]
            entry["records"].append(
                {
                    "id": ident,
                    "published_files": sorted(ev["records"] + ev["views"]),
                    "corners": tree_digest(ev["corners"]),
                    "netlist_snapshots": tree_digest(ev["netlist-snapshots"]),
                }
            )
        out_claims.append(entry)

    audit_block = {
        "scope": index["audit_scope"],
        "claim_sources": index["claim_sources"],
        "classification_legend": CLASSIFICATIONS,
        "mechanical_checks": MECHANICAL_CHECKS,
        "reviewer_checks": index["reviewer_checks"],
        "open_gaps": index["open_gaps"],
        "verdict": "complete" if not audit.errors and not index["open_gaps"] else "incomplete",
        "establishes": (
            "that the benches, runners, reducers, pins and documented cold-start invocations "
            "of the declared scope are committed, hashed and cross-referenced. It does not "
            "establish that any command succeeds, RF compliance, or overall T1."
        ),
    }
    return {
        "schema_version": 1,
        "t1_item": ITEM,
        "kind": "testbench-inventory",
        "pins": pins,
        "audit": audit_block,
        "shared_input_groups": groups,
        "families": {
            f: {"readme": m["readme"], "unaccounted_ok": m.get("unaccounted_ok", [])}
            for f, m in sorted(families.items())
        },
        "support_dirs": index["support_dirs"],
        "excluded_bench_like_paths": excl,
        "claims": out_claims,
        "files": files,
    }


def envelope_for(decl_hash):
    """The item-9 binding envelope (CI-only, see signoff_common.py) for an audit whose coverage index hashes to
    `decl_hash` (record format, issue #310): a judgment that pins the index
    and names the inventory as its records file. It carries no digest of the
    inventory, which git merges entry by entry."""
    return {
        "schema_version": 1,
        "kind": "repo-inventory-binding",
        "status": "pass",
        "t1_item": ITEM,
        "summary": (
            "Audited testbench inventory for the published measurement scope: benches, runners, "
            "reducers, pins and documented cold-start invocations are committed, hashed and "
            "cross-referenced. Establishes shipped benches only: not that any command succeeds, "
            "not RF compliance, not overall T1."
        ),
        "source": "signoff/testbench-inventory.json via .github/scripts/check-testbench-inventory.py",
        "provenance": {
            "input": {"path": DECLARATION, "content_hash": decl_hash},
            "records": INVENTORY,
        },
    }


def incomplete_verdict_gate(inv):
    """Item-9-only pre-render refusal for run_item_check (issue #302).

    An audit block whose verdict is "incomplete" — declared open gaps, or
    findings raised late in build() that cannot abort the inventory — must
    neither pass nor emit a pass envelope. Prints its own findings and
    returns True to refuse the run.
    """
    if inv["audit"]["verdict"] == "complete":
        return False
    for g in inv["audit"]["open_gaps"]:
        print("AUDIT: open gap: %s" % g, file=sys.stderr)
    print("FAIL: audit verdict is incomplete (open gaps declared); no pass emitted", file=sys.stderr)
    return True


def main(argv):
    # Per-item parts only (issue #302): the audit-freshness-binding protocol
    # is run_item_check in signoff_common.py; this item adds the verdict gate.
    return run_item_check(
        argv, item=ITEM, inventory=INVENTORY, envelope=ENVELOPE,
        declaration=DECLARATION, build=build, envelope_for=envelope_for,
        sections=("files",),
        audit_label="testbench inventory",
        ok_line=lambda inv, declaration, decl_hash: (
            "OK: testbench inventory is fresh (%d claims, %d hashed files) and its envelope pins %s"
            % (len(inv["claims"]), len(inv["files"]), declaration)),
        stale_context=" and %s" % INDEX,
        gate=incomplete_verdict_gate,
        description=__doc__.split("\n")[0])


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
