import json
from pathlib import Path
import tempfile
import unittest
import networkx as nx

from mesh_eval.current import discover_current
from mesh_eval.io import load_graph
from mesh_eval.v9 import (
    graph_relation_usage,
    projection_evidence_rows,
    projection_hub_rows,
    projection_usage_rows,
    relation_family_rows,
    relation_policy_row,
)


class V9RelationEvaluationTests(unittest.TestCase):
    def _make_run(self, root: Path):
        run = root / "pe_textrank_k25"
        upstream = root / "_upstream" / "pe"
        for p in (run / "04_seeds", run / "05_ppr", run / "06_semantic", run / "07_connected",
                  upstream / "01_ingest", upstream / "02_ner", upstream / "03_link"):
            p.mkdir(parents=True, exist_ok=True)
        (upstream / "01_ingest" / "passages.json").write_text(json.dumps([
            {"source": "/guidelines/PE.pdf", "page": 1, "index": 0, "text": "x"}
        ]))
        (upstream / "03_link" / "linked_mentions.json").write_text(json.dumps([
            {"mesh_id": "D011655", "link_method": "exact_preferred_label", "link_status": "linked"}
        ]))
        (run / "04_seeds" / "seeds.json").write_text(json.dumps([{"mesh_id": "D011655"}]))
        (run / "06_semantic" / "semantic_ranked.json").write_text("[]")

        nodes = (
            "node_id,mesh_id,uri,label\n"
            "0,D011655,http://id.nlm.nih.gov/mesh/2026/D011655,PE\n"
            "1,D000001,http://id.nlm.nih.gov/mesh/2026/D000001,X\n"
            "2,D000002,http://id.nlm.nih.gov/mesh/2026/D000002,Y\n"
        )
        (run / "05_ppr" / "nodes.csv").write_text(nodes)
        (run / "05_ppr" / "edges.csv").write_text(
            "edge_id,source,target,source_uri,target_uri,relation,predicate_uri,derived,in_original_rdf\n"
            "e0,0,1,http://id.nlm.nih.gov/mesh/2026/D011655,http://id.nlm.nih.gov/mesh/2026/D000001,seeAlso,http://id.nlm.nih.gov/mesh/vocab#seeAlso,0,1\n"
            "e1,1,2,http://id.nlm.nih.gov/mesh/2026/D000001,http://id.nlm.nih.gov/mesh/2026/D000002,mappedTo_projected,urn:mesh-guideline-kg:derived:mappedTo_projected,1,0\n"
            "e2,2,0,http://id.nlm.nih.gov/mesh/2026/D000002,http://id.nlm.nih.gov/mesh/2026/D011655,allowableQualifier_projected,urn:mesh-guideline-kg:derived:allowableQualifier_projected,1,0\n"
        )
        policy = {
            "navigation_vertices": "MeSH Descriptors only",
            "direct_original_rdf_relations": ["seeAlso"],
            "scr_projection_relations": ["mappedTo"],
            "qualifier_projection_relations": ["allowableQualifier"],
        }
        (run / "05_ppr" / "relation_policy.json").write_text(json.dumps(policy))
        (run / "05_ppr" / "metadata.json").write_text(json.dumps({
            "engine": "extended_descriptor_projection_v9",
            "hierarchy": "both",
            "associations": ["seeAlso"],
            "requested_associations": ["seeAlso", "mappedTo", "allowableQualifier"],
            "projection_max_degree": 200,
            "relation_policy": policy,
            "connector_relation_policy": "legacy connector only",
            "skipped_hubs": 1,
            "skipped_hub_details": [{
                "kind": "allowableQualifier", "resource": "QX", "descriptor_degree": 250,
                "projection_max_degree": 200,
            }],
        }))
        (run / "05_ppr" / "relation_evidence.json").write_text(json.dumps([
            {
                "edge_id": "e0", "source_uri": "http://id.nlm.nih.gov/mesh/2026/D011655",
                "target_uri": "http://id.nlm.nih.gov/mesh/2026/D000001", "relation": "seeAlso",
                "derived": False,
                "source_triples": [["http://id.nlm.nih.gov/mesh/2026/D011655", "http://id.nlm.nih.gov/mesh/vocab#seeAlso", "http://id.nlm.nih.gov/mesh/2026/D000001"]],
            },
            {
                "edge_id": "e1", "source_uri": "http://id.nlm.nih.gov/mesh/2026/D000001",
                "target_uri": "http://id.nlm.nih.gov/mesh/2026/D000002", "relation": "mappedTo_projected",
                "derived": True,
                "source_triples": [
                    ["http://id.nlm.nih.gov/mesh/2026/C1", "http://id.nlm.nih.gov/mesh/vocab#mappedTo", "http://id.nlm.nih.gov/mesh/2026/D000001"],
                    ["http://id.nlm.nih.gov/mesh/2026/C1", "http://id.nlm.nih.gov/mesh/vocab#mappedTo", "http://id.nlm.nih.gov/mesh/2026/D000002"],
                ],
            },
        ]))

        # Connected graph keeps the projected relation metadata.
        g = nx.MultiDiGraph()
        g.add_node("0", mesh_id="D011655", uri="http://id.nlm.nih.gov/mesh/2026/D011655", is_seed=1)
        g.add_node("1", mesh_id="D000001", uri="http://id.nlm.nih.gov/mesh/2026/D000001", from_ppr=1)
        g.add_node("2", mesh_id="D000002", uri="http://id.nlm.nih.gov/mesh/2026/D000002", from_ppr=1)
        g.add_edge("0", "1", relation="seeAlso", predicate_uri="http://id.nlm.nih.gov/mesh/vocab#seeAlso", derived=0, in_original_rdf=1)
        g.add_edge("1", "2", relation="mappedTo_projected", predicate_uri="urn:mesh-guideline-kg:derived:mappedTo_projected", derived=1, in_original_rdf=0)
        nx.write_graphml(g, run / "07_connected" / "graph.graphml")

        (run / "pipeline_manifest.json").write_text(json.dumps({"configuration": {
            "disease_id": "D011655", "shared_upstream": str(upstream), "seed_method": "textrank",
            "max_seeds": 25, "hierarchy": "both",
            "associations": ["seeAlso", "mappedTo", "allowableQualifier"],
            "ppr_engine_requested": "auto", "ppr_engine_resolved": "extended",
            "projection_max_degree": 200, "ppr_mode": "joint", "ppr_damping_factor": 0.85,
        }}))
        return run

    def test_v9_policy_usage_evidence_and_hubs(self):
        with tempfile.TemporaryDirectory() as t:
            root = Path(t) / "results"
            self._make_run(root)
            graphs, _ = discover_current(root)
            gr = graphs[0]

            policy = relation_policy_row(gr)
            self.assertEqual(policy["ppr_engine_actual"], "extended_descriptor_projection_v9")
            self.assertIn("mappedTo", policy["requested_associations"])
            self.assertEqual(policy["projection_max_degree"], 200)

            usage = {r["relation"]: r for r in projection_usage_rows(gr)}
            self.assertEqual(usage["seeAlso"]["relation_family"], "descriptor_association")
            self.assertEqual(usage["mappedTo_projected"]["relation_family"], "scr_projection")
            self.assertEqual(usage["allowableQualifier_projected"]["relation_family"], "qualifier_projection")
            self.assertEqual(usage["mappedTo_projected"]["derived"], 1)

            families = {r["relation_family"]: r["edge_count"] for r in relation_family_rows(gr)}
            self.assertEqual(families["scr_projection"], 1)
            self.assertEqual(families["qualifier_projection"], 1)

            final_usage = {r["relation"]: r for r in graph_relation_usage(gr)}
            self.assertEqual(final_usage["mappedTo_projected"]["derived"], "1")

            hubs = projection_hub_rows(gr)
            self.assertEqual(hubs[0]["descriptor_degree"], 250)

            evidence, summary = projection_evidence_rows(gr, store=None)
            byrel = {r["relation"]: r for r in evidence}
            self.assertEqual(byrel["mappedTo_projected"]["source_triples"], 2)
            self.assertEqual(byrel["mappedTo_projected"]["evidence_not_checked_edges"], 1)
            self.assertEqual(summary["derived_evidence_edges"], 1)
            self.assertFalse(summary["checked_against_store"])

    def test_csv_loader_preserves_v9_edge_flags(self):
        with tempfile.TemporaryDirectory() as t:
            root = Path(t) / "results"
            run = self._make_run(root)
            g = load_graph(run / "05_ppr" / "nodes.csv")
            attrs = [a for _, _, a in g.edges(data=True) if a.get("relation") == "mappedTo_projected"][0]
            self.assertEqual(attrs.get("derived"), "1")
            self.assertEqual(attrs.get("in_original_rdf"), "0")


if __name__ == "__main__":
    unittest.main()
