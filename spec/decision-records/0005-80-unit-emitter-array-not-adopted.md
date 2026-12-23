# 0005: The 80-unit emitter array is not adopted — the first Option-C lever leaves every 125 °C cell over the NF row

- **Status**: ruled 2026-12-22 — accepted as written (option `a`, issue
  [#678](https://github.com/2AMLogic/sg13g2-lna/issues/678)). Originally
  `proposed` 2026-12-10; the text from "Context" on is unchanged.
- **Date**: 2026-12-10 (proposed) · 2026-12-22 (ruled)
- **Decided by**: Builder (Loom), issue #58 (proposal) · operator (rjwalters),
  by ruling on issue #678
- **Issue**: [#58](https://github.com/2AMLogic/sg13g2-lna/issues/58)

> **Status update, 2026-12-22 (operator ruling on
> [#678](https://github.com/2AMLogic/sg13g2-lna/issues/678)):** the operator
> (rjwalters, attended `/fleet:decide` round `20261222-r47`, `r47-o07`) chose
> option `a`, accept this record as written, over option `b` (accept the array
> rejection but keep the cascode split open pending the matched-DUT NF result)
> and option `c` (defer and name the evidence needed). The status reads
> `ruled`, as in [DR-0004](0004-achievable-gain-nf-power-envelope.md), and not
> `ratified`: the TEMPLATE keeps that word for the two-key act on
> `spec/target-spec.md` rows, and this record binds no row. The proviso below
> was written while this record was `proposed`. The design decision is now
> made; the record still ratifies nothing, and everything else in the proviso
> still holds. The decision stands as the "Decision" section states it:
>
> - **The 80-unit emitter array (`s_fixi_a80`) is not adopted.** `design/`
>   keeps the committed `Nx=8` RF cascode pair and the `w=512u` island mirror.
> - **The cascode `V_CE` split is retired as an NF lever.** It is not tuned
>   for noise figure.
> - **The next lever is a base-resistance-optimised emitter layout**, as
>   "Next lever" below describes it.
>
> The ruling is made on the evidence this record states: the pre-match bench
> (record `20261210-061700-7ce43348`, ideal or bracketed passives, no layout),
> where the array misses the NF row at all 15 cells at 125 °C and the split
> moves NF by at most 0.0132 dB from the committed divider at the three hot
> cells swept. It changes no RATIFIED row of
> [`spec/target-spec.md`](../target-spec.md) and no earlier record, the NF row
> is not relaxed, and `design/` is unchanged. It decides neither the
> matched-DUT NF result for T1 nor the order of any base-resistance
> experiments: each has its own evidence or decision in
> [`ROADMAP.md`](../../ROADMAP.md). A later change to this decision is a new
> record that supersedes this one, per the append-only rule in
> [`spec/README.md`](../README.md).
>
> **DUT label in the evidence.** The netlist headers in that record's snapshot
> name `design/netlist/lna.spice` beside sha256 `23f9445b…`. The path is wrong
> and the hash is right: the netlist those decks inline is
> [`sim/pre-match-dut/lna.pre27.spice`](../../sim/pre-match-dut/lna.pre27.spice),
> as "Evidence" says. The snapshot is append-only and stays as generated; see
> "Provenance" in
> [`sim/lna-core-envelope/README.md`](../../sim/lna-core-envelope/README.md).
>
> The original proviso text is preserved:
>
> **This record changes no RATIFIED row of
> [`spec/target-spec.md`](../target-spec.md) and no earlier record.** It
> states a cost decision on one design lever and names the next one. `proposed`
> ratifies nothing (TEMPLATE status vocabulary), and it does not edit
> `design/`: the committed core is unchanged.

## Context

[DR-0004](0004-achievable-gain-nf-power-envelope.md) measured that the RATIFIED
NF < 1.5 dB row holds at none of the 45 PVT cells on the committed core and at
30 of 45 on an 80-unit emitter array (`s_fixi_a80`), and never at 125 °C. The
operator ruled on 2026-10-08 to spend the design levers DR-0004 lists as
untried before any question about the NF row is asked (Option C). Issue #58 is
the first of them: adopt the larger array if it survives a cost check, and
measure whether the cascode `V_CE` split moves NF.

Both are now measured on the batch fleet in record
`20261210-061700-7ce43348` (`sim/lna-core-envelope/records/`): the committed
core and the 80-unit array over the 45-cell box on five loss bases, and a
7-point cascode-divider sweep at three hot cells.

## Decision

1. **`s_fixi_a80` is not adopted.** `design/lna.sch` and
   `design/netlist/lna.spice` keep the committed `Nx=8` RF cascode pair and the
   `w=512u` island mirror. On the worst cell the array lowers NFmin@290 by
   1.55 dB (3.42 to 1.87 dB) and NF by 1.86 dB (3.78 to 1.91 dB), but it still
   misses the row at all 15 cells at 125 °C, and it costs ten times the
   emitter area and about seven times the input capacitance, which the input
   matching network (#27) would have to absorb.
2. **The cascode `V_CE` split is retired as an NF lever.** Over seven divider
   points it moves NF at the hot cells by at most 0.013 dB.
3. **The next lever is a base-resistance-optimised emitter layout.** It is a
   layout variable this bench cannot see; "Next lever" below says what
   measuring it needs.

No ratified value changes, and no question about the NF row is put to the
operator by this record.

## Evidence

All numbers are from record `20261210-061700-7ce43348`
(`sim/lna-core-envelope/records/20261210-061700-7ce43348-{cells,split}.csv`),
unless a record is named. NF is the 50 Ω-source noise figure at T0 = 290 K
(`nf290_db_worst`, the quantity the NF row compares); NFmin@290 is ngspice's
`sp` NFmin re-referenced to 290 K, a noise-match bound. Passives are ideal
unless a loss basis is named. The DUT is the pre-matching committed core
(`sim/pre-match-dut/lna.pre27.spice`).

**The bench is the committed one.** The campaign's control case re-runs the
committed core and reproduces `lna-characterization` record
`20260926-122301-088c734` under the operator-ruled comparison: of 270
compared values 83 are within 1e-6, 167 at the reference's stored precision,
17 inside the ratified DC operating-point band (`5e-4`), 3 are unresolved
within one stored unit and none drifts. The three unresolved values are
attributed to solver-path-dependent operating-point convergence by the
single-cell follow-up kept beside the record; no tolerance was relaxed.

**1. The array meets the row at the cold and nominal cells and at no hot
cell.** Case `grid__s_fixi_a80__ideal` against `grid__s_ctrl_a8__ideal`. All
45 array cells are forward-active; four committed-core cells at −40 °C/1.62 V
are marginal (Q1's base-collector junction forward biased by more than 0.3 V)
and are excluded from its counts:

| cells | `s_ctrl_a8` (committed) | `s_fixi_a80` |
|---|---|---|
| cells with NF < 1.5 dB | 0 of 45 | **30 of 45** |
| at −40 °C (15 cells) | NF 1.843–2.485 dB, 0 pass | NF 0.842–0.964 dB, **15 pass** |
| at 27 °C (15 cells) | NF 2.329–3.012 dB, 0 pass | NF 1.146–1.319 dB, **15 pass** |
| at 125 °C (15 cells) | NF 3.043–3.776 dB, 0 pass | NF **1.633–1.912 dB, 0 pass** |

Worst hot cell, both cores `wcs`/125 °C/1.62 V: NF 3.7759 dB (committed) and
**1.9116 dB** (array), a gap to the row of **0.412 dB**; NFmin@290 3.4239 and
**1.8702 dB**, a gap of **0.370 dB**. Best hot cell, `bcs`/125 °C/1.98 V: NF
1.6332 dB, NFmin@290 1.6007 dB. At 125 °C the array's NF exceeds 1.5 dB by
0.40–0.41 dB at `wcs`, 0.25–0.26 dB at `typ`, `sf` and `fs`, and 0.13–0.14 dB
at `bcs`. The binding corner is `wcs`.
Bias over the box: the array draws I_C1 2.95–3.93 mA at V_CE1 0.64–1.16 V and
V_CE2 0.79–1.01 V (`J_C` 0.32–0.43 mA/µm²); the committed core 3.66–4.15 mA
at V_CE1 0.58–1.06 V and V_CE2 0.88–1.08 V.

**2. Passive loss widens the hot-cell gap.** `s_fixi_a80`, worst hot cell,
gap to 1.5 dB as NF / NFmin@290: ideal 0.412 / 0.370 dB; EM-extracted 5-turn
`Lc` with ideal `Le` 0.501 / 0.458 dB; `Le` at Q = 20 0.515 / 0.472 dB; Q = 10
0.616 / 0.568 dB; Q = 5 0.811 / 0.746 dB, where only 15 of 45 cells pass. The
`le_q*` bases are a resistance bracket, not an extracted model of the whole
passive set (#56), so they bound what loss costs and predict nothing. The
committed core is 0 of 45 on every basis.

**3. The cost is area and input capacitance.** Emitter area per RF HBT:
0.9216 µm² (8 units) against **9.216 µm²** (80 units), so the cascode pair
goes from 1.84 to 18.4 µm². Input capacitance `cin_ff_mid` = Im(Y11)/ω at
2.44175 GHz: at `typ`/27 °C/1.80 V **32.0 fF against 219.7 fF**, and over the
box 25.2–40.1 fF against 168.5–318.8 fF. At the same cell the array measures
NF 1.2206 dB (committed 2.6559 dB), unmatched |S21| 12.31 dB (11.46 dB) and
P_dc 6.99 mW (8.49 mW).

**4. What the array would leave the matching network.** The loss #27's
networks may add before the row fails is 1.5 − NFmin@290: on the array
**0.569–0.704 dB at −40 °C, 0.214–0.395 dB at 27 °C and nothing at 125 °C**
(−0.370 to −0.101 dB). On the committed core it is negative at every cell.

**5. The other ratified rows are unchanged by the lever.** P_dc < 10 mW holds
at 45 of 45 cells on both cores (array 5.29–8.41 mW, committed 7.19–9.77 mW).
Unmatched |S21| is 10.77–13.01 dB on the array against 10.27–12.22 dB
committed; the Gain (S21) > 15 dB row binds the matched DUT and is not
evaluated here. Broadband μ < 1 somewhere in 10 MHz–30 GHz at 45 of 45 cells
on both (minimum 0.99994909 on the array, 0.99999592 committed): the
stability failure the committed core has is not retired, and is slightly
deeper on the array.

**6. The cascode split does not move NF.** `-split.csv`: `R2a`/`R2b` from
1750/10250 Ω to 250/11750 Ω at `wcs`/125 °C/1.62 V, `typ`/125 °C/1.80 V and
`bcs`/125 °C/1.98 V, both cores. All 42 points are forward-active and inside
the model card's V_CE box; none is invalid. Raising `vb2` lowers V_CE2 (to
0.69–0.70 V on the array at the top point, 0.79–0.81 V committed) and changes
NF by at most **0.0044 dB committed and 0.0132 dB on the array**; lowering it
does the reverse.

**Not backed by a committed testbench:** the array's layout. No layout,
extraction, pad or interconnect model is in any number above; the base
resistance and wiring capacitance of 80 parallel emitters are absent and can
only make the measured NF worse. There is no mismatch or Monte Carlo data,
and the HBT process axis has three real corners (`sf` and `fs` duplicate
`typ`, visible above as identical rows).

## Next lever: a base-resistance-optimised emitter layout

`r_b` is the dominant hot-corner noise term and a layout variable
(DR-0004, Option C; none of its evidence contains a layout or an
extraction). Measuring it needs a **drawn layout of the RF cascode pair and
its extraction**: the emitter fingers, the base contact placement between
them and the metal routing determine `r_b` and the wiring capacitance. The
evidence would be the extracted netlist re-run on this same bench as a new
variant, at the same 45 cells and loss bases, and compared cell for cell with
`grid__s_fixi_a80__ideal`.

A bench-only proxy exists: bracket the `npn13G2` `rbm`/`rbi` model parameters
and read how much hot-cell NF each step of `r_b` buys. That says how much
headroom the lever has; it is not evidence about any layout and cannot
support adoption.

## Alternatives considered

- **Adopt `s_fixi_a80` now** — not chosen. The 50 Ω-source NF at 290 K
  exceeds 1.5 dB at all 15 cells at 125 °C, by 0.133–0.412 dB on ideal
  passives. At the worst hot cell (`wcs`/125 °C/1.62 V) the NF gap is
  0.412 dB on ideal passives and 0.501–0.811 dB across the four passive-loss
  cases. The corresponding worst-cell NFmin@290 gaps are 0.370 dB and
  0.458–0.746 dB. The array costs ten times the emitter area and about seven
  times the input capacitance and leaves the stability failure in place.
  Improved NF alone does not carry that cost.
- **Adopt a smaller array (`s_fixi_a20`, `s_fixi_a40`)** — not chosen. Record
  `20260926-180931-90b07a0` has them at 12 and 27 of 45 cells under the row
  on NFmin@290, and at 0 of 15 hot cells: the same binding limit for less
  benefit.
- **Adopt the array with a re-split cascode** — not chosen. The split moves
  NF by at most 0.013 dB (Evidence 6).
- **Adopt the array as a cold-and-nominal part** (DR-0004 Option B taken
  together with the sizing change) — coherent as a position on the spec, but
  that position is the operator's, and this record does not recommend paying
  the area for a part that fails the cells that bind.
- **Ask whether the row should bind at 125 °C** (DR-0004 Option D) — not this
  record's question. The operator ruled Option C first; one lever remains.

## Consequences

- `design/` is unchanged: no schematic or netlist edit, nothing to re-run,
  and the NF row still holds at 0 of 45 cells on the committed core.
- DR-0004's Option C has one lever left unmeasured. If the layout lever also
  leaves a gap at 125 °C, the measured hot-cell floor stays above the row and
  the spec question returns to the operator with three levers spent.
- The input matching network (#27) has no NF loss budget on the committed
  core at any cell. Its insertion loss adds to NF; it is not a remedy for
  this row.
- Record `20261210-061700-7ce43348` stays valid as the measurement of both
  levers whatever the operator decides here; a later layout lever compares
  against it cell for cell.
- The cascode-divider sweep is evidence only for divider points that keep
  both HBTs forward-active at the three hot cells swept. It says nothing
  about other cells, or about a split that leaves forward-active.
