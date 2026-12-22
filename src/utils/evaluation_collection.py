"""Where the evaluation collection lives and which processes it holds. The near-miss review and the
scenario dialogue both read it."""

from pathlib import Path

COLLECTION = Path("data", "evaluation_collection")
PROCESSES = ("fracture", "municipality", "university", "surgery")
