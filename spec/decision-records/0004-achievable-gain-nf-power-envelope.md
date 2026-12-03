# 0004: The achievable (gain, NF, P_dc) envelope on `npn13G2`, and what the RATIFIED NF row costs

- **Status**: ruled 2026-10-08 — Option A adopted (disclosure-note correction, no ratified value changes; issue [#57](https://github.com/2AMLogic/sg13g2-lna/issues/57)); Option C in progress ([#58](https://github.com/2AMLogic/sg13g2-lna/issues/58)); Options B and D not taken. Originally `proposed` 2026-09-26; analysis below unchanged. **Amendment 2026-11-17 appended** (issue [#336](https://github.com/2AMLogic/sg13g2-lna/issues/336)): disclosure-cell-refresh delegation, `proposed` and **pending ratification** — until ratified it authorises nothing and disclosure-cell refreshes remain the operator's act (see [§Amendment 2026-11-17](#amendment-2026-11-17--the-narrow-disclosure-cell-refresh-becomes-builder-work)).
- **Date**: 2026-09-26
- **Decided by**: Builder (Loom), issue #52 — **drafted for the operator to
  rule on; this record decides nothing by itself**
- **Issue**: [#52](https://github.com/2AMLogic/sg13g2-lna/issues/52)

> **This record does not relax, edit or reinterpret any RATIFIED row of
> [`spec/target-spec.md`](../target-spec.md).** Per `CLAUDE.md` an agent does
> not move a ratified row to make results pass, and per the TEMPLATE's status
> vocabulary a `proposed` record ratifies nothing on its own. Every RATIFIED
> row is an **input** here. What this record does is state, from measurement,
> which of those rows can hold simultaneously and at which PVT cells, what
> each one costs the others, and what the options are — so that the operator
> can decide, on evidence, whether anything needs to change and what.

## Context

`spec/target-spec.md`'s Gain (S21) > 15 dB and NF < 1.5 dB rows have been
carrying disclosed failing-spec notes since the DR-0003 re-baseline (record
`20260926-122301-088c734`, issue #49 / PR #51). Issue #52 was opened because
those notes had nowhere to go: #27 owns the matching networks and its own
body records that adding them cannot close either row, so the question *"is
this reachable at all, and at what price"* had no home.

Two of the premises that framing rested on turn out not to survive
re-derivation, and one does. All three are established below from committed
evidence, with the record id and column behind every number.

## Decision

**This record proposes nothing be changed today.** It asks the operator to
choose among four options in "Options for the operator" below, and it states
the one thing the evidence says without ambiguity:

> **On `npn13G2` inside the RATIFIED P_dc < 10 mW row, the Gain > 15 dB row
> is reachable at 45 of 45 cells and the NF < 1.5 dB row is reachable at the
> 30 cold and nominal cells but at NONE of the 15 hot (125 °C) ones.** The
> residual binding constraint on the NF row is **temperature**: it is not
> power (the best NF variant is also the *lowest*-power one), not the
> matching network (`NFmin` is already the ideal-match floor), and not device
> sizing either — sizing is the one lever that does move it, by 1.55 dB, and
> it still leaves every hot cell short. Across 15 DUT variants × 45 PVT
> cells, the best noise figure measured at any 125 °C cell is
> **NFmin = 1.601 dB at T0 = 290 K** (`s_fixi_a80`, `bcs`/125 °C/1.98 V) —
> 0.10 dB over the row before any matching-network loss, any layout
> parasitic, or any real inductor.

Stated as the envelope issue #52 asks for, with the sizing attached:

| rows | holds? | at what geometry / bias |
|---|---|---|
| P_dc + Gain | **45/45 cells** | the committed `Nx=8`, `J_C` 3.97–4.50 mA/µm², `V_CE1` 0.575–1.063 V / `V_CE2` 0.885–1.077 V, with the output network the S22 row already requires at any inductor Q ≥ 3 (Evidence 2). Also 45/45 *unmatched* on a two-stage probe (`t_bal`, 10×4 + 10×2, `J_C` 0.50–0.63 mA/µm², 6.27–9.38 mW). |
| P_dc + Gain + NF | **30/45 cells** (all −40 °C and 27 °C) | `s_fixi_a80` — 80 unit emitters at the committed current, `J_C` 0.32–0.43 mA/µm², 5.29–8.41 mW. NFmin@290 0.796–1.286 dB cold/nominal. |
| P_dc + Gain + NF at 125 °C | **0/45, on every variant tried** | best hot-cell NFmin@290 anywhere in the campaign is 1.601 dB. |
| …+ the RATIFIED μ > 1 stability row | **only on `t_bal`**, and then NF holds at 15/45 | `t_bal` is the only one of 15 variants with 0 sub-unity μ points in 6300 swept frequencies; every single-stage variant, including the committed core, violates at 45/45 out of band. |

Three caveats that belong in the same breath as the table: the gain figure is
an *upper* bound that charges the output tank's own finite-Q loss but **not**
the matching networks' insertion loss (#27's budget); the 80-unit emitter
array's layout parasitics are entirely unmodelled; and the `J_C`/`V_CE`
ranges above are measured spans over the 45-cell box, not design targets.

The gain row's apparent shortfall, by contrast, is an artefact of the metric
used to state it, and this record **proposes** it be treated as withdrawn
(see Evidence — 2). That withdrawal is a `spec/` act, so it is Option A
below, not something this record performs.

## Evidence

All numbers below are reproducible from committed files with the stated
command. Two records carry them:

- **`sim/lna-characterization/records/20260926-122301-088c734`** — the
  committed campaign on `design/netlist/lna.spice` (sha256 `23f9445b…`),
  the DUT on `main`. Bench definitions in that experiment's README: 50 Ω
  both ports, ngspice `sp`, NF from a noiseless-`Rs`/`RL` `.noise` with the
  source term re-introduced analytically, `.options gmin=1e-10`, ideal
  passives.
- **`sim/lna-core-envelope/records/20260926-180931-90b07a0`** — new with
  this record: **the same bench**, character-for-character, over 15 DUT
  variants × the same 45-cell PVT grid (675 decks). Its control variant
  `s_ctrl_a8` is the unmodified committed netlist and reproduces the
  campaign record to a worst relative difference of **0.000e+00** across all
  45 cells on the six columns the parser asserts on (`s21_db_min`,
  `s11_db_worst`, `nfmin_sp_db_at_band_lo`, `nf290_db_worst`, `pdc_w`,
  `ic1_a`) — bit-identical, and the parser exits non-zero rather than
  writing a record if that drift ever exceeds 1e-6. Independently spot-
  checked on two further columns (`s22_db_worst`, `nf_sp_db_at_band_lo`,
  also 0.000e+00) and on the stability columns, where `mu_inband_min`,
  `mu_broadband_min` and `k_inband_min` agree to ≤ 4.9e-7 relative rather
  than exactly. That residue is display precision, not a different
  measurement: `sim/lna-characterization/parse_lna_sweep.py` formats those
  three to **6** decimals and `parse_core_envelope.py` to **8**, from the
  same raw sweep values. Every variant number therefore rests on a bench
  proven identical to the committed one.

### 1. The device-level corroboration is withdrawn — the two NF benches measure different things, and the device one points the wrong way

Issue #52's Evidence section cites the committed device campaign
(`sim/hbt-characterization/records/20260921-124900-d6da30a-summary.csv`,
column `noise_optimum_nf_db_corrected_fixed_t0`) for the claim that the
device's own noise optimum sits at `J_C ≈ 14 mA/µm²`, ~3.5× DR-0001's
operating density, and that reaching it costs more power than the P_dc row
allows. **That column is real, correctly computed, and re-derives exactly**
— at `Nx=8`, `scope=in_box`, `V_CE` = 1.0 V it reads 2.2018 dB at
`typ`/−40 °C (`noise_optimum_jc_ma_um2` = 13.81) and 1.5208 dB at
`typ`/125 °C (14.56), spanning 10.33–19.53 mA/µm² of optimum density across
the five process labels, against the committed core's measured 3.97–4.50
mA/µm², i.e. 2.3–4.9× (≈ 3.2–3.5× at `typ`). Nothing about the issue's
arithmetic is wrong. What is wrong is treating it as the *same quantity* as
the circuit bench's `NFmin`. It is **not comparable**, in three independent
ways — each read out of `sim/hbt-characterization/README.md`'s own bench
definitions, not inferred:

- **It is a fixed-50 Ω-source NF minimised over `J_C`** (that README, §"NF —
  50 Ω-referenced noise figure at 2.4 GHz": `Rs = Z0 = RL = 50 Ω`, `NF_dB =
  10·log10(inoise_spectrum²/(4·k·T0·Rs))`). `NFmin` is minimised over
  *source impedance* at fixed bias. These are different minimisations of
  different functions, and they move in **opposite directions with `J_C`** —
  a fixed 50 Ω source favours high `J_C` (it pulls the device's own `Z_opt`
  down toward 50 Ω), while `NFmin` keeps improving as `J_C` falls.
- **It is referenced to T0 = 300.15 K**, not the RATIFIED 290 K (same README;
  the record exists *because* of the issue-#25 source-temperature erratum,
  and its `_corrected_fixed_t0` suffix names the 300.15 K reference it
  corrects *to*).
- **It is a different DUT** — a bare common-emitter `npn13G2` through ideal
  bias tees (that README: "a *bare, unmatched* common-emitter stage"), with
  no `Le` degeneration, no cascode, no `Lc` tank and no bias core attached,
  and its gain column is an `S21 = 2·Vout/Vin` transducer gain rather than
  the `sp`-analysis S21 the circuit bench reports.

The opposition in the first bullet is now **measured, not argued**. From
`records/20260926-180931-90b07a0.csv`, holding `I_C` ≈ 3.3–4.0 mA fixed and
sweeping total emitter area (the `s_fixi_*` family, mirror width scaled
`≈4096u/(Nx·m)`):

| variant | emitter units | `J_C` (mA/µm²) | worst-cell NFmin@290 (dB) | worst-cell P_dc (mW) |
|---|---|---|---|---|
| `s_ctrl_a8` | 8 | 3.97–4.50 | 3.424 | 9.77 |
| `s_fixi_a20` | 20 | 1.52–1.77 | 2.519 | 9.02 |
| `s_fixi_a40` | 40 | 0.71–0.87 | 2.094 | 8.67 |
| `s_fixi_a80` | 80 | 0.32–0.43 | **1.870** | **8.41** |

Moving **away** from the device bench's 14 mA/µm² "optimum" by a factor of
~35 improves the circuit's NF by 1.55 dB *and* lowers its power. The
device-bench corroboration is therefore withdrawn; everything below rests on
the circuit benches alone, as issue #52's second acceptance criterion
permits.

To be precise about what is withdrawn and what is not: the device record is
**not** shown to be wrong, and it is not retracted as evidence for the
question it was built to answer (where a 50 Ω-driven bare HBT's NF bottoms
out in `J_C`, which is DR-0001's §1 subject). What is withdrawn is its use as
*corroboration of a circuit-level `NFmin` claim*, and with it the inference
that the RATIFIED NF row requires a current density the P_dc row cannot
afford. The measured direction is the opposite one.

> Reproduce: the device-bench numbers with
> `python3 -c "import csv; [print(r['corner_label'], r['temp_c'],
> r['noise_optimum_jc_ma_um2'], r['noise_optimum_nf_db_corrected_fixed_t0'])
> for r in csv.DictReader(open('sim/hbt-characterization/records/20260921-124900-d6da30a-summary.csv'))
> if r['nx']=='8' and r['scope']=='in_box' and float(r['vce_v'])==1.0]"`;
> the circuit-bench table with `sim/lna-core-envelope/run_core_envelope.sh`,
> then `records/20260926-180931-90b07a0-variant-summary.csv` columns
> `jc_lo`/`jc_hi`, `nfmin290_hi`, `pdc_hi`.

### 2. The gain row is not out of reach — the "14.42 dB" figure leaves the output terminated in 50 Ω

The available-gain basis quoted on #52 — `|S21|_dB − 10·log₁₀(1 − |S11|²)` =
11.4604 + 2.9556 = **14.416 dB** at the nominal cell — re-derives exactly
(verified against `20260926-122301-088c734-summary.csv`, columns
`s21_db_min` and `s11_db_worst`). Applied per-cell it clears 15 dB at
**3 of 45** cells, exactly as the issue's own `## Verified corrections`
entry states.

But that figure applies an ideal conjugate match at the **input** and leaves
the **output in the bare 50 Ω port**. It is a lower bound on a matched
design's gain, not an upper one — and `spec/target-spec.md`'s S22 row
requires an output network to exist, so the assumption is not one #27 is
free to make. The committed core's output impedance, derived as
`Z = 50·(1+S22)/(1−S22)` from the same record's committed complex `S22` at
`typ`/27 °C/1.80 V, is **0.0427 + j76.50 Ω at the band-bottom sweep point
(2.4 GHz)** — parallel-equivalent **137 kΩ ∥ j76.5 Ω**, i.e. a near-lossless
current source (0.0457 + j77.92 Ω at band mid, 0.0489 + j79.34 Ω at band
top; the conclusion does not turn on which in-band point is quoted). A 50 Ω
termination throws away essentially all of its available power.

Charging the output tank's own loss at a realistic inductor Q — arithmetic
on the committed complex S-parameters, embedding a shunt `Rp = Q·ωLc` at
port 2, **not** a new simulation and **not** an inductor model
(`sim/lna-core-envelope/derive_committed_record_envelope.py`):

| output-tank Q | available gain, worst of 45 cells | nominal cell | cells > 15 dB |
|---|---|---|---|
| input match only (output at 50 Ω) | 13.07 dB | 14.42 dB | **3/45** |
| Q = 3 | 15.19 dB | 16.54 dB | **45/45** |
| Q = 5 | 17.40 dB | 18.75 dB | 45/45 |
| Q = 10 | 20.40 dB | 21.75 dB | 45/45 |
| Q = 20 | 23.37 dB | 24.73 dB | 45/45 |
| Q = ∞ (ideal, the committed model) | 41.34 dB | 43.95 dB | 45/45 |

Even at an implausibly poor Q = 3, the committed core clears the 15 dB row at
every one of the 45 cells with 0.19 dB to spare, and at a routine Q = 10 it
does so with **5.4 dB** of headroom over the worst cell. What that headroom
must still pay for is the matching networks' *own* insertion loss, which is
#27's budget and is deliberately not spent here.

**Numerical honesty about that table.** The figure is the *unilateral*
maximum gain `|S21|²/((1−|S11|²)(1−|S22|²))`, exact only as \|S12\| → 0.
Cross-checked against the exact Rollett MAG `|S21/S12|·(k − √(k²−1))` on the
same S-parameters, the two agree to **≤ 0.01 dB at every finite Q** — the
unilateral figure of merit U ≤ 7e-4 there — but differ by **~0.5 dB at
Q = ∞** (U = 0.090, because 1 − \|S22\|² collapses to ~1e-3 against a
lossless tank). Every load-bearing row above is a finite-Q row; the Q = ∞
row is an illustration with no physical referent and should not be quoted.

**So the "Gain row unreachable even under an ideal lossless match" finding
does not hold, and this record proposes it be treated as withdrawn.** What
the evidence supports instead is narrower and still worth recording: *the
gain row cannot be met by an input match alone; meeting it requires the
output network that the S22 row already requires, and how much of the
headroom survives is a function of inductor Q — which this PDK cannot model
at all (issue #5, upstream `2AMLogic/klayout-tools#1519`).*

> Reproduce: `sim/lna-core-envelope/derive_committed_record_envelope.py`
> (no PDK, no ngspice — it reads the committed record's own raw
> `corners/<id>/*.inband.dat` complex-S tables).

### 3. The NF row's own number was being compared against the wrong reference temperature

`spec/target-spec.md` RATIFIES the NF row at **T0 = 290 K**. The column the
Gain/NF disclosure notes quote for the noise floor —
`nfmin_sp_db_at_band_lo`, ngspice's own two-port `sp` `NFmin` — is
referenced to the **analysis temperature**, not to any fixed T0.

This is proven, not assumed. The committed record carries an *independently
computed* `.noise`-based `nf290` column (the Xb branch, noiseless `Rs`,
analytic 290 K source term). Re-referencing that column to each cell's
analysis temperature with the standard identity
`F(T₀) − 1 = (F(Tₐ) − 1)·Tₐ/T₀` — the same identity
`sim/hbt-characterization/rederive_nf_fixed_t0.py` uses for the issue-#25
correction — reproduces the committed `sp`-analysis `nf_sp_db_at_band_lo`
column (the Xa branch, a different analysis on a different DUT copy) to a
worst error of **9.2e-5 dB across all 45 cells**. No other reference
convention satisfies that identity.

The committed bench's own testbench template says as much in a comment —
`sim/lna-characterization/testbench/tb_lna_sparam.spice.tmpl`: *"NF_30015:
same quantity referenced to 300.15 K, for continuity with
sim/hbt-characterization/'s earlier records and with ngspice's own `sp` NF
(which references the analysis temperature)"*. So the convention was known
when the bench was written; what went wrong is that the **summary CSV's
`nfmin_sp_db_*` column was then quoted against a T0 = 290 K ratified row**,
in that record's report and in two `spec/target-spec.md` disclosure notes,
without applying the re-reference. This is a reading error downstream of a
correctly documented bench, not a bench defect.

Applying the same re-reference to `NFmin` **changes the numbers and moves
the binding cell**:

| | committed `nfmin_sp` (analysis-T referenced) | re-referenced to the RATIFIED T0 = 290 K |
|---|---|---|
| best cell | 2.0749 dB (`bcs`/−40 °C/1.98 V) | **1.7389 dB** (same cell) |
| nominal cell | 2.3817 dB | **2.4454 dB** |
| worst cell | 2.7275 dB (`wcs`/125 °C/1.62 V) | **3.4239 dB** (same cell) |
| cells under the 1.5 dB row | 0/45 | **0/45** |

The conclusion survives — 0 of 45 cells clear the row either way — but the
margin at the best cell is **0.24 dB, not 0.575 dB**, and the hot-corner
shortfall is **1.92 dB, not 1.23 dB**. Both the Gain and NF rows' disclosure
notes in `spec/target-spec.md` currently quote the un-re-referenced numbers.
Correcting them is a `spec/` edit and therefore the operator's act, not this
record's; it is listed as Option A below.

> Reproduce: `sim/lna-core-envelope/derive_committed_record_envelope.py`,
> output section 1 and 2; per-cell values in
> `sim/lna-core-envelope/records/20260926-122301-088c734-derived-envelope.csv`.

### 4. The achievable envelope, measured across the full 45-cell box

15 variants × 45 cells, counted against the RATIFIED rows
(`records/20260926-180931-90b07a0.csv`; the gain column used is the Q = 10
available gain from Evidence — 2, since the alternative assumes no output
network exists):

| variant | geometry | P_dc range (mW) | P_dc < 10 mW | G_A@Q=10 > 15 dB | \|S21\| > 15 dB *unmatched* | NFmin@290 < 1.5 dB | μ ≥ 1, 10 MHz–30 GHz |
|---|---|---|---|---|---|---|---|
| `s_ctrl_a8` (committed) | 8×1 | 7.19–9.77 | 45/45 | 45/45 | 0/45 | 0/45 | 0/45 |
| `s_fixj_a10` | 10×1, committed mirror | 8.48–11.80 | 17/45 | 45/45 | 0/45 | 0/45 | 0/45 |
| `s_fixi_a40` | 10×4 | 5.92–8.67 | 45/45 | 45/45 | 0/45 | 27/45 | 0/45 |
| `s_fixi_a80` | 10×8 | 5.29–8.41 | 45/45 | 45/45 | 0/45 | **30/45** | 0/45 |
| `t_equal` | 8×1 + 8×1 | 7.27–9.80 | 45/45 | 45/45 | 45/45 | 0/45 | 0/45 |
| `t_nfw` | 10×4 + 8×1 | 7.38–10.98 | 32/45 | 45/45 | 45/45 | 18/45 | 42/45 |
| `t_bal` | 10×4 + 10×2 | 6.27–9.38 | **45/45** | **45/45** | **45/45** | 15/45 | **45/45** |
| `t_lownf` | 10×8 + 10×2 | 5.59–9.14 | 45/45 | 45/45 | 45/45 | 27/45 | 18/45 |
| `t_full` | 8×1 + 8×1, committed mirror | 12.79–17.92 | 0/45 | 45/45 | 45/45 | 0/45 | 0/45 |

**The μ column is counted from the unrounded sweep points, and that matters.**
On this topology \|S12\| ≈ −95 dB makes μ ≈ 1/\|S22\|, and with an ideal
infinite-Q `Lc` driving \|S22\| → 1, μ sits within parts per *billion* of 1
over most of the out-of-band sweep: **115 of the 675 points** in this record
have a broadband μ minimum that rounds to `1.00000000` at 8 decimals. Taken
from that rounded column, `t_equal` would read 7/45 and `t_nfw` 45/45; taken
from the raw per-frequency counts (`n_broadband_pts_mu_lt_1`), they are
**0/45 and 42/45**. `t_bal`'s pass is the one that survives the stricter
count intact — **0 sub-unity points out of 6300** swept frequencies. This is
the same precision trap `spec/target-spec.md`'s S22 row already records for
`s22_mag_broadband_max` on this same bench ("count from the raw tables"), met
a second time on a different column; the parser now derives every μ verdict
from raw points so the next reader cannot inherit it.

The committed record is **not** affected by it and is corroborated here: its
own `n_broadband_pts_mu_lt_1` column says 45 of 45 cells dip below 1 over
2625 of 6300 swept points, which the control variant reproduces exactly, and
at 8 decimals the worst cell resolves to **0.99999592 at 595.66 MHz,
`bcs`/−40 °C/1.98 V** — the same cell and frequency
`spec/target-spec.md`'s stability row names. (Its own 6-decimal
`mu_broadband_min` column ties three cells at `0.999996`; the extra two
decimals break the tie in favour of the row's stated cell.) The pre-existing
out-of-band stability failure this record inherits is therefore exactly as
`spec/target-spec.md` describes it, and nothing in this campaign makes it
worse — every single-stage variant lands in the same 45/45 condition, and
the two-stage probes are the only things that move it, in both directions.

**No variant clears all three rows at all 45 cells, and on the NF row the
obstruction is always the same 15 cells.** Every one of the 15 variants fails
NF < 1.5 dB at **all 15 of its 125 °C cells**, and the passing cells are
filled strictly coldest-first: `s_fixi_a80`'s 30 are exactly the 15 −40 °C
plus 15 27 °C cells, `s_fixi_a40`'s 27 are 15 + 12, `t_bal`'s 15 are the
−40 °C cells alone (`nfmin290_db_worst` per cell, grouped by `temp_c`).
Decomposed by temperature (worst-cell NFmin@290):

| variant | −40 °C | 27 °C | **125 °C** |
|---|---|---|---|
| `s_ctrl_a8` | 1.739–2.222 | 2.192–2.718 | 2.849–3.424 |
| `s_fixi_a40` | 0.960–1.155 | 1.290–1.522 | 1.805–2.094 |
| `s_fixi_a80` | **0.796–0.931** | **1.105–1.286** | **1.601–1.870** |
| `t_bal` | 1.141–1.335 | 1.549–1.792 | 2.199–2.543 |
| `t_lownf` | 0.955–1.096 | 1.330–1.538 | 1.943–2.304 |

So, stated as an envelope:

- **P_dc < 10 mW and Gain > 15 dB hold together at 45/45 cells**, on more
  than one variant, and `t_bal` does it **with no matching network at all**
  (\|S21\| ≥ 18.60 dB at every cell at 6.27–9.38 mW) *and* holds μ ≥ 1 across
  the whole 10 MHz–30 GHz sweep at 45/45 — retiring the out-of-band stability
  failure every single-stage variant has (the committed core's minimum is
  μ = 0.99999592, 45/45 cells below 1).
- **Adding NF < 1.5 dB to that set holds at the 30 cold and nominal cells
  and fails at all 15 hot cells**, on every variant tried.
- The cheapest route to NF is **emitter area at constant current**, not
  current: `s_fixi_a80` buys 1.55 dB of NFmin over the committed core while
  *reducing* worst-cell P_dc by 1.36 mW.
- The trade is genuinely three-cornered, not two: pushing stage-1 area for
  NF in the two-stage topology (`t_lownf`) costs broadband stability
  (μ ≥ 1 at 18/45, minimum 0.99847812, three orders of magnitude worse than
  the control's dip) and is the only variant in the campaign that violates
  μ **in band** as well (15/45 cells). `t_bal` is the only variant of the
  fifteen that holds μ ≥ 1 at every cell and every swept frequency.

### 5. What none of this is verified against

Stated per `CLAUDE.md` rather than buried. **No inductor model exists in
this PDK** (issue #5, upstream `2AMLogic/klayout-tools#1519`): `Le`, `Lc`
and the two-stage probe's interstage block are ideal infinite-Q primitives,
so every gain/NF number here is the most optimistic case and every stability
number the least damped. The `Q = 3…50` table in Evidence — 2 is arithmetic
on measured S-parameters, not a passive model, and charges only the output
tank's loss, not the matching networks'. There is **no layout, no
extraction, no pads/package and no mismatch/Monte-Carlo** anywhere in this
evidence: an 80-unit emitter array is 9.2 µm² of emitter with a
correspondingly large `C_bc` and interconnect parasitic that these numbers
do not contain, so the `s_fixi_*` results are a statement about the device
physics of trading area for current density, **not** a claim that such an
array lays out and still measures this. The HBT process axis is **three**
real corners — `sf`/`fs` are documented duplicates of `typ` (issue #41).
And every variant except the control is a **probe**: nothing in `design/`
changes because of this record.

One variant is also partly **outside the model card's own validity box**:
`t_lownf` biases `V_BE1` to 0.6455–0.6460 V at its 3 `bcs`/125 °C cells,
below `sg13g2_hbt_mod.lib`'s 0.65 V floor (`model_card_flags` column of the
per-point CSV). Its numbers at those 3 of 45 cells are extrapolation, not
model-backed measurement, and are flagged rather than dropped. Every other
variant, including the control and `t_bal`, is `in_box` at all 45 cells on
all three of the card's limits (`V_BE`, `V_CE`, and the `ic < 0.003·Nx`
per-device current limit — checked per *device instance*, so the `m > 1`
variants stay inside it).

## Alternatives considered

- **Leave the analysis in issue #52 and open no record.** Rejected: two of
  the issue's premises do not survive re-derivation (Evidence 1 and 2) and
  one ratified row's disclosure note quotes a number against the wrong
  reference temperature (Evidence 3). Those belong in `spec/`'s append-only
  trail, not in an issue comment.
- **Propose relaxing the NF row to something the hot corner can meet
  (≈ 1.9 dB), or narrowing its temperature range.** **Explicitly refused.**
  `CLAUDE.md` forbids an agent relaxing a ratified row to make results pass,
  and the fact that this record *could* name the number that would pass is
  exactly why it must not propose it. Option D below hands that decision to
  the operator with the evidence attached and no recommendation.
- **Declare `t_bal` the new core and swap `design/lna.sch`.** Rejected as
  out of scope and premature: #52's scope guard excludes design changes, the
  two-stage DUT is a probe with no schematic, no interstage matching and no
  layout feasibility check, and its NF still misses the row at 15 cells. A
  topology change of that size needs its own issue, its own decision record
  and its own startup/linearity/IIP3 re-verification.
- **Fold this into #27.** Rejected for the reason #52 itself gives: #27 is
  blocked in practice on the inductor-model gap, and the device-sizing axis
  is not.

## Options for the operator

Presented as a menu with the evidence behind each, **with no
recommendation** — three of the four are `spec/` acts only the operator can
take.

**Option A — correct the two disclosure notes, change no ratified value.**
`spec/target-spec.md`'s NF and Gain rows currently quote
`NFmin` = 2.0749/2.3817/2.7275 dB (analysis-temperature referenced, Evidence
3) and "not reachable even under a lossless ideal matching network"
(input-match-only metric, Evidence 2). A ratification PR would restate them
as NFmin@290 = 1.7389/2.4454/3.4239 dB and as "not reachable by an input
match alone; reachable at Q ≥ 3 once the output network the S22 row already
requires exists". **No ratified value moves.** Cost: one `spec/` edit.
This is the only option that is purely a correction.

**Option B — keep all three rows and accept that the block is a
cold-and-nominal part until something changes.** Evidence 4 says P_dc and
Gain hold at 45/45 and NF holds at 30/45 (all the −40 °C and 27 °C cells).
Cost: the 125 °C cells stay failing-spec, disclosed, indefinitely. Buys:
nothing is relaxed and no design risk is taken. **Read the fine print
before choosing it**: the 30/45 figure is `s_fixi_a80`'s, not the committed
core's. On the DUT actually on `main` the NF row holds at **0 of 45** cells
(NFmin@290 1.739–3.424 dB), so "a cold-and-nominal part" is only true after
a device-sizing change this record deliberately does not make — an 8→80
unit emitter array whose layout cost is unmodelled (Evidence 5). Choosing B
as a *description of today's block* would be wrong; choosing it as a
*position on the spec* is coherent.

**Option C — spend the remaining levers this evidence has not exhausted,
before any spec question is asked.** The measured hot-cell gap is 0.10 dB
(best hot cell, `s_fixi_a80`) to 0.37 dB (worst hot cell). Levers not tried
here, each needing its own issue: a lower-`V_CE1` / higher-`V_CE2` cascode
split (the `V_CE` flatness the hbt record measures is weak but nonzero), a
base-resistance-optimised emitter layout (`r_b` is the dominant hot-corner
NF term and is a *layout* variable this bench cannot see), and the actual
input matching network, whose insertion loss adds to NF rather than
subtracting — so #27 is a *risk* to this row, not a remedy. Cost: design
cycles, with no guarantee 0.37 dB appears. Buys: the possibility that no
spec question needs asking at all.

**Option D — ask whether the NF row's binding conditions are the right
ones.** The row binds NF < 1.5 dB *across the full ratified corner box*,
which includes 125 °C. The measured hot-corner floor across 15 variants is
1.601 dB. **This record does not propose any change and names no
replacement number** — it records that the operator is the only party who
may decide whether a 2.4 GHz ISM LNA's NF row should bind at 125 °C, and
that if the answer is yes then Option B is the standing position.
Note for whoever rules on this: the two-key competitiveness rule
(`2AMLogic/2am#372`) was last verified not operational (see
`spec/target-spec.md` §"The ratification path actually used"), so any
*relaxation* would go through operator approval of a ratification PR, and
that PR would need this record superseded by one that states the new value
and its market rationale.

## Consequences

**Enabled**

- The gain question is closed as a spec worry: 45/45 cells clear > 15 dB at
  any inductor Q ≥ 3 with the output network the S22 row already requires,
  and a two-stage core clears it unmatched inside the power row. #27 can
  budget matching-network insertion loss against **5.4 dB** of measured
  headroom at Q = 10 rather than against a 0.58 dB deficit.
- The NF question is now a single, quantified number — **0.10–0.37 dB at
  125 °C** — instead of an open-ended "is this device capable at all".
- `sim/lna-core-envelope/` is a reusable envelope bench: the same runner
  answers "what does geometry/topology change X do to all four rows across
  all 45 cells" for any future candidate, with a control that hard-fails if
  it ever stops reproducing the committed campaign.
- The NF-reference-temperature trap is now caught by machine, not by
  reading: the new bench emits `nfmin290_db_*` beside the raw `sp` column
  at every point, so no future record can quote the wrong one by accident.
- So is the μ-precision trap. Every stability verdict in the new record is
  counted from unrounded per-frequency points (`n_inband_pts_mu_lt_1` /
  `n_broadband_pts_mu_lt_1`), and the record's own roll-up table says in
  plain text that its rounded minima are not pass/fail. This repo has now
  met the same trap twice on the same bench — `s22_mag_broadband_max` in
  `spec/target-spec.md`'s S22 row, and `mu_broadband_min` here — which is
  the sort of tool-and-method friction the canary exists to surface.

**Costs and constraints this imposes**

- **Two numbers in `spec/target-spec.md` are now known to be quoted against
  the wrong NF reference temperature** and will stay that way until an
  operator-approved ratification PR fixes them (Option A). That is a
  disclosed inaccuracy in a ratified document, not a comfortable state.
- **The `s_fixi_*` NF results are device-physics claims, not layout claims.**
  Acting on them means accepting an 8–10× emitter-area increase whose
  parasitic and matching cost is entirely unmodelled today.
- **The two-stage result carries a stability trade this record quantifies
  but does not resolve** (`t_bal` μ ≥ 1 at 45/45 vs `t_lownf` at 18/45).
  Any topology decision must re-check μ over the full sweep, per `CLAUDE.md`.
- **Nothing here is verified against a physical passive.** The whole gain
  argument turns on inductor Q, and this PDK ships no inductor model at all.

**Follow-up work this record does not do**

- The `spec/target-spec.md` edits of Option A (operator's ratification act).
- Any design change: no `design/lna.sch` edit, no topology decision, no
  matching network. #27 owns the networks; a topology change needs its own
  issue and record.
- The Option-C levers (cascode `V_CE` split, `r_b`-optimised emitter layout,
  input-network NF budget).
- IIP3 on any variant — this bench has no two-tone phase, and the DRAFT IIP3
  number is explicitly out of #52's scope.

---

## Amendment 2026-11-17 — the narrow disclosure-cell refresh becomes Builder work

- **Status**: `proposed` — this amendment awaits ratification (two reviews,
  then the operator). Until ratified it authorises nothing: a disclosure-cell
  refresh remains an operator act, exactly as the 2026-10-08 ruling above has
  it. **This amendment ratifies nothing and changes no ratified value.**
- **Date**: 2026-11-17
- **Driven by**: operator ruling (rjwalters, 2026-11-17, `/fleet:decide`
  round 20261116-r15, q116, option 3) on issue
  [#336](https://github.com/2AMLogic/sg13g2-lna/issues/336). The first
  candidate refresh, [#380](https://github.com/2AMLogic/sg13g2-lna/issues/380),
  requires both ratification and the evidence described below.

### Scope of the amendment

This amendment changes only *who may perform* the narrow, mechanical act
defined below. It does not rewrite the 2026-10-08 ruling, the Options text
or any Evidence section above; it changes no ratified threshold; and it is
**not retroactive** — it authorises no `spec/` edit already made and no
change outside the disclosure cells of `spec/target-spec.md`.

### What becomes Builder work

A **disclosure-cell refresh** in [`spec/target-spec.md`](../target-spec.md) —
replacing, in one or more ratified rows' disclosure cells, the cited record,
its quoted numbers, and the status stated with them, by those of a newer
**committed** record — may be performed by the Builder **only when all five
of these hold**:

1. **No ratified threshold changes.** Every row's ratified value and binding
   conditions are carried across verbatim; only the evidence cited in the
   disclosure column moves.
2. **Every number is taken from a committed record and named with its
   bench.** Cite the record ID, analysis and measurement column. For a
   characterization record, cite its entry under `sim/<experiment>/records/`
   and the table or report containing the figure. For a T1 item-5 verdict,
   cite the report listed for that row in [the signoff manifest](../../signoff/manifest.json)
   under `evidence["5"]`, the measurement and any applicable bound. The
   reports live under `netlist-snapshots/<record-id>/reports/`. The snapshot's
   committed per-row verdict names the binding corner. A derived figure may
   be quoted only if the record gives its inputs, method and result for the
   same DUT and conditions. For example, the gain cell calculates headroom
   from S-parameters, and the S22 cell counts excursions in full-precision
   tables. Substituting new inputs in the old calculation, inferring a cause,
   or dropping a caveat because it no longer fits requires operator review.
   If updating the quotes would leave a stale argument in the cell, refer
   the whole cell to the operator.
3. **A change in status requires an explicit verdict for that row.** A
   Builder may strengthen a status only when the cited record checks the
   ratified limits under all of the row's binding conditions and states that
   verdict. For an envelope, verify each graded measurement's verdict and
   its non-null `min` or `max` against the corresponding ratified limit in
   the measurement's units. Before quoting a pass for any numeric requirement,
   convert the committed worst value to the target units at full reported
   precision and apply that requirement's comparator. Equality
   fails a strict `<` or `>` limit even when the envelope reports `pass`.
   Also check that the cited evidence reports each required companion
   quantity across the binding conditions, including quantities for which
   the row sets no limit. If a companion is missing or the precision cannot
   establish a pass, quote the supported measurements and retain the weaker
   row status, or refer the cell to the operator.

   A run-level `pass`, a count of completed corners or an observation with
   null limits can support a measurement disclosure only. Quote a partial
   pass with its measured coverage and retain the row's weaker status and qualifiers.
   Carry forward an explicit failure, including the corner that missed the
   bound. Refer any status that requires interpretation to the operator.
4. **The cell states what the record's bench does and does not cover.** For
   each refreshed figure the cell carries, from the record: the simulator
   engine build and the PDK/model provenance behind it; which slices, corners
   and analyses produced it; and every gap against that row's binding
   conditions (a mixed engine build across slices, an analysis missing from
   a slice, a missing or non-comparable `models_lib_comparison`,
   a corner box not fully covered). Disclose solver warnings with the
   affected corners and their recorded outcomes. If the solver recovered,
   quote the measurement and its verdict with the warning. If it failed
   to return a required measurement, count that corner as a coverage gap.
   Cite each contributing slice separately when their engines or model
   provenance differ. A cell may not read stronger than its
   record's bench supports; a refresh whose record does not state this
   provenance is not Builder work and stays an operator act.
5. **The cited record characterizes the committed DUT.** State the DUT
   SHA-256 beside the record ID in the cell. For a characterization record,
   match its DUT field to `sha256sum design/netlist/lna.spice` at the refresh
   commit and verify its `present-dut` standing in the [characterization
   register](../../sim/lna-characterization/README.md#which-dut-each-record-describes--read-this-before-quoting-any-number).
   A historical DUT, a variant, or a record marked “quote nothing from it”
   cannot supply a refreshed figure.

   For an item-5 envelope, follow the deck provenance documented under
   [Ratified-row signoff envelopes](../../sim/lna-characterization/README.md#ratified-row-signoff-envelopes-issue-231).
   For each cited analysis, match the manifest and report
   (`provenance.input.content_hash`) to the SHA-256 of the snapshot's whole
   bench deck. Compare that deck byte for byte with the named source
   record's matched deck and apply the characterization-record checks above
   to that source. Check the deck's DUT stamp against the full SHA-256 of
   the committed netlist.
   For `20261117-054141-bdebb4d`, the source is `20261116-023212-eacd53a`.
   A missing link or a hash mismatch leaves the refresh with the operator.

### What stays an operator act

Anything beyond that narrow definition, specifically:

- a **threshold change** in any ratified row;
- a row **added to or removed from** the table;
- asserting a **status or interpretation the cited record does not state**;
- any **non-disclosure change** to `spec/target-spec.md` or any other
  ratified document.

This delegation is specific to the LNA and to the operator ruling on #336.
For comparison, the GF180 PLL retained operator review for a refresh that
combined measured block areas with an estimated overhead and a decision to
hold the area limit. [GF180 PLL DR-017](https://github.com/2AMLogic/gf180-pll/blob/68e6524c28416e61b645a5f9a7926d5903e24005/spec/decision-records/DR-017-area-row-held-at-0.30-on-the-refreshed-measured-floor.md)

### Non-loosening conditions — every refresh, not only the first

**Every** refresh under this amendment must carry forward, in the cells
themselves, each qualifier and non-passing status the prior cell stated, and
may drop one only on a newer committed record whose own text removes it (for
instance, a stability re-run after an inductor re-model). A refresh never
turns a failing or conditional row into an unconditional pass on its own
authority.

**The #27 verdict alone does not qualify #380 for Builder work.** Its grid
summary names the analyses but omits the per-slice engine builds and runner
model comparisons. Its ngspice-47 attribution describes a separate
single-corner debug probe. The three grid slices have the following coverage
in their committed `corners/<record-id>/matched_*.report.json` files. All
three report IHP SG13G2 `fetched:0.3.0` in `provenance.pdk.version`.

| Record ID | Temperature and cells | Engine | Matched analyses | Runner model-library comparison |
|---|---|---|---|---|
| [`20261106-054735-64b37ae`](../../sim/lna-characterization/corners/20261106-054735-64b37ae) | 125 °C, 15 | ngspice-46 | noise, sp_band, sp_stab | Field absent |
| [`20261116-022647-eacd53a`](../../sim/lna-characterization/corners/20261116-022647-eacd53a) | 27 °C, 15 | ngspice-47 | noise, sp_band, sp_stab, op | `not_comparable` (`runner_hash_unavailable`) |
| [`20261116-023212-eacd53a`](../../sim/lna-characterization/corners/20261116-023212-eacd53a) | −40 °C, 15 | ngspice-47 | noise, sp_band, sp_stab, op | `not_comparable` (`runner_hash_unavailable`) |

In the −40 °C slice, all four analyses flagged `nonconvergence` at 1.620 V
for typ, bcs, wcs, sf and fs. Each returned every requested measurement at
those five corners. The [typ stability log](../../sim/lna-characterization/corners/20261116-023212-eacd53a/set/matched_sp_stab.request/typ_1p620V_n40C/ngspice.log)
shows that dynamic and true gmin stepping failed and source stepping completed.

Before a Builder uses that verdict, a new, append-only characterization
record must tie each refreshed figure and its verdict to its contributing
slices, analysis, column, engine build and model provenance, including the
gaps above. Until then the refresh stays with the operator. The original
[#27 verdict](../../sim/lna-characterization/records/issue-27-matched-pvt-verdict.md)
and the later benches support the following disclosures.

- **Gain, S11 and S22.** The [item-5 matched_sp_band report](../../sim/lna-characterization/netlist-snapshots/20261117-054141-bdebb4d/reports/matched_sp_band.report.json)
  grades 11 in-band frequencies at 50 Ω with the matched network's modeled
  inductor losses (Q ≈ 10). Over its 27 typ/bcs/wcs corners, `s21_db_min`
  reaches **18.7162981 dB > 15 dB**, while `s11_db_worst` and `s22_db_worst`
  reach **−11.11244 dB** and **−14.965332 dB**, each **< −10 dB**. Quote these
  passes for that box only. The [matched RF request](../../sim/lna-characterization/netlist-snapshots/20261116-023212-eacd53a/matched_sp_band.request.json)
  uses `hbt_typ` for typ/sf/fs but selects `mos_tt`, `mos_sf` and
  `mos_fs`, respectively. A full-row status change requires a committed
  verdict for that RF measurement over all 45 cells, including sf/fs,
  with the row's binding conditions and the per-slice provenance above.
  Vendor benchmarks describe their published bench conditions. Cite the
  matched DUT's own measurements for achieved gain and return loss.
- The **stability row keeps its condition in the cell**. The #27 record
  reports **μ > 1 at 45/45 corners at numerical resolution, conditional on
  the Q ≈ 10 inductor-loss model**. **Any inductor re-model re-runs the
  stability gate.** The three #27 `matched_sp_stab.report.json` slices
  report `mu_min`, `k_min`, `s11_mag_max` and `s22_mag_max`. All three and
  the verdict record omit the required |Δ|. Under condition 3, the row
  stays FAILING-SPEC. The full-row verdict stays with the operator until
  |Δ| is reported across the binding 10 MHz–30 GHz sweep at all 45 cells.
  These are deterministic PVT corners. The cell must disclose that device mismatch
  and passive tolerance remain unmeasured. The [target spec's statistical
  coverage statement](../target-spec.md#statistical-coverage-t1-item-6--no-statistical-evidence-exists-yet)
  records the T1 item 6 gap for the RF rows. Each refreshed RF cell must
  retain that gap until a statistical campaign covers its row.

  The [item-5 matched_sp_stab report](../../sim/lna-characterization/netlist-snapshots/20261117-054141-bdebb4d/reports/matched_sp_stab.report.json)
  covers 27 corners from 10 MHz to 30 GHz. Maximum |S11| is
  **0.998995826 < 1**. The report names `typ/1.620V/-40C`, one of its three
  corners with a `nonconvergence` warning, for both minimum μ
  **1.00000037 > 1** and maximum |S22| **0.999999631 < 1**. Both extrema
  tie across all 27 corners at reported precision. The #27 record explains
  their relation at the 10 MHz sweep floor. With reverse transmission near
  −94 dB, μ equals 1/|S22| to printed precision. Both figures express the
  same sub-ppm output margin. Refer a refresh that relies on this margin
  to the operator, with the warning and the corner that produced it.
  The report gives a minimum Rollett's k of **49.1460055** with no
  bound on `k_min`. It omits |Δ|, so the full-row status stays FAILING-SPEC.
- The **NF row stays FAILING (0/45)**. The #27 verdict compares each
  matched corner's worst sampled in-band `nf290_db_worst` with the ratified
  **< 1.5 dB at 290 K**. The `noise` bench uses noiseless 50 Ω terminations
  and an analytic 290 K source reference. Even its best cell reaches
  **2.5691 dB** (`bcs/1.980V/-40C`), and its worst reaches **4.3779 dB**
  (`wcs/1.980V/125C`). The ratified row specifies 50 Ω `sp` ports. Their
  raw `nf_sp_db_worst` uses the analysis temperature as its source reference.
  The ranges below span the 15 corners in each #27 slice.

  | Slice | Raw `sp` reference | `nf_sp_db_worst` (dB) | `noise` at 290 K, `nf290_db_worst` (dB) |
  |---|---|---|---|
  | 125 °C | 398.15 K | 3.14898249–3.55552986 | 3.91294021–4.37793746 |
  | 27 °C | 300.15 K | 3.06547377–3.47772041 | 3.14176411–3.56071049 |
  | −40 °C | 233.15 K | 3.01790882–3.44496931 | 2.56906577–2.95177919 |

  Pairing `matched_sp_band.report.json` and `matched_noise.report.json` by
  `corner_id` gives the largest absolute raw difference of **0.82240760 dB**
  (4.37793746 − 3.55552986) at `wcs/1.980V/125C`. To compare at 290 K, convert
  each raw `sp` value to linear noise factor `Fsp = 10^(nf_sp_db_worst/10)`,
  then to `10 log10(1 + (Fsp − 1) × T/290)` dB using its reference `T` in
  kelvin. Across the 45 pairs, the largest absolute difference from the
  corresponding `nf290_db_worst` after conversion is below **0.000066 dB**.
  A Builder citing `sp` for a 290 K verdict needs this common-reference
  comparison and its per-slice provenance in a committed matched-DUT
  characterization record.

  At the nominal corner, #27 reports a rise in worst sampled in-band NF
  on the 290 K `noise` bench from **2.6559 dB** before matching to
  **3.3355 dB** after matching (about **0.68 dB**). It cites
  the device/bias noise floor and finite-Q input loss as contributors.
  Matching also changes the source impedance seen by Q1. Assigning the
  increase specifically to input loss requires a committed noise comparison
  on the same matched network with only that loss varied. Disposition of
  the measured NF failure stays with the operator.
- **Power (P_dc) and bias current.** The #27 slices measured matched
  `op` at 30 corners (−40 and 27 °C, maximum **9.7611 mW**). The
  **9.7683 mW** hot-corner value in `20260926-122301-088c734` is pre-match.
  The later [45-corner matched_op report for #337](../../sim/lna-characterization/corners/20261117-040629-30d1235a/matched_op.report.json)
  includes 125 °C. Its `pdc.max` is **9.7681 mW** at bcs/1.98 V/125 °C,
  and its `ic1.min` and `ic1.max` are **3.6573–4.1510 mA**. All 45 corners
  completed with `coverage.measurements_with_limits = 0`. These observations
  supply no graded power or bias verdict.

  The [item-5 matched_op report](../../sim/lna-characterization/netlist-snapshots/20261117-054141-bdebb4d/reports/matched_op.report.json)
  grades both limits over **27 corners** (typ/bcs/wcs, three supplies, three
  temperatures). At bcs/1.980 V/125 °C, `pdc` peaks at **0.0097681213 W**
  (**9.7681213 mW < 10 mW**). At bcs/1.980 V/−40 °C, `ic1` peaks at
  **0.00415097376 A** (**4.15097376 mA ≤ 4.5 mA**).
  The graded box omits the `sf` and `fs` labels. The 45-corner observation
  cannot extend those verdicts to the omitted corners. Both reports name
  ngspice-47 (binary SHA-256 `39ca1adb82666032…`) and IHP SG13G2
  `fetched:0.3.0` for the matched DUT (`151aec66ade8f052…`).
  Both report `models_lib_comparison` as `not_comparable`
  (`runner_hash_unavailable`). Neither bench exercised mismatch or passive
  tolerance.

  At 1.62 V and −40 °C, each of the four [item-5 reports](../../sim/lna-characterization/netlist-snapshots/20261117-054141-bdebb4d/reports)
  records a `nonconvergence` warning at 3/27 corners. The #337 operating-point
  report records it at 5/45. Its [typical-process log](../../sim/lna-characterization/corners/20261117-040629-30d1235a/set/matched_op/typ_1p620V_n40C/ngspice.log)
  shows dynamic and true gmin stepping failed, then source stepping
  completed. All warned corners returned measurements. The item-5 power,
  in-band S-parameter and stability bounds passed there, the noise bound
  failed, and #337's power and bias observations had no limits.
- **IIP3 stays DRAFT / unbound.** The three #27 slices have no two-tone
  result. The [subsequent #337 two-tone record](../../sim/lna-characterization/records/20261117-040629-30d1235a.md)
  reports available-source-power-referred IIP3 at 50 Ω with
  **7.62939453125 MHz** between tones. Comparisons must identify the power
  reference and tone spacing of each bench. Binding a number still
  requires a separate decision record.

### Verification

CI checks the table shape and validates the limits in `spec/ratified-rows.json`
against the value and binding cells. Responsibility for the public disclosure
in column five rests with the **Judge**, who **checks each refreshed cell
against the committed record digit for digit** before merge. For a derived
figure, the Judge reproduces the quoted result from the cited inputs and
method at the precision the record reports.
For each figure, the Judge compares the bench with the row's binding
conditions and verifies that the cell carries the solver warnings and
coverage gaps, including any distinction between corner and statistical evidence. A
status change requires the row verdict and coverage in condition 3. For each
numeric requirement claimed as passing, the Judge independently converts the
committed worst value to the target units at full reported precision and
applies that requirement's comparator. For a full-row pass, the Judge also
locates every required companion quantity in the cited evidence across
the binding conditions. A missing companion, failed comparison or
insufficient precision requires the weaker disclosure or operator review.
For an item-5 citation the Judge also verifies the manifest row, any
applicable measurement bound, and the deck and DUT identities under condition 5.
This delegation takes effect only when the operator ratifies the amendment.
