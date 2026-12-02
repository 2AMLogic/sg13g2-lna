# Work Plan

<!-- guide:plan-body:start -->
_Generated: 2026-12-02T12:51:34Z (snapshot; compare against live labels)_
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

_None._

## Issues with Open PRs (Not Dispatchable)

`loom:issue` issues an open linked PR already holds — native admission would refuse them (`OPEN_PR`); listed with the PR and its stage, not counted above.

_None._

## In Progress

Issues currently being built (`loom:building`).

- **#336**: operator: refresh spec/target-spec.md disclosure cells (Gain/NF/S11/S22/Stability rows + open-work list) once #27 closes
- **#538**: Scope feed_study.py match-solve to lp_noise:q10 and reuse matching_solver helpers
- **#539**: Share report-envelope parsing between core_envelope_campaign and reduce_core_envelope_campaign and drop dead helpers
- **#540**: Share marker validation so the results-table check rejects duplicate tables

## PRs Awaiting Review

PRs waiting on Judge (`loom:review-requested`).

- **#544**: refactor(sim): narrow feed_study match-solve, reuse solver helpers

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
- **#543**: Reuse validate_sp_log in parse_core_envelope and drop duplicate regex log parser *(hermit)*

## Epics

_None._

## Backlog Balance

| Bucket | Count |
|------|-------|
| Operator merge-risk holds | 3 |
| Very important | 0 |
| Important | 0 |
| Ready (`loom:issue`, net of holds/building/open-linked-PRs) | 0 |
| In Progress (`loom:building`) | 4 |
| Held, no other bucket | 7 |
| PRs awaiting review | 1 |
| Approved PRs awaiting merge | 3 |
| Curated | 5 |
| Architect / Hermit proposals | 3 |
| Active epics | 0 |
<!-- guide:plan-body:end -->
