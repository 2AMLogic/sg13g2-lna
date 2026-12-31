# Roadmap

sg13g2-lna is a SiGe HBT low-noise amplifier on IHP SG13G2, built to reach the
T1 (sim-validated) checklist in
[`signoff/design-evidence-tiers.md`](signoff/design-evidence-tiers.md) with an
open-tool evidence chain for noise figure and S-parameters. The target is all
11 T1 items rendering `met` in [`signoff/t1-report.json`](signoff/t1-report.json)
against the ratified rows of [`spec/target-spec.md`](spec/target-spec.md),
with no ratified row relaxed to get there.

Status as of 2026-12-31, verified against `origin/main` @ `26d83a71`; tracker
state as read that day.
This file orders the work and holds no results: numbers live in the `sim/`
records, the per-row disclosures in `spec/target-spec.md`, and the verdict in
`signoff/t1-report.json`.

## Where it stands

**T1: 7 of 11 items met** (`signoff/t1-report.json`, graded by `klt` 0.10.14).
The tracker is [#4](https://github.com/2AMLogic/sg13g2-lna/issues/4).

| Item | State | Evidence or open work |
|---|---|---|
| 1 Design sources | met | `signoff/attest/item1.envelope.json` |
| 2 Layout | met | `layout/lna_core/item2.envelope.json`; full block, all 38 netlist instances partitioned (#228) |
| 3 DRC clean | met | `layout/lna_core/drc_report.json`, curated `klt` deck with its coverage disclosure (#229); the native PDK deck reports `violations` on the same GDS, 4 findings, all for the block's MIM total (`layout/lna_core/native_drc_report.json`, #201; 94 before #703 drew `Le` on-grid) |
| 4 LVS clean | met | `layout/lna_core/lvs_committed_report.json`: the PDK's own runset against the committed netlist, `match` in strict port mode, drawn ties asserted by the request (#743, klt 0.10.15) |
| 5 Corner verification | unmet, check failed | four `klt sim` envelopes on the matched DUT (#231), graded at the 27 typ/bcs/wcs corners: power, gain, S11, S22 and stability (`mu`, `negres`) grade met, the `nf` row fails at all 27. The grade is narrower than the ratified rows: see "The machine grade" below |
| 6 Monte Carlo | unmet, no evidence | no `klt yield` envelope; the committed DC mismatch campaign `20261105-080636-5383b49` is an ngspice summary on the pre-match DUT (`signoff/README.md`); no open issue |
| 7 Post-layout | unmet, no evidence | needs a `klt pex` report on an LVS-matched layout; #232, blocked on #762 |
| 8 Characterization report | unmet, check failed | `signoff/characterization.envelope.json` (#233) derives `fail` from the same `nf` row |
| 9 Testbenches shipped | met | `signoff/attest/item9.envelope.json` |
| 10 Repo hygiene | met | `signoff/attest/item10.envelope.json` |
| 11 Power delivery | met | `layout/lna_core/erc_report.json` (#35) with item 4's report as the LVS half |

**Design.** The spec is ratified for band, gain, NF, S11, S22, stability,
supply and power (decision record 0002); the IIP3 numeric target is still
DRAFT and is declared as a gap in the item 5 grading. The matched DUT with the
`xout` DC bleed is on `main` (#27, #258), and the full-block layout is drawn
from it (#228, parts #346 and #347).

**The machine grade is narrower than the ratified rows.** `nf` is the only
row that fails the item 5 grade, but `spec/target-spec.md` keeps more than
that open on the matched DUT:

- **The Stability verdict is with the operator; no pass is claimed.** The spec
  row was FAILING-SPEC for its unreported `|Δ|`. That is now reported over the
  10 MHz to 30 GHz sweep at all 45 cells (#679, record
  `20261221-193859-cbf1fdf6`,
  [evidence](sim/lna-characterization/records/issue-679-matched-dut-determinant.md)),
  and the spec row refers the verdict to the operator. The remaining gap: the
  item 5 `matched_sp_stab` envelope (record `20261117-054141-bdebb4d`, 27
  corners) still carries the eleven-measurement request without `|Δ|`. The
  spec still gates the matching on this row: no match is final until the row
  is met across the whole sweep at every ratified cell.
- **S11 and S22 are graded at the 27 typ/bcs/wcs corners only.** The spec
  calls each a graded partial pass, not a full-row verdict.

**Noise figure is the open design problem.** On the matched DUT the ratified
NF < 1.5 dB row holds at 0 of 45 cells (`spec/target-spec.md`, NF row). The
operator ruled on decision record 0004 to spend the untried design levers
first (Option C). The first lever is measured (#58, record
`20261210-061700-7ce43348`), and it is a **pre-match** experiment: its bench
runs the pre-matching committed core (`sim/pre-match-dut/lna.pre27.spice`),
not the matched DUT that item 5 grades, so the results in this paragraph
describe that circuit.
[Decision record 0005](spec/decision-records/0005-80-unit-emitter-array-not-adopted.md)
does not adopt the 80-unit emitter array, because on that bench it still
misses the row at all 15 cells at 125 °C, and retires the cascode `V_CE`
split as an NF lever. The operator ruled on 2026-12-22 to accept it as
written (#678). It names the next lever: a base-resistance-optimised emitter
layout.

**Statistical coverage.** `spec/target-spec.md` §"Statistical coverage" and
`signoff/README.md` now agree: one DC mismatch campaign is committed, on the
pre-match DUT, and it is no qualifying evidence for item 6
([decision record 0006](spec/decision-records/0006-statistical-coverage-names-the-pre-match-dc-campaign.md),
status `proposed`).

## Now

The two work fronts are each waiting on something named under "Next",
"Blocked and waiting" or "Open direction questions":

1. **Post-layout, item 7 (#232): blocked on #762** (operator), which routes two
   merged-PEX extraction defects to klayout-tools. Items 4 and 11 are met
   (#743), so the LVS-matched layout that extraction starts from exists.
2. **The NF row, items 5 and 8.** The first step of the next lever, the
   bench-only `rbm`/`rbi` bracket, is filed as #693 and is not complete: it is
   blocked, partial hot runs are merged (#742, #754), and no bracket record is
   published. #755 (operator) covers placing a collector. The second step, the
   drawn and extracted RF cascode pair, has no open issue. NF is the only row
   failing the machine grade; the Stability row also awaits the operator's
   ruling.

## Next

- **Item 7, `klt pex` delta report on the full block (#232).** The operator
  closes [#762](https://github.com/2AMLogic/sg13g2-lna/issues/762) after each
  extraction defect has an open klayout-tools issue linked as a blocker on
  #232. Resume the campaign only when a four-port rerun on the LVS-matched
  layout shows the measured lead resistance in the RF matching-network signal
  paths and retains the resistance and capacitance of the internal cascode
  wire (`casc`).
  [Four-port probe and rerun criteria](https://github.com/2AMLogic/sg13g2-lna/issues/232#issuecomment-8230832870).
  To complete item 7, commit the report with `body_bias` stated and every
  delta row explained, cite it in `signoff/manifest.json`, and regenerate
  `signoff/t1-report.json` with item 7 graded `met`.
- **The next NF lever under decision record 0004, Option C.** Record 0005
  describes two steps:
  - A bench-only bracket of the `npn13G2` base-resistance parameters, which
    sizes the headroom but cannot support adoption. Filed as #693, not
    complete. Record 0005 names the parameters `rbm`/`rbi`; #693 notes that the
    pinned model uses `rbx`/`rbi`.
  - A drawn, extracted RF cascode pair re-run on the `lna-core-envelope` bench
    at the same 45 cells. Not filed; see the open questions.

## Later

- **Item 6, statistical evidence.** Needs a `klt yield` envelope on the matched
  DUT. The tiers doc gives two routes (add statistical rows through a ratified
  decision record, or declare the gap); `spec/target-spec.md` §"Statistical
  coverage" lists every measured row as statistically unmeasured.
- **Items 5 and 8 turn `met` only when the `nf` row passes.** Both are already
  cited and regenerate mechanically; no separate work is planned for the
  grade itself.
- **The ratified rows need more than that grade.** A `met` item 5 would not by
  itself settle the Stability row: its `|Δ|` evidence is on file at all 45
  cells (#679), but the verdict is the operator's, and the item 5
  `matched_sp_stab` envelope still omits `|Δ|`. The S11 and S22 grades
  likewise cover the 27 typ/bcs/wcs corners only.
- **IIP3 numeric target.** Stays DRAFT until its own decision record; the
  measurement protocol is ratified (`spec/target-spec.md`, IIP3 row).
- **Re-evaluate the `klt` layout pin when a release includes the LVS ordering
  fix.** The fix merged on 2026-12-22 in
  [klayout-tools#10261](https://github.com/2AMLogic/klayout-tools/pull/10261).
  0.10.9 was evaluated on the full-block layout (#680,
  [`signoff/pin-evaluations/0.9.2-to-0.10.9.md`](signoff/pin-evaluations/0.9.2-to-0.10.9.md)):
  every T1 verdict and reason was identical to the 0.9.2 baseline (5/11 met at
  the 2026-12-21 evaluation), DRC stays clean with a
  fuller coverage disclosure, and the sg13g2 deck now extracts the three
  spirals as `inductor` devices so the `e1|vss` / `outn|vdd` / `rfin|xin`
  merge groups — and the supply-to-signal short they wrote into the extracted
  netlist — are gone. The layout pin (`layout/run_flow.sh` `KLT_RELEASE`)
  stays at 0.9.2 because 0.10.9's full-netlist
  `klt lvs` report is not byte-reproducible across processes (only the order
  of its unmapped-class `topology` rows moves; `PYTHONHASHSEED` does not fix
  it), which breaks the exact-byte binding `lvs_inputs.json` records. Repeats
  of 0.9.2 also exposed an intermittent capacitor-combination warning. The
  evaluation's §7 lists every edit the bump needs; precedent: #235, #272. The
  campaign client floor in `sim/pdk.json` is a separate floor by design.
  Since #310 there are two pins: the **signoff** grader moved to 0.10.14 for
  `klt signoff --attest --records` alone, under which every T1 verdict and
  reason renders as it did under 0.9.2, and `check-klt-pin.sh` ties each pin
  to the evidence that depends on it instead of to the other pin
  (`signoff/README.md`, "Two klt pins"). Moving the layout pin is what
  re-mints the layout evidence; it does not require moving the signoff pin
  with it.

## Blocked and waiting

- **#232** (item 7) waits on #762, and **#693** (the base-resistance bracket)
  is blocked, with #755 (operator) covering its collector; see "Now".
- **#227** (live `klt artifact verify`) is ruled as well. The operator
  assigned the live check to the first real campaign on a broker-equipped
  fleet worker (rulings of 2026-10-24 and 2026-10-29), tracked by
  2AMLogic/2am#5553. It waits on that campaign, not on a decision, and it is
  not Builder work on a shared dispatch host.
- **#4** is the standing T1 tracker and **#1** a standing digest; neither is
  drawable work.

Native PDK DRC (#201, closed) is on file and is not waiting: the verdict is
`violations` with 4 findings, all for the block's MIM total
(`layout/README.md`, "Native DRC"). The run cites nothing: T1 item 3 still
rests on the curated deck, and whether the native finding bears on that row is
the signoff owner's call.

## Not planned

- Relaxing a ratified row to make a result pass (`CLAUDE.md`). Decision
  record 0004 records Options B and D as not taken.
- Adopting the 80-unit emitter array, or tuning the cascode `V_CE` split for
  NF (decision record 0005, accepted as written 2026-12-22).
- A 5 to 6 GHz variant: out of scope without its own decision record
  (`spec/target-spec.md`, Band row).
- Dropping evidence pins or minting evidence in CI after merge to avoid
  conflicts (operator ruling on #310).

## Open direction questions

1. The bench-only bracket is filed, so it goes first (#693, not complete).
   Still open: when to file the drawn and extracted RF cascode pair.
2. Settled 2026-12-24: #230 needed only the standalone KLayout capability,
   and its runset compare ran on a crew host with #201's native DRC verdict
   beside it, not as its input.
3. For T1 item 6, which route does this block take: add statistical rows to
   the spec through a decision record and supply `klt yield` evidence on the
   matched DUT, or declare item 6 a gap? No open issue tracks either.
4. Is ratifying the IIP3 numeric target part of reaching T1 for this block, or
   does it stay a declared gap?
