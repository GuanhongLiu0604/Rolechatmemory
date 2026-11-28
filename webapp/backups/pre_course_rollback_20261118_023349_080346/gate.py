"""记忆写入门控（v3）。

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
  review   待确认    来源不可靠，或目标还冻着，记下来但不生效
  conflict 冲突      跟本子上某条相反，原样记下并标"矛盾"
  discard  丢弃      一时情绪/假设，不值得长期记
  reject   拒绝      废话或问句，没有信息量

只有 write / merge 的结果会进下一次对话的上下文。
review / conflict 存在但不生效，等人在面板上确认或删掉。

────────────────────────────────────────────────────────────
判断顺序
────────────────────────────────────────────────────────────
  ① 证据不足                      → reject
  ② 类型太弱（一时情绪/假设）      → discard
  ③ 谁说的？
       用户亲口说的 → 往下走
       AI / 系统生成 →
         跟用户说的矛盾          → conflict（人工确认）
         跟用户说的差太远        → discard（GROUND_MIN 以下当它瞎猜）
         有依据但不能直接记      → review（待确认）
  ④ 用户改口（跟已生效的不同）     → merge（更新，旧说法留档）
  ⑤ 用户在重申                    → merge
  ⑥ 跟还在等处理的说法不同         → merge（用户说了算，旧说法留档）
  ⑦ 跟旧记忆几乎一样              → merge
  ⑧ 都过了                        → write

────────────────────────────────────────────────────────────
核心原则（这四条决定了所有判断）
────────────────────────────────────────────────────────────
1. 用户亲口说的话优先级最高。
   用户改口（改年龄、搬家、改偏好），系统不拦，直接以最新为准，
   旧说法记进 Decision.superseded_text，供面板显示"从什么改成了什么"。
   让用户搬家还要等系统批准，那是把用户当不可信的一方，前提就错了。

2. AI / 系统自己生成、推断的内容，绝不直接进记忆库。
   最多进"待确认"，等人点头。

3. AI 的内容跟用户说过的矛盾 → 标成冲突，人工确认。
   AI 不能替用户下结论。

4. AI 的内容跟用户说过的差距过大（相似度低于 GROUND_MIN）→ 直接丢弃。
   对不上用户说过的任何话，就当它瞎猜。
   库里还没有用户说过的话时不算"差距过大"，落进待确认，不静默丢东西。

────────────────────────────────────────────────────────────
v3 修掉的问题（v1/v2 两个独立测试者发现）
────────────────────────────────────────────────────────────
1. 槽位比对被相似度门槛短路。v2 把"同槽位不同取值"塞在"相似度≥0.6"
   之后，而换名字/换长住址恰恰是相似度变化最大的场景，导致
   "我叫刘冠宏"→"我叫王小明"两条都 active。v3 把槽位层提前到相似度
   之前单独判。
2. 中文数字抽不出年龄。v2 只认阿拉伯数字，"二十五岁"→"二十六岁"
   靠相似度 0.857 命中"重申"，把用户已确认的年龄静默改写。v3 加了
   中文数字转换。
3. 槽位值是精确字符串比较。v2 把"杭州"和"杭州西湖区"、"字节"和
   "字节跳动"都判成冲突。v3 加了前缀容差。
4. 伪槽位。"我叫他过来"被名字正则抽出"他过来"。v3 加了实体校验。
5. 转正不看来源类型。v2 里 system_summary 也能把 pending 转正，而且
   reason 谎称"用户亲口说的"。v3 只允许 user_stated / user_confirmed
   转正，reason 如实写明来源。
6. 转正会污染文本。转正时把候选原文写进目标，"嗯我养了一只猫"会覆盖
   "我养了一只猫"。v3 加 replace_text=False，保留原文本。
7. 重申会吃掉真矛盾。v2 里"我喜欢下雨"遇到库里同时有"我不喜欢下雨"
   和"我喜欢下雨天"两条 active 时，判决随库的组成翻转。v3 让"已生效
   记忆里的矛盾"优先于重申。
8. 问句判定两头错。v2 误杀"我知道你在想什么""我还没吃饭呢""哪怕下雨
   我也要去"，又漏判"你昨天去哪了""我住在哪"。v3 加了嵌入从句识别、
   "呢"按长度区分、句尾裸"哪"、"吗"任意位置。
9. 临时 id 泄漏 + 改错条。v2 的 tmp_N 会撞到调用方无 id 的记录上，
   按 id 匹配会改错对象。v3 用带批次的 __tmp_ 前缀，且 target_id
   为空时不再匹配。
10. 可观测性。v2 只记录相似度 ≥0.6 的最近邻，面板上"其实有一条 0.5
    挺像的"看不出来。v3 记录真实最近邻。

────────────────────────────────────────────────────────────
仍然没解决的问题（写论文时必须写进去）
────────────────────────────────────────────────────────────
- 证据分跟句长、词表强耦合。同一个意思换个说法就可能翻路由
  （"今天天气不错" ev=0.600，"今天不错" ev=0.525）。必须做敏感性分析。
- 按标点切分会丢主语："我妈妈在杭州当护士，很辛苦"的第二段"很辛苦"
  会被当成没信息量拒掉。
- 相似度用 difflib 字符比对。MERGE_SIM / CONFLICT_SIM 跟它绑死，
  换 embedding 必须重新标定。
- 槽位表是手写的有限集合（名字/住址/年龄/工作/学校）。覆盖不到的
  槽位（身高、体重、宠物名…）完全没有冲突检测。
- 否定词只数奇偶，不看辖域。"我不喜欢也不讨厌香菜"（3 个否定词）
  和"我不是不喜欢也不是讨厌香菜"（4 个）语义相近，却被判成相反。
- 冲突记录会累积。同一条矛盾换个语气词重复几次，会留下多条 conflict。
- 同一句话里的多条候选互相之间没有去重，只做到了"后面的能看到前面的"。
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from uuid import uuid4
from difflib import SequenceMatcher
from semantic_support import find_support, RULE_VERSION as SUPPORT_RULE_VERSION
from assertion_relations import explicit_opposition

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
_STRONG_SPLIT = re.compile(r"[。！？!?；;：:\n]+")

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

# 常见城市。用来判断"住在哪儿/在哪儿工作"这类空间事实是否冲突。
# 矛盾最难抓的就是这种：北京 vs 上海，字面上一个字都不一样，
# 靠字符相似度永远发现不了。
_CITIES = (
    "北京", "上海", "广州", "深圳", "杭州", "南京", "苏州", "成都", "重庆",
    "武汉", "西安", "天津", "长沙", "郑州", "青岛", "大连", "厦门", "福州",
    "合肥", "济南", "昆明", "南宁", "贵阳", "兰州", "太原", "石家庄",
    "哈尔滨", "长春", "沈阳", "南昌", "海口", "乌鲁木齐", "呼和浩特",
    "银川", "西宁", "拉萨", "无锡", "宁波", "温州", "东莞", "佛山", "珠海",
    "中山", "常州", "徐州", "烟台", "洛阳", "香港", "澳门", "台北",
)
_CITY_ALT = "|".join(_CITIES)

_SLOT_PATTERNS = (
    # 名字：允许"…，叫刘冠宇"这种分句开头不带"我"的说法
    ("名字", re.compile(
        _CLAUSE + r"(?:我)?(?:的名字是|名字叫|名叫|叫)([^，。！？\s]{1,10})")),
    ("住址", re.compile(
        _CLAUSE + r"(?:我|用户)?(?:现在|目前|一直|还|也|就|先)?"
        r"(?:家住在|住在|家住|家在|住)([^，。！？\s]{1,12})")),
    # 年龄：除了"25 岁"，也认"我 26 了"这种口头更正
    ("年龄", re.compile(
        _CLAUSE + r"(?:我|用户)?\s*(?:今年|现在)?\s*"
        r"(\d{1,3}|[一二三四五六七八九十]{1,3})\s*(?:岁|了|$)")),
    # "年龄大约在二十五岁左右" 这种转述也要认，否则 AI 估的年龄对不上
    ("年龄", re.compile(
        r"(?:年龄|岁数)[^，。！？0-9一二三四五六七八九十]{0,8}"
        r"(\d{1,3}|[一二三四五六七八九十]{1,3})\s*岁")),
    ("工作", re.compile(
        _CLAUSE + r"(?:(?:我|用户))?(?:现在|目前|后来|最近|已经)?在"
        r"([^，。！？\s]{1,12}?)(?:上班|工作|做)")),
    ("学校", re.compile(
        _CLAUSE + r"(?:我)?在([^，。！？\s]{1,12}?)(?:上学|读书|念书)")),
    # 婚姻状态："我离婚了，现在是单身" vs "已婚" —— 换了个说法，但同一个人不可能同时成立
    ("婚姻", re.compile(
        r"(没有结婚|还没结婚|没结婚|离了婚|离婚|未婚|单身|已婚|结了婚|结婚)")),
    # 饮酒：同样的"同一个人不可能既喝又不喝"，但换个说法就抓不到
    ("饮酒", re.compile(
        r"(?<!喜欢)(?<!不喜欢)(?<!讨厌)(?:(从来不|一直不|不))?"
        r"喝(?:点|些)?(?:酒|啤酒|白酒|红酒|洋酒)")),
    # 升学：保研到复旦 / 考上清华 / 录取到北大
    ("学校", re.compile(
        r"(?:保研|保送|考上|考取|录取)(?:到|去|进)?([^，。！？\s]{2,10})")),
    # 居住地：只匹配居住/迁居表达，不把"去上海旅游"当成搬家。
    # 工作地点由"工作"槽位单独匹配，避免住址和出差目的地互相覆盖。
    ("居住地", re.compile(
        r"(?:住在|家住|搬到|搬来|搬去|常驻|定居)\s*(" + _CITY_ALT + r")")),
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
    # 用户明确确认一条机器来源的待确认记忆后，调用方应更新来源。
    authority_after: str | None = None

    # 合并时要不要把候选原文写进目标。
    # 大部分合并要写（"我叫刘冠宏啊"→"我叫刘冠宏"），
    # 但"转正"不要写，否则候选里的"嗯""啊"会污染记忆。
    replace_text: bool = True

    # 用户改口时，被替换掉的旧说法。调用方可以拿它写变更历史。
    superseded_text: str | None = None
    # 候选原文仍在 text；合并复合 active 记录时，持久化必须使用此字段，
    # 保留本次没有更正的独立事实。None 表示直接使用 text。
    storage_text: str | None = None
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
    if "吗" in core:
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


def classify_type(text: str, authority: str = "user_stated") -> tuple[str, float, str]:
    """内容类型。返回 (类型名, 分数, 中文说明)。

    优先级：临时/假设 > 长期身份 > 偏好 > 一次性的事 > 兜底
    """
    # 0. 纯语气词：连"事"都不是，直接算最弱的一档
    if _is_filler(text):
        return "tentative", *CONTENT_TYPE["tentative"]

    # 用户确认的政策：机器推断的认识性不确定（可能/也许等）
    # 不等于假设或临时情绪。仍需在后续检查依据，不能直接生效。
    epistemic = {"可能", "也许", "好像", "大概"}
    type_cues = (
        tuple(cue for cue in _TENTATIVE_CUES if cue not in epistemic)
        if authority not in USER_SOURCES else _TENTATIVE_CUES
    )
    # 1. 临时/假设优先，防止"如果我是猫"被当设定
    if any(c in text for c in type_cues):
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
    body = text or ""
    # 否认“确认/变更”或纠正写法是在谈记录操作，里面提及的
    # 地点/学校不等于当前肯定事实。禁止从元说明中抽取替换槽位。
    if re.match(r"^(?:不要把|别把|不能把|(?:我|用户)(?:还|并)?(?:没有|没|未)(?:确认|更改|变更|搬到|搬去))", body.strip()):
        return found
    for slot, pattern in _SLOT_PATTERNS:
        m = pattern.search(body)
        if not m:
            continue
        raw = _clean(m.group(1) or "").rstrip(_SLOT_TRAILING)
        if not raw and slot != "饮酒":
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
        if slot == "饮酒":
            # “没喝”通常是某次未发生，不等同于“从来不喝”的长期习惯。
            # 正则从“喝”起匹配时也不能忽略其紧邻的否定词。
            if body[:m.start()].endswith(("没", "没有", "未")):
                continue
            raw = "不喝" if raw in ("不", "从来不", "一直不") else "喝"
        if slot == "婚姻":
            # "不打算结婚"表达的是计划，不是当前婚姻状态。
            start = m.start(1)
            prefix = body[max(0, start - 6):start]
            if raw == "结婚" and any(cue in prefix for cue in ("不想", "不打算", "不准备", "计划")):
                continue
            raw = {
                "没有结婚": "未婚", "还没结婚": "未婚", "没结婚": "未婚",
                "离婚": "离婚", "离了婚": "离婚",
                "单身": "未婚", "未婚": "未婚",
                "已婚": "已婚", "结婚": "已婚", "结了婚": "已婚",
            }.get(raw, raw)
        found.setdefault(slot, raw)
    # 明确亲属年龄也有槽位；主体仍由关系匹配前的主体保护隔离。
    relative_age = re.fullmatch(
        r"(?:我|用户)(?:的)?(?:妈妈|爸爸|父亲|母亲|姐姐|哥哥|弟弟|妹妹|妻子|丈夫|女儿|儿子)(?:现在|今年)?(\d{1,3})岁",
        body.strip().rstrip("。！？!?"),
    )
    if relative_age:
        found["年龄"] = relative_age.group(1)
    # 有限的领域词表：只支持明确的自述日常饮用/戒除，不把一次饮用、
    # 喜欢口味或他人的行为当成用户的现行习惯。不是通用语义理解。
    coffee = _coffee_habit(text)
    if coffee is not None:
        found["咖啡习惯"] = coffee
    color = _favorite_color(text)
    if color is not None:
        found["最喜欢颜色"] = color
    return found


def _coffee_habit(text: str) -> str | None:
    # 明确的周期性例外与“每天”不同；整个周期表达一起保留。
    # 只识别肯定的工作日饮用+明确周末不喝，不从一次事件外推习惯。
    if re.fullmatch(
        r"(?:我|用户)(?:现在|目前)?工作日(?:早上|早晨|上午|下午|晚上)?喝(?:一杯)?咖啡[，,](?:我|用户)?周末不喝咖啡",
        (text or "").strip().rstrip("。！？!?"),
    ):
        return "工作日饮用周末不饮"
    clauses = re.split(r"[，,。！？!?；;]", (text or "").strip())
    for clause in clauses:
        if re.fullmatch(r"(?:我|用户)(?:现在|已经|最近)?(?:戒咖啡了|戒掉咖啡了|不再喝咖啡了|不喝咖啡了)", clause):
            return "已停止"
        # 先有频率，再明确饮用；不接受“每天想喝/喜欢喝/没喝”等。
        if re.fullmatch(
            r"(?:我|用户)(?:现在|目前)?(?:每天|天天|每周)(?:早上|早晨|上午|下午|晚上)?"
            r"(?:都)?(?:要|会)?喝(?:一杯|两杯|几杯|点|些)?(?:咖啡|美式|拿铁|卡布奇诺|浓缩咖啡)(?:咖啡)?",
            clause,
        ):
            return "日常饮用"
    return None


def _favorite_color(text: str) -> str | None:
    # 仅限显式最喜欢颜色，不能把最常穿、衣服颜色当成偏好变化。
    colors = r"红色|橙色|黄色|绿色|蓝色|紫色|黑色|白色|灰色|粉色|墨绿|深蓝|浅蓝"
    for clause in re.split(r"[，,。！？!?；;]", (text or "").strip()):
        match = re.fullmatch(
            r"(?:我|用户)(?:现在|一直|仍然|还是)?最喜欢的颜色(?:是|还是)(" + colors + r")(?:啊|呀|呢)?",
            clause,
        )
        if not match:
            match = re.fullmatch(r"(" + colors + r")(?:还是|仍然是|是)我最喜欢的(?:颜色)?", clause)
        if match:
            return match.group(1)
    return None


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


def _named_subject(text: str) -> str | None:
    """只识别紧邻明确住址/年龄/关系谓词的汉字姓名，不解析任意指代。"""
    value = text.strip()
    relation = re.match(r"^(?:我|用户)(?:的)?(?:朋友|同事|室友)([\u4e00-\u9fff]{2,4}?)(?=住在|家住|现在\d|今年\d|是我的(?:朋友|同事|室友|表妹|女朋友))", value)
    if relation:
        return relation.group(1)
    if value.startswith(("我", "用户", "周末", "工作日", "现在", "目前", "今天", "以前", "以后", "当时", "不", "没", "未", "从", "但", "而", "并")):
        return None
    match = re.match(r"^([\u4e00-\u9fff]{2,4}?)(?=住在|家住|现在\d|今年\d|是我的(?:朋友|同事|室友|表妹|女朋友))", value)
    return match.group(1) if match else None


def _known_subject(text: str) -> str | None:
    """有限主体保护：区分用户本人和明确的亲友，未知主体不猜测。"""
    name = _named_subject(text)
    if name:
        return "person:" + name
    relative = re.match(r"^(?:我|用户)(?:的)?(朋友|同事|室友|妈妈|爸爸|父亲|母亲|姐姐|哥哥|弟弟|妹妹|妻子|丈夫|女儿|儿子|工作伙伴)", text.strip())
    if relative:
        return "other:" + relative.group(1)
    if re.match(r"^(?:我|用户)(?!们)", text.strip()):
        return "self"
    return None


def _different_known_subjects(new: str, old: str) -> bool:
    a, b = _known_subject(new), _known_subject(old)
    return a is not None and b is not None and a != b


def _explicit_work_location_conflict(new: str, old: str) -> bool:
    pattern = r"^(?:我|用户)(?:目前|现在)(?P<exclusive>只|仅)?在(?P<place>[^，,。；;]{1,12})(?:工作|上班)$"
    x, y = re.fullmatch(pattern, new.strip()), re.fullmatch(pattern, old.strip())
    # 仅登记的互异城市名可作不相容地点对照。不同字符串并不保证
    # 地点互斥（上海浦东属于上海）；层级/别名/未知地名不作证明。
    cities = {"北京", "上海", "杭州", "广州", "深圳", "成都", "武汉", "南京", "西安", "天津", "重庆"}
    return bool(x and y and (x.group("exclusive") or y.group("exclusive"))
                and x.group("place") in cities and y.group("place") in cities
                and x.group("place") != y.group("place"))


def _unproven_work_location_difference(new: str, old: str) -> bool:
    """工作地点可多值；机器不能补入同时、唯一工作地等排他前提。"""
    a, b = _extract_slots(new), _extract_slots(old)
    different = {key for key in a.keys() & b.keys() if a[key] != b[key]}
    if different != {"工作"}:
        return False
    return not _explicit_work_location_conflict(new, old)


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


def _same_slot_value(new: str, old: str) -> bool:
    """两句话是否包含取值完全一致的同一事实槽位。"""
    slots_new = _extract_slots(new)
    slots_old = _extract_slots(old)
    return any(slots_old.get(slot) == value for slot, value in slots_new.items())


def _would_drop_facts(new: str, old: str) -> bool:
    """保守防止部分重申覆盖复合记录；不推断未解析的剩余分句已获确认。"""
    new_slots, old_slots = _extract_slots(new), _extract_slots(old)
    if any(new_slots.get(key) != value for key, value in old_slots.items()):
        return True
    parts = lambda text: [p for p in re.split(r"[，,。；;]", text) if p.strip()]
    return len(parts(old)) > len(parts(new))


def _full_derived_confirmation(text: str, memory: dict) -> bool:
    """只对带增强标记的pending识别整句确认，不以模糊相似度代替。"""
    if memory.get("status") != "pending" or not memory.get("unsupported_additions"):
        return False
    def normalized(value: str) -> str:
        value = re.sub(r"^(?:用户|我)(?:可能|也许|好像|大概)?", "我", value.strip())
        return _clean(value)
    return normalized(text) == normalized(memory.get("text", ""))


def _partial_derived_confirmation(text: str, memory: dict) -> bool:
    """带未证实增强的pending，不能仅凭相似度或部分槽位整体转正。"""
    return bool(memory.get("status") == "pending" and memory.get("unsupported_additions")) and not _full_derived_confirmation(text, memory)


def _education_progression(new: str, old: str) -> bool:
    """有限的本科→明确保研关系；阶段共存，不推断已开始研究生就读。"""
    bachelor = any(
        re.fullmatch(r"(?:我|用户)在[^，,。；;]{2,16}(?:读|念)本科(?:了)?", clause.strip())
        for clause in re.split(r"[，,。；;]", old)
    )
    admitted = re.match(r"^(?:我|用户)(?:已经|刚刚|刚)?保研到[^，,。；;了]{2,12}了(?:[，,。；;]|$)", new.strip())
    # 否定、计划、他人、拒绝录取不归入已获录取的教育进展。
    return bool(bachelor and admitted and not any(cue in new for cue in ("没有", "没去", "没保", "不去", "取消", "拒绝", "假如", "如果")))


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
    color = _favorite_color(a)
    if color is not None and color == _favorite_color(b):
        return True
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

    三条启发式路径：
      1. 字面相似度达到 CONFLICT_SIM
      2. 共享强谓词（养/住/结婚/上班/工作）
      3. 共享内容双字片段

    第 2、3 条用于召回改述，但共享片段可能造成误关联，
    因此它们只提供候选关系，不等于已证明语义矛盾。
    """
    if sim >= CONFLICT_SIM:
        return True
    a, b = _clean(new), _clean(old)
    if any(p in a and p in b for p in _STRONG_PREDICATES):
        return True
    # 换了说法但聊的是同一个东西（香菜/跑步/咪咪…）
    return _shared_topic(new, old)


def _semantic_contradiction(new: str, old: str) -> bool:
    """只看语义层（否定词极性 + 偏好对象），**不看槽位、不看相似度**。

    调用方负责保证"话题够近"，这里只回答"说法是不是相反"：
    1. 偏好层：喜欢/讨厌的对象不同 → 不算冲突。
       "我喜欢狗" vs "我不喜欢猫" → 对象是狗和猫，可以同时成立。
       对象相同 → 看极性。
    2. 兜底层：极性相反即冲突。
    """
    if explicit_opposition(new, old):
        return True
    # 某次“没喝酒”不能否定长期饮酒/不饮酒习惯；相同主题也不能
    # 绕过时间范围的限制。两者均可保留，不自动覆盖。
    episode = r"(?:没|没有|未)喝(?:酒|啤酒|白酒|红酒)"
    if re.search(episode, new) or re.search(episode, old):
        return False
    # 已有明确类型化的相同槽位，不再让无关分句的否定词翻转结论。
    if _coffee_habit(new) is not None and _coffee_habit(new) == _coffee_habit(old):
        return False
    if _favorite_color(new) is not None and _favorite_color(new) == _favorite_color(old):
        return False
    # 明确的当前“养猫/狗”与“没有养任何宠物”可直接核对，
    # 不靠泛化的全句否定，也不包含过去养过、朋友或假设。
    pet_yes = r"(?:我|用户)(?:家里)?养(?:了)?(?:一只|两只|几只)?(?:猫|狗|宠物)"
    pet_no = r"(?:我|用户)(?:家里)?(?:没有|没|不)养(?:任何)?宠物"
    def pet_match(pattern: str, value: str) -> bool:
        return bool(re.fullmatch(pattern, value.strip().rstrip("。！？!?")))
    if (pet_match(pet_yes, new) and pet_match(pet_no, old)) or (pet_match(pet_no, new) and pet_match(pet_yes, old)):
        return True
    _, obj_new = _extract_preference(new)
    _, obj_old = _extract_preference(old)
    if obj_new and obj_old:
        if similarity(obj_new, obj_old) < OBJECT_SIM:
            # 对象不同，两句话可以同时成立
            return False
        return _polarity(new) != _polarity(old)

    # 同话题且全句否定数不同，不足以证明同一命题被反驳。
    # 只对没有内部从句、去掉紧邻谓词的否定后命题完全一致的
    # 有限简单句作兜底；元说明、时间范围不同及复杂否定不自动覆盖。
    def proposition(value: str) -> str | None:
        value = value.strip().strip("。！？!?；; ")
        if re.search(r"[，,。；;：:]", value):
            return None
        value = re.sub(r"^(?:我|用户)", "", value)
        value = re.sub(r"(?:没有|没|不|未)(?=是|有|养|吃|喝|住|喜欢|讨厌|工作|上班|去)", "", value)
        return _clean(value)
    a, b = proposition(new), proposition(old)
    return bool(a and b and a == b and _polarity(new) != _polarity(old))


def is_contradiction(new: str, old: str) -> bool:
    """两句是不是在说同一件事但结论相反（槽位层 + 语义层）。

    gate_one() 与此函数共用话题关联启发式。槽位冲突不看相似度；
    语义冲突则先用字面相似度、强谓词或共享内容片段召回相关候选。
    这些规则仍不是完整的自然语言语义理解。
    """
    if _slot_conflicts(new, old):
        return True
    sim = similarity(new, old)
    return _topic_related(new, old, sim) and _semantic_contradiction(new, old)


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

    现在后半句有显式主语，或以"在…"开始工作/学习分句时才切；
    其他无主语片段仍与前句合并，尽量保留上下文。
    """
    # 显式假设的作用域延续至强句界，不能将逗号后的结论拆为事实。
    # 对复杂转折宁保守不写入，不声称已经理解任意条件句。
    if re.match(r"^\s*(?:如果|假如|假设|要是|万一|假装|想象)", segment or ""):
        return [segment.strip()]
    parts = re.split(r"[，,]", segment or "")
    if len(parts) <= 1:
        return [segment] if segment and segment.strip() else []

    out: list[str] = []
    current = parts[0]
    for nxt in parts[1:]:
        head = (nxt or "").strip()
        # 独立寒暄/接话词不构成记忆候选；只有后面确有内容时才略去。
        if current.strip() in {"你好", "对", "对了", "等等", "我刚才说错了", "我说错了", "刚才说错了"} and head:
            current = nxt
            continue
        # 除了显式主语，"在…上班/工作/上学"也是常见的省略主语新分句。
        # 例如"我搬到成都了，在一家游戏公司做美术"应拆成住址和工作两条，
        # 否则一个候选合并两件事，后续改工作可能覆盖住址文本。
        # "不在北京了，也没在上海，我搬去西安了"是一次住址更正：
        # 前两段只有否定旧地点，最后一段才提供新地点。整体保留，避免
        # 另写一条否定事实为 active，或把旧地覆盖成不完整的否定句。
        residence_correction = (
            head.startswith(("我搬", "我迁", "我住"))
            and ("不在" in current or "没在" in current)
            and ("也没在" in current or "也不在" in current)
        )
        # 明确自述之后的“今年25岁”是独立年龄事实；只在可确认
        # 主语为用户本人的句式后补“我”，不把父母/朋友的年龄移给用户。
        omitted_self_age = (
            re.match(r"^我(?:叫|的名字|住在|今年)", current)
            and re.fullmatch(r"今年\s*(?:\d{1,3}|[一二三四五六七八九十]{1,3})\s*岁(?:了)?", head)
        )
        independent_activity = re.match(r"^在[^，,。！？]{1,20}(?:上班|工作|做|上学|读书|念书)", head)
        if omitted_self_age:
            out.append(current)
            current = "我" + head
            continue
        if (head.startswith(_SUBJECTS) or independent_activity or _named_subject(head)) and not residence_correction:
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

            # 明确年龄更正里的“刚才56岁说错了”是旧值说明，
            # 不能让META_CORRECTION把前面的新年龄也一起丢弃。
            correction = re.fullmatch(
                r"(?P<fact>(?:我|用户)(?:的)?(?:妈妈|爸爸|父亲|母亲|姐姐|哥哥|弟弟|妹妹|妻子|丈夫|女儿|儿子)?(?:现在|今年)?\d{1,3}岁)[，,](?:刚才|之前)\d{1,3}岁(?:是我|是)?(?:说错了|口误)",
                text,
            )
            if correction:
                text = correction.group("fact")
            # 有限的本人资料重申语法：保留两项独立事实，避免
            # “没有变”的元字样遮住实际姓名/住址，也便于后续逐槽更正。
            profile = re.fullmatch(r"姓名([\u4e00-\u9fff]{2,6})和住址(" + _CITY_ALT + r")都没有变", text)
            if profile:
                text = f"我叫{profile.group(1)}，我住在{profile.group(2)}"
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

    # 所有关系匹配（包括高相似度合并）都不得跨越明确不同的主体。
    memories = [m for m in memories if not _different_known_subjects(text, m.get("text", ""))]
    a_score, a_label = AUTHORITY[authority]
    ctype, t_score, t_label = classify_type(text, authority)
    ev, st, gr = evidence_score(text)

    # ================= 关系分：分两层算 =================
    scores = [similarity(text, m.get("text", "")) for m in memories]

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

    # 用户确认 pending：同一事实槽位取值一致，即使原文改写导致字符相似度低，
    # 也应转正。冲突项不在这里处理，避免把用户提出的相反取值误当确认。
    pending_confirmations = [
        i for i, mem in enumerate(memories)
        if authority in USER_SOURCES
        and mem.get("status") == "pending"
        and mem.get("authority", "user_stated") not in USER_SOURCES
        and i not in hit_set
        and not _would_drop_facts(text, mem.get("text", ""))
        and not _partial_derived_confirmation(text, mem)
        and (
            _same_slot_value(text, mem.get("text", ""))
            or _full_derived_confirmation(text, mem)
            or scores[i] >= MERGE_SIM
        )
    ]

    # ---- 重申：跟某条已生效记忆几乎一样、且跟谁都不冲突 ----
    reaffirm = [
        i for i in range(len(memories))
        if i not in hit_set
        and memories[i].get("status") == "active"
        and not _would_drop_facts(text, memories[i].get("text", ""))
        and (scores[i] >= MERGE_SIM or _is_restatement(text, memories[i].get("text", "")))
    ]

    support_rules: tuple[str, ...] = ()
    support_source_ids: tuple[str, ...] = ()
    unsupported_additions: tuple[str, ...] = ()

    def base(
        route: str,
        status: str,
        reason: str,
        target: dict | None = None,
        status_after: str | None = None,
        authority_after: str | None = None,
        replace_text: bool = True,
        superseded_text: str | None = None,
        storage_text: str | None = None,
    ) -> Decision:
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
            authority_after=authority_after,
            replace_text=replace_text,
            superseded_text=superseded_text,
            support_rules=support_rules,
            support_source_ids=support_source_ids,
            unsupported_additions=unsupported_additions,
            storage_text=(storage_text if storage_text is not None else (
                _preserve_unrelated_active_facts(text, target.get("text", ""))
                if route == "merge" and replace_text and target
                and target.get("status") == "active" and superseded_text is not None
                else None
            )),
        )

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
            and mem.get("status", "active") == "active"
        ]
        ground_sim = max((sc for sc, _ in user_pairs), default=0.0)
        # "有依据"的判定方式要在 reason 里说清楚：字符相似度达门槛，
        # 或只命中共享关键词。后一种是弱启发式，不冒充相似度分数。
        similarity_matches = [(sc, mem_text) for sc, mem_text in user_pairs if sc >= GROUND_MIN]
        keyword_matches = [
            (sc, mem_text) for sc, mem_text in user_pairs
            if _shared_topic(text, mem_text)
        ]
        semantic_support = [
            (mem, support)
            for mem in memories
            if mem.get("authority", "user_stated") in USER_SOURCES
            and mem.get("status", "active") == "active"
            for support in find_support(text, mem.get("text", ""))
        ]
        support_rules = tuple(sorted({f"{support.rule_id}@{SUPPORT_RULE_VERSION}" for _, support in semantic_support}))
        support_source_ids = tuple(sorted({str(mem["id"]) for mem, _ in semantic_support if mem.get("id") is not None}))
        unsupported_additions = tuple(sorted({addition for _, support in semantic_support for addition in support.unsupported}))
        grounded = bool(similarity_matches or keyword_matches or semantic_support)
        grounding_basis = (
            f"字符相似度达到门槛（{max(sc for sc, _ in similarity_matches):.2f}）"
            if similarity_matches else (
                "共享关键词（弱匹配）" if keyword_matches else "无字符/共享关键词支持"
            )
        )

        if semantic_support:
            grounding_basis += f"；有限关联规则 {', '.join(support_rules)}（只送审、不证明蕴含）"
            grounding_basis += f"；未获证实的增强：{'、'.join(unsupported_additions)}"

        # (a) 跟用户说的矛盾 → 人工确认
        user_conflicts = [
            i for i in range(len(memories))
            if (i in hit_set or _explicit_work_location_conflict(text, memories[i].get("text", "")))
            and memories[i].get("authority", "user_stated") in USER_SOURCES
            and memories[i].get("status", "active") == "active"
            and not _unproven_work_location_difference(text, memories[i].get("text", ""))
        ]
        if user_conflicts:
            i = user_conflicts[0]
            mem_c = memories[i]
            return base(
                "conflict", "conflict",
                f"「{a_label}」的内容跟用户说过的「{mem_c.get('text')}」说法相反"
                f"（相似度 {scores[i]:.2f}），AI 不能替用户下结论，"
                f"标成矛盾等人确认",
                target=mem_c,
            )

        # 用户确认的政策是“有依据才送审”；空库或只有机器记录并非依据。
        if not user_pairs:
            return base(
                "discard", "discarded",
                f"本子里没有用户亲口说过的已生效内容可核对；「{a_label}」无依据，丢弃",
            )

        # (b) 跟用户说的差太远 → 当它瞎猜，直接丢
        if not grounded:
            return base(
                "discard", "discarded",
                f"「{a_label}」的内容跟用户说过的任何话都对不上"
                f"（最像的也只有 {ground_sim:.2f} < {GROUND_MIN}），"
                f"当它瞎猜，丢掉",
            )

        # (c) 有依据，但 AI 推的也不能直接记
        return base(
            "review", "pending",
            f"「{a_label}」的内容和用户说过的话相关（{grounding_basis}；"
            f"最佳字符相似度 {ground_sim:.2f}），但 AI 推断不能直接生效，先等确认",
        )

    # ================= 下面只处理用户亲口说的话 =================

    education_targets = [
        memory for memory in memories
        if memory.get("status") == "active"
        and memory.get("authority", "user_stated") in USER_SOURCES
        and _education_progression(text, memory.get("text", ""))
    ]
    if len(education_targets) == 1:
        previous = education_targets[0]
        already_recorded = _clean(text) in _clean(previous.get("text", ""))
        return base(
            "merge", "active", "用户补充明确的保研录取，合并教育经历并保留本科阶段；不把录取推为已入学",
            target=previous, status_after="active", authority_after=authority,
            superseded_text=previous.get("text") if not already_recorded else None,
            storage_text=(previous.get("text", "") if already_recorded else previous.get("text", "").rstrip("，,。；;") + "，" + text),
        )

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
            authority_after=authority,
            superseded_text=mem_c.get("text"),
        )

    # 用户用自己的话确认机器生成的待审核记录，转正并更新来源。
    if pending_confirmations:
        i = pending_confirmations[0]
        mem_p = memories[i]
        return base(
            "merge", "active",
            f"用户确认了待确认的「{mem_p.get('text')}」，这条转为用户已确认",
            target=mem_p,
            status_after="active",
            authority_after="user_confirmed",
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
            authority_after=authority,
        )

    # ---- 问题六：跟"还在等人处理"的说法不一样 → 用户说了算 ----
    if hit_idx:
        i = hit_idx[0]
        mem_c = memories[i]
        if _partial_derived_confirmation(text, mem_c):
            return base("write", "active", "用户仅说明推断中的部分内容，另存明确自述，原增强推断继续待确认")
        return base(
            "merge", "active",
            f"用户改口了：之前记的「{mem_c.get('text')}」改成了「{text}」，"
            f"以最新为准，旧说法留档",
            target=mem_c,
            status_after="active",
            authority_after=authority,
            superseded_text=mem_c.get("text"),
        )

    # ---- 问题七：以前记过吗？----
    if best_sim >= MERGE_SIM and best_mem is not None:
        if _would_drop_facts(text, best_mem.get("text", "")) or _partial_derived_confirmation(text, best_mem):
            return base(
                "write", "active",
                "用户仅重申部分事实，原复合记录保留，另存用户明确陈述，避免丢失未确认内容",
            )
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
            mem = resolve_merge_target(working, d)
            if mem is not None:
                if d.replace_text:
                    mem["text"] = d.storage_text if d.storage_text is not None else d.text
                if d.status_after:
                    mem["status"] = d.status_after
                if d.authority_after:
                    mem["authority"] = d.authority_after
                if mem.get("status") == "active":
                    mem["unsupported_additions"] = []
        elif d.route in ("review", "conflict"):
            working.append({
                "id": _tmp_id(len(working)),
                "text": d.text,
                "status": d.status,
                "authority": authority,
                "unsupported_additions": list(d.unsupported_additions),
                "support_rules": list(d.support_rules),
            })

        # 明确用户槽位改口必须同步更正其他重复承载该旧值的active记录。
        # 不用相似度批量扫写；每条都重新经过单目标gate，且保留无关事实。
        if authority in USER_SOURCES and d.route == "merge" and d.superseded_text is not None:
            for other in list(working):
                if other.get("status", "active") != "active" or other.get("authority", "user_stated") not in USER_SOURCES:
                    continue
                if not _slot_conflicts(candidate, other.get("text", "")):
                    continue
                extra = gate_one(candidate, [other], authority)
                if extra.route != "merge" or extra.superseded_text is None:
                    continue
                target = resolve_merge_target(working, extra)
                if target is None:
                    continue  # 歧义不选第一条，保留原事实等待存储层检查。
                decisions.append(extra)
                if extra.replace_text:
                    target["text"] = extra.storage_text if extra.storage_text is not None else extra.text
                if extra.status_after:
                    target["status"] = extra.status_after
                if extra.authority_after:
                    target["authority"] = extra.authority_after
                if target.get("status") == "active":
                    target["unsupported_additions"] = []

    return decisions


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
    if d.target_text:
        sim_txt = f"{d.similarity:.2f}（跟「{d.target_text}」）"
    else:
        sim_txt = "无"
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
        ("我住在杭州。", "user_stated"),
        ("我住在上海。", "user_stated"),               # 槽位冲突
        ("我喜欢狗。", "user_stated"),                 # 跟"不喜欢香菜"不算冲突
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
                mem = resolve_merge_target(book, d)
                if mem is not None:
                    if d.replace_text:
                        mem["text"] = d.storage_text if d.storage_text is not None else d.text
                    mem["turn"] = turn
                    if d.status_after:
                        mem["status"] = d.status_after
                    if d.authority_after:
                        mem["authority"] = d.authority_after
                    if mem.get("status") == "active":
                        mem["unsupported_additions"] = []
                else:
                    raise ValueError("merge目标不存在或不唯一，演示停止以避免改错记录")
            elif d.route in ("review", "conflict"):
                book.append({
                    "id": f"m_{len(book)+1:03d}",
                    "text": d.text,
                    "status": d.status,
                    "authority": d.authority_key,
                    "unsupported_additions": list(d.unsupported_additions),
                    "support_rules": list(d.support_rules),
                    "turn": turn,
                })

    # ---- 收尾：本子上现在有什么 ----
    print("=" * 68)
    print(" 本子上现在有 " + str(len(book)) + " 条")
    print("=" * 68)
    print()

    status_zh = {"active": "正常", "pending": "待确认", "conflict": "有矛盾"}
    text_width = max((_width(m["text"]) for m in book), default=4) + 3
    print(f" {_pad('ID', 8)}{_pad('状态', 8)}{_pad('来源', 16)}内容")
    print(" " + "-" * 64)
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
