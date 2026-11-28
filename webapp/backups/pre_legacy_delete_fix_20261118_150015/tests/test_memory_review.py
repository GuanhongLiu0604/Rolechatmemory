"""Manual review contracts; tempdir only, no API or real books."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import memory_store as store


class MemoryReviewTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.patch = patch.object(store, 'DATA_DIR', Path(self.tmp.name))
        self.patch.start()
        self.addCleanup(self.tmp.cleanup)
        self.addCleanup(self.patch.stop)

    def seed(self, *records):
        store.save_memories('c', list(records))
        return store.book_revision('c')

    def record(self, text='我叫小明', **kw):
        return dict(id='candidate', text=text, status='pending', authority='ai_inferred',
                    source='ai_inferred', quote='真实来源消息', history=[], **kw)

    def act(self, action='confirm'):
        return store.review_memory('c', 'candidate', action, store.book_revision('c'))

    def rejected_unchanged(self, action='confirm', revision=None, memory_id='candidate'):
        path = store._path('c')
        before = path.read_bytes()
        revision = revision if revision is not None else store.book_revision('c')
        result = store.review_memory('c', memory_id, action, revision)
        self.assertFalse(result['ok'], result)
        self.assertEqual(before, path.read_bytes())
        return result

    def test_keep_is_not_confirmation(self):
        self.seed(self.record())
        self.assertTrue(self.act('keep')['ok'])
        m = store._read_memories('c')[0]
        self.assertEqual(m['status'], 'pending')
        self.assertEqual(m['authority'], 'ai_inferred')
        self.assertEqual(m['manual_review'][0]['action'], 'keep')
        self.assertEqual(store.get_active_memories('c'), [])

    def test_delete_is_auditable_and_repeat_rejected(self):
        c = self.record(); c['history'] = [{'text': '先前原文'}]
        self.seed(c)
        self.assertTrue(self.act('delete')['ok'])
        m = store._read_memories('c')[0]
        self.assertEqual(m['status'], 'deleted')
        self.assertEqual(m['quote'], c['quote'])
        self.assertEqual(m['history'], c['history'])
        self.rejected_unchanged('delete')

    def test_pending_confirmation_retains_source(self):
        self.seed(self.record())
        self.assertTrue(self.act()['ok'])
        m = store.get_active_memories('c')[0]
        self.assertEqual(m['authority'], 'user_confirmed')
        self.assertEqual(m['source'], 'ai_inferred')
        self.assertEqual(m['quote'], '真实来源消息')
        self.assertEqual(m['history'][0]['old_status'] if 'old_status' in m['history'][0] else m['history'][0]['status'], 'pending')
        self.rejected_unchanged()

    def test_conflict_confirmation_atomic_merge_history(self):
        old = dict(id='old', text='我叫小红', status='active', authority='user_stated', source='user_stated', quote='我原来叫小红', history=[])
        c = self.record(); c['status'] = 'conflict'
        self.seed(old, c)
        with patch.object(store, 'save_memories', wraps=store.save_memories) as save:
            result = self.act()
        self.assertTrue(result['ok'], result)
        self.assertEqual(save.call_count, 1)
        target, candidate = store._read_memories('c')
        self.assertEqual(target['text'], '我叫小明')
        self.assertEqual(target['authority'], 'user_confirmed')
        self.assertEqual(target['quote'], old['quote'])
        self.assertEqual(target['history'][0]['text'], old['text'])
        self.assertEqual(candidate['status'], 'superseded')
        self.assertEqual(candidate['superseded_by'], 'old')
        self.assertEqual(candidate['quote'], c['quote'])
        self.rejected_unchanged()

    def test_compound_unrelated_facts_preserved(self):
        old = dict(id='old', text='我叫小红，我住在北京，我喜欢喝咖啡', status='active', authority='user_stated')
        self.seed(old, self.record())
        result = self.act()
        self.assertTrue(result['ok'], result)
        target = store._read_memories('c')[0]
        self.assertIn('北京', target['text'])
        self.assertIn('咖啡', target['text'])
        self.assertEqual(target['history'][0]['text'], old['text'])

    def test_question_refused(self):
        self.seed(self.record('我叫小明吗？'))
        self.rejected_unchanged()

    def test_ambiguous_conflicts_refused(self):
        self.seed(dict(id='a', text='我叫小红', status='active', authority='user_stated'), dict(id='b', text='我叫小蓝', status='active', authority='user_stated'), self.record())
        self.rejected_unchanged()

    def test_duplicate_and_missing_id_refused(self):
        c = self.record()
        self.seed(c, c)
        self.rejected_unchanged()
        self.seed(c)
        self.rejected_unchanged(memory_id='absent')

    def test_stale_full_byte_revision_refused(self):
        revision = self.seed(self.record())
        path = store._path('c')
        path.write_bytes(path.read_bytes() + b'\n')
        self.assertNotEqual(store.book_revision('c'), revision)
        self.rejected_unchanged(revision=revision)

    def test_corrupt_book_refused(self):
        self.seed(self.record())
        store._path('c').write_text('{broken', encoding='utf-8')
        self.rejected_unchanged(revision='old')
        with self.assertRaises(ValueError):
            store.book_revision('c')

    def test_mixed_decisions_refuse_whole_operation(self):
        self.seed(self.record('我叫小明，我是学生'))
        decisions = store.gate.gate('我叫小明，我是学生', [], authority='user_confirmed')
        from dataclasses import replace
        decisions[-1] = replace(decisions[-1], route='review', status='pending')
        with patch.object(store.gate, 'gate', return_value=decisions):
            self.rejected_unchanged()

    def test_legacy_confirmation_does_not_invent_quote(self):
        self.seed({'id': 'candidate', 'text': '我叫小明'})
        self.assertTrue(self.act()['ok'])
        m = store._read_memories('c')[0]
        self.assertNotIn('quote', m)
        self.assertEqual(m['source'], 'legacy_unreviewed')
        self.assertNotIn('quote', m['history'][0])

    def test_retired_merge_target_is_not_revived(self):
        old = dict(id='old', text='我叫小明', status='deleted', authority='user_stated')
        self.seed(old, self.record())
        self.rejected_unchanged()

    def test_untouched_legacy_not_migrated(self):
        legacy = {'text': '今天下雨了', 'custom': 123}
        self.seed(legacy, self.record())
        self.assertTrue(self.act()['ok'])
        self.assertEqual(store._read_memories('c')[0], legacy)


if __name__ == '__main__':
    unittest.main()
