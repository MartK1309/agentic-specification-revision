"""Final batch with atomic rules only, the change action and the planners topk, topq and diverse: fracture, surgery, university and
municipality, 3 start types x 5 repeats. Runs are queued process first (all repeats of one process, then the next) and
up to SLOTS runs go at a time; a new run starts as soon as one ends. A run that ends in error.json is resumed up to
twice after a pause, except when its last specification is too large for the generator. No new run starts once the
summed estimated cost of all chains in this folder reaches the cap. Run from source_code."""
import json
import os
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from src.scenario_dialogue.dataset import load_process
from src.scenario_dialogue.prompts import ALLOWED_TEMPLATES
from src.utils.declare_rules import generator_model, read_written
from src.utils.scenario_generator import FINISH_ACTION_LIMIT, finish_actions

SOURCE = Path.cwd()
BATCH = Path(os.getenv("BATCH_DIR", SOURCE / "outputs" / "scenario_dialogue" / "final_batch_2026-11-26"))
SCRIPT = os.getenv("BATCH_SCRIPT", "run_scenario_dialogue.py")
LOG = BATCH / "chains.jsonl"
LOGS = BATCH / "logs"
PYTHON = "/opt/homebrew/opt/python@3.11/bin/python3.11"
PROCESSES = os.getenv("BATCH_PROCESSES", "fracture,surgery,university,municipality").split(",")
STARTS = {1: "under-constrained", 2: "over-constrained", 3: "mixed"}
FIRST_REPEAT = int(os.getenv("BATCH_FIRST_REPEAT", "1"))
LAST_REPEAT = int(os.getenv("BATCH_LAST_REPEAT", "5"))
SLOTS = int(os.getenv("BATCH_SLOTS", "5"))
CAP_DOLLARS = 30.0
LAUNCH_PAUSE = 2
RESUME_PAUSES = [120, 240]
ENVIRONMENT = {key: value for key, value in os.environ.items()
               if key not in {"INFERENCE_BASE_URL", "NINEROUTER_KEY", "OPENAI_API_KEY"}}
ENVIRONMENT.update(JAVA_HOME="/opt/homebrew/opt/openjdk@21",
                   PYTHONPATH=f"{SOURCE}/.venv/lib/python3.11/site-packages:{SOURCE}")
LOG_LOCK = threading.Lock()
LAUNCH_LOCK = threading.Lock()

def log(record: dict) -> None:
    with LOG_LOCK:
        with LOG.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(record) + "\n")
        print(json.dumps(record), flush=True)

def chain_folders() -> list[Path]:
    folders = []
    with LOG_LOCK:
        if LOG.exists():
            for line in LOG.read_text().splitlines():
                folders += [Path(item) for item in json.loads(line).get("chain", [])]
    return folders

def spent() -> float:
    return sum(json.loads((folder / "summary.json").read_text()).get("estimated_dollars_at_peak_rates", 0)
               for folder in chain_folders() if (folder / "summary.json").exists())

def launch(process: str, start: int, repeat: int, parent: Path | None) -> tuple[subprocess.Popen, Path]:
    arguments = [PYTHON, "-B", SCRIPT, "--command", "run", "--process", process,
                 "--starting-specification", str(start), "--stricter-cases"] + (["--resume", str(parent)] if parent else [])
    with LAUNCH_LOCK:
        output = LOGS / f"{process}_start{start}_repeat{repeat}_{time.strftime('%Y%m%dT%H%M%S')}.log"
        with output.open("w", encoding="utf-8") as handle:
            process_handle = subprocess.Popen(arguments, cwd=SOURCE, env=ENVIRONMENT, stdout=handle, stderr=subprocess.STDOUT)
        time.sleep(LAUNCH_PAUSE)
    return process_handle, output

def folder_of(output: str) -> Path | None:
    folders = [Path(line.split(" ", 1)[1]) for line in output.splitlines() if line.startswith("OUTPUT ")]
    return folders[-1] if folders else None

def too_large_for_generator(folder: Path, process: str, start: int) -> bool:
    """True when the specification the failed step started from needs more finish actions than the generator allows."""
    rounds = json.loads((folder / "summary.json").read_text()).get("rounds", [])
    texts = rounds[-1]["model_after"] if rounds else json.loads((folder / "starting_model.json").read_text())
    activities = load_process(process, start=start).activities
    rules = [read_written(text, ALLOWED_TEMPLATES) for text in texts]
    return finish_actions(generator_model(rules, activities)["constraints"]) > FINISH_ACTION_LIMIT

def run_chain(process: str, start: int, repeat: int) -> None:
    label = {"process": process, "start": STARTS[start], "repeat": repeat}
    if spent() >= CAP_DOLLARS:
        log({**label, "status": "cap reached", "spent": round(spent(), 3)})
        return
    chain = []
    launched = launch(process, start, repeat, None)
    for attempt in range(len(RESUME_PAUSES) + 1):
        handle, path = launched
        handle.wait()
        folder = folder_of(path.read_text(encoding="utf-8"))
        if folder is None:
            log({**label, "status": "no output folder", "tail": path.read_text(encoding="utf-8")[-1500:]})
            return
        chain.append(str(folder))
        if not (folder / "error.json").exists():
            summary = json.loads((folder / "summary.json").read_text())
            log({**label, "chain": chain, "stop_reason": summary["stop_reason"],
                 "completed_rounds": summary["completed_rounds"]})
            return
        error = json.loads((folder / "error.json").read_text())
        if too_large_for_generator(folder, process, start):
            log({**label, "chain": chain, "stop_reason": "generator_limit", "error": error["message"][:200]})
            return
        if attempt == len(RESUME_PAUSES):
            break
        log({**label, "resume_after": error["type"], "message": error["message"][:300]})
        time.sleep(RESUME_PAUSES[attempt])
        launched = launch(process, start, repeat, folder)
    log({**label, "chain": chain, "stop_reason": "error"})

def main() -> None:
    LOGS.mkdir(parents=True, exist_ok=True)
    queue = [(process, start, repeat) for process in PROCESSES
             for repeat in range(FIRST_REPEAT, LAST_REPEAT + 1) for start in STARTS]
    with ThreadPoolExecutor(max_workers=SLOTS) as pool:
        for future in [pool.submit(run_chain, *job) for job in queue]:
            future.result()
    log({"status": "done", "spent": round(spent(), 3)})

if __name__ == "__main__":
    sys.exit(main())
