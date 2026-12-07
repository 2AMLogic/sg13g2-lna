# Issue #380 — matched-DUT provenance record for the `issue-27-matched-pvt-verdict` figures

This is the append-only characterization record that
[DR-0004's Amendment 2026-11-17](../../../spec/decision-records/0004-achievable-gain-nf-power-envelope.md#amendment-2026-11-17--the-narrow-disclosure-cell-refresh-becomes-builder-work)
(conditions 2, 4 and 5) requires before a Builder may quote the #27 verdict in
a `spec/target-spec.md` disclosure cell. It ties every figure of
[`issue-27-matched-pvt-verdict.md`](issue-27-matched-pvt-verdict.md) to its
contributing slice, analysis, summary-CSV column, engine build, model
provenance, solver warnings and coverage, and it verifies the deck chain behind
the T1 item-5 envelopes the cells also cite.

**No new simulation was run.** Every number below is read from committed
files and is quoted at the precision of the file named beside it. This record
is a synthesis, not a conformance claim: it ratifies nothing, changes no
threshold, and asserts no row status that a cited report does not state. The
operator ruling that authorises it is the `evidence-first` resolution recorded
on #380 (2026-12-06).

## 1. The DUT

`sha256sum design/netlist/lna.spice` at the refresh commit:

```
151aec66ade8f05257795721527b580014edda14793bdafb2a0816d1a212ec64
```

`840bead5` (`origin/main` when this record was written, the DUT's last
revision being `dd6c5be0`); this issue's change set does not touch `design/`,
so the hash is the same at every commit of the refresh. The DUT is the
DR-0003 flat-reference core plus the `lp_noise` matching network with its
Q ≈ 10 loss resistors (`Rle`, `Rlc`, `Rlb`) plus the xout DC bleed.

The DUT matches every cited source's DUT field:

| Source | Where it states the DUT | Stated sha256 |
|---|---|---|
| `records/20261106-054735-64b37ae.md`, `…20261116-022647-eacd53a.md`, `…20261116-023212-eacd53a.md` | the `**DUT**` line | `151aec66ade8f052…ec64` (full) |
| the three slices' decks, `netlist-snapshots/<record-id>/matched_*.spice` | header line 4, `* DUT: design/netlist/lna.spice (matched) sha256 …` | `151aec66ade8f052…ec64` (full), 11 decks |
| `records/issue-27-matched-pvt-verdict.md` | §Claim | `151aec66ade8f052…ec64` (full), commit `dd6c5be` |
| item-5 decks, `netlist-snapshots/20261117-054141-bdebb4d/matched_*.spice` | header line 4 | `151aec66ade8f052…ec64` (full), 4 decks |
| `records/20261117-040629-30d1235a.md` (#337) | the `**DUT**` line and its 6 deck headers | `151aec66ade8f052…ec64` (full) |

The inlined `.subckt lna … .ends` body of every deck equals the committed
netlist's body (the netlist emits those two markers as `**` comments; the
harness uncomments exactly those two lines and alters no device line). All
four `*.pdk-provenance.json` files of the dated records above are
byte-identical (sha256 `cfc05055463206753923dbbf71de47879ec1c8469ec8bbfe0a8fe7a7551a5682`).
Standing in the [register](../README.md#which-dut-each-record-describes--read-this-before-quoting-any-number):
**present-dut**.

## 2. The contributing evidence, slice by slice

The 45-cell grid is a *set* of three single-temperature slices of the issue
#56 harness, variant `matched`, each run as a separate `klt sim` batch job per
analysis. The decks are byte-identical across all three slices and the item-5
snapshot (§6), so the slices differ only in their corner box, their engine
build and their client/runner metadata.

| | [`20261106-054735-64b37ae`](../corners/20261106-054735-64b37ae/) | [`20261116-022647-eacd53a`](../corners/20261116-022647-eacd53a/) | [`20261116-023212-eacd53a`](../corners/20261116-023212-eacd53a/) |
|---|---|---|---|
| Temperature, cells | 125 °C, 15 | 27 °C, 15 | −40 °C, 15 |
| Process × supply | typ, bcs, wcs, sf, fs × 1.62, 1.80, 1.98 V | same | same |
| Analyses (report files) | `noise`, `sp_band`, `sp_stab` — **no `op`** | `noise`, `op`, `sp_band`, `sp_stab` | `noise`, `op`, `sp_band`, `sp_stab` |
| Engine | **ngspice-46**, binary sha256 `dc859418bedd0478ff439a2d3e2e09f4386a7f4d5e3f17671953e101a000cc60` (KLU, built 2026-10-01) | **ngspice-47**, binary sha256 `39ca1adb826660324c3626f72bd946ec40704f0f3fc8e243c623f76e24b3eee2` (KLU, built 2026-11-13) | **ngspice-47**, same binary |
| Client / runner klt | `0.9.2.dev47+g581de87616d8` / `0.9.0` | `0.9.3.dev16+gdcf18e2e0c03` / `0.9.0` | `0.9.3.dev16+gdcf18e2e0c03` / `0.9.0` |
| Batch jobs | `klt-sim-4b509a629618` (noise), `klt-sim-268bf7f63976` (sp_band), `klt-sim-97444dec1ec2` (sp_stab) | `klt-sim-73d61093b9a4`, `klt-sim-315d960c58b5` (op), `klt-sim-6ff951463704`, `klt-sim-e6044fc359b6` | `klt-sim-541914b4f7b9`, `klt-sim-5f2fe2b54c06` (op), `klt-sim-2ce19a9153d2`, `klt-sim-827f2fc4112b` |
| PDK | `ihp-sg13g2` `fetched:0.3.0`, tarball-marker verified, `records/20261106-054735-64b37ae.pdk-provenance.json` | same route, `records/20261116-022647-eacd53a.pdk-provenance.json` | same route, `records/20261116-023212-eacd53a.pdk-provenance.json` |
| `environment.remote.models_lib_comparison` | **field absent** | `not_comparable` (`runner_hash_unavailable`) | `not_comparable` (`runner_hash_unavailable`) |
| `nonconvergence` warnings | none (0 of 15) | none (0 of 15) | **5 of 15**: typ, bcs, wcs, sf, fs at 1.620 V, in all four analyses |
| Coverage (`corners/<id>/coverage.json`) | `complete`, 15/15 per analysis, `issues: []` | `complete` | `complete` |

Model inputs, pinned where the runner-hash comparison could not be: every
slice report and every item-5 report records the same twelve staged model
libraries — `staged_model_inputs[].source_sha256` and the runner-side
`remote.runner_model_inputs[].sha256` are identical in all fifteen reports —
and those source hashes equal `model_inputs[].sha256` in the (byte-identical)
`*.pdk-provenance.json` files: `cornerHBT.lib` `bae3d705445de8d…`,
`cornerMOShv.lib` `5a1f862dc304fdfe…`, `sg13g2_hbt_mod.lib`,
`sg13g2_hbt_mod_mismatch.lib`, `sg13g2_hbt_stat.lib`, `sg13g2_moshv_mod.lib`,
`sg13g2_svaricaphv_mod.lib`, `sg13g2_moshv_mismatch.lib`,
`sg13g2_moshv_mod_mismatch.lib`, `sg13g2_svaricaphv_mod_mismatch.lib`,
`sg13g2_moshv_stat.lib`, `sg13g2_moshv_parm.lib` (full hashes in the provenance
JSON). The three OSDI binaries (`psp103.osdi` `2e4299c4683997e2…`,
`psp103_nqs.osdi` `839b164483205601…`, `mosvar.osdi` `25e64a374ab523db…`)
are hashed in the provenance JSON and in the item-5 reports'
`osdi_preload_runner_resolved`; the slice reports list the same three entries
without a hash. The provenance JSON states its own boundary: "textual
.lib/.include closure … not a proof of completeness".

Two further envelopes complete the grid's coverage and are cited in the
cells with their own provenance:

- **T1 item-5 envelopes** [`20261117-054141-bdebb4d`](../netlist-snapshots/20261117-054141-bdebb4d/)
  (`reports/matched_{op,sp_band,sp_stab,noise}.report.json`, cited from
  [`signoff/manifest.json`](../../../signoff/manifest.json) `evidence["5"]`):
  ngspice-47 (`39ca1adb…`), client klt `0.9.3.dev291+g9ddf73155117`, runner
  `0.9.0`, jobs `klt-sim-d86c6b518089` (op), `klt-sim-5c550a4f5098`
  (sp_band), `klt-sim-baf369552ee6` (sp_stab), `klt-sim-eb3790fda102`
  (noise); PDK `ihp-sg13g2` `fetched:0.3.0`; `models_lib_comparison`
  `not_comparable` (`runner_hash_unavailable`) in all four; staged model
  inputs identical to the slices'; **27 corners** (typ, bcs, wcs × 1.62,
  1.80, 1.98 V × −40, 27, 125 °C) per analysis with the ratified limits
  injected; `nonconvergence` at **3 of 27** corners (typ, bcs, wcs at
  1.620 V/−40 °C) in each of the four analyses.
- **#337 `matched_op`** [`corners/20261117-040629-30d1235a/matched_op.report.json`](../corners/20261117-040629-30d1235a/matched_op.report.json):
  ngspice-47 (`39ca1adb…`), client klt `0.9.3.dev272+ga7650aa5f17b`, job
  `klt-sim-2d9fc27d9f51`, PDK `fetched:0.3.0`
  (`records/20261117-040629-30d1235a.pdk-provenance.json`),
  `models_lib_comparison` `not_comparable`; 45 corners, **no limits**
  (`coverage.measurements_with_limits = 0`); `nonconvergence` at **5 of 45**
  (the same five 1.620 V/−40 °C corners).

### Bench definitions behind the columns (from the committed decks and requests)

- `sp_band`: `sp lin 11 2.4e9 2.4835e9 1`, port sources `portnum 1/2 z0 50`,
  `.options gmin=1e-10 tnom=27`; `s21_db_min = vecmin(db(s_2_1))`,
  `s11_db_worst = vecmax(db(s_1_1))`, `s22_db_worst = vecmax(db(s_2_2))`,
  `s12_db_mid = db(s_1_2)[5]`, `mu_band_min`/`k_band_min` = in-band Edwards–Sinsky
  μ and Rollett k minima, `nf_sp_db_worst = vecmax(real(NF))` (analysis-temperature
  reference), `nfmin_sp_db_mid = real(NFmin[5])`.
- `sp_stab`: `sp dec 40 1e7 3e10` (140 points, 10 MHz–30 GHz);
  `mu_min`, `k_min`, `s11_mag_max = vecmax(mag(s_1_1))`,
  `s22_mag_max = vecmax(mag(s_2_2))`, counters `n_mu_lt1`, `n_k_lt1`,
  `n_s22_gt1`, `s11_mag_gt1_n`, `n_pts`. The request declares **no |Δ|
  measurement**. `n_s22_gt1` and `s11_mag_gt1_n` count points *above
  1.000001*, i.e. they are +1 ppm counters, not strict > 1 counts; the strict
  statement is the `*_mag_max` value itself.
- `noise`: `noise v(nfout) vin lin 11 2.4e9 2.4835e9` with noiseless 50 Ω
  terminations; `nf290_db_* = 10*log10(1 + inoise_spectrum^2/(4·k·290·50))`,
  i.e. the analytic **T0 = 290 K** source reference;
  `nf290_db_worst = vecmax(...)` over the 11 points.
- `op`: `ic1`, `ic2`, `ib1`, `ve1`, `vbe1`, `vce1`, `vce2`, `idd`, `pdc`.

## 3. Coverage gaps and solver warnings (every one, not only the load-bearing ones)

1. **Mixed engine build across the grid.** The 125 °C slice ran on
   ngspice-46 (`dc859418…`); the 27 °C and −40 °C slices and all item-5
   envelopes ran on ngspice-47 (`39ca1adb…`). The item-5 envelopes re-ran the
   nine 125 °C typ/bcs/wcs corners on ngspice-47 and reproduce the slice
   values exactly (§4), which bounds the engine effect for those corners; the
   six 125 °C sf/fs corners exist only as ngspice-46 results.
2. **An analysis missing from a slice.** The 125 °C slice ran no `op`, so the
   45-cell grid holds `pdc`/`ic1` at **30 of 45** cells. The 125 °C `op`
   cells exist only in the item-5 `matched_op` envelope (27 corners, graded)
   and the #337 `matched_op` report (45 corners, ungraded).
3. **No runner-side model-library comparison anywhere.** `models_lib_comparison`
   is absent from the 125 °C reports and `not_comparable`
   (`runner_hash_unavailable`) everywhere else. The staged-input hashes (§2)
   are what is actually pinned.
4. **Corner box not fully covered by a graded verdict.** The item-5 envelopes
   grade 27 typ/bcs/wcs corners. The ratified 45-cell box also carries `sf`
   and `fs`, which select `hbt_typ` (the PDK ships three real HBT sections)
   but **real** `mos_sf`/`mos_fs` sections; those 18 cells are measured in the
   slices with **no limits** (`coverage.measurements_with_limits = 0`,
   inapplicable reason `characterization_without_limits`). No committed report
   states a graded verdict over all 45 cells for any RF row.
5. **No statistical evidence.** No request loads `*_mismatch`/`*_stat`
   sections or a passive corner; the inductor loss is a fixed Q ≈ 10 model.
   Device mismatch and passive tolerance are unmeasured for every row.
6. **|Δ| is not reported** by any broadband report (three slices and item-5),
   although the Stability row requires it beside μ and k.
7. **NF is a sampled maximum.** `nf290_db_worst` is the largest of 11 discrete
   in-band points (8.35 MHz spacing); at all 45 cells it equals `nf290_db_hi`
   at `nf290_f_at_worst_hz = 2483500000.0`. A peak narrower than the spacing
   would be missed; this is not a continuous-band bound.
8. **The broadband μ margin is at numerical resolution.** `mu_min =
   1.00000037` and `s22_mag_max = 0.999999631` are identical at every cell of
   every slice and at all 27 item-5 corners; the #27 verdict locates both at
   the 10 MHz sweep floor, where μ = 1/|S22| to printed precision, and shows
   the margin is set by the modelled inductor loss. This record does not rely
   on it.
9. **No two-tone result in the three slices.** The only post-match IIP3 is
   #337's (§9).

Solver warnings, with affected corners and recorded outcomes:

- `nonconvergence` (`Warning: Dynamic gmin stepping failed`), −40 °C slice,
  **5 of 15** corners — typ, bcs, wcs, sf, fs at 1.620 V — in each of the four
  analyses. Every warned corner: engine exit code 0, corner status `pass`,
  **every requested measurement returned** (15/15 `noise`, 9/9 `op`, 13/13
  `sp_band`, 11/11 `sp_stab`, none null). The committed log for the typ corner
  ([`corners/20261116-023212-eacd53a/set/matched_sp_stab.request/typ_1p620V_n40C/ngspice.log`](../corners/20261116-023212-eacd53a/set/matched_sp_stab.request/typ_1p620V_n40C/ngspice.log),
  the same deck and engine as the item-5 run) shows dynamic gmin stepping
  failed, true gmin stepping failed, then **source stepping completed**.
- `nonconvergence`, item-5 envelopes, **3 of 27** corners (typ, bcs, wcs at
  1.620 V/−40 °C) in each of the four analyses, same message; every warned
  corner returned every measurement with engine exit 0. Outcome by envelope:
  the `op`, `sp_band` and `sp_stab` limits **passed** at those corners; the
  `noise` limit **failed** there, as it does at all 27 corners.
- `nonconvergence`, #337 `matched_op`, **5 of 45** corners (the same five
  1.620 V/−40 °C cells), all measurements returned; same log sequence in
  [`corners/20261117-040629-30d1235a/set/matched_op/typ_1p620V_n40C/ngspice.log`](../corners/20261117-040629-30d1235a/set/matched_op/typ_1p620V_n40C/ngspice.log).
- `model_bin_range_preflight` (warning, instance `XMis` `sg13_hv_pmos`
  `w=512u`): a client preflight advisory present at the top level of **every**
  report, slices and envelopes alike. No corner aborted: all engine exit
  codes are 0 and no corner is `errored` or `inconclusive`.
- Client-side batch advisories (`corners/*/set.stderr.log`,
  `matched_*.stderr.log`): the job-bound-above-fleet-ceiling notice only;
  every job reached `done`, no `batch_job_timeout`.

## 4. Bench-equivalence anchor: the item-5 envelopes versus the 45-cell grid

Pairing each item-5 corner with the same corner's row in the slices'
`records/<record-id>-summary.csv`: **all 1215 corner-measurements are exactly
equal** as parsed floats — `sp_band` 351 (27 × 13), `sp_stab` 297 (27 × 11),
`noise` 405 (27 × 15), `op` 162 (18 × 9; the 125 °C `op` corners have no
slice counterpart). That includes the nine 125 °C corners that moved from
ngspice-46 (slice) to ngspice-47 (envelope). The graded 27-corner figures and
the 45-cell observations are therefore one measurement, not two.

## 5. The 45-cell figures, each with its provenance

Reduced over the 45 `matched` rows of the three `-summary.csv` files (15
each); corners are written `<process>/<VDD>/<temperature>`. "Worst" is the
value closest to (or beyond) the ratified limit.

| Quantity | Column (analysis) | Worst of 45 | Best of 45 | Nominal typ/1.80 V/27 °C | Engines (125 / 27 / −40 °C) | Item-5 graded result, 27 corners |
|---|---|---|---|---|---|---|
| in-band \|S11\| | `s11_db_worst` (`sp_band`) | **−11.11244** dB (bcs/1.98 V/−40 °C) | −12.212797 dB (wcs/1.62 V/125 °C) | −11.546982 dB | 46 / 47 / 47 | `s11_db_worst` < −10 dB: **pass**, worst −11.11244 at `bcs/1.980V/-40C` (margin 1.1124399999999994) |
| in-band \|S22\| | `s22_db_worst` (`sp_band`) | **−14.965332** dB (wcs/1.62 V/125 °C) | −15.638365 dB (fs/1.62 V/27 °C) | −15.601388 dB | 46 / 47 / 47 | `s22_db_worst` < −10 dB: **pass**, worst −14.965332 at `wcs/1.620V/125C` (margin 4.965332); 27-corner best −15.638351 at `typ/1.620V/27C` |
| in-band \|S21\| | `s21_db_min` (`sp_band`) | **18.7162981** dB (wcs/1.62 V/125 °C) | 20.9115822 dB (bcs/1.98 V/−40 °C) | 20.0355393 dB | 46 / 47 / 47 | `s21_db_min` > 15 dB: **pass**, worst 18.7162981 at `wcs/1.620V/125C` (margin 3.7162980999999995) |
| in-band μ | `mu_band_min` (`sp_band`) | 5.57074293 (wcs/1.62 V/125 °C) | 6.03823216 (fs/1.62 V/27 °C) | 6.01307652 | 46 / 47 / 47 | not graded |
| broadband μ | `mu_min` (`sp_stab`) | **1.00000037**, identical at all 45 | — | 1.00000037 | 46 / 47 / 47 | `mu_min` > 1: **pass**, 1.00000037 at `typ/1.620V/-40C` (margin 3.699999999717818e-07), tied at all 27 |
| broadband k | `k_min` (`sp_stab`) | 49.1460055 (wcs/1.62 V/125 °C) | 105.073682 (bcs/1.98 V/−40 °C) | 72.4459849 | 46 / 47 / 47 | 49.1460055 at `wcs/1.620V/125C`; **no bound** declared |
| max \|S11\| broadband | `s11_mag_max` (`sp_stab`) | 0.998995826 (bcs/1.98 V/−40 °C) | 0.998989701 (wcs/1.62 V/125 °C) | 0.998993621 | 46 / 47 / 47 | `s11_mag_max` < 1: **pass**, 0.998995826 at `bcs/1.980V/-40C` (margin 0.0010041739999999688) |
| max \|S22\| broadband | `s22_mag_max` (`sp_stab`) | **0.999999631**, identical at all 45 | — | 0.999999631 | 46 / 47 / 47 | `s22_mag_max` < 1: **pass**, 0.999999631 at `typ/1.620V/-40C` (margin 3.690000000000637e-07), tied at all 27 |
| counters | `n_mu_lt1`, `n_k_lt1`, `n_s22_gt1`, `s11_mag_gt1_n` (`sp_stab`) | 0 at all 45 cells (`n_pts` = 140) | — | 0 | 46 / 47 / 47 | 0 at all 27 |
| \|S12\| mid-band | `s12_db_mid` (`sp_band`) | −81.451652 dB (wcs/1.62 V/125 °C) | −90.291376 dB (bcs/1.98 V/−40 °C) | −86.125401 dB | 46 / 47 / 47 | not graded |
| NF at 290 K | `nf290_db_worst` (`noise`) | **4.37793746** dB (wcs/1.98 V/125 °C) | 2.56906577 dB (bcs/1.98 V/−40 °C) | 3.3354521 dB | 46 / 47 / 47 | `nf290_db_worst` < 1.5 dB: **fail at 27 of 27**, worst 4.37793746 at `wcs/1.980V/125C` (margin −2.87793746), best 2.56906577 at `bcs/1.980V/-40C` |
| raw `sp` NF | `nf_sp_db_worst` (`sp_band`) | 3.55552986 dB (wcs/1.98 V/125 °C) | 3.01790882 dB (bcs/1.98 V/−40 °C) | 3.25599091 dB | 46 / 47 / 47 | not graded |
| raw `sp` NFmin | `nfmin_sp_db_mid` (`sp_band`) | 3.36692169 dB (wcs/1.62 V/125 °C) | 2.72502281 dB (bcs/1.98 V/−40 °C) | 3.02129697 dB | 46 / 47 / 47 | not graded; analysis-temperature reference, band mid |
| `I_C1` | `ic1` (`op`) | 0.00415097376 A (bcs/1.98 V/−40 °C) | 0.0037479774 A (wcs/1.62 V/27 °C) | 0.00394020888 A | — / 47 / 47 (**30 cells**) | `ic1` ≤ 0.0045 A: **pass**, max 0.00415097376 at `bcs/1.980V/-40C`, min 0.00365726215 at `wcs/1.620V/125C` |
| `P_dc` | `pdc` (`op`) | 0.0097610823 W (bcs/1.98 V/27 °C) | 0.00730166747 W (wcs/1.62 V/27 °C) | 0.00848579972 W | — / 47 / 47 (**30 cells**) | `pdc` < 0.01 W: **pass**, max 0.0097681213 at `bcs/1.980V/125C`, min 0.00718643653 at `wcs/1.620V/125C` |

Per-slice ranges of the two NF columns (15 corners each), used in §8:

| Slice | `sp` reference | `nf_sp_db_worst` (dB) | `nf290_db_worst` (dB) |
|---|---|---|---|
| 125 °C | 398.15 K | 3.14898249–3.55552986 | 3.91294021–4.37793746 |
| 27 °C | 300.15 K | 3.06547377–3.47772041 | 3.14176411–3.56071049 |
| −40 °C | 233.15 K | 3.01790882–3.44496931 | 2.56906577–2.95177919 |

Every figure agrees with the #27 verdict at that record's printed precision
(−11.1124, −14.9653, 18.7163, 1.000000370, 49.1460, 0.998996, 0.999999631,
4.3779, 2.5691, 9.7611 mW at the corners named there).

## 6. Item-5 deck-chain verification (DR-0004 condition 5)

For each of the four envelopes cited under `evidence["5"]`:

| Envelope | `signoff/manifest.json` `content_hash` | report `provenance.input.content_hash` | `sha256sum` of the snapshot's whole bench deck | `cmp` with the source record's matched deck | Deck DUT stamp |
|---|---|---|---|---|---|
| `matched_op` | `sha256:ee72de06c96fe94d6be55ddfcb0a3b2a7b5a108e0958aa67e7419058c56473b9` | same | `ee72de06c96fe94d6be55ddfcb0a3b2a7b5a108e0958aa67e7419058c56473b9` (`matched_op.spice`) | identical to `netlist-snapshots/20261116-023212-eacd53a/matched_op.spice` | `151aec66ade8f052…ec64` |
| `matched_sp_band` | `sha256:f0ee9ce4f138ee4ba1d7fac67ea1ca5da5c458086d92a5c9bbfa27ec3003ad83` | same | `f0ee9ce4f138ee4ba1d7fac67ea1ca5da5c458086d92a5c9bbfa27ec3003ad83` | identical | `151aec66ade8f052…ec64` |
| `matched_sp_stab` | `sha256:9f66719d7ede34aa81b3280511672b78101d1c244d5ce2e76f817b3fa712efa2` | same | `9f66719d7ede34aa81b3280511672b78101d1c244d5ce2e76f817b3fa712efa2` | identical | `151aec66ade8f052…ec64` |
| `matched_noise` | `sha256:c13b80c340e98200031787ab2e35fd713f1b170deee4a81faf642160983571b2` | same | `c13b80c340e98200031787ab2e35fd713f1b170deee4a81faf642160983571b2` | identical | `151aec66ade8f052…ec64` |

Every link holds: the manifest pins each envelope to the SHA-256 of the whole
bench deck it was produced against (`provenance.input.content_hash`, role
`netlist`); each deck is byte-identical to the named source record's matched
deck (`20261117-054141-bdebb4d` → `20261116-023212-eacd53a`, per DR-0004);
each deck header stamps the full DUT sha256 of §1; and the source record is
`present-dut` with the per-slice provenance of §2. The same four decks are
also byte-identical across the 27 °C and 125 °C slices (`op` excepted on the
125 °C slice). For completeness, the committed report files themselves hash
to `1a57f9e53861ff478e144112a0147b869fc100a83b1931c7bc42adb484dab74e`
(`noise`), `3f5d6fdde68481063c1ab60c149f87e60502688e42673330920ee7612ad01ad1`
(`op`), `1d443f24beb2cbb76fc72b0c6685fa9b93ed5f65a267ece5b85231d40c1adb64`
(`sp_band`) and `a5b93d69ca75fd1eccab09fce0e84a7cfd70346a143d51f4ce62f5fd7a4cc686`
(`sp_stab`); the manifest pin is the deck hash, not these. **No link is
missing and no hash mismatches, so no figure is withheld on this ground.** The
envelopes' own reduced verdicts, with the binding corner per row, are
[`20261117-054141-bdebb4d-envelope-verdict.md`](../netlist-snapshots/20261117-054141-bdebb4d/20261117-054141-bdebb4d-envelope-verdict.md).

## 7. The sub-ppm stability margin, stated and not relied on

The item-5 `matched_sp_stab` envelope grades `mu_min` > 1 and `s22_mag_max`
< 1 with binding corner `typ/1.620V/-40C` — one of its three `nonconvergence`
corners — and both extrema tie at all 27 corners at reported precision
(1.00000037 and 0.999999631). The #27 verdict's 9911-point probe locates
`mu_min` at the 10 MHz sweep floor, where the reverse transmission the verdict
gives as \|S12\| ≈ −94 dB (in-band `s12_db_mid` is −90.291376 to −81.451652 dB
in the slices) collapses the Edwards–Sinsky denominator onto \|S22\|
(1/0.999999631 = 1.000000369), so the two figures are one number: the
low-frequency asymptote of the Q ≈ 10 lossy output network, independent of
PVT. Per DR-0004 this record **does not rely
on that margin** and the Stability row stays FAILING-SPEC: |Δ| is unreported
(gap 6), and any refresh that would lean on the margin is referred to the
operator with the corner and warning named here.

## 8. NF: the two benches at a common 290 K reference

The ratified NF row specifies 50 Ω `sp` ports; the #27 verdict compares the
ratified limit with `nf290_db_worst` from the `noise` bench. The committed
columns establish that these are the same quantity once referenced to 290 K:

- Raw pairing (`nf290_db_worst` − `nf_sp_db_worst`, 45 cells): largest
  absolute difference **0.82240760 dB** = 4.37793746 − 3.55552986 at
  wcs/1.98 V/125 °C — the two benches' reference temperatures differ.
- Method: convert each raw `sp` value to linear noise factor
  `F = 10^(nf_sp_db_worst/10)`, then to `10·log10(1 + (F − 1)·T/290)` dB with
  the cell's analysis temperature `T` (398.15, 300.15, 233.15 K), and compare
  with the same corner's `nf290_db_worst`. Over the 45 pairs the largest
  absolute difference is **0.0000659 dB** (at wcs/1.98 V/125 °C:
  4.37787155 converted against 4.37793746).

Both results reproduce the figures DR-0004 records for the same comparison.
No cell of either column is below 1.5 dB.

The nominal-cell change against the pre-match DR-0003 core: `nf290_db_worst`
2.6559 dB (`records/20260926-122301-088c734-summary.csv`, typ/27 °C/1.80 V,
a `historical-dut` record) → 3.3354521 dB (27 °C slice, same cell); the
difference 0.6795521 dB is the "**about 0.68 dB**" the #27 verdict reports.
The #27 verdict names the device/bias noise floor and finite-Q input loss as
contributors; DR-0004 records that matching also changes the source impedance
Q1 sees and that assigning the rise to input loss requires a committed
comparison on the same network with only that loss varied. **No such
comparison is committed, so this record assigns the rise to nothing.**
There is **no 290 K-referenced `NFmin` for the matched DUT**: the slices carry
only `nfmin_sp_db_mid` (analysis-temperature reference, band mid). The
pre-match 290 K `NFmin` view
([`views/20260926-122301-088c734-nfmin290.csv`](../views/20260926-122301-088c734-nfmin290.csv),
column `nfmin290_db_at_band_lo`) reads **1.7389** dB best (bcs/−40 °C/1.98 V),
**2.4454** dB nominal and **3.4239** dB worst (wcs/125 °C/1.62 V) and belongs
to record `20260926-122301-088c734`'s DUT; the refreshed NF cell carries
those three figures forward only as that other DUT's.

## 9. Power, bias and IIP3 — recorded, not refreshed

- **`pdc`/`ic1` at 125 °C** exist only as item-5 (graded, 27 corners) and #337
  (ungraded, 45 corners) observations; the 45-cell slices cover 30 cells. The
  Power and bias rows are outside #380's affected cells and are not edited;
  the figures in §5 are recorded for whoever refreshes them.
- **IIP3** (#337, `records/20261117-040629-30d1235a.md`): available-source-power
  referred at 50 Ω (`A^2/(8·Rs)` per tone), tones f1 = 2.44140625 GHz and
  f2 = 2.44903564453125 GHz, **spacing 7.62939453125 MHz**; IIP3 at 2 mV/tone
  −3.1181 dBm (wcs/−40 °C/1.62 V) to −0.9683 dBm (bcs/27 °C/1.98 V), nominal
  cell −2.0905 dBm (−2.0961 dBm at 1 mV/tone); **0 of 45** cells reach the
  DRAFT 0 dBm value; 45/45 pass the 3:1 IM3 slope check. ngspice-47 on every
  job; `models_lib_comparison` `not_comparable` on the single-job reports,
  while the two 45-corner batch-set reports (`matched_iip3_a1mv`, `_a2mv`)
  record neither that field nor `runner_model_inputs` (15 shards each). The
  IIP3 numeric row stays DRAFT and unbound; binding it needs its own decision
  record.

## 10. What this record does not establish

- No full-row status for any RF row: no committed report grades a row over
  all 45 cells (gap 4), and no report states \|Δ\| (gap 6).
- No stability margin beyond numerical resolution, and nothing about any
  inductor model other than the committed Q ≈ 10 one; a re-model re-runs the
  gate.
- No attribution of the NF change to input loss (§8) and no matched-DUT
  `NFmin` at 290 K.
- No statistical (mismatch or passive-tolerance) evidence for any row.
- No IIP3 ratification.

## 11. Figures this record licenses for the disclosure cells

Quoted exactly as the named file prints them, so the Judge can check digit for
digit:

| Cell | Figure | Source and string |
|---|---|---|
| S11 | `s11_db_worst` < −10 dB, 27/27; −11.11244 at `bcs/1.980V/-40C`; −12.212797 at `wcs/1.620V/125C` | `matched_sp_band.report.json` `measurements[name=s11_db_worst]`: `status`, `worst_case`, `min` |
| S11 | 45-cell −11.11244 / −12.212797; nominal −11.546982 | `20261116-023212-eacd53a-summary.csv`, `20261106-054735-64b37ae-summary.csv`, `20261116-022647-eacd53a-summary.csv` (`s11_db_worst`) |
| S22 | `s22_db_worst` < −10 dB, 27/27; −14.965332 at `wcs/1.620V/125C`; −15.638351 at `typ/1.620V/27C` | `matched_sp_band.report.json` `measurements[name=s22_db_worst]` |
| S22 | 45-cell −14.965332 / −15.638365 (fs/1.62 V/27 °C); nominal −15.601388 | the three `-summary.csv` files (`s22_db_worst`) |
| S22, Stability | `s22_mag_max` < 1, 27/27; 0.999999631 at `typ/1.620V/-40C`, tied at all 27 | `matched_sp_stab.report.json` `measurements[name=s22_mag_max]` |
| Stability | `mu_min` > 1, 27/27; 1.00000037 at `typ/1.620V/-40C`, tied at all 27 | `matched_sp_stab.report.json` `measurements[name=mu_min]` |
| Stability | `s11_mag_max` < 1, 27/27; 0.998995826 at `bcs/1.980V/-40C` | `matched_sp_stab.report.json` `measurements[name=s11_mag_max]` |
| Stability | 45-cell `mu_min` 1.00000037 (all 45), `mu_band_min` 5.57074293, `k_min` 49.1460055, `s11_mag_max` 0.998995826, `s22_mag_max` 0.999999631, `s12_db_mid` −90.291376 to −81.451652 | the three `-summary.csv` files, columns as named in §5 |
| NF | `nf290_db_worst` < 1.5 dB **fail**, 27/27; 4.37793746 at `wcs/1.980V/125C` (margin −2.87793746); 2.56906577 at `bcs/1.980V/-40C` | `matched_noise.report.json` `measurements[name=nf290_db_worst]` |
| NF | 45-cell 4.37793746 / 2.56906577; nominal 3.3354521; 0 of 45 below 1.5 dB | the three `-summary.csv` files (`nf290_db_worst`) |
| NF | `nfmin_sp_db_mid` 2.72502281 to 3.36692169; `nf_sp_db_worst` 3.01790882 to 3.55552986; common-reference difference 0.0000659 dB | §5 and §8 of this record |
| NF | nominal rise 0.68 dB from 2.6559 dB | `issue-27-matched-pvt-verdict.md` §"The 45-cell grid"; §8 of this record |

Cells this record cannot refresh under DR-0004 condition 2 — because
replacing their quotes would leave a stale derived argument — are left
unedited and referred to the operator: the **Gain** cell (its pre-match
headroom argument) and the **IIP3** cell (its device-plane and
linearity-work asides, and the mismatch-inflation note below the table that
sits outside the disclosure cells).

## Provenance

- **Timestamp / author**: 2026-12-07T09:07Z, Loom Builder (agent), issue #380.
- **New simulation**: none. No file under `sim/*/records/`,
  `sim/*/netlist-snapshots/` or `sim/*/corners/` was modified.
- **Every figure**: the named `-summary.csv` column, `*.report.json`
  measurement, deck header or log of the committed records cited beside it.
- **Reproduce** (from the repository root; all read-only):

```
sha256sum design/netlist/lna.spice
for a in op sp_band sp_stab noise; do
  sha256sum sim/lna-characterization/netlist-snapshots/20261117-054141-bdebb4d/matched_$a.spice
  cmp sim/lna-characterization/netlist-snapshots/20261117-054141-bdebb4d/matched_$a.spice \
      sim/lna-characterization/netlist-snapshots/20261116-023212-eacd53a/matched_$a.spice
done
python3 -I - <<'PY'
import json
m = json.load(open('signoff/manifest.json'))
for e in m['evidence']['5']:
    r = json.load(open(e['file']))
    assert e['content_hash'] == r['provenance']['input']['content_hash'], e['file']
    print(e['file'].rsplit('/', 1)[1], e['content_hash'])
PY
python3 -I sim/lna-characterization/reduce_spec_envelopes.py \
  --snapshot-dir sim/lna-characterization/netlist-snapshots/20261117-054141-bdebb4d --check
```
