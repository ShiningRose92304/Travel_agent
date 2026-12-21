"""
1、正常情况：根据唯一路线（Dict）和poi计算各类预算
2、没有poi
3、没有route
"""
from nodes.budget_estimator import budget_estimator


def test_budget_estimator_normal(empty_state):
    state = empty_state.copy()
    state["constraints_text"] = {"budget": {"total_budget": 1500}}
    state["poi_list"] = [{"name": "西湖"}]
    state["route_list"] = {
        "route_id": "r1",
        "route_name": "杭州两日游",
        "day_plan": [
            {"day": 1, "selected_poi_ids": ["西湖"], "activities": ["西湖"]}
        ],
        "accommodation_poi_id": None
    }
    update = budget_estimator(state)
    assert update["stop_reason"] == "none"
    detail = update["budget_detail"]
    assert isinstance(detail, dict)
    for key in (
        "daily_budget", "total_budget", "sight_budget", "food_budget",
        "accommodation_budget", "transport_budget", "note", "source", "updated_at",
    ):
        assert key in detail
    assert isinstance(detail["daily_budget"], list)
    assert detail["total_budget"][0] <= detail["total_budget"][1]


def test_budget_estimator_no_route(empty_state):
    state = empty_state.copy()
    state["route_list"] = {}
    update = budget_estimator(state)
    assert update["stop_reason"] == "error"
    assert "没有规划路线" in update["error"]
