"""Build 32-candidate memory-reranking data from public PerLTQA.

Each PerLTQA question has a Reference Memory field pointing to the profile
entry that answers it. The candidate pool is the same character's memories:
profile fields, social relationships, events and dialogue snippets.
Questions are split by character into five folds, not by question.

No model is trained here.
"""
from __future__ import annotations
import json, random, re
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SRC = ROOT / "data/public/PerLTQA/Dataset/zh"
OUT = ROOT / "data/perltqa_rerank"
POOL_SIZE = 32
MAX_CHARS = 360
rng = random.Random(42)

PROFILE_ZH = {
    "Protagonist": "姓名",
    "Gender": "性别",
    "Nickname": "昵称",
    "Title": "头衔",
    "Age": "年龄",
    "Occupation": "职业",
    "Nationality": "国籍",
    "Physical Characteristics": "外貌",
    "Hobbies": "爱好",
    "Achievements": "成就",
    "Ethnic Background": "族裔",
    "Education Background": "教育背景",
    "Employer": "雇主",
    "Awards": "奖项",
    "Role Models": "榜样",
    "Awards and Role Models": "奖项与榜样",
}

PROFILE_ALIASES = {
    "Awards": "Awards and Role Models",
    "Role Models": "Awards and Role Models",
}

def clean(s: str) -> str:
    return re.sub(r"\s+", " ", str(s)).strip()

def truncate(s: str, n: int = MAX_CHARS) -> str:
    s = clean(s)
    return s if len(s) <= n else s[:n - 1] + "…"

def memory_entries(mem: dict) -> list[dict]:
    out = []
    profile = mem.get("profile", {})
    for field, value in profile.items():
        if str(value).strip() == "":
            continue
        out.append({
            "key": f"profile:{field}",
            "text": truncate(str(value)),
            "section": "profile",
            "field": field,
        })
    for key, item in mem.get("social_relationship", {}).items():
        text = f"{item.get('Supporting Characters','')}（{item.get('Relationship','')}）：{item.get('Description','')}"
        if clean(text):
            out.append({"key": f"social:{key}", "text": truncate(text), "section": "social"})
    for key, item in mem.get("events", {}).items():
        text = f"{item.get('summary','')}：{item.get('content','')}"
        if clean(text):
            out.append({"key": f"event:{key}", "text": truncate(text), "section": "event"})
    for key, item in mem.get("dialogues", {}).items():
        contents = item.get("contents", {})
        lines = []
        if isinstance(contents, dict):
            for _, turns in contents.items():
                if isinstance(turns, list):
                    lines.extend(str(t) for t in turns)
        text = " ".join(lines) if lines else str(contents)
        if clean(text):
            out.append({"key": f"dialogue:{key}", "text": truncate(text), "section": "dialogue"})
    return out

def resolve_ref(ref: str, entries: list[dict]) -> str | None:
    ref = str(ref).strip()
    # Prefer an exact profile field; some characters have separate
    # "Awards" / "Role Models" fields, others a combined field.
    for candidate in (ref, PROFILE_ALIASES.get(ref, ref)):
        for e in entries:
            if e["section"] == "profile" and e.get("field") == candidate:
                return e["key"]
    # If a non-profile reference format appears, try exact key / bracketed key.
    for token in re.findall(r"[0-9]+(?:_[0-9]+)+(?:#[0-9]+)?", ref):
        for prefix in ("social:", "event:", "dialogue:"):
            if any(e["key"] == prefix + token for e in entries):
                return prefix + token
    return None

mem = json.loads((SRC / "perltmem.json").read_text(encoding="utf-8"))
qa = json.loads((SRC / "perltqa.json").read_text(encoding="utf-8"))
mem_by_name = {m["profile"]["Protagonist"]: m for m in mem}

# Assign folds by character, balancing question counts.
q_counts = {}
for d in qa:
    for ch, secs in d.items():
        q_counts[ch] = sum(len(v) for v in secs.values() if isinstance(v, list))
order = sorted(q_counts, key=lambda c: (-q_counts[c], c))
fold_counts = [0] * 5
folds = {}
for ch in order:
    f = min(range(5), key=lambda i: fold_counts[i])
    folds[ch] = f
    fold_counts[f] += q_counts[ch]

stats = Counter()
OUT.mkdir(parents=True, exist_ok=True)
for split in ("train", "dev", "test"):
    pass

# For 5-fold files, write fold_0 ... fold_4 and a combined all.jsonl.
all_rows = []
for d in qa:
    for ch, secs in d.items():
        mem = mem_by_name.get(ch)
        if not mem:
            stats["missing_memory_character"] += 1
            continue
        entries = memory_entries(mem)
        if len(entries) < 4:
            stats["too_few_entries"] += 1
            continue
        for secname, items in secs.items():
            if not isinstance(items, list):
                continue
            for item in items:
                stats["questions"] += 1
                pos_key = resolve_ref(item.get("Reference Memory", ""), entries)
                if pos_key is None:
                    stats["unresolved_ref"] += 1
                    continue
                if len(entries) < POOL_SIZE:
                    stats["too_few_memories"] += 1
                    continue
                pos = [e for e in entries if e["key"] == pos_key]
                others = [e for e in entries if e["key"] != pos_key]
                # Keep all profile fields (hard negatives) then fill with other sections.
                profile_neg = [e for e in others if e["section"] == "profile"]
                other_neg = [e for e in others if e["section"] != "profile"]
                rng.shuffle(profile_neg); rng.shuffle(other_neg)
                chosen = pos + profile_neg
                if len(chosen) > POOL_SIZE:
                    chosen = pos + rng.sample(profile_neg, POOL_SIZE - len(pos))
                else:
                    chosen += other_neg[:POOL_SIZE - len(chosen)]
                rng.shuffle(chosen)
                for j, e in enumerate(chosen):
                    e["cid"] = f"c{j}"
                    e["label"] = 1 if e["key"] == pos_key else 0
                all_rows.append({
                    "query_id": f"{ch}:{stats['questions']}",
                    "character": ch,
                    "fold": folds[ch],
                    "question": clean(item.get("Question", "")),
                    "answer": clean(item.get("Answer", "")),
                    "context": clean(item.get("Question", "")),
                    "positive_texts": [pos[0]["text"]],
                    "positive_ids": [e["cid"] for e in chosen if e["label"] == 1],
                    "candidates": [
                        {"cid": e["cid"], "text": e["text"], "label": e["label"], "section": e["section"], "key": e["key"]}
                        for e in chosen
                    ],
                })

for f in range(5):
    with (OUT / f"fold_{f}.jsonl").open("w", encoding="utf-8") as fh:
        for r in all_rows:
            if r["fold"] == f:
                fh.write(json.dumps(r, ensure_ascii=False) + "\n")
with (OUT / "all.jsonl").open("w", encoding="utf-8") as fh:
    for r in all_rows:
        fh.write(json.dumps(r, ensure_ascii=False) + "\n")
print("stats", dict(stats))
print("rows", len(all_rows), "fold sizes", Counter(r["fold"] for r in all_rows))
print("wrote", OUT)
