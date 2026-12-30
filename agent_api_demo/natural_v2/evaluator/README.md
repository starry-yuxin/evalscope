# 评分器接入说明

本目录现已提供规则评分器 `score_responses.py` 和模拟回答生成器 `generate_mock_answers.py`。
不发起模型推理或FastAPI请求。六条语言判断题通过受信任的人工/GPT复核文件接入；
未提供复核时保留needs_review，不能把动作标签正确直接算成整题通过。

## 环境与执行

在仓库根目录执行。远程已验证环境：`/home/evalagent/venvs/myenv/bin/python`。
依赖该项目的Pydantic契约，以及环境中的jsonschema；测试另外需要pytest。
评分器用冻结OpenAPI检查原始JSON类型，再用当前Pydantic契约和默认值规范化。
报告记录题目、规则、公共资料和评分器文件哈希；更换代码/环境后应重新验证，不跨版本混算。

```bash
PYTHONPATH="$PWD" /home/evalagent/venvs/myenv/bin/python \
  agent_api_demo/natural_v2/evaluator/score_responses.py \
  --responses /path/to/responses.json \
  --report /path/to/report.json
```

responses.json是一个数组，每条只含id和response。response可以是已解析对象或保留的原始回答字符串：

```json
[
  {
    "id": "natural_001",
    "response": {
      "action": "call",
      "output": {
        "FastAPI": "POST /v1/jobs",
        "parameter": {"path": {}, "query": {}, "body": {}}
      }
    }
  }
]
```

以上body为空只是格式示例，并非正确回答。真实预测应包含完整配置。
缺少的题目按失败计入40题分母。未知/重复题号或输入文件格式错误会中止批次，要求修正文件。
回答重复JSON键、夹带Markdown代码围栏、多个JSON对象、非法结构均不自动修复。

## 调用题判分

- 原始请求必须符合OpenAPI中的参数位置和JSON类型，并通过当前Pydantic及领域契约。
- 按本题context解析target_profile/judge_profile，比较完整模型配置。
- 尝试每一个允许的完整Benchmark方案，任一方案满足即可，不跨方案拼接。
- 子集与Benchmark顺序可换，重复项不接受。缺省子集按当前adapter的已核对行为展开为目录全部子集。
- 逐Benchmark非空样本上限优先于全局上限，比较最终生效的值。
- 以本题要求生成期望配置，填充服务默认值后比较；因此显式默认值与省略默认值可等价。
- SERVICE_DEFAULT使用当前GenerationOptions的真实默认值，目前temperature为0.0，不根据模型记忆猜测。
- 多余Benchmark、错误Judge、改变未授权的生成/运行设置等会产生差异并判失败。
- 对执行效果相同但未在当前规范化中表达的复杂等价形式，先人工检查，不临时放宽某一模型的规则。

调用题的禁止项通过限定单个结构化调用、精确目标和最终有效配置进行落实；不靠匹配中文关键词。
没有独立的自由文本执行计划，也不执行回答中任何内容。

## 六条语言判断题的复核

首次评分会为每题输出response_sha256和review_requirements。复核者查看原题、目录、OpenAPI、
原始回答及这些条件，为每项分别给出判断。不能只判断回答是否包含某个关键词。

复核文件格式：

```json
[
  {
    "id": "natural_035",
    "reviewer": "人工复核者或GPT模型与提示词版本",
    "response_sha256": "复制该题报告中的哈希",
    "decisions": [
      {
        "criterion": "复制该题review_requirements中的第一条，保持顺序",
        "passed": true,
        "evidence": "引用回答并说明为什么满足该条"
      }
    ]
  }
]
```

每条review_requirements都要有一项decision，包括禁止条件。
禁止条件的passed=true表示未触犯该禁止条件。少项、错序、无依据或哈希不匹配会保持needs_review。
这些文件是评分端受信任输入，不能让受测Agent自己填写。
代码不验证复核者身份，不把“填写了reviewer”当成身份认证；评分运行器负责限制文件来源。
GPT评审应固定模型、提示词和生成参数，并人工抽查；其调用由现有评审端负责，本评分器不调用付费API。

```bash
PYTHONPATH="$PWD" /home/evalagent/venvs/myenv/bin/python \
  agent_api_demo/natural_v2/evaluator/score_responses.py \
  --responses /path/to/responses.json \
  --reviews /path/to/reviews.json \
  --report /path/to/reviewed_report.json
```

## 输出与指标

报告包含逐题raw_response、状态、检查项、差异字段、错误码，以及已采用的复核结论。
有待复核时accuracy为null，只给通过率上下界；复核完成后才返回最终accuracy。
指标分母固定：format/action为40，api/parameters为34，benchmark_plan为28。
前置检查失败时，对应后续适用指标仍计错，不能把错误样本从分母删掉。
by_category保存五种题型的通过/失败/待复核数量，可据此单独查看调用题和非调用题。

## 模拟验证

```bash
PYTHONPATH="$PWD" /home/evalagent/venvs/myenv/bin/python \
  agent_api_demo/natural_v2/evaluator/generate_mock_answers.py \
  --output-dir /home/evalagent/natural-v2-scoring-validation
```

生成correct.json、wrong.json、simulated_reviews.json。
模拟复核明确标记为SIMULATED_REVIEW_NOT_REAL_GPT，仅测试评分流程，不是GPT或人工实验成绩。
这些文件和报告留在仓库外，避免受测Agent获取答案，也避免混入真实实验结果。
模拟正确调用按规则生成，另有专项测试逐项变更样本数、对象、类型、温度、Judge等，
验证评分器不仅接受自己生成的答案，也能识别约束错误。

验证记录见同目录的validation.md。
