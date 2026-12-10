import json
from pathlib import Path
import tempfile
import unittest
import networkx as nx

from mesh_eval.current import discover_current, current_stage_sets

class CurrentAdapterTests(unittest.TestCase):
    def test_discovers_current_run_and_infers_sources(self):
        with tempfile.TemporaryDirectory() as t:
            root=Path(t)/'results'; run=root/'pe_textrank_k25'
            upstream=root/'_upstream'/'pe'
            (run/'07_connected').mkdir(parents=True)
            (run/'04_seeds').mkdir(parents=True)
            (run/'05_ppr').mkdir(parents=True)
            (run/'06_semantic').mkdir(parents=True)
            (upstream/'01_ingest').mkdir(parents=True)
            (upstream/'03_link').mkdir(parents=True)
            (upstream/'02_ner').mkdir(parents=True)
            (upstream/'01_ingest'/'passages.json').write_text(json.dumps([
                {'source':'/guidelines/PE.pdf','page':1,'index':0,'text':'x'}
            ]))
            (upstream/'03_link'/'linked_mentions.json').write_text(json.dumps([
                {'mesh_id':'D011655','link_method':'exact_preferred_label'}
            ]))
            g=nx.MultiDiGraph()
            g.add_node('0',mesh_id='D011655',is_seed='1')
            g.add_node('1',mesh_id='D000001',from_ppr='1')
            g.add_edge('0','1',relation='seeAlso')
            nx.write_graphml(g,run/'07_connected'/'graph.graphml')
            (run/'04_seeds'/'seeds.json').write_text(json.dumps([{'mesh_id':'D011655'}]))
            (run/'05_ppr'/'nodes.csv').write_text('node_id,mesh_id\n0,D011655\n1,D000001\n')
            (run/'06_semantic'/'semantic_ranked.json').write_text(json.dumps([{'mesh_id':'D000001'}]))
            (run/'pipeline_manifest.json').write_text(json.dumps({'configuration':{
                'disease_id':'D011655','shared_upstream':str(upstream),
                'seed_method':'textrank','max_seeds':25,'hierarchy':'both','associations':'seeAlso',
                'ppr_mode':'joint','ppr_damping_factor':0.85}}))
            graphs,audit=discover_current(root)
            self.assertEqual(len(graphs),1)
            gr=graphs[0]
            self.assertEqual(gr.disease,'pulmonary_embolism')
            self.assertIn('D011655',gr.seed_ids)
            self.assertEqual(gr.source_ids,{'guideline:/guidelines/PE.pdf'})
            sets=current_stage_sets(gr)
            self.assertEqual(sets['ppr'],{'D011655','D000001'})
            self.assertEqual(sets['semantic'],{'D000001'})
            self.assertEqual(sets['connector_or_other'],set())
            self.assertTrue(audit[0]['source_ids_inferred'])

if __name__=='__main__':unittest.main()
