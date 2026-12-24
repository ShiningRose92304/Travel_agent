"""把 6 个业务节点按固定顺序串成 workflow。

创建位置：code/workflow.py（与 state.py 同级）
运行：python workflow.py "我想去杭州玩3天，2个人，预算3000元，喜欢自然风光和美食"
"""
import json
import os
from typing import Any, Callable, Dict, Optional

from dotenv import load_dotenv
from langchain_core.language_models import BaseChatModel

from state import State
from nodes.preference_collector import collect_preference
from nodes.constraint_normalizer import constraint_normalizer
from nodes.poi_searcher import poi_searcher
from nodes.route_planner import route_planner
from nodes.budget_estimator import budget_estimator
# 注意：磁盘文件名是 itinerary_sysnthesizer.py（拼写如此），函数名是 itinerary_synthesizer
from nodes.itinerary_sysnthesizer import itinerary_synthesizer
from tools.llm_cost import summarize_usage

load_dotenv()

try:
    from langgraph.graph import END, StateGraph
    _HAS_LANGGRAPH = True
except ImportError:  # 未安装 langgraph 时自动降级为手写顺序执行
    END = "__end__"
    _HAS_LANGGRAPH = False


# ---------------------------------------------------------------- 基础 state
def initial_state(query_text: str) -> State:
    """字段与 tests/conftest.py 的 empty_state 保持一致。"""
    return {
        "query_text": query_text,
        "messages": [],
        "final_answer": None,
        "stop_reason": "none",
        "error": None,
        "trace": [],
        "max_iterator": 5,
        "curr_iterator": 0,
        "raw_preferences_text": None,
        "constraints_text": None,
        "poi_list": [],
        "route_list": {},
        "weather_info": None,
        "budget_detail": None,
        "itinerary_draft": None,
        "risks_and_alternatives": None,
        "user_confirmation_required": None,
        "output_text": "",
    }


def _with_llm(fn, llm: BaseChatModel) -> Callable[[State], Dict[str, Any]]:
    """LangGraph的node入参只允许传State，于是做重新适配"""
    def node(state: State) -> Dict[str, Any]:
        return fn(state, llm)
    return node


# ---------------------------------------------------------------- 节点适配层
def _collect_preference_node(state: State, llm: BaseChatModel) -> Dict[str, Any]:
    update = collect_preference(state, llm)
    if update is None:
        # 原节点在「信息缺失」分支直接 return（无返回值），这里兜底防止 trace 丢失
        return {
            "stop_reason": "missing_required_info",
            "output_text": "请先补充：目的地、出行天数、人数、总预算。",
            "trace": list(state.get("trace") or []),
        }
    return update


def _constraint_node(state: State, llm: BaseChatModel) -> Dict[str, Any]:
    update = constraint_normalizer(state, llm) or {}
    c = update.get("constraints_text")
    if isinstance(c, dict):
        # 1) travel_days 兜底为 int
        time_info = c.get("time") or {}
        try:
            time_info["travel_days"] = int(time_info.get("travel_days") or 1)
        except (TypeError, ValueError):
            time_info["travel_days"] = 1
        c["time"] = time_info

        # 2) prompt 输出 member_info/total_members，下游读 member/count/people_desc
        raw_member = c.get("member") or c.get("member_info") or {}
        member = dict(raw_member) if isinstance(raw_member, dict) else {}
        if member.get("count") is None and member.get("total_members") is not None:
            member["count"] = member["total_members"]
        if not member.get("people_desc"):
            groups = member.get("special_groups") or []
            if groups:
                member["people_desc"] = "、".join(str(g) for g in groups)
            elif member.get("count"):
                member["people_desc"] = f"{member['count']}人"
        if "accessibility" not in member:
            desc = str(member.get("people_desc", ""))
            member["accessibility"] = any(k in desc for k in ("轮椅", "行动不便"))
        c["member"] = member
        update["constraints_text"] = c
    return update


def _route_after(state: State) -> str:
    return "continue" if state.get("stop_reason") in (None, "none") else "stop"


# ---------------------------------------------------------------- 组装 workflow
NODE_ORDER = [
    ("preference_collector", "constraint_normalizer"),
    ("constraint_normalizer", "poi_searcher"),
    ("poi_searcher", "route_planner"),
    ("route_planner", "budget_estimator"),
    ("budget_estimator", "itinerary_synthesizer"),
]


def build_workflow(llm: BaseChatModel):
    graph = StateGraph(State)
    graph.add_node("preference_collector", _with_llm(_collect_preference_node, llm))
    graph.add_node("constraint_normalizer", _with_llm(_constraint_node, llm))
    graph.add_node("poi_searcher", poi_searcher)
    graph.add_node("route_planner", route_planner)
    graph.add_node("budget_estimator", budget_estimator)
    graph.add_node("itinerary_synthesizer", _with_llm(itinerary_synthesizer, llm))

    graph.set_entry_point("preference_collector")
    for current, nxt in NODE_ORDER:
        # 当前节点，路由判断函数，条件边
        graph.add_conditional_edges(
            current, _route_after, {"continue": nxt, "stop": END}
        )
    graph.add_edge("itinerary_synthesizer", END)
    return graph.compile()


def _run_plain(state: State, llm: BaseChatModel) -> State:
    """无 langgraph 时，模拟langgraph。"""
    steps = [
        _with_llm(_collect_preference_node, llm),
        _with_llm(_constraint_node, llm),
        poi_searcher,
        route_planner,
        budget_estimator,
        _with_llm(itinerary_synthesizer, llm),
    ]
    for step in steps:
        update = step(state)
        if not update:
            break
        state.update(update)
        if state.get("stop_reason") not in (None, "none"):
            break
        state["curr_iterator"] = state.get("curr_iterator", 0) + 1
    return state

def run_until_before_last(query_text: str, llm: Optional[BaseChatModel] = None) -> State:
    """对标_run_plain，区别是少了itinerary_synthesizer节点。"""
    llm = llm or make_llm()
    state = initial_state(query_text)
    steps = [
        _with_llm(_collect_preference_node, llm),
        _with_llm(_constraint_node, llm),
        poi_searcher,
        route_planner,
        budget_estimator,
    ]
    for step in steps:
        update = step(state)
        if not update:
            break
        state.update(update)
        if state.get("stop_reason") not in (None, "none"):
            break
        state["curr_iterator"] = state.get("curr_iterator", 0) + 1
    return state


# ---------------------------------------------------------------- 对外入口
def make_llm() -> BaseChatModel:
    api_key = os.getenv("LLM_API_KEY") or os.getenv("OPENAI_API_KEY")
    if not api_key:
        raise RuntimeError("请先在 code/.env 配置 LLM_API_KEY（或 OPENAI_API_KEY）")
    from langchain_openai import ChatOpenAI
    return ChatOpenAI(
        api_key=api_key,
        base_url=os.getenv("LLM_BASE_URL") or None,
        model=os.getenv("LLM_MODEL", "deepseek-chat"),
        temperature=0,
    )


def run(query_text: str, llm: Optional[BaseChatModel] = None) -> State:
    llm = llm or make_llm()
    state = initial_state(query_text)
    if _HAS_LANGGRAPH:
        return build_workflow(llm).invoke(state)
    return _run_plain(state, llm)




if __name__ == "__main__":
    import sys
    query = " ".join(sys.argv[1:]).strip() or (
        "我想去杭州玩3天，2个人，预算3000元，喜欢自然风光和美食"
    )
    result = run(query)
    print("=== 最终输出 ===")
    print(json.dumps(result.get("output_text"), ensure_ascii=False, indent=2))
    print("=== 执行轨迹 ===")
    print(json.dumps(result.get("trace", []), ensure_ascii=False, indent=2))
    print("=== LLM 用量汇总（按节点） ===")
    print(json.dumps(summarize_usage(result.get("trace", [])), ensure_ascii=False, indent=2))
