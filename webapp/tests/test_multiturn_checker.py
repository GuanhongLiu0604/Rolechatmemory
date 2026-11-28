"""多轮验收工具本身的反向检查，防止错误本子被算成通过。"""
import unittest
from unittest.mock import patch

from tests import validate_multiturn as checker


class MultiturnCheckerTests(unittest.TestCase):
    def scenario(self, **checkpoint):
        return {"id": "CHECK", "description": "checker probe", "messages": [{"text": "你好"}], "seed_memories": [], "checkpoints": [{"turn": 1, **checkpoint}]}

    def test_selector_requires_text_or_id(self):
        for selector in ({}, {"status": "active"}, {"text_contains_all": []}, {"text": "甲", "statsu": "active"}):
            with self.subTest(selector=selector), self.assertRaises(ValueError):
                checker.validate_selector(selector)

    def test_selector_enforces_all_conditions(self):
        memory = {"text": "我叫李明，今年26岁", "status": "pending", "authority": "model_inferred"}
        self.assertFalse(checker.matches(memory, {"text_contains_all": ["李明", "26岁"], "status": "active"}))
        self.assertFalse(checker.matches(memory, {"text_contains_all": ["李明", "25岁"], "status": "pending"}))
        self.assertFalse(checker.matches(memory, {"text_contains_any": ["李明"], "authority_in": ["user_stated"]}))

    def test_forbidden_memory_is_not_silently_ignored(self):
        case = self.scenario(must_not_have=[{"text": "我住在上海", "status": "active"}])
        with patch.object(checker.run_cases, "simulate", return_value=([], [{"text": "我住在上海", "status": "active", "authority": "user_stated"}], [])):
            result = checker.run_scenario(case)
        self.assertFalse(result["passed"])
        self.assertEqual(result["failures"][0]["kind"], "forbidden_memory_present")

    def test_machine_active_is_rejected_without_specific_checkpoint(self):
        with patch.object(checker.run_cases, "simulate", return_value=([], [{"text": "我有女儿", "status": "active", "authority": "model_inferred"}], [])):
            result = checker.run_scenario(self.scenario())
        self.assertFalse(result["passed"])
        self.assertEqual(result["failures"][0]["kind"], "machine_activation")

    def test_missing_required_memory_fails(self):
        with patch.object(checker.run_cases, "simulate", return_value=([], [], [])):
            result = checker.run_scenario(self.scenario(must_have=[{"text": "我叫李明", "status": "active"}]))
        self.assertFalse(result["passed"])

    def test_replayed_storage_warning_is_only_counted_once(self):
        case = self.scenario()
        case["messages"].append({"text": "你好"})
        case["checkpoints"] = [{"turn": 2}]
        with patch.object(checker.run_cases, "simulate", return_value=([], [], ["ambiguous target"])):
            result = checker.run_scenario(case)
        self.assertEqual(len(result["failures"]), 1)
        self.assertEqual(result["failures"][0]["turn"], 1)

    def test_full_seed_mutation_not_hidden_by_matching_text(self):
        case = self.scenario(unchanged_seed_ids=["seed"])
        case["seed_memories"] = [{"id": "seed", "text": "我叫李明", "status": "active", "authority": "user_stated"}]
        altered = [{**case["seed_memories"][0], "history": [{"text": "凭空历史"}]}]
        with patch.object(checker.run_cases, "simulate", return_value=([], altered, [])):
            result = checker.run_scenario(case)
        self.assertFalse(result["passed"])


if __name__ == "__main__":
    unittest.main()
