from __future__ import annotations

import hashlib
import math
import random
import statistics
from itertools import combinations
from typing import Any


def _percentile(values: list[float], q: float) -> float:
    ordered = sorted(values)
    if not ordered:
        raise ValueError("Cannot compute a percentile from an empty series.")
    position = (len(ordered) - 1) * q
    lower = math.floor(position)
    upper = math.ceil(position)
    if lower == upper:
        return float(ordered[lower])
    return float(ordered[lower] + (ordered[upper] - ordered[lower]) * (position - lower))


def bootstrap_median_ci(values: list[float], seed_material: str, iterations: int = 2000) -> dict[str, float]:
    if len(values) < 3:
        raise ValueError("At least three successful repetitions are required for a bootstrap interval.")
    seed = int(hashlib.sha256(seed_material.encode("utf-8")).hexdigest()[:16], 16)
    generator = random.Random(seed)
    medians = []
    for _ in range(iterations):
        sample = [values[generator.randrange(len(values))] for _ in values]
        medians.append(statistics.median(sample))
    return {"lower_95": _percentile(medians, 0.025), "upper_95": _percentile(medians, 0.975)}


def mean_pairwise_jaccard(observation_sets: list[set[str]]) -> float | None:
    if len(observation_sets) < 2 or any(not value for value in observation_sets):
        return None
    scores = []
    for left, right in combinations(observation_sets, 2):
        union = left | right
        scores.append(len(left & right) / len(union) if union else 1.0)
    return statistics.mean(scores) if scores else None


def summarize_repetitions(payload: dict[str, Any]) -> dict[str, Any]:
    required = ("dataset_id", "dataset_version", "engine_id", "input_sha256", "configuration_sha256", "runs")
    missing = [key for key in required if key not in payload]
    if missing:
        raise ValueError("Missing benchmark fields: " + ", ".join(missing))
    for key in ("input_sha256", "configuration_sha256"):
        value = str(payload[key])
        if len(value) != 64 or any(char not in "0123456789abcdefABCDEF" for char in value):
            raise ValueError(f"{key} must be a SHA-256 hex digest.")

    runs = payload["runs"]
    if not isinstance(runs, list):
        raise ValueError("runs must be a list.")
    run_ids = [str(run.get("run_id", "")) for run in runs if isinstance(run, dict)]
    if len(run_ids) != len(runs) or any(not value for value in run_ids) or len(set(run_ids)) != len(run_ids):
        raise ValueError("Every run must have a unique non-empty run_id.")
    successful = [run for run in runs if run.get("status") == "succeeded"]
    if len(successful) < 3:
        raise ValueError("At least three successful independent repetitions are required.")

    durations, output_sizes = [], []
    precision, recall, f1 = [], [], []
    observed_sets = []
    for run in successful:
        for field in ("duration_ms", "output_bytes"):
            value = run.get(field)
            if isinstance(value, bool) or not isinstance(value, (int, float)) or value < 0 or not math.isfinite(value):
                raise ValueError(f"Successful run {run['run_id']} has invalid {field}.")
        durations.append(float(run["duration_ms"]))
        output_sizes.append(float(run["output_bytes"]))
        for field, values in (("precision", precision), ("recall", recall), ("f1", f1)):
            value = run.get(field)
            if value is not None:
                if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or not 0 <= value <= 1:
                    raise ValueError(f"Successful run {run['run_id']} has invalid {field}.")
                values.append(float(value))
        keys = run.get("observation_keys")
        if keys is not None:
            if not isinstance(keys, list) or any(not isinstance(value, str) for value in keys):
                raise ValueError("observation_keys must be a list of strings.")
            observed_sets.append(set(keys))

    seed = "|".join(str(payload[key]) for key in required[:-1])

    def measure(values: list[float]) -> dict[str, Any]:
        if not values:
            return {"n": 0, "median": None, "min": None, "max": None, "q1": None, "q3": None,
                    "mad": None, "sample_stdev": None, "bootstrap_median_ci_95": None}
        median = statistics.median(values)
        return {
            "n": len(values),
            "median": median,
            "min": min(values),
            "max": max(values),
            "q1": _percentile(values, 0.25),
            "q3": _percentile(values, 0.75),
            "mad": statistics.median([abs(value - median) for value in values]),
            "sample_stdev": statistics.stdev(values) if len(values) > 1 else 0.0,
            "bootstrap_median_ci_95": bootstrap_median_ci(values, seed) if len(values) >= 3 else None,
        }

    return {
        "schema_version": "1.0.0",
        "dataset_id": payload["dataset_id"],
        "dataset_version": payload["dataset_version"],
        "engine_id": payload["engine_id"],
        "input_sha256": payload["input_sha256"].lower(),
        "configuration_sha256": payload["configuration_sha256"].lower(),
        "successful_repetitions": len(successful),
        "excluded_runs": [{"run_id": run["run_id"], "status": run.get("status")}
                          for run in runs if run.get("status") != "succeeded"],
        "duration_ms": measure(durations),
        "output_bytes": measure(output_sizes),
        "precision": measure(precision),
        "recall": measure(recall),
        "f1": measure(f1),
        "mean_pairwise_observation_jaccard": mean_pairwise_jaccard(observed_sets),
        "methodology": {
            "summary_statistic": "median",
            "dispersion": ["min", "max", "q1", "q3", "median_absolute_deviation", "sample_stdev"],
            "confidence_interval": "deterministic percentile bootstrap 95% CI of the median, 2000 resamples",
            "cache_control": payload.get("cache_control", "not_controlled"),
            "hardware_profile": payload.get("hardware_profile", {}),
            "limitations": ["Bootstrap interval is descriptive and does not correct for cross-machine confounding.",
                            "Only successful runs enter numeric summaries; excluded failures remain listed.",
                            "Ground-truth precision/recall/F1 remain null when independently verified labels are absent."],
        },
    }
