"""真机效果评测器：驱动完整 workflow.run()，对最终攻略与中间 State 做可量化打分。

运行（在 code/ 目录下）：
    python -m eval.evaluator
    python -m eval.evaluator --cases eval/test_cases.json --report eval/report.json

结果写入 eval/report.json，包含逐用例检查明细、token/费用与耗时汇总。
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from tools.llm_cost import summarize_usage
from workflow import run

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CASES = ROOT / "eval" / "test_cases.json"
DEFAULT_REPORT = ROOT / "eval" / "report.json"

_AMOUNT_RE = re.compile(r"(\d+(?:\.\d+)?)\s*元")
_NUM_RE = re.compile(r"\d+(?:\.\d+)?")


def _norm_num(s: str) -> str:
    """归一化数字：去千分位逗号、去掉无意义的前导 0 与末尾 .0。"""
    s = s.replace(",", "")
    try:
        v = float(s)
    except ValueError:
        return s
    return str(int(v)) if v.is_integer() else str(v)


def _digits(text: str) -> set[str]:
    return {_norm_num(m) for m in _NUM_RE.findall(str(text or ""))}


def _authorized_amounts(state: dict[str, Any]) -> set[str]:
    """从上游结构化结果收集允许在攻略中出现的金额数字。"""
    allowed: set[str] = set()
    budget = state.get("budget_detail") or {}
    allowed |= _digits(json.dumps(budget, ensure_ascii=False))
    for poi in state.get("poi_list") or []:
        for v in poi.get("price_range") or []:
            allowed.add(_norm_num(str(v)))
    constraints = state.get("constraints_text") or {}
    allowed |= _digits(json.dumps(constraints.get("budget") or {}, ensure_ascii=False))
    # 天数/人数等数字虽非金额，但可能与「元」相邻出现（如「3天2人共3000元」），宽容处理
    allowed |= _digits(json.dumps(constraints.get("time") or {}, ensure_ascii=False))
    allowed |= _digits(json.dumps(constraints.get("member") or {}, ensure_ascii=False))
    return allowed


def _authorized_names(state: dict[str, Any]) -> set[str]:
    """从 poi_list / route_list 收集允许出现的 POI 与酒店名称。"""
    names: set[str] = set()
    for poi in state.get("poi_list") or []:
        for k in ("poi_name", "name"):
            if poi.get(k):
                names.add(str(poi[k]))
    route = state.get("route_list") or {}
    for day in route.get("day_plan") or route.get("daily_plan") or []:
        for k in ("hotel_name",):
            if day.get(k):
                names.add(str(day[k]))
        for item in day.get("daily_route") or []:
            if item.get("poi_name"):
                names.add(str(item["poi_name"]))
    return names


def _extract_checks(state: dict[str, Any], expect: dict[str, Any]) -> dict[str, bool]:
    """
    执行完评测集后，拿到单条测评数据运行结果的state和预期结果expect，逐个比对字段，返回检查结果布尔值
    """
    out = state.get("output_text") or ""
    trace = state.get("trace") or []
    constraints = state.get("constraints_text") or {}
    route = state.get("route_list") or {}
    budget = state.get("budget_detail") or {}
    done = state.get("stop_reason") in (None, "none")
    checks: dict[str, bool] = {}

    # 1. 流程完整性
    checks["flow"] = done == bool(expect.get("should_complete", True))
    if not expect.get("should_complete", True):
        checks["stop_reason"] = (
            state.get("stop_reason") == expect.get("expected_stop_reason")
        )
        # 断句：for k in expect.get，拿到k
        # k in out：判断子串k是否在字符串out中
        # all：所有条件都满足
        checks["must_contain"] = all(k in out for k in expect.get("must_contain", []))
        checks["must_contain_any"] = all(
            any(k in out for k in group)
            for group in expect.get("must_contain_any", [])
        )
        if expect.get("no_json_leak"):
            checks["no_json_leak"] = (
                "{" not in out and "}" not in out
                and "is_complete" not in out and "fail_reason" not in out
            )
        return checks

    # 2. 约束一致性
    c_dest = str(constraints.get("destination") or "")
    c_days = (constraints.get("time") or {}).get("travel_days")
    c_members = (constraints.get("member") or {}).get("count")
    c_budget = (constraints.get("budget") or {}).get("total_budget")

    if "destination" in expect:
        checks["destination"] = expect["destination"] in c_dest
    if "travel_days" in expect:
        checks["travel_days"] = c_days == expect["travel_days"]
    if "members" in expect:
        checks["members"] = c_members == expect["members"]
    if "total_budget" in expect:
        checks["total_budget"] = c_budget == expect["total_budget"]
    member = constraints.get("member") or {}
    if expect.get("accessibility"):
        checks["accessibility"] = member.get("accessibility") is True
    if expect.get("special_groups_any"):
        pool = " ".join(
            [str(member.get("people_desc") or "")]
            + [str(g) for g in (member.get("special_groups") or [])]
        )
        checks["special_groups"] = any(k in pool for k in expect["special_groups_any"])
    if expect.get("preferences_any"):
        pref_pool = " ".join(
            [str(p) for p in (constraints.get("preferences") or [])]
            + [str(state.get("raw_preferences_text") or "")]
        )
        checks["preferences"] = any(k in pref_pool for k in expect["preferences_any"])

    # 3. 业务硬规则
    days = route.get("day_plan") or route.get("daily_plan") or []
    if expect.get("single_hotel"):
        hotels = {
            str(d.get("hotel_id") or d.get("hotel_name"))
            for d in days
            if d.get("hotel_id") or d.get("hotel_name")
        }
        checks["single_hotel"] = len(hotels) <= 1
    if "travel_days" in expect:
        checks["day_count"] = len(days) == expect["travel_days"]

    # 4. 输出完整性
    checks["must_contain"] = all(k in out for k in expect.get("must_contain", []))
    if "min_output_len" in expect:
        checks["min_len"] = len(out) >= expect["min_output_len"]

    # 5. 防幻觉：金额必须来自上游结构化结果；无契约校验失败
    if expect.get("no_hallucination"):
        allowed = _authorized_amounts(state)
        out_amounts = {_norm_num(m) for m in _AMOUNT_RE.findall(out)}
        checks["no_fake_price"] = out_amounts.issubset(allowed)
        checks["trace_clean"] = not any(
            t.get("event") == "validation_error" for t in trace
        )
    if expect.get("price_honesty"):
        honesty_pool = " ".join([str(budget.get("note") or ""), str(budget.get("source") or "")])
        checks["price_honesty"] = bool(re.search(r"核实|估算|粗略", honesty_pool))

    return checks


def check_case(query: str, expect: dict[str, Any], llm=None) -> dict[str, Any]:
    """运行单条用例并打分。"""
    start = time.perf_counter()
    try:
        state = run(query, llm=llm) if llm is not None else run(query)
        error = None
    except Exception as e:  # 真机网络/API 异常不应中断整批评测
        state = {}
        error = f"{type(e).__name__}: {e}"
    elapsed = round(time.perf_counter() - start, 2)
    checks = _extract_checks(state, expect) if error is None else {"run": False}
    usage = summarize_usage(state.get("trace") if isinstance(state, dict) else None)["total"]
    # 单个测评结果汇报
    return {
        "pass": all(checks.values()),
        "checks": checks,
        "stop_reason": state.get("stop_reason") if isinstance(state, dict) else None,
        "error": error,
        "usage": usage,
        "elapsed_sec": elapsed, # 用例运行耗时(s)
        "output": state.get("output_text") if isinstance(state, dict) else None,
        "authorized_names": sorted(_authorized_names(state)) if isinstance(state, dict) else [], # 允许出现的 POI 与酒店名称,检查、防幻觉
    }


def evaluate_file(
    cases_path: Path | str = DEFAULT_CASES,
    report_path: Path | str | None = DEFAULT_REPORT,
    verbose: bool = True,
) -> list[dict[str, Any]]:
    cases = json.loads(Path(cases_path).read_text(encoding="utf-8"))
    results = []
    for case in cases:
        r = {"id": case["id"], "query": case["query"], **check_case(case["query"], case["expect"])}
        results.append(r)
        if verbose:
            status = "PASS" if r["pass"] else "FAIL"
            failed = [k for k, v in r["checks"].items() if not v]
            print(
                f"[{status}] {r['id']}  {r['elapsed_sec']}s  "
                f"tokens={r['usage']['total_tokens']}  cost={r['usage']['estimated_cost_yuan']}元"
                + (f"  失败项={failed}" if failed else "")
            )
            if r["error"]:
                print(f"      异常: {r['error']}")

    passed = sum(r["pass"] for r in results)
    # 测评结果总结
    summary = {
        "total": len(results),
        "passed": passed,
        "pass_rate": round(passed / len(results), 4) if results else 0.0,
        "total_tokens": sum(r["usage"]["total_tokens"] for r in results),
        "total_cost_yuan": round(sum(r["usage"]["estimated_cost_yuan"] for r in results), 6),
        "total_elapsed_sec": round(sum(r["elapsed_sec"] for r in results), 2),
    }
    if verbose:
        print(f"\n通过 {passed}/{len(results)} ({summary['pass_rate']:.0%}) | "
              f"总 token={summary['total_tokens']} | 费用={summary['total_cost_yuan']}元 | "
              f"耗时={summary['total_elapsed_sec']}s")

    report = {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "summary": summary,
        "results": results,
    }
    if report_path is not None:
        Path(report_path).write_text(
            json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        if verbose:
            print(f"报告已写入 {report_path}")
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="旅行 Agent 真机效果评测")
    parser.add_argument("--cases", default=str(DEFAULT_CASES), help="用例集 JSON 路径")
    parser.add_argument("--report", default=str(DEFAULT_REPORT), help="报告输出路径")
    args = parser.parse_args()
    evaluate_file(args.cases, args.report)
