"""课程检查：原25项 + 组员来源合并8项 + 真实失败召回回归8项 + 世界书/实际请求快照8项 + 人工审核14项 + 界面/旧状态及确认恢复回归10项。"""
from datetime import datetime
import hashlib
import json
from pathlib import Path
import unittest


def main():
    root = Path(__file__).resolve().parent
    backup = root/'backups/pre_provenance_merge_20261118_032616'
    manifest = json.loads((backup/'manifest.json').read_text())
    def sha(name):
        return hashlib.sha256((root/name).read_bytes()).hexdigest()
    names = ['tests.test_course_gate', 'tests.test_memory_integration', 'tests.test_provenance_merge', 'tests.test_recall_regression', 'tests.test_chat_context', 'tests.test_memory_review', 'tests.test_scroll_review_ui', 'tests.test_ablation_store', 'tests.test_ablation_ui']
    suite = unittest.defaultTestLoader.loadTestsFromNames(names)
    live_before = {str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest() for p in (root/'data').glob('memory_*.json') if p.is_file()}
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    baseline = json.loads((root/'tests/gate_multiturn_baseline.json').read_text())['sha256']
    unchanged = {name: sha(name) == baseline[name] for name in ['tests/gate_cases_v4.json', 'tests/gate_cases_v5.json', 'tests/gate_cases_policy_v1_reviewed.json']}
    for name in ['tests/test_course_gate.py', 'tests/test_memory_integration.py']:
        unchanged[name] = sha(name) == manifest['backup_files'][name]
    peer_unchanged = all(Path(p).is_file() and hashlib.sha256(Path(p).read_bytes()).hexdigest() == digest for p,digest in manifest['peer_source_sha256'].items())
    # 比较本次测试前后的真实记忆，不将此前人工聊天产生的变化误判为测试污染。
    # 合并开始时指纹也单独报告，以便核查整个合并期间是否有外部写入。
    live_after = {str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest() for p in (root/'data').glob('memory_*.json') if p.is_file()}
    live_unchanged = live_before == live_after
    since_merge_unchanged = manifest['live_memory_sha256'] == live_after
    files = ['gate.py', 'memory_store.py', 'memory_view.py', 'app.py', 'check_course_gate.py', 'tests/run_cases.py', 'tests/test_course_gate.py', 'tests/test_memory_integration.py', 'tests/test_provenance_merge.py', 'tests/test_recall_regression.py', 'chat_context.py', 'tests/test_chat_context.py', 'tests/test_memory_review.py', 'tests/test_scroll_review_ui.py', 'style.css', 'ablation_config.py', 'check_ablation.py', 'tests/test_ablation_store.py', 'tests/test_ablation_ui.py']
    stage1 = json.loads((root/'tests/provenance_merge_stage1.json').read_text())
    passed = result.wasSuccessful() and result.testsRun == 86 and not result.skipped and all(unchanged.values()) and peer_unchanged and live_unchanged and stage1['passed'] and stage1['total'] == 33
    data = {'timestamp': datetime.now().astimezone().isoformat(), 'scope': '先来源合并33项、召回修复41项，再加世界书隔离与实际请求快照49项，再加14项人工审核与10项滚动/审核界面，共86项（含13项消融存储/界面回归）；模型回复为模拟，仅验证真实构建prompt包含事实，非真实模型回答正确率或完整课程评分', 'total': result.testsRun, 'passed': passed, 'failures': [{'test': str(t), 'detail': e} for t,e in result.failures], 'errors': [{'test': str(t), 'detail': e} for t,e in result.errors], 'protected_fixtures_and_previous_tests_unchanged': unchanged, 'peer_original_sources_unchanged': peer_unchanged, 'live_memory_files_unchanged_during_tests': live_unchanged, 'live_memory_files_unchanged_since_merge': since_merge_unchanged, 'stage1': {'total': stage1['total'], 'passed': stage1['passed']}, 'source_hashes': {name: sha(name) for name in files}}
    output = root/'tests/course_gate_check_result.json'
    output.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')
    print(f'Course check: {result.testsRun}; passed={passed}; peer originals unchanged={peer_unchanged}; live memories unchanged={live_unchanged}')
    print(output)
    return 0 if passed else 1


if __name__ == '__main__':
    raise SystemExit(main())
