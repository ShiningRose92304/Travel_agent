# myTravelAgent｜旅行攻略 Agent

一句话输入旅行需求（目的地、天数、人数、预算、偏好），自动完成 **需求校验 → 约束结构化 → POI 检索 → 路线规划 → 预算估算 → 攻略生成**，输出一份完整、可追溯的旅游攻略。

## 核心特点

| 特点                   | 说明                                                                                                                                                                     |
| ---------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| **六节点确定性流水线** | 基于 LangGraph 的条件边按固定顺序串联 6 个业务节点；未安装 LangGraph 时自动降级为等价的顺序执行，无需改动业务代码                                                        |
| **LLM 与工具各司其职** | LLM 只负责「信息校验 / 结构化抽取 / 文案撰写」三类语言任务；POI 搜索、路线编排、预算计算全部由高德 API 与确定性算法完成，从源头抑制幻觉                                  |
| **严禁编造**           | 攻略撰写强制「只使用提供的信息」；预算查不到 POI 真实价格时不虚构数字，改以 `note` 提示用户自行核实，并给出「粗略估算」声明                                              |
| **面向真实出行约束**   | 天数、人数、特殊人群（老人/小孩/孕妇/轮椅）、住宿房型、恶劣天气交通升级、预算上限超支提示均纳入计算；全程只定一家酒店，避免频繁搬运行李                                  |
| **全链路可观测**       | `State.trace` 记录每个节点的入参、出参、命中与异常；`tools/llm_cost.py` 按节点统计 token 与费用（含缓存命中、DeepSeek 峰谷计价），运行结束打印汇总                       |
| **Pydantic 结构化校验** | LLM 输出与工具/节点输出均经 `schemas/` 下的 Pydantic v2 模型校验与归一化；契约同时作为 prompt 的 JSON Schema 来源，消除字段漂移与别名补丁，校验失败在 `trace` 记为 `validation_error` 并早停 |
| **强兜底与早停**       | 每个节点都有输入缺失 / 异常分支，写入 `stop_reason` 与 `error` 后立即沿 `stop` 边终止；字段别名（如 `member_info`/`total_members`、`daily_plan`/`day_plan`）由 Pydantic 模型统一兼容归一 |
| **前端实时流式界面**   | 新增前端界面，能够实时获取后端流式数据：最后一个节点 `itinerary_synthesizer` 通过 `llm.stream` 逐 token 生成，经 SSE 实时推送到浏览器，边生成边渲染 Markdown（打字机效果） |
| **测评集与效果验证**   | `eval/` 提供真机端到端评测：以 `test_cases.json` 驱动完整 `run()`，从流程、约束一致、业务硬规则、防幻觉、兜底早停、价格诚实等维度对攻略输出自动打分，并生成含 token/费用/耗时的 `report.json` |

### 前端界面预览

![前端界面预览](static/preview.png)

启动服务后访问 `http://127.0.0.1:8000/` 即可使用：

```powershell
uvicorn server:app --reload
```

## 工作流程

```text
用户自然语言需求
       │
       ▼
┌──────────────────────┐  LLM   校验必要字段（目的地/天数/人数/总预算/偏好），
│ 1. preference_collector │      过滤无效与矛盾信息；缺失则最多追问一轮并早停
└──────────┬───────────┘
           ▼
┌──────────────────────┐  LLM   自然语言 → 结构化 JSON（destination/time/
│ 2. constraint_normalizer │     budget/preferences/member），Pydantic 校验
└──────────┬───────────┘
           ▼
┌──────────────────────┐  工具  高德地理编码 + 周边搜索，按 sight/food/
│ 3. poi_searcher         │      accommodation 分类，偏好标签加分排序
└──────────┬───────────┘
           ▼
┌──────────────────────┐  工具  综合评分与距离择优，按天编排景点/餐饮/交通，
│ 4. route_planner        │      全程一家酒店，生成唯一最佳路线
└──────────┬───────────┘
           ▼
┌──────────────────────┐  工具  按天按类估算区间预算（景点/餐饮/住宿/交通），
│ 5. budget_estimator     │      计入人数与房型，标注超预算提示
└──────────┬───────────┘
           ▼
┌──────────────────────┐  LLM   基于以上全部结构化结果撰写攻略（禁止编造）
│ 6. itinerary_synthesizer │
└──────────┬───────────┘
           ▼
       最终攻略 + trace + LLM 用量汇总
```

节点之间通过分层 `TypedDict` 的 `State` 传递数据（`raw_preferences_text`、`constraints_text`、`poi_list`、`route_list`、`budget_detail`、`itinerary_draft`、`output_text`、`trace` 等），而非裸字符串，保证契约清晰、便于单测。

## 结构化校验（Pydantic）

在**跨边界的数据契约**上引入 Pydantic v2，而非对所有中间变量套模型，做到「一处定义、贯穿全链路」：

| 边界         | 契约模型（`schemas/`）                                   | 校验方式与收益                                                                                                                                     |
| ------------ | -------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------- |
| LLM 输出     | `llm_outputs.py`：`PreferenceExtraction`、`Constraints`  | `prompt_schema()` 由模型生成紧凑 JSON Schema 注入 prompt，实现提示词与代码契约单一来源；`parse_llm_output()` 清洗 markdown 代码块围栏与杂质文本后 `model_validate`，兼容字段别名与类型强制 |
| 工具输出     | `tools.py`：`Poi`、`Route`、`BudgetDetail`               | 工具函数用模型构建输出，收敛 POI 双套字段（`name`/`category`）与路线双写（`daily_plan`/`day_plan`）；`poi_type` 用 `Literal` 限定、`poi_score` 限定 `[0,5]` |
| Node 输出结果 | `tools.py`：`ItineraryDraft` 及上述模型                  | 节点写回 `State` 前做 `model_validate(...).model_dump()` 边界校验，拦住脏工具输出并早停；工具仍返回 `dict` / `list[dict]`，与 `State(TypedDict)` 兼容 |

- **失败可观测**：解析或校验失败统一抛 `LLMOutputValidationError`，节点在 `trace` 记录 `validation_error` 事件并写入 `error` / `stop_reason`，沿 `stop` 边终止。
- **兼容性设计**：采用 `llm.invoke` + `model_validate`（而非 `with_structured_output`），既兼容 `FakeListChatModel` 单测，也适配任意 OpenAI-compatible 模型；最后一个流式节点 `itinerary_synthesizer_stream` 保持纯文本，不套结构化输出。
- **异常归一**：字段别名（如 `member_info`/`total_members`、`total_travel_days`/`travel_days`）、默认值、人群描述与无障碍标记均由 `Constraints` 统一归一化，取代原先 `workflow.py::_constraint_node` 的补丁代码。

## 核心功能与工具

| 能力               | 节点                                            | 工具函数                                           | 用途                                                                                                  |
| ------------------ | ----------------------------------------------- | -------------------------------------------------- | ----------------------------------------------------------------------------------------------------- |
| POI 点位搜索       | `poi_searcher`                                  | `tools/poi_api.py::search_poi`                     | 高德地理编码 + 周边检索景点/餐饮/住宿；按偏好标签加权评分、分类并按评分降序返回                       |
| 路线规划           | `route_planner`                                 | `tools/route_api.py::generate_route`               | 基于 POI 与天数，以「评分 - 距离惩罚」择优，生成每日行程与分段交通方式（步行/共享单车/公交地铁/打车） |
| 预算估算           | `budget_estimator`                              | `tools/budget_calc.py::calc_route_budget`          | 计算每日与总计的景点/餐饮/住宿/交通预算区间，按人数安排房间，输出 `over_pay` 与 `note`                |
| 偏好收集与约束归一 | `preference_collector`、`constraint_normalizer` | LLM Prompt + `tools/llm_cost.py::record_llm_usage` | 必填项校验、无效信息过滤、自然语言转结构化 JSON                                                       |
| 攻略生成           | `itinerary_synthesizer`                         | `format_route_for_llm` / `format_budget_for_llm`   | 将路线与预算格式化后交由 LLM 汇总成文                                                                 |
| 成本观测           | 全局                                            | `tools/llm_cost.py::summarize_usage`               | 按节点汇总 LLM 调用次数、token 与估算费用                                                             |

## 文件结构

```text
code/
├── workflow.py                 # 核心：LangGraph 编排、节点适配、早停条件边、对外入口 run()
├── state.py                    # State(TypedDict) 分层状态定义
├── schemas/                    # Pydantic v2 结构化校验契约
│   ├── llm_outputs.py          # LLM 输出模型（PreferenceExtraction / Constraints）+ schema/清洗校验
│   └── tools.py                # 工具与节点输出模型（Poi / Route / BudgetDetail / ItineraryDraft）
├── main.py                     # 入口文件（占位）
├── config.py                   # 配置（占位）
├── .env.example                # 环境变量模板
├── pytest.ini                  # pytest 配置
├── nodes/                      # 6 个业务节点 + 预留节点
│   ├── preference_collector.py     # 偏好收集与必填项校验（LLM）
│   ├── constraint_normalizer.py    # 约束归一为结构化 JSON（LLM）
│   ├── poi_searcher.py             # POI 检索节点
│   ├── route_planner.py            # 路线规划节点
│   ├── budget_estimator.py         # 预算估算节点
│   ├── itinerary_sysnthesizer.py   # 攻略生成节点（LLM，函数名为 itinerary_synthesizer）
│   ├── output_formatter.py         # 输出格式化（占位）
│   └── safety_reviewer.py          # 人工审核（设计草稿）
├── tools/                      # 工具层：外部依赖封装 + 内部逻辑
│   ├── poi_api.py              # 高德 POI 搜索与偏好打分
│   ├── route_api.py            # 高德距离/时间 + 路线编排与交通推荐
│   ├── budget_calc.py          # 分类区间预算计算与 LLM 输入格式化
│   ├── llm_cost.py             # token / 费用统计（按节点）
│   └── weather_api.py          # 天气（占位）
├── tests/
│   ├── conftest.py             # empty_state / llm / mock_llm fixture
│   ├── unit/                   # 各业务节点与 Pydantic 契约单元测试
│   └── test_e2e_eval.py        # 端到端效果评测（pytest 参数化入口，读 eval/test_cases.json）
└── eval/                       # 测评集与真机效果评估器
    ├── test_cases.json         # 8 条典型用例（正常/缺失/特殊人群/超预算/否定偏好）
    ├── evaluator.py            # 驱动 run()、按维度打分、生成报告
    └── report.json             # 评测报告（通过率、各检查项、token/费用/耗时，运行后生成）
```

## 快速开始

1. 准备环境变量：复制 `.env.example` 为 `.env`，填入 `LLM_API_KEY`（或 `OPENAI_API_KEY`）与 `AMAP_WEB_API_KEY`，可选配置 `LLM_BASE_URL`、`LLM_MODEL`（默认 `deepseek-chat`）。

2. 运行一次完整流程：

```powershell
python workflow.py "我想去杭州玩3天，2个人，预算3000元，喜欢自然风光和美食"
```

不带参数时自动使用上述默认示例。运行结束会依次打印「最终输出」「执行轨迹 trace」「按节点的 LLM 用量汇总」。

3. 在代码中调用：

```python
from workflow import run
result = run("我想去杭州玩3天，2个人，预算3000元，喜欢自然风光和美食")
print(result["output_text"])
```

## 测试

测试分两层：**单元测试**（保底层不回归）与 **测评集效果验证**（验证 Agent 最终输出质量）。

### 1. 单元测试

位于 `tests/unit/`，覆盖各业务节点与 Pydantic 契约（使用 `empty_state` 与真实/模拟 LLM，大部分无需 API Key）：

```powershell
pytest tests/unit/ -v                                  # 全部节点与契约测试
pytest tests/unit/test_constraint_normalizer.py -v     # 单个节点测试
pytest tests/unit/test_schemas.py -v                   # Pydantic 结构化契约测试
```

### 2. 测评集与 Agent 输出效果验证（真机）

`eval/` 是面向**完整流水线输出**的测评集：以 `eval/test_cases.json` 中的自然语言需求逐条调用 `workflow.run()`，对最终攻略与中间 `State` 做自动化打分，用于回归验证、prompt 调优和模型替换前后对比。需先在 `.env` 配好 `LLM_API_KEY` 与 `AMAP_WEB_API_KEY`。

```powershell
python -m eval.evaluator              # 跑全量用例，打印通过率并生成 eval/report.json
pytest tests/test_e2e_eval.py -v      # 以 pytest 逐条运行，失败时输出失败项与攻略片段
pytest tests/test_e2e_eval.py -k TC01 -v   # 单独运行某条用例
```

**测评用例**（`eval/test_cases.json`，当前 8 条，覆盖典型与边界场景）：

| ID | 场景 | 关键验证点 |
| -- | ---- | ---------- |
| TC01 | 标准正常（杭州 3 天 2 人 3000 元） | 约束一致、单酒店、无幻觉、输出完整 |
| TC02 | 必填全缺（「我想去玩」） | `missing_required_info` 早停、追问完整、无 JSON 泄漏 |
| TC03 | 特殊人群 + 无障碍（老人/轮椅） | `accessibility`、特殊人群识别 |
| TC04 | 极端低预算（5 天 3 人 500 元） | 不虚构低价、含价格核实声明 |
| TC05 | 含否定偏好（不要爬山） | 目的地/天数/人数一致、偏好保留 |
| TC06 | 缺出行天数 | 早停并追问「天数」 |
| TC07 | 正常·换城市（西安 4 天） | 约束一致、单酒店、无幻觉 |
| TC08 | 亲子 + 住宿偏好（带 5 岁小孩） | 特殊人群识别、不编造价格 |

每条用例由 `query`（用户输入）与 `expect`（期望断言）组成，可按需增删，例如：

```json
{
  "id": "TC09",
  "query": "我想去青岛玩2天，2个人，预算2500元，喜欢海鲜",
  "expect": {
    "should_complete": true,
    "destination": "青岛",
    "travel_days": 2,
    "members": 2,
    "total_budget": 2500,
    "single_hotel": true,
    "no_hallucination": true,
    "must_contain": ["预算"],
    "min_output_len": 200
  }
}
```

**评测维度**（`eval/evaluator.py` 逐项检查，全部通过才算该用例通过）：

| 维度 | 检查内容 |
| ---- | -------- |
| `flow` / `stop_reason` | 是否按预期完成或早停，`stop_reason` 是否符合期望 |
| `constraints` | 目的地、天数、人数、总预算、无障碍、特殊人群、偏好与输入一致 |
| `business_rules` | 全程单酒店、`daily_plan` 天数与行程天数匹配 |
| `output` | 必含关键词、最小输出长度 |
| `anti_hallucination` | 攻略中出现的金额必须来自上游 `budget_detail`/`poi_list`/`constraints`，无 `validation_error` trace |
| `fallback` | 早停用例追问文案完整（支持同义表述）、不泄漏 JSON 字段 |
| `price_honesty` | 查不到真实价格时有「核实/粗略估算」声明，不虚构数字 |

运行后生成 `eval/report.json`，记录每条用例的检查明细、失败项、`stop_reason`、token 与估算费用、耗时，以及总通过率汇总。真机调用存在波动，建议每次改动后重复运行观察稳定性（pass@k），把新发现的坏用例沉淀进 `test_cases.json` 形成回归闭环。

## 当前阶段与后续方向

当前为 **MVP 版本**：固定六节点顺序执行、信息缺失最多追问一轮、预算为粗略区间估算；已接入前端界面，最后一个节点通过 SSE 实时流式输出攻略。预留的 `safety_reviewer`（人工审核）等为后续迭代方向。
