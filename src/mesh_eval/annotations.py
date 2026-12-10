from __future__ import annotations
from collections import defaultdict,Counter
import numpy as np
from .io import read_csv,write_csv,boolish
from .metrics import bootstrap_mean

def origin(a,mid,seeds):
    if mid in seeds or boolish(a.get('is_seed')):return 'seed'
    if boolish(a.get('is_connection_node')):return 'connector'
    if boolish(a.get('from_ppr')) and boolish(a.get('from_semantic')):return 'both'
    if boolish(a.get('from_semantic')):return 'semantic'
    if boolish(a.get('from_ppr')):return 'ppr'
    return 'unknown'

def sample_annotation_template(graphs,n_per_origin=20,random_seed=42):
    """Sample unique (disease, mesh_id) records, with provenance and blind relevance fields."""
    rng=np.random.default_rng(random_seed);out=[]
    for gr in graphs:
        buckets=defaultdict(list)
        for node,a in gr.graph.nodes(data=True):
            group=origin(a,node,gr.seed_ids)
            if group=='seed':continue
            buckets[group].append((node,a))
        for group,items in sorted(buckets.items()):
            idx=rng.choice(len(items),size=min(n_per_origin,len(items)),replace=False)
            for i in idx:
                mid,attr=items[int(i)]
                out.append({'disease':gr.disease,'variant':gr.variant,'mesh_id':mid,
                            'label':attr.get('label',''),'origin':group,
                            'relevance_0_1_2':'','clinical_dimension':'','evidence':'',
                            'rater_id':'','comments':''})
    return out

def cohen_kappa(a,b):
    """Unweighted Cohen's kappa for two raters rating same matched nodes."""
    if not a:return None
    classes=(0,1,2)
    po=sum(x==y for x,y in zip(a,b))/len(a)
    n=len(a);pa=Counter(a);pb=Counter(b)
    pe=sum(pa[k]*pb[k] for k in classes)/(n*n)
    return (po-pe)/(1-pe) if pe<1 else (1.0 if po==1 else None)

def score_annotation_csv(path,random_seed=42):
    rows=read_csv(path);groups=defaultdict(list);pairs=defaultdict(dict)
    for r in rows:
        rating=r.get('relevance_0_1_2','').strip()
        if rating not in ('0','1','2'):continue
        key=(r['disease'],r.get('variant',''),r.get('origin','unknown'))
        groups[key].append(int(rating))
        key2=(r['disease'],r.get('variant',''),r['mesh_id'])
        if r.get('rater_id','').strip():pairs[key2][r['rater_id'].strip()]=int(rating)
    rng=np.random.default_rng(random_seed);scores=[]
    for key,values in sorted(groups.items()):
        mean,lo,hi=bootstrap_mean([v/2 for v in values],rng)
        scores.append(dict(zip(['disease','variant','origin'],key),n=len(values),
                           relevance_mean=mean,bootstrap_ci_low=lo,bootstrap_ci_high=hi,
                           fraction_direct=sum(v==2 for v in values)/len(values),
                           fraction_related=sum(v>=1 for v in values)/len(values)))
    rater_ids=sorted({rid for raters in pairs.values() for rid in raters})
    ka=None;nmatch=0
    if len(rater_ids)==2:
        ar=[];br=[]
        for ratings in pairs.values():
            if all(r in ratings for r in rater_ids):
                ar.append(ratings[rater_ids[0]]);br.append(ratings[rater_ids[1]])
        nmatch=len(ar);ka=cohen_kappa(ar,br)
    return scores,{'rater_ids':rater_ids,'cohen_kappa':ka,'paired_samples':nmatch,
                   'notice':'Bootstrap CI assumes sample rows are independently sampled; report stratified sampling design.'}

def sample_path_template(graphs,per_graph=30,random_seed=42,max_path_nodes=15):
    """Review paths to retrieved semantic nodes, preserving original RDF arrows.

    These are shortest paths in exported graph (may differ from *original* BFS
    connector paths if induced edges were added after connection).
    """
    import networkx as nx
    rng=np.random.default_rng(random_seed)
    out=[]
    for gr in graphs:
        g=gr.graph;und=nx.Graph(g)
        seeds=sorted(set(gr.seed_ids)&set(g.nodes))
        if not seeds:continue
        source=seeds[0]
        candidates=[u for u,a in g.nodes(data=True) if u!=source and boolish(a.get('from_semantic'))]
        if not candidates:continue
        idx=rng.choice(len(candidates),size=min(per_graph,len(candidates)),replace=False)
        for ix in idx:
            target=candidates[int(ix)]
            try:path=nx.shortest_path(und,source,target)
            except nx.NetworkXNoPath:continue
            if len(path)>max_path_nodes:continue
            segments=[];relations=[]
            for u,v in zip(path,path[1:]):
                if g.has_edge(u,v):
                    key=min(g[u][v]);a=g[u][v][key];rel=str(a.get('relation','related'))
                    segments.append(f'{u} --{rel}--> {v}')
                else:
                    key=min(g[v][u]);a=g[v][u][key];rel=str(a.get('relation','related'))
                    segments.append(f'{u} <--{rel}-- {v}')
                relations.append(rel)
            out.append({'disease':gr.disease,'variant':gr.variant,'mesh_id':target,
                        'target_label':g.nodes[target].get('label',''),
                        'shortest_path_hops':len(path)-1,'path': ' | '.join(segments),
                        'relations':';'.join(relations),
                        'relevance_0_1_2':'','clinical_dimension':'',
                        'evidence':'','rater_id':'','comments':''})
    return out
