"""独立政策验收入口；不会把旧v4/v5失败重写成通过。"""
from __future__ import annotations

import hashlib
import json
from dataclasses import asdict
from datetime import datetime
from pathlib import Path

from tests.run_cases import check_case


def main() -> int:
    root = Path(__file__).resolve().parents[1]
    paths = ["gate.py", "semantic_support.py", "assertion_relations.py", "tests/run_cases.py", "tests/validate_policy.py", "tests/gate_cases_policy_v1.json", "tests/gate_cases_policy_v1_reviewed.json", "tests/gate_cases_v4.json", "tests/gate_cases_v5.json"]
    hashes = {name: hashlib.sha256((root / name).read_bytes()).hexdigest() for name in paths}
    data = json.loads((root / "tests/gate_cases_policy_v1_reviewed.json").read_text())
    results = [check_case(case) for case in data["cases"]]
    passed = sum(result["passed"] for result in results)
    report = {
        "timestamp": datetime.now().astimezone().isoformat(),
        "scope": "用户批准政策的有限验收；不是原v4/v5全部通过或开放域语义等价证明",
        "source_hashes": hashes,
        "policy_acceptance_passed": bool(results) and passed == len(results),
        "passed": passed, "total": len(results),
        "cases": [{
            "id": result["case"]["id"], "passed": result["passed"],
            "diffs": result["diffs"], "warnings": result["warnings"],
            "decisions": [{"turn": item["turn"], **asdict(item["decision"])} for item in result["actual"]],
            "book": result["book"],
        } for result in results],
    }
    output = root / "tests/gate_policy_validation_current.json"
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"policy_v1_reviewed: {passed}/{len(results)}")
    for result in results:
        if not result["passed"]:
            print(result["case"]["id"], result["diffs"])
    print(output)
    return 0 if report["policy_acceptance_passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
