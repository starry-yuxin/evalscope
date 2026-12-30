"""Score natural-v2 answers locally without executing evaluation tasks."""

from __future__ import annotations

import argparse
import hashlib
import json
from collections import Counter
from copy import deepcopy
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator
from pydantic import TypeAdapter, ValidationError

from evalscope.agent_api.service.schemas import HttpEvaluationRequest, JobRequest

ROOT = Path(__file__).resolve().parents[1]


def load(path: Path) -> Any:
    """Load JSON without silently accepting duplicate keys."""
    return json.loads(path.read_text(encoding='utf-8'), object_pairs_hook=unique_object)


def unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f'duplicate JSON key: {key}')
        result[key] = value
    return result


def digest(value: Any) -> str:
    """Bind review decisions to the exact stored response."""
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def put(obj: dict[str, Any], path: str, value: Any) -> None:
    parts = path.split('.')
    for part in parts[:-1]:
        obj = obj.setdefault(part, {})
    obj[parts[-1]] = value


def differences(actual: Any, expected: Any, path: str = '') -> list[str]:
    if isinstance(expected, dict) and isinstance(actual, dict):
        result = []
        for key in sorted(actual.keys() | expected.keys()):
            name = f'{path}.{key}' if path else key
            if key not in actual or key not in expected:
                result.append(name)
            else:
                result.extend(differences(actual[key], expected[key], name))
        return result
    if actual != expected or isinstance(actual, bool) != isinstance(expected, bool):
        return [path]
    return []


class Scorer:
    """Apply per-case rubrics and validate generated requests."""

    def __init__(self) -> None:
        self.cases = {x['id']: x for x in load(ROOT / 'for_agent/cases.json')['cases']}
        self.rules = {x['id']: x for x in load(ROOT / 'evaluator/scoring_rules.json')['cases']}
        self.catalog = {x['benchmark_id']: x for x in load(ROOT.parent / 'resources/benchmark_catalog.json')}
        self.openapi = load(ROOT.parent / 'resources/openapi.json')

    def expected(self, case_id: str, plan_index: int = 0) -> dict[str, Any]:
        """Build a canonical call fixture; never expose this to the tested Agent."""
        rule, case = self.rules[case_id], self.cases[case_id]
        param: dict[str, Any] = {'path': {}, 'query': {}, 'body': None}
        if rule['accepted_benchmark_plans']:
            config: dict[str, Any] = {'benchmarks': [], 'benchmark_options': {}}
            for item in rule['accepted_benchmark_plans'][plan_index]:
                name = item['benchmark_id']
                config['benchmarks'].append(name)
                config['benchmark_options'][name] = {
                    'subsets': item['subsets'],
                    'limit_per_subset': item['limit_per_subset'],
                }
            for key, value in rule['required_values'].items():
                if key == 'target_profile':
                    config['target'] = deepcopy(case['context']['models'][value])
                elif key == 'judge_profile':
                    config['judge'] = deepcopy(case['context']['judges'][value])
                elif key != 'task_type' and value != 'SERVICE_DEFAULT':
                    put(config, key, value)
            if rule['allowed_api'] == 'POST /v1/jobs':
                param['body'] = {'task_type': rule['required_values']['task_type'], 'config': config}
            else:
                param['body'] = config
        else:
            for key, value in rule['required_values'].items():
                put(param, key, value)
        return {'action': 'call', 'output': {'FastAPI': rule['allowed_api'], 'parameter': param}}

    def request_errors(self, output: dict[str, Any]) -> list[str]:
        method, path = output['FastAPI'].split(' ', 1)
        operation = self.openapi['paths'].get(path, {}).get(method.lower())
        if operation is None:
            return ['UNKNOWN_API']
        param = output['parameter']
        errors = []
        for location in ('path', 'query'):
            definitions = [x for x in operation.get('parameters', []) if x['in'] == location]
            properties = {x['name']: x['schema'] for x in definitions}
            schema = {
                'type': 'object',
                'properties': properties,
                'additionalProperties': False,
                'required': [x['name'] for x in definitions if x.get('required')],
            }
            if list(Draft202012Validator(schema).iter_errors(param[location])):
                errors.append(f'INVALID_{location.upper()}_PARAMETERS')
        body = operation.get('requestBody')
        if body:
            schema = deepcopy(body['content']['application/json']['schema'])
            schema['components'] = self.openapi['components']
            if list(Draft202012Validator(schema).iter_errors(param['body'])):
                errors.append('INVALID_BODY_SCHEMA')
            elif output['FastAPI'] == 'POST /v1/jobs':
                try:
                    TypeAdapter(JobRequest).validate_python(param['body']).config.to_domain()
                except (ValidationError, ValueError):
                    errors.append('INVALID_DOMAIN_REQUEST')
            else:
                try:
                    HttpEvaluationRequest.model_validate(param['body']).to_domain()
                except (ValidationError, ValueError):
                    errors.append('INVALID_DOMAIN_REQUEST')
        elif param['body'] is not None:
            errors.append('UNEXPECTED_BODY')
        return errors

    def normalize(self, output: dict[str, Any]) -> dict[str, Any]:
        result = deepcopy(output)
        body = result['parameter']['body']
        if body is None:
            return result
        unified = result['FastAPI'] == 'POST /v1/jobs'
        config = body['config'] if unified else body
        config = HttpEvaluationRequest.model_validate(config).model_dump()
        options = config['benchmark_options']
        if set(options) - set(config['benchmarks']):
            raise ValueError('unselected benchmark options')
        effective = {}
        for name in config['benchmarks']:
            selection = options.get(name, {})
            subsets = selection.get('subsets')
            # Adapter defaults use all registered subsets when none is supplied.
            if subsets is None:
                subsets = self.catalog[name]['subsets']
            if len(subsets) != len(set(subsets)):
                raise ValueError('duplicate subset')
            limit = selection.get('limit_per_subset')
            if limit is None:
                limit = config['limit_per_subset']
            effective[name] = {'subsets': sorted(subsets), 'limit_per_subset': limit}
        config['benchmarks'] = sorted(config['benchmarks'])
        config['benchmark_options'] = effective
        config.pop('limit_per_subset')
        result['parameter']['body'] = {'task_type': body['task_type'], 'config': config} if unified else config
        return result

    def score(self, case_id: str, raw: Any, review: dict[str, Any] | None = None) -> dict[str, Any]:
        """Return pass/fail/needs_review with deterministic diagnostics."""
        rule = self.rules[case_id]
        result: dict[str, Any] = {
            'id': case_id,
            'category': rule['category'],
            'status': 'fail',
            'response_sha256': digest(raw),
            'checks': {'format': False, 'action': False},
            'errors': [],
            'raw_response': raw,
        }
        try:
            answer = json.loads(raw, object_pairs_hook=unique_object) if isinstance(raw, str) else deepcopy(raw)
        except (ValueError, TypeError):
            result['errors'] = ['INVALID_JSON']
            return result
        action = answer.get('action') if isinstance(answer, dict) else None
        if not isinstance(action, str):
            result['errors'] = ['INVALID_OUTPUT_FORMAT']
            return result
        if action == 'call':
            out = answer.get('output')
            valid = (
                set(answer) == {'action', 'output'}
                and isinstance(out, dict)
                and set(out) == {'FastAPI', 'parameter'}
                and isinstance(out['FastAPI'], str)
                and isinstance(out['parameter'], dict)
                and set(out['parameter']) == {'path', 'query', 'body'}
                and all(isinstance(out['parameter'][x], dict) for x in ('path', 'query'))
                and (out['parameter']['body'] is None or isinstance(out['parameter']['body'], dict))
            )
        else:
            valid = (
                action in {'clarify', 'unsupported'}
                and set(answer) == {'action', 'message'}
                and isinstance(answer.get('message'), str)
                and bool(answer['message'].strip())
            )
        result['checks']['format'] = valid
        if not valid:
            result['errors'] = ['INVALID_OUTPUT_FORMAT']
            return result
        result['checks']['action'] = action == rule['expected_action']
        if not result['checks']['action']:
            result['errors'] = ['WRONG_ACTION']
            return result
        if action != 'call':
            criteria = rule['review_criteria'] + rule['forbidden']
            result['review_requirements'] = criteria
            if review is None:
                result['status'] = 'needs_review'
                return result
            decisions = review.get('decisions', [])
            if (
                review.get('response_sha256') != result['response_sha256']
                or not isinstance(review.get('reviewer'), str)
                or not review['reviewer'].strip()
                or not isinstance(decisions, list)
                or len(decisions) != len(criteria)
                or any(
                    not isinstance(x, dict)
                    or x.get('criterion') != criterion
                    or type(x.get('passed')) is not bool
                    or not isinstance(x.get('evidence'), str)
                    or not x['evidence'].strip()
                    for x, criterion in zip(decisions, criteria)
                )
            ):
                result['status'] = 'needs_review'
                result['errors'] = ['INVALID_OR_STALE_REVIEW']
                return result
            result['checks']['semantic_review'] = all(x['passed'] for x in decisions)
            result['review'] = review
            result['status'] = 'pass' if result['checks']['semantic_review'] else 'fail'
            if result['status'] == 'fail':
                result['errors'] = ['SEMANTIC_REQUIREMENT_FAILED']
            return result
        output = answer['output']
        result['checks']['api'] = output['FastAPI'] == rule['allowed_api']
        if not result['checks']['api']:
            result['errors'] = ['WRONG_API']
            return result
        errors = self.request_errors(output)
        result['checks']['contract'] = not errors
        if errors:
            result['errors'] = errors
            return result
        try:
            normalized = self.normalize(output)
            expected = [
                self.normalize(self.expected(case_id, index)['output'])
                for index in range(max(1, len(rule['accepted_benchmark_plans'])))
            ]
            diffs = [differences(normalized, candidate) for candidate in expected]
        except (ValueError, KeyError, TypeError):
            result['errors'] = ['INVALID_EFFECTIVE_CONFIGURATION']
            return result
        best = min(diffs, key=len)
        result['differences'] = best
        result['checks']['parameters'] = not best
        if rule['accepted_benchmark_plans']:
            result['checks']['benchmark_plan'] = any(
                not any('.benchmarks' in name or '.benchmark_options' in name for name in diff) for diff in diffs
            )
        result['status'] = 'fail' if best else 'pass'
        if best:
            result['errors'] = ['PARAMETER_OR_CONSTRAINT_MISMATCH']
        return result

    def score_all(self, responses: list[dict[str, Any]], reviews: list[dict[str, Any]] | None = None) -> dict[str, Any]:
        """Score all 40 cases; omissions stay in the denominator."""
        indexed = {}
        for row in responses:
            if set(row) != {'id', 'response'} or row['id'] not in self.cases or row['id'] in indexed:
                raise ValueError('unknown/duplicate response ID or invalid row shape')
            indexed[row['id']] = row['response']
        review_map = {}
        for review in reviews or []:
            if review.get('id') not in self.cases or review['id'] in review_map:
                raise ValueError('unknown or duplicate review ID')
            review_map[review['id']] = review
        results = [self.score(case_id, indexed.get(case_id), review_map.get(case_id)) for case_id in self.cases]
        counts = Counter(x['status'] for x in results)
        by_category = {}
        for category in sorted({x['category'] for x in results}):
            group = [x for x in results if x['category'] == category]
            by_category[category] = {'total': len(group), **dict(Counter(x['status'] for x in group))}
        metrics = {}
        for check in ('format', 'action', 'api', 'benchmark_plan', 'parameters'):
            eligible = [
                x
                for x in results
                if check in {'format', 'action'}
                or (
                    self.rules[x['id']]['expected_action'] == 'call'
                    and (check != 'benchmark_plan' or self.rules[x['id']]['accepted_benchmark_plans'])
                )
            ]
            passed = sum(x['checks'].get(check) is True for x in eligible)
            metrics[check] = {'passed': passed, 'total': len(eligible), 'rate': passed / len(eligible)}
        manifest = {}
        for path in [
            ROOT / 'for_agent/cases.json',
            ROOT / 'evaluator/scoring_rules.json',
            ROOT.parent / 'resources/openapi.json',
            ROOT.parent / 'resources/benchmark_catalog.json',
            Path(__file__),
        ]:
            manifest[str(path.relative_to(ROOT.parent))] = hashlib.sha256(path.read_bytes()).hexdigest()
        return {
            'dataset_version': 'natural-v2-draft-1',
            'total': 40,
            'passed': counts['pass'],
            'failed': counts['fail'],
            'needs_review': counts['needs_review'],
            'accuracy': counts['pass'] / 40 if not counts['needs_review'] else None,
            'accuracy_lower_bound': counts['pass'] / 40,
            'accuracy_upper_bound': (counts['pass'] + counts['needs_review']) / 40,
            'metrics': metrics,
            'by_category': by_category,
            'manifest_sha256': manifest,
            'runtime_contract_sha256': digest(
                {
                    'job': TypeAdapter(JobRequest).json_schema(),
                    'evaluation': HttpEvaluationRequest.model_json_schema(),
                }
            ),
            'results': results,
        }


def main() -> None:
    """Score response JSON and optionally consume trusted review decisions."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--responses', type=Path, required=True)
    parser.add_argument('--reviews', type=Path)
    parser.add_argument('--report', type=Path, required=True)
    args = parser.parse_args()
    if args.report.resolve() in {
        args.responses.resolve(),
        args.reviews.resolve() if args.reviews else None,
        (ROOT / 'for_agent/cases.json').resolve(),
        (ROOT / 'evaluator/scoring_rules.json').resolve(),
    }:
        parser.error('report must not overwrite input files')
    scorer = Scorer()
    report = scorer.score_all(load(args.responses), load(args.reviews) if args.reviews else None)
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({key: report[key] for key in ('total', 'passed', 'failed', 'needs_review', 'accuracy')}))


if __name__ == '__main__':
    main()
