# Agent API Demo 验证报告

- 验证时间（UTC）：2026-12-13T08:58:03.850843+00:00
- Git revision：`84811cbe`
- 数据文件：`data/yuxin_20.json`、`data/yuxin_challenge_20.json`、`data/zhq_data.json`
- 预期题目数：60（基础集 20 + 挑战集 20 + 扩展集 20）
- 自动验证结果：**通过**


## 分类统计：`yuxin_20.json`

| 分类 | 数量 |
|---|---:|
| `advanced_configuration` | 4 |
| `basic_submission` | 4 |
| `benchmark_discovery` | 2 |
| `benchmark_selection` | 4 |
| `job_lifecycle` | 5 |
| `preflight` | 1 |

## 分类统计：`yuxin_challenge_20.json`

| 分类 | 数量 |
|---|---:|
| `advanced_configuration` | 6 |
| `api_disambiguation` | 4 |
| `benchmark_selection` | 6 |
| `constraint_handling` | 4 |

## 分类统计：`zhq_data.json`

| 分类 | 数量 |
|---|---:|
| `advanced_configuration` | 6 |
| `basic_submission` | 8 |
| `benchmark_selection` | 6 |

## 自动检查

- [通过] 三个 JSON 均可解析且各包含 20 条数据。
- [通过] ID、自然语言输入和完整标准答案在三份数据中均不重复。
- [通过] API 方法与路径存在于当前 OpenAPI。
- [通过] POST 请求体通过当前 Pydantic 模型校验。
- [通过] Benchmark 均为当前已验证条目。
- [通过] 所有显式子集均存在于 Benchmark Catalog。

## 范围与限制

- 第一版只验证单轮 Prompt 到单个 FastAPI 调用的静态映射。
- Benchmark 选择题要求测试框架同时提供 `benchmark_catalog.json`。
- 本报告不代表 60 条任务均进行了真实模型推理。
- 正式交付前建议抽取提交、Judge、VLM、事件和取消等代表性用例做小规模验证。
