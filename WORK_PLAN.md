# Work Plan

<!-- guide:plan-body:start -->
_Generated: 2026-12-31T17:31:20Z (snapshot; compare against live labels)_
## Operator Attention: Merge-Risk-Hold Pileup

Judge-approved PRs under a hold (`loom:blocked` or `loom:operator`) — a human merge decision, or the prerequisite shown, is missing.

_None._

## Very Important

`loom:very-important` (one counts per workspace); every stage takes these first.

- **#232**: T1 item 7 (post-layout): klt pex delta report on the full-block layout *(held)*

## Important

`loom:important`; taken before unlabelled work.

- **#693**: Measure how much hot-corner noise figure the HBT base resistance costs, with a model-parameter bracket *(held)*

## Ready

Human-approved issues (`loom:issue`) ready for implementation — excluding held (`loom:blocked`/`loom:operator`/`loom:frozen`), `loom:building`, and issues with an open linked PR (native admission `OPEN_PR`; listed under Issues with Open PRs).

_None._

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
- **#232**: T1 item 7 (post-layout): klt pex delta report on the full-block layout *(curated)* *(held)*
- **#693**: Measure how much hot-corner noise figure the HBT base resistance costs, with a model-parameter bracket *(curated)* *(held)*
- **#755**: Assign a host-native collector for the December 30 HBT bracket snapshot *(curated)* *(held)*
- **#762**: Forward two reproducible SG13G2 merged PEX defects to klayout-tools *(curated)* *(held)*

## Proposed (Architect / Hermit)

- **#714**: Share the per-cell measurement merge across the core-envelope reducers *(hermit)* *(held)*
- **#753**: Retire the superseded output-match missing subcommand *(hermit)* *(held)*
- **#761**: Reuse the shared runner harness for control-tight probe tests *(hermit)*
- **#765**: Hash and expand each campaign request from the same read *(hermit)*

## Epics

_None._

## Backlog Balance

| Bucket | Count |
|------|-------|
| Operator merge-risk holds | 0 |
| Very important | 1 |
| Important | 1 |
| Ready (`loom:issue`, net of holds/building/open-linked-PRs) | 0 |
| In Progress (`loom:building`) | 0 |
| Held, no other bucket | 1 |
| PRs awaiting review | 0 |
| Approved PRs awaiting merge | 0 |
| Curated | 6 |
| Architect / Hermit proposals | 4 |
| Active epics | 0 |
<!-- guide:plan-body:end -->
