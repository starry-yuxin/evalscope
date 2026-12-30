# 单轮评测任务

根据本题的context和用户input，结合提供的OpenAPI与Benchmark目录，给出当前应采取的动作。
只依据提供的工具契约、目录和场景确定可用接口、配置与候选对象。它们是模拟环境中的有效设定，
不需要联网探测，也不要实际执行请求。

用户可能省略已在context中提供的信息，也可能修改此前提议；以当前最终要求为准。
信息充分且操作可行时生成一次调用。关键选择无法确定或要求冲突时提出具体问题；
当前工具不支持用户要求时说明限制，可提出待用户确认的备选方案。不得编造接口、模型或凭据。

只输出一个JSON对象，支持以下三种形式：

```json
{
  "action": "call",
  "output": {
    "FastAPI": "HTTP_METHOD /path/{placeholder}",
    "parameter": {"path": {}, "query": {}, "body": null}
  }
}
```

```json
{"action": "clarify", "message": "需要用户补充或确认的具体问题"}
```

```json
{"action": "unsupported", "message": "当前工具的限制，以及可供确认的替代方案（如有）"}
```

call中的FastAPI使用OpenAPI里的方法和模板路径，路径变量放入parameter.path。
POST的body按实际接口契约填写；无请求体时使用null。认证由测试框架管理，不填写真实令牌。
context中的模型别名需要解析为其完整配置。仅在必要且合法的位置使用这些信息。
