"""Validate the single-turn Agent API demo against the current code contract."""

from __future__ import annotations

import json
import re
import subprocess
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from pydantic import TypeAdapter, ValidationError

from evalscope.agent_api.service.app import app
from evalscope.agent_api.service.schemas import HttpEvaluationRequest, JobRequest, PartialCancellationRequest

ROOT = Path(__file__).resolve().parents[1]
DATA_PATHS = {
    ROOT / 'data' / 'yuxin_20.json': 20,
    ROOT / 'data' / 'yuxin_challenge_20.json': 20,
    ROOT / 'data' / 'zhq_data.json': 20,
}
CATALOG_PATH = ROOT / 'resources' / 'benchmark_catalog.json'
REPORT_PATH = ROOT / 'validation' / 'validation_report.md'
CASE_ID_RE = re.compile(r'^(yuxin_(challenge_)?|zhq_data_)[0-9]{3}$')
ALLOWED_CATEGORIES = {
    'benchmark_discovery',
    'preflight',
    'basic_submission',
    'benchmark_selection',
    'advanced_configuration',
    'job_lifecycle',
    'api_disambiguation',
    'constraint_handling',
}


def load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding='utf-8'))


def git_revision() -> str:
    try:
        return subprocess.check_output(['git', 'rev-parse', '--short', 'HEAD'], text=True).strip()
    except (OSError, subprocess.SubprocessError):
        return 'unknown'


def validate_case_shape(case: dict[str, Any], errors: list[str]) -> None:
    case_id = case.get('id', '<missing>')
    if set(case) != {
        'id',
        'category',
        'requires_benchmark_catalog',
        'input',
        'output',
    }:
        errors.append(f'{case_id}: top-level fields do not match the contract')
    if not isinstance(case.get('id'), str) or not CASE_ID_RE.fullmatch(case['id']):
        errors.append(f'{case_id}: invalid id')
    if case.get('category') not in ALLOWED_CATEGORIES:
        errors.append(f'{case_id}: invalid category')
    if not isinstance(case.get('requires_benchmark_catalog'), bool):
        errors.append(f'{case_id}: requires_benchmark_catalog must be boolean')
    if not isinstance(case.get('input'), str) or not case['input'].strip():
        errors.append(f'{case_id}: input must be a non-empty string')

    output = case.get('output')
    if not isinstance(output, dict) or set(output) != {'FastAPI', 'parameter'}:
        errors.append(f'{case_id}: invalid output structure')
        return
    parameter = output.get('parameter')
    if not isinstance(parameter, dict) or set(parameter) != {'path', 'query', 'body'}:
        errors.append(f'{case_id}: parameter must contain path/query/body')
        return
    if not isinstance(parameter['path'], dict) or not isinstance(parameter['query'], dict):
        errors.append(f'{case_id}: path and query must be objects')
    if parameter['body'] is not None and not isinstance(parameter['body'], dict):
        errors.append(f'{case_id}: body must be an object or null')


def collect_benchmarks(body: Any) -> tuple[list[str], dict[str, Any]]:
    if not isinstance(body, dict):
        return [], {}
    config = body.get('config', body)
    if not isinstance(config, dict):
        return [], {}
    return list(config.get('benchmarks') or []), dict(config.get('benchmark_options') or {})


def validate_request_body(case: dict[str, Any], errors: list[str]) -> None:
    case_id = case['id']
    api = case['output']['FastAPI']
    body = case['output']['parameter']['body']
    try:
        if api == 'POST /v1/jobs':
            TypeAdapter(JobRequest).validate_python(body)
        elif api in {'POST /v1/evaluations', 'POST /v1/evaluations/preflight'}:
            HttpEvaluationRequest.model_validate(body)
        elif api == 'POST /v1/evaluations/{job_id}/cancellations':
            PartialCancellationRequest.model_validate(body)
    except ValidationError as exc:
        errors.append(f'{case_id}: request body validation failed: {exc}')


def validate_parameter_locations(case: dict[str, Any], openapi: dict[str, Any], errors: list[str]) -> None:
    case_id = case['id']
    api = case['output']['FastAPI']
    method, path = api.split(' ', 1)
    operation = openapi['paths'][path][method.lower()]
    parameter = case['output']['parameter']
    declared = {
        location: {item['name'] for item in operation.get('parameters', []) if item.get('in') == location}
        for location in ('path', 'query')
    }
    required_path = {
        item['name'] for item in operation.get('parameters', []) if item.get('in') == 'path' and item.get('required')
    }
    actual_path = set(parameter['path'])
    actual_query = set(parameter['query'])
    if actual_path != required_path:
        errors.append(f'{case_id}: path parameters {sorted(actual_path)} do not match {sorted(required_path)}')
    unknown_query = actual_query - declared['query']
    if unknown_query:
        errors.append(f'{case_id}: unknown query parameters {sorted(unknown_query)}')

    request_body = operation.get('requestBody')
    body = parameter['body']
    if request_body and request_body.get('required') and body is None:
        errors.append(f'{case_id}: request body is required')
    if not request_body and body is not None:
        errors.append(f'{case_id}: API does not accept a request body')


def validate_dataset(
    data_path: Path,
    expected_count: int,
    catalog: list[dict[str, Any]],
    openapi: dict[str, Any],
) -> tuple[list[str], Counter[str]]:
    cases = load_json(data_path)
    errors: list[str] = []
    counts: Counter[str] = Counter()

    if not isinstance(cases, list):
        return [f'{data_path.name}: dataset root must be an array'], counts
    if len(cases) != expected_count:
        errors.append(f'{data_path.name}: expected {expected_count} cases, found {len(cases)}')

    ids = [case.get('id') for case in cases if isinstance(case, dict)]
    duplicate_ids = [case_id for case_id, count in Counter(ids).items() if count > 1]
    if duplicate_ids:
        errors.append(f'duplicate ids: {duplicate_ids}')

    api_set = {
        f'{method.upper()} {path}'
        for path, methods in openapi['paths'].items()
        for method in methods
        if method.lower() in {'get', 'post', 'delete'}
    }
    catalog_by_id = {item['benchmark_id']: item for item in catalog}

    for case in cases:
        if not isinstance(case, dict):
            errors.append('case is not an object')
            continue
        validate_case_shape(case, errors)
        if not isinstance(case.get('output'), dict):
            continue
        api = case['output'].get('FastAPI')
        if api not in api_set:
            errors.append(f'{case.get("id")}: unknown API {api!r}')
            continue
        counts[case.get('category', 'unknown')] += 1
        validate_parameter_locations(case, openapi, errors)
        validate_request_body(case, errors)

        body = case['output']['parameter']['body']
        if isinstance(body, dict) and body.get('task_type') in {'agent', 'performance'}:
            continue
        benchmarks, options = collect_benchmarks(body)
        for benchmark_id in benchmarks:
            info = catalog_by_id.get(benchmark_id)
            if info is None:
                errors.append(f'{case["id"]}: unknown or unverified benchmark {benchmark_id}')
                continue
            requested_subsets = (options.get(benchmark_id) or {}).get('subsets') or []
            unknown_subsets = sorted(set(requested_subsets) - set(info['subsets']))
            if unknown_subsets:
                errors.append(f'{case["id"]}: unknown subsets for {benchmark_id}: {unknown_subsets}')

    return errors, counts


def validate_demo() -> tuple[list[str], dict[str, Counter[str]]]:
    catalog = load_json(CATALOG_PATH)
    openapi = app.openapi()
    all_errors: list[str] = []
    counts_by_file: dict[str, Counter[str]] = {}
    all_ids: list[str] = []
    all_inputs: list[str] = []
    all_outputs: list[str] = []

    for data_path, expected_count in DATA_PATHS.items():
        errors, counts = validate_dataset(data_path, expected_count, catalog, openapi)
        all_errors.extend(errors)
        counts_by_file[data_path.name] = counts
        cases = load_json(data_path)
        if isinstance(cases, list):
            all_ids.extend(case.get('id') for case in cases if isinstance(case, dict))
            all_inputs.extend(case.get('input') for case in cases if isinstance(case, dict))
            all_outputs.extend(
                json.dumps(case.get('output'), ensure_ascii=False, sort_keys=True)
                for case in cases
                if isinstance(case, dict)
            )

    duplicate_ids = [case_id for case_id, count in Counter(all_ids).items() if count > 1]
    if duplicate_ids:
        all_errors.append(f'duplicate ids across datasets: {duplicate_ids}')
    duplicate_inputs = [value for value, count in Counter(all_inputs).items() if count > 1]
    if duplicate_inputs:
        all_errors.append(f'duplicate inputs across datasets: {duplicate_inputs}')
    duplicate_outputs = [value for value, count in Counter(all_outputs).items() if count > 1]
    if duplicate_outputs:
        all_errors.append(f'duplicate outputs across datasets: {duplicate_outputs}')
    return all_errors, counts_by_file


def write_report(errors: list[str], counts_by_file: dict[str, Counter[str]]) -> None:
    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    status = '通过' if not errors else '失败'
    lines = [
        '# Agent API Demo 验证报告',
        '',
        f'- 验证时间（UTC）：{datetime.now(timezone.utc).isoformat()}',
        f'- Git revision：`{git_revision()}`',
        '- 数据文件：`data/yuxin_20.json`、`data/yuxin_challenge_20.json`、`data/zhq_data.json`',
        '- 预期题目数：60（基础集 20 + 挑战集 20 + 扩展集 20）',
        f'- 自动验证结果：**{status}**',
        '',
    ]
    for filename, counts in counts_by_file.items():
        lines.extend(['', f'## 分类统计：`{filename}`', '', '| 分类 | 数量 |', '|---|---:|'])
        for category in sorted(counts):
            lines.append(f'| `{category}` | {counts[category]} |')
    lines.extend(['', '## 自动检查', ''])
    if errors:
        lines.extend(f'- [失败] {error}' for error in errors)
    else:
        lines.extend(
            [
                '- [通过] 三个 JSON 均可解析且各包含 20 条数据。',
                '- [通过] ID、自然语言输入和完整标准答案在三份数据中均不重复。',
                '- [通过] API 方法与路径存在于当前 OpenAPI。',
                '- [通过] POST 请求体通过当前 Pydantic 模型校验。',
                '- [通过] Benchmark 均为当前已验证条目。',
                '- [通过] 所有显式子集均存在于 Benchmark Catalog。',
            ]
        )
    lines.extend(
        [
            '',
            '## 范围与限制',
            '',
            '- 第一版只验证单轮 Prompt 到单个 FastAPI 调用的静态映射。',
            '- Benchmark 选择题要求测试框架同时提供 `benchmark_catalog.json`。',
            '- 本报告不代表 60 条任务均进行了真实模型推理。',
            '- 正式交付前建议抽取提交、Judge、VLM、事件和取消等代表性用例做小规模验证。',
            '',
        ]
    )
    REPORT_PATH.write_text('\n'.join(lines), encoding='utf-8', newline='\n')


def main() -> None:
    errors, counts_by_file = validate_demo()
    write_report(errors, counts_by_file)
    if errors:
        for error in errors:
            print(f'ERROR: {error}')
        raise SystemExit(1)
    print('validated 60 Agent API demo cases (20 basic + 20 challenge + 20 additional)')


if __name__ == '__main__':
    main()
