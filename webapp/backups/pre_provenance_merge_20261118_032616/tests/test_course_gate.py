"""课程演示版固定验收；只检验声明保留的基本能力，不代表开放域准确率。"""
import copy
import unittest
import gate as G
from tests import run_cases


def memory(text, identity="m_001", status="active", authority="user_stated"):
    return {"id": identity, "text": text, "status": status, "authority": authority}


def simulate(texts, seeds=None):
    return run_cases.simulate({"seed_memories": seeds or [], "messages": [x if isinstance(x, dict) else {"text": x} for x in texts]})


def active(book):
    return [m for m in book if m.get("status") == "active"]


class CourseGateTests(unittest.TestCase):
    def test_user_fact_and_name_not_age(self):
        _, book, warnings = simulate(["我叫张三。"])
        self.assertEqual(warnings, [])
        self.assertTrue(any("张三" in m["text"] for m in active(book)))
        self.assertNotEqual(G._extract_slots("我叫张三").get("年龄"), "3")

    def test_filler_and_question_do_not_write(self):
        _, book, warnings = simulate(["嗯嗯", "你叫什么名字？"])
        self.assertEqual(book, [])
        self.assertEqual(warnings, [])

    def test_exact_duplicate_merges(self):
        _, book, warnings = simulate(["我喜欢徒步。"], [memory("我喜欢徒步")])
        self.assertEqual(len(active(book)), 1)
        self.assertEqual(warnings, [])

    def test_same_turn_duplicate_resolves_temporary_target(self):
        _, book, warnings = simulate(["我叫刘冠宏，我叫刘冠宏。"])
        self.assertEqual(len(active(book)), 1)
        self.assertEqual(warnings, [])

    def test_name_correction_has_history(self):
        _, book, warnings = simulate(["我叫王小明。"], [memory("我叫刘冠宏")])
        self.assertEqual(warnings, [])
        self.assertEqual(book[0]["text"], "我叫王小明")
        self.assertEqual(book[0]["history"][0]["text"], "我叫刘冠宏")

    def test_age_correction(self):
        _, book, warnings = simulate(["我今年26岁。"], [memory("我今年25岁")])
        self.assertEqual(warnings, [])
        self.assertEqual(G._extract_slots(book[0]["text"]).get("年龄"), "26")

    def test_home_correction(self):
        _, book, warnings = simulate(["我现在住在上海。"], [memory("我住在杭州")])
        self.assertEqual(warnings, [])
        self.assertTrue("上海" in book[0]["text"] and "杭州" not in book[0]["text"])

    def test_partial_profile_update_keeps_name_and_age(self):
        _, book, warnings = simulate(["我现在住在上海。"], [memory("我叫李明，我今年25岁，我住在杭州")])
        self.assertEqual(warnings, [])
        self.assertTrue(any(all(word in m["text"] for word in ["李明", "25岁", "上海"]) for m in active(book)), book)

    def test_friend_home_does_not_replace_self_home(self):
        original = memory("我住在杭州")
        _, book, warnings = simulate(["我朋友住在北京。"], [original])
        self.assertEqual(warnings, [])
        self.assertEqual(next(m for m in book if m.get("id") == "m_001"), original)

    def test_machine_sources_never_activate(self):
        for source in ["model_inferred", "system_summary"]:
            with self.subTest(source=source):
                _, book, warnings = simulate([{"text": "我住在北京", "authority": source}], [memory("我住在杭州")])
                self.assertEqual(warnings, [])
                self.assertEqual([m["text"] for m in active(book)], ["我住在杭州"])
                self.assertTrue(all(m.get("authority") in G.USER_SOURCES for m in active(book)))

    def test_exact_user_confirmation_updates_pending_source(self):
        _, book, warnings = simulate([{"text": "我喜欢徒步", "authority": "user_confirmed"}], [memory("我喜欢徒步", status="pending", authority="model_inferred")])
        self.assertEqual(warnings, [])
        self.assertEqual(len(active(book)), 1)
        self.assertEqual(active(book)[0]["authority"], "user_confirmed")

    def test_hypothetical_comma_scope_does_not_activate(self):
        _, book, warnings = simulate(["假设我住在北京，我已经退休了。"])
        self.assertEqual(warnings, [])
        self.assertEqual(active(book), [])

    def test_meta_clarification_keeps_original_facts(self):
        for message in ["我没有确认搬到北京。", "我没有更改住址。"]:
            with self.subTest(message=message):
                _, book, warnings = simulate([message], [memory("我住在杭州")])
                self.assertEqual(warnings, [])
                self.assertTrue(any(m["text"] == "我住在杭州" for m in active(book)), book)

    def test_one_coffee_episode_keeps_habit(self):
        _, book, warnings = simulate(["我今天没喝咖啡。"], [memory("我每天早上喝咖啡")])
        self.assertEqual(warnings, [])
        self.assertTrue(any(m["text"] == "我每天早上喝咖啡" for m in active(book)), book)

    def test_ambiguous_idless_target_fails_closed(self):
        book = [{"text": "我住在杭州"}, {"text": "我住在杭州"}]
        d = G.Decision(text="我住在上海", route="merge", status="active", reason="target probe", target_text="我住在杭州")
        self.assertIsNone(G.resolve_merge_target(book, d))

    def test_gate_does_not_mutate_caller_book(self):
        book = [memory("我住在杭州")]
        before = copy.deepcopy(book)
        G.gate("我现在住在上海", book)
        self.assertEqual(book, before)


if __name__ == "__main__":
    unittest.main()
