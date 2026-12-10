import json
from pathlib import Path
import sys
import tempfile
import unittest
import networkx as nx
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src'))
from mesh_eval.metrics import coverage,enrichment,make_pubmed_reference,graph_stats,benign_rdf_integrity
from mesh_eval.io import mesh_id,load_graph,load_manifest,read_catalog
from mesh_eval.baselines import null_recall_distribution,connected_prefixes
from mesh_eval.references import guideline_reference
from mesh_eval.literature import literature_log_odds
from mesh_eval.pubmed import parse_pubmed_xml
from mesh_eval.annotations import cohen_kappa

class CoreTests(unittest.TestCase):
    def setUp(self):
        self.catalog={x:{'categories':['C']} for x in ('D011655','D000001','D000002','D000003','D000004')}
        self.g=nx.MultiDiGraph()
        self.g.add_node('D011655',mesh_id='D011655',is_seed=1)
        self.g.add_node('D000001',mesh_id='D000001',from_ppr=1,ppr_score=.3)
        self.g.add_node('D000002',mesh_id='D000002',from_semantic=1,semantic_score=.9)
        self.g.add_node('D000003',mesh_id='D000003',is_connection_node=1)
        self.g.add_edge('D011655','D000001',relation='broaderDescriptor')
        self.g.add_edge('D000001','D000003',relation='broaderDescriptor')
        self.g.add_edge('D000003','D000002',relation='seeAlso')
        self.ref=[{'mesh_id':'D000002','weight':3},{'mesh_id':'D000003','weight':1},{'mesh_id':'D000004','weight':1}]
    def test_uri(self):self.assertEqual(mesh_id('http://id.nlm.nih.gov/mesh/2026/D011655'),'D011655')
    def test_coverage(self):
        c=coverage(set(self.g),self.ref,{'D011655'},self.catalog)
        self.assertAlmostEqual(c['recall'],2/3)
        self.assertAlmostEqual(c['weighted_recall'],.8)
    def test_enrichment(self):
        r=enrichment(set(self.g),self.ref,set(self.catalog),{'D011655'})
        self.assertEqual(r['k'],2);self.assertEqual(r['N'],4)
    def test_stats(self):
        s=graph_stats(self.g,{'D011655'})
        self.assertEqual(s['weak_components'],1);self.assertEqual(s['node_origins']['connector'],1)
    def test_null(self):
        a=null_recall_distribution(set(self.g),self.ref,self.catalog,{'D011655'},'category',replicates=31,random_seed=123)
        b=null_recall_distribution(set(self.g),self.ref,self.catalog,{'D011655'},'category',replicates=31,random_seed=123)
        self.assertEqual(a,b)
        self.assertIsNotNone(a['null_p_empirical'])
    def test_budget(self):
        rows=connected_prefixes(self.g,{'D011655'},budgets=[1,2,3,4],rng_seed=1)
        self.assertEqual(len(rows),16)
        self.assertTrue(all(r['connected'] for r in rows))
    def test_guide_leakage(self):
        rows=[{'disease':'pulmonary_embolism','mesh_id':'D000001','category':'diagnosis','role':'test','source_id':'guideline:a'},
              {'disease':'pulmonary_embolism','mesh_id':'D000002','category':'treatment','role':'test','source_id':'guideline:b'}]
        arr,info=guideline_reference(rows,'pulmonary_embolism',{'guideline:a'},catalog=self.catalog)
        self.assertEqual(info['excluded_for_leakage'],1)
        self.assertEqual([r['mesh_id'] for r in arr],['D000002'])
    def test_mapped_seed(self):
        self.assertAlmostEqual(cohen_kappa([0,1,2],[0,1,2]),1.)
    def test_pubmed_xml(self):
        xml=b'<PubmedArticleSet><PubmedArticle><MedlineCitation><PMID>123</PMID><Article><ArticleTitle>Test</ArticleTitle></Article><MeshHeadingList><MeshHeading><DescriptorName UI="D011655" MajorTopicYN="Y">Pulmonary Embolism</DescriptorName></MeshHeading></MeshHeadingList></MedlineCitation></PubmedArticle></PubmedArticleSet>'
        rows,articles=parse_pubmed_xml(xml,'pulmonary_embolism')
        self.assertEqual(rows[0]['mesh_id'],'D011655');self.assertEqual(rows[0]['major_topic'],1)
    def test_pubmed_leakage(self):
        rows=[{'disease':'pulmonary_embolism','pmid':'111','mesh_id':'D011655','major_topic':1},
              {'disease':'pulmonary_embolism','pmid':'222','mesh_id':'D000001','major_topic':1}]
        r,n=make_pubmed_reference(rows,'pulmonary_embolism',{'pmid:111'},min_count=1)
        self.assertEqual(n,1);self.assertEqual([x['mesh_id'] for x in r],['D000001'])
    def test_log_odds(self):
        rows=[{'disease':'pulmonary_embolism','pmid':'1','mesh_id':'D000001'},
              {'disease':'myocardial_infarction','pmid':'2','mesh_id':'D000002'}]
        scores,info=literature_log_odds(rows,'pulmonary_embolism')
        self.assertGreater(scores['D000001']['log_odds_own_vs_other'],0)
    def test_graphml_edge_direction(self):
        with tempfile.TemporaryDirectory() as t:
            path=Path(t)/'graph.graphml'
            g=nx.MultiDiGraph();g.add_node('0',mesh_id='D011655',uri='http://id.nlm.nih.gov/mesh/2026/D011655')
            g.add_node('1',mesh_id='D000001',uri='http://id.nlm.nih.gov/mesh/2026/D000001')
            g.add_edge('1','0',key='e0',relation='broaderDescriptor')
            nx.write_graphml(g,path)
            re=load_graph(path)
            self.assertTrue(re.has_edge('D000001','D011655'))
            self.assertFalse(re.has_edge('D011655','D000001'))

if __name__=='__main__':unittest.main()
