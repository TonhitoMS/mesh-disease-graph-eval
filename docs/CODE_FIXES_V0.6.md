# v0.6 evaluator correctness fixes

This release fixes reporting issues identified in the first intrinsic v9 evaluation.

## Connector attribution

For current staged runs, connector nodes are now derived from stage membership:

```text
07_connected - (04_seeds ∪ 05_ppr ∪ 06_semantic)
```

This is reported with `connector_count_source=stage_difference`. Legacy layouts still use the node-level `is_connection_node` attribute.

## Integrity reporting

`overview.csv` now distinguishes `0` from `not checked`.

Without `--store`:

```text
projection_evidence_checked = 0
projection_valid_evidence_edges = <blank>
projection_invalid_evidence_edges = <blank>
projection_uncheckable_evidence_edges = <blank>
projection_not_checked_evidence_edges = N
```

With `--store`, the valid/invalid/uncheckable columns contain actual checked counts.

Original RDF edge integrity also exposes `rdf_integrity_checked`. Derived navigation edges are skipped from direct RDF validation and checked through v9 source-triple evidence instead.

## PPR reproducibility metadata

`current_experiments.csv` now reads `hops` and `topk` directly from `05_ppr/metadata.json` when the wrapper manifest does not contain them.

The `all` seed baseline no longer reports the wrapper default K. Its `k` field is blank, while `selected_seed_count` reports the actual number of selected seeds.

## Empty CSV schemas

Optional outputs no longer collapse to a one-column `value` file. They retain their table-specific headers when no rows are produced. `evaluation_status.csv` states which optional analyses were run, not run, or not checked.

## Hierarchy overlap audit

New `hierarchy_edge_overlap.csv` compares the actual Descriptor pairs represented by `broaderDescriptor` and `tree_parent`, with directed and undirected Jaccard overlap. This is intended to test whether `--hierarchy both` is duplicating equivalent hierarchy edges.

## Projection hub logging

New `v9_projection_hub_summary.csv` distinguishes:

- total skipped hub events from PPR metadata;
- number of detailed hub rows retained in the log;
- whether the detail log is complete;
- retained-log fraction.

The detailed `v9_projection_hubs.csv` should therefore no longer be mistaken for an exhaustive list when logging is capped.
