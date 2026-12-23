"""LLM token 用量与费用统计（按节点写入 trace）。

token 来源：AIMessage.usage_metadata（ChatOpenAI 会把 DeepSeek 返回的 usage 映射进来），
不使用本地估算。分别记录 input / output / cache_read_tokens，便于定位消耗真凶。

DeepSeek 价格（元/百万 tokens，deepseek-flash / 旧别名 deepseek-chat 按 Flash 档）：
    空闲时段：缓存命中输入 0.02，缓存未命中输入 1，输出 4
    高峰时段为 2 倍（北京时间工作日 9:00-12:00、14:00-18:00）
"""
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional

# 元 / 百万 tokens，空闲时段价；高峰时段 ×2
PRICE = {
    "cache_hit": 0.02,
    "input_miss": 1.0,
    "output": 4.0,
}


def is_peak(now: Optional[datetime] = None) -> bool:
    """北京时间周一至周五 9:00-12:00、14:00-18:00 为高峰（不含法定节假日）。"""
    bj = (now or datetime.now()) + timedelta(hours=8)
    return bj.weekday() < 5 and (9 <= bj.hour < 12 or 14 <= bj.hour < 18)


def _get_cache_read(resp: Any, usage: Dict[str, Any]) -> int:
    """兼容 usage_metadata 与 response_metadata 中不同版本的缓存命中字段。"""
    details = usage.get("input_token_details") or {}
    if isinstance(details, dict) and details.get("cache_read") is not None:
        return int(details["cache_read"])
    for key in ("cache_read_tokens", "prompt_cache_hit_tokens", "cached_tokens"):
        if usage.get(key) is not None:
            return int(usage[key])
    meta = getattr(resp, "response_metadata", None) or {}
    raw_usage = meta.get("usage") or {}
    if isinstance(raw_usage, dict):
        for key in ("prompt_cache_hit_tokens", "cache_read_tokens"):
            if raw_usage.get(key) is not None:
                return int(raw_usage[key])
        details = raw_usage.get("prompt_tokens_details") or {}
        if isinstance(details, dict) and details.get("cached_tokens") is not None:
            return int(details["cached_tokens"])
    return 0


def record_llm_usage(
    resp: Any, node: str, trace: List[Dict[str, Any]]
) -> Dict[str, Any]:
    """在 llm.invoke 返回后立即调用（先于 JSON 解析），无条件写入一条 llm_usage 事件。

    即使后续解析失败，这次调用也已扣费，因此必须记录。
    """
    usage = getattr(resp, "usage_metadata", None) or {}
    input_tokens = int(usage.get("input_tokens") or 0)
    output_tokens = int(usage.get("output_tokens") or 0)
    cache_read = min(_get_cache_read(resp, usage), input_tokens)
    input_miss = input_tokens - cache_read
    peak = is_peak()
    factor = 2 if peak else 1
    cost = (
        cache_read * PRICE["cache_hit"]
        + input_miss * PRICE["input_miss"]
        + output_tokens * PRICE["output"]
    ) / 1_000_000 * factor
    info = {
        "input_tokens": input_tokens,
        "input_cache_miss_tokens": input_miss,
        "cache_read_tokens": cache_read,
        "output_tokens": output_tokens,
        "total_tokens": input_tokens + output_tokens,
        "estimated_cost_yuan": round(cost, 6),
        "peak": peak,
    }
    trace.append({"node": node, "event": "llm_usage", **info})
    return info


def summarize_usage(trace: Optional[List[Dict[str, Any]]]) -> Dict[str, Any]:
    """按节点汇总 llm_usage，用于定位哪个节点、输入还是输出消耗了大量 token。"""
    by_node: Dict[str, Dict[str, Any]] = {}
    for item in trace or []:
        if item.get("event") != "llm_usage":
            continue
        node = item.get("node", "unknown")
        agg = by_node.setdefault(node, {
            "calls": 0,
            "input_tokens": 0,
            "input_cache_miss_tokens": 0,
            "cache_read_tokens": 0,
            "output_tokens": 0,
            "total_tokens": 0,
            "estimated_cost_yuan": 0.0,
        })
        agg["calls"] += 1
        for key in (
            "input_tokens", "input_cache_miss_tokens", "cache_read_tokens",
            "output_tokens", "total_tokens",
        ):
            agg[key] += int(item.get(key) or 0)
        agg["estimated_cost_yuan"] = round(
            agg["estimated_cost_yuan"] + float(item.get("estimated_cost_yuan") or 0), 6
        )
    total = {
        "calls": sum(a["calls"] for a in by_node.values()),
        "input_tokens": sum(a["input_tokens"] for a in by_node.values()),
        "input_cache_miss_tokens": sum(a["input_cache_miss_tokens"] for a in by_node.values()),
        "cache_read_tokens": sum(a["cache_read_tokens"] for a in by_node.values()),
        "output_tokens": sum(a["output_tokens"] for a in by_node.values()),
        "total_tokens": sum(a["total_tokens"] for a in by_node.values()),
        "estimated_cost_yuan": round(
            sum(a["estimated_cost_yuan"] for a in by_node.values()), 6
        ),
    }
    return {"by_node": by_node, "total": total}
