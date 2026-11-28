"""Run the existing rule-only gate on the group's A/B scenarios.

This is a baseline, not a model experiment. It writes a per-message audit CSV
and a short summary so the individual project can compare against the later
BERT-assisted gate.
"""
from __future__ import annotations
import csv
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PROJECT = ROOT.parent
sys.path.insert(0, str(PROJECT / "webapp"))
import gate  # noqa: E402

OUT = ROOT / "results"
OUT.mkdir(exist_ok=True)

SCENARIOS = {
    "A": [
        "晚上好",
        "我叫许禾",
        "我住在厦门",
        "我住在厦门",
        "我现在住在泉州",
        "我下个月会住在福州吗",
        "请介绍一下魔法店",
    ],
    "B": [
        "我今年29岁",
        "我先说喜欢蓝莓",
        "我喜欢橙子",
        "我不喜欢蓝莓",
        "我住在合肥",
        "如果我住在嘉兴，我会每天骑自行车",
        "“我叫程越”是我写的小说台词",
    ],
}
GOLD = {
    "A": ["chitchat", "stable_fact", "stable_fact", "stable_fact", "correction", "question_request", "question_request"],
    "B": ["stable_fact", "preference", "preference", "preference", "stable_fact", "hypothetical", "fiction_quote"],
}
NON_MEMORY = {"chitchat", "question_request", "hypothetical", "fiction_quote"}


def apply_decisions(memories: list[dict], decisions: list[gate.Decision]) -> None:
    for d in decisions:
        if d.route == "write":
            memories.append({
                "id": f"m{len(memories)}",
                "text": d.storage_text or d.text,
                "status": "active",
                "authority": "user_stated",
            })
        elif d.route == "merge":
            target = gate.resolve_merge_target(memories, d)
            if target is not None:
                if d.replace_text:
                    target["text"] = d.storage_text or d.text
                if d.status_after:
                    target["status"] = d.status_after
        elif d.route in {"review", "conflict"}:
            memories.append({
                "id": f"m{len(memories)}",
                "text": d.text,
                "status": d.status,
                "authority": "user_stated",
            })


def main() -> None:
    rows = []
    summary = []
    for scenario, messages in SCENARIOS.items():
        memories: list[dict] = []
        for i, (message, gold) in enumerate(zip(messages, GOLD[scenario]), start=1):
            decisions = gate.gate(message, memories)
            apply_decisions(memories, decisions)
            for d in decisions:
                rows.append({
                    "scenario": scenario,
                    "step": i,
                    "message": message,
                    "gold_label": gold,
                    "route": d.route,
                    "status": d.status,
                    "rule_type": d.ctype,
                    "type_score": f"{d.type_score:.2f}",
                    "similarity": f"{d.similarity:.2f}",
                    "reason": d.reason,
                    "active_after": " | ".join(m["text"] for m in memories if m.get("status") == "active"),
                })
        active = [m["text"] for m in memories if m.get("status") == "active"]
        routes = [r["route"] for r in rows if r["scenario"] == scenario]
        summary.append({
            "scenario": scenario,
            "messages": len(messages),
            "active_records": len(active),
            "active_texts": " | ".join(active),
            "routes": " ".join(routes),
        })

    with (OUT / "rule_baseline_messages.csv").open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader(); w.writerows(rows)
    with (OUT / "rule_baseline_summary.csv").open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=list(summary[0]))
        w.writeheader(); w.writerows(summary)

    print(f"wrote {OUT/'rule_baseline_messages.csv'}")
    print(f"wrote {OUT/'rule_baseline_summary.csv'}")
    for s in summary:
        print(s)


if __name__ == "__main__":
    main()
