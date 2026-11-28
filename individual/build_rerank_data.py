"""Build a 32-candidate memory-reranking dataset from public DuLeMon.

For each dialogue, use the first bot turn that cites a USER persona (tag U*).
Context = preceding turns, tags stripped. Candidates = that dialogue's user
personas + same-slot hard negatives + random public personas, padded to 32.
Labels are 1 only for personas actually cited by that bot turn.

This is a retrieval task, not a write-gate task. Candidate pools are
constructed, not observed production traffic.
"""
from __future__ import annotations
import json, random, re
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PUBLIC = ROOT / "data/public/DuLeMon/both"
OUT = ROOT / "data/rerank"
SEED = 42
POOL_SIZE = 32
CONTEXT_TURNS = 6
rng = random.Random(SEED)

def clean(s: str) -> str:
    return re.sub(r"\s+", " ", s.replace("\t", " ")).strip()

def strip_tag(s: str) -> str:
    return clean(s.split("\t")[0])

def persona_text(s: str) -> str:
    # "U1: 我喜欢运动" -> "我喜欢运动"
    return clean(re.sub(r"^[UB]\d+\s*[:：]\s*", "", s))

def slot_of(text: str) -> str:
    # DuLeMon inserts spaces between Chinese characters; strip them for matching.
    t = re.sub(r"\s+", "", text)
    if re.search(r"我叫|名字|叫我", t): return "name"
    if re.search(r"我住|住在|来自|搬到|老家", t): return "city"
    if re.search(r"今年|岁|年龄|生日", t): return "age"
    if re.search(r"工作|职业|上班|我是.*(老师|护士|程序员|设计师|会计|记者|律师|研究员|编辑|摄影师)", t): return "job"
    if re.search(r"我养|宠物|猫|狗|兔子|仓鼠|鹦鹉|乌龟|金鱼", t): return "pet"
    if re.search(r"我喜欢|我不喜欢|我讨厌|我爱|偏好|习惯|最喜欢的", t): return "preference"
    return "other"

def parse_personas(record: dict) -> list[dict]:
    out = []
    for key in ("user_said_persona", "user_no_said_persona"):
        for raw in record.get(key, []):
            m = re.match(r"^(U\d+)\s*[:：]\s*(.+)$", raw.strip())
            if not m: continue
            pid, text = m.group(1), persona_text(raw)
            if text:
                out.append({"pid": pid, "text": text, "slot": slot_of(text), "said": key == "user_said_persona"})
    return out

def parse_tags(line: str) -> list[str]:
    if "\t" not in line: return []
    tag_part = line.split("\t", 1)[1]
    return [t.strip() for t in re.split(r"[,，]", tag_part) if re.fullmatch(r"U\d+", t.strip())]

def first_user_tagged_bot(record: dict):
    conv = record.get("conversation", [])
    for i, line in enumerate(conv):
        if not line.startswith("Bot:"): continue
        tags = parse_tags(line)
        if tags:
            return i, tags
    return None, []

# Build a global persona pool for random/hard distractors.
global_pool = []
for split in ("train", "dev", "test"):
    for line in (PUBLIC / f"{split}.json").read_text(encoding="utf-8").splitlines():
        if not line.strip(): continue
        rec = json.loads(line)
        for p in parse_personas(rec):
            global_pool.append({"text": p["text"], "slot": p["slot"], "split": split})
# dedupe by text
seen = set(); uniq = []
for p in global_pool:
    if p["text"] not in seen:
        seen.add(p["text"]); uniq.append(p)
global_pool = uniq
by_slot = {}
for p in global_pool:
    by_slot.setdefault(p["slot"], []).append(p)

def sample_distractors(pos_texts: set[str], slots: set[str], n: int) -> list[dict]:
    chosen = []
    used = set(pos_texts)
    # hard negatives: same slot, different text
    candidates = []
    for s in slots:
        candidates += [p for p in by_slot.get(s, []) if p["text"] not in used]
    rng.shuffle(candidates)
    # Cap same-slot hard negatives at 4, otherwise names dominate the pool.
    hard_limit = min(4, n)
    for p in candidates:
        if len(chosen) >= hard_limit: break
        if p["text"] not in used:
            chosen.append(p); used.add(p["text"])
    # random fill
    pool = [p for p in global_pool if p["text"] not in used]
    rng.shuffle(pool)
    for p in pool:
        if len(chosen) >= n: break
        chosen.append(p); used.add(p["text"])
    return chosen

stats = Counter()
for split in ("train", "dev", "test"):
    out_path = OUT / f"{split}.jsonl"
    OUT.mkdir(parents=True, exist_ok=True)
    with out_path.open("w", encoding="utf-8") as f:
        for line in (PUBLIC / f"{split}.json").read_text(encoding="utf-8").splitlines():
            if not line.strip(): continue
            rec = json.loads(line)
            conv = rec.get("conversation", [])
            idx, tags = first_user_tagged_bot(rec)
            if idx is None: continue
            personas = parse_personas(rec)
            if not personas: continue
            p_by_id = {p["pid"]: p for p in personas}
            positives = [p_by_id[t] for t in tags if t in p_by_id]
            if not positives: continue
            # context before the tagged bot reply
            ctx = [strip_tag(x) for x in conv[max(0, idx - CONTEXT_TURNS):idx]]
            if not ctx: continue
            # candidate pool starts with all dialogue personas
            candidates = []
            for p in personas:
                candidates.append({
                    "text": p["text"], "slot": p["slot"],
                    "label": 1 if p["pid"] in tags else 0,
                    "source": "dialogue",
                })
            need = POOL_SIZE - len(candidates)
            if need > 0:
                for p in sample_distractors({c["text"] for c in candidates},
                                            {c["slot"] for c in candidates}, need):
                    candidates.append({"text": p["text"], "slot": p["slot"], "label": 0,
                                       "source": "hard" if p["slot"] in {c["slot"] for c in candidates} else "random"})
            # shuffle, but never drop a positive if the dialogue pool is huge
            pos = [c for c in candidates if c["label"] == 1]
            neg = [c for c in candidates if c["label"] == 0]
            rng.shuffle(neg)
            candidates = pos + neg
            if len(candidates) > POOL_SIZE:
                candidates = candidates[:len(pos)] + rng.sample(neg, POOL_SIZE - len(pos))
            rng.shuffle(candidates)
            for j, c in enumerate(candidates):
                c["cid"] = f"c{j}"
            qid = f"{split}:{len(stats)}"
            obj = {
                "query_id": qid, "split": split,
                "context": " ".join(ctx),
                "candidates": candidates,
                "positive_texts": [p["text"] for p in positives],
                "positive_ids": [c["cid"] for c in candidates if c["label"] == 1],
                "positive_slots": [p["slot"] for p in positives],
            }
            f.write(json.dumps(obj, ensure_ascii=False) + "\n")
            stats[split] += 1
            stats[f"{split}_pos"] += len(positives)
print("queries", dict(stats))
print("global personas", len(global_pool))
