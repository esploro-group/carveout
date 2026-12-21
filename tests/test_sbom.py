"""The CycloneDX SBOM exported from uv.lock lists carveout's runtime dependencies (#42)."""

import importlib.util
import json
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent

spec = importlib.util.spec_from_file_location("check_sbom", ROOT / "scripts/check_sbom.py")
check_sbom = importlib.util.module_from_spec(spec)
spec.loader.exec_module(check_sbom)


@pytest.fixture(scope="module")
def sbom(tmp_path_factory) -> dict:
    uv = shutil.which("uv")
    if uv is None:
        pytest.skip("uv is not on PATH")
    out = tmp_path_factory.mktemp("sbom") / "sbom.cdx.json"
    # The same command as the sbom job in .github/workflows/ci.yml.
    args = ["export", "--frozen", "--no-dev", "--all-extras", "--format", "cyclonedx1.5"]
    subprocess.run(
        [uv, *args, "--no-header", "-q", "-o", str(out)],
        cwd=ROOT,
        check=True,
    )
    return json.loads(out.read_text(encoding="utf-8"))


def test_runtime_dependencies_come_from_pyproject():
    deps = check_sbom.runtime_dependencies()
    assert {"pydantic", "pyyaml", "typer", "mcp", "httpx", "lxml", "starlette"} <= deps
    assert "pytest" not in deps  # dev group, not a runtime dependency


def test_sbom_lists_every_runtime_dependency(sbom):
    assert check_sbom.check_sbom(sbom, check_sbom.runtime_dependencies()) == []


def test_missing_component_fails(sbom):
    stripped = dict(sbom, components=[c for c in sbom["components"] if c["name"] != "pydantic"])
    errors = check_sbom.check_sbom(stripped, check_sbom.runtime_dependencies())
    assert errors == ["runtime dependency 'pydantic' is not in the SBOM"]


def test_empty_sbom_fails(sbom):
    errors = check_sbom.check_sbom(dict(sbom, components=[]), {"pydantic"})
    assert "the SBOM lists no components" in errors
    assert "runtime dependency 'pydantic' is not in the SBOM" in errors


def test_not_cyclonedx_fails():
    errors = check_sbom.check_sbom({"bomFormat": "SPDX"}, set())
    assert any("bomFormat" in e for e in errors)
