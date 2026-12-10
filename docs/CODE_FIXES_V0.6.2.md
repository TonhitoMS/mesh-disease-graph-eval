# v0.6.2 provenance metadata fix

`run_metadata.json` now records the integrity configuration used by `mesh-eval evaluate`:

- `store`: resolved Oxigraph store path, or an empty string when no store was supplied.
- `strict_integrity`: whether `--strict-integrity` was enabled.
- `rdf_integrity_enabled`: whether direct RDF integrity checking was enabled by supplying `--store`.
- `projection_evidence_integrity_enabled`: whether current-layout projection evidence checking was enabled.

This is a reproducibility/provenance correction only; it does not change graph metrics or integrity results.
