# MeSH Disease-Graph Evaluation Framework

Standalone evaluation framework for the **current guideline-seeded MeSH candidate-subgraph pipeline** used for pulmonary embolism (PE; `D011655`) and myocardial infarction (MI; `D009203`).

The evaluator is designed for the current staged extraction layout:

```text
01_ingest/
02_ner/
03_link/
04_seeds/
05_ppr/
06_semantic/
07_connected/
08_enriched/
```

It evaluates existing outputs; it does **not** rerun NER, MeSH linking, PPR, BioLORD, or graph extraction.

The framework also retains compatibility with the older `mesh_hybrid_experiment` layout, but that is now a **legacy path**. For the current implementation, use `--current-results-root`, not `--results-root`.

> A graph being large, connected, RDF-valid, or close to the seeds does not by itself establish clinical correctness. The evaluator combines structural diagnostics, independent biomedical references, relation provenance, controls, and optional expert review.

---

## 1. Current evaluation model

The current extraction pipeline is Descriptor-centered during graph construction:

```text
guideline text
    ↓
MeSH Descriptor seeds
    ↓
PPR expansion
    ↓
BioLORD semantic retrieval
    ↓
Descriptor connection
    ↓
Concept/Term enrichment
```

For most candidate-graph evaluation, the primary graph is:

```text
07_connected/
```

because it is the final **Descriptor candidate graph** before Concept/Term enrichment.

The evaluator can also inspect:

| `--current-graph-stage` | Extraction stage | Intended use |
|---|---|---|
| `ppr` | `05_ppr` | Evaluate PPR navigation alone |
| `connected` | `07_connected` | **Primary candidate-graph evaluation** |
| `enriched` | `08_enriched` | Evaluate post-selection Concept/Term enrichment |

---

## 2. What is evaluated?

The framework supports:

- intrinsic graph statistics and connectivity;
- current-stage coverage and provenance;
- PubMed MeSH concept coverage;
- disease specificity using independent PubMed cohorts;
- held-out clinical guideline concept coverage;
- coverage versus graph size;
- null/random controls;
- connector/path diagnostics;
- exact RDF integrity checks against the Oxigraph MeSH store;
- v9 relation-family and projection diagnostics;
- projected-edge evidence validation;
- relation-policy and high-degree projection-hub reporting;
- parameter/variant robustness;
- held-out seed recovery;
- blinded expert node-relevance and path-coherence annotation.

No LLM is required by the evaluator.

---

## 3. Installation

A separate Conda environment is recommended so the evaluator does not change the extraction environment's PyTorch / Transformers / BioLORD dependencies.

```bash
conda create -n mesub_eval python=3.11
conda activate mesub_eval
```

From the evaluator repository:

```bash
cd /path/to/mesh_disease_graph_eval_v9_aware_v0.6
python -m pip install -e '.[oxigraph]'
```

The Oxigraph extra is required for:

- `mesh-store-stats`;
- RDF edge integrity validation;
- v9 projection-evidence validation against the source RDF store.

Verify the installation:

```bash
which python
which mesh-eval
python -c "import mesh_eval; print(mesh_eval.__file__)"
python -m pip show mesh-disease-graph-eval
mesh-eval --help
```

### Important note about editable installs

The package is installed with `pip install -e ...`, so the environment points to the repository directory. If you **move or rename the repository directory**, reinstall from the new location:

```bash
python -m pip uninstall -y mesh-disease-graph-eval
cd /new/path/to/mesh_disease_graph_eval_v9_aware_v0.6
python -m pip install -e '.[oxigraph]'
```

Otherwise the `mesh-eval` executable may exist while Python raises:

```text
ModuleNotFoundError: No module named 'mesh_eval'
```

---

## 4. Recommended paths for the current project

From the evaluator checkout, source the workspace script in Bash after activating the evaluator environment. Pass the store and catalog explicitly when recording runs.

```bash
source ../gala-workspace/setup-mesh-env.sh
export MESH_GUIDELINE_REPO="$(cd ../mesh-guideline-kg && pwd -P)"
```

Set the result root to the experiment grid you actually want to evaluate, for example:

```bash
export MESH_RESULTS="$MESH_GUIDELINE_REPO/results/linking_v10_broader_only"
# For the historical v9 all-relations comparison:
# export MESH_RESULTS="$MESH_GUIDELINE_REPO/results/linking_v9_all_relations"
```

Prefer the **specific experiment-grid directory** rather than the top-level `results/` directory.

---

## 5. First evaluation of the current v8/v9 pipeline

For the primary Descriptor candidate graph:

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

For the enriched graph:

```bash
mesh-eval evaluate \
  --current-results-root "$MESH_RESULTS" \
  --catalog "$MESH_CATALOG" \
  --current-graph-stage enriched \
  --output evaluation_results/intrinsic_enriched
```

### Do not use `--results-root` for the current pipeline

This command is **legacy**:

```bash
mesh-eval evaluate --results-root ...
```

It expects the older layout containing variants such as:

```text
pulmonary_embolism/ppr/graph.graphml
pulmonary_embolism/semantic/graph.graphml
pulmonary_embolism/hybrid/graph.graphml
```

For the staged v8/v9 pipeline, always use:

```bash
--current-results-root
```

---

## 6. v9 relation-aware evaluation

The v9 extraction supports a Descriptor-centered navigation policy with both original RDF relations and derived Descriptor projections.

### Direct Descriptor relations

Examples:

```text
seeAlso
pharmacologicalAction
```

These can correspond directly to original RDF Descriptor-to-Descriptor statements.

### SCR-derived projections

Examples:

```text
mappedTo_projected
preferredMappedTo_projected
indexerConsiderAlso_projected
```

These are **derived Descriptor-to-Descriptor navigation edges** supported by source RDF statements involving Supplemental Concept Records (SCRs).

### Qualifier-derived projections

Examples:

```text
allowableQualifier_projected
broaderQualifier_projected
```

These are also derived navigation edges, not original MeSH RDF triples.

### Hierarchy

Hierarchy remains separate from associations. Depending on the extraction configuration, the PPR graph may include Descriptor hierarchy and/or Tree Number-derived hierarchy edges.

### v9-aware output tables

For current v9 runs, the evaluator can produce tables such as:

```text
current_relation_usage.csv
v9_relation_policy.csv
v9_projection_usage.csv
v9_projection_evidence.csv
v9_projection_hubs.csv
v9_relation_family_summary.csv
```

Relation families include:

```text
descriptor_association
descriptor_hierarchy
tree_hierarchy_projection
scr_projection
qualifier_projection
other_derived
other_original_rdf
other_or_unknown
```

Projected relations are **not** treated as if they were original RDF triples.

---

## 7. RDF and projection-evidence integrity

Install with Oxigraph support:

```bash
python -m pip install -e '.[oxigraph]'
```

Then evaluate against the existing MeSH store:

```bash
mesh-eval evaluate \
  --current-results-root "$MESH_RESULTS" \
  --catalog "$MESH_CATALOG" \
  --current-graph-stage connected \
  --store "$MESH_STORE" \
  --output evaluation_results/integrity
```

For strict checking:

```bash
mesh-eval evaluate \
  --current-results-root "$MESH_RESULTS" \
  --catalog "$MESH_CATALOG" \
  --current-graph-stage connected \
  --store "$MESH_STORE" \
  --strict-integrity \
  --output evaluation_results/broader_only_integrity_strict
```

The integrity logic distinguishes:

1. original RDF edges, which can be checked directly as subject-predicate-object assertions;
2. derived v9 projection edges, which must be validated through their `relation_evidence.json` source triples.

This prevents a derived edge such as:

```text
D1 --mappedTo_projected--> D2
```

from being incorrectly interpreted as a literal MeSH RDF assertion.

---

## 8. Complete MeSH 2026 RDF-store analysis

The evaluator includes a read-only Oxigraph diagnostic:

```bash
mesh-eval mesh-store-stats \
  --store "$MESH_STORE" \
  --output evaluation_results/mesh_store_stats_2026
```

### Default / fast mode

The default mode performs one complete streaming pass over the RDF store and reports progress while scanning.

It analyzes **all predicates and all `rdf:type` values**, not only a predefined project relation list.

Typical progress output:

```text
[1/2] Scanning every RDF quad: predicates, rdf:type, nodes, literals, graphs...
[inventory] processed 1,000,000 quads
[inventory] processed 2,000,000 quads
...
```

Outputs include:

```text
summary.json
node_types.csv
predicates.csv
mesh_predicates.csv
important_entity_types.csv
selected_mesh_relations.csv
relation_inventory.csv
term_kinds.csv
graphs.csv
literal_languages.csv
literal_datatypes.csv
typed_relation_counts.csv
```

Important distinction:

- `predicates.csv`, `mesh_predicates.csv`, `node_types.csv`, and `relation_inventory.csv` are **complete inventories**;
- `selected_mesh_relations.csv` is only a convenience subset for project-relevant relations.

### Full typed-relation analysis

To additionally calculate every:

```text
predicate × subject rdf:type × object rdf:type
```

run:

```bash
mesh-eval mesh-store-stats \
  --store "$MESH_STORE" \
  --analysis-mode full \
  --progress-every 500000 \
  --output evaluation_results/mesh_store_stats_2026_full
```

Equivalent alias:

```bash
--include-typed-relations
```

Full mode performs a second complete store scan, so it is intentionally slower.

### RDF size is not navigation-graph size

Keep these quantities separate in the thesis:

```text
raw RDF quads/triples
        ≠
RDF resource/entity count
        ≠
Descriptor navigation edges
        ≠
derived SCR/Qualifier projection edges
```

---

## 9. Navigation-specific statistics

The MeSH-store diagnostic can also summarize what the current extractor actually navigated:

```bash
mesh-eval mesh-store-stats \
  --store "$MESH_STORE" \
  --current-results-root "$MESH_RESULTS" \
  --navigation-stage ppr \
  --output evaluation_results/navigation_v9
```

This can produce:

```text
navigation_summary.json
navigation_graph_summary.csv
navigation_relation_usage.csv
navigation_relation_families.csv
navigation_relation_policy.csv
navigation_projection_hubs.csv
navigation_discovery_audit.csv
```

This is useful for relation-family ablations because it quantifies how adding direct, SCR-projected, or Qualifier-projected relations changes the actual Descriptor navigation graph.

---

## 10. PubMed MeSH reference evaluation

PubMed MeSH indexing provides an external disease-concept reference independent of the guideline extraction pipeline, provided the same PubMed records were not used as extraction inputs.

Fetch a reference cohort:

```bash
mesh-eval pubmed-fetch \
  --count 300 \
  --pool-size 3000 \
  --email YOUR_REAL_EMAIL \
  --output data/pubmed_reference
```

Then evaluate:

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

The evaluator can report reference coverage, seed-excluded coverage, disease specificity, size-normalized comparisons, and null/control statistics.

---

## 11. Held-out guideline evaluation and leakage control

Do **not** evaluate a guideline-conditioned graph against concepts extracted from the same guideline used to construct that graph.

For current v8/v9 results, use independent held-out sources and stable source identifiers. The evaluator supports current-result source mapping through:

```bash
--current-source-map evaluation_source_map.csv
```

and strict source-ID requirements through:

```bash
--require-source-ids
```

Example evaluation:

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

Machine-local guideline file paths are useful diagnostics but should not be treated as stable source identities in a thesis evaluation.

---

## 12. Relation-family ablation strategy

For v9, a useful controlled comparison is:

```text
R1: hierarchy + seeAlso
R2: R1 + pharmacologicalAction
R3: R2 + SCR projections
R4: R3 + Qualifier projections
```

Within this comparison, keep constant:

- disease;
- seed method;
- seed K;
- PPR restart/damping;
- PPR hops / Top-K;
- BioLORD model and query strategy;
- connector limits;
- evaluation references and controls.

Then compare relation-family gains against added graph size, connectivity, reference coverage, and disease specificity.

---

## 13. Expert annotation

### Node relevance

Generate a blinded concept-rating sheet:

```bash
mesh-eval annotation-template \
  --manifest graph_manifest.csv \
  --per-origin 20 \
  --output data/concepts_to_rate.csv
```

After human ratings are completed:

```bash
mesh-eval score-annotations \
  --input data/completed_ratings.csv \
  --provenance data/concepts_to_rate_provenance.csv \
  --output evaluation_results/human_review
```

### Path coherence

Generate a path-review sheet:

```bash
mesh-eval path-template \
  --manifest graph_manifest.csv \
  --per-graph 30 \
  --output data/paths_to_rate.csv
```

Clinical significance of a path is an expert judgment; RDF validity alone does not establish clinical usefulness.

---

## 14. Legacy extractor compatibility

The evaluator still supports the older layout from `mesh_hybrid_experiment`.

For that layout only:

```bash
mesh-eval evaluate \
  --results-root /path/to/mesh_hybrid_experiment/results \
  --catalog /path/to/mesh_hybrid_experiment/data/descriptor_catalog.jsonl \
  --output evaluation_results/legacy_intrinsic
```

You can also use an explicit legacy `graph_manifest.csv` where needed.

Do not use this legacy command for the current `04_seeds → 08_enriched` implementation.

---

## 15. Troubleshooting

### `ValueError: No matching graphs under ...`

If you are evaluating the current staged pipeline and used:

```bash
--results-root
```

switch to:

```bash
--current-results-root
```

and point it to the relevant experiment-grid directory.

### `ModuleNotFoundError: No module named 'mesh_eval'`

This commonly happens after moving or renaming an editable-install repository. Reinstall from its current location:

```bash
conda activate mesub_eval
python -m pip uninstall -y mesh-disease-graph-eval
cd /current/path/to/mesh_disease_graph_eval_v9_aware_v0.6
python -m pip install -e '.[oxigraph]'
```

Then verify:

```bash
python -c "import mesh_eval; print(mesh_eval.__file__)"
mesh-eval --help
```

### `mesh-store-stats` appears frozen

Current v0.6 code prints streaming progress. If no progress appears, verify that the installed editable package points to the current source tree:

```bash
python -c "import mesh_eval; print(mesh_eval.__file__)"
python -m pip show mesh-disease-graph-eval
```

Full typed-relation analysis is deliberately slower because it scans the complete store a second time.

---

## 16. Recommended evaluation sequence for the thesis

A practical order is:

1. **Raw MeSH 2026 inventory** with `mesh-store-stats`.
2. **PPR navigation statistics** for each relation configuration.
3. **Intrinsic connected-graph evaluation** on `07_connected`.
4. **RDF/projection-evidence integrity** using the Oxigraph store.
5. **Independent PubMed coverage and disease specificity**.
6. **Coverage versus graph size and null controls**.
7. **Relation-family ablations**.
8. **Independent held-out guideline coverage**, with source-level leakage control.
9. **Expert node/path review** where feasible.
10. Later, compare the same external references against the GNN-pruned graph to measure information retention.

The main scientific question is not simply whether adding relations creates a larger graph, but whether it improves **independent disease-relevant coverage per added Descriptor** while preserving specificity and manageable connectivity.

---

## v0.6 reporting/correctness fixes

The first intrinsic current-layout evaluation exposed several reporting ambiguities. v0.6 fixes them in code:

- **Current connector attribution:** `connector_count` and `connector_fraction` are derived from stage membership (`07_connected - (04_seeds ∪ 05_ppr ∪ 06_semantic)`) rather than relying only on a legacy `is_connection_node` node attribute. `connector_count_source` states which method was used.
- **Zero vs not checked:** without `--store`, projection integrity columns such as `projection_invalid_evidence_edges` are blank, not zero. `projection_evidence_checked=0` and `projection_not_checked_evidence_edges` make the state explicit.
- **Direct RDF vs derived edges:** derived v9/tree navigation edges are skipped from direct triple validation and checked through source evidence instead.
- **PPR metadata:** `hops` and `ppr_topk` are recovered from `05_ppr/metadata.json` when absent from the wrapper manifest.
- **`all` baseline:** `k` is blank for `seed_method=all`; `selected_seed_count` records the actual number of seeds.
- **Empty optional tables:** CSVs preserve their real headers instead of containing only `value`.
- **Evaluation status:** `evaluation_status.csv` records whether PubMed, guideline, held-out-seed, RDF, and projection-evidence analyses were run/not run/not checked.
- **Hierarchy overlap:** `hierarchy_edge_overlap.csv` compares `broaderDescriptor` and `tree_parent` edge pairs to detect possible duplicate hierarchy weighting under `--hierarchy both`.
- **Hub-log completeness:** `v9_projection_hub_summary.csv` separates total skipped-hub events from the number of detailed hub rows retained, so a capped detail log cannot be mistaken for an exhaustive list.

For details see `docs/CODE_FIXES_V0.6.md`.
