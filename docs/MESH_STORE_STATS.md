# MeSH 2026 store diagnostics

The evaluator now includes a read-only `mesh-store-stats` command for an existing PyOxigraph MeSH store. It does not rebuild or modify the store.

## Install the optional RDF dependency

```bash
pip install -e '.[oxigraph]'
```

Check it with:

```bash
python -c "import pyoxigraph; print('PyOxigraph OK')"
```

## Raw RDF statistics

The diagnostic has two modes. **Fast mode is the default** and performs one complete streaming pass over the store. It inventories **all predicates and all rdf:type values**, so the predefined project relation list is only a convenience view. It also reports RDF term kinds, named graphs, literal languages, and datatypes.

```bash
mesh-eval mesh-store-stats \
  --store /path/to/oxigraph_mesh_2026 \
  --output evaluation_results/mesh_store_stats
```

You will see progress such as:

```text
[1/2] Scanning every RDF quad: predicates, rdf:type, nodes, literals, graphs...
[inventory] processed 1,000,000 quads
[inventory] processed 2,000,000 quads
...
[1/2] complete: ... quads
```

For the **complete typed relation matrix**, run full mode explicitly:

```bash
mesh-eval mesh-store-stats \
  --store /path/to/oxigraph_mesh_2026 \
  --analysis-mode full \
  --output evaluation_results/mesh_store_stats_full
```

Full mode performs a second complete streaming pass and reports every predicate grouped by explicit RDF subject/object types. This is intentionally opt-in because it is approximately a second full-store scan. Progress is printed during that scan as well.

The alias below is equivalent:

```bash
mesh-eval mesh-store-stats \
  --store /path/to/oxigraph_mesh_2026 \
  --include-typed-relations \
  --output evaluation_results/mesh_store_stats_full
```

You can change progress frequency, for example:

```bash
--progress-every 500000
```

or disable progress messages with:

```bash
--progress-every 0
```

The command writes: 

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

`predicates.csv`, `mesh_predicates.csv`, `node_types.csv`, and `relation_inventory.csv` are **complete inventories**, not restricted to a predefined relation list. `selected_mesh_relations.csv` is only a convenience subset for the relations most relevant to this project.

### What the counts mean

- `total_rdf_quads`: dataset-level quad count reported by `len(Store)` when available.
- `scanned_rdf_quads`: quads actually visited during the streaming inventory pass.
- `total_rdf_triples`: kept as a compatibility field; for the current MeSH store with no named graphs it equals the scanned quad count.
- `distinct_rdf_terms`: distinct RDF subjects/objects encountered, including literals.
- `distinct_iri_nodes`: distinct IRI resources; this is the most useful approximation to RDF resource-node count.
- `distinct_blank_nodes`: distinct blank-node resources.
- `distinct_literal_terms`: distinct literal RDF terms.
- `node_types.csv`: **all** `rdf:type` values and their frequencies.
- `predicates.csv`: **all** predicates and their frequencies.
- `mesh_predicates.csv`: all predicates in the MeSH vocabulary namespace.
- `important_entity_types.csv`: a focused view for Descriptor, Concept, Term, Qualifier, and common SCR classes.
- `relation_inventory.csv`: complete MeSH predicate inventory with a flag indicating whether a relation is in the project's convenience list.
- `term_kinds.csv`: IRI, blank-node, and literal term counts.
- `graphs.csv`: RDF graph-name frequencies.
- `literal_languages.csv` / `literal_datatypes.csv`: language/datatype distributions for literal objects.
- `typed_relation_counts.csv`: in full mode, **all predicates** grouped by explicit RDF subject/object types. Multi-typed resources can contribute to multiple combinations; untyped/literal endpoints are not included in this typed matrix.

## Navigation-specific statistics

To combine raw RDF diagnostics with statistics from the current v8/v9 extraction results:

```bash
mesh-eval mesh-store-stats \
  --store /path/to/oxigraph_mesh_2026 \
  --current-results-root /path/to/mesh-guideline-kg/results/linking_v9_all_relations \
  --navigation-stage ppr \
  --output evaluation_results/mesh_store_stats_v9
```

This additionally writes:

```text
navigation_summary.json
navigation_graph_summary.csv
navigation_relation_usage.csv
navigation_relation_families.csv
navigation_relation_policy.csv
navigation_projection_hubs.csv
navigation_discovery_audit.csv
```

These answer a different question from the raw RDF inventory:

> What part of the MeSH RDF model is actually being used by the candidate-subgraph navigator?

For example, `navigation_relation_usage.csv` distinguishes:

```text
seeAlso                         direct Descriptor association
pharmacologicalAction           direct Descriptor association
mappedTo_projected              SCR projection
preferredMappedTo_projected     SCR projection
indexerConsiderAlso_projected   SCR projection
allowableQualifier_projected    Qualifier projection
broaderQualifier_projected      Qualifier projection
tree_parent                     Tree Number-derived hierarchy
broaderDescriptor               Descriptor hierarchy
```

Projected relations should not be interpreted as original MeSH RDF triples. Their supporting RDF statements are evaluated separately by the v9-aware evaluation command using `relation_evidence.json`.

## Recommended thesis workflow

Run the raw store inventory once for MeSH 2026:

```bash
mesh-eval mesh-store-stats \
  --store "$MESH_STORE" \
  --output evaluation_results/mesh_store_stats_2026
```

Then run navigation statistics for each relation-family experiment. For example:

```bash
mesh-eval mesh-store-stats \
  --store "$MESH_STORE" \
  --current-results-root results/linking_v9_all_relations \
  --navigation-stage ppr \
  --output evaluation_results/navigation_v9_all_relations
```

This lets the thesis distinguish:

1. the size and composition of the complete MeSH RDF model;
2. the subset of relations available to the navigator;
3. the actual Descriptor graph produced by each relation policy;
4. the effect of SCR/Qualifier projections on graph size and connectivity.
