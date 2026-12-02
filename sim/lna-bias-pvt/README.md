# lna-bias-pvt — DC op-point PVT sweep of the Q1 bias generator

Issue [#26](https://github.com/2AMLogic/sg13g2-lna/issues/26): the
acceptance bench for the Q1 bias-generator replacement (placeholder
resistive `R1a`/`R1b` divider → 8:1 density-matched `npn13G2`
current-mirror reference); re-run for issue
[#33](https://github.com/2AMLogic/sg13g2-lna/issues/33) / DR-0003
Stage 2, whose flat-reference core swap replaced the `R3a` feed in the
same committed netlist (the bench's DUT is always the committed
`design/netlist/lna.spice`; the two bars and their columns/verdicts are
byte-identical in meaning across the swap — see
[`../biasref-topology/`](../biasref-topology/README.md) for the
core-level design-space benches and
[`../../spec/decision-records/0003-flat-pvt-bias-reference.md`](../../spec/decision-records/0003-flat-pvt-bias-reference.md)
for the decision record and its Stage-2 sizing amendment). Where
[`../lna-characterization/`](../lna-characterization/README.md) (issue
[#18](https://github.com/2AMLogic/sg13g2-lna/issues/18)) measures the LNA's
*RF* behaviour, this experiment measures only the *DC operating point* of
the committed netlist across the PVT grid — the two quantities issue #26's
acceptance criteria are stated in.

**What is ratified vs. draft at the time of the first records.** DR-0002
(issue #32, merged 2026-09-21) ratified `spec/target-spec.md`'s Power
(< 10 mW) and Supply rows and DR-0001 (with its `I_C1 <= 4.5 mA`
mandate); DR-0002's Power-row binding conditions explicitly name issue
#26 — the bias-generator work this experiment evidences — as its
verification gate. The IIP3 numeric row stays DRAFT pending its own
decision record. These records are that gate's evidence, with every
number traceable to the bench that produced it.

## What is measured, and how (bench definitions)

Per `CLAUDE.md`: every recorded number carries its bench definition, and
the bench is committed beside the results.

- **The DUT** is the committed `design/netlist/lna.spice` (xschem-generated
  from `design/lna.sch`), inlined verbatim into each generated deck with
  only xschem's own commented-out `**.subckt`/`**.ends` markers uncommented
  and the trailing `.end` dropped — the same convention
  `../lna-characterization/run_lna_sweep.sh` uses; no device line is
  altered. The runner records the netlist's sha256 in every record.
- **The grid** is the *identical* 45-cell PVT grid the issue's divider
  evidence (and issue #18's campaign) used:
  `{typ,bcs,wcs,sf,fs} × {−40,27,125} °C × {1.62,1.80,1.98} V`, mapped onto
  `cornerHBT.lib`'s three real sections (`sf`/`fs` duplicate `hbt_typ` —
  see [`../README.md`](../README.md) "Corner-label convention").
- **The analysis** is a DC operating point (`op`) per cell, with the
  operating-point probes named — and the node naming pinned — in
  [`testbench/tb_lna_biasop.spice.tmpl`](testbench/tb_lna_biasop.spice.tmpl):
  `I_C1`, `I_C2` (the cascode stack), `I_C3`, `I_B1` (the mirror), `V_B1`,
  `V_BREF`, `V_CE1`, `V_CE2`, `V_BE1`, `I_DD`, and `P_dc = VDD·I_DD`.
- **The two bars evaluated per cell** (both cited by issue #26, both
  unratified):
  - DR-1's bias-network requirement (from
    [`spec/decision-records/0001-bias-supply-topology.md`](../../spec/decision-records/0001-bias-supply-topology.md)):
    `I_C1 ≤ 4.5 mA` at every cell;
  - `spec/target-spec.md`'s Power row (ratified by DR-0002):
    `P_dc < 10 mW` at every cell.
- **Startup / latch check** (issue #26's Test Plan edge case):
  `testbench/tb_lna_startup.spice.tmpl` ramps VDD 0 V → target in 1 µs,
  holds to 12 µs, and the runner checks `I_C1`'s settling window agrees with
  itself (no ringing) and with the `op` bench's value at the same cell (no
  latch to a different stable state), at the nominal cell and at the two
  extreme cells that bracket the old divider's measured min/max bias
  (`bcs/125 °C/1.98 V`, `wcs/−40 °C/1.62 V`).

  **Waveform settling audit (issue #154).** The deck samples only `n`,
  `n-10`, `n-25` of the transient (24.5 ns of a 12 us run), so the verdict
  above is a tail-sample check. `reduce_biasop.startup_waveform_audit` is a
  separately reported audit of every retained `startup_*.dat` sample in the
  physical-time window **2 us <= t <= 12 us** (ramp ends at 1 us plus a 1 us
  margin; the retained waveforms are within 0.6 % of final at 1.5 us). It
  applies the same tolerances (spread <= 2 %, every sample within 5 % of the
  paired DC `I_C1`, positive current) and requires finite values, strictly
  increasing time, >= 1000 in-window samples, window endpoints covered and a
  max sample gap <= 5 ns (5x the 1 ns step). Failures are named errors
  (`WaveformTruncatedError`, `WaveformNonfiniteError`,
  `WaveformNonmonotonicError`, `WaveformCoverageError`,
  `WaveformSampleGapError`), never PASS. Limit: excursions shorter than the
  1 ns sampling or outside the window are not seen. It never alters the
  historical three-sample verdicts. Replay with `--waveform-audit-csv`;
  reassessment of 20260921-173552-2aeafef is the derivation record
  `records/20260921-173552-2aeafef-startup-waveform-audit.{csv,md}`.

## Method limits (what this experiment does NOT measure)

- **No RF claim of any kind.** Replacing the divider *changes the RF
  impedance presented at `b1`*: the old divider's ~5.1 kΩ Thevenin becomes
  `R3b` (330 Ω) into a `Cbref`-grounded reference island. The
  S-parameter / gain / NF / k-factor / IIP3 consequences are measured by
  re-running [`../lna-characterization/run_lna_sweep.sh`](../lna-characterization/run_lna_sweep.sh)
  against the same committed netlist — not here.
- **No mismatch sections**: the grid uses `hbt_typ`/`hbt_bcs`/`hbt_wcs`,
  not the `_mismatch`/`_stat` variants, matching the fleet-wide campaign
  convention this grid mirrors. Physical mirror matching (Q1↔Q3 adjacency)
  is a layout-time concern this DC record does not encumber.
- **Ideal passives**: the mirror resistors are generic ideal SPICE `R`s
  with no tolerance or tempco — exactly like every other passive in this
  schematic (see `design/README.md`'s idealization notes). Resistor-ratio
  tolerance therefore does not appear in these numbers and must be
  budgeted before any ratified claim.
- **Model validity box** (`sg13g2_hbt_mod.lib` header, "Valid range for
  model"): `ic` < 0.003·Nx A (strict), `vbe` 0.65–0.96 V, `vce` 0.4–2.0 V
  (inclusive), T −40…+125 °C, Nx 1–10. **What the committed records can
  and cannot say** (records `20260921-132025-d6da30a` and
  `20260921-173552-2aeafef`, both pre-#155): their op logs carry current
  and terminal-voltage observables only for Q1 (`ic`, `vbe`, `vce`), Q3
  (`ic`, and `vbref` = `vbe` = `vce` since it is diode-tied to `vss`) and
  Q2 (`ic`, `vce`; no `vbe`). **XQa, XQb and XQc have no `ic`, `vbe` or
  `vce` probe at all** (XQb's `nc_e` node is never read), so those records
  do **not** substantiate that every HBT is inside the box; the earlier
  statement that every instance rides inside it is withdrawn for them.
  The only supported statements are the partial ones for the probed
  observables, and the old prose's "closest calls" (Q3 cold-`wcs` `V_BREF`,
  Q2 hot `V_CE1`) were never a full-inventory result. Nothing under
  `records/`, `corners/` or `netlist-snapshots/` was edited; run
  `hbt_audit.py legacy ../../design/netlist/lna.spice` to print the
  per-instance gap table.
- **HBT audit for new records (issue #155)**: [`hbt_audit.py`](hbt_audit.py)
  reads the npn13G2 instances (and their Nx) from the netlist being
  simulated and generates the `ic`/`vbe`/`vce` probes the deck splices in
  at `@@HBT_AUDIT_PROBES@@`; a new or resized HBT is audited with no
  edit to the template. The reducer writes
  `records/<id>-hbt-validity.csv` (one row per instance per cell) and
  rejects the run (exit 2) if any expected instance or probe is missing,
  duplicated, non-finite or disagrees with the netlist's Nx. A finite value
  outside the box is a **result** (`OUT-OF-RANGE`, with the quantities
  named), not an error. Kept as separate statements, never merged:
  (1) model validity (this table); (2) `vce_above_model_header_max`, an
  informational flag against the header's "maximum collector-to-emitter
  voltage 1.6 V" datum -- not a breakdown/stress rating, and the 2.0 V box
  edge is not a safe-voltage rating either; (3) the 4.5 mA / 10 mW bars and
  spec rows, which stay in the summary CSV.
  **Junction temperature is UNASSESSED**: `npn13G2` is a four-terminal VBIC
  instance with no thermal node, so no self-heating observable exists. The
  `ambient_in_model_t_range` column is ambient only; DR-0001 estimates
  T_j ≈ 134 °C at 125 °C ambient, past the model's +125 °C ceiling, and this
  audit neither confirms nor refutes that. **No campaign with these probes
  has been run yet**: a complete 45-cell record is a follow-up to be
  submitted through the Spot fleet (`klt sim` request), not a local grid.
  Method limit: the table is a DC operating-point statement at the 45
  cells; it says nothing about large-signal swing excursions at `outn`.

## Statistical observables (T1 item 6): none measured yet

This bench's DC observables are the block's **initial statistical
observables**. They are `I_C1` (against DR-0001's `I_C1 ≤ 4.5 mA` mandate)
and the full-DUT total `I_DD` and `P_dc = VDD·I_DD` (against the ratified
< 10 mW Power row). They come first because they describe the same
committed DUT as the RF benches. They are also directly set by the DR-0003
core's mirror/servo devices, whose mismatch moves the bias current.

**Monte Carlo evidence exists for these DC observables only at one operating
point** (record `20261105-080636-5383b49`, see below). Every other record is
the deterministic 45-cell corner grid described above, whose spread is
process/temperature/supply spread, not a mismatch distribution.
The coverage gaps, kept separate:

- **Device mismatch is supported by the PDK models but not exercised.** The
  pinned PDK ships `*_mismatch`/`*_stat` sections for both device families
  in this DUT (`npn13G2` in `cornerHBT.lib`; `sg13_hv_pmos`/`sg13_hv_nmos`
  in `cornerMOShv.lib`). This bench loads only the nominal sections (see
  "No mismatch sections" above). A single-sample local probe (issue #90,
  see "Full-DUT DC mismatch campaign" below) shows that loading the
  `_mismatch` sections does inject per-instance stochastic parameters into
  the instantiated VBIC and PSP103.6/OSDI devices. No distribution has been
  measured yet.
- **Resistor and passive tolerance: no bench covers it.** The bias
  resistors are ideal SPICE `R`s (see "Ideal passives" above). A device
  mismatch run on this netlist would therefore still hold every resistor
  ratio exact. Resistor-ratio tolerance needs its own treatment and is not
  part of the device-mismatch campaign.

The first campaign on these observables is
[#90](https://github.com/2AMLogic/sg13g2-lna/issues/90). Its tooling is
committed (see "Full-DUT DC mismatch campaign" below). **The first
distribution is record `20261105-080636-5383b49`** (see below); the
2026-10-10 submissions had failed before simulating on an older runner klt. It is a fleet-submitted `klt sim` `monte_carlo` campaign on the full
DUT at one nominal point (27 °C, 1.80 V, nominal process sections plus
per-instance mismatch). When its record lands, the resulting distribution
has these limits:

- It is a DC distribution at **one operating point**. It does not
  establish yield across the PVT box.
- It covers **device mismatch only**, and only as far as the campaign
  shows that sampling reaches the instantiated models. It covers no
  resistor/passive tolerance.
- It says nothing statistical about any RF row (gain, NF, IIP3, S11/S22,
  stability). Those are disclosed as unmeasured in
  [`../lna-characterization/`](../lna-characterization/README.md).
- An observed tail count against the 4.5 mA or 10 mW bar is a finite-sample
  observation, not a qualified yield figure or `klt yield` verdict.

The spec-level statement is
[`spec/target-spec.md`](../../spec/target-spec.md) §"Statistical coverage
(T1 item 6)".

## Full-DUT DC mismatch campaign (issue #90)

**Status (2026-11-05): the live fleet campaign RAN (record
`20261105-080636-5383b49`, runner klt 0.9.0, AMI `ami-04591566329422a44`,
client klt `0.9.1.dev18+gc663b4c65069`, ngspice-46).** Results are in
`records/20261105-080636-5383b49-mc-{summary.md,summary.json,samples.csv}`.
Fleet jobs: `klt-sim-7c910807c489` (main, n=200, seed 68001),
`klt-sim-3fe14efeb799` (replay, same request), `klt-sim-586e9fcdf8ef`
(mismatch-disabled negative control, n=20). At 27 C / 1.80 V: I_C1 mean
4.04 mA, stdev 0.595 mA, 31 of 200 samples above 4.5 mA; P_dc mean 8.67 mW,
stdev 1.08 mW, 20 of 200 at or above 10 mW; 200/200 finite, no failed
samples. Replay matched exactly (max diff 0); the negative control collapsed
to the deterministic point. These are observed counts at one operating point,
not a qualified yield. RF rows and passive tolerance remain unmeasured.
Because `klt sim` exit 3 (bar exceeded) shows up as fleet state `failed`, the
reducer now accepts that state when the exit code is 3 or 4. A first attempt
(`20261105-080303-5383b49`) stopped at the negative control with
`batch_no_capacity` (shared spot vCPU quota); its main and replay reports are
kept as a failure record, reports gzipped as in earlier records. Nothing was
run locally.

**Earlier status (2026-10-10): BLOCKED on the batch fleet. No distribution
had been measured.** The request set was generated and validated, then submitted
three times. All three fleet jobs failed in 5-8 s with exit 87,
`batch_runner_version_mismatch`: the runner image runs klt `0.5.0` and the
submitting client is `0.7.0+g21e45ce7233b`. Job ids:

- `klt-sim-e0d3cfbf14b4` (main)
- `klt-sim-15a0b8707586` (replay)
- `klt-sim-c13c7cfcbe45` (negative control)

All three ran on AMI `ami-0e40e3245f1923ac8`. The 0.5.0 runner has no
`measurements[].expr`, `options.osdi_preload` or
`options.stage_model_inputs`, and this DUT's DC observables need all three:
an `op` quantity has no `.meas` form, and the MOS devices are PSP103 via
OSDI. So `runner_version_check: "warn"` is not a workaround. A 0.5.0 client
cannot be used either, because it has no `batch` backend. The tool-side
gap is tracked as 2AMLogic/klayout-tools#2948 (comment of 2026-10-10).

**Re-attempt, same day (record `20261010-221158-b05a674`, client klt
`0.7.0+g8eec069c7576`, fleet run from `main` b05a674):** unchanged. All three
jobs failed again with `batch_runner_version_mismatch`, runner klt `0.5.0`,
AMI `ami-0e40e3245f1923ac8`, each in about 1 min wall time at the client:
`klt-sim-555e89ef6931` (main), `klt-sim-e748f3d56520` (replay),
`klt-sim-2cb6df74cce8` (negative control). No local fallback was used. The
failure record sits beside the first one under `corners/` and
`netlist-snapshots/` (reports gzipped, `environment.remote.bucket`
redacted). Still no distribution, replay or control result exists.

Failure record (no results):

- `corners/20261010-161633-0914d9a/` holds the redacted fleet reports, the
  run provenance and the reduction output (`complete: false`).
- `netlist-snapshots/20261010-161633-0914d9a/` holds the bench, the
  requests, the manifest and `request-validation.json`.
- `records/20261010-161633-0914d9a.pdk-provenance.json` is the client-side
  PDK identity written at reservation.

Because the reduction was incomplete, nothing was published under
`records/`. The raw reports were committed gzipped, with only
`environment.remote.bucket` replaced, because klt itself treats that value
as deployment-account detail.

### What the campaign measures (bench definition)

- **DUT**: the frozen pre-match netlist `sim/pre-match-dut/lna.pre27.spice`
  (byte-identical to `design/netlist/lna.spice` before the #27 matching
  network), inlined with the same convention as
  `testbench/tb_lna_biasop.spice.tmpl` (no device line edited).
  `mc_campaign.py gen` writes it as a circuit body (`bench_mc.spice`), with
  supply source `Vdd` (klt's `alter vdd=` target), `Vss`, 50 Ω port
  terminations and `.options tnom=27 gmin=1e-10`. `gmin` is ngspice's
  default value, made explicit as in the deterministic bench. The bench
  header, the manifest's `design_netlist` and the reduced summary all name
  the file `gen` hashed (its repo-relative path, derived from the input, so
  hashing the named file reproduces `design_netlist_sha256`). Snapshots up
  to `20261105-080636-5383b49` predate this: their manifest says
  `design/netlist/lna.spice` while carrying the frozen DUT's digest
  `23f9445b01dbec997a2247e40deb6fcaf09b4c2a4a3301c0aae2d37ad27768d1`. They
  are append-only and are not rewritten; `reduce` reports the label their
  manifest records.
- **Observables** (`measurements[].expr`, evaluated after `op`):
  - `ic1`, `ic2`, `ic3`, `ib1`, `vb1`, `vbref`;
  - `idd = -i(Vdd)`, the full DUT's total supply current (Vdd is the only
    supply source);
  - `pdc = v(vdd)*(-i(vdd))`, i.e. VDD x I_DD of the same DUT;
  - `vdd_node`, a check that the supply is ideal.

  The historical topology-search core in `../biasref-topology/` is not used.
- **Sampled-parameter read-backs**, recorded per sample so activation is
  measured rather than inferred from section names:
  - `@q.xdut.<q>.qnpn13g2[area]` for all six HBTs (Q1, Q2, Q3, Qa, Qb, Qc);
  - `@n.xdut.<m>.nsg13_hv_*[delvto]` for XMnp1, XMnp2, XMis and XMref.
- **Operating point**: typ, 27 °C, 1.80 V. Base seed `68001`.

  | Request | Sections | n | Role |
  |---|---|---|---|
  | `mc_mismatch` | `hbt_typ_mismatch` + `mos_tt_mismatch` | 200 | The distribution. |
  | `mc_mismatch` again | same file | 200 | Seeded replay, as a second fleet job. Ordered per-sample comparison; tolerance rel 1e-7 or abs 1e-15. |
  | `negctl_nominal` | `hbt_typ` + `mos_tt` | 20 | Negative control (not the replay). |

  In the negative control the per-sample ngspice seed still changes, but no
  AGAUSS term is loaded. Every observable must collapse to one value,
  read-backs must be area=1 and delvto=0, and the value is cross-checked
  against the deterministic record `20260921-173552-2aeafef`
  (typ/27 °C/1.80 V, same DUT sha256, rel tol 1e-4).
- **Why `vary` is not the control.** klt derives the single
  `.options seed=` from both the process and mismatch seed labels. SG13G2's
  mismatch terms draw from that one global RNG, so `vary: "process"` with a
  `_mismatch` section loaded would still re-draw every mismatch term
  (2AMLogic/klayout-tools#2937). Only removing the `_mismatch` sections
  removes the stochastic terms. The response's `family_mismatch` report
  gives `active: null` for every family on sg13g2
  (2AMLogic/klayout-tools#2961), so it is not used as evidence.

### Sampling mechanism and PDK facts (verified 2026-10-10)

- **PDK**: IHP-Open-PDK `0.3.0`, identified by the `.fetched-version`
  tarball marker and matching the `sim/pdk.json` pin `v0.3.0`. Section
  names:
  - `cornerHBT.lib`: `hbt_{typ,bcs,wcs}`, `hbt_{typ,bcs,wcs}_mismatch`,
    `hbt_typ_stat`;
  - `cornerMOShv.lib`: `mos_{tt,ss,ff,sf,fs}`, `mos_*_mismatch`,
    `mos_tt_stat`.

  The `_mismatch` sections set the same process scalars as their nominal
  twins (diffed line by line). They only swap in the
  `*_mod_mismatch.lib` model text, so sampling them varies mismatch only,
  not process.
- **HBT** (`sg13g2_hbt_mod_mismatch.lib`, sha256 `1e493f25…`): each
  `npn13G2` subcircuit instance draws
  `.param qarea = agauss(1, 0.1, (mm_ok != 1 ? 0 : 1))`, which is passed as
  the VBIC instance `area`, with `mm_ok=1` by default. That gives a 10 %
  one-sigma emitter-area factor per instance. **It is not scaled with Nx**,
  so the Nx=8 RF devices get the same relative sigma as the Nx=1 mirror
  devices. That is the PDK's model, recorded as-is.
- **MOS** (`sg13g2_moshv_mod_mismatch.lib`, sha256 `be170c96…`; sigmas in
  `sg13g2_moshv_mismatch.lib`): per instance, `w` and `l` get
  `agauss(·, 3 nm)`, and
  - `delvto = agauss(0, σ/sqrt(m·l·w·1e12))` with σ = 7 mV (nmos) or
    4.5 mV (pmos);
  - `factuo = agauss(1, σ/sqrt(m·l·w·1e12))` with σ = 0.005 (nmos) or
    0.004 (pmos).
- **Activation**: klt writes `.options seed=<rndseed>` ahead of the `.lib`
  cards. ngspice's numparam evaluates the `agauss` calls once per
  subcircuit instance when it expands the netlist.
- **OSDI**: `psp103.osdi`, `psp103_nqs.osdi` and `mosvar.osdi`, OSDI ABI
  0.4, built by OpenVAF-Reloaded `v24.0.1mob` (`sim/tools/build-osdi.sh`).
  Client-side sha256: `2e4299c4…`, `839b1644…`, `25e64a37…`. The requests
  stage them byte-for-byte (`options.stage_model_inputs: true`).
- **Activation evidence**: [`corners/mc-activation-probe-20261010/`](corners/mc-activation-probe-20261010/)
  is a pre-submission probe, run locally with ngspice-46, one operating
  point and one sample per run. It is not fleet evidence and not a
  distribution. It contains:
  - `probe_mm.spice`/`.log`: one hand deck at `.options seed=68001`;
  - `klt_n1_local.*`: the campaign request cut to n=1 and run with
    `--backend local`.

  Both read back non-nominal, instance-distinct values: HBT `area` 0.84 to
  1.36 and MOS `delvto` from -5.6 mV to +1.0 mV. In the klt sample, sample
  0 (`rndseed` 1234184666) has q1_area 1.364, I_C1 4.84 mA and P_dc
  10.07 mW (klt status `fail` against the 10 mW limit), so the sampled
  area reaches the observables. That one sample says nothing about
  frequency.

  Reading note for `probe_mm.log`: the deck's last line,
  `print @q.xdut.xq1.qnpn13g2[ic] -i(vdda)`, is parsed by ngspice as one
  expression (`ic - i(vdda)`), not two values. The logged `7.979797e-03`
  is that expression's value, **not** I_C1, and nothing here is claimed
  from it. The file is left as committed (`corners/` is append-only).
  The log also shows the VBIC warning "The temperature limiting function
  received NaN." before gmin stepping converges; it does not affect the
  area/delvto read-backs.

### Reduction and limits

`mc_campaign.py reduce` writes `<id>-mc-samples.csv`, with one row per
requested sample index, including missing and failed samples, plus
`<id>-mc-summary.{json,md}`. It reports:

- finite / non-finite / missing counts, failure classes (error status,
  missing or non-finite value, missing or duplicate sample) and diagnostic
  counts;
- mean, sample standard deviation (n-1), min and max;
- counts of `I_C1 > 4.5 mA` (equality not counted) and `P_dc >= 10 mW`
  (equality counted);
- the replay comparison, the negative control, and an active-variation
  check. The variation check asks that every read-back varies and that
  corr(ln I_C1, ln(q1_area/q3_area)) > 0.5. Any zero-spread observable
  other than the ideal `vdd_node` is flagged UNEXPLAINED.

A report without `environment.remote` (`provider: aws-batch-fleet`,
`state: done`) is not fleet evidence and makes the record incomplete
(exit 2). `run_mc_campaign.sh` publishes to `records/` only when the
reduction is complete. A failed control is still published, and the
runner exits 1.

Limits: one operating point; device mismatch only. RF statistical rows and
resistor/passive tolerance are unmeasured. Tail counts are finite-sample
observations, not qualified yield, and there is no `klt yield` verdict and
no full-PVT statistical signoff. P_dc is VDD x I_DD of the full DUT. This
campaign does not settle the < 10 mW row by itself, because it is not a PVT
envelope.

### Regeneration

```bash
export KLT_SIM_BACKEND=batch            # the runner refuses any other backend
sim/lna-bias-pvt/run_mc_campaign.sh     # gen -> validate -> 3 fleet jobs -> reduce
```

`validate` runs under the klt CLI's own interpreter, read from the `klt`
shebang. It calls the installed klt's request validators and corner/MC
expansion, and refuses unknown top-level keys. klt has no dry-run mode
(2AMLogic/klayout-tools#3064). It records the expanded per-sample seeds in
`request-validation.json`.

The runner never runs ngspice locally. Any `klt sim` exit other than
0/3/4 stops the run (`corners/<id>/STOPPED`), with no local fallback.
Re-run once the fleet runner image carries the client's klt. Unit tests:
`python3 -I -m unittest discover -s sim/lna-bias-pvt/tests -p test_mc_campaign.py`
(synthetic reports only).

## Cold-start / regeneration

```bash
export PDK_ROOT=/path/to/ihp-open-pdk   # parent dir containing ihp-sg13g2/
export PDK=ihp-sg13g2
sim/lna-bias-pvt/run_biasop_sweep.sh
```

Requires `ngspice`, the PDK resolution `../env.sh` performs, and —
since the DR-0003 Stage-2 core swap — the OSDI device models (the DUT
instantiates `sg13_hv_pmos`/`sg13_hv_nmos`, PSP103.6 via OSDI: run
[`../tools/build-osdi.sh`](../tools/build-osdi.sh) `--check` first; see
[`../README.md`](../README.md) "OSDI device models"); it needs python3 (stdlib only, for the reducer below) but not
xschem (`npn13G2` itself stays a native ngspice VBIC model —
see [`../pdk.json`](../pdk.json)). `BIASOP_JOBS=<n>` bounds concurrency
(concurrency changes wall-clock only); `BIASOP_SMOKE=1` runs the
nominal cell only as a plumbing check.

The BIASOP/STARTUP reduction is [`reduce_biasop.py`](reduce_biasop.py)
(issue #117): it validates required keys, finite values, one result per
point, the exact log inventory and every startup/op pair, and writes the two
CSVs only if all of that holds (exit 2 otherwise). Measured bar violations
and non-PASS startup verdicts are results, not malformed input. The record
prose takes its coverage counts and startup wording from the validated
reduction. Replay a retained record into scratch paths with
`reduce_biasop.py --corners-dir corners/<id> --summary-csv /tmp/s.csv --startup-csv /tmp/u.csv`
(add `--require-audit` for DR-0003-era logs); `hbt_audit.py reduce` does the same for the per-HBT table once logs carry `HBTAUDIT`; the unit tests in `tests/`
do this for both committed records and compare bytes. Smoke runs
(`BIASOP_SMOKE=1`) now also run only the nominal startup cell, since the
extreme startup cells have no op counterpart in a nominal-only run.

Every run mints a new timestamped record under `records/`, with generated
decks under `netlist-snapshots/<record-id>/` and raw ngspice logs under
`corners/<record-id>/`; nothing under an existing record is ever edited
(see [`../README.md`](../README.md)).
