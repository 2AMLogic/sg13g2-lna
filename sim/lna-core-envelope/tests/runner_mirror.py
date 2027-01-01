"""Offline harness for run_core_envelope_campaign.sh: a mirror of the repository
whose sim/lna-core-envelope code is a COPY with private corners/,
netlist-snapshots/ and records/ directories, and a stub `klt` on a private PATH.
No fleet, no simulator, no PDK: every report the stub answers with comes from
the test (committed live reports, or tests/synthetic_reports.py fixtures).

The stub logs each `klt sim` call's request path to $STUB_LOG and prints
$STUB_REPORTS/<request-stem>.report.json, exiting with the status in
$STUB_REPORTS/<request-stem>.rc (0 when there is no such file). With
$STUB_SLEEP_S set it first sleeps that many seconds, standing in for a job.
STUB_INTERRUPT_STEM simulates a killed runner after a request writes its report.
"""
import hashlib
import importlib.util
import json
import shutil
import subprocess
import tempfile
from pathlib import Path

import synthetic_reports as syn

HERE = Path(__file__).resolve().parent
EXP = HERE.parent
SIM = EXP.parent
REPO = SIM.parent

STUB = """#!/usr/bin/env bash
if [[ "$1" == "--version" ]]; then echo "klt 0.9.0"; exit 0; fi
[[ "$1" == sim ]] || exit 2
echo "$2" >> "${STUB_LOG}"
if [[ -n "${STUB_SLEEP_S:-}" ]]; then python3 -c "import time; time.sleep(${STUB_SLEEP_S})"; fi
request="${2##*/}"
stem="${request%.request.json}"
cat "${STUB_REPORTS}/${stem}.report.json"
if [[ "${STUB_INTERRUPT_STEM:-}" == "${stem}" ]]; then kill -KILL "${PPID}"; fi
rc=0
[[ -f "${STUB_REPORTS}/${stem}.rc" ]] && rc="$(cat "${STUB_REPORTS}/${stem}.rc")"
exit "${rc}"
"""

# Everything the runner and its python helpers call; nothing else is on PATH,
# so a test can never reach a real klt.
TOOLS = ("bash", "basename", "cat", "cp", "date", "dirname", "git", "grep", "head",
         "mkdir", "mktemp", "mv", "python3", "rm", "wc")


def generator(exp):
    """Load the generator from the mirror so relative model paths match the runner."""
    spec = importlib.util.spec_from_file_location("core_envelope_campaign", exp / "core_envelope_campaign.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def committed(pattern):
    """The committed paths under this experiment matching `pattern`."""
    return sorted(EXP.glob(pattern))


def restamp(report, committed_deck, fresh_deck):
    """Point `report`, a test's copy of a committed live report, at the deck the
    generator writes today. Committed decks name the wrong file on their `* DUT:`
    comment line (README.md, "Provenance"), so today's deck hashes differently.
    Refused unless the report belongs to the committed deck and the two decks
    differ on that one line only."""
    old, new = Path(committed_deck).read_bytes(), Path(fresh_deck).read_bytes()
    doc = json.loads(Path(report).read_text())
    if doc["environment"]["netlist_sha256"] != hashlib.sha256(old).hexdigest():
        raise AssertionError(f"{Path(report).name} is not a report of {committed_deck}")
    a, b = old.splitlines(), new.splitlines()
    diff = [pair for pair in zip(a, b) if pair[0] != pair[1]]
    if len(a) != len(b) or len(diff) != 1 or not all(ln.startswith(b"* DUT: ") for ln in diff[0]):
        raise AssertionError(f"{Path(fresh_deck).name}: differs from the committed deck beyond its DUT comment")
    doc["environment"]["netlist_sha256"] = hashlib.sha256(new).hexdigest()
    Path(report).write_text(json.dumps(doc))


class Mirror:
    def __init__(self):
        self.tmp = tempfile.TemporaryDirectory()
        # Match the runner's physical paths when computing relative model includes.
        root = Path(self.tmp.name).resolve()
        self.root = root
        # Top level is linked, except sim/ (rebuilt below) and the VCS/loom dirs.
        for e in REPO.iterdir():
            if e.name not in ("sim", ".git", ".loom"):
                (root / e.name).symlink_to(e)
        (root / "sim").mkdir()
        for e in SIM.iterdir():
            if e.name not in ("lna-core-envelope", "lna-characterization", "tools"):
                (root / "sim" / e.name).symlink_to(e)

        def mirror(src, dst, own=()):
            dst.mkdir()
            for e in src.iterdir():
                if e.name in own or e.name == "__pycache__":
                    continue
                if e.is_file() and e.suffix in (".py", ".sh"):
                    shutil.copy(e, dst / e.name)
                else:
                    (dst / e.name).symlink_to(e)

        # Code is copied, so a module's own location is the mirror and the
        # output directories of this experiment are the mirror's own.
        mirror(SIM / "lna-characterization", root / "sim" / "lna-characterization")
        mirror(SIM / "tools", root / "sim" / "tools")
        self.exp = root / "sim" / "lna-core-envelope"
        mirror(EXP, self.exp, own=("corners", "netlist-snapshots", "records", "tests"))
        # TMPDIR can be mounted noexec. Only the stub needs an executable
        # filesystem, so it lives beside this file for the test's lifetime.
        self.exec_tmp = tempfile.TemporaryDirectory(dir=HERE)
        self.bindir = Path(self.exec_tmp.name)
        for name in TOOLS:
            (self.bindir / name).symlink_to(shutil.which(name))
        (self.bindir / "klt").write_text(STUB)
        (self.bindir / "klt").chmod(0o755)
        self.log = root / "stub.log"
        self.reports = root / "stub-reports"
        self.reports.mkdir()

    def close(self):
        self.exec_tmp.cleanup()
        self.tmp.cleanup()

    def env(self, **extra):
        env = {"KLT_SIM_BACKEND": "batch", "PATH": str(self.bindir), "STUB_LOG": str(self.log),
               "STUB_REPORTS": str(self.reports)}
        env.update({k: str(v) for k, v in extra.items()})
        return env

    def run(self, *args, record_id=None, gate=True, **extra):
        """Run the mirrored runner once. -> (CompletedProcess, [request stems
        the stub was asked for during THIS invocation])."""
        if self.log.exists():
            self.log.unlink()
        env = self.env(**extra)
        if record_id is not None:
            env["CORE_ENV_RECORD_ID"] = record_id
        if gate:
            env["CORE_ENV_GATE_VERDICT"] = str(committed("corners/gate-20261207-065843-*/gate-verdict.json")[0])
        r = subprocess.run(["bash", str(self.exp / "run_core_envelope_campaign.sh"), *args],
                           env=env, capture_output=True, text=True, timeout=600, cwd=self.root)
        calls = [Path(c).name.replace(".request.json", "") for c in
                 self.log.read_text().splitlines()] if self.log.exists() else []
        return r, calls

    def corners(self, record_id):
        return self.exp / "corners" / record_id

    def reducer_text(self):
        """The mirrored reducer's source, which a test may patch (e.g. to record
        a band ratification) and restore with set_reducer_text."""
        return (self.exp / "reduce_core_envelope_campaign.py").read_text()

    def set_reducer_text(self, text):
        (self.exp / "reduce_core_envelope_campaign.py").write_text(text)

    def campaign_reports(self, client="0.9.0"):
        """Fill the stub's report directory for the campaign set: the four
        control requests answer with the committed live control replay (runner
        and client klt `client`), every other request with a
        synthetic_reports.py fixture whose `synthetic_fixture` flag is removed,
        so the runner treats the whole set as collected fleet output. The
        invented numbers stay inside the mirror's private records/."""
        snap = generator(self.exp).generate("stub-src", "campaign", self.exp)
        syn.write_reports(snap, self.reports, client="klt " + client, runner=client)
        for rep in committed("corners/control-20261207-070842-840bead5/grid__s_ctrl_a8__ideal__*.report.json"):
            shutil.copyfile(rep, self.reports / rep.name)
            deck = rep.name.replace(".report.json", ".spice")
            restamp(self.reports / rep.name, EXP / "netlist-snapshots" / rep.parent.name / deck, snap / deck)
        for rep in self.reports.glob("*.report.json"):
            doc = json.loads(rep.read_text())
            if doc.get("synthetic_fixture"):
                del doc["synthetic_fixture"]
                rep.write_text(json.dumps(doc))
        return snap
