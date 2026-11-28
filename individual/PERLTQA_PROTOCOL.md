# PerLTQA reranking protocol (data built, no training yet)

## Research question

With a 32-record active-memory pool, can a cross-encoder put the reference memory into the top 8 better than fixed rule ranking and lexical matching?

## Data

Source: PerLTQA (Chinese personal long-term memory QA), CC BY-NC 4.0.

- 357 questions across 32 characters; 141 character memory profiles in the corpus.
- 345 questions retained: 12 questions belong to characters with fewer than 32 non-empty memory entries.
- 31 characters after filtering.
- Candidate pool: 32 memory entries from the **same character** (profile values, social relationships, events, dialogue snippets).
- Positive: the entry named by `Reference Memory`.
- Question split by **character** into 5 folds, not by question.
- Candidate profile fields are values only (e.g. `女`, `28`, `阅读、旅行、烹饪`), not field labels; this prevents trivial field-name matching.

Files: `data/perltqa_rerank/all.jsonl`, `fold_0.jsonl` ... `fold_4.jsonl`.

## Baselines (no training)

| Method | Recall@8 | Precision@8 | MRR | nDCG@8 |
|---|---:|---:|---:|---:|
| Rule priority | 0.580 | 0.073 | 0.195 | 0.285 |
| TF-IDF (char) | 0.183 | 0.023 | 0.070 | 0.097 |
| Random | 0.250 | 0.031 | 0.084 | 0.123 |

The rule baseline is high because it puts profile fields first: 8 of roughly 15 profile entries are shown. The question is whether a cross-encoder can identify the correct field/value semantically, rather than taking an arbitrary 8 profile entries.

## Model

- `hfl/chinese-roberta-wwm-ext` + one relevance logit
- Input: `question [SEP] candidate memory`
- Max length: 192
- Batch: 16 pairs
- LR: 2e-5, AdamW, 2–3 epochs
- MPS on the M5
- BCEWithLogitsLoss
- 5-fold by character; report mean ± sd
- Final model trained on all characters only for the demo, not for reported test scores

## Metrics

Recall@8, Precision@8, MRR, nDCG@8, latency.

## Limitations

- 345 questions is small; fold variance may be large.
- The candidate pool is constructed; profile values are sometimes duplicated (Title/Occupation).
- Questions mostly ask for one profile field; this is narrower than open-ended memory retrieval.
- CC BY-NC 4.0: non-commercial course use only.
