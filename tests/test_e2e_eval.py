"""端到端效果评测（真机）：逐条运行 eval/test_cases.json 并断言各项检查通过。

运行：
    pytest tests/test_e2e_eval.py -v
    pytest tests/test_e2e_eval.py -k TC01 -v
"""
import json
import os
from pathlib import Path

import pytest
from dotenv import load_dotenv

from eval.evaluator import check_case

load_dotenv()

CASES_PATH = Path(__file__).resolve().parent.parent / "eval" / "test_cases.json"
CASES = json.loads(CASES_PATH.read_text(encoding="utf-8"))

pytestmark = pytest.mark.skipif(
    not (os.getenv("LLM_API_KEY") or os.getenv("OPENAI_API_KEY")),
    reason="真机评测需要 .env 中配置 LLM_API_KEY（或 OPENAI_API_KEY）",
)


@pytest.mark.parametrize("case", CASES, ids=lambda c: c["id"])
def test_e2e_case(case):
    r = check_case(case["query"], case["expect"])
    failed = [k for k, v in r["checks"].items() if not v]
    assert r["pass"], (
        f"{case['id']} 失败项={failed} | stop_reason={r['stop_reason']} | "
        f"error={r['error']} | output={(r['output'] or '')[:300]}"
    )
