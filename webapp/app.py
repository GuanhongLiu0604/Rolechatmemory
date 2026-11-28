"""角色聊天：课程版门控决定长期记忆写入，仅召回已生效用户事实。

待审与冲突不注入长期记忆上下文；面板展示来源，并提供带版本保护的候选审核。
"""

from __future__ import annotations

import hashlib
import hmac
import html as html_lib
import json
import os
import re
import textwrap
from pathlib import Path

import streamlit as st
import streamlit.components.v1 as components
import yaml
from openai import OpenAI

import memory_store
import memory_view
from ablation_config import make_config
from chat_context import bind_world, build_request_context, resolve_world

BASE = Path(__file__).resolve().parent.parent
CSS = (Path(__file__).resolve().parent / "style.css").read_text(encoding="utf-8")

st.set_page_config(
    page_title="角色聊天",
    page_icon="💬",
    layout="wide",
    initial_sidebar_state="auto",
)
st.markdown(f"<style>{CSS}</style>", unsafe_allow_html=True)

MODEL = os.getenv("DEEPSEEK_MODEL", "deepseek-chat")

CHARACTERS = {
    "雾雨魔理沙": "characters/zh_cn/KirisameMarisa.yaml",
    "博丽灵梦": "characters/zh_cn/HakureiReimu.yaml",
}

UPLOAD_DIR = Path(__file__).resolve().parent / "uploads"
CUSTOM_CARD_FILE = UPLOAD_DIR / "card.json"
WORLD_FILE = UPLOAD_DIR / "world.txt"
WORLD_BINDING_FILE = UPLOAD_DIR / "world_binding.json"


def _parse_character(raw: bytes, filename: str) -> dict:
    suffix = Path(filename).suffix.lower()
    text = raw.decode("utf-8", errors="ignore")
    if suffix in {".yaml", ".yml"}:
        data = yaml.safe_load(text)
    elif suffix == ".json":
        data = json.loads(text)
    else:
        data = {"name": Path(filename).stem, "system_prompt": text}

    if not isinstance(data, dict):
        raise ValueError("角色卡必须是 YAML / JSON 对象")
    if isinstance(data.get("data"), dict):
        data = data["data"]

    name = str(data.get("name") or data.get("char_name") or Path(filename).stem)
    parts = []
    for key in ("system_prompt", "description", "personality", "scenario"):
        value = data.get(key)
        if value:
            parts.append(str(value).strip())
    if data.get("mes_example"):
        parts.append("【示例对话】\n" + str(data["mes_example"]).strip())
    system_prompt = "\n\n".join(parts) or "你是一个角色扮演助手。"

    greeting = data.get("greeting") or data.get("first_mes") or "……"
    return {"name": name, "system_prompt": system_prompt, "greeting": str(greeting)}


def _parse_world(raw: bytes, filename: str) -> str:
    suffix = Path(filename).suffix.lower()
    text = raw.decode("utf-8", errors="ignore").strip()
    if suffix == ".json":
        data = json.loads(text)
        if isinstance(data, dict) and isinstance(data.get("entries"), dict):
            chunks = []
            for entry in data["entries"].values():
                if isinstance(entry, dict):
                    content = entry.get("content") or "\n".join(entry.get("key", []))
                    if content:
                        chunks.append(str(content).strip())
            text = "\n\n".join(chunks) or text
    elif suffix in {".yaml", ".yml"}:
        data = yaml.safe_load(text)
        if isinstance(data, dict) and isinstance(data.get("entries"), dict):
            chunks = []
            for entry in data["entries"].values():
                if isinstance(entry, dict):
                    content = entry.get("content") or "\n".join(entry.get("key", []))
                    if content:
                        chunks.append(str(content).strip())
            text = "\n\n".join(chunks) or text
    return text[:8000]


def _load_custom_card() -> dict | None:
    if not CUSTOM_CARD_FILE.exists():
        return None
    try:
        data = json.loads(CUSTOM_CARD_FILE.read_text(encoding="utf-8"))
    except Exception:
        return None
    return data if isinstance(data, dict) else None


def _load_world() -> str:
    if not WORLD_FILE.exists():
        return ""
    try:
        return WORLD_FILE.read_text(encoding="utf-8").strip()
    except Exception:
        return ""


def _load_world_binding() -> dict | None:
    try:
        data = json.loads(WORLD_BINDING_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _clear_uploads() -> None:
    root = UPLOAD_DIR.resolve()
    paths = (CUSTOM_CARD_FILE, WORLD_FILE, WORLD_BINDING_FILE)
    # Validate every absolute target before deleting any file; reject symlink escapes.
    for path in paths:
        target = path.resolve()
        if not target.is_relative_to(root) or target == root:
            raise ValueError("拒绝删除上传目录之外的文件")
    for path in paths:
        if path.exists() or path.is_symlink():
            path.unlink()


CUSTOM_CARD = _load_custom_card()
WORLD_TEXT = _load_world()
WORLD_BINDING = _load_world_binding()

CUSTOM_LABEL = None
if CUSTOM_CARD:
    CUSTOM_LABEL = str(CUSTOM_CARD.get("name") or "上传的角色")
    if CUSTOM_LABEL in CHARACTERS:
        CUSTOM_LABEL = f"{CUSTOM_LABEL}（上传）"


@st.cache_data(show_spinner=False)
def load_card(path: str) -> dict:
    data = yaml.safe_load((BASE / path).read_text(encoding="utf-8"))
    return {
        "name": data.get("name") or "角色",
        "system_prompt": data.get("system_prompt") or "你是一个角色扮演助手。",
        "greeting": data.get("greeting") or "……",
    }


@st.cache_resource(show_spinner=False)
def get_client(api_key: str) -> OpenAI:
    return OpenAI(api_key=api_key, base_url="https://api.deepseek.com", timeout=90.0)


def get_app_password() -> str | None:
    value = os.getenv("APP_PASSWORD")
    if value:
        return value
    try:
        if "APP_PASSWORD" in st.secrets:
            return str(st.secrets["APP_PASSWORD"])
    except Exception:
        pass
    return None


def get_api_key() -> str | None:
    for name in ("DEEPSEEK_API_KEY", "GENSOKYOAI_API_KEY"):
        value = os.getenv(name)
        if value:
            return value
    try:
        for name in ("DEEPSEEK_API_KEY", "GENSOKYOAI_API_KEY"):
            if name in st.secrets:
                return str(st.secrets[name])
    except Exception:
        pass
    return None


def format_text(text: str) -> str:
    escaped = html_lib.escape(text)
    escaped = re.sub(r"\*([^*]+)\*", r"<em>\1</em>", escaped)
    return escaped.replace("\n", "<br>")


def user_html(text: str) -> str:
    return textwrap.dedent(
        f"""
        <div class="msg user">
          <div class="avatar">你</div>
          <div class="bubble"><div class="text">{format_text(text)}</div></div>
        </div>
        """
    )


def assistant_html(text: str, avatar: str, name: str, error: bool = False) -> str:
    meta = f"{name} · {'连接异常' if error else '实时回复'}"
    return textwrap.dedent(
        f"""
        <div class="msg assistant">
          <div class="avatar">{avatar}</div>
          <div class="bubble">
            <div class="meta">{meta}</div>
            <div class="text">{format_text(text)}</div>
          </div>
        </div>
        """
    )


def stream_reply(card: dict, character: str, api_key: str, *, config=None) -> None:
    config = config or make_config()
    book = config.book_key(character)
    avatar = card["name"][0] if card["name"] else "角"
    placeholder = st.empty()
    placeholder.markdown(
        f'<div class="chat-wrap">{assistant_html("……", avatar, card["name"])}</div>',
        unsafe_allow_html=True,
    )

    partial = ""
    user_text = ""
    audit = None
    st.session_state.pop("last_request_context", None)
    try:
        memories = (memory_store.get_active_memories(book, limit=8, gate_enabled=config.gate_enabled)
                    if config.experiment else memory_store.get_active_memories(character, limit=8))
        history = [
            {"role": m["role"], "content": m["content"]}
            for m in st.session_state.chat
            if not m.get("error")
        ][-16:]
        if history and history[-1]["role"] == "user":
            user_text = history[-1]["content"]

        messages, audit = build_request_context(
            character, card, memories, WORLD_TEXT, WORLD_BINDING, history
        )
        audit["model_parameters"] = {
            "model": MODEL, "temperature": 0.85, "top_p": 0.95,
            "max_tokens": 800, "stream": True,
        }
        if config.experiment:
            audit["ablation"] = config.as_dict()
        audit["request_state"] = "requesting"
        st.session_state.last_request_context = audit
        stream = get_client(api_key).chat.completions.create(
            model=MODEL,
            messages=messages,
            temperature=0.85,
            top_p=0.95,
            max_tokens=800,
            stream=True,
        )
        for chunk in stream:
            if not chunk.choices:
                continue
            delta = chunk.choices[0].delta.content or ""
            if not delta:
                continue
            partial += delta
            placeholder.markdown(
                f'<div class="chat-wrap">{assistant_html(partial + "▍", avatar, card["name"])}</div>',
                unsafe_allow_html=True,
            )

        audit["request_state"] = "completed"
        st.session_state.last_request_context = audit
        reply = partial.strip() or "（没有回复）"
        st.session_state.chat.append({"role": "assistant", "content": reply})
        st.session_state.turn = st.session_state.get("turn", 0) + 1
        if user_text:
            if config.experiment:
                memory_store.process_message(book, user_text, st.session_state.turn, authority="user_stated",
                                             gate_enabled=config.gate_enabled, provenance_enabled=config.provenance_enabled)
            else:
                memory_store.process_message(character, user_text, st.session_state.turn, authority="user_stated")
    except Exception as error:  # noqa: BLE001
        if audit is not None:
            audit["request_state"] = "failed"
            st.session_state.last_request_context = audit
        st.session_state.chat.append(
            {
                "role": "assistant",
                "content": f"回复或记忆处理失败：{error}",
                "error": True,
            }
        )
    finally:
        st.session_state.pending = False
        placeholder.empty()
        st.rerun()


def _select_ablation(gate: bool, provenance: bool) -> None:
    st.session_state.ablation_experiment = True
    st.session_state.ablation_gate = gate
    st.session_state.ablation_provenance = provenance


api_key = get_api_key()
st.session_state.setdefault("show_memory", True)
st.session_state.setdefault("pending", False)
st.session_state.setdefault("authed", False)

app_password = get_app_password()
if app_password and not st.session_state.authed:
    st.markdown('<h2 class="brand" style="margin-top:40px">角色聊天</h2>', unsafe_allow_html=True)
    st.markdown(
        '<div class="brand-sub">请输入访问口令后进入。</div>',
        unsafe_allow_html=True,
    )
    with st.form("login"):
        entered = st.text_input("访问口令", type="password", placeholder="输入访问口令")
        if st.form_submit_button("进入"):
            if hmac.compare_digest(entered, app_password):
                st.session_state.authed = True
                st.rerun()
            else:
                st.error("口令不正确。")
    st.stop()

# ---------------------------------------------------------------------------
# 侧边栏
# ---------------------------------------------------------------------------

with st.sidebar:
    st.markdown('<h2 class="brand">角色聊天</h2>', unsafe_allow_html=True)
    st.markdown(
        '<div class="brand-sub">DeepSeek 实时对话 · 角色卡驱动</div>',
        unsafe_allow_html=True,
    )

    options = list(CHARACTERS)
    if CUSTOM_LABEL:
        options.append(CUSTOM_LABEL)

    if st.session_state.pop("switch_to_custom", False) and CUSTOM_LABEL:
        st.session_state.character = CUSTOM_LABEL
    if st.session_state.pop("switch_to_default", False):
        st.session_state.character = options[0]

    if st.session_state.get("character") not in options:
        st.session_state.character = CUSTOM_LABEL or options[0]

    character = st.selectbox("角色", options, key="character")
    card = CUSTOM_CARD if character == CUSTOM_LABEL else load_card(CHARACTERS[character])

    with st.expander("消融实验", expanded=False):
        st.session_state.setdefault("ablation_experiment", False)
        st.session_state.setdefault("ablation_gate", True)
        st.session_state.setdefault("ablation_provenance", True)
        experiment = st.toggle("实验模式", key="ablation_experiment")
        if not experiment:
            st.session_state.ablation_gate = True
            st.session_state.ablation_provenance = True
        gate = st.toggle("门控", key="ablation_gate", disabled=not experiment)
        provenance = st.toggle("来源证据", key="ablation_provenance", disabled=not experiment)
        left, right = st.columns(2)
        for column, label, g, p in (
            (left, "全关基线", False, False), (right, "仅门控", True, False),
            (left, "仅来源", False, True), (right, "完整系统", True, True),
        ):
            column.button(label, key=f"ablation_{int(g)}{int(p)}", on_click=_select_ablation,
                          args=(g, p), use_container_width=True)
        config = make_config(experiment=experiment, gate_enabled=gate, provenance_enabled=provenance)
        st.caption(f"当前：{config.label} · {config.code}" if experiment else "当前：正式模式 · 两模块全开")
        st.caption("来源开关控制证据记录与展示，不改变门控内部权威规则。只评价可追溯性，不代表回答更准确。")
        st.caption("切组重置短期对话，各组长期记忆独立保留")

    book = config.book_key(character)
    context = (character, config.experiment, config.code)
    if st.session_state.get("chat_context") != context:
        st.session_state.chat = [{"role": "assistant", "content": card["greeting"]}]
        st.session_state.chat_character = character
        st.session_state.chat_context = context
        st.session_state.turn = 0
        st.session_state.pending = False
        st.session_state.pop("last_request_context", None)
        st.session_state.scroll_session = os.urandom(8).hex()

    st.markdown(
        f'<div class="cond-pill">{MODEL}</div>'
        f'<div class="cond-note">DeepSeek · {"API 已配置" if api_key else "API 未配置"}</div>',
        unsafe_allow_html=True,
    )

    memories = memory_store.load_memories(book)
    st.markdown(
        f'<div class="stat-grid" style="margin-top:12px">'
        f'<div class="stat"><div class="num">{len(memories)}</div><div class="label">长期记忆</div></div>'
        f'<div class="stat"><div class="num">{st.session_state.get("turn", 0)}</div><div class="label">本轮轮次</div></div>'
        f"</div>",
        unsafe_allow_html=True,
    )

    with st.popover("上传角色卡 / 世界书", use_container_width=True):
        st.caption("角色卡：YAML / JSON；世界书：TXT / MD / JSON / YAML。选好文件后点「确认上传」。")
        card_file = st.file_uploader(
            "角色卡", type=["yaml", "yml", "json"], key="upload_card"
        )
        world_file = st.file_uploader(
            "世界书", type=["txt", "md", "json", "yaml", "yml"], key="upload_world"
        )

        has_file = card_file is not None or world_file is not None
        if st.button(
            "确认上传",
            key="confirm_upload",
            type="primary",
            use_container_width=True,
            disabled=not has_file,
        ):
            uploaded_card = False
            if card_file is not None:
                try:
                    parsed = _parse_character(card_file.getvalue(), card_file.name)
                    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
                    CUSTOM_CARD_FILE.write_text(
                        json.dumps(parsed, ensure_ascii=False, indent=2),
                        encoding="utf-8",
                    )
                    uploaded_card = True
                except Exception as error:
                    st.error(f"角色卡解析失败：{error}")

            if world_file is not None:
                try:
                    text = _parse_world(world_file.getvalue(), world_file.name)
                    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
                    owner_card = parsed if uploaded_card else card
                    owner = character
                    if uploaded_card:
                        owner = str(parsed.get("name") or "上传的角色")
                        if owner in CHARACTERS:
                            owner = f"{owner}（上传）"
                    binding = bind_world(owner, owner_card, text)
                    WORLD_FILE.write_text(text, encoding="utf-8")
                    WORLD_BINDING_FILE.write_text(
                        json.dumps(binding, ensure_ascii=False, indent=2), encoding="utf-8"
                    )
                except Exception as error:
                    st.error(f"世界书解析失败：{error}")

            if uploaded_card:
                st.session_state.switch_to_custom = True
            if uploaded_card or world_file is not None:
                st.rerun()

        if CUSTOM_CARD or WORLD_TEXT:
            if st.button("移除上传内容", key="clear_uploads", use_container_width=True):
                _clear_uploads()
                st.session_state.switch_to_default = True
                st.rerun()

    _, world_reason = resolve_world(character, card, WORLD_TEXT, WORLD_BINDING)
    st.caption(
        f'角色卡：{"上传 · " + str(card["name"]) if character == CUSTOM_LABEL else "内置"}'
    )
    st.caption(f"世界书：{world_reason}")

    with st.expander("本轮实际注入（只读）", expanded=False):
        last_context = st.session_state.get("last_request_context")
        if isinstance(last_context, dict) and last_context.get("character") == character:
            st.caption("最近一次实际请求的快照；不重新召回。messages_sha256 为请求消息载荷哈希。")
            st.json(last_context)
        else:
            st.caption("当前角色尚未发送请求，没有实际注入快照。")

    with st.popover("清空对话", use_container_width=True):
        st.caption("只清空当前聊天，不清空长期记忆。")
        if st.button("确认清空对话", key="confirm_clear_chat", use_container_width=True):
            st.session_state.chat = [{"role": "assistant", "content": card["greeting"]}]
            st.session_state.turn = 0
            st.session_state.pop("last_request_context", None)
            st.rerun()

    with st.popover("清空记忆", use_container_width=True):
        st.caption(f"删除当前{config.label if config.experiment else '正式'}记忆组的全部长期记忆，不可恢复；不影响其他组。")
        if st.button("确认清空记忆", key="confirm_clear_memory", use_container_width=True):
            memory_store.clear_memories(book)
            st.rerun()

    if config.experiment:
        st.caption(f"实验组：{config.label} · 独立长期记忆；门控{'开启' if config.gate_enabled else '关闭'}。不展示未测量的效果指标。")
    else:
        st.markdown(
            '<div class="cond-note" style="margin-top:18px">'
            '课程版记忆门控已接入：仅已生效用户事实参与长期召回。<br>'
            '旧版未审核记忆显示为待确认，不自动生效。</div>',
            unsafe_allow_html=True,
        )

if not api_key:
    st.warning(
        "没有找到 DeepSeek API key。请在 `.streamlit/secrets.toml` 或环境变量里配置。",
        icon="⚠️",
    )

# ---------------------------------------------------------------------------
# 主区域
# ---------------------------------------------------------------------------

head_left, head_right = st.columns([6, 1])

with head_left:
    st.markdown(
        textwrap.dedent(
            f"""
            <div class="char-header">
              <h1 class="char-name">{card["name"]}</h1>
              <div class="cond-pill">在线</div>
              <div style="font-size:12px;color:var(--muted)">{MODEL} · 实时回复</div>
            </div>
            <div style="font-size:13px;color:var(--muted);margin-bottom:16px">
              和角色聊天；长期记忆面板可查看它记住了什么。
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

with chat_col:
    avatar = card["name"][0] if card["name"] else "角"
    parts = ['<div class="chat-wrap">']
    for message in st.session_state.chat:
        if message["role"] == "user":
            parts.append(user_html(message["content"]))
        else:
            parts.append(
                assistant_html(
                    message["content"],
                    avatar,
                    card["name"],
                    error=bool(message.get("error")),
                )
            )
    parts.append("</div>")

    with st.container(height=560, key="chat_scroll", border=False):
        st.markdown("".join(parts), unsafe_allow_html=True)
        # Keep streaming output in the same bounded transcript, never beside it.
        stream_slot = st.container()

    st.session_state.setdefault("scroll_session", os.urandom(8).hex())
    scroll_key = "chat-scroll:" + st.session_state.scroll_session + ":" + hashlib.sha256(character.encode()).hexdigest()[:16]
    event = sum(m["role"] == "user" for m in st.session_state.chat)
    components.html(
        """<script>
        const doc = window.parent.document;
        const key = KEY, event = EVENT;
        let state;
        try { state = JSON.parse(sessionStorage.getItem(key) || 'null'); } catch (_) {}
        state = state || {event: null, top: 0, bottom: true};
        const fresh = state.event !== event;
        if (fresh) state.bottom = true;
        state.event = event;
        let box = null, ticks = 0, lastHeight = -1, setting = false;
        const save = () => { try { sessionStorage.setItem(key, JSON.stringify(state)); } catch (_) {} };
        const onScroll = () => {
          if (!box || setting) return;
          state.top = box.scrollTop;
          state.bottom = box.scrollHeight - box.clientHeight - box.scrollTop < 48;
          save();
        };
        const timer = setInterval(() => {
          // A named root is the only discovery boundary. Never climb to page ancestors.
          const root = doc.querySelector('.st-key-chat_scroll');
          const next = root && (/auto|scroll/.test(getComputedStyle(root).overflowY) ? root :
            root.querySelector('[data-testid="stVerticalBlock"][style*="overflow"]'));
          if (next && next !== box) {
            if (box) box.removeEventListener('scroll', onScroll);
            box = next; lastHeight = -1;
            setting = true;
            box.scrollTop = fresh || state.bottom ? box.scrollHeight : state.top;
            setting = false;
            box.addEventListener('scroll', onScroll, {passive: true});
          }
          if (box && box.scrollHeight !== lastHeight) {
            setting = true;
            box.scrollTop = state.bottom ? box.scrollHeight : state.top;
            setting = false;
            lastHeight = box.scrollHeight;
            state.top = box.scrollTop;
            save();
          }
          if (++ticks >= 600) clearInterval(timer);
        }, 200);
        window.addEventListener('pagehide', () => { clearInterval(timer); if (box) box.removeEventListener('scroll', onScroll); }, {once:true});
        </script>""".replace("KEY", json.dumps(scroll_key)).replace("EVENT", str(event)),
        height=0,
    )

    if st.session_state.get("pending"):
        with stream_slot:
            stream_reply(card, character, api_key, config=config)

    with st.form("composer", clear_on_submit=True, border=False):
        input_col, send_col = st.columns([6, 1])
        prompt = input_col.text_input(
            "消息",
            placeholder=f"和{card['name']}说点什么……",
            label_visibility="collapsed",
            disabled=not api_key,
        )
        submitted = send_col.form_submit_button(
            "发送", use_container_width=True, disabled=not api_key
        )

    if submitted and prompt.strip():
        st.session_state.chat.append({"role": "user", "content": prompt.strip()})
        st.session_state.pending = True
        st.rerun()


# ---------------------------------------------------------------------------
# 记忆面板（来源、门控状态及待审候选处理）
# ---------------------------------------------------------------------------

if st.session_state.show_memory and mem_col is not None:
    with mem_col:
        st.markdown(f'<h2 class="section-title">长期记忆{ " · " + html_lib.escape(config.label) if config.experiment else ""}</h2>', unsafe_allow_html=True)
        if config.experiment:
            st.caption(f"实验记忆组：{config.label}（{config.code}）；读取独立实验账本，不是正式记忆。")
            st.caption("实验组只读，避免人工审核影响对照；可清空本组重新演示")
        panel_description = (
            f"门控{'开启' if config.gate_enabled else '关闭'} · 来源证据{'开启' if config.provenance_enabled else '关闭'}"
            if config.experiment else "门控写入 · 仅生效记忆召回 · 状态与来源可查"
        )
        st.markdown(f'<div class="section-sub">{panel_description}</div>', unsafe_allow_html=True)
        if config.experiment and not config.provenance_enabled and not memories:
            st.caption("来源证据记录/展示已关闭，门控仍按配置执行")

        with st.container(height=560, key="memory_scroll", border=False):
            memories = memory_store.load_memories(book)
            if not memories:
                st.markdown(
                    '<div class="empty">还没有记忆。聊天后，符合规则的信息会出现在这里。</div>',
                    unsafe_allow_html=True,
                )
            else:
                if config.experiment:
                    memory_view.render_panel(memories, character=None, show_provenance=config.provenance_enabled)
                else:
                    memory_view.render_panel(memories, character=character)

