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
from schemas.tools import BudgetDetail
from tools.budget_calc import calc_route_budget


def budget_estimator(state: State) -> Dict[str, Any]:
    update_state: Dict[str, Any] = {}
    route_list = state.get("route_list") or {}
    poi_list = state.get("poi_list") or []
    trace = state.get("trace") or []
    constraints_text = state.get("constraints_text") or {}
    member_info = constraints_text.get("member") or {}
    time_info = constraints_text.get("time") or {}
    travel_days = time_info.get("travel_days")
    budget = constraints_text.get("budget") or {}
    user_max_budget = budget.get("total_budget")  # None 表示用户未设预算上限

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
        # route_list 是唯一最佳路线（Dict）；预算明细改为 Dict[str, Any] 直接写入
        budget_detail = calc_route_budget(
            route_list,
            poi_list,
            member_info=member_info,
            travel_days=travel_days,
        )
        # 额外保留字段：是否超出用户设定的预算上限
        over_pay = ""
        if user_max_budget is not None:
            low, high = budget_detail["total_budget"]
            if low > user_max_budget:
                over_pay = "该路线最低花销超出用户预算范围"
            elif high > user_max_budget:
                over_pay = "该路线最高花销超出用户预算范围"
        budget_detail["over_pay"] = over_pay
        update_state["budget_detail"] = BudgetDetail.model_validate(budget_detail).model_dump()
        update_state["stop_reason"] = "none"
        trace.append({
            "node": "budget_estimator",
            "event": "success",
            "msg": f"预算估算成功:{budget_detail}"
        })
        update_state["trace"] = trace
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
