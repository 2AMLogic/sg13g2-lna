# Target specification

**Status: RATIFIED for the rows marked RATIFIED below**, by decision record
[0002 — first target-spec ratification](decision-records/0002-target-spec-first-ratification.md)
(issue [#19](https://github.com/2AMLogic/sg13g2-lna/issues/19); the operator's
approval of the ratification PR is the ratification act — see "The
ratification path actually used" below). **Explicitly NOT ratified by that
pass:** the IIP3 row's numeric target (kept DRAFT by an explicit
no-force-ratification decision, documented in its note), and every former
DRAFT *stretch* column (each recorded below with its rationale).

**No row was relaxed to make a result pass.** Every ratified value is the
former DRAFT target unchanged, or re-expressed with the better-conditioned
metric this topology's committed evidence demands (stability), or a
decision record's proposal made binding (supply, power). Every measured
shortfall of the as-committed design against a ratified row is disclosed in
that row's note with its root cause — the placeholder bias network
([#26](https://github.com/2AMLogic/sg13g2-lna/issues/26)), the absent
matching networks
([#27](https://github.com/2AMLogic/sg13g2-lna/issues/27)), and the
ideal-passive model limitation — the three findings the characterization
campaign itself published
([`measurements/README.md`](../measurements/README.md)).

## The ratification path actually used

The fleet's two-key mechanism
([`2AMLogic/2am#372`](https://github.com/2AMLogic/2am/issues/372)) was
re-verified **still not operational** when this issue was picked up
(2026-09-21: `2AMLogic/2am#372` is OPEN, carrying `loom:operator-only` +
`loom:epic` + `loom:operator-decision`), so the predecessor
ratification-via-PR standing policy
([`2AMLogic/2am#357`](https://github.com/2AMLogic/2am/issues/357)) is the
path actually used, exactly as issue #19's acceptance criteria direct: a
builder drafted this change on the evidence, and **the operator's approval
of the ratification PR is the ratification act**. Record
[0002](decision-records/0002-target-spec-first-ratification.md) is the
ratification record, including the per-row traceability (which testbench,
which record id, which commit each ratified row traces to). When the
two-key mechanism does land, any future *relaxation* of a row below must go
through its market-key competitiveness rule — until then, a superseding
decision record and operator approval is the only path.

## Port convention (stated explicitly, per `CLAUDE.md`) — now binding

**All S-parameters, gain, and match figures in this document are defined at
a 50 Ω reference impedance at both the input and output ports**, matching
the top-level README's own framing ("NF and S-param numbers carry their
bench definitions. Port impedances, bias points, and the exact ngspice
analysis ... are committed beside every recorded number"). Any future
testbench that departs from a 50 Ω port (e.g. an on-chip source impedance
sweep for noise-figure sensitivity) must state so explicitly beside its
result — it does not change this row's definition. The ratified noise-figure
reference temperature is **T0 = 290 K** (IEEE/Friis): the number to compare
against any datasheet or literature figure is the `nf290` column of the
committed campaign records (this also supersedes, for any future bench in
this repo, the 300.15 K reference used by the historical
`hbt-characterization` records — see
[#25](https://github.com/2AMLogic/sg13g2-lna/issues/25)).

## Where these numbers come from

Sources, cited per row below. The load-bearing source for every ratified row
is now this repo's own committed evidence (4).

1. **Classic inductive-degeneration LNA literature (topology-level, not
   device-specific).** D. K. Shaeffer and T. H. Lee, "A 1.5-V, 1.5-GHz CMOS
   Low Noise Amplifier," *IEEE JSSC*, 1997 — the standard reference for what
   an inductively-degenerated common-emitter/source LNA can achieve
   (simulated noise and power matching, achievable gain/NF/S11 ranges).
   S. P. Voinigescu et al., "A Scalable High-Frequency Noise Model for
   Bipolar Transistors with Application to Optimal Transistor Sizing for
   Low-Noise Amplifier Design," *IEEE JSSC*, 1997 — the standard SiGe-HBT
   noise-optimization reference. Both are topology/device-class references
   cited for **achievable-range** framing, not numbers to be transcribed as
   this block's targets.
2. **IHP SG13G2 process specification — read from this repo's actually
   resolved PDK checkout.** The provisional framing this section carried at
   DRAFT time ("commit `5e6d592`, read via the GitHub API … re-verify
   against the actually-resolved checkout once tooling access lands") is
   closed: every committed simulation record in this repo was generated
   against the checkout pinned in
   [`sim/pdk.json`](../sim/pdk.json) — **IHP-Open-PDK release `v0.3.0`,
   tag commit [`5cccb161`](https://github.com/IHP-GmbH/IHP-Open-PDK/commit/5cccb161f7492697cfa52eb14dc03beb00bdca9e)
   (2026-03-11)**, fetched via `klayout-tools`' `fetch-ihp-sg13g2.sh` and
   verified installed (`.fetched-version` = 0.3.0, 2026-09-10). Re-verified
   against that local install while drafting the ratification (2026-09-21):
   the load-bearing model-card statements are unchanged —
   `* Maximum collector-to-emitter voltage: 1.6`,
   `vce_max = 1.6`, validity box `ic < 0.003·Nx A`, `vbe 0.65–0.96 V`,
   `vce 0.4–2.0 V`, `−40…+125 °C`, `NX = 1–10`
   (`ihp-sg13g2/libs.tech/ngspice/models/sg13g2_hbt_mod.lib`), and
   `cornerHBT.lib` ships exactly **three** real HBT sections (`hbt_typ`,
   `hbt_bcs`, `hbt_wcs`) — see "Verification corners" below for what that
   means. Note the direction of the supersession: the `v0.3.0` release
   (March 2026) **predates** the provisional `main`-branch read (`5e6d592`,
   2026-09-01) — the actually-resolved, actually-used release is the
   authoritative citation; the later upstream `main` state is uninstalled
   drift, not the basis of record.
3. **This repo's own README thesis** — "sub-dB noise figures at low GHz are
   textbook SiGe territory" — retained strictly as the block's motivating
   aspiration. The characterization campaign has now *tested* it: the best
   measured `NFmin` is **0.600 dB** (ideal noise match), so the thesis is
   reachable **in principle** on this topology/device but remains
   **unproven for any real (finite-Q, lossy) matching network** — which is
   exactly why the NF stretch row below stays unratified.
4. **This repo's own committed evidence — the load-bearing source.**
   - [`decision-records/0001-bias-supply-topology.md`](decision-records/0001-bias-supply-topology.md)
     (issue #16, PR #22): the ratified-on-0002 cascode/1.8 V/Nx=8 bias plan
     and its breakdown-voltage budget.
   - `sim/hbt-characterization/` (issue #7, PR #8; record
     `20260910-200059-7da7038`): bare-`npn13G2` bias-space evidence — the
     device noise optimum and the NF-vs-`J_C` trade behind DR-0001's
     4.0 mA point.
   - `sim/lna-characterization/` (issue #18, PR #28, merged at `04ded14`;
     record `20260918-210908-4293920`): the circuit-level 45-cell PVT
     campaign — S-parameters, `nf290`/`NFmin`, in-band and broadband k/μ
     stability, two-tone IIP3 — against the committed DUT
     `design/netlist/lna.spice` (sha256 `79447449…389b69`), 138 ngspice
     invocations, cross-checked quantities as documented in that README.
     **This citation is deliberately left pinned to the record record 0002
     actually ratified against, so the ratification trail stays intact.**
     Two later records from the same bench describe *later DUTs*:
     `20260921-131646-d6da30a` (`fd7c18ab…`, mirror-reference bias) and
     `20260926-122301-088c734` (`23f9445b…`, the DR-0003 flat-reference
     core — current `main`, re-baselined under issue #49). **The "Status
     vs. the committed evidence" column of the table below is stated
     against `20260926-122301-088c734`**; every ratified *value* here still
     rests on the source above, unchanged.
   - `sim/breakdown-extraction/` (issue #20, PR #29, merged at `f7916e5`;
     record `20260918-212948-013274f`): BVCEO/BVCER/BVCES extraction from
     the model card's own weak-avalanche parameters across the corner ×
     temperature × Nx grid — the committed-testbench basis for the Supply
     row that DR-0001 had to do without.

## The topology question — resolved and ratified

The section this one replaces ("Open topology question this table does not
resolve") is closed:
[`decision-records/0001-bias-supply-topology.md`](decision-records/0001-bias-supply-topology.md)
proposed the answer (cascode, single 1.8 V rail, `npn13G2` at `Nx = 8`,
`I_C` = 4.0 mA nominal with the bias network mandated to hold
`I_C ≤ 4.5 mA` over all corners) and record 0002 ratifies it together with
this table's Supply and Power rows. DR-0001's own status field is updated by
0002 accordingly. The one DR-0001 follow-up that mattered to its budget —
"no committed breakdown testbench exists in this repo" — was closed in the
interim by issue #20's extraction bench (PR #29): at the operating-point
criterion (500 µA/finger = DR-0001's nominal `I_C`), extracted BVCEO is
**≥ 1.6126 V across all 60 cells** of the corner × temperature × Nx ×
self-heating grid, against DR-0001's worst-case device stress of 1.116 V —
the breakdown margin is simulated evidence now, not just a process-spec
number.

## Ratified target table

Every row below states what **is** binding and carries the note
**Status vs. the committed evidence** — the as-committed design's measured
standing against the row, with the failing-spec cases presented explicitly
rather than absorbed. "Src" cites the numbered sources above; the full
per-row trace (record id, CSV column, commit) lives in record
[0002](decision-records/0002-target-spec-first-ratification.md) §"Evidence".

| Parameter | Ratified value / definition | Binding conditions | Src | Status vs. the committed evidence |
|---|---|---|---|---|
| **Band** — RATIFIED | 2400–2483.5 MHz (2.4 GHz ISM), primary band | The band every other row's "across band" refers to; bench in-band sweep floors at 11 points across it | (4) | Closes former open item 1. The committed design, DR-0001's bias plan, and both committed campaigns are all built at 2.4 GHz (e.g. the hbt benches' 50 Ω NF at 2.4 GHz; the campaign's `sp lin 11 2.4e9 2.4835e9`). A 5–6 GHz variant is explicitly **out of scope** — unratified, would need its own decision record. |
| **Gain (S21)** — RATIFIED | **> 15 dB** (\|S21\|, 50 Ω ports) across the ratified band | Full ratified corner box below, with the DR-0001 bias mandate held (`I_C` = 4.0 mA, ≤ 4.5 mA); after input/output matching networks exist — verification gated on #26 + #27 | (1) + (4) | **FAILING-SPEC case, disclosed — and the headroom argument no longer holds at the DR-0003 operating point:** the as-committed (unmatched) DUT measures **11.46–11.57 dB** at the nominal cell and **10.27…12.35 dB** across the 45-cell box (record `20260926-122301-088c734` summary CSV, `s21_db_min`/`s21_db_max`). With \|S11\| = 0.7026 and \|S12\| = 1.670e−5 (−95.54 dB, worst cell −90.16 dB — the unilateral decomposition is still exact for practical purposes), the conjugate-input-match available-gain basis is \|S21\|²/(1−\|S11\|²) = 11.46 dB + 2.96 dB **= 14.42 dB**, i.e. **0.58 dB below the 15 dB bar with an input match alone** (not reachable by an input match alone; reachable at Q ≥ 3 once the output network the S22 row already requires exists — decision record 0004, Evidence 2, Option A correction of the earlier "not reachable even under a lossless ideal matching network" wording) and before any finite-Q damping (~7.7 Ω series loss for Q ≈ 10 at 2.44 GHz). The DR-0003 core loads the input far harder than the historical divider did, so the conjugate-match uplift collapsed from 8.9 dB to 2.96 dB; the ≈ 6.5 dB of allowance the previous disclosure recorded (from record `20260918-210908-4293920`, a different DUT) is gone. The target is **not relaxed** — this row now implicates the gain design itself, not only #27's matching network, and that is stated rather than absorbed. |
| **Noise figure (NF)** — RATIFIED | **< 1.5 dB** across the ratified band, at **T0 = 290 K**, 50 Ω ports both ends | Full ratified corner box with the DR-0001 bias mandate held; after matching (#27); numbers from the `sp` analysis's 50 Ω port machinery per the campaign's bench definition | (2) + (3) + (4) | **FAILING-SPEC case, disclosed:** on the matched DUT (records `issue-27-matched-pvt-verdict` and `issue-27-matched-dut-provenance`, DUT sha256 `151aec66…212ec64`) nominal-cell `nf290` = **3.3354521 dB** (typ/1.80 V/27 °C), worst cell **4.37793746 dB** (wcs/1.98 V/125 °C), best cell **2.56906577 dB** (bcs/1.98 V/−40 °C) — **0 of 45 cells** below this row (column `nf290_db_worst`: the `noise` bench's worst sampled in-band point on the 11-point 2.4–2.4835 GHz grid, noiseless 50 Ω terminations, analytic 290 K source reference; a sampled maximum, not a continuous-band bound). The T1 item-5 `matched_noise` report (`20261117-054141-bdebb4d`) grades `nf290_db_worst` < 1.5 dB **fail at 27 of 27** typ/bcs/wcs corners (worst 4.37793746 dB at wcs/1.980 V/125 °C). Bench provenance: ngspice-47 for the item-5 report and the 27 °C/−40 °C slices, ngspice-46 for the 125 °C slice; IHP SG13G2 `fetched:0.3.0` per `*.pdk-provenance.json`; `models_lib_comparison` `not_comparable` (`runner_hash_unavailable`) on every ngspice-47 report and absent from the ngspice-46 one; a `nonconvergence` warning at the 1.620 V/−40 °C corners (dynamic gmin stepping failed, source stepping completed) that returned every measurement. The `sp` ports' raw `nf_sp_db_worst` (analysis-temperature reference) spans 3.01790882–3.55552986 dB; converted to 290 K it agrees with `nf290_db_worst` to within 0.0000659 dB over the 45 cells, so the row's 50 Ω `sp` definition and the 290 K bench are the same quantity at a common reference. Against the pre-match DR-0003 core (record `20260926-122301-088c734`, `historical-dut`, 2.6559 dB nominal) the nominal figure rose by **0.68 dB**; the #27 verdict names the device/bias noise floor and finite-Q input loss as contributors, and **no attribution is made here** — assigning the rise to input loss would need a committed noise comparison on the same matched network with only that loss varied (decision record 0004, Amendment 2026-11-17), and none exists. `NFmin` — the floor no passive network can go below — has **no 290 K-referenced figure for the matched DUT**: the slices carry only the raw `sp` `nfmin_sp_db_mid`, **2.72502281** (bcs/1.98 V/−40 °C) to **3.36692169** dB (wcs/1.62 V/125 °C), referenced to each cell's analysis temperature and therefore not comparable with this 290 K row; the pre-match 290 K `NFmin` figures (1.7389 / 2.4454 / 3.4239 dB) belong to that other DUT and do not transfer. **The ratified value is NOT relaxed** — per `CLAUDE.md` an agent does not move a ratified row to make results pass; decision record 0004's Option A attribution (the shortfall implicates the bias point and device sizing) was ruled for the pre-match core and is carried, not re-derived — the disposition of this measured failure stays with the operator. The previous disclosure's "~1.1 dB of the present NF is the absent noise match" and its `NFmin` 0.600/0.751 dB rested on record `20260918-210908-4293920` — a **different DUT** (pre-DR-0003 resistive divider) — and does not transfer. Device mismatch and passive tolerance remain **unmeasured** (deterministic PVT corners only). The former stretch "< 1.0 dB (sub-dB)" remains **NOT ratified** and unmet on this DUT. |
| **Input match (S11)** — RATIFIED | **< −10 dB** across the ratified band, 50 Ω reference | Across the ratified corner box as far as the PDK's real sections allow — see "Not covered" for the L/C-mismatch axis; after #27 | (1) + (4) | **Measurement disclosure — a graded partial pass for the 27-corner typ/bcs/wcs box only, not a full-row verdict:** on the matched DUT (records `issue-27-matched-pvt-verdict` and `issue-27-matched-dut-provenance`, DUT sha256 `151aec66…212ec64`) the T1 item-5 `matched_sp_band` report (`20261117-054141-bdebb4d`; `sp lin 11 2.4e9 2.4835e9`, 50 Ω both ports, the committed Q ≈ 10 inductor-loss models) grades in-band `s11_db_worst` < −10 dB at **27 of 27** corners: worst **−11.11244 dB** (bcs/1.980 V/−40 °C, the binding corner), best **−12.212797 dB** (wcs/1.620 V/125 °C). Over the 45-cell box (the three slices' `-summary.csv`, `s11_db_worst`) the same worst and best recur and the nominal cell (typ/1.80 V/27 °C) reads **−11.546982 dB**; the `sf`/`fs` cells are **observations only** — no graded limit covers them. Bench provenance: ngspice-47 for the item-5 report and the 27 °C/−40 °C slices, ngspice-46 for the 125 °C slice (whose nine typ/bcs/wcs corners re-ran on ngspice-47 and reproduce exactly); IHP SG13G2 `fetched:0.3.0` per `*.pdk-provenance.json`; `models_lib_comparison` `not_comparable` (`runner_hash_unavailable`) on every ngspice-47 report and absent from the ngspice-46 one; a `nonconvergence` warning at 1.620 V/−40 °C — typ/bcs/wcs in the item-5 report, all five process labels in the −40 °C slice; dynamic gmin stepping failed, source stepping completed — with every measurement returned. **Not covered, stated rather than absorbed:** device mismatch and passive tolerance are **unmeasured** (no `*_mismatch`/`*_stat` section and no passive corner is exercised), so the L/C-mismatch axis of the binding conditions stays open. The −10 dB target is **unchanged**. Former stretch < −15 dB remains **NOT ratified** (and is not met: graded worst −11.11244 dB). |
| **Output match (S22)** — RATIFIED | **< −10 dB** across the ratified band, 50 Ω reference | Same as S11 | (1) + (4) | **Measurement disclosure — a graded partial pass for the 27-corner typ/bcs/wcs box only, not a full-row verdict:** on the matched DUT (records `issue-27-matched-pvt-verdict` and `issue-27-matched-dut-provenance`, DUT sha256 `151aec66…212ec64`) the T1 item-5 `matched_sp_band` report (`20261117-054141-bdebb4d`) grades in-band `s22_db_worst` < −10 dB at **27 of 27** corners: worst **−14.965332 dB** (wcs/1.620 V/125 °C, the binding corner), best **−15.638351 dB** (typ/1.620 V/27 °C). Over the 45-cell box (`s22_db_worst`) the best cell is **−15.638365 dB** (fs/1.620 V/27 °C, an `sf`/`fs` observation only — no graded limit covers it) and the nominal cell (typ/1.80 V/27 °C) reads **−15.601388 dB**. **The pre-match \|S22\| > 1 residue is gone on this DUT:** broadband `s22_mag_max` (`matched_sp_stab`, `sp dec 40 1e7 3e10`, 10 MHz–30 GHz, 140 points) is **0.999999631 < 1 at every one of the 45 cells**, identical to nine decimals, and the item-5 `matched_sp_stab` report grades `s22_mag_max` < 1 at 27 of 27 corners (`negres`; its `n_s22_gt1` counter reads 0 — a +1 ppm counter, not a strict > 1 count). Bench provenance as the S11 cell: ngspice-47 (ngspice-46 on the 125 °C slice), IHP SG13G2 `fetched:0.3.0`, `models_lib_comparison` `not_comparable` or absent, `nonconvergence` warning at 1.620 V/−40 °C (three item-5 corners, five slice corners) with every measurement returned. **Not dismissed, and not relied on:** that margin is sub-ppm at the 10 MHz sweep floor and is a property of the Q ≈ 10 inductor-loss models — any inductor re-model re-runs the gate; device mismatch and passive tolerance are **unmeasured**. Target **unchanged**. Former stretch < −15 dB remains **NOT ratified** (and is not met: graded worst −14.965332 dB). |
| **Stability** — RATIFIED, metric refined | **μ > 1 (Edwards–Sinsky)** — unconditional stability — measured **from 10 MHz to 30 GHz** (12× the upper band edge; the former DRAFT floor was ≥ 3× = 7.45 GHz), with **k, \|Δ\|, and the negative-resistance check (max \|S11\|, max \|S22\| < 1 with the other port at 50 Ω) reported alongside** | Every cell of the ratified corner box; the bench is the campaign's committed broadband sweep (40 pts/decade, 140 frequencies, `corners/<record-id>/*.stability.dat`) | `CLAUDE.md` + (4) | **Evidence complete at all 45 cells since record `20261221-193859-cbf1fdf6`, verdict referred to the operator — the row was FAILING-SPEC for its unreported \|Δ\|, and no pass is claimed by this cell — and a metric refinement on evidence, not a relaxation:** the DRAFT row said "k > 1"; this campaign demonstrates k is *ill-conditioned on exactly this topology* (\|S12\| ≈ −94 dB makes Rollett's k a ratio of two nearly-cancelling fourth-decimal quantities: on record `20260918-210908-4293920` measured k spanned −3.169…25.6 across the sweep), so the binding row pins the single necessary-and-sufficient, numerically robust distance metric, with k still *reported* per `CLAUDE.md`'s k-factor rule. μ > 1 is equivalent in assertion strength to k > 1 + /\|S12·S21\| > 1 (both ⇔ unconditional stability) — a binding claim no weaker than the DRAFT's. **Standing on the matched DUT (records `issue-27-matched-pvt-verdict` and `issue-27-matched-dut-provenance`, DUT sha256 `151aec66…212ec64`):** across the full 10 MHz–30 GHz sweep (`sp dec 40 1e7 3e10`, 140 points) broadband μ (`mu_min`) is **1.000000370 at every one of the 45 cells** — **μ > 1 at 45/45, at numerical resolution, conditional on the Q ≈ 10 inductor-loss model**; in-band μ (`mu_band_min`) is at least **5.57074293** (wcs/1.62 V/125 °C); broadband k (`k_min`) is at least **49.1460055** (wcs/1.62 V/125 °C; reported beside μ, no bound); and the negative-resistance check holds at every cell — max \|S11\| (`s11_mag_max`) at most **0.998995826** (bcs/1.98 V/−40 °C), max \|S22\| (`s22_mag_max`) **0.999999631**. The T1 item-5 `matched_sp_stab` report (`20261117-054141-bdebb4d`) grades `mu_min` > 1, `s11_mag_max` < 1 and `s22_mag_max` < 1 at **27 of 27** typ/bcs/wcs corners (ngspice-47; IHP SG13G2 `fetched:0.3.0`; `models_lib_comparison` `not_comparable`; a `nonconvergence` warning at typ/bcs/wcs 1.620 V/−40 °C with every measurement returned). **The \|Δ\| the row requires is now reported (record `20261221-193859-cbf1fdf6`, evidence record `issue-679-matched-dut-determinant`, issue #679):** the same broadband bench — deck byte-identical to the three slices' — with \|Δ\| = \|S11·S22 − S12·S21\| retained at every one of the 140 points of the binding 10 MHz–30 GHz sweep, at **all 45 cells**: 6 300 samples, all finite, **\|Δ\| < 1 at every sample** — largest **0.998614357** at the 29.85 GHz sweep ceiling (in 45 of 45 cells the per-cell maximum lies there, spanning 0.998356253–0.998614357), smallest 0.0594480881 at 2.512 GHz just above the band; \|Δ\| at the 10 MHz floor is 0.8128–0.8191, so the determinant's closest approach to 1 is a 1.4e-3 margin at the ceiling, not a sub-ppm one. Beside it μ, k, max \|S11\| and max \|S22\| reproduce the slices **exactly at every cell** (495 comparisons of the eleven shared measurements against ngspice-46 `dc859418…` at 125 °C and ngspice-47 `39ca1adb…` at 27 °C and −40 °C, all reproduced by ngspice-47 `b53a1e33…`), and at four anchor points per cell \|Δ\| re-derived from the four committed complex S-parameters matches ngspice's own sample to 5.9e-9. With k > 1 and μ > 1 at every cell the three stability views agree. **Every quantity the row names is therefore on file and none breaches its bound, at the stated conditionality; whether that makes the row met is the operator's ruling, and no pass is claimed by this cell.** The item-5 `matched_sp_stab` envelope still carries the eleven-measurement request and omits \|Δ\| (not re-run). The broadband margin is **not relied on** — μ_min 1.000000370 and max \|S22\| 0.999999631 are one sub-ppm number at the 10 MHz sweep floor, set by the modelled inductor loss rather than transistor physics (referred to the operator). **Any inductor re-model re-runs this stability gate**, and per `CLAUDE.md` this row still **gates** the matching design: no match is final until the row is met across the whole sweep at every ratified cell — its status is **the operator's ruling** as of the \|Δ\| record above. Device mismatch and passive tolerance remain **unmeasured** (deterministic PVT corners only). k remains reported alongside and remains ill-conditioned on this topology (\|S12\| −90.291376 to −81.451652 dB, `s12_db_mid`, on this DUT; see the campaign README §"Why k is ill-conditioned"). Former stretch "k > 1.5" stays **dropped** on this evidence. |
| **IIP3** — numeric target **NOT RATIFIED** (kept DRAFT); measurement protocol RATIFIED | Numeric: former DRAFT **> 0 dBm** remains DRAFT — explicitly not ratified this pass and explicitly **not relaxed**. Protocol (binding definition for whenever the number is ratified): the two-tone transient bench of `sim/lna-characterization/testbench/tb_lna_iip3.spice.tmpl` — tones in the ratified band (f1 = 2.44140625 GHz, f2 = 2.44903564453125 GHz, Δ = 7.62939453125 MHz), FFT N = 65536 at 4 ps (bin = 3.814697265625 MHz), rectangular window, coherent bin-centered products, 1 µs discarded before the window, **double drive levels per cell with the 3:1 IM3 slope check mandatory**, ngspice `fft` + coherent-DFT cross-check | Number binding: at ratified 50 Ω ports, available-source-power-referred, after #26 (bias) and #27 (matching) re-measurement on this exact protocol — then a decision record of its own | `CLAUDE.md` + (4) | **The one row deliberately not force-ratified (tradeoff presented in full — values are never silently relaxed, but rows are not ratified without supporting evidence either). On the DR-0003 core it is finally a linearity result rather than a bias artefact, and it still misses:** with `I_C1` now held to **3.657–4.151 mA** across the whole box (was 25 µA–14.7 mA), measured IIP3 spans only **−2.32 to +0.50 dBm** at 2 mV/tone (record `20260926-122301-088c734`, `iip3_dbm_a2mv`) — a 2.8 dB spread instead of 31.7 dB — with the nominal cell at **−1.4171 dBm** and **2 of 45 cells** above the draft 0 dBm bar. The available-power reference still inflates it, but far less: the input now absorbs ~50 % of incident power (\|S11\| = 0.7026), so removing the mismatch term puts the device-plane intercept near **−4.4 dBm** at nominal (−1.4171 − 2.96), not the ≈ −11 dBm the historical `20260918-210908-4293920` disclosure recorded at \|S11\| = 0.933. Verdict is unchanged: keep the draft bar DRAFT, the protocol ratified, and bind the number after #27's matching network re-measures on this exact protocol (the 100 pF block and the base termination that dominates BJT IM3 both still change there). Holding ≥ 0 dBm as a *design* ambition now implies ~1.5–4.5 dB of linearity work — not ~9–11 dB — inside the ratified < 10 mW / ≤ 4.5 mA envelope. |
| **Supply** — RATIFIED | **1.80 V ± 10 %** (1.62–1.98 V), single rail, cascode `npn13G2` `Nx = 8` per [DR-0001](decision-records/0001-bias-supply-topology.md) (which record 0002 thereby ratifies) | The supply axis of the ratified corner box; `V_B2 = (11/12)·VDD` ratio-derived cascode base | (2) + (4) | Closes former open item 2. Basis: DR-0001's breakdown budget — worst-case device stress 1.116 V (`V_CE2`, α-low/VDD-high/wcs/−40 °C) and 1.097 V (`V_CE1`, α-high/VDD-high/bcs/125 °C) vs BVCEO(min) 1.4 V — now upgraded by committed extraction: **BVCEO ≥ 1.6126 V at the 500 µA/finger operating criterion across all 60 cells** (record `20260918-212948-013274f`); BVCER sustaining branches ≥ 2.03 V. The campaign swept exactly this ±10 % grid. Model-card lines re-verified against the resolved v0.3.0 checkout (2026-09-21); see source (2) and record 0002 for the honesty note on low-current criteria (at the 1 µA/finger *leakage* criterion two cells extract below 1.4 V — criterion-dependence stated, not hidden). |
| **Power (P_dc)** — RATIFIED | **< 10 mW** DC (whole block, core + bias network) | With the DR-0001 bias mandate held (`I_C ≤ 4.5 mA` over corners → DR-0001 budget ≤ 9.4 mW worst-case including bias overhead), across the ratified corner box; verification gated on #26 | (4) | **No longer a failing-spec case — and the margin is thin, which is disclosed rather than celebrated:** on the DR-0003 core (record `20260926-122301-088c734`) `I_C1` spans **3.657–4.151 mA**, so **0 of 45 cells** breach DR-0001's ≤ 4.5 mA mandate, and `P_dc` spans **7.187–9.768 mW**, so **0 of 45 cells** breach this row — but the worst cell (bcs/125 °C/1.98 V) sits **0.23 mW, i.e. 2.3 %, under the 10 mW bar**, which is not margin a layout or a matching network can be assumed to survive. Nominal P_dc is **8.486 mW** (`I_DD` = 4.714 mA, summary CSV `pdc_w`). The previous disclosure here — "21 of 45 cells (`I_C1` to 14.697 mA) … 20 of 45 … worst P_dc 29.64 mW" — described record `20260918-210908-4293920`'s placeholder resistive divider, a **different DUT**, and is retired by this measurement rather than by argument. Target **unchanged**. Former stretch "< 5 mW" **NOT ratified — dropped on the merits:** DR-0001 §1's NF-vs-power table shows the device wants `I_C` ≈ 4 mA (on the NF shoulder's flat top); < 5 mW needs `I_C` ≤ ~2.6 mA, spending ~0.2–0.5 dB of bare-device NF for a stretch that was never a requirement (dropping an unratified stretch is not a relaxation of the ratified bar). |

**IIP3 mismatch-inflation note** (the arithmetic behind that row's
device-plane numbers): the inflation term is `−10·log10(1 − |S11|²)`, and it
is a property of the DUT under measurement, not a constant. On the current
record (`20260926-122301-088c734`, DR-0003 core) \|S11\| = 0.7026, the
delivered power fraction 1−\|S11\|² = 0.5063, and the term is **+2.96 dB**.
On record `20260918-210908-4293920` (placeholder divider) \|S11\| = 0.933,
the fraction was 0.129 and the term **+8.9 dB** — that is the number record
0002 §"Evidence — IIP3" carries, and it belongs to that DUT. Removing the
input mismatch (driving the delivered fraction toward 1) removes the term
in either case.

## Verification corners (ratified)

**Process** {`typ` → `hbt_typ`, `bcs` → `hbt_bcs`, `wcs` → `hbt_wcs`; `sf`
and `fs` **fall back to `hbt_typ`** — `cornerHBT.lib` in the resolved v0.3.0
checkout ships exactly three real HBT sections, so `sf`/`fs` cells are
documented *duplicates* of `typ`, not independent corners (source (2);
`sim/README.md` §"Corner-label convention")} × **temperature** {−40, 27,
125} °C × **supply** {1.62, 1.80, 1.98} V. Read `wcs` as this repo's
`ss`-equivalent wherever older literature framing says "ss corner". This is
exactly the 45-cell grid the committed campaign ran.

**Not covered — recorded, not hidden:** passive-device corners
(`cornerCAP.lib`; there is no inductor SPICE/EM model at all in this PDK —
[#5](https://github.com/2AMLogic/sg13g2-lna/issues/5) / upstream
[`2AMLogic/klayout-tools#1519`](https://github.com/2AMLogic/klayout-tools/issues/1519),
both open at 0002's drafting) and therefore the L/C-mismatch axis the
former DRAFT S11/S22 binding corner named; mismatch/Monte-Carlo
(`*_mismatch`/`*_stat`); layout, parasitic extraction, pads/package; and
self-heating beyond the VBIC thermal network at ambient. These gaps gate
the *verification* of the ratified rows — they do not weaken the ratified
values themselves.

<a name="statistical-coverage-t1-item-6--no-statistical-evidence-exists-yet"></a>

## Statistical coverage (T1 item 6) — one pre-match DC mismatch campaign, no qualifying evidence

**This section only discloses coverage. It does not ratify, relax or
re-scope anything.** Every value and binding condition in the ratified
target table above, and every decision record, is unchanged. The heading
and the campaign statements below were corrected by decision record
[0006](decision-records/0006-statistical-coverage-names-the-pre-match-dc-campaign.md);
the anchor above keeps links to the former heading working.

**One statistical campaign is committed, and it measured the pre-match
DUT.** Record `20261105-080636-5383b49`
([summary](../sim/lna-bias-pvt/records/20261105-080636-5383b49-mc-summary.md),
issue [#90](https://github.com/2AMLogic/sg13g2-lna/issues/90)) is a DC
device-mismatch Monte Carlo of the full LNA netlist as it stood before the
matching networks. Its DUT sha256 `23f9445b…768d1` is the netlist now frozen
as `sim/pre-match-dut/lna.pre27.spice`, not the matched
`design/netlist/lna.spice` on `main` (`151aec66…212ec64`).

- **Bench:** one operating point (27 °C, VDD 1.80 V), DC `op` only, base
  seed 68001, sections `hbt_typ_mismatch` + `mos_tt_mismatch`, ngspice-46,
  PDK pin `v0.3.0`, fleet runner klt 0.9.0.
- **Runs:** 200 of 200 usable mismatch samples; a same-seed replay as a
  second fleet job (200 ordered samples, maximum difference 0); and a
  separate 20-sample control on the nominal sections with mismatch disabled,
  in which all 19 recorded quantities had zero spread. The seven
  observables `ic1`, `ic3`, `ib1`, `vb1`, `vbref`, `idd` and `pdc` were
  compared with deterministic record `20260921-173552-2aeafef` and agreed
  within a relative tolerance of 1e-4.
- **Observables:** `I_C1`, total `I_DD` and `P_dc`, beside the other bias
  currents and node voltages and the ten sampled device parameters, all
  read back per sample.

**No row of this specification has statistical (mismatch / Monte Carlo)
evidence on the matched DUT, and no row has evidence that T1 item 6 can
grade.** Every number in the ratified target table above is a deterministic
corner result, not a sampled one. Corner spread (for example `I_C1`
3.657–4.151 mA across the box) is process/temperature/supply spread. It is
not a mismatch distribution and does not stand in for one.

Two sources of statistical spread are kept apart here, because the existing
benches relate to them differently:

- **Device mismatch, supported by the PDK models.** The resolved v0.3.0
  checkout ships `hbt_typ_mismatch`, `hbt_bcs_mismatch`, `hbt_wcs_mismatch`
  and `hbt_typ_stat` in `cornerHBT.lib`, and `mos_{tt,ss,ff,sf,fs}_mismatch`
  and `mos_tt_stat` in `cornerMOShv.lib` (section names read from the local
  install, 2026-10-10). These sections apply to the DUT's real PDK devices:
  the `npn13G2` HBTs and the DR-0003 core's `sg13_hv_pmos`/`sg13_hv_nmos`.
  **The fleet DC mismatch campaign loads `hbt_typ_mismatch` and
  `mos_tt_mismatch` and supplies the 200-sample distribution**
  ([`sim/lna-bias-pvt`](../sim/lna-bias-pvt/README.md) §"Full-DUT DC
  mismatch campaign (issue #90)"). The separate
  [local activation probe](../sim/lna-bias-pvt/corners/mc-activation-probe-20261010/probe_mm.spice)
  also loads both sections and supplies activation evidence from one
  sample per run at one operating point. The PVT benches use the nominal
  sections only (the same README's §"Method limits", and
  [`sim/lna-characterization`](../sim/lna-characterization/README.md)
  §"PVT grid and corner scope"). The fleet record
  `20261105-080636-5383b49` measures that the sampling reaches the
  instantiated devices: all ten per-sample read-backs vary (the `area`
  factor of the six HBTs and `delvto` of four MOS devices), their sample
  standard deviations are tabulated beside the PDK's stated sigmas,
  corr(ln `I_C1`, ln(`q1_area`/`q3_area`)) is 0.9883, and the
  mismatch-disabled control shows no spread. The `bcs`/`wcs` HBT sections,
  the other MOS mismatch sections and both `*_stat` sections are loaded by
  no committed bench, and no RF bench loads any mismatch section.
- **Passive tolerance. No existing bench covers it.** Every R, C and L in
  the DUT is a generic ideal SPICE primitive with no tolerance, tempco or
  statistical model. See `sim/lna-characterization` §"Model limitations"
  item 1 and `sim/lna-bias-pvt` §"Method limits", "Ideal passives". The
  PDK's statistical resistor/capacitor libraries
  (`resistors_stat.lib`, `capacitors_stat.lib`) parameterize PDK passive
  devices, which the DUT does not instantiate. No inductor model exists at
  all ([#5](https://github.com/2AMLogic/sg13g2-lna/issues/5)). As a result,
  the committed device-mismatch campaign held every passive at its exact
  value (its record lists resistor/passive tolerance as unmeasured), and
  the same run on the current netlist would hold every R, L and C exact
  too. **Resistor-ratio, capacitor and inductor tolerance are unmeasured.**

Per-row statistical standing:

| Ratified row | Statistical standing | How device mismatch can reach it | Statistical evidence today |
|---|---|---|---|
| **Power (P_dc)**, together with DR-0001's `I_C1 ≤ 4.5 mA` mandate named in its binding conditions | **Initial statistical observables**: `I_C1`, total `I_DD` and `P_dc = VDD·I_DD` of the full committed DUT, as probed by the `sim/lna-bias-pvt` bench | Mismatch among the DR-0003 core's mirror/servo devices and the HBTs moves the bias current, so it also moves `I_DD` and `P_dc` | **A pre-match DC observation at one operating point. None on the matched DUT, and none that grades the row.** Record `20261105-080636-5383b49` (pre-match DUT `23f9445b…768d1`, 27 °C, 1.80 V, 200 usable samples; mean and sample standard deviation): `I_C1` 4.0423 and 0.59516 mA, `I_DD` 4.8169 and 0.59809 mA, `P_dc` 8.6704 and 1.0766 mW. It counts **31 of 200** samples with `I_C1` > 4.5 mA and **20 of 200** with `P_dc` ≥ 10 mW (equality counts), and it states that these are finite-sample observations at one operating point, not a qualified yield figure and not a `klt yield` verdict. The thin corner margin (worst cell 0.23 mW under the bar) is why this row was measured first |
| **Gain (S21)**, **Noise figure**, **IIP3** | **Statistically unmeasured** | Through the operating point (`I_C1`, `V_CE`), which the characterization bench records beside every number, and through the HBT's own model parameters | **None** |
| **Input match (S11)**, **Output match (S22)** | **Statistically unmeasured.** These rows are *not* classified as inherently non-statistical | The device's input and output impedances depend on its bias point and parameters. The passives are fixed only because the model makes them ideal, and that is the uncovered tolerance axis above, not evidence of zero spread | **None** |
| **Stability** (μ, with k, \|Δ\| and the negative-resistance check) | **Statistically unmeasured.** *Not* classified as inherently non-statistical | μ is computed from the same S-parameters as above. The broadband deficit is ppm-scale (minimum μ = 0.99999592), so a small spread in either direction cannot be ruled out as negligible | **None** |
| **Supply** | A binding condition (the supply axis of the corner box), not a measured response | The breakdown margin behind it rests on corner extraction. Statistical spread of BVCEO is unmeasured | **None** |
| **Band** | A definition, not a measured quantity | — | Not applicable |

No mismatch-induced RF sensitivity is ruled out by anything in this repo.
The RF rows have no statistical measurement because none has been made, not
because their physics is non-statistical. Earlier proposal text in
[#68](https://github.com/2AMLogic/sg13g2-lna/issues/68) classified
S-parameters and stability as non-statistical. **This specification does
not adopt that classification.**

**The committed campaign, and what it does and does not establish.** The
first statistical campaign was tracked by
[#90](https://github.com/2AMLogic/sg13g2-lna/issues/90), which is closed.
**It ran on 2026-11-05 and its record is `20261105-080636-5383b49`**,
described at the top of this section. It was a fleet-submitted `klt sim`
`monte_carlo` request on the pre-match snapshot used for that run, now
frozen as `sim/pre-match-dut/lna.pre27.spice` with recorded DUT sha256
`23f9445b…768d1`, through the `sim/lna-bias-pvt` bench, at a single nominal
point (27 °C, 1.80 V, typ sections with per-instance mismatch). It reports the DC
observables above. That distribution:

- describes the **pre-match DUT**, not the matched DUT on `main`. No
  statistical run of any kind exists on the matched netlist;
- describes **one operating point**, not the 45-cell PVT box, so it
  establishes **no full-PVT yield**;
- covers **device mismatch only**, as far as the record's read-backs show
  the sampling reaching the instantiated models (see the device-mismatch
  item above). It covers **no passive tolerance**;
- covers the **DC rows only**. It establishes **no statistical compliance
  for Gain, NF, IIP3, S11, S22 or Stability**, since no RF bench was in its
  scope;
- is a sample of finite size. Its tail counts against the `I_C1 ≤ 4.5 mA`
  and `< 10 mW` bars are observations, **not a qualified yield estimate and
  not a `klt yield` verdict**.

**The T1 item 6 statement for this block.**
[`signoff/t1-report.json`](../signoff/t1-report.json) grades item 6 `unmet`
with reason `no_evidence` and no citation, because `signoff/manifest.json`
cites nothing for it. The committed campaign does not move that grade, for
the two reasons [`signoff/README.md`](../signoff/README.md) gives: item 6
accepts only a `klt yield` envelope and the record is an ngspice Monte
Carlo summary, and the record measured the pre-match netlist. Four things
are outstanding, with no committed evidence of any kind: a `klt yield`
envelope on the matched DUT; a statistical measurement of any RF row;
passive tolerance; and statistical yield across the PVT box. Which of them
this block pursues, or whether item 6 is declared a gap, is an open
direction question in [`ROADMAP.md`](../ROADMAP.md) and is not decided
here.

## Open items that gate verification of the ratified rows

1. **#26 — replace the placeholder bias divider: CLOSED (2026-09-21),
   delivered by DR-0003 (issue #33 / PR #40).** The re-baseline campaign
   against the landed core (record `20260926-122301-088c734`, issue #49)
   measures `I_C1` = **3.657–4.151 mA** across the box — a 1.13× spread
   where the placeholder divider gave ~590× — so the Gain, NF, IIP3 and
   Power rows' PVT numbers now do characterize what they appear to. What
   that re-baseline exposed in its place is recorded in those rows'
   disclosure notes and is **not** a bias artefact: `NFmin` ≥ 1.7389 dB (290 K-referenced) at
   every cell puts the ratified NF row out of reach of any matching
   network at this operating point, and the Gain row's conjugate-match
   basis (14.42 dB) now sits below its own 15 dB bar (reachable at Q ≥ 3 once
   the S22 output network exists; decision record 0004, Evidence 2).
2. **#27 — design the input/output matching networks**, clearing the
   stability gate first (μ > 1 across 10 MHz–30 GHz at every ratified cell
   before any match is declared final, per `CLAUDE.md`). Blocked in practice
   on the inductor-model gap above. Gates Gain, NF, S11, S22, and the IIP3
   re-measurement that must precede that row's own ratification.
3. **Passive-model + mismatch coverage.** Until inductor models exist no
   S11/S22/gain/NF number is verified against a physical passive — the
   campaign's model-limitations statement stands: ideal passives make all
   of those numbers optimistic and stability numerically degenerate.
4. **#25 — NF source reference temperature.** For this spec the reference is
   pinned at T0 = 290 K from here on (the port-convention section); the
   historical hbt-characterization records' 300.15 K convention remains
   historical. Future benches in this repo use `nf290`.

Items 1 (band) and 4 (device noise-optimum sizing) of the former "must close
before ratification" list were closed by this record and DR-0001 (the hbt
record `20260910-200059-7da7038` supplies the optimum-bias table DR-0001
cites); item 2 (bias/supply topology) was closed by DR-0001 + 0002; item 3
(matching-network passives) is retained above as item 3.

Decision records live in [`spec/decision-records/`](decision-records/) —
one decision per record, `NNNN-<slug>.md`, numbered sequentially,
append-only: supersede, never edit. Start from
[`decision-records/TEMPLATE.md`](decision-records/TEMPLATE.md). A row above
is ratified only when a **ratified** decision record says so; record 0002
is that record for the RATIFIED rows of this table.
