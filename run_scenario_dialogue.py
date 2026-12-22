"""The scenario dialogue, run on the processes of data/evaluation_collection. A process
analyst repairs a partial DECLARE specification by showing generated example cases to a domain
expert and revising from the judgments. See src/scenario_based/.

Usage, from the repository root:
  .venv/bin/python run_scenario_dialogue.py --command preview            list the dataset, no call
  .venv/bin/python run_scenario_dialogue.py --command run                one run per starting specification
  .venv/bin/python run_scenario_dialogue.py --command run --starting-specification-number 2   one run from 2.json
  .venv/bin/python run_scenario_dialogue.py --command run --starting-specification-number 2 --resume <folder>
Use --process municipality to select a different process. Starting specifications are the files
starting_specifications/<number>.json of each process. Settings are in src/scenario_based/config.py; the
shared inference settings are documented in .env.example."""

from __future__ import annotations
import asyncio
from dotenv import load_dotenv
from src.scenario_based.config import ScenarioDialogueConfig
from src.scenario_based.dataset import load_process, load_process_variants
from src.scenario_based.dialogue_runner import run_dialogue
from src.utils.evaluation_collection import PROCESSES
from src.utils.llm_settings import check_model_access

def preview() -> None:
    for folder in PROCESSES:
        process_variants = load_process_variants(folder)
        process = process_variants[0]
        print(f"{process.folder:<14} {len(process.activities):>2} activities {len(process.reference_specification):>3} reference"
              f"{'' if process.runnable else '  (not runnable)'}")
        print(f"{'':14} documentation {len(process.documentation):>6} chars, source {process.reference_source}")
        for process_variant in process_variants:
            print(f"{'':14} starting specification {process_variant.starting_specification_number}: "
                  f"{len(process_variant.starting_specification):>2} rules"
                  f"{f', {process_variant.starting_label}' if process_variant.starting_label else ''}")

def main() -> None:
    config = ScenarioDialogueConfig()
    if config.command == "preview":
        preview()
        return
    if config.resume and config.starting_specification_number is None:
        raise SystemExit("A resume needs --starting-specification-number, the number its parent run started from")
    number = config.starting_specification_number
    if number is None:
        process_variants = load_process_variants(config.process)
    else:
        process_variants = [load_process(config.process, starting_specification_number=number)]
    check_model_access(config)
    load_dotenv()
    for process_variant in process_variants:
        print(f"STARTING SPECIFICATION {process_variant.starting_specification_number} "
              f"{process_variant.starting_label}".rstrip(), flush=True)
        asyncio.run(run_dialogue(config, process_variant))

if __name__ == "__main__":
    main()
