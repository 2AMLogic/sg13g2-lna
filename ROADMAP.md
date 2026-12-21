# Roadmap

sg13g2-lna is a SiGe HBT low-noise amplifier on IHP SG13G2, built to reach the
T1 (sim-validated) checklist in
[`signoff/design-evidence-tiers.md`](signoff/design-evidence-tiers.md) with an
open-tool evidence chain for noise figure and S-parameters. The target is all
11 T1 items rendering `met` in [`signoff/t1-report.json`](signoff/t1-report.json)
against the ratified rows of [`spec/target-spec.md`](spec/target-spec.md),
with no ratified row relaxed to get there.

Status as of 2026-12-21, `main` @ `5e5c4f12`; tracker state as read that day.
This file orders the work and holds no results: numbers live in the `sim/`
records, the per-row disclosures in `spec/target-spec.md`, and the verdict in
`signoff/t1-report.json`.

## Where it stands

**T1: 5 of 11 items met** (`signoff/t1-report.json`, graded by `klt` 0.9.2).
The tracker is [#4](https://github.com/2AMLogic/sg13g2-lna/issues/4).

| Item | State | Evidence or open work |
|---|---|---|
| 1 Design sources | met | `signoff/attest/item1.envelope.json` |
| 2 Layout | met | `layout/lna_core/item2.envelope.json`; full block, all 38 netlist instances partitioned (#228) |
| 3 DRC clean | met | `layout/lna_core/drc_report.json`, curated `klt` deck with its coverage disclosure (#229); the native PDK deck has not run (#201) |
| 4 LVS clean | unmet, check failed | `layout/lna_core/lvs_full_report.json` reads `mismatch`; #230 |
| 5 Corner verification | unmet, check failed | four `klt sim` envelopes on the matched DUT (#231): power, gain, S11, S22 and stability rows grade met, the `nf` row fails at all 27 graded corners |
| 6 Monte Carlo | unmet, no evidence | no `klt yield` envelope; the committed DC mismatch campaign `20261105-080636-5383b49` is an ngspice summary on the pre-match DUT (`signoff/README.md`); no open issue |
| 7 Post-layout | unmet, no evidence | needs a `klt pex` report on an LVS-matched layout; #232 |
| 8 Characterization report | unmet, check failed | `signoff/characterization.envelope.json` (#233) derives `fail` from the same `nf` row |
| 9 Testbenches shipped | met | `signoff/attest/item9.envelope.json` |
| 10 Repo hygiene | met | `signoff/attest/item10.envelope.json` |
| 11 Power delivery | unmet, LVS did not pass | ERC supply evidence is clean (`layout/lna_core/erc_report.json`, #35); the row flips when item 4 does |

**Design.** The spec is ratified for band, gain, NF, S11, S22, stability,
supply and power (decision record 0002); the IIP3 numeric target is still
DRAFT and is declared as a gap in the item 5 grading. The matched DUT with the
`xout` DC bleed is on `main` (#27, #258), and the full-block layout is drawn
from it (#228, parts #346 and #347).

**Noise figure is the open design problem.** On the matched DUT the ratified
NF < 1.5 dB row holds at 0 of 45 cells (`spec/target-spec.md`, NF row). The
operator ruled on decision record 0004 to spend the untried design levers
first (Option C). The first lever is measured (#58, record
`20261210-061700-7ce43348`):
[decision record 0005](spec/decision-records/0005-80-unit-emitter-array-not-adopted.md)
proposes not adopting the 80-unit emitter array, because it still misses the
row at all 15 cells at 125 °C, and retires the cascode `V_CE` split as an NF
lever. Record 0005 is `proposed`, not ruled, and it names the next lever: a
base-resistance-optimised emitter layout.

**Statistical coverage prose disagrees with itself.** `spec/target-spec.md`
§"Statistical coverage" says no Monte Carlo campaign has run;
`signoff/README.md` cites the committed DC mismatch campaign above. #68 was
closed by operator ruling as delivered by #89 and #90.

## Now

No open issue is ready to draw today: all seven open issues carry
`loom:blocked`. The two work fronts are each waiting on something named under
"Blocked and waiting" or "Open direction questions":

1. **The LVS chain, items 4, 7 and 11: #201 -> #230 -> #232.** #230 and #201
   are both `loom:important`.
2. **The NF row, items 5 and 8.** Waits on a ruling on decision record 0005
   and an issue for the next lever. None is filed.

## Next

- **Item 4, LVS `match` with `npn13G2` recognized (#230).** The expected route
  is the PDK's own runset through `klt lvs`; `layout/README.md` records a lead
  (`options.flatten_reference: true`). Done when the report reads `match`
  against `design/netlist/lna.spice`, every supply is paired, and item 4
  renders `met`. Re-running `layout/run_flow.sh` then flips item 11 with no
  hand edit (`signoff/README.md`).
- **Item 7, `klt pex` delta report on the full block (#232).** After #230:
  extraction is trusted only on an LVS-matched layout. Done when the report is
  committed with `body_bias` stated and every delta row explained.
- **The next NF lever under decision record 0004, Option C.** Record 0005
  describes two steps: a bench-only bracket of the `npn13G2` `rbm`/`rbi`
  parameters, which sizes the headroom but cannot support adoption, and a drawn,
  extracted RF cascode pair re-run on the `lna-core-envelope` bench at the same
  45 cells. Not filed; see the open questions.

## Later

- **Item 6, statistical evidence.** Needs a `klt yield` envelope on the matched
  DUT. The tiers doc gives two routes (add statistical rows through a ratified
  decision record, or declare the gap); `spec/target-spec.md` §"Statistical
  coverage" lists every measured row as statistically unmeasured.
- **Items 5 and 8 turn `met` only when the `nf` row passes.** Both are already
  cited and regenerate mechanically; no separate work is planned for them.
- **IIP3 numeric target.** Stays DRAFT until its own decision record; the
  measurement protocol is ratified (`spec/target-spec.md`, IIP3 row).
- **Bump the `klt` signoff pin when a release after 0.9.2 lands.** Precedent:
  #235, #272. The campaign client floor in `sim/pdk.json` is a separate floor
  by design.

## Blocked and waiting

- **#201** (native PDK DRC) is an open operator decision: which permitted
  evidence worker runs the pinned native deck. The issue records that the
  workers now report KLayout 0.30.12; `layout/run_native_drc.py` is committed
  and `layout/lna_core/` has no native report yet.
- **#230** is blocked behind #201 and **#232** behind #230, as re-checked on
  the issues (2026-12-03, 2026-12-11).
- **#227** (live `klt artifact verify`) needs a ruling on who runs it; a
  Builder cannot meet its acceptance on a shared dispatch host.
- **#310** (evidence-record merge conflicts) is parked by operator ruling on
  klayout-tools#5945, a mergeable record format. Until then the churn is
  accepted and every pin stays.
- **#4** is the standing T1 tracker and **#1** a standing digest; neither is
  drawable work.

## Not planned

- Relaxing a ratified row to make a result pass (`CLAUDE.md`). Decision
  record 0004 records Options B and D as not taken.
- Adopting the 80-unit emitter array, or tuning the cascode `V_CE` split for
  NF, if decision record 0005 is ruled as proposed.
- A 5 to 6 GHz variant: out of scope without its own decision record
  (`spec/target-spec.md`, Band row).
- Dropping evidence pins or minting evidence in CI after merge to avoid
  conflicts (operator ruling on #310).

## Open direction questions

1. Decision record 0005 is still `proposed` although #58 is closed. Does the
   operator rule it as written (80-unit array not adopted, cascode split
   retired as an NF lever)?
2. Should the next NF lever be filed now, and in which order: the bench-only
   `rbm`/`rbi` bracket first, or straight to a drawn and extracted RF cascode
   pair?
3. Is #230 (LVS through the PDK runset) really gated on #201 (the native DRC
   evidence run), or may it proceed on its own? #230's body lists only #228,
   now closed, as its dependency.
4. For T1 item 6, which route does this block take: add statistical rows to
   the spec through a decision record and supply `klt yield` evidence on the
   matched DUT, or declare item 6 a gap? No open issue tracks either.
5. Is ratifying the IIP3 numeric target part of reaching T1 for this block, or
   does it stay a declared gap?
