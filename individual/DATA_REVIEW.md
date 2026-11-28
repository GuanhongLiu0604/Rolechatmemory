# Data review before training

Status: **draft data only; no model has been downloaded or trained.**

## Files

- `data/utterances.csv` — 473 synthetic Chinese utterances, 8 labels.
- `data/group_scenarios.csv` — 14 real group-scenario messages, kept out of training.
- `build_dataset.py` — deterministic generator.

## Label counts after cleaning

| Label | Train | Dev | Test |
|---|---:|---:|---:|
| stable_fact | 38 | 10 | 10 |
| preference | 38 | 10 | 10 |
| event | 40 | 10 | 10 |
| correction | 40 | 10 | 10 |
| question_request | 38 | 10 | 10 |
| hypothetical | 40 | 10 | 10 |
| fiction_quote | 40 | 10 | 10 |
| chitchat | 39 | 10 | 10 |

Total: 313 train / 80 dev / 80 test.

## Checks already done

- No exact duplicate texts.
- No text occurs in more than one split.
- No group-scenario message occurs in the synthetic dataset.
- Split is by **template family**: families 1–4 train, family 5 dev, family 6 test.
- Group-scenario messages are an external test set, not training data.

## Known limitations to disclose in the report

1. **Synthetic data.** Most utterances are template-generated; they are cleaner and narrower than real chat.
2. **Small data.** 313 training examples is enough for a pilot BERT fine-tune, not for a strong claim.
3. **Template-family split only.** Test templates are unseen, but many values (cities, foods, names) also appear in training; lexical overlap remains.
4. **Class boundary ambiguity.**
   - `我不喜欢蓝莓` is labelled `preference`, but in Scenario B it functions as a preference correction. The classifier sees the sentence alone, without memory, so `preference` is the defensible label; the gate handles the update.
   - `我刚搬到泉州` is labelled `correction`; it implies an old address but does not state it.
   - `我下个月会住在福州吗` is `question_request`, not `hypothetical`, because it is a direct question.
5. **Group-scenario set is tiny.** 14 messages (13 unique texts) are for qualitative/error analysis, not a statistically meaningful test set.
6. **No human second annotator.** Labels are generated from the template design; a sample should be manually checked before training.

## Decisions needed before training

1. Approve the 8-label scheme, or merge labels (e.g. `question_request` + `chitchat` as non-memory).
2. Confirm whether `correction` should be a separate class or folded into `stable_fact` / `preference`.
3. Confirm that synthetic data is acceptable for the individual report, with the limitation disclosed.
4. Confirm the classifier's role: pre-filter only, or pre-filter + type score supplied to the rule gate.

## Proposed next step (not started)

After approval: fine-tune `hfl/chinese-roberta-wwm-ext` on the 313 training examples, select on dev macro-F1, evaluate once on the 80-example test set, then run the group A/B messages through rule-only and model-assisted gates.
