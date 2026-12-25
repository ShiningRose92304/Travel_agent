"""
根据route_list、members、travel_days，计算每天、每类消费（sight、food、accommodation）的预算范围，
如果景点、餐饮无法查询到真实预算，请不要虚构预算范围、也不要人工维护一个预算表，直接note提示用户无法查询到xxpoi的预算
每类消费需要考虑members人数
酒店需要确定单人间/多人间，并note备注
最终返回整体预算范围budget_detail:Dict[str,Any]
"""
import re
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

from schemas.tools import BudgetDetail

Range = List[float]  # [下限, 上限]

# 交通计价常识（元/人次，非 POI 价格表；仅用于粗估，非实时价格）
TRANSPORT_FIXED = {
    "walking": (0.0, 0.0),
    "bike": (1.0, 2.0),      # 共享单车单次
    "transit": (2.0, 8.0),   # 公交 / 地铁单程
}
TAXI_START = (8.0, 14.0)     # 起步价区间（含 3km）
TAXI_PER_KM = (2.0, 3.0)     # 3km 之后每公里
TAXI_FREE_KM = 3.0

SOURCE_TEXT = (
    "本预算为粗略估算，仅用于估算旅程经费；"
    "景点/餐饮/住宿未查询到真实价格时不做编造，具体金额请用户自行核实。"
)

TRANSPORT_ALIASES = {
    "walking": "walking", "walk": "walking", "步行": "walking",
    "bike": "bike", "biking": "bike", "共享单车": "bike", "骑行": "bike",
    "transit": "transit", "subway": "transit", "地铁": "transit", "公交": "transit",
    "taxi": "taxi", "打车": "taxi",
    "none": "none", "": "none",
}

CATEGORY_ALIASES = {
    "sight": "sight", "sights": "sight", "景点": "sight",
    "food": "food", "foods": "food", "餐饮": "food",
    "accommodation": "accommodation", "acommodation": "accommodation",
    "accomodation": "accommodation", "住宿": "accommodation",
}

CN_DIGITS = {"一": 1, "二": 2, "两": 2, "三": 3, "四": 4, "五": 5, "六": 6}


# ---------------------------------------------------------------- 基础工具
def _as_text(value: Any) -> str:
    """高德对缺失字段有时返回 []，统一转为空字符串。"""
    if not value or isinstance(value, (list, dict)):
        return ""
    return str(value).strip()


def _positive_int(value: Any, default: int = 1) -> int:
    try:
        number = int(value)
    except (TypeError, ValueError):
        return default
    return number if number > 0 else default


def _as_float(value: Any) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def _fmt(rng: Tuple[float, float]) -> str:
    """把 [low, high] 格式化成 'low-high元'。"""
    def num(x: float) -> str:
        return str(int(x)) if float(x).is_integer() else str(round(x, 1))
    return f"{num(rng[0])}-{num(rng[1])}元"


def _dedupe(items: List[str]) -> List[str]:
    seen = set()
    result = []
    for item in items:
        if item not in seen:
            seen.add(item)
            result.append(item)
    return result


def _add_range(target: List[float], delta: Tuple[float, float]) -> None:
    target[0] += delta[0]
    target[1] += delta[1]


def _poi_name(poi: Dict[str, Any]) -> str:
    return _as_text(poi.get("poi_name")) or _as_text(poi.get("name")) or "未知地点"


def _poi_id(poi: Dict[str, Any]) -> str:
    return _as_text(poi.get("poi_id")) or _as_text(poi.get("id")) or _poi_name(poi)


def _category_of(poi: Dict[str, Any]) -> str:
    raw = (_as_text(poi.get("poi_type")) or _as_text(poi.get("category"))).lower()
    return CATEGORY_ALIASES.get(raw, raw)


def _transport_mode(value: Any) -> str:
    """兼容 legs.mode（英文）与 daily_route.transport（中文）。"""
    return TRANSPORT_ALIASES.get(_as_text(value).lower(), "none")


# ---------------------------------------------------------------- 价格与人数
def _real_price_range(poi: Dict[str, Any]) -> Optional[List[float]]:
    """
    只返回"真实可核验"的价格区间，否则返回 None。

    认可两类数据：
    1. price_range 且带 price_source / price_verified 标记（来源明确）；
    2. 明确的价格字段 ticket_price / average_cost / cost / price（如高德 biz_ext.cost 人均）。
    注意：poi_api.py 里的 price_range 来自静态 PRICE_RANGE_BY_TYPE，无来源标记，视为不可用。
    """
    price_range = poi.get("price_range")
    has_source = bool(poi.get("price_source") or poi.get("price_verified"))
    if has_source and isinstance(price_range, (list, tuple)) and len(price_range) == 2:
        low, high = price_range
        if all(isinstance(x, (int, float)) and x >= 0 for x in (low, high)) and low <= high:
            return [float(low), float(high)]
    for key in ("ticket_price", "average_cost", "cost", "price"):
        value = poi.get(key)
        if isinstance(value, (int, float)) and value >= 0:
            return [float(value), float(value)]
    return None


def _member_count(member_info: Optional[Dict[str, Any]]) -> int:
    """从 member 推算人数：优先显式 count，再解析 people_desc，最后默认 1。"""
    info = member_info if isinstance(member_info, dict) else {}
    for key in ("count", "people_count", "num", "number"):
        value = info.get(key)
        if isinstance(value, int) and value > 0:
            return value
    desc = _as_text(info.get("people_desc"))
    match = re.search(r"(\d+)\s*人", desc)
    if match and int(match.group(1)) > 0:
        return int(match.group(1))
    for ch, number in CN_DIGITS.items():
        if ch in desc:
            return number
    return 1


def _room_plan(count: int) -> Tuple[str, int]:
    """简单分房规则：1人单人间；2人双人间；3人三人间；4人及以上按两人一间。"""
    if count <= 1:
        return "单人间", 1
    if count == 2:
        return "双人间", 1
    if count == 3:
        return "三人间", 1
    return "双人间", (count + 1) // 2


def _transport_range(mode: str, distance_km: float) -> Tuple[float, float]:
    """按计价常识算一段路的区间（元/人次）。"""
    if mode == "taxi":
        extra_km = max(0.0, distance_km - TAXI_FREE_KM)
        low = TAXI_START[0] + extra_km * TAXI_PER_KM[0]
        high = TAXI_START[1] + extra_km * TAXI_PER_KM[1]
        return round(low, 1), round(high, 1)
    return TRANSPORT_FIXED.get(mode, (0.0, 0.0))


def _poi_index(poi_list: Optional[List[Dict[str, Any]]]) -> Dict[str, Dict[str, Any]]:
    """按 poi_id 与名称建索引，兼容 mock 里用名称当 selected_poi_ids 的情况。"""
    index: Dict[str, Dict[str, Any]] = {}
    for poi in poi_list or []:
        if not isinstance(poi, dict):
            continue
        for key in (_poi_id(poi), _poi_name(poi)):
            if key and key not in index:
                index[key] = poi
    return index


def _pick_hotel(
    route: Dict[str, Any],
    plan: List[Dict[str, Any]],
    index: Dict[str, Dict[str, Any]],
    poi_list: Optional[List[Dict[str, Any]]],
) -> Optional[Dict[str, Any]]:
    hotel = index.get(_as_text(route.get("accommodation_poi_id"))) or None
    if hotel is None:
        for day in plan:
            hid = _as_text(day.get("hotel_id"))
            if hid and hid in index:
                hotel = index[hid]
                break
    if hotel is None:
        for poi in poi_list or []:
            if isinstance(poi, dict) and _category_of(poi) == "accommodation":
                hotel = poi
                break
    return hotel


# ---------------------------------------------------------------- 主流程
def calc_route_budget(
    route: Dict[str, Any],
    poi_list: Optional[List[Dict[str, Any]]] = None,
    member_info: Optional[Dict[str, Any]] = None,
    travel_days: Optional[int] = None,
) -> Dict[str, Any]:
    """
    根据最佳路线、POI、成员信息估算整趟旅程的预算明细。

    :param route: route_api.generate_route 的返回值（含 daily_plan / day_plan / travel_days）
    :param poi_list: poi_api.search_poi 的返回值，用于查 POI 真实价格
    :param member_info: constraints_text["member"]，含 people_desc / accessibility / count
    :param travel_days: 旅行天数；None 时取 route["travel_days"]
    :return: budget_detail（Dict[str, Any]），结构见函数末尾的 return
    """
    notes: List[str] = []
    daily_budget: List[Dict[str, Any]] = []

    members = _member_count(member_info)
    days = _positive_int(
        travel_days if travel_days is not None else route.get("travel_days"), 1
    )
    plan = route.get("daily_plan") or route.get("day_plan") or []
    if not isinstance(plan, list):
        plan = []
    nights_total = max(0, days - 1)   # N 天按 N-1 晚计，末日退房
    room_type, rooms = _room_plan(members)

    index = _poi_index(poi_list)
    hotel = _pick_hotel(route, plan, index, poi_list)

    totals: Dict[str, List[float]] = {
        "sight": [0.0, 0.0],
        "food": [0.0, 0.0],
        "accommodation": [0.0, 0.0],
        "transport": [0.0, 0.0],
    }

    for day in plan:
        if not isinstance(day, dict):
            continue
        day_no = _positive_int(day.get("day"), len(daily_budget) + 1)
        categories: Dict[str, List[float]] = {k: [0.0, 0.0] for k in totals}
        counted: List[str] = []

        # 1) 景点 / 餐饮：按 selected_poi_ids（兼容 activities）
        selected = day.get("selected_poi_ids") or day.get("activities") or []
        for pid in selected:
            poi = index.get(_as_text(pid))
            if not isinstance(poi, dict):
                continue
            category = _category_of(poi)
            if category not in ("sight", "food"):
                continue
            name = _poi_name(poi)
            price = _real_price_range(poi)
            if price is None:
                label = "景点" if category == "sight" else "餐饮"
                notes.append(f"无法查询到{label}「{name}」的真实预算，请用户自行核实")
                continue
            day_range = (price[0] * members, price[1] * members)
            _add_range(categories[category], day_range)
            label = "景点" if category == "sight" else "餐饮"
            counted.append(f"{label} {name}({_poi_id(poi)}) {_fmt(day_range)}")

        # 2) 交通：优先 legs（英文 mode），否则 daily_route（中文 transport）
        legs = day.get("legs")
        steps = legs if isinstance(legs, list) and legs else (day.get("daily_route") or [])
        for step in steps:
            if not isinstance(step, dict):
                continue
            mode = _transport_mode(step.get("mode") or step.get("transport"))
            km = _as_float(step.get("distance_km"))
            one_range = _transport_range(mode, km)
            day_range = (one_range[0] * members, one_range[1] * members)
            _add_range(categories["transport"], day_range)
            counted.append(f"交通 {mode} {km}km {_fmt(day_range)}")

        # 3) 住宿：前 nights_total 天各计 1 晚
        if day_no <= nights_total:
            if hotel is None:
                notes.append("未确定酒店，本日住宿预算未计，请用户自行核实")
            else:
                hotel_name = _poi_name(hotel)
                price = _real_price_range(hotel)
                if price is None:
                    notes.append(f"无法查询到酒店「{hotel_name}」的真实每晚价格，请用户自行核实")
                    counted.append(f"住宿 {room_type} {rooms}间 1晚（价格待核实）")
                else:
                    night_range = (price[0] * rooms, price[1] * rooms)
                    _add_range(categories["accommodation"], night_range)
                    counted.append(
                        f"住宿 {room_type} {rooms}间 1晚 {_fmt(night_range)}"
                    )

        for key in totals:
            _add_range(totals[key], categories[key])
        day_total = (
            round(sum(categories[k][0] for k in categories), 1),
            round(sum(categories[k][1] for k in categories), 1),
        ) 
        daily_budget.append({
            "day": day_no,
            "categories": {k: [round(v[0], 1), round(v[1], 1)] for k, v in categories.items()},
            "total": list(day_total),
            "counted": counted,
        })

    for key in totals:
        totals[key] = [round(totals[key][0], 1), round(totals[key][1], 1)]
    total_budget = [
        round(sum(totals[k][0] for k in totals), 1),
        round(sum(totals[k][1] for k in totals), 1),
    ]

    notes.append(
        f"人数按{members}人估算；住宿按{room_type}{rooms}间、共{nights_total}晚安排（全程同一酒店）"
    )
    notes.append(
        "交通费按公开计价常识估算：步行0元，共享单车1-2元/次，公交地铁2-8元/人次，"
        "打车起步价+里程费（非实时价格）"
    )

    return BudgetDetail(
        daily_budget=daily_budget,
        total_budget=total_budget,
        sight_budget=totals["sight"],
        food_budget=totals["food"],
        accommodation_budget=totals["accommodation"],
        transport_budget=totals["transport"],
        note="；".join(_dedupe(notes)),
        source=SOURCE_TEXT,
        updated_at=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    ).model_dump()


# ---------------------------------------------------------------- 面向 LLM 的自然语言输出
_DAY_CN = {1: "一", 2: "二", 3: "三", 4: "四", 5: "五",
           6: "六", 7: "七", 8: "八", 9: "九", 10: "十"}
BUDGET_LLM_HINT = (
    "提示：以上预算仅为粗略参考，非实时价格，具体金额请用户自行核实；"
    "未查询到真实价格的景点/餐饮/住宿未计入，请勿据此编造。"
)


def _day_label(day_no: int) -> str:
    return f"第{_DAY_CN.get(day_no, str(day_no))}天"


def _fmt_range(rng: Any, unverified: bool = False) -> str:
    if not isinstance(rng, (list, tuple)) or len(rng) != 2:
        return "价格待核实"
    low, high = _as_float(rng[0]), _as_float(rng[1])
    if unverified and low == 0 and high == 0:
        return "价格待核实（暂未计入）"
    return _fmt((low, high))


def _names_from_counted(counted: List[str], label: str) -> List[str]:
    """在没有 poi_list 时，从 counted 文本里兜底提取景点/餐饮名称。"""
    names: List[str] = []
    pattern = re.compile(r"^" + label + r"\s+(.+)$")
    for item in counted or []:
        match = pattern.match(_as_text(item))
        if not match:
            continue
        name = re.sub(r"\(\S+\)\s*[\d.]+-[\d.]+元$", "", match.group(1)).strip()
        if name:
            names.append(name)
    return _dedupe(names)


def format_budget_for_llm(
    budget_detail: Dict[str, Any],
    route: Optional[Dict[str, Any]] = None,
    poi_list: Optional[List[Dict[str, Any]]] = None,
) -> str:
    """把整趟旅程预算转成给 LLM 阅读的按天自然语言描述，作为 LLM 输入。

    只保留按天分类消费范围与粗略参考提示，去掉 counted / note 等冗余字段以压缩 token。

    :param budget_detail: calc_route_budget 的返回值
    :param route: 可选，generate_route 的返回值，用于按天列出景点/餐饮名称
    :param poi_list: 可选，poi_api.search_poi 的返回值，配合 route 识别 POI 类别与名称
    :return: 按天叙述 + 合计 + 粗略参考提示
    """
    if not isinstance(budget_detail, dict):
        return ""
    daily = budget_detail.get("daily_budget") or []
    if not isinstance(daily, list) or not daily:
        return ""

    index = _poi_index(poi_list)
    plan = []
    if isinstance(route, dict):
        maybe_plan = route.get("daily_plan") or route.get("day_plan") or []
        if isinstance(maybe_plan, list):
            plan = maybe_plan
    plan_by_day = {
        _positive_int(d.get("day"), i + 1): d
        for i, d in enumerate(plan) if isinstance(d, dict)
    }

    note = _as_text(budget_detail.get("note"))
    lines: List[str] = []
    for i, day in enumerate(daily):
        if not isinstance(day, dict):
            continue
        day_no = _positive_int(day.get("day"), i + 1)
        cats = day.get("categories") or {}
        counted = day.get("counted") or []
        counted_text = "；".join(_as_text(c) for c in counted)
        unverified = "无法查询到" in note or "价格待核实" in counted_text

        sight_names, food_names = [], []
        day_plan = plan_by_day.get(day_no) or {}
        for pid in day_plan.get("selected_poi_ids") or []:
            poi = index.get(_as_text(pid))
            if not isinstance(poi, dict):
                continue
            cat = _category_of(poi)
            if cat == "sight":
                sight_names.append(_poi_name(poi))
            elif cat == "food":
                food_names.append(_poi_name(poi))
        if not sight_names:
            sight_names = _names_from_counted(counted, "景点")
        if not food_names:
            food_names = _names_from_counted(counted, "餐饮")

        sight_desc = "、".join(sight_names) if sight_names else "景点"
        food_desc = "、".join(food_names) if food_names else "餐饮"
        sight_rng = _fmt_range(cats.get("sight"), unverified)
        food_rng = _fmt_range(cats.get("food"), unverified)
        acc_rng = _fmt_range(cats.get("accommodation"), unverified)
        trans_rng = _fmt_range(cats.get("transport"))
        total_rng = _fmt_range(day.get("total"))

        lines.append(
            f"{_day_label(day_no)}：在{sight_desc}游玩消费范围{sight_rng}，"
            f"在{food_desc}吃饭消费范围{food_rng}，"
            f"住宿消费范围{acc_rng}，交通消费范围{trans_rng}；"
            f"当日合计{total_rng}。"
        )

    if not lines:
        return ""
    total = budget_detail.get("total_budget")
    if isinstance(total, (list, tuple)) and len(total) == 2:
        lines.append(f"整趟旅程预算合计{_fmt_range(total)}。")
    lines.append(BUDGET_LLM_HINT)
    return "\n".join(lines)


if __name__ == "__main__":
    import json

    demo_pois = [
        {"poi_id": "s1", "poi_name": "西湖", "poi_type": "sight",
         "price_range": [45, 45], "price_source": "demo_real"},
        {"poi_id": "f1", "poi_name": "知味观", "poi_type": "food"},
        {"poi_id": "h1", "poi_name": "湖畔酒店", "poi_type": "accommodation"},
    ]
    demo_route = {
        "route_id": "r1",
        "travel_days": 2,
        "daily_plan": [
            {"day": 1, "hotel_id": "h1", "selected_poi_ids": ["s1", "f1"],
             "legs": [
                 {"mode": "taxi", "distance_km": 2.9},
                 {"mode": "bike", "distance_km": 1.2},
             ]},
            {"day": 2, "hotel_id": "h1", "selected_poi_ids": [], "legs": []},
        ],
    }
    result = calc_route_budget(
        demo_route, demo_pois, member_info={"count": 2, "people_desc": "2人"}
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))
