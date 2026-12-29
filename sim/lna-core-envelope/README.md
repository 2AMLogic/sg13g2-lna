# lna-core-envelope — what (gain, NF, P_dc) is achievable on this core at all

**Experiment owner**: issue
[#52](https://github.com/2AMLogic/sg13g2-lna/issues/52).
**Status**: evidence. Nothing here is a conformance claim against any
`spec/target-spec.md` row, and nothing here changes `design/`.

**Contents** (hand-maintained; this repo has no TOC generator)

- [What question this answers, and why it needed its own bench](#what-question-this-answers-and-why-it-needed-its-own-bench)
- [Records in this experiment](#records-in-this-experiment)
- [What is measured, and how (bench definitions)](#what-is-measured-and-how-bench-definitions)
- [NF conventions on this bench — three different quantities](#nf-conventions-on-this-bench--three-different-quantities)
- [Three gain metrics, and which one binds what](#three-gain-metrics-and-which-one-binds-what)
- [The variant table](#the-variant-table)
- [Results](#results)
- [Model limitations](#model-limitations)
- [Regeneration](#regeneration)
- [Emitter-array and cascode-split campaign (issue #58)](#emitter-array-and-cascode-split-campaign-issue-58)
  - [Result: record `20261210-061700-7ce43348`](#result-record-20261210-061700-7ce43348)
  - [Paired single-cell re-solves: the three unresolved values](#paired-single-cell-re-solves-the-three-unresolved-values)
  - [Publication hold, resume and `publish` (#58)](#publication-hold-resume-and-publish-58)
- [Base-resistance bracket (issue #693)](#base-resistance-bracket-issue-693)

## What question this answers, and why it needed its own bench

`sim/lna-characterization/` measures **the committed DUT**. Its most recent
record (`20260926-122301-088c734`, the DR-0003 re-baseline) shows the
as-committed core missing two RATIFIED rows — Gain (S21) > 15 dB and
NF < 1.5 dB — and issue #52 asks a question that record cannot answer:
**what envelope of (gain, NF, P_dc) is reachable on `npn13G2` at all, and
does an emitter-geometry, device-count or two-stage change move it?**

Answering that requires simulating DUTs that are *not* the committed
netlist. So this experiment exists as its own directory, with its own
record ids, so that no variant number can ever be mistaken for a
measurement of `design/lna.sch`. The committed netlist runs here too, as
the control variant `s_ctrl_a8`, and the parser **refuses to write a
record** unless that control reproduces
`sim/lna-characterization/records/20260926-122301-088c734-summary.csv` —
it currently reproduces it to a worst relative difference of `0.000e+00`
across all 45 cells and all six compared columns, so every variant number
below sits on a bench proven identical to the committed campaign's.

## Records in this experiment

| Record | What it is |
|---|---|
| `20260926-180931-90b07a0` | The campaign: 15 DUT variants × the ratified 45-cell PVT grid = 675 `sp`/`.noise`/stability decks. Per-point CSV, per-variant roll-up CSV, record `.md`. |
| `20260926-122301-088c734-derived-envelope.csv` | **Derivation, not simulation.** Two columns issue #52 needs that the committed `lna-characterization` record does not carry, computed from that record's own committed raw `.dat` tables by `derive_committed_record_envelope.py`: `NFmin` re-referenced to the RATIFIED T0 = 290 K, and the available-gain envelope vs collector-tank inductor Q. Deterministic; no PDK, no ngspice. The source record is untouched (append-only, `sim/README.md`). |
| `20261210-061700-7ce43348` | Issue #58: the emitter-array / cascode-split campaign on the batch fleet. The committed core (`s_ctrl_a8`) and the 80-unit array (`s_fixi_a80`) × 5 loss bases × the 45-cell box, plus the 7-point cascode-divider sweep at three hot cells. `-cells.csv` (one row per case and cell, with the bias class and every margin), `-split.csv` (the divider sweep), `-summary.json`, `-summary.md`. Raw fleet reports under `corners/<id>/`, the request set under `netlist-snapshots/<id>/`, and the single-cell follow-up of its three unresolved replay values under `corners/<id>/rf-followup/`. |

## What is measured, and how (bench definitions)

Per `CLAUDE.md` — *"NF and S-param numbers carry their bench definitions"* —
here they are, and they are deliberately **identical** to
`sim/lna-characterization/`'s so the two experiments' records can be read
side by side:

- **Ports**: ngspice `sp`-analysis port sources at **z0 = 50 Ω at both
  ports**, matching `spec/target-spec.md`'s ratified port convention. `sp`
  yields S11/S21/S12/S22 directly plus, with its `donoise` flag set,
  ngspice's own two-port NF/NFmin.
- **In-band sweep**: 11 points, 2.4 GHz … 2.4835 GHz (the ratified band).
  Every in-band figure in a record is the **worst** of those 11 points
  unless the column name says otherwise.
- **Broadband stability sweep**: 10 MHz … 30 GHz at 40 points/decade
  (140 frequencies), with k, μ (Edwards–Sinsky) and |Δ| computed *in the
  deck* from the `sp` S-parameters, plus max |S11|/|S22| for the
  negative-resistance check. `spec/target-spec.md`'s stability row binds
  **μ > 1 over this whole sweep at every cell**.
- **Noise figure**, second branch: a second, electrically isolated copy of
  the DUT driven from a 50 Ω Thevenin source into a 50 Ω load, with **both
  `Rs` and `RL` declared `noisy=0`** and the source term re-introduced
  analytically at an explicit reference temperature — the shape issue #25
  concluded every future NF bench in this tree should use. `nf290` (the
  RATIFIED T0 = 290 K reference) and `nf30015` are both reported.
- **Operating point**: `.op` before every AC analysis; `I_C1`, `I_C2`,
  `I_B1`, `V_CE1`, `V_CE2`, `V_BE1`, `I_DD`, `P_dc` are recorded per point,
  and `P_dc`/`I_C1` are checked against the RATIFIED < 10 mW row and
  DR-0001's ≤ 4.5 mA mandate per cell.
- **Current density**: `J_C = I_C1 / (Nx · m · A_E)`, `A_E = 0.1152 µm²`
  (`npn13G2`'s own default single-finger geometry, `le=0.96µm ×
  we=0.12µm`) — the identical definition `sim/hbt-characterization/` uses.
- **Model-card validity**: every point carries a `model_card_flags` column
  checking `V_BE ∈ [0.65, 0.96] V`, `V_CE ∈ [0.4, 2.0] V` and the card's
  `ic < 0.003·Nx A` per-device current limit. A point outside the box is
  flagged, not silently reported as if it were in it.
- **Solver**: `.options temp=<T> tnom=27 gmin=1e-10` in every deck,
  identical to the lna-characterization bench (that record quantifies the
  gmin override's cost as ≤ 4.5e-5 relative on any quantity).
- **PVT grid**: `{typ, bcs, wcs, sf, fs} × {−40, 27, 125} °C ×
  {1.62, 1.80, 1.98} V` = 45 cells per variant. **`sf` and `fs` are
  documented duplicates of `typ`** — `cornerHBT.lib` in the pinned v0.3.0
  checkout ships exactly three real HBT sections (see `sim/README.md`
  §"Corner-label convention" and issue #41) — so the HBT process axis is
  three real corners, not five. The MOS side (`cornerMOShv.lib`) does ship
  five real sections, and the bias core rides them, so the five labels are
  not wholly redundant; but no HBT-dominated conclusion here may be stated
  as resting on five independent process corners.

## NF conventions on this bench — three different quantities

Issue #52 asks explicitly whether the device-bench NF convention
(`sim/hbt-characterization/`) and the circuit-bench one
(`sim/lna-characterization/`, and therefore this bench) are comparable.
They are **not**, and there are three distinct differences, each measurable:

1. **Reference temperature of ngspice's own `sp` NF.** ngspice's two-port
   `sp` noise figure — the `NF`/`NFmin` vectors, and therefore the
   committed `nf_sp_db_*` / `nfmin_sp_db_*` columns — is referenced to the
   **analysis temperature**, not to any fixed T0. This is proven, not
   assumed: `derive_committed_record_envelope.py` re-references the
   committed record's *independently computed* `.noise`-based `nf290`
   column (Xb branch, analytic 290 K source term) to each cell's analysis
   temperature and reproduces the committed `sp`-analysis `nf` column (Xa
   branch) to a worst error of **9.2e-5 dB over all 45 cells**. No other
   reference convention satisfies that identity.

   `spec/target-spec.md`'s NF row is RATIFIED at **T0 = 290 K**. So the raw
   `nfmin_sp_db` column is not the quantity that row binds, and this
   bench emits `nfmin290_db_*` beside it (never instead of it), using the
   same algebraic re-reference `sim/hbt-characterization/
   rederive_nf_fixed_t0.py` uses for the #25 correction:
   `F(T₀) − 1 = (F(Tₐ) − 1)·Tₐ/T₀`. The correction is not cosmetic: on the
   committed record it moves `NFmin` from a 2.0749–2.7275 dB span to
   **1.7389–3.4239 dB** — *better* than reported at the cold cells,
   *worse* at the hot ones, and it moves which cell is binding.

2. **Optimised over source impedance vs. optimised over bias.** The
   `hbt-characterization` records' `noise_optimum_nf_db_*` columns are the
   minimum, **over the `J_C` sweep**, of a **fixed-50 Ω-source** noise
   figure. `NFmin` here is the minimum **over source impedance** at a fixed
   bias. They are different minimisations of different functions, and they
   move in **opposite directions with `J_C`**: a fixed 50 Ω source favours
   high `J_C` (which pulls the device's own `Z_opt` down toward 50 Ω),
   while `NFmin` keeps improving as `J_C` falls. The campaign below
   measures exactly that opposition (see Results), so this is not an
   argument either.

3. **Different DUT.** The device bench measures a bare common-emitter
   `npn13G2` through ideal bias tees. This bench measures the whole
   cascode with `Le` degeneration, the `Lc` tank, the cascode divider and
   the DR-0003 bias core attached — all of which contribute noise and
   loading.

**Consequence, stated plainly**: issue #52's device-level corroboration —
"the bare device's own noise optimum is 2.20 dB at `typ`/−40 °C … at
`J_C` ≈ 14 mA/µm², roughly 3.5× the current density DR-0001 operates at" —
is a 50 Ω-source figure at a 300.15 K reference on a different DUT, and it
**points the wrong way** for the circuit's NF. It is withdrawn as
corroboration here; the conclusions in this experiment and in the decision
record it feeds rest on the circuit benches alone.

## Three gain metrics, and which one binds what

The discussion on issue #52 uses one figure, the "available-gain basis"
`|S21|_dB − 10·log₁₀(1 − |S11|²)`. That number is real, and this bench
reports it (`gain_in_match_basis_db_min`), but it is worth being explicit
about what it assumes: it applies an ideal conjugate match at the **input**
and leaves the **output terminated in the bare 50 Ω port**. It is
therefore *not* "the gain after matching" — it is the gain after **input**
matching only, and #27's scope is both networks (the RATIFIED S22 row
requires the output one to exist).

This bench reports three:

| column | what it is | what it is good for |
|---|---|---|
| `s21_db_min` | measured \|S21\| at 50 Ω ports, worst in-band point | the raw, unmatched measurement — no assumptions at all |
| `gain_in_match_basis_db_min` | + ideal conjugate **input** match, output still 50 Ω | a **lower** bound on a matched design's gain |
| `ga_max_q10_db_min` | two-port available gain, **both** ports conjugate matched, with `Lc` degraded to Q = 10 | the honest envelope |

`ga_max_qQ` is **arithmetic on the measured S-parameters, not a new
simulation and not an inductor model**: a finite-Q inductor of reactance
`X = 2πf·Lc` presents a parallel loss resistance `Rp = Q·X`, so embedding
that shunt conductance at port 2 (via S→Y→S) turns the measured two-port
into the same circuit with a Q-limited tank. It charges the tank's own
loss — the dominant term, since the committed `Lc` is an ideal infinite-Q
primitive — but **not** the matching networks' own insertion loss, which is
#27's to budget. Read it as an upper bound with the biggest known loss term
already subtracted, not as a prediction.

Why this matters: the committed core's output looks, under ideal passives,
like **0.0427 + j76.50 Ω** at the band-bottom sweep point (2.4 GHz; `Zout`
= 50·(1+S22)/(1−S22) from the committed complex `S22` at `typ`/27 °C/
1.80 V) — a parallel-equivalent **137 kΩ ∥ j76.5 Ω**, i.e. a near-lossless
current source. It varies little across the band: 0.0457 + j77.92 Ω
(133 kΩ ∥ j77.9 Ω) at band mid, 0.0489 + j79.34 Ω (129 kΩ ∥ j79.3 Ω) at
band top. Leaving that terminated in 50 Ω throws away essentially all of
the available power. That single modelling choice is the whole difference
between "14.42 dB, 0.58 dB short of the row" and "20.40 dB at the worst of
45 cells with a Q = 10 tank".

One numerical caveat on the `ga_max_*` columns, stated because the
approximation is not uniformly good: they are the **unilateral** maximum
gain `|S21|²/((1−|S11|²)(1−|S22|²))`, which is exact only as \|S12\| → 0.
Cross-checked against the exact Rollett MAG `|S21/S12|·(k − √(k²−1))` on
the committed record's own S-parameters, the two agree to **≤ 0.01 dB at
every finite Q** (Mason's unilateral figure of merit U ≤ 7e-4 there) but
diverge by **~0.5 dB at Q = ∞** (U reaches 0.090, because 1 − \|S22\|² →
1e-3 inflates it). So the finite-Q rows are trustworthy to a hundredth of
a dB and the `Q = ∞` row should be read as an order-of-magnitude
illustration only — which is also the row that has no physical meaning.

## The variant table

Every variant is a **probe**, not a design. Single-stage variants are the
committed `design/netlist/lna.spice` with **exactly three substituted
lines** — the two RF cascode device lines' geometry and the DR-0003 island
mirror `XMis`'s width — and the runner aborts if any substitution stops
matching. Two-stage variants come from the committed
`dut/lna_2stage.spice.tmpl`, whose header documents its construction line
by line.

| variant | topology | stage geometry `Nx × m` | `XMis` | family / what it isolates |
|---|---|---|---|---|
| `s_fixj_a2` … `s_fixj_a10` | 1 stage | 2×1, 4×1, 6×1, 10×1 | 512u (committed) | **A1 fix-`J_C`.** The DR-0003 core is a *density* mirror (Q3 `Nx=1` against Q1 `Nx=8`), so `I_C` tracks `Nx` and `J_C` stays put. This family is issue #52's literal *"more parallel emitter area at the same `J_C`"* question — and it is a pure **power** axis. |
| `s_ctrl_a8` | 1 stage | 8×1 | 512u | **CONTROL** — the committed netlist. Must reproduce record `20260926-122301-088c734`. |
| `s_fixi_a4` … `s_fixi_a80` | 1 stage | 4×1, 10×1, 10×2, 10×4, 10×8 | 1024u … 51.2u (`≈4096u/(Nx·m)`) | **A2 fix-`I_C`.** Mirror scaled inversely with emitter area so `I_C` re-lands near the committed ~3.9 mA. Holds DC power roughly fixed and sweeps `J_C` instead — the power-neutral lever the committed campaign never exercised. `m > 1` reaches total emitter areas past the model card's `Nx ≤ 10` limit **as parallel device instances**, each individually in-box. |
| `t_equal` | 2 stage | 8×1 + 8×1 | 273u | **B.** Equal split inside the power row. |
| `t_nfw` | 2 stage | 10×4 + 8×1 | 110u | **B.** NF-weighted (big first stage). |
| `t_bal` | 2 stage | 10×4 + 10×2 | 75u | **B.** Gain/NF balanced. |
| `t_lownf` | 2 stage | 10×8 + 10×2 | 45u | **B.** Lowest-NF two-stage inside the power row. |
| `t_full` | 2 stage | 8×1 + 8×1 | 512u (committed) | **B, deliberately over budget** — the naive "just add a second stage" case, kept so the power cost is a measured row and not an assertion. |

## Results

Full per-variant roll-up: `records/20260926-180931-90b07a0.md`. Per-cell
data: `records/20260926-180931-90b07a0.csv`. Counted against the RATIFIED
rows (Gain > 15 dB; NF < 1.5 dB at T0 = 290 K; P_dc < 10 mW; μ > 1 over
10 MHz–30 GHz), over all 45 cells:

| variant | P_dc < 10 mW | \|S21\| > 15 dB *unmatched* | G_A > 15 dB at Q=10 | NFmin@290 < 1.5 dB | μ ≥ 1 broadband |
|---|---|---|---|---|---|
| `s_ctrl_a8` (committed) | 45/45 | 0/45 | **45/45** | 0/45 | 0/45 |
| `s_fixj_a10` | 17/45 | 0/45 | 45/45 | 0/45 | 0/45 |
| `s_fixi_a20` | 45/45 | 0/45 | 45/45 | 12/45 | 0/45 |
| `s_fixi_a40` | 45/45 | 0/45 | 45/45 | 27/45 | 0/45 |
| `s_fixi_a80` | 45/45 | 0/45 | 45/45 | **30/45** | 0/45 |
| `t_equal` | 45/45 | 45/45 | 45/45 | 0/45 | 0/45 |
| `t_nfw` | 32/45 | 45/45 | 45/45 | 18/45 | 42/45 |
| `t_bal` | **45/45** | **45/45** | **45/45** | 15/45 | **45/45** |
| `t_lownf` | 45/45 | 45/45 | 45/45 | 27/45 | 18/45 |
| `t_full` | 0/45 | 45/45 | 45/45 | 0/45 | 0/45 |

**The μ column is counted from the raw sweep points, not from the roll-up's
rounded minimum** — and that distinction changes two of these rows, so it is
worth stating how it was found rather than only that it was. On this
topology \|S12\| ≈ −95 dB makes μ ≈ 1/\|S22\|, and `Lc` is an ideal
infinite-Q primitive, so \|S22\| → 1 and μ sits within parts per *billion*
of 1 across most of the out-of-band sweep. A `mu_broadband_min` column
rounded to 8 decimals therefore prints `1.00000000` for cells that do dip
below 1 somewhere: 115 of the 675 points here round that way. Counted on
the unrounded values (`n_broadband_pts_mu_lt_1` in the per-point CSV,
`mu_bb_viol`/`mu_bb_pts_lt_1` in the roll-up), `t_equal` holds μ ≥ 1 at
**0** of 45 cells rather than 7, and `t_nfw` at **42** of 45 rather than 45
— while `t_bal`'s pass is real: **0 sub-unity points out of 6300** swept
frequencies. `spec/target-spec.md`'s S22 row records the identical trap on
the identical bench for `s22_mag_broadband_max` ("count from the raw
tables"); this parser now does the counting itself so a reader cannot
inherit it.

Five findings, each a measured row rather than an argument:

1. **At constant `J_C`, emitter area is only a power knob.** The A1 family
   spans `J_C` = 3.87–4.55 mA/µm² whatever `Nx` is, because the DR-0003
   core mirrors by density. `s_fixj_a10` buys 0.70 dB of input-matched gain
   and 0.29 dB of NFmin over the control and breaches the P_dc row at
   **28 of 45 cells** doing it. Issue #52's literal "more parallel emitter
   area at the same `J_C`" lever is measured, and it does not pay.

2. **At constant `I_C`, emitter area is a free NF knob — and it is the
   opposite of what the device bench's 50 Ω-source optimum suggests.**
   Going from the committed 8 units to 80 (`s_fixi_a80`) drops `J_C` from
   4.28 to 0.32–0.43 mA/µm² — *away from* the device bench's ~14 mA/µm²
   "noise optimum" — and improves worst-cell NFmin@290 from **3.424 dB to
   1.870 dB** while *lowering* worst-cell P_dc from 9.77 to 8.41 mW. This
   is finding (2) of the NF-conventions section, measured.

3. **The NF row's binding constraint is temperature, not power.** No
   variant clears NF < 1.5 dB at **any** of the 15 hot (125 °C) cells. The
   best hot-cell NFmin@290 anywhere in the campaign is `s_fixi_a80`'s
   **1.601 dB** (best hot cell) / **1.870 dB** (worst hot cell). At −40 °C
   and 27 °C the row is comfortably clear on the same variant
   (0.796–1.286 dB).

4. **A second stage closes the gain row inside the power row,
   unmatched.** `t_bal` (10×4 + 10×2 on one shared bias core, `XMis` 75u)
   measures **\|S21\| ≥ 18.60 dB at every one of the 45 cells with no
   matching network at all**, at P_dc 6.27–9.38 mW — 0/45 violations of the
   < 10 mW row. `t_full` (the naive "duplicate the stage at full current")
   is the control for the cost: 12.79–17.92 mW, 45/45 violations.

5. **One two-stage variant — and only one — retires the out-of-band
   stability failure the committed core has.** Every single-stage variant
   dips below μ = 1 somewhere in 10 MHz–30 GHz at 45/45 cells (the control's
   minimum is 0.99999592, matching the committed record; 2625 of its 6300
   swept points are sub-unity). `t_bal` holds **μ ≥ 1 at 45/45 cells with
   0 sub-unity points out of 6300** across the whole sweep. It is the only
   variant here that does: `t_nfw` reaches 42/45 (23 sub-unity points in 3
   cells), and `t_lownf`, which pushes stage-1 area further for NF, falls
   back to 18/45 with a minimum of 0.99847812 — three orders of magnitude
   worse than the control's dip — and is the only variant that also
   violates μ **in band** (15/45 cells). `t_equal` and `t_full` hold at
   0/45. Gain, NF and stability trade against each other here; the campaign
   quantifies the trade rather than picking a winner.

**No variant clears all three RATIFIED rows at all 45 cells.** The closest
are `t_bal` (power ✔ 45/45, gain ✔ 45/45, stability ✔ 45/45, NF ✔ 15/45)
and `s_fixi_a80` / `t_lownf` (NF ✔ 27–30/45, but 0/45 on the hot cells).
**`t_lownf` additionally leaves the model card's validity box at 3 of its
45 cells** (`bcs`/125 °C, all three supplies: `V_BE1` = 0.6455–0.6460 V
against the card's 0.65 V floor — `model_card_flags` column), so its
numbers at those cells are extrapolation, not model-backed measurement;
every other variant is `in_box` at all 45 cells. What all of this means for
the spec is a decision for the operator, not for this bench: see
`spec/decision-records/0004-achievable-gain-nf-power-envelope.md`.

## Model limitations

Everything `sim/lna-characterization/README.md` §"Model limitations" says
applies here unchanged, because it is the same bench. The three that bound
what any number above can be trusted to mean:

- **No inductor model exists in this PDK.** `Le`, `Lc` and the two-stage
  probe's `Cc` are ideal infinite-Q SPICE primitives (issue
  [#5](https://github.com/2AMLogic/sg13g2-lna/issues/5), upstream
  [`2AMLogic/klayout-tools#1519`](https://github.com/2AMLogic/klayout-tools/issues/1519)).
  Every gain/NF/S11/S22 number here is the **most optimistic** case and
  every stability number the **least damped** case. The single finite-Q
  figure anywhere in this experiment is `ga_max_qQ`, and it is arithmetic
  on measured S-parameters, not a passive model.
- **No layout, no extraction, no pads/package.** An 80-unit emitter array
  (`s_fixi_a80`, `t_lownf`) is 9.2 µm² of emitter and a correspondingly
  large base-collector capacitance and interconnect parasitic. None of that
  is in these numbers. The `s_fixi_a*` NF results are therefore a statement
  about the **device physics** of trading area for current density, not a
  claim that an 80-unit array lays out and still measures this.
- **No mismatch / Monte Carlo**, and the HBT process axis is three real
  corners with `sf`/`fs` duplicated from `typ`.

## Regeneration

```bash
export PDK_ROOT=/path/to/ihp-open-pdk PDK=ihp-sg13g2
sim/tools/build-osdi.sh                       # once, for the PSP103.6 models
sim/lna-core-envelope/run_core_envelope.sh    # ~675 decks, serial, ~11 min
```

The runner is deliberately **serial** — one `ngspice` at a time, no job
pool. `CORE_ENV_SMOKE=1` runs one nominal cell; `CORE_ENV_VARIANTS="a b"`
restricts the variant list; `CORE_ENV_RECORD_ID=<id>` pins the record id so an
interrupted campaign can finish as one record (see the lifecycle below).

### Record lifecycle (issue #126)

The runner first calls the shared `sim_require_pdk` preflight (#118): a wrong
or unverifiable installed PDK exits 3 before any output is allocated or
`ngspice` is invoked. A fresh record stores `records/<id>.pdk-provenance.json`
(verified release + model hashes, cited by `records/<id>.md`) and
`corners/<id>/run-fingerprint.json`. Under an exclusive per-record lock
(`corners/.<id>.lock`, atomic `mkdir`) the record is then in one state:

| State | Meaning | Outcome |
|---|---|---|
| fresh | nothing under the id | run, publish, finalize |
| interrupted | fingerprint present, nothing published | resume **iff** the fingerprint matches and every completed cell's deck is byte-identical to today's render; only missing cells run |
| partial | some `records/<id>{.csv,-variant-summary.csv,.md}` exist, no `finalized.json` | rejected `CORE_ENV_RECORD_PARTIAL_PUBLICATION` |
| finalized | `corners/<id>/finalized.json` exists | rejected `CORE_ENV_RECORD_FINALIZED` |
| legacy | directory without a fingerprint (every record before #126) | rejected `CORE_ENV_RECORD_LEGACY` |

**A campaign with a failed cell stays resumable (issue #128).** The runner
always passes `--require-all-points` to `parse_core_envelope.py`. If any cell
failed (simulator error, no `BENCH_COMPLETE`, an invalid OP/GAIN/NF echo log
-- validated by `sim/lna-characterization/parse_lna_sweep.py`'s
`validate_sp_log`, with `ib1` required -- or missing or invalid tables) the
parser exits 5 *before staging or publishing anything*, so the runner exits
nonzero without writing `records/<id>{.csv,-variant-summary.csv,.md}` or
`finalized.json`. The fingerprint, the completed cells' evidence and the lock
release are as for any interrupted run: a matching retry is `interrupted`,
re-simulates only the cells lacking `BENCH_COMPLETE`, then publishes and
finalizes. Run standalone (without the flag) the parser keeps its historical
partial reduction (exit 0, failed points listed in the `.md`). Covered by the
real-parser case in `sim/tests/test-core-envelope-lifecycle.sh` and
`test_require_all_points_*` in `tests/test_parse_core_envelope.py`.

The fingerprint covers the committed DUT netlist, both bench templates, the
(filtered) variant recipes, the PVT/frequency grid (including `CORE_ENV_SMOKE`),
the verified release and SHA-256 of every model input, and the simulator
(version line and binary hash). A mismatch exits 4 with
`CORE_ENV_FINGERPRINT_MISMATCH` naming the differing components; a completed
cell whose committed deck differs from the deck rendered now exits 4 with
`CORE_ENV_DECK_MISMATCH`. All decks are rendered in scratch and compared
**before** the first byte of the record changes. Decks embed absolute PDK
paths, so resume must use the same install location.

Every rejection exits 4 and modifies nothing. **To start over, mint a new
`CORE_ENV_RECORD_ID` (or unset it so a timestamped id is minted).** Absence of
provenance is never a match, so legacy directories cannot be resumed or
re-published; they remain as committed evidence. Summaries are published
exclusively (`parse_core_envelope.py` refuses with `CORE_ENV_PUBLICATION_EXISTS`
and never overwrites) and `finalized.json` is written only after the reduction
succeeded. If a writer dies between publishing and finalizing, the record is
*partial* and stays rejected; nothing is repaired automatically.

A second invocation on a held record exits 4 with `CORE_ENV_RECORD_BUSY` and
touches nothing. SIGINT/SIGTERM release the lock; after SIGKILL or power loss
the lock directory stays and names its holder (`owner` file). It is never
broken automatically: verify the process is dead, remove
`corners/.<id>.lock`, and rerun. Tests (PDK-free, stub simulator and parser):
`sim/tests/test-core-envelope-lifecycle.sh` and
`tests/test_parse_core_envelope.py`.

The derivation half needs no PDK and no ngspice at all:

```bash
sim/lna-core-envelope/derive_committed_record_envelope.py
```

Its default output is the committed, append-only
`records/<record-id>-derived-envelope.csv`, so running it with no arguments
now **refuses** (exit 4, file untouched): output is created exclusively and
an existing destination is never overwritten.

- **Replay** (verify reproducibility): `--out <fresh scratch path>`, e.g.
  under `/tmp`, then `diff` against the committed CSV.
- **Publish a new append-only correction**: pass a new `--out` path inside
  `records/` named for the new record; never edit a landed record. To verify the
committed derived CSV is reproducible, use the replay checker, which derives
into a temporary directory, diffs against the committed record, and cleans up:

```bash
python3 -I sim/lna-core-envelope/tests/check_envelope_replay.py
python3 -I -m unittest discover -s sim/lna-core-envelope/tests -v   # checker self-test
```

CI runs both (`envelope-replay` job in `.github/workflows/signoff.yml`). This
establishes replay consistency only, not correctness of the underlying
scientific assumptions. If the check fails because of an intentional
scientific correction to the derivation, mint a **new** evidence record with a
new record id; never replace the historical output.

## Emitter-array and cascode-split campaign (issue #58)

**Status: tooling plus one measured record.** The files below prepare and run
the campaign of [#58](https://github.com/2AMLogic/sg13g2-lna/issues/58) (milestone A), and record
`20261210-061700-7ce43348` is what it measured (milestone B, "Result" below).
The record is **evidence about probes, not a conformance claim**: no ratified
row is changed, `design/` is unchanged, and what the numbers mean for the
design is
[DR-0005](../../spec/decision-records/0005-80-unit-emitter-array-not-adopted.md)'s
subject, accepted as written by the operator on 2026-12-22 (#678). Evidence of
this campaign goes in `records/<id>-*` here, never in
`sim/lna-characterization/records/`.

| File | Role |
|---|---|
| `core_envelope_campaign.py` | `gen` (requests + netlists + `campaign-manifest.json`), `verify-snapshot`, `verify-gate`, `check-client`. Offline. Sets: `gate`, `campaign`, `control`, `control-tight`. |
| `reduce_core_envelope_campaign.py` | Reducer: validates every report against the manifest, derives the measured columns, classifies bias, replays the control. Offline. |
| `attribute_control_drift.py` | Diagnostic: says what each control-replay difference is made of. Not a gate; changes neither the tolerance nor the reference. |
| `rf_followup.py` | Diagnostic: the paired single-cell re-solves of the control replay's UNRESOLVED values, solved locally one deck at a time. Not a gate; changes no tolerance, reference or reduction. |
| `run_core_envelope_campaign.sh` | Fleet runner: `gate`, `control`, `control-tight`, `campaign`, batch backend only, stop-on-error, resumable, publication hold; `publish <record-id>` releases a held campaign offline. Not run by CI. |
| `tests/test_core_envelope_campaign.py`, `tests/test_reduce_core_envelope_campaign.py`, `tests/test_attribute_control_drift.py`, `tests/test_rf_followup.py`, `tests/test_run_core_envelope_campaign*.py` | Offline tests (run in CI with the rest of `tests/`). |
| `tests/runner_mirror.py` | Offline harness for the runner: a mirror of this directory with private output directories and a stub `klt`. No fleet, no simulator. |
| `tests/synthetic_reports.py` | **Synthetic** report generator: invented numbers, every report carries `"synthetic_fixture": true`, reducer output is stamped SYNTHETIC and refused under `records/`. Not evidence. |

### What is generated

Two sizing variants, device targeting taken from `run_core_envelope.sh`'s
variant table (a test parses that table and compares):

- `s_ctrl_a8`: the committed netlist, device lines byte-identical.
- `s_fixi_a80`: **only** `XQ1` and `XQ2` (the RF cascode pair) become
  `Nx=10 m=8`, and the island mirror `XMis` becomes `w=51.2u`
  (= 4096/(Nx*m), the A2 fix-I_C rule). The bias-core HBTs (`XQb Nx=8`,
  `XQa`, `XQ3`, `XQc`) are not touched; a blanket `Nx=8` substitution would
  hit `XQb`, which is why edits are whole-line, exactly-once matches.

Request set (`gen --set campaign`, 82 requests):

- **Grid**: 2 variants x 5 loss bases x 4 analyses. Each request is the full
  45-cell box, 5 process labels (`typ bcs wcs sf fs`, with the established
  section map: `sf`/`fs` use `hbt_typ` + `mos_sf`/`mos_fs`) x 3 temperatures
  (-40/27/125 C) x 3 supplies (1.62/1.80/1.98 V).
- **Loss bases, each stated separately**: `ideal` (as committed), `lc_em`
  (EM-extracted 5-turn Lc, Le ideal), and `le_q20`/`le_q10`/`le_q5`
  (Le with series R for Q = wL/R at 2.44175 GHz, Lc ideal). The Q cases are a
  resistance **bracket**, used because a validated extracted Le is unavailable
  (#56); they say nothing about runner compatibility.
- **Analyses**: `op` (DC operating point: I_C1/I_C2, I_B, V_B2, V_BE, V_BC,
  V_CE1, V_CE2, I_DD, P_dc), `sp_band` (11 points 2.4-2.4835 GHz; S-parameters,
  ngspice sp NF/NFmin, input capacitance proxy `cin_ff_mid` = Im(Y11)/w at
  2.44175 GHz from the S-parameters, 50 Ohm reference), `sp_stab` (10 MHz-30 GHz,
  40 pts/decade, mu/k), `noise` (11 sampled points, 50 Ohm Thevenin source,
  noiseless Rs/RL, NF at T0 = 290 K).
- **Divider sweep**: 2 variants x 7 divider points x 3 analyses (`op`,
  `sp_band`, `noise`), ideal-passive basis, at the three hot cells only
  (`wcs`/125 C/1.62 V, `typ`/125 C/1.80 V, `bcs`/125 C/1.98 V; expressed with
  the request `exclude` list so exactly 3 cells run, not the 9-cell product).
  R2a + R2b stays at the committed 12 kOhm; R2a = 1000 - 250k Ohm for
  k = -3..+3 (`dm3`..`dm1`, `d0` = committed 1k/11k, `dp1`..`dp3`; k > 0 raises
  vb2). V_CE1/V_CE2 are **measured**, and each point is classified from them.

NF quantities are kept distinct in the reducer: `nf290_db_worst` is the
50 Ohm-source NF at 290 K (the quantity the ratified row compares);
`nfmin290_db_worst` is ngspice sp NFmin (referenced to the analysis
temperature) re-referenced algebraically to 290 K, a noise-match bound that is
not the 50 Ohm-source NF. `nfmin_budget_db = 1.5 - nfmin290` is the loss left
for #27's matching network under this bench definition.

Hot-cell gap (per grid case): taken over **all 15 grid cells at 125 C**
(5 process labels x 3 supplies; the hot-cell set of decision record 0004), not
over the 3 divider-sweep cells. It is reported separately for the two
quantities: `worst_hot_gap_nf290_db` / `worst_hot_gap_nf290_cell` (50 Ohm-source
NF at 290 K) and `worst_hot_gap_nfmin290_db` / `worst_hot_gap_nfmin290_cell`
(NFmin re-referenced to 290 K, the basis of DR-0004's quoted hot-cell range).
Gap = quantity - 1.5 dB, so > 0 fails. `hot_cells_counted_nf290` /
`hot_cells_counted_nfmin290` out of `hot_cells_expected` (15) say how many hot
cells were valid and finite; bias-invalid or incomplete cells are not counted.
The summary.md line prints both gaps with their counts.

Bias classification (`op` values, both HBTs, worse device decides):
`forward_active` (V_BE >= 0.5 V, V_BC <= 0.3 V, I_C > 0, V_CE > 0),
`marginal` (0.3 < V_BC <= 0.5 V), `saturated` (V_BC > 0.5 V), `cutoff`,
`reverse`, `nonfinite`, `missing`. Points outside the model-card
V_CE box (0.4-2.0 V) are additionally flagged. Non-forward-active cells are
retained and flagged, and excluded from pass counts. These thresholds are bench
definitions, not a PDK statement.

Costs are device-level only: emitter area is `Nx*m*0.1152 um^2` (80 vs 8
units) and input capacitance is the bench `cin_ff_mid`. Neither is extracted
layout area; interconnect and base-resistance parasitics are absent.

### Result: record `20261210-061700-7ce43348`

**Read this first.** This is a measurement of probes on the batch fleet, not
of `design/`: `s_fixi_a80` is not the committed core, every number sits on
ideal or bracketed passives with no layout, and nothing here is a claim
against a RATIFIED row. The margins are distances to the row values, given so
they can be read; what they mean for the design is
[DR-0005](../../spec/decision-records/0005-80-unit-emitter-array-not-adopted.md)'s
subject, accepted as written by the operator on 2026-12-22 (#678).

**Provenance.** 82 requests, client and runner `klt 0.10.0` (a pinned client;
the host's development build fails the gate), ngspice-47 on the runner, PDK
v0.3.0 (its 12 staged model inputs and 3 OSDI models hash identically on this
worker's install). Gate `gate-20261210-002001-433f6632` (plumbing only). Coverage
COMPLETE: every expected request, cell and measurement present and finite.
The first pass could not launch the three `split__s_fixi_a80__dp3` requests
(its client wrapper had no executable); a resumed pass collected them and
keeps that attempt under `corners/<id>/superseded/`. The control replay holds
under the ruled comparison (below): 83 values within 1e-6, 167 at stored
precision, 17 in the op band (worst 3.734e-4), 3 unresolved, 0 drift.

**The DUT path in the snapshot headers is wrong; the hash is right.** Every
`.spice` header under `netlist-snapshots/20261210-061700-7ce43348/`, and under
this campaign's `gate-*` and `control-*` snapshots from 2026-11-08 to
2026-12-10, reads `DUT: design/netlist/lna.spice sha256 23f9445b…`. That hash
is `sim/pre-match-dut/lna.pre27.spice`, the frozen pre-match core the generator
reads and inlines. `design/netlist/lna.spice` has carried the #27 matching
network since 2026-11-01 and hashes `151aec66…` at this record's commit. Check
the hash against `sim/pre-match-dut/lna.pre27.spice`, or against
`design_netlist_sha256` in the manifest. No number is affected. The snapshots
are append-only and pinned by `netlist_sha256`, so they are not edited. The
generator now prints the path of the file it hashes, so a deck regenerated
today differs from its committed copy on that comment line, and in its sha256.

**Against the RATIFIED row values** (NF < 1.5 dB at T0 = 290 K, P_dc < 10 mW,
Gain (S21) > 15 dB). NF is `nf290_db_worst`, the 50 Ω-source NF at 290 K, the
quantity the NF row compares; `nfmin290` is the `sp` NFmin re-referenced to
290 K, a noise-match bound. Ideal-passive basis. NF pass counts include only
cells with a forward-active bias point. The power counts include all measured
cells.

| | `s_ctrl_a8` (committed, 8 units) | `s_fixi_a80` (80 units) |
|---|---|---|
| cells with NF < 1.5 dB | **0/45** | **30/45**: 15/15 at −40 °C, 15/15 at 27 °C, **0/15 at 125 °C** |
| NF at −40 / 27 / 125 °C (dB) | 1.843–2.485 / 2.329–3.012 / 3.043–3.776 | 0.842–0.964 / 1.146–1.319 / **1.633–1.912** |
| NFmin@290 at 125 °C (dB) | 2.848–3.424 | **1.601–1.870** |
| worst 125 °C gap to 1.5 dB: NF / NFmin@290 (dB) | 2.276 / 1.924 | **0.412 / 0.370** |
| loss left for #27's matching network, 1.5 − NFmin@290 (dB), at −40 / 27 / 125 °C | −0.722…−0.239 / −1.218…−0.692 / −1.924…−1.348 | **0.704…0.569 / 0.395…0.214 / −0.370…−0.101** |
| P_dc (mW); cells under 10 mW | 7.19–9.77; 45/45 | 5.29–8.41; 45/45 |
| \|S21\| unmatched (dB) | 10.27–12.22 | 10.77–13.01 |
| cells with μ < 1 somewhere in 10 MHz–30 GHz | 45/45 (min 0.99999592) | 45/45 (min 0.99994909) |
| cells outside forward-active | 4 (`typ`, `wcs`, `sf`, `fs` at −40 °C/1.62 V: Q1 marginal) | 0 |
| emitter area per RF HBT (µm²) | 0.9216 | 9.216 |
| `cin_ff_mid` at `typ`/27 °C/1.80 V (fF), and over the box | 32.0, 25.2–40.1 | 219.7, 168.5–318.8 |

Both cores' worst 125 °C NF and NFmin@290 gaps are at `wcs`/125 °C/1.62 V;
the best hot cell is `bcs`/125 °C/1.98 V (`s_fixi_a80`: NF 1.633, NFmin@290
1.601 dB). The stability minima over the 45 ideal-passive cells are at
`bcs`/−40 °C/1.98 V for the control (0.99999592) and
`wcs`/−40 °C/1.62 V for the array (0.99994909).
The Gain row applies to the matched DUT with #27's networks. For
unmatched \|S21\|, the array raises the lower end of the measured range by
0.5 dB and the upper end by 0.8 dB. The four control cells excluded from the
NF pass counts are flagged `marginal` in the record because Q1's base-collector
junction is forward biased by more than 0.3 V.

**Loss basis, each stated separately** (`s_fixi_a80`; `s_ctrl_a8` is 0/45 on
every basis, with NF gaps of 2.28–2.54 dB):

| basis | cells with NF < 1.5 dB | worst 125 °C gap: NF / NFmin@290 (dB) | NF it adds on the worst hot cell |
|---|---|---|---|
| `ideal` | 30/45 | 0.412 / 0.370 | — |
| `lc_em` (EM-extracted 5-turn `Lc`, ideal `Le`) | 30/45 | 0.501 / 0.458 | 0.09 dB |
| `le_q20` | 30/45 | 0.515 / 0.472 | 0.10 dB |
| `le_q10` | 30/45 | 0.616 / 0.568 | 0.20 dB |
| `le_q5` | 15/45 | 0.811 / 0.746 | 0.40 dB |

The `le_q*` rows are a resistance bracket (`Le` with the series resistance
that gives that Q at 2.44175 GHz), not a validated extracted model of the
whole passive set, so they bound what passive loss costs and predict nothing.

**Cascode-divider sweep** (`-split.csv`: 2 sizings × 7 points × the three hot
cells). Every point is forward-active and inside the model card's V_CE box:
there is no invalid point to flag. Raising `vb2` (`dp1`…`dp3`) lowers V_CE2
and V_BC1 and lowers NF by at most 0.0044 dB (`s_ctrl_a8`) and 0.0132 dB
(`s_fixi_a80`); lowering it (`dm1`…`dm3`) does the reverse. At `dp3` V_CE2 is
0.79–0.81 V (`s_ctrl_a8`) and 0.69–0.70 V (`s_fixi_a80`); at `dm3` V_CE1 is
0.60–0.94 V (`s_ctrl_a8`) with V_BC1 up to +0.17 V at `wcs`/125 °C/1.62 V.
While both HBTs stay forward-active the cascode split is not an NF lever.

### Commands (offline, safe anywhere)

```bash
# Tests (also run by CI): no klt, ngspice or PDK needed.
python3 -I -m unittest discover -s sim/lna-core-envelope/tests -v

# Generate a request set; refuses an existing record id (append-only).
python3 -I sim/lna-core-envelope/core_envelope_campaign.py gen --record-id gate-demo --set gate
python3 -I sim/lna-core-envelope/core_envelope_campaign.py verify-snapshot \
    --snapshot-dir sim/lna-core-envelope/netlist-snapshots/gate-demo

# Reduce reports (after a real run).
python3 -I sim/lna-core-envelope/reduce_core_envelope_campaign.py \
    --snapshot-dir sim/lna-core-envelope/netlist-snapshots/<id> \
    --corners-dir  sim/lna-core-envelope/corners/<id> --out-dir /tmp/reduction \
    --client-version "$(klt --version)" \
    --reference-summary sim/lna-characterization/records/20260926-122301-088c734-summary.csv
```

`gen` writes `netlist-snapshots/<id>/` with per-request `.spice` and
`.request.json` plus `campaign-manifest.json` (design-netlist and EM-model
SHA-256, generator SHA-256, git SHA, PDK pin, client floor, every request's
SHA-256, expected cells and measurement names; status
`request-set-not-run`). `verify-snapshot` re-checks those hashes and re-derives
each request's cell set. Reducer exit codes: 0 complete, 2 incomplete or
invalid input, 3 control-replay drift.

The reducer never drops anything silently: missing/unreadable reports, missing,
duplicate, unexpected or failed cells, absent/null/non-finite measurements,
incorrect report netlist hashes, staged-PDK mismatches, unverified runner/client
versions, unsuccessful batch jobs and snapshot tampering are each recorded as an
issue; the case is then marked INCOMPLETE and no `N/45` claim is printed.
The control (`grid__s_ctrl_a8__ideal`) is replayed against
`sim/lna-characterization/records/20260926-122301-088c734-summary.csv` at the
relative tolerance 1e-6 (the one `parse_core_envelope.py` enforces), which is
still computed and reported, and judged under the ruled comparison in
"Control replay comparison rule" below. The tolerance is not relaxed.

### Compatibility prerequisite and the one-cell gate

Required: PDK `sim/pdk.json` pin (IHP-Open-PDK v0.3.0) with the PSP103 OSDI
models built into the runner image, and `klt` >= the floor in
`sim/pdk.json` (`klt_variant_campaign.min_version`, currently 0.7.0; needs
`measurements[].expr`, `options.osdi_preload`, `options.stage_model_inputs`;
the `op` kind and request `exclude` list are used as well). The batch runner
image must carry the same `klt` as the client. The documented blocker is
[2AMLogic/klayout-tools#2851](https://github.com/2AMLogic/klayout-tools/issues/2851)
(0.5.0 client cannot use the batch backend); an open ticket is not proof of a
current runtime failure and its closure is not proof of a working path. No
compatible fleet is asserted by this section. The verified path is the live
gate of 2026-12-10, `gate-20261210-002001-433f6632` (runner and client
`klt 0.10.0`, ngspice-47 on the runner), which record
`20261210-061700-7ce43348` ran on.

```bash
# PDK_ROOT is not set on a dispatch worker: without it the client fails before
# anything reaches the fleet (osdi_preload file not found).
export KLT_SIM_BACKEND=batch PDK_ROOT=/path/to/pdk
sim/lna-core-envelope/run_core_envelope_campaign.sh gate
# -> corners/<gate-id>/gate-verdict.json   (5 requests, 1 nominal cell each)
CORE_ENV_GATE_VERDICT=sim/lna-core-envelope/corners/<gate-id>/gate-verdict.json \
    sim/lna-core-envelope/run_core_envelope_campaign.sh campaign
```

- The gate submits the larger-array variant, ideal passives, at `typ`/27 C/1.80 V
  once per analysis kind, plus one `lc_em` `sp_band` request at the same cell
  so the batch runner's staging of the EM-inductor model's relative `.include`
  is proven before the campaign depends on it. `verify-gate` requires, per request: a batch job id,
  runner `klt` equal to the client's, exactly one corner, ok status and every
  expected measurement finite; the returned corner's process/temperature/supply
  must equal the manifest's nominal cell, and duplicate or malformed
  corner/measurement objects fail with a named diagnostic. The verdict
  (`core-envelope-gate/2`) carries `provenance`: `live`, `synthetic`
  (any report with `synthetic_fixture`), or `mixed`. It records client/runner versions, PDK pin, job
  ids, instance types and any image identifier the report exposes. A pass
  validates **plumbing only**.
- `campaign` refuses without a passing, `live`-provenance `core-envelope-gate/2`
  verdict from the **same** client version (`check-gate-verdict`). Synthetic and
  mixed verdicts, and legacy `/1` verdicts (no provenance), are refused: rerun
  the gate to regenerate.
- **Stop on error.** The runner refuses any backend other than `batch` (exit 3)
  and never retries or falls back locally; any non-zero `klt sim` exit stops
  the run at once, whether or not a report was written (exit 4,
  `corners/<id>/STOPPED`). Reduction goes to `corners/<id>/reduction/` and
  reaches `records/` only when the reducer exits 0 (complete, control replay
  holds), `summary.json` has `synthetic_fixture: false` and `complete: true`,
  the op-convergence band is ratified (next section: until then the campaign
  is held), and none of the four `records/<id>-*` targets exists yet (all four
  are checked before any is copied, so a clash cannot leave a partial publish). Failed, partial or smoke-only results are never
  published. Do not run `run_core_envelope.sh` (the serial local grid) on a
  shared worker.

### Publication hold, resume and `publish` (#58)

The op-convergence band under "Control replay comparison rule" below was
proposed in #661 and **ratified by the operator on 2026-12-10** (attended
`/fleet-decide` round `20261210-r35`, question `r35-q20`: the relative DC
operating-point convergence band of `5e-4` for the milestone-B control replay,
DC quantities only; `OP_BAND_RATIFICATION` cites the ruling). Record
`20261210-061700-7ce43348` was collected while the band was still unratified,
held, and released by `publish` once the ruling was recorded. The runner keeps
enforcing the hold for an unratified band:

- `campaign` collects the 82 requests and reduces them. When the reduction is
  complete and the control replay holds, nothing is copied to `records/`
  while `OP_BAND_RATIFIED` is `False` in the reducer: the runner writes
  `corners/<id>/HELD` (record id, time, reason, the band's status record and
  the release command), prints `PUBLICATION HELD` and exits 5. The reduction
  under `corners/<id>/reduction/` carries
  `control_comparison.op_band_ratified: false` and a `PUBLICATION HELD` line.
  It is a collected campaign awaiting a ruling, not a record. The raw reports
  under `corners/<id>/` are committed as they complete.
- The never-publish guards come first: a synthetic, incomplete or drifting
  reduction is refused (exit 2 or 3) whatever the band's state.
- `control` ends by saying whether the band its replay was judged under is
  ratified.
- `run_core_envelope_campaign.sh publish <record-id>` is the offline release:
  no `klt`, no fleet run. It reduces the collected reports again into
  `corners/<id>/publication/`, so the published summary carries the
  ratification state in force, and copies the four `records/<id>-*` files only
  when the band is ratified and that is a complete campaign with a holding
  replay and nothing synthetic. It exits 5 while the band is unratified, and 4
  for an unknown record or a second publication.

A long collection outlives one Builder session (the first milestone-B campaign,
on 2026-12-10, was cut off with its unpushed evidence on one host). The runner
therefore collects in bounded, resumable invocations:

```bash
export KLT_SIM_BACKEND=batch PDK_ROOT=/path/to/pdk
# a client pinned to the batch runner's exact klt version, never the host's dev build
PATH="/path/to/venv-klt-<runner-version>/bin:$PATH"
G=sim/lna-core-envelope/corners/<gate-id>/gate-verdict.json
R=<record-id>            # fixed, so every invocation continues the same record
CORE_ENV_GATE_VERDICT=$G CORE_ENV_RECORD_ID=$R CORE_ENV_MAX_REQUESTS=4 CORE_ENV_DEADLINE_S=420 \
    sim/lna-core-envelope/run_core_envelope_campaign.sh campaign      # -> PAUSED
CORE_ENV_GATE_VERDICT=$G CORE_ENV_RECORD_ID=$R CORE_ENV_RESUME=1 CORE_ENV_MAX_REQUESTS=4 CORE_ENV_DEADLINE_S=420 \
    sim/lna-core-envelope/run_core_envelope_campaign.sh campaign      # continues it
```

- `CORE_ENV_MAX_REQUESTS=N` and `CORE_ENV_DEADLINE_S=S` bound one invocation:
  it stops cleanly (exit 0, `PAUSED`, nothing reduced or published) once it
  has made N new submissions, or once S seconds have passed and it has
  submitted at least one request (no request starts after that). Either limit
  is off at `0`.
- `CORE_ENV_RESUME=1` continues an unfinished collection of the same record id
  and mode; the request set must still verify against its manifest. A request
  whose report is already collected and valid is not re-submitted
  (`reduce_core_envelope_campaign.py --list-complete`: present and readable,
  from the requested netlist, runner equal to the client, batch state `done`
  and exit code zero, every expected cell valid, not a fixture). Each request
  listed in `STOPPED` is re-submitted however complete its report looks. Its
  marker survives pauses and interruptions until its own client invocation
  succeeds. Offline publication refuses while any request is outstanding.
  A report left by an interrupted or failed attempt is moved to
  `corners/<id>/superseded/`, never
  overwritten. `corners/<id>/collection.log` is the per-invocation ledger.
- Without `CORE_ENV_RESUME=1` an existing record id is refused, as before.
  A collection with a complete, live reduction and no control drift is
  finished: use `publish` to release a held campaign. If the reduction was
  rejected or interrupted, resume the same id to collect only invalid or
  missing reports. Before re-reduction, the prior `reduction/` diagnostics
  are moved into a unique directory under `corners/<id>/superseded/` along
  with any superseded reports from that invocation. Any existing
  `records/<id>-*` output, including a partially published set, prevents
  further submission or publication for that id. A manifest lock prevents
  overlapping invocations from moving or publishing the same record's files.
- Commit and push `corners/<id>/` and `netlist-snapshots/<id>/` as they
  complete; the evidence must not live on one host.

Exit codes: 0 finished or paused; 2 usage or incomplete reduction; 3 refused
before any submit (backend, client, gate) or control-replay drift; 4 stopped
on an error or an existing record id; 5 collected and reduced, publication
held.

### Control replay, convergence probe and drift attribution (#58)

Two more request sets exist for the control replay alone, and one diagnostic
tool reads them. None of the three changes the 1e-6 replay tolerance or the
committed reference, and none publishes anything.

- `gen --set control` / `run_core_envelope_campaign.sh control`: the
  campaign's own `grid__s_ctrl_a8__ideal` case, byte for byte (4 requests, the
  45-cell box), reduced like the campaign. It re-runs the committed-reference
  replay on the fleet without the other 78 requests. A control-only set is
  never copied to `records/`; the exit code is the reducer's.
- `gen --set control-tight` / `run_core_envelope_campaign.sh control-tight`:
  the same core and cells, `op` only, solved by both linear solvers (SPARSE
  1.3 and KLU) at reltol 1e-8 and at 1e-6, against ngspice's default 1e-3.
  This is the convergence probe. Two levels, because 1e-8 does not converge
  everywhere. `op` only, because under `.option klu` ngspice-47's `sp` NFmin
  is not the SPARSE 1.3 value for the same deck and cell (observed 1.27 against
  2.47 dB at `sf`/125 C/1.80 V, S-parameters agreeing to 1e-8). Before the
  next submission, the runner checks the report's `environment.netlist_sha256`
  against the submitted deck and stops on an explicit staged-PDK mismatch,
  including when the client exits zero. A probe
  request whose corners include a non-converged cell exits non-zero; the
  runner records that in `corners/<id>/NONZERO-EXIT` and goes on **only when the
  report shows the solver failing** (`core_envelope_campaign.py
  check-probe-report`: a readable report from the fleet, matching runner, and
  every non-passing corner carrying a `nonconvergence`, `singular_matrix` or
  `timestep_too_small` error diagnostic). A missing or unreadable report, a
  runner mismatch, a corner failing for another reason or a non-zero exit with
  every corner passing stops the run (exit 4, `STOPPED`) like any other mode,
  and `attribute_control_drift.py` applies the same test to the probe cells it
  reads. Attribution verifies the netlist identity and PDK comparison on each
  selected replay and probe report before writing any findings.
- `attribute_control_drift.py`: takes a replay set (`control` or `campaign`),
  the committed reference and, optionally, the probe, and states one finding
  per compared value (45 cells x 6 columns). Exit 0 when every value carries
  `within_tolerance`, `agrees_at_stored_precision` or `op_convergence`; 3 when any
  is `below_probe_resolution` or `unattributed`; 2 for unreadable or invalid
  inputs (any validation error of the control case's reports, a control grid
  that is not complete, a probe corner that failed for any reason other than a
  solver convergence failure), in which case nothing is written. Its exit 0 does **not** mean the replay
  holds: the reducer's verdict is unchanged.

```bash
export KLT_SIM_BACKEND=batch PDK_ROOT=/path/to/pdk   # PDK_ROOT is not set on a dispatch worker
CORE_ENV_GATE_VERDICT=sim/lna-core-envelope/corners/<gate-id>/gate-verdict.json \
    sim/lna-core-envelope/run_core_envelope_campaign.sh control      # exits 3 on drift
CORE_ENV_GATE_VERDICT=sim/lna-core-envelope/corners/<gate-id>/gate-verdict.json \
    sim/lna-core-envelope/run_core_envelope_campaign.sh control-tight
python3 -I sim/lna-core-envelope/attribute_control_drift.py \
    --snapshot-dir sim/lna-core-envelope/netlist-snapshots/<control-id> \
    --corners-dir  sim/lna-core-envelope/corners/<control-id> \
    --reference-summary sim/lna-characterization/records/20260926-122301-088c734-summary.csv \
    --probe-snapshot-dir sim/lna-core-envelope/netlist-snapshots/<probe-id> \
    --probe-corners-dir  sim/lna-core-envelope/corners/<probe-id> \
    --client-version "$(klt --version)" \
    --out-dir sim/lna-core-envelope/corners/<control-id>/attribution
```

What the findings mean:

- `agrees_at_stored_precision`: the replay value, rounded the way the
  reference is stored, equals the stored value. `parse_lna_sweep.py` writes
  every dB column with 4 decimals, and the op currents, P_dc and the
  echo-printed nf290 are printed by ngspice with 6 significant digits first.
  This is agreement **at the stored precision only; it names no cause.** The
  unrounded reference value is not stored, so the difference before rounding
  can exceed the 1e-6 tolerance and still round to the same stored digits. For
  S21 at `sf`/125 C/1.80 V the reference's retained in-band samples
  (`sim/lna-characterization/corners/20260926-122301-088c734/sp_sf_125c_vdd1.80v.inband.dat`,
  `20*log10(min(hypot(col5, col6)))`) give 10.752192404 dB and the replay gives
  10.7522222 dB: both are stored as 10.7522, yet they differ by 2.77e-6
  relative. The Judge's review of this PR reports four S21 values and one
  NFmin value in this finding above 1e-6 before rounding, and two three-point
  NF values that differ in the sixth significant digit; only the first S21
  value above is reproduced here. So this finding must not be read as "rounding
  only", and the 167 count is a count of agreement at stored precision, not of
  explained differences. The original `control_check` compared two values
  rounded the same way, so its 1e-6 tolerance was an exact-match test; the
  reducer compares an 8-digit value.
- `op_convergence`: a DC operating-point convergence residual. The reference
  bench and this one both solve the op at ngspice's default reltol 1e-3, so
  each stops its Newton loop short of the converged point, by an amount that
  depends on the deck: the reference deck holds two DUT copies (`Xa` on
  `Vdda`, `Xb` on `Vddb`), a request here one. The tool takes the probe's
  tightest level at which both solvers converged and agree, credits a single
  solver at a tighter level to the uncertainty, and attributes the value when
  the replay deck's or the reference's distance from that point exceeds three
  times the uncertainty. Both distances are in the output.
- `below_probe_resolution`: real at the stored resolution, no larger than the
  probe resolves. `unattributed`: an RF/noise column beyond the stored
  resolution, or an op column whose cell has no converged probe.

Result on the committed replay `control-20261207-070842-840bead5` with the
probe `control-tight-20261207-093532-c0ed2df1` (client and runner `klt 0.9.0`,
ngspice-47 on both, attribution in `corners/control-20261207-070842-840bead5/attribution/`):
the reducer reports 187 differences, worst 3.734e-4 relative on P_dc at
`sf`/125 C/1.80 V. Of the 270 compared values, 83 are within tolerance, 167
agree at stored precision (`agrees_at_stored_precision`, worst 2.55e-5 relative; no cause stated), 17 are `op_convergence`
(all 17 op values beyond the reference's stored digits) and 3 are
`unattributed`: `s21_db_min` at `typ` and `bcs`, -40 C/1.62 V, and
`nf290_db_3pt_worst` at `fs`/-40 C/1.80 V, each 6e-6 to 2e-5 relative. In the
probe both solvers agree at reltol 1e-8 at 38 cells (worst disagreement
5.9e-10), at 1e-6 at 6 more, and one cell has SPARSE only. The largest
replay-deck residual is 3.736e-4 (P_dc, `sf`/125 C/1.80 V) and the largest
reference-side residual 9.14e-5 (I_C1, `typ`/-40 C/1.62 V).

Single-cell local re-solves of the committed two-branch decks and of the
campaign decks, run beside the fleet results, are what tie the op cause
down: the committed deck at default tolerance prints the reference's values
digit for digit (ngspice-46 in the reference, ngspice-47 now), the campaign
deck prints the fleet's, and at reltol 1e-4 or tighter both decks and both
solvers land on the same op at every cell tried. So the replay does not hold
at 1e-6. The cause is measured for the op values (17 `op_convergence`). It is
not established for the 167 values that only agree at stored precision, nor for
the 3 `unattributed` ones, which are reported as unresolved: the single-cell
re-solves above covered op values only, and no per-deck RF or noise
measurement at default and tight tolerance is retained that would show
convergence explains an S21 or NF difference. What to do about it was an
operator decision on [#58](https://github.com/2AMLogic/sg13g2-lna/issues/58);
this directory does not relax the tolerance and does not re-baseline. That
decision is the rule in "Control replay comparison rule" below, and the three
values have their single-cell follow-up in "Paired single-cell re-solves".

### Control replay comparison rule (operator ruling on #58, option a)

The 1e-6 comparison missed 187 of 270 values on the committed replay
(`control-20261207-070842-840bead5`). The operator ruled (2026-12-10): compare
at the reference's **stored precision plus a stated DC op-convergence band**,
changing no committed reference number. `reduce_core_envelope_campaign.py`
applies it per value, in this order:

1. `within_tolerance`: relative difference <= 1e-6 (unchanged).
2. `agrees_at_stored_precision`: the replay value stored the way the reference
   is stored equals the stored value (names no cause).
3. `op_convergence_band`: `ic1`/`pdc` only, relative difference <= **5e-4**.
   Derivation (measured, from the drift attribution above): largest replay-deck
   residual 3.736e-4 (P_dc, `sf`/125 C/1.80 V) + largest reference-side
   residual 9.14e-5 (I_C1, `typ`/-40 C/1.62 V) = 4.65e-4, rounded up. Both
   decks stop short of the converged op at ngspice's default reltol 1e-3, so
   their difference is bounded by the sum of their distances from it. It is not
   a blanket tolerance: no RF/noise column gets it.
4. `unresolved`: an RF/noise value that differs from the reference once stored
   the same way but by no more than one stored unit (1e-4 dB). No cause is
   established and none is claimed. Each is listed by name in the record with
   a single-cell follow-up, never folded into the band.
5. `drift`: anything else (an op value beyond the band, an RF/noise value more
   than one stored unit away). The reducer exits 3.

Applied to the committed replay (offline, `--client-version "klt 0.9.0"`):
83 within tolerance, 167 stored precision, 17 op band (worst 3.734e-4), 3
unresolved, 0 drift: `s21_db_min` at `typ` and `bcs`/-40 C/1.62 V and
`nf290_db_3pt_worst` at `fs`/-40 C/1.80 V. The unit tests pin its derivation.
The operator ratified the value on 2026-12-10 (r35-q20, DC quantities only), so
`OP_BAND_RATIFIED` is `True` and record `20261210-061700-7ce43348` was
published under the rule with the same 83 / 167 / 17 / 3 / 0 split. The three
unresolved values are never folded into the band: they stay UNRESOLVED in the
record, and their single-cell follow-up is the next section.

The fleet client must equal the runner's `klt` exactly. On 2026-12-10 the
host's `klt 0.10.1.dev1514+g361873286a7c` failed the gate against runner
`klt 0.10.0` (`verify-gate: runner klt 0.10.0 != client ...`, all 5 requests);
a throwaway pinned client, `uvx --from "klayout-tools==0.10.0" klt`, passed it
(`corners/gate-20261210-002001-433f6632`; plumbing only).

### Paired single-cell re-solves: the three unresolved values

`rf_followup.py` runs the single-cell follow-up the ruled comparison asks of
each UNRESOLVED control-replay value. It is a diagnostic: it changes no
tolerance, no reference number and no reduction, and its result is read beside
the record.

**Method.** For each value it takes the committed reference deck of that cell
(two DUT copies, an explicit `op` before its analyses) and the batch runner's
own corner deck (one copy), and solves both locally, ONE `ngspice -b` at a
time: 35 single-cell decks for this record, serial, one thread, never a corner
grid and never the fleet. Each deck runs at the default tolerances and at
reltol 1e-6, 1e-7 and 1e-8, on SPARSE 1.3 and, for S-parameters, on KLU, and
at the default tolerances along three solver paths: as the fleet ran it, with
the reference deck's explicit `op` before the analysis, and with source
stepping forced. Every run records how ngspice reached each DC operating
point (plain Newton, a dynamic-gmin, gmin or source-stepping homotopy, the
pseudo-transient operating point, or failure). Convergence evidence requires
a successful solver exit, with one exception for a reference-deck S-parameter
result printed before ngspice-47's documented KLU noise error. Failed and
interrupted logs are retained. The tool judges nothing unless this PDK is the
one the fleet staged (each participating report identifies the model library
closure and all OSDI preloads by hash), the reference deck reproduces the
committed evidence digit for digit (OP and NF log lines, in-band table), and
the campaign deck reproduces the fleet's log values and the reduction's
replay value.

```bash
export PDK_ROOT=/path/to/pdk    # ngspice on PATH; this PDK must be the one the fleet staged
python3 -I sim/lna-core-envelope/rf_followup.py \
    --reduction sim/lna-core-envelope/corners/<id>/publication/<id>-summary.json \
    --snapshot-dir sim/lna-core-envelope/netlist-snapshots/<id> \
    --corners-dir  sim/lna-core-envelope/corners/<id> \
    --reference-snapshots sim/lna-characterization/netlist-snapshots/20260926-122301-088c734 \
    --reference-corners    sim/lna-characterization/corners/20260926-122301-088c734 \
    --pdk-root "$PDK_ROOT" --out-dir sim/lna-core-envelope/corners/<id>/rf-followup
```

With `--plan` added it prints the decks it would solve and exits. Otherwise
it is written once per output directory, caps itself at 60 decks, and exits 3,
leaving no valid verdict, when a reproduction check fails. New runs are
stored under `<cell>/<column>/<run>`, so two unresolved columns at the same
cell have independent logs and decks. The result records the comparison that
established V: agreement between usable reference and campaign solves at a
shared tight level, or, for noise without a usable tight reference, agreement
between two usable campaign levels plus a usable default campaign path that
reproduces the usable reference within `PATH_REPRODUCTION_DB`.

**Result** (`corners/20261210-061700-7ce43348/rf-followup/`: `summary.md`,
`results.json`, one directory per deck with its exact deck, `.spiceinit` and
full log). Every check holds, and all three values are `convergence_explains`.
Values in dB. V is the tightest converged value supported by the paired
decks (S21) or by agreement between usable campaign levels (the fs noise
fallback described below):

| value | reference | replay | V | reference − V | replay − V |
|---|---:|---:|---:|---:|---:|
| `s21_db_min`, `typ`/−40 °C/1.62 V | 11.845528240 | 11.845578505 | 11.845596776 (KLU, reltol 1e-8) | −6.85e-5 | −1.83e-5 |
| `s21_db_min`, `bcs`/−40 °C/1.62 V | 12.145392349 | 12.145476799 | 12.145478878 (KLU, reltol 1e-8; 1e-6 and 1e-7 within 3e-9 dB) | −8.65e-5 | −2.08e-6 |
| `nf290_db_3pt_worst`, `fs`/−40 °C/1.80 V | 2.149264448 | 2.149254460 | 2.149254037 (SPARSE, reltol 1e-8; 1e-7 within 5.5e-10 dB) | +1.04e-5 | +4.23e-7 |

What it shows: each difference is the distance between two Newton stopping
points of one DC operating point at ngspice's default reltol 1e-3, and which
one a run lands on depends on the solver's path, not on the deck, the engine
or the models.

- At `typ` the reference deck reaches its S-parameters after an explicit `op`.
  With that sequence, or with source stepping alone, the campaign deck gives
  the reference's value too (11.845528240 both ways); the fleet's path (a
  source-stepping homotopy from scratch) gives 11.845578505.
- At `fs` source stepping alone gives the reference's NF (2.149264448); the
  fleet's dynamic-gmin path gives 2.149254460, 4.2e-7 dB from V.
- At `bcs` neither other path lands on the reference value, and the tight
  solve is what places it: 8.7e-5 dB from V, against 2.1e-6 dB for the replay.

Two limits are recorded with it. Where a tight solve falls back to ngspice's
pseudo-transient operating point (7 of the 35 decks) or fails (2), it is kept
and never read as converged: in the reference deck's pseudo-transient runs the
compared value moved by up to 3.0e-3 dB (S21) while the deck's own printed DC
operating point moved by at most 4.7e-4 relative. And the reference deck has
no converged noise solve at `fs` (it falls to the pseudo-transient op, and
ngspice-47 cannot run the noise analysis under KLU): V there is the campaign
deck's, read as the reference deck's because at matched default-tolerance
paths the two decks' values agree to within 1e-12 dB.

Nothing is relaxed by this. The three values stay UNRESOLVED in the record
under the ruled comparison, no RF tolerance was changed, and the tool's
verdict rule is stated in its module docstring and pinned by
`tests/test_rf_followup.py`.

## Base-resistance bracket (issue #693)

**Status: tooling, a live negative control, a passing live gate, three
partial hot collections and a whole-set submission in flight; the fleet record
is not yet collected.**
[#693](https://github.com/2AMLogic/sg13g2-lna/issues/693) asks for
the bench-only proxy [DR-0005](../../spec/decision-records/0005-80-unit-emitter-array-not-adopted.md)
names for its next lever: scale the `npn13G2` base-resistance parameters on
the two RF devices and read how much hot-cell noise figure each step buys.
Everything needed to collect and reduce that record is here and tested
offline. On the fleet the three-request gate passed on 2026-12-25, 22 of
the 72 hot requests are in hand from the committed core `s_ctrl_a8`
(2026-12-25) and 19 from the array `s_fixi_a80` (2026-12-26: its whole
ideal-basis ladder; see "Fleet run" below), and on 2026-12-29 the whole 72-request
`hot` set was submitted from a batch-submit worker through
[#720](https://github.com/2AMLogic/sg13g2-lna/issues/720): two submissions
stopped early hold 10 more reports of the committed core, and the third, with a
day-long capacity wait, is in flight. The reports in hand show the wrapper and its
readback working on the fleet runner and both scale-1.0 controls holding.
On the array with ideal passives, taking 99 % of the RF pair's base
resistance away leaves the worst hot cell 0.2413191 dB above the 1.5 dB row
and no step passes all 15 hot cells. The `lc_em` ladder, the committed core
in the 2026-12-26 record and the cold cells are unrun, `records/` holds no
rb record, and no complete-campaign claim may be drawn from any of these
collections' reductions.

**What it is.** A bound on a lever. It is not evidence about any layout (no
emitter layout is drawn, extracted or modelled), it applies to the pre-match
core (`sim/pre-match-dut/lna.pre27.spice`), not to the matched DUT, and it
adopts nothing: `design/`, every RATIFIED row and every earlier record are
unchanged. `records/` gains a record only when the reducer exits 0.

| File | Role |
|---|---|
| `core_envelope_campaign.py` | Sets `rb-gate`, `rb-hot`, `rb-cold`, `rb-negative`; `verify-gate` checks the readback; `check-rb-negative` judges the negative-control decks. Offline. |
| `reduce_rb_bracket.py` | Reducer: the #58 reader's report validation plus the loaded-value readback, the ladders, the two scale-1.0 controls. Offline. |
| `run_rb_bracket.sh` | Fleet runner: `gate`, `hot`, `cold`, `reduce`, `publish`, and `negative` (two single-cell decks on the local backend). Batch only otherwise; stop on error; append-only. Not run by CI. |
| `tests/test_rb_bracket.py` | Offline tests on invented, synthetic-labelled reports. |

### The mechanism

**The scaled parameters are named from the pinned card**, not from DR-0005.
`sg13g2_hbt_mod.lib` (IHP-Open-PDK v0.3.0), `.subckt npn13G2`, carries

```
rbx = '6.93E+00*(4/Nx)**0.95*vbic_rbx'    extrinsic base resistance
rbi = '2.20E+01*(4/Nx)**0.95*vbic_rbx'    intrinsic base resistance
rbp = '5.5*(4/Nx)'                        parasitic transistor; not corner-scaled
```

There is no `rbm` on that card (the name appears on the `pnpMPA` card), so
DR-0005's "`rbm`/`rbi`" is corrected here to `rbx`/`rbi`. DR-0005 is
append-only and is not edited. The manifest of every `rb-*` set records the
card lines, the coefficients and each corner section's `vbic_rbx` (`hbt_typ`
1.0, `hbt_bcs` 0.88, `hbt_wcs` 1.12).

**"RF devices only" needs a per-device mechanism.** `vbic_rbx` is a global
`.param` set by each `cornerHBT.lib` section, so it reaches every `npn13G2`,
the bias core's `XQb`, `XQa`, `XQ3`, `XQc` included, and the `.model` sits
inside the PDK subckt. The bench therefore wraps the RF pair:

```
.subckt npn13g2_rbmult c b e bn
.param Nx=1 m=1 rbmult=1 vbic_rbx_corner=1
.param vbic_rbx='rbmult*vbic_rbx_corner'
Xq c b e bn npn13G2 Nx=Nx m=m
.ends npn13g2_rbmult
.param rb_scale=<step>
...
XQ1 casc b1 e1 vss npn13g2_rbmult Nx=8 m=1 rbmult=rb_scale vbic_rbx_corner=vbic_rbx
```

The wrapper instantiates the PDK subckt **unedited** (no PDK file is touched
and no card line is copied) inside a scope where `vbic_rbx` is
`rbmult * vbic_rbx_corner`. `vbic_rbx_corner` is bound on the device line, in
the DUT scope, to the corner section's global, so the scale **multiplies the
corner value and never replaces it**: at `hbt_wcs` the loaded `rbx` of `XQ1`
is 4.01766 Ω at step 1.0 and 2.00883 Ω at 0.5. A wrapper at `rbmult = 1` is
the PDK device, which is what the two scale-1.0 controls check. Two things
were measured while building it (ngspice-47, single-cell local probes):

- an instance-line parameter the subckt does not declare (`Nx=8
  vbic_rbx=0.5` on `npn13G2`) does **not** shadow the card's global: the
  loaded `rbx` stays 4.01766 Ω;
- ngspice does **not** propagate `m` through a nested subckt: the wrapper
  passes it explicitly (`m=m`), and without that the array's `I_C1` is one
  eighth of the committed value.

### Steps, cells and bases

- **Steps**: `rbx` and `rbi` of `XQ1`/`XQ2` at `rb100` = 1.0, `rb50` = 0.5,
  `rb25` = 0.25, `rb10` = 0.1, `rb05` = 0.05, `rb01` = 0.01 of the card
  value. 1.0 is the card as committed; `rb01` is the near-zero limit.
- **Sizings**: `s_ctrl_a8` (the committed core) and `s_fixi_a80` (the 80-unit
  array of #58), each with the RF pair through the wrapper.
- **Bases**: `ideal`, and `lc_em` (the EM-extracted 5-turn `Lc`, ideal `Le`).
- **Cells**: `rb-hot` is the 15 cells at 125 °C (5 labels × 3 supplies). The
  other 30 (`rb-cold`, −40 °C and 27 °C) are generated only for the steps
  that pass at some hot cell (`cold <record-id> <steps>`).
- **Analyses**: `op` (operating point and the readback), `sp_band` (NFmin,
  S-parameters), `noise` (NF at T0 = 290 K). Broadband stability is not
  swept: the bracket asks about NF only, and says so.

### The readback is the guard

ngspice only warns on a model or `.param` name it does not know and carries
on, so neither the exit status nor a plausible NF can tell a scale that did
not load from one that bought nothing. Every `op` request therefore reads the
**loaded** model parameters back as measurements, `@<instance
path>:npn13g2_nx_vbic[<param>]`:

- `rbx`, `rbi`, `rbp` of `XQ1` and `XQ2` (`xa.xq1.xq`, `xa.xq2.xq`);
- `rbx`, `rbi` of `XQb`, `XQa`, `XQ3`, `XQc` (direct PDK instances).

The reducer and `verify-gate` compare each with the card's value at that
`Nx`, corner section and step (`rb_expected_devices`), to 1e-6 relative. A
mismatch, or a missing readback, is an issue: the case is INCOMPLETE and no
pass claim is printed for it. `rbp` is read to show it is untouched. The
operating point (`ic1`, `ic2`, `ib1`, `ib2`, `vce1`, `vce2`, `vbe1`, `vbe2`,
`vb2`, `idd`, `pdc_mw`) is reported at every step with its change against
scale 1.0, so an NF change that comes from a bias shift is visible beside the
NF change itself.

### Controls and the comparison rules

- **`s_ctrl_a8` at scale 1.0** against
  `sim/lna-characterization/records/20260926-122301-088c734-summary.csv`,
  judged by the #58 reducer's `control_replay_ruled`, unchanged: stored
  precision plus the 5e-4 DC op band that the operator ratified on 2026-12-10
  for that replay.
- **`s_fixi_a80` at scale 1.0** against the hot cells of record
  `20261210-061700-7ce43348-cells.csv` (`grid__s_fixi_a80__ideal`) on
  `s21_db_min`, `s11_db_worst`, `nf290_db_worst`, `nfmin290_db_worst`,
  `pdc_mw` and `ic1`. That band was **not** ratified for this case and is not
  applied to it: a value is `within_tolerance` (1e-6 relative),
  `agrees_at_stored_precision` (it equals the record's stored text at the
  record's own 8 significant digits) or a `difference`, every difference is
  reported by name (an op difference is marked with whether it would fall
  inside the magnitude of the band, as information only), and the comparison
  holds only when there is no difference.

No tolerance is widened. The reducer exits 3 when either control does not
hold, and the runner then publishes nothing.

### Negative control (live, 2026-12-24)

`corners/rbneg-20261224-115907-62f97258/`: two decks that ask for scale 0.5 on
`XQ1`/`XQ2` and each carry one deliberate fault, run on ONE cell
(`typ`/27 °C/1.80 V) with `klt sim --backend local` on the dispatch worker
that built them (client `klt 0.10.11.dev1111`, ngspice-47).
`negative-verdict.json` is
`check-rb-negative`'s output; both decks are rejected by the loaded values:

| deck | fault | what the simulator did | why it is rejected |
|---|---|---|---|
| `neg_misspell` | the wrapper scales `vbic_rbm`, the name DR-0005 uses | ran to a **passing** corner; `rbx_q1`/`rbx_q2` loaded 2.90195201 Ω, `rbi` 9.21254607 Ω: the card's unscaled values at `Nx=10` | expected 1.450976 Ω / 4.606273 Ω at scale 0.5 |
| `neg_leak` | `XQb` of the bias core also goes through the wrapper | ran to a passing corner; `XQ1`/`XQ2` loaded correctly | `rbx_qb` loaded 1.79359648 Ω, `rbi_qb` 5.69395708 Ω: the card's 3.587193 Ω / 11.387914 Ω halved |

The first row is the failure the issue names: a misspelled parameter leaves
the run green and the NF unchanged, and only the loaded values show it. A
deck whose loaded values are all correct is not accepted as a negative
control (`check-rb-negative` exits 2), so the check cannot pass vacuously.
These are local single-cell probes of the mechanism, labelled as such in the
report (`environment.remote` absent); they are not corner evidence and the
record reducer would refuse them.

### Commands

```bash
python3 -I -m unittest discover -s sim/lna-core-envelope/tests -p "test_rb_bracket.py" -v

# Negative control: two single-cell decks, local backend (the one sanctioned local run).
export PDK_ROOT=/path/to/pdk
sim/lna-core-envelope/run_rb_bracket.sh negative

# Fleet run: batch backend only, with the fleet image's klt first on PATH (see "Fleet run" below).
export KLT_SIM_BACKEND=batch PDK_ROOT=/path/to/pdk
sim/lna-core-envelope/run_rb_bracket.sh gate                  # -> corners/<rbgate-id>/gate-verdict.json
RB_GATE_VERDICT=sim/lna-core-envelope/corners/<rbgate-id>/gate-verdict.json \
    sim/lna-core-envelope/run_rb_bracket.sh hot               # 72 requests of 15 cells; reduces under corners/<id>/reduction
RB_GATE_VERDICT=... sim/lna-core-envelope/run_rb_bracket.sh cold <id> rb100   # only the steps that pass at some hot cell
sim/lna-core-envelope/run_rb_bracket.sh publish <id>          # copies to records/ when complete and both controls hold
```

`hot` submits the set as one `klt sim --batch-set` with at most
`RB_MAX_IN_FLIGHT` requests in flight (default 4), each waiting up to
`RB_CAPACITY_WAIT_S` for fleet capacity (default 600). With
`RB_CAPACITY_RETRIES=<N>` a member the fleet still refuses is re-submitted up
to N more times with doubling backoff (`--capacity-retries`; off by default).
A submit that still fails stops the run (exit 4) and nothing is published;
there is no local fallback for the grid. The record is `<id>-cells.csv` (one
row per case and cell, with the loaded values and the deltas against scale
1.0), `<id>-readback.csv`, `<id>-summary.json` and `<id>-summary.md`, whose
ladders state the base-resistance reduction needed to pass all 15 hot cells
per sizing and basis, or that no swept step passes.

**After a refused run, cancel what it left on the fleet.** A member that ends
`not_launched` has a job the fleet still lists as `pending`, and nobody
launches it: each id is in `corners/<id>/batch-set.stderr.log`, and
`klt sim --cancel <job-id>` removes it. With `RB_CAPACITY_RETRIES` there is
one such job per member **per pass**: the fleet's provisioner does not support
cancel-queued (klayout-tools#10053), so the client cannot withdraw the
earlier pass itself and only reports the last id.

### Fleet run: one gate cell, no record

Three `gate` submissions were made on 2026-12-24. All were refused for fleet
capacity (`batch_no_capacity`: launch reservations held the shared vCPU
budget, `BATCH_MAX_VCPU=224`, while no instance was running), and none
produced a `gate-verdict.json`.

| submission (UTC) | record id under `corners/` | launched | kept |
|---|---|---|---|
| 11:12 to 11:40 | none (nine jobs, all cancelled) | 0 | no: no report came back |
| 14:00:08 | `rbgate-20261224-140008-92ee0374` | 1 of 3 | yes |
| 14:21:10, `RB_CAPACITY_RETRIES=1` | none kept | 0 of 3 in two passes | no: no report came back |

`klt sim --list-jobs`, read on the dispatch worker around the second and
third submissions:

| time (UTC) | vCPU in use | vCPU held by launch reservations | reservations | oldest |
|---|---|---|---|---|
| 13:58 | 0 | 256 | 8 | 31 h 38 min |
| 14:11 | 0 | 256 | 8 | 31 h 51 min |
| 14:45 | 0 | 416 | 13 | 32 h 25 min |
| 14:47 | 0 | 512 | 16 | 32 h 27 min |

**The one fleet cell** (`corners/rbgate-20261224-140008-92ee0374/`,
`rb__s_fixi_a80__ideal__rb50__op`): the wrapped 80-unit array at step 0.5,
ideal passives, `typ`/27 °C/1.80 V, job `klt-sim-b4b68dd3ac4b` on an
`m6i.4xlarge` Spot instance, runner `klt 0.10.0` and ngspice-47 in the fleet
image, PDK stamp `store:0.3.0`, 12 s, status `pass`, no ngspice warning. It
is the gate's plumbing probe, submitted from a dispatch worker's client
(`klt 0.10.11.dev1159+gdfacaa51dee3`), and the loaded values it read back are
what the card gives at scale 0.5:

| device | `Nx` | loaded `rbx` (Ω) | loaded `rbi` (Ω) | loaded `rbp` (Ω) | card at this step |
|---|---|---|---|---|---|
| `XQ1`, `XQ2` (RF pair, scaled) | 10 | 1.45097601 | 4.60627303 | 2.2 | 1.450976 / 4.606273 / 2.2 |
| `XQb` (bias core) | 8 | 3.58719296 | 11.3879142 | not read | 3.587193 / 11.387914, unscaled |
| `XQa`, `XQ3`, `XQc` (bias core) | 1 | 25.8636745 | 82.1069033 | not read | 25.8636745 / 82.1069033, unscaled |

That is one cell of one request, not a corner, and it carries no noise
figure. The two other members of that submission (`noise`, `sp_band`) were
accepted but not launched within their 600 s wait; their never-launched jobs
were cancelled, and the directory has no `gate-verdict.json`. It is kept
because a report came back; `collection.log` in it says the same. The third
submission returned nothing and is not kept.

Until the fleet has capacity there is no bracket record, and this directory
makes no statement about how much noise figure base resistance costs.

**The submitting client has to be the fleet image's `klt`.** `verify-gate`
accepts a gate only when each report's runner `klt` equals the client that
submitted it. The fleet image of 2026-12-24 carries `klt 0.10.0`, and the one
fleet cell above was read by `verify-gate` as
`runner klt 0.10.0 != client klt klt 0.10.11.dev1159+gdfacaa51dee3`: a
dispatch worker's host `klt` is a later development build, so a gate
submitted with it cannot pass at any fleet capacity. The client is taken
from `PATH`, so put a release 0.10.0 first, as a throwaway `uvx` wrapper (the
way `.github/scripts/run-local-checks.sh` resolves a pinned release), and
keep the worker's tool untouched:

```bash
mkdir -p /tmp/klt-0.10.0
printf '#!/usr/bin/env bash\nexec uvx --from "klayout-tools==0.10.0" klt "$@"\n' > /tmp/klt-0.10.0/klt
chmod +x /tmp/klt-0.10.0/klt
export PATH=/tmp/klt-0.10.0:$PATH KLT_SIM_BACKEND=batch PDK_ROOT=/path/to/pdk
klt --version                                                   # klt 0.10.0
sim/lna-core-envelope/run_rb_bracket.sh gate                    # -> corners/<rbgate-id>/gate-verdict.json
```

Under that client the three gate requests of
`rbgate-20261224-140008-92ee0374` pass `klt sim --backend batch --dry-run`
(`status: valid`, one unit each; checked 2026-12-24, nothing submitted), and
`check-client` accepts its version. Then `hot`, `cold <id> <steps>` for the
steps that pass at some hot cell, and `publish <id>`, as in "Commands"
above.

### Fleet run, 2026-12-25: the gate passed; the hot collection stopped at 22 of 72

Both ran from a dispatch worker with the release client above (`klt
0.10.0`), `main` at `574b12a2`, installed PDK `.fetched-version` 0.3.0.
Nothing was run locally.

**The gate passed** (`corners/rbgate-20261225-060314-574b12a2/`, 06:03 UTC):
all three requests launched and returned `done` on `m6i.4xlarge` Spot
instances, runner `klt 0.10.0` (`op` `klt-sim-55c65cf1cc3e`, `noise`
`klt-sim-199debe06af4`, `sp_band` `klt-sim-3d671761442d`), and `verify-gate`
wrote `pass: true`, `provenance: live`, no problem, for client `klt 0.10.0`.
It judges plumbing and the readback on one nominal cell (`rbx`/`rbi` of
`XQ1`/`XQ2` 1.45097601 Ω / 4.60627303 Ω, `XQb` 3.58719296 Ω /
11.3879142 Ω), as the 2026-12-24 cell did. `authorizes_campaign` accepts
this verdict for a `klt 0.10.0` client.

**The hot collection was interrupted**
(`corners/rb-20261225-061113-574b12a2/`, 06:11 to 06:35 UTC: one
`klt sim --batch-set` of the 72 requests, `RB_MAX_IN_FLIGHT=8`,
`RB_CAPACITY_RETRIES=2`). Per the set's `batch-set-envelope.json`,
`batch-set.stderr.log` and `collection.log`:

| members | count | what happened |
|---|---:|---|
| report in hand | 22 | 18 collected by the batch-set before 06:35 UTC; 4 more ran to `done` on the fleet after the client stopped and were collected at 18:55 UTC with `--attach` (nothing relaunched). All on the fleet runner: 12 `c7i.4xlarge`, 10 `m6i.4xlarge`, `klt 0.10.0` |
| accepted, never launched | 3 | still missing: `s_ctrl_a8__lc_em` `rb01__sp_band`, `rb05__noise`, `rb100__noise` |
| not carried through | 47 | the client's temporary directory, the Builder step's per-session `/tmp/loom-nt/<id>`, no longer existed while the batch-set was still running (`mktemp` and `FileNotFoundError` under that path); the step's lease record says it ended rate-limited. 46 failed in the client before any submission; `s_ctrl_a8__lc_em__rb100__op` got a job record and no launch attempt |

The batch-set exited 4 and the runner stopped there. No record was reduced
or published, and the directory is kept because reports came back. Its 12
never-launched jobs (one or two per `not_launched` member across the
capacity-retry passes, plus the one job record above) were cancelled at
18:39 to 19:02 UTC.
`reduction/` is `run_rb_bracket.sh reduce` on the 22 reports: 50
`missing_report` issues, `complete: false`, so **no complete-campaign claim
may be drawn from it**. The reduction of the first 18 is under
`superseded/`. What the 22 reports do establish:

- **The readback holds on the fleet across whole steps.** All 15 hot cells
  of each of the six `s_ctrl_a8__ideal` steps and of `s_ctrl_a8__lc_em` at
  `rb01` and `rb05` read back the card's `rbx`/`rbi` at that `Nx`, corner
  section and step to 1e-6 (`-readback.csv`, `readback_ok` on every row).
  At `hbt_wcs` the RF pair loads 4.0176561 Ω / 12.754464 Ω at `rb100` and
  0.040176561 Ω / 0.12754464 Ω at `rb01`; `rbp` stays 2.75 Ω; `XQb` keeps
  4.0176561 Ω / 12.754464 Ω and `XQa`, `XQ3`, `XQc` keep 28.967316 Ω /
  91.959732 Ω at every step.
- **The `s_ctrl_a8` scale-1.0 control holds** under the #58 ruled rule,
  unchanged: 15 cells, within_tolerance 22, agrees_at_stored_precision 59,
  op_convergence_band 9, unresolved 0, drift 0, worst op-band difference
  3.734e-04. A wrapper at `rbmult = 1` is the committed core on the fleet.
- **One complete ladder, out of four.** `s_ctrl_a8`, ideal basis, every
  step on all 15 hot cells (`rb-hot`: 125 °C, 5 labels x 3 supplies; NF at
  T0 = 290 K; pre-match core; worst value over the band and the cells):

| step | `rbx`, `rbi` scale | NF290 hot range (dB) | NF290 vs `rb100` (dB) | `I_C1` vs `rb100` | hot cells under 1.5 dB |
|---|---|---|---|---|---:|
| `rb100` | 1.0 | 3.0432848 to 3.7758627 | 0 | 0 | 0 of 15 |
| `rb50` | 0.5 | 2.5677339 to 3.2469714 | -0.53007546 to -0.47479337 | +0.058 % to +0.197 % | 0 of 15 |
| `rb25` | 0.25 | 2.3090938 to 2.9570195 | -0.8207143 to -0.73299296 | +0.087 % to +0.295 % | 0 of 15 |
| `rb10` | 0.1 | 2.1462374 to 2.7735382 | -1.0046335 to -0.89555643 | +0.104 % to +0.354 % | 0 of 15 |
| `rb05` | 0.05 | 2.0905891 to 2.7106583 | -1.0676726 to -0.95111439 | +0.110 % to +0.372 % | 0 of 15 |
| `rb01` | 0.01 | 2.0455397 to 2.6597067 | -1.11875 to -0.9960743 | +0.115 % to +0.389 % | 0 of 15 |

  On the committed core with ideal passives, the base resistance of the RF
  pair costs 1.0 to 1.1 dB of NF at 290 K at the hot cells, `I_C1` moves by
  under 0.4 %, and no swept step brings any hot cell under 1.5 dB: the
  worst one (`wcs`/125 °C/1.62 V) goes from 3.7758627 dB to 2.6597067 dB,
  a gap of 1.1597067 dB at the near-zero limit. That is one sizing on one
  basis. `s_ctrl_a8` on `lc_em` has `op` at `rb01` and `rb05`, `noise` at
  `rb01` and `sp_band` at `rb05`, so no complete step; `s_fixi_a80` has
  nothing, on either basis; its control and the cold cells are unrun. The
  bracket was filed for the array (record `20261210-061700-7ce43348` misses
  by 0.133 to 0.412 dB), and this does not answer it.

**The fleet then stopped admitting launches.** A single-unit probe of the
gate's `op` request at 18:43 UTC (`--wait-for-capacity 300`, client `klt
0.10.0`) was refused `batch_no_capacity` after one launch attempt: `0 vCPU
already running + 768 vCPU in flight (launches admitted but not yet in the
inventory, 2am#9936) + 32 vCPU of it under 1 durable request(s) of
finished job(s) ... + 1152 vCPU held by 36 other waiting launch(es), not
counted here (2am#10172) + 1 instance(s) of up to 32 vCPU exceeds
BATCH_MAX_VCPU=224`. `klt sim --list-jobs` read 0 instances with 2272,
1216 and 1632 vCPU held by 71, 38 and 51 launch reservations at 18:33,
18:38 and 18:46 UTC, the oldest 16 h 40 min old. The probe's job was
cancelled. This is [2AMLogic/2am#10289](https://github.com/2AMLogic/2am/issues/10289)
(open): no launch has been admitted reliably since about 08:01 UTC, and
the 72-request hot set was not submitted into it, because every waiting
launch is a hold the next one counts.

**To finish**, once launches are admitted again: read the runner's `klt`
from a gate or a probe first, and rerun the gate if it has moved from
0.10.0 (the verdict above authorizes `hot` for a `klt 0.10.0` client only;
the reducer reads runner against client). Then `hot`, `cold <id> <steps>`
for the steps that pass at some hot cell, and `publish <id>`, as in
"Commands" above. `hot` refuses an existing record id and the runner has no
resume, so the hot set is submitted whole under a new record id; this
directory is evidence, not a record.

### Fleet run, 2026-12-26: the array's ideal-basis ladder; 19 of the 72 hot requests in hand

Ran from a dispatch worker with the release client above (`klt 0.10.0`),
`main` at `48b28747`, installed PDK `.fetched-version` 0.3.0. Nothing was run
locally. The gate was not rerun: a one-cell probe of the gate's `op` request
with the host's `klt 0.10.13.dev142+g6772c82548e1` (job `klt-sim-a7c64a386c92`,
admitted between 12:28 and 12:33 UTC on an `m6i.4xlarge`, 32 s on the
instance) reports `runner_klt_version 0.10.0` and `runner_compatibility:
match`, so the verdict of 2026-12-25 still authorizes `hot` for a `klt 0.10.0`
client, and every report below carries runner `0.10.0`.

**The hot set was not submitted as one batch-set**
(`corners/rb-20261226-120500-48b28747/`, 12:00 to 13:53 UTC). Two
properties of the batch-set client matter on a fleet that refuses most
launches: once an abandoned member still holds a `pending` job, every
unstarted member is finished `not_launched` instead of being submitted
(klayout-tools#5849; the 00:25 UTC attempt of 2026-12-26 ended that way after
8 of 72), and the set has no resume. `collect-driver-v2.sh`, kept in that
directory, therefore repeats the runner's `hot` steps unchanged (same
preconditions and gate check, `gen --set rb-hot`, `verify-snapshot`,
`client-version`, `collection.log`) and changes only how the requests reach
the fleet:

- the array `s_fixi_a80` goes first, on ideal passives, with steps `rb100`
  (scale 1.0) and `rb01` (the near-zero limit) first: it is the sizing the
  bracket was filed for, and the runner's glob order puts all 36 `s_ctrl_a8`
  members ahead of it;
- each member is one `klt sim --submit-only --wait-for-capacity 600` and
  then `--attach` on the same job, so no client has to outlive a Builder
  step, and a job that ran to `done` after the client stopped is collected,
  never relaunched;
- two lanes draw from one queue, because a record's own launch evaluations
  count against each other (six at once were refused with "192 vCPU held by
  6 other launch(es) with unconfirmed admission", their own included);
- the request -> job id mapping was written to `ledger/<stem>` as each job
  was accepted.

The retained submit and cancel receipts and the collection log use
`<bucket>` for the batch storage bucket. They were redacted in review, after
the run.

**The script is retired and refuses to run.** It is kept as first committed
with the reports, below a guard. Review found that rerunning it is not safe:
an ambiguous submit can cancel a running job or launch a second one, a ledger
entry is trusted without its report, and it does not redact receipts.

It is evidence, not tooling: the runner and reducer are unchanged, and the
reducer judges these reports exactly as it judges a batch-set's.

| members | count | what happened |
|---|---:|---|
| report in hand | 19 | 17 of the 18 `s_fixi_a80` requests on the ideal basis (every step; `rb05` lacks `sp_band`) and 2 of its 18 on the `lc_em` basis (`rb100` `op` and `noise`); all on `m6i.4xlarge` Spot instances, runner `klt 0.10.0`, 15 of 15 cells `pass` each (jobs in `ledger/` and `collection.log`) |
| accepted, never launched, then cancelled | 1 | `s_fixi_a80` ideal `rb05` `sp_band`: the submit the stop interrupted (`collection.log`); jobs of refused attempts were cancelled too (`*.cancel.*.json`) |
| never submitted | 52 | the lanes had not reached them when the step ended |

**The fleet admitted a trickle, then a stream.** `klt sim --list-jobs` on the
dispatch worker, against `BATCH_MAX_VCPU=224`:

| time (UTC) | instances | vCPU in use | vCPU reserved | reservations | oldest reservation |
|---|---:|---:|---:|---:|---|
| 11:49 | 6 | 96 | 192 | 6 | 33 h 43 min |
| 12:10 | 4 | 64 | 320 | 10 | 2026-12-25 02:06 |
| 13:06 | 3 | 48 | 224 | 7 | not read |
| 13:44 | 3 | 48 | 192 | 6 | 2026-12-25 02:06 (35 h 38 min) |

A launch needs its 32 vCPU to fit under what is left, and the last refusal
of each 600 s budget read the same way (12:47 UTC, six launch attempts): `64
vCPU already running + 160 vCPU in flight (launches admitted but not yet in
the inventory, 2am#9936) + 64 vCPU of it under 2 durable request(s) of
finished job(s) ... + 1 instance(s) of up to 32 vCPU exceeds
BATCH_MAX_VCPU=224, and only 0 type(s) fit the -32 vCPU left (floor 2)`. The
listings between 11:13 and 13:44 UTC show at least 21 launches of other sweeps fleet-wide (a listing shows only the instances still running), at most one every six minutes before 13:05. This record got four launches between
12:00 and 13:07 UTC (the first of them lost; see below) and sixteen between
13:07 and 13:53 UTC. The armed `request-` holds of ended jobs that keep the budget
over-committed are
tracked as [2AMLogic/2am#10366](https://github.com/2AMLogic/2am/issues/10366)
(open, `loom:operator`).

**Two driver faults of this step, both in `collection.log`.** A first driver
(not kept) ran six submit lanes at once from 12:00 to 12:25 UTC; its one
admitted launch (12:25:14 UTC, `rb100` `op`) was lost when it read the
still-empty stdout file of that job's running `--attach` as a report and
cancelled the job. `collect-driver-v2.sh`'s first run (12:35 to 12:53 UTC)
stopped one lane on a comparison of the report's `0.10.0` with `klt
--version`'s text `klt 0.10.0`; nothing was cancelled for it. Neither is a
fleet or runner finding.

`reduction/` is `run_rb_bracket.sh reduce` on the 19 reports:
53 `missing_report` issues, `complete: false`, so **no
complete-campaign claim may be drawn from it**. What the reports do
establish:

- **The readback holds for the array.** At `rb100` the RF pair loads the
  card's `Nx = 10` values, 2.90195201 Ω / 9.21254607 Ω at `hbt_typ` and
  3.25018625 Ω / 10.3180516 Ω at `hbt_wcs`, and at `rb01` one hundredth of
  them, 0.0290195201 Ω / 0.0921254607 Ω and 0.0325018625 Ω / 0.103180516 Ω;
  `rbp` stays 2.2 Ω, and `XQb` keeps 3.58719296 Ω / 11.3879142 Ω (`typ`) and
  4.01765612 Ω / 12.7544639 Ω (`wcs`) at both steps, on 15 of 15 hot cells
  (`-readback.csv`: `readback_ok` on all 105 rows of the seven cases whose `op` report is in hand).
- **The `s_fixi_a80` scale-1.0 control holds** against record
  `20261210-061700-7ce43348` under the stated rule (no band): 15 cells x 6
  columns, within_tolerance 90, no difference. A wrapper at `rbmult = 1` is
  the committed array on the fleet.
- **The array's ideal-basis ladder** (hot cells, 125 °C, NF at T0 = 290 K,
  pre-match core, worst value over the band and the cells):

| step | `rbx`, `rbi` scale | NF290 hot range (dB) | NF290 vs `rb100` (dB) | hot cells under 1.5 dB | worst hot gap NF290 / NFmin@290 (dB) | `I_C1` vs `rb100` |
|---|---|---|---|---:|---:|---|
| `rb100` | 1.0 | 1.6331601 to 1.9115515 | 0.0000000 to 0.0000000 | 0 of 15 | 0.4115515 / 0.3702093 | +0.000 % to +0.000 % |
| `rb50` | 0.5 | 1.5635217 to 1.8263780 | -0.0853261 to -0.0694604 | 0 of 15 | 0.3263780 / 0.2800903 | +0.006 % to +0.018 % |
| `rb25` | 0.25 | 1.5282860 to 1.7831799 | -0.1286048 to -0.1046044 | 0 of 15 | 0.2831799 / 0.2330383 | +0.009 % to +0.027 % |
| `rb10` | 0.1 | 1.5070088 to 1.7570607 | -0.1547736 to -0.1258247 | 0 of 15 | 0.2570607 / 0.2041021 | +0.011 % to +0.032 % |
| `rb05` | 0.05 | 1.4998935 to 1.7483206 | -0.1635304 to -0.1329223 | 1 of 15 by NF290 (bcs/1.98 V) | 0.2483206 / not collected | +0.012 % to +0.034 % |
| `rb01` | 0.01 | 1.4941930 to 1.7413191 | -0.1705483 to -0.1386077 | 1 of 15 | 0.2413191 / 0.1864744 | +0.012 % to +0.036 % |

  At `rb05`, the missing `sp_band` report leaves all 15 cells incomplete
  for the reducer's `nf_pass` count.

  On the array with ideal passives the base resistance of the RF pair costs
  0.139 to 0.171 dB of NF at 290 K at the hot cells (`rb01` against `rb100`), and
  taking 99 % of it away leaves the worst hot cell 0.2413191 dB above the
  1.5 dB row: only 1 of 15 hot cells (bcs/1.98 V, 1.4941930 dB) is under it at the near-zero limit, and the worst one (`wcs/1.62 V`) goes from 1.9115515 dB to 1.7413191 dB. `I_C1` moves by under 0.036 % across the ladder,
  so none of this is a bias shift. That is the sizing the bracket was filed
  for, on one of its two bases. On the `lc_em` basis the array has `rb100` `op` and `noise` only; the committed core in this record and the cold cells are unrun.

**To finish:** once the fleet admits launches again, run
`run_rb_bracket.sh hot` whole under a new record id (this submits all 72 hot
requests, including the 19 in hand here); then `cold <id> <steps>` for the
steps that pass at some hot cell, and `publish <id>`. The batch-set has no
resume and can end `not_launched` on a fleet that refuses launches
(klayout-tools#5849, above). Read the runner's `klt` from the first report
before letting a long collection run.

### Fleet run, 2026-12-29: placed on a batch-submit worker (#720); two submissions stopped early, the third in flight with a day-long capacity wait

Ran from `loom-crew-11` (a host-native `opencode` Builder, the placement
[#720](https://github.com/2AMLogic/sg13g2-lna/issues/720) asked for; the
Codex session of 2026-12-26 could not reach the `batch-runner-submit`
profile) with the release client above (`klt 0.10.0`), `main` at `22d9a155`,
installed PDK `.fetched-version` 0.3.0. Nothing was run locally. The gate was
not rerun: `check-client` and `check-gate-verdict` accept the verdict of
2026-12-25 for this client, and every report below carries runner `0.10.0`
(`runner_compatibility: match`).

**The read-only fleet check** (`klt sim --list-jobs --format json` at 08:01 UTC
through the `batch-runner-submit` profile, exit 0): 21 instances against a cap
of 64, 336 of a **1024** vCPU budget in use. The budget is 1024 vCPU today
against the 224 of 2026-12-25 and 2026-12-26. The `0.10.0` client's listing
does not render launch reservations; the host's `klt 0.10.15.dev961` does, and
read at 09:21 UTC it showed the hold pattern of 2026-12-25 again, at the larger
budget: 23 instances, 368 vCPU in use, **1696 vCPU held by 53 launch
reservations** (43 waiting launches, the oldest from 01:20 UTC), headroom
−1040 vCPU. The eight jobs of run 2 waiting at that moment were among the 43.
This is [2AMLogic/2am#10366](https://github.com/2AMLogic/2am/issues/10366)
(open, `loom:operator`); nothing here depends on a fix for it.

**Launch latency, not capacity, is what the set meets now.** The four jobs
that ran in run 1 were admitted 11 to 16 minutes after their 08:05 UTC
submission and ran 11 to 13 s each on `c6i.4xlarge` / `c7i.4xlarge`; the other
four of the first eight were still `pending` 35 minutes in. All three runs went
through one `klt sim --batch-set` of the 72 requests under a user systemd unit
(`systemd-run --user`, lingering on, `TMPDIR` outside the Builder step), so the
client does not die with the step that started it.

**Run 1** (`corners/rb-20261229-080459-22d9a155/`, 08:05 to 08:25 UTC,
`RB_MAX_IN_FLIGHT=8`, `RB_CAPACITY_WAIT_S=600`, `RB_CAPACITY_RETRIES=1`):

| members | count | what happened |
|---|---:|---|
| report in hand | 4 | `s_ctrl_a8` / ideal basis: `rb100__op`, `rb01__op`, `rb01__noise`, `rb05__sp_band`; all `done` on `c7i.4xlarge` (3) and `c6i.4xlarge` (1), runner `klt 0.10.0`, 15 of 15 cells `pass` each (jobs `klt-sim-9d70e0cb2225`, `klt-sim-f48cf3602174`, `klt-sim-466d74b9f60b`, `klt-sim-6001eac742d3`) |
| accepted, not launched within 600 s, then re-submitted | 4 | `rb05__noise`, `rb05__op`, `rb100__noise`, `rb01__sp_band`: `not_launched`, "accepted but did not launch within 600s (still pending)"; the retry pass gave each a second job and left the first `pending` |
| not carried through | 64 | "batch job klt-sim-f5b287e5fd52 of abandoned member 3 is still pending past its 600s grace window; not submitting the remaining members while it holds fleet capacity" (klayout-tools#5849, which the 0.10.0 client does not have the fix for) |

The batch-set exited 4 and the runner stopped there; `batch-set-envelope.json`
carries every member's error. The eight `pending` jobs it left (the four
first-pass jobs and their retries) were cancelled at 08:40 to 08:41 UTC.
`reduction/` is `run_rb_bracket.sh reduce` on the 4 reports: 68
`missing_report` issues, `complete: false`, so **no complete-campaign claim
may be drawn from it**. What the 4 reports do establish:

- **The readback holds on this fleet for the committed core.** All 15 hot
  cells of the two `op` reports read back the card's values at their step and
  corner section to 1e-6 (`-readback.csv`: `readback_ok` on all 30 rows). At
  `rb100` the RF pair loads 3.587193 Ω / 11.387914 Ω at `hbt_typ` and
  4.0176561 Ω / 12.754464 Ω at `hbt_wcs`; at `rb01` one hundredth of them
  (0.03587193 Ω / 0.11387914 Ω and 0.040176561 Ω / 0.12754464 Ω); `rbp` stays
  2.75 Ω; `XQb` keeps the `rb100` values and `XQa`, `XQ3`, `XQc` keep
  25.863674 Ω / 82.106903 Ω (`hbt_typ`) at both steps. These are the values
  the 2026-12-25 fleet cells read.
- `rb01` has `op` and `noise` but not `sp_band`, so no step is complete and
  the reducer prints no ladder row for this record.

**Run 2** (`corners/rb-20261229-084253-22d9a155/`, 08:43 to 09:34 UTC,
`RB_MAX_IN_FLIGHT=8`, `RB_CAPACITY_WAIT_S=5400`, retries **off**): six
reports, all `s_ctrl_a8` / ideal (`rb01__op`, `rb01__noise`, `rb01__sp_band`,
`rb100__op`, `rb10__op`, `rb10__noise`; `c6i.4xlarge` (4) and `c7i.4xlarge`
(2), runner `klt 0.10.0`, 15 of 15 cells `pass` each; admitted 6 to 19 minutes
after submission). It was **stopped by the Builder at 09:34 UTC** with its
other eight members still `pending` (since 08:43 to 09:01), because their
90-minute wait would have expired at about 10:13 UTC and tripped the same
admission gate as run 1, leaving eight more `pending` holds; they were
cancelled at 09:35 UTC. `reduction/` is `run_rb_bracket.sh reduce` on the 6
reports (the member reports copied as the runner's `collect_members` would
have, since the stop did not let it run): 66 `missing_report` issues,
`complete: false`, so no complete-campaign claim may be drawn from it either.
What it adds over run 1:

- **One complete step of the committed core's ladder, read again on today's
  fleet.** `s_ctrl_a8`, ideal basis, `rb01` (scale 0.01) on all 15 hot cells:
  NF290 2.0455397 to 2.6597067 dB, worst hot gap 1.1597067 dB (NFmin@290
  1.0710666 dB) at `wcs`/125 °C/1.62 V, 0 of 15 cells under 1.5 dB. That is the
  2026-12-25 ladder's `rb01` row to all eight digits, and `rb100`'s and
  `rb10`'s `op` read back the card at their scale on 15 of 15 cells each
  (`readback_ok` on all 45 rows of the three `op` reports; the bias core
  unscaled at every step).

**Run 3** (`corners/rb-20261229-093722-22d9a155/`, submitted 09:37 UTC,
`RB_MAX_IN_FLIGHT=8`, **`RB_CAPACITY_WAIT_S=86400`**, retries **off**): the
same client, gate and unit arrangement, with the capacity wait set to a day so
that no member is abandoned with a `pending` job while the fleet takes its
time. It is **live as this is written** and this section states only what its
reports on disk show; the set completes as the fleet's reservations clear.

At 09:54 UTC, 17 minutes after submission, its eight first members are
accepted and `pending`, none has been admitted, and no report is on disk, so
nothing is reduced for it here. Its request set, `client-version`,
`collection.log` and the growing `batch-set.stderr.log` (every job id as it is
accepted) are kept beside the other two runs; `batch-set-envelope.json` is
written only when the batch-set exits.

**To finish:** collect run 3. The unit collects into its `corners/` directory on its own;
if it has died, recover what reached `done` with `klt sim --attach <job-id>`
from the job ids on
[#720](https://github.com/2AMLogic/sg13g2-lna/issues/720) and cancel what is
still `pending` (it holds fleet capacity); the member reports must then be
copied as `collect_members` does before `reduce`. Then
`run_rb_bracket.sh reduce rb-20261229-093722-22d9a155`,
`cold rb-20261229-093722-22d9a155 <steps>` for the steps that pass at some hot
cell, and `publish rb-20261229-093722-22d9a155`, as in "Commands" above. Two
properties of this fleet shape how long that takes: the runner's glob order
puts all 36 `s_ctrl_a8` members ahead of the array `s_fixi_a80`, the sizing
the bracket was filed for, so a slow fleet reaches it last; and the client the
gate authorizes (0.10.0) predates the klayout-tools#5849 fix, so the wait must
stay longer than the fleet's launch latency. If the runner's `klt` moves from
0.10.0, rerun `gate` before any further `hot`.
