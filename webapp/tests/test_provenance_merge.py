"""组员来源模块的合并检查：临时数据，不调用模型。"""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import memory_store as S
import memory_view as V

class ProvenanceMergeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        p = patch.object(S, 'DATA_DIR', Path(self.tmp.name))
        p.start()
        self.addCleanup(p.stop)
        self.character = '来源测试'

    def test_full_message_quote_and_real_decision_scores(self):
        text = '我叫林舟。我喜欢喝咖啡。'
        decisions = S.process_message(self.character, text, 1)
        records = S.load_memories(self.character)
        self.assertEqual(len(records), 2)
        for memory, decision in zip(records, decisions):
            self.assertEqual(memory['quote'], text)
            self.assertEqual(memory['scores'], {'evidence': decision.evidence, 'type': decision.type_score, 'novelty': decision.novelty, 'authority': decision.authority_score})
            self.assertEqual(memory['reason'], decision.reason)

    def test_merge_keeps_previous_quote_and_latest_quote(self):
        S.process_message(self.character, '我叫林舟。', 1)
        S.process_message(self.character, '我叫李明。', 2)
        memory = S.load_memories(self.character)[0]
        self.assertEqual(memory['quote'], '我叫李明。')
        self.assertEqual(memory['history'][-1]['quote'], '我叫林舟。')
        self.assertEqual(memory['superseded_text'], '我叫林舟')
        self.assertIn('原文', V.memory_card(memory))
        self.assertIn('旧说法', V.memory_card(memory))

    def test_user_confirmation_preserves_original_source(self):
        S.process_message(self.character, '我喜欢徒步', 1, 'model_inferred')
        self.assertEqual(S.get_active_memories(self.character), [])
        S.process_message(self.character, '我喜欢徒步', 2, 'user_confirmed')
        memory = S.load_memories(self.character)[0]
        self.assertEqual(memory['source'], 'model_inferred')
        self.assertEqual(memory['authority'], 'user_confirmed')
        self.assertEqual(memory['history'][-1]['authority'], 'model_inferred')
        self.assertIn('用户确认过的', V.memory_card(memory))

    def test_old_quote_not_invented_or_migrated(self):
        path = S._path(self.character)
        path.write_text(json.dumps([{'text': '旧用户陈述'}]))
        before = path.read_bytes()
        memory = S.load_memories(self.character)[0]
        self.assertIsNone(memory['quote'])
        self.assertIsNone(memory['scores'])
        self.assertEqual(memory['authority'], 'legacy_unreviewed')
        self.assertNotIn('原文：', V.memory_card(memory))
        self.assertEqual(path.read_bytes(), before)

    def test_untrusted_fields_are_html_escaped(self):
        attack = '<script>alert(1)</script>'
        rendered = V.memory_card({'text': attack, 'status': attack, 'authority': attack, 'quote': attack, 'reason': attack, 'superseded_text': attack, 'turn': attack, 'scores': {'evidence': attack}})
        self.assertNotIn('<script>', rendered)
        self.assertIn('&lt;script&gt;', rendered)
        self.assertIn('unknown', rendered)

    def test_missing_source_not_claimed_as_user(self):
        rendered = V.memory_card({'text': '旧记录'})
        self.assertNotIn('用户亲口说的', rendered)
        self.assertNotIn('已记住', rendered)

    def test_existing_history_is_visible(self):
        rendered = V.memory_card({'text': '我住在深圳', 'status': 'active', 'authority': 'user_stated', 'history': [{'text': '我住在香港'}]})
        self.assertIn('我住在香港', rendered)

    def test_peer_authority_labels_reused(self):
        for authority, label in [('user_stated', '用户亲口说的'), ('user_confirmed', '用户确认过的'), ('system_summary', '系统总结的'), ('model_inferred', 'AI 自己猜的')]:
            self.assertIn(label, V.memory_card({'text': '候选', 'status': 'pending', 'authority': authority}))

if __name__ == '__main__':
    unittest.main()
