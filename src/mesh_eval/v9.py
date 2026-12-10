from __future__ import annotations

import json
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from .io import boolish

MESH_VOCAB = 'http://id.nlm.nih.gov/mesh/vocab#'


def _json(path: Path, default=None):
    try:
        return json.loads(path.read_text(encoding='utf-8'))
    except Exception:
        return default


def relation_family(relation: str, derived: Any = None, in_original_rdf: Any = None) -> str:
    r = str(relation or '')
    if r in ('seeAlso', 'pharmacologicalAction'):
        return 'descriptor_association'
    if r == 'broaderDescriptor':
        return 'descriptor_hierarchy'
    if r == 'tree_parent' or r.startswith('tree_'):
        return 'tree_hierarchy_projection'
    if r in ('mappedTo_projected', 'preferredMappedTo_projected', 'indexerConsiderAlso_projected'):
        return 'scr_projection'
    if r in ('allowableQualifier_projected', 'broaderQualifier_projected'):
        return 'qualifier_projection'
    if boolish(derived):
        return 'other_derived'
    if str(in_original_rdf).strip().lower() in ('1', 'true', 'yes'):
        return 'other_original_rdf'
    return 'other_or_unknown'


def _edge_flags(attrs: dict):
    derived_raw = attrs.get('derived', '')
    original_raw = attrs.get('in_original_rdf', '')
    fam = relation_family(attrs.get('relation', ''), derived_raw, original_raw)
    derived = int(boolish(derived_raw) or fam in ('tree_hierarchy_projection', 'scr_projection', 'qualifier_projection', 'other_derived'))
    if original_raw == '':
        original = int(not derived and fam in ('descriptor_association', 'descriptor_hierarchy'))
    else:
        original = int(boolish(original_raw))
    return fam, derived, original


def graph_relation_usage(gr):
    counts = Counter()
    flags = {}
    for _, _, a in gr.graph.edges(data=True):
        rel = str(a.get('relation') or str(a.get('predicate_uri', '')).rsplit('#', 1)[-1])
        fam, derived, original = _edge_flags(a)
        counts[rel] += 1
        flags[rel] = (fam, derived, original)
    rows = []
    for rel, count in sorted(counts.items()):
        fam, derived, original = flags[rel]
        rows.append({
            'disease': gr.disease, 'variant': gr.variant, 'relation': rel,
            'relation_family': fam, 'derived': derived,
            'in_original_rdf': original, 'edge_count': count,
        })
    return rows


def projection_usage_rows(gr):
    run = Path(gr.meta.get('run_root', ''))
    ppr_dir = run / '05_ppr'
    try:
        from .io import load_graph
        ppr_graph = load_graph(ppr_dir)
    except Exception:
        return []
    total = max(1, ppr_graph.number_of_edges())
    counts = Counter()
    flags = {}
    for _, _, a in ppr_graph.edges(data=True):
        rel = str(a.get('relation') or str(a.get('predicate_uri', '')).rsplit('#', 1)[-1])
        fam, derived, original = _edge_flags(a)
        counts[rel] += 1
        flags[rel] = (fam, derived, original)
    return [{
        'disease': gr.disease, 'variant': gr.variant, 'relation': rel,
        'relation_family': flags[rel][0], 'derived': flags[rel][1],
        'in_original_rdf': flags[rel][2], 'edge_count': count,
        'edge_fraction': count / total,
    } for rel, count in sorted(counts.items())]


def relation_family_rows(gr):
    rows = projection_usage_rows(gr)
    by = defaultdict(lambda: {'edge_count': 0, 'derived_edge_count': 0, 'original_rdf_edge_count': 0})
    total = sum(r['edge_count'] for r in rows) or 1
    for r in rows:
        b = by[r['relation_family']]
        b['edge_count'] += r['edge_count']
        if r['derived']:
            b['derived_edge_count'] += r['edge_count']
        if r['in_original_rdf']:
            b['original_rdf_edge_count'] += r['edge_count']
    return [{
        'disease': gr.disease, 'variant': gr.variant, 'relation_family': fam,
        **vals, 'edge_fraction': vals['edge_count'] / total,
    } for fam, vals in sorted(by.items())]


def relation_policy_row(gr):
    run = Path(gr.meta.get('run_root', ''))
    ppr = gr.meta.get('ppr_metadata', {}) or {}
    policy = _json(run / '05_ppr' / 'relation_policy.json', {}) or {}
    config = gr.meta.get('config', {}) or {}
    if not ppr and not policy:
        return None
    direct = policy.get('direct_original_rdf_relations') or ['seeAlso', 'pharmacologicalAction']
    scr = policy.get('scr_projection_relations') or ['indexerConsiderAlso', 'mappedTo', 'preferredMappedTo']
    qual = policy.get('qualifier_projection_relations') or ['allowableQualifier', 'broaderQualifier']
    requested = ppr.get('requested_associations') or config.get('requested_associations') or config.get('associations') or []
    connector = ppr.get('connector_compatible_associations') or ppr.get('associations') or []
    return {
        'disease': gr.disease,
        'variant': gr.variant,
        'ppr_engine_requested': config.get('ppr_engine', config.get('ppr_engine_requested', '')),
        'ppr_engine_resolved': config.get('ppr_engine_resolved', ppr.get('ppr_engine_resolved', '')),
        'ppr_engine_actual': ppr.get('engine', ppr.get('ppr_engine_actual', '')),
        'hierarchy': ppr.get('hierarchy', config.get('hierarchy', '')),
        'requested_associations': json.dumps(requested if isinstance(requested, list) else [x.strip() for x in str(requested).split(',') if x.strip()]),
        'connector_compatible_associations': json.dumps(connector if isinstance(connector, list) else [x.strip() for x in str(connector).split(',') if x.strip()]),
        'projection_max_degree': ppr.get('projection_max_degree', config.get('projection_max_degree', '')),
        'direct_original_rdf_relations': json.dumps(direct),
        'scr_projection_relations': json.dumps(scr),
        'qualifier_projection_relations': json.dumps(qual),
        'navigation_vertices': policy.get('navigation_vertices', 'MeSH Descriptors only'),
        'connector_relation_policy': ppr.get('connector_relation_policy', policy.get('connector_relation_policy', '')),
        'skipped_hubs': ppr.get('skipped_hubs', ''),
    }


HUB_DETAIL_KEYS = {
    'skipped_hub_details',
    'skipped_hubs_details',
    'skipped_hubs_sample',
    'hub_details',
    'skipped_intermediates',
    'projection_hub_details',
    'projection_hubs',
}


def _iter_named_hub_detail_lists(obj: Any):
    """Yield hub-detail records from known containers at any nesting depth.

    v9 extraction has emitted the capped hub diagnostics in more than one
    sidecar/location over time (notably metadata.json).  Evaluation must be
    tolerant to that layout without treating arbitrary relation-evidence
    dictionaries as hub records.
    """
    if isinstance(obj, dict):
        for key, value in obj.items():
            if key in HUB_DETAIL_KEYS and isinstance(value, list):
                for item in value:
                    if isinstance(item, dict):
                        yield item
            if isinstance(value, (dict, list)):
                yield from _iter_named_hub_detail_lists(value)
    elif isinstance(obj, list):
        for value in obj:
            if isinstance(value, (dict, list)):
                yield from _iter_named_hub_detail_lists(value)


def _hub_detail_identity(x: dict):
    """Stable identity used only to avoid double-reading duplicated sidecars."""
    kind = x.get('kind') or x.get('relation') or x.get('projection_kind') or ''
    resource = x.get('resource') or x.get('uri') or x.get('intermediate') or ''
    degree = x.get('descriptor_degree', x.get('degree', ''))
    threshold = x.get('projection_max_degree', x.get('max_degree', ''))
    reason = x.get('reason') or x.get('skip_reason') or ''
    return (str(kind), str(resource), str(degree), str(threshold), str(reason))


def _hub_detail_list(run: Path):
    ppr_dir = run / '05_ppr'
    # metadata.json is deliberately first: the v9 extractor used by the
    # current experiment grid stores the capped skipped-hub detail sample
    # there while keeping only aggregate counts in other sidecars.
    objects = [
        _json(ppr_dir / 'metadata.json', {}) or {},
        _json(ppr_dir / 'expansion_log.json', {}) or {},
        _json(ppr_dir / 'relation_evidence.json', {}) or {},
        _json(ppr_dir / 'relation_policy.json', {}) or {},
        _json(ppr_dir / 'projection_hubs.json', {}) or {},
        _json(ppr_dir / 'skipped_hubs.json', {}) or {},
        _json(ppr_dir / 'projection_diagnostics.json', {}) or {},
    ]
    candidates = []
    seen = set()
    for obj in objects:
        for item in _iter_named_hub_detail_lists(obj):
            ident = _hub_detail_identity(item)
            if ident in seen:
                continue
            seen.add(ident)
            candidates.append(item)
    return candidates


def projection_hub_rows(gr):
    run = Path(gr.meta.get('run_root', ''))
    ppr = gr.meta.get('ppr_metadata', {}) or {}
    max_degree = ppr.get('projection_max_degree', gr.meta.get('config', {}).get('projection_max_degree', ''))
    rows = []
    for x in _hub_detail_list(run):
        if not isinstance(x, dict):
            continue
        rows.append({
            'disease': gr.disease, 'variant': gr.variant,
            'kind': x.get('kind') or x.get('relation') or x.get('projection_kind') or '',
            'resource': x.get('resource') or x.get('uri') or x.get('intermediate') or '',
            'descriptor_degree': x.get('descriptor_degree', x.get('degree', '')),
            'projection_max_degree': x.get('projection_max_degree', max_degree),
        })
    return rows


def projection_hub_summary_row(gr):
    ppr = gr.meta.get('ppr_metadata', {}) or {}
    total = ppr.get('skipped_hubs')
    details = projection_hub_rows(gr)
    logged = len(details)
    complete = ''
    fraction = ''
    try:
        total_i = int(total)
        complete = int(logged >= total_i)
        fraction = logged / total_i if total_i else 1.0
    except Exception:
        total_i = total
    return {
        'disease': gr.disease, 'variant': gr.variant,
        'skipped_hubs_total': total_i if total_i is not None else '',
        'logged_hub_rows': logged,
        'hub_log_complete': complete,
        'hub_log_fraction': fraction,
        'note': 'Detailed hub log may be capped; skipped_hubs_total is authoritative when present.',
    }


def _iter_evidence_records(obj: Any):
    if isinstance(obj, list):
        for x in obj:
            yield from _iter_evidence_records(x)
    elif isinstance(obj, dict):
        if 'source_triples' in obj and ('relation' in obj or 'edge_id' in obj):
            yield obj
        else:
            # Accept both named containers and dictionaries keyed by edge_id.
            for value in obj.values():
                if isinstance(value,(dict,list)):
                    yield from _iter_evidence_records(value)


def _triple_tuple(x):
    if isinstance(x, (list, tuple)) and len(x) >= 3:
        return (str(x[0]), str(x[1]), str(x[2]))
    if isinstance(x, dict):
        s = x.get('subject') or x.get('subject_uri') or x.get('s')
        p = x.get('predicate') or x.get('predicate_uri') or x.get('p')
        o = x.get('object') or x.get('object_uri') or x.get('o')
        if s and p and o:
            return (str(s), str(p), str(o))
    return None


def _triple_exists(store, triple):
    from pyoxigraph import NamedNode
    s, p, o = triple
    try:
        return next(store.quads_for_pattern(NamedNode(s), NamedNode(p), NamedNode(o), None), None) is not None
    except Exception:
        return None


def projection_evidence_rows(gr, store=None):
    run = Path(gr.meta.get('run_root', ''))
    obj = _json(run / '05_ppr' / 'relation_evidence.json', {}) or {}
    records = list(_iter_evidence_records(obj))
    agg = defaultdict(lambda: {
        'evidence_edges': 0, 'source_triples': 0, 'unique_source_triples_set': set(),
        'evidence_valid_edges': 0, 'evidence_invalid_edges': 0,
        'evidence_uncheckable_edges': 0, 'evidence_not_checked_edges': 0,
        'source_triples_valid': 0, 'source_triples_invalid': 0,
        'source_triples_uncheckable': 0, 'source_triples_not_checked': 0,
    })
    malformed = 0
    invalid_examples = []
    uncheckable_examples = []
    all_unique = set()
    derived_edges = 0

    for rec in records:
        rel = str(rec.get('relation') or rec.get('edge_relation') or '')
        derived = boolish(rec.get('derived')) or relation_family(rel, True if rel.endswith('_projected') or rel.startswith('tree_') else False) in ('scr_projection', 'qualifier_projection', 'tree_hierarchy_projection')
        fam = relation_family(rel, derived, rec.get('in_original_rdf'))
        key = (rel, fam, int(derived))
        a = agg[key]
        a['evidence_edges'] += 1
        if derived:
            derived_edges += 1
        triples_raw = rec.get('source_triples') or []
        if not isinstance(triples_raw, list):
            triples_raw = [triples_raw]
        triples = []
        bad_record = False
        for raw in triples_raw:
            t = _triple_tuple(raw)
            if t is None:
                malformed += 1
                bad_record = True
                continue
            triples.append(t)
            a['unique_source_triples_set'].add(t)
            all_unique.add(t)
        a['source_triples'] += len(triples)
        if store is None:
            a['evidence_not_checked_edges'] += 1
            a['source_triples_not_checked'] += len(triples)
            continue
        if bad_record or not triples:
            a['evidence_uncheckable_edges'] += 1
            if len(uncheckable_examples) < 20:
                uncheckable_examples.append({'relation': rel, 'edge_id': rec.get('edge_id', ''), 'reason': 'malformed or empty source_triples'})
            continue
        statuses = []
        for t in triples:
            exists = _triple_exists(store, t)
            statuses.append(exists)
            if exists is True:
                a['source_triples_valid'] += 1
            elif exists is False:
                a['source_triples_invalid'] += 1
            else:
                a['source_triples_uncheckable'] += 1
        if any(x is None for x in statuses):
            a['evidence_uncheckable_edges'] += 1
            if len(uncheckable_examples) < 20:
                uncheckable_examples.append({'relation': rel, 'edge_id': rec.get('edge_id', ''), 'reason': 'source triple query failed'})
        elif all(statuses):
            a['evidence_valid_edges'] += 1
        else:
            a['evidence_invalid_edges'] += 1
            if len(invalid_examples) < 20:
                invalid_examples.append({'relation': rel, 'edge_id': rec.get('edge_id', ''), 'missing_source_triples': [t for t, ok in zip(triples, statuses) if not ok][:5]})

    rows = []
    for (rel, fam, derived), a in sorted(agg.items()):
        rows.append({
            'disease': gr.disease, 'variant': gr.variant, 'relation': rel,
            'relation_family': fam, 'derived': derived,
            'evidence_edges': a['evidence_edges'], 'source_triples': a['source_triples'],
            'unique_source_triples': len(a['unique_source_triples_set']),
            'evidence_valid_edges': a['evidence_valid_edges'] if store is not None else '',
            'evidence_invalid_edges': a['evidence_invalid_edges'] if store is not None else '',
            'evidence_uncheckable_edges': a['evidence_uncheckable_edges'] if store is not None else '',
            'evidence_not_checked_edges': a['evidence_not_checked_edges'],
            'source_triples_valid': a['source_triples_valid'] if store is not None else '',
            'source_triples_invalid': a['source_triples_invalid'] if store is not None else '',
            'source_triples_uncheckable': a['source_triples_uncheckable'] if store is not None else '',
            'source_triples_not_checked': a['source_triples_not_checked'],
        })

    summary = {
        'evidence_edges': sum(a['evidence_edges'] for a in agg.values()),
        'derived_evidence_edges': derived_edges,
        'unique_source_triples': len(all_unique),
        'malformed_source_triples_or_records': malformed,
        'edge_status': {
            'valid': sum(a['evidence_valid_edges'] for a in agg.values()) if store is not None else 0,
            'invalid': sum(a['evidence_invalid_edges'] for a in agg.values()) if store is not None else 0,
            'uncheckable': sum(a['evidence_uncheckable_edges'] for a in agg.values()) if store is not None else 0,
            'not_checked': sum(a['evidence_not_checked_edges'] for a in agg.values()),
        },
        'source_triple_status': {
            'valid': sum(a['source_triples_valid'] for a in agg.values()) if store is not None else 0,
            'invalid': sum(a['source_triples_invalid'] for a in agg.values()) if store is not None else 0,
            'uncheckable': sum(a['source_triples_uncheckable'] for a in agg.values()) if store is not None else 0,
            'not_checked': sum(a['source_triples_not_checked'] for a in agg.values()),
        },
        'checked_against_store': store is not None,
        'examples_invalid': invalid_examples,
        'examples_uncheckable': uncheckable_examples,
    }
    return rows, summary


def hierarchy_overlap_row(gr):
    broad_directed = set()
    tree_directed = set()
    for u, v, a in gr.graph.edges(data=True):
        rel = str(a.get('relation') or '')
        if rel == 'broaderDescriptor':
            broad_directed.add((u, v))
        elif rel == 'tree_parent':
            tree_directed.add((u, v))
    broad_und = {tuple(sorted(x)) for x in broad_directed}
    tree_und = {tuple(sorted(x)) for x in tree_directed}
    def jac(a, b):
        return len(a & b) / len(a | b) if a | b else None
    return {
        'disease': gr.disease, 'variant': gr.variant,
        'broader_descriptor_pairs': len(broad_directed),
        'tree_parent_pairs': len(tree_directed),
        'directed_pair_overlap': len(broad_directed & tree_directed),
        'directed_pair_jaccard': jac(broad_directed, tree_directed),
        'undirected_pair_overlap': len(broad_und & tree_und),
        'undirected_pair_jaccard': jac(broad_und, tree_und),
        'possible_duplicate_hierarchy_weighting': int(bool(broad_directed and tree_directed and jac(broad_directed, tree_directed) is not None and jac(broad_directed, tree_directed) > 0.9)),
    }
