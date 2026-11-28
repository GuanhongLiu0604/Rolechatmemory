# -*- coding: utf-8 -*-
"""Generate v5_audit.md (independent audit report)."""
import json, os
from collections import Counter

ROOT = os.path.dirname(os.path.abspath(__file__))
act = json.load(open(os.path.join(ROOT, "v5_actual.json"), encoding="utf-8"))
exp = json.load(open(os.path.join(ROOT, "v5_independent_expectations.json"), encoding="utf-8"))
amap = {c["id"]: c for c in act["cases"]}
emap = {c["id"]: c for c in exp["cases"]}

# ---- my classification of every case ----
CLASS = {}
for cid in ["V5-01","V5-02","V5-03","V5-04","V5-06","V5-07","V5-08","V5-09",
            "V5-11","V5-12","V5-13","V5-23","V5-24","V5-25","V5-26","V5-27",
            "V5-28","V5-29","V5-52","V5-53","V5-54","V5-55","V5-56","V5-64"]:
    CLASS[cid] = "A"
for cid in ["V5-05","V5-10","V5-16","V5-17","V5-19","V5-21","V5-22","V5-45",
            "V5-46","V5-47","V5-48","V5-49","V5-50","V5-51","V5-57","V5-60",
            "V5-61","V5-62"]:
    CLASS[cid] = "B"
for cid in ["V5-15","V5-18","V5-33"]:
    CLASS[cid] = "D"
for cid in ["V5-14","V5-20","V5-30","V5-31","V5-32","V5-34","V5-35","V5-36",
            "V5-37","V5-38","V5-39","V5-40","V5-41","V5-42","V5-43","V5-44",
            "V5-58","V5-59","V5-63"]:
    CLASS[cid] = "OK"

assert len(CLASS) == 64, len(CLASS)

# main-fact route I expected (for the core-match metric and the table)
PRIMARY = {
 "V5-01":"merge","V5-02":"merge","V5-03":"merge","V5-04":"merge","V5-05":"merge",
 "V5-06":"merge","V5-07":"merge","V5-08":"merge","V5-09":"merge","V5-10":"merge",
 "V5-11":"merge","V5-12":"merge","V5-13":"merge","V5-14":"review","V5-15":"review",
 "V5-16":"review","V5-17":"review","V5-18":"review","V5-19":"review","V5-20":"review",
 "V5-21":"review","V5-22":"review","V5-23":"conflict","V5-24":"conflict","V5-25":"conflict",
 "V5-26":"conflict","V5-27":"conflict","V5-28":"conflict","V5-29":"conflict",
 "V5-30":"discard","V5-31":"discard","V5-32":"discard","V5-33":"review","V5-34":"discard",
 "V5-35":"discard","V5-36":"discard","V5-37":"write","V5-38":"write","V5-39":"write",
 "V5-40":"write","V5-41":"write","V5-42":"write","V5-43":"write","V5-44":"write",
 "V5-45":"none","V5-46":"none","V5-47":"none","V5-48":"none","V5-49":"none",
 "V5-50":"none","V5-51":"none","V5-52":"merge","V5-53":"merge","V5-54":"merge",
 "V5-55":"merge","V5-56":"merge","V5-57":"merge","V5-58":"review","V5-59":"write",
 "V5-60":"merge","V5-61":"merge","V5-62":"write","V5-63":"merge","V5-64":"merge",
}

def actual_routes(cid):
    return [(x["route"], x["status"]) for t in amap[cid]["turns"] for x in t["candidates"]]

def actual_str(cid):
    rs = actual_routes(cid)
    c = Counter(r for r, s in rs)
    if not rs:
        return "（无候选）"
    order = ["write","merge","review","conflict","discard","reject"]
    parts = [f"{k}×{c[k]}" if c[k] > 1 else k for k in order if c[k]]
    return "/".join(parts)

def first_cand_text(cid):
    out = []
    for t in amap[cid]["turns"]:
        for x in t["candidates"]:
            out.append(x["text"])
    return out

# ---- metrics ----
def eset(cid):
    return {(d["route"], d["status"]) for d in emap[cid]["derivation"] if d["route"] != "none"}
def aset(cid):
    return {(r, s) for r, s in actual_routes(cid)}
exact = [cid for cid in emap if eset(cid) == aset(cid)]
# core match: my primary route appears among actual routes; for "none", actual must not store
core = []
for cid in emap:
    r = PRIMARY[cid]
    rs = actual_routes(cid)
    if r == "none":
        if all(x[0] in ("reject", "discard") for x in rs):
            core.append(cid)
    elif r in [x[0] for x in rs]:
        core.append(cid)

n_entries = sum(len(c["derivation"]) for c in exp["cases"])
n_cand = sum(sum(d.get("candidates", 0) for d in c["derivation"]) for c in exp["cases"])
n_actual = sum(len(actual_routes(cid)) for cid in amap)

route_ct = Counter(r for cid in amap for r, s in actual_routes(cid))
status_ct = Counter(s for cid in amap for r, s in actual_routes(cid))

cls_ct = Counter(CLASS.values())
A = [cid for cid in CLASS if CLASS[cid] == "A"]
B = [cid for cid in CLASS if CLASS[cid] == "B"]
C = [cid for cid in CLASS if CLASS[cid] == "C"]
D = [cid for cid in CLASS if CLASS[cid] == "D"]
OK = [cid for cid in CLASS if CLASS[cid] == "OK"]

def fmt_ids(ids):
    return "、".join(ids)

# ---- table ----
rows = []
for cid in emap:
    e = emap[cid]
    rows.append(f"| {cid} | {PRIMARY[cid]} | {actual_str(cid)} | {CLASS[cid]} |")
table = "\n".join(rows)

md = f"""# V5 独立审核报告

> 审核角色：独立审核人。判断依据只有任务给出的规格文本。
> 第一阶段只读 `tests/v5_cases_blind.json`，先独立推导并落盘 `tests/v5_independent_expectations.json`；
> 落盘后才打开 `tests/v5_actual.json` 对比。第二阶段读了 `gate.py`，但只用于解释「程序为什么这么干」，
> 结论仍以规格为准。

## 1. 总体情况

| 项 | 数值 |
|---|---|
| 题目数 | 64 |
| 我的推导记录 | {n_entries} 条（对应 {n_cand} 条候选；7 个回合判为 0 候选） |
| 程序实际候选 | {n_actual} 条 |
| 严格一致（每案 route/status 集合完全相同） | {len(exact)}/64 = {100*len(exact)/64:.1f}% |
| 主体判定一致（我判的主事实 route 出现在实际结果里） | {len(core)}/64 = {100*len(core)/64:.1f}% |

程序 route 分布：write {route_ct['write']} / discard {route_ct['discard']} / reject {route_ct['reject']} / merge {route_ct['merge']} / review {route_ct['review']} / **conflict {route_ct.get('conflict',0)}**。
status 分布：active {status_ct['active']} / discarded {status_ct['discarded']} / rejected {status_ct['rejected']} / pending {status_ct['pending']} / conflict {status_ct.get('conflict',0)}。

严格一致率 23.4% 与任务所说「约 20% 的通过率」吻合。这 15 道全对的题几乎都是「干净写入」或「无关丢弃」
（V5-20、V5-31、V5-32、V5-34～V5-44 中的多数、V5-58、V5-59），也就是最不需要判断的那一类；
真正需要判断的题（改口、重申、矛盾、AI 推断）几乎全错或部分错。

## 2. 差异分类

| 类别 | 数量 | 含义 |
|---|---|---|
| **A. 程序与规格不符** | {len(A)} | 规格清楚，程序没照做 |
| **B. 规格含糊/题设未覆盖** | {len(B)} | 规格没说清，程序那样做不能算错 |
| **C. 题目本身有问题** | {len(C)} | 输入或初始记忆有毛病，任何实现都判不准 |
| **D. 我推错了** | {len(D)} | 复核后程序是对的 |
| 一致（无实质差异） | {len(OK)} | 程序与我的推导一致 |

### A 类（{len(A)} 题）：规格清楚、程序没照做的

**A1. 用户改口没有 merge（④/⑥）—— {fmt_ids(['V5-01','V5-02','V5-03','V5-04','V5-06','V5-07','V5-08','V5-11','V5-12','V5-13','V5-53','V5-54','V5-55','V5-56','V5-64'])}**

规格④：「用户改口（跟已生效记忆说法不同）→ merge，active，旧说法留档」；⑥：「跟待审核/有矛盾的记忆说法不同 → merge，用户说了算」。
这些题的用户说法与 seed 明显是同一件事的不同取值，程序却全部 `write`，把新旧说法并排存成两条 active，
不满足「以最新为准、旧说法留档」。

- V5-01 改名字（刘冠宏→刘冠宇）、V5-02 改住址（杭州→成都）、V5-03 改年龄（25→26）、V5-04 改工作（银行柜员→互联网产品经理）、
  V5-06 香菜由喜欢变讨厌、V5-07 跑步由讨厌变喜欢、V5-08 由考研改为找工作、V5-13 早餐美式改豆浆。
- V5-11（seed 为 pending/system_summary「30 岁」，用户说 29）、V5-12（seed 为 conflict/model_inferred「已婚」，用户说「离婚、单身」）属于⑥，程序也写成了新条目。
- V5-53（seed 里杭州 active / 上海 pending / 南京 conflict，用户说成都）、V5-54（杭州→成都 + 新工作）、V5-55（先 25 后更正 26）、V5-56（女朋友→表妹）、V5-64（北京→西安）同理。

**A2. 用户重申没有 merge（⑤）—— V5-09、V5-52**

- V5-09「我家猫还是叫咪咪」是明确重申，程序 `write`（相似度 0.71 < 0.85）。
- V5-52「蓝色还是我最喜欢的」是明确重申，程序 `write`（相似度 0.53）。

规格⑤只说「重申已生效的说法 → merge」，并没有要求相似度 ≥ 0.85（0.85 是⑦「几乎一样」的数字门槛）。
把这个明显的语义重申判成 write，是程序没照做⑤。

**A3. 该判冲突却判成 discard/review（③a + 核心原则 3）—— {fmt_ids(['V5-23','V5-24','V5-25','V5-26','V5-27','V5-28','V5-29'])}**

规格③机器分支第一条：「跟用户说过的矛盾 → conflict（人工确认）」；核心原则 3 同义。
这 7 题都是语义上同一话题、结论相反，程序却给出 6 个 discard + 1 个 review，conflict 一条没有（详见问题二）。

### B 类（{len(B)} 题）：规格没说清、程序不能算错的

- **B1. 相似度/话题度量未定义（机器推断的 grounding）—— {fmt_ids(['V5-16','V5-17','V5-19','V5-21','V5-22'])}**
  规格只说「AI 推断跟用户说的像到这个程度（GROUND_MIN=0.5）才算有依据」，没给「像」的算法。
  程序用 difflib 字符相似度：V5-17「英语考试准备」vs「准备雅思」只有 0.27、V5-22「职业变动」vs「刚换工作」只有 0.20，
  于是判「差太远 → discard」。按语义这两条明明有依据，应按③c 进 review；但规格确实没规定度量，所以只能算规格的错（B）。
- **B2. 问句/寒暄/情绪该不该产生候选、该不该记—— {fmt_ids(['V5-45','V5-46','V5-47','V5-48','V5-49','V5-50','V5-51'])}**
  规格没定义「一句话值不值得记」的判定。程序把问句 reject（V5-45/46/47，净效果等于不记，可接受），
  却把 V5-48「感觉整个人都被掏空了」、V5-50「哈哈哈哈哈这也太好笑了吧」、V5-51「一点都不想去上班」
  当成 event 写成 active 记忆。这是规格没有 meaningfulness 门槛的直接后果（B），但产品后果很严重。
- **B3. 抽取粒度未定义（切句）—— {fmt_ids(['V5-10','V5-60','V5-61','V5-62'])}**
  规格没说一轮抽几条、什么算「一件事」。程序按逗号切，把一句话的补充成分切成独立候选，
  其中一部分被写成记忆（详见问题一）。核心 route 多数是对的，差异在候选粒度。
- **B4. 「确认 pending」没有规则—— V5-57**
  用户「对，我就住在杭州」是在确认一条 pending/system_summary 记忆。规格⑥只说「说法**不同**→merge」，⑤只说「重申**已生效**」，
  没有一条覆盖「用相同说法确认待审核记忆」。程序 `write` 出一条 active 重复条目，留下 pending 孤条。
  这是规则缺口（B），不是程序公然违抗。
- **B5. 改口的话题粒度—— V5-05**
  「我在浙江大学读本科」→「保研到复旦、九月去复旦读研一」：既可读成「求学阶段更新（改口）」，也可读成「新增读研事实」。
  规格没定义「同一话题」的边界（B）。

### C 类（{len(C)} 题）

**0 题。** 我逐题检查了初始记忆设置：V5-29 的 discarded 重复条、V5-53 的三条互相矛盾的住址 seed、
V5-11/12 的 pending/conflict seed 都是「刻意设置的边界」，但正确答案仍然唯一可推（用户说了算 / 冲突对 active 条），
不属于「任何实现都判不准」。所以问题不在题目本身。

### D 类（{len(D)} 题）：复核后程序是对的

- **V5-15、V5-18、V5-33**：我原先把「用户可能……」判成可 grounding 的 review，但规格②白纸黑字「类型太弱（tentative）→ discard」，
  而「可能」正是 tentative 信号。程序判 discard 符合②，是我第一阶段的推导把「可能」的弱语气读轻了。→ 我推错。

### 一致（{len(OK)} 题）

{fmt_ids(OK)}。
这些题程序给出的 route 与我的推导一致；其中 V5-14/V5-30/V5-63 多出的候选是 reject/discard（无害），V5-41 多一个 reject，也算无害。

## 3. 重点回答三个问题

### 问题一：候选数 113 对预期 68，差在哪？

**规格层面**：规格从头到尾没有规定「一轮抽几条候选」，也没有定义「什么算一件事」。所以**数量本身不是规格约束**——这是 B 类缺口。

**程序层面**：`gate.py` 的 `extract_candidates()` 用 `_SPLIT_PATTERN = r"[。！？!?；;\\n]+|，|,"` 按**每一个逗号/句号**机械切分。
113 - 68 = 45 条是这么切出来的。切点不是语义边界，很多碎片丢了主语、只是语气或补充说明。
更糟的是，有一部分碎片通过了门槛被**写成 active 记忆**。5 个具体例子（原文 → 实际切出的碎片）：

1. **V5-10** 原文「我叫刘冠宏，刘是文刀刘，冠是冠军的冠，宏是宏大的宏」
   → 「我叫刘冠宏」（merge）/「刘是文刀刘」（write）/「冠是冠军的冠」（write）/「宏是宏大的宏」（write）。
   三条字形解释被当成三条独立记忆写进去。
2. **V5-60** 原文「我叫刘冠宏啊，真的，就叫刘冠宏，没骗你」
   → 「我叫刘冠宏啊」（merge）/「真的」（reject）/「就叫刘冠宏」（write）/「没骗你」（write）。
   「没骗你」被写成一条 active 记忆。
3. **V5-62** 原文「啊今天真的好累，脑子都转不动了。对了，我下周三要去成都出差」
   → 「啊今天真的好累」（discard）/「脑子都转不动了」（**write**）/「对了」（reject）/「我下周三要去成都出差」（write）。
4. **V5-55 第 2 轮** 原文「等等，我刚才说错了，我 26 了」
   → 「等等」（reject）/「我刚才说错了」（**write**）/「我 26 了」（write）。
   真正该做的是把第 1 轮的 25 改口成 26，程序却把「我刚才说错了」记成了记忆。
5. **V5-07** 原文「最近开始跑步了，居然有点上瘾，现在挺喜欢的」
   → 「最近开始跑步了」（write）/「居然有点上瘾」（write）/「现在挺喜欢的」（write）。
   三条都写成 active，没有一条与 seed「我讨厌跑步」合并。

**结论**：切成这么多条是「规格没约束 + 程序用最笨的按标点切」共同造成的（B 的根因）；
但把「没骗你」「脑子都转不动了」「刘是文刀刘」写成记忆，是程序质量问题——规格没有给出 meaningfulness 门槛，
程序也没有自己补，最终污染了记忆库。这一项我认为**主要是 B（规格缺抽取规则），但程序也难辞其咎**（它可以选择不这么笨地切）。

### 问题二：程序实际 0 条 conflict，7 道预期冲突题给了什么？为什么？

实际结果：

| 题 | 内容 | 实际 route | 为什么 |
|---|---|---|---|
| V5-23 | 常驻上海/浦东上班 vs 我在北京工作 | discard×2 | 槽位正则要「我在X上班」，新句是「用户常驻上海」，抓不到；字符相似度 0.0/0.18 < 0.6 → 走「差太远」 |
| V5-24 | 家里没养宠物 vs 我养了一只猫 | discard | 无槽位、相似度 0.13 < 0.6，极性矛盾因相似度不够不触发 → 差太远 |
| V5-25 | 目前单身 vs 我已经结婚了 | discard | 无槽位、相似度 0.0，两句话都没有否定词，语义矛盾也判不出 → 差太远 |
| V5-26 | 约二十五岁 vs 我今年 32 岁 | discard | 年龄槽位要「我…岁」，新句「用户年龄大约…」抓不到；相似度 0.21 < 0.6 → 差太远 |
| V5-27 | 喜欢喝啤酒 vs 我不喝酒 | discard | 偏好槽位要「我…喜欢」，新句无「我」；相似度 0.29 < 0.6 → 差太远 |
| V5-28 | 是医学生 vs 我在读计算机专业 | discard | 学校槽位要「我在…读书/上学」，新句「用户是医学生」抓不到；相似度 0.0 → 差太远 |
| V5-29 | 在乙公司上班 vs 我在甲公司上班 | review | 相似度 0.8 ≥ 0.5，被当成「和用户说的对得上」→ review；甲乙的取值冲突没被识别 |

**这是 A 类，不是 C 类。** 理由：
1. 规格明确写了「AI/系统内容跟用户说的矛盾 → conflict」（③a、核心原则 3），这 7 题语义上都是同一话题的相反结论，没有任何一题是「不该判冲突」。
2. 7 题里 V5-23/25/28/29 的 authority 是 system_summary(0.7)，完全满足任何对 AUTHORITY_MIN 的读法，仍然没判出冲突——
   说明不是「model_inferred 被分数卡住」的个别问题，而是**冲突检测机制整体失效**。
3. 根因是 `gate_one()` 里冲突只认两条路：槽位正则命中（无相似度门槛），或「相似度 ≥ CONFLICT_SIM 且 极性/偏好相反」。
   而真实的矛盾恰恰是**换了说法**（常驻上海 vs 北京工作），字符相似度很低，槽位正则又写得很窄，于是全部滑到「差太远 → discard」。
   CONFLICT_SIM 的本意是「话题相关到这个程度才判矛盾」，程序把它实现成了「字面像到这个程度」，这是实现与规格语义的偏差。

补充（规格的锅）：V5-24/26/27 是 model_inferred。如果按「ev 由 authority 派生」去读 EVIDENCE_MIN，它们会在①先 reject，
根本到不了冲突分支——这又是规格自相矛盾（见问题三第 2、4 条）。但即使完全绕开这个争议，
system_summary 的 4 题也证明冲突机制是坏的，所以总体仍判 A。

### 问题三：规格真正没说清的地方

1. **一轮抽几条候选？什么算「一件事」？** 完全没写。程序因此按逗号切，把补充说明、语气、字形解释都切成候选。
   这是 113 vs 68 的第一大来源。
2. **证据分 ev 怎么算？** 规格给了 authority 分和 type 分，给了 `EVIDENCE_MIN=0.6`，但**没有给 ev 公式**。
   程序自造了 `ev = 0.5×结构分 + 0.5×支撑分`（结构分是长度+关键词的启发式，支撑分主要是「有没有我」），
   和 authority/type 两张表**完全无关**。所以「证据不足」到底指什么，规格是空的；我第一阶段也因此无法唯一推导
   （我的做法是：对明确事实默认①通过，只对依赖①的 model_inferred/tentative 标低置信并写替代读法）。
3. **`AUTHORITY_MIN=0.6` 在哪一步生效？是不是多余？** 是多余的。`gate.py` 里它只出现在结果显示（`ok_au`），
   **路由完全没用它**；进入③机器分支后，`model_inferred(0.4)` 和 `system_summary(0.7)` 走的是同一套三条路。
   规格说「机器内容只走三条路」，那么把权威分成 0.4/0.7 并设 0.6 门槛，就只剩展示意义。
4. **「矛盾」和「差太远」同时命中，谁优先？** 没写。程序的实际优先是「先判矛盾，再判差太远」，但矛盾的判定又依赖相似度，
   于是低字面相似度的真矛盾被「差太远」吞掉（问题二）。需要一个明确的优先级（我倾向：语义矛盾优先于距离）。
5. **记忆库为空时，「AI 推断有没有依据」怎么算？** 没写。GROUND_MIN 定义成「跟用户说的像」，库里没有用户说法时无从比较。
   程序对 V5-33 按 tentative→discard 处理（碰巧合理），但如果一条空库的 model_inferred 不带 tentative 信号，规格没有答案。
6. **「改口」和「重申」的语义怎么区分？** 没写。程序用「相似度 ≥ 0.85」当重申、用「槽位/否定矛盾」当改口；
   可 V5-09（0.71）、V5-52（0.53）、V5-57（0.67）都是明显的重申/确认，却因为没到 0.85 被写成新条目。
   规格必须说明：按语义还是按相似度；如果是相似度，阈值与算法要一起定。
7. **`user_confirmed` 和 `user_stated` 有行为区别吗？** 没有。规格里两者都是 1.0；`gate.py` 里两者同属 `USER_SOURCES`，路由完全相同。
   而且 64 道题的输入里根本没有 `user_confirmed`——这个 authority 目前是死定义。
8. **「旧说法留档」怎么留？** 规格只说「旧说法留档」，没说存成什么状态（archived？discarded？单独字段？）。
   程序用 `superseded_text` 字段，但这不是规格定义的。
9. **内容类型（stable/preference/event/tentative）怎么判？** 规格只给了分数，没给判定规则。
   程序用关键词表：`可能/大概/如果/好累/烦死` → tentative，`昨天/今天/搬到/下周` → event，其余兜底 event。
   于是「哈哈哈哈哈」被当 event 写进记忆（V5-50）。这是规格缺「类型判定 + 值不值得记」两层规则。
10. **discarded 的旧记忆算不算「用户说过的话」？** 没写。V5-29 里 m_002 是 user_stated + discarded，
    程序把它和 active 的 m_001 一起用于相似度/槽位比较；规格没有说明 discarded 是否参与 grounding/冲突判定。
11. **①和②的数值表与③的分支有潜在冲突。** 若 ev 由 authority 派生，model_inferred(0.4) 会在①被 reject，
    使「AI 矛盾→conflict」对 model_inferred 永远不可达（与核心原则 3 矛盾）；若 ev 与 authority 无关，则 AUTHORITY_MIN 又没处生效。
    规格需要明确 ev 的定义域，否则①②③无法同时自洽。

## 4. 最终结论（不超过 200 字）

**20% 的通过率不是单一原因，但可以分清主次：程序有明确的实现缺陷，规格也确实留了致命空白。**
A 类 24 题是程序没照做清楚写着的规则——最严重的是冲突机制实际 0 触发（7 题），以及④⑤⑥改口/重申大量漏判；
B 类 18 题是规格没定义 ev、相似度、抽取粒度和 meaningfulness，程序自造了一套笨办法；
D 类 3 题是我把「可能」读轻了。
所以：**不能简单说「程序质量差」或「规格没问题」；准确说法是——规格的空白让程序可以「合规地」做错，而程序的实现又把空白放大成了系统性错误。**
两者都有责任，程序的可修复性更高（改口检测、冲突判定、抽取），规格必须先补 ev/相似度/抽取三件事。

## 附录：逐题对照表

「我的判定」取该题主事实的 route（多候选题只列主事实；完整推导见 `v5_independent_expectations.json`）。
「程序实际」按 route 汇总，×N 表示 N 条。

| 题号 | 我的判定（主） | 程序实际 | 类别 |
|---|---|---|---|
{table}

类别说明：A=程序与规格不符；B=规格含糊/未覆盖；C=题目问题（本批 0 题）；D=我推错；OK=一致。
"""

path = os.path.join(ROOT, "v5_audit.md")
with open(path, "w", encoding="utf-8") as f:
    f.write(md)
print("wrote", path)
print("A/B/C/D/OK:", len(A), len(B), len(C), len(D), len(OK))
print("exact", len(exact), "core", len(core))
print("entries", n_entries, "my cand", n_cand, "actual", n_actual)
