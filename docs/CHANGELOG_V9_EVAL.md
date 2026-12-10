# Evaluator v0.3 — v9 relation-policy support

- Reads v9 PPR engine and projection configuration from pipeline/PPR metadata.
- Preserves `derived` and `in_original_rdf` edge flags when loading CSV graphs.
- Adds relation-family classification for final and PPR-stage graphs.
- Adds `v9_relation_policy.csv`.
- Adds `v9_projection_usage.csv`.
- Adds `v9_relation_family_summary.csv`.
- Adds `v9_projection_hubs.csv`.
- Adds `v9_projection_evidence.csv`.
- Direct RDF integrity checks now skip explicitly derived `urn:mesh-guideline-kg:derived:*` edges rather than falsely treating them as missing MeSH assertions.
- With `--store`, raw triples in `05_ppr/relation_evidence.json` are validated against Oxigraph.
- `--strict-integrity` now includes projection-evidence failures.
- Existing v8 evaluation behavior remains supported.
## v0.4 store-statistics update

- `mesh-store-stats` now performs a complete one-pass streaming inventory by default.
- All predicates and all `rdf:type` values are analyzed; the predefined project relation list is only a convenience subset.
- Added `--analysis-mode full` / `--include-typed-relations` for the expensive second pass that counts every predicate by RDF subject/object type.
- Added progress reporting with `--progress-every`.
- Added complete term-kind, graph-name, literal-language, and literal-datatype inventories.
- The full typed-relation analysis is deliberately opt-in so normal diagnostics do not appear frozen while an expensive global join is running.


## v0.5.0 store inventory

- Default `mesh-store-stats` now performs a complete one-pass streaming inventory over all RDF quads.
- The complete inventory is not limited to the project's predefined MeSH relation list.
- Added `--analysis-mode fast|full`; `full` performs a second complete pass for all predicate × subject-type × object-type combinations.
- Added `--include-typed-relations` as an alias for full mode.
- Added `--progress-every` so long-running store scans visibly report progress.
- Added complete RDF term-kind, graph-name, literal-language, and literal-datatype inventories.
- Added explicit IRI/blank-node/literal counts to `summary.json`.
- The expensive typed relation analysis is now opt-in rather than silently blocking the normal diagnostic.
