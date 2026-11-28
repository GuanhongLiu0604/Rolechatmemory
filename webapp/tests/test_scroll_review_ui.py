"""Offline UI tests: no model calls or real data writes."""
from pathlib import Path
import unittest
from unittest.mock import patch
from streamlit.testing.v1 import AppTest
import memory_store

ROOT = Path(__file__).resolve().parents[1]
PANEL = '''
import memory_view
memory_view.render_panel([
 {"id":"candidate", "text":"我住在北京", "status":"conflict", "authority":"user_stated"},
 {"id":"active", "text":"我叫小明", "status":"active", "authority":"user_stated"},
 {"id":"gone", "text":"历史候选", "status":"deleted"},
], character="测试角色")
'''


class ReviewUITests(unittest.TestCase):
    def setUp(self):
        self.revision = patch.object(memory_store, 'book_revision', return_value='render-revision', create=True).start()
        self.review = patch.object(memory_store, 'review_memory', return_value={'ok': True}, create=True).start()
        self.addCleanup(patch.stopall)

    def app(self):
        app = AppTest.from_string(PANEL).run()
        self.assertEqual(len(app.exception), 0)
        return app

    def button(self, app, label):
        return next(button for button in app.button if button.label == label)

    def test_only_candidate_gets_review_controls_and_render_does_not_write(self):
        app = self.app()
        self.assertEqual(sum(b.label == '保留待审' for b in app.button), 1)
        self.assertEqual(sum(b.label == '确认采用' for b in app.button), 1)
        self.assertTrue(any('处理记录' in e.label for e in app.expander))
        self.review.assert_not_called()

    def test_keep_passes_revision_from_render_not_callback_time(self):
        app = self.app()
        self.revision.return_value = 'changed-after-render'
        self.button(app, '保留待审').click().run()
        self.review.assert_called_once_with('测试角色', 'candidate', 'keep', expected_revision='render-revision')
        self.assertTrue(any('仍不参与召回' in s.value for s in app.success))

    def test_delete_requires_second_confirmation(self):
        app = self.app()
        self.button(app, '删除候选').click().run()
        self.review.assert_not_called()
        self.button(app, '确认删除候选').click().run()
        self.review.assert_called_once_with('测试角色', 'candidate', 'delete', expected_revision='render-revision')

    def test_stale_error_survives_rerun(self):
        self.review.return_value = {'ok': False, 'error': '版本已变化，请刷新后重试'}
        app = self.app()
        self.button(app, '确认采用').click().run()
        app.run()
        self.assertTrue(any('版本已变化' in e.value for e in app.error))

    def test_delete_confirmation_hides_conflicting_primary_actions(self):
        app = self.app()
        self.button(app, '删除候选').click().run()
        labels = [b.label for b in app.button]
        self.assertIn('确认删除候选', labels)
        self.assertIn('取消删除', labels)
        for label in ('保留待审', '确认采用', '删除候选'):
            self.assertNotIn(label, labels)
        self.review.assert_not_called()

    def test_scroll_boundaries_have_no_page_fallback(self):
        source = (ROOT / 'app.py').read_text()
        css = (ROOT / 'style.css').read_text()
        self.assertIn('key="chat_scroll"', source)
        self.assertIn('key="memory_scroll"', source)
        self.assertNotIn('doc.scrollingElement', source)
        self.assertNotIn('window.scroll', source)
        self.assertNotIn(':has(.chat-wrap)', css)
        self.assertIn('state.bottom ? box.scrollHeight : state.top', source)


class RealReviewIntegrationTests(unittest.TestCase):
    def test_stale_delete_refuses_inline_then_fresh_retry_succeeds(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp, patch.object(memory_store, 'DATA_DIR', Path(tmp)):
            memory_store.save_memories('过期删除', [{'id':'retry', 'text':'旧候选', 'history':[]}])
            app = AppTest.from_string('import memory_store, memory_view\nmemory_view.render_panel(memory_store.load_memories("过期删除"), character="过期删除")').run()
            next(b for b in app.button if b.label == '删除候选').click().run()
            book = memory_store._read_memories('过期删除')
            book[0]['reason'] = '模拟其他审核导致版本改变'
            memory_store.save_memories('过期删除', book)
            before = memory_store._path('过期删除').read_bytes()
            next(b for b in app.button if b.label == '确认删除候选').click().run()
            self.assertEqual(memory_store._path('过期删除').read_bytes(), before)
            self.assertNotIn('确认删除候选', [b.label for b in app.button])
            self.assertTrue(any('记忆已更新' in e.value for e in app.expander[0].error))
            next(b for b in app.button if b.label == '删除候选').click().run()
            next(b for b in app.button if b.label == '确认删除候选').click().run()
            self.assertEqual(len(app.exception), 0)
            self.assertEqual(memory_store.load_memories('过期删除')[0]['status'], 'deleted')
            self.assertNotIn('删除候选', [b.label for b in app.button])

    def test_legacy_deleted_and_superseded_states_survive_read_view(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp, patch.object(memory_store, 'DATA_DIR', Path(tmp)):
            records = [{'id':status, 'text':'旧记录', 'status':status} for status in ('deleted', 'superseded')]
            memory_store.save_memories('旧状态', records)
            path = memory_store._path('旧状态')
            before = path.read_bytes()
            self.assertEqual([m['status'] for m in memory_store.load_memories('旧状态')], ['deleted','superseded'])
            self.assertEqual(memory_store.get_active_memories('旧状态'), [])
            self.assertEqual(path.read_bytes(), before)

    def test_delete_legacy_without_authority_disappears_after_second_click(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp, patch.object(memory_store, 'DATA_DIR', Path(tmp)):
            memory_store.save_memories('旧删除', [{'id':'legacy-delete','text':'旧版候选','source':'user_stated','history':[]}])
            app = AppTest.from_string('import memory_store, memory_view\nmemory_view.render_panel(memory_store.load_memories("旧删除"), character="旧删除")').run()
            next(b for b in app.button if b.label == '删除候选').click().run()
            next(b for b in app.button if b.label == '确认删除候选').click().run()
            self.assertEqual(len(app.exception), 0)
            self.assertEqual(memory_store._read_memories('旧删除')[0]['status'], 'deleted')
            self.assertNotIn('确认删除候选', [b.label for b in app.button])
            self.assertNotIn('删除候选', [b.label for b in app.button])
            self.assertTrue(any(e.label == '处理记录（1）' for e in app.expander))
            self.assertTrue(any('逻辑删除' in e.value for e in app.success))

    def test_buttons_apply_real_storage_in_temporary_book(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp, patch.object(memory_store, 'DATA_DIR', Path(tmp)):
            memory_store.process_message('审核集成', '我住在北京', 1)
            book = memory_store.load_memories('审核集成')
            book.append({'id':'candidate-real', 'text':'我住在上海', 'status':'conflict',
                         'authority':'user_stated', 'source':'user_stated', 'history':[]})
            memory_store.save_memories('审核集成', book)
            app = AppTest.from_string('import memory_store, memory_view\nmemory_view.render_panel(memory_store.load_memories("审核集成"), character="审核集成")').run()
            next(b for b in app.button if b.label == '保留待审').click().run()
            self.assertFalse(any('上海' in m['text'] for m in memory_store.get_active_memories('审核集成')))
            next(b for b in app.button if b.label == '确认采用').click().run()
            self.assertEqual(len(app.exception), 0)
            active = memory_store.get_active_memories('审核集成')
            self.assertTrue(any('上海' in m['text'] and m['authority']=='user_confirmed' for m in active))
            self.assertFalse(any('北京' in m['text'] for m in active))
            book = memory_store.load_memories('审核集成')
            book.append({'id':'delete-real', 'text':'我住在广州', 'status':'conflict',
                         'authority':'user_stated', 'source':'user_stated', 'history':[]})
            memory_store.save_memories('审核集成', book)
            app.run()
            next(b for b in app.button if b.label == '删除候选').click().run()
            self.assertEqual(next(m for m in memory_store.load_memories('审核集成') if m['id']=='delete-real')['status'], 'conflict')
            next(b for b in app.button if b.label == '确认删除候选').click().run()
            self.assertEqual(len(app.exception), 0)
            deleted = next(m for m in memory_store.load_memories('审核集成') if m['id']=='delete-real')
            self.assertEqual(deleted['status'], 'deleted')
            self.assertEqual(deleted['manual_review'][-1]['action'], 'delete')
            self.assertTrue(any('上海' in m['text'] for m in memory_store.get_active_memories('审核集成')))


if __name__ == '__main__':
    unittest.main()
