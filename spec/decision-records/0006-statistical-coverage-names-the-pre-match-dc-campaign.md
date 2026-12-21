# 0006: The statistical-coverage disclosure names the pre-match DC mismatch campaign

- **Status**: proposed
- **Date**: 2026-12-21
- **Decided by**: Builder (Loom), issue #677 — a disclosure correction
  drafted for review; this record ratifies nothing
- **Issue**: [#677](https://github.com/2AMLogic/sg13g2-lna/issues/677)

> **This record changes no RATIFIED row of
> [`spec/target-spec.md`](../target-spec.md) and no earlier record.** It
> corrects the coverage disclosure in that file's §"Statistical coverage
> (T1 item 6)", a section that states evidence and ratifies nothing.
> `proposed` ratifies nothing (TEMPLATE status vocabulary). The corrected
> text lands in the same change as this record, through ordinary review.

## Context

`spec/target-spec.md` §"Statistical coverage (T1 item 6)" was written on
2026-10-10 (issue #89), before any statistical campaign had run. The
campaign it announced, issue #90, ran on 2026-11-05 and its record is
committed. Issue #271 then corrected `README.md` and `signoff/README.md`
and left this section out of scope, because it "changes only through the
spec process".

At `main` @ `6bfaa50a` the two documents therefore disagreed.
`signoff/README.md` cited the campaign and explained why it does not grade
T1 item 6. The spec said, in its heading and repeatedly below it, that no
Monte Carlo campaign had run, that issue #90 was open, and that none of the
PDK's mismatch sections was loaded by any bench. A reader planning item 6
from the spec could not tell which measurements already exist.

## Decision

The section is corrected to state the committed evidence and its limits.
Nothing else in `spec/` changes.

1. **The heading** becomes "Statistical coverage (T1 item 6) — one
   pre-match DC mismatch campaign, no qualifying evidence". The former
   heading's anchor is kept as an explicit anchor above it, so the link in
   decision record 0004's 2026-11-17 amendment still resolves and no record
   is edited.
2. **The section names the campaign**: record `20261105-080636-5383b49`,
   its DUT (the pre-match netlist, by digest), its bench, its three runs
   and its observables.
3. **Every statement of missing evidence is scoped.** The section now says
   what is absent rather than that nothing exists: no statistical run on
   the matched DUT, no statistical measurement of any RF row, no passive
   tolerance, no yield across the PVT box, and no `klt yield` envelope.
4. **The T1 item 6 statement reads as signoff grades it**: `unmet`, reason
   `no_evidence`, no citation.

Unchanged: the ratified target table (every value, binding condition and
disclosure cell), the ratified verification corners, the open items,
`spec/ratified-rows.json` and every earlier decision record. No statistical
row is added to the spec, and the route this block takes for item 6 is not
chosen here.

## Evidence

No number below is a new measurement. Each is read from a committed file.

**The campaign.** Record `20261105-080636-5383b49`,
`sim/lna-bias-pvt/records/20261105-080636-5383b49-mc-summary.md` (with
`-mc-summary.json` and `-mc-samples.csv` beside it):

- **DUT.** The summary's "Bench" section gives sha256
  `23f9445b01dbec997a2247e40deb6fcaf09b4c2a4a3301c0aae2d37ad27768d1`.
  `sha256sum sim/pre-match-dut/lna.pre27.spice` returns the same digest.
  `design/netlist/lna.spice` at this change is
  `151aec66ade8f05257795721527b580014edda14793bdafb2a0816d1a212ec64`, the
  matched DUT. The campaign measured the pre-match netlist.
- **Bench.** One operating point, 27 °C and VDD 1.80 V; DC `op` only; base
  seed 68001; bench sha256 `9e82018b…1d33`; PDK pin `v0.3.0`. The loaded
  sections are `hbt_typ_mismatch` and `mos_tt_mismatch`
  (`sim/lna-bias-pvt/mc_campaign.py`, and the request table in
  `sim/lna-bias-pvt/README.md` §"Full-DUT DC mismatch campaign").
- **Runs.** The "Runs" table lists `mc_mismatch` at 200 of 200 samples,
  `mc_mismatch_replay` at 200 of 200 and `negctl_nominal` at 20 of 20, on
  runner klt 0.9.0 with ngspice 46. Both 200-sample jobs show fleet state
  `failed` with every sample returned; the same README attributes that
  state to `klt sim` exiting 3 when a bar is exceeded.
- **Distribution** ("Mismatch distribution" table, mean and sample
  standard deviation): `ic1` 0.0040423 and 0.00059516 A; `idd` 0.0048169
  and 0.00059809 A; `pdc` 0.0086704 and 0.0010766 W.
- **Tail counts.** 31 of 200 samples with `I_C1` > 4.5 mA (none equal to
  the bar) and 20 of 200 with `P_dc` ≥ 10 mW (equality counts). The record
  calls these "finite-sample observations at one operating point, not a
  qualified yield figure and not a `klt yield` verdict".
- **Sampling reaches the devices.** "Active stochastic variation": every
  sampled parameter varies, across ten read-backs (six HBT `area` factors,
  four MOS `delvto` shifts), each tabulated beside the PDK's sigma;
  corr(ln I_C1, ln(q1_area/q3_area)) = 0.9883.
- **Controls.** The seeded replay compared 200 ordered samples with a
  maximum difference of 0. All 19 recorded quantities had zero spread
  in the negative control. The seven observables `ic1`, `ic3`, `ib1`,
  `vb1`, `vbref`, `idd` and `pdc` were compared with deterministic record
  `20260921-173552-2aeafef` and agreed within a relative tolerance of 1e-4.
- **Not measured**, in the record's own list: the RF statistical rows,
  resistor and passive tolerance, and anything beyond one operating point.

**Mismatch section coverage.** The fleet campaign runner
`sim/lna-bias-pvt/mc_campaign.py` selects `hbt_typ_mismatch` and
`mos_tt_mismatch` for the 200-sample distribution. The separate local
activation probe
`sim/lna-bias-pvt/corners/mc-activation-probe-20261010/probe_mm.spice`
also loads both sections. The bench README's "Activation evidence"
describes the probe as one sample per run at one operating point.
The PVT runners state that they use the nominal sections
(`sim/lna-bias-pvt/README.md` §"Method limits",
`sim/lna-characterization/README.md` §"PVT grid and corner scope"). No
bench selects `hbt_bcs_mismatch`, `hbt_wcs_mismatch`, a MOS mismatch
section other than `mos_tt_mismatch`, or either `*_stat` section.

**The signoff grade.** In `signoff/t1-report.json` the item with `id` 6
reads `status: "unmet"`, `reason: "no_evidence"`, `citation: null`.
`signoff/manifest.json` has no evidence entry for item 6.
`signoff/README.md` gives the two reasons the campaign does not change
that: item 6 accepts only a `klt yield` envelope, and the campaign ran the
pre-match netlist.

**Not backed by a committed testbench:** any statistical statement about
the matched DUT. No such run exists, this record does not estimate what one
would show, and the pre-match figures above are not carried over to the
matched netlist.

## Alternatives considered

- **Leave the spec and rely on `signoff/README.md`** — not chosen. The
  spec is the document a reader plans from, and the two contradicted each
  other.
- **Keep the old heading** — not chosen. "No statistical evidence exists
  yet" is the false statement, and it is the first thing a reader sees.
- **Repoint decision record 0004's link at the new heading** — not chosen.
  Records are append-only. An explicit anchor keeps the existing link
  working without editing one.
- **Say only that a campaign exists and leave its figures in the record**
  — not chosen. The tail counts are the record's own observation on the
  row with the thinnest corner margin. Quoting them with their DUT and
  bench keeps the disclosure from reading more comfortably than the
  evidence does.
- **Produce matched-DUT statistical evidence first, then update the
  section** — not chosen. Which item 6 route this block takes is an open
  direction question (`ROADMAP.md`), and the contradiction does not depend
  on its answer.

## Consequences

- The spec and signoff agree on item 6. The grade does not move: it was
  `unmet` with `no_evidence` before this change and is the same after it.
- The spec now quotes pre-match statistical figures. They are labelled
  with their DUT wherever they appear and must not be read as matched-DUT
  results.
- `spec/target-spec.md` changes bytes, so the repo-hygiene inventory and
  the T1 item 10 attestation that pin it are regenerated in the same
  change. Item 10 stays `met`.
- The explicit anchor is a line of HTML that has to stay in the spec for
  as long as decision record 0004 links to the former heading.
- Other pre-match figures in the section are left as they were. The
  Stability row of the per-row table still quotes the pre-match core's
  corner figure (minimum μ = 0.99999592), while the ratified table's
  Stability cell carries the matched DUT's. Refreshing it is a separate
  change.
- Item 6 stays open, with nothing filed for it. A `klt yield` envelope on
  the matched DUT, statistical RF measurements, passive tolerance and
  PVT-wide yield are all outstanding.
