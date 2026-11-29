import pytest

from reverselens_worker.benchmark_stats import (
    bootstrap_median_ci, mean_pairwise_jaccard, summarize_repetitions,
)


def payload():
    return {
        "dataset_id": "reverselens-web-smoke",
        "dataset_version": "1.0.0",
        "engine_id": "oxc",
        "input_sha256": "a" * 64,
        "configuration_sha256": "b" * 64,
        "cache_control": "not_controlled",
        "runs": [
            {"run_id": "run-1", "status": "succeeded", "duration_ms": 100, "output_bytes": 500,
             "precision": None, "recall": None, "f1": None, "observation_keys": ["route:/", "import:./api.js"]},
            {"run_id": "run-2", "status": "succeeded", "duration_ms": 120, "output_bytes": 520,
             "precision": None, "recall": None, "f1": None, "observation_keys": ["route:/", "import:./api.js"]},
            {"run_id": "run-3", "status": "succeeded", "duration_ms": 110, "output_bytes": 510,
             "precision": None, "recall": None, "f1": None, "observation_keys": ["route:/"]},
            {"run_id": "run-4", "status": "failed", "duration_ms": 900, "output_bytes": 0},
        ],
    }


def test_summary_uses_successful_repetitions_and_median():
    summary = summarize_repetitions(payload())
    assert summary["successful_repetitions"] == 3
    assert summary["duration_ms"]["median"] == 110
    assert summary["duration_ms"]["min"] == 100
    assert summary["duration_ms"]["max"] == 120
    assert summary["excluded_runs"] == [{"run_id": "run-4", "status": "failed"}]
    assert summary["precision"]["median"] is None
    assert summary["mean_pairwise_observation_jaccard"] is not None


def test_bootstrap_ci_is_deterministic():
    first = bootstrap_median_ci([100, 110, 120, 130], "same-seed")
    second = bootstrap_median_ci([100, 110, 120, 130], "same-seed")
    assert first == second
    assert first["lower_95"] <= first["upper_95"]


def test_requires_three_successful_independent_runs():
    data = payload()
    data["runs"] = data["runs"][:2]
    with pytest.raises(ValueError, match="three successful"):
        summarize_repetitions(data)


def test_rejects_duplicate_run_ids_and_invalid_metrics():
    data = payload()
    data["runs"][1]["run_id"] = "run-1"
    with pytest.raises(ValueError, match="unique"):
        summarize_repetitions(data)
    data = payload()
    data["runs"][0]["duration_ms"] = -1
    with pytest.raises(ValueError, match="duration_ms"):
        summarize_repetitions(data)


def test_jaccard_returns_none_for_empty_observation_sets():
    assert mean_pairwise_jaccard([set(), {"x"}]) is None
