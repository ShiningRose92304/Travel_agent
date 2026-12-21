# 旅行攻略草稿
"""
根据poi、route、budget，生成旅行攻略草稿
"""
SYSTEM_PROMPT = """
你是一个优秀的旅行攻略撰写专家。
请严格按照下面给到的用户偏好约束、行程方案、预算明细来生成旅行攻略。

约束：
1、只使用提供的信息总结撰写，禁止编造不存在的景点、时间、价格等信息。
2、输出结构清晰，可读性强。
"""
from state import State
from typing import Dict,Any
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import SystemMessage, HumanMessage
import json
def itinerary_synthesizer(state: State,llm:BaseChatModel) -> Dict[str,Any]:
    update_state:Dict[str,Any]={}
    constraints_text=state.get("constraints_text",{})
    route_list=state.get("route_list",[])
    budget_detail=state.get("budget_detail",{})
    trace=state.get("trace",[])
    if not constraints_text:
        update_state["error"]=f"itinerary_synthesizer: 缺少用户结构化偏好输入"
        update_state["stop_reason"]="error"
        trace.append({
            "node":"itinerary_synthesizer",
            "event":"input_missing",
            "msg":"缺少用户结构化偏好输入"
        })
        update_state["trace"]=trace
        return update_state
    if len(route_list)==0:
        update_state["error"]=f"itinerary_synthesizer: 缺少路线列表输入"
        update_state["stop_reason"]="error"
        trace.append({
            "node":"itinerary_synthesizer",
            "event":"input_missing",
            "msg":"缺少路线列表输入"
        })
        update_state["trace"]=trace
        return update_state
    try:
        resp = llm.invoke([
          SystemMessage(content=SYSTEM_PROMPT),
          HumanMessage(content=f"""
          【用户偏好与约束】
          {json.dumps(constraints_text, ensure_ascii=False)}

          【推荐行程方案】
          {json.dumps(route_list, ensure_ascii=False)}

          【预算明细】
          {json.dumps(budget_detail, ensure_ascii=False)}

          请基于上面全部信息，生成一份完整旅行攻略。
          """)
        ])
        itinerary_draft=json.loads(resp.content.strip())
        update_state["itinerary_draft"]=itinerary_draft
        update_state["output_text"]=itinerary_draft
        update_state["stop_reason"]="none"
        trace.append({
            "node":"itinerary_synthesizer",
            "event":"success",
            "msg":"生成行程草稿成功"
        })
        update_state["trace"]=trace
    except Exception as e:
        update_state["error"]=f"itinerary_synthesizer: {str(e)}"
        update_state["stop_reason"]="error"
        trace.append({
            "node":"itinerary_synthesizer",
            "event":"error",
            "msg":str(e)
        })
        update_state["trace"]=trace
    return update_state