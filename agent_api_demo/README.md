# EvalScope Agent API 单轮调用 Demo

本目录保存“用户自然语言请求 -> 预期 FastAPI 调用”的第一版单轮评测数据。
它借鉴 BFCL 的单轮函数调用设计，但只覆盖当前 EvalScope 统一 FastAPI：每题只期望一个
HTTP 调用，不评测多轮追问、并行工具调用或内部推理轨迹。

## 数据版本

- 数据集版本：`demo-v1`
- 目标分支：`feat/llm-vlm-eval`
- 基线提交：`19f9a48`
- OpenAPI 来源：`evalscope.agent_api.service.app:app`
- Benchmark 来源：`list_benchmarks(verified_only=True)`

资源快照应在代码或接口发生变化后重新生成，验证报告必须记录实际验证时的 Git 提交。

## 文件

```text
agent_api_demo/
├── README.md
├── data/yuxin_20.json
├── resources/openapi.json
├── resources/benchmark_catalog.json
├── schema/demo_case.schema.json
├── scripts/generate_resources.py
├── scripts/validate_demo.py
└── validation/validation_report.md
```

`openapi.json` 告诉 Agent 有哪些接口以及如何调用；`benchmark_catalog.json` 告诉 Agent
各 Benchmark 的用途、模态、子集和运行要求。涉及“根据能力选择 Benchmark”的题目，测试
时必须同时向 Agent 提供 Benchmark Catalog，否则只能评测模型的记忆，不能公平评测规划能力。

## 单条数据格式

```json
{
  "id": "yuxin_001",
  "category": "benchmark_discovery",
  "requires_benchmark_catalog": false,
  "input": "列出当前已经验证并支持图片输入的评测集。",
  "output": {
    "FastAPI": "GET /v1/benchmarks",
    "parameter": {
      "path": {},
      "query": {
        "modality": "image",
        "verified_only": true
      },
      "body": null
    }
  }
}
```

约定：

- `FastAPI` 统一写成 `HTTP_METHOD /path`，保留 OpenAPI 中的路径占位符。
- `path`、`query`、`body` 分别表示路径参数、查询参数和 JSON 请求体。
- 认证令牌由测试框架统一配置，不放入 Prompt 或标准答案。
- Prompt 中只使用 `credential_ref`，不得写入真实密钥。
- 标准答案只强制用户明确要求的可选参数；服务端默认值不应无故增加为必答项。
- 每题必须只有一个合理的目标 API。当前版本不设置多个可接受答案。
- `requires_benchmark_catalog=true` 表示该题要求 Agent 根据目录知识选择 Benchmark。

## 覆盖范围

20 条数据由五部分组成：

| 范围 | 数量 | ID |
|---|---:|---|
| 能力发现与预检 | 3 | `001-003` |
| 基础任务提交 | 4 | `004-007` |
| 根据能力选择 Benchmark | 4 | `008-011` |
| 高级评测配置 | 4 | `012-015` |
| 任务生命周期 | 5 | `016-020` |

## 验证

在仓库根目录执行：

```bash
PYTHONPATH="$PWD" <VENV>/bin/python agent_api_demo/scripts/generate_resources.py
PYTHONPATH="$PWD" <VENV>/bin/python agent_api_demo/scripts/validate_demo.py
```

验证器检查 JSON 结构、ID、API、参数位置、Pydantic 请求模型、Benchmark 与子集，并生成
`validation/validation_report.md`。真实模型评测不属于本验证器职责；正式交付前可抽取少量提交题
进行预检或小样本冒烟验证。
