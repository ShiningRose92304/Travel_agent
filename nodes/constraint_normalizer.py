# 约束规范
"""
拿到包含所有必要关键词的用户输入文本
做关键词分类，结构化输出
靠llm，给prompt、做异常兜底
"""
import json
from state import State
from typing import Dict,Any
from langchain_core.messages import SystemMessage, HumanMessage
from langchain_core.language_models import BaseChatModel
SYSTEM_PROMPT="""
你是旅行Agent的约束归一处理器，拿到用户自然语言描述提取为结构化JSON

SCHEMA:
{
  "destination": string|null,
  "time": {
    "travel_days": int|null,
    "start_date": string|null,
    "end_date": string|null
  },
  "budget": {
    "total_budget": int|null,
    "accommodation": int|null,
    "food": int|null,
    "transport": int|null
  },
  "preferences": array[string],
  "member": {
    "people_desc": string|null,
    "accessibility": bool|null
  },
  "constraint_summary_readable": string
}

字段注释：
1、destination：旅行目的地
2、time：出行时间，包含出行天数、start_date/end_date尽可能提取，没有就null
3、budget：预算，包含总预算、住宿、餐饮和交通
4、preferences：偏好，包含用户希望旅行时考虑的因素，如景点、美食、文化等
5、member：出行成员，包含出行人数描述和accessibility是否有无障碍需求（轮椅、老人行动不便等）true/false/null；
6、constraint_summary_readable：生成简短中文可读摘要，给用户阅读，例如："目的地杭州，2天1晚，总预算1500元，偏好美食自然风光，亲子出行"

规则：
1. 只做信息抽取，不要编造不存在信息；
2. 输出只能返回纯JSON文本，不要markdown、```json标记，不要额外解释文字；
3. 预算全部为人民币数字；
4. preferences不能为空数组时至少放一个元素，无明确偏好填[]。
"""
def constraint_normalizer(state: State,llm: BaseChatModel)-> Dict[str,Any]:
    update_state: Dict[str,Any]={}
    raw_preferences_text=state.get("raw_preferences_text","")
    trace=state.get("trace",[])
    curr_step=state.get("curr_iterator",0)
    if not raw_preferences_text:
        update_state["error"]=f"constraint_normalizer: 缺少原始偏好文本字段raw_preferences_text"
        update_state["stop_reason"]="error"
        trace.append({
            "node":"constraint_normalizer",
            "event":"input_missing",
            "msg":"缺少原始偏好文本字段raw_preferences_text"
        })
        update_state["trace"]=trace
        return update_state
    try:
        trace.append({
            "node":"constraint_normalizer",
            "event":"start",
            "step": curr_step,
            "raw_preferences_text":raw_preferences_text
        })
        resp=llm.invoke([
            SystemMessage(content=SYSTEM_PROMPT),
            HumanMessage(content=raw_preferences_text)
        ])
        constraint=json.loads(resp.content.strip())
        update_state["stop_reason"]="none"
        update_state["constraints_text"]=constraint
        trace.append({
            "node":"constraint_normalizer",
            "event":"success",
            "parsed_constraints":constraint
        })
    except Exception as e:
        print("=====节点异常详情=====", e)
        err_msg=f"constraint_normalizer解析失败: {str(e)}"
        update_state["error"]=err_msg
        update_state["stop_reason"]="error"
        trace.append({
            "node":"constraint_normalizer",
            "event":"error",
            "msg":err_msg
        })
    update_state["trace"]=trace
    return update_state