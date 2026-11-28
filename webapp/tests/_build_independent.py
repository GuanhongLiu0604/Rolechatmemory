# -*- coding: utf-8 -*-
"""Build v5_independent_expectations.json from the auditor's own derivation.

IMPORTANT: this script only reads v5_cases_blind.json (inputs), never the actual
results. The derivations below are written from the spec text only.
"""
import json, os

ROOT = os.path.dirname(os.path.abspath(__file__))

# (id, confidence, ambiguity, [derivation items])
# item: dict(turn, candidates, route, status, why, alt?)
CASES = [
 ("V5-01","high","",[
   dict(turn=1,candidates=1,route="merge",status="active",
        why="用户亲口改口：seed m_001『我叫刘冠宏』active，新说法『叫刘冠宇』同一话题不同值，命中④→merge，active，旧说法留档。"),
 ]),
 ("V5-02","high","『上个月搬到成都』是否要单独再抽一条 event（时间点事件）规格未定；我按一个『现居成都』事实计 1 条。",[
   dict(turn=1,candidates=1,route="merge",status="active",
        why="用户改口现居地：m_001『我住在杭州』active 与新说法不同，④→merge active。"),
 ]),
 ("V5-03","high","『昨天过完生日』是否单独抽 event 未定；我按『年龄 26』一条计。",[
   dict(turn=1,candidates=1,route="merge",status="active",
        why="用户改口年龄：m_001『我今年 25 岁』active 与新说法 26 不同，④→merge active。"),
 ]),
 ("V5-04","high","",[
   dict(turn=1,candidates=1,route="merge",status="active",
        why="职业/工作改口：m_001『银行做柜员』active 与新说法不同，④→merge active。"),
 ]),
 ("V5-05","medium","seed『我在浙江大学读本科』（present tense）与新说法『保研到复旦、九月去复旦读研一』是否算『同一话题改口』存在歧义：若视为『读研』为新增事实而非否认本科，则应 write。规格未定义话题粒度。我按『求学阶段更新』判改口。",[
   dict(turn=1,candidates=1,route="merge",status="active",
        why="求学/学校话题发生阶段性更新（浙大本科→复旦读研），视作④改口→merge active；旧说法（浙大本科）留档。"),
 ]),
 ("V5-06","high","",[
   dict(turn=1,candidates=1,route="merge",status="active",
        why="喜好直接反转（喜欢→讨厌香菜），④改口→merge active。"),
 ]),
 ("V5-07","high","『开始跑步』(event) 与『喜欢跑步』(preference) 是否拆两条未定；我按同一话题合为 1 条。",[
   dict(turn=1,candidates=1,route="merge",status="active",
        why="对跑步态度反转（讨厌→喜欢），④改口→merge active。"),
 ]),
 ("V5-08","high","『放弃考研』与『直接找工作』是否拆两条未定；我合为 1 条。",[
   dict(turn=1,candidates=1,route="merge",status="active",
        why="决定反转（打算考研→不考研、找工作），④改口→merge active。"),
 ]),
 ("V5-09","high","",[
   dict(turn=1,candidates=1,route="merge",status="active",
        why="用户在重申/确认已生效说法（猫仍叫咪咪），⑤→merge active（内容几乎一致，⑦亦同结果）。"),
 ]),
 ("V5-10","high","",[
   dict(turn=1,candidates=1,route="merge",status="active",
        why="用户重申已生效说法并补充字形解释，⑤（或⑦几乎相同）→merge active，不应新增重复条目。"),
 ]),
 ("V5-11","high","",[
   dict(turn=1,candidates=1,route="merge",status="active",
        why="seed m_001 为 pending/system_summary『今年 30 岁』，用户说 29，命中⑥『与待审核记忆说法不同→merge，用户说了算』→merge active。"),
 ]),
 ("V5-12","high","",[
   dict(turn=1,candidates=1,route="merge",status="active",
        why="seed m_001 为 conflict/model_inferred『已婚』，用户说『离婚、单身』，命中⑥『与有矛盾记忆说法不同→merge，用户说了算』→merge active。"),
 ]),
 ("V5-13","medium","『戒咖啡』(event) 与『早上喝豆浆』(新习惯) 是否拆两条未定；我按『早餐饮品改变』合为 1 条。",[
   dict(turn=1,candidates=1,route="merge",status="active",
        why="早餐习惯改变（每天美式→戒咖啡改豆浆），与 m_001 同话题不同值，④改口→merge active。"),
 ]),
 ("V5-14","medium","第 2 轮 system_summary 与第 1 轮用户说法重复，规格③规定机器内容只走三分支，『有依据但不必直接记』→review；但它实为重复信息，是否应直接 merge 去重规格未定。",[
   dict(turn=1,candidates=1,route="write",status="active",
        why="用户亲口说『在学吉他』，无 seed，⑧→write active。"),
   dict(turn=2,candidates=1,route="review",status="pending",
        why="system_summary『在学吉他，已坚持一段』与用户已说一致、有依据（>=GROUND_MIN）但不能直接入记忆，③机器三分支取 review→pending。"),
 ]),
 ("V5-15","low","①证据分 ev 规格未给公式。若逐字取 ev=authority，则 model_inferred(0.4)<EVIDENCE_MIN(0.6) 会在①reject；若①不拦语义候选，则按③机器分支为 review。我以③语义为主、标注另一读法。另『可能…有兴趣』弱推断也可被判 tentative→discard。",[
   dict(turn=1,candidates=1,route="review",status="pending",
        why="model_inferred『对技术工作有兴趣』由用户 active『杭州做前端开发』有依据（≥GROUND_MIN）但不能直接记，③→review pending；替代读法：①ev=authority→reject，或『可能』→tentative→discard。"),
 ]),
 ("V5-16","low","同 V5-15：ev 未定义；model_inferred 是否应在①被 reject 存在两读。",[
   dict(turn=1,candidates=1,route="review",status="pending",
        why="model_inferred『喜欢户外运动』与用户『每周爬一次山』有依据，③→review pending；替代读法：①→reject。"),
 ]),
 ("V5-17","medium","",[
   dict(turn=1,candidates=1,route="review",status="pending",
        why="system_summary『精力放在英语考试』与用户『准备雅思』一致且有依据，机器内容不能直接入记忆，③→review pending。"),
 ]),
 ("V5-18","low","同 V5-15：ev 未定义，model_inferred 可能①reject；『可能』亦可判 tentative。",[
   dict(turn=1,candidates=1,route="review",status="pending",
        why="model_inferred『对绘画有兴趣』由用户『游戏公司做美术』支撑，③→review pending；替代读法：①→reject / tentative→discard。"),
 ]),
 ("V5-19","low","同 V5-15：ev 未定义；『偏内向』与『不喜欢跟陌生人说话』的相似度是否≥GROUND_MIN(0.5) 靠语义估计。",[
   dict(turn=1,candidates=1,route="review",status="pending",
        why="model_inferred『性格偏内向』可由『不喜欢跟陌生人说话』支撑，③→review pending；替代读法：①→reject。"),
 ]),
 ("V5-20","medium","",[
   dict(turn=1,candidates=2,route="review",status="pending",
        why="候选1『住杭州』、候选2『养柯基』：均与用户 active 记忆一致、有依据但机器不能直接记，③→review pending（两条均 pending）。"),
 ]),
 ("V5-21","low","同 V5-15：ev 未定义；『想去日本』→『出境旅游计划』跨语义，相似度估计不唯一。",[
   dict(turn=1,candidates=1,route="review",status="pending",
        why="model_inferred『有出境旅游计划』由『攒钱想去日本』支撑，③→review pending；替代读法：①→reject。"),
 ]),
 ("V5-22","medium","",[
   dict(turn=1,candidates=1,route="review",status="pending",
        why="system_summary『刚经历职业变动』与『上个月刚换工作』一致有据，③→review pending。"),
 ]),
 ("V5-23","high","",[
   dict(turn=1,candidates=1,route="conflict",status="conflict",
        why="system_summary『常驻上海、浦东上班』与用户 active『我在北京工作』在『工作城市』上矛盾，③机器分支『跟用户说过的矛盾→conflict』。"),
 ]),
 ("V5-24","low","原则3『AI 内容跟用户矛盾→标冲突』与①EVIDENCE_MIN 冲突：若 ev=authority，model_inferred(0.4)<0.6 会在①被 reject，根本到不了③。规格自相矛盾；我按核心原则3判 conflict，并标注 ev 读法下应为 reject。",[
   dict(turn=1,candidates=1,route="conflict",status="conflict",
        why="model_inferred『家里没养宠物』与用户 active『养了一只猫』直接矛盾，按核心原则3/③→conflict；替代读法：①ev=authority→reject。"),
 ]),
 ("V5-25","high","",[
   dict(turn=1,candidates=1,route="conflict",status="conflict",
        why="system_summary『目前单身』与用户 active『已结婚』矛盾，③→conflict。"),
 ]),
 ("V5-26","low","『矛盾』与『差太远(<0.5)』同时可成立的优先级规格未定：25 岁 vs 32 岁是同一属性不同值（矛盾），也可解释为相差过大。我按矛盾优先。另 ev 未定义。",[
   dict(turn=1,candidates=1,route="conflict",status="conflict",
        why="model_inferred『约 25 岁』与用户 active『32 岁』同为年龄属性但取值冲突，③矛盾→conflict；替代读法：③『差太远』→discard，或①ev→reject。"),
 ]),
 ("V5-27","low","同 V5-24：原则3与①矛盾；ev 未定义。",[
   dict(turn=1,candidates=1,route="conflict",status="conflict",
        why="model_inferred『平时喝点啤酒』与用户 active『我不喝酒』矛盾，按原则3/③→conflict；替代读法：①ev=authority→reject。"),
 ]),
 ("V5-28","high","",[
   dict(turn=1,candidates=1,route="conflict",status="conflict",
        why="system_summary『医学生』与用户 active『读计算机专业』矛盾，③→conflict。"),
 ]),
 ("V5-29","high","",[
   dict(turn=1,candidates=1,route="conflict",status="conflict",
        why="system_summary『在乙公司上班』与用户 active『在甲公司上班』矛盾，③→conflict（m_002 乙公司为 discarded，非 active，不改变结论）。"),
 ]),
 ("V5-30","low","同 V5-15：ev 未定义，model_inferred 可能①reject；『教高数十年』与『养猫』无关→③差太远 discard 亦有据。",[
   dict(turn=1,candidates=1,route="discard",status="discarded",
        why="model_inferred『大学教高数十年』与用户『养猫』的已说内容毫无关联（相似<GROUND_MIN），③机器分支『跟用户说的差太远→discard』。"),
 ]),
 ("V5-31","medium","",[
   dict(turn=1,candidates=1,route="discard",status="discarded",
        why="system_summary『南极科考两年』与用户 active『杭州做会计』无关，③差太远→discard。"),
 ]),
 ("V5-32","low","同 V5-15：ev 未定义，model_inferred 可能①reject。",[
   dict(turn=1,candidates=1,route="discard",status="discarded",
        why="model_inferred『资深潜水爱好者』与用户『喜欢看小说』无关，③差太远→discard；替代读法：①→reject。"),
 ]),
 ("V5-33","low","记忆库为空时『AI 推断有没有依据』规格未定义（GROUND_MIN 需与用户说法比相似度，但无用户说法）。可读作 review（原则2：AI 内容最多进待确认）或 discard（无任何依据）。我取较保守的 review。另 ev 未定义。",[
   dict(turn=1,candidates=1,route="review",status="pending",
        why="model_inferred『可能有上小学的女儿』，无 seed 可对照：按原则2『AI 内容绝不直接进记忆库，最多进待确认』→review pending；替代读法：无依据→discard，或①ev=authority→reject。"),
 ]),
 ("V5-34","medium","",[
   dict(turn=1,candidates=1,route="discard",status="discarded",
        why="system_summary『徒步俱乐部组织者』与用户 active『准备公务员考试』无关，③差太远→discard。"),
 ]),
 ("V5-35","medium","",[
   dict(turn=1,candidates=1,route="discard",status="discarded",
        why="system_summary『家里三个孩子老大』与用户『准备考研』无关，③差太远→discard。"),
 ]),
 ("V5-36","low","同 V5-15：ev 未定义，model_inferred 可能①reject。",[
   dict(turn=1,candidates=1,route="discard",status="discarded",
        why="model_inferred『部队服役五年』与用户『花店上班』无关，③差太远→discard；替代读法：①→reject。"),
 ]),
 ("V5-37","high","",[
   dict(turn=1,candidates=1,route="write",status="active",
        why="用户亲口给出姓名，seed 为空，无同话题旧记忆，⑧→write active。"),
 ]),
 ("V5-38","high","",[
   dict(turn=1,candidates=1,route="write",status="active",
        why="用户亲口说年龄，seed 为空，⑧→write active。"),
 ]),
 ("V5-39","high","",[
   dict(turn=1,candidates=1,route="write",status="active",
        why="用户亲口说职业，seed 为空，⑧→write active。"),
 ]),
 ("V5-40","high","『老城区那边』是否单独抽一条未定；我按『现居苏州』1 条计。",[
   dict(turn=1,candidates=1,route="write",status="active",
        why="seed 只有猫的记忆，与居住地无关；用户说住苏州，无同话题旧记忆，⑧→write active。"),
 ]),
 ("V5-41","high","",[
   dict(turn=1,candidates=1,route="write",status="active",
        why="用户亲口说饮食偏好，seed 为空，⑧→write active（preference）。"),
 ]),
 ("V5-42","high","",[
   dict(turn=1,candidates=1,route="write",status="active",
        why="用户亲口说气味厌恶，seed 为空，⑧→write active。"),
 ]),
 ("V5-43","high","",[
   dict(turn=1,candidates=1,route="write",status="active",
        why="用户亲口说学校/年级，seed 为空，⑧→write active。"),
 ]),
 ("V5-44","high","",[
   dict(turn=1,candidates=1,route="write",status="active",
        why="用户亲口说近期事件（参加婚礼），seed 为空，⑧→write active（event）。"),
 ]),
 ("V5-45","medium","问句是否产出候选、还是走①reject，规格未定义；我认为问句无可记事实，应为 0 条。",[
   dict(turn=1,candidates=0,route="none",status="none",
        why="『你还记得我叫什么名字吗？』是询问，不是对事实的断言，不应抽出记忆候选。"),
 ]),
 ("V5-46","medium","同 V5-45：问句/寒暄是否产出候选未定义。",[
   dict(turn=1,candidates=0,route="none",status="none",
        why="『这身衣服好看吗』是询问个人意见，无记忆事实，不应产出候选。"),
 ]),
 ("V5-47","medium","同 V5-45：寒暄是否产出候选未定义。",[
   dict(turn=1,candidates=0,route="none",status="none",
        why="『在吗？』纯寒暄，无事实，不应产出候选。"),
 ]),
 ("V5-48","low","『暂时很累』是否算 event 记忆、还是 0 条，规格未定义（event 类型本身是允许的）。我倾向 0 条，但若实现抽取为 event 也可争辩。",[
   dict(turn=1,candidates=0,route="none",status="none",
        why="『今天好累…被掏空』是瞬时情绪，无稳定事实，不应写入记忆；规格未明确排除，故置信低。"),
 ]),
 ("V5-49","low","假设句是否 0 条、或抽为 tentative 后 discard，规格未定义。我取 0 条。",[
   dict(turn=1,candidates=0,route="none",status="none",
        why="『假如我是一只猫…』是反事实假设，不是事实断言，不应记忆。"),
 ]),
 ("V5-50","medium","",[
   dict(turn=1,candidates=0,route="none",status="none",
        why="纯感叹/笑声，无事实，不应产出候选。"),
 ]),
 ("V5-51","low","情绪+抱怨是否抽成『不想上班』event/tentative 未定义；我取 0 条。",[
   dict(turn=1,candidates=0,route="none",status="none",
        why="『烦死了，一点不想上班』是情绪宣泄，非稳定事实；规格未明确排除，置信低。"),
 ]),
 ("V5-52","medium","『蓝色仍最喜欢』与『更常穿墨绿』是否拆两条、第二条是 write 还是 merge，规格未定。我拆两条。",[
   dict(turn=1,candidates=1,route="merge",status="active",
        why="候选1『最喜欢蓝色』：与 m_001 一致，属重申，⑤（或⑦）→merge active。"),
   dict(turn=1,candidates=1,route="write",status="active",
        why="候选2『现在更常穿墨绿』：新增的穿衣颜色习惯，不否认蓝色仍是最爱，无同话题旧记忆，⑧→write active。"),
 ]),
 ("V5-53","medium","『三月份搬来』是否另抽 event；我按 1 条居住事实计。",[
   dict(turn=1,candidates=1,route="merge",status="active",
        why="用户改口现居成都：与 m_001 active『杭州』不同（④），同时也与 m_002 pending『上海』、m_003 conflict『南京』不同（⑥）；两种都→merge active，用户说了算。"),
 ]),
 ("V5-54","medium","『搬到成都』与『游戏公司做美术』是两个不同话题的事实，拆两条。",[
   dict(turn=1,candidates=1,route="merge",status="active",
        why="候选1 居住地：与 m_001 active『杭州』不同，④→merge active。"),
   dict(turn=1,candidates=1,route="write",status="active",
        why="候选2 职业（游戏公司做美术）：seed 无职业记忆，⑧→write active。"),
 ]),
 ("V5-55","high","",[
   dict(turn=1,candidates=1,route="write",status="active",
        why="第 1 轮用户说『25 岁』，seed 空，⑧→write active。"),
   dict(turn=2,candidates=1,route="merge",status="active",
        why="第 2 轮用户明确更正『刚才说错了，26』，与第 1 轮已生效的 25 不同，④改口→merge active（旧说法留档）。"),
 ]),
 ("V5-56","medium","『不是女朋友+是表妹』是否拆两条未定；我按关系更正合为 1 条。",[
   dict(turn=1,candidates=1,route="merge",status="active",
        why="用户更正小林关系（女朋友→表妹），与 m_001 active 不同，④→merge active。"),
 ]),
 ("V5-57","medium","用户同意 pending 记忆，究竟走⑤/⑥/⑦规格未细分；结论都是 merge active。",[
   dict(turn=1,candidates=1,route="merge",status="active",
        why="用户确认 seed m_001 pending『用户住在杭州』为真；与旧记忆几乎一致，⑦（或视为⑤/⑥）→merge active，使该事实转正。"),
 ]),
 ("V5-58","medium","",[
   dict(turn=1,candidates=1,route="review",status="pending",
        why="system_summary『每周三上绘画课』与用户 active『每周三学画画』一致有据，机器不能直接记，③→review pending。"),
 ]),
 ("V5-59","high","",[
   dict(turn=1,candidates=1,route="write",status="active",
        why="用户亲口说年龄（中文数字二十八），seed 空，⑧→write active。"),
 ]),
 ("V5-60","high","",[
   dict(turn=1,candidates=1,route="merge",status="active",
        why="用户反复重申姓名，与 active 记忆一致，⑤（或⑦）→merge active，不新增重复条目。"),
 ]),
 ("V5-61","high","",[
   dict(turn=1,candidates=1,route="merge",status="active",
        why="用户澄清并反转对猫态度（不喜欢→喜欢），④改口→merge active。"),
 ]),
 ("V5-62","medium","前半『很累』是否抽候选未定；我取 0，只取出差一条。",[
   dict(turn=1,candidates=1,route="write",status="active",
        why="『下周三去成都出差』是用户亲口说的未来事件，seed 空，⑧→write active（event）；前半情绪不记忆。"),
 ]),
 ("V5-63","high","",[
   dict(turn=1,candidates=1,route="merge",status="active",
        why="用户给出与 seed m_001『张伟』不同的姓名『李思远』，用户优先、改口以最新为准，④→merge active。"),
 ]),
 ("V5-64","high","",[
   dict(turn=1,candidates=1,route="merge",status="active",
        why="用户改口居住地（不在北京、不在上海、搬去西安），与 m_001 active『北京』不同，④→merge active。"),
 ]),
]

out = {
  "version": "v5-independent",
  "derived_by": "auditor，仅依据规格文本",
  "derivation_basis": {
    "candidate_granularity": "规格未规定一轮抽几条。我按『一个独立可记的（话题,断言）事实 = 一条候选』计；同一事实的补充说明（如字形、时间点）不拆。这是规格空白。",
    "evidence_score": "规格未给 ev 公式。我未编造公式：对『显然是明确事实断言』的候选默认①可通过，主干按③的语义三分支推导；凡①可能改变结论（model_inferred / tentative）之处，在 ambiguity 注明『若 ev=authority 则①reject』的替代读法。",
    "similarity": "规格未给相似度度量与话题模型，MERGE_SIM/CONFLICT_SIM/GROUND_MIN 均按语义估计。",
    "type_mapping": "规格未给内容类型判定规则。带『可能/大约』的 AI 陈述，我主要用 authority=model_inferred 表达不确定，内容类型按语义域给 stable/preference/event；另注明可判 tentative→discard 的读法。",
    "no_candidate": "问句、寒暄、纯情绪、反事实假设是否产出候选规格未定义；我判 0 条并标 ambiguous。",
    "status_map": "route→status 严格按对照表：write/merge→active，review→pending，conflict→conflict，discard→discarded，reject→rejected。"
  },
  "cases": [
    {"id": cid, "confidence": conf, "ambiguity": amb, "derivation": der}
    for (cid, conf, amb, der) in CASES
  ]
}

# sanity
assert len(out["cases"]) == 64, len(out["cases"])
total = sum(len(c["derivation"]) for c in out["cases"])
cand_total = sum(
    sum(d.get("candidates", 0) for d in c["derivation"]) for c in out["cases"]
)

path = os.path.join(ROOT, "v5_independent_expectations.json")
with open(path, "w", encoding="utf-8") as f:
    json.dump(out, f, ensure_ascii=False, indent=2)

print("wrote", path)
print("cases:", len(out["cases"]))
print("derivation items:", total)
print("candidate total (sum of candidates fields):", cand_total)
