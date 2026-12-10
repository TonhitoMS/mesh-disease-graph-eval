# MeSH disease graph evaluator - Codex instructions

This is the authoritative active evaluation repository for current staged extraction outputs.

The local directory name contains `v0.5` for historical reasons. Do not infer the package version from the directory name.

Verify the installed/current version with:

```bash
python -c "import mesh_eval; print(mesh_eval.__version__); print(mesh_eval.__file__)"
```

Expected after the latest patch:

```text
0.6.2
```

Read `PROJECT_CONTEXT.md` before changing metrics, schemas, integrity semantics, or interpretation.

For cross-project context:

```text
../gala-workspace/PROJECT_MAP.md
../mesh-guideline-kg/PROJECT_CONTEXT.md
```

## Current-layout rules

Use:

```text
--current-results-root
```

for the staged extraction layout.

`--results-root` is legacy compatibility for older graph layouts.

Primary current evaluation graph:

```text
07_connected
```

unless another stage is explicitly requested.

## Semantic distinctions

Keep these separate:

1. graph structure/connectivity;
2. source RDF/projection integrity;
3. independent biomedical relevance;
4. clinical correctness.

A graph can pass integrity and still be a poor disease-specific candidate graph.

## Integrity rules

- Direct original RDF edges are checked directly against Oxigraph.
- Derived/projected edges must not be checked as if their synthetic predicate existed in MeSH RDF.
- Projected relations are validated through source RDF evidence.
- If `--store` is absent, checked metrics must be blank/NA or explicitly `not_checked`, never misleading zeros.
- `--strict-integrity` requires an actual store.

## Reporting rules

- Empty optional analyses must have stable schemas/status, not a meaningless `value` fallback column.
- Record exact store path and strict-integrity configuration in `run_metadata.json`.
- Preserve current stage, source map, and experiment configuration metadata.
- Distinguish explicit connectors from stage-derived post-stage additions when needed.

## Existing results

Treat evaluation output directories as immutable unless explicitly requested.

When changing evaluator code, use a new output directory for validation so old reports remain comparable.

## Testing

Run focused tests and the evaluator regression suite after modifying:

- current layout discovery;
- relation-family mapping;
- projection evidence parsing;
- hub parsing;
- integrity handling;
- CSV schemas;
- run metadata.
