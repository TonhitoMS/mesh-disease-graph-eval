#!/usr/bin/env python3
from __future__ import annotations
import argparse
from pathlib import Path
from mesh_eval.store_stats import raw_store_stats, navigation_stats

def main():
    p=argparse.ArgumentParser(description='Diagnose a MeSH Oxigraph store')
    p.add_argument('--store',required=True); p.add_argument('--output',default='evaluation_results/mesh_store_stats')
    p.add_argument('--analysis-mode',choices=('fast','full'),default='fast'); p.add_argument('--include-typed-relations',action='store_true')
    p.add_argument('--progress-every',type=int,default=1000000); p.add_argument('--current-results-root'); p.add_argument('--navigation-stage',choices=('ppr','connected','enriched'),default='ppr')
    a=p.parse_args(); out=Path(a.output)
    s=raw_store_stats(a.store,out,a.analysis_mode,a.progress_every,a.include_typed_relations)
    print(f"Analysis mode: {s['analysis_mode']}"); print(f"RDF quads scanned: {s['scanned_rdf_quads']:,}"); print(f"Distinct IRI nodes: {s['distinct_iri_nodes']:,}")
    if a.current_results_root: navigation_stats(a.current_results_root,out,a.navigation_stage)
    print(f'Wrote statistics to {out.resolve()}')
if __name__=='__main__': main()
