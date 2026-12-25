"""工具与节点输出契约（schemas/tools.py）的单元测试。"""
import pytest
from pydantic import ValidationError

from nodes import route_planner as route_planner_mod
from schemas.tools import BudgetDetail, Poi, Route


def test_poi_alias_and_canonical_output():
    """旧别名 name/category 可归一化，输出只保留规范字段（无双套字段）。"""
    poi = Poi.model_validate({
        "name": "西湖",
        "category": "sight",
        "poi_score": "4.5",
        "poi_name": "西湖",
        "poi_type": "sight",
        "legacy_unknown": "忽略",
    })
    data = poi.model_dump()
    assert data["poi_name"] == "西湖"
    assert data["poi_type"] == "sight"
    assert data["poi_score"] == 4.5
    assert "name" not in data
    assert "category" not in data
    assert "legacy_unknown" not in data


def test_poi_rejects_invalid_type():
    with pytest.raises(ValidationError):
        Poi.model_validate({"poi_name": "西湖", "poi_type": "unknown"})
    with pytest.raises(ValidationError):
        Poi.model_validate({"poi_name": "西湖", "poi_type": "sight", "poi_score": 9.0})


def test_route_alias_and_no_duplicate_plan():
    """daily_plan 别名归一为 day_plan，输出不再重复写两份。"""
    route = Route.model_validate({
        "route_id": "r1",
        "travel_days": "2",
        "daily_plan": [{"day": 1, "selected_poi_ids": ["B001"]}],
    })
    data = route.model_dump()
    assert data["travel_days"] == 2
    assert data["day_plan"][0]["day"] == 1
    assert "daily_plan" not in data


def test_budget_detail_structure():
    detail = BudgetDetail.model_validate({
        "daily_budget": [{"day": 1, "categories": {"sight": [10.0, 20.0]}, "total": [10.0, 20.0]}],
        "total_budget": [10.0, 20.0],
        "over_pay": "",
    })
    data = detail.model_dump()
    assert data["daily_budget"][0]["categories"]["sight"] == [10.0, 20.0]
    assert data["transport_budget"] == [0.0, 0.0]
    assert data["over_pay"] == ""


def test_route_planner_rejects_dirty_tool_output(empty_state, monkeypatch):
    """node 边界校验拦住工具返回的脏数据，早停并写 error trace。"""
    monkeypatch.setattr(route_planner_mod, "generate_route", lambda **kwargs: {"travel_days": -1})
    state = empty_state.copy()
    state["constraints_text"] = {"time": {"travel_days": 2}}
    state["poi_list"] = [{"poi_name": "西湖", "poi_type": "sight"}]

    update = route_planner_mod.route_planner(state)
    assert update["stop_reason"] == "error"
    assert "route_planner" in update["error"]
    assert any(t.get("event") == "error" for t in update["trace"])
