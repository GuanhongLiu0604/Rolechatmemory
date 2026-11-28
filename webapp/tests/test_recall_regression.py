"""已观察到的真实失败回归；只用临时数据与模拟API，不宣称模型回答正确率。"""
import copy
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import gate
import memory_store as S

ROOT = Path(__file__).resolve().parents[1]
CORE = ['我叫林舟', '我今年25岁', '我现在住在深圳', '我喜欢喝咖啡', '我喜欢徒步']
NOISE = ['晚上好，魔理沙', '我又来了', '你研究魔法熬夜的时候，一般靠什么保持清醒', '你觉得旅行时带什么最实用', '你给我推荐一种适合带出门的普通点心吧，别带魔法效果', '不记得的就直说，别临时编一种魔法饮料糊弄我']

def record(text, index, **kwargs):
    return {'id': f'r{index}', 'text': text, 'status': 'active', 'authority': 'user_stated', 'created_at': f'2026-11-18T03:{index:02d}:00+08:00', **kwargs}

class RecallRegressionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        p = patch.object(S, 'DATA_DIR', Path(self.tmp.name))
        p.start()
        self.addCleanup(p.stop)
        self.character = '召回测试'

    def test_early_core_facts_survive_twenty_recent_events(self):
        book = [record(t, i) for i,t in enumerate(CORE)]
        book += [record(f'最近在整理第{i}个搬家纸箱', i+5) for i in range(20)]
        S.save_memories(self.character, book)
        selected = S.get_active_memories(self.character, 8)
        self.assertLessEqual(len(selected), 8)
        self.assertTrue(set(CORE).issubset({m['text'] for m in selected}))

    def test_updated_home_in_original_position_is_recalled(self):
        book = [record('我住在香港', 0)] + [record(f'最近在整理第{i}个纸箱', i+1) for i in range(18)]
        S.save_memories(self.character, book)
        S.process_message(self.character, '我现在住在深圳', 20)
        selected = [m['text'] for m in S.get_active_memories(self.character)]
        self.assertIn('我现在住在深圳', selected)
        self.assertNotIn('我住在香港', selected)
        self.assertEqual(S.load_memories(self.character)[0]['history'][-1]['text'], '我住在香港')

    def test_high_priority_machine_or_pending_never_recalled(self):
        book = [record('我叫错误名字', 0, authority='model_inferred'), record('我今年99岁', 1, status='pending'), record('我住在错误城市', 2, status='conflict'), record('我叫林舟', 3)]
        S.save_memories(self.character, book)
        self.assertEqual([m['text'] for m in S.get_active_memories(self.character)], ['我叫林舟'])

    def test_obvious_chatter_questions_requests_do_not_write(self):
        for text in NOISE:
            with self.subTest(text=text):
                self.assertTrue(all(d.route not in ('write', 'merge') for d in S.process_message(self.character, text, 1)))
        self.assertEqual(S.load_memories(self.character), [])

    def test_old_chatter_filtered_without_deleting_or_migrating(self):
        book = [record(t, i) for i,t in enumerate(CORE + NOISE)]
        S.save_memories(self.character, book)
        path = S._path(self.character)
        before = path.read_bytes()
        selected = {m['text'] for m in S.get_active_memories(self.character)}
        self.assertTrue(set(CORE).issubset(selected))
        self.assertTrue(selected.isdisjoint(NOISE))
        self.assertEqual(before, path.read_bytes())

    def test_preference_is_not_reversed_by_one_coffee_episode(self):
        S.process_message(self.character, '我喜欢喝咖啡', 1)
        S.process_message(self.character, '我今天没喝咖啡，晚上想早点睡', 2)
        self.assertIn('我喜欢喝咖啡', [m['text'] for m in S.get_active_memories(self.character)])

    def test_core_facts_not_misclassified_as_chatter(self):
        for i, text in enumerate(CORE):
            with self.subTest(text=text):
                self.assertTrue(any(d.route in ('write', 'merge') for d in S.process_message(self.character, text, i)))

class FreshChatPromptRegressionTests(unittest.TestCase):
    def test_ten_turns_clear_chat_then_two_memory_questions(self):
        from streamlit.testing.v1 import AppTest
        import streamlit as st
        calls = []
        def create(**kwargs):
            calls.append(copy.deepcopy(kwargs))
            return iter([SimpleNamespace(choices=[SimpleNamespace(delta=SimpleNamespace(content='收到。'))])])
        client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
        messages = ['晚上好，魔理沙。我叫林舟。第一次来你的魔法店，你这里有不会突然爆炸的饮料吗？', '我今年25岁。我住在香港。今天下班回来有点累，就想找你聊一会儿。', '我喜欢喝咖啡。你研究魔法熬夜的时候，一般靠什么保持清醒？', '我喜欢徒步。周末出去走走，比一直坐在电脑前舒服多了。魔法森林适合散步吗？', '我今天没喝咖啡，晚上想早点睡。你可别拿什么提神药水来招待我啊。', '我朋友住在北京。最近他一直邀请我过去玩，你觉得旅行时带什么最实用？扫帚不算，我不会骑。', '假设我住在魔法森林，我每天可能都得担心蘑菇会不会自己走进家里。', '哈哈哈，好吧。那我暂时还是老老实实当个普通人。', '我现在住在深圳。最近刚搬过来，东西还没收拾完，感觉搬家比你整理魔法书还麻烦。', '工作还没稳定下来，周末倒想找条路线出去走走。等我把箱子收拾完，你给我推荐一种适合带出门的普通点心吧，别带魔法效果。']
        with tempfile.TemporaryDirectory() as tmp, patch.object(S, 'DATA_DIR', Path(tmp)), patch.dict('os.environ', {'DEEPSEEK_API_KEY': 'recall-regression-offline-only'}), patch('openai.OpenAI', return_value=client):
            st.cache_resource.clear()
            app = AppTest.from_file(str(ROOT/'app.py'), default_timeout=20)
            app.session_state['authed'] = True
            app.run()
            def send(text):
                app.text_input[0].input(text)
                next(b for b in app.button if b.label == '发送').click().run()
                self.assertEqual(len(app.exception), 0)
            for message in messages:
                send(message)
            app.button(key='confirm_clear_chat').click().run()
            self.assertEqual(len(app.session_state['chat']), 1)
            for question in ['魔理沙，我又来了。你还记得我叫什么、今年多大、现在住哪里吗？', '那你还记得我喜欢喝什么、周末喜欢做什么吗？不记得的就直说，别临时编一种魔法饮料糊弄我。']:
                send(question)
                prompt = calls[-1]['messages'][0]['content']
                for fact in CORE:
                    self.assertIn('- '+fact, prompt)
                self.assertNotIn('- 我住在香港', prompt)
                self.assertNotIn('- 你觉得旅行时带什么最实用', prompt)
            self.assertEqual(len(calls), 12)
            # 第一条追问的短期上下文只有欢迎语和追问，不含前十轮；事实来自长期记忆。
            self.assertEqual(len(calls[-2]['messages']), 3)
            st.cache_resource.clear()

if __name__ == '__main__':
    unittest.main()
