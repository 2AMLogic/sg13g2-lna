# Work Log

## Archives

- [2026-10](work_log/WORK_LOG_2026-10.md)
- [2026-09](work_log/WORK_LOG_2026-09.md)

## Entries

### 2026-12-31

- **PR #764**: docs: bring ROADMAP.md up to date with the |Δ| record, DR-0006 and the filed rb bracket
- **Issue #763** (closed): Bring ROADMAP.md up to date with the |Δ| record, decision record 0006 and the filed rb bracket

### 2026-12-30

- **PR #760**: Retire the test-only Q-study synthesis helper
- **PR #759**: refactor: derive routing layers from the stub and trunk metals
- **PR #758**: sim: share xschem subcircuit preparation across the local LNA runners
- **PR #757**: sim: read each core-envelope resume report once
- **PR #756**: Reuse reducer precision rules in control drift attribution
- **PR #754**: sim: partial rb bracket on the klt 0.10.9 runner, 22 of 72 hot reports (#693)
- **Issue #713** (closed): Retire the test-only Q-study boundary synthesis helper
- **Issue #715** (closed): Derive layout router vias from the channel metal pair
- **Issue #750** (closed): Share xschem subcircuit preparation across the local LNA runners
- **Issue #751** (closed): Read each core-envelope resume report once
- **Issue #745** (closed): Reuse the reducer’s reference precision rules in drift attribution
- **PR #742**: sim: record two partial hot runs for the base-resistance bracket
- **Issue #740** (closed): Find a matching adjustment that recovers S22 at the capacitor corners
- **PR #749**: sim: output-match adjustment study at the capacitor corners (#740)
- **Issue #739** (closed): Redraw the output bleed resistor as recommended and recheck the layout
- **PR #748**: sim: measure the redrawn output bleed across PVT and resistor corners (#739)
- **Issue #230** (closed): T1 item 4 (LVS clean): LVS match with npn13G2 recognized via the PDK runset path
- **Issue #743** (closed): Layout: label the substrate and the two nwells so LVS ties can be asserted (T1 item 4)
- **PR #747**: layout: name the body nets so committed-netlist LVS matches (T1 items 4 and 11)
- **PR #746**: layout: redraw the output bleed as a straight rhigh resistor
- **PR #744**: layout: rerun committed-netlist runset LVS under klt 0.10.15; ties remain (#230)

### 2026-12-29

- **PR #741**: chore(loom): resync installed Loom to v0.20.203
- **Issue #720** (closed): Place the base-resistance bracket collection on a batch submit worker
- **PR #737**: chore(loom): resync installed Loom to v0.20.200
- **PR #736**: chore(loom): resync installed Loom to v0.20.199
- **Issue #733** (closed): Solve the 21 LNA corner cells that had no operating point
- **PR #735**: sim: solve the 21 LNA corner cells that had no operating point (#733)

### 2026-12-28

- **Issue #732** (closed): Find a bleed resistor drawing that keeps the LNA output match
- **PR #734**: sim: compare Rbleed drawings that keep the LNA output match (#732)
- **PR #731**: chore(loom): resync installed Loom to v0.20.196
- **Issue #310** (closed): signoff/testbench-inventory*.json conflicts with every intervening merge to main, re-queueing approved PRs indefinitely
- **PR #730**: signoff: migrate evidence records to a mergeable per-file format; pin klt to 0.10.14 (#310)
- **Issue #728** (closed): Share the SPICE parameter parser across both LVS reference generators
- **PR #729**: layout: share the SPICE parameter parser across both LVS reference generators (#728)

### 2026-12-27

- **Issue #724** (closed): Share capacitor-bank plate geometry in the layout generator
- **PR #727**: layout: share the cmim bank plate geometry across the five banks (#724)
- **PR #725**: layout: runset LVS against the committed netlist reads mismatch; four findings named (#230)
- **PR #723**: chore(loom): resync installed Loom to v0.20.193

### 2026-12-26

- **PR #721**: layout: one report publisher for both LVS runners (#719)
- **PR #717**: sim: rb-bracket hot collection of 2026-12-26, the array's ideal-basis ladder, 19 of 72 (Part of #693)
- **PR #718**: chore(loom): resync installed Loom to v0.20.187
- **PR #716**: sim: measure the matched LNA with its drawn PDK resistors and MIM capacitors (#707)
- **PR #709**: layout: PDK-runset LVS reads match in strict port mode (#230)
- **PR #712**: chore(loom): resync installed Loom to v0.20.186
- **Issue #719** (closed): Reuse the layout report publisher for PDK-runset LVS
- **Issue #707** (closed): Measure the matched LNA with its drawn PDK resistors and MIM capacitors, including their process corners

### 2026-12-25

- **PR #711**: sim: rb-bracket fleet gate passed; hot collection interrupted at 22 of 72 (Part of #693)
- **PR #710**: chore(loom): resync installed Loom to v0.20.184
- **PR #706**: layout: draw Le at a diameter the inductor2 PyCell can draw, and measure the spirals from the metal (#703)
- **Issue #703** (closed): Le and Lc are drawn at the inductor2 PyCell's minimum diameter, not the d realization.json records (Le: 141.975 um drawn, 30.13 um on paper; 4.23 nH vs 1.00 nH)

### 2026-12-24

- **PR #704**: layout: land the inductors below their IND markers, so the PDK runset extracts the spirals as drawn (#698)
- **PR #702**: layout: compare the ties after the assembly, and refuse a tie on a non-tap cell (#230)
- **PR #701**: layout: a tap is recorded by the call that draws it; body nets may not be schematic nodes (#230)
- **PR #700**: docs: measure what meets the #698 layout fix on the runset LVS route (#230)
- **PR #699**: layout: LVS via the PDK's own runset -- every device recognised, mismatch on the inductor landings (#230)
- **Issue #698** (closed): Layout: keep the assembly's TopMetal2 out of the inductor2 IND markers so the runset LVS can extract the spirals
- **PR #696**: layout: native PDK DRC evidence for #201 (violations, 94 findings)
- **PR #695**: sim: one fleet gate cell and the client the #693 bracket gate needs
- **Issue #201** (closed): Worker capability request: compatible standalone KLayout for native PDK evidence
- **PR #692**: chore(loom): resync installed Loom to v0.20.176

### 2026-12-23

- **PR #687**: Bump Repo Skills 0.29.20 -> 0.29.29
- **PR #688**: docs(spec): record the operator's acceptance of DR-0005 as written
- **PR #682**: feat: report the matched DUT's broadband determinant at all 45 cells
- **Issue #678** (closed): Record the operator’s disposition of the DR-0005 emitter-array recommendation
- **Issue #679** (closed): Report the broadband S-matrix determinant at all 45 matched-DUT corners

### 2026-12-22

- **PR #689**: chore(loom): resync installed Loom to v0.20.165
- **PR #685**: chore(loom): resync installed Loom to v0.20.164
- **PR #684**: docs: evaluate klt 0.10.9 and retain the 0.9.2 signoff pin
- **Issue #680** (closed): Evaluate klt 0.10.9 on the full-block layout against the 0.9.2 signoff baseline

### 2026-12-21

- **PR #681**: docs: cite the pre-match DC campaign in spec statistical coverage
- **PR #676**: docs: refresh the roadmap to 2026-12-21
- **Issue #677** (closed): Reconcile the spec’s statistical coverage disclosure with the pre-match DC campaign

### 2026-12-19

- **PR #673**: ci: share one ShellCheck lint command across CI and local checks
- **PR #663**: sim: run the emitter-array and cascode-split campaign on the fleet and propose DR-0005
- **Issue #672** (closed): Share one ShellCheck lint command across CI and local checks
- **Issue #622** (closed): Track installed-layout failures in the Loom Guide and jq tests
- **Issue #516** (closed): Ratification-key review comments are posted truncated — EE findings on PR #381 are unreadable by Doctor and Judge
- **Issue #58** (closed): design: adopt the larger emitter array and measure the cascode split against the NF row (decision record 0004, Option C, first lever)

### 2026-12-17

- **PR #670**: Bump Repo Skills 0.27.8 -> 0.29.20

### 2026-12-16

- **PR #668**: chore(loom): resync installed Loom to v0.20.144
- **PR #666**: chore(loom): resync installed Loom to v0.20.136

### 2026-12-13

- **PR #664**: chore(loom): resync installed Loom to v0.20.125

### 2026-12-10

- **PR #661**: sim: judge core-envelope control replay at stored precision plus a derived op band; live gate on klt 0.10.0

### 2026-12-08

- **PR #659**: chore(loom): resync installed Loom to v0.20.112

### 2026-12-07

- **PR #657**: chore(loom): resync installed Loom to v0.20.108
- **PR #654**: sim: attribute the core-envelope control-replay drift (op convergence measured; the rest reported at stored precision or unresolved)
- **PR #653**: spec: refresh S11/S22/Stability/NF disclosure cells to the matched DUT
- **PR #655**: chore(loom): resync installed Loom to v0.20.103
- **PR #652**: refactor: decide curated-deck input pins by the shared predicates
- **PR #650**: refactor: share the native DRC input-pin predicates with the recorder
- **PR #648**: refactor: one low-frequency inductor model, path-loaded by gate and inductance report
- **PR #646**: ci: run the results renderer self-tests once per signoff
- **PR #644**: chore(loom): resync installed Loom to v0.20.101
- **Issue #380** (closed): spec: refresh target-spec disclosure cells to the matched-DUT 45-cell verdict (after DR-0004 amendment ratified)
- **Issue #651** (closed): Share the input-pin predicates with the gate's curated-deck reports too
- **Issue #647** (closed): layout: load l_lowfreq from the gate-side inductance_lowfreq.py instead of carrying a second copy (#359 ruling)
- **Issue #649** (closed): Share the native DRC recorder's input-pin checks
- **Issue #645** (closed): Run the results renderer self-tests once per signoff

### 2026-12-06

- **PR #641**: chore(loom): resync installed Loom to v0.20.95
- **Issue #68** (closed): sim: Monte Carlo on the DR-0003 bias core and an explicit statistical-row classification (T1 item 6)

### 2026-12-05

- **PR #640**: chore(loom): resync installed Loom to v0.20.92
- **PR #635**: chore(loom): resync installed Loom to v0.20.87

### 2026-12-04

- **PR #639**: Install Repo Skills 0.27.8
- **PR #638**: fix: hash the LVS request bytes that resolved the recorded paths
- **Issue #637** (closed): Hash the LVS request bytes used to resolve the reference netlist and GDS
- **PR #636**: ci: run the bias startup waveform replay once per signoff
- **Issue #634** (closed): Run the startup waveform audit once per bias signoff job
- **PR #623**: test: share fixture helpers across the variant campaign bias tests
- **Issue #619** (closed): Share fixture helpers across the variant campaign bias tests
- **PR #580**: perf(layout): cache freshness inputs and fixtures and fix malformed-JSON handling
- **Issue #573** (closed): Cache layout-freshness inputs and fixtures and fix malformed-JSON diagnostics
- **Issue #483** (closed): spec: DR-0004 amendment 'Driven by' entry is the only place spec/ names an operator handle and a /fleet:decide round id
- **PR #542**: refactor(sim): share one report-envelope reader between the core-envelope gate and reducer
- **PR #381**: docs(spec): propose DR-0004 amendment making narrow disclosure-cell refreshes Builder work
- **Issue #539** (closed): Share report-envelope parsing between core_envelope_campaign and reduce_core_envelope_campaign and drop dead helpers
- **Issue #336** (closed): operator: refresh spec/target-spec.md disclosure cells (Gain/NF/S11/S22/Stability rows + open-work list) once #27 closes

### 2026-12-03

- **PR #627**: fix: hash the native DRC report bytes the recorder inspected
- **Issue #626** (closed): Hash the native DRC report from the bytes the recorder already validated
- **PR #625**: fix: share the native DRC input-pin check so malformed reruns archive the previous pair
- **PR #611**: chore(loom): resync installed Loom to v0.20.78
- **Issue #624** (closed): Share the native DRC input-pin check so a malformed rerun archives the previous report
- **PR #617**: fix: compare blank validity_flags cells in fixed-T0 NF replay
- **Issue #616** (closed): Remove the empty-value shortcut in the HBT validity flag check
- **PR #615**: fix: refuse failed KLayout version probes before the version parser
- **PR #613**: fix: report non-string manifest entry kinds instead of raising TypeError
- **PR #603**: fix: verify netlist coverage before writing the layout envelope
- **PR #604**: fix: filter non-finite I_C1 readings in variant campaign summary
- **PR #608**: fix: reuse signoff inputs and report malformed evidence
- **Issue #614** (closed): Native DRC accepts a silent KLayout version probe when its path contains a version number
- **Issue #610** (closed): Report a manifest entry diagnostic for array and object kind values
- **Issue #599** (closed): Enforce lvs_reference netlist partition in item2_envelope and deduplicate layout test loaders
- **Issue #589** (closed): Report a nonnumeric operating-point current without losing the variant campaign outputs
- **Issue #600** (closed): Read signoff and hygiene checker inputs once, drop dead MANIFEST binding, and guard malformed JSON
- **PR #609**: fix: index record IDs, cache scope reads, and guard malformed inputs
- **PR #607**: fix: validate envelope inputs before writing snapshots and verdicts
- **PR #576**: refactor: cache validated tables/logs in LNA sweep & drop dead flags
- **Issue #601** (closed): Index record IDs in check-record-citations, cache signoff-scope inputs, and guard malformed inputs in signoff and netlist gates
- **Issue #606** (closed): Load spec-envelope decks once before writing, index corner measurements, and guard campaign report JSON
- **Issue #562** (closed): Reuse validated tables and logs in parse_lna_sweep and render_results, and drop unused CLI flags
- **PR #595**: fix: resolve renamed klt sim helpers in mc_campaign validate()
- **PR #596**: fix: blank non-finite ve1, vce1 and idd in the variant campaign summary
- **PR #598**: test: pin legacy HBT audit test to the two pre-probe record IDs
- **Issue #590** (closed): mc_campaign.validate() fails against klayout-tools 0.9.3.dev private helper renames
- **Issue #593** (closed): Variant campaign summary still crashes on a nonnumeric ve1, vce1 or idd
- **Issue #591** (closed): Limit the legacy HBT audit test to the two pre-probe bias records
- **PR #594**: ci: require the batch Monte Carlo regression in the identity suite's CI step
- **PR #578**: refactor(sim): reuse matching-study logs, baselines and solved Q-map cells
- **PR #579**: refactor(sim): single-pass snapshot reads and tallies in mc_campaign
- **PR #569**: fix: gate the all-cell bias-attribution claim on comparable-cell count
- **Issue #588** (closed): Run the batch Monte Carlo submission regression with klt in CI
- **Issue #565** (closed): Reuse log reads, sensitivity baselines, and qmap rows in lna-matching-feasibility
- **Issue #592** (closed): mc_campaign.py validate depends on a private klt helper that dev builds no longer ship
- **Issue #572** (closed): Read snapshot files once and deduplicate value tallies in mc_campaign.py
- **Issue #563** (closed): Compute bias shift once so the campaign headline counts comparable cells

### 2026-12-02

- **PR #584**: fix: read characterization inputs once and report malformed evidence
- **PR #587**: fix(sim): allow batch Monte Carlo submission without local ngspice
- **PR #586**: fix(sim): reject IIP3 levels shared by grid and nominal-only runs
- **PR #574**: refactor: index tracked paths once and cache reads in item-9 checker
- **Issue #575** (closed): Read characterization-report inputs once, drop dead bindings, and guard malformed JSON
- **Issue #495** (closed): Remove the local ngspice requirement from the fleet Monte Carlo runner
- **Issue #583** (closed): Share IIP3 drive-level validation so replay rejects overlapping lists
- **Issue #567** (closed): Index tracked paths once and reuse file reads and evidence lookups in check-testbench-inventory.py
- **PR #582**: fix: stop inventory and hygiene self-tests when fixture setup fails
- **PR #570**: fix(sim): reject a repeated drive level within one IIP3 amplitude list
- **Issue #577** (closed): Stop inventory and hygiene self-tests when temporary fixture creation fails
- **Issue #566** (closed): Handle repeated drive levels in standalone IIP3 generation and replay
- **PR #564**: refactor(sim): share check_inventory in reducer_common, validate biasop logs once
- **Issue #560** (closed): Share check_inventory in reducer_common and drop duplicate log reads in reduce_biasop
- **PR #559**: fix: derive the IIP3 record's PVT-grid line from the reducer's expected cells
- **PR #561**: fix(sim): derive the bias Monte Carlo DUT label from the netlist actually hashed
- **PR #554**: fix: compare raw bytes in the core-envelope replay checker
- **Issue #557** (closed): Remove the hard-coded 45-cell grid claim from IIP3 campaign records
- **Issue #555** (closed): Derive the bias Monte Carlo DUT label from the selected netlist
- **Issue #553** (closed): Drop newline normalization from the core-envelope replay comparison
- **PR #556**: test(sim): run the bad-banner and IIP3 drive-level wrapper checks through the campaign-runner fixture
- **Issue #552** (closed): Reuse the campaign-runner fixture for the bad-banner and IIP3 drive-level tests
- **PR #546**: fix: reject duplicate results-table markers in --check via a shared bounds helper
- **Issue #540** (closed): Share marker validation so the results-table check rejects duplicate tables
- **PR #548**: refactor(sim): validate core-envelope logs via validate_sp_log, drop regex parser
- **Issue #543** (closed): Reuse validate_sp_log in parse_core_envelope and drop duplicate regex log parser
- **PR #544**: refactor(sim): narrow feed_study match-solve, reuse solver helpers
- **Issue #538** (closed): Scope feed_study.py match-solve to lp_noise:q10 and reuse matching_solver helpers
- **PR #536**: refactor(sim): validate fleet IIP3 logs via validate_iip3_log
- **Issue #535** (closed): Reuse validate_iip3_log in summarize-iip3 and retire parse_iip3_log
- **PR #534**: refactor(sim): delegate q_study control decks, synthesis and verify rows to le_study
- **Issue #533** (closed): Reuse le_study helpers for control decks, synthesis, and verify checks in q_study.py
- **PR #529**: refactor(sim): validate the core-envelope gate through the shared cell validator
- **Issue #528** (closed): Reuse validate_report_cells in core_envelope_campaign.verify_gate and remove _problem_corner

### 2026-12-01

- **PR #525**: refactor(sim): validate summarize-iip3 reports through the shared cell validator
- **Issue #524** (closed): Reuse validate_report_cells in summarize-iip3 and remove _load_klt_cells
- **PR #522**: refactor(sim): share the matching-study preflight with the matching and DC-reference runners
- **Issue #521** (closed): Share study_prelude.sh with run_matching_study.sh and run_dc_reference_study.sh
- **PR #515**: chore(loom): resync installed Loom to v0.20.59

### 2026-11-30

- **PR #504**: chore: resync installed Loom surfaces
- **Issue #507** (closed): WORK_PLAN.md's _Generated: stamp went stale while its plan-body region changed (PR #506)

### 2026-11-29

- **PR #514**: refactor(sim): render the fleet IIP3 control sequence from the bench template
- **PR #512**: refactor(sim): share the corner-request builder between the LNA campaigns
- **PR #510**: test: cover validate() on an unparseable min_klayout_version
- **Issue #513** (closed): Generate the fleet IIP3 control sequence from the local bench template
- **Issue #509** (closed): Share the corner-request builder between lna_variant_campaign.py and core_envelope_campaign.py
- **Issue #269** (closed): Remove the inlined native-DRC validate copy in check-layout-freshness: call layout/native_drc_identity.py instead

### 2026-11-28

- **Issue #508** (closed): create-issue.sh exits 126 on this worker: defaults.json (208 KB) exceeds the 128 KB single-argv limit in config-resolver.sh

### 2026-11-26

- **PR #498**: refactor(sim): share klt request execution and job bullets across LNA runners
- **PR #501**: refactor(sim): share corner request settings across LNA campaigns
- **Issue #496** (closed): Share the klt sim execution block and remote-job summary formatter between run_lna_variant.sh and run_lna_iip3.sh
- **Issue #500** (closed): Share PDK and corner settings between the variant and IIP3 request generators

### 2026-11-25

- **PR #466**: test: pin that class-2 usage exits publish no DRC pair
- **Issue #458** (closed): test_usage_errors no longer pins class-2 non-publication (assertion dropped in PR #457)
- **PR #493**: refactor(sim): single-source the two-point IM3 slope
- **Issue #492** (closed): Compute the two-point IM3 slope once for IIP3 summaries and verdicts

### 2026-11-24

- **PR #490**: fix(sim): drop reducer-only drive-level overrides from the IIP3 runner
- **Issue #432** (closed): Remove reducer-only drive-level overrides from the IIP3 runner

### 2026-11-23

- **PR #477**: refactor(sim): share the klt client version-floor check across campaigns
- **Issue #475** (closed): Share the klt client version check across three simulation campaigns
- **PR #485**: sim: drop the vacuous round-trip identity guard from rederive_nf_fixed_t0
- **Issue #282** (closed): Simplify rederive_nf_fixed_t0.py: the round-trip identity guard is algebraically vacuous
- **PR #484**: sim: remove unused lenient parse_sp_log reader and migrate its tests
- **PR #481**: sim: dedupe the corner-report cell validator shared by both reducers
- **Issue #482** (closed): Retire the test-only S-parameter log reader after the coverage migration
- **Issue #480** (closed): Share klt sim corner-report cell validation between variant and core-envelope reducers

### 2026-11-22

- **PR #479**: test: byte-compare regenerated recommendation.json in match replay
- **PR #471**: sim: share the broadband stability table reduction between reducers
- **PR #459**: refactor(sim): share the matching-study preflight across the feed, Le and Q runners
- **Issue #476** (closed): Byte-compare recommendation.json in the match replay test
- **Issue #468** (closed): Share broadband stability reduction between feed scans and matching verification
- **Issue #450** (closed): Share the matching-study preflight across the feed, Le and Q runners

### 2026-11-20

- **Issue #449** (closed): Reuse the Q-study boundary reduction for both metrics and band data
- **PR #456**: refactor(sim): reuse the q-study reduction's band in the boundary loop
- **Issue #470** (closed): chore: gitignore the runtime-owned .loom/account-ranking.* state files
- **PR #473**: chore: ignore runtime-owned .loom/account-ranking.* state files
- **Issue #461** (closed): Remove the unusable dpkg-deb workaround from the OSDI build error
- **PR #469**: fix: drop the unusable dpkg-deb workaround from the OSDI build error
- **Issue #438** (closed): ERC negative-control break layer is declared twice: run_flow.sh hardcodes 6/0, erc_control.py records its own constant
- **PR #467**: layout: take the ERC control break layer/box from erc_control.py
- **Issue #454** (closed): Share batch-set report collection between the variant and IIP3 runners
- **PR #464**: refactor(sim): share the batch-set report collector between the variant and IIP3 runners
- **Issue #433** (closed): docs: README.md:3-4 lede duplicates the PDK name ("on IHP SG13G2 on [IHP SG13G2]")
- **PR #462**: docs: name the PDK once in the README and CLAUDE.md ledes
- **Issue #439** (closed): Share the per-point IIP3 measurement calculation across both reducers
- **PR #444**: refactor: share the per-point IIP3 measurement across both reducers
- **Issue #446** (closed): check-signoff.sh does not gate on a T1 met-count regression
- **PR #455**: feat: gate check-signoff.sh on T1 met-item regressions vs the merge base
- **Issue #452** (closed): test_usage_errors' seg() == [] assertion is vacuous: class 2's non-archival is still unguarded
- **PR #457**: test: seed a previous pair so usage errors' no-archive assertion can fail
- **Issue #447** (closed): Pin the campaign IIP3 CSV column order in a test (the agreement-column splice is unguarded)
- **PR #453**: test: pin the campaign iip3.csv column order against the committed record header
- **Issue #443** (closed): No test covers native DRC exit class 7 (E_SELFCHECK), whose non-archival invariant is now a set-membership test
- **PR #451**: test: cover native DRC exit class 7's non-archival invariant
- **Issue #35** (closed): T1 item 11 (power delivery, structural): klt erc supply spec + LVS supply pairing — unmet until layout exists
- **PR #434**: feat(signoff): T1 item-11 power-delivery ERC evidence -- supply spec, negative controls, compound citation
- **Issue #425** (closed): Reuse the validated S-parameter log for the 290 K noise-figure cross-check
- **PR #445**: fix: reuse validated S-parameter measurements for the 290 K NF cross-check
- **Issue #437** (closed): Item-9 fixture suite has no case that fails when tree_digest's hash input changes
- **PR #442**: test: pin the item-9 corners tree digest against an independent sha256
- **Issue #435** (closed): Centralize native DRC cleanup so a failed klt version probe archives the previous report
- **PR #440**: fix: archive the previous native DRC pair at one exit point, not nine
- **Issue #428** (closed): Reuse the collected record paths for item 9 tree digests
- **PR #436**: refactor: reuse the evidence_files paths for item-9 tree digests
- **Issue #430** (closed): Root README status paragraph is stale: understates T1 met count and still calls the layout a partial bring-up with DRC not clean
- **PR #431**: docs: refresh stale README status paragraph and regenerate hygiene attest cascade
- **Issue #424** (closed): Gate extract_report.json connectivity (split_net_labels / merged_net_labels) in CI: an opened net is currently silent
- **PR #429**: feat: gate extract_report connectivity in the layout-freshness check
- **Issue #229** (closed): T1 item 3 (DRC clean): clean klt drc on the full-block GDS with coverage disclosed
- **PR #427**: feat(signoff): re-cite T1 item 3 (DRC clean) on the full-block GDS
- **PR #423**: feat(layout): assemble the full LNA block -- pads, inter-block routing, T1 item-2 evidence
- **Issue #228** (closed): T1 item 2 (layout): full-block LNA layout generator and GDS, beyond the 6-of-30-instance bring-up

### 2026-11-18

- **Issue #82** (closed): Auditor Capability Request: Python 3 unavailable on audit host
- **PR #419**: refactor: extract netlist value parse and pin parity with gate copy
- **Issue #410** (closed): inductance_lowfreq.py: netlist_values() is a second gate-side copy with no parity pin (unlike l_lowfreq)
- **PR #417**: chore(hygiene): hash eleven more CI-run gate self-tests in the item-10 envelope
- **Issue #414** (closed): repo-hygiene: 10 more CI-run gate self-tests are undeclared and unhashed (the #411 class)
- **PR #415**: fix(layout): reject router pin pairs closer than stub pitch plus Metal2 space
- **Issue #412** (closed): Router pin-collision guard accepts different-net stubs abutting at exactly the stub pitch
- **PR #407**: feat: gate re-derives netlist_H and drawn_over_netlist in inductance report
- **Issue #403** (closed): check-layout-freshness: the netlist half of inductance_report.json is still ungated
- **PR #413**: chore(hygiene): hash the layout-freshness self-test in the item-10 envelope
- **Issue #411** (closed): repo-hygiene: test-check-layout-freshness.sh is run by CI but absent from DECLARED_COMMANDS
- **PR #409**: feat: Router fails loudly when different-net Metal2 stubs would overlap
- **Issue #406** (closed): layout: Router asserts no two bias pins share an x, but never checks it
- **PR #408**: chore(signoff): hash inductance_lowfreq.py in the repo-hygiene inventory
- **Issue #404** (closed): repo-hygiene: inductance_lowfreq.py is not in HYGIENE_FILES, unlike native_drc_pair.py
- **PR #405**: feat(layout): draw the bias side with routed intra-block wiring
- **Issue #346** (closed): T1 item 2 (layout) part A: draw the bias-side instances (DR-0003 reference core, vb2 divider, decoupling) in lna_core
- **PR #402**: feat: gate verifies inductance report against realization geometry
- **Issue #400** (closed): check-layout-freshness does not cover inductance_report.json
- **PR #399**: feat(layout): draw the matching network and add a modeled_in_device scope category
- **Issue #347** (closed): T1 item 2 (layout) part B: draw the matching network (inductors via inductor2 PyCell, caps) and settle the loss-resistor partition
- **PR #397**: fix: blank lines in a run: block no longer truncate its collected commands
- **Issue #395** (closed): check-repo-hygiene.py: a blank line truncates a block-scalar run: body
- **PR #394**: ci: report required checks on merge-group runs
- **Issue #391** (closed): Merge queue: add the merge_group trigger and adapt the PR-metadata gates
- **PR #389**: fix: native-DRC pair check rejects non-dict provenance and null bindings
- **Issue #386** (closed): native-DRC pair check: non-dict provenance crashes, and null deck/pdk bindings are accepted
- **PR #385**: refactor: one native-DRC pair check, path-loaded by gate and layout
- **Issue #359** (closed): Consolidate native-DRC pair validation: one implementation instead of three

### 2026-11-17

- **PR #315**: refactor: consolidate five run_deck() deck gates into one sim_run_deck helper
- **Issue #300** (closed): Consolidate five duplicated run_deck() gates in lna-matching-feasibility runners into sim/env.sh
- **PR #377**: ci: resolve bare cold-start command words by basename in the exec-bit assertion
- **Issue #376** (closed): ci: the exec-bit assertion does not cover a basename-only documented command word (reduce_biasop.py)
- **PR #375**: ci: key the testbench-inventory executable-bit assertion on the command word, any extension
- **Issue #372** (closed): ci: no guard keeps a documented bare-path .py command executable (class of #367/#369)
- **PR #371**: fix: make rederive_nf_fixed_t0.py executable for record replay command
- **PR #370**: feat(signoff): generate the item-8 characterization report with a mechanically derived envelope
- **PR #368**: fix: make lna_variant_campaign.py executable for README reviewer-replay
- **PR #366**: test+ci: replay-gate the spec-envelope bench and unit-test its generator
- **PR #365**: docs: correct the nf spec_row rationale to match the pinned klt render
- **PR #362**: fix: run gated attest/signoff local checks via a pinned uvx klt fallback
- **PR #361**: sim: cite T1 item 5 with ratified-row klt sim corner envelopes
- **PR #360**: docs: align audit self-test header with post-#323 klt SKIP/FAIL policy
- **PR #358**: chore(loom): resync installed Loom to v0.19.1306
- **PR #356**: docs: note the ngspice-47 maxindex/minindex gap beside the issue-27 probe record reference
- **PR #355**: docs: mark pre-bleed characterization records superseded in root README
- **PR #354**: run_lna_variant: smoke-aware Claim/Reduction record lines
- **PR #353**: sim: matched-DUT two-tone IIP3 on the ratified protocol (93 pts + 45 op corners, 45-cell PVT box)
- **PR #351**: fix: TEMPERATURE SLICE disclosure names the grid's temperatures, not the requested slice
- **PR #349**: fix(sim): make sim_record_paths reservation monotonic, split its two mkdir failure modes
- **PR #348**: signoff: state taxonomy precedence for a variant study on a superseded DUT
- **Issue #369** (closed): Second instance of #367: rederive_nf_fixed_t0.py documented as a bare-path replay command but not executable
- **Issue #367** (closed): README reviewer-replay command fails as written: lna_variant_campaign.py is not executable
- **Issue #364** (closed): Ratified-row envelope bench has no CI replay gate or unit tests, unlike every sibling reducer
- **Issue #363** (closed): Envelope generator's rationale for the untagged nf measurement is refuted by the pinned klt render
- **Issue #357** (closed): run-local-checks.sh always skips the attest steps on workers (exact klt version match), hiding stale pinned manifests
- **Issue #352** (closed): run_lna_variant.sh record Claim/Reduction lines name the requested --temps slice on a smoke run, where the cell is 27 C
- **Issue #350** (closed): README.md:81,192 group records 20261114-025351-7a54cc2 and 20261101-023246-5bbb70c under 'the matched DUT now on main', but both ran on the superseded pre-bleed netlist
- **Issue #344** (closed): probe decks: maxindex/minindex unavailable in ngspice-47, so the frequency-attribution print never emits
- **Issue #337** (closed): post-match IIP3 re-measure on the ratified protocol (owed by #27 Test Plan; binds spec/target-spec.md line 171)
- **Issue #329** (closed): lna_variant_campaign: TEMPERATURE SLICE disclosure names the wrong temperature on a smoke+slice run
- **Issue #327** (closed): signoff/README.md:97 calls record 20261114-025351-7a54cc2 'historical-dut' where sim/lna-characterization/README.md calls it 'variant-exploration'
- **Issue #324** (closed): test-design-source-audit.sh header comment still describes absent klt as SKIP-only (stale after #323)
- **Issue #311** (closed): test flake / suspected sim_record_paths race: concurrency case fails again (wins=1 losses=7), now with per-caller evidence
- **Issue #233** (closed): T1 item 8 (characterization): one-command characterization report with generic envelope
- **Issue #231** (closed): T1 item 5 (corner verification): klt sim corner envelopes for the eight ratified rows
- **PR #343**: docs: reword the last two bare klt-pin restatements into the gated klayout-tools== form
- **PR #340**: fix: gate run_native_drc.py's docstring klt pin, restate README pins prefixed only
- **PR #338**: feat: gate the README prose klt/KLayout pins in check-klt-pin.sh
- **PR #335**: docs: state the pin-move netlist claims as evidence, not a 3.4.4-era attribution
- **PR #334**: records: matched-DUT 45-cell PVT verdict; |S22|>1 anomaly closed by fine-sweep probe
- **PR #331**: fix: derive native DRC full-scope NOTE from FULL_SCOPE_STATUSES, pin in tests
- **Issue #342** (closed): evidence: issue-27 probe record's |S22|>1 / mu<1 point counts are table recounts that disagree with the committed ngspice log (325 vs 334, 364 vs 365)
- **Issue #341** (closed): check-klt-pin.sh: two bare klt-pin restatements remain ungated (README.md:122, signoff/README.md:8)
- **Issue #339** (closed): check-klt-pin.sh still misses two klt/KLayout pin literals: run_native_drc.py's docstring and README.md:80's bare backticked versions
- **Issue #321** (closed): run_native_drc.py's not-full-scope NOTE hardcodes a fourth status subset that no test pins
- **Issue #320** (closed): check-klt-pin.sh's file loop still misses README.md and layout/README.md, so the prose klt/KLayout pins can drift
- **Issue #305** (closed): design/README.md misstates which xschem generated the committed netlist
- **Issue #27** (closed): design: LNA has no input/output matching network — S11 = -2.96 dB, S22 = -0.003 dB, broadband mu < 1 at 45/45 PVT cells (DR-0003 core)

### 2026-11-16

- **PR #317**: chore(loom): resync installed Loom to v0.19.1302
- **PR #319**: lna_variant_campaign: make a --temps slice disclose itself and unit-test the option
- **Issue #306** (closed): lna_variant_campaign: --temps slicing has no unit test; a narrower summarize slice under-checks coverage silently
- **PR #326**: docs(sim): index all 11 lna-characterization records by DUT and retire the stale 'current' labels
- **Issue #318** (closed): sim/lna-characterization/README.md's "Which DUT each record describes" table is stale: 3 of 9 records, and the one it calls "current main" is superseded
- **PR #323**: ci: fail audit suite on absent klt under CI
- **Issue #307** (closed): test-design-source-audit.sh still SKIPs green in CI when klt is absent from PATH (not just wrong-version)
- **PR #296**: fix(layout): accept clean_partial and not_checked native DRC verdicts across all three gates
- **PR #304**: ci: gate KLAYOUT_PIN and derive the audit suite's expected klt release
- **PR #314**: sim: land the matched DUT's -40/27 C PVT slices and the bleed match delta
- **PR #316**: docs(signoff): correct the item 5 bullet's absence claim, campaign count and DUT label
- **PR #281**: refactor(core-envelope): name the in-band gain metric and split parse_core_envelope main()
- **PR #308**: refactor: share one main() driver between the item-9/item-10 inventory checkers
- **Issue #290** (closed): run_native_drc.py STATUSES omits clean_partial, so a partial-scope native DRC run would be rejected as a failed run
- **Issue #312** (closed): layout/README.md and run_native_drc.py docstring overstate clean_partial reachability: klt 0.9.2's klayout engine cannot emit it
- **Issue #294** (closed): check-klt-pin.sh cannot gate test-design-source-audit.sh's klt version strings, so a future bump silently disables its klt cases
- **Issue #258** (closed): design: give the output-match node xout a DC path and re-run the matched DUT's 125 C cells
- **Issue #301** (closed): signoff/README.md item 5 says no klt sim envelope exists for the current DUT, three sentences before naming the one that does
- **Issue #276** (closed): Name the logic buried in parse_core_envelope.py: 404-line main() and the one gain metric #94 left inline
- **Issue #302** (closed): signoff checkers: main() is still duplicated after #274 (the largest remaining shared block)

### 2026-11-15

- **PR #293**: test: pin the variant campaign's bias-attribution claim generator
- **PR #259**: design: add DC bleed on xout, floating-node guard, 125 C batch record
- **PR #298**: docs: correct the pre-match/matched DUT claims in the status prose
- **PR #297**: test: pin Python corner-section map copies to sim/env.sh (#287)
- **Issue #279** (closed): sim: unit-test the variant campaign's bias-attribution claim generator (ic1_pct, span_scaled, the ±0.05 % branch)
- **Issue #260** (closed): PR #259 follow-up: add Rbleed to layout, rerun LVS, re-attest T1 items 1/10
- **Issue #271** (closed): docs: refresh status prose that still describes the pre-match DUT (README, signoff/README, lna-characterization README)
- **Issue #287** (closed): sim: reduce_biasref.py still holds a private copy of the corner-label -> MOS-section map that #283 consolidated on the shell side

- **PR #292**: sim: validate core-envelope base-netlist anchors up front and print per-variant substitution evidence
- **PR #291**: refactor: dedupe startup verdict rule and require across the sim reducers
- **PR #284**: refactor(signoff): consolidate inventory/envelope scaffolding into signoff_common.py
- **Issue #289** (closed): check-klt-pin.sh does not gate KLAYOUT_PIN, so the engine pin can skew between run_flow.sh and run_native_drc.py
- **Issue #280** (closed): Finish #160: dedupe the startup verdict rule and its thresholds across the two sim reducers
- **Issue #277** (closed): sim-core-envelope-lifecycle-tests fails intermittently: XQ1 geometry substitution did not match scratch netlist
- **Issue #274** (closed): Consolidate the duplicated signoff inventory/envelope scaffolding in .github/scripts
- **PR #285**: chore: bump pinned klayout-tools to 0.9.2 and regenerate layout and signoff evidence
- **Issue #272** (closed): Bump the klayout-tools pin 0.8.0 -> current release and regenerate layout and signoff evidence

### 2026-11-14

- **PR #286**: sim: move the corner-label -> PDK-section maps into sim/env.sh
- **PR #278**: chore: replace exit-0 npm script stubs with the real check runner
- **PR #275**: sim: run the inductor-loss variant campaign on the fleet and record 45 cells
- **PR #270**: docs: roadmap as of 2026-11-13
- **Issue #283** (closed): sim: the corner-label -> PDK-section maps are copy-pasted byte-identical across six run_*.sh runners — finish #50 and move them into sim/env.sh
- **Issue #273** (closed): Remove package.json placeholder scripts: npm test/check:ci/check:all/lint exit 0 without verifying anything
- **Issue #56** (closed): sim: replace the ideal inductors with EM-extracted lossy models from sg13g2-vco (removes the blocker on #27, T1 item 5 match and stability rows)

### 2026-11-08

- **PR #263**: sim: wait for batch capacity in core-envelope runner; record passing fleet gate (#58)

### 2026-11-06

- **Issue #255** (closed): Simplify: 8 inline importlib loaders replaced a one-line sha256 helper (+34 net LOC)

### 2026-11-05

- **PR #254**: refactor(sim): share one file-SHA-256 helper across sim scripts
- **PR #252**: feat(sim): publish 200-sample full-DUT DC mismatch campaign from fleet
- **Issue #253** (closed): Dedupe the file-SHA-256 helper copied across nine sim scripts
- **Issue #90** (closed): sim: measure full-DUT DC mismatch spread with a seeded fleet campaign and controls

### 2026-11-01

- **PR #249**: feat(sim): add matched-DUT variant to the LNA PVT variant campaign
- **PR #247**: feat(design): add lp_noise matching network to the LNA (nominal-cell, not final)

