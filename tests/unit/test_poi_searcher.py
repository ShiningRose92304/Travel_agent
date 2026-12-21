"""
1、正常情况：从结构化用户偏好中拿到用户目的地，在目的地附近锁定10个POI，返回POI名称和地址
2、没有拿到用户目的地，返回空列表
"""
from nodes.poi_searcher import poi_searcher

def test_poi_searcher_normal(empty_state):
    state = empty_state.copy()
    state["constraints_text"] = {
        "destination":"杭州",
        "preferences":["自然风光","美食"]
    }
    update = poi_searcher(state)
    assert update["stop_reason"] == "none"
    assert "poi_list" in update
    assert isinstance(update["poi_list"], list)

def test_poi_searcher_no_destination(empty_state):
    state = empty_state.copy()
    state["constraints_text"] = {"destination":None}
    update = poi_searcher(state)
    assert update["stop_reason"] == "error"
    assert "缺少目的地destination" in update["error"]
