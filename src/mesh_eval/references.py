"""Reference vocabularies from independent annotated clinical guidelines."""
from __future__ import annotations
from collections import defaultdict
from .io import read_csv,mesh_id

def guideline_reference(rows, disease, source_ids=(), role='test',catalog=None):
    """Use only held-out annotations and omit evidence from extraction documents."""
    blocked=set(source_ids);found=[];excluded=[];unmapped=[]
    for r in rows:
        if r.get('disease','').strip()!=disease:continue
        if r.get('role','test').strip().lower()!=role:continue
        src=r.get('source_id','').strip()
        if src and src in blocked:
            excluded.append(r);continue
        if r.get('used_for_extraction','').strip().lower() in ('1','yes','true'):
            excluded.append(r);continue
        mid=mesh_id(r.get('mesh_id'))
        if not mid:
            unmapped.append(r);continue
        category=(r.get('category') or 'unspecified').strip()
        try:w=float(r.get('weight') or 1)
        except ValueError:raise ValueError(f'Invalid guideline reference weight for {mid}')
        if not 0<w<=100:raise ValueError(f'Reference weight out of range (0,100] for {mid}')
        found.append({'mesh_id':mid,'weight':w,'category':category,'source_id':src,
                      'source_ids':{src} if src else set()})
    merged={}
    for r in found:
        key=(r['mesh_id'],r['category'])
        if key not in merged:merged[key]=r
        else:
            merged[key]['weight']=max(r['weight'],merged[key]['weight'])
            merged[key]['source_ids'].update(r['source_ids'])
    result=list(merged.values())
    return result,{'raw_heldout_annotations':len(found),'excluded_for_leakage':len(excluded),
                   'unmapped_annotations':len(unmapped),'missing_in_catalog':sum(r['mesh_id'] not in catalog for r in result) if catalog else None,
                   'warning':'Unknown source_ids cannot be verified as independent. Record source IDs for guideline-derived seeds.'}

def category_references(reference):
    groups=defaultdict(list)
    for r in reference: groups[r.get('category','unspecified')].append(r)
    return groups
