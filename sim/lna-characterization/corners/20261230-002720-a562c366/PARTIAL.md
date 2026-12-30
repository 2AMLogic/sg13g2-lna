# Campaign 20261230-002720-a562c366: INCOMPLETE (issue #740), not a record

No file under `records/` exists for this campaign. The fleet's shared vCPU budget was full
(`batch_no_capacity`) and the builder session reached its deadline.

Finished (8 of 12 stage-1 requests, `*.report.json.gz` here): `base243_sp_band`, `base_op`,
`base_sp_band`, `base_sp_stab`, `base_noise`, `replay_sp_stab`, `sweep_retune`, `sweep_series`.

Not run: `replay_op`, `replay_sp_band`, `replay_noise`, `sweep_damp`, and all of stage 2.
No option has been selected and the replay has not been compared with the earlier record.

Resume (submits only the missing requests):

    sim/lna-characterization/run_lna_drawn_match.sh --resume 20261230-002720-a562c366

The reports were gathered by copying each member's `report.json`; `--batch-set` did not finish.
