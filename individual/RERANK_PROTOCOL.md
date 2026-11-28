# Reranking experiment protocol (data built, no model training yet)

## Research question

When the active-memory pool is expanded to 32 records, can a learned cross-encoder reranker put the context-relevant memories into the top 8 more reliably than fixed rule ranking?

This is a retrieval/reranking experiment. It does not change the write gate and does not change the 8-record injection limit.

## Conditions

| Condition | Candidate pool | Ranker | Injected |
|---|---:|---|---:|
| Current system | 8 | rule priority | 8 |
| Expanded pool | 32 | rule priority | 8 |
| Expanded pool + learned reranker | 32 | BERT cross-encoder | 8 |

The primary comparison is **32 + rule vs 32 + reranker**. The 8-candidate condition is a reference point, not the main baseline.

## Public data

Source: **DuLeMon** (Baidu, ACL 2022 Findings), Apache-2.0.

- 27,501 Chinese long-term persona dialogues in total.
- This experiment uses the `both` subset: 2,401 train / 300 dev / 300 test dialogues.
- For each dialogue, the first bot turn that cites a user persona (`\tU*`) is the query.
- Context: up to 6 preceding turns, tags stripped.
- Positive: user persona actually cited by that bot turn.
- Candidate pool: all user personas in that dialogue, plus same-slot hard negatives (max 4) and random public personas, padded to 32.
- One query per dialogue.

Built files:

- `data/rerank/train.jsonl`: 1,937 queries
- `data/rerank/dev.jsonl`: 255 queries
- `data/rerank/test.jsonl`: 276 queries
- Each query has exactly 32 candidates and 1–3 positives.

## Baselines already run (no training)

Averaged over dev/test queries:

| Split | Method | Recall@8 | Precision@8 | MRR | nDCG@8 |
|---|---|---:|---:|---:|---:|
| dev | rule priority | 0.267 | 0.037 | 0.079 | 0.119 |
| dev | random | 0.260 | 0.036 | 0.094 | 0.130 |
| dev | char TF-IDF | 0.469 | 0.064 | 0.291 | 0.326 |
| test | rule priority | 0.274 | 0.035 | 0.090 | 0.133 |
| test | random | 0.257 | 0.033 | 0.089 | 0.127 |
| test | char TF-IDF | 0.442 | 0.057 | 0.232 | 0.280 |

Reading: fixed rule priority is close to random on this constructed 32-candidate pool; a simple lexical baseline is much stronger. This leaves room for a cross-encoder, but also means the reranker must beat TF-IDF, not just the rule baseline.


## Leakage / shortcut audit (run before training)

For each query, I checked whether the positive persona text appears in the
six-turn context, either verbatim or with high character-bigram containment.

| Split | Queries | Exact match any | Mean max containment | Containment >= 0.8 | TF-IDF hit@8 |
|---|---:|---:|---:|---:|---:|
| train | 1,937 | 0.0% | 0.029 | 0.0% | 37.3% |
| dev | 255 | 0.4% | 0.064 | 0.4% | 50.6% |
| test | 276 | 0.0% | 0.027 | 0.0% | 44.2% |

Interpretation:

- The positive sentence is almost never copied into the context, so the task
  is not a trivial "find the same sentence" exercise.
- Character TF-IDF still reaches 44% hit@8, so lexical overlap is a real
  signal and a necessary baseline.
- The main remaining risk is distributional shortcut learning from constructed
  distractors, not direct answer leakage.

## Proposed model

- Base: `hfl/chinese-roberta-wwm-ext`
- Input: `context [SEP] candidate memory`
- Output: binary relevance score
- Max length: 256 (context + candidate)
- Batch size: 16
- Learning rate: 2e-5
- Epochs: up to 3, early stopping on dev nDCG@8
- Device: Apple MPS
- Loss: BCEWithLogitsLoss; positives are 1–3 of 32 per query
- Negative sampling: use the full 32-candidate pool per query; no additional random sampling

Training pairs: 1,937 × 32 ≈ 62k pairs. This is feasible on M5, but the model may overfit the constructed distractor distribution.

## Metrics

Primary:

- Recall@8
- nDCG@8
- MRR

Secondary:

- Precision@8
- irrelevant records in top 8
- latency per query

Report mean over test queries; no query-level cherry-picking.

## Important limitations

1. Candidate pools are constructed, not observed production traffic.
2. Distractors come from other dialogues (other users); a real memory store would mainly contain the same user's less relevant memories.
3. Positive labels mean “the bot response cited this persona”, not “this is the only relevant memory”.
4. One query per dialogue; context is truncated to 6 turns.
5. The rule baseline is a reimplementation of category priority, not the full prototype's retrieval stack.
6. DuLeMon is human-written but its persona statements are somewhat templated; report this.

## Status

- Public data downloaded and parsed.
- 32-candidate reranking sets built.
- Non-neural baselines run.
- **No reranker training started.**
