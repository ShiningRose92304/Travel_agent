"""
1、正常情况：根据锁定的poi规划唯一最佳路线，route_list 为 Dict，按天给出安排
2、没有poi
3、没有目的地（constraints_text有问题）
"""
from nodes.route_planner import route_planner


def test_route_planner_normal(empty_state):
    state = empty_state.copy()
    state["constraints_text"] = {
        "time": {"travel_days": 2},
        "member": {"people_desc": "亲子家庭", "accessibility": False}
    }
    # 模拟poi搜索返回数据；无 location 时工具自动降级为评分排序，不会发网络请求
    state["poi_list"] = [
        {"name": "西湖", "category": "sight"},
        {"name": "灵隐寺", "category": "sight"}
    ]
    update = route_planner(state)
    assert update["stop_reason"] == "none"
    assert isinstance(update["route_list"], dict)
    assert len(update["route_list"]["day_plan"]) == 2
    assert update["route_list"]["day_plan"][0]["day"] == 1
    assert update["route_list"]["day_plan"][0]["selected_poi_ids"]


def test_route_planner_empty_poi(empty_state):
    state = empty_state.copy()
    state["constraints_text"] = {"time": {"travel_days": 2}}
    state["poi_list"] = []
    update = route_planner(state)
    assert update["stop_reason"] == "error"
    assert "没有查询到目的地附近" in update["error"]
