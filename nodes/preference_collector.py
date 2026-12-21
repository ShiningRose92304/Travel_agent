# 用户偏好
"""
识别MVP关键词，判断有无缺失，
有做二次询问
无则直接流转到constraint_normalizer节点
该节点的核心还是靠llm识别，除了基本流程、还需要做异常兜底
"""
import json
from state import State
from typing import Dict,Any
from langchain_core.messages import SystemMessage,HumanMessage
from langchain_core.language_models import BaseChatModel
REQUIRED_FIELDS=[
    "destination",
    "total_budget",
    "travel_preferences",
    "travel_days",
    "travel_members"
]

SYSTEM_PROMPT="""
你是旅行Agent的偏好收集器。
任务：分析用户旅行需求，判断已经拥有哪些信息，找出缺失的【核心必要字段】。
核心必要字段列表：
1. destination：旅行目的地城市/地点
2. travel_days：出行天数、出发结束时间
3. total_budget：整体预算（人民币）
4. travel_preference：兴趣偏好，例如自然风光、博物馆、美食、逛街、拍照等
5. travel_member：同行人员，单人、亲子家庭、老人、有无无障碍需求

输出严格返回JSON，禁止额外文本：
{{
  "has_all_required": bool, // true全部信息齐全；false存在缺失
  "missing_fields": ["字段名1","字段名2"],
  "ask_user_text": "给用户的追问话术，如果has_all_required=true则为空字符串"
}}

规则：
1. MVP限制：最多只追问一轮，不要拆分多轮提问，缺失多个字段合并到一句话提问；
2. 如果用户部分模糊，可以保留，不要过度追问；
3. ask_user_text语言友好自然，不要输出JSON标记给用户看；
4. 用户输入为空时，全部字段标记缺失，礼貌请用户描述旅行需求。
"""
def collect_preference(state: State,llm: BaseChatModel)->Dict[str,Any]:
    query_text=state.get("query_text","")
    messages=state.get("messages",[])
    trace=state.get("trace",[])
    curr_step=state.get("curr_iterator",0)
    raw_preferences_text=state.get("raw_preferences_text","")
    update_state: Dict[str,Any]={}
    update_state["error"]=None
    try:
        trace.append({
            "node":"preference_collector",
            "event":"start",
            "step": curr_step,
            "query_text":query_text,
            "raw_preferences_exist":raw_preferences_text is not None
        })
        user_prompt=query_text
        if raw_preferences_text:
            user_prompt=f"历史用户描述：{raw_preferences_text}\n新一轮补充：{query_text}"
        resp=llm.invoke([
            SystemMessage(content=SYSTEM_PROMPT),
            HumanMessage(content="f用户旅行需求描述：{user_prompt}")
        ])
        llm_output=json.loads(resp.content)
        has_all_required=llm_output["has_all_required"]
        missing_fields=llm_output["missing_fields"]
        ask_user_text=llm_output["ask_user_text"]
        if not has_all_required:
            # 走追问环节
            update_state["stop_reason"]="need_user_input"
            update_state["output_text"]=ask_user_text
            new_msg={"role":"assistant","content":ask_user_text}
            update_state["messages"]=messages+[new_msg]
            trace.append({
                "node":"preference_collector",
                "event":"need_user_input",
                "missing_fields":missing_fields,
                "ask_text":ask_user_text
            })
        else:
            update_state["raw_preferences_text"]=user_prompt
            update_state["stop_reason"]="none"
            trace.append({
                "node":"preference_collector",
                "event":"end",
                "msg":"所有必填字段都已收集完"
            })
        update_state["trace"]=trace
    except Exception as e:
        update_state["stop_reason"]="error"
        err_msg=f"preference_collector执行异常：{str(e)}"
        trace.append({
            "node":"preference_collector",
            "event":"error",
            "msg":err_msg
        })
        update_state["error"]=err_msg
    return update_state


        