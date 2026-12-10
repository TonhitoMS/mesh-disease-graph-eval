# Evaluating the current mesh-guideline v8 implementation

This adapter evaluates the current PE/MI experiment grid produced by the v8 `mesh-guideline` pipeline. It does **not** expect the older `results/<experiment>/<disease>/{ppr,semantic,hybrid}/graph.graphml` layout.

## Primary graph

The default `--current-graph-stage connected` evaluates `07_connected`, the final Descriptor candidate graph after PPR, semantic retrieval, and path connection. This is the recommended primary graph for candidate-subgraph quality. `08_enriched` adds Concepts and Terms after navigation and is therefore not the primary Descriptor retrieval graph.

Use `--current-graph-stage ppr` to evaluate the PPR-only graph. `enriched` is also accepted when a graph is available there; descriptor reference metrics still operate on D... nodes.

## Direct evaluation of a completed v8 grid

```bash
mesh-eval evaluate \
  --current-results-root /home/antonio.moscoso/TESE/mesh-guideline-kg/results/linking_v8 \
  --catalog /home/antonio.moscoso/TESE/mesh-guideline-kg/data/descriptor_catalog_enriched.jsonl \
  --output evaluation_results/current_v8
```

This works without PubMed and produces intrinsic graph metrics plus the current configuration, relation, stage, and provenance tables.

## Add independent PubMed evidence

```bash
mesh-eval pubmed-fetch \
  --diseases pulmonary_embolism myocardial_infarction \
  --count 300 \
  --pool-size 3000 \
  --email YOUR_REAL_EMAIL \
  --output data/pubmed_reference

mesh-eval evaluate \
  --current-results-root /home/antonio.moscoso/TESE/mesh-guideline-kg/results/linking_v8 \
  --catalog /home/antonio.moscoso/TESE/mesh-guideline-kg/data/descriptor_catalog_enriched.jsonl \
  --pubmed data/pubmed_reference/article_mesh.csv \
  --null-method category \
  --null-replicates 500 \
  --output evaluation_results/current_v8_pubmed
```

## Independent clinical guideline evaluation

Do not use the same PE/MI guideline that produced the seeds as test gold. Create a reviewed reference CSV with stable source IDs, for example:

```csv
disease,mesh_id,category,weight,source_id,role,used_for_extraction,notes
pulmonary_embolism,D011655,disease_definition,1,guideline:PE_holdout_v1,test,0,
myocardial_infarction,D009203,disease_definition,1,guideline:MI_holdout_v1,test,0,
```

For strict source independence of current v8 runs, use an explicit source map:

```csv
variant,source_id
pe_textrank_k25,guideline:PE_training_v1
pe_textrank_k50,guideline:PE_training_v1
mi_textrank_k25,guideline:MI_training_v1
```

Then:

```bash
mesh-eval evaluate \
  --current-results-root /home/antonio.moscoso/TESE/mesh-guideline-kg/results/linking_v8 \
  --current-source-map evaluation_source_map.csv \
  --catalog /home/antonio.moscoso/TESE/mesh-guideline-kg/data/descriptor_catalog_enriched.jsonl \
  --guidelines data/heldout_guideline_gold.csv \
  --require-source-ids \
  --output evaluation_results/current_v8_guideline
```

Without `--current-source-map`, the adapter infers source IDs from the local absolute paths in `01_ingest/passages.json`. These are useful diagnostics but are **not publication-stable IDs**; strict guideline evaluation refuses them.

## What is evaluated specifically for v8?

The evaluator records:

- ranking method: frequency / TextRank / PositionRank / EmbedRank++/BioLORD / all;
- K and selected seed count;
- exact-link method counts (preferred label vs synonym) and semantic fallback counts;
- hierarchy and association predicates configured for PPR;
- PPR damping/restart convention, mode, hops and node budget;
- semantic retrieval mode, query type and model;
- connection method, max hops and visited-state limit;
- final graph relation distribution;
- seed, PPR, semantic, connected and connector/other Descriptor sets;
- PubMed and held-out guideline coverage for each stage;
- disease specificity using the PE-vs-MI PubMed cohorts;
- size-matched category/degree null diagnostics;
- variant agreement across the 34 runs;
- connector counts and topology diagnostics;
- optional RDF triple integrity against the existing Oxigraph store.

The key current-specific files are:

```text
current_experiments.csv
current_stage_coverage.csv
current_relation_usage.csv
current_discovery_audit.csv
```

## Recommended research comparisons

The 34-run v8 grid can be compared along three axes without changing the external reference:

1. **Seed ranking:** frequency vs TextRank vs PositionRank vs EmbedRank++ vs all.
2. **Seed budget:** K = 10, 25, 50, 100.
3. **MeSH navigation:** e.g. `both + seeAlso` vs `both + seeAlso,pharmacologicalAction`.

Keep PPR damping, hop budget, PPR Top-K, semantic model/query, connector limits, and external reference fixed when studying seed selection. Conversely, when studying navigation relations, keep seed method and K fixed.

`Z,V` seed filtering, mandatory disease anchoring, Top-K, relation selection and PPR damping are recorded as experimental design choices, not clinical ground truth or literature-derived correctness rules.
