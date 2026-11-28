"""隔离临时目录的存储与Streamlit接入检查；不连接模型、不触碰真实聊天记忆。"""
import copy
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import gate
import memory_store as S

ROOT = Path(__file__).resolve().parents[1]

class StorageIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.patch = patch.object(S, 'DATA_DIR', Path(self.temp.name))
        self.patch.start()
        self.addCleanup(self.patch.stop)
        self.character = '课程测试'

    def test_write_merge_history_persist_and_recall(self):
        S.process_message(self.character, '我住在杭州', 1)
        S.process_message(self.character, '我住在上海', 2)
        book = S.load_memories(self.character)
        self.assertEqual(len(book), 1)
        self.assertIn('上海', book[0]['text'])
        self.assertEqual(book[0]['history'][0]['text'], '我住在杭州')
        self.assertEqual(book, S.get_active_memories(self.character))

    def test_same_turn_temporary_id_merge(self):
        S.process_message(self.character, '我叫刘冠宏，我叫刘冠宏', 1)
        self.assertEqual(len(S.load_memories(self.character)), 1)

    def test_pending_conflict_not_recalled_and_confirmation_source(self):
        S.process_message(self.character, '我喜欢徒步', 1, 'model_inferred')
        self.assertEqual(S.get_active_memories(self.character), [])
        S.process_message(self.character, '我喜欢徒步', 2, 'user_confirmed')
        confirmed = S.load_memories(self.character)[0]
        self.assertEqual(confirmed['authority'], 'user_confirmed')
        self.assertEqual(confirmed['source'], 'model_inferred')
        S.process_message(self.character, '我住在杭州', 3)
        S.process_message(self.character, '我住在北京', 4, 'system_summary')
        self.assertTrue(any(m['status'] == 'conflict' for m in S.load_memories(self.character)))
        self.assertFalse(any('北京' in m['text'] for m in S.get_active_memories(self.character)))

    def test_discard_and_reject_do_not_write(self):
        S.add_memory(self.character, '嗯嗯', 1)
        S.process_message(self.character, '假设我住在北京，我已经退休了', 2)
        self.assertEqual(list(Path(self.temp.name).iterdir()), [])

    def test_legacy_isolated_without_migration(self):
        old = [{'id': 'old', 'text': '旧版未经门控信息', 'turn': 0}]
        path = S._path(self.character)
        path.write_text(json.dumps(old, ensure_ascii=False))
        before = path.read_bytes()
        self.assertEqual(S.load_memories(self.character)[0]['status'], 'pending')
        self.assertEqual(S.get_active_memories(self.character), [])
        self.assertEqual(path.read_bytes(), before)
        S.process_message(self.character, '我住在杭州', 1)
        self.assertEqual(json.loads(path.read_text())[0], old[0])

    def test_corrupt_file_not_overwritten(self):
        path = S._path(self.character)
        path.write_text('{not json')
        before = path.read_bytes()
        with self.assertRaises(ValueError):
            S.process_message(self.character, '我住在杭州', 1)
        self.assertEqual(path.read_bytes(), before)

    def test_ambiguous_storage_merge_downgrades(self):
        d = gate.Decision('我住在上海', 'merge', 'active', 'probe', target_text='missing')
        with patch.object(gate, 'gate', return_value=[d]), self.assertWarns(RuntimeWarning):
            decisions = S.process_message(self.character, 'probe', 1)
        self.assertEqual(decisions[0].route, 'review')
        self.assertEqual(S.get_active_memories(self.character), [])

    def test_character_isolation(self):
        S.process_message('角色甲', '我住在杭州', 1)
        self.assertEqual(S.load_memories('角色乙'), [])

class StreamlitIntegrationTests(unittest.TestCase):
    def test_offline_chat_flow_and_filtered_prompt(self):
        from streamlit.testing.v1 import AppTest
        import streamlit as st
        calls = []
        def create(**kwargs):
            calls.append(copy.deepcopy(kwargs))
            return iter([SimpleNamespace(choices=[SimpleNamespace(delta=SimpleNamespace(content='收到。'))])])
        client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
        with tempfile.TemporaryDirectory() as tmp, patch.object(S, 'DATA_DIR', Path(tmp)), patch.dict('os.environ', {'DEEPSEEK_API_KEY': 'course-offline-integration-key'}), patch('openai.OpenAI', return_value=client):
            st.cache_resource.clear()
            app = AppTest.from_file(str(ROOT/'app.py'), default_timeout=20)
            app.session_state['authed'] = True
            app.run()
            self.assertEqual(len(app.exception), 0)
            character = app.selectbox[0].value
            S.process_message(character, '我喜欢徒步', 0, 'model_inferred')
            S.process_message(character, '我住在杭州', 0)
            S.process_message(character, '我住在北京', 0, 'model_inferred')
            for message in ['我叫张三', '我住在上海', '嗯嗯']:
                app.text_input[0].input(message)
                next(b for b in app.button if b.label == '发送').click().run()
                self.assertEqual(len(app.exception), 0)
            self.assertEqual(len(calls), 3)
            for call in calls:
                prompt = call['messages'][0]['content']
                self.assertNotIn('- 我喜欢徒步', prompt)
                self.assertNotIn('- 我住在北京', prompt)
            self.assertIn('- 我住在上海', calls[-1]['messages'][0]['content'])
            book = S.load_memories(character)
            self.assertFalse(any(m['text'] == '嗯嗯' for m in book))
            self.assertTrue(any(m['history'] and '上海' in m['text'] for m in book))
            self.assertTrue(any('待确认' in m.value for m in app.markdown))
            st.cache_resource.clear()

if __name__ == '__main__':
    unittest.main()
