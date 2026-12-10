"""Association scores from *query-conditioned* PubMed cohorts, not causal links."""
from __future__ import annotations
from collections import defaultdict
import math
from .io import mesh_id

def literature_log_odds(rows, disease, excluded=()):
    """Disease-vs-other-disease MeSH co-indexing log odds with Haldane smoothing.

    This is a *contrast between two disease-query cohorts*, not a PubMed-wide
    probability or an unbiased global NPMI estimate.
    """
    blocked=set(excluded)
    by_cohort=defaultdict(lambda:defaultdict(set))
    for r in rows:
        src='pmid:'+r['pmid']
        if src in blocked or r['pmid'] in blocked:continue
        mid=mesh_id(r.get('mesh_id',''))
        if mid:by_cohort[r['disease']][r['pmid']].add(mid)
    d1=disease
    rivals=[k for k in by_cohort if k!=d1 and k in ('pulmonary_embolism','myocardial_infarction')]
    if not rivals or d1 not in by_cohort:return {},{'cohort_counts':{},'overlap_pmids':0}
    d2=rivals[0];a=by_cohort[d1];b=by_cohort[d2]
    common=set(a)&set(b)
    # Exclude articles included in both disease cohorts for independent contrast.
    a={k:v for k,v in a.items() if k not in common};b={k:v for k,v in b.items() if k not in common}
    A=len(a);B=len(b)
    if A==0 or B==0:return {},{'cohort_counts':{d1:A,d2:B},'overlap_pmids':len(common)}
    ca=defaultdict(int);cb=defaultdict(int)
    for terms in a.values():
        for t in terms:ca[t]+=1
    for terms in b.values():
        for t in terms:cb[t]+=1
    scores={}
    for mid in ca.keys()|cb.keys():
        p=(ca[mid]+.5)/(A-ca[mid]+.5)
        q=(cb[mid]+.5)/(B-cb[mid]+.5)
        scores[mid]={'own_articles':ca[mid],'other_articles':cb[mid],
                     'own_fraction':ca[mid]/A,'other_fraction':cb[mid]/B,
                     'log_odds_own_vs_other':math.log(p/q)}
    return scores,{'cohort_counts':{d1:A,d2:B},'overlap_pmids':len(common),
                   'warning':'Two disease-conditioned cohorts; not a general-population estimate or relationship assertion.'}
