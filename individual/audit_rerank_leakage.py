"""Audit how much of the reranking task can be solved by copying the context."""
from __future__ import annotations
import json, re, statistics
from pathlib import Path
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data/rerank"
OUT = ROOT / "results"

def norm(s: str) -> str:
    return re.sub(r"[\s，。！？、；：,.!?;:\"'“”‘’（）()\[\]【】《》<>-]+", "", s)

def bigrams(s: str) -> set[str]:
    s = norm(s)
    return {s[i:i+2] for i in range(len(s)-1)} if len(s) > 1 else {s}

def containment(pos: str, ctx: str) -> float:
    p = bigrams(pos)
    if not p: return 0.0
    return len(p & bigrams(ctx)) / len(p)

def tfidf_rank(context: str, cands: list[dict], pos: set[str]) -> int:
    docs = [norm(context)] + [norm(c["text"]) for c in cands]
    vec = TfidfVectorizer(analyzer="char", ngram_range=(1, 2), min_df=1)
    X = vec.fit_transform(docs)
    sims = cosine_similarity(X[0:1], X[1:]).ravel()
    order = sorted(range(len(cands)), key=lambda i: (-sims[i], cands[i]["cid"]))
    for rank, i in enumerate(order, 1):
        if cands[i]["cid"] in pos:
            return rank
    return 999

rows = []
for split in ("train", "dev", "test"):
    for line in (DATA / f"{split}.jsonl").read_text(encoding="utf-8").splitlines():
        q = json.loads(line)
        ctx = q["context"]
        pos = set(q["positive_ids"])
        pos_texts = q["positive_texts"]
        exact = [norm(p) in norm(ctx) for p in pos_texts]
        contains = [containment(p, ctx) for p in pos_texts]
        rows.append({
            "split": split,
            "query_id": q["query_id"],
            "n_pos": len(pos),
            "exact_hits": sum(exact),
            "exact_rate": sum(exact) / len(pos_texts),
            "max_containment": max(contains) if contains else 0.0,
            "mean_containment": statistics.mean(contains) if contains else 0.0,
            "tfidf_first_rank": tfidf_rank(ctx, q["candidates"], pos),
        })

import csv
with (OUT / "rerank_leakage_per_query.csv").open("w", newline="", encoding="utf-8-sig") as f:
    w = csv.DictWriter(f, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)

summary = []
for split in ("train", "dev", "test"):
    rs = [r for r in rows if r["split"] == split]
    summary.append({
        "split": split,
        "queries": len(rs),
        "exact_any_rate": round(sum(r["exact_hits"] > 0 for r in rs) / len(rs), 4),
        "exact_all_rate": round(sum(r["exact_hits"] == r["n_pos"] for r in rs) / len(rs), 4),
        "mean_exact_rate": round(sum(r["exact_rate"] for r in rs) / len(rs), 4),
        "max_containment_mean": round(sum(r["max_containment"] for r in rs) / len(rs), 4),
        "containment_ge_0.8": round(sum(r["max_containment"] >= 0.8 for r in rs) / len(rs), 4),
        "tfidf_hit8": round(sum(r["tfidf_first_rank"] <= 8 for r in rs) / len(rs), 4),
        "tfidf_mrr": round(sum(1.0 / r["tfidf_first_rank"] for r in rs) / len(rs), 4),
    })
with (OUT / "rerank_leakage_summary.csv").open("w", newline="", encoding="utf-8-sig") as f:
    w = csv.DictWriter(f, fieldnames=list(summary[0])); w.writeheader(); w.writerows(summary)
for r in summary: print(r)
