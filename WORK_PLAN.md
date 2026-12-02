# Work Plan

<!-- guide:plan-body:start -->
_Generated: 2026-12-02T22:42:37Z (snapshot; compare against live labels)_
## Operator Attention: Merge-Risk-Hold Pileup

Judge-approved PRs under a hold (`loom:blocked` or `loom:operator`) — a human merge decision, or the prerequisite shown, is missing.

- **#381**: docs(spec): propose DR-0004 amendment making narrow disclosure-cell refreshes Builder work *(held: champion ratification hold)*
- **#530**: chore(loom): resync installed Loom to v0.20.70 *(held: champion merge-risk hold)*
- **#542**: refactor(sim): share one report-envelope reader between the core-envelope gate and reducer *(held: champion merge-risk hold)*

## Very Important

`loom:very-important` (one counts per workspace); every stage takes these first.

_None._

## Important

`loom:important`; taken before unlabelled work.

_None._

## Ready

Human-approved issues (`loom:issue`) ready for implementation — excluding held (`loom:blocked`/`loom:operator`/`loom:frozen`), `loom:building`, and issues with an open linked PR (native admission `OPEN_PR`; listed under Issues with Open PRs).

- **#583**: Share IIP3 drive-level validation so replay rejects overlapping lists

## Issues with Open PRs (Not Dispatchable)

`loom:issue` issues an open linked PR already holds — native admission would refuse them (`OPEN_PR`); listed with the PR and its stage, not counted above.

_None._

## In Progress

Issues currently being built (`loom:building`).

- **#336**: operator: refresh spec/target-spec.md disclosure cells (Gain/NF/S11/S22/Stability rows + open-work list) once #27 closes
- **#539**: Share report-envelope parsing between core_envelope_campaign and reduce_core_envelope_campaign and drop dead helpers
- **#562**: Reuse validated tables and logs in parse_lna_sweep and render_results, and drop unused CLI flags
- **#563**: Compute bias shift once so the campaign headline counts comparable cells
- **#565**: Reuse log reads, sensitivity baselines, and qmap rows in lna-matching-feasibility
- **#567**: Index tracked paths once and reuse file reads and evidence lookups in check-testbench-inventory.py
- **#572**: Read snapshot files once and deduplicate value tallies in mc_campaign.py
- **#573**: Cache layout-freshness inputs and fixtures and fix malformed-JSON diagnostics
- **#575**: Read characterization-report inputs once, drop dead bindings, and guard malformed JSON

## PRs Awaiting Review

PRs waiting on Judge (`loom:review-requested`).

- **#569**: fix: gate the all-cell bias-attribution claim on comparable-cell count
- **#574**: refactor: index tracked paths once and cache reads in item-9 checker
- **#578**: refactor(sim): reuse matching-study logs, baselines and solved Q-map cells
- **#579**: refactor(sim): single-pass snapshot reads and tallies in mc_campaign
- **#580**: perf(layout): cache freshness inputs and fixtures and fix malformed-JSON handling
- **#584**: fix: read characterization inputs once and report malformed evidence

## Approved (Awaiting Merge)

PRs that passed review (`loom:pr`); unmarked PRs are queued for Champion auto-merge, PRs marked `*(held …)*` are not (the hold decides).

- **#381**: docs(spec): propose DR-0004 amendment making narrow disclosure-cell refreshes Builder work — closes #336 *(held: champion ratification hold)*
- **#530**: chore(loom): resync installed Loom to v0.20.70 *(held: champion merge-risk hold)*
- **#542**: refactor(sim): share one report-envelope reader between the core-envelope gate and reducer — closes #539 *(held: champion merge-risk hold)*

## Proposed

Issues carrying `loom:curated`.

- **#4**: Gap-to-T1 tracker: artifact-presence checklist (schematic through repo hygiene) *(curated)* *(held)*
- **#58**: design: adopt the larger emitter array and measure the cascode split against the NF row (decision record 0004, Option C, first lever) *(curated)* *(held)*
- **#201**: Worker capability request: compatible standalone KLayout for native PDK evidence *(curated)* *(held)*
- **#227**: Live verification: klt artifact verify against the real broker with SIM_ARTIFACT_STORE=1 (follow-up to PR #223) *(curated)* *(held)*
- **#336**: operator: refresh spec/target-spec.md disclosure cells (Gain/NF/S11/S22/Stability rows + open-work list) once #27 closes *(curated)*

## Proposed (Architect / Hermit)

- **#68**: sim: Monte Carlo on the DR-0003 bias core and an explicit statistical-row classification (T1 item 6) *(architect)* *(held)*
- **#495**: Remove the local ngspice requirement from the fleet Monte Carlo runner *(hermit)* *(held)*

## Epics

_None._

## Backlog Balance

| Bucket | Count |
|------|-------|
| Operator merge-risk holds | 3 |
| Very important | 0 |
| Important | 0 |
| Ready (`loom:issue`, net of holds/building/open-linked-PRs) | 1 |
| In Progress (`loom:building`) | 9 |
| Held, no other bucket | 7 |
| PRs awaiting review | 6 |
| Approved PRs awaiting merge | 3 |
| Curated | 5 |
| Architect / Hermit proposals | 2 |
| Active epics | 0 |
<!-- guide:plan-body:end -->
