# Control-replay drift attribution: control-20261207-070842-840bead5 (set `control`)

Diagnostic output of `attribute_control_drift.py`. Not a gate: the reducer's control replay and its 1e-6 relative tolerance are unchanged, and nothing here is published.

- Replay: 45 control cells compared; worst relative difference 3.734e-04 on pdc at ('sf', 125.0, 1.8).
- Reference: `20260926-122301-088c734-summary.csv`, stored by `parse_lna_sweep.py` with 4 decimals on dB columns and 6 significant digits on the op currents, P_dc and the echo-printed nf290.
- Probe: `control-tight-20261207-093532-c0ed2df1`; per cell, 6 at 1e-6/sparse+klu, 1 at 1e-8/sparse, 38 at 1e-8/sparse+klu (reltol level / solvers that converged and agree).

| Finding | Values | Worst relative difference | Where |
|---|---|---|---|
| within_tolerance | 83 | 9.912e-07 | ic1 at fs/125C/1.62V |
| agrees_at_stored_precision | 167 | 2.547e-05 | nf290_db_3pt_worst at sf/-40C/1.98V |
| op_convergence | 17 | 3.734e-04 | pdc at sf/125C/1.80V |
| below_probe_resolution | 0 | - | - |
| unattributed | 3 | 2.119e-05 | nf290_db_3pt_worst at fs/-40C/1.80V |

270 values compared over 45 control cells.

| Column | Values | within_tolerance | agrees_at_stored_precision | op_convergence | below_probe_resolution | unattributed | Worst relative difference |
|---|---|---|---|---|---|---|---|
| s21_db_min | 45 | 10 | 33 | 0 | 0 | 2 | 6.627e-06 (typ/-40C/1.62V) |
| s11_db_worst | 45 | 2 | 43 | 0 | 0 | 0 | 1.589e-05 (sf/27C/1.80V) |
| nfmin_sp_db_lo | 45 | 2 | 43 | 0 | 0 | 0 | 2.009e-05 (typ/27C/1.80V) |
| nf290_db_3pt_worst | 45 | 2 | 42 | 0 | 0 | 1 | 2.547e-05 (sf/-40C/1.98V) |
| pdc | 45 | 35 | 0 | 10 | 0 | 0 | 3.734e-04 (sf/125C/1.80V) |
| ic1 | 45 | 32 | 6 | 7 | 0 | 0 | 7.876e-05 (bcs/-40C/1.62V) |

Operating-point convergence (op columns beyond the reference's stored digits, distance from the probe's converged value):
- largest on the replay deck: 3.736e-04 relative on pdc at sf/125C/1.80V (op_convergence).
- largest on the reference side: 9.142e-05 relative on ic1 at typ/-40C/1.62V (op_convergence).

Simulator identity on every report read (engine version, binary sha256, AMI):
- 47, `39ca1adb82666032`, ami-09c14f55df4958cbd (8 job(s))
