#!/usr/bin/env python3
"""Record the input identity of an LVS report (issue #130).

    python3 -I layout/lvs_identity.py <cell_dir> <request.json> <report.json> [--publish]

The layout runners pass --publish after klt exits 0 or 3. Bind its staged
report (<report.json>.tmp) and the request it actually read before replacing
the published files. A generated <request.json>.tmp is published as
<request.json>. The sidecar uses the final names. Without --publish,
record the identity of the already published report and request.

The reference and GDS paths are read from the request itself (resolved the
way klt resolves them, relative to the request's directory); nothing is
inferred from filenames. The request is read once: the bytes decoded for
those paths are the bytes request_sha256 digests, so an entry never names
one request's paths and carries another's digest (issue #637).
The sidecar is published atomically (tmp + rename).
It only attests identity; it never changes a report's verdict.
"""
import hashlib, json, os, sys
from pathlib import Path

SCHEMA = "sg13g2-lna.lvs-inputs/1"
NAME = "lvs_inputs.json"


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def main(argv):
    publish = argv[4:] == ["--publish"]
    if len(argv) != 4 and not publish:
        print(__doc__, file=sys.stderr)
        return 2
    cd = Path(argv[1]).resolve()
    req = cd / argv[2]
    req_name = argv[2].removesuffix(".tmp") if publish else argv[2]
    rep_name = argv[3]
    rep = cd / (rep_name + ".tmp" if publish else rep_name)
    req_bytes = req.read_bytes()
    spec = json.loads(req_bytes)
    ref = (req.parent / spec["reference"]["netlist"]).resolve()
    gds = (req.parent / spec["layout"]["file"]).resolve()
    root = cd.parent.parent
    entry = {
        "request": req_name,
        "request_sha256": hashlib.sha256(req_bytes).hexdigest(),
        "reference": os.path.relpath(ref, root),
        "reference_sha256": sha(ref),
        "gds": os.path.relpath(gds, root),
        "gds_sha256": sha(gds),
        "report_sha256": sha(rep),
    }
    # A klayout-runset request (issue #230) names the PDK's own LVS runset:
    # bind its exact bytes too, as the request spells the path. The gate
    # compares this against the report's own provenance.runset, so a later
    # host without the PDK install can still check the binding.
    if isinstance(spec.get("deck_file"), str):
        deck = (req.parent / spec["deck_file"]).resolve()
        try:
            deck_sha = sha(deck)
        except OSError as exc:
            print(f"lvs_identity: cannot hash the runset {spec['deck_file']!r} "
                  f"({exc}); nothing recorded", file=sys.stderr)
            return 1
        entry["deck_file"] = spec["deck_file"]
        entry["deck_sha256"] = deck_sha
    side = cd / NAME
    doc = {"schema": SCHEMA, "reports": {}}
    if side.is_file():
        try:
            old = json.loads(side.read_text())
        except ValueError:
            old = None
        if (isinstance(old, dict) and old.get("schema") == SCHEMA
                and isinstance(old.get("reports"), dict)):
            doc = old
        else:
            # Not silently: the other report's entry is dropped, so the
            # freshness gate will flag it until that report is regenerated.
            print(f"lvs_identity: warning: existing {NAME} is malformed or "
                  f"not schema {SCHEMA}; starting a fresh sidecar (other "
                  f"reports' entries are dropped)", file=sys.stderr)
    doc["reports"][rep_name] = entry
    tmp = cd / (NAME + ".tmp")
    tmp.write_text(json.dumps(doc, indent=2, sort_keys=True) + "\n")
    if publish:
        if req != cd / req_name:
            os.replace(req, cd / req_name)
        os.replace(rep, cd / rep_name)
    os.replace(tmp, side)
    print(f"lvs_identity: recorded {rep_name} in {NAME}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
