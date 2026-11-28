"""记忆写入门控（独立版）。

这个文件不依赖任何第三方库，也不依赖项目里其他文件。
它只做一件事：

    给它一句话 + 本子上已经记着的东西
    → 它告诉你这句话该怎么处理，以及为什么

它不存东西、不聊天、不联网。所以可以单独跑、单独改、单独测。

跑法：
    python gate.py

它会模拟一段对话，把每一句的判断过程打出来。

────────────────────────────────────────────────────────────
六个抽屉（路由）
────────────────────────────────────────────────────────────
  write    写入      全过了，正常记，下次聊天会用到
  merge    合并      跟本子上某条重复，更新那条，不新增
  review   待确认    是 AI 自己猜的，记下来但标"待定"，等人点头
  conflict 冲突      跟本子上某条相反，原样记下并标"矛盾"，等人处理
  discard  丢弃      一时情绪/假设，不值得长期记
  reject   拒绝      废话，没有信息量

只有 write / merge 的结果会进下一次对话的上下文。
review / conflict 存在但不生效，等人在面板上确认或删掉。
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from difflib import SequenceMatcher

# ===========================================================================
# 一、量表：把"谁说的""哪种话"变成分数
# ===========================================================================

# 谁说的（权威性）
# 关键约定：模型自己猜的（0.4）不能自动写，必须进 review
AUTHORITY = {
    "user_stated":    (1.0, "用户亲口说的"),
    "user_confirmed": (1.0, "用户确认过的"),
    "system_summary": (0.7, "系统总结的"),
    "model_inferred": (0.4, "AI 自己猜的"),
}

# 哪种话（内容类型）
# 关键约定：tentative（0.1）必然低于门框，情绪不记
CONTENT_TYPE = {
    "stable":     (1.0, "长期身份/设定"),
    "preference": (0.9, "偏好"),
    "event":      (0.6, "一次性的事"),
    "tentative":  (0.1, "一时情绪/假设"),
}

# ===========================================================================
# 二、门槛
# ===========================================================================
# 前三个是"能不能进"，后两个是"怎么进"。
#
# 离散的门槛（TYPE_MIN / AUTHORITY_MIN）画在两个相邻档位之间，
# 留出边距，不是拍脑袋：
#   TYPE_MIN = 0.5      卡在 tentative(0.1) 和 event(0.6) 之间
#   AUTHORITY_MIN = 0.6 卡在 model_inferred(0.4) 和 system_summary(0.7) 之间
#
# 连续的门槛（MERGE_SIM / CONFLICT_SIM）跟相似度算法绑定，
# 换了算法必须重新标定。现在用的是 difflib 字符相似度。

EVIDENCE_MIN  = 0.6    # 证据不足 → 拒绝
TYPE_MIN      = 0.5    # 类型太弱 → 丢弃
AUTHORITY_MIN = 0.6    # 权威不够 → 待确认
MERGE_SIM     = 0.85   # 跟旧记忆"像"到这个程度 → 合并
CONFLICT_SIM  = 0.6    # 话题相关到这个程度，才去判有没有矛盾

# 约束：CONFLICT_SIM 必须明显小于 MERGE_SIM
# 否则"同话题但不同结论"会掉进缝里，两条打架的记忆都进库
assert CONFLICT_SIM < MERGE_SIM, "冲突门槛必须低于合并门槛"

# ===========================================================================
# 三、线索词表（判断类型用）
# ===========================================================================

# 临时/假设：命中即判 tentative，优先级最高
# 防止"如果我是猫"被当成设定记下来
_TENTATIVE_CUES = (
    "如果", "假如", "假设", "要是", "万一", "开玩笑", "逗你", "逗你的",
    "假装", "想象", "梦到", "可能", "也许", "好像", "大概",
    # 情绪词：今天/明天这类时间词不算，情绪本身才算
    "好累", "累了", "好烦", "烦死", "好困", "开心", "难过", "生气",
    "无聊", "郁闷", "害怕", "紧张", "兴奋", "emo",
)

# 长期身份：名字、住址、职业这类不会天天变的东西
_STABLE_CUES = (
    "我叫", "我的名字", "我是", "我住", "我来自", "我今年", "我生日",
    "我在", "我的工作", "我养", "我是学", "我读", "我学的是",
)

# 偏好：喜欢讨厌这类，比较稳定
_PREFERENCE_CUES = (
    "我喜欢", "我不喜欢", "我讨厌", "我爱", "我最喜欢", "我受不了",
    "我偏好", "我习惯", "我对", "我更喜欢", "我不太喜欢",
)

# 一次性的事：带时间点、具体动作
_EVENT_CUES = (
    "昨天", "今天", "明天", "前天", "后天", "上周", "下周", "刚才",
    "去了", "吃了", "见了", "收到", "买了", "做了", "搬到", "考了",
)

# 纯语气词：没有信息量
_FILLER_WORDS = {
    "嗯", "嗯嗯", "啊", "哦", "噢", "哈", "呵", "呃", "唉", "额",
    "好的", "好", "行", "是", "对", "是的", "对啊", "没错",
    "哈哈哈", "呵呵", "收到", "知道了", "再见", "拜拜", "早", "晚安",
}

# 否定/负向标记：用来判矛盾
_NEG_MARKERS = ("不", "没", "别", "讨厌", "反感", "恨", "拒绝", "从不", "绝不")

# 这些词里"恰好含"否定字，但意思不是否定，判极性前先去掉
# 典型："特别喜欢" 里的"别"、"不错" 里的"不"
_FALSE_NEG_WORDS = (
    "特别", "别的", "告别", "分别", "类别", "性别", "识别", "级别",
    "差不多", "不错", "不但", "不得不", "不禁", "了不起",
)

# 疑问/无信息量的句式：问句不是陈述，不该进记忆
_QUESTION_MARKERS = ("吗", "呢", "？", "?", "什么", "怎么", "为什么",
                     "为什么", "哪", "多少", "谁", "几")

# 拆句用
_SPLIT_PATTERN = re.compile(r"[。！？!?；;\n]+|，|,")

# 开头的连接词，拆出来后剥掉
_LEADING_CONNECTIVES = ("对了", "然后", "而且", "不过", "所以", "那个", "就是", "另外")


# ===========================================================================
# 四、数据结构
# ===========================================================================

@dataclass
class Decision:
    """一条候选的判决结果。

    这是门控唯一的输出。后面接进程序时，主程序只看 route 和 status，
    想知道"为什么"就看 reason。
    """

    text: str                          # 候选原文
    route: str                         # write / merge / review / conflict / discard / reject
    status: str                        # active / pending / conflict / discarded / rejected
    reason: str                        # 大白话解释，审计用

    # 分数（面板上要显示的就是这些）
    authority_key: str = "user_stated"
    authority_score: float = 1.0
    ctype: str = "event"
    type_score: float = 0.6
    evidence: float = 0.0
    structure: float = 0.0
    grounding: float = 0.0
    similarity: float = 0.0            # 跟本子上最像的那条有多像
    novelty: float = 1.0               # = 1 - similarity

    # 合并/冲突时指向本子上那条
    target_id: str | None = None
    target_text: str | None = None

    @property
    def injected(self) -> bool:
        """这条下次聊天会不会被念出来。"""
        return self.status == "active"


# ===========================================================================
# 五、打分
# ===========================================================================

def _clean(text: str) -> str:
    """去掉首尾空白和标点，用于判断。"""
    return re.sub(r"[\s。！？!?；;，,、\.]+", "", text or "")


def _is_filler(text: str) -> bool:
    """是不是纯语气词。"""
    core = _clean(text)
    if not core:
        return True
    if core in _FILLER_WORDS:
        return True
    # 只有"嗯啊哈哦"这类字，且很短
    if len(core) <= 3 and all(ch in "嗯啊哦噢哈呵呃唉额咦嘿" for ch in core):
        return True
    return False


def _is_question(text: str) -> bool:
    return any(m in text for m in _QUESTION_MARKERS)


def structure_score(text: str) -> float:
    """结构分：这句话本身有没有信息量。

    这里是最粗的规则，后面做实验时可以整体换掉，
    只要保持输出 0~1 就行。
    """
    if _is_filler(text):
        return 0.0

    # 问句不是陈述，"你刚才说什么"不该被记住
    if _is_question(text):
        return 0.15

    core = _clean(text)
    n = len(core)

    if n < 3:
        return 0.10

    score = 0.40
    if n >= 5:
        score += 0.15
    if n >= 10:
        score += 0.15

    # 有第一人称或具体名字，说明是在陈述"谁"的事
    if any(p in text for p in ("我", "你", "他", "她", "用户")):
        score += 0.15

    # 有个像动词的词，说明有动作/状态，不是纯名词堆砌
    if any(v in text for v in ("是", "叫", "有", "在", "吃", "喜欢", "讨厌",
                               "住", "做", "去", "来", "想", "要", "觉得")):
        score += 0.15

    return min(score, 1.0)


def grounding_score(text: str) -> float:
    """支撑分：这句话有没有上下文撑着。

    独立跑的时候拿不到完整对话历史，所以用近似：
    说自己的事（有"我"）天然算有支撑；
    一上来就是"这个/那个"这种没交代清楚的指代，扣分。
    """
    score = 0.65

    if "我" in text:
        score += 0.15          # 在说自己的事，有支撑

    if re.match(r"^(这|那|它|他|她)(个|是|们)?", _clean(text)):
        score -= 0.20          # 指代没交代清楚

    return max(0.0, min(score, 1.0))


def evidence_score(text: str) -> tuple[float, float, float]:
    """证据分 = 一半结构 + 一半支撑。返回 (总分, 结构分, 支撑分)。

    EVIDENCE_MIN = 0.6 的算术含义：
    两项平均要 0.6，也就是"一项较强、另一项不拖后腿"。
    """
    st = structure_score(text)
    gr = grounding_score(text)
    return 0.5 * st + 0.5 * gr, st, gr


def classify_type(text: str) -> tuple[str, float, str]:
    """内容类型。返回 (类型名, 分数, 中文说明)。

    优先级：临时/假设 > 长期身份 > 偏好 > 一次性的事 > 兜底
    """
    # 0. 纯语气词：连"事"都不是，直接算最弱的一档
    if _is_filler(text):
        return "tentative", *CONTENT_TYPE["tentative"]

    # 1. 临时/假设优先，防止"如果我是猫"被当设定
    if any(c in text for c in _TENTATIVE_CUES):
        return "tentative", *CONTENT_TYPE["tentative"]

    # 2. 长期身份
    if any(c in text for c in _STABLE_CUES):
        return "stable", *CONTENT_TYPE["stable"]

    # 3. 偏好
    if any(c in text for c in _PREFERENCE_CUES):
        return "preference", *CONTENT_TYPE["preference"]

    # 4. 一次性的事
    if any(c in text for c in _EVENT_CUES):
        return "event", *CONTENT_TYPE["event"]

    # 5. 兜底：当成一次性的事（宁多勿漏，漏了信息就永久丢了）
    return "event", *CONTENT_TYPE["event"]


def similarity(a: str, b: str) -> float:
    """两句话有多像，0~1。

    用的是 difflib 字符相似度：够用、够快、不联网、可复现。
    ⚠️ MERGE_SIM / CONFLICT_SIM 这两个数是跟这个算法绑定的，
       换成 embedding 之后必须重新标定，不能直接沿用 0.85 / 0.6。
    """
    if not a or not b:
        return 0.0
    return SequenceMatcher(None, _clean(a), _clean(b)).ratio()


def _polarity(text: str) -> int:
    """情感极性：0 = 没说否定，1 = 带了否定。

    只用来粗判"反没反"，不做情感分析。
    先剥掉"特别/不错"这类假否定，否则"特别喜欢"会被当成"不喜欢"。
    """
    body = text or ""
    for word in _FALSE_NEG_WORDS:
        body = body.replace(word, "")
    return 1 if any(m in body for m in _NEG_MARKERS) else 0


def is_contradiction(new: str, old: str) -> bool:
    """两句是不是在说同一件事但结论相反。

    条件：话题够相关（相似度 >= CONFLICT_SIM，由调用方保证）
          + 极性相反
    """
    return _polarity(new) != _polarity(old)


# ===========================================================================
# 六、抽取候选
# ===========================================================================

def extract_candidates(user_message: str) -> list[str]:
    """把一句话拆成若干条候选。

    第一版故意做得很笨：按标点切开，剥掉开头连接词。
    宁可多抽一条后面被拒，也不要漏抽——拒了只是没记住，
    漏了是信息永久丢掉，用户下次还得再说一遍。
    """
    parts = _SPLIT_PATTERN.split(user_message or "")
    out: list[str] = []

    for part in parts:
        text = (part or "").strip()
        if not text:
            continue

        # 剥掉开头的连接词："对了我不喜欢吃香菜" → "我不喜欢吃香菜"
        for lead in _LEADING_CONNECTIVES:
            if text.startswith(lead) and len(text) > len(lead) + 1:
                text = text[len(lead):].strip()
                break

        if text:
            out.append(text)

    return out


# ===========================================================================
# 七、门卫本人：五个问题 + 六条路由
# ===========================================================================

def gate_one(
    text: str,
    memories: list[dict],
    authority: str = "user_stated",
) -> Decision:
    """对一条候选做完整判断。

    memories 是本子上已有的记录，每条至少要有个 "text" 字段，
    有 "id" 更好（合并/冲突时要指回是哪一条）。
    """

    a_score, a_label = AUTHORITY[authority]
    ctype, t_score, t_label = classify_type(text)
    ev, st, gr = evidence_score(text)

    # ---- 关系分：跟本子上最像的那条比 ----
    best_sim = 0.0
    best_mem: dict | None = None
    for mem in memories:
        s = similarity(text, mem.get("text", ""))
        if s > best_sim:
            best_sim, best_mem = s, mem

    novelty = 1.0 - best_sim
    target_id = best_mem.get("id") if best_mem else None
    target_text = best_mem.get("text") if best_mem else None

    def base(route: str, status: str, reason: str) -> Decision:
        return Decision(
            text=text,
            route=route,
            status=status,
            reason=reason,
            authority_key=authority,
            authority_score=a_score,
            ctype=ctype,
            type_score=t_score,
            evidence=ev,
            structure=st,
            grounding=gr,
            similarity=best_sim,
            novelty=novelty,
            target_id=target_id,
            target_text=target_text,
        )

    # ---- 问题一：这话有料吗？（硬门槛，最先问，最便宜）----
    if ev < EVIDENCE_MIN:
        return base(
            "reject", "rejected",
            f"没什么信息量（证据 {ev:.2f} < {EVIDENCE_MIN}），不值得记",
        )

    # ---- 问题二：这是哪种话？（硬门槛）----
    if t_score < TYPE_MIN:
        return base(
            "discard", "discarded",
            f"属于「{t_label}」（{t_score:.2f} < {TYPE_MIN}），过一阵就没意义了，不长期记",
        )

    # ---- 问题三：跟以前说的反了吗？----
    # 必须在查重之前判，否则新旧冲突会被"合并"悄悄吃掉
    if best_sim >= CONFLICT_SIM and best_mem is not None and is_contradiction(text, target_text or ""):
        return base(
            "conflict", "conflict",
            f"跟本子上「{target_text}」说法相反（相似度 {best_sim:.2f}），"
            f"不覆盖也不新增，先标成矛盾等人处理",
        )

    # ---- 问题四：以前记过吗？----
    if best_sim >= MERGE_SIM:
        return base(
            "merge", "active",
            f"跟本子上「{target_text}」几乎一样（相似度 {best_sim:.2f}），"
            f"不重复记，更新那一条",
        )

    # ---- 问题五：这话靠谱吗？（只决定状态，不决定记不记）----
    if a_score < AUTHORITY_MIN:
        return base(
            "review", "pending",
            f"来源是「{a_label}」（{a_score:.2f} < {AUTHORITY_MIN}），"
            f"不是他亲口说的，记下来但先不生效，等人确认",
        )

    # ---- 全过 ----
    return base(
        "write", "active",
        f"「{t_label}」，来源「{a_label}」，证据 {ev:.2f}，正常记",
    )


def gate(
    user_message: str,
    memories: list[dict],
    authority: str = "user_stated",
) -> list[Decision]:
    """门卫的入口。一句话进，一组判决出。

    接进主程序时，调的就是这个函数：
        decisions = gate(用户说了什么, 本子上已有的记录)
        for d in decisions: 按 d.route 处理
    """
    return [gate_one(c, memories, authority) for c in extract_candidates(user_message)]


# ===========================================================================
# 八、演示：跑一段对话，看它怎么判断
# ===========================================================================

_ROUTE_STYLE = {
    "write":    ("✅ 写入  ", "active"),
    "merge":    ("🔄 合并  ", "active"),
    "review":   ("❓ 待确认", "pending"),
    "conflict": ("⚠️  冲突  ", "conflict"),
    "discard":  ("🗑️  丢弃  ", "discarded"),
    "reject":   ("⛔ 拒绝  ", "rejected"),
}


def _width(text: str) -> int:
    """算显示宽度：中文/全角算 2，其余算 1。用来对齐表格。"""
    return sum(2 if unicodedata.east_asian_width(ch) in ("W", "F") else 1 for ch in text)


def _pad(text: str, width: int) -> str:
    """按显示宽度左对齐补空格。"""
    return text + " " * max(0, width - _width(text))


def _print_decision(d: Decision, idx: int, total: int) -> None:
    branch = "└─" if idx == total - 1 else "├─"
    pad = "   " if idx == total - 1 else "│  "

    print(f' {branch} ▸ "{d.text}"')

    ok_ev = "✓" if d.evidence >= EVIDENCE_MIN else "✗"
    ok_ty = "✓" if d.type_score >= TYPE_MIN else "✗"
    ok_au = "✓" if d.authority_score >= AUTHORITY_MIN else "✗"

    print(
        f" {pad} 证据 {d.evidence:.2f} {ok_ev}"
        f"（结构 {d.structure:.2f} + 支撑 {d.grounding:.2f}）"
        f"   类型 {CONTENT_TYPE[d.ctype][1]}({d.type_score:.2f}) {ok_ty}"
    )
    sim_txt = "无" if d.similarity == 0 else f"{d.similarity:.2f}（跟「{d.target_text}」）"
    print(
        f" {pad} 权威 {AUTHORITY[d.authority_key][1]}({d.authority_score:.2f}) {ok_au}"
        f"   跟本子最像：{sim_txt}"
    )

    label, _ = _ROUTE_STYLE[d.route]
    print(f" {pad} {label} → {d.reason}")
    print()


def demo() -> None:
    print("=" * 68)
    print(" 记忆门控演示：门卫怎么判断一句话")
    print("=" * 68)
    print()
    print(" 六个抽屉：✅写入  🔄合并  ❓待确认  ⚠️冲突  🗑️丢弃  ⛔拒绝")
    print(" 只有 ✅写入 和 🔄合并 的结果，下次聊天会被念出来。")
    print()

    # 本子（模拟长期记忆库）
    book: list[dict] = []
    turn = 0

    # (用户说的话, 来源)  —— 来源默认是用户亲口说的
    script = [
        ("我叫刘冠宏，今天好累啊，对了我不喜欢吃香菜。", "user_stated"),
        ("嗯", "user_stated"),
        ("我叫刘冠宏。", "user_stated"),
        ("我特别喜欢香菜。", "user_stated"),
        ("刘冠宏应该是个研究生", "model_inferred"),   # 模拟 AI 自己脑补的
    ]

    for message, authority in script:
        turn += 1
        tag = "" if authority == "user_stated" else f"  [来源：{AUTHORITY[authority][1]}]"
        print("─" * 68)
        print(f" 第 {turn} 轮  用户：{message}{tag}")

        decisions = gate(message, book, authority)
        print(f" 拆出 {len(decisions)} 条候选")
        print()

        for i, d in enumerate(decisions):
            _print_decision(d, i, len(decisions))

            # 按路由落到本子上（这一步将来在 store 里做，这里就地模拟）
            if d.route == "write":
                book.append({
                    "id": f"m_{len(book)+1:03d}",
                    "text": d.text,
                    "status": "active",
                    "authority": d.authority_key,
                    "turn": turn,
                })
            elif d.route == "merge":
                for mem in book:
                    if mem["id"] == d.target_id:
                        mem["text"] = d.text
                        mem["turn"] = turn
                        break
            elif d.route in ("review", "conflict"):
                book.append({
                    "id": f"m_{len(book)+1:03d}",
                    "text": d.text,
                    "status": d.status,
                    "authority": d.authority_key,
                    "turn": turn,
                })

    # ---- 收尾：本子上现在有什么 ----
    print("=" * 68)
    print(" 本子上现在有 " + str(len(book)) + " 条")
    print("=" * 68)
    print()
    print(f" {_pad('ID', 8)}{_pad('状态', 8)}{_pad('来源', 16)}内容")
    print(" " + "-" * 64)

    status_zh = {
        "active": "正常",
        "pending": "待确认",
        "conflict": "有矛盾",
    }
    text_width = max((_width(m["text"]) for m in book), default=4) + 3
    for mem in book:
        mark = "→ 会念" if mem["status"] == "active" else "  不念"
        print(
            f" {_pad(mem['id'], 8)}"
            f"{_pad(status_zh.get(mem['status'], mem['status']), 8)}"
            f"{_pad(AUTHORITY[mem['authority']][1], 16)}"
            f"{_pad(mem['text'], text_width)}{mark}"
        )

    active = [m for m in book if m["status"] == "active"]
    pending = [m for m in book if m["status"] != "active"]
    print()
    print(f" 下次聊天会用到：{len(active)} 条")
    print(f" 存着但等人处理：{len(pending)} 条")
    print()
    print(" 这就是「可审计」：不是所有东西都自动生效，")
    print(" 有些必须有人点头，而且你看得到它为什么没生效。")
    print()


if __name__ == "__main__":
    demo()
