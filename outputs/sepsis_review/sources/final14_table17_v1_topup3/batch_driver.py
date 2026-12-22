import argparse
import asyncio
import hashlib
import json
import os
import shutil
from collections import Counter
from pathlib import Path

INPUT_PRICE = 0.30
OUTPUT_PRICE = 1.20
OUTPUT_LIMIT = 131072
SAFETY_LIMIT = 3.0
ROOT = Path('.')
PREPARATION = Path('archived/sepsis_table17_description')


class SpendingGuard:
    def __init__(self, limit, state=None, save=None):
        self.limit = limit
        self.spent = (state or {}).get('spent', 0.0)
        self.pending = (state or {}).get('pending', {})
        self.attempts = (state or {}).get('attempts', 0)
        self.save = save

    @property
    def reserved(self):
        return sum(self.pending.values())

    def state(self):
        return {'spent': self.spent, 'pending': self.pending, 'attempts': self.attempts,
                'reserved': self.reserved, 'safety_limit': self.limit,
                'price_status': 'Assumed script rates, not verified router billing',
                'input_price_per_million': INPUT_PRICE, 'output_price_per_million': OUTPUT_PRICE}

    def persist(self):
        if self.save:
            self.save(self.state())

    def reserve(self, input_allowance, output_limit):
        cost = (input_allowance * INPUT_PRICE + output_limit * OUTPUT_PRICE) / 1000000
        if self.spent + self.reserved + cost > self.limit:
            raise RuntimeError('The batch safety limit would be exceeded')
        self.attempts += 1
        key = str(self.attempts)
        self.pending[key] = cost
        self.persist()
        return key

    def settle(self, key, usage):
        if not usage or 'prompt_tokens' not in usage or 'completion_tokens' not in usage:
            return
        cost = (usage['prompt_tokens'] * INPUT_PRICE + usage['completion_tokens'] * OUTPUT_PRICE) / 1000000
        reservation = self.pending.pop(key)
        self.spent += cost
        self.persist()
        if cost > reservation:
            raise RuntimeError('Returned usage exceeded the conservative reservation')


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def read(path):
    return json.loads(Path(path).read_text())


def write(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + '.pending')
    temporary.write_text(json.dumps(value, indent=2, ensure_ascii=False, default=str) + '\n')
    temporary.replace(path)


async def execute(arguments):
    from dotenv import load_dotenv
    load_dotenv(ROOT / '.env')
    from pydantic_ai.models.test import TestModel
    from scripts.run_collection_review import CollectionReviewConfig
    from src.log_based.discovery.log_loader import load_log
    from src.log_based.evaluation import gold_agreement
    from src.log_based.reasoning import domain_context, prompt_builder, trace_rendering
    from src.log_based.reasoning.constraint_reasoner import ConstraintReasoner

    folder = Path(arguments.output)
    config = CollectionReviewConfig(
        model='ocg/deepseek-v4.1-flash', inference_provider='9router', thinking=True,
        reasoning_effort='high', temperature=0.0, max_concurrency=6,
        prompt_revision=14, repeat=3, stability_checkpoints=[1, 2, 3],
        grounding_methods=['none', 'prompt_injection'], max_traces=20, max_events=200,
        show_traces=True, show_measures=False, show_scenarios=False, defer_guidance=False,
        domain_context_path=str(ROOT / 'docs/grounding/care_protocol_table17_v1.md'),
        log_path=str(ROOT / 'data/sepsis/sepsis.xes'), request_timeout=450.0)
    tasks = read(ROOT / 'outputs/reasoning_tasks.json')
    assert len(tasks) == 35
    assert Counter(t['evaluation']['gold_label'] for t in tasks) == {'keep': 24, 'relax': 11}
    assert tasks == read(ROOT / 'outputs/cov125_c95_hf/reasoning_tasks.json')
    assert Path(config.domain_context_path).read_bytes() == (PREPARATION / 'care_protocol_description.md').read_bytes()
    domain_context.set_path(config.domain_context_path)
    prompt_builder.SHOW_TRACES = True
    prompt_builder.SHOW_MEASURES = False
    prompt_builder.SHOW_SCENARIOS = False
    prompt_builder.DEFER_GUIDANCE = False
    cases = trace_rendering.build_case_activities(load_log(config.log_path))
    reasoner = ConstraintReasoner(cases, config.agent_config())
    system = reasoner.instructions
    assert hashlib.sha256(system.encode()).hexdigest() == '54ed10f26835a25e1bb92500a08321184f346e91ad4379edd100a0d8520ab301'
    prompts = []
    for task in tasks:
        for method in config.grounding_methods:
            text = prompt_builder.build_user_prompt(task, cases, method, max_traces=20,
                                                    max_events=200, prompt_revision=14)
            if method == 'prompt_injection':
                assert Path(config.domain_context_path).read_text().strip() in text
            assert '...' not in text
            prompts.append({'unit_id': task['unit_id'], 'method': method, 'user_prompt': text})
    trace_ids = [i for t in tasks for i in t['prompt']['violating_trace_ids']]
    assert all(i in cases for i in trace_ids)
    selected = [cases[i] for i in trace_ids]
    trace_check = {'maximum_events': max(map(len, selected)),
                   'selected_trace_occurrences': len(selected),
                   'occurrences_truncated_at_60': sum(len(a) > 60 for a in selected),
                   'occurrences_truncated_at_200': sum(len(a) > 200 for a in selected)}
    assert trace_check['occurrences_truncated_at_200'] == 0
    sources = [ROOT / 'outputs/reasoning_tasks.json', ROOT / 'outputs/gold_labels.json',
               ROOT / 'outputs/decision_units.json', Path(config.log_path), Path(config.domain_context_path)]
    sources += list((ROOT / 'src').rglob('*.py'))
    sources += [ROOT / 'scripts/run_collection_review.py', Path(__file__)]
    hashes = {str(p): digest(p) for p in sources}
    settings = config.run_config(task_count=35)
    settings.pop('generated_at')
    settings.pop('git_commit')
    inputs = {'settings': settings, 'hashes': hashes, 'stub': arguments.stub,
              'output_limit': OUTPUT_LIMIT, 'trace_check': trace_check,
              'system_sha256': hashlib.sha256(system.encode()).hexdigest()}
    original = ROOT / 'outputs/sepsis_review/final14_table17_v1_repeat2'
    previous = read(original / 'inputs.json')
    comparable = lambda value: {k: v for k, v in value.items() if k not in ('repeat', 'stability_checkpoints')}
    assert comparable(inputs['settings']) == comparable(previous['settings'])
    assert read(original / 'tasks.json') == tasks
    assert read(original / 'prompts.json') == {'system_instructions': system, 'prompts': prompts}
    for path, value in previous['hashes'].items():
        if Path(path).is_relative_to(ROOT):
            assert hashes[path] == value, f'Changed source {path}'
    for key in ('output_limit', 'trace_check', 'system_sha256'):
        assert inputs[key] == previous[key]
    inputs['topup_source'] = str(original)
    inputs['topup_source_inputs_sha256'] = digest(original / 'inputs.json')
    folder.mkdir(parents=True, exist_ok=True)
    if (folder / 'inputs.json').exists():
        assert read(folder / 'inputs.json') == inputs, 'Saved inputs differ, use a new folder'
    else:
        write(folder / 'inputs.json', inputs)
        write(folder / 'tasks.json', tasks)
        write(folder / 'prompts.json', {'system_instructions': system, 'prompts': prompts})
        for path in sources:
            if path.is_relative_to(ROOT):
                destination = folder / 'snapshot' / path.relative_to(ROOT)
                destination.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(path, destination)
        shutil.copy2(__file__, folder / 'batch_driver.py')
        for name in ['reference_rules.json', 'care_protocol_passages.json', 'care_protocol_rewrite_review.md',
                     'semantic_verification.json', 'decision_assessment.json', 'decision_review.md',
                     'rule_sentence_mapping.json', 'check_description.py']:
            destination = folder / 'construction' / name
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(PREPARATION / name, destination)
    budget_path = folder / 'spending.json'
    prior_spending = read(original / 'spending.json')
    assert not prior_spending['pending']
    budget = SpendingGuard(SAFETY_LIMIT, read(budget_path) if budget_path.exists() else (None if arguments.stub else prior_spending),
                           lambda state: write(budget_path, state))
    budget.persist()
    write(folder / 'topup_verification.json', {'prompts_equal': True, 'tasks_equal': True,
          'model_settings_equal': True, 'source_hashes_equal': True,
          'prior_estimated_dollars': prior_spending['spent'], 'total_safety_limit': SAFETY_LIMIT})
    if not arguments.stub:
        assert os.environ.get(config.resolved_api_key_env), 'Provider credential is missing'
        import httpx
        from pydantic_ai.models.openai import OpenAIChatModel
        from pydantic_ai.profiles.openai import OpenAIModelProfile
        from pydantic_ai.providers.openai import OpenAIProvider

        async def before_request(request):
            payload = json.loads(request.content)
            assert payload['model'] == config.model
            assert not payload.get('stream'), 'Streaming needs separate usage accounting'
            maximum = payload.get('max_completion_tokens', payload.get('max_tokens'))
            assert maximum == OUTPUT_LIMIT
            key = budget.reserve(len(request.content) + 8192, maximum)
            request.extensions['spending_key'] = key

        async def after_response(response):
            await response.aread()
            try:
                payload = response.json()
            except ValueError:
                return
            budget.settle(response.request.extensions['spending_key'], payload.get('usage'))

        client = httpx.AsyncClient(timeout=450.0, event_hooks={'request': [before_request],
                                                             'response': [after_response]})
        model = OpenAIChatModel(config.model, provider=OpenAIProvider(
            base_url=config.resolved_base_url, api_key=os.environ[config.resolved_api_key_env],
            http_client=client), profile=OpenAIModelProfile(openai_supports_tool_choice_required=False))
        reasoner.agent.model_settings = {**config.agent_config().llm.model_settings(), 'max_tokens': OUTPUT_LIMIT}
    else:
        model = TestModel(custom_output_args={'action': 'keep', 'rationale': 'stub', 'uncertain': False})
        client = None
    expected = {(p['unit_id'], p['method']): p['user_prompt'] for p in prompts}
    completed = []

    async def one(index, task, method, number):
        path = folder / 'calls' / f'{index}_{number:03d}.json'
        if path.exists():
            record = read(path)
        else:
            record = (await reasoner.run_jobs([(task, method)]))[0][0]
            assert record['user_prompt'] == expected[(task['unit_id'], method)]
            record['run'] = index
            write(path, record)
        return record

    try:
        with reasoner.agent.override(model=model):
            for index in range(3):
                jobs = [(task, method) for task in tasks for method in config.grounding_methods]
                records = await asyncio.wait_for(asyncio.gather(
                    *(one(index, task, method, number) for number, (task, method) in enumerate(jobs))), 3600)
                assert len(records) == 70
                write(folder / f'repeat_{index}.json', records)
                completed.append(records)
                print(f'repeat {index} saved, nulls={sum(r["action"] is None for r in records)}, '
                      f'estimated settled dollars={budget.spent:.4f}', flush=True)
    finally:
        if client:
            await client.aclose()
    result = gold_agreement.score_runs(completed, tasks, [1, 2, 3])
    nulls = sum(r['action'] is None for records in completed for r in records)
    write(folder / 'evaluation.json', {'run_config': config.run_config(task_count=35), **result})
    write(folder / 'summary.json', {'status': 'complete' if not nulls else 'complete_with_failures',
          'stub': arguments.stub, 'repeats': len(completed), 'records': sum(map(len, completed)),
          'failed_calls': nulls, 'spending': budget.state(), 'keep_everything': 24 / 35,
          'answer_counts': {method: dict(Counter(r['action'] for records in completed for r in records
                                                if r['method'] == method)) for method in config.grounding_methods}})
    gold_agreement.print_report(result)
    print(f'Completed {folder}', flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--output', required=True)
    parser.add_argument('--stub', action='store_true')
    options = parser.parse_args()
    os.chdir(ROOT)
    asyncio.run(execute(options))
