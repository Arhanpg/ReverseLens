import json
import re
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
REGISTRY = ROOT / "benchmarks" / "catalog" / "upstream-corpus-sources.json"


def test_upstream_corpus_catalog_uses_exact_pins_and_explicit_license_states():
    catalog = json.loads(REGISTRY.read_text(encoding="utf-8"))
    assert catalog["schema_version"] == "1.0.0"
    assert catalog["policy"]["unknown_license_means_no_redistribution"] is True
    sources = catalog["sources"]
    source_ids = [source["source_id"] for source in sources]
    assert len(source_ids) == len(set(source_ids))

    for source in sources:
        assert re.fullmatch(r"[0-9a-f]{40}", source["pinned_commit"])
        assert source["repository"].startswith("https://github.com/")
        assert source["license_metadata_url"].startswith("https://api.github.com/repos/")
        assert source["source_artifact_included"] is False
        assert source["artifact_sha256"] is None
        assert source["ground_truth_status"] != "verified"

    realworld = next(source for source in sources if source["source_id"] == "realworld")
    assert realworld["declared_repository_license"] == "NOASSERTION"
    assert realworld["redistribution_status"] == "blocked_pending_explicit_license_confirmation"

    crackmes = next(source for source in sources if source["source_id"] == "owasp-mas-crackmes")
    assert crackmes["redistribution_status"] == "blocked_pending_distribution_and_notice_review"

    juice_shop = next(source for source in sources if source["source_id"] == "juice-shop")
    assert juice_shop["declared_repository_license"] == "MIT"
    assert juice_shop["benchmark_status"] == "pinned_candidate_not_benchmark_ready"
