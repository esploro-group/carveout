"""Check a CycloneDX SBOM exported from uv.lock lists carveout's runtime dependencies.

    uv export --frozen --no-dev --all-extras --format cyclonedx1.5 -o sbom.cdx.json
    uv run python scripts/check_sbom.py sbom.cdx.json

Fails (exit 1) if the file is not a CycloneDX JSON document, has no components, does not name
carveout as its subject, or is missing a direct runtime dependency declared in pyproject.toml
(core and every extra; read from the installed package metadata), or a component lacks a name,
version or purl. CI runs it on the SBOM before uploading it as a workflow artifact.
"""

from __future__ import annotations

import json
import re
import sys
from importlib.metadata import requires
from pathlib import Path


def normalize(name: str) -> str:
    """PEP 503 normalized project name."""
    return re.sub(r"[-_.]+", "-", name).lower()


def runtime_dependencies(project: str = "carveout") -> set[str]:
    """Names of the project's direct runtime dependencies, core and all extras (no dev group)."""
    names = set()
    for req in requires(project) or []:
        m = re.match(r"\s*([A-Za-z0-9][A-Za-z0-9._-]*)", req)
        if m:
            names.add(normalize(m.group(1)))
    return names


def check_sbom(sbom: dict, expected: set[str], project: str = "carveout") -> list[str]:
    """Return a list of problems with the SBOM; empty means it passes."""
    errors: list[str] = []
    if sbom.get("bomFormat") != "CycloneDX":
        errors.append(f"bomFormat is {sbom.get('bomFormat')!r}, expected 'CycloneDX'")
    if not str(sbom.get("specVersion", "")).startswith("1."):
        errors.append(f"specVersion is {sbom.get('specVersion')!r}, expected 1.x")
    subject = (sbom.get("metadata") or {}).get("component") or {}
    if normalize(str(subject.get("name", ""))) != normalize(project):
        errors.append(f"metadata.component.name is {subject.get('name')!r}, expected {project!r}")
    components = sbom.get("components") or []
    if not components:
        errors.append("the SBOM lists no components")
    for c in components:
        missing = [k for k in ("name", "version", "purl") if not c.get(k)]
        if missing:
            errors.append(f"component {c.get('name', '?')!r} lacks {', '.join(missing)}")
    present = {normalize(str(c.get("name", ""))) for c in components}
    for dep in sorted(expected - present):
        errors.append(f"runtime dependency {dep!r} is not in the SBOM")
    return errors


def main(argv: list[str]) -> int:
    if len(argv) != 1:
        print("usage: check_sbom.py SBOM.json", file=sys.stderr)
        return 2
    path = Path(argv[0])
    try:
        sbom = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        print(f"{path}: {e}", file=sys.stderr)
        return 1
    expected = runtime_dependencies()
    errors = check_sbom(sbom, expected)
    for e in errors:
        print(f"{path}: {e}", file=sys.stderr)
    if errors:
        return 1
    print(
        f"{path}: CycloneDX {sbom['specVersion']}, {len(sbom['components'])} components, "
        f"all {len(expected)} direct runtime dependencies present"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
