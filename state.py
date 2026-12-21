# 状态
from typing import TypedDict,List, Dict,Optional,Literal,Any
from langchain_core.messages import BaseMessage
"""
state的定义需要层次清晰，比方用户偏好text、旅游方案text就不要用没有结构的str类型，最好用Dict做层次区分；
另外，state属性的作用定位可以丰富一点，比方budget不仅仅用int显示总预算，可以用Dict区分不同消费的预算
"""
class State(TypedDict):
    # ------------------llm相关------------------
    query_text: str
    messages: List[BaseMessage]
    final_answer: Optional[str]
    stop_reason: Optional[Literal["completed","error","safety_block","need_user_input","none"]]
    error: Optional[str]
    trace: List[Dict[str, Any]]
    max_iterator: int
    curr_iterator: int
    # ------------------业务节点相关------------------
    """
    节点之间的联系需要靠node关联，所以每个业务节点的产出都会写入state
    """
    raw_preferences_text: Optional[str] # 收集器拿到原生状态偏好文本
    constraints_text: Dict[str, Any] # 你可以把Dict看成json对象
    poi_list: List[Dict[str, Any]]
    route_list: Dict[str, Any]
    weather_info: Optional[Dict[str, Any]] # 目的地天气预报结果
    budget_detail: Optional[Dict[str, Any]] # 整趟旅程预算明细：daily_budget / total_budget / 各分类预算 / note / source / updated_at
    itinerary_draft: Optional[Dict[str,Any]]
    risks_and_alternatives: Optional[List[str]]
    user_confirmation_required: Optional[Dict[str, Any]]
    output_text: str