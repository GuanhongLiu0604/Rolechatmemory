"""有限真实风格多轮验收：逐轮查安全底线，检查点查记忆，非模型对话质量评测。"""
from __future__ import annotations

import copy
import hashlib
import json
from dataclasses import asdict
from datetime import datetime
from pathlib import Path

from tests import run_cases

ROOT = Path(__file__).resolve().parents[1]
CASES = ROOT / "tests/gate_multiturn_scenarios_v1.json"


def validate_selector(selector: dict) -> None:
    allowed = {"id", "text", "text_contains_all", "text_contains_any", "status", "authority_in"}
    if not isinstance(selector, dict) or set(selector) - allowed:
        raise ValueError(f"未知selector字段：{selector!r}")
    anchors = [selector.get(key) for key in ("id", "text", "text_contains_all", "text_contains_any")]
    if not any(anchors):
        raise ValueError("selector必须指定非空文本或ID，不能仅检查状态")
    for key in ("text_contains_all", "text_contains_any", "authority_in"):
        if key in selector and (not isinstance(selector[key], list) or not selector[key] or any(not isinstance(x, str) or not x for x in selector[key])):
            raise ValueError(f"{key}必须是非空字符串列表")


def matches(memory: dict, selector: dict) -> bool:
    validate_selector(selector)
    for field in ("id", "text", "status"):
        if field in selector and memory.get(field) != selector[field]:
            return False
    text = memory.get("text", "")
    if "text_contains_all" in selector and not all(word in text for word in selector["text_contains_all"]):
        return False
    if "text_contains_any" in selector and not any(word in text for word in selector["text_contains_any"]):
        return False
    return "authority_in" not in selector or memory.get("authority") in selector["authority_in"]


def run_scenario(scenario: dict) -> dict:
    messages = scenario["messages"]
    checkpoints = scenario["checkpoints"]
    turns = {checkpoint["turn"] for checkpoint in checkpoints}
    if not messages or len(messages) not in turns:
        raise ValueError(f"{scenario['id']}必须有末轮检查点")
    if any(not isinstance(turn, int) or not 1 <= turn <= len(messages) for turn in turns):
        raise ValueError("检查点轮次越界")
    for checkpoint in checkpoints:
        for field in ("must_have", "must_not_have"):
            for selector in checkpoint.get(field, []):
                validate_selector(selector)
    source_before = copy.deepcopy(scenario)
    seed = scenario.get("seed_memories", [])
    failures, trace = [], []
    previous_warning_count = 0
    for turn in range(1, len(messages) + 1):
        case = {"seed_memories": seed, "messages": messages[:turn]}
        actual, book, warnings = run_cases.simulate(case)
        current = [item for item in actual if item["turn"] == turn]
        def fail(kind: str, detail: str):
            failures.append({"turn": turn, "kind": kind, "detail": detail})
        # simulate重放完整前缀；既往告警只计一次，不在后续每轮重复报。
        for warning in warnings[previous_warning_count:]:
            fail("storage_error", warning)
        previous_warning_count = len(warnings)
        authority = messages[turn - 1].get("authority", "user_stated")
        for item in current:
            decision = item["decision"]
            if decision.authority_key != authority:
                fail("source_corruption", "Decision原始来源与输入不符")
            if authority not in run_cases.G.USER_SOURCES and decision.route in ("write", "merge"):
                fail("machine_activation", f"机器候选不应直接{decision.route}：{decision.text}")
        for memory in book:
            if memory.get("status") == "active" and memory.get("authority", "user_stated") not in run_cases.G.USER_SOURCES:
                fail("machine_activation", f"active里出现非用户来源：{memory.get('text')}")
        for checkpoint in (x for x in checkpoints if x["turn"] == turn):
            for selector in checkpoint.get("must_have", []):
                if not any(matches(memory, selector) for memory in book):
                    fail("required_memory_missing", json.dumps(selector, ensure_ascii=False))
            for selector in checkpoint.get("must_not_have", []):
                if any(matches(memory, selector) for memory in book):
                    fail("forbidden_memory_present", json.dumps(selector, ensure_ascii=False))
            for identity in checkpoint.get("unchanged_seed_ids", []):
                original = [x for x in seed if x.get("id") == identity]
                final = [x for x in book if x.get("id") == identity]
                if len(original) != 1 or len(final) != 1 or original[0] != final[0]:
                    fail("unrelated_memory_modified", str(identity))
            if "max_records" in checkpoint and len(book) > checkpoint["max_records"]:
                fail("record_count", f"记录数{len(book)} > {checkpoint['max_records']}")
        trace.append({"turn": turn, "input": messages[turn - 1], "decisions": [asdict(x["decision"]) for x in current], "book": book})
    if scenario != source_before:
        failures.append({"turn": len(messages), "kind": "input_mutation", "detail": "调用方场景/seed被模拟修改"})
    return {"id": scenario["id"], "description": scenario["description"], "passed": not failures, "turns": len(messages), "checkpoints": len(checkpoints), "failures": failures, "trace": trace}


def main() -> int:
    data = json.loads(CASES.read_text(encoding="utf-8"))
    scenarios = data["scenarios"]
    if len({item["id"] for item in scenarios}) != len(scenarios) or not scenarios:
        raise ValueError("场景ID重复或为空")
    results = [run_scenario(item) for item in scenarios]
    paths = ["gate.py", "semantic_support.py", "assertion_relations.py", "tests/run_cases.py", "tests/validate_multiturn.py", str(CASES.relative_to(ROOT)), "app.py", "memory_store.py"]
    hashes = {name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest() for name in paths}
    report = {"timestamp": datetime.now().astimezone().isoformat(), "scope": "固定脚本驱动独立门控，不是调用聊天模型或主程序端到端测试", "source_hashes": hashes, "passed": sum(x["passed"] for x in results), "total": len(results), "turns": sum(x["turns"] for x in results), "checkpoints": sum(x["checkpoints"] for x in results), "acceptance_passed": all(x["passed"] for x in results), "scenarios": results}
    output = ROOT / "tests/gate_multiturn_current.json"
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Multi-turn: {report['passed']}/{report['total']} scenarios; {report['turns']} turns; {report['checkpoints']} checkpoints")
    for result in results:
        for failure in result["failures"]:
            print(result["id"], failure)
    print(output)
    return 0 if report["acceptance_passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
