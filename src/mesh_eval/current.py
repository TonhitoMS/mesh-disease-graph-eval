from __future__ import annotations

import csv
import json
from collections import Counter
from pathlib import Path
from typing import Any

from .io import DISEASES, DISEASE_BY_ID, GraphRecord, boolish, load_graph, mesh_id, read_csv

STAGE_DIR = {'ppr': '05_ppr', 'connected': '07_connected', 'enriched': '08_enriched'}


def _json(path: Path, default=None):
    try:
        return json.loads(path.read_text(encoding='utf-8'))
    except Exception:
        return default


def _jsonish(value):
    if value is None:
        return []
    if isinstance(value, (list, tuple, set)):
        return list(value)
    if isinstance(value, str):
        s = value.strip()
        if not s:
            return []
        try:
            v = json.loads(s)
            if isinstance(v, list):
                return v
        except Exception:
            pass
        return [x.strip() for x in s.split(',') if x.strip()]
    return [value]


def _ids_from_json_obj(obj: Any) -> set[str]:
    out: set[str] = set()
    if isinstance(obj, str):
        m = mesh_id(obj)
        if m:
            out.add(m)
    elif isinstance(obj, list):
        for x in obj:
            out |= _ids_from_json_obj(x)
    elif isinstance(obj, dict):
        for key in ('mesh_id', 'uri', 'id', 'descriptor_id', 'mesh_uri'):
            if key in obj:
                m = mesh_id(obj.get(key))
                if m:
                    out.add(m)
                    break
        else:
            for key in ('seeds', 'selected_seeds', 'mesh_ids', 'results', 'ranked', 'items', 'nodes'):
                if key in obj:
                    out |= _ids_from_json_obj(obj[key])
    return out


def _ids_from_file(path: Path) -> set[str]:
    if not path.exists():
        return set()
    if path.suffix.lower() == '.json':
        return _ids_from_json_obj(_json(path, []))
    if path.suffix.lower() == '.csv':
        out = set()
        try:
            for row in read_csv(path):
                for key in ('mesh_id', 'uri', 'id', 'descriptor_id', 'mesh_uri'):
                    if row.get(key):
                        m = mesh_id(row[key])
                        if m:
                            out.add(m)
                            break
        except Exception:
            return set()
        return out
    return set()


def _graph_ids(stage_dir: Path) -> set[str]:
    try:
        return set(load_graph(stage_dir).nodes)
    except Exception:
        return set()


def _semantic_ids(stage_dir: Path, connected_graph=None) -> set[str]:
    candidates = [
        'semantic_ranked.csv', 'semantic_ranked.json', 'nodes.csv',
        'semantic_candidates.csv', 'semantic_candidates.json',
        'candidates.csv', 'candidates.json', 'results.csv', 'results.json',
    ]
    out = set()
    for name in candidates:
        out |= _ids_from_file(stage_dir / name)
    if not out and connected_graph is not None:
        for u, a in connected_graph.nodes(data=True):
            if boolish(a.get('from_semantic')):
                out.add(u)
    return out


def _seed_ids(run_root: Path, disease_id: str = '') -> set[str]:
    out = set()
    for name in ('seeds.json', 'seeds.csv'):
        out |= _ids_from_file(run_root / '04_seeds' / name)
    if disease_id:
        out.add(disease_id)
    return out


def _load_source_map(path: str | Path | None) -> list[dict[str, str]]:
    if not path:
        return []
    return read_csv(path)


def _ingest_source_path(ingest_dir: Path):
    """Best-effort source-path recovery for shared 01_ingest directories."""
    for name in ('metadata.json','ingest_metadata.json','source.json'):
        obj=_json(ingest_dir/name,{}) or {}
        if isinstance(obj,dict):
            for key in ('guideline','source','source_path','input','input_path','document','document_path'):
                value=obj.get(key)
                if isinstance(value,str) and value.strip():
                    return value.strip()
    passages=_json(ingest_dir/'passages.json',[]) or []
    if isinstance(passages,list):
        for row in passages[:25]:
            if not isinstance(row,dict):continue
            for key in ('guideline','source','source_path','document','document_path','file','file_path'):
                value=row.get(key)
                if isinstance(value,str) and value.strip():
                    return value.strip()
    return ''


def _source_ids_for(run_root: Path, variant: str, disease: str, config: dict, source_map_rows: list[dict[str, str]]):
    explicit = set()
    for r in source_map_rows:
        rv = (r.get('variant') or r.get('experiment') or r.get('run') or '').strip()
        rd = (r.get('disease') or '').strip().lower()
        if rv and rv != variant:
            continue
        if rd and rd != disease:
            continue
        raw = r.get('source_id') or r.get('source_ids') or r.get('extraction_source_ids') or ''
        for x in str(raw).replace('|', ';').split(';'):
            if x.strip(): explicit.add(x.strip())
    if explicit:
        return explicit, False

    inferred = set()
    guideline = config.get('guideline')
    if guideline:
        inferred.add('guideline:' + str(guideline))
    for key in ('guideline_path', 'source_guideline', 'input_guideline'):
        if config.get(key): inferred.add('guideline:' + str(config[key]))
    if not inferred and config.get('reused_ingest'):
        ingest=Path(str(config['reused_ingest']))
        source=_ingest_source_path(ingest)
        if source: inferred.add('guideline:' + source)
        else: inferred.add('ingest:' + str(ingest))
    return inferred, bool(inferred)


def _find_upstream_stage(results_root: Path, run_root: Path, disease: str, stage: str) -> Path | None:
    direct = run_root / stage
    if direct.exists():
        return direct
    code = 'pe' if disease == 'pulmonary_embolism' else 'mi' if disease == 'myocardial_infarction' else ''
    if code:
        p = results_root / '_upstream' / code / stage
        if p.exists():
            return p
    upstream = results_root / '_upstream'
    if upstream.exists():
        matches = list(upstream.glob(f'*/{stage}'))
        if len(matches) == 1:
            return matches[0]
    return None


def _link_summary(results_root: Path, run_root: Path, disease: str):
    stage = _find_upstream_stage(results_root, run_root, disease, '03_link')
    methods, statuses = Counter(), Counter()
    if not stage:
        return {}, {}
    path = stage / 'linked_mentions.json'
    rows = _json(path, [])
    if not isinstance(rows, list):
        return {}, {}
    for r in rows:
        if not isinstance(r, dict):
            continue
        method = r.get('link_method') or r.get('method')
        status = r.get('link_status') or r.get('status')
        if method:
            methods[str(method)] += 1
        elif not mesh_id(r.get('mesh_id') or r.get('uri')):
            methods['unlinked'] += 1
        if status:
            statuses[str(status)] += 1
        elif mesh_id(r.get('mesh_id') or r.get('uri')):
            statuses['linked'] += 1
        else:
            statuses['unmatched'] += 1
    return dict(methods), dict(statuses)


def _disease_for(variant: str, config: dict, ppr_meta: dict) -> tuple[str, str]:
    did = str(config.get('disease_id') or ppr_meta.get('disease_id') or '').strip()
    if did in DISEASE_BY_ID:
        return DISEASE_BY_ID[did], did
    low = variant.lower()
    if low.startswith('pe') or 'pulmonary' in low:
        return 'pulmonary_embolism', DISEASES['pulmonary_embolism']
    if low.startswith('mi') or 'myocardial' in low:
        return 'myocardial_infarction', DISEASES['myocardial_infarction']
    return low, did


def _stage_sets(run_root: Path, disease_id: str):
    connected = None
    if (run_root / '07_connected').exists():
        try:
            connected = load_graph(run_root / '07_connected')
        except Exception:
            connected = None
    seeds = _seed_ids(run_root, disease_id)
    ppr = _graph_ids(run_root / '05_ppr')
    semantic = _semantic_ids(run_root / '06_semantic', connected)
    connected_ids = set(connected.nodes) if connected is not None else set()
    enriched = _graph_ids(run_root / '08_enriched')
    connector_or_other = connected_ids - (seeds | ppr | semantic)
    return {
        'seeds': seeds,
        'ppr': ppr,
        'semantic': semantic,
        'connected': connected_ids,
        'enriched': enriched,
        'ppr_only': ppr - semantic - seeds,
        'semantic_only': semantic - ppr - seeds,
        'both': (ppr & semantic) - seeds,
        'connector_or_other': connector_or_other,
    }


def _enriched_counts(run_root: Path):
    meta = _json(run_root / '08_enriched' / 'metadata.json', {}) or {}
    def pick(*keys):
        for k in keys:
            if k in meta:
                return meta[k]
        return ''
    return {
        'enriched_descriptors': pick('descriptors', 'descriptor_nodes', 'descriptor_count'),
        'enriched_concepts': pick('concepts', 'concept_nodes', 'concept_count'),
        'enriched_terms': pick('terms', 'term_nodes', 'term_count'),
    }


def _ppr_parameters(config: dict, ppr_meta: dict):
    restart = ppr_meta.get('restart_probability')
    if restart is None:
        restart = ppr_meta.get('alpha')
    if restart is None:
        restart = config.get('ppr_restart_probability')
    damping = ppr_meta.get('damping_factor')
    if damping is None:
        damping = config.get('ppr_damping_factor')
    try:
        if damping is None and restart is not None:
            damping = 1.0 - float(restart)
        if restart is None and damping is not None:
            restart = 1.0 - float(damping)
    except Exception:
        pass
    return damping, restart


def current_experiment_row(gr: GraphRecord) -> dict[str, Any]:
    meta = gr.meta
    config = meta.get('config', {})
    ppr = meta.get('ppr_metadata', {})
    method = str(config.get('seed_method') or meta.get('seed_method') or '').strip()
    selected_seed_count = len(meta.get('stage_sets', {}).get('seeds', gr.seed_ids))
    # The all baseline is not a K-selected run; reporting the wrapper default K
    # (often 25) is misleading. Keep selected_seed_count separately.
    k = '' if method == 'all' else config.get('max_seeds', '')
    damping, restart = _ppr_parameters(config, ppr)
    requested = ppr.get('requested_associations') or config.get('requested_associations') or config.get('associations') or ppr.get('associations') or []
    connector_assoc = ppr.get('connector_compatible_associations') or ppr.get('associations') or []
    engine_actual = ppr.get('engine') or ppr.get('ppr_engine_actual') or ''
    row = {
        'disease': gr.disease,
        'variant': gr.variant,
        'graph_stage': meta.get('graph_stage', ''),
        'seed_method': method,
        'k': k,
        'selected_seed_count': selected_seed_count,
        'hierarchy': ppr.get('hierarchy', config.get('hierarchy', '')),
        'associations': json.dumps(_jsonish(config.get('associations') or requested)),
        'requested_associations': json.dumps(_jsonish(requested)),
        'connector_compatible_associations': json.dumps(_jsonish(connector_assoc)),
        'ppr_engine_requested': config.get('ppr_engine', config.get('ppr_engine_requested', '')),
        'ppr_engine_resolved': config.get('ppr_engine_resolved', ppr.get('ppr_engine_resolved', '')),
        'ppr_engine_actual': engine_actual,
        'projection_max_degree': ppr.get('projection_max_degree', config.get('projection_max_degree', '')),
        'ppr_skipped_hubs': ppr.get('skipped_hubs', ''),
        'connector_relation_policy': ppr.get('connector_relation_policy', ''),
        'ppr_mode': ppr.get('mode', config.get('ppr_mode', '')),
        'seed_weights': ppr.get('seed_weights', config.get('seed_weights', '')),
        'ppr_damping_factor': damping,
        'ppr_restart_probability': restart,
        'hops': ppr.get('hops', config.get('hops', config.get('ppr_hops', ''))),
        'ppr_topk': ppr.get('topk', ppr.get('top_k', config.get('topk', config.get('ppr_topk', '')))),
        'semantic_mode': config.get('semantic_mode', ''),
        'semantic_query': config.get('semantic_query', ''),
        'semantic_model': config.get('semantic_model', ''),
        'connect_method': config.get('connect_method', ''),
        'max_hops': config.get('max_hops', ''),
        'max_visited': config.get('max_visited', ''),
        'ner_mode': config.get('ner_mode', ''),
        'semantic_link': config.get('semantic_link', ''),
        'link_methods': json.dumps(meta.get('link_methods', {}), sort_keys=True),
        'link_statuses': json.dumps(meta.get('link_statuses', {}), sort_keys=True),
        'source_ids_inferred': meta.get('source_ids_inferred', False),
        **_enriched_counts(Path(meta.get('run_root', '.'))),
    }
    return row


def current_stage_rows(gr: GraphRecord):
    sets = gr.meta.get('stage_sets', {})
    order = ['seeds', 'ppr', 'semantic', 'connected', 'enriched', 'ppr_only', 'semantic_only', 'both', 'connector_or_other']
    return [
        {'disease': gr.disease, 'variant': gr.variant, 'stage': name, 'nodes': len(sets.get(name, set()))}
        for name in order if name in sets and (name != 'enriched' or sets.get(name))
    ]


def discover_current(current_results_root: str | Path, graph_stage: str = 'connected', source_map: str | Path | None = None, require_graph: bool = True):
    root = Path(current_results_root).resolve()
    if graph_stage not in STAGE_DIR:
        raise ValueError(f'Unknown current graph stage: {graph_stage}')
    stage_name = STAGE_DIR[graph_stage]
    source_map_rows = _load_source_map(source_map)

    run_roots = set()
    # Preferred discovery: pipeline manifests.
    for manifest in root.glob('*/pipeline_manifest.json'):
        if manifest.parent.name != '_upstream':
            run_roots.add(manifest.parent)
    # Fallback for runs without a manifest.
    for stage in root.glob(f'*/{stage_name}'):
        if stage.parent.name != '_upstream':
            run_roots.add(stage.parent)

    graphs = []
    audits = []
    for run_root in sorted(run_roots):
        variant = run_root.name
        manifest = _json(run_root / 'pipeline_manifest.json', {}) or {}
        config = manifest.get('configuration', {}) if isinstance(manifest, dict) else {}
        ppr_meta = _json(run_root / '05_ppr' / 'metadata.json', {}) or {}
        disease, disease_id = _disease_for(variant, config, ppr_meta)
        graph_dir = run_root / stage_name
        has_graph = (graph_dir / 'graph.graphml').exists() or (graph_dir / 'nodes.csv').exists()
        audit = {
            'variant': variant, 'disease': disease, 'run_root': str(run_root),
            'requested_stage': graph_stage, 'stage_dir': str(graph_dir),
            'graph_present': int(has_graph), 'status': 'ok' if has_graph else 'missing_graph',
        }
        audits.append(audit)
        if not has_graph:
            if require_graph:
                continue
            else:
                continue
        graph = load_graph(graph_dir)
        stage_sets = _stage_sets(run_root, disease_id)
        seeds = set(stage_sets.get('seeds', set()))
        seeds |= {n for n, a in graph.nodes(data=True) if boolish(a.get('is_seed'))}
        source_ids, inferred = _source_ids_for(run_root, variant, disease, config, source_map_rows)
        link_methods, link_statuses = _link_summary(root, run_root, disease)
        gr_meta = {
            'current': True,
            'run_root': str(run_root),
            'graph_stage': graph_stage,
            'manifest': manifest,
            'config': config,
            'ppr_metadata': ppr_meta,
            'stage_sets': stage_sets,
            'source_ids_inferred': inferred,
            'link_methods': link_methods,
            'link_statuses': link_statuses,
        }
        graphs.append(GraphRecord(disease, variant, str((graph_dir / 'graph.graphml') if (graph_dir / 'graph.graphml').exists() else (graph_dir / 'nodes.csv')), source_ids, seeds, graph, gr_meta))

    if not graphs and require_graph:
        raise ValueError(f'No current-layout {stage_name} graphs under {root}')
    return graphs, audits
