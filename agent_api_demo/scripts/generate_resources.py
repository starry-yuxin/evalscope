"""Generate reproducible OpenAPI and verified Benchmark snapshots."""

from __future__ import annotations

import json
from pathlib import Path

from evalscope.agent_api.catalog import list_benchmarks
from evalscope.agent_api.service.app import app

ROOT = Path(__file__).resolve().parents[1]
RESOURCE_DIR = ROOT / 'resources'

DESCRIPTIONS = {
    'docvqa': '评测视觉语言模型读取文档图片并回答问题的能力。',
    'gsm8k': '评测模型解决小学数学文字应用题的能力。',
    'hellaswag': '评测模型进行常识推理并补全合理情境的能力。',
    'humaneval': '评测模型根据函数说明生成可执行 Python 代码的能力。',
    'ifeval': '评测模型遵循格式、关键词和输出约束等可验证指令的能力。',
    'longbench_v2': '评测模型处理不同长度长文本任务的能力。',
    'mia_bench': '使用 Judge 评测多模态模型的指令遵循与回答质量。',
    'mm_bench': '评测视觉语言模型的中文和英文多模态理解能力。',
    'mmmu': '评测视觉语言模型在多学科问题上的理解与推理能力。',
    'mt_bench': '使用 Judge 评测模型的多轮对话综合能力。',
    'mvbench': '评测视觉语言模型对视频动作和时序信息的理解能力。',
    'pope': '评测视觉语言模型是否会声称图像中存在实际不存在的物体。',
}


def write_json(path: Path, value: object) -> None:
    path.write_text(
        json.dumps(value, ensure_ascii=False, indent=2) + '\n',
        encoding='utf-8',
    )


def main() -> None:
    RESOURCE_DIR.mkdir(parents=True, exist_ok=True)
    write_json(RESOURCE_DIR / 'openapi.json', app.openapi())

    catalog = []
    for item in list_benchmarks(verified_only=True):
        payload = item.model_dump(mode='json')
        payload['description'] = DESCRIPTIONS.get(item.benchmark_id, '')
        catalog.append(payload)
    write_json(RESOURCE_DIR / 'benchmark_catalog.json', catalog)
    print(f'generated OpenAPI and {len(catalog)} verified benchmarks')


if __name__ == '__main__':
    main()
