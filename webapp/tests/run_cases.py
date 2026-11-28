#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""执行指定用例集（默认 v1），检查候选、判决及可选最终本子。

用法：
    /Users/leoliu/501/GensokyoAI/.venv/bin/python tests/run_cases.py

设计约定：
- 直接用 webapp/gate.py 的 gate()，不 import 项目其他模块；
- 每个 case 维护一个模拟本子，按 Decision 契约落库：
    write        → 追加，status=active
    merge        → 更新目标的 text/status/authority；更正时保留 history
    review       → 追加，status=pending
    conflict     → 追加，status=conflict
    reject/discard → 不落库
- expected 里每条候选带 turn（1-based）。某一轮 0 候选时 expected 无条目，
  脚本会单独断言该轮实际候选数为 0，防止"少抽一条"被静默放过。
- 退出码：全部通过 0，有失败 1。
"""

from __future__ import annotations

import json
import re
import sys
from collections import Counter, defaultdict
from copy import deepcopy
from pathlib import Path

WEBAPP = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(WEBAPP))

import gate as G  # noqa: E402

_argv = [a for a in sys.argv[1:] if not a.startswith("-")]
CASES_PATH = Path(_argv[0]) if _argv else Path(__file__).resolve().parent / "gate_cases_v1.json"


# --------------------------------------------------------------------------
# 模拟本子
# --------------------------------------------------------------------------
def _next_mem_id(book: list[dict]) -> str:
    nums = [
        int(m["id"][2:])
        for m in book
        if isinstance(m.get("id"), str) and re.fullmatch(r"m_\d+", m["id"])
    ]
    n = max(nums, default=0) + 1
    while any(m.get("id") == f"m_{n:03d}" for m in book):
        n += 1
    return f"m_{n:03d}"


def _apply(decision, book: list[dict], turn: int) -> list[str]:
    """按路由落库，返回告警；check_case 将任何告警计为失败。"""
    warnings: list[str] = []
    if decision.route == "write":
        book.append(
            {
                "id": _next_mem_id(book),
                "text": decision.text,
                "status": "active",
                "authority": decision.authority_key,
                "turn": turn,
            }
        )
    elif decision.route == "merge":
        target = G.resolve_merge_target(book, decision)
        if target is None:
            warnings.append(
                f"merge 的 target_id={decision.target_id!r} 找不到唯一目标（不存在或有歧义），"
                f"未执行合并，不能当作成功"
            )
        else:
            if decision.superseded_text is not None:
                target.setdefault("history", []).append({
                    "text": target.get("text"),
                    "status": target.get("status"),
                    "authority": target.get("authority"),
                    "superseded_at_turn": turn,
                })
            # v3 起 Decision.replace_text 是契约：转正时保留原文本，
            # 免得候选里的"嗯""啊"写进记忆
            if getattr(decision, "replace_text", True):
                target["text"] = decision.storage_text if decision.storage_text is not None else decision.text
            target["turn"] = turn
            # Decision.status_after 是契约：调用方必须按它更新目标状态
            if decision.status_after:
                target["status"] = decision.status_after
            if decision.authority_after:
                target["authority"] = decision.authority_after
            if target.get("status") == "active":
                target["unsupported_additions"] = []
    elif decision.route in ("review", "conflict"):
        book.append(
            {
                "id": _next_mem_id(book),
                "text": decision.text,
                "status": decision.status,
                "authority": decision.authority_key,
                "unsupported_additions": list(decision.unsupported_additions),
                "support_rules": list(decision.support_rules),
                "turn": turn,
            }
        )
    elif decision.route in ("reject", "discard"):
        pass
    else:  # pragma: no cover - 防御未来新增路由
        warnings.append(f"未知路由 {decision.route!r}，未落库")
    return warnings


def simulate(case: dict) -> tuple[list[dict], list[dict], list[str]]:
    """返回 (actual, book, warnings)；actual 每条含 turn / decision。"""
    book = deepcopy(case.get("seed_memories", []))
    actual: list[dict] = []
    warnings: list[str] = []

    for turn, msg in enumerate(case["messages"], start=1):
        text = msg.get("text", "")
        authority = msg.get("authority", "user_stated")
        decisions = [G.gate_one(text, book, authority)] if msg.get("candidate_level", False) else G.gate(text, book, authority)
        for d in decisions:
            actual.append({"turn": turn, "decision": d})
            warnings += _apply(d, book, turn)
    return actual, book, warnings


# --------------------------------------------------------------------------
# 比对
# --------------------------------------------------------------------------
def _fmt_decision(rec: dict) -> str:
    d = rec["decision"]
    return (
        f"turn{rec['turn']} {d.route}/{d.status} "
        f"候选={d.text!r} ev={d.evidence:.3f} type={d.ctype}({d.type_score:.1f}) "
        f"sim={d.similarity:.3f} auth={d.authority_key}({d.authority_score:.1f})"
        + (f" target={d.target_text!r}" if d.target_text else "")
    )


def check_case(case: dict) -> dict:
    # 明确列举的整套允许结果；每个分支仍完整核对来源/文本/最终状态。
    # 不用“忽略authority/text”等宽松逻辑伪造政策通过。
    if "expected_variants" in case:
        variants = case["expected_variants"]
        if not isinstance(variants, list) or not variants:
            raise ValueError("expected_variants 必须是非空的完整断言分支列表")
        base_case = {key: value for key, value in case.items() if key != "expected_variants"}
        results = [check_case({**base_case, **variant}) for variant in variants]
        result = next((item for item in results if item["passed"]), results[0])
        result["case"] = case
        if not result["passed"]:
            result["diffs"] = [f"允许分支{index + 1}：{'; '.join(item['diffs'])}" for index, item in enumerate(results)]
        return result
    actual, book, store_warnings = simulate(case)
    expected = case.get("expected", [])

    exp_by_turn: dict[int, list[dict]] = defaultdict(list)
    bad_expected: list[str] = []
    for e in expected:
        if "turn" not in e:
            bad_expected.append(f"expected 条目缺 turn：{e}")
            continue
        exp_by_turn[int(e["turn"])].append(e)

    act_by_turn: dict[int, list[dict]] = defaultdict(list)
    for rec in actual:
        act_by_turn[rec["turn"]].append(rec)

    # 写入失败不能只显示告警却继续算通过。
    diffs: list[str] = list(bad_expected) + [f"落库错误：{w}" for w in store_warnings]
    for rec in actual:
        original_authority = case["messages"][rec["turn"] - 1].get("authority", "user_stated")
        if rec["decision"].authority_key != original_authority:
            diffs.append(f"turn{rec['turn']} Decision原始来源不符：{rec['decision'].authority_key!r} != {original_authority!r}")
    for turn in range(1, len(case["messages"]) + 1):
        exp = exp_by_turn.get(turn, [])
        act = act_by_turn.get(turn, [])
        all_rule = case.get("expected_all", {}).get(str(turn))
        if all_rule is not None:
            if len(act) < all_rule.get("min_count", 1):
                diffs.append(f"turn{turn} 实际候选少于整轮断言要求")
            for rec in act:
                d = rec["decision"]
                if (d.route, d.status) != (all_rule["route"], all_rule["status"]):
                    diffs.append(f"turn{turn} 整轮断言不满足：{d.route}/{d.status}")
            continue
        if len(exp) != len(act):
            diffs.append(
                f"turn{turn} 候选数不符：预期 {len(exp)} 条，实际 {len(act)} 条 → "
                + (" | ".join(_fmt_decision(r) for r in act) or "（无候选）")
            )

        # 即使候选数量不一样，也必须继续检查路由/状态组成；否则一个错误的
        # write/merge 会被“条数不符”遮住。现有 expected 没有候选文本，故这里
        # 比较 route/status 多重集，不伪装成逐候选语义对齐。
        exp_routes = Counter((e["route"], e["status"]) for e in exp)
        act_routes = Counter(
            (rec["decision"].route, rec["decision"].status) for rec in act
        )
        if exp_routes != act_routes:
            diffs.append(
                f"turn{turn} 路由/状态组成不符：预期 {dict(exp_routes)}，"
                f"实际 {dict(act_routes)}"
            )

        # 条数一致时保留旧的逐条顺序断言；多重集仅补充诊断，不能
        # 把两条候选判反了但数量一样也算通过。
        if len(exp) == len(act):
            for index, (e, rec) in enumerate(zip(exp, act), start=1):
                d = rec["decision"]
                for field in ("route", "status", "text", "target_id", "authority_key", "authority_after", "status_after"):
                    if field in e and e[field] != getattr(d, field):
                        diffs.append(f"turn{turn} 第{index}条 {field}：预期 {e[field]!r}，实际 {getattr(d, field)!r}")

    # 可选最终本子断言：逐条核对明确给出的字段，未声明字段不作猜测。
    if "expected_book" in case:
        expected_book = case["expected_book"]
        if len(book) != len(expected_book):
            diffs.append(f"最终本子条数：预期 {len(expected_book)}，实际 {len(book)}")
        for index, (expected_memory, actual_memory) in enumerate(zip(expected_book, book)):
            for key, value in expected_memory.items():
                if actual_memory.get(key) != value:
                    diffs.append(f"最终本子第{index + 1}条 {key}：预期 {value!r}，实际 {actual_memory.get(key)!r}")

    if case.get("expected_book_equals_seed") and book != case.get("seed_memories", []):
        diffs.append("最终本子与seed不完全相同（含历史及所有字段）")

    for turn in case.get("expected_all", {}):
        if not 1 <= int(turn) <= len(case["messages"]):
            diffs.append(f"expected_all 引用了不存在的turn={turn}")

    # 未被任何轮次消费的多余 expected（turn 越界）
    for turn, lst in exp_by_turn.items():
        if turn < 1 or turn > len(case["messages"]):
            diffs.append(f"expected 引用了不存在的 turn={turn}（共 {len(case['messages'])} 轮）")

    return {
        "case": case,
        "actual": actual,
        "book": book,
        "diffs": diffs,
        "warnings": store_warnings,
        "passed": not diffs,
    }


# --------------------------------------------------------------------------
# 主流程
# --------------------------------------------------------------------------
def main() -> int:
    data = json.loads(CASES_PATH.read_text(encoding="utf-8"))
    cases = data["cases"]

    results = [check_case(c) for c in cases]
    passed = sum(1 for r in results if r["passed"])
    failed = [r for r in results if not r["passed"]]

    exp_routes = Counter()
    act_routes = Counter()
    exp_candidates = act_candidates = 0

    for r in results:
        for e in r["case"].get("expected", []):
            exp_routes[e["route"]] += 1
            exp_candidates += 1
        for rec in r["actual"]:
            act_routes[rec["decision"].route] += 1
            act_candidates += 1

    print("=" * 78)
    print(f" gate.py 测试集 {CASES_PATH.stem}")
    print(f" 用例文件：{CASES_PATH}")
    print(f" 用例数：{len(cases)}   候选数：预期 {exp_candidates} / 实际 {act_candidates}")
    print("=" * 78)
    print()

    for r in results:
        cid = r["case"]["id"]
        if r["passed"]:
            print(f"[PASS] {cid}  {r['case']['描述']}")
        else:
            print(f"[FAIL] {cid}  {r['case']['描述']}")
            for msg in r["case"]["messages"]:
                tag = "" if msg.get("authority", "user_stated") == "user_stated" else \
                    f"  [{msg['authority']}]"
                print(f"       输入：{msg['text']!r}{tag}")
            if r["case"].get("seed_memories"):
                print("       本子(seed)：" + " | ".join(
                    f"{m['id']}:{m['text']!r}({m['status']})"
                    for m in r["case"]["seed_memories"]
                ))
            for d in r["diffs"]:
                print(f"       ✗ {d}")
            if r["warnings"]:
                for w in dict.fromkeys(r["warnings"]):
                    print(f"       ⚠ 落库告警：{w}")
            print()

    print("-" * 78)
    print(f" 通过 {passed}/{len(cases)}    失败 {len(failed)}")
    print(f" 预期路由分布：{dict(exp_routes)}")
    print(f" 实际路由分布：{dict(act_routes)}")
    print(" 路由/状态按每轮多重集比较；候选文本尚未纳入统一期望格式。")
    print("-" * 78)

    if failed:
        print("\n 失败用例 id：" + ", ".join(r["case"]["id"] for r in failed))
    else:
        print("\n 全部用例通过（注意：这只说明 route/status 与规格一致，"
              "不代表语义合理，见 report_v1.md 的脆弱点分析）")

    return 0 if not failed else 1


if __name__ == "__main__":
    raise SystemExit(main())
