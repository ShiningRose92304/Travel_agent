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
from tools.route_api import format_route_for_llm
from tools.budget_calc import format_budget_for_llm
from tools.llm_cost import record_llm_usage
import json
def itinerary_synthesizer(state: State,llm:BaseChatModel) -> Dict[str,Any]:
    update_state:Dict[str,Any]={}
    constraints_text=state.get("constraints_text",{})
    route_list=state.get("route_list",[])
    budget_detail=state.get("budget_detail",{})
    poi_list=state.get("poi_list",[])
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
        
        route_text = format_route_for_llm(route_list, poi_list) or json.dumps(route_list, ensure_ascii=False)
        budget_text = format_budget_for_llm(budget_detail, route_list, poi_list) or json.dumps(budget_detail, ensure_ascii=False)
        args_text=f"""入参：用户偏好结构化文本：{constraints_text}
路线列表：{route_text}
预算明细：{budget_text}"""
        trace.append({
                    "node":"itinerary_synthesizer",
                    "event":"llm_start",
                    "args":args_text
                })
        resp = llm.invoke([
          SystemMessage(content=SYSTEM_PROMPT),
          HumanMessage(content=f"""
          【用户偏好与约束】
          {json.dumps(constraints_text, ensure_ascii=False)}

          【推荐行程方案】
          {route_text}

          【预算明细】
          {budget_text}

          请基于上面全部信息，生成一份完整旅行攻略。
          """)
        ])
        record_llm_usage(resp, "itinerary_synthesizer", trace)
        # 拿到普通文本数据
        # 只有当llm生成json交给python，才需要json.loads转换一下
        itinerary_draft=resp.content.strip()
        update_state["itinerary_draft"]={"content":itinerary_draft}
        update_state["output_text"]=itinerary_draft
        update_state["stop_reason"]="none"
        trace.append({
            "node":"itinerary_synthesizer",
            "event":"success",
            "msg":f"生成行程草稿成功:{itinerary_draft}"
        })
        update_state["trace"]=trace
    except Exception as e:
        resp_obj = locals().get("resp")
        raw = repr(str(getattr(resp_obj, "content", "") or "")[:300])
        print("=====节点异常详情=====", e, "LLM原始返回=", raw)
        update_state["output_text"]=f"旅行agent内部错误，无法为您生成旅行攻略"
        update_state["error"]=f"itinerary_synthesizer: {str(e)}"
        update_state["stop_reason"]="error"
        trace.append({
            "node":"itinerary_synthesizer",
            "event":"error",
            "msg":f"{e}；LLM原始返回={raw}"
        })
        update_state["trace"]=trace
    return update_state