"""PDK-free tests for the startup waveform settling audit (issue #154), and
the single-pass validated load behind `main --waveform-audit-csv` (#560).

Synthetic waveforms plus a replay of the retained record
20260921-173552-2aeafef into scratch outputs only (nothing under sim/ is
written). Run from the repo root:

    python3 -I -m unittest discover -s sim/lna-bias-pvt/tests \
        -p test_startup_waveform_audit.py -v
"""
import contextlib
import importlib.util
import io
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

BIAS = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location(
    "reduce_biasop", BIAS / "reduce_biasop.py")
rb = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(rb)

OP = 4.0e-3
RECORD = BIAS / "corners" / "20260921-173552-2aeafef"


def wave(step=1e-9, tstop=1.2e-5, fn=None):
    n = int(round(tstop / step))
    t = [i * step for i in range(n + 1)]
    y = [fn(x) if fn else OP for x in t]
    return t, y


def strip_audit_keys(path):
    """Rewrite one op log in place without its four DR-0003 audit keys."""
    out = []
    for ln in Path(path).read_text().splitlines():
        if ln.startswith("BIASOP "):
            tok = ln.split()
            keep = [t for kv in zip(tok[1::2], tok[2::2]) for t in kv
                    if kv[0] not in rb.OP_AUDIT]
            ln = " ".join(["BIASOP"] + keep)
        out.append(ln)
    Path(path).write_text("\n".join(out) + "\n")


class AuditTests(unittest.TestCase):
    def test_stable_passes(self):
        t, y = wave()
        r = rb.startup_waveform_audit(t, y, OP)
        self.assertEqual(r["verdict"], "PASS")
        self.assertEqual(r["n_samples"], 10001)

    def test_mid_window_excursion_with_matching_tail_fails(self):
        t, y = wave(fn=lambda x: OP * 1.2 if 5e-6 <= x <= 5.5e-6 else OP)
        # The historical three-sample check sees only the tail and passes.
        self.assertEqual(
            rb.startup_verdict(y[-1], y[-11], y[-26], OP)[2], "PASS")
        r = rb.startup_waveform_audit(t, y, OP)
        self.assertNotEqual(r["verdict"], "PASS")
        self.assertEqual(r["verdict"], "WINDOW-OP-MISMATCH-FAIL")

    def test_small_ringing_spread_fails(self):
        t, y = wave(fn=lambda x: OP * 1.03 if 5e-6 <= x <= 5.5e-6 else OP)
        self.assertEqual(rb.startup_waveform_audit(t, y, OP)["verdict"],
                         "WINDOW-SPREAD-FAIL")

    def test_latched_zero(self):
        t, y = wave(fn=lambda x: 0.0)
        self.assertEqual(rb.startup_waveform_audit(t, y, OP)["verdict"],
                         "WINDOW-LATCHED-ZERO")

    def test_early_transient_outside_window_ignored(self):
        t, y = wave(fn=lambda x: OP * 0.2 if x < 1.5e-6 else OP)
        self.assertEqual(rb.startup_waveform_audit(t, y, OP)["verdict"],
                         "PASS")

    def test_truncated(self):
        t, y = wave(tstop=8e-6)
        with self.assertRaises(rb.WaveformTruncatedError):
            rb.startup_waveform_audit(t, y, OP)
        with self.assertRaises(rb.WaveformTruncatedError):
            rb.startup_waveform_audit([], [], OP)
        with self.assertRaises(rb.WaveformTruncatedError):
            rb.startup_waveform_audit([0.0, 1.0], [1.0], OP)
        with self.assertRaises(rb.WaveformTruncatedError):
            rb.parse_waveform("", "x")
        with self.assertRaises(rb.WaveformTruncatedError):
            rb.parse_waveform("1e-9\n", "x")

    def test_nonfinite(self):
        t, y = wave()
        y[5000] = float("nan")
        with self.assertRaises(rb.WaveformNonfiniteError):
            rb.startup_waveform_audit(t, y, OP)
        for bad in ("nan", "inf", "abc"):
            with self.assertRaises(rb.WaveformNonfiniteError):
                rb.parse_waveform("0 1\n1e-9 %s\n" % bad, "x")

    def test_nonmonotonic(self):
        t, y = wave()
        t[6000] = t[5999]
        with self.assertRaises(rb.WaveformNonmonotonicError):
            rb.startup_waveform_audit(t, y, OP)
        with self.assertRaises(rb.WaveformNonmonotonicError):
            rb.parse_waveform("0 1\n2e-9 1\n1e-9 1\n", "x")

    def test_insufficient_coverage(self):
        # Coarse 20 ns step: ends covered, but too few in-window samples
        # and gaps too large.
        t, y = wave(step=2e-8)
        with self.assertRaises(rb.WaveformCoverageError):
            rb.startup_waveform_audit(t, y, OP)
        # Enough samples overall but the window start is not covered.
        t, y = wave(step=1e-9)
        keep = [i for i, x in enumerate(t) if not 2e-6 <= x < 3e-6]
        with self.assertRaises(rb.WaveformCoverageError):
            rb.startup_waveform_audit([t[i] for i in keep],
                                      [y[i] for i in keep], OP)

    def test_sample_gap(self):
        t, y = wave()
        keep = [i for i, x in enumerate(t) if not 6e-6 < x < 6.1e-6]
        with self.assertRaises(rb.WaveformSampleGapError):
            rb.startup_waveform_audit([t[i] for i in keep],
                                      [y[i] for i in keep], OP)

    def test_errors_are_reduction_errors(self):
        for c in (rb.WaveformTruncatedError, rb.WaveformNonfiniteError,
                  rb.WaveformNonmonotonicError, rb.WaveformCoverageError,
                  rb.WaveformSampleGapError):
            self.assertTrue(issubclass(c, rb.ReductionError))

    def test_historical_verdict_unchanged(self):
        self.assertEqual(rb.startup_verdict(4e-3, 4e-3, 4e-3, 4e-3)[2],
                         "PASS")
        self.assertEqual(rb.SPREAD_LIMIT_PCT, 2.0)
        self.assertEqual(rb.OP_MISMATCH_LIMIT_PCT, 5.0)


class ReplayTests(unittest.TestCase):
    def test_retained_record_replay_scratch_only(self):
        with tempfile.TemporaryDirectory() as d:
            outs = [os.path.join(d, n) for n in ("s.csv", "u.csv", "w.csv")]
            err = io.StringIO()
            with contextlib.redirect_stderr(err):
                rc = rb.main(["--corners-dir", str(RECORD),
                              "--require-audit", "--summary-csv", outs[0],
                              "--startup-csv", outs[1],
                              "--waveform-audit-csv", outs[2]])
            self.assertEqual(rc, 0, err.getvalue())
            rows = Path(outs[2]).read_text().splitlines()
            self.assertEqual(len(rows), 4)
            for r in rows[1:]:
                f = r.split(",")
                self.assertEqual(f[-2:], ["PASS", "PASS"])
                self.assertEqual(f[6], "10001")
            # Published derivation record replays byte-for-byte.
            pub = BIAS / "records" / (
                "20260921-173552-2aeafef-startup-waveform-audit.csv")
            self.assertEqual(Path(outs[2]).read_bytes(), pub.read_bytes())
            # Historical CSV untouched by the audit.
            hist = BIAS / "records" / "20260921-173552-2aeafef-startup.csv"
            self.assertEqual(Path(outs[1]).read_bytes(), hist.read_bytes())

    def test_replay_refuses_overwrite(self):
        with tempfile.TemporaryDirectory() as d:
            w = os.path.join(d, "w.csv")
            Path(w).write_text("x")
            with contextlib.redirect_stderr(io.StringIO()):
                rc = rb.main(["--corners-dir", str(RECORD),
                              "--summary-csv", os.path.join(d, "s"),
                              "--startup-csv", os.path.join(d, "u"),
                              "--waveform-audit-csv", w])
            self.assertEqual(rc, 4)


class SinglePassLoadTests(unittest.TestCase):
    """`main --waveform-audit-csv` validates the record once (#560): the
    inventory is listed once and each of the 48 logs is read once, with the
    three .dat waveforms read once each on top, instead of a second full
    validation pass for the audit. All three entry points share that one
    validated load, so they agree on what they reject."""

    def test_main_reads_each_log_once(self):
        with tempfile.TemporaryDirectory() as d:
            outs = [os.path.join(d, n) for n in ("s", "u", "w")]
            with mock.patch.object(rb, "check_inventory",
                                   wraps=rb.check_inventory) as spy_inv, \
                    mock.patch.object(rb, "read_text",
                                      wraps=rb.read_text) as spy_rd, \
                    contextlib.redirect_stderr(io.StringIO()):
                rc = rb.main(["--corners-dir", str(RECORD),
                              "--require-audit", "--summary-csv", outs[0],
                              "--startup-csv", outs[1],
                              "--waveform-audit-csv", outs[2]])
            self.assertEqual(rc, 0)
            self.assertEqual(spy_inv.call_count, 1)
            read = [c.args[0] for c in spy_rd.call_args_list]
            logs = [p for p in read if p.endswith(".log")]
            dats = [p for p in read if p.endswith(".dat")]
            self.assertEqual(len(logs), 48)
            self.assertEqual(len(set(logs)), 48)
            self.assertEqual(len(dats), 3)
            self.assertEqual(spy_rd.call_count, 51)

    def test_waveform_audit_all_rejects_mixed_audit_like_reduce_all(self):
        # One op log without the DR-0003 keys: reduce_all rejects the set;
        # waveform_audit_all takes the DC partner from the same rows and
        # must not accept what reduce_all refuses, even with
        # require_audit=False.
        with tempfile.TemporaryDirectory() as d:
            shutil.copytree(RECORD, d, dirs_exist_ok=True)
            self.assertEqual(len(rb.waveform_audit_all(d).splitlines()), 4)
            strip_audit_keys(os.path.join(d, "op_bcs_-40c_vdd1.62v.log"))
            for fn in (rb.reduce_all, rb.waveform_audit_all):
                with self.assertRaisesRegex(
                        rb.ReductionError,
                        "audit keys present at some op points but not "
                        "others"):
                    fn(d, require_audit=False)

    def test_inventory_anchor_is_end_of_string(self):
        # `$` also matches before a trailing newline, `\Z` does not: the
        # biasop pattern now carries the same anchor as biasref's.
        self.assertIsNone(rb.LOG_RE.match("op_stray.log\n"))
        self.assertIsNotNone(rb.LOG_RE.match("op_stray.log"))


if __name__ == "__main__":
    unittest.main()
