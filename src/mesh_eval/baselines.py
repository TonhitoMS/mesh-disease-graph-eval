"""Controls for graph size and MeSH type/degree; connected budget curves."""
from __future__ import annotations
from collections import defaultdict
import math
import numpy as np
import networkx as nx
from .metrics import coverage

def category(record):
    cats=record.get('categories',[])
    if isinstance(cats,str):
        cats=[c.strip() for c in cats.split(';') if c.strip()]
    return sorted(cats)[0] if cats else '?'

def group_key(node,catalog,degree=None,method='uniform'):
    cat=category(catalog.get(node,{}))
    if method=='uniform':return ('all',)
    if method=='category':return (cat,)
    if method=='category_degree':
        if degree is None:raise ValueError('Degree-matched baseline requires degree cache')
        return (cat, int(math.log2(1+max(0,degree.get(node,0)))))
    raise ValueError(method)

def null_recall_distribution(graph_nodes,reference,catalog,seeds=(),method='category',degree=None,
                             replicates=500,random_seed=42):
    """Stratified size-matched random concept sets. Graph connectivity is NOT preserved."""
    if method=='category_degree' and degree is None:raise ValueError('degree cache required')
    seeds=set(seeds)
    universe=set(catalog)-seeds
    observed=set(graph_nodes)&universe
    reference_ids={r['mesh_id'] for r in reference}&universe
    obs=len(observed&reference_ids)/len(reference_ids) if reference_ids else None
    rng=np.random.default_rng(random_seed)
    pools=defaultdict(list)
    for u in sorted(universe):pools[group_key(u,catalog,degree,method)].append(u)
    need=defaultdict(int)
    for u in observed:need[group_key(u,catalog,degree,method)]+=1
    distribution=[];fallback_replicates=0
    for _ in range(replicates):
        sample=set();fallback=False
        for k,number in sorted(need.items()):
            pool=pools.get(k,[])
            if len(pool)>=number:
                sample.update(rng.choice(pool,size=number,replace=False).tolist())
            else:
                sample.update(pool);fallback=True
        if len(sample)<len(observed):
            # Mark approximation: this replicate is relaxed vs requested matching.
            remain=sorted(universe-sample)
            n=min(len(observed)-len(sample),len(remain))
            sample.update(rng.choice(remain,size=n,replace=False).tolist())
        if fallback:fallback_replicates+=1
        distribution.append(len(sample&reference_ids)/len(reference_ids) if reference_ids else 0.)
    avg=float(np.mean(distribution)) if distribution else None
    return {'method':method,'n_graph_descriptors':len(observed),
            'reference_size':len(reference_ids),'observed_recall_excluding_seeds':obs,
            'null_mean':avg,'null_std':float(np.std(distribution)) if distribution else None,
            'null_p_empirical':(1+sum(r >= obs-1e-12 for r in distribution))/(1+replicates) if obs is not None else None,
            'null_q025':float(np.quantile(distribution,.025)) if distribution else None,
            'null_q975':float(np.quantile(distribution,.975)) if distribution else None,
            'n_replicates':replicates,'relaxed_match_replicates':fallback_replicates,
            'notice':'Random selections match size and requested strata, NOT connectivity or extraction constraints.'}

def score_node(attr,mode):
    def f(name):
        try: return max(0.,float(attr.get(name,0) or 0))
        except (ValueError,TypeError):return 0.
    if mode=='ppr':return f('ppr_score')
    if mode=='semantic':return f('semantic_score')
    if mode=='combined':return f('ppr_score')+f('semantic_score')
    raise ValueError(mode)

def connected_prefixes(graph,seed_ids,methods=('ppr','semantic','combined','random'),
                       budgets=(10,25,50,75,100,150,200),rng_seed=42):
    """Grow connected node subsets from one disease anchor using edges of the *existing* graph.
    This is a controlled node-ranking baseline, not new MeSH retrieval or refitting PPR.
    """
    und=nx.Graph(graph)
    seeds=sorted(set(seed_ids)&set(und))
    if not seeds:return []
    anchor=seeds[0]
    connected=nx.node_connected_component(und,anchor)
    rng=np.random.default_rng(rng_seed)
    rows=[]
    for method in methods:
        chosen={anchor}; frontier=set(und.neighbors(anchor)) & connected
        ranks={n:float(rng.random()) for n in connected} if method=='random' else {}
        snapshots={1:set(chosen)}
        max_size=min(max(budgets,default=0),len(connected))
        while len(chosen)<max_size and frontier:
            if method=='random':pick=max(frontier,key=lambda n:(ranks[n],n))
            else:pick=max(frontier,key=lambda n:(score_node(graph.nodes[n],method),n))
            chosen.add(pick);frontier.remove(pick);frontier.update(set(und.neighbors(pick))&connected-chosen)
            if len(chosen) in budgets:snapshots[len(chosen)]=set(chosen)
        for budget in budgets:
            nodes=snapshots.get(budget)
            if nodes is not None:
                rows.append({'method':method,'budget':budget,'selected':nodes,
                             'connected':nx.is_connected(und.subgraph(nodes))})
    return rows
