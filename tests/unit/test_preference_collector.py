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
from langchain_core.language_models import FakeListChatModel
from nodes.preference_collector import collect_preference
def test_preference_collector_all_fields_ok(empty_state,llm):
    """case1 用户输入全部信息齐全，不需要追问"""
    user_input = "我想去杭州玩3天，2个人，预算3000元，喜欢自然风光和美食"
    empty_state["query_text"] = user_input
    update = collect_preference(state=empty_state, llm=llm)
 
    assert update["error"] is None
    assert "raw_preferences_text" in update
    assert len(update["trace"]) >0

# def test_preference_collector_missing_fields_need_ask(empty_state, llm):
#     """case2 用户缺少字段，stop_reason=need_user_input，返回追问话术"""
#     mock_return_json = json.dumps({
#         "is_complete": False,
#         "fail_reason":"缺乏出行总预算和出行天数，无法提取完整偏好信息",
#     })
#     llm.responses = [mock_return_json]

#     state = empty_state.copy()
#     state["query_text"] = "我想去杭州旅游，带孩子"

#     update = collect_preference(state, llm=llm)
#     assert update["stop_reason"] == "missing_required_info"
#     assert update["fail_reason"] == "缺乏出行总预算和出行天数，无法提取完整偏好信息"

# def test_preference_collector_llm_broken_json(empty_state, llm):
#     """case3 LLM返回非法JSON，捕获异常 stop_reason=error"""
#     llm.responses = ["这不是json，乱输出"]
#     state = empty_state.copy()
#     state["query_text"] = "杭州旅游"
#     update = collect_preference(state, llm=llm)
#     assert update["stop_reason"] == "error"
#     assert update["error"] is not None


def test_preference_collector_complete_with_fence(empty_state):
    """LLM 返回带 ```json 围栏时，Pydantic 清洗并校验通过。"""
    out = json.dumps({
        "is_complete": True,
        "fail_reason": "",
        "raw_preferences_text": "杭州3天2人预算3000喜欢自然风光和美食",
    })
    fake_llm = FakeListChatModel(responses=[f"```json\n{out}\n```"])
    state = empty_state.copy()
    state["query_text"] = "我想去杭州玩3天，2个人，预算3000元，喜欢自然风光和美食"

    update = collect_preference(state, llm=fake_llm)
    assert update["error"] is None
    assert update["raw_preferences_text"] == "杭州3天2人预算3000喜欢自然风光和美食"


def test_preference_collector_missing_fields(empty_state):
    """is_complete=false 时走追问早停，并保留 LLM 给出的追问话术。"""
    out = json.dumps({"is_complete": False, "fail_reason": "请补充目的地和预算"})
    fake_llm = FakeListChatModel(responses=[out])
    state = empty_state.copy()
    state["query_text"] = "我想去旅游"

    update = collect_preference(state, llm=fake_llm)
    assert update["stop_reason"] == "missing_required_info"
    assert update["output_text"] == "请补充目的地和预算"
    assert any(t.get("event") == "missing_required_info" for t in update["trace"])


def test_preference_collector_invalid_output(empty_state):
    """非法 JSON 或缺少 is_complete 时早停并写 validation_error trace。"""
    fake_llm = FakeListChatModel(responses=["这不是 JSON"])
    state = empty_state.copy()
    state["query_text"] = "杭州3天"

    update = collect_preference(state, llm=fake_llm)
    assert update["stop_reason"] == "error"
    assert any(t.get("event") == "validation_error" for t in update["trace"])
