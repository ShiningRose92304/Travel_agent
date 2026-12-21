import json
from nodes.constraint_normalizer import constraint_normalizer
"""
1、拿到完整的用户偏好草稿
2、拿不到用户偏好草稿
"""
def test_constraint_normalizer_normal(empty_state, mock_llm):
    """case：正常抽取结构化约束"""
    mock_output = json.dumps({
        "destination":"杭州",
        "time":{"travel_days":2,"start_date":None,"end_date":None},
        "budget":{"total_budget":1500,"accommodation":None,"food":None,"transport":None},
        "preferences":["自然风光","亲子"],
        "member":{"people_desc":"亲子家庭","accessibility":False},
        "constraint_summary_readable":"目的地杭州，2天，总预算1500元，偏好自然风光，亲子出行"
    })
    mock_llm.responses = [mock_output]

    state = empty_state.copy()
    state["raw_preferences_text"] = "我想去杭州玩2天，预算1500，喜欢自然风光，亲子出行"

    update = constraint_normalizer(state, llm=mock_llm)
    assert update["stop_reason"] == "none"
    cons = update["constraints_text"]
    assert cons["destination"] == "杭州"
    assert cons["time"]["travel_days"] ==2
    assert cons["budget"]["total_budget"] == 1500

def test_constraint_normalizer_no_raw_text(empty_state, mock_llm):
    """case：缺少raw_preferences_text输入，触发error"""
    state = empty_state.copy()
    state["raw_preferences_text"] = None
    update = constraint_normalizer(state, llm=mock_llm)
    assert update["stop_reason"] == "error"
    assert "缺少原始偏好文本" in update["error"]

