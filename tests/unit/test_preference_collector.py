"""
node test，本质就是模拟该节点运行，判断有无逻辑问题
入参：state、llm(用户输入，判断node输出是否正常)
出参：update_state
"""
"""
拿到用户需求和偏好，测试三种情况：
1、正常情况，用户需求已知、用户偏好明确
2、内容不齐全，比方缺少目的地、预算、出行天数、出游人数等
3、异常情况：也就是不可控的llm，比方llm输出不符合规范
"""
import json
from langchain_core.messages import AIMessage
from nodes.preference_collector import collect_preference

def test_preference_collector_all_fields_ok(empty_state, mock_llm):
    """case1 用户输入全部信息齐全，不需要追问"""
    mock_return_json = json.dumps({
        "has_all_required": True,
        "missing_fields": [],
        "ask_user_text": ""
    })
    mock_llm.responses = [mock_return_json]

    state = empty_state.copy()
    state["query_text"] = "我想去杭州玩2天，预算1500，喜欢自然风光，亲子出行"

    update = collect_preference(state, llm=mock_llm)

    assert update["stop_reason"] == "none"
    assert update["error"] is None
    assert "raw_preferences_text" in update
    assert len(update["trace"]) >0

def test_preference_collector_missing_fields_need_ask(empty_state, mock_llm):
    """case2 用户缺少字段，stop_reason=need_user_input，返回追问话术"""
    mock_return_json = json.dumps({
        "has_all_required": False,
        "missing_fields":["total_budget","travel_days"],
        "ask_user_text":"请告诉我你的出行总预算和出行天数"
    })
    mock_llm.responses = [mock_return_json]

    state = empty_state.copy()
    state["query_text"] = "我想去杭州旅游，带孩子"

    update = collect_preference(state, llm=mock_llm)
    assert update["stop_reason"] == "need_user_input"
    assert update["output_text"] == "请告诉我你的出行总预算和出行天数"
    assert update["error"] is None

def test_preference_collector_llm_broken_json(empty_state, mock_llm):
    """case3 LLM返回非法JSON，捕获异常 stop_reason=error"""
    mock_llm.responses = ["这不是json，乱输出"]
    state = empty_state.copy()
    state["query_text"] = "杭州旅游"
    update = collect_preference(state, llm=mock_llm)
    assert update["stop_reason"] == "error"
    assert update["error"] is not None
