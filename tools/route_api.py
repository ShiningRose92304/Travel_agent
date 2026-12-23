"""
外部依赖：路线规划api（高德地图）
内部逻辑：拿到poi_list和travel_days、members，规划每日行程daily_plan: Dict[str,Any]，最多安排三个sight poi，住宿根据poi_list和travel_days，确定一个最佳的选项，全程住在同一个酒店；
行程路线在sight、foods、accomodation三点间规划，同时记录两点间推荐交通方式；
交通方式：打车、地铁、公交、共享单车、步行、none
daily_route:
order:int（每日行程第几站，比如早上从酒店出发直接去xx景区，酒店就是第一站，xx景区就是第二站），poi_id,poi_name,transport（从这一站到下一站的交通方式，比方这一站是酒店，下一站打车去xx景区，所以transport就是打车），distance_km:int（通勤距离，取大约值），duration_min:int（通勤时间，取大约值），note:str（特别备注）
整个旅程的路线规划route_list:Dict[str,Any],取全程最佳路线（按评分与距离综合编排）
route_id、route_name(整趟旅程最佳路线)、travel_days、daily_plan、total_distance_km、total_duration_min、note
"""

import math
import os
from typing import Any, Dict, List, Optional, Tuple

import requests
from dotenv import load_dotenv

load_dotenv()

AMAP_BASE_URL = "https://restapi.amap.com"

MAX_SIGHTS_PER_DAY = 3       # 每天最多 3 个景点
MAX_FOODS_PER_DAY = 2        # 午餐 + 晚餐
FOOD_CANDIDATE_POOL = 5      # 只在评分前 5 的餐厅里挑近的
SCORE_DISTANCE_WEIGHT = 0.05  # 综合分 = 平均分 - 0.05 * 公里数
ROAD_FACTOR = 1.3            # 直线距离 -> 道路距离的粗略系数

SPEED_KMH = {
    "walking": 5.0,
    "bike": 12.0,
    "transit": 20.0,
    "taxi": 30.0,
    "none": 10.0,
}

# 兼容 poi_api.py 的 "food/accommodation"、文档里的 "foods/acomodation"、mock 里的中文
TYPE_ALIASES = {
    "sight": "sight", "sights": "sight", "景点": "sight",
    "food": "food", "foods": "food", "餐饮": "food",
    "accommodation": "accommodation", "acommodation": "accommodation",
    "accomodation": "accommodation", "住宿": "accommodation",
}

Location = Tuple[float, float]
PoiItem = Tuple[str, Dict[str, Any]]


# ---------------------------------------------------------------- 基础工具
def _as_text(value: Any) -> str:
    """高德对缺失字段有时返回 []，统一转为空字符串。"""
    if not value or isinstance(value, (list, dict)):
        return ""
    return str(value).strip()


def _positive_int(value: Any, default: int = 1) -> int:
    try:
        n = int(value)
    except (TypeError, ValueError):
        return default
    return n if n > 0 else default


def _category_of(poi: Dict[str, Any]) -> str:
    raw = (_as_text(poi.get("poi_type")) or _as_text(poi.get("category"))).lower()
    return TYPE_ALIASES.get(raw, raw)


def _poi_id(poi: Dict[str, Any], index: int) -> str:
    """测试用 mock 没有 poi_id，用 name 兜底，保证 selected_poi_ids 非空。"""
    return (
        _as_text(poi.get("poi_id"))
        or _as_text(poi.get("name"))
        or _as_text(poi.get("poi_name"))
        or f"poi_{index}"
    )


def _poi_name(poi: Dict[str, Any]) -> str:
    return _as_text(poi.get("poi_name")) or _as_text(poi.get("name")) or "未知地点"


def _score_of(poi: Dict[str, Any]) -> float:
    try:
        return float(poi.get("poi_score", 3.0))
    except (TypeError, ValueError):
        return 3.0


def _location_of(poi: Dict[str, Any]) -> Optional[Location]:
    """高德 location 格式：'经度,纬度'；没有坐标返回 None。"""
    parts = _as_text(poi.get("location")).split(",")
    if len(parts) != 2:
        return None
    try:
        return float(parts[0]), float(parts[1])
    except ValueError:
        return None


def _haversine_km(a: Optional[Location], b: Optional[Location]) -> Optional[float]:
    """两点球面直线距离（km）。任一坐标缺失返回 None。"""
    if not a or not b:
        return None
    lng1, lat1 = a
    lng2, lat2 = b
    radius = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    d_lat = math.radians(lat2 - lat1)
    d_lng = math.radians(lng2 - lng1)
    h = (
        math.sin(d_lat / 2) ** 2
        + math.cos(p1) * math.cos(p2) * math.sin(d_lng / 2) ** 2
    )
    return 2 * radius * math.asin(min(1.0, math.sqrt(h)))


def _group_pois(poi_list: Optional[List[Dict[str, Any]]]) -> Dict[str, List[PoiItem]]:
    """按类型分桶，桶内按评分降序。"""
    buckets: Dict[str, List[PoiItem]] = {
        "sight": [], "food": [], "accommodation": []
    }
    for i, poi in enumerate(poi_list or []):
        if not isinstance(poi, dict):
            continue
        category = _category_of(poi)
        buckets.setdefault(category, []).append((_poi_id(poi, i + 1), poi))
    for items in buckets.values():
        items.sort(key=lambda item: (-_score_of(item[1]), _poi_name(item[1])))
    return buckets


# ---------------------------------------------------------------- 高德调用与降级
def _amap_distance_duration(
    origin: Location, destination: Location, mode: str
) -> Optional[Tuple[float, int]]:
    """真正的高德请求。成功返回 (km, 分钟)，任何失败返回 None。"""
    key = os.getenv("AMAP_WEB_API_KEY", "").strip()
    if not key:
        return None
    if mode == "walking" and (_haversine_km(origin, destination) or 0) > 10:
        return None  # 高德步行规划只支持 10km 内

    params = {
        "key": key,
        "origin": f"{origin[0]},{origin[1]}",
        "destination": f"{destination[0]},{destination[1]}",
    }
    if mode == "driving":
        params["extensions"] = "base"

    try:
        resp = requests.get(
            f"{AMAP_BASE_URL}/v3/direction/{mode}", params=params, timeout=10
        )
        data = resp.json()
        paths = (data.get("route") or {}).get("paths") or []
        if _as_text(data.get("status")) != "1" or not paths:
            return None
        km = float(paths[0].get("distance", 0)) / 1000.0
        minutes = float(paths[0].get("duration", 0)) / 60.0
        if km <= 0 or minutes <= 0:
            return None
        return round(km, 1), max(1, int(round(minutes)))
    except Exception:
        return None


def _estimate_distance_duration(
    origin: Location, destination: Location, mode: str
) -> Tuple[float, int]:
    """高德不可用时的经验估算：直线 × 1.3，按经验速度换算时长。"""
    km = _haversine_km(origin, destination)
    if km is None:
        return 0.0, 0
    km = round(km * ROAD_FACTOR, 1)
    minutes = max(1, int(round(km / SPEED_KMH.get(mode, 10.0) * 60)))
    return km, minutes


def _choose_transport(
    km: Optional[float], accessible: bool, bad_weather: bool
) -> str:
    """交通方式规则，返回 budget_calc 能识别的 mode。"""
    if km is None or km <= 0:
        return "none"
    if accessible:               # 无障碍/老人/孕妇
        return "walking" if km <= 0.5 else "taxi"
    if bad_weather:              # 雨雪/大风
        return "walking" if km <= 0.8 else "taxi"
    if km <= 1:
        return "walking"
    if km <= 3:
        return "bike"
    if km <= 8:
        return "transit"
    return "taxi"


def _transport_label(mode: str, km: float) -> str:
    """展示用的中文交通方式。"""
    if mode == "transit":
        return "地铁" if km > 5 else "公交"
    return {
        "taxi": "打车",
        "bike": "共享单车",
        "walking": "步行",
        "none": "none",
    }.get(mode, "none")


def _leg_metrics(
    mode: str, origin: Optional[Location], destination: Optional[Location]
) -> Tuple[float, int, str]:
    """一段路的 (km, 分钟, 备注)。"""
    if mode == "none" or origin is None or destination is None:
        return 0.0, 0, "缺少坐标或交通方式未知，未估算距离"

    api_mode = "walking" if mode in ("walking", "bike") else "driving"
    real = _amap_distance_duration(origin, destination, api_mode)
    if real:
        km, minutes = real
        if mode == "bike":
            minutes = max(1, int(round(km / SPEED_KMH["bike"] * 60)))
            note = "距离来自高德步行路径，骑行时长按12km/h估算"
        elif mode == "transit":
            minutes = max(1, int(round(minutes * 1.3)))
            note = "距离来自高德驾车路径，公交/地铁时长按1.3系数估算（非实时）"
        else:
            note = "高德路径规划估算，非实时路况"
        return km, minutes, note

    km, minutes = _estimate_distance_duration(origin, destination, mode)
    return km, minutes, "高德接口不可用：距离为直线×1.3，时长按经验速度估算"


# ---------------------------------------------------------------- 约束解析
def _member_flags(member_info: Optional[Dict[str, Any]]) -> Tuple[bool, bool]:
    info = member_info if isinstance(member_info, dict) else {}
    desc = _as_text(info.get("people_desc"))
    accessible = bool(info.get("accessibility"))
    need_easy = accessible or any(
        kw in desc for kw in ("老人", "孕妇", "行动不便", "轮椅")
    )
    return accessible, need_easy


def _weather_bad(weather: Optional[Dict[str, Any]]) -> bool:
    """只做粗略关键词判断；天气详情由天气工具负责。"""
    if not isinstance(weather, dict):
        return False
    return any(kw in str(weather) for kw in ("雨", "雪", "大风", "降温"))


# ---------------------------------------------------------------- 选型与排序
def _choose_hotel(
    hotels: List[PoiItem], sights: List[PoiItem]
) -> Optional[PoiItem]:
    """评分高且到景点平均距离近的酒店；全程只选一家。"""
    if not hotels:
        return None
    sight_locs = [
        loc for loc in (_location_of(poi) for _, poi in sights) if loc
    ]

    def cost(item: PoiItem) -> float:
        _, poi = item
        score = _score_of(poi)
        loc = _location_of(poi)
        if not sight_locs or not loc:
            return -score
        avg_km = sum(_haversine_km(loc, s) for s in sight_locs) / len(sight_locs)
        return -(score - SCORE_DISTANCE_WEIGHT * avg_km)

    return min(hotels, key=cost)


def _order_sights(
    sights: List[PoiItem],
    hotel: Optional[PoiItem],
    strategy: str,
    limit: int,
) -> List[PoiItem]:
    """从酒店出发的最近邻排序；score 策略限定高分候选，distance 策略用全部候选。"""
    pool = list(sights[:limit]) if strategy == "score" else list(sights)
    current = _location_of(hotel[1]) if hotel else None
    ordered: List[PoiItem] = []
    remaining = pool[:]

    while remaining and len(ordered) < limit:
        best_idx, best_key = 0, None
        for i, item in enumerate(remaining):
            dist = _haversine_km(current, _location_of(item[1]))
            if dist is None:
                key = 1e6 - _score_of(item[1])   # 无坐标时按评分兜底
            else:
                key = dist - SCORE_DISTANCE_WEIGHT * _score_of(item[1])
            if best_key is None or key < best_key:
                best_idx, best_key = i, key
        item = remaining.pop(best_idx)
        ordered.append(item)
        current = _location_of(item[1]) or current
    return ordered


def _route_composite(
    ordered: List[PoiItem], hotel: Optional[PoiItem]
) -> float:
    """综合分：平均分越高越好，总直线距离越短越好。"""
    locs: List[Optional[Location]] = []
    if hotel:
        locs.append(_location_of(hotel[1]))
    locs.extend(_location_of(poi) for _, poi in ordered)

    total = 0.0
    for a, b in zip(locs, locs[1:]):
        dist = _haversine_km(a, b)
        if dist is not None:
            total += dist
    avg_score = sum(_score_of(poi) for _, poi in ordered) / max(1, len(ordered))
    return round(avg_score - SCORE_DISTANCE_WEIGHT * total, 3)


def _foods_for_day(
    food_pool: List[PoiItem],
    used_ids: set,
    first_sight: Optional[PoiItem],
    last_sight: Optional[PoiItem],
) -> List[PoiItem]:
    """午餐靠近第一个景点，晚餐靠近最后一个景点；只在前几名里挑。"""
    chosen: List[PoiItem] = []
    for anchor in (first_sight, last_sight):
        candidates = [item for item in food_pool if item[0] not in used_ids]
        if not candidates:
            break
        anchor_loc = _location_of(anchor[1]) if anchor else None
        best, best_key = candidates[0], None
        for item in candidates[:FOOD_CANDIDATE_POOL]:
            dist = _haversine_km(anchor_loc, _location_of(item[1]))
            key = (dist if dist is not None else 999.0, -_score_of(item[1]))
            if best_key is None or key < best_key:
                best_key, best = key, item
        chosen.append(best)
        used_ids.add(best[0])
    return chosen[:MAX_FOODS_PER_DAY]


def _split_days(
    ordered: List[PoiItem], travel_days: int, per_day: int
) -> List[List[PoiItem]]:
    """尽量均匀分配到每天，且不超过每天上限。"""
    base, extra = divmod(len(ordered), travel_days)
    chunks: List[List[PoiItem]] = []
    pos = 0
    for day in range(travel_days):
        size = min(base + (1 if day < extra else 0), per_day)
        chunks.append(ordered[pos:pos + size])
        pos += size
    return chunks


# ---------------------------------------------------------------- 主流程
def _build_days(
    ordered: List[PoiItem],
    hotel: Optional[PoiItem],
    food_pool: List[PoiItem],
    travel_days: int,
    per_day: int,
    accessible: bool,
    bad_weather: bool,
) -> Tuple[List[Dict[str, Any]], float, int]:
    chunks = _split_days(ordered, travel_days, per_day)
    used_food = set()
    days: List[Dict[str, Any]] = []
    total_km = 0.0
    total_minutes = 0

    for day_idx, chunk in enumerate(chunks, start=1):
        foods = _foods_for_day(
            food_pool,
            used_food,
            chunk[0] if chunk else None,
            chunk[-1] if chunk else None,
        )
        if not chunk and not foods:
            days.append({
                "day": day_idx,
                "hotel_id": hotel[0] if hotel else "",
                "selected_poi_ids": [],
                "legs": [],
                "daily_route": [],
                "note": "候选POI不足，当日无安排",
            })
            continue

        # 站点顺序：酒店 -> 景点1 -> 午餐 -> 其余景点 -> 晚餐 -> 酒店
        stops: List[PoiItem] = []
        if hotel:
            stops.append(hotel)
        stops.extend(chunk[:1])
        if foods:
            stops.append(foods[0])
        stops.extend(chunk[1:])
        if len(foods) > 1:
            stops.append(foods[1])
        if hotel:
            stops.append(hotel)

        daily_route, legs, selected, seen = [], [], [], set()
        for idx, (pid, poi) in enumerate(stops):
            # 酒店不放进 selected_poi_ids，避免预算工具重复计算住宿费
            if not (hotel and pid == hotel[0]) and pid not in seen:
                seen.add(pid)
                selected.append(pid)

            next_stop = stops[idx + 1] if idx + 1 < len(stops) else None
            if next_stop is None:
                daily_route.append({
                    "order": idx + 1,
                    "poi_id": pid,
                    "poi_name": _poi_name(poi),
                    "transport": "none",
                    "distance_km": 0.0,
                    "duration_min": 0,
                    "note": "当日终点",
                })
                continue

            approximate = _haversine_km(_location_of(poi), _location_of(next_stop[1]))
            mode = _choose_transport(approximate, accessible, bad_weather)
            km, minutes, note = _leg_metrics(
                mode, _location_of(poi), _location_of(next_stop[1])
            )

            daily_route.append({
                "order": idx + 1,
                "poi_id": pid,
                "poi_name": _poi_name(poi),
                "transport": _transport_label(mode, km),
                "distance_km": km,
                "duration_min": minutes,
                "note": note,
            })
            legs.append({
                "from": pid,
                "to": next_stop[0],
                "mode": mode,
                "distance_km": km,
                "duration_min": minutes,
                "note": note,
            })
            total_km += km
            total_minutes += minutes

        day_note = "全程同一酒店；住宿费由预算工具按晚计算"
        if accessible:
            day_note += "；无障碍优先：避免长距离步行与骑行"

        days.append({
            "day": day_idx,
            "hotel_id": hotel[0] if hotel else "",
            "hotel_name": _poi_name(hotel[1]) if hotel else "",
            "selected_poi_ids": selected,
            "legs": legs,
            "daily_route": daily_route,
            "note": day_note,
        })

    return days, round(total_km, 1), total_minutes


def generate_route(
    poi_list: List[Dict[str, Any]],
    travel_days: int = 1,
    member_info: Optional[Dict[str, Any]] = None,
    weather: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """
    生成唯一一条"评分与距离综合最佳"路线。

    :param poi_list: tools.poi_api.search_poi 的返回值
    :param travel_days: 旅行天数
    :param member_info: constraints_text["member"]，含 people_desc / accessibility
    :param weather: weather_info，只用于恶劣天气时的交通升级与备注
    :return: route_list（Dict）；daily_plan 与 day_plan 指向同一份按天安排
    """
    travel_days = _positive_int(travel_days, 1)
    buckets = _group_pois(poi_list)
    if not any(buckets.values()):
        raise ValueError("poi_list 为空或没有可用POI，无法规划路线")

    accessible, need_easy = _member_flags(member_info)
    bad_weather = _weather_bad(weather)
    per_day = 2 if need_easy else MAX_SIGHTS_PER_DAY
    limit = travel_days * per_day

    # 1. 先定酒店（全程一家）
    hotel = _choose_hotel(buckets["accommodation"], buckets["sight"][:limit])

    # 2. 两种策略各排一遍，按综合分选优（不穷举，省高德配额）
    candidates = {}
    for strategy in ("score", "distance"):
        ordered = _order_sights(buckets["sight"], hotel, strategy, limit)
        candidates[strategy] = (ordered, _route_composite(ordered, hotel))
    best_strategy = max(candidates, key=lambda key: candidates[key][1])
    ordered_sights = candidates[best_strategy][0]

    # 3. 按天生成站点与分段
    day_plan, total_km, total_minutes = _build_days(
        ordered_sights,
        hotel,
        buckets["food"],
        travel_days,
        per_day,
        accessible,
        bad_weather,
    )

    notes = [
        "路线由本地规则生成：评分优先/距离优先两种方案按综合分选优，非穷举全局最优",
        f"每日最多{per_day}个景点，全程固定1家酒店；住宿按晚计费由预算工具处理",
        "距离/时长优先取高德步行与驾车路径规划；公交地铁、共享单车为规则估算，非实时",
        "未配置高德Key或接口失败时降级为直线距离×1.3的经验估算，并在分段note中标注",
    ]
    if bad_weather:
        notes.append("检测到雨雪/大风天气：短途外优先打车，出行前请复核天气与路况")
    if need_easy:
        notes.append("检测到老人/孕妇/无障碍需求：已减少每日景点并优先打车")

    return {
        "route_id": "r1",
        "route_name": "全程最佳路线（评分与距离综合）",
        "travel_days": travel_days,
        "daily_plan": day_plan,   # 你要求的字段名
        "day_plan": day_plan,     # 兼容 route_planner / budget_calc
        "total_distance_km": total_km,
        "total_duration_min": total_minutes,
        "note": "；".join(notes),
        "strategy": best_strategy,
        "source": "高德 v3/direction(walking/driving) + 本地规则",
    }


# ---------------------------------------------------------------- 面向 LLM 的自然语言输出
_TRANSPORT_VERB = {
    "步行": "步行",
    "打车": "打车",
    "地铁": "坐地铁",
    "公交": "坐公交",
    "共享单车": "骑共享单车",
    "none": "",
}
_TIME_PREFIX = ("", "中午", "下午", "傍晚", "晚上")
_DAY_CN = {1: "一", 2: "二", 3: "三", 4: "四", 5: "五",
           6: "六", 7: "七", 8: "八", 9: "九", 10: "十"}


def _day_label(day_no: int) -> str:
    return f"第{_DAY_CN.get(day_no, str(day_no))}天"


def format_route_for_llm(
    route: Dict[str, Any],
    poi_list: Optional[List[Dict[str, Any]]] = None,
) -> str:
    """把整趟旅程最佳路线转成给 LLM 阅读的按天自然语言描述，作为 LLM 输入。

    只保留行程主线（去掉 legs / daily_route 等重复字段与冗余 note），大幅压缩 token。

    :param route: generate_route 的返回值（含 daily_plan / day_plan）
    :param poi_list: 可选，用于识别 POI 是景点还是餐饮，补充「游玩/吃饭」等动词
    :return: 按天叙述的字符串，例如
             第一天：从XX酒店出发，打车到XX景区游玩，中午步行到附近XX吃饭，...，晚上打车返回XX酒店。
    """
    if not isinstance(route, dict):
        return ""
    plan = route.get("daily_plan") or route.get("day_plan") or []
    if not isinstance(plan, list) or not plan:
        return ""

    cat_index: Dict[str, str] = {}
    for poi in poi_list or []:
        if not isinstance(poi, dict):
            continue
        cat = _category_of(poi)
        for key in (_poi_id(poi, 0), _poi_name(poi)):
            if key and key not in cat_index:
                cat_index[key] = cat

    lines: List[str] = []
    for day in plan:
        if not isinstance(day, dict):
            continue
        day_no = _positive_int(day.get("day"), len(lines) + 1)
        hotel_id = _as_text(day.get("hotel_id"))
        hotel_name = _as_text(day.get("hotel_name")) or "酒店"
        stops = day.get("daily_route") or []
        if not isinstance(stops, list) or not stops:
            lines.append(f"{_day_label(day_no)}：当日无明确行程安排。")
            continue

        start_name = _as_text(stops[0].get("poi_name")) or hotel_name
        parts = [f"从{start_name}出发"]
        last_seg = len(stops) - 2

        for i in range(len(stops) - 1):
            cur = stops[i] if isinstance(stops[i], dict) else {}
            nxt = stops[i + 1] if isinstance(stops[i + 1], dict) else {}
            dest_name = _as_text(nxt.get("poi_name")) or "未知地点"
            dest_id = _as_text(nxt.get("poi_id"))
            cat = cat_index.get(dest_id) or cat_index.get(dest_name)

            is_hotel = (
                (hotel_id and dest_id == hotel_id)
                or dest_name == hotel_name
                or cat == "accommodation"
                or "当日终点" in _as_text(nxt.get("note"))
            )
            verb = _TRANSPORT_VERB.get(_as_text(cur.get("transport")), "")
            if is_hotel:
                action = f"返回{dest_name}"
            elif cat == "food":
                action = f"到附近{dest_name}吃饭"
            elif cat == "sight":
                action = f"到{dest_name}游玩"
            else:
                action = f"到{dest_name}"

            phrase = f"{verb}{action}" if verb else action
            prefix = _TIME_PREFIX[i] if i < len(_TIME_PREFIX) else ""
            if i == last_seg and not prefix:
                prefix = "晚上"
            parts.append(
                phrase if (i == 0 or not prefix) else f"{prefix}{phrase}"
            )

        lines.append(f"{_day_label(day_no)}：" + "，".join(parts) + "。")

    return "\n".join(lines)


if __name__ == "__main__":
    demo_pois = [
        {"poi_id": "s1", "name": "西湖", "category": "sight",
         "poi_score": 4.8, "location": "120.149,30.251"},
        {"poi_id": "s2", "name": "灵隐寺", "category": "sight",
         "poi_score": 4.6, "location": "120.100,30.241"},
        {"poi_id": "f1", "name": "知味观", "category": "food",
         "poi_score": 4.5, "location": "120.165,30.253"},
        {"poi_id": "h1", "name": "湖畔酒店", "category": "accommodation",
         "poi_score": 4.4, "location": "120.155,30.250"},
    ]
    print(generate_route(demo_pois, travel_days=1))
