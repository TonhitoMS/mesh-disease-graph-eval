# Evaluating mesh-guideline v9 projected-relation experiments

Version 0.3 of the evaluator extends the existing v8 adapter to the v9 relation-policy pipeline. The ordinary evaluation metrics are unchanged: graph size/connectivity, PubMed or held-out-guideline coverage, disease specificity, null models, robustness, connector analysis, and coverage-vs-size all continue to operate on the selected graph stage.

The v9-specific change is methodological auditing. Some v9 navigation edges are Descriptor-to-Descriptor projections derived from SCR or Qualifier RDF paths rather than direct MeSH Descriptor assertions. The evaluator therefore separates direct RDF integrity from projection-evidence integrity.

## Validate the current broader-only grid

From the evaluator checkout, source the shared setup script and evaluate the broader-only connected graphs with explicit inputs. Choose an unused output directory.

```bash
source ../gala-workspace/setup-mesh-env.sh
mesh-eval evaluate \
  --current-results-root "$(cd ../mesh-guideline-kg && pwd -P)/results/linking_v10_broader_only" \
  --catalog "$MESH_CATALOG" \
  --current-graph-stage connected \
  --store "$MESH_STORE" \
  --strict-integrity \
  --output evaluation_results/broader_only_integrity_strict
```

## Historical v9 all-relations comparison

```bash
mesh-eval evaluate \
  --current-results-root /home/antonio.moscoso/TESE/mesh-guideline-kg/results/linking_v9_all_relations \
  --catalog /home/antonio.moscoso/TESE/mesh-guideline-kg/data/descriptor_catalog_enriched.jsonl \
  --output evaluation_results/linking_v9_all_relations
```

Add PubMed or held-out guideline references exactly as for v8.

## New v9 tables

- `v9_relation_policy.csv`: requested relation policy, resolved/actual PPR engine, projection degree guard, direct/SCR/Qualifier relation families, and connector policy.
- `v9_projection_usage.csv`: actual 05_ppr edge counts by relation and relation family, with `derived` and `in_original_rdf` flags.
- `v9_relation_family_summary.csv`: edge composition aggregated into Descriptor associations, Descriptor hierarchy, tree-derived hierarchy, SCR projections, Qualifier projections, and other categories.
- `v9_projection_hubs.csv`: intermediate SCR/Qualifier resources skipped by projection/hub guards.
- `v9_projection_evidence.csv`: counts of raw RDF triples supporting each projected/direct PPR edge family. With `--store`, these source triples are verified against Oxigraph.

`current_relation_usage.csv` remains the relation inventory of the evaluator's primary graph (normally `07_connected`). It now also includes relation family and, when retained by the graph format, `derived` / `in_original_rdf` fields.

## Projection-aware RDF integrity

With an Oxigraph store:

```bash
mesh-eval evaluate \
  --current-results-root /home/antonio.moscoso/TESE/mesh-guideline-kg/results/linking_v9_all_relations \
  --catalog /home/antonio.moscoso/TESE/mesh-guideline-kg/data/descriptor_catalog_enriched.jsonl \
  --store /home/antonio.moscoso/TESE/mesh-guideline-kg/data/oxigraph_mesh_2026 \
  --output evaluation_results/linking_v9_all_relations_integrity
```

Direct original RDF graph edges are checked as direct triples. Edges whose predicate is a `urn:mesh-guideline-kg:derived:*` projection are not incorrectly searched as if they were original MeSH assertions. Instead, the evaluator reads `05_ppr/relation_evidence.json` and checks every supporting source triple.

Use `--strict-integrity` to fail when an original edge is invalid/uncheckable or when checked projection evidence contains invalid/uncheckable source triples.

## Recommended relation ablation

Keep the seed method, K, PPR damping/restart, hop count, Top-K, and external reference fixed while comparing relation families, for example:

1. hierarchy + `seeAlso`
2. hierarchy + `seeAlso,pharmacologicalAction`
3. previous relations + `preferredMappedTo,mappedTo,indexerConsiderAlso`
4. previous relations + `allowableQualifier,broaderQualifier`

Use `v9_relation_family_summary.csv` together with coverage and graph-size outputs to quantify whether additional relation families improve independent coverage per added Descriptor rather than merely increasing graph size.
