Analyses restricted to `sp_stab` (--analyses / LNA_ANALYSES): the campaign's other analyses were not run, are not validated here and nothing below covers them.

### Variant `matched` -- committed matched DUT (design/netlist/lna.spice, verbatim) (45 cells)

- |S21| mid-band [dB]: n/a
- NF @290 K mid-band [dB]: n/a
- NFmin (sp) mid-band [dB]: n/a
- |S11| mid-band [dB]: n/a
- |S22| mid-band [dB]: n/a
- mu min 10 MHz..30 GHz: min 1.0000 @ typ/-40C/1.62V, max 1.0000 @ typ/-40C/1.62V
- k min 10 MHz..30 GHz: min 49.146 @ wcs/125C/1.62V, max 105.074 @ bcs/-40C/1.98V
- max |S11| 10 MHz..30 GHz: min 0.9990 @ wcs/125C/1.62V, max 0.9990 @ bcs/-40C/1.98V
- max |S22| 10 MHz..30 GHz: min 1.0000 @ typ/-40C/1.62V, max 1.0000 @ typ/-40C/1.62V
- |Δ| = |S11·S22 − S12·S21| over the 140-point 10 MHz..30 GHz sweep: 45 cells x 140 points = 6300 samples, all finite; 0 with |Δ| ≥ 1
  - largest |Δ| 0.998614357 at point 139 (29.8538 GHz), bcs/-40C/1.98V; smallest 0.0594480881 at point 96 (2.51189 GHz), wcs/125C/1.98V
  - per-cell maximum (`delta_mag_max`) spans 0.998356253 (wcs/125C/1.62V) to 0.998614357 (bcs/-40C/1.98V); it sits at point 139 (29.8538 GHz) in 45 of 45 cells
  - |Δ| re-derived from the four complex S-parameters retained at points 0, 95, 96, 139: max |re-derived − reported| 5.86e-09 over 180 (cell, point) pairs (tolerance 1e-07)
- Bias attribution: I_C1 not computed -- no usable `ideal` `op` I_C1 to attribute against; the RF deltas above are unattributed.

Ideal baseline not requested; no ratified-row coverage summary.

