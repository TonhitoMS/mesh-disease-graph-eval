from __future__ import annotations
import argparse
from collections import defaultdict,Counter
import json
from pathlib import Path
import random
import sys
import numpy as np
import networkx as nx
from .io import read_csv,write_csv,read_catalog,load_manifest,discover,DISEASES,mesh_id
from .metrics import graph_stats,coverage,enrichment,jaccard,make_pubmed_reference,benign_rdf_integrity
from .baselines import null_recall_distribution,connected_prefixes
from .annotations import sample_annotation_template,sample_path_template,score_annotation_csv
from .references import guideline_reference,category_references
from .pubmed import fetch_pubmed
from .literature import literature_log_odds
from .current import discover_current, current_experiment_row, current_stage_rows
from .v9 import (
    graph_relation_usage, projection_usage_rows, relation_family_rows, relation_policy_row,
    projection_hub_rows, projection_hub_summary_row, projection_evidence_rows, hierarchy_overlap_row,
)
from .store_stats import raw_store_stats, navigation_stats


def dump_json(path,obj):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(obj,indent=2,ensure_ascii=False,default=lambda x: sorted(x) if isinstance(x,set) else str(x)),encoding='utf-8')

def load_degree(path):
    if not path:return None
    return {r['mesh_id']:int(r['degree']) for r in read_csv(path)}


def build_run_metadata(args, manifest=None, is_current=False):
    """Return reproducibility metadata for an evaluation run.

    Integrity provenance is recorded explicitly so a result directory can be
    audited without inferring whether Oxigraph checks ran from downstream CSVs.
    """
    store_arg=getattr(args,'store',None)
    return {
        'manifest':str(manifest.resolve()) if manifest else '',
        'current_results_root':str(Path(args.current_results_root).resolve()) if is_current else '',
        'current_graph_stage':args.current_graph_stage if is_current else '',
        'current_source_map':str(args.current_source_map or ''),
        'catalog':str(Path(args.catalog).resolve()),
        'store':str(Path(store_arg).resolve()) if store_arg else '',
        'strict_integrity':bool(getattr(args,'strict_integrity',False)),
        'rdf_integrity_enabled':bool(store_arg),
        'projection_evidence_integrity_enabled':bool(is_current and store_arg),
        'pubmed':str(args.pubmed or ''),
        'guideline':str(args.guidelines or ''),
        'minimum_articles':args.min_article_count,
        'reference_top':args.top_reference,
        'seed_exclusion':True,
        'guideline_role':args.guideline_role,
        'degree_cache':str(args.degree_cache or ''),
        'holdout_seeds':str(args.holdout_seeds or ''),
        'random_seed':args.random_seed,
        'warning':'Evaluation assumes honest source provenance; no causal clinical relationship validation performed.',
    }

def make_degrees(args):
    try:from pyoxigraph import NamedNode,Store
    except ImportError as e:raise SystemExit('Run: pip install -e ".[oxigraph]"') from e
    catalog=read_catalog(args.catalog)
    store=Store.read_only(str(args.store))
    degrees=defaultdict(set)
    for pred in (s.strip() for s in args.predicates.split(',') if s.strip()):
        pred_uri=pred if pred.startswith('http') else 'http://id.nlm.nih.gov/mesh/vocab#'+pred
        c=0
        for q in store.quads_for_pattern(None,NamedNode(pred_uri),None,None):
            a=mesh_id(getattr(q.subject,'value',''));b=mesh_id(getattr(q.object,'value',''))
            if a in catalog and b in catalog and a!=b:
                degrees[a].add(b);degrees[b].add(a);c+=1
        print(f'{pred}: {c} descriptor↔descriptor triples',flush=True)
    write_csv(args.output, [{'mesh_id':m,'degree':len(degrees[m]),
                            'category':','.join(sorted(catalog[m].get('categories',[])))} for m in sorted(catalog)],
              ['mesh_id','degree','category'])
    print(f'Wrote {len(catalog)} descriptor degree records to {args.output}')


def eval_run(args):
    out=Path(args.output);out.mkdir(parents=True,exist_ok=True)
    is_current=bool(getattr(args,'current_results_root',None))
    discovery_audit=[]
    manifest=None
    if is_current:
        graphs,discovery_audit=discover_current(args.current_results_root,args.current_graph_stage,args.current_source_map,require_graph=True)
    else:
        manifest=Path(args.manifest) if args.manifest else discover(args.results_root,out/'generated_graph_manifest.csv')
        graphs=load_manifest(manifest)
    catalog=read_catalog(args.catalog)
    degrees=load_degree(args.degree_cache)
    pubmed=read_csv(args.pubmed) if args.pubmed else []
    guideline=read_csv(args.guidelines) if args.guidelines else []
    if not pubmed and not guideline:
        print('WARNING: No external references supplied. Only intrinsic evaluation will be available.',file=sys.stderr)
    if guideline and any(not gr.source_ids for gr in graphs):
        print('WARNING: Some graphs omit extraction_source_ids; guideline test independence is UNVERIFIED.',file=sys.stderr)
    if args.require_source_ids and guideline:
        if any(not gr.source_ids for gr in graphs):
            raise SystemExit('Guideline evaluation requires extraction_source_ids for every graph; avoid leakage.')
        if is_current and any(gr.meta.get('source_ids_inferred') for gr in graphs):
            raise SystemExit('Strict guideline evaluation refuses inferred machine-local source IDs. Supply --current-source-map with stable source IDs.')
    if args.null_method=='category_degree' and degrees is None:
        raise SystemExit('category_degree null requires --degree-cache (see degree-cache command)')
    if args.strict_integrity and not args.store:
        raise SystemExit('--strict-integrity requires --store so RDF/projection evidence can actually be checked.')
    store=None
    if args.store:
        try:from pyoxigraph import Store
        except ImportError as e:raise SystemExit('Install pyoxigraph: pip install -e ".[oxigraph]"') from e
        store=Store.read_only(str(args.store))

    rows=[]; details=[];category_rows=[];nullrows=[];budgetrows=[];specificity=[];literature_rows=[];holdout_rows=[];connector_rows=[];concept_rows=[]
    current_experiment_rows=[];current_stage_coverage=[];current_relation_rows=[]
    v9_policy_rows=[];v9_usage_rows=[];v9_family_rows=[];v9_evidence_rows=[];v9_hub_rows=[];v9_hub_summary=[];hierarchy_overlap=[]
    holdout_seed_rows=read_csv(args.holdout_seeds) if args.holdout_seeds else []
    graph_infos=[]

    for gr in graphs:
        print(f'Evaluating {gr.disease} :: {gr.variant} ({gr.graph.number_of_nodes()} nodes)',flush=True)
        connector_ids=set()
        connector_source='node_attribute'
        if is_current:
            connector_ids=set(gr.meta.get('stage_sets',{}).get('connector_or_other',set()))
            connector_source='stage_difference'
            current_experiment_rows.append(current_experiment_row(gr))
            current_stage_coverage.extend(current_stage_rows(gr))
            current_relation_rows.extend(graph_relation_usage(gr))
            v9_usage_rows.extend(projection_usage_rows(gr))
            v9_family_rows.extend(relation_family_rows(gr))
            pol=relation_policy_row(gr)
            if pol:v9_policy_rows.append(pol)
            v9_hub_rows.extend(projection_hub_rows(gr))
            v9_hub_summary.append(projection_hub_summary_row(gr))
            overlap=hierarchy_overlap_row(gr);hierarchy_overlap.append(overlap)

        stats=graph_stats(gr.graph,gr.seed_ids,catalog,degrees,connector_ids=connector_ids)
        connector_count=stats['node_origins'].get('connector',0)
        record={'disease':gr.disease,'variant':gr.variant,'graph_path':gr.path,
                'seed_count':len(gr.seed_ids),'seed_in_graph':stats['seed_nodes_in_graph'],
                'external_sources_declared':len(gr.source_ids),
                'graph_nodes':stats['nodes'],'graph_edges':stats['edges'],
                'weak_components':stats['weak_components'],
                'largest_component_fraction':stats['largest_component_fraction'],
                'seed_connected_fraction':stats['seed_connected_fraction'],
                'connector_fraction':connector_count/stats['nodes'] if stats['nodes'] else 0,
                'connector_count_source':connector_source,
                'ppr_count':stats['node_origins'].get('ppr',0),
                'semantic_count':stats['node_origins'].get('semantic',0),
                'both_count':stats['node_origins'].get('both',0),
                'connector_count':connector_count,
                'unknown_origin_count':stats['node_origins'].get('unknown',0),
                'rdf_integrity_checked':int(store is not None)}
        if is_current:
            record.update({'hierarchy_directed_pair_jaccard':overlap.get('directed_pair_jaccard'),
                           'hierarchy_undirected_pair_jaccard':overlap.get('undirected_pair_jaccard'),
                           'possible_duplicate_hierarchy_weighting':overlap.get('possible_duplicate_hierarchy_weighting')})

        if holdout_seed_rows:
            withheld={mesh_id(r.get('mesh_id')) for r in holdout_seed_rows
                     if r.get('disease')==gr.disease and r.get('variant')==gr.variant}
            invalid=withheld & gr.seed_ids;eligible=withheld-gr.seed_ids;recovered=eligible & gr.ids
            record['withheld_seed_candidates']=len(withheld);record['withheld_seed_leakage_count']=len(invalid)
            record['withheld_seed_recovery']=len(recovered)/len(eligible) if eligible else None
            for x in sorted(withheld):
                holdout_rows.append({'disease':gr.disease,'variant':gr.variant,'mesh_id':x,
                                     'actually_withheld':int(x not in gr.seed_ids),'recovered':int(x in gr.ids and x not in gr.seed_ids)})

        effective_connector=set(connector_ids)
        if not effective_connector:
            effective_connector={u for u,a in gr.graph.nodes(data=True) if str(a.get('is_connection_node',0)).lower() in ('1','true')}
        for u in sorted(effective_connector):
            if u not in gr.graph:continue
            a=gr.graph.nodes[u]
            connector_rows.append({'disease':gr.disease,'variant':gr.variant,'mesh_id':u,'label':a.get('label',''),
                                   'origin_source':connector_source,'local_degree':gr.graph.degree(u),
                                   'full_degree':degrees.get(u,'') if degrees is not None else '',
                                   'semantic_score':a.get('semantic_score',0),'ppr_score':a.get('ppr_score',0),
                                   'incident_relations':';'.join(sorted(set(x.get('relation','') for _,_,x in gr.graph.in_edges(u,data=True)) |
                                                                        set(x.get('relation','') for _,_,x in gr.graph.out_edges(u,data=True))))})

        external={};gd=None;pr=None
        if pubmed:
            pr,narticles=make_pubmed_reference(pubmed,gr.disease,gr.source_ids,args.min_article_count,args.top_reference,args.major_only)
            record['pubmed_articles_evaluated']=narticles
            if not pr: record['pubmed_warning']='No eligible indexed articles/terms after filtering.'
            else:
                c=coverage(gr.ids,pr,gr.seed_ids,catalog);external['pubmed']=c
                for r in pr:
                    mid=r['mesh_id'];a=gr.graph.nodes.get(mid,{})
                    concept_rows.append({'disease':gr.disease,'variant':gr.variant,'reference':'pubmed','mesh_id':mid,
                                         'label':catalog.get(mid,{}).get('label',''),'reference_weight':r['weight'],'clinical_dimension':'',
                                         'retrieved':int(mid in gr.ids),'is_seed':int(mid in gr.seed_ids),'from_ppr':a.get('from_ppr',''),
                                         'from_semantic':a.get('from_semantic',''),'is_connection_node':int(mid in effective_connector)})
                for key in ('hits','recall','weighted_recall','recall_excluding_seeds','reference_representable'):
                    record['pubmed_'+key]=c[key]
                en=enrichment(gr.ids,pr,catalog,gr.seed_ids);record['uniform_enrichment_p']=en['p_uniform'];record['uniform_enrichment_fold']=en['fold']
                if args.null_replicates>0:
                    nul=null_recall_distribution(gr.ids,pr,catalog,gr.seed_ids,args.null_method,degrees,args.null_replicates,args.random_seed)
                    nullrows.append({'disease':gr.disease,'variant':gr.variant,**nul})
                associations,assoc_metadata=literature_log_odds(pubmed,gr.disease,gr.source_ids)
                for mid in sorted(gr.ids):
                    if mid in associations:
                        a=associations[mid];aa=gr.graph.nodes[mid]
                        if mid in gr.seed_ids: role='seed'
                        elif mid in effective_connector:role='connector'
                        elif str(aa.get('from_semantic',0)).lower() in ('1','true'):role='semantic'
                        else:role='ppr_or_other'
                        literature_rows.append({'disease':gr.disease,'variant':gr.variant,'mesh_id':mid,'node_label':aa.get('label',''),'origin':role,**a})
                byrole=defaultdict(set)
                for node,a in gr.graph.nodes(data=True):
                    if node in gr.seed_ids or str(a.get('is_seed',0)).lower() in ('1','true'): role='seed'
                    elif node in effective_connector:role='connector'
                    elif str(a.get('from_semantic',0)).lower() in ('1','true'):role='semantic_including_overlap'
                    elif str(a.get('from_ppr',0)).lower() in ('1','true'):role='ppr_only'
                    else:role='unknown'
                    byrole[role].add(node)
                for role,nodes in byrole.items():
                    fraction=coverage(nodes,pr,set(),catalog)
                    details.append({'disease':gr.disease,'variant':gr.variant,'reference':'pubmed','subgraph_part':role,'nodes':len(nodes),'reference_hits':fraction['hits'],'reference_recall':fraction['recall']})
                for b in connected_prefixes(gr.graph,gr.seed_ids,budgets=args.budgets,rng_seed=args.random_seed):
                    q=coverage(b['selected'],pr,gr.seed_ids,catalog)
                    budgetrows.append({'disease':gr.disease,'variant':gr.variant,'method':b['method'],'node_budget':b['budget'],'reference':'pubmed','recall':q['recall'],'weighted_recall':q['weighted_recall'],'seed_excluded_recall':q['recall_excluding_seeds'],'connected':b['connected']})

        if guideline:
            gd,qa=guideline_reference(guideline,gr.disease,gr.source_ids,args.guideline_role,catalog)
            record.update({'guideline_excluded_for_leakage':qa['excluded_for_leakage'],'guideline_unmapped':qa['unmapped_annotations'],'guideline_references':len(gd)})
            if gd:
                unique={}
                for r in gd:
                    mid=r['mesh_id']
                    if mid not in unique or unique[mid]['weight']<r['weight']:unique[mid]=r
                cc=coverage(gr.ids,list(unique.values()),gr.seed_ids,catalog);external['guidelines']=cc
                for r in gd:
                    mid=r['mesh_id'];a=gr.graph.nodes.get(mid,{})
                    concept_rows.append({'disease':gr.disease,'variant':gr.variant,'reference':'guideline','mesh_id':mid,'label':catalog.get(mid,{}).get('label',''),'reference_weight':r['weight'],'clinical_dimension':r['category'],'retrieved':int(mid in gr.ids),'is_seed':int(mid in gr.seed_ids),'from_ppr':a.get('from_ppr',''),'from_semantic':a.get('from_semantic',''),'is_connection_node':int(mid in effective_connector)})
                record['guideline_recall']=cc['recall'];record['guideline_weighted_recall']=cc['weighted_recall'];record['guideline_recall_excluding_seeds']=cc['recall_excluding_seeds']
                bycat=category_references(gd)
                for cat,ref in sorted(bycat.items()):
                    c=coverage(gr.ids,ref,gr.seed_ids,catalog)
                    category_rows.append({'disease':gr.disease,'variant':gr.variant,'category':cat,'reference_count':c['reference_representable'],'unmapped':c['reference_unmapped'],'hits':c['hits'],'recall':c['recall'],'weighted_recall':c['weighted_recall']})
                for b in connected_prefixes(gr.graph,gr.seed_ids,budgets=args.budgets,rng_seed=args.random_seed):
                    q=coverage(b['selected'],list(unique.values()),gr.seed_ids,catalog)
                    budgetrows.append({'disease':gr.disease,'variant':gr.variant,'method':b['method'],'node_budget':b['budget'],'reference':'guideline','recall':q['recall'],'weighted_recall':q['weighted_recall'],'seed_excluded_recall':q['recall_excluding_seeds'],'connected':b['connected']})
            elif qa['excluded_for_leakage']:
                print(f'  WARNING: all guideline references excluded to avoid leakage for {gr.variant}.',file=sys.stderr)

        if store:
            validity=benign_rdf_integrity(gr.graph,store)
            record.update({'rdf_valid_triples':validity['valid_directed_triples'],'rdf_invalid_triples':validity['invalid_directed_triples'],'rdf_uncheckable_triples':validity['uncheckable_triples'],'rdf_derived_triples_skipped':validity.get('derived_triples_skipped',0)})
            if args.strict_integrity and (validity['invalid_directed_triples'] or validity['uncheckable_triples']):
                raise RuntimeError(f'RDF integrity failed or had uncheckable original edges in {gr.path}: {validity}')
        else:
            validity=None
            record.update({'rdf_valid_triples':None,'rdf_invalid_triples':None,'rdf_uncheckable_triples':None,'rdf_derived_triples_skipped':None})

        projection_integrity=None
        if is_current:
            ev_rows,projection_integrity=projection_evidence_rows(gr,store)
            v9_evidence_rows.extend(ev_rows)
            checked=bool(projection_integrity.get('checked_against_store'))
            es=projection_integrity.get('edge_status',{})
            record.update({
                'projection_evidence_checked':int(checked),
                'projection_evidence_edges':projection_integrity.get('evidence_edges',0),
                'projection_derived_evidence_edges':projection_integrity.get('derived_evidence_edges',0),
                'projection_unique_source_triples':projection_integrity.get('unique_source_triples',0),
                'projection_valid_evidence_edges':es.get('valid') if checked else None,
                'projection_invalid_evidence_edges':es.get('invalid') if checked else None,
                'projection_uncheckable_evidence_edges':es.get('uncheckable') if checked else None,
                'projection_not_checked_evidence_edges':es.get('not_checked',0),
            })
            if args.strict_integrity and checked and (es.get('invalid',0) or es.get('uncheckable',0)):
                raise RuntimeError(f'Projection evidence integrity failed in {gr.path}: {projection_integrity}')

        graph_infos.append((gr,pr,gd,external))
        per_graph={'metadata':{'disease':gr.disease,'variant':gr.variant,'path':gr.path,'extraction_source_ids':sorted(gr.source_ids),'source_ids_inferred':bool(gr.meta.get('source_ids_inferred')) if is_current else False,'warning':'Unknown extraction documents cannot be leakage-checked' if not gr.source_ids else ''},'graph':stats,'external_references':external,'rdf_integrity':validity}
        if is_current:
            per_graph['projection_evidence_integrity']=projection_integrity
            per_graph['v9_relation_policy']=pol
            per_graph['hierarchy_edge_overlap']=overlap
        dump_json(out/'per_graph'/gr.disease/(gr.variant.replace('/','__')+'.json'),per_graph)
        rows.append(record)

    if pubmed:
        for gr,_,_,_ in graph_infos:
            own,articles=make_pubmed_reference(pubmed,gr.disease,gr.source_ids,args.min_article_count,args.top_reference,args.major_only)
            for other in DISEASES:
                ref,_=make_pubmed_reference(pubmed,other,gr.source_ids,args.min_article_count,args.top_reference,args.major_only)
                c=coverage(gr.ids,ref,gr.seed_ids,catalog)
                specificity.append({'graph_disease':gr.disease,'variant':gr.variant,'reference_disease':other,'own_reference':int(other==gr.disease),'reference_size':c['reference_representable'],'recall':c['recall'],'recall_excluding_seeds':c['recall_excluding_seeds']})
            cown=coverage(gr.ids,own,gr.seed_ids,catalog)['recall_excluding_seeds'];rival=[x for x in DISEASES if x!=gr.disease]
            if rival:
                cr=coverage(gr.ids,make_pubmed_reference(pubmed,rival[0],gr.source_ids,args.min_article_count,args.top_reference,args.major_only)[0],gr.seed_ids,catalog)['recall_excluding_seeds']
                if cown is not None and cr is not None:
                    for item in rows:
                        if item['disease']==gr.disease and item['variant']==gr.variant:item['own_minus_other_recall_excluding_seeds']=cown-cr

    comparisons=[]
    for i,(a,_,_,_) in enumerate(graph_infos):
        for b,_,_,_ in graph_infos[i+1:]:
            if a.disease!=b.disease:continue
            common=a.ids&b.ids
            comparisons.append({'disease':a.disease,'variant_a':a.variant,'variant_b':b.variant,'node_jaccard':jaccard(a.ids,b.ids),'node_jaccard_excluding_seeds':jaccard(a.ids-a.seed_ids,b.ids-b.seed_ids),'nodes_shared':len(common),'a_only':len(a.ids-b.ids),'b_only':len(b.ids-a.ids),'extraction_source_sets_equal':a.source_ids==b.source_ids})

    # Multiple-testing adjustment before writing overview.
    valid=sorted([(i,r['uniform_enrichment_p']) for i,r in enumerate(rows) if r.get('uniform_enrichment_p') is not None],key=lambda x:x[1])
    total=len(valid);adjusted=[0]*total;best=1.0
    for i in range(total-1,-1,-1):best=min(best,valid[i][1]*total/(i+1));adjusted[i]=best
    for (i,_),q in zip(valid,adjusted):rows[i]['uniform_enrichment_BH_q']=q

    # Stable schemas for optional tables: no more one-column `value` files.
    schemas={
      'part_coverage.csv':['disease','variant','reference','subgraph_part','nodes','reference_hits','reference_recall'],
      'clinical_dimensions.csv':['disease','variant','category','reference_count','unmapped','hits','recall','weighted_recall'],
      'null_models.csv':['disease','variant','method','observed_recall','null_mean','null_sd','z_score','empirical_p'],
      'budget_curves.csv':['disease','variant','method','node_budget','reference','recall','weighted_recall','seed_excluded_recall','connected'],
      'disease_specificity.csv':['graph_disease','variant','reference_disease','own_reference','reference_size','recall','recall_excluding_seeds'],
      'variant_agreement.csv':['disease','variant_a','variant_b','node_jaccard','node_jaccard_excluding_seeds','nodes_shared','a_only','b_only','extraction_source_sets_equal'],
      'literature_associations.csv':['disease','variant','mesh_id','node_label','origin','log_odds','odds_ratio','p_value','disease_articles','other_articles'],
      'withheld_seed_recovery.csv':['disease','variant','mesh_id','actually_withheld','recovered'],
      'connectors.csv':['disease','variant','mesh_id','label','origin_source','local_degree','full_degree','semantic_score','ppr_score','incident_relations'],
      'reference_concepts.csv':['disease','variant','reference','mesh_id','label','reference_weight','clinical_dimension','retrieved','is_seed','from_ppr','from_semantic','is_connection_node'],
    }
    datasets={'part_coverage.csv':details,'clinical_dimensions.csv':category_rows,'null_models.csv':nullrows,'budget_curves.csv':budgetrows,'disease_specificity.csv':specificity,'variant_agreement.csv':comparisons,'literature_associations.csv':literature_rows,'withheld_seed_recovery.csv':holdout_rows,'connectors.csv':connector_rows,'reference_concepts.csv':concept_rows}
    write_csv(out/'overview.csv',rows)
    for filename,data in datasets.items():write_csv(out/filename,data,schemas[filename])

    if is_current:
        write_csv(out/'current_discovery_audit.csv',discovery_audit,['variant','disease','run_root','requested_stage','stage_dir','graph_present','status'])
        write_csv(out/'current_experiments.csv',current_experiment_rows)
        write_csv(out/'current_stage_coverage.csv',current_stage_coverage,['disease','variant','stage','nodes'])
        write_csv(out/'current_relation_usage.csv',current_relation_rows,['disease','variant','relation','relation_family','derived','in_original_rdf','edge_count'])
        write_csv(out/'v9_relation_policy.csv',v9_policy_rows)
        write_csv(out/'v9_projection_usage.csv',v9_usage_rows,['disease','variant','relation','relation_family','derived','in_original_rdf','edge_count','edge_fraction'])
        write_csv(out/'v9_relation_family_summary.csv',v9_family_rows,['disease','variant','relation_family','edge_count','derived_edge_count','original_rdf_edge_count','edge_fraction'])
        write_csv(out/'v9_projection_evidence.csv',v9_evidence_rows,['disease','variant','relation','relation_family','derived','evidence_edges','source_triples','unique_source_triples','evidence_valid_edges','evidence_invalid_edges','evidence_uncheckable_edges','evidence_not_checked_edges','source_triples_valid','source_triples_invalid','source_triples_uncheckable','source_triples_not_checked'])
        write_csv(out/'v9_projection_hubs.csv',v9_hub_rows,['disease','variant','kind','resource','descriptor_degree','projection_max_degree'])
        write_csv(out/'v9_projection_hub_summary.csv',v9_hub_summary,['disease','variant','skipped_hubs_total','logged_hub_rows','hub_log_complete','hub_log_fraction','note'])
        write_csv(out/'hierarchy_edge_overlap.csv',hierarchy_overlap,['disease','variant','broader_descriptor_pairs','tree_parent_pairs','directed_pair_overlap','directed_pair_jaccard','undirected_pair_overlap','undirected_pair_jaccard','possible_duplicate_hierarchy_weighting'])

    status=[
      {'analysis':'intrinsic_graph','status':'run','reason':''},
      {'analysis':'pubmed_reference','status':'run' if pubmed else 'not_run','reason':'' if pubmed else 'no --pubmed input'},
      {'analysis':'guideline_reference','status':'run' if guideline else 'not_run','reason':'' if guideline else 'no --guidelines input'},
      {'analysis':'withheld_seed_recovery','status':'run' if holdout_seed_rows else 'not_run','reason':'' if holdout_seed_rows else 'no --holdout-seeds input'},
      {'analysis':'rdf_integrity','status':'run' if store else 'not_run','reason':'' if store else 'no --store input'},
      {'analysis':'projection_evidence_integrity','status':'run' if (is_current and store) else ('not_checked' if is_current else 'not_applicable'),'reason':'' if (is_current and store) else ('current run present but no --store input' if is_current else 'legacy layout')},
    ]
    write_csv(out/'evaluation_status.csv',status,['analysis','status','reason'])

    report(out,rows,category_rows,nullrows,comparisons,budgetrows,graphs)
    if not args.no_plots:make_plots(out,rows,category_rows,budgetrows)
    dump_json(out/'run_metadata.json',build_run_metadata(args,manifest=manifest,is_current=is_current))
    print(f'Finished: {out / "report.md"}')

def report(out,rows,categories,nullrows,comparisons,budgets,graphs):
    lines=['# MeSH disease graph — independent evaluation','',
           'This report measures *surrogates* of biomedical representativeness, not clinical correctness. No LLM or QA benchmark was used.','',
           '## Graph metrics and external coverage','',
           '| Disease | Variant | Nodes | Edges | Components | PubMed recall | PubMed weighted | Guideline recall |',
           '|---|---|---:|---:|---:|---:|---:|---:|']
    def fmt(x):return '—' if x is None else f'{x:.3f}'
    for r in rows:
        lines.append(f'| {r["disease"]} | {r["variant"]} | {r["graph_nodes"]} | {r["graph_edges"]} | {r["weak_components"]} | '
                     f'{fmt(r.get("pubmed_recall"))} | {fmt(r.get("pubmed_weighted_recall"))} | {fmt(r.get("guideline_recall"))} |')
    lines+=['','## Interpretation / limitations','',
            '- **PubMed recall:** descriptor coverage in a sampled disease-major-topic MEDLINE/PubMed corpus, not coverage of all medicine.',
            '- **Guideline coverage:** measures independent expert-annotated MeSH concepts, grouped by clinical dimension. Never evaluate on the same guidelines used to extract seeds.',
            '- **Semantic retrieval and PPR are biased toward their input seeds**; repeat without directly supplied seeds and report gains from new nodes.',
            '- **Uniform hypergeometric enrichment** is an exploratory null. Category/degree-matched random controls are stronger, but random sets are not guaranteed connected.',
            '- **Budget curves** grow connected prefixes *within an existing graph*, not end-to-end reruns of extraction algorithms.',
            '- For guideline-conditioned graphs, provide `extraction_source_ids` in the manifest and `source_id` for each reference annotation.',
            '- Large graphs can trivially improve recall. Compare equal-size outputs and keep track of connector overhead.',
            '- A graph with only valid MeSH triples may still contain weak or clinically uninformative associations.',
            '- In v0.6, blank integrity counts mean the check was not run; consult `evaluation_status.csv` and the explicit `*_checked` columns rather than interpreting blanks as zero failures.',
            '', '## Output tables', '',
            '`overview.csv`, `evaluation_status.csv`, `part_coverage.csv`, `clinical_dimensions.csv`, `null_models.csv`, `budget_curves.csv`, `disease_specificity.csv`, `variant_agreement.csv`, `literature_associations.csv`, `withheld_seed_recovery.csv`, `connectors.csv`, `reference_concepts.csv`, `current_experiments.csv`, `current_stage_coverage.csv`, `current_relation_usage.csv`, `v9_relation_policy.csv`, `v9_projection_usage.csv`, `v9_projection_evidence.csv`, `v9_projection_hubs.csv`, `v9_projection_hub_summary.csv`, `hierarchy_edge_overlap.csv`, `per_graph/*`.',
            '', '## Further studies', '',
            'Run manual expert ratings (`annotation-template` and `score-annotations`), multiple retrieval settings/held-out guidelines for stability, and optional RDF verification against Oxigraph.']
    (out/'report.md').write_text('\n'.join(lines)+'\n',encoding='utf-8')


def make_plots(out,rows,catrows,budgetrows):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    if budgetrows:
        grouped=defaultdict(list)
        for r in budgetrows:
            if r['recall'] is not None:grouped[(r['disease'],r['variant'],r['reference'],r['method'])].append(r)
        for (disease,variant,ref,method),items in sorted(grouped.items()):
            items.sort(key=lambda r:r['node_budget'])
            # One publication-oriented plot per disease + method, avoid huge legend; up to 12 panels/files.
        for disease in sorted(set(r['disease'] for r in budgetrows)):
            for reference in ('pubmed','guideline'):
                part={(r['variant'],r['method']):[] for r in budgetrows if r['disease']==disease and r['reference']==reference}
                if not part:continue
                fig,ax=plt.subplots(figsize=(9,5))
                for (v,m) in sorted(part):
                    points=sorted([r for r in budgetrows if r['disease']==disease and r['reference']==reference and r['variant']==v and r['method']==m and r['recall'] is not None],key=lambda r:r['node_budget'])
                    if points:ax.plot([r['node_budget'] for r in points],[r['recall'] for r in points],marker='o',label=f'{v} · {m}')
                ax.set(xlabel='Connected nodes retained (including seed)',ylabel='Reference descriptor recall',title=f'{disease} — {reference} coverage vs budget',ylim=(0,1.01))
                ax.grid(alpha=.25);ax.legend(loc='best',fontsize=7)
                fig.tight_layout();fig.savefig(out/f'curve_{disease}_{reference}.png',dpi=170);plt.close(fig)
    if catrows:
        for disease in sorted(set(r['disease'] for r in catrows)):
            part=[r for r in catrows if r['disease']==disease and r['recall'] is not None]
            categories=sorted({r['category'] for r in part})
            if not categories:continue
            variants=sorted({r['variant'] for r in part}); fig,ax=plt.subplots(figsize=(max(9,len(categories)*1.3),5))
            width=.8/len(variants)
            for i,var in enumerate(variants):
                lookup={r['category']:r['recall'] for r in part if r['variant']==var}
                ax.bar(np.arange(len(categories))-.4+(i+.5)*width,[lookup.get(c,0) for c in categories],width,label=var)
            ax.set_xticks(np.arange(len(categories)),categories,rotation=35,ha='right')
            ax.set(ylabel='Recall',title=f'{disease} — clinical dimension coverage',ylim=(0,1.01));ax.legend(fontsize=8)
            fig.tight_layout();fig.savefig(out/f'clinical_{disease}.png',dpi=170);plt.close(fig)


def main():
    p=argparse.ArgumentParser(prog='mesh-eval',description='External and intrinsic evaluation of disease-specific MeSH graphs')
    sub=p.add_subparsers(dest='command',required=True)
    pub=sub.add_parser('pubmed-fetch',help='Create independent PubMed MeSH reference corpus (online)')
    pub.add_argument('--output',default='data/pubmed');pub.add_argument('--diseases',nargs='+',choices=sorted(DISEASES),default=list(DISEASES))
    pub.add_argument('--count',type=int,default=300);pub.add_argument('--pool-size',type=int,default=3000)
    pub.add_argument('--max-date',default='2026/10/29');pub.add_argument('--random-seed',type=int,default=42)
    pub.add_argument('--email',default='');pub.add_argument('--api-key',default='');pub.add_argument('--exclude-pmids',default='')
    d=sub.add_parser('degree-cache',help='One-time descriptor full-MeSH degree cache; needs PyOxigraph')
    d.add_argument('--store',required=True);d.add_argument('--catalog',required=True)
    d.add_argument('--output',default='data/mesh_degree.csv');d.add_argument('--predicates',default='broaderDescriptor,seeAlso,pharmacologicalAction,mappedTo,preferredMappedTo,indexerConsiderAlso')
    ms=sub.add_parser('mesh-store-stats',help='Read-only MeSH Oxigraph/RDF inventory and optional navigation statistics')
    ms.add_argument('--store',required=True);ms.add_argument('--output',default='evaluation_results/mesh_store_stats')
    ms.add_argument('--analysis-mode',choices=('fast','full'),default='fast');ms.add_argument('--include-typed-relations',action='store_true')
    ms.add_argument('--progress-every',type=int,default=1000000);ms.add_argument('--current-results-root');ms.add_argument('--navigation-stage',choices=('ppr','connected','enriched'),default='ppr')
    e=sub.add_parser('evaluate',help='All automated graph, external-reference, and control evaluations')
    src=e.add_mutually_exclusive_group(required=True);src.add_argument('--manifest');src.add_argument('--results-root',help='Legacy ppr/semantic/hybrid layout');src.add_argument('--current-results-root',help='Current staged v8/v9 mesh-guideline results root')
    e.add_argument('--current-graph-stage',choices=('ppr','connected','enriched'),default='connected')
    e.add_argument('--current-source-map',help='CSV mapping current experiment variants to stable extraction source IDs')
    e.add_argument('--catalog',required=True);e.add_argument('--pubmed',help='article_mesh.csv from pubmed-fetch')
    e.add_argument('--guidelines',help='Independent expert-mapped guideline concepts CSV')
    e.add_argument('--guideline-role',default='test');e.add_argument('--require-source-ids',action='store_true')
    e.add_argument('--holdout-seeds',help='CSV with disease,variant,mesh_id of deliberately withheld extraction seeds; scores seed rediscovery')
    e.add_argument('--store',help='Optional Oxigraph path: verify exact RDF triple authenticity and direction')
    e.add_argument('--strict-integrity',action='store_true');e.add_argument('--degree-cache')
    e.add_argument('--min-article-count',type=int,default=2);e.add_argument('--top-reference',type=int,default=250)
    e.add_argument('--major-only',action='store_true');e.add_argument('--null-method',choices=('uniform','category','category_degree'),default='category')
    e.add_argument('--null-replicates',type=int,default=300);e.add_argument('--random-seed',type=int,default=42)
    e.add_argument('--budgets',type=lambda s:[int(t) for t in s.split(',')],default=[10,25,50,75,100,150,200]);e.add_argument('--no-plots',action='store_true')
    e.add_argument('--output',default='evaluation_results')
    at=sub.add_parser('annotation-template',help='Stratified expert-rating CSV without pre-filled scores')
    source=at.add_mutually_exclusive_group(required=True);source.add_argument('--manifest');source.add_argument('--results-root')
    at.add_argument('--output',default='annotations_to_rate.csv');at.add_argument('--per-origin',type=int,default=20)
    at.add_argument('--random-seed',type=int,default=42)
    at.add_argument('--unblind',action='store_true',help='Show origin in rater sheet (normally hidden to prevent bias)')
    pat=sub.add_parser('path-template',help='Clinician review sheet for authentic directed MeSH paths in final graph')
    patsrc=pat.add_mutually_exclusive_group(required=True);patsrc.add_argument('--manifest');patsrc.add_argument('--results-root')
    pat.add_argument('--output',default='paths_to_rate.csv');pat.add_argument('--per-graph',type=int,default=30)
    pat.add_argument('--random-seed',type=int,default=42);pat.add_argument('--max-path-nodes',type=int,default=15)
    sc=sub.add_parser('score-annotations',help='Compute ratings, bootstrap CIs, and Cohen kappa')
    sc.add_argument('--input',required=True);sc.add_argument('--output',default='annotation_results')
    sc.add_argument('--provenance',help='Optional provenance sidecar from annotation-template')
    args=p.parse_args()
    if args.command=='pubmed-fetch':
        fetch_pubmed(args.output,args.diseases,args.count,args.pool_size,args.max_date,args.email,args.api_key,
                     args.random_seed,args.exclude_pmids or None)
    elif args.command=='degree-cache':make_degrees(args)
    elif args.command=='mesh-store-stats':
        summary=raw_store_stats(args.store,args.output,args.analysis_mode,args.progress_every,args.include_typed_relations)
        print(f'Analysis mode: {summary["analysis_mode"]}')
        print(f'RDF quads scanned: {summary["scanned_rdf_quads"]:,}')
        print(f'Distinct IRI nodes: {summary["distinct_iri_nodes"]:,}')
        if args.current_results_root:navigation_stats(args.current_results_root,args.output,args.navigation_stage)
        print(f'Wrote MeSH store statistics to {args.output}')
    elif args.command=='evaluate':eval_run(args)
    elif args.command=='annotation-template':
        g=load_manifest(args.manifest if args.manifest else discover(args.results_root,Path(args.output).parent/'generated_graph_manifest.csv'))
        samples=sample_annotation_template(g,args.per_origin,args.random_seed)
        template=Path(args.output)
        # Provenance is saved separately so raters aren't told whether a concept came from PPR,
        # BioLORD, or graph-connection. Evaluation can join by disease/variant/mesh_id later.
        write_csv(template.with_name(template.stem+'_provenance.csv'),
                  [{'disease':r['disease'],'variant':r['variant'],'mesh_id':r['mesh_id'],'origin':r['origin']} for r in samples],
                  ['disease','variant','mesh_id','origin'])
        if not args.unblind:
            samples=[{k:v for k,v in r.items() if k!='origin'} for r in samples]
        write_csv(args.output,samples,
                  ['disease','variant','mesh_id','label']+(['origin'] if args.unblind else [])+
                  ['relevance_0_1_2','clinical_dimension','evidence','rater_id','comments'])
        print(f'Wrote {len(samples)} blind annotation rows to {args.output}; provenance sidecar also written.')
    elif args.command=='path-template':
        g=load_manifest(args.manifest if args.manifest else discover(args.results_root,Path(args.output).parent/'generated_graph_manifest.csv'))
        samples=sample_path_template(g,args.per_graph,args.random_seed,args.max_path_nodes)
        write_csv(args.output,samples,['disease','variant','mesh_id','target_label','shortest_path_hops','path','relations',
                                       'relevance_0_1_2','clinical_dimension','evidence','rater_id','comments'])
        print(f'Wrote {len(samples)} path review rows to {args.output}')
    elif args.command=='score-annotations':
        # Join a provenance file without changing what the raters saw.
        scoring_input=args.input
        if args.provenance:
            origin={(r['disease'],r['variant'],r['mesh_id']):r['origin'] for r in read_csv(args.provenance)}
            rated=read_csv(args.input)
            for row in rated:
                row['origin']=origin.get((row['disease'],row['variant'],row['mesh_id']),'unknown')
            scoring_input=Path(args.output)/'_rated_with_provenance.csv'
            write_csv(scoring_input,rated)
        data,agreement=score_annotation_csv(scoring_input)
        write_csv(Path(args.output)/'annotation_scores.csv',data)
        dump_json(Path(args.output)/'agreement.json',agreement)
        print(f'Wrote {args.output}/annotation_scores.csv and agreement.json')

if __name__=='__main__':main()
