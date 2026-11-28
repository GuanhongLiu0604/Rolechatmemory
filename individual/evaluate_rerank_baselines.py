"""Non-neural baselines for the 32-candidate reranking data."""
from __future__ import annotations
import csv, json, math, random, re
from pathlib import Path
from collections import Counter
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data/rerank"
OUT = ROOT / "results"
K = 8

def norm(s: str) -> str:
    return re.sub(r"\s+", "", s)

def metrics(ranked: list[str], positives: set[str], k: int = K) -> dict:
    top = ranked[:k]
    hits = [cid for cid in top if cid in positives]
    recall = len(hits) / len(positives) if positives else 0.0
    precision = len(hits) / k
    rr = 0.0
    for i, cid in enumerate(top, 1):
        if cid in positives:
            rr = 1.0 / i; break
    dcg = sum(1.0 / math.log2(i + 1) for i, cid in enumerate(top, 1) if cid in positives)
    ideal = sum(1.0 / math.log2(i + 1) for i in range(1, min(len(positives), k) + 1))
    ndcg = dcg / ideal if ideal else 0.0
    return {"recall@8": recall, "precision@8": precision, "mrr": rr, "ndcg@8": ndcg}

def rule_score(c: dict) -> int:
    # Current priority: profile slot > preference > other/stable.
    if c["slot"] in {"name", "city", "age", "job", "pet"}:
        return 4
    if c["slot"] == "preference":
        return 3
    return 2

def rank_rule(cands):
    return [c["cid"] for c in sorted(cands, key=lambda c: (-rule_score(c), c["cid"]))]

def rank_random(cands, seed):
    cids = [c["cid"] for c in cands]
    random.Random(seed).shuffle(cids)
    return cids

def rank_tfidf(context, cands):
    docs = [norm(context)] + [norm(c["text"]) for c in cands]
    vec = TfidfVectorizer(analyzer="char", ngram_range=(1, 2), min_df=1)
    X = vec.fit_transform(docs)
    sims = cosine_similarity(X[0:1], X[1:]).ravel()
    order = sorted(range(len(cands)), key=lambda i: (-sims[i], cands[i]["cid"]))
    return [cands[i]["cid"] for i in order]

def main():
    OUT.mkdir(exist_ok=True)
    rows = []
    for split in ("dev", "test"):
        for line in (DATA / f"{split}.jsonl").read_text(encoding="utf-8").splitlines():
            q = json.loads(line)
            pos = set(q["positive_ids"])
            for method in ("rule", "tfidf"):
                ranked = rank_rule(q["candidates"]) if method == "rule" else rank_tfidf(q["context"], q["candidates"])
                rows.append({"split": split, "method": method, **metrics(ranked, pos)})
            for seed in range(20):
                rows.append({"split": split, "method": "random", **metrics(rank_random(q["candidates"], seed), pos)})
    with (OUT / "rerank_baseline_per_query.csv").open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
    summary = []
    for split in ("dev", "test"):
        for method in ("rule", "tfidf", "random"):
            rs = [r for r in rows if r["split"] == split and r["method"] == method]
            summary.append({
                "split": split, "method": method, "n": len(rs),
                **{m: round(sum(r[m] for r in rs) / len(rs), 4) for m in ("recall@8", "precision@8", "mrr", "ndcg@8")},
            })
    with (OUT / "rerank_baseline_summary.csv").open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=list(summary[0])); w.writeheader(); w.writerows(summary)
    for r in summary: print(r)
    print("wrote", OUT)

if __name__ == "__main__":
    main()
