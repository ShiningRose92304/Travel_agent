# 约束规范
"""
拿到包含所有必要关键词的用户输入文本
做关键词分类，结构化输出
靠llm，给prompt、做异常兜底
"""
from state import State
from typing import Dict,Any
from langchain_core.messages import SystemMessage, HumanMessage
from langchain_core.language_models import BaseChatModel
from schemas.llm_outputs import Constraints, LLMOutputValidationError, parse_llm_output, prompt_schema
from tools.llm_cost import record_llm_usage
SYSTEM_PROMPT = (
    """
你是旅行Agent的约束归一处理器，拿到用户自然语言描述提取为结构化JSON

输出严格符合以下 JSON Schema 的纯 JSON：
"""
    + prompt_schema(Constraints)
    + """

字段注释：
1、destination：旅行目的地
2、time：出行时间，包含出行天数 travel_days、start_date/end_date 尽可能提取，没有就填 null
3、budget：预算，包含总预算 total_budget、景观游玩 sight、住宿 accommodation、餐饮 food、交通 transport，单位：元
4、preferences：偏好，包含用户希望旅行时考虑的因素，如景点、美食、文化等；无明确偏好填 []
5、member：出行成员，包含 count（出行总人数）、people_desc（人群描述）、special_groups（老人/小孩/孕妇/轮椅）、accessibility（是否需无障碍）

规则：
1. 只做信息抽取，不要编造不存在信息；
2. 输出只能返回纯JSON文本，不要markdown、```json标记，不要额外解释文字；
3. 所有金额与天数使用整数，不要带单位。
"""
)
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
            "event":"llm_start",
            "step": curr_step,
            "args":f"入参：用户原始偏好文本：{raw_preferences_text}"
        })
        resp=llm.invoke([
            SystemMessage(content=SYSTEM_PROMPT),
            HumanMessage(content=raw_preferences_text)
        ])
        record_llm_usage(resp, "constraint_normalizer", trace)
        constraints = parse_llm_output(Constraints, resp.content)
        # model_dump把模型转为python字典
        update_state["constraints_text"] = constraints.model_dump()
        update_state["stop_reason"] = "none"
        trace.append({
            "node":"constraint_normalizer",
            "event":"llm_end",
            "parsed_constraints":f"出参：偏好结构化文本：{update_state['constraints_text']}"
        })
    except Exception as e:
        print("=====节点异常详情=====", e)
        err_msg=f"constraint_normalizer解析失败: {str(e)}"
        update_state["error"]=err_msg
        update_state["stop_reason"]="error"
        trace.append({
            "node":"constraint_normalizer",
            "event":"validation_error" if isinstance(e, LLMOutputValidationError) else "error",
            "msg":err_msg
        })
    update_state["trace"]=trace
    return update_state