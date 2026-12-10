import json
import sys
import tempfile
import types
import unittest
from pathlib import Path

from mesh_eval.store_stats import raw_store_stats, navigation_stats


class Term:
    def __init__(self, value):
        self.value = value
    def __str__(self):
        return self.value


class NamedNode(Term):
    pass


class Literal(Term):
    def __init__(self, value, language=None, datatype=None):
        super().__init__(value)
        self.language = language
        self.datatype = datatype


class DefaultGraph:
    value = ""
    def __str__(self):
        return ""


class Quad:
    def __init__(self, s, p, o, g=None):
        self.subject = s
        self.predicate = p
        self.object = o
        self.graph_name = g or DefaultGraph()


class FakeStore:
    QUADS = [
        Quad(NamedNode("http://id.nlm.nih.gov/mesh/2026/D1"), NamedNode("http://www.w3.org/1999/02/22-rdf-syntax-ns#type"), NamedNode("http://id.nlm.nih.gov/mesh/vocab#Descriptor")),
        Quad(NamedNode("http://id.nlm.nih.gov/mesh/2026/D2"), NamedNode("http://www.w3.org/1999/02/22-rdf-syntax-ns#type"), NamedNode("http://id.nlm.nih.gov/mesh/vocab#Descriptor")),
        Quad(NamedNode("http://id.nlm.nih.gov/mesh/2026/D1"), NamedNode("http://id.nlm.nih.gov/mesh/vocab#seeAlso"), NamedNode("http://id.nlm.nih.gov/mesh/2026/D2")),
        Quad(NamedNode("http://id.nlm.nih.gov/mesh/2026/D1"), NamedNode("http://id.nlm.nih.gov/mesh/vocab#prefLabel"), Literal("Example", language="en")),
    ]

    @classmethod
    def read_only(cls, path):
        return cls()

    def __len__(self):
        return len(self.QUADS)

    def quads_for_pattern(self, s, p, o, g):
        return iter(self.QUADS)


class StoreStatsTests(unittest.TestCase):
    def test_fast_mode_is_complete_inventory_without_typed_second_pass(self):
        fake_module = types.SimpleNamespace(Store=FakeStore)
        old = sys.modules.get('pyoxigraph')
        sys.modules['pyoxigraph'] = fake_module
        try:
            with tempfile.TemporaryDirectory() as t:
                out = Path(t) / 'stats'
                summary = raw_store_stats('/tmp/fake-store', out, analysis_mode='fast', progress_every=0)
                self.assertEqual(summary['total_rdf_quads'], 4)
                self.assertEqual(summary['scanned_rdf_quads'], 4)
                self.assertGreaterEqual(summary['predicate_count'], 3)
                self.assertGreaterEqual(summary['mesh_predicate_count'], 2)
                self.assertFalse(summary['typed_relation_analysis_run'])
                self.assertTrue((out / 'predicates.csv').exists())
                self.assertTrue((out / 'relation_inventory.csv').exists())
                self.assertTrue((out / 'term_kinds.csv').exists())
                typed = (out / 'typed_relation_counts.csv').read_text()
                self.assertIn('not_run', typed)
        finally:
            if old is None:
                sys.modules.pop('pyoxigraph', None)
            else:
                sys.modules['pyoxigraph'] = old

    def test_full_mode_analyzes_all_predicates_by_endpoint_type(self):
        fake_module = types.SimpleNamespace(Store=FakeStore)
        old = sys.modules.get('pyoxigraph')
        sys.modules['pyoxigraph'] = fake_module
        try:
            with tempfile.TemporaryDirectory() as t:
                out = Path(t) / 'stats'
                summary = raw_store_stats('/tmp/fake-store', out, analysis_mode='full', progress_every=0)
                self.assertTrue(summary['typed_relation_analysis_run'])
                self.assertGreater(summary['typed_relation_rows'], 0)
                typed = (out / 'typed_relation_counts.csv').read_text()
                self.assertIn('seeAlso', typed)
                self.assertIn('Descriptor', typed)
        finally:
            if old is None:
                sys.modules.pop('pyoxigraph', None)
            else:
                sys.modules['pyoxigraph'] = old

    def test_navigation_stats_for_current_run(self):
        with tempfile.TemporaryDirectory() as t:
            root = Path(t) / "results"
            run = root / "pe_frequency_k10"
            ppr = run / "05_ppr"
            ppr.mkdir(parents=True)
            (run / "pipeline_manifest.json").write_text(json.dumps({"configuration": {
                "disease_id": "D011655", "seed_method": "frequency", "max_seeds": 10,
                "hierarchy": "both", "associations": ["seeAlso", "mappedTo"],
                "ppr_engine_resolved": "extended"
            }}))
            (ppr / "nodes.csv").write_text("node_id,mesh_id\n0,D011655\n1,D000001\n")
            (ppr / "edges.csv").write_text(
                "edge_id,source,target,source_uri,target_uri,relation,derived,in_original_rdf\n"
                "e0,0,1,http://id.nlm.nih.gov/mesh/2026/D011655,http://id.nlm.nih.gov/mesh/2026/D000001,seeAlso,0,1\n"
            )
            (ppr / "metadata.json").write_text(json.dumps({
                "engine": "extended_descriptor_projection_v9",
                "requested_associations": ["seeAlso", "mappedTo"],
                "associations": ["seeAlso"],
                "hierarchy": "both"
            }))
            (ppr / "relation_policy.json").write_text(json.dumps({
                "direct_original_rdf_relations": ["seeAlso"],
                "scr_projection_relations": ["mappedTo"]
            }))
            with tempfile.TemporaryDirectory() as o:
                summary = navigation_stats(root, Path(o), "ppr")
                self.assertEqual(summary["experiments"], 1)
                self.assertTrue((Path(o) / "navigation_graph_summary.csv").exists())
                self.assertTrue((Path(o) / "navigation_relation_usage.csv").exists())
                self.assertTrue((Path(o) / "navigation_relation_policy.csv").exists())


if __name__ == '__main__':
    unittest.main()
