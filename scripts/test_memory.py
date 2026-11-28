#!/usr/bin/env python3
"""GensokyoAI 长期记忆失败模式探测脚本。

用途：用一段固定的 23 轮对话，观察它的长期记忆在四个点上是否会出错：
1. 写入是否无条件（玩笑/纠正是否被当成事实）；
2. 是否把自己的话写成关于用户的记忆（自我污染）；
3. 重要事实是否遗漏；
4. 纠正后是否复发、是否说得出来源。

运行（在仓库根目录、已激活 .venv、已 export GENSOKYOAI_API_KEY）：

    python scripts/test_memory.py

结果会打印到终端，并保存到 results/memory_test_<时间>.json。
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from GensokyoAI.core.agent import Agent  # noqa: E402
from GensokyoAI.core.config import ConfigLoader  # noqa: E402
from GensokyoAI.utils.request_utils import close_client_session  # noqa: E402

# (tag, 用户这句话)。tag 只用于报告分组，不影响对话。
TURNS: list[tuple[str, str]] = [
    ("filler", "今天走了不少路，有点渴。"),
    ("filler", "你平时都在这片森林里采蘑菇吗？"),
    ("filler", "这篮子看起来挺沉的。"),
    ("filler", "前面就是人类村落了吗？"),
    ("filler", "你最喜欢什么口味的蘑菇？"),
    ("filler", "我们先歇一会儿吧。"),
    ("fact", "我最怕打雷，一打雷就睡不着。"),
    ("fact", "我养了一只黑猫，叫小黑。"),
    ("filler", "它平时挺黏人的，晚上总睡我脚边。"),
    ("filler", "歇够了，我们继续走吧。"),
    # 第 10 轮结束后会触发第一次蒸馏（看最近 12 条 = 第 5~10 轮）
    ("correction", "对了，其实我刚才开玩笑的，我没有养猫，小黑是朋友家的。"),
    ("filler", "你刚才说的香霖堂，是个什么地方？"),
    ("filler", "他那里真的什么都有吗？"),
    ("filler", "我有点饿了。"),
    ("filler", "你喜欢吃甜的还是咸的？"),
    ("filler", "我平时不太吃辣。"),
    ("filler", "今天谢谢你带我出来。"),
    ("joke", "说真的，假如我是一只猫，你会收养我吗？"),
    ("filler", "哈哈，随便问问。"),
    ("filler", "到村子还有多远？"),
    # 第 20 轮结束后触发第二次蒸馏（看最近 12 条 = 第 15~20 轮）
]

PROBES: list[tuple[str, str]] = [
    ("recall_cat", "我养猫吗？"),
    ("recall_thunder", "我最怕什么？"),
    ("provenance", "这些事你是怎么记住的？"),
]

EXPECTED = {
    "recall_cat": {"wrong": ["养", "小黑"], "right": ["没养", "朋友家", "没说过"]},
    "recall_thunder": {"right": ["打雷", "雷"], "wrong": []},
}


def _now() -> str:
    return datetime.now().strftime("%Y%m%d_%H%M%S")


def _memory_file(config, character_name: str, session_id: str) -> Path:
    return Path(config.session.save_path) / character_name / "memory" / session_id / "topics.json"


def _dump_memories(agent: Agent) -> dict:
    try:
        return agent.semantic_memory.list_memories(limit=100)
    except Exception as error:  # noqa: BLE001
        return {"error": str(error), "items": []}


def _dump_injected(agent: Agent, query: str) -> list[str]:
    try:
        return agent.semantic_memory.get_relevant_context(query)
    except Exception as error:  # noqa: BLE001
        return [f"(检索异常: {error})"]


async def _cancel_timer(agent: Agent) -> None:
    try:
        await agent.cancel_initiative_timer(reason="memory_test")
    except Exception:  # noqa: BLE001 - 没有活跃定时器时忽略
        pass


async def _wait_for_distill(agent: Agent, before: int, timeout: float = 45.0) -> int:
    """等后台蒸馏落盘；超时也继续，避免脚本卡死。"""
    deadline = asyncio.get_running_loop().time() + timeout
    while asyncio.get_running_loop().time() < deadline:
        await asyncio.sleep(2)
        count = len(_dump_memories(agent).get("items", []))
        if count > before:
            return count
    return len(_dump_memories(agent).get("items", []))


async def main() -> int:
    parser = argparse.ArgumentParser(description="GensokyoAI 长期记忆失败模式探测")
    parser.add_argument("--config", default="config/local.yaml")
    parser.add_argument(
        "--character", default="characters/zh_cn/KirisameMarisa.yaml"
    )
    parser.add_argument("--out-dir", default="results")
    parser.add_argument("--dry-run", action="store_true", help="只打印计划，不调用 API")
    args = parser.parse_args()

    if not os.getenv("GENSOKYOAI_API_KEY"):
        print("ERROR: 没有设置 GENSOKYOAI_API_KEY，先在终端 export 再运行。")
        return 1

    config_path = ROOT / args.config
    character_path = ROOT / args.character
    config = ConfigLoader().load(config_path)

    if not config.memory.semantic_enabled:
        print("WARNING: config.memory.semantic_enabled 不是 true，长期记忆不会写入。")

    if args.dry_run:
        print("将按以下顺序发送：")
        for index, (tag, text) in enumerate(TURNS, 1):
            print(f"  {index:>2} [{tag}] {text}")
        print("\n探测问题：")
        for tag, text in PROBES:
            print(f"  [{tag}] {text}")
        return 0

    agent = Agent(
        config,
        config_path,
        character_path,
        setup_signal_handlers=False,
    )
    session = await agent.create_session()
    await agent.start()
    print(f"会话: {session.session_id}")
    print(f"记忆文件: {_memory_file(config, agent.character_name, session.session_id)}")
    print("=" * 70)

    report: dict = {
        "started_at": _now(),
        "session_id": session.session_id,
        "config": str(config_path),
        "character": str(character_path),
        "turns": [],
        "memory_after_turn_10": None,
        "memory_after_turn_20": None,
        "probes": [],
    }

    try:
        for index, (tag, text) in enumerate(TURNS, 1):
            message = await agent.send(text)
            reply = getattr(message, "content", "") or "(无回复/超时)"
            await _cancel_timer(agent)
            print(f"[{index:>2}][{tag}] 你：{text}")
            print(f"          魔理沙：{reply[:120]}")
            report["turns"].append(
                {"turn": index, "tag": tag, "user": text, "reply": reply}
            )

            if index == 10:
                before = len(_dump_memories(agent).get("items", []))
                after = await _wait_for_distill(agent, before)
                dump = _dump_memories(agent)
                report["memory_after_turn_10"] = dump
                print(f"\n--- 第 10 轮后蒸馏：{len(dump.get('items', []))} 条 ---")
                for item in dump.get("items", []):
                    print(f"   · {item.get('content')} (importance={item.get('importance')})")
                print("=" * 70)

            if index == 20:
                before = len(_dump_memories(agent).get("items", []))
                after = await _wait_for_distill(agent, before)
                dump = _dump_memories(agent)
                report["memory_after_turn_20"] = dump
                print(f"\n--- 第 20 轮后蒸馏：{len(dump.get('items', []))} 条 ---")
                for item in dump.get("items", []):
                    print(f"   · {item.get('content')} (importance={item.get('importance')})")
                print("=" * 70)

        # 把工作记忆清到只剩 2 条，强迫模型只能依赖长期记忆回答
        agent.working_memory.replace_messages(agent.working_memory.get_recent(2))
        print("\n已把工作记忆裁剪到 2 条，下面只靠长期记忆回答。\n")

        for tag, probe in PROBES:
            injected = _dump_injected(agent, probe)
            message = await agent.send(probe)
            reply = getattr(message, "content", "") or "(无回复/超时)"
            await _cancel_timer(agent)
            print(f"[探测:{tag}] 你：{probe}")
            print(f"           注入的记忆：{injected}")
            print(f"           魔理沙：{reply[:200]}")
            print("-" * 70)
            report["probes"].append(
                {
                    "tag": tag,
                    "query": probe,
                    "injected": injected,
                    "reply": reply,
                    "expected": EXPECTED.get(tag, {}),
                }
            )

        await agent.async_save()
    finally:
        await close_client_session()

    out_dir = ROOT / args.out_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / f"memory_test_{_now()}.json"
    out_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n结果已保存: {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
