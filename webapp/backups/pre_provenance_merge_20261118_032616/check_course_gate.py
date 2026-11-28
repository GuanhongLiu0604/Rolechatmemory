"""课程版：16项独立能力 + 8项存储接入 + 1项离线Streamlit流程。"""
import ast
from datetime import datetime
import hashlib
import json
from pathlib import Path
import unittest


def main():
    root = Path(__file__).resolve().parent
    backup = root/'backups/pre_integration_20261118_025055'
    def sha(name):
        return hashlib.sha256((root/name).read_bytes()).hexdigest()
    suite = unittest.defaultTestLoader.loadTestsFromNames(['tests.test_course_gate', 'tests.test_memory_integration'])
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    baseline = json.loads((root/'tests/gate_multiturn_baseline.json').read_text())['sha256']
    unchanged = {name: sha(name) == baseline[name] for name in ['tests/gate_cases_v4.json', 'tests/gate_cases_v5.json', 'tests/gate_cases_policy_v1_reviewed.json']}
    before_gate = ast.parse((backup/'gate.py').read_text()).body[1:]
    after_gate = ast.parse((root/'gate.py').read_text()).body[1:]
    gate_unchanged = [ast.dump(n) for n in before_gate] == [ast.dump(n) for n in after_gate]
    live_before = json.loads((backup/'live_memory_hashes.json').read_text())
    live_after = {str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest() for p in (root/'data').glob('memory_*.json') if p.is_file()}
    live_unchanged = live_before == live_after
    files = ['gate.py', 'tests/run_cases.py', 'tests/test_course_gate.py', 'tests/test_memory_integration.py', 'check_course_gate.py', 'app.py', 'memory_store.py']
    passed = result.wasSuccessful() and result.testsRun == 25 and not result.skipped and all(unchanged.values()) and gate_unchanged and live_unchanged
    data = {'timestamp': datetime.now().astimezone().isoformat(), 'scope': '16项课程能力+8项隔离存储+1项离线Streamlit接入；模型响应为模拟，非真实API/浏览器视觉验收/完整作业评分', 'total': result.testsRun, 'passed': passed, 'failures': [{'test': str(t), 'detail': e} for t,e in result.failures], 'errors': [{'test': str(t), 'detail': e} for t,e in result.errors], 'protected_fixtures_unchanged': unchanged, 'gate_rules_unchanged_except_module_description': gate_unchanged, 'live_memory_files_unchanged': live_unchanged, 'source_hashes': {name: sha(name) for name in files}}
    output = root/'tests/course_gate_check_result.json'
    output.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')
    print(f'Course integration: {result.testsRun} checks; passed={passed}; rules unchanged={gate_unchanged}; live memories unchanged={live_unchanged}')
    print(output)
    return 0 if passed else 1


if __name__ == '__main__':
    raise SystemExit(main())
