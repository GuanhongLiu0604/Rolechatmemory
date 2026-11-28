"""针对 P0 修复后发现的边界问题做回归；不改动 v5 既有期望值。"""
from __future__ import annotations

import copy
import json
import sys
import unittest
from unittest.mock import patch
from pathlib import Path

WEBAPP = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(WEBAPP))

import gate  # noqa: E402
from tests import run_cases  # noqa: E402


def memory(text: str, *, status: str = "active", authority: str = "user_stated") -> dict:
    return {"id": "m_001", "text": text, "status": status, "authority": authority}


class GateRepairRegressionTests(unittest.TestCase):
    def test_name_change_after_comma_keeps_context_and_merges(self):
        text = "我现在改名字了，叫刘冠宇"
        self.assertEqual(gate.extract_candidates(text), [text])
        decision = gate.gate(text, [memory("我叫刘冠宏")])[0]
        self.assertEqual((decision.route, decision.status), ("merge", "active"))
        self.assertEqual(decision.superseded_text, "我叫刘冠宏")

    def test_destination_does_not_replace_residence(self):
        decision = gate.gate("我去上海旅游", [memory("我住在北京")])[0]
        self.assertEqual((decision.route, decision.status), ("write", "active"))
        self.assertIsNone(gate._extract_slots("我去上海旅游").get("居住地"))

    def test_new_residence_does_replace_old_residence(self):
        decision = gate.gate("我搬到上海了", [memory("我住在北京")])[0]
        self.assertEqual((decision.route, decision.status), ("merge", "active"))
        self.assertEqual(decision.superseded_text, "我住在北京")

    def test_omitted_subject_new_work_clause_is_separate(self):
        text = "我搬到成都了，在一家游戏公司做美术"
        self.assertEqual(
            gate.extract_candidates(text),
            ["我搬到成都了", "在一家游戏公司做美术"],
        )
        decisions = gate.gate(text, [memory("我住在杭州")])
        self.assertEqual(
            [(d.route, d.status) for d in decisions],
            [("merge", "active"), ("write", "active")],
        )

    def test_marital_negative_is_not_normalized_to_married(self):
        self.assertEqual(gate._extract_slots("我没结婚").get("婚姻"), "未婚")
        self.assertEqual(gate._extract_slots("我不打算结婚").get("婚姻"), None)
        decision = gate.gate("我没结婚", [memory("我已经结婚了")])[0]
        self.assertEqual((decision.route, decision.status), ("merge", "active"))

    def test_drinking_preference_is_not_drinking_status(self):
        self.assertIsNone(gate._extract_slots("我不喜欢喝酒").get("饮酒"))
        self.assertEqual(gate._extract_slots("我不喝酒").get("饮酒"), "不喝")

    def test_correction_colon_does_not_discard_corrected_fact(self):
        text = "我刚才说错了：我 26 岁"
        self.assertEqual(gate.extract_candidates(text), ["我刚才说错了", "我 26 岁"])
        decisions = gate.gate(text, [memory("我今年 25 岁")])
        self.assertEqual(
            [(d.route, d.status) for d in decisions],
            [("discard", "discarded"), ("merge", "active")],
        )

    def test_machine_inference_without_user_memory_is_discarded_by_approved_policy(self):
        decision = gate.gate(
            "用户喜欢户外运动",
            [],
            authority="model_inferred",
        )[0]
        self.assertEqual((decision.route, decision.status), ("discard", "discarded"))
        self.assertIn("没有用户亲口说过", decision.reason)

    def test_user_confirms_pending_fact_with_paraphrase(self):
        decisions = gate.gate(
            "对，我就住在杭州",
            [memory("用户住在杭州", status="pending", authority="system_summary")],
        )
        confirmation = decisions[-1]
        self.assertEqual((confirmation.route, confirmation.status), ("merge", "active"))
        self.assertEqual(confirmation.authority_after, "user_confirmed")

    def test_standalone_greeting_before_fact_is_not_a_candidate(self):
        self.assertEqual(gate.extract_candidates("你好，我叫李思远"), ["我叫李思远"])
        self.assertEqual(gate.extract_candidates("对，我就住在杭州"), ["我就住在杭州"])

    def test_multi_city_correction_leaves_only_new_residence_active(self):
        text = "我不在北京了，也没在上海，我搬去西安了"
        self.assertEqual(gate.extract_candidates(text), [text])
        case = {
            "messages": [{"text": text}],
            "seed_memories": [memory("我住在北京")],
        }
        actual, book, warnings = run_cases.simulate(case)
        self.assertEqual(warnings, [])
        self.assertEqual([r["decision"].route for r in actual], ["merge"])
        self.assertEqual([(m["text"], m["status"]) for m in book], [(text, "active")])

    def test_confirmed_pending_book_authority_is_not_machine(self):
        case = {
            "messages": [{"text": "我就住在杭州"}],
            "seed_memories": [memory("用户住在杭州", status="pending", authority="system_summary")],
        }
        _, book, warnings = run_cases.simulate(case)
        self.assertEqual(warnings, [])
        self.assertEqual(len(book), 1)
        self.assertEqual((book[0]["status"], book[0]["authority"]), ("active", "user_confirmed"))

    def test_machine_work_location_difference_is_not_proven_conflict(self):
        text = "用户常驻上海，在浦东上班"
        decisions = gate.gate(
            text,
            [memory("我在北京工作")],
            authority="system_summary",
        )
        self.assertEqual(
            [(d.route, d.status) for d in decisions],
            [("discard", "discarded"), ("discard", "discarded")],
        )

    def test_same_turn_merge_updates_newly_created_record(self):
        case = {
            "messages": [{"text": "我今年25岁。我今年26岁"}],
            "expected": [
                {"turn": 1, "route": "write", "status": "active", "text": "我今年25岁"},
                {"turn": 1, "route": "merge", "status": "active", "text": "我今年26岁"},
            ],
            "expected_book": [{"text": "我今年26岁", "status": "active"}],
        }
        result = run_cases.check_case(case)
        self.assertTrue(result["passed"], result["diffs"])
        self.assertEqual(result["book"][0]["history"][0]["text"], "我今年25岁")

    def test_harness_rejects_incorrect_final_book(self):
        result = run_cases.check_case({
            "messages": [{"text": "我今年25岁"}],
            "expected": [{"turn": 1, "route": "write", "status": "active"}],
            "expected_book": [{"text": "我今年26岁"}],
        })
        self.assertFalse(result["passed"])
        self.assertTrue(any("最终本子" in diff for diff in result["diffs"]))

    def test_quitting_coffee_replaces_daily_coffee_habit(self):
        case = {
            "seed_memories": [memory("我每天早上都要喝一杯美式")],
            "messages": [{"text": "我戒咖啡了，现在早上改喝豆浆"}],
            "expected": [{"turn": 1, "route": "merge", "status": "active"}],
            "expected_book": [{"text": "我戒咖啡了，现在早上改喝豆浆", "status": "active"}],
        }
        result = run_cases.check_case(case)
        self.assertTrue(result["passed"], result["diffs"])
        self.assertEqual(result["book"][0]["history"][0]["text"], "我每天早上都要喝一杯美式")

    def test_coffee_habit_does_not_infer_from_one_off_or_preference(self):
        for text in ("我昨天喝了一杯美式", "我喜欢美式", "我妈妈每天喝美式", "我每天都没喝咖啡", "我每天都想喝美式"):
            with self.subTest(text=text):
                self.assertIsNone(gate._coffee_habit(text))
        decision = gate.gate("我戒咖啡了", [memory("我昨天喝了一杯美式")])[0]
        self.assertEqual(decision.route, "write")

    def test_favorite_color_restatement_keeps_clothing_fact(self):
        text = "蓝色还是我最喜欢的，不过现在更常穿墨绿"
        case = {
            "seed_memories": [memory("我最喜欢的颜色是蓝色")],
            "messages": [{"text": text}],
            "expected": [{"turn": 1, "route": "merge", "status": "active"}],
            "expected_book": [{"text": text, "status": "active"}],
        }
        result = run_cases.check_case(case)
        self.assertTrue(result["passed"], result["diffs"])
        self.assertEqual(gate._favorite_color(text), "蓝色")

    def test_clothing_color_is_not_favorite_color(self):
        for text in ("我最常穿的颜色是墨绿", "蓝色不是我最喜欢的", "蓝色是我妈妈最喜欢的"):
            with self.subTest(text=text):
                self.assertIsNone(gate._favorite_color(text))
        decision = gate.gate("我现在更常穿墨绿", [memory("我最喜欢的颜色是蓝色")])[0]
        self.assertEqual(decision.route, "write")

    def test_partial_confirmation_keeps_unconfirmed_composite_pending(self):
        case = {
            "seed_memories": [memory("我叫李明，我今年30岁", status="pending", authority="model_inferred")],
            "messages": [{"text": "我叫李明"}],
        }
        _, book, warnings = run_cases.simulate(case)
        self.assertEqual(warnings, [])
        self.assertEqual(book[0]["status"], "pending")
        self.assertIn("30岁", book[0]["text"])
        self.assertEqual(book[1]["text"], "我叫李明")
        self.assertEqual(book[1]["status"], "active")

    def test_missing_drink_today_is_not_change_of_habit(self):
        for text in ("我没喝酒", "我今天没喝酒"):
            with self.subTest(text=text):
                self.assertNotEqual(gate._extract_slots(text).get("饮酒"), "喝")
                decision = gate.gate(text, [memory("我不喝酒")])[0]
                self.assertNotEqual(decision.route, "merge")

    def test_weekend_exception_is_not_severed_from_coffee_habit(self):
        text = "我每天喝咖啡，在周末不喝"
        self.assertEqual(gate.extract_candidates(text), [text])

    def test_color_restatement_does_not_delete_age(self):
        original = "我最喜欢的颜色是蓝色，我今年25岁"
        _, book, warnings = run_cases.simulate({
            "seed_memories": [memory(original)],
            "messages": [{"text": "蓝色还是我最喜欢的"}],
        })
        self.assertEqual(warnings, [])
        self.assertEqual(book[0]["text"], original)

    def test_equivalent_coffee_stop_is_not_machine_conflict(self):
        decision = gate.gate("我不喝咖啡了", [memory("我戒咖啡了")], "system_summary")[0]
        self.assertNotEqual(decision.route, "conflict")

    def test_names_and_quantities_are_not_ages(self):
        for text in ("我叫张三", "我买了三", "我养了三只猫"):
            with self.subTest(text=text):
                self.assertNotIn("年龄", gate._extract_slots(text))

    def test_explicit_and_colloquial_ages_still_parse(self):
        for text, age in (("我今年二十五岁", "25"), ("我 26 了", "26"), ("今年二十五岁", "25"), ("用户年龄大约在二十五岁左右", "25")):
            with self.subTest(text=text):
                self.assertEqual(gate._extract_slots(text).get("年龄"), age)

    def test_machine_candidates_never_become_active_in_v5(self):
        cases = json.loads((WEBAPP / "tests" / "gate_cases_v5.json").read_text(encoding="utf-8"))["cases"]
        tested = 0
        for case in cases:
            actual, _, warnings = run_cases.simulate(case)
            self.assertEqual(warnings, [], case["id"])
            for record in actual:
                decision = record["decision"]
                if decision.authority_key not in gate.USER_SOURCES:
                    tested += 1
                    self.assertNotEqual(decision.status, "active", case["id"])
                    self.assertNotIn(decision.route, ("write", "merge"), case["id"])
        self.assertGreater(tested, 0)

    def test_gate_does_not_mutate_callers_book(self):
        book = [memory("我今年25岁")]
        original = copy.deepcopy(book)
        gate.gate("我今年26岁。我今年27岁", book)
        self.assertEqual(book, original)

    def test_storage_warning_prevents_false_pass(self):
        decision = gate.Decision(
            text="我今年26岁", route="merge", status="active", reason="test",
            target_id="nonexistent", target_text="我今年25岁",
        )
        case = {
            "messages": [{"text": "我今年26岁"}],
            "expected": [{"turn": 1, "route": "merge", "status": "active"}],
        }
        with patch.object(gate, "gate", return_value=[decision]):
            result = run_cases.check_case(case)
        self.assertFalse(result["passed"])
        self.assertTrue(result["warnings"])
        self.assertTrue(any("落库错误" in diff for diff in result["diffs"]))

    def test_harness_checks_routes_even_when_counts_differ(self):
        case = {
            "messages": [{"text": "unused"}],
            "expected": [{"turn": 1, "route": "write", "status": "active"}],
        }
        decisions = [gate.Decision(text="unused", route="discard", status="discarded", reason="test")] * 2
        with patch.object(gate, "gate", return_value=decisions):
            result = run_cases.check_case(case)
        self.assertTrue(any("候选数不符" in diff for diff in result["diffs"]))
        self.assertTrue(any("路由/状态组成不符" in diff for diff in result["diffs"]))

    def test_harness_does_not_accept_swapped_routes(self):
        case = {
            "messages": [{"text": "unused"}],
            "expected": [
                {"turn": 1, "route": "discard", "status": "discarded"},
                {"turn": 1, "route": "reject", "status": "rejected"},
            ],
        }
        decisions = [
            gate.Decision(text="unused", route="reject", status="rejected", reason="test"),
            gate.Decision(text="unused", route="discard", status="discarded", reason="test"),
        ]
        with patch.object(gate, "gate", return_value=decisions):
            result = run_cases.check_case(case)
        self.assertFalse(result["passed"])
        self.assertTrue(any("第1条 route" in diff for diff in result["diffs"]))

    def test_grounded_uncertain_machine_inference_goes_to_review(self):
        decision = gate.gate("用户可能喜欢吉他", [memory("我很喜欢吉他")], "model_inferred")[0]
        self.assertEqual((decision.route, decision.status), ("review", "pending"))

    def test_uncertainty_alone_is_not_evidence(self):
        decision = gate.gate("用户可能喜欢帆船", [memory("我每天在学吉他")], "model_inferred")[0]
        self.assertEqual((decision.route, decision.status), ("discard", "discarded"))

    def test_explicit_machine_hypothesis_is_still_discarded(self):
        decision = gate.gate("假如用户是一只猫，可能喜欢睡觉", [memory("我养了一只猫")], "model_inferred")[0]
        self.assertEqual((decision.route, decision.status), ("discard", "discarded"))

    def test_changing_age_preserves_name_in_active_composite(self):
        case = {
            "seed_memories": [memory("我叫李明，我今年25岁")],
            "messages": [{"text": "我今年26岁"}],
            "expected": [{"turn": 1, "route": "merge", "status": "active", "text": "我今年26岁"}],
            "expected_book": [{"text": "我叫李明，我今年26岁", "status": "active"}],
        }
        result = run_cases.check_case(case)
        self.assertTrue(result["passed"], result["diffs"])
        self.assertEqual(result["actual"][0]["decision"].storage_text, "我叫李明，我今年26岁")
        self.assertEqual(result["book"][0]["history"][0]["text"], "我叫李明，我今年25岁")

    def test_same_turn_composite_updates_preserve_other_fields(self):
        _, book, warnings = run_cases.simulate({
            "seed_memories": [memory("我叫李明，我今年25岁")],
            "messages": [{"text": "我今年26岁。我叫王芳"}],
        })
        self.assertEqual(warnings, [])
        self.assertEqual(len(book), 1)
        self.assertIn("26岁", book[0]["text"])
        self.assertIn("王芳", book[0]["text"])
        self.assertNotIn("25岁", book[0]["text"])
        self.assertNotIn("李明", book[0]["text"])

    def test_machine_pending_cannot_manufacture_user_conflict(self):
        for authority in ("model_inferred", "system_summary"):
            decision = gate.gate("用户住在上海", [memory("用户住在北京", status="pending", authority=authority)], "system_summary")[0]
            self.assertEqual((decision.route, decision.status), ("discard", "discarded"))
            self.assertNotIn("说法相反", decision.reason)

    def test_discarded_user_record_cannot_ground_machine_inference(self):
        memories = [
            memory("我喜欢吉他", status="discarded"),
            {**memory("我叫王芳"), "id": "other"},
        ]
        decision = gate.gate("用户可能喜欢吉他", memories, "model_inferred")[0]
        self.assertEqual(decision.route, "discard")

    def test_finite_relations_only_send_machine_candidates_to_review(self):
        pairs = (
            ("我上个月刚换了工作", "用户刚经历职业变动", "career.change.paraphrase@4"),
            ("我每周都去爬一次山", "用户喜欢户外运动", "hobby.outdoor.category@4"),
            ("我在杭州做前端开发", "用户可能对技术工作有兴趣", "career.tech.interest@4"),
        )
        for source, candidate, rule in pairs:
            with self.subTest(source=source):
                decision = gate.gate(candidate, [memory(source)], "model_inferred")[0]
                self.assertEqual((decision.route, decision.status), ("review", "pending"))
                self.assertIn(rule, decision.support_rules)
                self.assertTrue(decision.support_source_ids)
                self.assertTrue(decision.unsupported_additions)

    def test_finite_relations_do_not_treat_wishes_or_others_as_user_evidence(self):
        for source in ("我想换工作", "我没换工作", "我妈妈换了工作", "我可能换工作", "如果我换工作"):
            with self.subTest(source=source):
                self.assertEqual(gate.find_support("用户经历职业变动", source), ())
        self.assertEqual(gate.find_support("用户喜欢户外运动", "我昨天爬山"), ())
        self.assertEqual(gate.find_support("用户的朋友喜欢户外运动", "我每周爬山"), ())

    def test_finite_relations_cannot_use_machine_pending_as_support(self):
        decision = gate.gate("用户喜欢户外运动", [memory("我每周爬山", status="pending", authority="model_inferred")], "model_inferred")[0]
        self.assertEqual(decision.support_rules, ())
        self.assertNotEqual(decision.status, "active")

    def test_independent_semantic_audit_counterexamples(self):
        pairs = [
            (source, "我有职业变动") for source in (
                "我正准备换工作", "我正在考虑换工作", "我已经拒绝换工作",
                "我一旦换工作就会搬家", "我在劝朋友换工作",
            )
        ] + [
            ("我从事前端开发", "我对技术毫无兴趣"),
            ("我从事前端开发", "我对技术兴趣不大"),
            ("我做的项目需要美术", "我对绘画有兴趣"),
            ("我喜欢的朋友经常爬山", "我喜欢户外运动"),
            ("我换了工作", "我的工作伙伴有职业变动"),
        ]
        for source, candidate in pairs:
            with self.subTest(source=source, candidate=candidate):
                self.assertEqual(gate.find_support(candidate, source), ())
                decision = gate.gate(candidate, [memory(source)], "model_inferred")[0]
                self.assertEqual(decision.support_rules, ())
                # 旧有字符算法可能仍送审；本层不能制造虚假的规则证据。
                self.assertNotEqual(decision.status, "active")

    def test_semantic_only_support_does_not_claim_keyword_support(self):
        decision = gate.gate("用户喜欢户外运动", [memory("我每周都去爬一次山")], "model_inferred")[0]
        self.assertIn("有限关联规则", decision.reason)
        self.assertNotIn("共享关键词（弱匹配）", decision.reason)

    def test_omitted_self_age_is_separate_fact(self):
        self.assertEqual(gate.extract_candidates("我叫李明，今年25岁"), ["我叫李明", "我今年25岁"])
        _, book, warnings = run_cases.simulate({"messages": [{"text": "我叫李明，今年25岁"}, {"text": "我今年26岁"}]})
        self.assertEqual(warnings, [])
        self.assertEqual(len(book), 2)
        self.assertEqual(book[0]["text"], "我叫李明")
        self.assertEqual(book[1]["text"], "我今年26岁")

    def test_omitted_age_of_other_person_is_not_reassigned(self):
        text = "我爸爸在杭州，今年55岁"
        self.assertEqual(gate.extract_candidates(text), [text])

    def test_hypothesis_scope_survives_comma(self):
        text = "假如我是一只猫，我住在北京"
        self.assertEqual(gate.extract_candidates(text), [text])
        _, book, warnings = run_cases.simulate({"messages": [{"text": text}]})
        self.assertEqual(warnings, [])
        self.assertEqual(book, [])

    def test_independent_statement_after_hypothesis_still_survives(self):
        decisions = gate.gate("假如我是一只猫，我住在北京。我今年25岁", [])
        self.assertEqual([(d.route, d.text) for d in decisions], [("discard", "假如我是一只猫，我住在北京"), ("write", "我今年25岁")])

    def test_meta_correction_before_fact_is_not_extra_memory(self):
        decisions = gate.gate("等等，我刚才说错了，我26了", [memory("我今年25岁")])
        self.assertEqual([(d.route, d.text) for d in decisions], [("merge", "我26了")])
        self.assertEqual(decisions[0].superseded_text, "我今年25岁")

    def test_approved_weak_inferences_keep_unsupported_fields(self):
        for source, candidate in (
            ("我不太喜欢跟陌生人说话", "用户性格偏内向"),
            ("我在攒钱，想去日本玩", "用户近期有出境旅游的计划"),
        ):
            with self.subTest(candidate=candidate):
                _, book, warnings = run_cases.simulate({
                    "seed_memories": [memory(source)],
                    "messages": [{"text": candidate, "authority": "model_inferred"}],
                })
                self.assertEqual(warnings, [])
                self.assertEqual(book[-1]["status"], "pending")
                self.assertTrue(book[-1]["unsupported_additions"])
                self.assertTrue(book[-1]["support_rules"])

    def test_partial_restatement_cannot_confirm_enhanced_plan(self):
        original = memory("用户近期有出境旅游的计划", status="pending", authority="model_inferred")
        original["unsupported_additions"] = ["出境", "近期"]
        _, book, warnings = run_cases.simulate({
            "seed_memories": [original],
            "messages": [{"text": "我近期有旅游的计划"}],
        })
        self.assertEqual(warnings, [])
        self.assertEqual(len(book), 2)
        self.assertEqual(book[0]["status"], "pending")
        self.assertIn("出境", book[0]["text"])
        self.assertEqual(book[1]["text"], "我近期有旅游的计划")
        self.assertEqual(book[1]["status"], "active")

    def test_full_explicit_confirmation_clears_unsupported_markers(self):
        original = memory("用户近期有出境旅游的计划", status="pending", authority="model_inferred")
        original["unsupported_additions"] = ["出境", "近期"]
        _, book, warnings = run_cases.simulate({
            "seed_memories": [original],
            "messages": [{"text": "我近期有出境旅游的计划"}],
        })
        self.assertEqual(warnings, [])
        self.assertEqual(len(book), 1)
        self.assertEqual(book[0]["status"], "active")
        self.assertIn(book[0]["authority"], gate.USER_SOURCES)
        self.assertEqual(book[0]["unsupported_additions"], [])

    def test_short_full_personality_confirmation_does_not_leave_stale_pending(self):
        _, book, warnings = run_cases.simulate({
            "seed_memories": [memory("我不太喜欢跟陌生人说话")],
            "messages": [
                {"text": "用户性格偏内向", "authority": "model_inferred"},
                {"text": "我性格偏内向"},
            ],
        })
        self.assertEqual(warnings, [])
        self.assertEqual(len(book), 2)
        self.assertEqual(book[1]["status"], "active")
        self.assertEqual(book[1]["authority"], "user_confirmed")
        self.assertEqual(book[1]["unsupported_additions"], [])

    def test_short_travel_confirmations_close_pending_once(self):
        for candidate, confirmed in (("用户有旅行计划", "我有旅行计划"), ("用户近期有旅行计划", "我近期有旅行计划")):
            with self.subTest(candidate=candidate):
                _, book, warnings = run_cases.simulate({
                    "seed_memories": [memory("我想去日本玩")],
                    "messages": [
                        {"text": candidate, "authority": "model_inferred"},
                        {"text": confirmed}, {"text": confirmed},
                    ],
                })
                self.assertEqual(warnings, [])
                self.assertEqual(len(book), 2)
                self.assertEqual(book[1]["status"], "active")
                self.assertEqual(book[1]["unsupported_additions"], [])

    def test_travel_unsupported_fields_follow_candidate_content(self):
        for prefix, expected in (("", set()), ("近期", {"近期时间"}), ("出境", {"出境；出发地未知"})):
            text = "用户" + ("近期有" if prefix == "近期" else "有" + prefix) + "旅行计划"
            support = gate.find_support(text, "我想去日本玩")[0]
            self.assertEqual(set(support.unsupported), {"已形成计划"} | expected)

    def test_education_progression_retains_bachelor_and_repetition_is_idempotent(self):
        original = "我在浙江大学读本科"
        update = "我保研到复旦了，九月份去复旦读研一"
        _, book, warnings = run_cases.simulate({
            "seed_memories": [memory(original)],
            "messages": [{"text": update}, {"text": update}],
        })
        self.assertEqual(warnings, [])
        self.assertEqual(len(book), 1)
        self.assertEqual(book[0]["text"], original + "，" + update)
        self.assertEqual(len(book[0]["history"]), 1)

    def test_education_progression_requires_explicit_self_admission(self):
        original = "我在浙江大学读本科"
        for new in ("我想保研到复旦", "我朋友保研到复旦了", "我保研到复旦了，但是不去", "假如我保研到复旦了"):
            with self.subTest(new=new):
                self.assertFalse(gate._education_progression(new, original))
        self.assertFalse(gate._education_progression("我保研到复旦了", "我朋友在浙江大学读本科"))

    def test_idless_education_merge_updates_only_unique_degree_target(self):
        seed = [{"text": text, "status": "active", "authority": "user_stated"} for text in ("我喜欢咖啡", "我在浙江大学读本科")]
        original = copy.deepcopy(seed)
        _, book, warnings = run_cases.simulate({"seed_memories": seed, "messages": [{"text": "我保研到复旦了。我保研到复旦了"}]})
        self.assertEqual(warnings, [])
        self.assertEqual(seed, original)
        self.assertEqual(len(book), 2)
        self.assertEqual(book[0], original[0])
        self.assertEqual(book[1]["text"], "我在浙江大学读本科，我保研到复旦了")
        self.assertEqual(len(book[1]["history"]), 1)

    def test_ambiguous_idless_merge_fails_closed_without_overwrite(self):
        seed = [{"text": "我在浙江大学读本科", "status": "active", "authority": "user_stated"}]
        decision = gate.gate_one("我保研到复旦了", seed)
        ambiguous = seed + copy.deepcopy(seed)
        original = copy.deepcopy(ambiguous)
        self.assertIsNone(gate.resolve_merge_target(ambiguous, decision))
        self.assertTrue(run_cases._apply(decision, ambiguous, 1))
        self.assertEqual(ambiguous, original)

    def test_contained_workplace_does_not_prove_conflict(self):
        decision = gate.gate("用户目前只在上海工作", [memory("我目前只在上海浦东工作")], "system_summary")[0]
        self.assertEqual((decision.route, decision.status), ("review", "pending"))
        self.assertTrue(gate._explicit_work_location_conflict("用户目前只在上海工作", "我目前只在北京工作"))

    def test_checker_rejects_forged_original_authority(self):
        case = {"messages": [{"text": "我今年25岁"}], "expected": [{"turn": 1, "route": "write", "status": "active"}]}
        fake = gate.gate("我今年25岁", [])
        fake[0].authority_key = "model_inferred"
        with patch.object(run_cases.G, "gate", return_value=fake):
            result = run_cases.check_case(case)
        self.assertFalse(result["passed"])
        self.assertTrue(any("原始来源不符" in diff for diff in result["diffs"]))

    def test_public_contradiction_helper_uses_gate_topic_logic(self):
        self.assertTrue(gate.is_contradiction("我在北京工作", "我在上海工作"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
