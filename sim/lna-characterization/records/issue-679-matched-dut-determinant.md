# Issue #679 — the matched DUT's broadband S-matrix determinant at all 45 cells

This is the append-only characterization record that supplies the one quantity
every broadband report of the matched DUT omitted: the magnitude of the
S-matrix determinant, |Δ| with Δ = S11·S22 − S12·S21, at every sampled
frequency of the ratified 10 MHz–30 GHz stability sweep, at every cell of the
45-cell PVT box. The ratified Stability row
([`spec/target-spec.md`](../../../spec/target-spec.md)) names |Δ| as a
reported quantity beside μ and k; the three #27 temperature slices and the T1
item-5 envelope report `mu_min`, `k_min`, `s11_mag_max` and `s22_mag_max` only
([`issue-27-matched-dut-provenance.md`](issue-27-matched-dut-provenance.md)
§3, gap 6), which left the row's full verdict with the operator.

**One new simulation was run**, on the Spot batch fleet: record
[`20261221-193859-cbf1fdf6`](20261221-193859-cbf1fdf6.md), the issue #56
harness, variant `matched`, analysis `sp_stab` only, all 45 cells in one
`klt sim` job. The bench is the campaign's committed broadband sweep with its
measurement list extended; the deck is **byte-identical** to the three slices'
(§3). Every number below is read from that record's committed report, summary
CSV or stability CSV and is quoted at the precision of the file named beside
it. This record presents evidence; it ratifies nothing, changes no threshold,
and claims no row status (§8).

Standing in the [register](../README.md#which-dut-each-record-describes--read-this-before-quoting-any-number):
**present-dut**.

## 1. The DUT

`sha256sum design/netlist/lna.spice` at the run commit `cbf1fdf6`
(`feature/issue-679`, `origin/main` `db280119` plus the bench change; `design/`
is untouched by that change, so the hash is the one every cited source states):

```
151aec66ade8f05257795721527b580014edda14793bdafb2a0816d1a212ec64
```

The DR-0003 flat-reference core plus the `lp_noise` matching network with its
Q ≈ 10 loss resistors (`Rle`, `Rlc`, `Rlb`) plus the xout DC bleed — the same
circuit as the #27 verdict, the #380 provenance record and the item-5
envelopes.

## 2. The run and its provenance

| | [`20261221-193859-cbf1fdf6`](../corners/20261221-193859-cbf1fdf6/) |
|---|---|
| Request | [`matched_sp_stab.request.json`](../netlist-snapshots/20261221-193859-cbf1fdf6/matched_sp_stab.request.json), `sp dec 40 1e7 3e10`, 50 Ω `portnum`/`z0` ports, `.options gmin=1e-10 tnom=27` |
| Cells | process {typ, bcs, wcs, sf, fs} × temperature {−40, 27, 125} °C × supply {1.62, 1.80, 1.98} V = **45**, one job, one report: `corners/20261221-193859-cbf1fdf6/matched_sp_stab.report.json`, `status: pass`, 45 passed, 0 failed, 0 errored, 0 inconclusive |
| Measurements | 197 per corner: the slices' 11 unchanged plus 186 (§3); `coverage.measurements_with_limits = 0` — characterization, no limit is declared on any of them |
| Engine | **ngspice-47**, KLU, worker binary `/usr/local/bin/ngspice`, sha256 `b53a1e335ff21d2f323fcc433dc74e6d3f28f8e1004ed3525c8511c3cf784c9e`, built 2026-12-07. The 125 °C slice used ngspice-46 (`dc859418…`). The 27 °C and −40 °C slices used ngspice-47 (`39ca1adb…`, built 2026-11-13). See §4 for the comparison |
| Client / runner klt | `0.10.10.dev246+gee6e74a21e78` / `0.10.0` (`runner_compatibility: match`; the slices ran runner `0.9.0`) |
| Batch job | `klt-sim-d7cfc28f6ee1`, `aws-batch-fleet`, us-east-1, spot `c7i.4xlarge` (8 physical cores), state `done`, exit code 0, 23 s elapsed; per-corner engine runtime 0.115–0.269 s, every engine exit code 0 |
| Capacity | first submit `klt-sim-edad0b28184c` refused `batch_no_capacity`; `--wait-for-capacity 600` re-submitted (retry 1 of 3) after a 122.9 s wait; the refused job could not be withdrawn by the fleet's provisioner (klayout-tools#10053) and was **cancelled by hand** after collection (`klt sim --cancel`, state `cancelled`) so it would not run the same 45 units for nothing |
| Job ceiling | klt's pre-submit warning: conservative serial bound 40 620 s (900 s × 45 units + 120 s) over the fleet's 3 600 s whole-job ceiling — a bound, not a runtime (actual 23 s); no `batch_job_timeout` |
| PDK | `ihp-sg13g2`: client `fetched:0.3.0` (install sha256 `b3943b57…`, `records/20261221-193859-cbf1fdf6.pdk-provenance.json`); worker `store:0.3.0` (stamp sha256 `55061353…`); `pdk_stamp_comparison: match` on `staged_model_inputs`; `netlist_closure_verified_by: worker` |
| Model inputs | the twelve staged `.lib` files with source sha256 `bae3d705…` (`cornerHBT.lib`), `5a1f862d…` (`cornerMOShv.lib`) and the ten model/mismatch/stat libraries — **identical to the −40 °C slice's `staged_model_inputs`**, and equal to `model_inputs[].sha256` of the provenance JSON, which is **byte-identical** (`cfc05055…`) to the three slices' and the #337 record's |
| OSDI | `psp103.osdi` `2e4299c4…`, `psp103_nqs.osdi` `839b1644…`, `mosvar.osdi` `25e64a37…` — the same three hashes on client (`osdi_preload_runner_resolved`) and worker (`runner_osdi_preload`), and the same as the item-5 reports record |
| `models_lib_comparison` | `not_comparable` (`no_models_lib` — the request stages model inputs and declares no `models.lib`); as in every earlier ngspice-47 report, the staged-input hashes above are what is actually pinned |
| `ngspice_init` | request `set numdgt=8`; the worker report carries the init it wrote (`source: request`, lines `set num_threads=1`, `set numdgt=8`, digest `sha256:b288ad19…`) and every committed corner directory holds that `.spiceinit`; klt's `batch_ngspice_init_unverified` advisory (§7) says only that the worker does not confirm the simulator *read* the file — the nine-significant-digit samples in every log are the evidence it did |

## 3. The bench: what changed and what did not

**The deck did not change.** `netlist-snapshots/20261221-193859-cbf1fdf6/matched_sp_stab.spice`
is byte-identical to `matched_sp_stab.spice` of all three slices
(`diff` empty against `20261106-054735-64b37ae`, `20261116-022647-eacd53a` and
`20261116-023212-eacd53a`): the same DUT body inlined verbatim, the same two
50 Ω port sources, the same `.options`. The request's `analysis` (`dec 40
1e+07 3e+10`), `options`, `models` and process-section map are equal to the
slices', and its first eleven measurements are present with byte-identical
expressions.

**The measurement list was extended** (`lna_variant_campaign.py
measurements("sp_stab")`, after `n_pts`):

- `delta_mag_f000` … `delta_mag_f139` = `mag(s_1_1*s_2_2 - s_1_2*s_2_1)[i]`
  — ngspice's own |Δ| at each of the 140 sweep points. The sweep grid is
  `sp dec 40 1e7 3e10`: point *i* sits at 10 MHz·10^(i/40), the last point at
  29.8538 GHz (the first `dec` point below 30 GHz).
- `delta_mag_max` = `vecmax(mag(Δ))`, `delta_mag_min` = `vecmin(mag(Δ))` over
  the sweep — the per-cell extrema, in the shape of `s11_mag_max`.
- At four **anchor points** — 0 (the 10 MHz sweep floor, where `mu_min` and
  `s22_mag_max` sit), 95 and 96 (2.371 GHz and 2.512 GHz, the two grid points
  either side of the ratified 2.4–2.4835 GHz band; the decade grid has no
  point inside it) and 139 (the 29.85 GHz sweep ceiling) — the four complex
  S-parameters (`s11_re_f<i>`, `s11_im_f<i>`, … `s22_im_f<i>`), ngspice's own
  `mu_f<i>`, `k_f<i>` and `f<i>_hz` = `real(frequency[<i>])`.

The same `.sp` analysis, the same Δ the campaign already formed for μ and k,
retained instead of reduced away. `sf`/`fs` select `hbt_typ` with the real
`mos_sf`/`mos_fs` sections, as in every slice.

**The reducer checks the trace before quoting it** (`summarize`, cell
validator): `delta_mag_max`/`delta_mag_min` equal the maximum/minimum of the
140 retained samples (tolerance 1e-8); `n_pts` is 140; ngspice's reported
anchor frequency equals the grid point (relative tolerance 1e-7); and at each
anchor |Δ| re-derived from the four retained S-parameters equals the reported
sample (tolerance 1e-7). Any failed check, missing name, null or non-finite
sample marks the cell invalid and the coverage incomplete. The record's
`coverage.json` reads `coverage: complete`, `counts: matched/sp_stab 45 of
45`, `issues: []`.

**What the anchors are for.** The four S-parameters of all 140 points would
make every point independently reproducible, but a `klt sim` report costs
roughly 0.4 kB per corner-measurement (entry plus coverage rows), so that set
would be a ~24 MB report; the 197-measurement report is 3.6 MB. The trade is
stated rather than hidden: at 136 of the 140 points of each cell the record
carries ngspice's |Δ| and **not** the S-parameters to re-derive it (§6, §8).

## 4. Bench-equivalence anchor: this run versus the three committed slices

Pairing each of the 45 cells with the same cell's row in the slices'
`records/<record-id>-summary.csv` (variant `matched`, analysis `sp_stab`):
**all eleven pre-existing measurements are exactly equal as parsed floats at
every cell** — `mu_min`, `n_mu_lt1`, `f_mu_lt1_lo_hz`, `f_mu_lt1_hi_hz`,
`k_min`, `n_k_lt1`, `s11_mag_max`, `s22_mag_max`, `n_s22_gt1`,
`s11_mag_gt1_n`, `n_pts` (495 corner-measurements; `20261106-054735-64b37ae`
15 cells, `20261116-022647-eacd53a` 15, `20261116-023212-eacd53a` 15, zero
differences). The new ngspice-47 run (`b53a1e33…`, klt runner `0.10.0`)
reproduces all 165 readings from ngspice-46 (`dc859418…`) at 125 °C and
all 330 from ngspice-47 (`39ca1adb…`) at 27 °C and −40 °C. All three slices
used klt runner `0.9.0`. The |Δ| evidence
below therefore sits beside exactly the μ, k, max |S11| and max |S22| values
the Stability row already cites: one measurement, not two.

## 5. The determinant evidence

**Coverage.** 45 cells × 140 points = **6 300 samples, all finite**, each
bound to its frequency by index (`delta_mag_f<i>` at 10 MHz·10^(i/40); the
binding is verified at the four anchors of every cell to within 1e-7
relative, and ngspice's own `f<i>_hz` is committed beside them). The full
trace is `records/20261221-193859-cbf1fdf6-stability.csv` (6 300 rows: one
per cell and sweep point). **0 of the 6 300 samples have |Δ| ≥ 1.**

Per cell, reduced from the report (`μ_min`, `k_min`, `s11_mag_max`,
`s22_mag_max`, `delta_mag_max`, `delta_mag_min`; point and frequency of the
two |Δ| extrema from the stability CSV):

| Cell | μ_min | k_min | max \|S11\| | max \|S22\| | max \|Δ\| (point, GHz) | min \|Δ\| (point, GHz) | samples \|Δ\| ≥ 1 |
|---|---|---|---|---|---|---|---|
| typ/1.62 V/125 °C | 1.000000370 | 60.2691 | 0.998991720 | 0.999999631 | 0.998472534 (139, 29.8538) | 0.060441293 (96, 2.5119) | 0 |
| typ/1.80 V/125 °C | 1.000000370 | 61.8320 | 0.998991985 | 0.999999631 | 0.998480204 (139, 29.8538) | 0.060412422 (96, 2.5119) | 0 |
| typ/1.98 V/125 °C | 1.000000370 | 62.6688 | 0.998992169 | 0.999999631 | 0.998488247 (139, 29.8538) | 0.060321588 (96, 2.5119) | 0 |
| typ/1.62 V/27 °C | 1.000000370 | 70.8695 | 0.998993429 | 0.999999631 | 0.998501346 (139, 29.8538) | 0.061360761 (96, 2.5119) | 0 |
| typ/1.80 V/27 °C | 1.000000370 | 72.4460 | 0.998993621 | 0.999999631 | 0.998508089 (139, 29.8538) | 0.061381509 (96, 2.5119) | 0 |
| typ/1.98 V/27 °C | 1.000000370 | 73.3418 | 0.998993763 | 0.999999631 | 0.998514963 (139, 29.8538) | 0.061350815 (96, 2.5119) | 0 |
| typ/1.62 V/−40 °C | 1.000000370 | 80.3915 | 0.998994568 | 0.999999631 | 0.998516816 (139, 29.8538) | 0.062543076 (96, 2.5119) | 0 |
| typ/1.80 V/−40 °C | 1.000000370 | 82.0085 | 0.998994719 | 0.999999631 | 0.998523158 (139, 29.8538) | 0.062583881 (96, 2.5119) | 0 |
| typ/1.98 V/−40 °C | 1.000000370 | 82.9754 | 0.998994834 | 0.999999631 | 0.998529491 (139, 29.8538) | 0.062580599 (96, 2.5119) | 0 |
| bcs/1.62 V/125 °C | 1.000000370 | 76.3002 | 0.998993355 | 0.999999631 | 0.998571791 (139, 29.8538) | 0.060560212 (96, 2.5119) | 0 |
| bcs/1.80 V/125 °C | 1.000000370 | 77.9025 | 0.998993538 | 0.999999631 | 0.998579176 (139, 29.8538) | 0.060512910 (96, 2.5119) | 0 |
| bcs/1.98 V/125 °C | 1.000000370 | 78.7567 | 0.998993673 | 0.999999631 | 0.998586459 (139, 29.8538) | 0.060420495 (96, 2.5119) | 0 |
| bcs/1.62 V/27 °C | 1.000000370 | 90.0131 | 0.998994711 | 0.999999631 | 0.998591860 (139, 29.8538) | 0.061051272 (96, 2.5119) | 0 |
| bcs/1.80 V/27 °C | 1.000000370 | 91.6876 | 0.998994847 | 0.999999631 | 0.998598265 (139, 29.8538) | 0.061053952 (96, 2.5119) | 0 |
| bcs/1.98 V/27 °C | 1.000000370 | 92.6351 | 0.998994953 | 0.999999631 | 0.998604510 (139, 29.8538) | 0.061021312 (96, 2.5119) | 0 |
| bcs/1.62 V/−40 °C | 1.000000370 | 102.261 | 0.998995630 | 0.999999631 | 0.998602693 (139, 29.8538) | 0.061884433 (96, 2.5119) | 0 |
| bcs/1.80 V/−40 °C | 1.000000370 | 104.021 | 0.998995738 | 0.999999631 | 0.998608628 (139, 29.8538) | 0.061909081 (96, 2.5119) | 0 |
| bcs/1.98 V/−40 °C | 1.000000370 | 105.074 | **0.998995826** | 0.999999631 | **0.998614357** (139, 29.8538) | 0.061903748 (96, 2.5119) | 0 |
| wcs/1.62 V/125 °C | 1.000000370 | **49.1460** | 0.998989701 | 0.999999631 | 0.998356253 (139, 29.8538) | 0.059534369 (96, 2.5119) | 0 |
| wcs/1.80 V/125 °C | 1.000000370 | 50.7306 | 0.998990090 | 0.999999631 | 0.998363675 (139, 29.8538) | 0.059534256 (96, 2.5119) | 0 |
| wcs/1.98 V/125 °C | 1.000000370 | 51.5713 | 0.998990342 | 0.999999631 | 0.998372293 (139, 29.8538) | **0.059448088** (96, 2.5119) | 0 |
| wcs/1.62 V/27 °C | 1.000000370 | 57.5420 | 0.998991875 | 0.999999631 | 0.998396660 (139, 29.8538) | 0.061184773 (96, 2.5119) | 0 |
| wcs/1.80 V/27 °C | 1.000000370 | 59.0740 | 0.998992149 | 0.999999631 | 0.998403367 (139, 29.8538) | 0.061230269 (96, 2.5119) | 0 |
| wcs/1.98 V/27 °C | 1.000000370 | 59.9418 | 0.998992339 | 0.999999631 | 0.998410700 (139, 29.8538) | 0.061203403 (96, 2.5119) | 0 |
| wcs/1.62 V/−40 °C | 1.000000370 | 65.1409 | 0.998993295 | 0.999999631 | 0.998418254 (139, 29.8538) | 0.062941183 (96, 2.5119) | 0 |
| wcs/1.80 V/−40 °C | 1.000000370 | 66.6695 | 0.998993508 | 0.999999631 | 0.998424718 (139, 29.8538) | 0.063003309 (96, 2.5119) | 0 |
| wcs/1.98 V/−40 °C | 1.000000370 | 67.5807 | 0.998993661 | 0.999999631 | 0.998431508 (139, 29.8538) | **0.063003902** (96, 2.5119) | 0 |
| sf/1.62 V/125 °C | 1.000000370 | 60.2699 | 0.998991720 | 0.999999631 | 0.998472535 (139, 29.8538) | 0.060441638 (96, 2.5119) | 0 |
| sf/1.80 V/125 °C | 1.000000370 | 61.8324 | 0.998991985 | 0.999999631 | 0.998480204 (139, 29.8538) | 0.060412629 (96, 2.5119) | 0 |
| sf/1.98 V/125 °C | 1.000000370 | 62.6691 | 0.998992169 | 0.999999631 | 0.998488247 (139, 29.8538) | 0.060321718 (96, 2.5119) | 0 |
| sf/1.62 V/27 °C | 1.000000370 | 70.8703 | 0.998993428 | 0.999999631 | 0.998501347 (139, 29.8538) | 0.061360932 (96, 2.5119) | 0 |
| sf/1.80 V/27 °C | 1.000000370 | 72.4465 | 0.998993621 | 0.999999631 | 0.998508090 (139, 29.8538) | 0.061381632 (96, 2.5119) | 0 |
| sf/1.98 V/27 °C | 1.000000370 | 73.3420 | 0.998993762 | 0.999999631 | 0.998514964 (139, 29.8538) | 0.061350893 (96, 2.5119) | 0 |
| sf/1.62 V/−40 °C | 1.000000370 | 80.3920 | 0.998994567 | 0.999999631 | 0.998516817 (139, 29.8538) | 0.062543024 (96, 2.5119) | 0 |
| sf/1.80 V/−40 °C | 1.000000370 | 82.0089 | 0.998994718 | 0.999999631 | 0.998523160 (139, 29.8538) | 0.062583812 (96, 2.5119) | 0 |
| sf/1.98 V/−40 °C | 1.000000370 | 82.9756 | 0.998994833 | 0.999999631 | 0.998529493 (139, 29.8538) | 0.062580522 (96, 2.5119) | 0 |
| fs/1.62 V/125 °C | 1.000000370 | 60.2680 | 0.998991721 | 0.999999631 | 0.998472534 (139, 29.8538) | 0.060440734 (96, 2.5119) | 0 |
| fs/1.80 V/125 °C | 1.000000370 | 61.8314 | 0.998991985 | 0.999999631 | 0.998480203 (139, 29.8538) | 0.060412117 (96, 2.5119) | 0 |
| fs/1.98 V/125 °C | 1.000000370 | 62.6685 | 0.998992169 | 0.999999631 | 0.998488247 (139, 29.8538) | 0.060321388 (96, 2.5119) | 0 |
| fs/1.62 V/27 °C | 1.000000370 | 70.8686 | 0.998993429 | 0.999999631 | 0.998501345 (139, 29.8538) | 0.061360555 (96, 2.5119) | 0 |
| fs/1.80 V/27 °C | 1.000000370 | 72.4454 | 0.998993622 | 0.999999631 | 0.998508087 (139, 29.8538) | 0.061381370 (96, 2.5119) | 0 |
| fs/1.98 V/27 °C | 1.000000370 | 73.3413 | 0.998993763 | 0.999999631 | 0.998514962 (139, 29.8538) | 0.061350708 (96, 2.5119) | 0 |
| fs/1.62 V/−40 °C | 1.000000370 | 80.3908 | 0.998994568 | 0.999999631 | 0.998516814 (139, 29.8538) | 0.062543133 (96, 2.5119) | 0 |
| fs/1.80 V/−40 °C | 1.000000370 | 82.0082 | 0.998994719 | 0.999999631 | 0.998523156 (139, 29.8538) | 0.062583954 (96, 2.5119) | 0 |
| fs/1.98 V/−40 °C | 1.000000370 | 82.9752 | 0.998994834 | 0.999999631 | 0.998529489 (139, 29.8538) | 0.062580681 (96, 2.5119) | 0 |

**Extremes over the 6 300 samples.** The largest |Δ| is **0.998614357** at
point 139 (29.8538 GHz), bcs/1.98 V/−40 °C; the smallest is
**0.0594480881** at point 96 (2.5119 GHz), wcs/1.98 V/125 °C. In **45 of 45
cells** the per-cell maximum sits at point 139, the sweep ceiling, and spans
0.998356253 (wcs/1.62 V/125 °C) to 0.998614357 (bcs/1.98 V/−40 °C); in 45 of
45 cells the per-cell minimum sits at point 96, just above the ratified band,
and spans 0.0594480881 to 0.063003902 (wcs/1.98 V/−40 °C). At the sweep floor
(point 0) |Δ| is 0.812800841 (bcs/1.62 V/−40 °C) to 0.819063269 (bcs/1.62 V/125 °C).

**Shape of the trace** (nominal cell typ/1.80 V/27 °C, from the stability CSV):

| point | 0 | 20 | 40 | 60 | 80 | 90 | 95 | 96 | 100 | 110 | 120 | 130 | 139 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| GHz | 0.010 | 0.0316 | 0.100 | 0.316 | 1.000 | 1.778 | 2.371 | 2.512 | 3.162 | 5.623 | 10.000 | 17.78 | 29.85 |
| \|Δ\| | 0.815182883 | 0.758814181 | 0.735135782 | 0.725505135 | 0.661234490 | 0.468676277 | 0.0756818588 | 0.0613815094 | 0.359043503 | 0.915831010 | 0.985312559 | 0.995991394 | 0.998508089 |

The trace falls from ≈ 0.82 at the floor to ≈ 0.06 around the band (where the
matching network does its work), then rises toward 1 as the passives stop
looking like their design values and both ports become reflective again. It
is **non-increasing from point 0 to point 96 and non-decreasing from
point 96 to point 139 at every one of the 45 cells**: apart from the two
sampled extrema there is no other local extremum at any sample, so the per-
sample figures above are the whole envelope of the trace.

**The three stability views agree at every cell.** Rollett's necessary and
sufficient pair holds alongside Edwards–Sinsky's single metric: `k_min` ≥
49.1460 > 1, max |Δ| ≤ 0.998614357 < 1 and `mu_min` = 1.000000370 > 1 at all 45
cells, with the negative-resistance check (max |S11| ≤ 0.998995826, max |S22| =
0.999999631) also holding. **Where the margins are tight differs by view.**
μ and max |S22| have their sub-ppm margin at the 10 MHz floor — `mu_min`
equals `mu_f000` at every cell, and at the floor μ = 1/|S22(f000)| to within
5.6e-10 because |S12| (6.0e-11 to 1.3e-10 over the cells) collapses the
Edwards–Sinsky denominator. |Δ|
is **not** close to 1 there (0.813–0.819); its closest approach is at the
opposite end of the sweep, 1.39e-3 (0.998614357) to 1.64e-3 (0.998356253)
below 1 at 29.85 GHz, where |S11| → 0.99899 and |S22| → 0.99951 and
|S12·S21| ≈ 1e-8. The determinant evidence therefore adds no new
numerical-resolution caveat of its own; the sub-ppm μ / max |S22| margin and
its dependence on the Q ≈ 10 inductor-loss model stand exactly as the row
states them.

`sf`/`fs` re-run `hbt_typ` with the skewed MOS sections: against the `typ`
row at the same supply and temperature their traces differ by at most 6.5e-6
in |Δ| and their `k_min` by at most 1.2e-3 — the documented duplicates of
`typ` at the binding device, moved only by the MOS bias network.

## 6. Independent reproducibility: a point from its four complex S-parameters

At each anchor point the record carries S11, S12, S21 and S22 as real and
imaginary parts at ngspice's print precision (nine significant digits). A
reader re-derives |Δ| with no simulator:

```
nominal cell typ/1.80 V/27 °C, point 139 (f = 29 853 826 200 Hz as ngspice reported it)
  S11 = +0.992069238 + 0.117417555j        S22 = -0.58190385  - 0.8126599j
  S12 = +2.53948916e-06 - 5.2022736e-06j   S21 = -0.00086292653 - 0.0015129934j
  S11*S22  = -0.481868370554 - 0.874540615058j
  S12*S21  = -1.00623981906e-08 + 6.46949567307e-10j
  Delta    = -0.481868360492 - 0.874540615705j      |Delta| = 0.998508089782
  reported delta_mag_f139 = 0.998508089             difference 7.8e-10
```

The reducer performs this re-derivation for every anchor of every cell
(`delta_mag_recomputed`, `mu_recomputed`, `k_recomputed` columns of the
stability CSV) and fails the cell if |Δ| disagrees by more than 1e-7. Over
the 45 cells × 4 anchors = **180 (cell, point) pairs**:

| Point | f (GHz) | max abs(re-derived − reported) \|Δ\| | cell of the maximum | max abs Δμ | max relative Δk |
|---|---|---|---|---|---|
| 0 | 0.010000 | 8.3e-10 | typ/1.62 V/27 °C | 5.6e-10 | 6.7e-4 |
| 95 | 2.371374 | 2.2e-09 | sf/1.98 V/27 °C | 6.5e-08 | 3.9e-08 |
| 96 | 2.511886 | 1.6e-09 | typ/1.80 V/27 °C | 1.0e-08 | 1.4e-08 |
| 139 | 29.853826 | **5.9e-09** | sf/1.98 V/27 °C | 9.7e-09 | 1.4e-05 |

Re-derived from the nine-digit S-parameters, |Δ| matches ngspice's own to
5.9e-9 or better everywhere — the rounding of the inputs. μ agrees to 6.5e-8.
k agrees to 1.4e-5 or better except at the sweep floor (6.7e-4 relative), where
With |S12| ≈ 8e-11 at the nominal cell, k ≈ 1.5e6 (1.2e6 to 1.7e6 over the
cells) is a ratio of two nearly cancelling quantities assembled from O(1) terms — the ill-conditioning the campaign README
documents ("Why k is ill-conditioned"), seen here as a propagation of the
print rounding, not as a discrepancy between two simulators.

**What is and is not reproducible from this record.** The 180 anchor points
above are reproducible from the committed S-parameters alone. The other 136
points of each cell (6 120 samples) carry ngspice's measured |Δ| and the
verified extrema, point count and frequency binding, but not the four
S-parameters to re-derive them; re-deriving those needs the committed deck
and request (any `klt sim` of `matched_sp_stab.request.json`, or a single
corner locally) and is not something the record alone supports. Stated as a
limit, not absorbed.

## 7. Solver warnings and diagnostics (every one)

- `nonconvergence` (`Warning: Dynamic gmin stepping failed`), **5 of 45**
  corners, at 1.620 V/−40 °C for typ, bcs, wcs, sf and fs. The historical
  −40 °C slice reports the warning at the same five cells. Each of the four
  item-5 reports covers typ, bcs and wcs and records three warnings, one per
  process at that voltage and temperature. Each warned log in the new run shows dynamic
  gmin stepping failed, true gmin stepping failed, then **source stepping
  completed** (e.g.
  [`corners/20261221-193859-cbf1fdf6/set/matched_sp_stab/typ_1p620V_n40C/ngspice.log`](../corners/20261221-193859-cbf1fdf6/set/matched_sp_stab/typ_1p620V_n40C/ngspice.log)).
  Every warned corner: engine exit code 0, corner status `pass`, all 197
  measurements returned, and — by §4 — the same μ, k, |S11| and |S22| values
  as the slices.
- `dc_homotopy_recovery` (info), **45 of 45** corners — a klt 0.10 diagnostic
  the earlier reports predate: the DC operating point was reached through
  dynamic gmin stepping (`Note: Dynamic gmin stepping completed` at the 40
  corners without the warning above). Informational; it regrades nothing.
- ngspice's `The temperature limiting function received NaN. Please check
  your power dissipation and improve your heat sink Rth!` — **45 of 45**
  corner logs. An engine message, not flagged `Warning:`, emitted while the
  DC operating point is sought; it is also in all 15 `sp_stab` logs of each
  committed 27 °C and −40 °C slice, and was **not listed** in the #380
  provenance record's solver-warnings section. It is recorded here so the list
  is complete: every measurement was returned at every corner and the eleven
  shared values reproduce the slices exactly. No attribution is made.
- `model_bin_range_preflight` (warning, instance `XMis` `sg13_hv_pmos`
  `w=512u`): the client preflight advisory present at the top level of every
  earlier report. No corner aborted.
- `batch_ngspice_init_unverified` (warning, klt 0.10): the worker report
  does not confirm that the simulator read `options.ngspice_init`. What is
  committed: the worker's `ngspice_init` block (`source: request`, the two
  lines, their digest) and each corner's `.spiceinit` with `set numdgt=8`;
  every retained sample is printed at that precision.
- Worker-side `pdk stamp unreadable: FileNotFoundError` in
  `worker_environment.diagnostics`: a capture note; `pdk_stamp_comparison`
  is `match` on the staged inputs.
- Client advisories (`corners/20261221-193859-cbf1fdf6/set.stderr.log`): the
  `batch_no_capacity` refusal and its retry, the unwithdrawn first job and
  the job-bound-above-ceiling notice (§2). No `batch_job_timeout`; the job
  reached `done`.

## 8. What this evidence does and does not license

- **It closes the |Δ| gap for the matched DUT** named by the #380 record (gap
  6) and by the Stability row's status cell: |Δ| is now reported beside μ, k,
  max |S11| and max |S22| across the binding 10 MHz–30 GHz sweep at all 45
  cells, with μ, k and the negative-resistance check reproduced exactly from
  the slices. The row's reported quantities are complete.
- **No verdict is claimed.** Whether the Stability row is met on this DUT is
  the operator's ruling, exactly as the row states; this record changes no
  threshold and no status. The caveat the row already carries still applies
  in full: `mu_min` 1.000000370 and max |S22| 0.999999631 are one sub-ppm
  number at the 10 MHz floor, set by the modelled Q ≈ 10 inductor loss, and
  any inductor re-model re-runs the gate.
- **Not re-run:** the T1 item-5 `matched_sp_stab` envelope
  (`20261117-054141-bdebb4d`, 27 typ/bcs/wcs corners with the ratified
  limits) still carries the eleven-measurement request, because
  `gen_spec_envelopes.py` copies its requests verbatim from a reference
  record. It therefore still omits |Δ|; giving the graded envelope the trace
  is a new envelope record, not an edit of that one, and is not done here.
  The broadband bench of this campaign carries |Δ| from this record on; the
  core-envelope campaign keeps its eleven-measurement list until its control
  is re-collected.
- **Deterministic PVT only.** No `*_mismatch`/`*_stat` section and no passive
  corner is exercised; device mismatch and passive tolerance remain
  unmeasured for |Δ| as for every other row. The sweep is 40 points per
  decade: a feature narrower than 1/40 decade between samples can be missed
  (sample to sample the trace falls by up to 0.138 just below the band, at
  2.37 GHz, and rises by at most 0.094 just above it; above 10 GHz, where
  |Δ| is closest to 1, it rises by at most 2.1e-3 per sample).
- From this record on, the campaign's `sp_stab` request carries the trace for
  every variant; `LNA_VARIANTS=matched LNA_ANALYSES=sp_stab
  sim/lna-characterization/run_lna_variant.sh` is the cold start that
  reproduces it (README §"Inductor-loss variants").
