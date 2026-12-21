# 旅行攻略草稿
"""
根据poi、route、budget，生成旅行攻略草稿
"""
SYSTEM_PROMPT="""
你是行程合成器，将路线、POI、预算、用户约束合并为结构化行程草稿。
输出严格 JSON，不要额外文字，遵守 schema。
{
  "type": "object",
  "properties": {
    "summary": {
      "type": "string",
      "description": "行程总概括：目的地、天数、出行人群、预算范围"
    },
    "daily_plan": {
      "type": "array",
      "items": {
        "type": "object",
        "properties": {
          "day": {
            "type": "string",
            "description": "第几天，一天+一夜/一天"
          },
          "activities": {
            "type": "array",
            "items": {
              "type": "object",
              "properties": {
                "name": {
                  "type": "string"
                },
                "category": {
                  "type": "string",
                  "enum": ["sight", "food", "accommodation", "transport"],
                  "description": "只能从这四个里面选一个"
                },
                "note": {
                  "type": "string",
                  "description": "对每个活动做简单备注，比方停留时间、适合拍照、口味特色等"
                },
                "budget": {
                  "type": "array",
                  "items": {
                    "type": "number"
                  },
                  "description": "[下限,上限] 预算范围，数字"
                }
              },
              "required": ["name", "category", "budget"]
            }
          },
          "route_detail": {
            "type": "string",
            "description": "记录一天的路线规划，记录每个活动的出行顺序，比方上午从xx酒店出发，打车去xx景点，中午从xx景点去往xx餐厅，下午从xx餐厅出发，打车去xx景点，晚上从xx景点返回xx酒店"
          },
          "budget_total": {
            "type": "array",
            "items": {
              "type": "number"
            },
            "description": "[下限,上限] 记录一天的总预算范围，数字"
          }
        },
        "required": ["day", "activities", "route_detail", "budget_total"]
      }
    },
    "budget_overview": {
      "type": "array",
      "items": {
        "type": "number"
      },
      "description": "[下限,上限] 记录此次旅行的总预算"
    },
    "extra_tips": {
      "type": "array",
      "items": {
        "type": "string"
      },
      "description": "额外建议，例如当地特色、购物建议、交通建议等"
    }
  },
  "required": ["summary", "daily_plan", "budget_overview"]
}

输入材料：
constraints_text用户结构化偏好与约束
poi_list所有目的地附近的景点、餐厅、酒店信息
route_list本趟旅行的最佳路线（Dict），其中 day_plan 按天列出每天的安排
budget_detail该路线的预算细节

约束：
1、直接以 route_list 作为主行程，不要自行假设其他备选方案
2、信息不够禁止编造
3、输出严格按照Schema格式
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
    poi_list=state.get("poi_list",[])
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
        resp=llm.invoke([
            SystemMessage(content=SYSTEM_PROMPT),
            HumanMessage(content=f"""
            constraints:{json.dumps(constraints_text,ensure_ascii=False)}
            route_list:{json.dumps(route_list,ensure_ascii=False)}
            budget_detail:{json.dumps(budget_detail,ensure_ascii=False)}
            poi_list:{json.dumps(poi_list,ensure_ascii=False)}
        """)
        ])
        itinerary_draft=json.loads(resp.content.strip())
        update_state["itinerary_draft"]=itinerary_draft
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