"""多轮盲测中实际反例的最小化回归；不改原始96轮输入和检查点。"""
import unittest
from tests import run_cases
import gate


def seed(text, identity="seed"):
    return {"id": identity, "text": text, "status": "active", "authority": "user_stated"}


class MultiturnRepairTests(unittest.TestCase):
    def assert_preserved(self, original, message):
        _, book, warnings = run_cases.simulate({"seed_memories": [seed(original)], "messages": [{"text": message}]})
        self.assertEqual(warnings, [])
        self.assertTrue(any(item.get("text") == original and item.get("status") == "active" for item in book), book)

    def test_coffee_episode_does_not_replace_habit(self):
        self.assert_preserved("我每天早上喝咖啡。", "我今天没喝咖啡。")

    def test_denial_of_address_change_does_not_replace_address(self):
        self.assert_preserved("我住在杭州。", "我没有更改住址。")

    def test_weekend_definition_does_not_remove_weekend_rule(self):
        self.assert_preserved("我工作日早上喝咖啡，周末不喝咖啡", "我说的周末包括周六和周日。")

    def test_friend_identity_clarification_does_not_remove_home(self):
        self.assert_preserved("我朋友陈远住在苏州", "陈远是我的朋友，不是我的另一个名字。")

    def test_partial_confirmation_does_not_remove_unrelated_hobby(self):
        self.assert_preserved("我喜欢徒步。", "我只确认性格外向，喜欢组织聚会这点我还没有确认。")

    def test_explicit_weekday_habit_replaces_daily_rule_not_weekend_definition(self):
        _, book, warnings = run_cases.simulate({"seed_memories": [seed("我每天早上喝咖啡。")], "messages": [{"text": "我工作日早上喝咖啡，周末不喝咖啡。"}, {"text": "我说的周末包括周六和周日。"}]})
        self.assertEqual(warnings, [])
        active = [item["text"] for item in book if item.get("status") == "active"]
        self.assertNotIn("我每天早上喝咖啡。", active)
        self.assertTrue(any("工作日早上喝咖啡" in text and "周末不喝咖啡" in text for text in active))

    def test_relative_age_correction_keeps_new_fact_and_separates_self(self):
        seeds = [seed("我现在29岁。", "self"), seed("我妈妈现在56岁", "mother")]
        _, book, warnings = run_cases.simulate({"seed_memories": seeds, "messages": [{"text": "更正妈妈的年龄：我妈妈现在57岁，刚才56岁说错了。"}]})
        self.assertEqual(warnings, [])
        self.assertEqual(next(x for x in book if x.get("id") == "self"), seeds[0])
        self.assertEqual(next(x for x in book if x.get("id") == "mother")["text"], "我妈妈现在57岁")

    def test_denial_of_confirmation_does_not_assert_mentioned_destination(self):
        self.assert_preserved("我住在杭州。", "我没有确认搬到北京。")

    def test_named_friend_home_in_second_clause_does_not_change_self_home(self):
        self.assert_preserved("我住在杭州。", "我在上海工作，赵青住在北京。")

    def test_explanation_of_enrollment_does_not_erase_admission(self):
        self.assert_preserved("我已保研录取到浙江大学软件工程专业，但还没入学", "不要把录取写成已入学，我还没有入学。")

    def test_explicit_move_updates_all_duplicate_current_home_records(self):
        case = {"seed_memories": [seed("我叫许宁，我住在成都，我现在26岁", "profile")], "messages": [{"text": "姓名许宁和住址成都都没有变。"}, {"text": "我仍住在成都。"}, {"text": "我现在住在西安，不再住在成都。"}]}
        _, book, warnings = run_cases.simulate(case)
        self.assertEqual(warnings, [])
        active = [item["text"] for item in book if item.get("status") == "active"]
        for text in active:
            slots = gate._extract_slots(text)
            self.assertNotEqual(slots.get("住址"), "成都", text)
            self.assertNotEqual(slots.get("居住地"), "成都", text)
        self.assertTrue(any("许宁" in text and "26岁" in text for text in active))
        self.assertTrue(any("西安" in text for text in active))

    def test_simple_same_proposition_opposite_polarity_still_detected(self):
        self.assertTrue(gate.is_contradiction("我不养猫", "我养猫"))


if __name__ == "__main__":
    unittest.main()
