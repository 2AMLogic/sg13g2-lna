# lna-characterization — circuit-level S-parameters, NF, stability and IIP3 of `design/lna.sch`

Issue [#18](https://github.com/2AMLogic/sg13g2-lna/issues/18): the first
**circuit-level** simulation campaign in this repo. Where
[`../hbt-characterization/`](../hbt-characterization/README.md) (issue #7)
characterized the bare `npn13G2` *device*, this experiment characterizes the
committed cascode LNA *circuit* — `design/lna.sch`, via its committed
netlist `design/netlist/lna.spice` (issue #17, PR #23) — at the 50 Ω port
convention `spec/target-spec.md` states, across a process × temperature ×
supply PVT grid.

**Nothing here is a conformance claim.** `spec/target-spec.md` is now
RATIFIED for the rows decision record
[0002](../../spec/decision-records/0002-target-spec-first-ratification.md)
marks RATIFIED (issue #19's ratification, PR #32) — DRAFT only for the
IIP3 numeric target and the stretch columns; this campaign is the
*evidence* that ratification used, not a pass/fail verdict against it. And
several of the numbers below fall short of their targets — see "Results"
and "What these numbers do and do not license" — which is why each
ratified row's note gates conformance verdicts on the #26/#27 re-runs
rather than on this campaign's numbers.

### Which DUT each record describes — read this before quoting any number

This directory holds **thirteen** append-only characterization records, and
they characterize **six different circuits** (six distinct DUT sha256s). A
number quoted from the wrong one is a statement about a design that no
longer exists. The two `issue-258-xout-bleed-convergence*.md` files are
convergence notes for the #258 xout DC bleed, and
`issue-27-matched-pvt-verdict.md` is the #27 verdict synthesis for the
matched DUT (45-cell PVT assembly + the `|S22| > 1` anomaly probe);
these are not characterization records and are deliberately not rows of
this table. The two named records that are rows are
`issue-27-matched-dut-provenance.md` (issue #380): the per-slice provenance
record that DR-0004's Amendment 2026-11-17 requires before a Builder quotes
the #27 verdict in a `spec/target-spec.md` disclosure cell, a synthesis with
no new simulation, carried as a row because the refreshed cells cite it
under that amendment's condition 5; and `issue-679-matched-dut-determinant.md`
(issue #679): the evidence record of the broadband |Δ| run on the matched DUT
(the dated record `20261221-193859-cbf1fdf6` plus its bench-equivalence,
reproducibility and solver-warning audit), carried as a row because the
Stability row's status cell cites it. Both have a `present-dut` standing in
this register.

The Standing column uses [`signoff/README.md`](../../signoff/README.md)'s
taxonomy. The DUT committed on `main` today is
`design/netlist/lna.spice` sha256 `151aec66ade8f052…` (commit `dd6c5be`:
DR-0003 flat-reference core + `lp_noise` matching network + DC bleed on
xout); only the records listing that sha are `present-dut`.

| Record | DUT sha256 (first 16) | The circuit it characterizes | Coverage | Standing |
|---|---|---|---|---|
| `20260918-210908-4293920` | `79447449c494d601` | original cascode, **placeholder resistive base-bias divider** (issue #17 / PR #23, commit `988b474`) | full grid (45/45 cells) | **historical-dut** |
| `20260921-131646-d6da30a` | `fd7c18ab8d4cea52` | `npn13G2` **mirror-reference** bias (PR #34, commit `f718094`) | full grid (45/45 cells) | **historical-dut** |
| `20260926-122301-088c734` | `23f9445b01dbec99` | **DR-0003 flat-reference bias core**, pre-match (issue #33 / PR #40, commit `e25df3b`) | full grid (45/45 cells) | **historical-dut** |
| `20261101-023117-5bbb70c` | `f58b6a1a37baf31c` | DR-0003 core + hand-rounded matching-network draft — **no commit of `design/netlist/lna.spice` on `main` hashes to this sha** (see below) | smoke — plumbing check, **not** a PVT campaign (3/3 points) | **historical-dut** |
| `20261101-023246-5bbb70c` | `2575cbbc00459b60` | DR-0003 core + `lp_noise` matching network, **pre-bleed** (commit `b8ad5d3`) | smoke — plumbing check, **not** a PVT campaign (3/3 points) | **historical-dut** |
| `20261106-054735-64b37ae` | `151aec66ade8f052` | issue #56 harness, variant `matched`: the committed DUT verbatim, no inductor edit (`dd6c5be`) | single-temperature slice (125 °C, 15/45 cells) | **present-dut** |
| `20261106-055142-64b37ae` | `151aec66ade8f052` | issue #56 harness, variant `matched`: the committed DUT verbatim (`dd6c5be`) | **coverage incomplete** (−40/27 °C, 30 cells; 32 validation issues) — quote nothing from it | **present-dut** |
| `20261106-055453-64b37ae` | `151aec66ade8f052` | issue #56 harness, variant `matched`: the committed DUT verbatim (`dd6c5be`) | **failed** — reduction failed, no reports, no summary — quote nothing from it | **present-dut** |
| `20261114-025351-7a54cc2` | `2575cbbc00459b60` | issue #56 inductor-loss variant campaign (6 variants incl. `ideal`) on the **pre-bleed** DUT (`b8ad5d3`) — a variant study of a superseded circuit; both facts hold | full grid per variant (6 × 45 cells) | **variant-exploration** |
| `20261116-022647-eacd53a` | `151aec66ade8f052` | issue #56 harness, variant `matched`: the committed DUT verbatim (`dd6c5be`) | single-temperature slice (27 °C, 15/45 cells) | **present-dut** |
| `20261116-023212-eacd53a` | `151aec66ade8f052` | issue #56 harness, variant `matched`: the committed DUT verbatim (`dd6c5be`) | single-temperature slice (−40 °C, 15/45 cells) | **present-dut** |
| `20261117-040629-30d1235a` | `151aec66ade8f052` | issue #337 two-tone IIP3 on the committed matched DUT, the ratified `tb_lna_iip3.spice.tmpl` protocol via `run_lna_iip3.sh` (deck reproduces the template's control sequence; template unchanged) | full grid (45/45 cells, two drive levels per cell + the nominal cell's 0.5/4/8 mV extras) | **present-dut** |
| `issue-27-matched-dut-provenance` | `151aec66ade8f052` | issue #380 per-slice provenance record for the matched DUT ([`records/issue-27-matched-dut-provenance.md`](records/issue-27-matched-dut-provenance.md)): ties every `issue-27-matched-pvt-verdict` figure to its slice, analysis, column, engine build, model provenance, solver warnings and coverage gaps, and verifies the item-5 deck chain — no new simulation | synthesis of the three slices above plus the item-5 envelopes (the 45 cells covered as a set; no limit graded over all 45) | **present-dut** |
| `20261221-193859-cbf1fdf6` | `151aec66ade8f052` | issue #56 harness, variant `matched`, analysis `sp_stab` only (`LNA_ANALYSES`): the broadband sweep with \|Δ\| retained at all 140 points and the complex S-parameters at four anchor points (issue #679); the deck is byte-identical to the three slices' `matched_sp_stab.spice` | full grid (45/45 cells, one batch job); no limit graded | **present-dut** |
| `issue-679-matched-dut-determinant` | `151aec66ade8f052` | issue #679 evidence record for the matched DUT ([`records/issue-679-matched-dut-determinant.md`](records/issue-679-matched-dut-determinant.md)): the \|Δ\| trace of record `20261221-193859-cbf1fdf6` at all 45 cells, beside μ, k, max \|S11\| and max \|S22\| reproduced exactly from the slices; bench equivalence, anchor-point reproducibility and every solver warning | the full 45-cell box × the 140-point 10 MHz–30 GHz sweep (6 300 samples) | **present-dut** |

The `Coverage` column is run status, not DUT taxonomy (taxonomy is the
`Standing` column alone): a `full grid` record spans all 45 PVT cells of
§PVT grid and corner scope, a `single-temperature slice` is 15 of those 45
cells at one temperature — three such slices on the same DUT only assemble a
full grid as a *set* — a `smoke` record is the plumbing check of §Regenerating
(not a campaign), and a `coverage incomplete` / `failed` record
carries no quotable PVT evidence at all.

The headline numbers, findings narrative and every figure quoted below are
from record `20260926-122301-088c734` — the DR-0003 re-baseline under issue
[#49](https://github.com/2AMLogic/sg13g2-lna/issues/49) — unless a sentence
explicitly names another record. That record is itself now `historical-dut`:
its DUT predates the `lp_noise` matching network (`b8ad5d3`) and the xout DC
bleed (`dd6c5be`), so read its numbers as the **pre-match baseline**, not as
the circuit committed on `main` today. All records are untouched
(`../README.md` §"Append-only rule") and each remains the only valid source
for statements about the DUT *it* ran.

On `20261101-023117-5bbb70c`'s untraceable DUT (`f58b6a1a37baf31c…`):
`design/netlist/lna.spice` has five revisions in the entire history of
`main` (`988b474`, `f718094`, `e25df3b`, `b8ad5d3`, `dd6c5be`), and none of
them hashes to `f58b6a1a…`, so that DUT is **not reproducible from any
commit on `main`** — its provenance is not traced. The circuit it ran is
still inspectable in the record's committed decks
(`netlist-snapshots/20261101-023117-5bbb70c/`): content-wise it is the
DR-0003 core plus an intermediate, hand-rounded matching-network draft —
the `Lb`/`Rlb`/`Cpin`/`Cpout`/`Csout` values are 3–4-significant-digit
roundings of `b8ad5d3`'s, without `b8ad5d3`'s `Rle`/`Rlc` loss resistors.
Do not cite it for any committed circuit.

> **Headline conclusion, stated up front so it is not buried:** the DUT of
> record `20260926-122301-088c734` (the pre-match circuit) has **no input
> or output matching network** — `Cin`/`Cout` are
> 100 pF DC blocks, not matching elements, and there is no base
> inductor. Its measured `S11 = −3.07 dB` and `S22 = −0.0044 dB` (nominal
> cell) are therefore not a *failed* match, they are the **absence** of
> one. Per `CLAUDE.md` ("Stability is a spec row … before any matching is
> declared final") and issue #18's own framing, **this result gates the
> matching network: the matching network is not done, and this bench says
> so numerically rather than by assertion.**
>
> **Second headline, new with the DR-0003 re-baseline and more consequential
> than the first:** `NFmin` — the noise figure this circuit would deliver
> under a *lossless, ideal* source-impedance noise match — **re-referenced
> to the ratified T0 = 290 K** (`nfmin290`, see "290 K-referenced `NFmin`"
> below) is **1.7389 dB at the best of the 45 cells, 2.4454 dB at the
> nominal cell, 3.4239 dB at the worst**. Scope: the **band-low sample
> only** (2.4 GHz, the first in-band `sp` point) — not an in-band
> extremum. Every one of those is **above** the RATIFIED `NF < 1.5 dB`
> row (also a 290 K quantity). A matching network can only move NF *down
> towards* `NFmin`, never below it, so **at this operating point the
> ratified NF row is not reachable by matching at all** — it is short by
> 0.239 dB even at the best cell, under an assumption (lossless match,
> infinite-Q passives) that is already optimistic. (The raw ngspice `sp`
> `NFmin`, 2.0749 / 2.3817 / 2.7275 dB, is referenced to each cell's
> *analysis* temperature, −40 … 125 °C, and is not comparable with a
> 290 K bar; it is kept only as context.) That is a measurement, not a verdict on the spec: the
> ratified value is untouched here, and what it implicates is the bias
> point and device sizing, not only issue #27's absent matching network.

## What is measured, and how (bench definitions)

Per `CLAUDE.md`: "NF and S-param numbers carry their bench definitions.
Port impedances, bias points, and the exact ngspice analysis (.sp/.noise)
are committed beside every recorded number." Everything in this section is
also written into the generated decks themselves
(`netlist-snapshots/<record-id>/*.spice`), so a committed number can never
be separated from the bench that produced it.

### The DUT, and how it gets into the deck

`design/netlist/lna.spice` is xschem's **flat** netlist of `design/lna.sch`
— its top-level `.subckt lna vdd vss rfin rfout` / `.ends` markers are
emitted as full-line comments (`**.subckt …`). `run_lna_sweep.sh`
uncomments exactly those two markers, drops the trailing `.end`, and
`r`-includes the result into each template at `@@LNA_SUBCKT@@`. **No device
line is altered.** The runner records `design/netlist/lna.spice`'s sha256 in
the record so a later reader can tell which schematic revision a number
belongs to, and the inlined `.subckt` is visible inside every committed
snapshot rather than being `.include`d from elsewhere.

Bias comes from the DUT's own on-chip network off a single ideal `VDD`
source — there is no external bias tee and no forced operating point. In
every record from `20260926-122301-088c734` on, that network is the
**DR-0003 flat-reference core**
(`sg13_hv_pmos`/`sg13_hv_nmos` + `npn13G2`, issue #33 / PR #40), not the
`R1a`/`R1b` resistive divider the first two records ran. The measured
operating point (`I_C1`, `I_C2`, `V_CE1`, `V_CE2`, `V_BE1`, `I_DD`, `P_dc`)
is echoed by every deck and lands in the summary CSV, so every
S-parameter/NF/IIP3 number below carries the bias point it was taken at.

Because the DUT now instantiates MOS devices, every deck additionally loads
`cornerMOShv.lib`'s section for the cell (`typ→mos_tt`, `bcs→mos_ff`,
`wcs→mos_ss`, `sf→mos_sf`, `fs→mos_fs` — `cornerMOShv` ships all five real
sections, so only the HBT side duplicates) and `pre_osdi`-loads the PSP103.6
OSDI models. That mapping is identical to
[`../lna-bias-pvt/run_biasop_sweep.sh`](../lna-bias-pvt/), so the two
benches describe the same 45 cells. Unlike the HBT-only pre-DR-0003 decks,
this bench therefore **requires** [`../tools/build-osdi.sh`](../tools/build-osdi.sh)
to have been run; the runner refuses to start without the `.osdi` binaries
rather than producing a partial record.

### S-parameters (S11, S21, S12, S22) — `sp` analysis, 50 Ω both ports

- **Circuit**: `Xa` in `testbench/tb_lna_sparam.spice.tmpl`, driven by
  ngspice's own `sp`-analysis port sources — independent voltage sources
  carrying `portnum 1 z0 50` / `portnum 2 z0 50`. This is exactly
  `spec/target-spec.md`'s "50 Ω reference impedance at both the input and
  output ports" convention, applied by ngspice's own two-port machinery
  rather than by a hand-rolled `2*Vout/Vin` extraction.
- **Analysis**: `sp lin 11 2.4e9 2.4835e9 1` — 11 points across the full
  2400–2483.5 MHz band (ratified by DR-0002). The trailing `1` is `sp`'s
  `donoise` flag
  (see NF below).
- **Reported**: |S11|, |S21|, |S12|, |S22| in dB and linear magnitude, per
  frequency point, per PVT cell, in `records/<record-id>-sparam.csv`; the
  raw *complex* S-parameters are in `corners/<record-id>/*.inband.dat`, so
  any derived quantity here can be re-derived independently.
- **Cross-check**: the `.noise` branch's independently-computed transducer
  gain (`Xb`, below) agrees with `|S21|²` to **0.0000 dB at all 45 cells**
  (the full precision the CSV records) — both are in the summary CSV
  (`gain_ac_db_at_band_lo`, `gain_ac_minus_s21_db`) precisely so the
  agreement is checkable, not asserted. Two different analyses (`sp` port
  sources vs. an `ac` sweep of a Thevenin-driven second DUT copy) landing on
  the same number is the evidence that the 50 Ω port convention is applied
  consistently in both.

### Noise figure — `.noise`, 50 Ω source, two stated reference temperatures

Two NF numbers are produced by two *independent* methods in the same deck.
They agree to **≤ 0.0001 dB at every 27 °C cell** — which is the only
temperature at which they are the *same quantity* (see the cross-check note
after the list):

1. **ngspice's own two-port NF** from the `sp` analysis above (`donoise`
   flag set), which references the analysis temperature. Reported as
   `nf_sp_db`, alongside **`NFmin`** — the noise figure this circuit would
   give under an *ideal* source-impedance noise match, which is the number
   that says how much of the NF gap is the missing input match rather than
   the device. Like `nf_sp_db`, the raw `NFmin` (`nfmin_sp_db_*`) is
   referenced to the **analysis** temperature; see "290 K-referenced
   `NFmin`" below before comparing it with any 290 K number.
2. **A `.noise`-based NF** in a second, electrically isolated DUT copy
   (`Xb`), with its own ideal `VDD` source so the two branches cannot load
   each other at RF: a 50 Ω Thevenin source (`Rs`) and a 50 Ω load (`RL`),
   `noise v(nfout) vin lin 1 <f> <f>` at the band bottom, middle and top,
   with
   `NF_dB = 10*log10(1 + inoise_spectrum² / (4·k·T0·Rs))`.

**`Rs` and `RL` are declared `noisy=0`, and the source's thermal noise is
re-introduced analytically at a chosen `T0`.** This is a deliberate
methodology correction relative to `../hbt-characterization/`, stated here
per this tree's own rule that a modelling choice is written down rather than
inferred:

- ngspice-46's per-instance `temp=` on a resistor does **not** pin that
  resistor's *noise* temperature the way the earlier experiment's bench
  assumed. **This is measured, not asserted**:
  [`testbench/tb_resistor_noise_temp_probe.spice`](testbench/tb_resistor_noise_temp_probe.spice)
  is a standalone, PDK-free deck that puts two identical 50 Ω resistors —
  one carrying `temp=27`, one not — in the same `.options temp=54` analysis
  and backs out each one's effective noise temperature from its own measured
  `onoise_spectrum`. Both come out at **327.15 K**: the override is honoured
  for the resistance value's tempco, and ignored for the noise source.
  Computing the source term analytically removes that dependency entirely.
  (`../hbt-characterization/README.md` states the opposite behaviour as
  fact — "confirmed to work independently of `.options temp`". That record
  is append-only and is not edited here; the discrepancy, and what it means
  for that experiment's −40 °C/125 °C NF cells, is filed as
  [issue #25](https://github.com/2AMLogic/sg13g2-lna/issues/25).)
- The standard two-port noise-figure definition **excludes** the load
  resistor's own noise; making `RL` noiseless is not an approximation but
  the definition.
- Both reference temperatures are reported, per frequency: **`nf290`** (the
  IEEE/Friis `T0 = 290 K` convention, the number to compare against any
  datasheet or literature figure) and **`nf30015`** (`T0 = 300.15 K`, for
  continuity with `../hbt-characterization/`'s earlier records, which used
  that reference). They differ by ~0.05 dB; quoting one as the other is
  exactly the kind of silent bench drift this repo's rules exist to
  prevent.
- **Frequency coverage of `nf290` (issue #134).** Records produced from
  issue #134 on measure `nf290`/`nf30015` with one `noise` run over the same
  11 linearly spaced in-band points as the S-parameters (2.4 .. 2.4835 GHz,
  8.35 MHz spacing; the band middle is a grid point). The raw
  `freq / NF290 / freq / NF300.15` table is kept in
  `corners/<record-id>/*.nf290.dat` and `records/<record-id>-nf290.csv`;
  the summary's `nf290_db_worst` is the **maximum over those samples**, with
  `nf290_f_at_worst_hz`, `nf290_n_samples`, `nf290_grid` and `nf290_sampling`
  beside it. The old lo/mid/hi echoes stay as cross-checks (the parser
  rejects a cell whose grid samples disagree with them by > 1e-3 dB). A
  denser validation grid for candidate final matching networks:
  `LNA_NF_NPTS=<odd n >= 11> run_lna_sweep.sh` (and the same variable for
  `run_lna_variant.sh`, identical for every variant). **Limit:** this is a
  sampled maximum. A peak narrower than the grid spacing can be missed, so it
  is not a continuous-band proof; every across-band NF summary states the
  grid next to the number. The missing/duplicate/non-finite checks reuse the
  #133 grid validator (`validate_table`, manifest line
  `grid nf290 lin <n> <lo> <hi>`).
  **Historical records are untouched and are three-point:** every record
  committed before #134 (e.g. `20260926-122301-088c734`) sampled `nf290` at
  band lo / mid / hi only, its `nf290_db_worst` is the worst of those three
  samples, and interior peaks between them were not checked. Re-parsing such a
  directory reproduces the original CSV byte-for-byte (no new columns); when a
  directory mixes both kinds, the three-point cells are labelled
  `HISTORICAL three-point` in `nf290_grid`.

**How to read the two methods' agreement (this is a result, not a caveat).**
On record `20260926-122301-088c734` `nf_sp_db` and `nf30015_db` match to **≤ 0.0001 dB
across all 15 cells at 27 °C**, and diverge by up to **0.50 dB at −40 °C**
and **0.66 dB at 125 °C**. That is not a discrepancy — it is the *expected*
signature of the two definitions, and it is why the analytic source term
exists:

| Cells | `nf_sp_db` references | `nf30015_db` references | max difference |
|---|---|---|---|
| 27 °C (15/45) | 300.15 K (= the analysis temperature) | 300.15 K (fixed) | **0.0001 dB** |
| −40 °C (15/45) | 233.15 K | 300.15 K (fixed) | 0.5029 dB |
| 125 °C (15/45) | 398.15 K | 300.15 K (fixed) | 0.6595 dB |

ngspice's own `sp` noise figure **references the analysis temperature**, so
away from 27 °C it is an *ambient*-referenced NF, not a `T0`-referenced one.
At the single temperature where the two definitions coincide they agree to
one part in 10⁴ — which validates both implementations — and everywhere else
the difference is an exact, predictable re-referencing. **`nf290` is the
number to quote**; `nf_sp_db` is the independent implementation check, not a
second opinion about the same quantity. This is the same trap
[issue #25](https://github.com/2AMLogic/sg13g2-lna/issues/25) describes in
the precedent bench, caught here because both numbers are committed side by
side instead of one being quietly chosen.

### 290 K-referenced `NFmin` (issue #181)

The ratified NF row and `nf290` are referenced to T0 = 290 K; the raw `sp`
`NFmin` is referenced to the cell's analysis temperature T = `temp_c` +
273.15 K. Comparing them directly mixes references (at 125 °C the raw value
understates the 290 K floor by ~0.7 dB; at −40 °C it overstates it by
~0.34 dB). The comparable quantity is re-referenced with the same
`nf_reref` that `sim/lna-core-envelope/` uses (`envelope_rf.py`, loaded by
path — one formula, not a second normalization):

    F290 = 1 + (F_T − 1) · T / 290        (identity at T = 290 K)

- **Basis and scope**: the summary's `NFmin` is the **band-low sample
  only** (2.4 GHz, first point of the in-band `sp` grid). It is not an
  in-band extremum. Every `NF − NFmin` gap is taken at that **same
  frequency** and **both at 290 K**: `nf290_db_at_band_lo −
  nfmin290_db_at_band_lo`. It is never taken against the full-band sampled
  maximum `nf290_db_worst`.
- **New records** (`run_lna_sweep.sh` passes `--nfmin290`) carry
  `nfmin_analysis_temp_k`, `nfmin290_t_ref_k`, `nfmin290_db_at_band_lo` and
  `nf290_minus_nfmin290_db_at_band_lo` in the summary CSV, and their
  headline states the reference and the scope. The raw
  `nfmin_sp_db_at_band_lo` column is unchanged and still labelled
  analysis-temperature context (as is the measurements renderer row).
- **Committed records are not rewritten.** For a historical record the
  derivation is published as a separately generated, PDK-free view under
  `views/`, read only from the committed summary CSV:

      python3 -I sim/lna-characterization/parse_lna_sweep.py \
          --nfmin290-view sim/lna-characterization/views/<record-id>-nfmin290.csv \
          --summary-csv sim/lna-characterization/records/<record-id>-summary.csv \
          --source-record <record-id>
      python3 -I sim/lna-characterization/parse_lna_sweep.py \
          --nfmin290-headline sim/lna-characterization/views/<record-id>-nfmin290.csv

  Each view row carries `source_record_id`, `freq_hz` (the band-low basis),
  the raw value, the analysis and reference temperatures, and the derived
  columns. The input is the 4-decimal summary column, so a derived value is
  good to about ±1e-4 dB. A unit test re-derives the committed view and
  checks it byte for byte.

### Stability — k, μ and |Δ|, in-band **and** out-of-band

`CLAUDE.md`: "Stability is a spec row, not an afterthought: k-factor /
stability circles across the band, at PVT corners, before any matching is
declared final." `spec/target-spec.md`'s stability row asks for "k > 1 …
across band and out-of-band to at least 3× the upper band edge" at the
"worst-case process/temp/supply corner combination".

- **In-band**: k, μ and |Δ| are computed **inside the deck** from the same
  `sp` run as the S-parameters (not only in post-processing), at all 11
  in-band points, with the standard definitions:
  - `Δ = S11·S22 − S12·S21`
  - `k = (1 − |S11|² − |S22|² + |Δ|²) / (2·|S12·S21|)` (Rollett)
  - `μ = (1 − |S11|²) / (|S22 − S11*·Δ| + |S12·S21|)` (Edwards–Sinsky;
    `μ > 1` ⟺ unconditional stability, as a **single** sufficient *and*
    necessary test, and `μ` is additionally a *distance*: it is the radius
    of the largest load-reflection-coefficient disc centred on the Smith
    chart origin that contains no unstable termination)
- **Out-of-band**: a second `sp dec 40 1e7 3e10` sweep — **10 MHz to
  30 GHz**, i.e. 12× the upper band edge (the spec row asks for ≥ 3×,
  7.4505 GHz) and ~240× below the lower edge, at 40 points/decade
  (140 frequencies). k, μ, |Δ|, |S11|, |S21| and |S22| are written per
  frequency to `corners/<record-id>/*.stability.dat`.
- **Stability *circles* are not drawn as circles**, and that is deliberate:
  `μ` is the exact scalar equivalent of "does the input/output stability
  circle intersect the unit Smith chart" — it is the distance from the
  chart centre to the nearest unstable termination. Reporting `min μ` per
  cell over 140 frequencies is strictly more informative (and far more
  reviewable in a CSV) than 140 plotted circle pairs, and it is computed
  from the same raw complex S-parameters, which are committed if anyone
  wants the circles themselves.
- **Plus a condition-number-free red-flag check**: `max |S11|` and
  `max |S22|` over the broadband sweep, *with the other port terminated in
  its 50 Ω reference*. Either exceeding 1 means that port presents a
  negative real impedance under the reference termination — a direct
  oscillation warning that, unlike k, does not degrade numerically when both
  ports are nearly totally reflective (see next section).

#### Why k is ill-conditioned on this circuit (read before quoting a k number)

**Re-checked against the DR-0003 DUT (record `20260926-122301-088c734`) —
the conclusion survives, the illustrative numbers changed.** This section
rests on `|S12|` being tiny, which is a property of the bias point, not a
constant; it was re-derived rather than assumed when the core changed.

This DUT is a cascode with an almost purely *reactive* load (`Lc` to an
ideal `VDD`) and **no matching at either port**. The DR-0003 core loads the
input noticeably harder than the old divider did, so `|S11|` fell from
≈ 0.935 to **0.7026** — but `|S22| = 0.99949` is still essentially on the
unit circle and the cascode's reverse isolation is still excellent:
`|S12| = 1.670e-5` (**−95.54 dB**, worst cell −90.16 dB). In Rollett's k
both the numerator and the denominator are therefore still small (nominal
cell, 2.4 GHz):

```
numerator   = 1 − |S11|² − |S22|² + |Δ|²   =  1 − 0.49367 − 0.99898 + 0.49313 = 4.837e-4
denominator = 2·|S12·S21|                  =  2 · 1.670e-5 · 3.7869          = 1.265e-4
k = 3.8235   (the deck's own in-deck value: 3.824708)
```

so **k is still a ratio of two small quantities**, each assembled from
differences in the fourth decimal place of quantities that are themselves
≈ 1. What changed is the *sign* of the numerator: with `|S11|` off the unit
circle the cancellation is no longer near-total, so in-band k is now
comfortably positive (min **3.3899** over all 45 cells, was 0.346) instead
of straddling zero. Out of band it still swings hard — broadband
`k = −3.5301` at 50.1 MHz (bcs/125 °C/1.98 V) — because the same
cancellation returns wherever `|S11|` climbs back toward 1.

The conclusion is therefore unchanged: k is a real result but a *badly
conditioned* one, and quoting a k number as a robust margin — in either
direction, including the reassuring in-band 3.39 — would be dishonest. `μ`
does not have this problem (no small denominator; it is bounded and
continuous), which is why `μ` is reported alongside k everywhere and is the
number to reason from. The negative-resistance check above
(|S11|/|S22| > 1) is the third, independent view.

### `gmin` and the DR-0003 core — the one numeric solver override, and its measured cost

Both templates set **`.options gmin=1e-10`**. This is **not** ngspice-46's
default (the default is `1e-12`) and it is **not** what the two pre-DR-0003
records ran under — those decks carried no `gmin` override at all. It is
stated here, and in both deck headers, rather than left to be discovered in
a diff, because a solver override that is invisible is indistinguishable
from a silent numeric change.

**Why it is there.** The DR-0003 flat-reference bias core (PR #40) does not
converge without it at the coldest/lowest-rail cells. On the first
un-overridden re-baseline attempt, `bcs/−40 °C/1.62 V`, `sf/−40 °C/1.62 V`,
`sf/−40 °C/1.80 V` and `fs/−40 °C/1.62 V` all lost their operating point:
ngspice-46's dynamic gmin stepping, true gmin stepping, source stepping and
the transient-op fallback each failed in turn and the `op` aborted with
`Timestep too small`, taking the whole cell's `sp`/`.noise`/stability output
with it (and, with it, four cells of the 45-cell grid). The bias-network
change is what moved — the RF bench did not.

**What it costs, measured rather than asserted.** Re-running the *nominal*
cell (which converges either way) from its own committed snapshot, with and
without the override:

| Quantity | `gmin` default (1e-12) | `gmin = 1e-10` | relative move |
|---|---|---|---|
| `NFmin` @ 2.4 GHz | 2.38165037 dB | 2.38165216 dB | 7.5e-7 |
| `nf290` @ band lo | 2.65592 dB | 2.65592 dB | < 1e-6 |
| \|S21\| @ band lo | 11.5657 dB | 11.5657 dB | < 1e-6 |
| μ @ 2.4 GHz | 1.00035307 | 1.00035309 | 2e-8 |
| k @ 2.4 GHz (ill-conditioned) | 3.824535 | 3.824708 | **4.5e-5** |
| `I_C1` | 3.94032 mA | 3.94030 mA | 5e-6 |

Every recorded quantity moves in the **7th significant figure or beyond**.
The single largest relative move anywhere is `4.5e-5`, on Rollett's k —
exactly the quantity the section above documents as a ratio of two
nearly-cancelling fourth-decimal differences on this topology, so a
fifth-decimal sensitivity there is the expected behaviour of an
ill-conditioned metric, not evidence that `gmin` moved the circuit. `gmin`
is a conductance, not a noise source, so it introduces no noise term; at
`1e-10 S` it is 0.1 nA of leakage per junction per volt against a mA-scale
bias.

**Reproducing that table** needs no PDK corner knowledge — the two decks
differ by one `sed`:

```bash
R=20260926-122301-088c734
D=sim/lna-characterization/netlist-snapshots/$R/sp_typ_27c_vdd1.80v.spice
sed 's/ gmin=1e-10//' "$D" > /tmp/nogmin.sp     # the default-gmin twin
ngspice -b "$D" ; ngspice -b /tmp/nogmin.sp     # (retarget the wrdata paths first)
```

### IIP3 — two-tone transient, coherent FFT

`CLAUDE.md`: "IIP3 via two-tone transient with the tone spacing and FFT
parameters recorded; state the method's limits." All of the following is
written into every generated IIP3 deck's header as well as here.

- **Source**: two series `sin()` generators forming one Thevenin source
  behind `Rs = 50 Ω`, load `RL = 50 Ω` — the same 50 Ω port convention.
- **Tones** (both inside the band): `f1 = 2.44140625 GHz`,
  `f2 = 2.449035… GHz`, **tone spacing = 7.62939453125 MHz**. The measured
  IM3 products `2f1 − f2 = 2.43377… GHz` and `2f2 − f1 = 2.45667… GHz` are
  also in band.
- **FFT parameters**: uniform transient step **`tstep = 4 ps`**, `tstop`
  chosen so the FFT record is **`N = 65536` samples** (`ngspice` reports
  `zero padding: 0`), window **`none` (rectangular)**, giving bin
  resolution **`df = 1/(N·tstep) = 3.814697265625 MHz`**. `tstart = 1 µs` of
  transient is discarded before the window opens.
- **Coherence by construction**: every tone and every measured product is
  placed on an exact bin centre — `f1` = bin 640, `f2` = bin 642, IM3 at
  bins 638/644, IM5 at bins 636/646. With an integer number of cycles in the
  record, a rectangular window leaks nothing, so no window correction and no
  zero padding are applied (and none should be).
- **Two independent extractions per point**: ngspice's `fft`, and a direct
  coherent DFT (projection of the same linearized waveform onto cos/sin at
  each frequency over the same window), computed *before* `fft` switches the
  current plot. Both IIP3 numbers are in the CSV
  (`iip3_dbm`, `iip3_dbm_dft_crosscheck`); they agree to ≈0.01 dB.
- **Powers**: input is the **available** source power per tone,
  `A²/(8·Rs)`; output power per tone and per product is `V_peak²/(2·RL)`.
  `IIP3 = P_in + (P_out − P_IM3)/2`, the standard extrapolation.
- **Drive levels**: every PVT cell is run at **two** levels (1 mV and 2 mV
  peak open-circuit per tone), so the 3:1 IM3 slope the extrapolation
  assumes is *checked at every cell* (`im3_slope_2pt` in the summary CSV)
  rather than assumed at one. The nominal cell additionally runs 0.5 mV,
  4 mV and 8 mV, giving a 24 dB drive range at one cell.

#### Stated limits of this IIP3 method

1. **Extrapolation, not a measured intercept.** IIP3 is by definition an
   extrapolated quantity; it is meaningful only while IM3 rises 3:1 with
   drive. The committed `im3_slope_2pt` per cell (and the 5-level sweep at
   the nominal cell) is what establishes that — if a slope departs from 3,
   the corresponding IIP3 number must be discarded, not explained.

   **Slope tolerance (measurement policy, not a ratified spec).** The
   reducer (`parse_lna_sweep.py`, `IIP3_SLOPE_TOL`, `--iip3-slope-tol`)
   classifies each PVT cell from its 1 mV / 2 mV pair: `valid` when
   `|im3_slope_2pt - 3| <= 0.15` (inclusive; the slope is the 3-decimal value
   in the summary CSV), `invalid` when a finite slope is outside that band,
   and `unknown` when no slope can be formed (a drive level missing or
   duplicated, a nonfinite or unparsable input, or a zero Pin step).
   Justification: the two-level IIP3 spread is `|slope - 3| * dPin / 2`, with
   dPin = 6.02 dB for 1 mV -> 2 mV, so 0.15 caps the drive-level dependence of
   the extrapolated intercept at about 0.45 dB; the committed records sit
   within 0.02 of 3 (about 0.06 dB), so the band is loose enough not to
   reject healthy cells and tight enough to reject slopes of 2 or 5. Changing
   it is a method-policy decision and must be recorded with the result.
   Headlines accept an intercept (min/max, nominal value) only from `valid`
   cells -- all drive points of such a cell, including the nominal cell's
   extra 0.5/4/8 mV levels. The "3:1 assumption holds at every cell" sentence
   is emitted only when every cell is valid; otherwise the headline reports
   valid/invalid/unknown counts and restricts claims to valid cells, and with
   zero valid cells it states that no intercept is accepted. Raw `iip3_dbm`
   values in the IIP3 CSV are never altered or dropped, and coverage
   (`--manifest`/`--strict`: are the points present) is separate from this
   validity (is the extrapolation physically meaningful). Committed records
   are unchanged: they are all-valid and re-derive byte-identically.
2. **Numerical noise floor.** The IM5 bins are measured purely as a floor
   sentinel. At the 1 mV drive the IM5 amplitude is ~5e-11 V and does *not*
   scale as the 5th power, i.e. those bins are at the transient solver's
   numerical floor, not a real 5th-order product. The IM3 bins sit ~45 dB
   above that floor at the lowest drive level, which is the margin that
   makes the IIP3 numbers trustworthy; the ratio is committed per point as
   `im3_over_im5_db`. **Do not push this bench to lower drive levels without
   re-checking that margin.**
3. **Harmonic-vs-intermod distinguishability**: with `df = 3.81 MHz` and a
   7.63 MHz tone spacing, the IM3 products land 2 bins from the tones and
   nothing else in the spectrum (harmonics at ~4.9/7.3 GHz, the tones
   themselves) falls within ±1 bin of a measured product, so no product is
   contaminated by a neighbour. The price of that clean separation is a
   *wide* tone spacing (7.6 MHz) relative to a real ISM-band two-tone test;
   narrowing it requires a proportionally longer record and is a
   wall-clock, not a methodology, limit.
4. **`tstep = 4 ps` ⇒ 125 GHz Nyquist**, ~51× the tone frequency, chosen so
   transient truncation error does not synthesize its own intermodulation.
   That, plus ngspice's default `reltol`, is what sets the floor in (2).
5. **Steady state is assumed after `tstart = 1 µs`.** The DUT's slowest
   pole is the 100 pF blocking capacitors into ~50 Ω–1 kΩ (ns-scale), so
   1 µs is ~3 orders of magnitude of margin; no envelope transient survives
   into the window. This is an argument, not a measurement — if the bias
   network ever gains a slow node (a real current mirror with a large
   bypass), `tstart` must be re-derived.
6. **Single-ended, single-tone-pair, in-band only.** No blocker test, no
   out-of-band IM, no AM-PM, no P1dB. Those are separate benches.

## PVT grid and corner scope

**Full grid, no reduction**: `{typ, bcs, wcs, sf, fs} × {−40, 27, 125} °C ×
{1.62, 1.80, 1.98} V = 45 cells`, and **both phases run at every cell** —
45 S-parameter/NF/stability decks and 90 two-tone IIP3 decks (2 drive levels
× 45 cells), plus 3 extra drive levels at the nominal cell = **138 `ngspice
-b` invocations** per record.

- **Process labels**: the five-label fleet convention mapped onto
  `cornerHBT.lib`'s **three** real sections — see
  [`../README.md`](../README.md) § "Corner-label convention": `typ→hbt_typ`,
  `bcs→hbt_bcs`, `wcs→hbt_wcs`, and `sf`/`fs` **both fall back to
  `hbt_typ`** because this PDK ships no skewed HBT section. **Read `wcs` as
  this repo's `ss`-equivalent** wherever `spec/target-spec.md` names an
  `ss`-corner binding condition, and read the `sf`/`fs` rows as *duplicates
  of `typ`*, not as independent corners: `spec/target-spec.md`'s S11/S22
  rows name "fs/sf process corners (L/C mismatch)" as their binding corner,
  and **this campaign cannot exercise that corner at all** — not merely
  because the HBT sections are missing, but because the L/C mismatch it
  refers to lives in passives that are *ideal* in this netlist (next
  section). That is a real coverage gap against the spec's exercisable
  corner box, recorded here rather than papered over.
  **On the MOS side the five labels are real**, since the DR-0003 core
  landed: `cornerMOShv.lib` ships all five sections, so
  `typ→mos_tt`, `bcs→mos_ff`, `wcs→mos_ss`, `sf→mos_sf`, `fs→mos_fs` map
  straight through. The `sf`/`fs` cells are therefore **no longer bit-identical
  to `typ`** on `20260926-122301-088c734` and every record after it, the way
  they were on the two historical,
  HBT-only ones — they differ through the bias core's MOS devices while
  still sharing `typ`'s HBT section. The difference is real but *small*,
  because the DR-0003 reference is well regulated: across all nine
  (temp, VDD) pairs `I_C1` moves by ≤ 0.05 % between `typ`, `sf` and `fs`,
  and `NFmin` by ≤ 0.0001 dB. Do not read `sf`/`fs` as independent
  RF corners on the strength of that — they still carry `typ`'s HBT
  section, and the HBT is what sets the RF behaviour. The coverage gap
  above is unchanged: it is about the *passives*, which have no corner
  models at all.
- **Supply**: ±10 % around the 1.8 V nominal rail
  (`spec/decision-records/0001-bias-supply-topology.md`, status now
  **ratified** — its proposal made binding by decision record
  [0002](../../spec/decision-records/0002-target-spec-first-ratification.md)
  as the 1.80 V ± 10 % supply row). If that record's nominal changes, this
  axis changes with it.
- **Not covered**: passive corners (`cornerCAP.lib` and any inductor corner
  data) — the DUT's passives are ideal primitives with no corner models to
  sweep; mismatch/Monte-Carlo (`*_mismatch`/`*_stat` sections) — a separate
  campaign, not yet run for any row (see Model limitations item 6); and self-heating beyond what `npn13G2`'s own VBIC thermal
  network does at the stated ambient.

## Model limitations (what these numbers are NOT verified against)

1. **Every passive in the DUT is an ideal lumped primitive.** `Le = 1 nH`
   and `Lc = 5 nH` are generic SPICE `L` elements — **infinite Q, no
   series resistance, no substrate coupling, no self-resonance** — because
   SG13G2's open PDK ships **no simulatable SPICE/EM model for any on-chip
   inductor** (issue #5, upstream
   [`2AMLogic/klayout-tools#1519`](https://github.com/2AMLogic/klayout-tools/issues/1519),
   open). The 100 pF capacitors and the bias resistors are likewise generic
   ideal `C`/`R`, not `cap_cmim`/`rsil` PDK devices. **The only real PDK
   models in the DUT are the two `npn13G2` HBTs and — since the DR-0003
   core landed (PR #40) — the `sg13_hv_pmos`/`sg13_hv_nmos` devices of the
   flat-reference bias core.** Consequences, stated plainly:
   - **Gain is optimistic.** A real 5 nH load inductor at 2.44 GHz with
     Q ≈ 10 has ~7.7 Ω of series loss; the ideal one has none.
   - **NF is optimistic.** That same loss sits partly at the input (`Le`)
     and adds directly to NF; a real `Le` also shifts the optimum source
     impedance.
   - **S11/S22 are optimistic *and* mis-positioned**: a lossless reactive
     load puts |Γ| essentially on the unit circle (hence |S22| ≈ −0.004 dB),
     and finite Q both pulls it inward and moves the resonance.
   - **Stability is the most affected of all.** Inductor loss is a *damping*
     term; an infinite-Q model is the least stable case for the passive
     network and the most numerically degenerate case for k (see above).
   **No S11/S22/gain/NF/stability number in this tree is verified against
   silicon, or even against a physical passive model, until that gap
   closes.**
2. **`sf`/`fs` are not real HBT corners** in this PDK (above). On the two
   historical records that made 18 of the 45 cells numerically identical to
   their `typ` counterparts; on `20260926-122301-088c734` and every record
   after it they differ, but only
   through the DR-0003 core's MOS devices (≤ 0.05 % on `I_C1`,
   ≤ 0.0001 dB on `NFmin`) — the HBT that sets the RF behaviour is still
   `hbt_typ` in all three. They are committed as such, deliberately, rather
   than being silently dropped.
3. **Which bias network a record describes is a property of the record, not
   of this bench.** The first two records characterize DUTs whose base
   bias came from a bare `V_BE`-referenced resistive divider
   (`20260918-210908-4293920`) and from an `npn13G2` mirror reference
   (`20260921-131646-d6da30a`). Record `20260926-122301-088c734` and every
   record after it characterize the **DR-0003 flat-reference
   core** (PR #40). The measured `ic1_a`/`pdc_w` columns in each record's
   summary CSV are how you check a bias claim against the DUT that record
   actually ran — never across records.
4. **No layout, no parasitic extraction, no package/pad model.** Schematic
   netlist only.
5. **Noise**: only the devices' own VBIC noise sources plus the analytic
   source term. No 1/f corner validation (irrelevant at 2.4 GHz), no
   substrate/supply-coupled noise, ideal noiseless `VDD`.
6. **No statistical (mismatch / Monte Carlo) evidence for any RF row.**
   Gain, NF, IIP3, S11/S22 and stability (μ, k, |Δ|) are **statistically
   unmeasured**. Every record here is the deterministic 45-cell corner
   grid, and its corner spread is not a mismatch distribution. These rows
   are **not inherently non-statistical**. As "The DUT, and how it gets
   into the deck" states, bias comes from the DUT's own on-chip network,
   and the measured operating point (`I_C1`, `V_CE1`, …) is recorded
   beside every S-parameter/NF/IIP3 number. Device mismatch in the
   DR-0003 core and the HBTs moves that operating point and the HBT's own
   parameters, so it can move every RF quantity, including the S-parameters
   and therefore μ. Nothing in this tree rules out mismatch-induced RF
   spread, and the broadband μ deficit is ppm-scale (minimum 0.99999592),
   so small shifts cannot be assumed negligible. There are two separate
   gaps:
   - **Device mismatch, supported by the PDK models.** The pinned PDK's
     `hbt_*_mismatch`/`hbt_typ_stat` and `mos_*_mismatch`/`mos_tt_stat`
     sections exist for the DUT's real devices, but this bench loads only
     the nominal sections ("PVT grid and corner scope", "Not covered"). It
     has not been verified that loading them perturbs the instantiated
     devices.
   - **Passive tolerance, not covered by any existing bench.** The
     passives are ideal primitives (item 1), so `Le`, `Lc`, the 100 pF
     blocks and the bias resistors carry no tolerance. A device-mismatch run
     on this netlist would still hold them exact.

   The first statistical campaign,
   [#90](https://github.com/2AMLogic/sg13g2-lna/issues/90), is **open and
   has not been run**. As scoped, it measures only the *DC* observables
   (`I_C1`, `I_DD`, `P_dc`) at one nominal cell through
   [`../lna-bias-pvt/`](../lna-bias-pvt/README.md). It will not run this
   bench. Its result will therefore establish no RF statistical compliance
   and no full-PVT yield. The spec-level statement is
   [`spec/target-spec.md`](../../spec/target-spec.md) §"Statistical
   coverage (T1 item 6)".

## Results

See [`records/`](records/) for the append-only per-run records (twelve of
them — see "Which DUT each record describes" above). Record
`20260926-122301-088c734`'s
headline numbers are reproduced in its own `records/<record-id>.md` and
summarized against the target-spec rows in
[`../../measurements/README.md`](../../measurements/README.md) — which is
the document to read for "what does this mean for the spec".

### Headline numbers — record `20260926-122301-088c734` (DR-0003 core)

45 of 45 cells completed; **no failed cells**. Nominal cell means
typ/27 °C/1.80 V.

| Quantity | Nominal | Worst of 45 | Best of 45 |
|---|---|---|---|
| in-band \|S21\| | 11.4604 … 11.5657 dB | **10.2748 dB** (wcs/125 °C/1.62 V) | 12.3539 dB (bcs/−40 °C/1.98 V) |
| in-band S11 | −3.0657 dB | **−2.9616 dB** (bcs/−40 °C/1.98 V) | −3.2227 dB (wcs/125 °C/1.62 V) |
| in-band S22 | −0.0044 dB | **−0.0033 dB** (bcs/−40 °C/1.98 V) | −0.0059 dB (wcs/125 °C/1.62 V) |
| `nf290` (worst in-band point per cell) | 2.6559 dB | **3.7759 dB** (wcs/125 °C/1.62 V) | 1.8432 dB (bcs/−40 °C/1.98 V) |
| **`nfmin290`** (`NFmin` re-referenced to 290 K; band-low 2.4 GHz sample only; `views/20260926-122301-088c734-nfmin290.csv`) | **2.4454 dB** | **3.4239 dB** (wcs/125 °C/1.62 V) | **1.7389 dB** (bcs/−40 °C/1.98 V) |
| raw `NFmin` @ 2.4 GHz (analysis temperature; context only, not 290 K) | 2.3817 dB | 2.7275 dB (wcs/125 °C/1.62 V) | 2.0749 dB (bcs/−40 °C/1.98 V) |
| in-band μ (min) | 1.000353 | **1.000275** (bcs/125 °C/1.98 V) | 1.000404 (wcs/125 °C/1.98 V) |
| in-band k (min) | 3.824708 | **3.389937** (wcs/125 °C/1.98 V) | — |
| broadband μ (min, 10 MHz–30 GHz) | 0.999997 | **0.99999592** at 595.7 MHz (bcs/−40 °C/1.98 V) | — |
| broadband k (min) | −2.792214 | **−3.530083** at 50.1 MHz (bcs/125 °C/1.98 V) | — |
| max \|S11\| broadband | 0.813574 | **0.817548** at 10 MHz (bcs/125 °C/1.62 V) | — |
| max \|S22\| broadband | 1.0000000 | **1.00000018** at 188.4 MHz (bcs/125 °C/1.98 V) | — |
| IIP3 (2 mV/tone) | −1.4171 dBm | **−2.3219 dBm** (wcs/−40 °C/1.62 V) | +0.4979 dBm (bcs/125 °C/1.98 V) |
| `I_C1` | 3.9403 mA | **4.1511 mA** (bcs/−40 °C/1.98 V) | 3.6573 mA (wcs/125 °C/1.62 V) |
| `P_dc` | 8.4860 mW | **9.7683 mW** (bcs/125 °C/1.98 V) | 7.1866 mW (wcs/125 °C/1.62 V) |

### The three questions this re-baseline was run to answer

**1. Is the ratified `NF < 1.5 dB` row still reachable under an ideal noise
match? No — not at this operating point.** `NFmin` is the floor a lossless,
ideal source-impedance transformation would reach. Re-referenced to the
ratified 290 K (`nfmin290`; band-low 2.4 GHz sample only, not an in-band
extremum; derived in `views/20260926-122301-088c734-nfmin290.csv`), on this
DUT it is **1.7389 dB at the best cell** (bcs/−40 °C/1.98 V), **2.4454 dB
nominal**, **3.4239 dB at the worst cell** (wcs/125 °C/1.62 V). That is
**0.239 / 0.945 / 1.924 dB above the ratified 1.5 dB bar** respectively,
and **0 of 45 cells** have `nfmin290 < 1.5 dB`. (An earlier version of this
paragraph quoted the raw analysis-temperature `NFmin`, 2.0749 / 2.3817 /
2.7275 dB, and gaps of 0.575 / 0.882 / 1.228 dB against the bar. That mixed
reference temperatures. The conclusion does not change.) Since no passive matching network can take NF *below*
`NFmin` — and a real, finite-Q one lands above it — the NF row cannot be
met by matching alone here. The historical `20260918…` record's argument
("~1.1 dB of the present NF is the absent noise match", `NFmin` 0.600 dB
best / 0.751 dB nominal) was an argument **about a different circuit** and
does not transfer. Two secondary facts make the same point from the other
side: the nominal `nf290 − nfmin290` gap, both at 290 K and both at the
2.4 GHz band-low sample, is now only **0.2105 dB** (range 0.1043 … 0.3520 dB
over the 45 cells; the earlier mixed-reference figure was 0.274 dB, and the
historical ~1.1 dB was a different circuit) — i.e. the DR-0003 core already sits close to its own noise
optimum, so there is very little left for a matching network to recover —
and `nf290` itself is **2.6559 dB nominal**, 1.16 dB over the bar. **This
is a measurement, not a spec verdict**: nothing ratified is touched here,
and the row's reachability is now a bias-point/device-sizing question as
much as a matching question (#27).

**2. Does the in-band μ < 1 residue persist? No — it is retired.**
**0 of 45 cells** have in-band μ < 1 (worst **1.000275**, bcs/125 °C/
1.98 V), and in-band k is now positive everywhere (min 3.3899). On the
`20260918…` record it was 40 of 45. **The broadband residue does persist**:
45 of 45 cells dip below 1 somewhere in 10 MHz–30 GHz, minimum
**0.99999592** (−4.1 ppm) at 595.7 MHz, bcs/−40 °C/1.98 V. The amplifier is
still *conditionally*, not unconditionally, stable by the ratified
metric — the failure has simply moved entirely out of band.

**3. Does the `|S22| > 1` residue persist? Yes, at raw precision — and the
"0 of 45" reading is a rounding artefact, stated here rather than
inherited.** The summary CSV records `s22_mag_broadband_max` to six
decimals, which rounds this record's maximum to `1.000000`; counting from
that column gives "0 of 45". Counting from the raw 140-frequency
`corners/*.stability.dat` tables instead gives **45 of 45 cells with
\|S22\| > 1, maximum 1.00000018 (+0.18 ppm)** at 188.4 MHz,
bcs/125 °C/1.98 V. For comparison, re-counted the same way: the
`20260918…` record is 31 of 45 at +3.71 ppm and the `20260921…` record is
45 of 45 at +0.17 ppm. So the residue **shrank ~20× in magnitude** versus
the original record and did **not** disappear. At 0.18 ppm it remains
indistinguishable from the numerical resolution of a lossless port, so
issue #27's disposition is unchanged: re-check once a *lossy* inductor
model exists, do not dismiss. (Re-checked 2026-11-17 with the lossy model:
closed as understood-and-damped — the excess is real negative resistance,
not solver round-off, and the committed Q ≈ 10 loss removes it; see
[`records/issue-27-matched-pvt-verdict.md`](records/issue-27-matched-pvt-verdict.md)
§"The `|S22| > 1` anomaly".)

**Known wart in the issue-27 probe decks (cosmetic, ngspice-47):** the three
committed probe decks under
[`netlist-snapshots/issue-27-s22-anomaly-probe/`](netlist-snapshots/issue-27-s22-anomaly-probe/)
have as the last `print` in their `.control` block
`print frequency[maxindex(m22)] frequency[maxindex(m11)] frequency[minindex(mu)] frequency[minindex(k)]`
(followed only by `wrdata` and `quit`), and `maxindex`/`minindex` do not
exist in ngspice-47 — that line errors non-fatally in each of the three
committed logs (`Error: no such function as maxindex`, once per log). The
analysis itself completes, and ngspice-47 treats the unknown-function error
as non-fatal and continues, so the following `wrdata` still writes all 9911
rows and every quoted probe number is in the committed artifacts, and the
decks are intentionally left as run (`../README.md` §"Append-only rule").
Do not use `maxindex`/`minindex` in new decks: take the probe frequency
attributions from the committed `.table.txt` sweeps, where all four are
exact (lossless: max `|S22|` @ 2.28823e9, μ min @ 2.41407e9, k min @
4.69353e8, max `|S11|` @ 1e7; lossy, both cells: max `|S22|`, μ min and
max `|S11|` all @ 1e7, k min @ 3.00262e9; all in Hz).

Per-artifact layout of a record `<record-id>`:

| Path | Content |
|---|---|
| `records/<record-id>.md` | human-readable record: bench definitions, PVT grid, PDK/ngspice versions, DUT sha256, headline numbers |
| `records/<record-id>-sparam.csv` | one row per (PVT cell × in-band frequency): S11/S21/S12/S22 (dB and linear), k, μ, \|Δ\|, NF, NFmin |
| `records/<record-id>-iip3.csv` | one row per (PVT cell × drive level): P_in, P_out, P_IM3, gain, IIP3, OIP3, DFT cross-check, IM3/IM5 margin, FFT parameters |
| `records/<record-id>-summary.csv` | one row per PVT cell: operating point, worst-case in-band S-params/NF, in-band and broadband k/μ/\|Δ\| minima with the frequency each occurs at, negative-resistance check, IIP3 at both drive levels, IM3 slope |
| `views/<record-id>-nfmin290.csv` | separately generated, PDK-free view (issue #181): per PVT cell, the raw analysis-temperature `NFmin` at 2.4 GHz re-referenced to 290 K, with source record ID, analysis/reference temperatures and the same-frequency `nf290 − nfmin290` gap; the record's own CSVs are never rewritten |
| `netlist-snapshots/<record-id>/*.spice` | the exact generated deck for every point |
| `corners/<record-id>/*.log` | raw `ngspice -b` output for every point |
| `corners/<record-id>/*.inband.dat` | raw complex in-band S-parameters + k/μ/\|Δ\|/NF/NFmin |
| `corners/<record-id>/*.nf290.dat` | raw 290 K / 300.15 K NF over the in-band grid (issue #134; absent from historical three-point records) |
| `records/<record-id>-nf290.csv` | the same table, one row per (PVT cell x NF frequency) (issue #134 onward) |
| `corners/<record-id>/*.stability.dat` | raw broadband k/μ/\|Δ\|/\|S11\|/\|S21\|/\|S22\|, 140 frequencies |

## Regenerating

```bash
export PDK_ROOT=/path/to/ihp-open-pdk   # parent dir containing ihp-sg13g2/
export PDK=ihp-sg13g2
sim/lna-characterization/run_lna_sweep.sh
```

Requires `ngspice` (≥ 46), `python3`, **and the OSDI device models** — build
or check them with [`../tools/build-osdi.sh`](../tools/build-osdi.sh) (see
[`../README.md`](../README.md) §"OSDI device models"). The OSDI requirement
is new as of the DR-0003 core: `npn13G2` is still a native ngspice VBIC
model needing no compile step, but the committed DUT now also instantiates
`sg13_hv_pmos`/`sg13_hv_nmos` (PSP103.6 via OSDI), so both `cornerMOShv.lib`
and the `.osdi` binaries must be present or the runner refuses to start.
Still **no** xschem and no `klt`. A full run is 138 `ngspice -b`
invocations; `LNA_SWEEP_JOBS=<n>` sets how many run concurrently (default
`min(6, ncpu/3)`). Each point writes only its own files, so the numbers are
identical at any concurrency — set `LNA_SWEEP_JOBS=1` to prove it (record
`20260926-122301-088c734` was run that way, on a shared host).

Each run mints a **new** `<record-id>` (`<UTC date>-<UTC time>-<short git
sha>`); nothing under an existing `records/`, `corners/` or
`netlist-snapshots/` is ever edited or deleted (`../README.md` §"Append-only
rule").

**Plumbing check without a full campaign**: `LNA_SWEEP_SMOKE=1
sim/lna-characterization/run_lna_sweep.sh` runs the identical flow over the
single nominal cell in ~1 min (measured 58 s on the host that produced
record `20260926-122301-088c734`). A smoke record is a real record but is *not* a
PVT campaign — do not commit one as evidence.

**Re-deriving the CSVs from the committed raw logs alone** (no ngspice, no
PDK install needed) — this is how a reviewer checks that the committed CSVs
really are what the committed logs say:

```bash
sim/lna-characterization/parse_lna_sweep.py \
  --corners-dir sim/lna-characterization/corners/<record-id> \
  --sparam-csv /tmp/check-sparam.csv \
  --iip3-csv   /tmp/check-iip3.csv \
  --summary-csv /tmp/check-summary.csv
diff /tmp/check-summary.csv sim/lna-characterization/records/<record-id>-summary.csv
```

**Expected-point coverage (issue #116).** Every new run writes
`records/<record-id>-expected-points.txt` (the exact grid the runner
selected: smoke mode, and the nominal-only extra drive levels, are reflected;
only the `AMPS_GRID` pair is a mandatory `pair`) and, after reduction,
`records/<record-id>-coverage.json` (expected / completed / missing / failed
point IDs, plus broken drive pairs). The record's `Coverage` line cites the
result; a partial inventory is stated as "PARTIAL INVENTORY ... NOT a full
campaign" and the runner exits 1. To re-check standalone:

```bash
sim/lna-characterization/parse_lna_sweep.py --corners-dir ... \
  --sparam-csv ... --iip3-csv ... --summary-csv ... \
  --manifest records/<record-id>-expected-points.txt \
  --coverage-json /tmp/check-coverage.json [--strict]
```

Without `--strict` the reduction is diagnostic (exit 0, sidecar marked
`partial`). With `--strict` the exit is 0 when complete, else 16 plus a
bitmask: 1 = expected log absent, 2 = log truncated / wrdata missing,
4 = a mandatory IIP3 drive pair not intact. Records without a manifest
(all historical ones) replay exactly as before and establish no
completeness.

## Inductor-loss variants (issue #56)

`Le` and `Lc` in the committed netlist are ideal, which is the most optimistic
case for gain and NF and the most degenerate for stability (see "Model
limitations" item 1). Issue #56 adds a **bench-side** way to swap in lossy
models without touching `design/` or `spec/`: every variant netlist is
generated into `netlist-snapshots/<record-id>/` from the verbatim
`design/netlist/lna.spice` plus one marked `VARIANT EDIT`.

### The EM model and its provenance

`../models/sg13g2_inductor_em.spice` is a **byte-identical stamped copy** of
`2AMLogic/sg13g2-vco`'s `sim/inductor-model/sg13g2_inductor_em.spice`, an
openEMS (FDTD) extraction of the PDK's own `inductor2` PCell fitted to a lumped
subcircuit. Repo, path, full commit sha and sha256 are in
[`../models/SOURCE.md`](../models/SOURCE.md); the master lives in `sg13g2-vco`
and the copy is **not to be edited here**. `../models/check_sources.sh`
verifies the recorded sha256 (exit 0 match, 1 mismatch) and
`run_lna_variant.sh` runs it first.

`Lc` (5 nH) becomes `XLc vdd outn vss inductor w=6.10u s=3.29u d=110.11u
nr_r=5` -- the sibling's 5-turn extraction geometry (5.05 nH, series
resistance 6.69 ohm per the issue), `sub` tied to `vss`, `mc_rsh = mc_rsub =
1`. Probed in isolation with the far terminal and `sub` grounded, ngspice
gives at 2.44175 GHz Z = 9.96 + j84.7 ohm, i.e. Im(Z)/(2 pi f) = 5.52 nH and
**Q = Im/Re = 8.5** (the series-R-only bound is ~11; substrate loss takes the
rest). That is the number a matching network may assume for `Lc`: Q ~ 8.5 at
2.44 GHz, typical process, 27 C, one-port to ground.

`Le` (1 nH) is a geometry the EM extraction did **not** cover, so per the issue
the stated fallback is used: a **resistance sweep bracketing Q = 5 to 20**.
(Re-checked 2026-11-14: the worker's `klt` is now `0.9.2.dev1022+g2a9c52b27ce7`,
so klayout-tools#2729/#2730 *are* available and the earlier
"no `klt` with #2729" reason has lapsed. The bracket is kept for a different
reason: `klt mom` solves a **drawn layout**, and this repo has no drawn 1 nH
candidate to solve -- `layout/lna_core/lna_core.gds` contains no inductor cell.
Drawing one is layout work outside this issue; until it exists there is no
geometry for a `mom` solve to act on.)
`Le e1 vss 1n` becomes `Le e1 le_x 1n` + `Rle le_x vss R` with R = 2 pi f L / Q
at f = 2.44175 GHz: 0.767 ohm (Q=20), 1.534 ohm (Q=10), 3.068 ohm (Q=5). A
constant R is a DC-resistance model: it has no skin effect, no substrate loss
and no self-resonance, and its Q rises linearly with frequency.

| Variant | `Lc` | `Le` |
|---|---|---|
| `ideal` | ideal 5 nH | ideal 1 nH |
| `lc_em` | EM 5-turn model | ideal |
| `le_q20` / `le_q10` / `le_q5` | ideal | 1 nH + series R, Q = 20 / 10 / 5 (shifts bias -- see "Bias confound") |
| `lc_em_le_q10` | EM 5-turn model | 1 nH + series R, Q = 10 (shifts bias) |
| `matched` | the committed `design/netlist/lna.spice`, verbatim, no variant edit | |

### How the campaign runs (and why it is not `run_lna_sweep.sh`)

`run_lna_variant.sh` + `lna_variant_campaign.py` express the same 45 PVT cells
(corner_label x {-40, 27, 125} C x VDD {1.62, 1.80, 1.98} V, same
label -> `cornerHBT`/`cornerMOShv` section map, `gmin = 1e-10`) as `klt sim`
**corners requests**, because on the Loom dispatch workers a multi-corner grid
goes to the Spot batch fleet (`KLT_SIM_BACKEND=batch`) rather than being
hand-launched on the shared host. `klt sim` owns the single `.control` block
and runs **one analysis per request**, so each variant is four requests:

| Request | Analysis (50 ohm ports) | Measurements |
|---|---|---|
| `<v>_op` | `op` | DC operating point: `ic1`, `ic2`, `ib1`, `ve1`, `vbe1`, `vce1`, `vce2`, `idd`, `pdc`. Added so a variant's gain/NF delta can be attributed -- see "Bias confound" below |
| `<v>_sp_band` | `sp lin 11 2.4e9 2.4835e9 1` | |S21|, |S11|, |S22| mid-band and worst-in-band; mu, k in-band; ngspice two-port NF and NFmin |
| `<v>_sp_stab` | `sp dec 40 1e7 3e10` | mu min and #points mu < 1 and the lowest/highest such frequency; k min; max |S11|, max |S22|; #points |S22| > 1 + 1e-6; since issue #679 also the determinant magnitude \|Δ\| = \|S11·S22 − S12·S21\| at every one of the 140 points (`delta_mag_f000`..`f139`) with its per-cell extrema, and the four complex S-parameters with ngspice's mu, k and frequency at four anchor points (see "Matched-DUT broadband \|Δ\|" below) |
| `<v>_noise` | `noise v(nfout) vin lin 11 2.4e9 2.4835e9` (`--nf-npts`/`LNA_NF_NPTS` for a denser odd grid) | NF at T0 = 290 K at every grid point (`nf290_db_f00`..), lo/mid/hi cross-checks, and the sampled maximum; the reducer adds the worst sample's frequency (Rs, RL noiseless, source noise re-added analytically, as in "Noise figure" above) |

Differences from `run_lna_sweep.sh` to keep in mind: one DUT copy per netlist
(the original runs two copies in one deck); the stability sweep reported no
|Delta| before issue #679 and now retains it at every sweep point (the
committed `sp_stab` reports of the 2026-11 slices and the item-5 envelope
predate that change and carry none); and the NF at 290 K is the 11-point
in-band grid (issue #134; was
three-point lo/mid/hi before), with the "worst" taken over the sampled points
-- a sampled maximum, not a continuous-band bound. The DC operating point **is**
re-recorded, by the `<v>_op` request above (it was not before this record).

**Submission.** On the batch backend the whole set goes out in one
`klt sim --batch-set` invocation (`--max-in-flight`, default 7, bounds how many
run on the fleet at once; `LNA_VARIANT_MAX_IN_FLIGHT` overrides it), with
`--wait-for-capacity 600` and `--capacity-retries 3` so a vCPU-budget refusal
backs off instead of failing the step. Submitting one request at a time instead
serialises the fleet's ~2 min per-job launch behind all 28 requests. Each
member's own `report.json` is copied to the same
`corners/<record-id>/<variant>_<analysis>.report.json` path the serial loop
writes, so the reducer, the coverage validator and the record provenance cannot
tell the two submission paths apart. Set mode forces backend `batch` and never
falls back to local ngspice; a non-zero member exit is reported as a failed
request even when the set as a whole returns 0.

At the nominal cell the `ideal` variant through this harness reproduces
the existing record `20260926-122301-088c734` (ngspice-47 local probe):
|S21|max 11.5657 dB (same), |S11| worst -3.0657 dB (same), k in-band min
3.824708 (3.82470763), mu in-band min 1.000353, NF(290 K, band lo) 2.6559 dB
(same). The 45-cell ideal-vs-lossy record is committed -- see
"The 45-cell record" below.

### Bias confound in the `le_q*` variants (read before quoting their deltas)

The `le_q*` variants model `Le`'s loss as a **series** resistor, `Le e1 le_x 1n`
+ `Rle le_x vss R`. An ideal inductor is a DC short, so that resistor carries
Q1's DC emitter current (~3.9 mA): it adds real emitter degeneration that the
mirror reference Q3 does not see, and so it **moves the bias point as well as
adding RF loss**. The shift is not small -- at the nominal cell `le_q10` runs
I_C1 about 12 % below `ideal` -- and it is invisible in the S-parameter and
noise reports, which carry no OP measurement.

This is why each variant now also has an `<v>_op` request. The record's
`-compare.csv` carries `d_ic1_a`, `ic1_pct`, `d_ve1_v`, `d_vce1_v` and `d_idd_a`
beside the RF deltas, and the generated headlines print an explicit **bias
attribution** line per variant: either "I_C1 within +/-0.05 % of `ideal` at
every cell -- the deltas above are inductor loss" or "I_C1 shifts up to X % vs
`ideal` ... the RF deltas above are NOT inductor loss alone". The `ic1_pct`
column and headline use the same per-cell shift. Each side needs a successful,
unique operating-point cell with one finite I_C1 measurement. The `ideal`
current must also be nonzero and the percentage finite. These rules apply to
every reported variant, regardless of which variants were selected for coverage.
A cell without a comparable pair has a blank `ic1_pct`. A measured shift
at or beyond +/-0.05 % still triggers the warning when other cells have blank
percentages. If only part of the grid is comparable and every measured shift
is within the bound, the headline gives the comparable-cell count and says
"Full-grid bias attribution unavailable". If the ideal baseline is usable but
there are no comparable pairs, the headline reports zero comparable cells
(issue #563).

**Consequence for reading this record**: `lc_em` changes `Lc`, which sits in the
collector branch, and its loss resistance costs collector-branch DC headroom
rather than emitter degeneration; the `le_q*` deltas, by contrast, are the sum
of an inductor-loss effect and a bias-point effect and must not be quoted as
"the cost of finite Le Q" without the `ic1_pct` column beside them.

A bench that wants RF loss **without** the bias shift should put the loss
resistor in **parallel** with `Le` (R = Q*omega*L = 153 ohm for Q = 10 at
2.44175 GHz), which carries no DC current; that is the approach the #186 bench
takes, and it holds I_C1 at 3.938-3.943 mA across its candidates. Adding a
parallel-loss variant here is deliberately left to a separate issue -- this
record's job is to characterise the committed topology and quantify the
confound, not to redesign the degeneration bench.

### Limits of the EM model (restated from its own header)

1. Three geometries were extracted (1, 4, 5 turns). Away from them the model
   is the analytic model times an EM correction extrapolated from the nearest
   turn count; nothing validates that extrapolation. The 5-turn device used
   here is one of the three extracted geometries.
2. One process point (typical metal and substrate conductivity) and **one
   temperature**. All corner and temperature dependence is inherited from the
   analytic model's `mc_rsh`, `mc_rsub` and `tc1` scaling: it is an EM level
   with analytic scaling, not an EM corner. In this campaign `mc_rsh` and
   `mc_rsub` are held at 1.0 in every PVT cell; only the `tc1` temperature
   coefficient moves with the cell temperature. Passive-process corners are
   therefore **not** exercised.
3. Not silicon: no measured device backs any of it.
4. Specific to this use: `Le` has no EM model (series-R bracket only); the
   `Cin`, `Cout` and bypass capacitors and the bias resistors stay ideal.
   The sibling's own accuracy note: fit residual 0.18 % (1 turn) to 0.9 %
   (4 turns) rms on the series impedance.

### The 45-cell record (executed 2026-11-14, record `20261114-025351-7a54cc2`)

The campaign ran on the Spot batch fleet and is committed:
`records/20261114-025351-7a54cc2{.md,-summary.csv,-compare.csv,.pdk-provenance.json}`
plus the netlist/request snapshots in
`netlist-snapshots/20261114-025351-7a54cc2/`. Coverage is **COMPLETE**: 6
variants x 4 analyses x 45 cells, 45/45 valid cells in all 24
(variant, analysis) pairs, 0 validation issues, 270 summary rows. Reproduce with

    LNA_VARIANTS=ideal,lc_em,le_q20,le_q10,le_q5,lc_em_le_q10 \
      sim/lna-characterization/run_lna_variant.sh

**What is committed, and what is not.** The record proper (`.md`, both CSVs,
`.pdk-provenance.json`), every generated netlist and `klt sim` request under
`netlist-snapshots/<id>/`, and from `corners/<id>/` the three small reduction
and provenance files (`set-report.json` -- the `--batch-set` envelope, which
carries all 24 job ids -- plus `headlines.md` and `coverage.json`). The 24
per-request `*.report.json` (6.1 MB) and the per-corner decks/logs under
`corners/<id>/set/` are **retained on the runner host but not committed**, the
same convention `sim/lna-core-envelope/` follows for its full campaign (only
its 1-cell gate record is committed). Nothing in the record depends on them:
the record `.md` quotes each request's job id, instance type, runner `klt`
version, state, status and corner count, and the CSVs carry every
variant x cell x measurement. Re-running the command above regenerates them.

Runner provenance (per request, in the record `.md`): client
`klt 0.9.2.dev1022+g2a9c52b27ce7`, runner `klt 0.9.0`,
`runner_compatibility: match`, every job `state: done` / `exit_code: 0` on
`aws-batch-fleet` (`m7i.4xlarge`/`c7i.4xlarge` spot), runner ngspice-47. The
earlier `batch_runner_version_mismatch` block (runner image `klt 0.5.0`,
2026-10-08, klayout-tools#2851/#3676) is cleared.

**What finite Q costs, and where mu < 1 remains.** Only `lc_em` is quoted as a
loss cost: its I_C1 is within 0.01 % of `ideal` at every cell, so its deltas are
inductor loss. The `le_q*` deltas are **not** quoted as loss, because the series
loss resistor also moves the bias point (see "Bias confound" above).

| Variant | I_C1 vs ideal | d mag(S21) mid [dB] | d NF290 mid [dB] | mu_min | max mag(S22) | cells with any mu < 1 point |
|---|---|---|---|---|---|---|
| `ideal` | -- | -- | -- | 1.00000 | 1.00000 | **45 / 45** (2644 of 6300 swept points) |
| `lc_em` | -0.01 % | **-0.117 to -0.286** | **+0.022 to +0.058** | 1.01335 | 0.98574 | **0 / 45** |
| `le_q20` | -4.4 to -9.0 % | -0.303 to -0.366 (confounded) | +0.053 to +0.087 (confounded) | 1.00000 | 1.00000 | 45 / 45 |
| `le_q10` | -8.4 to -16.1 % | -0.610 to -0.729 (confounded) | +0.105 to +0.171 (confounded) | 1.00000 | 1.00000 | 45 / 45 |
| `le_q5` | -15.2 to -26.9 % | -1.222 to -1.439 (confounded) | +0.205 to +0.331 (confounded) | 1.00000 | 1.00000 | 45 / 45 |
| `lc_em_le_q10` | -8.4 to -16.1 % | -0.728 to -1.013 (confounded) | +0.130 to +0.234 (confounded) | 1.01334 | 0.98575 | 0 / 45 |

Worst cell for the `lc_em` gain and NF cost is `wcs/125C/1.62V`; for the
`le_q*` deltas it is `bcs/125C/1.98V`. `mu_min` / `max |S22|` are over
10 MHz-30 GHz at 140 swept points per cell, reduced over all 45 cells.

**The answer #27 was waiting for.** With `Le` and `Lc` ideal, every one of the
45 cells has mu < 1 somewhere in 10 MHz-30 GHz and `max |S22|` is 1.00000 --
the degenerate on-the-unit-circle condition that makes k ill-conditioned.
Replacing **`Lc`** with the EM-extracted 5-turn model removes it completely:
0 of 45 cells retain any mu < 1 point, `mu_min` rises to 1.01335 and
`max |S22|` falls to 0.98574 (mid-band `|S22|` -0.0035 -> -0.7465 dB). Making
**`Le`** lossy does not: `le_q5` still shows mu < 1 at all 45 cells. The
ill-conditioning lives in the collector/output branch, so it is `Lc`'s Q that
resolves it and `Le`'s Q is irrelevant to it. Cost of that resolution, at the
worst cell: 0.286 dB of gain and 0.058 dB of NF.

Two precision notes. (1) `n_s22_gt1` is **0 for every variant**, including
`ideal`: with the 1e-6 tolerance this bench uses, ideal-`Lc` `|S22|` reaches
1.000000 but is not strictly greater, so the #27 observation is reproduced here
as *marginal / on-circle*, not as a true `|S22| > 1`. (2) mu < 1 point counts
are raw swept frequency points (140 per cell, `sp dec 40 1e7 3e10`), as the
issue asks; they are a count of sampled points, not a bandwidth.

### The `matched` variant does not converge (reported to #27, not fixed here)

`VARIANTS` also carries `matched`, the committed `design/netlist/lna.spice`
(the #27 matching network) inlined verbatim. It is **not** part of this record:
a first run of the full 7-variant set (2026-11-14, discarded) failed all four
`matched` requests with the DUT's **DC operating point not converging at 18 of
the 45 cells** -- `singular matrix: check node xa.xout` (`xb.xout` in the noise
netlist), then `Dynamic gmin stepping failed` and an aborted transient op. The
18 cells are a physical pattern, not noise: every 125 C cell (5 labels x 3
supplies) plus all three `bcs`/27 C supplies. It fails identically in the `op`
request, so it is a bias-solution failure, not an analysis artifact. That is a
property of the matched netlist, which this issue must not change (#56 "Out of
scope": designing the matching network is #27), so it is reported there rather
than worked around here. Running `LNA_VARIANTS=matched` reproduces it.

### Report reduction, coverage validation and the ideal-baseline row summary (issue #87)

`lna_variant_campaign.py summarize` validates the `klt sim` reports before it
reduces them. The expected grid (5 corner labels x 3 temperatures x 3 supplies
= 45 cells) and the per-analysis measurement names are derived from the same
constants/`measurements()` the generator uses; `--grid smoke` expects the
single nominal cell instead (labelled SMOKE, not a PVT result). Each
(variant, analysis) report is validated separately, with distinct diagnostics
for `missing_report`, `unreadable_report`, `missing_cell`, `duplicate_cell`
(excluded, never silently replaced), `unexpected_cell`, `failed_cell` (non-ok
status or error field), `missing_measurement` (absent or null) and
`non_finite_value` (NaN/Inf/non-numeric). `--variants a,b` selects which
variants must be complete (default: `ideal` plus any variant with a report).

Any issue makes `summarize` exit 2 (after still writing the CSVs, headlines and
an issue list for diagnosis), labels the headlines `COVERAGE INCOMPLETE`, and
makes `run_lna_variant.sh` exit 1 at the end; the wrapper no longer masks the
reduction (`|| true` removed) and still writes reports, logs and the record,
including the failed-request provenance. Optional `--coverage-json` writes a
deterministic machine-readable summary (no timestamps).

Since issue #679 the generator requests the |Δ| trace. Historical reports
whose report-level measurement summaries and
`coverage.measurements_declared` record the exact eleven-measurement request
still replay against those eleven measurements. A missing per-cell sample
cannot select that historical measurement list. For a trace request each
`sp_stab` cell is held to its full trace before it counts:
`delta_mag_max`/`delta_mag_min` must equal the extrema of the 140 retained `delta_mag_f*` samples, `n_pts` must be 140, ngspice's reported
anchor frequency must equal the grid point (point *i* at 10 MHz·10^(i/40)),
and at each anchor point |Δ| re-derived from the four retained complex
S-parameters must equal ngspice's own sample — `inconsistent_delta_extrema`,
`stab_point_count_mismatch`, `stab_frequency_grid_mismatch` and
`delta_not_reproducible` are the issue kinds. A cell carrying trace
measurements under a historical declaration fails with
`unexpected_stab_trace`. `--stability-csv` (the runner
always passes `records/<record-id>-stability.csv`) writes one row per cell
and sweep point: |Δ| everywhere, the S-parameters, ngspice's mu/k/frequency
and the re-derived |Δ|/mu/k at the anchor points. When the reduction has
zero valid trace cells, it removes any previous CSV at the supplied output
path. `--analyses` (the runner's `LNA_ANALYSES`) selects the analyses to
validate and reduce, including when other reports are present in the input
directory. The headlines describe the selected replay scope, and the summary,
comparisons and coverage use that same selection.

For the `ideal` baseline the summary lists, per ratified row of
`spec/target-spec.md`, the measurement, its frequency sampling, port convention,
target, worst-cell identity (ties: first cell in canonical grid order) and
valid/expected cell counts:

| Row | Measurement | Reduction | Target (strict) |
|---|---|---|---|
| Gain | `sp_band.s21_db_min` | min over cells | > 15 dB |
| S11 | `sp_band.s11_db_worst` | max over cells | < -10 dB |
| S22 | `sp_band.s22_db_worst` | max over cells | < -10 dB |
| Stability | `sp_stab.mu_min` (10 MHz-30 GHz) | min over cells | > 1 |
| NF (T0 = 290 K) | `noise.nf290_db_worst` | max over cells | < 1.5 dB |

Equality fails a strict target. A row with fewer valid cells than expected is
`NOT EVALUATED`, never pass/fail. Disclosed limits: NF290 is sampled on a
finite in-band grid (11 points by default since #134), not the continuous
band; ngspice sp NF/NFmin are distinct from the T0 = 290 K value; two-tone
IIP3 is not measured by these requests (the DC operating point now is, by the
`op` request); supply and band are configured
conditions, not measured compliance; numeric agreement on sampled cells is
not matched physical performance, complete spec compliance, signoff or T1
item 5.

The unit tests use synthetic reports labelled as fixtures; they are not
circuit evidence. The real 45-cell record now exists and is committed -- see
"The 45-cell record" above for its id, coverage and runner provenance.

### Nominal-cell probe (not a PVT record)

`LNA_VARIANT_SMOKE=1 sim/lna-characterization/run_lna_variant.sh` runs every
variant at the nominal cell only (typ / 27 C / 1.80 V). It is a plumbing check
and **not** a PVT campaign; its output is deliberately not committed as a
record. It goes to the fleet like any other run; add
`LNA_VARIANT_BACKEND=local KLT_NGSPICE_BINARY=<ngspice>=46` to force it local
instead (the PDK's PSP103 OSDI builds target OSDI v0.4, so a local run needs
ngspice >= 46; this worker now has ngspice-47 on `PATH`). Read its numbers as
one operating point of one process, with all the limits above. For a real
result use the committed 45-cell record instead.

## Matched-DUT two-tone IIP3 (issue #337)

Issue #27's Test Plan owes a post-match IIP3 re-measure on the RATIFIED
protocol, and `spec/target-spec.md`'s IIP3 row binds its number "after #26
(bias) and #27 (matching) re-measurement on this exact protocol". Record
`20261117-040629-30d1235a` is that measurement: the two-tone transient bench
of §IIP3 (template unchanged — the deck `run_lna_iip3.sh` generates
reproduces the template's `.control` sequence line for line) on the committed
matched DUT, across the full 45-cell PVT box, at two drive levels per cell
(so the 3:1 IM3 slope is *checked* at every cell, not assumed at one) plus
the nominal cell's 0.5/4/8 mV extras for the 24 dB drive range.

**Cold start** (same conventions as every runner in this directory):

```bash
export PDK_ROOT=/path/to/ihp-open-pdk PDK=ihp-sg13g2
sim/lna-characterization/run_lna_iip3.sh
```

What it runs (six `klt sim` requests on the Spot batch fleet; see
`lna_variant_campaign.py gen-iip3`): `matched_op` (the 45-cell DC bias join,
so `I_C1` sits beside every number the record quotes),
`matched_iip3_a1mv`/`_a2mv` (the ratified two-level pair at every cell) and
`matched_iip3_a0p5mv`/`_a4mv`/`_a8mv` (nominal cell only). Each IIP3 deck
carries the template's sequence — op + OP echo, `tran 4e-12 1.26214e-06
1e-06 4e-12`, `linearize v(rfout) v(vin)` + NPTS echo, the coherent-DFT
projection + DFT echo, `fft` — rendered from the template's own `.control`
block by `gen-iip3` (never restated in Python; a template edit therefore
reaches the fleet request, and generation fails if the block's boundaries or
a placeholder cannot be resolved) and carried through klt sim as the analysis
command sequence, with the FFT bin magnitudes (`mag(v(rfout))[640]` and
friends) as `measurements[].expr` read in the spectrum plot the template's
own `fft` leaves current. The FFT (primary) and the DFT projection
(cross-check) IIP3 of every point are both committed
(`iip3_dbm`, `iip3_dbm_dft_crosscheck`, agreement `dft_fft_iip3_agreement_db`).

**Reduce/replay without ngspice** (the committed reports + per-corner logs
are sufficient — this is how a reviewer checks the committed CSVs):

```bash
sim/lna-characterization/lna_variant_campaign.py summarize-iip3 \
  --corners-dir sim/lna-characterization/corners/<record-id> \
  --iip3-csv /tmp/check-iip3.csv \
  --summary-csv /tmp/check-iip3-summary.csv \
  --headlines-md /tmp/check-iip3-headlines.md \
  --op-report sim/lna-characterization/corners/<record-id>/matched_op.report.json \
  --s11-csv sim/lna-characterization/records/20261106-054735-64b37ae-summary.csv,sim/lna-characterization/records/20261116-022647-eacd53a-summary.csv,sim/lna-characterization/records/20261116-023212-eacd53a-summary.csv
diff /tmp/check-iip3-summary.csv sim/lna-characterization/records/<record-id>-iip3-summary.csv
```

The reducer applies the README's IM3-slope validity policy (3 ± 0.15 on each
cell's two-level pair; a cell outside it contributes **no accepted
intercept** — raw per-point values stay in the CSV) and converts to the
device-plane figure with the matched DUT's own per-cell mid-band |S11| from
the three committed present-dut slices (the mismatch term
`−10·log10(1−|S11|²)` is a property of *this* DUT, ≈ +0.24…+0.32 dB — not the
+2.96 dB of the unmatched DR-0003 core, and not the ≈ +8.9 dB of the
placeholder-divider DUT). **The IIP3 numeric row stays DRAFT**: this record
supplies the number the spec row names, nothing more; binding it (or relaxing
it) requires a decision record of its own. A single-cell plumbing check runs
with `LNA_IIP3_SMOKE=1` — same "not a PVT campaign, do not commit" rule as
every smoke mode here.

## Matched-DUT broadband |Δ| (issue #679)

The ratified Stability row names |Δ| = |S11·S22 − S12·S21| as a reported
quantity beside μ and k over the 10 MHz–30 GHz sweep, and every broadband
report of the matched DUT — the three #27 slices and the item-5 envelope —
reported `mu_min`, `k_min`, `s11_mag_max` and `s22_mag_max` without it. Record
`20261221-193859-cbf1fdf6` is that measurement: the campaign's `sp_stab`
bench with its measurement list extended to retain |Δ| at each of the 140
sweep points, on the committed matched DUT, across the full 45-cell PVT box,
as one `klt sim` job on the Spot batch fleet. The deck is byte-identical to
the slices' `matched_sp_stab.spice`, and the eleven measurements the slices
carried come back exactly equal at all 45 cells, so the |Δ| evidence sits
beside the same μ, k, max |S11| and max |S22| values the spec row cites.
[`records/issue-679-matched-dut-determinant.md`](records/issue-679-matched-dut-determinant.md)
is the evidence record: the per-cell table, the trace, the anchor-point
re-derivation and every solver warning.

**Cold start** (the same conventions as every runner here; `LNA_ANALYSES`
runs and reduces only the named analyses, `LNA_VARIANTS` only the named
variant — the record's claim names both subsets):

```bash
export PDK_ROOT=/path/to/ihp-open-pdk PDK=ihp-sg13g2
LNA_VARIANTS=matched LNA_ANALYSES=sp_stab sim/lna-characterization/run_lna_variant.sh
```

What it measures beyond the slices' eleven quantities: `delta_mag_f000` …
`delta_mag_f139` = `mag(s_1_1*s_2_2 - s_1_2*s_2_1)[i]` (ngspice's own |Δ|
at point *i*, 10 MHz·10^(i/40)); `delta_mag_max`/`delta_mag_min`; and at
four anchor points — 0 (the sweep floor, where `mu_min` and `s22_mag_max`
sit), 95 and 96 (the two grid points either side of the ratified band) and
139 (the sweep ceiling) — the four complex S-parameters with ngspice's
`mu_f<i>`, `k_f<i>` and `f<i>_hz`. The anchors exist so a point of the trace
is independently reproducible from the report alone; the four S-parameters
of all 140 points would make the `klt sim` report about 24 MB instead of
3.6 MB, and the other 136 points of each cell carry |Δ| only. The core-envelope
campaign (§`sim/lna-core-envelope`) keeps the eleven-measurement `sp_stab`
list its committed control replay was collected with.

**Reduce/replay without ngspice** (the committed report is sufficient; the
five derived files come back byte-identical):

```bash
python3 -I sim/lna-characterization/lna_variant_campaign.py summarize \
  --corners-dir sim/lna-characterization/corners/20261221-193859-cbf1fdf6 \
  --analyses sp_stab --variants matched \
  --summary-csv /tmp/check-summary.csv --compare-csv /tmp/check-compare.csv \
  --stability-csv /tmp/check-stability.csv --headlines-md /tmp/check-headlines.md \
  --coverage-json /tmp/check-coverage.json
diff /tmp/check-stability.csv sim/lna-characterization/records/20261221-193859-cbf1fdf6-stability.csv
```

**Standing of the result.** |Δ| < 1 at all 6 300 samples. Each cell peaks at
the 29.85 GHz sweep ceiling. The largest peak is 0.998614357 at bcs, 1.98 V,
−40 °C. Both k and μ exceed 1 at every cell. This supplies the
row's missing reported quantity; **it is not a verdict on the row**. The row's
status is the operator's, and its stated caveat is unchanged: μ and max |S22|
keep their sub-ppm margin at the 10 MHz floor, set by the Q ≈ 10 inductor-loss
model, and any inductor re-model re-runs the gate. The item-5
`matched_sp_stab` envelope still carries the eleven-measurement request and
still omits |Δ|; giving the graded envelope the trace is a new envelope
record, not an edit of that one.

## Drawn-passive derived variant (issue #707)

The drawn-passive campaign (`drawn_passives.py` + `run_lna_drawn_passives.sh`,
first run as `20261225-192446-5e07824a`) measures a circuit **derived** from the committed
netlist: every R and C that `layout/lna_core/realization.json` draws is replaced
by its PDK device (`rppd`, `rhigh`, `cap_cmim`) at the drawn geometry and unit
count. Inductors and their loss resistors are unchanged. Its record is **not**
evidence for `design/netlist/lna.spice` and grades no ratified row: it is the
measurement the spec's "passive tolerance" disclosure says is missing, taken
before any design decision on replacing the ideal passives.

- The generator fails if a netlist R or C is not listed in exactly one of
  `in_scope` / `modeled_in_device` / `out_of_scope`, or if an `in_scope` or
  `modeled_in_device` R or C entry has no netlist card.
- Resistor `bn` is tied to the net the drawn substrate taps tie to (`vss`).
- Benches are variant `matched`'s `op`, `sp_band`, `sp_stab` and `noise`, with
  `r3_cmc.osdi` preloaded, over the 27 graded corners (typ/bcs/wcs) and all nine
  `res_*` x `cap_*` combinations: one request (fleet job) per analysis, with the
  combinations on the process axis (`<corner>_r-<res>_c-<cap>`).
- The same campaign runs the unmodified netlist as a control, compared with the
  committed ideal-passive slices (`20261106-054735-64b37ae`,
  `20261116-022647-eacd53a`, `20261116-023212-eacd53a`) at 1e-6 relative, the
  strict replay rule of `sim/lna-core-envelope`. The control must be solved at
  all 27 cells in all four analyses or no record is written.
- That the corners reached the devices is read two ways from the reports: each
  report's own account of the corner-section libraries and OSDI models the
  runner loaded (and of the deck hash it ran, equal to the snapshot deck), and
  a `probe` request that reads R and C of each drawn device alone back from the
  loaded models, which must order bcs < typ < wcs on its own axis and ignore
  the other.
- Limit rows are counted as they stand over the solved cells, the Stability
  row's negative-resistance check (max |S11|, max |S22| < 1) included; a miss is
  reported as a miss and nothing is relaxed. A drawn cell whose analysis
  ngspice aborted is listed as unsolved, with the analyses that returned
  nothing, and never dropped; the figures of its other analyses are kept and
  counted, and a figure it lacks is neither a pass nor a miss.
- Limit: `cap_cmim` has no substrate terminal, so bottom-plate capacitance and
  wiring parasitics are absent (extraction, #232). Device mismatch, IIP3 and
  inductor geometry are not measured.

**The campaign is complete: record `20261225-192446-5e07824a`.** The Spot batch
fleet launched the nine requests over four submissions, five on 2026-12-25 and
four on 2026-12-26 (`control_sp_band`, `drawn_sp_stab` and `probe` from the
fourth set; `control_op` from a single-request submission after the set's
member was again left pending). Every refusal (`batch_no_capacity`: launch
reservations holding the shared vCPU budget) is kept under
`corners/20261225-192446-5e07824a/` (`set.stderr.log`, `resume.stderr.log`,
`resume2.stderr.log`, `resume3.stderr.log`, `single*-control_op.stderr.log`).
The reducer's gates hold: the control solved all 27 cells in all four analyses
and reproduced the committed ideal-passive slices (1215 values, largest
relative difference 0); each report loaded the corner-section libraries and
OSDI models its request names and ran its snapshot deck; the probe ordered every
drawn R and C bcs < typ < wcs on its own axis and unchanged by the other. The
record's tables carry every cell. A figure is counted wherever its own analysis
solved: 222 of the 243 drawn cells solved in all four, and 3 more in all but
`noise`, so S-parameter and supply figures cover 225 cells and NF 222. In
outline:

- **Device models alone (typ/typ, 26 of 27 cells solved).** Gain falls by 0.20
  to 0.35 dB and NF rises by at most 0.023 dB. S22 comes up from -15.64 ..
  -14.97 dB to -10.64 .. -9.85 dB (three cells miss the row) and in-band mu
  falls from 5.57 .. 6.04 to 3.10 .. 3.40: `Rbleed`'s `rppd` parasitic
  capacitance (below). I_C1 moves by -0.05 .. +0.06 mA, Pdc by -0.13 ..
  +0.15 mW and S11 by at most 0.12 dB (worst -11.12 dB).
- **Capacitor corners.** With a capacitor corner every cell with an S22 result
  misses the S22 row (150 of 150; 159 of 225 over all combinations): worst -6.43 dB at `cap_bcs` (-10 %) and -4.53 dB at `cap_wcs`
  (+10 %). Gain falls by 0.85 to 2.03 dB there (worst 16.69 dB, above 15 dB)
  and in-band mu to 1.68. S11 misses at 8 of 25 solved cells, all of `wcs/bcs`
  (worst -9.65 dB).
- **Resistor corners.** At `res_bcs` the bias current reaches 4.69 mA and Pdc
  11.0 mW: 24 and 27 of 225 measured cells miss the two supply rows, which the
  ideal-passive circuit does not approach (at most 4.15 mA and 9.77 mW).
- **Gain and broadband stability.** Every measured cell meets the gain,
  mu and broadband reflection limits. The smallest gain is 16.6912 dB,
  1.6912 dB above its limit. The largest |S11| is 0.998997641, about 0.001
  below unity. The mu and max |S22| margins are near numerical resolution
  (minimum mu 1.0000003). NF misses at all 222 measured cells, as it does
  in the ideal-passive reference (DR-0004).
- **Unsolved.** 21 of the 243 drawn cells have no result in at least one
  analysis (18 in all four, 3 in `noise` only), on 5 graded cells at VDD <=
  1.80 V and T <= 27 C and in all nine passive combinations: the DC operating
  point failed every homotopy. They are listed in the record. A figure from an
  aborted analysis is neither a pass nor a miss.

Two single-cell diagnostics were run locally (one nominal cell each,
ngspice-47, `klt sim --backend local`; they are not part of the record):

- **Where the S22 change comes from.** In the `sp_band` bench at typ/27 C/1.80 V
  with typ/typ passives, replacing only `Rbleed` by its `rppd` device gives the
  full variant's S22 (worst -10.25 dB against -10.28 dB; band centre -16.2 dB
  against the ideal netlist's -48.4 dB) and its in-band mu (3.25 against 6.01);
  replacing all eight capacitors moves S22 by 0.02 dB. The `r3_cmc` model gives
  that resistor, 386.65 um by 1 um, 27.1 fF of parasitic capacitance (read from
  the model alone at 1 MHz; 5 % of `Cpout`, which hangs on the same node). The
  ideal 100 kOhm card has none, which is why the committed match looks 5 dB
  deeper than the drawn one.
- **The unsolved cells are a solver path, not a proven absence.** At
  wcs/27 C/1.62 V with typ/typ passives (one of them) the same fleet deck with
  `.nodeset` values taken from the ideal control's operating point converges
  in 2 s without homotopy. A later campaign that can solve those cells may
  find misses among them; this one does not claim either way.
  (Issue #733 did that retry; see below.)

Cold start (klt >= 0.10.0 with batch-fleet access, `PDK_ROOT`/`PDK`, the OSDI
models including `r3_cmc.osdi`; nine fleet jobs with `--wait-for-capacity 600`;
the full grid selects the batch backend itself):

```bash
sim/lna-characterization/run_lna_drawn_passives.sh
```

The 0.10.0 client reads the worker's netlist closure, corner-section libraries
and OSDI hashes from batch reports. The runner checks the client version before
reserving a record or submitting a job.

Resume locks the campaign and verifies its nine requests and decks. It checks
each promoted or archived report against the deck, model evidence, requested
cells and measurements. Drawn solver aborts count as accounted-for cells.
When a local report is incomplete, resume searches the other attempts, then
collects a recorded job with `klt sim --attach`. Receipts and set manifests
supply job IDs. Collection output and stderr stay under `attach/<member>/`.
A pending job or an inconclusive collection stops the resume. Only members
still missing after recovery go into a new submission. Each attempt gets
its own set directory for the manifest, member receipts and reports
(`set/`, `resume-set/`, `resume2-set/`, …) alongside its envelope, log
and failure list. If a submission exits nonzero, its status is carried
through reduction to the runner's exit.

Reduce rewrites the record from the stored reports. It requires the current
design and realization to match the hashes in the snapshot decks. The
passive library hashes in the record identify the original sources. For each
job the reducer checks the staged closure, including rewritten include paths,
against the worker's hashes. OSDI hashes come from the worker's loaded
binaries. Shared models must agree across jobs, including jobs collected on
a different host. The reducer checks and renders all outputs before publication. A figure
with zero solved cells shows an unavailable range or worst value.

```bash
sim/lna-characterization/run_lna_drawn_passives.sh --resume <record-id>
sim/lna-characterization/run_lna_drawn_passives.sh --reduce <record-id>
```

Replay needs only the Python 3 standard library. The tests exercise the
generator, control rule, probe and reducer on a synthetic campaign with
unsolved cells. `test_campaign_runners.py` uses a stub klt to check resume
validation, report recovery, submission status and artifact preservation.

```bash
python3 -I -m unittest discover -s sim/lna-characterization/tests -p test_drawn_passives.py
python3 -I sim/lna-characterization/drawn_passives.py reduce --corners-dir sim/lna-characterization/corners/<record-id> --records-dir /tmp/drawn-replay --record-id <record-id>
```

The last command rewrites the record's CSVs and markdown into `/tmp/drawn-replay`
from the committed reports (without the runner's provenance bullets, which only
`run_lna_drawn_passives.sh --reduce` supplies).

### Retry of the unsolved cells with starting voltages (issue #733)

Record `20261228-204443-283902a2` retries the 75 (cell, analysis) pairs on 21
cells that record `20261225-192446-5e07824a` has no result for. The decks are
byte-identical to that campaign's; the only addition is `options.nodeset`, a
`.nodeset` starting guess per corner taken from the ideal-passive operating
point at the same HBT/MOS corner, temperature and VDD
(`drawn_passives_nodeset.py`). The earlier record is unchanged.

- All 75 pairs solve. Over the 243 drawn cells: gain, mu and both broadband
  reflection rows pass everywhere; NF misses at all 243 (as the ideal circuit
  does, DR-0004); S11 misses 9, S22 174, I_C1 24, Pdc 27.
- **Seeded against unseeded at default solver settings does not meet the
  1e-6 rule** (415 of 2106 values on 9 cells differ, at most 2.3e-4
  relative; no limit verdict changes). Solved again at `reltol=1e-7` from
  both starts, all 2106 agree within the rule: the differences are ngspice's
  stopping error, not another operating point. Read the drawn figures as
  carrying that uncertainty, in this record and in the earlier one.

```bash
sim/lna-characterization/run_lna_drawn_passives_nodeset.sh                 # fleet run + reduce
sim/lna-characterization/run_lna_drawn_passives_nodeset.sh --resume <id>  # submit what has no report
sim/lna-characterization/run_lna_drawn_passives_nodeset.sh --reduce <id>  # reduce from stored reports
python3 -I -m unittest discover -s sim/lna-characterization/tests -p test_drawn_passives_nodeset.py
```

A run takes fourteen fleet jobs. It blocks until they finish, so run it where a
foreground timeout cannot kill the client.

## `Rbleed` drawing comparison (issue #732)

`drawn_bleed.py` + `run_lna_drawn_bleed.sh` take the drawn-passive variant of
issue #707 at typical passives and change only the `Rbleed` drawing. The original
`rppd` w=1u drawing is the control; the others are `rppd` w=0.5u and `rhigh`
w=1u and w=0.5u (the PDK minimum width is 0.5u), each with its length set to a
100 kOhm PyCell readout. Record
[`20261228-201432-48dd4a83`](records/20261228-201432-48dd4a83.md) holds the
geometry, model capacitance, area, resistance over corners and every figure at
the 27 graded corners. The control reproduces the typ/typ values of record
`20261225-192446-5e07824a` (962 values, largest relative difference 0).

| Drawing | C, one end [fF] | area [um2] | worst S22 [dB] | S22 misses |
|---|---|---|---|---|
| `rppd` w=1u (control) | 27.13 | 543.0 | -9.85 | 3 of 26 |
| `rppd` w=0.5u | 9.27 | 176.0 | -12.78 | 0 of 26 |
| `rhigh` w=1u | 5.01 | 100.4 | -13.70 | 0 of 26 |
| `rhigh` w=0.5u | 1.65 | 31.4 | -14.51 | 0 of 26 |

The record recommends `rhigh` w=0.5u l=33.715u. Its resistance moves far more
over resistor corners and temperature (65 .. 159 kOhm) than an `rppd` drawing
(88 .. 111 kOhm at w=0.5u), and the circuit was not run at those corners.
Only noise solved at wcs/27 C/1.62 V for this drawing in that record.
The bleed comparison and its #707 and #733 baseline replays use
`sim/pre739-layout/realization.json`, a byte copy of the layout source identified by
the hash in their decks. New runs of `run_lna_drawn_passives.sh` read the
current layout. For the #739 geometry the reducer compares each typical-passive
S22 with `rhigh-w0p5` at an absolute tolerance of 0.0001 dB. It also reports
bias current and S22 at each resistor corner with `cap_typ` held fixed.

Record [`20261230-042022-29981c40`](records/20261230-042022-29981c40.md) is that run
(bench results on the circuit model: no wiring or extracted substrate
parasitics). All 26 cells with an S22 result match `rhigh-w0p5` within
0.0001 dB; `wcs/27C/1.62V` has no `res_typ` result in either record. At
`cap_typ` the resistor sections vary all drawn resistors together:

| Resistor corner | cells solved (of 27) | worst S22 [dB] | S22 change from `res_typ` [dB] | S22 misses | `I_C1` [mA] | `I_C1` change from `res_typ` | `I_C1` > 4.5 mA |
|---|---|---|---|---|---|---|---|
| `res_bcs` | 24 | -14.52 | -0.017 to -0.000 | 0 | 4.02 to 4.69 | +11.0 to +11.7 % | 8 |
| `res_typ` | 26 | -14.51 | 0 | 0 | 3.61 to 4.21 | 0 | 0 |
| `res_wcs` | 26 | -14.51 | +0.001 to +0.009 | 0 | 3.28 to 3.82 | -9.5 to -9.0 % | 0 |

Each range covers only the cells solved at the corners it uses. The unsolved
cells at `cap_typ` are `wcs/-40C/1.62V`, `wcs/-40C/1.80V` and `wcs/27C/1.62V`
(`res_bcs`), `wcs/27C/1.62V` (`res_typ`) and `typ/-40C/1.62V` (`res_wcs`).

```bash
sim/lna-characterization/run_lna_drawn_bleed.sh                    # fleet run + record
sim/lna-characterization/run_lna_drawn_bleed.sh --resume <record-id>
sim/lna-characterization/run_lna_drawn_bleed.sh --reduce <record-id>
```

The PDK-free replay, from the committed corner reports and netlist snapshots:

```bash
python3 -I -m unittest discover -s sim/lna-characterization/tests -p test_drawn_bleed.py
python3 -I sim/lna-characterization/drawn_bleed.py reduce --corners-dir sim/lna-characterization/corners/<record-id> --snapshots-dir sim/lna-characterization/netlist-snapshots/<record-id> --records-dir /tmp/drawn-replay --record-id <record-id>
```

## Output-match adjustment at the capacitor corners (issue #740)

`drawn_match.py` + `run_lna_drawn_match.sh` fix the `rhigh` w=0.5u bleed of #732
in the drawn-passive variant and change only the output network. The start point
is the pre-#739 layout source (`sim/pre739-layout/realization.json`). This is a
derived-variant study: no design, layout, limit or signoff citation changes.
Record [`20261230-002720-a562c366`](records/20261230-002720-a562c366.md) holds
the replay, the baseline, every sweep point and all 243 cells.

Common cells (9: three HBT/temperature/supply cells x three capacitor corners,
`res_typ`), best point of each option with gain >= 15.5 dB:

| Network | worst S22 `cap_bcs` / `typ` / `wcs` [dB] | gain min [dB] |
|---|---|---|
| unchanged (`Cpout` 18.28 um, `Csout` 15.145 um) | -4.84 / -14.51 / -5.73 | 17.22 |
| retune (16.25 / 17.75 um) | -6.37 / -10.02 / -6.31 | 17.53 |
| retune + series `rsil` 10 ohm (14.5 / 19 um) | -8.33 / -11.68 / -8.35 | 15.71 |
| retune + shunt `rppd` 900 ohm, **selected** (15.5 / 19 um) | -10.63 / -16.49 / -10.08 | 15.57 |

The selected network on all 243 cells, none unsolved:

- S22 < -10 dB: 219 pass, 24 miss (original drawn circuit: 69 pass). All misses
  are at `res_wcs` with `cap_wcs`; worst -9.67 dB. The sweeps ran at `res_typ`
  only, so the selection did not see that corner.
- S11 misses 9 cells (worst -9.66 dB), essentially unchanged.
- Gain minimum falls from 16.69 to 15.48 dB (limit 15 dB). The damping resistor
  trades gain for match.
- NF 290 K maximum rises by 0.012 to 0.026 dB and misses in every cell, as before.
- The S22 spread across capacitor corners is 5.8 .. 7.9 dB: lower than with the
  `rhigh` bleed and no retune (9.4 .. 10.8 dB), but not lower than the original
  circuit (5.3 .. 5.9 dB). The retune-only point has the smallest sweep spread
  and does not reach -10 dB at the outer capacitor corners.

The added resistor is not drawn, and there are no extracted parasitics. The
margins are a fraction of a dB.

```bash
sim/lna-characterization/run_lna_drawn_match.sh                    # fleet run + record
sim/lna-characterization/run_lna_drawn_match.sh --resume <record-id>
sim/lna-characterization/run_lna_drawn_match.sh --reduce <record-id>
```

Resume recovers completed reports and checks recorded fleet jobs before
submitting missing members. Once the Markdown is published, both commands
verify the Markdown and CSVs byte for byte. A mismatch leaves the record
files untouched.

The PDK-free replay, from the committed corner reports and netlist snapshots:

```bash
python3 -I -m unittest discover -s sim/lna-characterization/tests -p test_drawn_match.py
python3 -I sim/lna-characterization/drawn_match.py reduce --corners-dir sim/lna-characterization/corners/<record-id> --snapshots-dir sim/lna-characterization/netlist-snapshots/<record-id> --records-dir /tmp/drawn-replay --record-id <record-id>
```

## What these numbers do and do not license

**Do**: treat the three complete `present-dut` slices — `20261106-054735-64b37ae`
(125 °C), `20261116-022647-eacd53a` (27 °C) and `20261116-023212-eacd53a`
(−40 °C) — as the evidence base for any statement about the DUT committed on
`main`. Each is a one-temperature 15/45-cell slice of the same harness on the
same committed DUT; only the three *together* span the full PVT grid, so a
full-grid claim must cite all three, and a claim drawn from any one of them
alone is a single-temperature claim. The assembled 45-cell reading of the
three — and the `|S22| > 1` anomaly probe that closes #27's open item — is
[`records/issue-27-matched-pvt-verdict.md`](records/issue-27-matched-pvt-verdict.md).
The other two `64b37ae` runs are **not**
evidence and nothing may be quoted from either: `20261106-055142-64b37ae`
ended coverage incomplete (32 validation issues, no complete-grid claim) and
`20261106-055453-64b37ae` failed before producing any report. Also treat
record `20260926-122301-088c734` as what it
is — the pre-match baseline; use `NFmin` and the measured operating point to
size the *missing* input matching network — and to argue about whether the
ratified NF row is reachable at this bias point at all (it is not, see
"The three questions" above); use the broadband μ/|S11|/|S22| data as the
stability baseline the matching network has now been re-checked against
(verdict record above). For the Stability row's |Δ|, cite record
`20261221-193859-cbf1fdf6` and its evidence record
[`records/issue-679-matched-dut-determinant.md`](records/issue-679-matched-dut-determinant.md)
(§Matched-DUT broadband |Δ|): the slices carry none, and the item-5 envelope
still does not.

**Do not**: quote any number here as "meets spec" without its bench, its
record, and the stated conditionality — the ratified S11/S22/gain/stability
rows are met at 45/45 cells by the matched DUT *at numerical resolution and
conditional on the Q ≈ 10 inductor-loss model* (verdict record: μ's 3.7 ×
10⁻⁷ margin is set by the modeled inductor loss, not by transistor physics,
and the probe shows the lossless counterpart genuinely exceeds unity, so an
inductor re-model must re-run the gate); quote
gain/NF/S11/S22 as achievable silicon performance (no layout parasitics,
package or mismatch, §Model limitations); read the NF row as anything but
failing (0/45 cells, attributed, not relaxed); quote k
without μ beside it (§Why k is ill-conditioned); mix numbers **across**
records (§Which DUT each record describes — the thirteen records are six
different circuits); treat the corner spread as a statistical (mismatch)
spread, or call any RF row non-statistical (§Model limitations item 6); or read a `|S22| > 1` / μ count off the summary CSV
without checking the raw `*.stability.dat` tables, whose ppm-scale residues
the CSV's six-decimal columns round away.

## Ratified-row signoff envelopes (issue #231)

Record
[`20261117-054141-bdebb4d`](netlist-snapshots/20261117-054141-bdebb4d/)
is the T1 item-5 evidence bench: the matched DUT re-run at the full
ratified corner box **through `klt sim`**, with per-row limits injected
into the requests, so `signoff/manifest.json` can cite four `klt sim`
report envelopes for the eight ratified rows (issue #27/#56's 45-cell
campaign produced the same physics in this repo's own record format,
which `klt signoff` cannot grade — that gap is what this record closes).

**Deck and request provenance.** The four decks
(`matched_{op,sp_band,sp_stab,noise}.spice`) are **byte-identical copies**
of record `20261116-023212-eacd53a`'s — the envelope benches ARE the
committed matched-DUT benches; only the requests differ. The four requests
are **generated, not hand-edited**:
`sim/lna-characterization/gen_spec_envelopes.py` reads every measurement
expression, analysis and option verbatim from that reference record,
replaces the corner box, and injects `limits`/`spec_row` taken from
[`spec/ratified-rows.json`](../../spec/ratified-rows.json) — the ratified
limit values are parsed and unit-scaled (mW→W, mA→A) with exact decimal
arithmetic at generation time, never retyped:

| request | ratified rows graded | measurement → limits | `spec_row` tag |
|---|---|---|---|
| `matched_op` | `power`, `ic1` | `pdc` < 10 mW (= 0.01 W), `ic1` ≤ 4.5 mA (= 0.0045 A) | `power`, `ic1` |
| `matched_sp_band` | `gain`, `s11`, `s22` | `s21_db_min` > 15 dB, `s11_db_worst` < −10 dB, `s22_db_worst` < −10 dB | `gain`, `s11`, `s22` |
| `matched_sp_stab` | `mu`, `negres` | `mu_min` > 1, `s11_mag_max` < 1, `s22_mag_max` < 1 | `mu`, `negres` ×2 |
| `matched_noise` | `nf` | `nf290_db_worst` < 1.5 dB | **none** (redundant if set — see below) |

The `nf` measurement carries its honest limit but no `spec_row` tag: the
row is expected to fail at every cell until #58 lands (DR-0004), and the
tag would be redundant here, not protective. `klt signoff`'s
derived-coverage path does drop a *failing* tagged measurement from
`row_sources`, but the row's coverage comes from the manifest citation's
`rows` declaration (`rows: ["nf"]`), not from the measurement tag —
verified with the pinned `klayout-tools==0.9.2` render (issue #363): the
signoff output is byte-identical with and without the tag,
`uncovered_rows` stays empty either way, and the envelope's failure keeps
item 5 `unmet` either way.

**Corner box.** Process `{typ, bcs, wcs}` × supply `{1.62, 1.80, 1.98} V`
× temperature `{−40, 27, 125} °C` = **27 cells per analysis** (108
`klt sim` units total). This is the ratified box narrowed to its three
real HBT sections: the ratified `sf`/`fs` labels are documented duplicates
of `typ` at the HBT (`spec/target-spec.md` "Verification corners"), and
their mos-section-only residue is covered by the committed 45-cell records
rather than re-run here. The `op` request covers **all three temperatures**,
which fills the gap the 45-cell verdict recorded (its 125 °C slice ran no
`op` request, so `pdc`/`ic1` at 125 °C were assembled from the pre-match
record plus a bleed-current argument; this record measures them).

**Cold start** (batch fleet — a grid submit, never a local loop; per the
host rules and issue #231 the four requests go through `klt sim
--backend batch --wait-for-capacity 600`, one invocation per request; a
request exit of 3 is a *verdict* — the grid ran and at least one corner
missed its limits, the expected NF result — not a tool failure):

```
sim/lna-characterization/run_spec_envelopes.sh sim/lna-characterization/netlist-snapshots/20261117-054141-bdebb4d
```

Needs: a `klt` with batch-fleet access; no local ngspice, no PDK (the
fleet stages the pinned models; the requests preload the OSDI models via
`options.osdi_preload` + `stage_model_inputs`, exactly as the reference
record's requests do). Bulk per-corner artifacts land under
`$SIM_ENVELOPE_ARTIFACTS` (default a `/tmp` tree), not in git.

**Replay** (PDK-free, ngspice-free — re-reduces the committed reports and
byte-compares the verdict files):

```
python3 -I sim/lna-characterization/reduce_spec_envelopes.py --snapshot-dir sim/lna-characterization/netlist-snapshots/20261117-054141-bdebb4d --check
```

**Results.** `reports/matched_*.report.json` are the four `klt sim`
envelopes `signoff/manifest.json` cites for item 5 (one per testbench,
each with `rows` naming the ratified rows it grades, under a declared
`spec_rows."5"` set that also declares `iip3` — numeric target NOT
ratified, DR-0002 — and `supply` — the context row the corner axis itself
realizes — as gaps). `<record-id>-envelope-verdict.{md,csv}` are the
per-row verdicts with the binding corner per row, reduced by the replay
command above. The bench-equivalence anchors against the 45-cell verdict
(`issue-27-matched-pvt-verdict.md`) are in the verdict `.md`; where the
benches are equivalent the numbers must agree to the record's printed
precision, modulo the ngspice 46/47 pairing already flagged for `sim/`
(two generators and two engine builds coexist; the envelopes' own
`environment.engine_version` records which one produced each number).

**μ at the 10 MHz floor.** As in the 45-cell verdict, the `mu` row's
margin over 1 sits at the sweep floor at numerical resolution (~4 × 10⁻⁷,
identical across cells): the Edwards–Sinsky denominator collapses onto
|S22| there, so the margin is the low-frequency asymptote of the Q ≈ 10
lossy output network, not a transistor-physics margin. A μ value below 1
at that floor is a numerical-resolution event, not a demonstrated
instability dip — the committed 9911-point fine-resolution probe covers
that reading.

