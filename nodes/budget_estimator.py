# 预算
"""
根据路线规划，计算消费
1、景观消费
2、餐饮消费
3、住宿消费
4、交通消费
只给出大致的消费范围，不虚构精确的数字
"""
from state import State
from typing import Dict, Any
from tools.budget_calc import calc_route_budget


def budget_estimator(state: State) -> Dict[str, Any]:
    update_state: Dict[str, Any] = {}
    route_list = state.get("route_list") or {}
    poi_list = state.get("poi_list") or []
    trace = state.get("trace") or []
    constraints_text = state.get("constraints_text") or {}
    member_info = constraints_text.get("member") or {}
    budget = constraints_text.get("budget") or {}
    user_max_budget = budget.get("total_budget", 0)

    if not route_list:
        update_state["error"] = "budget_estimator:没有规划路线，route_list为空"
        update_state["stop_reason"] = "error"
        trace.append({
            "node": "budget_estimator",
            "event": "no route",
            "msg": "没有规划路线，route_list为空"
        })
        update_state["trace"] = trace
        return update_state

    try:
        budget_detail = []
        # route_list 现在是 Dict（唯一最佳路线）：包成单元素列表，兼容原有循环逻辑
        routes = [route_list] if isinstance(route_list, dict) else route_list
        for route in routes:
            over_pay = ""  # 标记是否超出预算，记录理由
            route_budget = calc_route_budget(route, poi_list, member_info=member_info)
            if user_max_budget is not None:
                if route_budget["total"][0] > user_max_budget:
                    over_pay = "该路线最低花销超出用户预算范围"
                if route_budget["total"][1] > user_max_budget:
                    over_pay = "该路线最高花销超出用户预算范围"
            budget_detail.append({
                "route_id": route.get("route_id", "r0"),
                "route_name": route.get("route_name", "最佳路线"),
                "estimator": route_budget,
                "over_pay": over_pay
            })
        update_state["budget_detail"] = budget_detail
        update_state["stop_reason"] = "none"
        trace.append({
            "node": "budget_estimator",
            "event": "success",
            "msg": "预算估算成功"
        })
    except Exception as e:
        print("=====节点异常详情=====", e)
        update_state["stop_reason"] = "error"
        update_state["error"] = f"budget_estimator预算异常信息: {str(e)}"
        trace.append({
            "node": "budget_estimator",
            "event": "error",
            "msg": f"budget_estimator预算异常信息: {str(e)}"
        })
        update_state["trace"] = trace
    return update_state
