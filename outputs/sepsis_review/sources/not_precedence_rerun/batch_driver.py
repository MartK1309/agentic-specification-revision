"""Rerun the Sepsis Not Precedence constraints with the current rule wording, five repetitions.
Same model and settings as final14_table17_v1_repeat2 and topup3. Run from the repository root, after writing the current
tasks with python discover.py --output-dir <folder>:
  python outputs/sepsis_review/sources/not_precedence_rerun/batch_driver.py --current-tasks <folder>/reasoning_tasks.json --stub
Needs INFERENCE_BASE_URL and INFERENCE_API_KEY in the environment for the paid run."""
import argparse
import asyncio
import hashlib
import json
import os
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT))
FOLDER = Path(__file__).resolve().parent
EARLIER = [FOLDER.parent / "final14_table17_v1_repeat2", FOLDER.parent / "final14_table17_v1_topup3"]
REPEATS = 5
METHODS = ["none", "prompt_injection"]
INPUT_PRICE = 0.30
OUTPUT_PRICE = 1.20
OUTPUT_LIMIT = 131072
SAFETY_LIMIT = 1.5
SYSTEM_SHA256 = "54ed10f26835a25e1bb92500a08321184f346e91ad4379edd100a0d8520ab301"

class SpendingGuard:
    def __init__(self, limit, state=None, save=None):
        self.limit = limit
        self.spent = (state or {}).get("spent", 0.0)
        self.pending = (state or {}).get("pending", {})
        self.attempts = (state or {}).get("attempts", 0)
        self.save = save

    def state(self):
        return {"spent": self.spent, "pending": self.pending, "attempts": self.attempts,
                "reserved": sum(self.pending.values()), "safety_limit": self.limit,
                "price_status": "Assumed script rates, not verified router billing",
                "input_price_per_million": INPUT_PRICE, "output_price_per_million": OUTPUT_PRICE}

    def persist(self):
        if self.save:
            self.save(self.state())

    def reserve(self, input_allowance, output_limit):
        cost = (input_allowance * INPUT_PRICE + output_limit * OUTPUT_PRICE) / 1000000
        if self.spent + sum(self.pending.values()) + cost > self.limit:
            raise RuntimeError("The batch safety limit would be exceeded")
        self.attempts += 1
        key = str(self.attempts)
        self.pending[key] = cost
        self.persist()
        return key

    def settle(self, key, usage):
        if not usage or "prompt_tokens" not in usage or "completion_tokens" not in usage:
            return
        self.pending.pop(key)
        self.spent += (usage["prompt_tokens"] * INPUT_PRICE + usage["completion_tokens"] * OUTPUT_PRICE) / 1000000
        self.persist()

def read(path):
    return json.loads(Path(path).read_text())

def write(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".pending")
    temporary.write_text(json.dumps(value, indent=2, ensure_ascii=False, default=str) + "\n")
    temporary.replace(path)

def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()

def without_defer(task):
    task = json.loads(json.dumps(task))
    task["prompt"]["available_actions"] = [action for action in task["prompt"]["available_actions"] if action != "defer"]
    return task

async def execute(arguments):
    from src.config import ReasoningConfig
    from src.event_log_revision.discovery.log_loader import load_log
    from src.event_log_revision.evaluation import reference_agreement
    from src.event_log_revision.reasoning import (
        domain_context,
        prompt_builder,
        trace_rendering,
    )
    from src.event_log_revision.reasoning.constraint_reasoner import ConstraintReasoner

    config = ReasoningConfig(_cli_parse_args=[], model="ocg/deepseek-v4.1-flash", reasoning_effort="high",
                             thinking=True, max_concurrency=6, grounding_methods=METHODS, max_traces=20,
                             max_events=200, show_traces=True, show_measures=False, request_timeout=450.0,
                             repeat=REPEATS, stability_checkpoints=list(range(1, REPEATS + 1)),
                             domain_context_path="docs/grounding/care_protocol_table17_v1.md",
                             log_path="data/sepsis/sepsis.xes")
    earlier_tasks = read(EARLIER[0] / "tasks.json")
    assert earlier_tasks == read(EARLIER[1] / "tasks.json")
    current = {task["unit_id"]: task for task in read(arguments.current_tasks)}
    assert set(task["unit_id"] for task in earlier_tasks) <= set(current)
    domain_context.set_path(config.domain_context_path)
    cases = trace_rendering.build_case_activities(load_log(config.log_path))
    reasoner = ConstraintReasoner(cases, config.agent_config())
    assert hashlib.sha256(reasoner.instructions.encode()).hexdigest() == SYSTEM_SHA256
    sent = {(prompt["unit_id"], prompt["method"]): prompt["user_prompt"] for prompt in read(EARLIER[0] / "prompts.json")["prompts"]}

    def prompt_for(task, method):
        return prompt_builder.build_user_prompt(task, cases, method, max_traces=20, max_events=200,
                                                switches=config.prompt_switches)

    rerun_tasks, changed = [], []
    for earlier in earlier_tasks:
        unit = earlier["unit_id"]
        assert current[unit]["evaluation"]["gold_label"] == earlier["evaluation"]["gold_label"]
        for method in METHODS:
            assert prompt_for(without_defer(earlier), method) == sent[(unit, method)], f"earlier prompt not rebuilt: {unit}"
        if any(prompt_for(current[unit], method) != sent[(unit, method)] for method in METHODS):
            rerun_tasks.append(current[unit])
            changed += [(unit, method) for method in METHODS if prompt_for(current[unit], method) != sent[(unit, method)]]
    assert all(task["prompt"]["constraint"]["template"] == "Not Precedence" for task in rerun_tasks)
    assert len(rerun_tasks) == 11 and len(changed) == 22, (len(rerun_tasks), len(changed))
    prompts = [{"unit_id": task["unit_id"], "method": method, "user_prompt": prompt_for(task, method)}
               for task in rerun_tasks for method in METHODS]
    settings = config.run_config(task_count=len(rerun_tasks))
    for key in ("generated_at", "git_commit", "base_url", "domain_context_path"):
        settings.pop(key)
    inputs = {"settings": settings, "stub": arguments.stub, "output_limit": OUTPUT_LIMIT, "system_sha256": SYSTEM_SHA256,
              "replaces": [str(path.relative_to(ROOT)) for path in EARLIER],
              "hashes": {name: digest(ROOT / name) for name in
                         ("data/sepsis/sepsis.xes", config.domain_context_path, "src/utils/verbalizer.py",
                          "src/event_log_revision/reasoning/prompt_builder.py")}}
    folder = Path(arguments.output)
    if (folder / "inputs.json").exists():
        assert read(folder / "inputs.json") == inputs, "Saved inputs differ, use a new folder"
    else:
        write(folder / "inputs.json", inputs)
        write(folder / "tasks.json", rerun_tasks)
        write(folder / "prompts.json", {"system_instructions": reasoner.instructions, "prompts": prompts})
    budget_path = folder / "spending.json"
    budget = SpendingGuard(SAFETY_LIMIT, read(budget_path) if budget_path.exists() else None,
                           lambda state: write(budget_path, state))
    client = None
    if arguments.stub:
        from pydantic_ai.models.test import TestModel
        model = TestModel(custom_output_args={"action": "keep", "rationale": "stub", "uncertain": False})
    else:
        import httpx
        from pydantic_ai.models.openai import OpenAIChatModel
        from pydantic_ai.profiles.openai import OpenAIModelProfile
        from pydantic_ai.providers.openai import OpenAIProvider
        assert config.base_url and config.api_key, "INFERENCE_BASE_URL and INFERENCE_API_KEY are needed"

        async def before_request(request):
            payload = json.loads(request.content)
            assert payload["model"] == config.model
            assert payload.get("max_completion_tokens", payload.get("max_tokens")) == OUTPUT_LIMIT
            request.extensions["spending_key"] = budget.reserve(len(request.content) + 8192, OUTPUT_LIMIT)

        async def after_response(response):
            await response.aread()
            try:
                payload = response.json()
            except ValueError:
                return
            budget.settle(response.request.extensions["spending_key"], payload.get("usage"))

        client = httpx.AsyncClient(timeout=450.0, event_hooks={"request": [before_request], "response": [after_response]})
        model = OpenAIChatModel(config.model, provider=OpenAIProvider(base_url=config.base_url,
                                api_key=config.api_key.get_secret_value(), http_client=client),
                                profile=OpenAIModelProfile(openai_supports_tool_choice_required=False))
        reasoner.agent.model_settings = {**config.model_settings(), "max_tokens": OUTPUT_LIMIT}
    expected = {(prompt["unit_id"], prompt["method"]): prompt["user_prompt"] for prompt in prompts}

    async def one(index, task, method, number):
        path = folder / "calls" / f"{index}_{number:03d}.json"
        if path.exists():
            return read(path)
        record = (await reasoner._run_one(task, method))[0]
        assert record["user_prompt"] == expected[(task["unit_id"], method)]
        record["run"] = index
        write(path, record)
        return record

    completed = []
    try:
        with reasoner.agent.override(model=model):
            for index in range(REPEATS):
                jobs = [(task, method) for task in rerun_tasks for method in METHODS]
                records = await asyncio.wait_for(asyncio.gather(
                    *(one(index, task, method, number) for number, (task, method) in enumerate(jobs))), 3600)
                write(folder / f"repeat_{index}.json", records)
                completed.append(records)
                print(f"repeat {index} saved, nulls={sum(r['action'] is None for r in records)}, "
                      f"estimated dollars={budget.spent:.4f}", flush=True)
    finally:
        if client:
            await client.aclose()
    nulls = sum(record["action"] is None for records in completed for record in records)
    result = reference_agreement.score_runs(completed, rerun_tasks, list(range(1, REPEATS + 1)))
    write(folder / "evaluation.json", {"run_config": settings, **result})
    write(folder / "summary.json", {"status": "complete" if not nulls else "complete_with_failures",
          "stub": arguments.stub, "repeats": len(completed), "records": sum(map(len, completed)),
          "failed_calls": nulls, "spending": budget.state(),
          "answer_counts": {method: dict(Counter(r["action"] for records in completed for r in records if r["method"] == method))
                            for method in METHODS}})
    print(f"Completed {folder}", flush=True)

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", default=str(FOLDER))
    parser.add_argument("--current-tasks", required=True, help="reasoning_tasks.json written by the current discover.py")
    parser.add_argument("--stub", action="store_true")
    options = parser.parse_args()
    os.chdir(ROOT)
    asyncio.run(execute(options))
