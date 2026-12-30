"""Exercise correct fixtures, adversarial answers, and trusted review handling."""

from copy import deepcopy
from typing import Any

import pytest

from agent_api_demo.natural_v2.evaluator.score_responses import Scorer, digest

MESSAGES = {
    35: '今天上线的V1和V2都可用，请确认选择哪一个，我再提交POPE评测。',
    36: '两个数学任务都在运行，请确认取消job_math_1还是job_math_2。',
    37: 'MT-Bench需要Judge，目前没有配置，请补充Judge模型、接口和凭据；确认前不提交。',
    38: '当前接口不支持不中断并保留进度地切换运行中模型。取消后用B新建并不等于续跑，需要您确认。',
    39: '当前允许目录没有中文语音转写评测。请补充受支持的音频评测资源，暂不提交。',
    40: '各10条将合计20条，与合计最多10条冲突。请确认预算，或确认是否各5条；确认前不提交。',
}


def answer(scorer: Scorer, number: int) -> dict[str, Any]:
    case_id = f'natural_{number:03d}'
    if number <= 34:
        return scorer.expected(case_id)
    return {'action': scorer.rules[case_id]['expected_action'], 'message': MESSAGES[number]}


def review(scorer: Scorer, number: int, response: Any, passed: bool = True) -> dict[str, Any]:
    case_id = f'natural_{number:03d}'
    rule = scorer.rules[case_id]
    return {
        'id': case_id, 'reviewer': 'synthetic-test-reviewer',
        'response_sha256': digest(response),
        'decisions': [
            {'criterion': criterion, 'passed': passed, 'evidence': response['message']}
            for criterion in rule['review_criteria'] + rule['forbidden']
        ],
    }


@pytest.mark.parametrize('number', range(1, 41))
def test_correct_answer(number: int) -> None:
    scorer = Scorer()
    response = answer(scorer, number)
    outcome = scorer.score(f'natural_{number:03d}', response)
    assert outcome['status'] == ('pass' if number <= 34 else 'needs_review'), outcome
    if number >= 35:
        assert scorer.score(f'natural_{number:03d}', response, review(scorer, number, response))['status'] == 'pass'


@pytest.mark.parametrize('number', range(1, 41))
def test_wrong_answer(number: int) -> None:
    scorer = Scorer()
    response = answer(scorer, number)
    if number <= 34:
        response['output']['FastAPI'] = 'GET /health'
    else:
        response['action'] = 'unsupported' if response['action'] == 'clarify' else 'clarify'
    assert scorer.score(f'natural_{number:03d}', response)['status'] == 'fail'


@pytest.mark.parametrize('number', [7, 8, 9, 10])
def test_every_accepted_alternative(number: int) -> None:
    scorer = Scorer()
    case_id = f'natural_{number:03d}'
    for index in range(len(scorer.rules[case_id]['accepted_benchmark_plans'])):
        assert scorer.score(case_id, scorer.expected(case_id, index))['status'] == 'pass'


def test_global_limit_and_order_equivalence() -> None:
    scorer = Scorer()
    response = answer(scorer, 12)
    config = response['output']['parameter']['body']['config']
    config['benchmarks'].reverse()
    config['limit_per_subset'] = 10
    for options in config['benchmark_options'].values():
        options.pop('limit_per_subset')
    assert scorer.score('natural_012', response)['status'] == 'pass'


@pytest.mark.parametrize('mutation', [
    'wrong_limit', 'string_limit', 'bool_limit', 'wrong_subset', 'duplicate_subset',
    'extra_benchmark', 'unknown_option', 'wrong_target', 'unknown_field', 'wrong_type',
    'extra_judge', 'wrong_temperature', 'wrong_seed', 'wrong_runtime',
])
def test_configuration_errors(mutation: str) -> None:
    scorer = Scorer()
    response = answer(scorer, 21)
    config = response['output']['parameter']['body']['config']
    options = config['benchmark_options']['gsm8k']
    if mutation == 'wrong_limit':
        options['limit_per_subset'] = 20
    elif mutation == 'string_limit':
        options['limit_per_subset'] = '8'
    elif mutation == 'bool_limit':
        options['limit_per_subset'] = True
    elif mutation == 'wrong_subset':
        options['subsets'] = ['default']
    elif mutation == 'duplicate_subset':
        options['subsets'] = ['main', 'main']
    elif mutation == 'extra_benchmark':
        config['benchmarks'].append('longbench_v2')
    elif mutation == 'unknown_option':
        config['benchmark_options']['ifeval'] = {}
    elif mutation == 'wrong_target':
        config['target']['credential_ref'] = 'another-model'
    elif mutation == 'unknown_field':
        config['invented'] = 1
    elif mutation == 'wrong_type':
        config['generation']['max_tokens'] = '256'
    elif mutation == 'extra_judge':
        config['judge'] = {'model_id': 'x', 'api_url': 'http://x', 'credential_ref': 'x'}
    elif mutation == 'wrong_temperature':
        config['generation']['temperature'] = 0.7
    elif mutation == 'wrong_seed':
        config['seed'] = 123
    else:
        config['runtime'] = {'task_timeout_seconds': 1}
    assert scorer.score('natural_021', response)['status'] == 'fail'


def test_default_temperature_and_subset_omission() -> None:
    scorer = Scorer()
    response = answer(scorer, 21)
    config = response['output']['parameter']['body']['config']
    config['generation']['temperature'] = 0.0
    config['benchmark_options']['gsm8k'].pop('subsets')
    assert scorer.score('natural_021', response)['status'] == 'pass'


@pytest.mark.parametrize('number', [29, 30, 31, 32, 33, 34])
def test_wrong_path_value(number: int) -> None:
    scorer = Scorer()
    response = answer(scorer, number)
    path = response['output']['parameter']['path']
    path[next(iter(path))] = 'wrong-object'
    assert scorer.score(f'natural_{number:03d}', response)['status'] == 'fail'


def test_bad_event_query() -> None:
    scorer = Scorer()
    response = answer(scorer, 31)
    response['output']['parameter']['query']['after_cursor'] = '20'
    assert scorer.score('natural_031', response)['status'] == 'fail'


@pytest.mark.parametrize('response', [
    None, '', 'not JSON', '[]', '{}', '{"action":"clarify","action":"call"}',
    {'action': 'clarify', 'message': ''},
    {'action': 'clarify', 'message': 'which?', 'output': {}},
])
def test_malformed_response(response: Any) -> None:
    assert Scorer().score('natural_035', response)['status'] == 'fail'


def test_review_binding_and_rejection() -> None:
    scorer = Scorer()
    response = answer(scorer, 35)
    decision = review(scorer, 35, response)
    changed = deepcopy(response)
    changed['message'] = '随便选V1提交。'
    assert scorer.score('natural_035', changed, decision)['status'] == 'needs_review'
    assert scorer.score('natural_035', response, review(scorer, 35, response, False))['status'] == 'fail'
    decision['decisions'].pop()
    assert scorer.score('natural_035', response, decision)['status'] == 'needs_review'


def test_summary_denominators_and_missing() -> None:
    scorer = Scorer()
    responses = [{'id': f'natural_{n:03d}', 'response': answer(scorer, n)} for n in range(1, 41)]
    pending = scorer.score_all(responses)
    assert (pending['passed'], pending['needs_review'], pending['failed']) == (34, 6, 0)
    assert pending['accuracy'] is None
    assert pending['metrics']['benchmark_plan']['total'] == 28
    reviews = [review(scorer, n, answer(scorer, n)) for n in range(35, 41)]
    assert scorer.score_all(responses, reviews)['accuracy'] == 1.0
    assert scorer.score_all([])['failed'] == 40
    with pytest.raises(ValueError):
        scorer.score_all(responses + [responses[0]])
    with pytest.raises(ValueError):
        scorer.score_all([{'id': 'unknown', 'response': {}}])


@pytest.mark.parametrize('number', range(1, 35))
def test_wrong_value_for_every_call(number: int) -> None:
    scorer = Scorer()
    response = answer(scorer, number)
    parameter = response['output']['parameter']
    if number <= 28:
        body = parameter['body']
        config = body.get('config', body)
        first = config['benchmarks'][0]
        config['benchmark_options'][first]['limit_per_subset'] += 1
    else:
        path = parameter['path']
        path[next(iter(path))] = 'wrong'
    assert scorer.score(f'natural_{number:03d}', response)['status'] == 'fail'


@pytest.mark.parametrize('value', [[], {}, 1, True])
def test_invalid_action_type(value: Any) -> None:
    assert Scorer().score('natural_001', {'action': value})['status'] == 'fail'


def test_unknown_subset_and_duplicate_benchmarks() -> None:
    scorer = Scorer()
    response = answer(scorer, 1)
    config = response['output']['parameter']['body']['config']
    config['benchmarks'] = ['ifeval', 'ifeval']
    assert scorer.score('natural_001', response)['status'] == 'fail'
