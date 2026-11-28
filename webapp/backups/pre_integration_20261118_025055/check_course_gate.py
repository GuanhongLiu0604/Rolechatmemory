"""课程演示版的固定检查入口；不把历史压力测试成绩沿用到回退版。"""
from datetime import datetime
import hashlib
import json
from pathlib import Path
import unittest


def main():
    root = Path(__file__).resolve().parent
    def sha(name):
        return hashlib.sha256((root / name).read_bytes()).hexdigest()
    suite = unittest.defaultTestLoader.loadTestsFromName('tests.test_course_gate')
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    baseline = json.loads((root / 'tests/gate_multiturn_baseline.json').read_text())['sha256']
    unchanged = {name: sha(name) == baseline[name] for name in ['app.py', 'memory_store.py', 'tests/gate_cases_v4.json', 'tests/gate_cases_v5.json']}
    files = ['gate.py', 'tests/run_cases.py', 'tests/test_course_gate.py', 'check_course_gate.py', 'app.py', 'memory_store.py']
    passed = result.wasSuccessful() and result.testsRun == 16 and not result.skipped and all(unchanged.values())
    data = {'timestamp': datetime.now().astimezone().isoformat(), 'scope': '课程演示版固定16项能力检查；不是完整作业评分、真实聊天准确率或历史135项验收', 'total': result.testsRun, 'passed': passed, 'failures': [{'test': str(t), 'detail': e} for t, e in result.failures], 'errors': [{'test': str(t), 'detail': e} for t, e in result.errors], 'protected_files_unchanged': unchanged, 'source_hashes': {name: sha(name) for name in files}}
    output = root / 'tests/course_gate_check_result.json'
    output.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')
    print(f'Course gate: {result.testsRun} checks, passed={passed}; app/store/original fixtures unchanged={all(unchanged.values())}')
    print(output)
    return 0 if passed else 1


if __name__ == '__main__':
    raise SystemExit(main())
