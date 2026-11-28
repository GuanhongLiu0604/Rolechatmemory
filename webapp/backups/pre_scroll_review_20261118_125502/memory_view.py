"""来源可追溯的长期记忆面板。

主要实现复用自：
/Users/leoliu/Downloads/501-projects-2026-11-17/GensokyoAI/webapp/memory_view.py
组员贡献依据用户陈述；无法确认作者姓名或上游归属，不据此臆测。
有限适配：缺字段安全默认、legacy_unreviewed 中文标签、既有 history 最新摘要。
原文与分数仅显示已有字段，不从记忆正文推造；分数是门控启发式评分，不是概率。
"""

from __future__ import annotations

import html
import textwrap

import streamlit as st

STATUS_LABEL = {
    "active": "已记住",
    "pending": "待审核",
    "conflict": "有矛盾",
    "superseded": "已替代",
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


def memory_card(memory: dict) -> str:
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

    text_class = "mem-text strike" if raw_status == "superseded" else "mem-text"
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

    return textwrap.dedent(
        f"""
        <div class="mem-head"><span class="chip {status_class}">{status_label}</span><span class="mem-src">{source_html}</span></div>
        <div class="{text_class}">{body}</div>
        {quote}
        {scores_html}
        {reason_html}
        {old_text_html}
        {history_html}
        """
    )


def render_panel(memories: list[dict]) -> None:
    """显示最近 20 条记忆；空列表时显示提示。"""
    items = [memory for memory in memories if isinstance(memory, dict)]
    if not items:
        st.markdown('<div class="empty">还没有记忆</div>', unsafe_allow_html=True)
        return

    for memory in reversed(items[-20:]):
        with st.container(border=True):
            st.markdown(memory_card(memory), unsafe_allow_html=True)