"""独立多轮修复回归与非集成边界校验，不替代固定对话的严格验收。"""
import hashlib
import json
from datetime import datetime
from pathlib import Path
import unittest


def main():
    root = Path(__file__).resolve().parents[1]
    def digest(name):
        return hashlib.sha256((root / name).read_bytes()).hexdigest()
    modules = ["tests.test_gate_repairs", "tests.test_multiturn_checker", "tests.test_multiturn_repairs", "tests.test_assertion_relations"]
    suite = unittest.TestSuite(unittest.defaultTestLoader.loadTestsFromName(name) for name in modules)
    result = unittest.TextTestRunner(verbosity=1).run(suite)
    baseline = json.loads((root / "tests/gate_multiturn_baseline.json").read_text())["sha256"]
    protected = {name: digest(name) == value for name, value in baseline.items() if name not in {"gate.py", "tests/run_cases.py"}}
    first = json.loads((root / "tests/gate_multiturn_first_run.json").read_text())
    cases = "tests/gate_multiturn_scenarios_v1.json"
    protected[cases] = digest(cases) == first["source_hashes"][cases]
    files = ["gate.py", "semantic_support.py", "assertion_relations.py", "tests/run_cases.py", "tests/validate_multiturn.py", "tests/validate_multiturn_regressions.py", *[name.replace(".", "/") + ".py" for name in modules], cases]
    report = {"timestamp": datetime.now().astimezone().isoformat(), "scope": "专项回归与原题/主程序未修改校验，不表示多轮原始严格题全过", "source_hashes": {name: digest(name) for name in files}, "total": result.testsRun, "failures": [{"test": str(test), "traceback": detail} for test, detail in result.failures], "errors": [{"test": str(test), "traceback": detail} for test, detail in result.errors], "skipped": [{"test": str(test), "reason": detail} for test, detail in result.skipped], "protected_files_unchanged": protected, "passed": result.wasSuccessful() and all(protected.values())}
    output = root / "tests/gate_multiturn_regressions_current.json"
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Regression {result.testsRun} tests; passed={report['passed']}; protected source checks={all(protected.values())}")
    print(output)
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
