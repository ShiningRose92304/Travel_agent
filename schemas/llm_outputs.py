"""两个 LLM 输出节点的结构化契约（Pydantic v2）。

- PreferenceExtraction: nodes/preference_collector.py
- Constraints:          nodes/constraint_normalizer.py

契约同时作为 prompt 的 JSON Schema 来源与下游 state 的归一化入口，
取代原先散落在 workflow.py::_constraint_node 的字段别名补丁。
"""
import json
import re
from typing import Any, Optional, TypeVar

from pydantic import (
    AliasChoices,
    BaseModel,
    ConfigDict,
    Field,
    ValidationError,
    model_validator,
)

T = TypeVar("T", bound=BaseModel)


class LLMOutputValidationError(ValueError):
    """LLM 输出无法解析为 JSON 或不符合结构化契约。"""


class PreferenceExtraction(BaseModel):
    """preference_collector 的 LLM 输出。"""

    model_config = ConfigDict(extra="ignore")

    is_complete: bool
    fail_reason: str = ""
    raw_preferences_text: str = ""


class TimeInfo(BaseModel):
    # 两种用法，ignore表示model没有定义的字段如果出现直接丢弃
    # forbid表示model没有定义的字段如果出现直接报错（强校验规则）
    model_config = ConfigDict(extra="ignore")

    # Field额外说明
    travel_days: int = Field(
        default=1,
        ge=1, #大于等于
        validation_alias=AliasChoices("travel_days", "total_travel_days"), #别名
    )
    start_date: Optional[str] = None
    end_date: Optional[str] = None


class BudgetInfo(BaseModel):
    model_config = ConfigDict(extra="ignore")

    total_budget: Optional[int] = Field(default=None, ge=0)
    sight: Optional[int] = Field(default=None, ge=0)
    accommodation: Optional[int] = Field(default=None, ge=0)
    food: Optional[int] = Field(default=None, ge=0)
    transport: Optional[int] = Field(default=None, ge=0)


class MemberInfo(BaseModel):
    model_config = ConfigDict(extra="ignore")

    count: Optional[int] = Field(
        default=None,
        validation_alias=AliasChoices("count", "total_members"),
        ge=1,
    )
    people_desc: str = ""
    special_groups: list[str] = Field(default_factory=list)
    accessibility: Optional[bool] = None #是否需要无障碍设施

    #after表示在所有字段校验完毕后，self已经有数据了，才可调用方法
    #_下划线表示内部方法，外部不可调用
    @model_validator(mode="after")
    def _normalize(self) -> "MemberInfo":
        """归一化人数描述与无障碍标记，保证下游拿到一致的字段。"""
        if not self.people_desc:
            if self.special_groups:
                self.people_desc = "、".join(str(g) for g in self.special_groups)
            elif self.count:
                self.people_desc = f"{self.count}人"
        if self.accessibility is None:
            desc = self.people_desc or "、".join(str(g) for g in self.special_groups)
            self.accessibility = any(k in desc for k in ("轮椅", "行动不便"))
        return self


class Constraints(BaseModel):
    """constraint_normalizer 的 LLM 输出，也是下游工具共享的约束契约。"""

    model_config = ConfigDict(extra="ignore")

    destination: str
    time: TimeInfo = Field(default_factory=TimeInfo)
    budget: BudgetInfo = Field(default_factory=BudgetInfo)
    preferences: list[str] = Field(default_factory=list)
    member: MemberInfo = Field(
        default_factory=MemberInfo,
        validation_alias=AliasChoices("member", "member_info"),
    )


def prompt_schema(model: type[BaseModel]) -> str:
    """规范llm的prompt"""
    # 拿到规范化数据模型model的说明书schema：描述这份数据长什么的说明文档
    schema = model.model_json_schema()
    defs = schema.get("$defs", {})

    def inline(node: Any) -> Any:
        if isinstance(node, dict):
            if "$ref" in node:
                return inline(defs.get(node["$ref"].rsplit("/", 1)[-1], {}))
            return {
                k: inline(v)
                for k, v in node.items()
                if k not in ("title", "default", "$defs")
            }
        if isinstance(node, list):
            return [inline(x) for x in node]
        return node

    return json.dumps(inline(schema), ensure_ascii=False, indent=2)


def parse_llm_output(model: type[T], content: Any) -> T:
    """
    入参：model数据模型，content是llm输出
    作用：对llm输出做解析、清洗、格式化校验
    """
    # llm输出已经是数据模型了，直接返回
    if isinstance(content, model):
        return content
    # llm输出是dict，直接校验
    if isinstance(content, dict):
        return model.model_validate(content)
    # 只接受llm输出是文本或字典，其他直接抛异常
    if not isinstance(content, str):
        raise ValueError(f"LLM 输出既不是文本也不是 dict: {type(content).__name__}")

    text = content.strip()
    if not text:
        raise ValueError("LLM 输出为空")

    # 正则匹配```json ... ``` 或者 ``` ... ```
    # 剥离这一层，只取里面内容
    fence = re.search(r"```(?:json)?\s*(.*?)```", text, re.DOTALL)
    if fence:
        text = fence.group(1).strip()

    try:
        data = json.loads(text)
    # 尝试把llm输出当作完整json加载,如果加载失败,兜底处理
    except json.JSONDecodeError:
        start, end = text.find("{"), text.rfind("}")
        if start == -1 or end <= start:
            raise LLMOutputValidationError(f"LLM 输出不是合法 JSON: {text[:200]}") from None
        try:
            data = json.loads(text[start : end + 1])
        except json.JSONDecodeError as e:
            raise LLMOutputValidationError(f"LLM 输出不是合法 JSON: {e}") from None

    try:
        # 核心，拿到符合model校验后的数据
        return model.model_validate(data)
    except ValidationError as e:
        raise LLMOutputValidationError(f"LLM 输出不符合 {model.__name__} 契约: {e}") from e
