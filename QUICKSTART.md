# Quick start — current MeSH guideline-graph evaluator (v0.6)

This quick start is for the **current v8/v9 guideline-seeded pipeline** with stages:

```text
04_seeds → 05_ppr → 06_semantic → 07_connected → 08_enriched
```

For this pipeline, use **`--current-results-root`**. `--results-root` is only for the older legacy extractor.

## 1. Activate/install the evaluator

Recommended separate environment:

```bash
conda activate mesub_eval
cd /path/to/mesh_disease_graph_eval_v9_aware_v0.6
python -m pip install -e '.[oxigraph]'
```

Check the editable install:

```bash
python -c "import mesh_eval; print(mesh_eval.__file__)"
python -m pip show mesh-disease-graph-eval
mesh-eval --help
```

If you move or rename the evaluator directory, rerun the editable installation from the new path.

## 2. Define project paths

Run this from the evaluator checkout after activating the evaluator environment.

```bash
source ../gala-workspace/setup-mesh-env.sh
export MESH_GUIDELINE_REPO="$(cd ../mesh-guideline-kg && pwd -P)"
export MESH_RESULTS="$MESH_GUIDELINE_REPO/results/linking_v10_broader_only"
# For the historical v9 all-relations comparison:
# export MESH_RESULTS="$MESH_GUIDELINE_REPO/results/linking_v9_all_relations"
```

Select the grid you want to evaluate. Use a fresh output directory for each new report.

## 3. First intrinsic evaluation

Evaluate the final Descriptor candidate graph (`07_connected`):

```bash
mesh-eval evaluate \
  --current-results-root "$MESH_RESULTS" \
  --catalog "$MESH_CATALOG" \
  --current-graph-stage connected \
  --output evaluation_results/intrinsic_connected
```

For PPR alone:

```bash
mesh-eval evaluate \
  --current-results-root "$MESH_RESULTS" \
  --catalog "$MESH_CATALOG" \
  --current-graph-stage ppr \
  --output evaluation_results/intrinsic_ppr
```

## 4. Check RDF and v9 projection evidence

```bash
mesh-eval evaluate \
  --current-results-root "$MESH_RESULTS" \
  --catalog "$MESH_CATALOG" \
  --current-graph-stage connected \
  --store "$MESH_STORE" \
  --strict-integrity \
  --output evaluation_results/broader_only_integrity_strict
```

Direct RDF edges are checked as original triples. Derived SCR/Qualifier projection edges are checked through their recorded source-triple evidence rather than being treated as original MeSH assertions.

## 5. Analyze the complete MeSH RDF store

Default one-pass inventory of **all predicates and all `rdf:type` values**:

```bash
mesh-eval mesh-store-stats \
  --store "$MESH_STORE" \
  --output evaluation_results/mesh_store_stats_2026
```

Full typed relation analysis:

```bash
mesh-eval mesh-store-stats \
  --store "$MESH_STORE" \
  --analysis-mode full \
  --progress-every 500000 \
  --output evaluation_results/mesh_store_stats_2026_full
```

Full mode adds a second complete scan for every:

```text
predicate × subject type × object type
```

The analysis is not limited to the predefined project relation list.

## 6. Summarize the actual PPR navigation graph

```bash
mesh-eval mesh-store-stats \
  --store "$MESH_STORE" \
  --current-results-root "$MESH_RESULTS" \
  --navigation-stage ppr \
  --output evaluation_results/navigation_v9
```

This reports direct Descriptor relations, hierarchy edges, SCR projections, Qualifier projections, relation policy, and skipped projection hubs.

## 7. PubMed reference evaluation

Fetch independent PubMed MeSH evidence:

```bash
mesh-eval pubmed-fetch \
  --count 300 \
  --pool-size 3000 \
  --email YOUR_REAL_EMAIL \
  --output data/pubmed_reference
```

Evaluate:

```bash
mesh-eval evaluate \
  --current-results-root "$MESH_RESULTS" \
  --catalog "$MESH_CATALOG" \
  --current-graph-stage connected \
  --pubmed data/pubmed_reference/article_mesh.csv \
  --null-method category \
  --null-replicates 500 \
  --output evaluation_results/pubmed
```

## 8. Held-out guideline evaluation

Never use the same guideline that generated seeds/semantic queries as the test reference.

Use stable source IDs and the current source map:

```bash
mesh-eval evaluate \
  --current-results-root "$MESH_RESULTS" \
  --catalog "$MESH_CATALOG" \
  --current-graph-stage connected \
  --current-source-map evaluation_source_map.csv \
  --guidelines data/heldout_guideline_gold.csv \
  --require-source-ids \
  --output evaluation_results/heldout_guidelines
```

## 9. Common mistake

This is **wrong for the current pipeline**:

```bash
mesh-eval evaluate --results-root /home/antonio.moscoso/TESE/mesh-guideline-kg/results ...
```

because `--results-root` invokes legacy discovery for the old `ppr/semantic/hybrid` layout.

Use:

```bash
--current-results-root "$MESH_RESULTS"
```

instead.

## 10. Useful verification commands

```bash
which python
which pip
which mesh-eval
python -c "import mesh_eval; print(mesh_eval.__file__)"
python -m pip show mesh-disease-graph-eval
```

For the current project, the recommended primary evaluation target is **`07_connected`**; `08_enriched` is post-selection Concept/Term enrichment.

## 11. v0.6 corrected overview semantics

After an intrinsic current-layout run, inspect:

```bash
column -s, -t evaluation_results/intrinsic_connected/evaluation_status.csv | less -S
```

Without `--store`, this is expected:

```text
projection_evidence_checked             0
projection_invalid_evidence_edges       <blank>
projection_uncheckable_evidence_edges   <blank>
projection_not_checked_evidence_edges   N
```

A blank checked-result field means **not evaluated**, not zero failures.

For current `07_connected` runs, `connector_count` is derived from stage membership. The audit table:

```text
current_stage_coverage.csv
```

contains the corresponding `connector_or_other` count.

To audit `--hierarchy both`, inspect:

```text
hierarchy_edge_overlap.csv
```

To determine whether the projection-hub detail log is capped, inspect:

```text
v9_projection_hub_summary.csv
```
