# 路线规划
"""
tool：路线规划
根据 poi_list 和 travel_days，调用 tools.route_api 生成唯一一条最佳路线。

考虑距离、时间、天气、预算、用户出行偏好（老人小孩孕妇等）。
产出写入 state 的 route_list（Dict[str, Any]），其中 day_plan 按天列出安排。
"""
from state import State
from typing import Dict, Any
from tools.route_api import generate_route


def route_planner(state: State) -> Dict[str, Any]:
    update_state: Dict[str, Any] = {}
    constraints_text = state.get("constraints_text") or {}
    poi_list = state.get("poi_list") or []
    weather_info = state.get("weather_info") or {}
    trace = state.get("trace") or []

    if not constraints_text:
        update_state["error"] = "route_planner: 缺少约束条件constraints_text"
        update_state["stop_reason"] = "error"
        trace.append({
            "node": "route_planner",
            "event": "input_missing",
            "msg": "缺少约束条件constraints_text"
        })
        update_state["trace"] = trace
        return update_state

    time_info = constraints_text.get("time") or {}
    travel_days = time_info.get("travel_days", 1)
    member_info = constraints_text.get("member") or {}

    if len(poi_list) == 0:
        update_state["error"] = "route_planner: 没有查询到目的地附近的游玩和住宿poi list"
        update_state["stop_reason"] = "error"
        trace.append({
            "node": "route_planner",
            "event": "input_missing",
            "msg": "没有查询到目的地附近的游玩和住宿poi list"
        })
        update_state["trace"] = trace
        return update_state

    try:
        # generate_route 返回 Dict[str, Any]，不是列表
        route_list: Dict[str, Any] = generate_route(
            poi_list=poi_list,
            travel_days=travel_days,
            member_info=member_info,
            weather=weather_info,
        )
        update_state["route_list"] = route_list
        update_state["stop_reason"] = "none"
        trace.append({
            "node": "route_planner",
            "event": "success",
            "msg": f"路线规划成功：{route_list.get('route_name', '最佳路线')}，"
                   f"共{len(route_list.get('day_plan', []))}天"
        })
        update_state["trace"] = trace
    except Exception as e:
        update_state["error"] = f"route_planner: 路线规划失败，错误信息：{str(e)}"
        update_state["stop_reason"] = "error"
        trace.append({
            "node": "route_planner",
            "event": "error",
            "msg": f"路线规划失败，错误信息：{str(e)}"
        })
        update_state["trace"] = trace
    return update_state
