# Paired single-cell re-solves: 20261210-061700-7ce43348

Diagnostic for the control replay's UNRESOLVED values (#58). One cell per deck, solved locally one at a time. No tolerance, reference number or reduction is changed, and the values stay UNRESOLVED in the reduction. Method: `sim/lna-core-envelope/rf_followup.py`.

Engine: ngspice-47 on the worker that ran this (binary sha256 39ca1adb82666032); the fleet's binary sha256 is e12148baf532d879 (a different build of the same version). PDK /home/ubuntu/share/pdk/ihp-sg13g2/libs.tech/ngspice: 12 model inputs and 3 OSDI models identical to those the fleet staged and loaded. SPARSE 1.3 unless a run is marked `klu`.

## `s21_db_min` at typ/-40 C/1.62 V (batch job `klt-sim-4335284205fc`)

- Reference deck as committed: **11.845528240 dB** (stored 11.8455); replay as the fleet solved it: **11.845578505 dB**; difference replay - reference **+5.0265e-05 dB**.
- DC operating point reached by: reference source_stepping x9; replay source_stepping x1. At the same tolerance on the campaign deck: `as-run` 11.845578505; `op-first` 11.845528240; `source-stepping` 11.845528240. The reference value appears on the campaign deck with: op-first, source-stepping.
- Converged value V: **11.845596776 dB** (`klu`, reltol 1e-8; the two decks agree within 0.0e+00 dB).
- Reference - V: **-6.8536e-05 dB**; replay - V: **-1.8271e-05 dB**.
- Runs not read as converged (pseudo-transient op or failure), retained: 6 of 12. In 2 of them the reference deck still printed the compared value, moved by up to 3.0e-03 dB, while its own printed DC operating point moved by at most 4.7e-04 relative.
- Verdict: **convergence_explains**.

| run | how each op was reached | value (dB) | converged |
|---|---|---:|---|
| `ref__sparse__default__as-run` | source_stepping x9 | 11.845528240 | yes |
| `ref__klu__1e-6__as-run` | transient_op x6 | 11.844862159 | no |
| `ref__klu__1e-7__as-run` | transient_op x6 | 11.842523660 | no |
| `ref__klu__1e-8__as-run` | dynamic_gmin x6 | 11.845596776 | yes |
| `camp__sparse__default__as-run` | source_stepping x1 | 11.845578505 | yes |
| `camp__sparse__default__op-first` | source_stepping x2 | 11.845528240 | yes |
| `camp__sparse__default__source-stepping` | source_stepping x1 | 11.845528240 | yes |
| `camp__sparse__1e-6__as-run` | transient_op x1 | 11.844450542 | no |
| `camp__sparse__1e-8__as-run` | failed x1 | n/a | no |
| `camp__klu__1e-6__as-run` | transient_op x1 | 11.844862159 | no |
| `camp__klu__1e-7__as-run` | transient_op x1 | 11.842523660 | no |
| `camp__klu__1e-8__as-run` | dynamic_gmin x1 | 11.845596776 | yes |

Checks: reference_log_lines_identical True; reference_value_at_stored_precision True; fleet_log_values_reproduced True; report_values_identical True; replay_value_identical True; reference_inband_table_identical True. This engine prints 12 of the fleet's 16 log values identically; the largest difference is 4.0e-07 dB and the largest relative one 1.2e-08. Every run directory holds its exact deck (`corner.cir`), `.spiceinit` and the full ngspice log.

## `s21_db_min` at bcs/-40 C/1.62 V (batch job `klt-sim-4335284205fc`)

- Reference deck as committed: **12.145392349 dB** (stored 12.1454); replay as the fleet solved it: **12.145476799 dB**; difference replay - reference **+8.4450e-05 dB**.
- DC operating point reached by: reference source_stepping x9; replay dynamic_gmin x1. At the same tolerance on the campaign deck: `as-run` 12.145476799; `op-first` 12.145476799; `source-stepping` 12.145442061. The reference value appears on the campaign deck with: neither other path.
- Converged value V: **12.145478878 dB** (`klu`, reltol 1e-8; the two decks agree within 0.0e+00 dB).
- Reference - V: **-8.6530e-05 dB**; replay - V: **-2.0792e-06 dB**.
- Runs not read as converged (pseudo-transient op or failure), retained: 1 of 12.
- Verdict: **convergence_explains**.

| run | how each op was reached | value (dB) | converged |
|---|---|---:|---|
| `ref__sparse__default__as-run` | source_stepping x9 | 12.145392349 | yes |
| `ref__klu__1e-6__as-run` | dynamic_gmin x6 | 12.145478849 | yes |
| `ref__klu__1e-7__as-run` | dynamic_gmin x6 | 12.145478874 | yes |
| `ref__klu__1e-8__as-run` | dynamic_gmin x6 | 12.145478878 | yes |
| `camp__sparse__default__as-run` | dynamic_gmin x1 | 12.145476799 | yes |
| `camp__sparse__default__op-first` | dynamic_gmin x2 | 12.145476799 | yes |
| `camp__sparse__default__source-stepping` | source_stepping x1 | 12.145442061 | yes |
| `camp__sparse__1e-6__as-run` | transient_op x1 | 12.144910401 | no |
| `camp__sparse__1e-8__as-run` | dynamic_gmin x1 | 12.145478878 | yes |
| `camp__klu__1e-6__as-run` | dynamic_gmin x1 | 12.145478849 | yes |
| `camp__klu__1e-7__as-run` | dynamic_gmin x1 | 12.145478874 | yes |
| `camp__klu__1e-8__as-run` | dynamic_gmin x1 | 12.145478878 | yes |

Checks: reference_log_lines_identical True; reference_value_at_stored_precision True; fleet_log_values_reproduced True; report_values_identical True; replay_value_identical True; reference_inband_table_identical True. This engine prints 12 of the fleet's 16 log values identically; the largest difference is 1.9e-07 dB and the largest relative one 1.0e-08. Every run directory holds its exact deck (`corner.cir`), `.spiceinit` and the full ngspice log.

## `nf290_db_3pt_worst` at fs/-40 C/1.80 V (batch job `klt-sim-5a57f27076a9`)

- Reference deck as committed: **2.149264448 dB** (stored 2.1493); replay as the fleet solved it: **2.149254460 dB**; difference replay - reference **-9.9879e-06 dB**.
- DC operating point reached by: reference source_stepping x9; replay dynamic_gmin x1. At the same tolerance on the campaign deck: `as-run` 2.149254460; `op-first` 2.149254460; `source-stepping` 2.149264448. The reference value appears on the campaign deck with: source-stepping.
- Converged value V: **2.149254037 dB** (`sparse`, reltol 1e-8; the nearest usable level agrees within 5.5e-10 dB; the reference deck has no converged solve here).
- Reference - V: **+1.0411e-05 dB**; replay - V: **+4.2346e-07 dB**.
- Runs not read as converged (pseudo-transient op or failure), retained: 2 of 11. In 1 of them the reference deck still printed the compared value, moved by up to 2.1e-04 dB, while its own printed DC operating point moved by at most 4.5e-04 relative.
- Verdict: **convergence_explains**.

| run | how each op was reached | value (dB) | converged |
|---|---|---:|---|
| `ref__sparse__default__as-run` | source_stepping x9 | 2.149264448 | yes |
| `ref__sparse__1e-6__as-run` | transient_op x9 | 2.149471460 | no |
| `ref__sparse__1e-8__as-run` | failed x9 | n/a | no |
| `camp__sparse__default__as-run` | dynamic_gmin x1 | 2.149254460 | yes |
| `camp__sparse__default__op-first` | dynamic_gmin x2 | 2.149254460 | yes |
| `camp__sparse__default__source-stepping` | source_stepping x1 | 2.149264448 | yes |
| `camp__sparse__1e-4__as-run` | dynamic_gmin x1 | 2.149254301 | yes |
| `camp__sparse__1e-5__as-run` | dynamic_gmin x1 | 2.149254050 | yes |
| `camp__sparse__1e-6__as-run` | dynamic_gmin x1 | 2.149254040 | yes |
| `camp__sparse__1e-7__as-run` | dynamic_gmin x1 | 2.149254037 | yes |
| `camp__sparse__1e-8__as-run` | gmin x1 | 2.149254037 | yes |

Checks: reference_log_lines_identical True; reference_value_at_stored_precision True; fleet_log_values_reproduced True; report_values_identical True; replay_value_identical True. This engine prints 15 of the fleet's 15 log values identically; the largest difference is 4.5e-09 dB and the largest relative one 2.1e-09. Every run directory holds its exact deck (`corner.cir`), `.spiceinit` and the full ngspice log.

## Summary: convergence_explains 3, not_explained 0, undetermined 0, invalid 0

Not claimed: a relaxed tolerance, a re-baselined reference, or any reading of a ratified row.
