"""记忆门控 course_v1（课程演示版，由存储层接入聊天主程序）。

以独立 v3 为基础的小范围纯规则收缩版；不依赖项目语义模块或第三方库。
保留来源门控、基本 name/age/home 改口、同句去重、有限主体隔离、
显式假设作用域与复合记录保全。Decision 的兼容审计字段可为空。
不保证复杂句、隐式指代、跨记录同步、任意领域或教育阶段推理正确；
字符相似度及手工规则不是完整语义理解，也未声称课程整体验收通过。
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from uuid import uuid4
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
# 关键约定：tentative（0.1）必然低于门槛，情绪不记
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

# 比较两个"对象"时，像到这个程度才算同一件事
OBJECT_SIM = 0.5

# AI 推断的内容，至少要跟用户说过的话像到这个程度，才算"有依据"；
# 达不到就当它瞎猜，直接丢。这是"差距过大直接丢弃"的那道线。
GROUND_MIN = 0.5

# 被冻结的状态：这两类记忆等着人处理，不许被 merge 悄悄变成 active
FROZEN_STATUS = ("pending", "conflict")

# 只有这两类来源能替用户"确认"一条待确认记忆。
# 系统总结、AI 推断都不行——它们不能给用户背书。
USER_SOURCES = ("user_stated", "user_confirmed")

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
    "我的工作", "我养", "我是学", "我读", "我学的是",
)

# 偏好：喜欢讨厌这类，比较稳定
_PREFERENCE_CUES = (
    "我喜欢", "我不喜欢", "我讨厌", "我爱", "我最喜欢", "我受不了",
    "我偏好", "我习惯", "我更喜欢", "我不太喜欢",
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

# 否定/负向标记：用来判极性（数个数，取奇偶）
_NEG_MARKERS = ("不", "没", "别", "讨厌", "反感", "恨", "拒绝", "从不", "绝不")

# 这些词里"恰好含"否定字，但意思不是否定，判极性前先去掉
# 典型："特别喜欢" 里的"别"、"不错" 里的"不"
_FALSE_NEG_WORDS = (
    "特别", "别的", "告别", "分别", "类别", "性别", "识别", "级别",
    "差不多", "不错", "不但", "不得不", "不禁", "了不起",
)

# 疑问句判定
# v3 修正：v2 的规则两头都会错——
#   误杀 "我知道你在想什么" / "我还没吃饭呢" / "哪怕下雨我也要去" / "我知道怎么办"
#   漏判 "你昨天去哪了" / "你吃饭了吗现在" / "我住在哪"
_Q_TAIL_PARTICLE = ("吗", "嘛")                    # 句尾语气词
# 注意：不能把"么"放进来，否则"什么"结尾的陈述句会被当成疑问
_Q_TAIL_WORD = ("什么", "啥", "谁", "哪儿", "哪里", "多少",
                "怎么样", "怎么办", "如何", "哪")      # 句尾疑问词
# 句首疑问词。v3：不用单字"哪"，否则"哪怕…"被误杀
_Q_HEAD = ("什么", "怎么", "为什么", "为啥", "哪儿", "哪里", "哪个",
           "哪些", "哪天", "哪年", "谁", "多少", "几时", "何时")
_Q_A_NOT_A = ("是不是", "有没有", "要不要", "会不会", "能不能",
              "可不可以", "对不对", "好不好", "行不行")  # 正反问
_Q_CONTAINS = ("几点", "几号", "几月", "哪年", "哪天", "去哪", "多久",
               "多远", "多大", "多少钱", "来着")       # 出现在句中也是问句
# 这些词后面的疑问词是"嵌在陈述里的从句"，整句不是问句
# "我知道你在想什么" 不是问句
_Q_EMBEDDED_HEADS = ("我知道", "我觉得", "我发现", "我猜", "我明白",
                     "我知道你", "我记得", "我了解")

# 槽位取值尾部要剥掉的语气词："刘冠宏啊" → "刘冠宏"
_SLOT_TRAILING = "啊呀吧呢哦嘛啦哈嘞"
# 槽位取值不是"实体"的信号：命中说明这个正则抓错了
_SLOT_BAD_PREFIX = ("他", "她", "你", "我", "它", "这", "那", "谁", "哪")
_SLOT_BAD_CONTAINS = ("过来", "出去", "进来", "一下", "起来", "出来")

# 拆句用
# 强断句：这些标点切开一定是两件事
_STRONG_SPLIT = re.compile(r"[。！？!?；;\n]+")

# 弱断句（逗号）只在后半句自带主语时才切。
# 原因：槽位正则以"我叫X""我今年X岁"为锚点，一旦把"我"切掉，
# 碎片就永远认不出来，改口/改名全部漏判。
_SUBJECTS = ("我", "你", "他", "她", "它", "咱", "俺", "用户",
             "我们", "你们", "他们", "咱们")

# 开头的连接词，拆出来后剥掉
_LEADING_CONNECTIVES = ("对了", "然后", "而且", "不过", "所以", "那个", "就是", "另外")

# 槽位：同一槽位出现不同取值 → 直接判矛盾
# v3：年龄同时认阿拉伯数字和中文数字
# 分句开头：句首，或紧跟在逗号/顿号/句号之后
_CLAUSE = r"(?:^|[\s，,。；;、])"

_SLOT_PATTERNS = (
    # 名字：允许"…，叫刘冠宇"这种分句开头不带"我"的说法
    ("名字", re.compile(
        _CLAUSE + r"(?:我)?(?:的名字是|名字叫|名叫|叫)([^，。！？\s]{1,10})")),
    ("住址", re.compile(
        _CLAUSE + r"(?:我)?(?:现在|目前|一直|还|也|就|先)?"
        r"(?:家住在|住在|家住|家在|住)([^，。！？\s]{1,12})")),
    # 年龄：除了"25 岁"，也认"我 26 了"这种口头更正
    ("年龄", re.compile(
        _CLAUSE + r"(?:我(?:今年|现在)?|今年|现在)\s*"
        r"(\d{1,3}|[一二三四五六七八九十]{1,3})\s*(?:岁|了|$)")),
    # "年龄大约在二十五岁左右" 这种转述也要认，否则 AI 估的年龄对不上
    ("年龄", re.compile(
        r"(?:年龄|岁数)[^，。！？0-9一二三四五六七八九十]{0,8}"
        r"(\d{1,3}|[一二三四五六七八九十]{1,3})\s*岁")),
    ("工作", re.compile(
        _CLAUSE + r"(?:我)?(?:现在|目前|后来|最近|已经)?在"
        r"([^，。！？\s]{1,12}?)(?:上班|工作|做)")),
    ("学校", re.compile(
        _CLAUSE + r"(?:我)?在([^，。！？\s]{1,12}?)(?:上学|读书|念书)")),

)

# 强谓词：两句话共享这些词，就认为在说同一件事，
# 此时只看否定极性，不看字面相似度。
# "用户家里没有养宠物" vs "我养了一只猫" 相似度只有 0.13，
# 但它们显然在说同一件事，而且是相反的结论。
_STRONG_PREDICATES = ("养", "住", "结婚", "上班", "工作")

# 更正类元话语。它们是"对上一句的修正说明"，本身不是事实，
# 写进记忆会在库里留下"我刚才说错了"这种垃圾。
_META_CORRECTION = (
    "我刚才说错了", "我说错了", "刚才说错了", "我记错了",
    "更正一下", "纠正一下", "说错了",
)

# 中文数字 → 数字（0~99 够用）
_CN_DIGIT = {"一": 1, "二": 2, "三": 3, "四": 4, "五": 5,
             "六": 6, "七": 7, "八": 8, "九": 9}

# 偏好句：抽出"喜欢/讨厌"的对象，对象不同就不算矛盾
_PREF_PATTERN = re.compile(
    r"我(?:很|最|特别|非常|超|挺|有点|不太|不|也|还|真的|确实)*\s*"
    r"(喜欢|讨厌|爱|恨)(.+)"
)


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
    target_status: str | None = None

    # 合并时目标条目应该变成什么状态。
    # 调用方必须按这个字段更新本子，不能只改 text 不管 status——
    # 否则会出现"Decision 说 active、本子里还是 pending"的两套状态。
    status_after: str | None = None

    # 合并时要不要把候选原文写进目标。
    # 大部分合并要写（"我叫刘冠宏啊"→"我叫刘冠宏"），
    # 但"转正"不要写，否则候选里的"嗯""啊"会污染记忆。
    replace_text: bool = True

    # 用户改口时，被替换掉的旧说法。调用方可以拿它写变更历史。
    superseded_text: str | None = None
    storage_text: str | None = None
    authority_after: str | None = None
    support_rules: tuple[str, ...] = ()
    support_source_ids: tuple[str, ...] = ()
    unsupported_additions: tuple[str, ...] = ()

    @property
    def injected(self) -> bool:
        """这条下次聊天会不会被念出来。"""
        return self.status == "active"


# ===========================================================================
# 五、打分
# ===========================================================================

def resolve_merge_target(book: list[dict], decision: Decision) -> dict | None:
    """ID优先；无ID/本批临时ID仅在旧文本唯一命中时兜底，不选第一条。"""
    if decision.target_id is not None:
        matches = [mem for mem in book if mem.get("id") == decision.target_id]
        if matches:
            return matches[0] if len(matches) == 1 else None
        if not str(decision.target_id).startswith("__tmp_"):
            return None
    if decision.target_text is None:
        return None
    matches = [mem for mem in book if mem.get("text") == decision.target_text]
    return matches[0] if len(matches) == 1 else None

def _would_drop_facts(new: str, old: str) -> bool:
    """保守防止部分重申覆盖复合记录；不推断未解析的剩余分句已获确认。"""
    new_slots, old_slots = _extract_slots(new), _extract_slots(old)
    if any(new_slots.get(key) != value for key, value in old_slots.items()):
        return True
    parts = lambda text: [p for p in re.split(r"[，,。；;]", text) if p.strip()]
    return len(parts(old)) > len(parts(new))

def _preserve_unrelated_active_facts(new: str, old: str) -> str:
    """仅合并已生效复合记录：替换相关分句，保留独立的其他事实。

    不将 pending 的未确认分句混入用户事实。未解析分句宁保留，避免
    静默丢失；这仍是标点/槽位启发式，不声称任意复句均可原子化。
    """
    clauses = [part.strip() for part in re.split(r"[，,。；;]", old) if part.strip()]
    if len(clauses) < 2:
        return new
    new_slots = _extract_slots(new)
    kept = []
    for clause in clauses:
        shared_slots = set(new_slots) & set(_extract_slots(clause))
        related = bool(shared_slots) or (
            _topic_related(new, clause, similarity(new, clause))
            and _semantic_contradiction(new, clause)
        )
        if not related and not _is_restatement(new, clause):
            kept.append(clause)
    return "，".join([*kept, new]) if kept else new

# 有限主体：仅区分明确亲属/朋友与本人，不泛化命名主体。
_RELATIVE = re.compile(r"^(?:我的?|我)?(妈妈|母亲|爸爸|父亲|哥哥|姐姐|弟弟|妹妹|朋友)(?:的)?")

def _subject(text: str) -> str:
    m = _RELATIVE.match((text or '').strip())
    if m:
        return m.group(1)
    return 'self' if re.match(r'^(?:我|用户)', (text or '').strip()) else 'unknown'

def _different_known_subjects(a: str, b: str) -> bool:
    x, y = _subject(a), _subject(b)
    return x != y and 'unknown' not in (x, y)

def _meta_instruction(text: str) -> bool:
    # 这些是存储/解释指令，不是对其中所提事实的再次断言。
    return bool(re.search(r'(?:不要|不能|别|并非|不是)(?:把|将|说|确认|表示)|(?:没有|并未|不曾)确认|不代表|不意味着', text))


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
    # 整句以笑为主："哈哈哈哈哈这也太好笑了吧"
    laugh = sum(1 for ch in core if ch in "哈呵嘿嘻嘎")
    if core and laugh / len(core) >= 0.4:
        return True
    return False


def is_question(text: str) -> bool:
    """是不是问句。

    判断依据（v3，五种结构特征，不用子串黑名单）：
      - 含"吗"（几乎只出现在问句里）
      - 句尾是疑问语气词 / 疑问词（…呢、…什么、…哪）
      - 句首是疑问词（什么…、怎么…、为什么…）
      - 含正反问（是不是/有没有/要不要…）
      - 含特定疑问短语（几点、来着、去哪…）

    v3 相比 v2 的修正：
      - "哪怕…"不再因为句首单字"哪"被误杀（改为多字形式才认）
      - "我知道你在想什么"这类"疑问词嵌在陈述里"不算问句
      - "我住在哪"这种句尾裸"哪"现在能认出来
      - "你吃饭了吗现在"这种"吗"不在句尾的也能认出来
    """
    core = _clean(text)
    if not core:
        return False

    # "吗"在中文里几乎只用于疑问，出现在哪都算
    if "吗" in core or "什么名字" in core:
        return True

    # 疑问词是嵌在陈述从句里的，整句不是问句
    # 例："我知道你在想什么"、"我知道怎么办"
    embedded = any(core.startswith(h) for h in _Q_EMBEDDED_HEADS)

    # 句尾疑问语气词 / 疑问词
    # 疑问词嵌在陈述从句里，整句不是问句
    # 例："我知道你在想什么"、"我知道怎么办"
    # 这个判断必须排在最前面，否则会被句尾的"什么""怎么办"抢先命中
    if embedded:
        return any(p in core for p in _Q_A_NOT_A)

    # 句尾疑问语气词。
    # "呢"例外：它也能当陈述句的收尾（"我还没吃饭呢"），
    # 只有很短的时候才当问句（"你呢"）
    if core.endswith(_Q_TAIL_PARTICLE):
        return True
    if core.endswith("呢"):
        return len(core) <= 4

    if core.endswith(_Q_TAIL_WORD):
        return True

    # 句首疑问词
    if core.startswith(_Q_HEAD):
        return True
    # 正反问
    if any(p in core for p in _Q_A_NOT_A):
        return True
    # 特定疑问短语
    if any(p in core for p in _Q_CONTAINS):
        return True

    return False


def is_non_memory_utterance(text: str) -> bool:
    """有限过滤明显问句、请求和纯寒暄；不做领域或复杂语法推理。"""
    core = _clean(text)
    if _is_filler(text) or is_question(text):
        return True
    # 第二人称主句中的疑问词；不扩大到「我知道什么」等陈述。
    if core.startswith(("你", "请问")) and any(
        word in core for word in (*_Q_HEAD, "什么", "如何", "啥")
    ):
        return True
    # 只看有限指令开头，不因陈述句含「不/没/别」而过滤。
    if core.startswith(("请", "帮我", "你给我", "给我", "告诉我", "别", "不要")):
        return True
    if re.match(r"^不(?:记得|知道|清楚)的?就直说", core):
        return True
    return bool(re.fullmatch(
        r"(?:(?:早上|上午|中午|下午|晚上)好|你好|嗨|我又来了)(?:[，,、\s]+(?!我|用户)[^，,。！？!?；;\s]{1,8})?",
        (text or "").strip().rstrip("。！？!?；;"),
    ))


def structure_score(text: str) -> float:
    """结构分：这句话本身有没有信息量。

    这里是最粗的规则，后面做实验时可以整体换掉，
    只要保持输出 0~1 就行。
    """
    if _is_filler(text):
        return 0.0

    # 问句不是陈述，"你刚才说什么"不该被记住
    if is_question(text):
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

    v2 把结果保留 6 位小数，避免 0.6000000000000001 这种卡线情况。
    """
    st = structure_score(text)
    gr = grounding_score(text)
    return round(0.5 * st + 0.5 * gr, 6), st, gr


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

    v2 改成数否定词个数取奇偶，这样双重否定能正确处理：
        "我不是不喜欢香菜" → 两个"不" → 偶数 → 极性 0（其实是肯定）
        "我不喜欢香菜"     → 一个"不"   → 奇数 → 极性 1

    先剥掉"特别/不错"这类假否定，否则"特别喜欢"会被当成"不喜欢"。
    """
    body = text or ""
    for word in _FALSE_NEG_WORDS:
        body = body.replace(word, "")

    count = 0
    # 长的先数，数完就从串里删掉，避免"从不"里的"不"被数两遍
    for marker in sorted(_NEG_MARKERS, key=len, reverse=True):
        count += body.count(marker)
        body = body.replace(marker, "")

    return count % 2


def _cn_to_int(token: str) -> str:
    """中文数字转成阿拉伯数字："二十五" → "25"，"三" → "3"。

    只处理 0~99，年龄够用。抽不出来就原样返回。
    """
    token = (token or "").strip()
    if not token:
        return token
    if token.isdigit():
        return token
    if token == "十":
        return "10"
    if "十" in token:
        head, _, tail = token.partition("十")
        tens = _CN_DIGIT.get(head, 1) if head else 1
        ones = _CN_DIGIT.get(tail, 0) if tail else 0
        return str(tens * 10 + ones)
    if len(token) == 1 and token in _CN_DIGIT:
        return str(_CN_DIGIT[token])
    return token


def _extract_slots(text: str) -> dict[str, str]:
    """抽出这句话里所有的"槽位-取值"。

    比如 "我住在杭州，我叫刘冠宏" → {"住址": "杭州", "名字": "刘冠宏"}

    v3：从"只返回第一个"改成"全部返回"，因为一句话可能同时交代
    名字和住址，只取第一个会漏掉另一个槽位的冲突。
    """
    found: dict[str, str] = {}
    body = _RELATIVE.sub("我", text or "", count=1)
    for slot, pattern in _SLOT_PATTERNS:
        m = pattern.search(body)
        if not m:
            continue
        raw = _clean(m.group(1) or "").rstrip(_SLOT_TRAILING)
        if not raw:
            continue
        # 正则抓错的情况："我叫他过来" 抽出 "他过来"
        if slot == "工作" and raw in {"家", "这", "那", "里", "这里", "那里"}:
            continue
        if raw.startswith(_SLOT_BAD_PREFIX):
            continue
        if any(bad in raw for bad in _SLOT_BAD_CONTAINS):
            continue
        if slot == "年龄":
            raw = _cn_to_int(raw)
        found.setdefault(slot, raw)
    return found


def _slot_conflict_value(a: str, b: str) -> bool:
    """两个槽位取值是不是真的冲突。

    v3 加容差：一方是另一方的前缀/超集时算不冲突。
        杭州     vs 杭州西湖区     → 不冲突（细化，不是换）
        字节     vs 字节跳动       → 不冲突
        刘冠宏   vs 刘冠宏同学     → 不冲突
        刘冠宏   vs 刘冠宇        → 冲突（真换了）
        杭州     vs 上海          → 冲突
    """
    if a == b:
        return False
    if a.startswith(b) or b.startswith(a):
        return False
    return True


def _slot_conflicts(new: str, old: str) -> bool:
    """只看槽位层：同一个槽位出现冲突取值。

    注意这一层**不需要相似度**。"我住在杭州" 和 "我住在乌鲁木齐"
    相似度只有 0.5，但它们是同一个槽位的冲突取值。
    """
    if _different_known_subjects(new, old):
        return False
    slots_new = _extract_slots(new)
    slots_old = _extract_slots(old)
    for slot, value_new in slots_new.items():
        value_old = slots_old.get(slot)
        if value_old and _slot_conflict_value(value_new, value_old):
            return True
    return False


def _extract_preference(text: str) -> tuple[str | None, str | None]:
    """抽"偏好对象"。比如"我特别喜欢香菜" → ("喜欢", "香菜")。"""
    m = _PREF_PATTERN.search(text or "")
    if not m:
        return None, None
    return m.group(1), _clean(m.group(2))


# 虚词字：含这些字的二元片段不算"共同话题"
_FUNC_CHARS = set("的了吗呢啊吧嗯哦我你他她它是在有和就都也还很太不没要会能可这那"
                  "个们与或而且所以因为但是如果然后时候现在一个什么怎么")

def _content_bigrams(text: str) -> set[str]:
    """抽"实词二元片段"。

    不装分词器，退一步用字对：中文里两个字的组合基本就是词
    （香菜、跑步、咪咪、咖啡、复旦）。含虚词的片段直接丢掉，
    避免"我在""的时"这种把两句硬凑成同一话题。
    """
    body = _clean(text)
    out: set[str] = set()
    for i in range(len(body) - 1):
        pair = body[i:i + 2]
        if any(ch in _FUNC_CHARS for ch in pair):
            continue
        out.add(pair)
    return out


def _is_restatement(cand: str, mem: str) -> bool:
    """这条候选是不是在把记忆里那句话又说了一遍（含补充解释）。

    "我叫刘冠宏" ⊂ "我叫刘冠宏，刘是文刀刘，冠是冠军的冠…"
    后半段只是补充说明，不是在改口，应该合并而不是新增。
    """
    a, b = (cand or "").strip(), (mem or "").strip()
    if len(_clean(b)) < 4:
        return False

    def _at_boundary(longer: str, shorter: str) -> bool:
        """shorter 出现在 longer 里之后，后面必须断开，而不是接着往下说。

        "我叫刘冠宏，刘是文刀刘…"  → 后面是逗号，是补充说明 → 重申
        "我叫刘冠宏啊"            → 后面是语气词 → 重申
        "我叫刘冠宏过来"          → 后面接"过来"，意思变了 → 不算重申
        """
        pos = longer.find(shorter)
        while pos != -1:
            rest = longer[pos + len(shorter):]
            if not rest:
                return True
            if rest[0] in "，,。！？!?；;、 	" or rest[0] in "啊呀吧呢嘛哦呀":
                return True
            pos = longer.find(shorter, pos + 1)
        return False

    if _at_boundary(a, b):
        return True
    return _at_boundary(b, a)


def _shared_topic(new: str, old: str) -> bool:
    """两句话是不是在聊同一个东西（共享实词片段）。"""
    a, b = _content_bigrams(new), _content_bigrams(old)
    return bool(a & b)


def _topic_related(new: str, old: str, sim: float) -> bool:
    """这两句是不是在聊同一件事（判断矛盾之前必须过这一关）。

    两条路：
      1. 字面够像（>= CONFLICT_SIM）
      2. 共享强谓词（养/住/结婚/上班/工作）

    第 2 条是 v5 修正的重点。原来只有第 1 条，
    于是"我在北京工作"和"用户常驻上海"（相似度 0.12）永远碰不上，
    矛盾检测形同虚设。
    """
    if sim >= CONFLICT_SIM:
        return True
    a, b = _clean(new), _clean(old)
    if any(p in a and p in b for p in _STRONG_PREDICATES):
        return True
    # 换了说法但聊的是同一个东西（香菜/跑步/咪咪…）
    return _shared_topic(new, old)


def _semantic_contradiction(new: str, old: str) -> bool:
    """仅同对象的简单偏好反转；不用全句否定奇偶翻转任意主题。"""
    if _different_known_subjects(new, old):
        return False
    def pref(text):
        m = re.fullmatch(r'我(?:现在|以前|已经|也|很|非常|特别|最)*(不太喜欢|不喜欢|喜欢|讨厌|爱|恨)([^，,。；;]+)', text.strip().rstrip('。'))
        if not m:
            return None
        verb, obj = m.groups()
        return verb in ('不太喜欢', '不喜欢', '讨厌', '恨'), _clean(obj).rstrip('了啊呀呢')
    a, b = pref(new), pref(old)
    return bool(a and b and a[1] == b[1] and a[0] != b[0])


def is_contradiction(new: str, old: str) -> bool:
    """两句是不是在说同一件事但结论相反（槽位层 + 语义层）。

    ⚠️ 这只是个便利函数。gate_one() 里槽位层和语义层是**分开处理**的：
       槽位冲突不看相似度（换名字会让相似度跌破门槛），
       语义冲突才需要相似度兜底。
    """
    if _slot_conflicts(new, old):
        return True
    if similarity(new, old) < CONFLICT_SIM:
        return False
    return _semantic_contradiction(new, old)


# ===========================================================================
# 六、抽取候选
# ===========================================================================

def _split_soft(segment: str) -> list[str]:
    """按逗号切，但只在"后半句自带主语"时才切。

    v5 修正的核心。原来的实现按每个逗号无条件切开，
    于是"我现在改名字了，叫刘冠宇"被切成
        「我现在改名字了」 + 「叫刘冠宇」
    后半句丢了主语，槽位正则（以"我叫X"为锚）认不出来，
    改口就变成了新增，记忆库里同时存在三个"名字"。

    现在只有后半句自己带主语（我/你/他/用户…）才切，
    否则整句连在一起，主语还在，槽位认得出来。
    """
    if re.search(r"如果|假如|假设|要是|万一|假装|想象", segment or "") or _meta_instruction(segment or ""):
        return [segment] if segment and segment.strip() else []
    parts = re.split(r"[，,]", segment or "")
    if len(parts) <= 1:
        return [segment] if segment and segment.strip() else []

    out: list[str] = []
    current = parts[0]
    for nxt in parts[1:]:
        head = (nxt or "").strip()
        if head.startswith(_SUBJECTS):
            out.append(current)
            current = nxt
        else:
            # 后半句没有主语 → 它是前半句的补充，不能单独成条
            current = current + "，" + nxt
    out.append(current)
    return [p for p in (x.strip() for x in out) if p]


def extract_candidates(user_message: str) -> list[str]:
    """把一句话拆成若干条候选。

    两道切分：
      1. 强断句（。！？；换行）—— 无条件切，一定是一件事结束
      2. 弱断句（逗号）—— 只有后半句自带主语才切

    宁可多抽一条后面被拒，也不要漏抽；但"多抽"不等于"把一句话剁碎"。
    剁碎的代价是把主谓结构切掉，槽位全部失灵。

    已知缺陷：仍会丢主语的情况是"我妈妈在杭州当护士，很辛苦"——
    后半句"很辛苦"没有主语，现在会跟前半句连在一起（比之前丢掉好）。
    """
    out: list[str] = []

    for chunk in _STRONG_SPLIT.split(user_message or ""):
        for part in _split_soft(chunk):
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
    if authority not in AUTHORITY:
        raise ValueError(
            f"未知的 authority: {authority!r}，可选值：{', '.join(AUTHORITY)}"
        )

    # 机器候选只能对照已生效的用户事实，不借待审/机器记录互相作证。
    if authority not in USER_SOURCES:
        memories = [m for m in memories if m.get("status", "active") == "active"
                    and m.get("authority", "user_stated") in USER_SOURCES]
    a_score, a_label = AUTHORITY[authority]
    ctype, t_score, t_label = classify_type(text)
    ev, st, gr = evidence_score(text)

    # ================= 关系分：分两层算 =================
    scores = [0.0 if _different_known_subjects(text, m.get("text", "")) else similarity(text, m.get("text", "")) for m in memories]

    # ---- 第一层：槽位冲突。**不看相似度。** ----
    # 这是 v3 最重要的修正。
    # "我叫刘冠宏" 和 "我叫王小明" 相似度只有 0.4，但它们是同一个槽位
    # 的两个取值，必须判冲突。v2 把槽位判断塞在 "相似度 >= 0.6" 之后，
    # 导致换名字、换长住址这类最该抓的情况永远抓不到。
    slot_hits = [
        i for i, m in enumerate(memories)
        if _slot_conflicts(text, m.get("text", ""))
    ]

    # ---- 第二层：语义冲突（否定词 / 偏好对象相反），需要相似度兜底 ----
    # 否则"我今天很累"和"我不喜欢猫"也会被当成矛盾
    semantic_hits = [
        i for i, m in enumerate(memories)
        if _topic_related(text, m.get("text", ""), scores[i])
        and _semantic_contradiction(text, m.get("text", ""))
    ]

    hit_idx = sorted(set(slot_hits) | set(semantic_hits), key=lambda i: -scores[i])
    hit_set = set(hit_idx)

    # ---- 可观测性：真实最近邻，不受 0.6 门槛影响 ----
    # v2 只记录 >= 0.6 的，导致"其实有一条 0.5 挺像的"在面板上看不到
    if scores:
        best_idx = max(range(len(scores)), key=lambda i: scores[i])
        best_sim, best_mem = scores[best_idx], memories[best_idx]
    else:
        best_sim, best_mem = 0.0, None
    novelty = 1.0 - best_sim

    # ---- 已生效记忆里的矛盾，优先级最高，不能被"重申"吃掉 ----
    # v2 的漏洞：库里有 active 的矛盾条和 active 的重申条时，
    # 判决会看谁排前面而翻转。
    active_hits = [i for i in hit_idx if memories[i].get("status") == "active"]

    # ---- 重申：跟某条已生效记忆几乎一样、且跟谁都不冲突 ----
    reaffirm = [
        i for i in range(len(memories))
        if i not in hit_set
        and not _different_known_subjects(text, memories[i].get("text", ""))
        and memories[i].get("status") == "active"
        and (scores[i] >= MERGE_SIM or _is_restatement(text, memories[i].get("text", "")))
    ]

    def base(
        route: str,
        status: str,
        reason: str,
        target: dict | None = None,
        status_after: str | None = None,
        replace_text: bool = True,
        superseded_text: str | None = None,
    ) -> Decision:
        storage_text = None
        authority_after = None
        if route == "merge":
            probe = Decision(text=text, route=route, status=status, reason=reason,
                             target_id=(target or {}).get("id"), target_text=(target or {}).get("text"))
            if resolve_merge_target(memories, probe) is None:
                route, status, status_after = "review", "pending", None
                reason = "合并目标缺失或有歧义，保守待确认，不改旧记录"
                replace_text, superseded_text = False, None
            else:
                authority_after = authority
                if target.get("status") == "active" and replace_text:
                    storage_text = _preserve_unrelated_active_facts(text, target.get("text", ""))
                elif target.get("status") == "pending" and _would_drop_facts(text, target.get("text", "")):
                    route, status, status_after = "review", "pending", None
                    authority_after, replace_text = None, False
                    reason = "只确认了复合待确认记录的一部分，不整体转正"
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
            target_id=(target or best_mem or {}).get("id"),
            target_text=(target or best_mem or {}).get("text"),
            target_status=(target or best_mem or {}).get("status"),
            status_after=status_after,
            replace_text=replace_text,
            superseded_text=superseded_text,
            storage_text=storage_text,
            authority_after=authority_after,
        )

    if _meta_instruction(text):
        return base("discard", "discarded", "这是解释或存储指令，不覆盖所提及的原事实")
    if is_non_memory_utterance(text):
        return base("reject", "rejected", "明显问句、请求或纯寒暄，不作为用户事实记忆")

    # ---- 问题一：这话有料吗？（硬门槛，最先问，最便宜）----
    if ev < EVIDENCE_MIN:
        return base(
            "reject", "rejected",
            f"没什么信息量（证据 {ev:.2f} < {EVIDENCE_MIN}），不值得记",
        )

    # ---- 问题二之前：这是"更正上一句"的元话语吗？----
    # "我刚才说错了""更正一下"本身不是事实，写进记忆就是垃圾。
    # 真正的更正内容通常在同一句的后半段，由后半段自己走正常流程。
    if any(cue in _clean(text) for cue in _META_CORRECTION):
        return base(
            "discard", "discarded",
            "这是对上一句的更正说明，不是事实本身，不记",
        )

    # ---- 问题二：这是哪种话？（硬门槛）----
    if t_score < TYPE_MIN:
        return base(
            "discard", "discarded",
            f"属于「{t_label}」（{t_score:.2f} < {TYPE_MIN}），过一阵就没意义了，不长期记",
        )

    # ================= 问题三：这话是谁说的？ =================
    # 规则（按优先级）：
    #   1. 用户亲口说的  → 是权威，往下走，用户说了算
    #   2. AI 自己推断的 → 绝不直接进记忆库，只有三条路：
    #        a. 跟用户说的矛盾      → 冲突，人工确认
    #        b. 跟用户说的差太远    → 当它瞎猜，丢弃
    #        c. 有依据但不能直接记  → 待确认，等人点头
    if authority not in USER_SOURCES:
        # 拿用户说过的话当"锚"，看这个推断有没有依据
        user_pairs = [
            (score, mem.get("text", "")) for score, mem in zip(scores, memories)
            if mem.get("authority", "user_stated") in USER_SOURCES
        ]
        ground_sim = max((sc for sc, _ in user_pairs), default=0.0)
        # "有依据"不等于"字面像"。AI 的总结换了说法（"用户在学吉他" vs
        # "我最近在学吉他"），相似度只有 0.36，但它确实有依据。
        # 只要跟用户说过的任何一句共享实词，就算有依据。
        grounded = any(
            sc >= GROUND_MIN or _shared_topic(text, mem_text)
            for sc, mem_text in user_pairs
        )

        # (a) 跟用户说的矛盾 → 人工确认
        if active_hits or hit_idx:
            i = (active_hits or hit_idx)[0]
            mem_c = memories[i]
            return base(
                "conflict", "conflict",
                f"「{a_label}」的内容跟用户说过的「{mem_c.get('text')}」说法相反"
                f"（相似度 {scores[i]:.2f}），AI 不能替用户下结论，"
                f"标成矛盾等人确认",
                target=mem_c,
            )

        # (b) 跟用户说的差太远 → 当它瞎猜，直接丢
        # 前提是库里真有用户说过的话可对照；一条都没有就谈不上"差距过大"，
        # 落进下面的待确认，不静默丢东西。
        if user_pairs and not grounded:
            return base(
                "discard", "discarded",
                f"「{a_label}」的内容跟用户说过的任何话都对不上"
                f"（最像的也只有 {ground_sim:.2f} < {GROUND_MIN}），"
                f"当它瞎猜，丢掉",
            )

        # (c) 有依据，但 AI 推的也不能直接记
        return base(
            "review", "pending",
            f"「{a_label}」的内容和用户说过的对得上（相似度 {ground_sim:.2f}），"
            f"但 AI 推的不能直接进记忆库，先不生效，等人确认",
        )

    # ================= 下面只处理用户亲口说的话 =================

    # ---- 问题四：跟已生效的说法不一样 → 以最新为准，旧说法留档 ----
    if active_hits:
        i = active_hits[0]
        mem_c = memories[i]
        how = "换了取值" if i in slot_hits else "说法反了"
        return base(
            "merge", "active",
            f"用户改口了：从「{mem_c.get('text')}」改成「{text}」"
            f"（{how}），以最新为准，旧说法留档",
            target=mem_c,
            status_after="active",
            superseded_text=mem_c.get("text"),
        )

    # ---- 问题五：这是在重申已经生效的说法吗？----
    if reaffirm:
        i = reaffirm[0]
        mem_r = memories[i]
        return base(
            "merge", "active",
            f"跟本子上「{mem_r.get('text')}」几乎一样（相似度 {scores[i]:.2f}），"
            f"是在重申已经生效的说法，更新那一条",
            target=mem_r,
            status_after="active",
        )

    # ---- 问题六：跟"还在等人处理"的说法不一样 → 用户说了算 ----
    if hit_idx:
        i = hit_idx[0]
        mem_c = memories[i]
        return base(
            "merge", "active",
            f"用户改口了：之前记的「{mem_c.get('text')}」改成了「{text}」，"
            f"以最新为准，旧说法留档",
            target=mem_c,
            status_after="active",
            superseded_text=mem_c.get("text"),
        )

    # ---- 问题七：以前记过吗？----
    if best_sim >= MERGE_SIM and best_mem is not None:
        target_status = best_mem.get("status")

        if target_status == "conflict":
            # 矛盾记录永远不许自动解冻，必须人点头
            return base(
                "review", "pending",
                f"跟本子上「{best_mem.get('text')}」几乎一样（相似度 {best_sim:.2f}），"
                f"但那条还是矛盾状态，不自动转正",
                target=best_mem,
            )

        if target_status == "pending":
            if authority in USER_SOURCES:
                # 用户亲口复述 AI 猜的内容 → 这次有用户背书，转正
                # 注意：保留原文本，不要把候选的"嗯""啊"写进去
                return base(
                    "merge", "active",
                    f"跟待确认的「{best_mem.get('text')}」一样（相似度 {best_sim:.2f}），"
                    f"这次是{a_label}，把那条转正",
                    target=best_mem,
                    status_after="active",
                    replace_text=False,
                )
            # 非用户来源（如系统总结）不能替用户背书
            return base(
                "review", "pending",
                f"跟待确认的「{best_mem.get('text')}」很像（相似度 {best_sim:.2f}），"
                f"但来源是「{a_label}」，不能替用户确认，继续等人工",
                target=best_mem,
            )

        return base(
            "merge", "active",
            f"跟本子上「{best_mem.get('text')}」几乎一样（相似度 {best_sim:.2f}），"
            f"不重复记，更新那一条",
            target=best_mem,
            status_after="active",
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

    v2：同一句话里的多条候选按顺序处理，后面的候选能看到前面刚判完的结果。
    否则"我叫刘冠宏，我叫刘冠宏"会被同时写入两条。
    """
    if authority not in AUTHORITY:
        raise ValueError(
            f"未知的 authority: {authority!r}，可选值：{', '.join(AUTHORITY)}"
        )

    # 浅拷贝一层，避免改到调用方传进来的 dict
    working = [dict(mem) for mem in memories]
    decisions: list[Decision] = []

    # 同句内新建条目用这批临时 id。前缀带调用序号，避免跟调用方的 id 撞。
    batch = uuid4().hex[:6]

    def _tmp_id(n: int) -> str:
        return f"__tmp_{batch}_{n}"

    for candidate in extract_candidates(user_message):
        d = gate_one(candidate, working, authority)
        decisions.append(d)

        # 把这条判决并进工作副本，让后面的候选能"看见"它
        if d.route == "write":
            working.append({
                "id": _tmp_id(len(working)),
                "text": d.text,
                "status": "active",
                "authority": authority,
            })
        elif d.route == "merge":
            # v3：target_id 可能是本次调用内部生成的临时 id。
            # 调用方拿到后不能直接拿去自己的存储里找，要用 target_text 兜底。
            # 这里只在 target_id 非空时匹配，避免 v2 那个
            # "mem.get('id') == None 命中第一条无 id 记录" 的改错条 bug。
            mem = resolve_merge_target(working, d)
            if mem is not None:
                if d.replace_text:
                    mem["text"] = d.storage_text if d.storage_text is not None else d.text
                if d.status_after:
                    mem["status"] = d.status_after
                if d.authority_after:
                    mem["authority"] = d.authority_after
        elif d.route in ("review", "conflict"):
            working.append({
                "id": _tmp_id(len(working)),
                "text": d.text,
                "status": d.status,
                "authority": authority,
            })

    return decisions


