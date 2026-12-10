# Evaluator v0.6.1 — projection hub detail recovery

## Why this patch exists

Evaluator v0.6.0 reported non-zero `skipped_hubs_total` while producing an empty
`v9_projection_hubs.csv` for the current v9 experiment grid.

This was an evaluator parser regression, not missing extraction data. The same
extraction results had previously yielded 1,000 retained hub-detail records per
experiment. v0.6.0 searched `expansion_log.json` and `relation_evidence.json` but
omitted the PPR `metadata.json` location used by the current v9 extraction runs.

## Fix

`mesh_eval.v9._hub_detail_list()` now:

- searches `05_ppr/metadata.json` first;
- also searches `expansion_log.json`, `relation_evidence.json`,
  `relation_policy.json`, and optional projection diagnostic sidecars;
- searches known hub-detail containers recursively, so nested diagnostics work;
- deduplicates identical records repeated in more than one sidecar.

The extraction results do not need to be rerun for this fix.

## Expected result

For the existing `linking_v8_more_relations` grid, rerunning evaluation should
restore the detailed hub rows that were visible in the earlier evaluation
(e.g. retained Qualifier resources with their Descriptor degree and the
`projection_max_degree=200` threshold), while preserving the authoritative
aggregate `skipped_hubs_total` from PPR metadata.

`skipped_hubs_total` is an event count. A retained detail list may be capped or
deduplicated, so `logged_hub_rows` should not be interpreted as necessarily
exhaustive unless the extractor explicitly says it is.
