"""世界书归属与实际请求快照，均使用离线模拟。"""
import copy
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import chat_context as C
import memory_store as S

CARD = {'name': '魔理沙', 'system_prompt': '你是魔理沙。', 'greeting': '你好'}
WORLD = 'EVA世界：第3新东京市。'
MEMORY = [{'id': 'm1', 'text': '我住在深圳', 'authority': 'user_stated', 'status': 'active'}]
ROOT = Path(__file__).resolve().parents[1]

class ContextUnitTests(unittest.TestCase):
    def test_unbound_legacy_world_is_excluded(self):
        messages, audit = C.build_request_context('魔理沙', CARD, MEMORY, WORLD, None, [])
        self.assertNotIn(WORLD, messages[0]['content'])
        self.assertFalse(audit['world_included'])
        self.assertIn('未绑定', audit['world_status'])

    def test_matching_explicit_binding_is_included(self):
        binding = C.bind_world('魔理沙', CARD, WORLD)
        world, reason = C.resolve_world('魔理沙', CARD, WORLD, binding)
        self.assertEqual(world, WORLD)
        # 上传后_load_world会strip，不能因末尾换行把有效绑定误判为不匹配。
        self.assertEqual(C.resolve_world('魔理沙', CARD, WORLD, C.bind_world('魔理沙', CARD, WORLD+'\n'))[0], WORLD)

    def test_binding_not_shared_between_characters(self):
        binding = C.bind_world('明日香', CARD, WORLD)
        self.assertEqual(C.resolve_world('魔理沙', CARD, WORLD, binding)[0], '')

    def test_changed_card_or_world_invalidates_binding(self):
        binding = C.bind_world('魔理沙', CARD, WORLD)
        changed = {**CARD, 'system_prompt': '新卡'}
        self.assertEqual(C.resolve_world('魔理沙', changed, WORLD, binding)[0], '')
        self.assertEqual(C.resolve_world('魔理沙', CARD, WORLD+'不同', binding)[0], '')

    def test_user_fact_boundary_is_explicit(self):
        messages, audit = C.build_request_context('魔理沙', CARD, MEMORY, WORLD, C.bind_world('魔理沙', CARD, WORLD), [])
        text = messages[0]['content']
        self.assertIn('- 我住在深圳', text)
        self.assertIn('不是用户现实资料', text)
        self.assertIn('不得用虚构世界', text)
        self.assertIn('不要为维持角色口吻假装忘记', text)

    def test_audit_is_snapshot_of_exact_payload(self):
        memories = copy.deepcopy(MEMORY)
        messages, audit = C.build_request_context('魔理沙', CARD, memories, '', None, [{'role': 'user', 'content': '我住哪里？'}])
        self.assertEqual(audit['messages_sha256'], C._digest(messages))
        memories[0]['text'] = '随后改变'
        self.assertEqual(audit['memories'][0]['text'], '我住在深圳')
        self.assertEqual(audit['request_state'], 'prepared')

class ContextAppTests(unittest.TestCase):
    def run_scenario(self, fail=False):
        from streamlit.testing.v1 import AppTest
        import streamlit as st
        calls = []
        def create(**kwargs):
            calls.append(copy.deepcopy(kwargs))
            if fail:
                raise RuntimeError('offline deliberate failure')
            return iter([SimpleNamespace(choices=[SimpleNamespace(delta=SimpleNamespace(content='收到。'))])])
        client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
        original_read, original_exists = Path.read_text, Path.exists
        targets = {str(ROOT/'uploads/world.txt'): WORLD}
        hidden = {str(ROOT/'uploads/card.json'), str(ROOT/'uploads/world_binding.json')}
        def read(path, *args, **kwargs):
            return targets[str(path)] if str(path) in targets else original_read(path, *args, **kwargs)
        def exists(path):
            if str(path) in targets: return True
            if str(path) in hidden: return False
            return original_exists(path)
        with tempfile.TemporaryDirectory() as tmp, patch.object(S, 'DATA_DIR', Path(tmp)), patch.dict('os.environ', {'DEEPSEEK_API_KEY': 'context-offline-only-key'}), patch('openai.OpenAI', return_value=client), patch.object(Path, 'read_text', read), patch.object(Path, 'exists', exists):
            st.cache_resource.clear()
            app = AppTest.from_file(str(ROOT/'app.py'), default_timeout=20)
            app.session_state['authed'] = True
            app.session_state['character'] = '雾雨魔理沙'
            S.process_message('雾雨魔理沙', '我住在深圳', 1)
            app.run()
            self.assertEqual(len(app.exception), 0)
            self.assertNotIn('last_request_context', app.session_state)
            app.text_input[0].input('我现在住在哪里？')
            next(b for b in app.button if b.label == '发送').click().run()
            self.assertEqual(len(app.exception), 0)
            self.assertEqual(len(calls), 1)
            self.assertNotIn(WORLD, calls[0]['messages'][0]['content'])
            self.assertIn('- 我住在深圳', calls[0]['messages'][0]['content'])
            audit = app.session_state['last_request_context']
            self.assertEqual(audit['messages_sha256'], C._digest(calls[0]['messages']))
            self.assertFalse(audit['world_included'])
            self.assertEqual(audit['request_state'], 'failed' if fail else 'completed')
            self.assertEqual(audit['memories'][0]['text'], '我住在深圳')
            self.assertTrue(any(e.label == '本轮实际注入（只读）' for e in app.expander))
            displayed = [json.loads(j.value) if isinstance(j.value, str) else j.value for j in app.json]
            self.assertIn(audit, displayed)  # 完整比对实际显示快照，兼容JSON的Unicode转义。
            app.button(key='confirm_clear_chat').click().run()
            self.assertNotIn('last_request_context', app.session_state)
            st.cache_resource.clear()

    def test_live_request_payload_matches_visible_snapshot(self):
        self.run_scenario()

    def test_failed_api_request_not_displayed_as_completed(self):
        self.run_scenario(fail=True)

if __name__ == '__main__':
    unittest.main()
