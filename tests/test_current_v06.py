import csv
import json
import subprocess
import os
import sys
import tempfile
import unittest
from pathlib import Path


def write_csv(path, rows, fields):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('w', newline='', encoding='utf-8') as f:
        w=csv.DictWriter(f, fieldnames=fields); w.writeheader(); w.writerows(rows)


def make_stage_graph(path, nodes, edges):
    write_csv(path/'nodes.csv', [{'node_id':i,'mesh_id':m,'uri':f'http://id.nlm.nih.gov/mesh/2026/{m}'} for i,m in enumerate(nodes)], ['node_id','mesh_id','uri'])
    idx={m:str(i) for i,m in enumerate(nodes)}
    rows=[]
    for i,(a,b,rel,derived,original) in enumerate(edges):
        rows.append({'edge_id':f'e{i}','source':idx[a],'target':idx[b],'source_uri':f'http://id.nlm.nih.gov/mesh/2026/{a}','target_uri':f'http://id.nlm.nih.gov/mesh/2026/{b}','relation':rel,'predicate_uri':f'http://id.nlm.nih.gov/mesh/vocab#{rel}' if not rel.endswith('_projected') and rel!='tree_parent' else '', 'derived':derived,'in_original_rdf':original})
    write_csv(path/'edges.csv', rows, ['edge_id','source','target','source_uri','target_uri','relation','predicate_uri','derived','in_original_rdf'])


class CurrentV06Tests(unittest.TestCase):
    def test_end_to_end_current_reporting_fixes(self):
        with tempfile.TemporaryDirectory() as td:
            td=Path(td); root=td/'results'; run=root/'mi_all'
            (run/'04_seeds').mkdir(parents=True)
            (run/'04_seeds'/'seeds.json').write_text(json.dumps([{'mesh_id':'D009203'},{'mesh_id':'D000001'}]))
            make_stage_graph(run/'05_ppr', ['D009203','D000001','D000002'], [
                ('D009203','D000001','broaderDescriptor',0,1),
                ('D009203','D000001','tree_parent',1,0),
                ('D000001','D000002','preferredMappedTo_projected',1,0),
            ])
            (run/'05_ppr'/'metadata.json').write_text(json.dumps({
                'stage':'ppr','disease_id':'D009203','hierarchy':'both','requested_associations':['seeAlso','preferredMappedTo'],
                'associations':['seeAlso'],'mode':'joint','seed_weights':'uniform','hops':2,'topk':2000,'alpha':0.15,
                'engine':'extended_descriptor_projection_v9','projection_max_degree':200,'skipped_hubs':120,
            }))
            (run/'05_ppr'/'relation_policy.json').write_text(json.dumps({
                'direct_original_rdf_relations':['seeAlso'],'scr_projection_relations':['preferredMappedTo'],
                'qualifier_projection_relations':['allowableQualifier','broaderQualifier'],
            }))
            (run/'05_ppr'/'relation_evidence.json').write_text(json.dumps([
                {'edge_id':'e2','relation':'preferredMappedTo_projected','derived':1,'source_triples':[
                    ['http://id.nlm.nih.gov/mesh/2026/D000001','http://id.nlm.nih.gov/mesh/vocab#preferredMappedTo','http://id.nlm.nih.gov/mesh/2026/C1'],
                    ['http://id.nlm.nih.gov/mesh/2026/C1','http://id.nlm.nih.gov/mesh/vocab#preferredMappedTo','http://id.nlm.nih.gov/mesh/2026/D000002'],
                ]}
            ]))
            (run/'05_ppr'/'expansion_log.json').write_text(json.dumps({'skipped_hub_details':[{'kind':'allowableQualifier','resource':'Q1','descriptor_degree':500,'projection_max_degree':200}]}))
            (run/'06_semantic').mkdir(); write_csv(run/'06_semantic'/'semantic_ranked.csv',[{'mesh_id':'D000003'}],['mesh_id'])
            make_stage_graph(run/'07_connected', ['D009203','D000001','D000002','D000003','D000004'], [
                ('D009203','D000001','broaderDescriptor',0,1),
                ('D009203','D000001','tree_parent',1,0),
                ('D000001','D000002','preferredMappedTo_projected',1,0),
                ('D000002','D000003','seeAlso',0,1),
                ('D000003','D000004','seeAlso',0,1),
            ])
            (run/'pipeline_manifest.json').write_text(json.dumps({'configuration':{
                'disease_id':'D009203','guideline':'/tmp/guideline.pdf','seed_method':'all','max_seeds':25,
                'hierarchy':'both','associations':['seeAlso','preferredMappedTo'],'ppr_engine':'auto','ppr_engine_resolved':'extended',
                'ppr_damping_factor':0.85,'ppr_restart_probability':0.15,'semantic_mode':'global','semantic_query':'guideline',
                'semantic_model':'FremyCompany/BioLORD-2023-M','connect_method':'weighted','max_hops':6,'max_visited':200000,
                'ner_mode':'gazetteer','semantic_link':False,
            }}))
            catalog=td/'catalog.jsonl'
            with catalog.open('w') as f:
                for m in ['D009203','D000001','D000002','D000003','D000004']:
                    f.write(json.dumps({'mesh_id':m,'label':m,'categories':['C']})+'\n')
            out=td/'eval'
            cmd=[sys.executable,'-m','mesh_eval.cli','evaluate','--current-results-root',str(root),'--catalog',str(catalog),'--current-graph-stage','connected','--no-plots','--output',str(out)]
            env=os.environ.copy(); env['PYTHONPATH']=str(Path(__file__).resolve().parents[1]/'src') + (os.pathsep + env['PYTHONPATH'] if env.get('PYTHONPATH') else '')
            cp=subprocess.run(cmd,capture_output=True,text=True,env=env)
            self.assertEqual(cp.returncode,0,cp.stdout+'\n'+cp.stderr)
            overview=list(csv.DictReader((out/'overview.csv').open()))[0]
            self.assertEqual(overview['connector_count'],'1')
            self.assertEqual(overview['connector_count_source'],'stage_difference')
            self.assertEqual(overview['projection_evidence_checked'],'0')
            self.assertEqual(overview['projection_invalid_evidence_edges'],'')
            self.assertEqual(overview['projection_uncheckable_evidence_edges'],'')
            self.assertEqual(overview['projection_not_checked_evidence_edges'],'1')
            exp=list(csv.DictReader((out/'current_experiments.csv').open()))[0]
            self.assertEqual(exp['seed_method'],'all')
            self.assertEqual(exp['k'],'')
            self.assertEqual(exp['selected_seed_count'],'2')
            self.assertEqual(exp['hops'],'2')
            self.assertEqual(exp['ppr_topk'],'2000')
            hub=list(csv.DictReader((out/'v9_projection_hub_summary.csv').open()))[0]
            self.assertEqual(hub['skipped_hubs_total'],'120')
            self.assertEqual(hub['logged_hub_rows'],'1')
            self.assertEqual(hub['hub_log_complete'],'0')
            overlap=list(csv.DictReader((out/'hierarchy_edge_overlap.csv').open()))[0]
            self.assertEqual(overlap['directed_pair_jaccard'],'1.0')
            self.assertEqual(overlap['possible_duplicate_hierarchy_weighting'],'1')
            # Optional empty outputs retain their scientific schema, never `value`.
            self.assertEqual((out/'clinical_dimensions.csv').read_text().splitlines()[0], 'disease,variant,category,reference_count,unmapped,hits,recall,weighted_recall')
            status=list(csv.DictReader((out/'evaluation_status.csv').open()))
            p={r['analysis']:r['status'] for r in status}
            self.assertEqual(p['projection_evidence_integrity'],'not_checked')
            meta=json.loads((out/'run_metadata.json').read_text())
            self.assertEqual(meta['store'],'')
            self.assertFalse(meta['strict_integrity'])
            self.assertFalse(meta['rdf_integrity_enabled'])
            self.assertFalse(meta['projection_evidence_integrity_enabled'])

    def test_run_metadata_records_store_and_strict_integrity(self):
        from types import SimpleNamespace
        from mesh_eval.cli import build_run_metadata
        with tempfile.TemporaryDirectory() as td:
            td=Path(td)
            store=td/'mesh_store'; store.mkdir()
            catalog=td/'catalog.jsonl'; catalog.write_text('')
            args=SimpleNamespace(
                store=str(store), strict_integrity=True, current_results_root=str(td/'results'),
                current_graph_stage='connected', current_source_map=None, catalog=str(catalog),
                pubmed=None, guidelines=None, min_article_count=2, top_reference=250,
                guideline_role='test', degree_cache=None, holdout_seeds=None, random_seed=42,
            )
            meta=build_run_metadata(args,manifest=None,is_current=True)
            self.assertEqual(meta['store'],str(store.resolve()))
            self.assertTrue(meta['strict_integrity'])
            self.assertTrue(meta['rdf_integrity_enabled'])
            self.assertTrue(meta['projection_evidence_integrity_enabled'])

    def test_hub_details_recovered_from_ppr_metadata_and_deduplicated(self):
        from types import SimpleNamespace
        from mesh_eval.v9 import projection_hub_rows
        with tempfile.TemporaryDirectory() as td:
            td=Path(td); run=td/'mi_x'; (run/'05_ppr').mkdir(parents=True)
            detail={
                'kind':'allowableQualifier',
                'resource':'http://id.nlm.nih.gov/mesh/2026/Q000145',
                'descriptor_degree':25540,
                'projection_max_degree':200,
                'reason':'projection_max_degree',
            }
            # Current extraction layout: detail sample is retained in metadata.
            (run/'05_ppr'/'metadata.json').write_text(json.dumps({
                'projection_max_degree':200,
                'skipped_hubs':120134,
                'projection_diagnostics':{'skipped_hub_details':[detail]},
            }))
            # If another sidecar repeats the same record, evaluator must not
            # double count it.
            (run/'05_ppr'/'expansion_log.json').write_text(json.dumps({
                'skipped_hub_details':[detail]
            }))
            gr=SimpleNamespace(
                disease='myocardial_infarction', variant='mi_x',
                meta={'run_root':str(run),'ppr_metadata':{'projection_max_degree':200},'config':{}},
            )
            rows=projection_hub_rows(gr)
            self.assertEqual(len(rows),1)
            self.assertEqual(rows[0]['kind'],'allowableQualifier')
            self.assertEqual(rows[0]['resource'],detail['resource'])
            self.assertEqual(rows[0]['descriptor_degree'],25540)
            self.assertEqual(rows[0]['projection_max_degree'],200)

if __name__=='__main__': unittest.main()
