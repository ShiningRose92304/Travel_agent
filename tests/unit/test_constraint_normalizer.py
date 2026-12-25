import json
import pytest
from langchain_core.language_models import FakeListChatModel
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


def test_constraint_normalizer_alias_and_normalization(empty_state):
    """LLM 使用旧别名与额外字段时，由 Pydantic 归一化为规范契约。"""
    mock_output = json.dumps({
        "destination": "杭州",
        "time": {"total_travel_days": "3", "start_date": None, "end_date": None},
        "budget": {"total_budget": "3000"},
        "preferences": ["自然风光"],
        "member_info": {"total_members": 2, "special_groups": ["轮椅"]},
        "constraint_summary_readable": "额外字段应被忽略",
    })
    fake_llm = FakeListChatModel(responses=[f"```json\n{mock_output}\n```"])
    state = empty_state.copy()
    state["raw_preferences_text"] = "我想去杭州玩3天，2个人，预算3000，坐轮椅"

    update = constraint_normalizer(state, llm=fake_llm)
    assert update["stop_reason"] == "none"
    c = update["constraints_text"]
    assert c["time"]["travel_days"] == 3
    assert c["budget"]["total_budget"] == 3000
    assert c["member"]["count"] == 2
    assert c["member"]["people_desc"] == "轮椅"
    assert c["member"]["accessibility"] is True
    assert "member_info" not in c
    assert "constraint_summary_readable" not in c


@pytest.mark.parametrize("broken_output", [
    "这不是 JSON",
    '```json\n{"destination": "杭州", "time": {"travel_days": "abc"}}\n```',
    json.dumps({"time": {"travel_days": 2}}),  # 缺少必填 destination
])
def test_constraint_normalizer_invalid_llm_output(empty_state, broken_output):
    """非法 JSON 或不满足契约时早停并写 validation_error trace。"""
    fake_llm = FakeListChatModel(responses=[broken_output])
    state = empty_state.copy()
    state["raw_preferences_text"] = "杭州玩2天"

    update = constraint_normalizer(state, llm=fake_llm)
    assert update["stop_reason"] == "error"
    assert update["error"]
    assert any(t.get("event") == "validation_error" for t in update["trace"])

