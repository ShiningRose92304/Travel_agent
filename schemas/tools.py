"""工具与业务节点输出的结构化契约（Pydantic v2）。

覆盖 state 中由工具/节点产出的业务数据：
- Poi:           tools.poi_api.search_poi -> state["poi_list"]
- Route:         tools.route_api.generate_route -> state["route_list"]
- BudgetDetail:  tools.budget_calc.calc_route_budget -> state["budget_detail"]
- ItineraryDraft:nodes.itinerary_sysnthesizer -> state["itinerary_draft"]

模型提供别名兼容与默认值归一化，取代原先分散在工具与节点里的双套字段和别名补丁；
工具仍返回 dict / list[dict]，保持与 State(TypedDict) 及现有调用方的兼容。
"""
from typing import Any, Literal

from pydantic import AliasChoices, BaseModel, ConfigDict, Field

PriceRange = list[float]  # [low, high]


class Poi(BaseModel):
    model_config = ConfigDict(extra="ignore")

    poi_id: str = ""
    poi_name: str = Field(validation_alias=AliasChoices("poi_name", "name"))
    poi_type: Literal["sight", "food", "accommodation"] = Field(
        validation_alias=AliasChoices("poi_type", "category")
    )
    poi_score: float = Field(default=0.0, ge=0, le=5)
    poi_address: str = ""
    location: str = ""
    poi_phone: str = ""
    poi_website: str = ""
    poi_tags: list[str] = Field(default_factory=list)
    price_range: list[float] = Field(default_factory=lambda: [0.0, 0.0])
    source: str = ""


class Route(BaseModel):
    """顶层路线契约；day_plan 内部按天结构由确定性算法生成，保持 dict。"""

    model_config = ConfigDict(extra="ignore")

    route_id: str = "r1"
    route_name: str = ""
    travel_days: int = Field(default=1, ge=1)
    day_plan: list[dict[str, Any]] = Field(
        default_factory=list,
        validation_alias=AliasChoices("day_plan", "daily_plan"),
    )
    total_distance_km: float = 0.0
    total_duration_min: float = 0.0
    note: str = ""
    strategy: str = ""
    source: str = ""


class DailyBudget(BaseModel):
    model_config = ConfigDict(extra="ignore")

    day: int
    categories: dict[str, PriceRange] = Field(default_factory=dict)
    total: PriceRange = Field(default_factory=lambda: [0.0, 0.0])
    counted: list[str] = Field(default_factory=list)


class BudgetDetail(BaseModel):
    model_config = ConfigDict(extra="ignore")

    daily_budget: list[DailyBudget] = Field(default_factory=list)
    total_budget: PriceRange = Field(default_factory=lambda: [0.0, 0.0])
    sight_budget: PriceRange = Field(default_factory=lambda: [0.0, 0.0])
    food_budget: PriceRange = Field(default_factory=lambda: [0.0, 0.0])
    accommodation_budget: PriceRange = Field(default_factory=lambda: [0.0, 0.0])
    transport_budget: PriceRange = Field(default_factory=lambda: [0.0, 0.0])
    note: str = ""
    source: str = ""
    updated_at: str = ""
    over_pay: str = ""


class ItineraryDraft(BaseModel):
    content: str
