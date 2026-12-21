# geocode地理编码
# tools/poi_api.py
from typing import List, Dict, Any

def mock_poi_search(destination: str, preference_tags: List[str]) -> List[Dict[str, Any]]:
    """
    mock POI 检索，返回景点、餐厅、住宿候选
    """
    base_poi = [
        {
            "poi_id": "p1",
            "name": f"{destination} 风光景区",
            "category": "sight",
            "price_range": [40, 80],
            "tags": ["自然风光"],
            "location": f"{destination}城东"
        },
        {
            "poi_id": "p2",
            "name": f"{destination} 城市博物馆",
            "category": "sight",
            "price_range": [0, 20],
            "tags": ["博物馆"],
            "location": f"{destination}市中心"
        },
        {
            "poi_id": "p3",
            "name": f"{destination} 本地菜馆",
            "category": "food",
            "price_range": [60, 120],
            "tags": ["美食"],
            "location": f"{destination}市中心"
        },
        {
            "poi_id": "p4",
            "name": f"{destination} 精品民宿",
            "category": "accommodation",
            "price_range": [180, 350],
            "tags": ["休闲"],
            "location": f"{destination}城西"
        },
        {
            "poi_id": "p5",
            "name": f"{destination} 特色小吃街",
            "category": "food",
            "price_range": [30, 80],
            "tags": ["美食"],
            "location": f"{destination}城南"
        }
    ]
    # 简单过滤：优先命中偏好标签
    if not preference_tags:
        return base_poi
    filtered = [item for item in base_poi if any(t in item["tags"] for t in preference_tags)]
    return filtered or base_poi
