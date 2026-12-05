# Team B independent re-review (integration V5 / V3 worktree)

- Date: 2026-12-06
- Worktree: `sihankor-redesign-wave4-teamb-integration-v5-v3`
- Branch/HEAD reviewed: `law/redesign-wave4-teamb-integration-v5-v3` @ `0f9b705e` (`fix(sidecar): resolve v010 projection normalization and digests`)
- Role: independent writable review subagent. No commit, merge, push, production, step3B or automation was run. No subagents were spawned.

## Verdict

- Integration schema lint: **RED** (exit 1, one error family: sidecar inventory field coverage).
- B1 focused tests: **PASS** (11/11).
- Sidecar focused tests: **PASS** (15/15).
- Digest recomputation: **PASS** (manifest 80/80 members, candidate manifest digest, B1 SHA256SUMS 32/32, sidecar semantic/source-binding vectors).

## Readings

### 1. Integration schema lint

Command: `python3 integration/integration_schema_lint.py .`

Exit: `1`

Counts:
`json_files_seen=123, schema_files_seen=102, object_schema_files=80, manifest_members=80, b1_record_schemas=11, b1_nested_schemas=4, sidecar_inventory_fields=62, duplicate_json_keys=0, target_package_export_violations=0`

Errors (1):
`sidecar inventory missing required fields: after_sentinel, ancestor_ordered_tuple, artifact_hashes, before_sentinel, command, counts, cwd, dependency_heads, executor, exit_code, expected, findings, finished_at, head_after, head_before, independent_zero_write, local_absolute_path, measured_deltas, mount_chain, observed, outcomes, pid, production_sentinel_unchanged, provider_internal_fields, raw_bytes, repo_sentinel_unchanged, reviewer, secret, session_id, snapshot_mount_id_set, started_at, temp_dir, tuple_fields, wall_clock_noise, worktree_status, write_deltas, write_probe`

All other lint families are clean in this run: no B1 errors, no `additionalProperties`/`unevaluatedProperties` errors, no duplicate JSON keys, no target-package export violations.

Evidence: `integration/teamb-review-integration-lint.{stdout,stderr,exit}.txt`

### 2. B1 focused tests

Command: `python3 -m unittest discover -s b1/tests -v`

Exit: `0`; `Ran 11 tests ... OK`

Covers `test_nested_open_object_count_is_zero`, `test_nested_payloads_are_closed_and_exact`, `test_record_schemas_are_closed_and_exact`, `test_sentinel_maps_replace_pattern_properties`, `test_summary_identity_and_exact_record_id_set`, etc.

Independent spot check: 4 nested B1 schemas contain 19 object nodes; all have `additionalProperties: false` and `unevaluatedProperties: false`.

Evidence: `integration/teamb-review-b1-focused.{stdout,stderr,exit}.txt`

### 3. Sidecar focused tests

Command: `python3 -m unittest discover -s sidecar -p 'test_sidecar_projection_inventory_v010.py' -v`

Exit: `0`; `Ran 15 tests ... OK`

Covers the 99-field accounting (`62` gate fields + `37` non-gate support fields, disjoint), projection-object closure, boolean normalization, semantic/source-binding digest recompute against known vectors, and cross-clone digest stability.

Evidence: `integration/teamb-review-sidecar-focused.{stdout,stderr,exit}.txt`

### 4. Digest recomputation

- Schema bundle manifest: 80/80 member `schema_byte_sha256` match the files on disk; 80 unique object types; 80 unique member IDs.
- `candidate_manifest_sha256` recorded `0d804bfcf719221ff5bf7e46a02a795fc47b01739ec099154d625c090114b31d` equals the canonical recomputation. Manifest status is `CANDIDATE_NOT_AUTHORITATIVE`.
- B1 `SHA256SUMS`: 32/32 entries `OK`.
- Sidecar semantic and source-binding digests: recomputed to known vectors by the focused test (PASS), including volatile-field exclusion and cross-clone stability.

Evidence: `integration/teamb-review-digest-check.txt`

## Root cause of the RED

`SIDECAR_REQUIRED_FIELDS` in `integration/integration_schema_lint.py` contains 99 field names, but `lint_sidecar()` checks them only against `inventory["fields"]` (62 entries). The remaining 37 required names are exactly the inventory's `non_gate_support_fields` (37 entries); the union is exactly the 99 required fields. The sidecar focused test asserts that the 62/37 split is intentional and that the two sets are disjoint (`test_inventory_accounts_for_every_required_field`).

So the inventory covers the full required field universe, but the integration lint does not account for the `non_gate_support_fields` array. Recommended resolution (not applied by this review): make the lint check `fields` union `non_gate_support_fields`, or change the inventory contract and the sidecar test together so all 99 live in `fields`.

## Notes

- The worktree also carries unrelated uncommitted changes (5 tracked files: `py/governance_auth/provider.py`, `tools/decision_claim_golden_decode.py`, and 3 runtime tests). They do not touch the v009 schema evidence surface and were not modified by this review.
- This review only wrote evidence text files; no tracked file was changed.
