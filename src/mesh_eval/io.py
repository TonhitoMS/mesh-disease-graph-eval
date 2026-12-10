from __future__ import annotations
import csv
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any
import networkx as nx

DISEASES = {'pulmonary_embolism': 'D011655', 'myocardial_infarction': 'D009203'}
DISEASE_BY_ID = {v: k for k, v in DISEASES.items()}


def mesh_id(value):
    if value is None:
        return ''
    s = str(value).strip()
    if '/' in s:
        s = s.rsplit('/', 1)[-1]
    return s if s.startswith(('D', 'C')) and s[1:].isdigit() else ''


def boolish(x):
    return str(x).strip().lower() in ('1', 'true', 'yes', 'y')


def read_csv(path):
    with Path(path).open(newline='', encoding='utf-8-sig') as f:
        return list(csv.DictReader(f))


def write_csv(path, rows, cols=None, empty_reason=''):
    """Write a CSV while preserving a meaningful schema for empty tables.

    Callers that know the table schema should always pass ``cols``.  The old
    evaluator used a synthetic one-column ``value`` header for empty results,
    which was ambiguous in scientific output.  The fallback is now an explicit
    status table instead.
    """
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    rows = list(rows)
    if cols is None:
        if rows:
            cols = list(dict.fromkeys(k for r in rows for k in r))
        else:
            cols = ['status', 'reason']
            rows = [{'status': 'empty', 'reason': empty_reason or 'no rows produced'}]
    with path.open('w', newline='', encoding='utf-8') as f:
        w = csv.DictWriter(f, fieldnames=cols, extrasaction='ignore')
        w.writeheader()
        w.writerows(rows)


def read_catalog(path):
    d = {}
    with Path(path).open(encoding='utf-8') as f:
        for line in f:
            if line.strip():
                row = json.loads(line)
                mid = mesh_id(row.get('mesh_id') or row.get('uri'))
                if mid and mid.startswith('D'):
                    d[mid] = row
    return d


@dataclass
class GraphRecord:
    disease: str
    variant: str
    path: str
    source_ids: set[str]
    seed_ids: set[str]
    graph: nx.MultiDiGraph
    meta: dict

    @property
    def ids(self):
        return set(self.graph.nodes)


def _norm_graph(graph):
    """Use MeSH IDs rather than local GraphML node identifiers."""
    out = nx.MultiDiGraph()
    mapping = {}
    for old, attr in graph.nodes(data=True):
        mid = mesh_id(attr.get('mesh_id') or attr.get('uri') or old)
        if not mid:
            continue
        if mid in out:
            raise ValueError(f'duplicate MeSH ID in graph: {mid}')
        mapping[old] = mid
        out.add_node(mid, **dict(attr))
    if graph.is_multigraph():
        edge_iter = graph.edges(keys=True, data=True)
        for a, b, key, attr in edge_iter:
            ma = mapping.get(a)
            mb = mapping.get(b)
            if ma in out and mb in out:
                out.add_edge(ma, mb, key=str(key), **dict(attr))
    else:
        for a, b, attr in graph.edges(data=True):
            ma = mapping.get(a)
            mb = mapping.get(b)
            if ma in out and mb in out:
                out.add_edge(ma, mb, **dict(attr))
    return out


def load_graph(path):
    path = Path(path)
    if path.is_dir():
        if (path / 'graph.graphml').exists():
            path = path / 'graph.graphml'
        elif (path / 'nodes.csv').exists():
            path = path / 'nodes.csv'
    if path.suffix == '.graphml':
        g = nx.read_graphml(path, force_multigraph=True)
        return _norm_graph(g)
    if path.name == 'nodes.csv':
        rows = read_csv(path)
        erows = read_csv(path.with_name('edges.csv'))
        g = nx.MultiDiGraph()
        mapping = {}
        for r in rows:
            mid = mesh_id(r.get('mesh_id') or r.get('uri'))
            if not mid:
                continue
            mapping[str(r.get('node_id', ''))] = mid
            g.add_node(mid, **r)
        for r in erows:
            a = mapping.get(str(r.get('source', '')))
            b = mapping.get(str(r.get('target', '')))
            if a and b:
                attrs = dict(r)
                attrs.pop('source', None)
                attrs.pop('target', None)
                attrs.pop('source_uri', None)
                attrs.pop('target_uri', None)
                g.add_edge(a, b, **attrs)
        return g
    raise ValueError(f'Unsupported graph file: {path}; supply graph.graphml or nodes.csv')


def _find_seeds_file(path):
    if not path:
        return set()
    path = Path(path)
    if path.suffix.lower() == '.json':
        data = json.loads(path.read_text(encoding='utf-8'))
        if isinstance(data, dict):
            data = next((data[key] for key in ('seeds', 'selected_seeds', 'mesh_ids', 'seed_entities', 'seed_uris') if key in data), [])
        if not isinstance(data, list):
            raise ValueError(f'seed JSON is not a list: {path}')
        return {v for x in data if (v := mesh_id(x if isinstance(x, str) else x.get('mesh_id') or x.get('uri') or x.get('id')))}
    result = set()
    for row in read_csv(path):
        v = mesh_id(row.get('mesh_id') or row.get('uri') or row.get('id'))
        if v:
            result.add(v)
    return result


def load_manifest(path):
    path = Path(path)
    records = []
    for row in read_csv(path):
        disease = row['disease'].strip().lower()
        variant = row['variant'].strip()
        graph_path = Path(row['graphml'])
        if not graph_path.is_absolute():
            graph_path = (path.parent / graph_path).resolve()
        seeds_path = row.get('seeds_file', '').strip()
        if seeds_path:
            seeds_path = Path(seeds_path)
            if not seeds_path.is_absolute():
                seeds_path = (path.parent / seeds_path).resolve()
        source_ids = {s.strip() for s in row.get('extraction_source_ids', '').replace('|', ';').split(';') if s.strip()}
        g = load_graph(graph_path)
        seeds = {n for n, a in g.nodes(data=True) if boolish(a.get('is_seed', 0))}
        seeds |= _find_seeds_file(seeds_path)
        if disease in DISEASES:
            seeds.add(DISEASES[disease])
        meta_path = graph_path.parent.parent / 'metadata.json'
        meta = json.loads(meta_path.read_text()) if meta_path.exists() else {}
        records.append(GraphRecord(disease, variant, str(graph_path), source_ids, seeds, g, meta))
    if not records:
        raise ValueError('Manifest has no graphs')
    seen = set()
    for g in records:
        tag = (g.disease, g.variant)
        if tag in seen:
            raise ValueError(f'Duplicate disease/variant: {tag}')
        seen.add(tag)
    return records


def discover(root, output_manifest=None):
    """Automatically import old .../<experiment>/<disease>/<ppr|semantic|hybrid>/graph.graphml outputs."""
    root = Path(root)
    rows = []
    for path in sorted(root.rglob('graph.graphml')):
        if path.parent.name not in ('ppr', 'semantic', 'hybrid'):
            continue
        disease = path.parent.parent.name
        if disease not in DISEASES:
            continue
        variant = f'{path.parent.parent.parent.name}/{path.parent.name}'
        rows.append({'disease': disease, 'variant': variant, 'graphml': str(path.resolve()), 'seeds_file': '', 'extraction_source_ids': ''})
    if not rows:
        raise ValueError(f'No matching graphs under {root}')
    manifest = Path(output_manifest) if output_manifest is not None else Path('generated_graph_manifest.csv')
    write_csv(manifest, rows, ['disease', 'variant', 'graphml', 'seeds_file', 'extraction_source_ids'])
    return manifest
