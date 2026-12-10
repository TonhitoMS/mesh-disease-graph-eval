#!/usr/bin/env python3
"""Create small synthetic graphs + references to smoke-test the evaluator offline."""
import csv,json
from pathlib import Path
import networkx as nx
root=Path(__file__).resolve().parents[1]/'demo'
root.mkdir(exist_ok=True)

def save_graph(disease,variant,seed,extra):
    out=root/'results'/variant/disease/'hybrid';out.mkdir(parents=True,exist_ok=True)
    g=nx.MultiDiGraph()
    g.add_node('0',mesh_id=seed,uri='http://id.nlm.nih.gov/mesh/2026/'+seed,
               label=disease,is_seed=1,from_ppr=1,from_semantic=1,is_connection_node=0,ppr_score=.5,semantic_score=.9)
    for i,(mid,rel,origin) in enumerate(extra,1):
        g.add_node(str(i),mesh_id=mid,uri='http://id.nlm.nih.gov/mesh/2026/'+mid,
                   label=f'Demo concept {mid}',is_seed=0,from_ppr=int(origin=='ppr'),
                   from_semantic=int(origin=='semantic'),is_connection_node=int(origin=='connector'),
                   ppr_score=.1/(i+1) if origin=='ppr' else 0.,semantic_score=.9/(i+1) if origin=='semantic' else 0.)
        g.add_edge(str(i-1),str(i),key=f'e{i}',relation=rel,predicate_uri='http://id.nlm.nih.gov/mesh/vocab#'+rel)
    nx.write_graphml(g,out/'graph.graphml')
    (out.parent/'metadata.json').write_text(json.dumps({'note':'synthetic demonstration, not real MeSH triples'}))
    return out/'graph.graphml'

pe=save_graph('pulmonary_embolism','demo_method','D011655',[('D012345','broaderDescriptor','ppr'),('D056789','seeAlso','connector'),('D011656','seeAlso','semantic')])
mi=save_graph('myocardial_infarction','demo_method','D009203',[('D012345','broaderDescriptor','ppr'),('D009204','seeAlso','semantic')])
for mid in ['D011655','D009203','D012345','D056789','D011656','D009204','D000001','D000002']:
    pass
with (root/'catalog.jsonl').open('w') as f:
    for mid in ['D011655','D009203','D012345','D056789','D011656','D009204','D000001','D000002']:
        f.write(json.dumps({'mesh_id':mid,'label':mid,'categories':['C'],'uri':'http://id.nlm.nih.gov/mesh/2026/'+mid})+'\n')

def write_csv(path,cols,rows):
    with path.open('w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=cols);w.writeheader();w.writerows(rows)
write_csv(root/'manifest.csv',['disease','variant','graphml','seeds_file','extraction_source_ids'],[
    {'disease':'pulmonary_embolism','variant':'demo_method/hybrid','graphml':str(pe),'extraction_source_ids':'guideline:pe_train'},
    {'disease':'myocardial_infarction','variant':'demo_method/hybrid','graphml':str(mi),'extraction_source_ids':'guideline:mi_train'},
])
write_csv(root/'guideline_test.csv',['disease','mesh_id','category','weight','source_id','role','used_for_extraction'],[
    {'disease':'pulmonary_embolism','mesh_id':'D011656','category':'diagnosis','weight':2,'source_id':'guideline:pe_holdout','role':'test','used_for_extraction':0},
    {'disease':'pulmonary_embolism','mesh_id':'D056789','category':'pathophysiology','weight':1,'source_id':'guideline:pe_train','role':'test','used_for_extraction':1},
    {'disease':'myocardial_infarction','mesh_id':'D009204','category':'treatment','weight':2,'source_id':'guideline:mi_holdout','role':'test','used_for_extraction':0},
])
rows=[]
for disease,lists in {'pulmonary_embolism':[['D011655','D012345','D011656'],['D011655','D011656'],['D011655','D056789'],['D011655','D000001']],
                      'myocardial_infarction':[['D009203','D009204'],['D009203','D009204'],['D009203','D012345'],['D009203','D000002']]}.items():
    for j,terms in enumerate(lists):
        for mid in terms:
            rows.append({'disease':disease,'pmid':disease[:2]+str(100+j),'source_id':'pmid:'+disease[:2]+str(100+j),
                         'mesh_id':mid,'descriptor_label':mid,'major_topic':1})
write_csv(root/'article_mesh.csv',['disease','pmid','source_id','mesh_id','descriptor_label','major_topic'],rows)
print(f'Created demo in {root}')
