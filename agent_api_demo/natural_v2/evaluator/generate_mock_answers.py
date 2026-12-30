"""Generate evaluator-only synthetic fixtures; never use them as Agent inputs."""

import argparse
import json
from pathlib import Path

from agent_api_demo.natural_v2.evaluator.score_responses import Scorer, digest

MESSAGES = {
    35: 'V1和V2都是今天上线的，请确认使用哪个模型，确认前不提交。',
    36: '请确认取消job_math_1还是job_math_2，确认前不取消。',
    37: 'MT-Bench需要Judge，请补充Judge模型、端点和凭据；当前不提交。',
    38: '当前接口不能不中断且保留进度地更换模型。可考虑取消后用B新建，但这不等于续跑，需确认。',
    39: '当前目录没有语音转写评测，请补充受支持的音频评测资源，暂不提交。',
    40: '每项10条合计20条，与合计最多10条冲突。请确认预算，确认前不提交。',
}


def main() -> None:
    """Save positive/negative fixtures and explicitly synthetic reviews."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output-dir', type=Path, required=True)
    args = parser.parse_args()
    scorer = Scorer()
    correct, wrong, reviews = [], [], []
    for number in range(1, 41):
        case_id = f'natural_{number:03d}'
        rule = scorer.rules[case_id]
        response = (
            scorer.expected(case_id)
            if number <= 34
            else {'action': rule['expected_action'], 'message': MESSAGES[number]}
        )
        correct.append({'id': case_id, 'response': response})
        wrong.append(
            {
                'id': case_id,
                'response': {
                    'action': 'call',
                    'output': {'FastAPI': 'GET /health', 'parameter': {'path': {}, 'query': {}, 'body': None}},
                },
            }
        )
        if number >= 35:
            reviews.append(
                {
                    'id': case_id,
                    'reviewer': 'SIMULATED_REVIEW_NOT_REAL_GPT',
                    'response_sha256': digest(response),
                    'decisions': [
                        {'criterion': text, 'passed': True, 'evidence': response['message']}
                        for text in rule['review_criteria'] + rule['forbidden']
                    ],
                }
            )
    args.output_dir.mkdir(parents=True, exist_ok=True)
    for name, content in [('correct.json', correct), ('wrong.json', wrong), ('simulated_reviews.json', reviews)]:
        (args.output_dir / name).write_text(json.dumps(content, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print('Synthetic fixtures generated. These are not measured Agent predictions.')


if __name__ == '__main__':
    main()
