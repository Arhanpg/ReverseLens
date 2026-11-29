from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import zipfile

from reverselens_worker.security import extract_apks_safely


def test_concurrent_independent_archive_extractions_are_isolated(tmp_path):
    archive = tmp_path / "input.apks"
    with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_STORED) as zf:
        zf.writestr("splits/base.apk", b"base-payload")
        zf.writestr("splits/config.en.apk", b"locale-payload")

    destinations = [tmp_path / ("out-" + str(index)) for index in range(12)]

    def extract(destination: Path):
        return extract_apks_safely(archive, destination)

    with ThreadPoolExecutor(max_workers=6) as pool:
        results = list(pool.map(extract, destinations))

    assert all(len(items) == 2 for items in results)
    for destination in destinations:
        assert (destination / "splits/base.apk").read_bytes() == b"base-payload"
        assert (destination / "splits/config.en.apk").read_bytes() == b"locale-payload"
    assert not (tmp_path / "splits").exists()
