import ast
import json
import pytest
from langchain_core.language_models import FakeListChatModel

from nodes.itinerary_sysnthesizer import itinerary_synthesizer
CONSTRAINTS_TEXT="""
 {
      "destination": "杭州",
      "time": {
        "travel_days": 3,
        "start_date": null,
        "end_date": null
      },
      "budget": {
        "total_budget": 3000,
        "sight": null,
        "accommodation": null,
        "food": null,
        "transport": null
      },
      "preferences": [
        "自然风光",
        "美食"
      ],
      "member_info": {
        "total_members": 2,
        "special_groups": []
      },
      "member": {
        "total_members": 2,
        "special_groups": [],
        "count": 2,
        "people_desc": "2人",
        "accessibility": false
      }
    }
"""
ROUTE_LIST="""
{'route_id': 'r1', 'route_name': '全程最佳路线（评分与距离综合）', 'travel_days': 3, 'daily_plan': [{'day': 1, 'hotel_id': 'B0H055INIF', 'hotel_name': '杭州SPACE27民宿(来福士中心万象城店)', 'selected_poi_ids': ['B0L01UG4OO', 'B0FFIA7XEF', 'B0FFFQ4R34', 'B0FFJOEX3A'], 'legs': [{'from': 'B0H055INIF', 'to': 'B0L01UG4OO', 'mode': 'walking', 'distance_km': 0.5, 'duration_min': 6, 'note': '高德路径规划估算，非实时路况'}, {'from': 'B0L01UG4OO', 'to': 'B0FFIA7XEF', 'mode': 'walking', 'distance_km': 0.9, 'duration_min': 12, 'note': '高德路径规划估算，非实时路况'}, {'from': 'B0FFIA7XEF', 'to': 'B0FFFQ4R34', 'mode': 'walking', 'distance_km': 0.4, 'duration_min': 6, 'note': '高德路径规划估算，非实时路况'}, {'from': 'B0FFFQ4R34', 'to': 'B0FFJOEX3A', 'mode': 'walking', 'distance_km': 0.4, 'duration_min': 6, 'note': '高德路径规划估算，非实时路况'}, {'from': 'B0FFJOEX3A', 'to': 'B0H055INIF', 'mode': 'walking', 'distance_km': 0.6, 'duration_min': 8, 'note': '高德路径规划估算，非实时路况'}], 'daily_route': [{'order': 1, 'poi_id': 'B0H055INIF', 'poi_name': '杭州SPACE27民宿(来福士中心万象城店)', 'transport': '步行', 'distance_km': 0.5, 'duration_min': 6, 'note': '高德路径规划估算，非实时路况'}, {'order': 2, 'poi_id': 'B0L01UG4OO', 'poi_name': '中粮会客厅', 'transport': '步行', 'distance_km': 0.9, 'duration_min': 12, 'note': '高德路径规划估算，非实时路况'}, {'order': 3, 'poi_id': 'B0FFIA7XEF', 'poi_name': '肯德基(市民中心1号店)', 'transport': '步行', 'distance_km': 0.4, 'duration_min': 6, 'note': '高德路径规划估算，非实时路况'}, {'order': 4, 'poi_id': 'B0FFFQ4R34', 'poi_name': '杭州Do都城', 'transport': '步行', 'distance_km': 0.4, 'duration_min': 6, 'note': '高德路径规划估算，非实时路况'}, {'order': 5, 'poi_id': 'B0FFJOEX3A', 'poi_name': '奎元馆(钱江新城市民中心店)', 'transport': '步行', 'distance_km': 0.6, 'duration_min': 8, 'note': '高德路径规划估算，非实时路况'}, {'order': 6, 'poi_id': 'B0H055INIF', 'poi_name': '杭州SPACE27民宿(来福士中心万象城店)', 'transport': 'none', 'distance_km': 0.0, 'duration_min': 0, 'note': '当日终点'}], 'note': '全程同一酒店；住宿费由预算工具按晚计算'}, {'day': 2, 'hotel_id': 'B0H055INIF', 'hotel_name': '杭州SPACE27民宿(来福士中心万象城店)', 'selected_poi_ids': ['B023B0BGF2', 'B0MBALA9KO', 'B0FFHKQ7F5', 'B0FFGL19NW'], 'legs': [{'from': 'B0H055INIF', 'to': 'B023B0BGF2', 'mode': 'walking', 'distance_km': 0.6, 'duration_min': 7, 'note': '高德路径规划估算，非实时路况'}, {'from': 'B023B0BGF2', 'to': 'B0MBALA9KO', 'mode': 'walking', 'distance_km': 0.4, 'duration_min': 5, 'note': '高德接口不可用：距离为直线×1.3，时长按经验速度估算'}, {'from': 'B0MBALA9KO', 'to': 'B0FFHKQ7F5', 'mode': 'walking', 'distance_km': 0.7, 'duration_min': 8, 'note': '高德接口不可用：距离为直线×1.3，时长按经验速度估算'}, {'from': 'B0FFHKQ7F5', 'to': 'B0FFGL19NW', 'mode': 'walking', 'distance_km': 0.7, 'duration_min': 10, 'note': '高德路径规划估算，非实时路况'}, {'from': 'B0FFGL19NW', 'to': 'B0H055INIF', 'mode': 'walking', 'distance_km': 0.6, 'duration_min': 8, 'note': '高德路径规划估算，非实时路况'}], 'daily_route': [{'order': 1, 'poi_id': 'B0H055INIF', 'poi_name': '杭州SPACE27民宿(来福士中心万象城店)', 'transport': '步行', 'distance_km': 0.6, 'duration_min': 7, 'note': '高德路径规划估算，非实时路况'}, {'order': 2, 'poi_id': 'B023B0BGF2', 'poi_name': '市民广场', 'transport': '步行', 'distance_km': 0.4, 'duration_min': 5, 'note': '高德接口不可用：距离为直线×1.3，时长按经验速度估算'}, {'order': 3, 'poi_id': 'B0MBALA9KO', 'poi_name': '南方迷宗大包(钱江新城市民中心店)', 'transport': '步行', 'distance_km': 0.7, 'duration_min': 8, 'note': '高德接口不可用：距离为直线×1.3，时长按经验速度估算'}, {'order': 4, 'poi_id': 'B0FFHKQ7F5', 'poi_name': '钱江新城灯光秀', 'transport': '步行', 'distance_km': 0.7, 'duration_min': 10, 'note': '高德路径规划估算，非实时路况'}, {'order': 5, 'poi_id': 'B0FFGL19NW', 'poi_name': '星巴克(杭州市民中心店)', 'transport': '步行', 'distance_km': 0.6, 'duration_min': 8, 'note': '高德路径规划估算，非实时路况'}, {'order': 6, 'poi_id': 'B0H055INIF', 'poi_name': '杭州SPACE27民宿(来福士中心万象城店)', 'transport': 'none', 'distance_km': 0.0, 'duration_min': 0, 'note': '当日终点'}], 'note': '全程同一酒店；住宿费由预算工具按晚计算'}, {'day': 3, 'hotel_id': 'B0H055INIF', 'hotel_name': '杭州SPACE27民宿(来福士中心万象城店)', 'selected_poi_ids': ['B0MAV655HL'], 'legs': [{'from': 'B0H055INIF', 'to': 'B0MAV655HL', 'mode': 'walking', 'distance_km': 0.8, 'duration_min': 10, 'note': '高德接口不可用：距离为直线×1.3，时长按经验速度估算'}, {'from': 'B0MAV655HL', 'to': 'B0H055INIF', 'mode': 'walking', 'distance_km': 0.8, 'duration_min': 10, 'note': '高德接口不可用：距离为直线×1.3，时长按经验速度估算'}], 'daily_route': [{'order': 1, 'poi_id': 'B0H055INIF', 'poi_name': '杭州SPACE27民宿(来福士中心万象城店)', 'transport': '步行', 'distance_km': 0.8, 'duration_min': 10, 'note': '高德接口不可用：距离为直线×1.3，时长按经验速度估算'}, {'order': 2, 'poi_id': 'B0MAV655HL', 'poi_name': '云戟', 'transport': '步行', 'distance_km': 0.8, 'duration_min': 10, 'note': '高德接口不可用：距离为直线×1.3，时长按经验速度估算'}, {'order': 3, 'poi_id': 'B0H055INIF', 'poi_name': '杭州SPACE27民宿(来福士中心万象城店)', 'transport': 'none', 'distance_km': 0.0, 'duration_min': 0, 'note': '当日终点'}], 'note': '全程同一酒店；住宿费由预算工具按晚计算'}], 'day_plan': [{'day': 1, 'hotel_id': 'B0H055INIF', 'hotel_name': '杭州SPACE27民宿(来福士中心万象城店)', 'selected_poi_ids': ['B0L01UG4OO', 'B0FFIA7XEF', 'B0FFFQ4R34', 'B0FFJOEX3A'], 'legs': [{'from': 'B0H055INIF', 'to': 'B0L01UG4OO', 'mode': 'walking', 'distance_km': 0.5, 'duration_min': 6, 'note': '高德路径规划估算，非实时路况'}, {'from': 'B0L01UG4OO', 'to': 'B0FFIA7XEF', 'mode': 'walking', 'distance_km': 0.9, 'duration_min': 12, 'note': '高德路径规划估算，非实时路况'}, {'from': 'B0FFIA7XEF', 'to': 'B0FFFQ4R34', 'mode': 'walking', 'distance_km': 0.4, 'duration_min': 6, 'note': '高德路径规划估算，非实时路况'}, {'from': 'B0FFFQ4R34', 'to': 'B0FFJOEX3A', 'mode': 'walking', 'distance_km': 0.4, 'duration_min': 6, 'note': '高德路径规划估算，非实时路况'}, {'from': 'B0FFJOEX3A', 'to': 'B0H055INIF', 'mode': 'walking', 'distance_km': 0.6, 'duration_min': 8, 'note': '高德路径规划估算，非实时路况'}], 'daily_route': [{'order': 1, 'poi_id': 'B0H055INIF', 'poi_name': '杭州SPACE27民宿(来福士中心万象城店)', 'transport': '步行', 'distance_km': 0.5, 'duration_min': 6, 'note': '高德路径规划估算，非实时路况'}, {'order': 2, 'poi_id': 'B0L01UG4OO', 'poi_name': '中粮会客厅', 'transport': '步行', 'distance_km': 0.9, 'duration_min': 12, 'note': '高德路径规划估算，非实时路况'}, {'order': 3, 'poi_id': 'B0FFIA7XEF', 'poi_name': '肯德基(市民中心1号店)', 'transport': '步行', 'distance_km': 0.4, 'duration_min': 6, 'note': '高德路径规划估算，非实时路况'}, {'order': 4, 'poi_id': 'B0FFFQ4R34', 'poi_name': '杭州Do都城', 'transport': '步行', 'distance_km': 0.4, 'duration_min': 6, 'note': '高德路径规划估算，非实时路况'}, {'order': 5, 'poi_id': 'B0FFJOEX3A', 'poi_name': '奎元馆(钱江新城市民中心店)', 'transport': '步行', 'distance_km': 0.6, 'duration_min': 8, 'note': '高德路径规划估算，非实时路况'}, {'order': 6, 'poi_id': 'B0H055INIF', 'poi_name': '杭州SPACE27民宿(来福士中心万象城店)', 'transport': 'none', 'distance_km': 0.0, 'duration_min': 0, 'note': '当日终点'}], 'note': '全程同一酒店；住宿费由预算工具按晚计算'}, {'day': 2, 'hotel_id': 'B0H055INIF', 'hotel_name': '杭州SPACE27民宿(来福士中心万象城店)', 'selected_poi_ids': ['B023B0BGF2', 'B0MBALA9KO', 'B0FFHKQ7F5', 'B0FFGL19NW'], 'legs': [{'from': 'B0H055INIF', 'to': 'B023B0BGF2', 'mode': 'walking', 'distance_km': 0.6, 'duration_min': 7, 'note': '高德路径规划估算，非实时路况'}, {'from': 'B023B0BGF2', 'to': 'B0MBALA9KO', 'mode': 'walking', 'distance_km': 0.4, 'duration_min': 5, 'note': '高德接口不可用：距离为直线×1.3，时长按经验速度估算'}, {'from': 'B0MBALA9KO', 'to': 'B0FFHKQ7F5', 'mode': 'walking', 'distance_km': 0.7, 'duration_min': 8, 'note': '高德接口不可用：距离为直线×1.3，时长按经验速度估算'}, {'from': 'B0FFHKQ7F5', 'to': 'B0FFGL19NW', 'mode': 'walking', 'distance_km': 0.7, 'duration_min': 10, 'note': '高德路径规划估算，非实时路况'}, {'from': 'B0FFGL19NW', 'to': 'B0H055INIF', 'mode': 'walking', 'distance_km': 0.6, 'duration_min': 8, 'note': '高德路径规划估算，非实时路况'}], 'daily_route': [{'order': 1, 'poi_id': 'B0H055INIF', 'poi_name': '杭州SPACE27民宿(来福士中心万象城店)', 'transport': '步行', 'distance_km': 0.6, 'duration_min': 7, 'note': '高德路径规划估算，非实时路况'}, {'order': 2, 'poi_id': 'B023B0BGF2', 'poi_name': '市民广场', 'transport': '步行', 'distance_km': 0.4, 'duration_min': 5, 'note': '高德接口不可用：距离为直线×1.3，时长按经验速度估算'}, {'order': 3, 'poi_id': 'B0MBALA9KO', 'poi_name': '南方迷宗大包(钱江新城市民中心店)', 'transport': '步行', 'distance_km': 0.7, 'duration_min': 8, 'note': '高德接口不可用：距离为直线×1.3，时长按经验速度估算'}, {'order': 4, 'poi_id': 'B0FFHKQ7F5', 'poi_name': '钱江新城灯光秀', 'transport': '步行', 'distance_km': 0.7, 'duration_min': 10, 'note': '高德路径规划估算，非实时路况'}, {'order': 5, 'poi_id': 'B0FFGL19NW', 'poi_name': '星巴克(杭州市民中心店)', 'transport': '步行', 'distance_km': 0.6, 'duration_min': 8, 'note': '高德路径规划估算，非实时路况'}, {'order': 6, 'poi_id': 'B0H055INIF', 'poi_name': '杭州SPACE27民宿(来福士中心万象城店)', 'transport': 'none', 'distance_km': 0.0, 'duration_min': 0, 'note': '当日终点'}], 'note': '全程同一酒店；住宿费由预算工具按晚计算'}, {'day': 3, 'hotel_id': 'B0H055INIF', 'hotel_name': '杭州SPACE27民宿(来福士中心万象城店)', 'selected_poi_ids': ['B0MAV655HL'], 'legs': [{'from': 'B0H055INIF', 'to': 'B0MAV655HL', 'mode': 'walking', 'distance_km': 0.8, 'duration_min': 10, 'note': '高德接口不可用：距离为直线×1.3，时长按经验速度估算'}, {'from': 'B0MAV655HL', 'to': 'B0H055INIF', 'mode': 'walking', 'distance_km': 0.8, 'duration_min': 10, 'note': '高德接口不可用：距离为直线×1.3，时长按经验速度估算'}], 'daily_route': [{'order': 1, 'poi_id': 'B0H055INIF', 'poi_name': '杭州SPACE27民宿(来福士中心万象城店)', 'transport': '步行', 'distance_km': 0.8, 'duration_min': 10, 'note': '高德接口不可用：距离为直线×1.3，时长按经验速度估算'}, {'order': 2, 'poi_id': 'B0MAV655HL', 'poi_name': '云戟', 'transport': '步行', 'distance_km': 0.8, 'duration_min': 10, 'note': '高德接口不可用：距离为直线×1.3，时长按经验速度估算'}, {'order': 3, 'poi_id': 'B0H055INIF', 'poi_name': '杭州SPACE27民宿(来福士中心万象城店)', 'transport': 'none', 'distance_km': 0.0, 'duration_min': 0, 'note': '当日终点'}], 'note': '全程同一酒店；住宿费由预算工具按晚计算'}], 'total_distance_km': 7.4, 'total_duration_min': 96, 'note': '路线由本地规则生成：评分优先/距离优先两种方案按综合分选优，非穷举全局最优；每日最多3个景点，全程固定1家酒店；住宿按晚计费由预算工具处理；距离/时长优先取高德步行与驾车路径规划；公交地铁、共享单车为规则估算，非实时；未配置高德Key或接口失败时降级为直线距离×1.3的经验估算，并在分段note中标注', 'strategy': 'score', 'source': '高德 v3/direction(walking/driving) + 本地规则'}
"""
BUDGET_DETAIL="""
{'daily_budget': [{'day': 1, 'categories': {'sight': [0.0, 0.0], 'food': [0.0, 0.0], 'accommodation': [0.0, 0.0], 'transport': [0.0, 0.0]}, 'total': [0.0, 0.0], 'counted': ['交通 walking 0.5km 0-0元', '交通 walking 0.9km 0-0元', '交通 walking 0.4km 0-0元', '交通 walking 0.4km 0-0元', '交通 walking 0.6km 0-0元', '住宿 双人间 1间 1晚（价格待核实）']}, {'day': 2, 'categories': {'sight': [0.0, 0.0], 'food': [0.0, 0.0], 'accommodation': [0.0, 0.0], 'transport': [0.0, 0.0]}, 'total': [0.0, 0.0], 'counted': ['交通 walking 0.6km 0-0元', '交通 walking 0.4km 0-0元', '交通 walking 0.7km 0-0元', '交通 walking 0.7km 0-0元', '交通 walking 0.6km 0-0元', '住宿 双人间 1间 1晚（价格待核实）']}, {'day': 3, 'categories': {'sight': [0.0, 0.0], 'food': [0.0, 0.0], 'accommodation': [0.0, 0.0], 'transport': [0.0, 0.0]}, 'total': [0.0, 0.0], 'counted': ['交通 walking 0.8km 0-0元', '交通 walking 0.8km 0-0元']}], 'total_budget': [0.0, 0.0], 'sight_budget': [0.0, 0.0], 'food_budget': [0.0, 0.0], 'accommodation_budget': [0.0, 0.0], 'transport_budget': [0.0, 0.0], 'note': '无法查询到景点「中粮会客厅」的真实预算，请用户自行核实；无法查询到餐饮「肯德基(市民中心1号店)」的真实预算，请用户自行核实；无法查询到景点「杭州Do都城」的真实预算，请用户自行核实；无法查询到餐饮「奎元馆(钱江新城市民中心店)」的真实预算，请用户自行核实；无法查询到酒店「杭州SPACE27民宿(来福士中心万象城店)」的真实每晚价格，请用户自行核实；无法查询到景点「市民广场」的真实预算，请用户自行核实；无法查询到餐饮「南方迷宗大包(钱江新城市民中心店)」的真实预算，请用户自行核实；无法查询到景点「钱江新城灯光秀」的真实预算，请用户自行核实；无法查询到餐饮「星巴克(杭州市民中心店)」的真实预算，请用户自行核实；无法查询到景点「云戟」的真实预算，请用户自行核实；人数按2人估算；住宿按双人间1间、共2晚安排（全程同一酒店）；交通费按公开计价常识估算：步行0元，共享单车1-2元/次，公交地铁2-8元/人次，打车起步价+里程费（非实时价格）', 'source': '本预算为粗略估算，仅用于估算旅程经费；景点/餐饮/住宿未查询到真实价格时不做编造，具体金额请用户自行核实。', 'updated_at': '2026-12-22 14:53:32', 'over_pay': ''}
"""


@pytest.mark.parametrize(
    "broken_output",
    [
        "",                                    # 空返回：复现 workflow 的 Expecting value: line 1 column 1 (char 0)
        "```json\n{\"itinerary\": []}\n```",    # markdown 代码块包裹
        "这不是 JSON，请生成攻略",               # 自然语言文本
    ],
)
def test_itinerary_synthesizer_error(empty_state, broken_output):
    """LLM 返回非纯 JSON 时，节点应捕获 JSONDecodeError 并写入 error trace。"""
    empty_state["constraints_text"] = json.loads(CONSTRAINTS_TEXT)
    empty_state["route_list"] = ast.literal_eval(ROUTE_LIST)
    empty_state["budget_detail"] = ast.literal_eval(BUDGET_DETAIL)
    fake_llm = FakeListChatModel(responses=[broken_output])

    update = itinerary_synthesizer(state=empty_state, llm=fake_llm)

    assert update["stop_reason"] == "error"
    assert "itinerary_synthesizer" in update["error"]
    assert update["trace"][-1]["node"] == "itinerary_synthesizer"
    assert update["trace"][-1]["event"] == "error"
    