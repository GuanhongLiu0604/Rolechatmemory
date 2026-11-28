# 角色聊天（DeepSeek + 可查看长期记忆）

一个能真实聊天的角色聊天界面：加载角色卡，调用 DeepSeek 生成回复，右侧可查看长期记忆。

当前是实验基线：

- **全量写入**：每条用户消息都写入长期记忆；
- **简单召回**：最近 8 条记忆注入 system prompt；
- **不做写入门控**，**不做来源标识**。

## 运行

```bash
cd /Users/leoliu/501/GensokyoAI
.venv/bin/streamlit run webapp/app.py
```

API key 已放在 `.streamlit/secrets.toml`（已加入 `.gitignore`）：

```toml
GENSOKYOAI_API_KEY = "sk-..."
```

## 当前功能

- 角色卡加载（雾雨魔理沙 / 博丽灵梦）；
- **上传角色卡 / 世界书**：侧栏「上传角色卡 / 世界书」按钮
  - 角色卡：YAML / JSON，兼容 `name`、`system_prompt`、`description`、`personality`、`scenario`、`greeting`、`first_mes`、`mes_example`；
  - 世界书：TXT / MD / JSON / YAML，JSON world info 的 `entries` 会自动拼接；
  - 上传后默认使用上传的角色卡，世界书会拼进 system prompt；可一键移除；
- DeepSeek `deepseek-chat` 流式回复，保留最近 16 条上下文；
- 右侧长期记忆面板（只读）：显示轮次、时间、记忆内容；
- 隐藏 / 显示记忆面板；
- 清空对话（不影响记忆）、清空记忆（不可恢复）；
- 记忆按角色分别存到 `webapp/data/memory_<角色>.json`（已 gitignore）；
- 上传内容存在 `webapp/uploads/`（已 gitignore）。

## 还没做

- 记忆写入门控（哪些该记、哪些不该记）；
- 来源标识（轮次、说话人、原文引用）；
- 确认 / 纠正 / 删除单条记忆；
- 流式输出。

## 文件

- `app.py`：当前聊天 + 记忆面板
- `memory_store.py`：JSON 记忆存储（全量写入）
- `app_memory_backup.py`：之前带门控/来源的审计界面备份
- `style.css`：设计 token 与样式
- `preview.png`：界面截图
