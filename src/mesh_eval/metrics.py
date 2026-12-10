from __future__ import annotations
from collections import Counter, defaultdict
import math
import numpy as np
import networkx as nx
from scipy.stats import hypergeom
from .io import boolish,mesh_id

CHECK_TAGS={'D006801','D008297','D005260','D000328','D000368','D003141','D009369','D008875','D000369','D000370','D000371'}

def make_pubmed_reference(rows, disease, exclude_sources=(), min_count=2, top=250, major_only=False):
    """Article-level counts, after excluding held-out evaluation conflicts."""
    excluded=set(exclude_sources);by_term=defaultdict(set); article_set=set()
    for r in rows:
        if r['disease'] != disease:continue
        if ('pmid:'+r['pmid']) in excluded or r['pmid'] in excluded:continue
        mid=mesh_id(r['mesh_id'])
        if not mid or mid in CHECK_TAGS:continue
        if major_only and not boolish(r.get('major_topic')):continue
        article_set.add(r['pmid']);by_term[mid].add(r['pmid'])
    out=[]
    for mid,pmids in by_term.items():
        n=len(pmids)
        if n>=min_count:
            out.append({'mesh_id':mid,'weight':math.log1p(n),'count':n,
                        'article_fraction':n/max(1,len(article_set)),'source_ids':{'pmid:'+p for p in pmids}})
    out.sort(key=lambda r:(-r['count'],r['mesh_id']))
    return out[:top] if top>0 else out, len(article_set)

def coverage(node_ids, reference, seed_ids=(), catalog=None):
    """Recall of a *selected* reference, not clinical precision."""
    seeds=set(seed_ids)
    ref=[r for r in reference if not catalog or r['mesh_id'] in catalog]
    hit=[r for r in ref if r['mesh_id'] in node_ids]
    w=sum(float(r.get('weight',1)) for r in ref)
    no_seed=[r for r in ref if r['mesh_id'] not in seeds]
    hit_ns=[r for r in no_seed if r['mesh_id'] in node_ids]
    return {'reference_total':len(reference),'reference_representable':len(ref),
            'reference_unmapped':len(reference)-len(ref),
            'hits':len(hit),'recall':len(hit)/len(ref) if ref else None,
            'weighted_recall':sum(float(r.get('weight',1)) for r in hit)/w if w else None,
            'recall_excluding_seeds':len(hit_ns)/len(no_seed) if no_seed else None,
            'hits_excluding_seeds':len(hit_ns),'reference_excluding_seeds':len(no_seed),
            'hit_ids':sorted(r['mesh_id'] for r in hit),'missing_ids':sorted(r['mesh_id'] for r in ref if r not in hit)}

def graph_stats(graph,seed_ids,catalog=None,degree_cache=None,connector_ids=None):
    g=graph; und=nx.Graph(g); n=len(g); es=g.number_of_edges()
    cc=list(nx.connected_components(und)) if n else []
    seed_set=set(seed_ids)&set(g.nodes)
    seed_component=set()
    for part in cc:
        if seed_set & part:seed_component.update(part)
    by_rel=Counter(str(e.get('relation') or str(e.get('predicate_uri','')).rsplit('#',1)[-1])
                   for _,_,e in g.edges(data=True))
    connector_ids=set(connector_ids or ())
    by_origin=Counter()
    for u,a in g.nodes(data=True):
        if boolish(a.get('is_seed')) or u in seed_ids:orig='seed'
        elif u in connector_ids or boolish(a.get('is_connection_node')):orig='connector'
        elif boolish(a.get('from_semantic')) and boolish(a.get('from_ppr')):orig='both'
        elif boolish(a.get('from_semantic')):orig='semantic'
        elif boolish(a.get('from_ppr')):orig='ppr'
        else:orig='unknown'
        by_origin[orig]+=1
    de=dict(und.degree());connector=[u for u,a in g.nodes(data=True) if u in connector_ids or boolish(a.get('is_connection_node'))]
    full_degrees=[degree_cache[u] for u in connector if degree_cache and u in degree_cache]
    return {'nodes':n,'edges':es,'descriptor_nodes':sum(x.startswith('D') for x in g.nodes),
            'scr_nodes':sum(x.startswith('C') for x in g.nodes),
            'weak_components':len(cc),'largest_component_fraction':max((len(x) for x in cc),default=0)/n if n else 0,
            'seed_connected_fraction':len(seed_component)/n if n else 0,'seed_nodes_in_graph':len(seed_set),
            'node_origins':dict(by_origin),'relations':dict(by_rel),
            'avg_degree':sum(de.values())/n if n else 0,
            'max_degree':max(de.values(),default=0),
            'connector_fraction':len(connector)/n if n else 0,
            'connector_full_degree_mean':float(np.mean(full_degrees)) if full_degrees else None,
            'is_dag':nx.is_directed_acyclic_graph(nx.DiGraph(g)),
            'max_weak_component':max((len(x) for x in cc),default=0)}

def enrichment(graph_nodes, ref, universe, seeds=()):
    """Hypergeometric test for descriptors; report as a *uniform-null* diagnostic."""
    eligible=set(universe)-set(seeds)
    v=set(graph_nodes)&eligible; r={x['mesh_id'] for x in ref}&eligible
    N=len(eligible); K=len(r); n=len(v); k=len(v&r)
    return {'N':N,'K':K,'n':n,'k':k,
            'fold':(k/n)/(K/N) if N and n and K else None,
            'p_uniform':float(hypergeom.sf(k-1,N,K,n)) if N and K and n else None}

def jaccard(a,b):
    a=set(a);b=set(b);return len(a&b)/len(a|b) if a|b else 1.

def bootstrap_mean(values, rng, nrep=1000):
    arr=np.asarray(values,dtype=float)
    if not len(arr):return (None,None,None)
    means=np.mean(rng.choice(arr,size=(nrep,len(arr)),replace=True),axis=1)
    return float(np.mean(arr)),float(np.quantile(means,.025)),float(np.quantile(means,.975))

def benign_rdf_integrity(graph,store):
    """Validate original directed RDF edges and explicitly skip derived navigation edges.

    v9 projection/tree edges are not original RDF subject-predicate-object
    assertions.  They are validated through their evidence records instead.
    """
    from pyoxigraph import NamedNode
    n_ok=0;bad=[];uncheckable=[];derived_skipped=[]
    for u,v,attr in graph.edges(data=True):
        if boolish(attr.get('derived')) or str(attr.get('in_original_rdf','')).strip().lower() in ('0','false','no'):
            derived_skipped.append((u,attr.get('relation',''),v));continue
        p=attr.get('predicate_uri','')
        uria=graph.nodes[u].get('uri');urib=graph.nodes[v].get('uri')
        if not (str(p).startswith('http') and uria and urib):
            uncheckable.append((u,p,v));continue
        ok=next(store.quads_for_pattern(NamedNode(str(uria)),NamedNode(str(p)),NamedNode(str(urib)),None),None)
        if ok is None:bad.append((u,p,v))
        else:n_ok+=1
    return {'valid_directed_triples':n_ok,'invalid_directed_triples':len(bad),
            'uncheckable_triples':len(uncheckable),'derived_triples_skipped':len(derived_skipped),
            'examples_invalid':bad[:30],'examples_uncheckable':uncheckable[:15],
            'examples_derived_skipped':derived_skipped[:15]}
