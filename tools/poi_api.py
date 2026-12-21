"""
根据destination、travel_days和用户偏好，查询目的地附近符合条件的sight、foods、acommdation
按照每日sight3-5个、foods3-4个，整趟旅程确定一个住宿、但是提供5个选择的标准，返回poi_list:List[Dict[str,Any]]，返回的poi_list需要按照poi_type分类，意味着属于sight的放在一块，属于food的放在一块，然后在相同分类中，按照评分降级展示；
每个poi包括poi_id、poi_name、poi_type(sight、foods、acommodation)、poi_score（高德搜索出来的该poi评分累加用户偏好的总评分评分）、poi_address、location(经纬度)
"""
import os
from typing import Any, Dict, List, Optional, Tuple

import requests
from dotenv import load_dotenv

load_dotenv()

AMAP_BASE_URL = "https://restapi.amap.com"

# 高德大类编码 -> 项目统一类型名（与 budget_calc.py / state.py 保持一致）
TYPE_CODE_TO_NAME = {
    "110000": "sight",
    "050000": "food",
    "100000": "accommodation",
}
TYPE_ORDER = ["sight", "food", "accommodation"]

SIGHTS_PER_DAY = 5
FOODS_PER_DAY = 4
ACCOMMODATION_OPTIONS = 5

SEARCH_RADIUS = 3000
PAGE_SIZE = 25       # 高德建议 offset 不超过 25
MAX_PAGES = 2        # 最多取 50 条/类，足够 7 天行程

DEFAULT_RATING = 3.0
PREF_SCORE_STEP = 0.1
MAX_SCORE = 5.0

# 偏好标签 -> 中文关键词（简单匹配，不做复杂语义理解）
PREFERENCE_KEYWORDS = {
    "自然风光": ["公园", "风景", "山", "湖", "自然"],
    "美食": ["餐厅", "美食", "小吃", "饭店", "菜"],
    "博物馆": ["博物馆", "纪念馆", "美术馆"],
    "文化": ["文化", "博物馆", "古迹", "寺庙"],
    "历史": ["历史", "古迹", "古城", "遗址"],
    "购物": ["购物", "商场", "超市", "市场"],
    "休闲": ["公园", "休闲", "广场", "温泉"],
    "亲子": ["儿童", "亲子", "动物园", "游乐园"],
    "住宿": ["酒店", "宾馆", "民宿", "旅馆"],
    "咖啡": ["咖啡", "咖啡厅"],
    "艺术": ["艺术", "美术馆", "画廊"],
}

# MVP 静态价格区间（非实时价格，仅用于预算演示）
PRICE_RANGE_BY_TYPE = {
    "sight": [20, 100],
    "food": [40, 150],
    "accommodation": [150, 500],
}


def _positive_int(value: Any, default: int) -> int:
    """把外部传入的数字转成正整数，非法值用默认值兜底。"""
    try:
        number = int(value)
    except (TypeError, ValueError):
        return default
    return number if number > 0 else default


def _get_api_key() -> str:
    key = os.getenv("AMAP_WEB_API_KEY", "").strip()
    if not key:
        raise ValueError("缺少高德 Web 服务 API Key：请在 .env 中设置 AMAP_WEB_API_KEY")
    return key


def _get_json(url: str, params: Dict[str, Any]) -> Dict[str, Any]:
    """统一 GET 请求；网络/解析失败返回空字典，由调用方兜底。"""
    try:
        resp = requests.get(url, params=params, timeout=15)
        resp.raise_for_status()
        data = resp.json()
    except Exception:
        return {}
    return data if isinstance(data, dict) else {}


def _as_text(value: Any) -> str:
    """高德对缺失字段有时返回 []，统一转为空字符串。"""
    if not value or isinstance(value, (list, dict)):
        return ""
    return str(value).strip()


def _geocode(destination: str, key: str) -> Tuple[str, str]:
    """目的地 -> (经度, 纬度)。高德 location 格式为 '经度,纬度'。"""
    data = _get_json(
        AMAP_BASE_URL + "/v3/geocode/geo",
        {"key": key, "address": destination},
    )
    geocodes = data.get("geocodes")
    if not isinstance(geocodes, list) or not geocodes:
        raise ValueError(
            f"没有找到目的地：{destination}，错误信息：{_as_text(data.get('info'))}"
        )
    location = _as_text(geocodes[0].get("location"))
    parts = location.split(",")
    if len(parts) != 2:
        raise ValueError(f"目的地坐标解析失败：{destination}")
    return parts[0], parts[1]


def _search_around(
    key: str, location: str, type_code: str, radius: int, need: int
) -> List[Dict[str, Any]]:
    """按类型搜索附近 POI；翻页取够 need 条为止，某类失败时返回已取到的部分。"""
    collected: List[Dict[str, Any]] = []
    seen_ids = set()
    for page in range(1, MAX_PAGES + 1):
        if len(collected) >= need:
            break
        data = _get_json(
            AMAP_BASE_URL + "/v3/place/around",
            {
                "key": key,
                "location": location,
                "radius": radius,
                "types": type_code,
                "offset": PAGE_SIZE,
                "page": page,
                "extensions": "all",   # 关键：拿到 rating / website / tag / biz_ext
                "sortrule": "weight",
            },
        )
        if _as_text(data.get("status")) != "1":
            break
        pois = data.get("pois")
        if not isinstance(pois, list) or not pois:
            break
        for raw in pois:
            if not isinstance(raw, dict):
                continue
            poi_id = _as_text(raw.get("id"))
            if poi_id and poi_id in seen_ids:
                continue
            if poi_id:
                seen_ids.add(poi_id)
            collected.append(raw)
            if len(collected) >= need:
                break
        if len(pois) < PAGE_SIZE:
            break
    return collected


def _parse_rating(value: Any) -> Optional[float]:
    """高德 rating 是字符串，缺失时可能是 []，需要安全转换。"""
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        try:
            return float(value.strip())
        except ValueError:
            return None
    return None


def _count_preference_matches(
    preference_tags: List[str], poi_type_text: str, name: str
) -> int:
    """一个偏好标签命中一次就加一次分，简单可解释。"""
    matched = 0
    for tag in preference_tags:
        t = str(tag).strip()
        if not t:
            continue
        keywords = PREFERENCE_KEYWORDS.get(t, [t])
        if any(k in poi_type_text or k in name for k in keywords):
            matched += 1
    return matched


def _build_poi(
    raw: Dict[str, Any], poi_type: str, preference_tags: List[str]
) -> Dict[str, Any]:
    """把高德原始 POI 转成项目统一字段，并计算 poi_score。"""
    # 兼容文档里 pois[].poi 的嵌套写法
    if isinstance(raw.get("poi"), dict):
        raw = raw["poi"]

    name = _as_text(raw.get("name"))
    type_text = _as_text(raw.get("type"))
    biz_ext = raw.get("biz_ext") if isinstance(raw.get("biz_ext"), dict) else {}
    rating = _parse_rating(biz_ext.get("rating"))

    matched = _count_preference_matches(preference_tags, type_text, name)
    base = rating if rating is not None else DEFAULT_RATING
    score = round(min(MAX_SCORE, base + PREF_SCORE_STEP * matched), 2)

    # 标签 = 类型串拆分 + 特色 tag + 命中的偏好
    tags = [t.strip() for t in type_text.split(";") if t.strip()]
    feature_tag = _as_text(raw.get("tag"))
    if feature_tag and feature_tag not in tags:
        tags.append(feature_tag)
    for tag in preference_tags:
        t = str(tag).strip()
        if t and t not in tags and any(
            k in type_text or k in name for k in PREFERENCE_KEYWORDS.get(t, [t])
        ):
            tags.append(t)

    return {
        # 目标字段
        "poi_id": _as_text(raw.get("id")),
        "poi_name": name,
        "poi_type": poi_type,
        "poi_score": score,
        "poi_address": _as_text(raw.get("address")),
        "location": _as_text(raw.get("location")),  # 高德格式："经度,纬度"
        "poi_phone": _as_text(raw.get("tel")),
        "poi_website": _as_text(raw.get("website")),
        "poi_tags": tags,
        # 兼容现有管线的字段
        "name": name,
        "category": poi_type,
        "price_range": list(PRICE_RANGE_BY_TYPE.get(poi_type, [0, 0])),
        "source": "Amap",
    }


def search_poi(
    destination: str,
    preference_tags: Optional[List[str]] = None,
    radius: int = SEARCH_RADIUS,
    limit_per_type: Optional[int] = None,
    travel_days: int = 1,
) -> List[Dict[str, Any]]:
    """
    根据目的地 + 偏好 + 天数，搜索景点/餐饮/住宿候选。

    :param destination: 目的地名称，如 "杭州"
    :param preference_tags: 偏好标签，如 ["自然风光", "美食"]；只用于加分，不做硬过滤
    :param radius: 搜索半径（米）
    :param limit_per_type: 单类候选上限；None 表示按 travel_days 自动计算
    :param travel_days: 旅行天数，决定景点/餐饮候选数量
    :return: 按 sight -> food -> accommodation 分组、组内按 poi_score 降序的扁平列表
    """
    if not destination or not str(destination).strip():
        raise ValueError("目的地 destination 不能为空")

    preference_tags = preference_tags or []
    travel_days = _positive_int(travel_days, 1)
    key = _get_api_key()
    location = ",".join(_geocode(str(destination).strip(), key))

    need_by_type = {
        "sight": travel_days * SIGHTS_PER_DAY,
        "food": travel_days * FOODS_PER_DAY,
        "accommodation": ACCOMMODATION_OPTIONS,
    }

    buckets: Dict[str, List[Dict[str, Any]]] = {t: [] for t in TYPE_ORDER}
    for type_code, poi_type in TYPE_CODE_TO_NAME.items():
        need = need_by_type[poi_type]
        if limit_per_type is not None:
            need = min(need, _positive_int(limit_per_type, need))
        raw_pois = _search_around(key, location, type_code, radius, need)
        candidates = [
            _build_poi(raw, poi_type, preference_tags)
            for raw in raw_pois
        ]
        candidates.sort(key=lambda p: (-p["poi_score"], p["poi_name"]))
        buckets[poi_type].extend(candidates[:need])

    result: List[Dict[str, Any]] = []
    for poi_type in TYPE_ORDER:
        result.extend(buckets[poi_type])

    if not result:
        raise RuntimeError(
            f"没有找到 {destination} 附近的 POI，请检查 Key 配额或目的地"
        )
    return result


if __name__ == "__main__":
    print(search_poi("杭州", ["自然风光", "美食"], travel_days=1))
