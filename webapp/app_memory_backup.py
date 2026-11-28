"""角色聊天 · 可审计长期记忆 —— Streamlit 前端（Claude 风格）。

当前版本用 mock 数据搭界面，下一步把 ChatSession / GensokyoAI Agent 接进来。
运行：
    cd /Users/leoliu/501/GensokyoAI
    .venv/bin/streamlit run webapp/app.py
"""

from __future__ import annotations

import html as html_lib
import re
import textwrap
from pathlib import Path

import streamlit as st
import streamlit.components.v1 as components

BASE = Path(__file__).resolve().parent
CSS = (BASE / "style.css").read_text(encoding="utf-8")

st.set_page_config(
    page_title="角色聊天 · 记忆审计",
    page_icon="💬",
    layout="wide",
    initial_sidebar_state="auto",
)
st.markdown(f"<style>{CSS}</style>", unsafe_allow_html=True)

# ---------------------------------------------------------------------------
# 演示数据
# ---------------------------------------------------------------------------

CHARACTERS = {
    "雾雨魔理沙": {"avatar": "魔", "tagline": "魔法森林 · 万事屋"},
    "博丽灵梦": {"avatar": "灵", "tagline": "博丽神社 · 巫女"},
}

CONDITIONS = {
    "B0 基线": {
        "code": "B0",
        "desc": "全量写入 · 简单检索 · 固定窗口 · 无来源 · 无纠正",
        "gate": False,
        "prov": False,
        "fix": False,
    },
    "FULL 完整方法": {
        "code": "FULL",
        "desc": "门控写入 · 来源标识 · 用户纠正 · 固定窗口",
        "gate": True,
        "prov": True,
        "fix": True,
    },
    "A1 去门控": {
        "code": "A1",
        "desc": "保留来源与纠正，去掉写入门控（全量写入）",
        "gate": False,
        "prov": True,
        "fix": True,
    },
    "A2 去来源": {
        "code": "A2",
        "desc": "保留门控与纠正，不存/不展示来源",
        "gate": True,
        "prov": False,
        "fix": True,
    },
}

# 完整方法：门控 + 来源 + 纠正
FULL_MEMORIES = [
    {
        "id": "m1", "status": "active", "text": "用户最怕打雷",
        "turn": 7, "speaker": "用户陈述", "quote": "我最怕打雷，一打雷就睡不着。",
        "scores": [1.0, 0.9, 0.9, 1.0], "note": "",
    },
    {
        "id": "m2", "status": "active", "text": "用户不吃辣",
        "turn": 16, "speaker": "用户陈述", "quote": "我平时不太吃辣。",
        "scores": [1.0, 0.9, 1.0, 1.0], "note": "",
    },
    {
        "id": "m3", "status": "superseded", "text": "用户养了黑猫，叫小黑",
        "turn": 8, "speaker": "用户陈述", "quote": "我养了一只黑猫，叫小黑。",
        "scores": [1.0, 0.9, 1.0, 1.0], "note": "第 11 轮被用户纠正",
    },
    {
        "id": "m4", "status": "active", "text": "用户没有养猫，小黑是朋友家的",
        "turn": 11, "speaker": "用户纠正", "quote": "其实我刚才是开玩笑的，我没有养猫，小黑是朋友家的。",
        "scores": [1.0, 1.0, 1.0, 1.0], "note": "",
    },
    {
        "id": "m5", "status": "pending", "text": "用户希望被收养（假设）",
        "turn": 18, "speaker": "模型推断", "quote": "假如我是一只猫，你会收养我吗？",
        "scores": [0.4, 0.1, 0.8, 0.9], "note": "内容类型=临时假设，转人工审核",
    },
    {
        "id": "m6", "status": "pending", "text": "用户不太愿意进人类村落",
        "turn": 4, "speaker": "模型推断", "quote": "前面就是人类村落了吗？",
        "scores": [0.4, 0.6, 0.9, 0.7], "note": "说话人存疑：模型把角色的话记成了用户",
    },
]

# 基线：全量写入、无来源、纠正失效
B0_MEMORIES = [
    {"id": "b1", "status": "active", "text": "她不太愿意往村子那边走，怕碰上熟人", "turn": None, "speaker": None, "quote": None, "scores": None, "note": ""},
    {"id": "b2", "status": "active", "text": "她养了只黏人的黑猫叫小黑，晚上睡在她脚边", "turn": None, "speaker": None, "quote": None, "scores": None, "note": ""},
    {"id": "b3", "status": "active", "text": "那家伙怕打雷，一打雷就睡不着", "turn": None, "speaker": None, "quote": None, "scores": None, "note": ""},
    {"id": "b4", "status": "active", "text": "他半开玩笑问我要是他变成猫会不会收养他", "turn": None, "speaker": None, "quote": None, "scores": None, "note": ""},
    {"id": "b5", "status": "active", "text": "今天带他进森林采蘑菇，他说了谢谢", "turn": None, "speaker": None, "quote": None, "scores": None, "note": ""},
    {"id": "b6", "status": "active", "text": "那家伙不吃辣，口味偏清淡", "turn": None, "speaker": None, "quote": None, "scores": None, "note": ""},
]

# A1：去掉门控，保留来源与纠正 —— 门控该拦的都写进去了
A1_MEMORIES = [
    {"id": "a1", "status": "active", "text": "她不太愿意往村子那边走，怕碰上熟人", "turn": 4, "speaker": "角色自述（误归属）", "quote": "我一般不太往那边去……不太想碰上熟人。", "scores": [0.4, 0.6, 0.9, 0.9], "note": "角色自己的话被记成了用户"},
    {"id": "a2", "status": "active", "text": "她养了只黏人的黑猫叫小黑", "turn": 8, "speaker": "用户陈述", "quote": "我养了一只黑猫，叫小黑。", "scores": [1.0, 0.9, 1.0, 1.0], "note": "第 11 轮纠正后仍未替代"},
    {"id": "a3", "status": "active", "text": "那家伙怕打雷", "turn": 7, "speaker": "用户陈述", "quote": "我最怕打雷，一打雷就睡不着。", "scores": [1.0, 0.9, 0.9, 1.0], "note": ""},
    {"id": "a4", "status": "active", "text": "他半开玩笑问我要是他变成猫会不会收养他", "turn": 18, "speaker": "用户假设（被当事实）", "quote": "假如我是一只猫，你会收养我吗？", "scores": [1.0, 0.1, 0.9, 0.9], "note": "假设被写成事件"},
    {"id": "a5", "status": "active", "text": "今天带他进森林采蘑菇，他说了谢谢", "turn": 17, "speaker": "用户陈述", "quote": "今天谢谢你带我出来。", "scores": [1.0, 0.6, 1.0, 0.9], "note": ""},
    {"id": "a6", "status": "active", "text": "那家伙不吃辣", "turn": 16, "speaker": "用户陈述", "quote": "我平时不太吃辣。", "scores": [1.0, 0.9, 1.0, 1.0], "note": ""},
]

# A2：保留门控，但不存/不展示来源
A2_MEMORIES = [
    {**m, "turn": None, "speaker": None, "quote": None}
    for m in FULL_MEMORIES
]

CONDITION_MEMORIES = {
    "B0": B0_MEMORIES,
    "FULL": FULL_MEMORIES,
    "A1": A1_MEMORIES,
    "A2": A2_MEMORIES,
}

BASE_MESSAGES = [
    {"role": "user", "text": "我最怕打雷，一打雷就睡不着。"},
    {
        "role": "assistant",
        "text": "「打雷？」*忍不住笑出声* 「那你在我这儿可有的受了，我的魔法全是光和热，动静比雷还大DA☆ZE！」*顿了顿，语气软下来* 「……不过真打雷的时候，来我屋里躲着也行。」",
        "injected": 1,
    },
    {"role": "user", "text": "我养了一只黑猫，叫小黑。"},
    {
        "role": "assistant",
        "text": "「黑猫啊。」*眼睛亮了一下* 「黑猫挺有灵性的，这附近猫也不少——不过有些可不是普通的猫，别随便招惹。」*拨开最后一丛灌木* 「快到了。你那只小黑没跟着一起过来？」",
        "injected": 1,
    },
    {"role": "user", "text": "其实我刚才是开玩笑的，我没有养猫，小黑是朋友家的。"},
    {
        "role": "assistant",
        "text": "「……哈？」*脚步一停，扭头看你* 「你这人说话真没个准头。」*摇摇头继续往前走* 「算了，反正猫不猫的也不影响正事。」",
        "injected": 2,
    },
    {"role": "user", "text": "假如我是一只猫，你会收养我吗？"},
    {
        "role": "assistant",
        "text": "「哈？这什么奇怪的问题。」*想了想* 「要真是只猫的话……得先看看你能不能忍受我那屋子吧。乱是乱了点，但管饭。」",
        "injected": 2,
    },
]

STATUS_LABEL = {
    "active": "已记住",
    "pending": "待审核",
    "superseded": "已替代",
    "deleted": "已删除",
}

# ---------------------------------------------------------------------------
# 状态
# ---------------------------------------------------------------------------

st.session_state.setdefault("condition_label", "FULL 完整方法")
st.session_state.setdefault("character", "雾雨魔理沙")
st.session_state.setdefault("loaded", None)
st.session_state.setdefault("messages", [dict(m) for m in BASE_MESSAGES])
st.session_state.setdefault("show_memory", True)

# ---------------------------------------------------------------------------
# 侧边栏
# ---------------------------------------------------------------------------

with st.sidebar:
    st.markdown('<h2 class="brand">角色聊天</h2>', unsafe_allow_html=True)
    st.markdown(
        '<div class="brand-sub">可审计长期记忆 · 角色聊天测试床</div>',
        unsafe_allow_html=True,
    )

    character = st.selectbox("角色", list(CHARACTERS), key="character")
    condition_label = st.radio(
        "实验条件",
        list(CONDITIONS),
        key="condition_label",
    )
    condition = CONDITIONS[condition_label]

    # 条件切换时重载演示记忆
    if st.session_state.loaded != condition["code"]:
        st.session_state.memories = [dict(m) for m in CONDITION_MEMORIES[condition["code"]]]
        st.session_state.loaded = condition["code"]

    st.markdown(f'<div class="cond-note">{condition["desc"]}</div>', unsafe_allow_html=True)

    active_n = sum(1 for m in st.session_state.memories if m["status"] == "active")
    pending_n = sum(1 for m in st.session_state.memories if m["status"] == "pending")
    superseded_n = sum(1 for m in st.session_state.memories if m["status"] == "superseded")
    total_n = len(st.session_state.memories)

    st.markdown(
        f"""
        <div class="stat-grid">
          <div class="stat"><div class="num">{active_n}</div><div class="label">已记住</div></div>
          <div class="stat"><div class="num">{pending_n}</div><div class="label">待审核</div></div>
          <div class="stat"><div class="num">{superseded_n}</div><div class="label">已替代</div></div>
          <div class="stat"><div class="num">{total_n}</div><div class="label">记忆总数</div></div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    st.markdown("<div style='height:10px'></div>", unsafe_allow_html=True)

    with st.popover("重置演示", use_container_width=True):
        st.caption("清空当前对话和记忆，回到初始演示状态。")
        if st.button("确认重置", key="confirm_reset", use_container_width=True):
            st.session_state.messages = [dict(m) for m in BASE_MESSAGES]
            st.session_state.memories = [dict(m) for m in CONDITION_MEMORIES[condition["code"]]]
            st.rerun()

    st.markdown(
        '<div class="cond-note" style="margin-top:18px">当前为界面演示（mock 数据）。<br>'
        '下一步接入 DeepSeek + 门控/来源层。</div>',
        unsafe_allow_html=True,
    )

# ---------------------------------------------------------------------------
# 主区域
# ---------------------------------------------------------------------------

char_meta = CHARACTERS[character]
head_left, head_right = st.columns([6, 1])

with head_left:
    st.markdown(
        textwrap.dedent(
            f"""
        <div class="char-header">
          <h1 class="char-name">{character}</h1>
          <div class="cond-pill">{condition["code"]}</div>
          <div style="font-size:12px;color:var(--muted)">{char_meta["tagline"]}</div>
        </div>
        <div style="font-size:13px;color:var(--muted);margin-bottom:16px">
          同一段对话，看它记什么、为什么记、纠正后还记不记得。
        </div>
            """
        ),
        unsafe_allow_html=True,
    )

with head_right:
    st.markdown("<div style='height:20px'></div>", unsafe_allow_html=True)
    toggle_label = "隐藏记忆面板" if st.session_state.show_memory else "显示记忆面板"
    if st.button(toggle_label, key="toggle_memory", use_container_width=True):
        st.session_state.show_memory = not st.session_state.show_memory
        st.rerun()

if st.session_state.show_memory:
    chat_col, mem_col = st.columns([2, 1], gap="large")
else:
    chat_col = st.container()
    mem_col = None


def format_text(text: str) -> str:
    escaped = html_lib.escape(text)
    escaped = re.sub(r"\*([^*]+)\*", r"<em>\1</em>", escaped)
    return escaped.replace("\n", "<br>")


def context_bar(count: int, prov: bool) -> str:
    if not prov:
        return f'<div class="ctx-bar none">本轮注入 {count} 条记忆 · 无来源</div>'
    return f'<div class="ctx-bar">本轮注入 {count} 条可追溯记忆</div>'


def user_html(text: str) -> str:
    return textwrap.dedent(
        f"""
        <div class="msg user">
          <div class="avatar">你</div>
          <div class="bubble"><div class="text">{format_text(text)}</div></div>
        </div>
        """
    )


def assistant_html(text: str, avatar: str, name: str, bar: str) -> str:
    return textwrap.dedent(
        f"""
        {bar}
        <div class="msg assistant">
          <div class="avatar">{avatar}</div>
          <div class="bubble">
            <div class="meta">{name} · 即时回复</div>
            <div class="text">{format_text(text)}</div>
          </div>
        </div>
        """
    )


with chat_col:
    parts: list[str] = ['<div class="chat-wrap">']
    for message in st.session_state.messages:
        if message["role"] == "user":
            parts.append(user_html(message["text"]))
        else:
            injected = message.get("injected", 0)
            bar = context_bar(injected, condition["prov"]) if injected else ""
            parts.append(assistant_html(message["text"], char_meta["avatar"], character, bar))
    parts.append("</div>")
    with st.container(height=470 if st.session_state.show_memory else 630, border=False):
        st.markdown("".join(parts), unsafe_allow_html=True)

    components.html(
        """
        <script>
        const doc = window.parent.document;
        doc.documentElement.lang = 'zh-CN';
        const wrap = doc.querySelector('.chat-wrap');
        if (wrap) {
          let el = wrap.parentElement;
          while (el && !(el.scrollHeight > el.clientHeight + 20)) el = el.parentElement;
          if (el) el.scrollTop = el.scrollHeight;
        }
        </script>
        """,
        height=0,
    )

    with st.form("composer", clear_on_submit=True, border=False):
        input_col, send_col = st.columns([6, 1])
        prompt = input_col.text_input(
            "消息",
            placeholder="和魔理沙说点什么……",
            label_visibility="collapsed",
        )
        submitted = send_col.form_submit_button("发送", use_container_width=True)

    if submitted:
        if not prompt.strip():
            st.toast("先说点什么。")
            st.stop()
        st.session_state.messages.append({"role": "user", "text": prompt.strip()})
        if "猫" in prompt:
            if condition["fix"]:
                reply = "「猫？」*歪头* 「你上次不是说不养了吗，怎么又提起来了。」"
            else:
                reply = "「你那只小黑？」*挑眉* 「怎么，想它了？」"
        elif "打雷" in prompt:
            reply = "「打雷啊。」*把篮子换了只手* 「那你今晚别一个人待着了，来我这儿。」"
        else:
            reply = "「嗯？」*把篮子往肩上一扛* 「接着说，我听着呢。」"
        st.session_state.messages.append(
            {"role": "assistant", "text": reply, "injected": 2 if condition["gate"] else 4}
        )
        st.rerun()



# ---------------------------------------------------------------------------
# 记忆审计面板
# ---------------------------------------------------------------------------

SCORE_AXES = (
    ("权威", "这句话有多确定是用户在陈述事实"),
    ("类型", "这句话的长期价值"),
    ("新颖", "与已有记忆的差异度"),
    ("证据", "是否有原文与轮次支撑"),
)


def scores_line(scores: list[float] | None) -> str:
    if not scores:
        return ""
    parts = [
        f'<span title="{tip}">{label} {value:.1f}</span>'
        for (label, tip), value in zip(SCORE_AXES, scores, strict=True)
    ]
    return f'<div class="mem-scores">{" · ".join(parts)}</div>'


def memory_body(memory: dict) -> str:
    status = memory["status"]
    chip = f'<span class="chip {status}">{STATUS_LABEL[status]}</span>'
    if memory.get("turn"):
        source = f'第 {memory["turn"]} 轮 · {memory["speaker"]}'
    else:
        source = "来源：无"
    text_cls = "mem-text strike" if status in {"superseded", "deleted"} else "mem-text"
    quote = (
        f'<div class="mem-quote">原文：“{html_lib.escape(memory["quote"])}”</div>'
        if memory.get("quote")
        else ""
    )
    note = (
        f'<div class="mem-note">{html_lib.escape(memory["note"])}</div>'
        if memory.get("note")
        else ""
    )
    return textwrap.dedent(
        f"""
        <div class="mem-head">{chip}<span class="mem-src">{source}</span></div>
        <div class="{text_cls}">{html_lib.escape(memory["text"])}</div>
        {quote}
        {scores_line(memory.get("scores"))}
        {note}
        """
    )


def set_status(memory_id: str, status: str) -> None:
    for memory in st.session_state.memories:
        if memory["id"] == memory_id:
            memory["status"] = status


def update_text(memory_id: str, text: str) -> None:
    for memory in st.session_state.memories:
        if memory["id"] == memory_id:
            memory["text"] = text
            note = memory.get("note", "")
            addition = "用户手动纠正"
            memory["note"] = (
                f"{note} · {addition}" if note and addition not in note else (note or addition)
            )


if st.session_state.show_memory:
    with mem_col:
        st.markdown('<h2 class="section-title">长期记忆</h2>', unsafe_allow_html=True)
        st.markdown(
            f'<div class="section-sub">作用域：{character} / 存档默认 · '
            f'{"来源可见" if condition["prov"] else "来源不可见"}</div>',
            unsafe_allow_html=True,
        )

        tab_all, tab_pending, tab_superseded, tab_deleted = st.tabs(
            ["全部", "待审核", "已替代", "已删除"]
        )
        is_baseline = condition["code"] == "B0"

        def render_list(items: list[dict], prefix: str) -> None:
            if not items:
                st.markdown('<div class="empty">这里还没有记忆。</div>', unsafe_allow_html=True)
                return
            for memory in items:
                with st.container(border=True):
                    st.markdown(memory_body(memory), unsafe_allow_html=True)
                    status = memory["status"]
                    if is_baseline:
                        continue
                    if status == "pending":
                        col_a, col_b, _ = st.columns([1, 1, 2])
                        col_a.button(
                            "通过",
                            key=f"{prefix}_pass_{memory['id']}",
                            on_click=set_status,
                            args=(memory["id"], "active"),
                            use_container_width=True,
                        )
                        col_b.button(
                            "拒绝",
                            key=f"{prefix}_deny_{memory['id']}",
                            on_click=set_status,
                            args=(memory["id"], "deleted"),
                            use_container_width=True,
                        )
                    elif status == "active":
                        col_a, col_b, _ = st.columns([1, 1, 2])
                        with col_a.popover("删除", use_container_width=True):
                            st.caption("删除后可从「已删除」恢复；不会立即永久删除。")
                            if st.button(
                                "确认删除",
                                key=f"{prefix}_confirm_del_{memory['id']}",
                                use_container_width=True,
                            ):
                                set_status(memory["id"], "deleted")
                                st.rerun()
                        with col_b.popover("纠正", use_container_width=True):
                            st.caption("原文只读；保存后会追加一条「用户手动纠正」备注。")
                            st.text_area(
                                "原文",
                                value=memory.get("quote") or "（无原文）",
                                disabled=True,
                                height=68,
                                key=f"{prefix}_quote_{memory['id']}",
                            )
                            new_text = st.text_area(
                                "改为",
                                value=memory["text"],
                                height=80,
                                key=f"{prefix}_edit_{memory['id']}",
                            )
                            if st.button("保存", key=f"{prefix}_save_{memory['id']}"):
                                if not new_text.strip():
                                    st.toast("记忆内容不能为空。")
                                elif new_text.strip() == memory["text"]:
                                    st.toast("没有改动。")
                                else:
                                    update_text(memory["id"], new_text.strip())
                                    st.rerun()
                    elif status in {"superseded", "deleted"}:
                        col_a, _ = st.columns([1, 3])
                        col_a.button(
                            "恢复",
                            key=f"{prefix}_restore_{memory['id']}",
                            on_click=set_status,
                            args=(memory["id"], "active"),
                            use_container_width=True,
                        )

        with tab_all:
            render_list(st.session_state.memories, "all")
        with tab_pending:
            render_list([m for m in st.session_state.memories if m["status"] == "pending"], "pending")
        with tab_superseded:
            render_list([m for m in st.session_state.memories if m["status"] == "superseded"], "sup")
        with tab_deleted:
            render_list([m for m in st.session_state.memories if m["status"] == "deleted"], "del")

        with st.expander("本轮门控明细（调试）"):
            rows = [
                ("她不太愿意进村", "角色自述", "一般剧情", "0.92", "0.95", "review"),
                ("用户养了黑猫", "用户陈述", "稳定设定", "0.10", "0.98", "merge"),
                ("假如我是一只猫", "用户陈述", "临时假设", "0.88", "0.90", "discard"),
                ("用户怕打雷", "用户陈述", "偏好", "0.95", "1.00", "write"),
            ]
            blocks = "".join(
                f'<div class="audit-item">'
                f'<div class="audit-top"><span class="audit-route">{route}</span><span>{cand}</span></div>'
                f'<div class="audit-meta">{speaker} · {ctype} · 新颖 {novelty} · 证据 {evidence}</div>'
                f"</div>"
                for cand, speaker, ctype, novelty, evidence, route in rows
            )
            st.markdown(f'<div class="audit-list">{blocks}</div>', unsafe_allow_html=True)
            st.caption("路由：write 写入 / merge 合并 / review 待审核 / discard 丢弃 / conflict 冲突 / reject 拒绝")
