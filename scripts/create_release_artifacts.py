#!/usr/bin/env python3
"""Create a source archive, direct-dependency CycloneDX SBOM, manifest and checksums."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import tarfile
import tempfile
import uuid
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def run_git(*args: str) -> str:
    return subprocess.run(
        ["git", *args], cwd=ROOT, check=True, text=True, capture_output=True
    ).stdout.strip()


def parse_requirement_lines(path: Path, scope: str, components: list[dict]) -> None:
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        value = line.strip()
        if not value or value.startswith("#") or value.startswith("-"):
            continue
        match = re.match(r"^([A-Za-z0-9_.-]+)(?:\[[^]]+\])?==([A-Za-z0-9_.+-]+)", value)
        if not match:
            continue
        name, version = match.groups()
        components.append({
            "type": "library",
            "name": name,
            "version": version,
            "scope": scope,
            "purl": "pkg:pypi/" + name.lower().replace("_", "-") + "@" + version,
            "properties": [{"name": "reverseLens:sourceFile", "value": path.relative_to(ROOT).as_posix()}],
        })


def direct_dependency_components() -> list[dict]:
    components: list[dict] = []
    package_path = ROOT / "frontend" / "package.json"
    if package_path.exists():
        package = json.loads(package_path.read_text(encoding="utf-8"))
        for scope, field in (("required", "dependencies"), ("optional", "devDependencies")):
            for name, version in sorted(package.get(field, {}).items()):
                normalized = name.replace("@", "%40", 1) if name.startswith("@") else name
                components.append({
                    "type": "library", "name": name, "version": version.lstrip("^~"),
                    "scope": scope, "purl": "pkg:npm/" + normalized + "@" + version.lstrip("^~"),
                    "properties": [{"name": "reverseLens:sourceFile", "value": "frontend/package.json"}],
                })
    parse_requirement_lines(ROOT / "worker" / "requirements.txt", "required", components)
    parse_requirement_lines(ROOT / "worker" / "requirements-web.txt", "optional", components)
    parse_requirement_lines(ROOT / "worker" / "requirements-specialists.txt", "optional", components)
    parse_requirement_lines(ROOT / "requirements-dev.txt", "excluded", components)

    pom = ROOT / "backend" / "pom.xml"
    if pom.exists():
        tree = ET.parse(pom)
        namespace = {"m": "http://maven.apache.org/POM/4.0.0"}
        for dependency in tree.findall(".//m:dependencies/m:dependency", namespace):
            group = dependency.findtext("m:groupId", default="", namespaces=namespace)
            artifact = dependency.findtext("m:artifactId", default="", namespaces=namespace)
            version = dependency.findtext("m:version", default="", namespaces=namespace)
            scope = dependency.findtext("m:scope", default="compile", namespaces=namespace) or "compile"
            if not group or not artifact:
                continue
            component = {
                "type": "library", "name": group + ":" + artifact,
                "scope": "optional" if scope in {"test", "provided"} else "required",
                "purl": "pkg:maven/" + group + "/" + artifact + (("@" + version) if version else ""),
                "properties": [{"name": "reverseLens:sourceFile", "value": "backend/pom.xml"}],
            }
            if version:
                component["version"] = version
            else:
                component["properties"].append({
                    "name": "reverseLens:versionManagement",
                    "value": "Managed by Spring Boot parent POM; resolve from effective POM for exact transitive version."
                })
            components.append(component)
    unique = {(item["purl"], item["scope"]): item for item in components}
    return sorted(unique.values(), key=lambda item: (item["purl"], item["scope"]))


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "dist")
    parser.add_argument("--tag", default=os.getenv("GITHUB_REF_NAME", ""))
    args = parser.parse_args()

    tag = args.tag or run_git("describe", "--tags", "--exact-match")
    if not re.fullmatch(r"v[0-9]+\.[0-9]+\.[0-9]+(?:[-+][A-Za-z0-9.-]+)?", tag):
        raise SystemExit("Release tag must use vMAJOR.MINOR.PATCH (optional prerelease/build suffix).")
    if run_git("status", "--porcelain", "--untracked-files=no"):
        raise SystemExit("Release artifacts must be created from a clean Git checkout.")

    commit = run_git("rev-parse", "HEAD")
    args.output.mkdir(parents=True, exist_ok=True)
    if any(args.output.iterdir()):
        raise SystemExit("Output directory must be empty: " + str(args.output))

    archive_name = "reverselens-" + tag + "-source.tar.gz"
    archive_path = args.output / archive_name
    subprocess.run(
        ["git", "archive", "--format=tar.gz", "--prefix=reverselens-" + tag + "/", "-o", str(archive_path), "HEAD"],
        cwd=ROOT, check=True,
    )

    components = direct_dependency_components()
    sbom_name = "reverselens-" + tag + "-direct-dependencies.cdx.json"
    sbom_path = args.output / sbom_name
    sbom = {
        "bomFormat": "CycloneDX",
        "specVersion": "1.6",
        "serialNumber": "urn:uuid:" + str(uuid.uuid4()),
        "version": 1,
        "metadata": {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "component": {
                "type": "application",
                "name": "ReverseLens",
                "version": tag,
                "purl": "pkg:github/Arhanpg/ReverseLens@" + tag,
            },
            "properties": [
                {"name": "reverseLens:commit", "value": commit},
                {"name": "reverseLens:coverage", "value": "Direct dependencies declared in frontend/package.json, requirements files and backend/pom.xml; transitive inventory requires a package-manager/Syft scan."}
            ],
        },
        "components": components,
    }
    sbom_path.write_text(json.dumps(sbom, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    manifest_name = "reverselens-" + tag + "-release-manifest.json"
    manifest_path = args.output / manifest_name
    manifest = {
        "schema_version": "1.0.0",
        "project": "ReverseLens",
        "tag": tag,
        "commit": commit,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "artifacts": [
            {"name": archive_name, "sha256": sha256(archive_path), "size_bytes": archive_path.stat().st_size},
            {"name": sbom_name, "sha256": sha256(sbom_path), "size_bytes": sbom_path.stat().st_size,
             "coverage": "direct dependencies only; resolve transitive packages from the built images before redistribution"},
        ],
        "notice_files": [
            "LICENSE", "THIRD_PARTY_NOTICES_PHASE1.md",
            "THIRD_PARTY_NOTICES_PHASE4.md", "THIRD_PARTY_NOTICES_PHASE6.md",
            "docs/phase-6/LICENSE_AUDIT.md",
        ],
        "security_policy": "SECURITY.md",
        "limitations": [
            "This release manifest does not establish legal clearance of any third-party package.",
            "Release consumers must review the license audit for unresolved APKiD/AGPL/GPL items.",
            "A full transitive/container SBOM should be generated from the exact deployment images before redistribution.",
        ],
    }
    manifest_path.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    checksum_paths = [archive_path, sbom_path, manifest_path]
    checksums = "".join(sha256(path) + "  " + path.name + "\n" for path in checksum_paths)
    (args.output / "SHA256SUMS").write_text(checksums, encoding="utf-8")
    print("Created release artifacts for", tag)
    print("Source archive:", archive_path)
    print("Direct-dependency CycloneDX:", sbom_path)
    print("Manifest:", manifest_path)
    print("Checksums:", args.output / "SHA256SUMS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
