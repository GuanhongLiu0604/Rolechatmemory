# 独立门控与模拟存储契约（未接入主程序）

此文档记录现有实现，不宣布整体验收通过。验证入口：`python -m tests.validate_gate`。

## 基本约定

- `gate(message, memories, authority)` 返回有序 Decision 列表，不直接修改调用者的 memories。
- `Decision.text` 是候选文本。仅当 route=merge 且 replace_text=True 时，使用 `storage_text if storage_text is not None else text` 更新目标；storage_text 可能保留复合active记录中本轮未更正的事实。
- write：新增active记录。review/conflict：新增pending/conflict记录，不进入有效对话上下文。reject/discard：不新增记录。
- 按返回顺序应用判决；同轮后续候选可能引用此前新增记录。
- status_after / authority_after 是更新目标的指令，不是仅供展示的字段。
- superseded_text 非None代表更正：模拟存储在替换前记录原text/status/authority和轮次。

## 临时ID

同轮新增记录在gate工作副本里使用 `__tmp_...` ID。模拟存储使用它自己的ID。

gate工作副本、模拟存储和demo统一使用resolve_merge_target。真实ID须唯一命中；无ID或本批临时ID未命中时，仅在原target_text唯一匹配时兜底。重复ID、零条或多条文本命中都不能任取第一条；模拟存储报落库告警，check_case将其判为失败。无ID的合法输入也不得按None==None匹配第一条记录。

这不是最终数据库身份协议；后续正式接入时宜提供明确的批次ID→永久ID映射，不能复制一个“随便按文本取第一条”的实现。

## 弱推断与部分确认

- 有限关联命中不等于事实为真，更不授权active/merge/conflict。
- 机器推断的unsupported_additions和support_rules必须随pending记录保存，不能只显示在一次性日志里。
- 带unsupported_additions的pending记录，部分重述不能整体转正：原pending保留，用户明确的新自述另行写入。
- 完整明确确认后可以转正，并将unsupported_additions清空；自动识别只覆盖有限句式，不是通用中文确认理解。
- 机器pending不能为另一条机器推断提供用户证据；机器冲突证据和grounding仅使用active用户来源记录。

## 当前局限

- 原v4/v5多数只断言路由/状态，没有完整最终本子断言；其通过数不能称为语义准确率。
- 临时ID的文本兜底、复杂复句的主体与时态、重复待确认记录合并仍有局限。
- 规则v3及确认保护已接受独立复核；修复短句确认漏识别和可选增强标记失真后规则为v4。后续结论以gate_remaining_review.md和最新验证记录为准。
- 不应依据本文直接集成主程序；本阶段仍是独立模块开发。
