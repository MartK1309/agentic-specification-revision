import hashlib
from pathlib import Path
from src.utils.json_io import read_json, write_json

INPUT_FILES = ("reference_model.json", "documentation.txt", "labels.json", "near_misses.json", "event_log.xes")


def input_hashes(collection: Path, process: str) -> dict:
    folder = collection / process
    return {name: hashlib.sha256((folder / name).read_bytes()).hexdigest() for name in INPUT_FILES}


def run_inputs(collection: Path, process: str, settings: dict) -> dict:
    settings = dict(settings)
    if "config" in settings:
        settings["config"] = {key: value for key, value in settings["config"].items()
                              if key != "generated_at"}
    return {"process": process, "input_hashes": input_hashes(collection, process), "settings": settings}


def check_saved_inputs(folder: Path, inputs: dict) -> None:
    path = folder / "inputs.json"
    if path.exists():
        saved = read_json(path)
        saved.get("settings", {}).get("config", {}).pop("inference_provider", None)
        if saved != inputs:
            raise ValueError("Saved inputs or settings differ; use a new --label")
    elif any(folder.glob("repeat_*.json")) or (folder / "prompts.json").exists():
        raise ValueError("Saved run has no input record; use a new --label")
    else:
        write_json(inputs, path)
