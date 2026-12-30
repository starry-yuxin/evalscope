"""Check the natural-language dataset and hidden rubric without model calls."""

import json
from collections import Counter
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent


def read(path: Path) -> Any:
    return json.loads(path.read_text(encoding='utf-8'))


def main() -> None:
    public = read(ROOT / 'for_agent/cases.json')
    private = read(ROOT / 'evaluator/scoring_rules.json')
    catalog = {item['benchmark_id']: item for item in read(ROOT.parent / 'resources/benchmark_catalog.json')}
    openapi = read(ROOT.parent / 'resources/openapi.json')
    cases, rules = public['cases'], private['cases']
    errors = []
    expected_ids = [f'natural_{i:03d}' for i in range(1, 41)]
    if [case.get('id') for case in cases] != expected_ids:
        errors.append('Agent cases must contain natural_001 through natural_040 exactly once')
    if [rule.get('id') for rule in rules] != expected_ids:
        errors.append('Hidden rules must match all 40 Agent case IDs in order')
    if public['dataset_version'] != private['dataset_version']:
        errors.append('Dataset versions differ')
    by_id = {case['id']: case for case in cases}
    for case in cases:
        if set(case) != {'id', 'context', 'input'}:
            errors.append(f'{case["id"]}: unexpected public fields / possible answer leakage')
        if not isinstance(case['context'], dict) or not isinstance(case['input'], str) or not case['input'].strip():
            errors.append(f'{case["id"]}: invalid public context/input')
    for rule in rules:
        case_id = rule['id']
        context = by_id.get(case_id, {}).get('context', {})
        action = rule['expected_action']
        if action not in {'call', 'clarify', 'unsupported'}:
            errors.append(f'{case_id}: invalid action')
        if action == 'call':
            api = rule['allowed_api']
            method, path = api.split(' ', 1)
            if method.lower() not in openapi['paths'].get(path, {}):
                errors.append(f'{case_id}: unknown API {api}')
        elif rule['allowed_api'] is not None or not rule['review_criteria']:
            errors.append(f'{case_id}: non-call action needs review criteria and no API')
        for plan in rule['accepted_benchmark_plans']:
            ids = [item['benchmark_id'] for item in plan]
            if len(set(ids)) != len(ids):
                errors.append(f'{case_id}: duplicate Benchmark')
            for item in plan:
                benchmark = catalog.get(item['benchmark_id'])
                if not benchmark or not benchmark.get('verified'):
                    errors.append(f'{case_id}: unknown/unverified Benchmark')
                    continue
                subsets = item['subsets']
                if not subsets or len(set(subsets)) != len(subsets) or not set(subsets) <= set(benchmark['subsets']):
                    errors.append(f'{case_id}: invalid subset plan')
                if type(item['limit_per_subset']) is not int or item['limit_per_subset'] <= 0:
                    errors.append(f'{case_id}: invalid sample limit')
        for field, group in [('target_profile', 'models'), ('judge_profile', 'judges')]:
            ref = rule['required_values'].get(field)
            if ref and ref not in context.get(group, {}):
                errors.append(f'{case_id}: unresolved {field} {ref}')
        if action == 'call' and rule['accepted_benchmark_plans']:
            for plan in rule['accepted_benchmark_plans']:
                needs_judge = any(catalog[item['benchmark_id']]['requires_judge'] for item in plan)
                if needs_judge and 'judge_profile' not in rule['required_values']:
                    errors.append(f'{case_id}: missing required Judge rubric')
    counts = Counter(rule['category'] for rule in rules)
    actions = Counter(rule['expected_action'] for rule in rules)
    if sorted(counts.values()) != [6, 6, 8, 10, 10] or actions != {
        'call': 34,
        'clarify': 4,
        'unsupported': 2,
    }:
        errors.append(f'Unexpected coverage: {dict(counts)}, {dict(actions)}')
    if errors:
        raise SystemExit('\n'.join(errors))
    print('PASS: 40 paired cases; 34 call, 4 clarify, 2 unsupported; API/catalog references valid')
    print('This validates dataset integrity, not Agent accuracy or task execution.')


if __name__ == '__main__':
    main()
