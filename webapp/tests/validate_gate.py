"""复现独立门控检查，保存全部判决与最终本子。存在失败时退出码为1。

在 webapp 目录运行：python -m tests.validate_gate
不修改 v4/v5 标准答案，不导入 Streamlit 主程序，不请求外部模型。
"""
from __future__ import annotations

import dataclasses
import datetime
import hashlib
import json
import unittest
from pathlib import Path

from tests import run_cases


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> int:
    root = Path(__file__).resolve().parents[1]
    report = {
        "timestamp": datetime.datetime.now().astimezone().isoformat(),
        "gate_sha256": sha256(root / "gate.py"),
        "semantic_support_sha256": sha256(root / "semantic_support.py"),
        "assertion_relations_sha256": sha256(root / "assertion_relations.py"),
        "runner_sha256": sha256(Path(run_cases.__file__)),
        "repair_tests_sha256": sha256(root / "tests" / "test_gate_repairs.py"),
        "validation_script_sha256": sha256(Path(__file__)),
        "acceptance_passed": False,
        "suites": {},
    }
    unit_result = unittest.TextTestRunner(verbosity=1).run(
        unittest.defaultTestLoader.loadTestsFromName("tests.test_gate_repairs")
    )
    report["repairs"] = {
        "total": unit_result.testsRun,
        "failures": len(unit_result.failures),
        "errors": len(unit_result.errors),
        "passed": unit_result.wasSuccessful(),
    }
    success = unit_result.wasSuccessful()
    for version in ("v4", "v5"):
        source = root / "tests" / f"gate_cases_{version}.json"
        cases = json.loads(source.read_text(encoding="utf-8"))["cases"]
        results = [run_cases.check_case(case) for case in cases]
        passed = sum(result["passed"] for result in results)
        report["suites"][version] = {
            "case_sha256": sha256(source),
            "passed": passed,
            "total": len(results),
            "cases": [
                {
                    "id": result["case"]["id"],
                    "passed": result["passed"],
                    "diffs": result["diffs"],
                    "warnings": result["warnings"],
                    "decisions": [
                        {"turn": record["turn"], **dataclasses.asdict(record["decision"])}
                        for record in result["actual"]
                    ],
                    "final_book": result["book"],
                }
                for result in results
            ],
        }
        success = success and passed == len(results)
        print(f"{version}: {passed}/{len(results)}")
    report["acceptance_passed"] = success
    output = root / "tests" / "gate_validation_current.json"
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"gate SHA-256: {report['gate_sha256']}")
    print(f"完整记录：{output}")
    return 0 if success else 1


if __name__ == "__main__":
    raise SystemExit(main())
