"""有限存储消融回归：只使用临时库，不调模型或真实数据。"""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import gate
import memory_store as store


class AblationStoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.data = patch.object(store, "DATA_DIR", Path(self.tmp.name))
        self.data.start()
        self.addCleanup(self.data.stop)

    def raw(self, key="test"):
        return store._read_memories(key)

    def assertNoEvidence(self, value):
        if isinstance(value, dict):
            self.assertFalse({"quote", "scores", "source"} & value.keys())
            for child in value.values():
                self.assertNoEvidence(child)
        elif isinstance(value, list):
            for child in value:
                self.assertNoEvidence(child)

    def test_four_combinations_same_inputs(self):
        inputs = ["你叫什么名字？", "我住在北京", "我住在北京", "我现在住在上海"]
        for enabled in (True, False):
            for provenance in (True, False):
                with self.subTest(gate=enabled, provenance=provenance):
                    key = f"test_{enabled}_{provenance}"
                    decisions = [store.process_message(key, text, i, gate_enabled=enabled,
                                 provenance_enabled=provenance) for i, text in enumerate(inputs)]
                    raw = self.raw(key)
                    if enabled:
                        self.assertLess(len(raw), len(inputs))
                        self.assertTrue(any(d.route == "merge" for ds in decisions for d in ds))
                        self.assertFalse(any(m["text"] == inputs[0] for m in raw))
                    else:
                        self.assertEqual([m["text"] for m in raw], inputs)
                        self.assertTrue(all(m["status"] == "active" for m in raw))
                    if not provenance:
                        self.assertNoEvidence(raw)

    def test_gateoff_calls_no_gate_classification_or_routing(self):
        with patch.object(gate, "gate", side_effect=AssertionError), \
             patch.object(gate, "classify_type", side_effect=AssertionError), \
             patch.object(gate, "resolve_merge_target", side_effect=AssertionError), \
             patch.object(gate, "is_non_memory_utterance", side_effect=AssertionError):
            decisions = store.process_message("test", "  你好？\n原文  ", 1,
                                              gate_enabled=False)
        self.assertEqual(self.raw()[0]["text"], "  你好？\n原文  ")
        self.assertIsInstance(decisions[0], gate.Decision)
        self.assertIn("ablation bypass", decisions[0].reason)
        for field in ("evidence", "type_score", "novelty", "authority_score", "similarity"):
            self.assertIsNone(getattr(decisions[0], field))
        self.assertNotIn("scores", self.raw()[0])
        self.assertEqual(self.raw()[0]["quote"], "  你好？\n原文  ")

    def test_provenanceon_real_quote_and_gate_scores(self):
        text = "我住在北京"
        decision = store.process_message("test", text, 1)[0]
        record = self.raw()[0]
        self.assertEqual(record["quote"], text)
        self.assertEqual(record["source"], "user_stated")
        self.assertEqual(record["scores"], {"evidence": decision.evidence,
            "type": decision.type_score, "novelty": decision.novelty,
            "authority": decision.authority_score})

    def test_provenanceoff_keeps_semantic_history_not_evidence(self):
        store.process_message("test", "我住在北京", 1, provenance_enabled=False)
        store.process_message("test", "我现在住在上海", 2, provenance_enabled=False)
        record = self.raw()[0]
        self.assertTrue(record["history"])
        self.assertEqual(record["history"][0]["text"], "我住在北京")
        self.assertEqual(record["authority"], "user_stated")
        self.assertNoEvidence(self.raw())

    def test_provenanceoff_new_snapshot_does_not_copy_existing_evidence(self):
        store.process_message("test", "我住在北京", 1)
        old = self.raw()[0]
        store.process_message("test", "我现在住在上海", 2, provenance_enabled=False)
        record = self.raw()[0]
        self.assertNoEvidence(record["history"][-1])
        self.assertEqual(record["quote"], old["quote"])
        self.assertEqual(record["scores"], old["scores"])

    def test_retrieval_filter_only_budget_order_and_eligibility_unchanged(self):
        records = [{"text": f"我喜欢苹果{i}", "status": "active", "authority": "user_stated"}
                   for i in range(10)]
        records += [{"text": "你好", "status": "active", "authority": "user_stated"},
                    {"text": "我喜欢机器", "status": "active", "authority": "assistant"},
                    {"text": "我喜欢候选", "status": "pending", "authority": "user_stated"}]
        store.save_memories("test", records)
        before = store._path("test").read_bytes()
        normal = store.get_active_memories("test", 30)
        bypass = store.get_active_memories("test", 30, gate_enabled=False)
        self.assertNotIn("你好", [m["text"] for m in normal])
        self.assertIn("你好", [m["text"] for m in bypass])
        self.assertEqual([m for m in bypass if m["text"] != "你好"], normal)
        self.assertEqual(len(store.get_active_memories("test", gate_enabled=False)), 8)
        self.assertTrue(all(m["authority"] == "user_stated" and m["status"] == "active" for m in bypass))
        self.assertEqual(store._path("test").read_bytes(), before)

    def test_default_flags_equal_explicit_and_positional_authority(self):
        # Stable fields/decisions match; IDs and wall-clock timestamps are intentionally unique.
        left = store.process_message("left", "我住在北京", 1, "user_stated")
        right = store.process_message("right", "我住在北京", 1, "user_stated",
                                     gate_enabled=True, provenance_enabled=True)
        self.assertEqual(left, right)
        def stable(record):
            return {k: v for k, v in record.items() if k not in {"id", "created_at", "updated_at"}}
        self.assertEqual(stable(self.raw("left")[0]), stable(self.raw("right")[0]))


if __name__ == "__main__":
    unittest.main()
