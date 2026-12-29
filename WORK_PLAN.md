# Work Plan

<!-- guide:plan-body:start -->
_Generated: 2026-12-29T07:21:11Z (snapshot; compare against live labels)_
## Operator Attention: Merge-Risk-Hold Pileup

Judge-approved PRs under a hold (`loom:blocked` or `loom:operator`) — a human merge decision, or the prerequisite shown, is missing.

_None._

## Very Important

`loom:very-important` (one counts per workspace); every stage takes these first.

- **#230**: T1 item 4 (LVS clean): LVS match with npn13G2 recognized via the PDK runset path *(held)*

## Important

`loom:important`; taken before unlabelled work.

- **#232**: T1 item 7 (post-layout): klt pex delta report on the full-block layout *(held)*
- **#693**: Measure how much hot-corner noise figure the HBT base resistance costs, with a model-parameter bracket *(held)*
- **#720**: Place the base-resistance bracket collection on a batch submit worker

## Ready

Human-approved issues (`loom:issue`) ready for implementation — excluding held (`loom:blocked`/`loom:operator`/`loom:frozen`), `loom:building`, and issues with an open linked PR (native admission `OPEN_PR`; listed under Issues with Open PRs).

- **#720**: Place the base-resistance bracket collection on a batch submit worker

## Issues with Open PRs (Not Dispatchable)

`loom:issue` issues an open linked PR already holds — native admission would refuse them (`OPEN_PR`); listed with the PR and its stage, not counted above.

_None._

## In Progress

Issues currently being built (`loom:building`).

_None._

## PRs Awaiting Review

PRs waiting on Judge (`loom:review-requested`).

_None._

## Approved (Awaiting Merge)

PRs that passed review (`loom:pr`); unmarked PRs are queued for Champion auto-merge, PRs marked `*(held …)*` are not (the hold decides), and PRs marked `*(draft: not queued)*` are drafts the Champion queue skips.

_None._

## Proposed

Issues carrying `loom:curated`.

- **#4**: Gap-to-T1 tracker: artifact-presence checklist (schematic through repo hygiene) *(curated)* *(held)*
- **#227**: Live verification: klt artifact verify against the real broker with SIM_ARTIFACT_STORE=1 (follow-up to PR #223) *(curated)* *(held)*
- **#230**: T1 item 4 (LVS clean): LVS match with npn13G2 recognized via the PDK runset path *(curated)* *(held)*
- **#693**: Measure how much hot-corner noise figure the HBT base resistance costs, with a model-parameter bracket *(curated)* *(held)*
- **#720**: Place the base-resistance bracket collection on a batch submit worker *(curated)*

## Proposed (Architect / Hermit)

- **#713**: Retire the test-only Q-study boundary synthesis helper *(hermit)* *(held)*
- **#714**: Share the per-cell measurement merge across the core-envelope reducers *(hermit)* *(held)*
- **#715**: Derive layout router vias from the channel metal pair *(hermit)* *(held)*

## Epics

_None._

## Backlog Balance

| Bucket | Count |
|------|-------|
| Operator merge-risk holds | 0 |
| Very important | 1 |
| Important | 3 |
| Ready (`loom:issue`, net of holds/building/open-linked-PRs) | 1 |
| In Progress (`loom:building`) | 0 |
| Held, no other bucket | 1 |
| PRs awaiting review | 0 |
| Approved PRs awaiting merge | 0 |
| Curated | 5 |
| Architect / Hermit proposals | 3 |
| Active epics | 0 |
<!-- guide:plan-body:end -->
