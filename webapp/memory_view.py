"""来源可追溯的长期记忆面板。

主要实现复用自：
/Users/leoliu/Downloads/501-projects-2026-11-17/GensokyoAI/webapp/memory_view.py
组员贡献依据用户陈述；无法确认作者姓名或上游归属，不据此臆测。
有限适配：缺字段安全默认、legacy_unreviewed 中文标签、既有 history 最新摘要。
原文与分数仅显示已有字段，不从记忆正文推造；分数是门控启发式评分，不是概率。
"""

from __future__ import annotations

import html
import hashlib
import textwrap

import streamlit as st

STATUS_LABEL = {
    "active": "已记住",
    "pending": "待审核",
    "conflict": "有矛盾",
    "superseded": "已替代",
    "deleted": "已删除",
}

AUTHORITY_LABEL = {
    "user_stated": "用户亲口说的",
    "user_confirmed": "用户确认过的",
    "system_summary": "系统总结的",
    "model_inferred": "AI 自己猜的",
    "legacy_unreviewed": "旧记录来源待确认",
}

SCORE_LABEL = (
    ("evidence", "证据"),
    ("type", "类型"),
    ("novelty", "新颖"),
    ("authority", "权威"),
)


def _score_text(value: object) -> str:
    """格式化分数，同时安全处理旧数据中的非数字值。"""
    try:
        return f"{float(value):.1f}"
    except (TypeError, ValueError):
        return html.escape(str(value))


def _created_text(value: object) -> str:
    created = str(value or "")
    return created[:16].replace("T", " ")


def memory_card(memory: dict, *, compact: bool = False, show_provenance: bool = True) -> str:
    """把一条记忆渲染成经过 HTML 转义的卡片。"""
    raw_status = str(memory.get("status") or "pending")
    status_class = raw_status if raw_status in STATUS_LABEL else "unknown"
    status_label = STATUS_LABEL.get(raw_status, "未知状态")
    raw_authority = str(memory.get("authority") or "unknown")
    authority_label = AUTHORITY_LABEL.get(raw_authority, "来源未知")

    source_parts = []
    turn = memory.get("turn")
    if turn is not None:
        source_parts.append(f"第 {turn} 轮")
    source_parts.append(authority_label)
    created = _created_text(memory.get("created_at"))
    if created:
        source_parts.append(created)
    source_html = html.escape(" · ".join(source_parts))

    text_class = "mem-text strike" if raw_status in {"superseded", "deleted"} else "mem-text"
    body = html.escape(str(memory.get("text") or ""))
    quote_value = memory.get("quote")
    quote = (
        f'<div class="mem-quote">原文：{html.escape(str(quote_value))}</div>'
        if quote_value
        else ""
    )

    scores = memory.get("scores")
    score_parts = []
    if isinstance(scores, dict):
        score_parts = [
            f"{label} {_score_text(scores[key])}"
            for key, label in SCORE_LABEL
            if scores.get(key) is not None
        ]
    scores_html = (
        f'<div class="mem-scores">{" · ".join(score_parts)}</div>'
        if score_parts
        else ""
    )

    reason = memory.get("reason")
    reason_html = (
        f'<div class="mem-note">{html.escape(str(reason))}</div>'
        if reason
        else ""
    )
    old_text = memory.get("superseded_text")
    old_text_html = (
        f'<div class="mem-note">旧说法：「{html.escape(str(old_text))}」</div>'
        if old_text
        else ""
    )

    history = memory.get("history")
    history_html = ""
    if isinstance(history, list) and history:
        latest = history[-1]
        previous = latest.get("text", "") if isinstance(latest, dict) else ""
        history_html = (
            f'<div class="mem-src">上次：{html.escape(str(previous))}'
            f'（共 {len(history)} 次更新）</div>'
        )

    if not show_provenance:
        source_html = quote = scores_html = history_html = reason_html = ""
    source_tag = f'<span class="mem-src">{source_html}</span>' if show_provenance else ""
    details = compact and show_provenance
    return textwrap.dedent(
        f"""
        <div class="mem-head"><span class="chip {status_class}">{status_label}</span>{source_tag}</div>
        <div class="{text_class}">{body}</div>
        {'<details class="mem-details"><summary>来源与门控详情</summary>' if details else ''}
        {quote}
        {scores_html}
        {reason_html}
        {old_text_html}
        {history_html}
        {'</details>' if details else ''}
        """
    )


def _review(character: str, memory_id: str, action: str, revision: str, notice_key: str) -> None:
    """Callback args retain the revision the user actually saw, before rerunning."""
    import memory_store
    try:
        result = memory_store.review_memory(character, memory_id, action, expected_revision=revision)
        ok = bool(result.get("ok", result.get("success", False)))
        fallback = {"keep": "已保留待审，仍不参与召回。", "confirm": "已确认采用。", "delete": "候选已逻辑删除，审计记录保留。"}
        errors = {
            "stale_revision": "记忆已更新，本次未修改。请核对新内容后重试。",
            "invalid_book": "记忆文件异常，未作修改；请先恢复有效文件。",
            "not_reviewable": "这条记录已处理，请查看最新状态。",
            "gate_requires_review": "这条候选仍有歧义，不能直接采用；请在聊天中明确更正事实。",
            "unsafe_confirmation": "这不是可直接确认的用户事实，请保留待审或删除候选。",
            "ambiguous_merge": "无法唯一确定要替代哪条记忆，未作修改；请在聊天中明确更正。",
            "unresolved_slot_conflict": "仍存在相互矛盾的资料，未作修改；请明确更正对应事实。",
        }
        error = result.get("error")
        error_message = (errors.get(error, "处理未完成，请核对最新记录后重试。") + f"（{error}）") if error else None
        message = result.get("message") or error_message or (fallback[action] if ok else "处理未完成，请刷新后重试。")
    except Exception as error:
        ok, message = False, f"处理失败：{error}。请核对最新候选后重试。"
    st.session_state[notice_key] = (ok, str(message))
    scope = hashlib.sha256(character.encode()).hexdigest()[:16]
    record_key = "review:" + scope + ":" + memory_id
    st.session_state[record_key + ":notice"] = (ok, str(message))
    # 成功或拒绝都结束这次确认，不能拿着旧版本反复点击、永久失败。
    st.session_state.pop(record_key + ":deleting", None)


def render_panel(memories: list[dict], *, character: str | None = None, show_provenance: bool = True) -> None:
    """Show candidates in place; preserve read-only callers without a character."""
    if not show_provenance:
        st.caption("来源证据记录/展示已关闭，门控仍按配置执行")
    items = [memory for memory in memories if isinstance(memory, dict)]
    live = [m for m in items if m.get("status") not in {"deleted", "superseded"}]
    archived = [m for m in items if m.get("status") in {"deleted", "superseded"}]
    revision = None
    scope = hashlib.sha256((character or "readonly").encode()).hexdigest()[:16]
    notice_key = "memory_review_notice:" + scope
    if character:
        import memory_store
        try:
            revision = memory_store.book_revision(character)
        except Exception as error:
            st.error(f"无法读取审核版本：{error}。审核操作暂不可用。")
    notice = st.session_state.get(notice_key)
    if notice:
        (st.success if notice[0] else st.error)(notice[1])
    if not live:
        st.markdown('<div class="empty">还没有待展示的记忆</div>', unsafe_allow_html=True)
    for memory in reversed(live[-20:]):
        with st.container(border=True):
            st.markdown(memory_card(memory, compact=True, show_provenance=show_provenance), unsafe_allow_html=True)
            candidate = memory.get("status", "pending") in {"pending", "conflict"} or memory.get("authority") == "legacy_unreviewed"
            memory_id = str(memory.get("id") or "")
            if character and revision is not None and candidate and memory_id:
                # Character and exact record identity prevent widget state crossing books.
                key = "review:" + scope + ":" + memory_id
                with st.expander("处理候选", expanded=False):
                    st.caption("待审候选不会参与长期召回。确认采用可能替代同字段旧值；有歧义时不会修改。")
                    local_notice = st.session_state.get(key + ":notice")
                    if local_notice and not local_notice[0]:
                        st.error(local_notice[1])
                    delete_revision = st.session_state.get(key + ":deleting")
                    if delete_revision is None:
                        st.button("保留待审", key=key + ":keep", on_click=_review,
                                  args=(character, memory_id, "keep", revision, notice_key), use_container_width=True)
                        st.button("确认采用", key=key + ":confirm", on_click=_review,
                                  args=(character, memory_id, "confirm", revision, notice_key), use_container_width=True)
                        # 确认期间不允许同时保留/采用本条，防止自己使确认版本过期。
                        if st.button("删除候选", key=key + ":delete", use_container_width=True):
                            st.session_state[key + ":deleting"] = revision
                            st.session_state.pop(key + ":notice", None)
                            st.rerun()
                    else:
                        st.warning("删除后不再召回；处理记录仍会保留。确认删除这条候选？")
                        st.button("确认删除候选", key=key + ":delete-confirm", on_click=_review,
                                  args=(character, memory_id, "delete", delete_revision, notice_key), use_container_width=True)
                        if st.button("取消删除", key=key + ":cancel", use_container_width=True):
                            st.session_state.pop(key + ":deleting", None)
                            st.rerun()
    if archived:
        with st.expander(f"处理记录（{len(archived)}）", expanded=False):
            for memory in reversed(archived[-20:]):
                with st.container(border=True):
                    st.markdown(memory_card(memory, compact=True, show_provenance=show_provenance), unsafe_allow_html=True)
