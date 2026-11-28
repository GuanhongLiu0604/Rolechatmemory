# Rolechatmemory

**A Long-Term Memory System for a Role-Playing Chat Assistant**  
CDT501 group project · Rolechatmemory prototype

This repository contains a local role-play chat prototype with an explicit
long-term memory pipeline, plus an individual memory-reranking experiment.
It is a course project, not a production service.

## What the prototype does

The prototype separates three questions that are often mixed together:

1. **Should this user message be written to long-term memory?**
2. **If it updates an existing memory, should the old value be replaced, kept,
   or sent for review?**
3. **Which stored memories should be injected into the next reply?**

The write path uses a rule-based gate. The gate returns one of six routes:

```text
write   merge   review   conflict   discard   reject
```

with the corresponding status:

```text
active   pending   conflict   discarded   rejected
```

The source/provenance layer records:

- the user's original wording;
- the source category;
- the gate's decision and scores;
- whether the record is active, pending, conflict, discarded or rejected;
- the history of replaced values.

Memories are stored per character, so one character's worldbook and memory do
not leak into another character's conversation.

## Repository layout

```text
GensokyoAI/          runtime, model adapters and backend code
webapp/              Streamlit role-play UI, memory gate and memory store
individual/          PerLTQA memory-reranking experiment
tests/               project tests
scripts/             helper scripts
characters/          character cards
config/              configuration templates (local secrets are not committed)
```

Key documents:

- [`webapp/README.md`](webapp/README.md) — prototype UI and memory panel;
- [`webapp/COURSE_GATE.md`](webapp/COURSE_GATE.md) — gate design notes;
- [`webapp/PROVENANCE_MERGE.md`](webapp/PROVENANCE_MERGE.md) — source and merge
  semantics;
- [`individual/README.md`](individual/README.md) — reranking data, model and
  reproduction commands;
- [`individual/PERLTQA_PROTOCOL.md`](individual/PERLTQA_PROTOCOL.md) — reranking
  protocol, baselines and limitations.

## Run the prototype

Requirements: Python 3.12+, a working DeepSeek/OpenAI-compatible API key, and
the dependencies needed by the runtime and Streamlit.

```bash
python3.12 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
pip install streamlit openai
```

Create the local secret file (it is ignored by Git):

```toml
# .streamlit/secrets.toml
GENSOKYOAI_API_KEY = "your-key-here"
```

Start the UI:

```bash
streamlit run webapp/app.py
```

The memory panel shows the active/pending/conflict records and their source
fields. Generated chat histories, uploaded files and local secrets are not
committed.

## Memory reranking experiment

The individual experiment asks a narrower question:

> Given 32 candidate memories from one character, can a cross-encoder put the
> reference memory into the top 8 better than rule-based or lexical ranking?

- Data: PerLTQA, 345 questions from 31 characters;
- 32 candidates per question, one positive;
- 5-fold cross-validation grouped by character;
- Model: `hfl/chinese-roberta-wwm-ext` cross-encoder;
- Metrics: Recall@8, Precision@8, MRR, nDCG@8.

Run one fold:

```bash
python individual/train_perltqa_reranker.py --fold 0 --epochs 2
```

Run all folds:

```bash
for f in 0 1 2 3 4; do
  python individual/train_perltqa_reranker.py --fold $f --epochs 2
done
```

Model weights and raw public corpora are intentionally excluded from Git.
See [`individual/README.md`](individual/README.md) for the download and data
construction steps. The five-fold metrics are already in
`individual/results/`.

## What is not included

- model weights (about 2.3 GB);
- HuggingFace cache;
- raw DuLeMon and PerLTQA corpora;
- API keys, chat sessions and uploaded user files.

## Attribution and licenses

This project builds on the open-source **GensokyoAI** runtime:
<https://github.com/SaigyoujYuyuko/GensokyoAI>. The upstream license is kept in
[`LICENSE`](LICENSE); the course prototype modifies the runtime and adds the
memory gate, provenance fields, UI panel and experiments.

Public data used by the reranking experiment:

- **PerLTQA** — CC BY-NC 4.0, non-commercial research use:
  <https://github.com/Elvin-Yiming-Du/PerLTQA>
- **DuLeMon** — Apache-2.0:
  <https://github.com/PaddlePaddle/Research/tree/master/NLP/ACL2022-DuLeMon>

## Limitations

- The write gate is rule-based and covers common Chinese factual statements and
  simple corrections; complex sentences, implicit references and cross-record
  synchronisation remain future work.
- The formal group experiment uses two manually constructed scenarios and one
  run per configuration; the results are illustrative, not a population
  estimate.
- The reranking benchmark is profile-field retrieval over constructed
  32-candidate pools. It is narrower than open-ended long-term memory retrieval.
- The project is intended for non-commercial course use.
