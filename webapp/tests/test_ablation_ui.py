"""Bounded offline AppTest coverage; all books live in a temporary directory."""
from pathlib import Path
from types import SimpleNamespace
import os
import tempfile
import unittest
from unittest.mock import patch

from streamlit.testing.v1 import AppTest
import memory_store
import memory_view
from ablation_config import make_config

ROOT = Path(__file__).resolve().parents[1]


class AblationUITests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.env = patch.dict(os.environ, {'APP_PASSWORD': '', 'DEEPSEEK_API_KEY': 'offline-test-key'})
        self.env.start()
        self.data = patch.object(memory_store, 'DATA_DIR', Path(self.tmp.name))
        self.data.start()
        self.client = patch('openai.OpenAI')
        self.api = self.client.start()
        self.addCleanup(patch.stopall)

    def app(self):
        app = AppTest.from_file(str(ROOT / 'app.py'), default_timeout=15).run()
        self.assertEqual(len(app.exception), 0)
        return app

    def click(self, app, label):
        next(b for b in app.button if b.label == label).click().run()
        self.assertEqual(len(app.exception), 0)
        return app

    def test_formal_default_forces_both_modules(self):
        app = self.app()
        self.assertFalse(app.toggle(key='ablation_experiment').value)
        self.assertTrue(app.toggle(key='ablation_gate').disabled)
        self.assertTrue(app.toggle(key='ablation_provenance').disabled)
        self.click(app, '全关基线')
        app.toggle(key='ablation_experiment').set_value(False).run()
        self.assertEqual(app.session_state['chat_context'][1:], (False, 'g1p1'))
        self.api.assert_not_called()

    def test_four_shortcuts_apply_effective_flags_without_api(self):
        app = self.app()
        role = app.session_state['character']
        for gate in (False, True):
            for provenance in (False, True):
                book = make_config(True, gate, provenance).book_key(role)
                memory_store.save_memories(book, [{'id':'candidate', 'text':'实验待审', 'status':'conflict', 'authority':'user_stated'}])
        before = {p.name:p.read_bytes() for p in Path(self.tmp.name).iterdir()}
        for label, code in [('全关基线','g0p0'), ('仅门控','g1p0'), ('仅来源','g0p1'), ('完整系统','g1p1')]:
            self.click(app, label)
            self.assertTrue(app.toggle(key='ablation_experiment').value)
            self.assertEqual(app.session_state['chat_context'][1:], (True, code))
            self.assertEqual(app.toggle(key='ablation_gate').value, code[1] == '1')
            self.assertEqual(app.toggle(key='ablation_provenance').value, code[3] == '1')
            for action in ('保留待审', '确认采用', '删除候选', '确认删除候选'):
                self.assertNotIn(action, [b.label for b in app.button])
            self.assertTrue(any('实验组只读，避免人工审核影响对照' in c.value for c in app.caption))
        self.api.assert_not_called()
        self.assertEqual(before, {p.name:p.read_bytes() for p in Path(self.tmp.name).iterdir()})

    def test_switch_resets_short_term_and_keeps_books_isolated(self):
        app = self.app()
        role = app.session_state['character']
        book = make_config(True, False, False).book_key(role)
        memory_store.save_memories(role, [{'id':'formal','text':'正式独有','status':'active'}])
        memory_store.save_memories(book, [{'id':'experiment','text':'实验独有','status':'active'}])
        before = {p.name:p.read_bytes() for p in Path(self.tmp.name).iterdir()}
        old_scroll = app.session_state['scroll_session']
        app.session_state['chat'] = [{'role':'user','content':'不应跨组'}]
        app.session_state['pending'] = True
        app.session_state['last_request_context'] = {'character':role,'secret':'旧审计'}
        self.click(app, '全关基线')
        self.assertFalse(app.session_state['pending'])
        self.assertNotIn('last_request_context', app.session_state)
        self.assertNotEqual(old_scroll, app.session_state['scroll_session'])
        self.assertNotIn('不应跨组', str(app.session_state['chat']))
        rendered = '\n'.join(m.value for m in app.markdown)
        self.assertIn('实验独有', rendered)
        self.assertNotIn('正式独有', rendered)
        self.assertEqual(before, {p.name:p.read_bytes() for p in Path(self.tmp.name).iterdir()})
        self.api.assert_not_called()

    def test_role_switch_clears_pending_audit_and_preserves_greeting(self):
        app = self.app()
        app.session_state['pending'] = True
        app.session_state['last_request_context'] = {'old':True}
        old_scroll = app.session_state['scroll_session']
        role = next(x for x in app.selectbox(key='character').options if x != app.session_state['character'])
        app.selectbox(key='character').select(role).run()
        self.assertEqual(len(app.exception), 0)
        self.assertFalse(app.session_state['pending'])
        self.assertNotIn('last_request_context', app.session_state)
        self.assertNotEqual(old_scroll, app.session_state['scroll_session'])
        self.assertEqual(len(app.session_state['chat']), 1)
        self.assertEqual(app.session_state['chat'][0]['role'], 'assistant')
        self.api.assert_not_called()

    def test_source_off_hides_evidence_but_preserves_review(self):
        record = {'id':'candidate','status':'conflict','authority':'user_stated','text':'正文保留',
                  'quote':'独有引用','scores':{'evidence':9},'reason':'证据理由',
                  'history':[{'text':'独有历史'}],'superseded_text':'业务旧值'}
        card = memory_view.memory_card(record, compact=True, show_provenance=False)
        for value in ('独有引用','独有历史','用户亲口说的','mem-src','mem-scores','来源与门控详情','证据理由'):
            self.assertNotIn(value, card)
        for value in ('正文保留','业务旧值','有矛盾'):
            self.assertIn(value, card)
        memory_store.save_memories('测试来源关闭', [record])
        app = AppTest.from_string('import memory_store, memory_view\nmemory_view.render_panel(memory_store.load_memories("测试来源关闭"), character="测试来源关闭", show_provenance=False)').run()
        self.assertEqual(len(app.exception), 0)
        self.assertIn('确认采用', [b.label for b in app.button])
        self.assertTrue(any('来源证据记录/展示已关闭' in c.value for c in app.caption))

    def test_mock_request_keeps_real_role_and_writes_only_experiment_book(self):
        app = self.app()
        self.click(app, '仅门控')
        role = app.session_state['character']
        chunk = SimpleNamespace(choices=[SimpleNamespace(delta=SimpleNamespace(content='模拟回复'))])
        captured = []
        def create(**kwargs):
            captured.append(kwargs)
            return iter([chunk])
        fake = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
        # The function is recreated by AppTest; intercept its OpenAI factory without test hooks.
        self.api.return_value = fake
        app.session_state['chat'].append({'role':'user','content':'我叫测试小明'})
        app.session_state['pending'] = True
        app.run()
        self.assertEqual(len(app.exception), 0)
        audit = app.session_state['last_request_context']
        self.assertEqual(audit['character'], role)
        self.assertEqual(audit['ablation'], make_config(True, True, False).as_dict())
        self.assertEqual(audit['request_state'], 'completed')
        self.assertEqual(len(captured), 1)
        self.assertEqual(captured[0]['messages'][-1], {'role':'user', 'content':'我叫测试小明'})
        self.assertEqual(captured[0]['temperature'], 0.85)
        from chat_context import _digest
        self.assertEqual(audit['messages_sha256'], _digest(captured[0]['messages']))
        self.assertNotIn('__ablation_', str(captured[0]['messages']))
        self.assertTrue(memory_store.load_memories(make_config(True, True, False).book_key(role)))
        self.assertEqual(memory_store.load_memories(role), [])


if __name__ == '__main__':
    unittest.main()
