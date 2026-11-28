# Individual project: memory reranking

This folder contains the individual experiment built on top of the group prototype.

## What the experiment does

Given a question and 32 candidate memories from the same character, rank the
candidates so that the reference memory appears in the top 8.

The reranker is a Chinese RoBERTa cross-encoder:

```text
question [SEP] candidate memory -> relevance score
```

It does **not** replace the write gate. It only selects which existing memories
should be injected into the context.

## Public data

- **PerLTQA** (primary evaluation): https://github.com/Elvin-Yiming-Du/PerLTQA
  - License: CC BY-NC 4.0, non-commercial research use.
  - The derived 32-candidate files are in `data/perltqa_rerank/`.
- **DuLeMon** (exploratory, not used in the final benchmark):
  https://github.com/PaddlePaddle/Research/tree/master/NLP/ACL2022-DuLeMon
  - License: Apache-2.0.
  - Raw data is not committed; download from the repository if needed.

The raw public corpora and model weights are intentionally excluded from Git.
See `.gitignore` at the repository root.

## Setup

```bash
python3.12 -m venv .venv-ml
source .venv-ml/bin/activate
pip install torch transformers scikit-learn pandas
```

Download the base model locally:

```bash
python - <<'PY'
from transformers import AutoTokenizer, AutoModel
name = "hfl/chinese-roberta-wwm-ext"
out = "individual/models/hfl-chinese-roberta-wwm-ext"
AutoTokenizer.from_pretrained(name).save_pretrained(out)
AutoModel.from_pretrained(name).save_pretrained(out)
PY
```

## Run

Train one fold:

```bash
python individual/train_perltqa_reranker.py --fold 0 --epochs 2
```

Run all five folds:

```bash
for f in 0 1 2 3 4; do
  python individual/train_perltqa_reranker.py --fold $f --epochs 2
done
```

Outputs:

```text
individual/results/perltqa_fold{0..4}_metrics.json
individual/results/perltqa_fold{0..4}_predictions.csv
individual/models/perltqa_reranker_fold{0..4}/
```

The trained fold models are not committed; rerun the command to reproduce them.

## Data construction

The 32-candidate PerLTQA files were produced by:

```bash
python individual/build_perltqa_rerank.py
```

The exploratory DuLeMon construction is kept in `build_rerank_data.py` and
`audit_rerank_leakage.py`; it is not the final benchmark because some contexts
did not contain enough evidence to identify the reference persona.

## Results

Five-fold metrics are in `results/perltqa_fold{0..4}_metrics.json`.
`PERLTQA_PROTOCOL.md` records the protocol, baselines and limitations.
