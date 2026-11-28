"""course_v1 门控记忆存储；旧记录仅在读取视图中隔离，不自动迁移。"""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
import warnings
from copy import deepcopy
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from uuid import uuid4

import gate

DATA_DIR = Path(__file__).resolve().parent / "data"


def _path(character: str) -> Path:
    # 读取不存在的记忆不应产生目录。
    safe = "".join(ch for ch in character if ch.isalnum() or ch in "_-") or "character"
    return Path(DATA_DIR) / f"memory_{safe}.json"


def _read_memories(character: str) -> list[dict]:
    path = _path(character)
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return []
    except UnicodeError as exc:
        raise ValueError(f"记忆文件不是有效 UTF-8，拒绝覆盖：{path}") from exc
    try:
        data = json.loads(text)
    except (ValueError, UnicodeError) as exc:
        raise ValueError(f"记忆 JSON 损坏，拒绝覆盖：{path}") from exc
    if not isinstance(data, list) or any(
        not isinstance(m, dict) or not isinstance(m.get("text"), str)
        or ("history" in m and not isinstance(m["history"], list))
        for m in data
    ):
        raise ValueError(f"记忆 JSON 结构无效（应为含 text 的对象列表），拒绝覆盖：{path}")
    return data


def _memory_view(memories: list[dict]) -> list[dict]:
    view = deepcopy(memories)
    for memory in view:
        # 兼容组员来源面板 schema：只在读取视图补空，不猜原文、评分或替代关系。
        for key in ("quote", "scores", "superseded_text", "superseded_by", "updated_at"):
            memory.setdefault(key, None)
        # 终态优先：旧数据缺来源不能把已删除/已替代记录重新显示为待审。
        # 只补读取视图的来源标签，绝不改写用户原始文件或恢复召回资格。
        if memory.get("status") in {"deleted", "superseded"}:
            if not memory.get("authority"):
                memory["authority"] = "legacy_unreviewed"
            continue
        if not memory.get("status") or not memory.get("authority"):
            memory["status"] = "pending"
            memory["authority"] = "legacy_unreviewed"
            old_reason = memory.get("reason", "")
            memory["reason"] = (f"{old_reason}；" if old_reason else "") + "旧记录缺少 status/authority，尚未经门控确认"
    return view


def load_memories(character: str) -> list[dict]:
    """返回安全视图；无来源/状态的旧记录不生效，且不回写文件。"""
    return _memory_view(_read_memories(character))


def save_memories(character: str, memories: list[dict]) -> None:
    """全量保留历史并原子替换；已有损坏文件必须由调用方人工处理。"""
    _read_memories(character)  # 即使被直接调用，也不把损坏库当作空库覆盖。
    if not isinstance(memories, list) or any(
        not isinstance(m, dict) or not isinstance(m.get("text"), str)
        or ("history" in m and not isinstance(m["history"], list))
        for m in memories
    ):
        raise ValueError("memories 必须是含 text 的对象列表，history 必须为列表")
    payload = json.dumps(memories, ensure_ascii=False, indent=2)
    path = _path(character)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent,
                                         prefix=f".{path.name}.", suffix=".tmp", delete=False) as stream:
            temporary = Path(stream.name)
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
        temporary = None
    finally:
        if temporary is not None:
            # 只清理由本次 NamedTemporaryFile 产生、位于目标目录的文件。
            target = temporary.resolve()
            if target.parent == path.parent.resolve() and target.name.startswith(f".{path.name}."):
                target.unlink(missing_ok=True)


def get_active_memories(character: str, limit: int = 8, *,
                        gate_enabled: bool = True) -> list[dict]:
    """本人基础槽位、偏好、其他长期资料、事件依次召回；不改写旧库。"""
    if limit <= 0:
        return []

    def rank(item):
        index, memory = item
        text = memory["text"]
        ctype = gate.classify_type(text)[0]
        if gate._subject(text) == "self" and gate._extract_slots(text):
            priority = 0
        elif ctype == "preference":
            priority = 1
        elif ctype == "stable":
            priority = 2
        else:
            priority = 3
        # 缺失/无效时间不猜测；同级同时间以存储位置较新者优先。
        recency = 0.0
        for field in ("updated_at", "created_at"):
            try:
                recency = datetime.fromisoformat(memory.get(field) or "").timestamp()
                break
            except (ValueError, TypeError, OverflowError, OSError):
                continue
        return priority, -recency, -index

    active = [(i, m) for i, m in enumerate(load_memories(character))
              if m.get("status") == "active" and m.get("authority") in gate.USER_SOURCES
              and (not gate_enabled or not gate.is_non_memory_utterance(m["text"]))]
    return [m for _, m in sorted(active, key=rank)[:limit]]


def process_message(character: str, text: str, turn: int,
                    authority: str = "user_stated", *, gate_enabled: bool = True,
                    provenance_enabled: bool = True) -> list[gate.Decision]:
    """应用门控，或为消融完全绕过写入筛选/分类/合并。

    provenance 是来源审计（quote/scores/source），不等于 authority 策略。
    authority 仍是内部可信输入标识；关闭审计不删除既有证据或语义历史。
    调用方用独立 character 键隔离实验，本函数不切换 DATA_DIR。
    """
    original = _read_memories(character)
    if not gate_enabled:
        # 不调用 gate、分类、相似度或冲突解析；一条输入就是一条原文记录。
        # Decision 默认分数不是测量值，必须显式置空，不冒充已通过门控。
        reason = "ablation bypass：门控关闭，原文直接 active；未经门控评估"
        decision = gate.Decision(
            text=text, route="write", status="active", reason=reason,
            authority_key=authority, authority_score=None, ctype=None,
            type_score=None, evidence=None, structure=None, grounding=None,
            similarity=None, novelty=None, storage_text=text,
        )
        now = datetime.now().astimezone().isoformat(timespec="microseconds")
        record = {"id": f"m_{uuid4().hex}", "text": text, "turn": turn,
                  "status": "active", "authority": authority, "reason": reason,
                  "created_at": now, "updated_at": now, "history": [],
                  "superseded_text": None, "superseded_by": None}
        if provenance_enabled:
            record.update(quote=text, source=authority)  # 原文可审计；没有评分。
        save_memories(character, [*original, record])
        return [decision]
    memories = _memory_view(original)
    if not provenance_enabled:
        # 读取视图的空证据占位不是收集到的证据，不能写入新快照/旧记录。
        for raw, memory in zip(original, memories):
            for key in ("quote", "scores", "source"):
                if key not in raw:
                    memory.pop(key, None)
    initial = deepcopy(memories)
    decisions = gate.gate(text, memories, authority=authority)
    applied = []
    changed = False
    for decision in decisions:
        if decision.route in ("reject", "discard"):
            applied.append(decision)
            continue
        now = datetime.now().astimezone().isoformat(timespec="microseconds")
        # 引用真实输入消息，不以规范化候选/存储文本伪充原文；评分直接来自判决。
        provenance = {
            "quote": text,
            "scores": {"evidence": decision.evidence, "type": decision.type_score,
                       "novelty": decision.novelty, "authority": decision.authority_score},
        } if provenance_enabled else {}
        if decision.route == "merge":
            target = gate.resolve_merge_target(memories, decision)
            if target is None:
                reason = f"{decision.reason}；存储合并目标缺失或有歧义，降为待确认，未改旧记录"
                warnings.warn(reason, RuntimeWarning, stacklevel=2)
                decision = replace(decision, route="review", status="pending", reason=reason,
                                   status_after=None, authority_after=None,
                                   replace_text=False, superseded_text=None)
            else:
                # 快照不嵌套历史，避免历史指数增长；包括来源、时间与原状态。
                snapshot = deepcopy({k: v for k, v in target.items()
                                     if k != "history" and (provenance_enabled or
                                                            k not in {"quote", "scores", "source"})})
                snapshot.update({"changed_at": now, "candidate_text": decision.text,
                                 "candidate_authority": decision.authority_key,
                                 "change_reason": decision.reason})
                target.setdefault("history", []).append(snapshot)
                if provenance_enabled:
                    target.setdefault("source", target.get("authority", "legacy_unreviewed"))
                if decision.replace_text:
                    target["text"] = decision.storage_text if decision.storage_text is not None else decision.text
                target["status"] = decision.status_after or decision.status
                target["authority"] = decision.authority_after or decision.authority_key
                target.update({"reason": decision.reason, "turn": turn, "updated_at": now,
                               **provenance})
                if decision.superseded_text is not None:
                    target["superseded_text"] = decision.superseded_text
                target.setdefault("superseded_by", None)
                # 已知旧记录没有创建时间时，不虚构其原始时间。
                target.setdefault("created_at", None)
                applied.append(decision)
                changed = True
                continue
        if decision.route not in ("write", "review", "conflict"):
            raise ValueError(f"未知门控路由：{decision.route!r}")
        memories.append({
            "id": f"m_{uuid4().hex}",
            "text": decision.storage_text if decision.storage_text is not None else decision.text,
            "turn": turn,
            "status": decision.status,
            "authority": decision.authority_key,
            **({"source": decision.authority_key} if provenance_enabled else {}),
            "reason": decision.reason,
            "created_at": now,
            "updated_at": now,
            "history": [],
            "superseded_text": decision.superseded_text,
            "superseded_by": None,
            **provenance,
        })
        applied.append(decision)
        changed = True
    if changed:
        # 未触及的旧记录保持原始字段，不因另一次消息顺便迁移。
        for index, before in enumerate(initial):
            if memories[index] == before:
                memories[index] = original[index]
        save_memories(character, memories)
    return applied


def book_revision(character: str) -> str:
    """完整真实 book 字节的确定性指纹；防过期动作，不是跨进程 CAS。

    损坏库不提供可操作版本；缺库与空列表文件的版本不同。
    """
    _read_memories(character)
    try:
        payload = b"book\0" + _path(character).read_bytes()
    except FileNotFoundError:
        payload = b"missing-book\0"
    return hashlib.sha256(payload).hexdigest()


def review_memory(character: str, memory_id: str, action: str,
                  expected_revision: str) -> dict:
    """用户显式审查非 active 候选；所有预判在副本中完成，一次原子 save。

    keep 不等于确认；delete 仅改状态。拒绝返回 ok=False/error，字节不变。
    quote 只能沿用已有来源，不把候选文本伪装成原始消息。
    单用户原型：版本检查不是跨进程 compare-and-swap。
    """
    def refused(error):
        return {"ok": False, "action": action, "memory_id": memory_id, "error": error}

    if action not in ("keep", "delete", "confirm"):
        return refused("invalid_action")
    try:
        revision = book_revision(character)
        original = _read_memories(character)
    except (ValueError, OSError):
        return refused("invalid_book")
    if not isinstance(expected_revision, str) or expected_revision != revision:
        return refused("stale_revision")
    if not isinstance(memory_id, str) or not memory_id:
        return refused("missing_id")
    ids = [m.get("id") for m in original if m.get("id") is not None]
    if any(not isinstance(i, str) or not i for i in ids) or len(ids) != len(set(ids)):
        return refused("duplicate_or_invalid_id")
    matches = [i for i, m in enumerate(original) if m.get("id") == memory_id]
    if len(matches) != 1:
        return refused("missing_id")
    index = matches[0]
    candidate = deepcopy(original[index])
    if candidate.get("status") in ("active", "deleted", "superseded"):
        return refused("not_reviewable")
    if candidate.get("status") not in (None, "", "pending", "conflict", "legacy"):
        return refused("not_reviewable")
    now = datetime.now().astimezone().isoformat(timespec="microseconds")
    audit = {"action": action, "time": now, "old_status": candidate.get("status"),
             "old_authority": candidate.get("authority"), "actor": "user",
             "expected_revision": revision}
    if "manual_review" in candidate and not isinstance(candidate["manual_review"], list):
        return refused("invalid_audit")
    memories = deepcopy(original)
    target_ids = []
    if action == "confirm":
        if gate.is_question(candidate["text"]) or gate.is_non_memory_utterance(candidate["text"]):
            return refused("unsafe_confirmation")
        book = _memory_view([m for i, m in enumerate(original) if i != index])
        decisions = gate.gate(candidate["text"], book, authority="user_confirmed")
        if not decisions or any(d.route not in ("write", "merge") for d in decisions):
            return refused("gate_requires_review")
        # 使用原始副本而非读取视图，绝不顺带迁移未触及的旧记录。
        working = [m for i, m in enumerate(memories) if i != index]
        for d in decisions:
            if d.route == "merge":
                target = gate.resolve_merge_target(working, d)
                if target is None or not isinstance(target.get("id"), str) or not target["id"]:
                    return refused("ambiguous_merge")
                if target.get("status") in ("deleted", "superseded"):
                    return refused("retired_merge_target")
            else:
                target = deepcopy(candidate)
                target["id"] = memory_id if not target_ids else f"m_{uuid4().hex}"
                target["history"] = deepcopy(candidate.get("history", []))
                working.append(target)
            if "manual_review" in target and not isinstance(target["manual_review"], list):
                return refused("invalid_audit")
            snapshot = deepcopy({k: v for k, v in target.items() if k != "history"})
            snapshot.update({"changed_at": now, "change_reason": d.reason,
                             "candidate_id": memory_id, "candidate_text": candidate["text"]})
            target.setdefault("history", []).append(snapshot)
            target.setdefault("source", target.get("authority", "legacy_unreviewed"))
            if d.route == "write" or d.replace_text:
                target["text"] = d.storage_text if d.storage_text is not None else d.text
            target.update(status="active", authority="user_confirmed", updated_at=now,
                          reason=d.reason)
            # 合并目标保留原 quote/source；候选原始证据在候选及快照中可审计。
            target.setdefault("manual_review", []).append(deepcopy(audit))
            if d.superseded_text is not None:
                target["superseded_text"] = d.superseded_text
            target_ids.append(target["id"])
        # 门控若只处理了一个冲突目标，不能遗留另一个基本槽位矛盾。
        active = [m for m in _memory_view(working) if m.get("status") == "active"
                  and m.get("authority") in gate.USER_SOURCES]
        for left in active:
            if left.get("id") not in target_ids:
                continue
            for right in active:
                if left is not right and gate._subject(left["text"]) == gate._subject(right["text"]) \
                        and gate._slot_conflicts(left["text"], right["text"]):
                    return refused("unresolved_slot_conflict")
        if memory_id in target_ids:
            # 复用原候选ID；按原位置存回，其他新记录附后。
            adopted = next(m for m in working if m.get("id") == memory_id)
            memories[index] = adopted
        else:
            candidate.update(status="superseded", superseded_by=target_ids[0],
                             superseded_by_ids=list(dict.fromkeys(target_ids)), updated_at=now)
            candidate.setdefault("manual_review", []).append(audit)
            memories[index] = candidate
        by_id = {m.get("id"): m for m in working if m.get("id") in target_ids}
        for i, old in enumerate(memories):
            if i != index and old.get("id") in by_id:
                memories[i] = by_id[old["id"]]
        existing = {m.get("id") for m in memories}
        memories.extend(m for m in working if m.get("id") in target_ids and m.get("id") not in existing)
    else:
        candidate.setdefault("manual_review", []).append(audit)
        candidate["updated_at"] = now
        if action == "delete":
            candidate["status"] = "deleted"
        memories[index] = candidate
    save_memories(character, memories)
    return {"ok": True, "action": action, "memory_id": memory_id,
            "status": memories[index].get("status"),
            "target_ids": list(dict.fromkeys(target_ids)), "revision": book_revision(character)}


def add_memory(character: str, text: str, turn: int,
               authority: str = "user_stated") -> list[gate.Decision]:
    """兼容旧入口名称/参数；返回判决列表，不再无条件返回原文记录。"""
    return process_message(character, text, turn, authority=authority)


def clear_memories(character: str) -> None:
    """仅供用户明确清空操作调用；不被 load/save/process 自动调用。"""
    directory = Path(DATA_DIR).resolve()
    path = _path(character)
    target = path.resolve()
    # 同时拒绝符号链接到目录外的文件，先校验绝对目标再 unlink。
    if target.parent != directory or target.name != path.name:
        raise ValueError(f"拒绝清空目录外的记忆目标：{target}")
    target.unlink(missing_ok=True)
