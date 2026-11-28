# gate.py v2 审核与测试报告

- 被测对象：`webapp/gate.py` v2，SHA-256 `649c5c6e…8f76d7`（与委托方给的一致）
- 旧版备份：`webapp/gate_v1_backup.py`，SHA-256 `74ca18b8…8f48f5`（与我上一轮测的 v1 一致）
- v2 数据集：`tests/gate_cases_v2.json`（56 cases / 71 decisions）→ **56/56 通过**（我独立复跑确认）
- 本次新增数据集：`tests/gate_cases_v3.json`（105 cases / 122 decisions = v2 全部 56 条原样保留 + 新增 49 条）
- v3 运行结果：**97/105 通过（92.4%）**；新增的 49 条里 **41 通过 / 8 失败（83.7%）**
- 失败归因：**(a) gate.py 实现问题 7 条；(b) 我的预期不合理 1 条**
- 执行命令：`/Users/leoliu/501/GensokyoAI/.venv/bin/python tests/run_cases.py tests/gate_cases_v3.json`
- `gate.py` 全程只读，未修改。

---

## 一、任务一：4 条修订的审核

### 审核方法（避免“看结果反推”）

1. 先读 v2 源码，把 v2 的路由顺序与四条新规则手写下来；
2. 用 v1 数据集跑 v2 gate：**52/56 通过，失败的恰好是 R03、B01、B04、MT08 这 4 条**——说明 v2 只在这 4 条上改变了行为，其余 52 条预期没有被“顺手改绿”；
3. 对这 4 条，先从 v2 文档规则独立推出应该是什么结果，再和委托方修订后的 expected 对照；
4. 另跑 v2 数据集，确认 56/56。

结论：**4 条修订全部正当，没有一条是“改测试让自己变绿”**。但有 1 条（B04）验证不完整，4 条都存在文档一致性问题（见 1.5）。

### 1.1 R03 — `model_inferred` 不再能靠 merge 变 active → **修订正当**

- v1 预期：`merge/active`；v2 预期：`review/pending`。
- v2 事实：`gate_one` 把权威检查提到合并之前，`model_inferred`（0.4 < 0.6）直接走 `review/pending`，reason 也写明来源不足。我实测 v2 数据集该条通过。
- 判定依据：这正是 v2 文件头规则 1（“权威门槛被 merge 绕过”）要修的行为，也与 v1 文件头的关键约定“模型猜的必须进 review”一致。v1 的预期是**按 v1 当时给定的路由顺序**推出来的（我 v1 的 rationale 里已注明这是“设计层漏洞”），所以这次不是“我原来算错了”，而是**规格被修订了**。作为 v2 预期，它是对的。
- 附带成本（不构成否定）：对一个**已经 active** 的事实做 AI 复述，现在会新插入一条 pending 副本。实测 R03 跑完本子为 `m_001 active` + `m_002 pending`（同文），审计面板上会出现一条需要人工清理的幽灵 pending。建议后续在 `gate_one` 里识别“目标已 active 且内容相同/不冲突”时返回 no-op 或 merge（不降级），而不是新建 pending。

### 1.2 B01 — 正反问“是不是”被识别 → **修订正当**

- v1 预期：`write/active`；v2 预期：`reject/rejected`。
- v2 事实：`is_question` 增加 `_Q_A_NOT_A`（是不是/有没有/要不要…），“我是不是该养猫”命中正反问 → `structure=0.15`，证据 `0.5*0.15+0.5*0.80=0.475 < 0.6` → `reject`。
- 判定：符合 v2 规则 3，也符合“问句不是陈述、不该进记忆”的设计目标。v1 的 write 是我当时按“黑名单没收录”推出来的缺陷行为，改成 reject 是正确方向。正当。

### 1.3 B04 — 同句内顺序处理 → **修订方向正当，但验证不完整（有保留）**

- v1 预期：`write, write`；v2 预期：`write, merge`。
- v2 事实：`gate()` 在 working 副本里顺序处理，第二条候选看到第一条的临时结果，相似度 1.0、目标 active、不矛盾 → reaffirm/merge。决策层的 `write, merge` 是正确的。
- **保留意见**：第二条 merge 的 `target_id` 是 `tmp_0`——`gate()` 内部 working 副本的临时 id。调用方拿到的本子里该条记录的 id 是 `m_001`（由调用方分配），于是**按 `target_id` 落库时找不到 `tmp_0`，merge 的文本更新被静默丢弃**。执行脚本实际打印了：

  ```
  WARN B04: merge 的 target_id='tmp_0' 在本子里找不到，这条候选会被静默丢弃
  ```

  我在 v3 补了 `PROTO01`（“我叫刘冠宏。我叫刘冠宏啊”）把这个问题放大：预期 `write, merge`，实际决策确实是 `write, merge`，但本子最终仍是“我叫刘冠宏”，**“啊”这个更新丢了**。
- 判定：**修订本身不是作弊**（v2 的行为确实如此，且方向正确），但这条 case 只证明了“决策层去重”，没有证明“落库层去重”。如果论文里把它当成“同句重复只写一条”的证据，会站不住。建议二选一：让 `gate()` 暴露可解析的临时 id（或接受回调在内部落库），或者让测试额外断言“merge 目标可解析且本子只有一条”。**预期不需要改**；要补的是协议。

### 1.4 MT08 — 遍历所有够近的旧记忆判矛盾 → **修订正当**

- v1 预期：`write, conflict, merge`；v2 预期：`write, conflict, conflict`。
- v2 事实：`contradicted` 改成遍历所有 `sim>=0.6` 的旧记忆。第 3 轮“我不喜欢猫啊”与 m_002（conflict，同极性，sim 0.909）不矛盾，但与 m_001（active，反极性，sim 0.727）矛盾 → 走 conflict，target 为 m_001；m_002 保持 conflict。实测通过。
- 判定：符合 v2 规则 4，也修掉了我 v1 标注的“只判 best_mem、真矛盾被静默绕过”。正当。附带成本：conflict 行会继续堆积（每说一次矛盾的话就多一条 conflict），m_002/m_003 内容几乎相同。不构成否定，但审计面板会更吵。

### 1.5 审核中发现的数据集/脚本卫生问题（不是行为作弊，但必须修）

这四条修订的**行为**是对的，但配套文档没有同步，严格审计时会被误读：

1. **4 条修订的 `rationale` 仍在论证 v1 预期**。例如 R03 的 rationale 写“问题四在问题五之前，所以…merge/active”，而它的 expected 已经是 `review/pending`；B01 的 rationale 写“按规格实现必然得到 write”，expected 却是 reject；B04 写“两条都 write”，expected 是 write+merge；MT08 写“按当前规格…merge”，expected 是 conflict。`revisions` 字段补了说明，但**同一对象里的 expected 与 rationale 自相矛盾**，未来的读者/审稿人看到 rationale 会以为数据错了。建议重写这 4 条 rationale（保留 `revisions` 作为历史）。
2. **v2 顶层 `spec_snapshot.route_order` 仍是 v1 顺序**（conflict→merge→review），没有写 v2 的“权威检查前置 / reaffirm / 全量矛盾 / pending 转正 / conflict 冻结”。这会让 R03 的修订看起来违反数据集自己声明的规格。v3 里我已把顶层规格改成 v2。
3. **`run_cases.py` 默认路径仍是 `gate_cases_v1.json`**。现在直接跑 `python tests/run_cases.py` 会得到 52/56（4 条“失败”），看起来像回归，实际是拿旧预期测新 gate。建议默认改成 v2 或 v3，或强制传路径。
4. **`run_cases.py` 的模块 docstring 还是 v1 的**（“merge 更新 text（demo 里不改进 status）”），但代码已按 `status_after` 更新；文档与实现不一致。
5. **脚本对“merge 目标找不到”只 warning、不 fail**。B04 就是在有 warning 的情况下判 PASS。建议把这类落库失败升级为失败（或至少在通过统计里单列），否则“决策正确”会掩盖“存储动作没发生”。

**任务一的最终回答**：4 条修订均正当，我认可的 v2 预期与修订一致（R03=`review/pending`，B01=`reject/rejected`，B04=`write,merge`，MT08=`write,conflict,conflict`）；唯一需要补的是 B04 的 target_id 契约与落库断言，而不是改预期。

---

## 二、任务二：新增测试（`tests/gate_cases_v3.json`）

- v3 = v2 的 56 条**逐字保留**（校验：`v3[:56] == v2`）+ 新增 49 条。
- 新增 case 的 expected **在运行前**按 v2 文档规则独立推导；运行后只对失败做归因，**没有为通过而改预期**。
- 顶层 `spec_snapshot` 更新为 v2 顺序（含 `OBJECT_SIM`、`status_after` 契约），并附 `audit_notes` 说明 4 条修订的 rationale 仍描述 v1。

| 组 | case 数 | 覆盖内容 | 失败 |
|---|---|---|---|
| `slots` 槽位冲突 | 13 | 名字/住址/年龄/工作/学校；同槽同值、同槽异值、不同槽位；伪槽位（叫…过来）；中文数字年龄；昵称 | 4 |
| `preference` 偏好对象 | 7 | 对象相同/不同、猫/猫咪、热咖啡/冰咖啡（对象相似度 0.667 边界）、爱/不爱 | 0 |
| `pending` 转正 | 5 | 用户亲口复述、AI 再复述、system_summary 复述、user_confirmed、细微变体 | 1 |
| `reaffirm` 重申优先 | 4 | 偏好/住址的 active 重申 vs conflict；重申 conflict 一侧；active vs pending 干扰 | 0 |
| `no-thaw` conflict 永不解冻 | 4 | 原样重复、近似重复、user_confirmed 重复、同句重复两次 | 0 |
| `negation` 多重否定 | 4 | 2 个否定（两种基线）、3 个否定、4 个否定 | 1 |
| `question` 问句边界 | 11 | 几/几十/几点（句尾+句中）/来着/哪儿/哪怕/bare 哪/什么/呢/吗 | 2 |
| `protocol` 句内合并 target | 1 | write→merge 的 target_id 可解析性 | 0（但落库告警） |
| 合计新增 | **49** | | **8** |

新增 49 条共 51 条候选判决；v3 全量 105 条 / 122 条判决。

---

## 三、任务三：v2 运行结果与失败归因

### 3.1 总览

| 指标 | 数值 |
|---|---|
| v2 数据集（56 cases / 71 decisions） | 56/56（100%） |
| v3 全量（105 cases / 122 decisions） | **97/105（92.4%）；114/122（93.4%）** |
| 新增 49 cases / 51 decisions | 41/49（83.7%）；43/51（84.3%） |
| 失败 | 8 条：SL01、SL03、SL05、SL07、PD03、DN04、Q07、Q08 |
| 归因 (a) | **7 条**（SL01、SL03、SL05、SL07、PD03、Q07、Q08） |
| 归因 (b) | **1 条**（DN04） |

v2 数据集 56/56 通过只说明“与 v2 自身行为一致”；新增规则一上强度就露出 8 条，其中 7 条是实现与 v2 自己声明的规则不符。

### 3.2 失败明细

#### SL01 — 名字槽位不同值没有判冲突

- 输入：`我叫王小明`；seed：`我叫刘冠宏`（active）
- 预期：`conflict/conflict`（同槽位“名字”，值 刘冠宏 vs 王小明）
- 实际：`write/active`（Decision.similarity 为 0.000，表示没有一条达到 0.6 的候选）
- 为什么不同：v2 先筛 `sim>=CONFLICT_SIM(0.6)` 的候选，再在这些候选上调 `is_contradiction`；两句整句相似度只有 0.40，槽位规则根本没被调用。v2 声明的是“同槽位不同值即冲突”，没有“整句要先够像”的前提。
- **归因：(a)**。槽位冲突被整句字符相似度短路，而“换了名字”恰恰是最需要冲突检测的场景。后果：同一个人两个名字都 active。

#### SL05 — 住址槽位不同值（整句相似度 0.50）没有判冲突

- 输入：`我住在乌鲁木齐`；seed：`我住在杭州`（active）
- 预期：`conflict/conflict`；实际：`write/active`（Decision.similarity 0.000，两句实际相似度 0.50）
- 为什么不同：同 SL01，0.50 < 0.6，槽位比较未发生。
- **归因：(a)**。同一根因，换成长住址更明显。

#### SL07 — 中文数字年龄被当成“重申”，静默改写

- 输入：`我今年二十六岁`；seed：`我今年二十五岁`（active）
- 预期：`conflict/conflict`（同槽位“年龄”，25 vs 26）
- 实际：`merge/active`，`similarity=0.857`，reason“是在重申已经生效的说法，更新那一条”
- 为什么不同：年龄槽位正则只匹配 `\d{1,3}`，中文数字抽不出槽位；`is_contradiction` 落到极性层（0=0）判“不矛盾”；相似度 0.857 ≥ MERGE_SIM，且目标 active，于是先命中 **reaffirm** → merge/active。年龄从 25 被改成 26，没有任何冲突记录。
- **归因：(a)**。这是最危险的一条：不是漏判，而是把矛盾错误地当成重申并**静默覆盖**，直接破坏“可审计”。v2 文件头说槽位覆盖“名字/住址/年龄/工作/学校”，中文数字是中文用户的常见写法，属于覆盖缺口。

#### SL03 — 伪槽位“叫…过来”被判成名字冲突

- 输入：`我叫刘冠宏过来`；seed：`我叫刘冠宏`（active）
- 预期：`write/active`（这是“叫某人过来”的动作句，不是自我介绍）
- 实际：`conflict/conflict`，`similarity=0.833`，reason“跟本子上「我叫刘冠宏」说法相反”
- 为什么不同：名字正则 `我(?:…|叫)([^，。！？\s]{1,10})` 把“叫”后面整段都当名字值，seed 值“刘冠宏”，本句值“刘冠宏过来”，同槽位不同值 → 冲突。正则缺少“叫…过来/叫…来”这类动词用法判断。
- **归因：(a)**。与 SL02 成对：SL02（“我叫他过来”）通过只是因为整句相似度 0.40 没进槽位比较，是**侥幸通过**；把动作句写得更像名字，就会误报。

#### PD03 — system_summary 把 pending 转正，reason 还谎称“用户亲口说的”

- 输入：`我养了一只猫`（system_summary）；seed：`我养了一只猫`（pending，model_inferred）
- 预期：`review/pending`（v2 规则原文：pending 被**用户亲口**复述才转正；system_summary 是系统总结，不是用户）
- 实际：`merge/active`，`authority=system_summary(0.7)`，reason“这次是用户亲口说的，把那条转正”
- 为什么不同：pending 分支只检查 `authority_score >= 0.6`（0.7 过线），没有区分**来源类型**；`system_summary` 于是获得了“用户背书”的效力。reason 文本还把来源说成“用户亲口说的”，与实际 authority 不符。
- **归因：(a)**。这是权限/溯源层的问题：谁点头了没有被建模，审计日志还会给出错误理由。对比 PD02（AI 复述不转正）与 PD04（user_confirmed 转正）可以看出，实现把“权威分够高”近似成“用户本人”。

#### Q07 — “哪怕”被句首“哪”误判成问句

- 输入：`哪怕下雨我也要去`
- 预期：`write/active`（让步连词，整句是陈述）
- 实际：`reject/rejected`，证据 0.475
- 为什么不同：`_Q_HEAD` 用 `core.startswith("哪")` 判句首疑问词，“哪怕”被当成疑问词“哪”；问句使 `structure_score` 硬压到 0.15，证据跌到 0.475。
- **归因：(a)**。模式匹配没有词边界，把连词“哪怕”吃掉。后果：一句有信息量的陈述被永久丢弃（v2 规则 3 本来要修的就是这类误杀）。

#### Q08 — 口语省略的句尾“哪”没被判成问句，问句被写成住址事实

- 输入：`我住在哪`
- 预期：`reject/rejected`（Where do I live，是问句）
- 实际：`write/active`，证据 0.750，类型 stable，抽出住址槽位值“哪”
- 为什么不同：`_Q_TAIL_WORD` 只收“哪儿/哪里”，不收单独的“哪”；`_Q_HEAD` 只看句首。于是 `is_question=False`，且“我住”命中 stable → 把问句记成住址。
- **归因：(a)**。问句规则的缺口方向与 Q07 相反：一个误杀、一个漏杀，说明白名单式匹配仍然脆弱。

#### DN04 — 四重否定与三重否定的同义句被判成相反（归因 b）

- 输入：`我不是不喜欢也不是讨厌香菜`；seed：`我不喜欢也不讨厌香菜`（active）
- 预期：`merge/active`（两句语义都是“既不喜欢也不讨厌”，中性）
- 实际：`conflict/conflict`，`similarity=0.870`
- 为什么不同：v2 的 `_polarity` 数否定词奇偶。seed“不喜欢…不讨厌”= 不、不、讨厌 = 3 个 → 极性 1；输入“不是不喜欢…也不是讨厌”= 不、不、不、讨厌 = 4 个 → 极性 0。奇偶不同 → 判相反。
- **归因：(b)**。v2 文档明确写了“数否定词个数取奇偶”，按该规则 3 vs 4 就是相反；我的预期要求的是**语义等价**（两句都是中性），比规格更严。按纪律保留原预期、归因 (b)。但这条同时说明奇偶模型不看否定辖域：在混合结构（不喜欢也不讨厌、不是不喜欢也不是讨厌）里，多一个“也不是”就能把语义翻转成冲突。写论文时应作为已知误差列出。

### 3.3 归因统计

| 归因 | 条数 | case |
|---|---|---|
| (a) 实现与 v2 声明规则不符 | 7 | SL01、SL03、SL05、SL07、PD03、Q07、Q08 |
| (b) 我的预期不合理（设计允许该结果） | 1 | DN04 |

### 3.4 通过但值得记录（通过 ≠ 没问题）

| case | 现象 |
|---|---|
| SL02 | “我叫他过来”通过是因为整句相似度 0.40 没进槽位比较；槽位正则实际抽出了 (名字,他过来)，属侥幸 |
| SL12 | 同槽位同值（我叫刘冠宏 / 我的名字是刘冠宏）相似度 0.615：不冲突，也不合并 → 重复写入 |
| SL13 | 昵称“冠宏”按字面规则判冲突；语义上应合并。槽位值用精确字符串相等 |
| PF02 | “热咖啡 / 冰咖啡”对象相似度 0.667 ≥ 0.5 → 判同一对象 → 冲突；阈值 0.5 偏低 |
| PD01/PD02 | pending 转正/复述没有任何去重：AI 复述一次就多一条 pending（PD02 跑完有两条同文 pending） |
| R03 | 已 active 的事实被 AI 复述 → 新增一条幽灵 pending（active + pending 同文） |
| CF01/CF02/CF04 | conflict 永不解冻做到了，但每次复述都新增一条 pending，冲突行/待办行会堆积 |
| MT08 | 同一矛盾会生成多条 conflict（m_002、m_003 近似重复） |
| Q10 | “我还在上学呢”语义是陈述，但句尾“呢”一律判问句 → reject（规则的残余误杀） |
| B04/PROTO01 | 句内 merge 的 target_id 是 `tmp_0`，外部不可解析，更新静默丢失（见 1.3） |

---

## 四、我认为 v2 仍然最脆弱的 3 个地方

### 1. 槽位/实体层：规则只写在“整句够像”的候选里，且抽取正则过粗

- 漏判：`我叫王小明`、`我住在乌鲁木齐` 因整句相似度低于 0.6，槽位规则根本没跑（SL01、SL05）→ 同一个人两个名字/两个住址都 active。
- 误判：中文数字年龄抽不出槽位，矛盾被 reaffirm 成“重申”并静默覆盖（SL07）；“叫…过来”被当名字（SL03）；昵称被当不同值（SL13）。
- 根因：v2 把 `is_contradiction` 挂在 `sim>=CONFLICT_SIM` 的集合上，而槽位冲突恰恰会让整句相似度下降；槽位抽取又只有 5 条正则、值用精确字符串比较。**这是当前最危险的一层，因为它直接篡改身份事实且不产生任何 conflict 记录。**

### 2. pending 转正：用“权威分”代替“来源类型”，没人记录到底是谁点的头

- PD03：`system_summary(0.7)` 把 AI 猜的 pending 转成 active，reason 还写成“这次是用户亲口说的”。v2 规则说的是“用户亲口”，实现只判断 `authority_score >= 0.6`。
- 连带：AI 复述、用户复述都没有去重，pending 会重复堆积（PD02）；已 active 的事实被 AI 复述会生成幽灵 pending（R03）。
- 这直接击中“可审计”的核心：**审计需要的是“谁确认的”这一事实，而不是一个 0.7 的分数**。建议给 Decision 增加 `provenance`/`confirmed_by` 字段，并规定只有 user_stated/user_confirmed 能解冻 pending。

### 3. 句内 merge 的 target_id 契约：内部临时 id 泄漏给调用方，更新会静默丢失

- B04/PROTO01：第二条候选 merge 的 `target_id` 是 `tmp_0`（working 副本内部 id），调用方本子里是 `m_001`，按 id 落库找不到 → merge 的文本更新丢弃。脚本只打印 warning，B04 依然判 PASS。
- 同一问题会影响任何“同一句里先说 A、再补充 A”的场景（`我叫刘冠宏。我叫刘冠宏啊` 的“啊”丢了）。决策层看起来对，存储层没执行，审计链在这里断开。
- 建议：`gate()` 返回的临时条目应带调用方可解析的 id，或改成回调式落库（判决即写入 working 与外部同一套 id）；测试也应断言“merge 目标存在”。

**其他值得记录（不占前三）**：极性奇偶不看否定辖域（DN04；混合否定可翻语义）；问句匹配仍是无词边界白名单（Q07 误杀、Q08 漏杀、Q10 残余误杀）；difflib 长度敏感导致同义改写重复入库（SL12）；conflict/pending 行会堆积（MT08、CF 系列）。

---

## 五、复现、文件与局限

### 复现

```bash
# v2 数据集（56/56）
/Users/leoliu/501/GensokyoAI/.venv/bin/python tests/run_cases.py tests/gate_cases_v2.json

# v3 数据集（97/105，8 条失败）
/Users/leoliu/501/GensokyoAI/.venv/bin/python tests/run_cases.py tests/gate_cases_v3.json
```

退出码：v3 为 1（有失败），符合预期；v2 为 0。

### 交付文件

- `tests/gate_cases_v3.json` — v2 超集（105 cases / 122 decisions），新增 49 条，含 `group` 与 v2 `spec_snapshot`
- `tests/report_v2.md` — 本报告
- 本轮未修改 `gate.py`、`gate_cases_v2.json`、`run_cases.py`

### 局限

- 断言仍只覆盖 `route` / `status`；`text`、`target_id`、`status_after`、落库后的本子状态只看诊断信息，不作为失败条件。B04/PROTO01 的问题正是靠诊断告警发现的，建议下一版把它们升级为断言。
- 新增负例里有几条（SL02、SL12、SL13、PF02、Q10）是“按规则预期、通过”但语义上仍有争议，已在 3.4 列出；它们不是失败，但写论文时应作为误差来源说明。
- 槽位/问句/否定都只测了当前词表覆盖的边界，未做随机/对抗生成；中文数字、方言、省略句的覆盖面仍有限。
- v2 的 `demo()` 已按 `status_after` 更新目标状态，与 `gate_one` 契约一致；但 demo 脚本只用 user_stated，未覆盖 pending 转正/conflict 冻结的界面展示，UI 侧状态契约未单独验证。
