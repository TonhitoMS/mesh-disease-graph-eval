from __future__ import annotations

import json
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from .io import write_csv

RDF_TYPE = 'http://www.w3.org/1999/02/22-rdf-syntax-ns#type'
MESH_VOCAB = 'http://id.nlm.nih.gov/mesh/vocab#'

IMPORTANT_TYPES = [
    'Descriptor', 'Concept', 'Term', 'Qualifier', 'SCR_Chemical',
    'SCR_Disease', 'SCR_Precise', 'SCR_Organism', 'SCR_Protocol', 'SCR_Population',
]
SELECTED_RELATIONS = [
    'broaderDescriptor', 'preferredConcept', 'concept', 'term', 'treeNumber',
    'seeAlso', 'pharmacologicalAction', 'mappedTo', 'preferredMappedTo',
    'indexerConsiderAlso', 'allowableQualifier', 'broaderQualifier', 'prefLabel', 'lexicalTag',
]


def _term_kind(term: Any) -> str:
    name = type(term).__name__.lower()
    if 'literal' in name:
        return 'literal'
    if 'blank' in name:
        return 'blank_node'
    if 'named' in name or 'iri' in name or 'uri' in name:
        return 'iri'
    return name or 'other'


def _term_key(term: Any):
    return (_term_kind(term), str(getattr(term, 'value', term)))


def _term_value(term: Any) -> str:
    return str(getattr(term, 'value', term))


def _literal_metadata(term: Any):
    lang = getattr(term, 'language', None)
    datatype = getattr(term, 'datatype', None)
    lang = str(getattr(lang, 'value', lang)) if lang is not None else ''
    datatype = str(getattr(datatype, 'value', datatype)) if datatype is not None else ''
    return lang, datatype


def _progress(label: str, count: int, every: int):
    if every > 0 and count % every == 0:
        print(f'[{label}] processed {count:,} quads', flush=True)


def _load_oxigraph(store_path):
    try:
        from pyoxigraph import Store
    except ImportError as exc:
        raise SystemExit('Install PyOxigraph with: pip install -e ".[oxigraph]"') from exc
    return Store.read_only(str(store_path))


def _stream_inventory(store, progress_every=1_000_000):
    predicate_counts = Counter(); type_counts = Counter(); mesh_predicate_counts = Counter()
    term_kind_counts = Counter(); graph_counts = Counter(); literal_lang_counts = Counter(); literal_datatype_counts = Counter()
    subjects = set(); objects = set(); rdf_terms = set(); typed_entity_types = defaultdict(set)
    total = 0
    for q in store.quads_for_pattern(None, None, None, None):
        total += 1; _progress('inventory', total, progress_every)
        s, p, o, g = q.subject, q.predicate, q.object, q.graph_name
        sk, ok = _term_key(s), _term_key(o); pk = _term_value(p)
        subjects.add(sk); objects.add(ok); rdf_terms.add(sk); rdf_terms.add(ok)
        predicate_counts[pk] += 1; term_kind_counts[_term_kind(s)] += 1; term_kind_counts[_term_kind(o)] += 1
        graph_counts[str(getattr(g, 'value', g))] += 1
        if pk.startswith(MESH_VOCAB): mesh_predicate_counts[pk] += 1
        if pk == RDF_TYPE:
            typ = _term_value(o); type_counts[typ] += 1; typed_entity_types[sk].add(typ)
        if _term_kind(o) == 'literal':
            lang, datatype = _literal_metadata(o)
            if lang: literal_lang_counts[lang] += 1
            if datatype: literal_datatype_counts[datatype] += 1
    return locals()


def _typed_scan(store, typed, progress_every=1_000_000):
    counts = Counter(); total = 0
    for q in store.quads_for_pattern(None, None, None, None):
        total += 1; _progress('typed-relations', total, progress_every)
        st = typed.get(_term_key(q.subject)); ot = typed.get(_term_key(q.object))
        if not st or not ot: continue
        p = _term_value(q.predicate)
        for a in st:
            for b in ot: counts[(p, a, b)] += 1
    return counts, total


def raw_store_stats(store_path, output, analysis_mode='fast', progress_every=1_000_000, include_typed_relations=False):
    if include_typed_relations: analysis_mode = 'full'
    if analysis_mode not in ('fast', 'full'): raise ValueError('analysis_mode must be fast or full')
    store_path = Path(store_path).resolve(); output = Path(output); output.mkdir(parents=True, exist_ok=True)
    store = _load_oxigraph(store_path)
    print(f'[mesh-store-stats] opening {store_path}', flush=True)
    try: total_quads_len = len(store)
    except Exception: total_quads_len = None
    print('[1/2] Scanning every RDF quad: predicates, rdf:type, nodes, literals, graphs...', flush=True)
    inv = _stream_inventory(store, progress_every)
    print(f"[1/2] complete: {inv['total']:,} quads", flush=True)

    node_types = [{'type': k, 'count': v} for k, v in inv['type_counts'].most_common()]
    predicates = [{'predicate': k, 'count': v} for k, v in inv['predicate_counts'].most_common()]
    mesh_predicates = [{'predicate': k, 'local_name': k.replace(MESH_VOCAB, ''), 'count': v} for k, v in inv['mesh_predicate_counts'].most_common()]
    important = [{'type': t, 'uri': MESH_VOCAB+t, 'count': inv['type_counts'].get(MESH_VOCAB+t, 0)} for t in IMPORTANT_TYPES]
    selected = [{'relation': r, 'predicate': MESH_VOCAB+r, 'count': inv['predicate_counts'].get(MESH_VOCAB+r, 0)} for r in SELECTED_RELATIONS]
    relation_inventory = [{'relation': r['local_name'], 'predicate': r['predicate'], 'count': r['count'], 'is_selected_relation': int(r['local_name'] in SELECTED_RELATIONS)} for r in mesh_predicates]

    write_csv(output/'node_types.csv', node_types, ['type','count'])
    write_csv(output/'predicates.csv', predicates, ['predicate','count'])
    write_csv(output/'mesh_predicates.csv', mesh_predicates, ['predicate','local_name','count'])
    write_csv(output/'important_entity_types.csv', important, ['type','uri','count'])
    write_csv(output/'selected_mesh_relations.csv', selected, ['relation','predicate','count'])
    write_csv(output/'relation_inventory.csv', relation_inventory, ['relation','predicate','count','is_selected_relation'])
    write_csv(output/'term_kinds.csv', [{'term_kind':k,'count':v} for k,v in inv['term_kind_counts'].most_common()], ['term_kind','count'])
    write_csv(output/'graphs.csv', [{'graph':k,'count':v} for k,v in inv['graph_counts'].most_common()], ['graph','count'])
    write_csv(output/'literal_languages.csv', [{'language':k,'count':v} for k,v in inv['literal_lang_counts'].most_common()], ['language','count'])
    write_csv(output/'literal_datatypes.csv', [{'datatype':k,'count':v} for k,v in inv['literal_datatype_counts'].most_common()], ['datatype','count'])

    typed_rows = []
    if analysis_mode == 'full':
        print('[2/2] Full typed-relation analysis: scanning every RDF quad again...', flush=True)
        tc, _ = _typed_scan(store, inv['typed_entity_types'], progress_every)
        typed_rows = [{'predicate':p,'subject_type':s,'object_type':o,'count':c,'predicate_namespace':'mesh' if p.startswith(MESH_VOCAB) else 'other'} for (p,s,o),c in tc.most_common()]
        write_csv(output/'typed_relation_counts.csv', typed_rows, ['predicate','subject_type','object_type','count','predicate_namespace'])
    else:
        write_csv(output/'typed_relation_counts.csv', [], ['predicate','subject_type','object_type','count','predicate_namespace'])

    iri_count = sum(1 for k in inv['rdf_terms'] if k[0] == 'iri')
    blank_count = sum(1 for k in inv['rdf_terms'] if k[0] == 'blank_node')
    literal_count = sum(1 for k in inv['rdf_terms'] if k[0] == 'literal')
    summary = {
        'store': str(store_path), 'analysis_mode': analysis_mode, 'progress_every': progress_every,
        'total_rdf_quads': total_quads_len if total_quads_len is not None else inv['total'],
        'scanned_rdf_quads': inv['total'], 'total_rdf_triples': inv['total'],
        'distinct_subjects': len(inv['subjects']), 'distinct_objects': len(inv['objects']),
        'distinct_rdf_terms': len(inv['rdf_terms']), 'distinct_iri_nodes': iri_count,
        'distinct_blank_nodes': blank_count, 'distinct_literal_terms': literal_count,
        'rdf_type_classes': len(node_types), 'predicate_count': len(predicates),
        'mesh_predicate_count': len(mesh_predicates), 'typed_relation_rows': len(typed_rows),
        'typed_relation_analysis_run': analysis_mode == 'full',
        'important_entity_types': important, 'selected_relations': selected,
        'notes': [
            'Complete predicate inventory is not limited to SELECTED_RELATIONS.',
            'selected_mesh_relations.csv is a convenience view only.',
            'Full typed relation analysis is a second complete RDF scan and is opt-in.',
        ],
    }
    (output/'summary.json').write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding='utf-8')
    return summary


def navigation_stats(current_results_root, output, graph_stage='ppr'):
    from .current import discover_current
    from .v9 import graph_relation_usage, projection_usage_rows, relation_family_rows, relation_policy_row, projection_hub_rows, projection_hub_summary_row, hierarchy_overlap_row
    output = Path(output); output.mkdir(parents=True, exist_ok=True)
    graphs, audits = discover_current(current_results_root, graph_stage=graph_stage, require_graph=True)
    graph_rows=[]; relation_rows=[]; family_rows=[]; policy_rows=[]; hub_rows=[]; hub_summary=[]; overlap=[]
    import networkx as nx
    for gr in graphs:
        derived=sum(1 for _,_,a in gr.graph.edges(data=True) if str(a.get('derived','')).lower() in ('1','true','yes'))
        graph_rows.append({'disease':gr.disease,'variant':gr.variant,'stage':graph_stage,'descriptors':gr.graph.number_of_nodes(),'navigation_edges':gr.graph.number_of_edges(),'derived_edges':derived,'original_or_unmarked_edges':gr.graph.number_of_edges()-derived,'weak_components':nx.number_weakly_connected_components(gr.graph) if gr.graph.number_of_nodes() else 0,'mean_degree':2*gr.graph.number_of_edges()/gr.graph.number_of_nodes() if gr.graph.number_of_nodes() else 0,'max_degree':max((d for _,d in gr.graph.degree()),default=0)})
        relation_rows.extend(graph_relation_usage(gr) if graph_stage != 'ppr' else projection_usage_rows(gr))
        family_rows.extend(relation_family_rows(gr)); rp=relation_policy_row(gr)
        if rp: policy_rows.append(rp)
        hub_rows.extend(projection_hub_rows(gr)); hub_summary.append(projection_hub_summary_row(gr)); overlap.append(hierarchy_overlap_row(gr))
    write_csv(output/'navigation_graph_summary.csv',graph_rows,['disease','variant','stage','descriptors','navigation_edges','derived_edges','original_or_unmarked_edges','weak_components','mean_degree','max_degree'])
    write_csv(output/'navigation_relation_usage.csv',relation_rows,['disease','variant','relation','relation_family','derived','in_original_rdf','edge_count','edge_fraction'])
    write_csv(output/'navigation_relation_families.csv',family_rows,['disease','variant','relation_family','edge_count','derived_edge_count','original_rdf_edge_count','edge_fraction'])
    write_csv(output/'navigation_relation_policy.csv',policy_rows)
    write_csv(output/'navigation_projection_hubs.csv',hub_rows,['disease','variant','kind','resource','descriptor_degree','projection_max_degree'])
    write_csv(output/'navigation_projection_hub_summary.csv',hub_summary,['disease','variant','skipped_hubs_total','logged_hub_rows','hub_log_complete','hub_log_fraction','note'])
    write_csv(output/'navigation_hierarchy_overlap.csv',overlap)
    write_csv(output/'navigation_discovery_audit.csv',audits,['variant','disease','run_root','requested_stage','stage_dir','graph_present','status'])
    summary={'current_results_root':str(Path(current_results_root).resolve()),'graph_stage':graph_stage,'experiments':len(graphs)}
    (output/'navigation_summary.json').write_text(json.dumps(summary,indent=2),encoding='utf-8')
    return summary
