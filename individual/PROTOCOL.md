# Individual project protocol (draft, pre-training)

## Working title

**A Chinese BERT pre-filter for a rule-based memory gate in a role-playing chat assistant**

## Research question

Can a small fine-tuned Chinese BERT classifier, placed before the existing rule gate, reduce false memory writes and improve correction handling compared with the rule gate alone?

This is an inference-time system experiment. No LLM is trained or fine-tuned.

## Why this is an individual contribution

The group built the rule gate, provenance fields, worldbook binding and the 2×2 evaluation. This individual project adds a learned speech-act classifier before the gate and evaluates it on held-out data. The group's rule-only results are used as a baseline and are labelled as inherited.

## Labels

Eight speech acts:

1. `stable_fact`
2. `preference`
3. `event`
4. `correction`
5. `question_request`
6. `hypothetical`
7. `fiction_quote`
8. `chitchat`

The classifier predicts the speech act; the rule gate still decides write / merge / review / conflict / discard / reject. The classifier does not replace the gate.

## Data

- `data/utterances.csv`: 473 synthetic Chinese utterances, 313 train / 80 dev / 80 test.
- Split by **template family**, not random: families 1–4 train, 5 dev, 6 test.
- `data/group_scenarios.csv`: 14 real scenario messages (13 unique), never used in training. Used as an external qualitative test.
- Exact duplicates and group-scenario overlaps were removed; see `DATA_REVIEW.md`.

## Model

- Base: `hfl/chinese-roberta-wwm-ext`
- Max length: 64
- Batch size: 16
- Learning rate: 2e-5
- Epochs: up to 5, early stopping on dev macro-F1
- Weight decay: 0.01
- Warmup: 10%
- Device: Apple MPS
- Seeds: 42, 43, 44 (report mean ± sd if time permits)
- No class weighting unless dev results show a collapsed class.

## Baselines

1. **Rule-only gate** (current system). Baseline audit already written to `results/rule_baseline_*.csv`.
2. **Rule type classifier** (`gate.classify_type`), evaluated on the same held-out utterances as a type classifier.
3. Optional, only if time: TF-IDF + logistic regression as a non-neural learned baseline.

## Model-assisted gate

For a message:

1. BERT predicts a label and confidence.
2. If confidence < 0.55, fall back to the rule gate unchanged.
3. Otherwise:
   - `chitchat` / `question_request` → reject before the gate.
   - `hypothetical` / `fiction_quote` → tentative type, score 0.1; let the gate discard.
   - `stable_fact` → stable type, score 1.0.
   - `preference` → preference type, score 0.9.
   - `event` → event type, score 0.6.
   - `correction` → stable type, score 1.0; pass the raw text to the gate so slot conflict / supersession can run.

The mapping is deliberately simple and auditable. The report must state that this mapping is a design choice, not learned end-to-end.

## Metrics

### Classifier

- Accuracy
- Macro-F1 (primary)
- Per-class precision / recall / F1
- Confusion matrix
- Confidence calibration is out of scope unless time permits.

### Gate behaviour

On the 14 group messages, compare rule-only vs BERT-assisted:

- active records after the sequence;
- non-fact active records (chitchat / question / hypothetical / fiction);
- duplicate address records in Scenario A;
- whether the old address/preference remains active;
- correction success (Quanzhou active, Xiamen not active);
- number of pre-gate rejections;
- latency per message (ms).

Do **not** claim new chat-answer scores: the individual experiment measures memory state, not a new LLM response run. Group answer scores are inherited and must be labelled as such.

## Expected failure modes

- Synthetic training data is cleaner than real chat.
- Template-family split still shares values (cities, foods, names) across splits.
- `correction` is ambiguous without memory: “我不喜欢蓝莓” is a preference sentence, but in context it is an update. The classifier sees one sentence only.
- BERT may overfit 313 examples; dev macro-F1 may be unstable.
- Pre-gate rejection can miss a fact if the classifier is overconfident; the fallback threshold needs a sensitivity check (e.g. 0.5 / 0.55 / 0.7) if time permits.

## Reproduction commands (to fill after code is stable)

```bash
cd /Users/leoliu/501/GensokyoAI
.venv-ml/bin/python individual/build_dataset.py
.venv-ml/bin/python individual/evaluate_rule_baseline.py
# training command to be added after approval
```

## Status

- Environment ready: Python 3.12, PyTorch 2.15.0, MPS available.
- Data built and audited.
- Rule-only baseline run.
- **No BERT weights downloaded; no training started.**
