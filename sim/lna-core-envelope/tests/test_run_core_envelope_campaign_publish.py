"""Offline tests of the publication hold, the resume path and `publish` in
run_core_envelope_campaign.sh, on the runner_mirror harness: a stub `klt` (no
fleet, no simulator) answers the four control requests with the committed live
control replay and every other request with a synthetic_reports.py fixture.
The invented numbers never leave the mirror's private records/.

The op-convergence band is ratified in the reducer's source (operator ruling
of 2026-12-10), so a complete campaign publishes. The hold stays in force for
an unratified band, which these tests produce by putting `OP_BAND_RATIFIED =
False` back into the mirrored copy of the reducer.

Scenario A, record `held` (collected in the class fixture under that
unratified copy):
  paused after 3 requests -> re-run without CORE_ENV_RESUME refused -> resumed
  to a complete campaign -> PUBLICATION HELD -> `publish` refuses while the
  band is unratified -> with the ruling the source records, `publish` releases.
Scenario B, record `failed`: the first request exits non-zero with a complete
report, stops the run, and is re-submitted alone on resume.
Scenario C, record `cut`: a paused collection whose first report is truncated,
as a killed session leaves it; resume re-submits exactly that request.
Scenario D, record `ratified`: a complete campaign collected under the
ratified source publishes straight from `campaign`.
"""
import json
import shutil
import unittest
from pathlib import Path

import runner_mirror as rm

SUFFIXES = ("cells.csv", "split.csv", "summary.json", "summary.md")
PROPOSED = "OP_BAND_RATIFIED = False"
RATIFIED = "OP_BAND_RATIFIED = True"
FIRST = "grid__s_ctrl_a8__ideal__noise"   # first request in submission order


def glob_names(pattern, directory):
    return sorted(p.name for p in Path(directory).glob(pattern))


def published(mirror, record_id):
    return glob_names(f"{record_id}-*", mirror.exp / "records")


class Unratified:
    """Context: the mirrored reducer as it stood before the ruling was recorded."""

    def __init__(self, mirror):
        self.mirror = mirror

    def __enter__(self):
        self.text = self.mirror.reducer_text()
        if self.text.count(RATIFIED) != 1:
            raise AssertionError("the reducer must state OP_BAND_RATIFIED exactly once")
        self.mirror.set_reducer_text(self.text.replace(RATIFIED, PROPOSED))
        return self.text

    def __exit__(self, *exc):
        self.mirror.set_reducer_text(self.text)
        return False


class HeldCampaign(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.m = rm.Mirror()
        cls.addClassCleanup(cls.m.close)
        cls.man = json.loads((cls.m.campaign_reports() / "campaign-manifest.json").read_text())
        # The runner submits in filename order, which is not the manifest's.
        cls.all_stems = sorted(r["stem"] for r in cls.man["requests"])
        if len(cls.all_stems) != 82:
            raise AssertionError("the campaign set must be 82 requests")
        with Unratified(cls.m) as cls.text:
            cls.paused, cls.calls_paused = cls.m.run("campaign", record_id="held", CORE_ENV_MAX_REQUESTS=3)
            held = cls.m.corners("held")
            cls.state_after_pause = {"reports": sum((held / f"{s}.report.json").is_file()
                                                    for s in cls.all_stems),
                                     "reduction": (held / "reduction").exists(), "held": (held / "HELD").exists(),
                                     "records": published(cls.m, "held")}
            cls.refused, cls.calls_refused = cls.m.run("campaign", record_id="held")
            cls.resumed, cls.calls_resumed = cls.m.run("campaign", record_id="held", CORE_ENV_RESUME=1)

    def test_a_collection_pauses_at_the_request_budget(self):
        r, calls = self.paused, self.calls_paused
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(calls, self.all_stems[:3])
        self.assertIn("PAUSED after 3 request(s)", r.stdout)
        self.assertIn("CORE_ENV_RESUME=1 CORE_ENV_RECORD_ID=held", r.stdout)
        self.assertEqual(self.state_after_pause,
                         {"reports": 3, "reduction": False, "held": False, "records": []})
        self.assertIn("paused after 3 submission(s)", (self.m.corners("held") / "collection.log").read_text())

    def test_a_collection_pauses_at_the_time_budget(self):
        m = rm.Mirror()
        self.addCleanup(m.close)
        m.campaign_reports()
        # A time budget shorter than one stub job: one request always starts,
        # and the invocation then stops without beginning a second.
        r, calls = m.run("campaign", record_id="timed", CORE_ENV_DEADLINE_S=1, STUB_SLEEP_S=2)
        self.assertEqual((r.returncode, calls), (0, [FIRST]))
        self.assertRegex(r.stdout, r"PAUSED after 1 request\(s\) and [1-9] s; timed is not complete")
        c = m.corners("timed")
        self.assertFalse((c / "reduction").exists())
        self.assertFalse((c / "HELD").exists())
        self.assertRegex((c / "collection.log").read_text(), r"paused after 1 submission\(s\) and [1-9] s")
        r, calls = m.run("campaign", record_id="timed", CORE_ENV_DEADLINE_S=0)
        self.assertEqual((r.returncode, calls), (4, []))
        for bad in ("-1", "x", "1.5"):
            with self.subTest(CORE_ENV_DEADLINE_S=bad):
                r, calls = m.run("campaign", record_id=f"timed-{bad}", CORE_ENV_DEADLINE_S=bad)
                self.assertEqual((r.returncode, calls), (2, []))
                self.assertIn("CORE_ENV_DEADLINE_S", r.stderr)

    def test_an_existing_record_is_append_only_unless_resumed(self):
        r, calls = self.refused, self.calls_refused
        self.assertEqual((r.returncode, calls), (4, []))
        self.assertIn("evidence is append-only", r.stderr)
        self.assertIn("CORE_ENV_RESUME=1", r.stderr)

    def test_resume_submits_only_what_is_not_collected(self):
        r, calls = self.resumed, self.calls_resumed
        self.assertEqual(r.returncode, 5, r.stderr)
        self.assertEqual(calls, self.all_stems[3:])
        c = self.m.corners("held")
        self.assertEqual(glob_names("*", c / "superseded"), [])
        self.assertFalse((c / "STOPPED").exists())
        log = (c / "collection.log").read_text()
        self.assertIn("backend batch started", log)
        self.assertIn("backend batch resumed", log)
        self.assertIn("PUBLICATION HELD", log)
        self.assertEqual(sum(1 for s in self.all_stems if (c / f"{s}.report.json").is_file()), 82)

    def test_a_passing_campaign_is_held_not_published_while_the_band_is_unratified(self):
        r = self.resumed
        self.assertIn("PUBLICATION HELD", r.stdout)
        self.assertIn("publish held", r.stdout)
        c = self.m.corners("held")
        held = (c / "HELD").read_text()
        self.assertIn("record_id=held", held)
        self.assertIn("not operator-ratified", held)
        self.assertIn('"ratified": false', held)
        self.assertIn("run_core_envelope_campaign.sh publish held", held)
        s = json.loads((c / "reduction" / "held-summary.json").read_text())
        self.assertEqual((s["complete"], s["synthetic_fixture"], s["control_drift"]), (True, False, []))
        self.assertFalse(s["control_comparison"]["op_band_ratified"])
        md = (c / "reduction" / "held-summary.md").read_text()
        self.assertIn("PUBLICATION HELD", md)
        self.assertIn("NOT operator-ratified", md)
        self.assertEqual(published(self.m, "held"), [])

    def test_publish_refuses_while_the_band_is_unratified(self):
        with Unratified(self.m):
            r, calls = self.m.run("publish", "held", gate=False)
        self.assertEqual((r.returncode, calls), (5, []))
        self.assertIn("PUBLICATION HELD", r.stderr)
        self.assertIn("Nothing published", r.stderr)
        self.assertFalse((self.m.corners("held") / "publication").exists())
        self.assertEqual(published(self.m, "held"), [])

    def test_publish_releases_once_the_ruling_is_recorded(self):
        # The collection above was held under the unratified band; the reducer
        # now records the operator's ruling, and nothing else changes.
        self.assertEqual(self.m.reducer_text(), self.text)
        c = self.m.corners("held")
        r, calls = self.m.run("publish", "held", gate=False)
        try:
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertEqual(calls, [])   # offline: nothing is submitted
            self.assertEqual(published(self.m, "held"), sorted(f"held-{s}" for s in SUFFIXES))
            s = json.loads((self.m.exp / "records" / "held-summary.json").read_text())
            self.assertEqual((s["complete"], s["synthetic_fixture"]), (True, False))
            self.assertTrue(s["control_comparison"]["op_band_ratified"])
            held = json.loads((c / "reduction" / "held-summary.json").read_text())
            self.assertEqual((held["complete"], held["synthetic_fixture"]),
                             (s["complete"], s["synthetic_fixture"]))
            self.assertFalse(held["control_comparison"]["op_band_ratified"])
            md = (self.m.exp / "records" / "held-summary.md").read_text()
            self.assertNotIn("PUBLICATION HELD", md)
            self.assertIn("ratified 2026-12-10, r35-q20", md)
            self.assertTrue((c / "HELD").is_file())   # the hold stays on record
            self.assertTrue((c / "reduction" / "held-summary.md").is_file())
            again, _ = self.m.run("publish", "held", gate=False)
            self.assertEqual(again.returncode, 4)
            self.assertIn("a record is published once", again.stderr)
        finally:
            for name in published(self.m, "held"):
                (self.m.exp / "records" / name).unlink()
            if (c / "publication").exists():
                for p in (c / "publication").iterdir():
                    p.unlink()
                (c / "publication").rmdir()

    def test_a_reduced_record_is_not_resumed(self):
        r, calls = self.m.run("campaign", record_id="held", CORE_ENV_RESUME=1)
        self.assertEqual((r.returncode, calls), (4, []))
        self.assertIn("already reduced", r.stderr)
        self.assertIn("run_core_envelope_campaign.sh publish held", r.stderr)

    def test_publish_needs_a_collected_record(self):
        r, calls = self.m.run("publish", "no-such-record", gate=False)
        self.assertEqual((r.returncode, calls), (4, []))
        self.assertIn("Nothing published", r.stderr)

    def test_resume_must_name_the_same_mode(self):
        # The held record's request set is a campaign; a `control` resume of
        # the same id is another mode's collection and is refused untouched.
        r, calls = self.m.run("control", record_id="held", CORE_ENV_RESUME=1)
        self.assertEqual((r.returncode, calls), (4, []))
        self.assertIn("another mode's", r.stderr)


class FailedRequest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.m = rm.Mirror()
        cls.addClassCleanup(cls.m.close)
        cls.man = json.loads((cls.m.campaign_reports() / "campaign-manifest.json").read_text())
        cls.n = len(cls.man["requests"])
        rc = cls.m.reports / f"{FIRST}.rc"
        rc.write_text("4")
        try:
            cls.failed, cls.calls_failed = cls.m.run("campaign", record_id="failed")
        finally:
            rc.unlink()
        c = cls.m.corners("failed")
        # Captured now: the resume below moves STOPPED and the report aside.
        cls.after_failure = {"stopped": (c / "STOPPED").read_text(),
                             "reduction": (c / "reduction").exists(), "held": (c / "HELD").exists(),
                             "records": published(cls.m, "failed")}
        cls.resumed, cls.calls_resumed = cls.m.run("campaign", record_id="failed", CORE_ENV_RESUME=1)

    def test_a_failed_request_stops_the_run_and_publishes_nothing(self):
        r, calls = self.failed, self.calls_failed
        self.assertEqual((r.returncode, calls), (4, [FIRST]))
        self.assertIn("exited 4", r.stderr)
        self.assertIn("no local fallback", r.stderr)
        self.assertEqual(self.after_failure, {"stopped": f"{FIRST}: rc=4\n", "reduction": False,
                                              "held": False, "records": []})

    def test_the_failed_request_is_resubmitted_however_complete_its_report_looks(self):
        # The stub printed a complete report before exiting non-zero.
        r, calls = self.resumed, self.calls_resumed
        self.assertEqual(r.returncode, 0, r.stderr)       # resumed to a complete, published campaign
        self.assertEqual(len(calls), self.n)
        self.assertEqual(calls[0], FIRST)
        c = self.m.corners("failed")
        self.assertFalse((c / "STOPPED").exists())
        superseded = glob_names("*", c / "superseded")
        self.assertEqual(len(superseded), 3)   # STOPPED, the report and its stderr log
        self.assertTrue(any(s.endswith("-STOPPED") for s in superseded))
        self.assertTrue(any(s.endswith(f"-{FIRST}.report.json") for s in superseded))
        self.assertTrue(any(s.endswith(f"-{FIRST}.stderr.log") for s in superseded))
        self.assertFalse((c / "HELD").exists())            # collected under the ratified band
        self.assertEqual(published(self.m, "failed"), sorted(f"failed-{s}" for s in SUFFIXES))


class CutReport(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.m = rm.Mirror()
        cls.addClassCleanup(cls.m.close)
        cls.man = json.loads((cls.m.campaign_reports() / "campaign-manifest.json").read_text())
        cls.stems = sorted(r["stem"] for r in cls.man["requests"])
        cls.m.run("campaign", record_id="cut", CORE_ENV_MAX_REQUESTS=2)
        (cls.m.corners("cut") / f"{cls.stems[0]}.report.json").write_text('{"corners": [')
        cls.resumed, cls.calls_resumed = cls.m.run("campaign", record_id="cut", CORE_ENV_RESUME=1)

    def test_only_the_damaged_report_is_resubmitted_and_the_damaged_file_kept(self):
        r, calls = self.resumed, self.calls_resumed
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(published(self.m, "cut"), sorted(f"cut-{s}" for s in SUFFIXES))
        self.assertEqual(calls, [self.stems[0]] + self.stems[2:])
        c = self.m.corners("cut")
        kept = sorted(p.name for p in (c / "superseded").iterdir())
        self.assertEqual(len(kept), 2)   # the truncated report and its stderr log
        self.assertTrue(kept[0].endswith(f"-{self.stems[0]}.report.json"))
        self.assertEqual((c / "superseded" / kept[0]).read_text(), '{"corners": [')
        self.assertTrue(kept[1].endswith(f"-{self.stems[0]}.stderr.log"))
        self.assertEqual(sum(1 for s in self.stems if (c / f"{s}.report.json").is_file()), len(self.stems))


class RatifiedAtCollection(unittest.TestCase):
    def test_a_campaign_collected_under_a_ratified_band_is_published(self):
        m = rm.Mirror()
        self.addCleanup(m.close)
        m.campaign_reports()
        self.assertEqual(m.reducer_text().count(RATIFIED), 1)   # the source records the ruling
        r, calls = m.run("campaign", record_id="ratified")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(len(calls), 82)
        c = m.corners("ratified")
        self.assertFalse((c / "HELD").exists())
        self.assertEqual(published(m, "ratified"), sorted(f"ratified-{s}" for s in SUFFIXES))
        self.assertTrue(json.loads((m.exp / "records" / "ratified-summary.json").read_text())
                        ["control_comparison"]["op_band_ratified"])


class InvalidEvidence(unittest.TestCase):
    def test_live_campaign_rejects_same_shape_foreign_report(self):
        m = rm.Mirror()
        self.addCleanup(m.close)
        m.campaign_reports()
        array = "grid__s_fixi_a80__ideal__noise.report.json"
        shutil.copyfile(m.reports / f"{FIRST}.report.json", m.reports / array)
        r, calls = m.run("campaign", record_id="foreign")
        self.assertEqual(len(calls), 82)
        self.assertEqual(r.returncode, 2, r.stderr)
        self.assertIn("invalid_report_identity grid__s_fixi_a80__ideal__noise", r.stderr)
        self.assertEqual(published(m, "foreign"), [])

    def test_offline_publish_rejects_invalid_collected_reports(self):
        rid = "20261210-061700-7ce43348"
        source = rm.EXP / "corners" / rid
        array = "grid__s_fixi_a80__ideal__noise.report.json"
        for name, kind in (("wrong netlist", "invalid_report_identity"),
                           ("missing runner", "version_mismatch"),
                           ("failed batch", "unsuccessful_batch")):
            with self.subTest(name=name):
                m = rm.Mirror()
                try:
                    shutil.copytree(rm.EXP / "netlist-snapshots" / rid,
                                    m.exp / "netlist-snapshots" / rid)
                    c = m.corners(rid)
                    c.mkdir(parents=True)
                    for path in source.glob("*.report.json"):
                        shutil.copyfile(path, c / path.name)
                    shutil.copytree(source / "reduction", c / "reduction")
                    if name == "wrong netlist":
                        shutil.copyfile(c / f"{FIRST}.report.json", c / array)
                    else:
                        doc = json.loads((c / array).read_text())
                        remote = doc["environment"]["remote"]
                        if name == "missing runner":
                            del remote["runner_klt_version"]
                        else:
                            remote.update(state="failed", exit_code=1)
                        (c / array).write_text(json.dumps(doc))
                    r, calls = m.run("publish", rid, gate=False)
                    self.assertEqual((r.returncode, calls), (2, []), r.stderr)
                    self.assertIn(f"{kind} grid__s_fixi_a80__ideal__noise", r.stderr)
                    self.assertEqual(published(m, rid), [])
                finally:
                    m.close()


if __name__ == "__main__":
    unittest.main()
