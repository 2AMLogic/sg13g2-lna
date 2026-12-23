# Work Plan

<!-- guide:plan-body:start -->
_Generated: 2026-12-22T16:04:50Z (snapshot; compare against live labels)_
## Operator Attention: Merge-Risk-Hold Pileup

Judge-approved PRs under a hold (`loom:blocked` or `loom:operator`) — a human merge decision, or the prerequisite shown, is missing.

- **#682**: feat: report the matched DUT's broadband determinant at all 45 cells *(held: champion ratification hold)*
- **#687**: Bump Repo Skills 0.29.20 -> 0.29.29 *(held: champion merge-risk hold)*
- **#688**: docs(spec): record the operator's acceptance of DR-0005 as written *(held: champion ratification hold)*

## Very Important

`loom:very-important` (one counts per workspace); every stage takes these first.

_None._

## Important

`loom:important`; taken before unlabelled work.

- **#201**: Worker capability request: compatible standalone KLayout for native PDK evidence *(held)*
- **#230**: T1 item 4 (LVS clean): LVS match with npn13G2 recognized via the PDK runset path *(held)*
- **#678**: Record the operator’s disposition of the DR-0005 emitter-array recommendation

## Ready

Human-approved issues (`loom:issue`) ready for implementation — excluding held (`loom:blocked`/`loom:operator`/`loom:frozen`), `loom:building`, and issues with an open linked PR (native admission `OPEN_PR`; listed under Issues with Open PRs).

_None._

## Issues with Open PRs (Not Dispatchable)

`loom:issue` issues an open linked PR already holds — native admission would refuse them (`OPEN_PR`); listed with the PR and its stage, not counted above.

_None._

## In Progress

Issues currently being built (`loom:building`).

- **#678**: Record the operator’s disposition of the DR-0005 emitter-array recommendation
- **#679**: Report the broadband S-matrix determinant at all 45 matched-DUT corners

## PRs Awaiting Review

PRs waiting on Judge (`loom:review-requested`).

_None._

## Approved (Awaiting Merge)

PRs that passed review (`loom:pr`); unmarked PRs are queued for Champion auto-merge, PRs marked `*(held …)*` are not (the hold decides).

- **#682**: feat: report the matched DUT's broadband determinant at all 45 cells — closes #679 *(held: champion ratification hold)*
- **#687**: Bump Repo Skills 0.29.20 -> 0.29.29 *(held: champion merge-risk hold)*
- **#688**: docs(spec): record the operator's acceptance of DR-0005 as written — closes #678 *(held: champion ratification hold)*

## Proposed

Issues carrying `loom:curated`.

- **#4**: Gap-to-T1 tracker: artifact-presence checklist (schematic through repo hygiene) *(curated)* *(held)*
- **#201**: Worker capability request: compatible standalone KLayout for native PDK evidence *(curated)* *(held)*
- **#227**: Live verification: klt artifact verify against the real broker with SIM_ARTIFACT_STORE=1 (follow-up to PR #223) *(curated)* *(held)*

## Proposed (Architect / Hermit)

_None._

## Epics

_None._

## Backlog Balance

| Bucket | Count |
|------|-------|
| Operator merge-risk holds | 3 |
| Very important | 0 |
| Important | 3 |
| Ready (`loom:issue`, net of holds/building/open-linked-PRs) | 0 |
| In Progress (`loom:building`) | 2 |
| Held, no other bucket | 3 |
| PRs awaiting review | 0 |
| Approved PRs awaiting merge | 3 |
| Curated | 3 |
| Architect / Hermit proposals | 0 |
| Active epics | 0 |
<!-- guide:plan-body:end -->
