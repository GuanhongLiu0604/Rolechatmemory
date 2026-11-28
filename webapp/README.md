# Web prototype

Streamlit interface for the Rolechatmemory long-term memory prototype.

## Run

From the repository root:

```bash
pip install -r requirements.txt
pip install streamlit openai
streamlit run webapp/app.py
```

Create `.streamlit/secrets.toml` locally with the API key. This file is ignored
by Git:

```toml
GENSOKYOAI_API_KEY = "your-key-here"
```

## Current behaviour

- Loads a character card and a worldbook in the sidebar;
- streams replies from a DeepSeek/OpenAI-compatible model;
- stores memories per character as JSON;
- runs a rule-based write gate before storing a fact;
- records provenance: original user wording, source category, decision and
  scores, status and replacement history;
- shows active, pending, conflict, discarded and rejected records in the memory
  panel;
- keeps each character's memories and worldbook isolated;
- supports clearing the conversation without deleting memories, and clearing
  memories separately.

The gate routes are:

```text
write   merge   review   conflict   discard   reject
```

See `COURSE_GATE.md` and `PROVENANCE_MERGE.md` for the design notes.

## Main files

```text
app.py             Streamlit chat UI and memory panel
gate.py            rule-based write gate and merge/conflict logic
memory_store.py    per-character JSON storage and provenance fields
memory_view.py     memory-panel rendering
style.css          UI tokens and styles
```

Runtime data is written under:

```text
webapp/data/memory_<character>.json
webapp/uploads/
```

Both are ignored by Git. Do not commit API keys, chat histories or uploaded
personal files.
