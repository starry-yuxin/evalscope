"""Generate BFCL-style single-call cases for the unified Agent API."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
OUTPUT_PATH = ROOT / 'data' / 'zhq_data.json'
TEXT_MODEL = 'Qwen/Qwen3-8B'
TEXT_URL = 'http://127.0.0.1:8000/v1'
TEXT_CREDENTIAL = 'local-qwen'
VLM_MODEL = 'Qwen/Qwen3-VL-8B-Instruct'
VLM_URL = 'http://127.0.0.1:8001/v1'
VLM_CREDENTIAL = 'local-qwen-vl'

JUDGE = {
    'model_id': 'Qwen/Qwen3-32B',
    'api_url': 'http://127.0.0.1:8100/v1',
    'credential_ref': 'judge-primary',
    'eval_type': 'openai_api',
}


def _target(*, multimodal: bool = False) -> dict[str, Any]:
    return {
        'model_id': VLM_MODEL if multimodal else TEXT_MODEL,
        'api_url': VLM_URL if multimodal else TEXT_URL,
        'credential_ref': VLM_CREDENTIAL if multimodal else TEXT_CREDENTIAL,
        'eval_type': 'openai_api',
        'modality': 'multimodal' if multimodal else 'text',
    }


def _case(
    case_id: int,
    request: str,
    selections: dict[str, tuple[list[str], int]],
    *,
    category: str = 'basic_submission',
    multimodal: bool = False,
    **options: Any,
) -> dict[str, Any]:
    target = _target(multimodal=multimodal)
    kind = '多模态' if multimodal else '文本'
    profile = (
        f'通过OpenAI兼容接口{target["api_url"]}调用{kind}模型{target["model_id"]}，'
        f'凭据引用为{target["credential_ref"]}。'
    )
    if judge := options.get('judge'):
        profile += (
            f'Judge模型是{judge["model_id"]}，OpenAI兼容接口为{judge["api_url"]}，凭据引用为{judge["credential_ref"]}。'
        )
    config = {
        'target': target,
        'benchmarks': list(selections),
        'benchmark_options': {
            name: {'subsets': subsets, 'limit_per_subset': limit} for name, (subsets, limit) in selections.items()
        },
        **options,
    }
    return {
        'id': f'zhq_data_{case_id:03d}',
        'category': category,
        'requires_benchmark_catalog': category == 'benchmark_selection',
        'input': f'{request}{profile}',
        'output': {
            'FastAPI': 'POST /v1/jobs',
            'parameter': {'path': {}, 'query': {}, 'body': {'task_type': 'capability', 'config': config}},
        },
    }


def build_cases() -> list[dict[str, Any]]:
    """Build single-job requests from verified EvalScope benchmarks and their sample examples."""
    return [
        _case(
            1,
            '提交一个能力评测任务，使用GSM8K的main子集评测18条小学数学应用题。',
            {'gsm8k': (['main'], 18)},
        ),
        _case(
            2,
            '使用HellaSwag的default子集评测12条样本，测试模型从四个选项中选出合理情境续写的能力。',
            {'hellaswag': (['default'], 12)},
        ),
        _case(
            3,
            '使用IFEval的default子集评测16条样本，检查模型能否同时遵守字数、标点和标题格式等约束。',
            {'ifeval': (['default'], 16)},
        ),
        _case(
            4,
            '提交一个长文本阅读理解评测任务，使用LongBench V2的short子集评测3条样本。',
            {'longbench_v2': (['short'], 3)},
        ),
        _case(
            5,
            '使用HumanEval的openai_humaneval子集评测6条样本，测试模型根据函数签名和注释补全Python函数的能力。',
            {'humaneval': (['openai_humaneval'], 6)},
        ),
        _case(
            6,
            '提交一个多模态能力评测任务，使用DocVQA的DocVQA子集评测8条样本，'
            '检查模型能否从文档图片中读取指定年份的数据。',
            {'docvqa': (['DocVQA'], 8)},
            multimodal=True,
        ),
        _case(
            7,
            '使用MMBench的cn子集评测10条中文图文选择题。',
            {'mm_bench': (['cn'], 10)},
            multimodal=True,
        ),
        _case(
            8,
            '使用MMMU的Accounting子集评测5条样本，测试模型结合图表解答会计问题的能力。',
            {'mmmu': (['Accounting'], 5)},
            multimodal=True,
        ),
        _case(
            9,
            '提交一个多模态能力评测任务，检查模型是否会把图中不存在的物体判断为存在，'
            '使用对应评测集的popular子集评测20条样本。',
            {'pope': (['popular'], 20)},
            category='benchmark_selection',
            multimodal=True,
        ),
        _case(
            10,
            '测试模型区分视频中堆起和撒下等相反动作的能力，'
            '使用Hugging Face上对应评测集的action_antonym子集评测4条样本。',
            {'mvbench': (['action_antonym'], 4)},
            category='benchmark_selection',
            multimodal=True,
            dataset_hub='huggingface',
        ),
        _case(
            11,
            '选择同时提供中英文子集的综合图文理解评测集，只提交英文子集的12条样本。',
            {'mm_bench': (['en'], 12)},
            category='benchmark_selection',
            multimodal=True,
        ),
        _case(
            12,
            '提交一个多学科图文推理评测任务，只评测生物、化学和物理三个学科，每个学科3条样本。',
            {'mmmu': (['Biology', 'Chemistry', 'Physics'], 3)},
            category='benchmark_selection',
            multimodal=True,
        ),
        _case(
            13,
            '选择由Judge评分的多轮对话评测集，使用writing子集评测4组对话，检查模型根据追问修改文章的能力。',
            {'mt_bench': (['writing'], 4)},
            category='benchmark_selection',
            judge=JUDGE,
        ),
        _case(
            14,
            '提交一个由Judge逐项评分的多模态指令遵循评测任务，使用对应评测集的default子集评测7条样本。',
            {'mia_bench': (['default'], 7)},
            category='benchmark_selection',
            multimodal=True,
            judge=JUDGE,
        ),
        _case(
            15,
            '使用LongBench V2的short和medium子集各评测3条样本，评测批大小为1，单次生成超时设为180秒。',
            {'longbench_v2': (['short', 'medium'], 3)},
            category='advanced_configuration',
            eval_batch_size=1,
            generation={'timeout': 180},
        ),
        _case(
            16,
            '一次提交GSM8K和HellaSwag两个评测集，GSM8K的main子集评测8条，'
            'HellaSwag的default子集评测16条，温度设为0，最大生成512个token。',
            {'gsm8k': (['main'], 8), 'hellaswag': (['default'], 16)},
            category='advanced_configuration',
            generation={'temperature': 0.0, 'max_tokens': 512},
        ),
        _case(
            17,
            '使用IFEval的default子集评测20条样本，随机种子为101，评测批大小为4，遇到错误时不要忽略。',
            {'ifeval': (['default'], 20)},
            category='advanced_configuration',
            seed=101,
            eval_batch_size=4,
            ignore_errors=False,
        ),
        _case(
            18,
            '使用HumanEval的openai_humaneval子集评测10条样本，沙箱单次执行超时设为8秒，最大生成1024个token。',
            {'humaneval': (['openai_humaneval'], 10)},
            category='advanced_configuration',
            runtime={'sandbox_execution_timeout_seconds': 8},
            generation={'max_tokens': 1024},
        ),
        _case(
            19,
            '使用POPE的random、popular和adversarial子集各评测10条样本，温度设为0，评测批大小为2。',
            {'pope': (['random', 'popular', 'adversarial'], 10)},
            category='advanced_configuration',
            multimodal=True,
            generation={'temperature': 0.0},
            eval_batch_size=2,
        ),
        _case(
            20,
            '一次提交ModelScope上的DocVQA和MMBench两个评测集，'
            'DocVQA使用DocVQA子集评测6条，MMBench使用cn和en子集各评测4条。',
            {'docvqa': (['DocVQA'], 6), 'mm_bench': (['cn', 'en'], 4)},
            category='advanced_configuration',
            multimodal=True,
            dataset_hub='modelscope',
        ),
    ]


def main() -> None:
    """Write the benchmark submission demos as UTF-8 JSON."""
    cases = build_cases()
    OUTPUT_PATH.write_text(json.dumps(cases, ensure_ascii=False, indent=2) + '\n', encoding='utf-8', newline='\n')
    print(f'wrote {len(cases)} cases to {OUTPUT_PATH}')


if __name__ == '__main__':
    main()
