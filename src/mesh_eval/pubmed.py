"""PubMed ESearch/EFetch reference data; never uses an LLM."""
from __future__ import annotations
import json
import random
import time
from datetime import datetime, timezone
from pathlib import Path
import xml.etree.ElementTree as ET
import requests
from .io import write_csv
BASE='https://eutils.ncbi.nlm.nih.gov/entrez/eutils/'
DISEASE_QUERY={'pulmonary_embolism':'"Pulmonary Embolism"[Majr]', 'myocardial_infarction':'"Myocardial Infarction"[Majr]'}

class Client:
    def __init__(self,email='',api_key='',tool='mesh_disease_graph_eval'):
        self.email=email; self.api_key=api_key; self.tool=tool
        self.session=requests.Session(); self.last=0
    def get(self,endpoint,params):
        params=dict(params)
        params.update({'tool':self.tool})
        if self.email:params['email']=self.email
        if self.api_key:params['api_key']=self.api_key
        for retry in range(5):
            delay=(0.11 if self.api_key else 0.38)-(time.monotonic()-self.last)
            if delay>0:time.sleep(delay)
            self.last=time.monotonic()
            try:
                response=self.session.get(BASE+endpoint,params=params,timeout=90)
                if response.status_code in (429,500,502,503,504):
                    time.sleep(min(20, 2**retry)); continue
                response.raise_for_status(); return response.content
            except (requests.Timeout,requests.ConnectionError):
                if retry==4:raise
                time.sleep(min(20,2**retry))
        raise RuntimeError(f'Failed NCBI request after retries: {endpoint}')


def parse_pubmed_xml(xml_bytes, disease):
    root=ET.fromstring(xml_bytes); rows=[]; articles=[]
    for rec in root.findall('.//PubmedArticle'):
        pmid_el=rec.find('.//MedlineCitation/PMID')
        if pmid_el is None or not pmid_el.text:continue
        pmid=pmid_el.text.strip()
        pub_date=rec.find('.//JournalIssue/PubDate/Year')
        title=''.join(rec.find('.//ArticleTitle').itertext()) if rec.find('.//ArticleTitle') is not None else ''
        mesh_list=rec.findall('.//MedlineCitation/MeshHeadingList/MeshHeading/DescriptorName')
        if not mesh_list: continue
        articles.append({'disease':disease,'pmid':pmid,'title':title.strip(),'year':pub_date.text if pub_date is not None else ''})
        for desc in mesh_list:
            mid=desc.attrib.get('UI','')
            if mid.startswith('D') and mid[1:].isdigit():
                rows.append({'disease':disease,'pmid':pmid,'source_id':'pmid:'+pmid,'mesh_id':mid,
                             'descriptor_label':''.join(desc.itertext()).strip(),
                             'major_topic':int(desc.attrib.get('MajorTopicYN','N')=='Y')})
    return rows,articles


def fetch_pubmed(output, diseases, count=300, pool_size=3000, max_date='2026/10/29',
                 email='',api_key='',random_seed=42,exclude_pmids=None):
    if count<1 or pool_size<count:raise ValueError('Require 1 <= count <= pool_size')
    output=Path(output);output.mkdir(parents=True,exist_ok=True)
    excluded=set()
    if exclude_pmids:
        from .io import read_csv
        p=Path(exclude_pmids)
        if p.suffix=='.csv':
            excluded={str(r.get('pmid') or r.get('source_id','')).replace('pmid:','') for r in read_csv(p)}
        else: excluded={x.strip().replace('pmid:','') for x in p.read_text().splitlines() if x.strip()}
    c=Client(email=email,api_key=api_key)
    allrows=[];articles=[];metadata={}
    for disease in diseases:
        query=DISEASE_QUERY[disease]+' AND ("1900/01/01"[dp] : "'+max_date+'"[dp])'
        raw=json.loads(c.get('esearch.fcgi',{'db':'pubmed','term':query,'retmode':'json',
                                            'retmax':min(10000,pool_size),'sort':'relevance'}))
        res=raw['esearchresult']; ids=[i for i in res['idlist'] if i not in excluded]
        random.Random(random_seed).shuffle(ids)
        selected=ids[:count]
        print(f'{disease}: PubMed matches={res["count"]}, candidate pool={len(ids)}, sample={len(selected)}',flush=True)
        drows=[];darticles=[]
        for i in range(0,len(selected),100):
            batch=selected[i:i+100]
            xml=c.get('efetch.fcgi',{'db':'pubmed','id':','.join(batch),'retmode':'xml'})
            rows,items=parse_pubmed_xml(xml,disease)
            drows.extend(rows);darticles.extend(items)
        allrows+=drows;articles+=darticles
        metadata[disease]={'query':query,'ncbi_search_total':int(res['count']),
                            'pool_available_after_exclusions':len(ids),'pmids_requested':len(selected),
                            'articles_with_mesh':len(darticles),'excluded_pmids':len(excluded)}
    write_csv(output/'article_mesh.csv',allrows,
              ['disease','pmid','source_id','mesh_id','descriptor_label','major_topic'])
    write_csv(output/'articles.csv',articles,['disease','pmid','title','year'])
    metadata['provenance']={'retrieved_utc':datetime.now(timezone.utc).isoformat(),
                           'NCBI_efetch':'pubmed/xml','sample_seed':random_seed,'pool_size':pool_size,
                           'max_date':max_date,'sampling':'random among relevance-sorted first pool_size IDs',
                           'note':'Indexing co-occurrence is a topical proxy; includes machine-indexed records.'}
    (output/'retrieval_metadata.json').write_text(json.dumps(metadata,indent=2),encoding='utf-8')
    return metadata
