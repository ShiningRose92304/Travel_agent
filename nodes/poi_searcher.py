# 地图搜索
"""
工具：搜索poi
根据contraint_normalizer提供的destination和preferences，搜索poi
查询内容：景观、餐厅、住宿
查询维度：位置、价位、评价、营业时间
列出poi list
"""
from state import State
from typing import Dict,Any
from schemas.tools import Poi
from tools.poi_api import search_poi
def poi_searcher(state: State)->Dict[str,Any]:
    update_state:Dict[str,Any]={}
    constraints_text=state.get("constraints_text",{})
    trace=state.get("trace",[])
    destination=constraints_text.get("destination",None)
    preferences=constraints_text.get("preferences",[])
    if not destination:
        update_state["error"]=f"poi_searcher: 缺少目的地destination"
        update_state["stop_reason"]="error"
        trace.append({
            "node":"poi_searcher",
            "event":"input_missing",
            "msg":"缺少目的地destination"
        })
        update_state["trace"]=trace
        return update_state
    try:
        poi_list=[Poi.model_validate(p).model_dump() for p in search_poi(destination,preferences)]
        update_state["poi_list"]=poi_list
        update_state["stop_reason"]="none"
        trace.append({
            "node":"poi_searcher",
            "event":"success",
            "msg":f"poi搜索成功:{poi_list}"
        })
        update_state["trace"]=trace
    except Exception as e:
        update_state["error"]=f"poi_searcher: poi搜索失败，错误信息为{str(e)}"
        update_state["stop_reason"]="error"
        trace.append({
            "node":"poi_searcher",
            "event":"error",
            "msg":f"poi搜索失败，错误信息为{str(e)}"
        })  
        update_state["trace"]=trace
    return update_state
