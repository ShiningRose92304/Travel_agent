from state import State
from typing import Dict,Any
from langchain_core.messages import SystemMessage,HumanMessage
from langchain_core.language_models import BaseChatModel
from schemas.llm_outputs import PreferenceExtraction, LLMOutputValidationError, parse_llm_output, prompt_schema
from tools.llm_cost import record_llm_usage
REQUIRED_FIELDS=[
    "destination",
    "total_budget",
    "travel_preferences",
    "travel_days",
    "travel_members"
]

SYSTEM_PROMPT="""
你是旅行Agent的偏好收集器。
任务：拿到用户旅行需求和偏好信息，过滤无效信息、矛盾信息，找出缺失的【必要字段】，返回筛选后的用户旅行需求。
旅行需求相关字段：
1、此次旅行的人数total_members（必要字段）、特别关注人群类型（非必要，多选：老人、小孩、孕妇）
2、旅游总天数total_travel_days（必要字段）、起始、终止日期
3、目的地destination（必要字段）
4、偏好（非必要，例如：景点偏好、饮食偏好、住宿偏好、特别注意（老人小孩孕妇不友好的项目））
5、总预算total_budget（必要字段，单位:元）、各类消费预算（非必要，景点、餐饮、住宿、交通）

输出严格符合以下 JSON Schema 的纯 JSON，禁止额外文本：
""" + prompt_schema(PreferenceExtraction) + """

字段说明：
1、is_complete：true 表示全部信息齐全；false 表示存在缺失
2、fail_reason：告知用户必要信息不齐全、缺乏哪些必要字段；is_complete=true 时为空字符串
3、raw_preferences_text：过滤掉无效信息、矛盾信息后的用户原始输入

规则：
1. MVP限制：最多只追问一轮，不要拆分多轮提问，缺失多个字段合并到一句话提问；
2. 如果用户部分模糊，可以保留，不要过度追问；
3. fail_reason语言友好自然，不要输出JSON标记给用户看；
4. 用户输入为空时，全部字段标记缺失，礼貌请用户描述旅行需求。
"""
def collect_preference(state: State,llm: BaseChatModel)->Dict[str,Any]:
    query_text=state.get("query_text","")
    trace=state.get("trace",[])
    curr_step=state.get("curr_iterator",0)
    raw_preferences_text=state.get("raw_preferences_text","")
    update_state: Dict[str,Any]={}
    update_state["error"]=None
    try:
        trace.append({
            "node":"preference_collector",
            "event":"llm_start",
            "step": curr_step,
            "args":f"入参：用户需求和偏好：{query_text}",
            "raw_preferences_exist":raw_preferences_text is not None
        })
        resp=llm.invoke([
            SystemMessage(content=SYSTEM_PROMPT),
            HumanMessage(content=f"用户旅行需求描述：{query_text}")
        ])
        record_llm_usage(resp, "preference_collector", trace)
        parsed = parse_llm_output(PreferenceExtraction, resp.content)
        is_complete = parsed.is_complete
        fail_reason = parsed.fail_reason
        raw_preferences_text = parsed.raw_preferences_text
        if not is_complete:
            # 走追问环节
            update_state["stop_reason"]="missing_required_info"
            trace.append({
                "node":"preference_collector",
                "event":"missing_required_info",
                "ask_text":fail_reason
            })
            update_state["trace"]=trace
            update_state["output_text"]=fail_reason
            return update_state
        else:
            update_state["raw_preferences_text"]=raw_preferences_text
            trace.append({
                "node":"preference_collector",
                "event":"llm_end",
                "msg":f"出参：用户原始偏好文本收集成功：{raw_preferences_text}"
            })
            update_state["trace"]=trace
    except Exception as e:
        update_state["stop_reason"]="error"
        err_msg=f"preference_collector执行异常：{str(e)}"
        trace.append({
            "node":"preference_collector",
            "event":"validation_error" if isinstance(e, LLMOutputValidationError) else "error",
            "msg":err_msg
        })
        update_state["error"]=err_msg
        update_state["trace"]=trace
    return update_state


        