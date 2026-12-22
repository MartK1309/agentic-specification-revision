"""MINERful JAR subprocess wrapper for DECLARE constraint discovery."""

from __future__ import annotations
import functools
import glob
import logging
import os
import subprocess
import tempfile
from src.utils.json_io import read_json
from src.utils.subsumption import normalize_template

_MINERFUL_DIR = os.path.join(os.path.dirname(__file__), "..", "..", "..", "third_party", "minerful")
_JAR = os.path.join(_MINERFUL_DIR, "MINERful.jar")
_LIB_DIR = os.path.join(_MINERFUL_DIR, "lib")
_BIN_DIR = os.path.join(_MINERFUL_DIR, "bin")

@functools.lru_cache(maxsize=1)
def _java() -> str:
    """The java binary to run MINERful with.

    JAVA_HOME wins when it is set, because a machine can carry a JDK whose architecture no
    longer runs: an x86_64 JDK on Apple silicon without Rosetta fails with "Bad CPU type in
    executable", and the error names the binary rather than the missing translation layer.
    """
    home = os.environ.get("JAVA_HOME")
    if home:
        candidate = os.path.join(home, "bin", "java")
        if os.path.exists(candidate):
            return candidate
    return "java"

@functools.lru_cache(maxsize=1)
def _classpath() -> str:
    lib_jars = glob.glob(os.path.join(_LIB_DIR, "*.jar"))
    return os.pathsep.join([_JAR] + lib_jars + [_BIN_DIR])

def _parse_constraint(raw: dict) -> dict | None:
    """Convert one MINERful JSON constraint record into the output schema."""
    try:
        template = normalize_template(raw["template"])
    except ValueError:
        return None

    parameters = raw.get("parameters", [])
    activation = parameters[0][0] if parameters and parameters[0] else None
    target = parameters[1][0] if len(parameters) > 1 and parameters[1] else None

    metric_fields = {
        "tr_coverage": "tr_coverage",
        "ev_coverage": "coverage",
        "tr_confidence": "tr_confidence",
        "ev_confidence": "confidence",
        "tr_support": "tr_support",
        "ev_support": "support",
    }
    metrics = {out_key: round(raw.get(raw_key, 0.0), 6) for out_key, raw_key in metric_fields.items()}
    extra = {key: value for key, value in raw.items() if key not in metric_fields.values()}
    return {
        **extra,
        "template": template,
        "activation": activation,
        "target": target,
        **metrics,
    }

def _run_minerful(log_path: str, extra_args: list[str],
                  timeout: int = 300) -> list[dict]:
    """Run the MINERful JAR with *extra_args* and return all parsed records."""
    with tempfile.NamedTemporaryFile(suffix=".json", delete=False) as temp_file:
        output_path = temp_file.name

    try:
        command = [
            _java(), "-cp", _classpath(),
            "minerful.MinerFulMinerStarter",
            "-iLF", os.path.abspath(log_path),
            "-iLE", "xes",
            *extra_args,
            "-oJSON", output_path,
            "-vShush", "true",
        ]
        result = subprocess.run(command, capture_output=True, text=True, timeout=timeout,
                                check=False)
        if result.returncode != 0:
            hint = ""
            if "Bad CPU type" in result.stderr:
                hint = ("\nThe java binary cannot run on this machine's architecture. Point "
                        "JAVA_HOME at a JDK built for it.")
            raise RuntimeError(
                f"MINERful exited with code {result.returncode}.\n"
                f"java: {_java()}\n"
                f"stderr: {result.stderr[-2000:]}{hint}"
            )

        data = read_json(output_path)

    finally:
        if os.path.exists(output_path):
            os.unlink(output_path)

    constraints = []
    unknown: dict[str, int] = {}
    for raw in data.get("constraints", []):
        record = _parse_constraint(raw)
        if record is None:
            name = raw.get("template", "<missing>")
            unknown[name] = unknown.get(name, 0) + 1
            continue
        constraints.append(record)

    # A template MINERful emits but subsumption cannot name is dropped. Say so, because a
    # silent drop looks identical to the log simply not containing that behavior.
    if unknown:
        summary = ", ".join(f"{name} x{count}" for name, count in sorted(unknown.items()))
        logging.warning("MINERful returned templates this project cannot name, dropped: %s", summary)

    return constraints


def discover(
    log_path: str,
    coverage_threshold: float,
    hierarchy_policy: str = "measure-first",
    confidence_threshold: float = 0.0,
    prune_mode: str = "hierarchy",
) -> list[dict]:
    """Discover DECLARE constraints using the MINERful JAR.

    Parameters
    ----------
    log_path:
        Path to the XES event log.
    coverage_threshold:
        Minimum fraction of traces that must activate the constraint
        (MINERful ``tr_coverage``).  MINERful pre-filters on this value.
    hierarchy_policy:
        MINERful ``-pruneHier`` policy, one of ``"hierarchy-first"`` or ``"measure-first"``.
    confidence_threshold:
        Lowest confidence MINERful may keep. This corresponds to the near-miss band's lower confidence.
    prune_mode:
        MINERful ``-prune`` post-processing type. ``"hierarchy"`` runs the threshold filter
        and subsumption pruning only. ``"hierarchyconflictredundancy"`` adds the
        automaton-based check that drops any constraint the rest of the specification
        already entails.

    Returns
    -------
    list[dict]
        Records with keys: template, activation, target, tr_coverage,
        ev_coverage, tr_confidence, ev_confidence, tr_support, ev_support.
        Filtered to ``tr_coverage >= coverage_threshold``.
    """
    if hierarchy_policy not in ("hierarchy-first", "measure-first"):
        raise ValueError(
            f"hierarchy_policy must be 'hierarchy-first' or 'measure-first', "
            f"got {hierarchy_policy!r}"
        )

    constraints = _run_minerful(
        log_path,
        [
            "-gT", str(coverage_threshold),
            "-g", "0.0",
            "-cT", str(confidence_threshold),
            "-c", str(confidence_threshold),
            "-sT", "0.0",
            "-s", "0.0",
            "-prune", prune_mode,
            "-pruneHier", hierarchy_policy,
        ],
    )

    return [record for record in constraints if record["tr_coverage"] >= coverage_threshold]

def discover_unpruned(log_path: str) -> list[dict]:
    """Discover the full, unpruned constraints from MINERful.
    Used to source native MINERful event confidence for the atomic
    components produced by coupling decomposition (``split_coupling``).

    Returns
    -------
    list[dict]
        Records with keys: template, activation, target, tr_coverage,
        ev_coverage, tr_confidence, ev_confidence, tr_support, ev_support.
    """
    return _run_minerful(log_path, ["-gT", "0.0", "-prune", "none"])


def build_component_lookup(constraints: list[dict]) -> dict[tuple, dict]:
    """Index constraint records by (template, activation, target)."""
    return {
        # Template and activation is required (fails hard when not present), target is optional (will not be present for unary constraints)
        (record["template"], record["activation"], record.get("target")): record
        for record in constraints
    }
