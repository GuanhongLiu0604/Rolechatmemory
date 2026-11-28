"""Non-neural baselines on PerLTQA 32-candidate pools."""
from __future__ import annotations
import json, math, random, re, csv
from pathlib import Path
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

ROOT=Path(__file__).resolve().parent
DATA=ROOT/'data/perltqa_rerank/all.jsonl'
OUT=ROOT/'results';OUT.mkdir(exist_ok=True)
K=8

def norm(s): return re.sub(r'\s+','',s)
def metrics(ranked,pos):
    top=ranked[:K];hits=[x for x in top if x in pos]
    rr=0
    for i,x in enumerate(top,1):
        if x in pos:rr=1/i;break
    dcg=sum(1/math.log2(i+1) for i,x in enumerate(top,1) if x in pos)
    ideal=sum(1/math.log2(i+1) for i in range(1,min(len(pos),K)+1))
    return {'recall@8':len(hits)/len(pos),'precision@8':len(hits)/K,'mrr':rr,'ndcg@8':dcg/ideal if ideal else 0}

def rule(cands):
    w={'profile':4,'social':3,'event':2,'dialogue':1}
    return [c['cid'] for c in sorted(cands,key=lambda c:(-w.get(c['section'],0),c['cid']))]
def tfidf(q,cands):
    docs=[norm(q)]+[norm(c['text']) for c in cands]
    v=TfidfVectorizer(analyzer='char',ngram_range=(1,2),min_df=1)
    X=v.fit_transform(docs);sims=cosine_similarity(X[0:1],X[1:]).ravel()
    return [cands[i]['cid'] for i in sorted(range(len(cands)),key=lambda i:(-sims[i],cands[i]['cid']))]

rows=[];data=[json.loads(l) for l in DATA.read_text(encoding='utf-8').splitlines()]
for q in data:
    pos=set(q['positive_ids'])
    for m,ranked in [('rule',rule(q['candidates'])),('tfidf',tfidf(q['question'],q['candidates']))]:
        rows.append({'fold':q['fold'],'method':m,**metrics(ranked,pos)})
    for seed in range(20):
        cids=[c['cid'] for c in q['candidates']];random.Random(seed).shuffle(cids)
        rows.append({'fold':q['fold'],'method':'random',**metrics(cids,pos)})
with (OUT/'perltqa_baseline_per_query.csv').open('w',newline='',encoding='utf-8-sig') as f:
    w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
summary=[]
for m in ('rule','tfidf','random'):
    rs=[r for r in rows if r['method']==m]
    summary.append({'method':m,'n':len(rs),**{k:round(sum(r[k] for r in rs)/len(rs),4) for k in ('recall@8','precision@8','mrr','ndcg@8')}})
with (OUT/'perltqa_baseline_summary.csv').open('w',newline='',encoding='utf-8-sig') as f:
    w=csv.DictWriter(f,fieldnames=list(summary[0]));w.writeheader();w.writerows(summary)
for s in summary:print(s)
