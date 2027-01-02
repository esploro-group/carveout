"""Every code block in docs/integrations.md is executed here, so the page cannot rot.

Each block is preceded by ``<!-- snippet: name -->``; ``test_every_block_is_a_known_snippet``
fails if a block has no name or a name no test runs. Commands that fetch carveout from GitHub run
against this checkout instead (see ``integration_support.localise``): the same command, building
the same package.
"""

from __future__ import annotations

import ast
import contextlib
import io
import json
import os
import re
import shlex
import shutil
import signal
import socket
import subprocess
import time
from pathlib import Path

import pytest
import yaml

import carveout

from .integration_support import (
    CARVEOUT,
    DOCS,
    GIT_URL,
    REPO,
    VENV_BIN,
    count_fences,
    env_with_venv,
    localise,
    mcp_session_run,
    smoke,
    snippets,
)

SNIPPETS = snippets()
CI = REPO / "examples" / "ci"
UK_FACTS = REPO / "examples" / "python" / "promotion.yaml"

KNOWN = {
    "install",
    "python-quickstart",
    "python-example",
    "python-example-core",
    "shell-gate",
    "scenario-export",
    "compare-packs",
    "github-actions",
    "pre-commit",
    "mcp-claude-code",
    "mcp-claude-code-checkout",
    "mcp-claude-desktop",
    "mcp-cursor",
    "mcp-vscode",
    "mcp-python-client",
    "http-start",
    "http-curl",
    "decision-record",
    "decision-verify",
    "decision-sign-cli",
    "python-certify",  # run by tests/lean/test_integrations_certify.py (needs Lean)
    "adk-plugin",  # run by tests/test_adk.py (needs google-adk, Python >= 3.11)
}

needs_uv = pytest.mark.skipif(shutil.which("uv") is None, reason="uv not installed")
needs_jq = pytest.mark.skipif(shutil.which("jq") is None, reason="jq not installed")


def bash(script: str, cwd: Path, **env: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["bash", "-c", script],
        cwd=cwd,
        env=env_with_venv(**env),
        capture_output=True,
        text=True,
        check=False,
        timeout=600,
    )


def exec_python(code: str, cwd: Path) -> str:
    """Run a Python snippet in a fresh namespace, in ``cwd``, and return what it printed."""
    out = io.StringIO()
    old = Path.cwd()
    os.chdir(cwd)
    try:
        with contextlib.redirect_stdout(out):
            exec(compile(code, "<docs snippet>", "exec"), {"__name__": "__snippet__"})
    finally:
        os.chdir(old)
    return out.getvalue()


# --- the page itself -----------------------------------------------------------------------------


def test_every_block_is_a_known_snippet():
    assert set(SNIPPETS) == KNOWN
    assert count_fences() == len(SNIPPETS), "a code block in the page has no snippet marker"


def _table_tests(text: str, heading: str) -> list[str]:
    section = text.split(heading, 1)[1]
    names: list[str] = []
    for line in section.splitlines()[2:]:
        if not line.startswith("|"):
            break
        names += re.findall(r"`(test_\w+)`", line.rsplit("|", 2)[-2])
    return names


def _all_test_names() -> set[str]:
    names = set()
    for f in (REPO / "tests").rglob("test_*.py"):
        tree = ast.parse(f.read_text(encoding="utf-8"))
        names |= {n.name for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)}
    return names


def test_integrations_tables_name_real_tests():
    """The "verified by" column of both tables names tests that exist."""
    have = _all_test_names()
    docs = _table_tests(DOCS.read_text(encoding="utf-8"), "| surface | use it when |")
    readme = _table_tests(
        (REPO / "README.md").read_text(encoding="utf-8"), "| surface | use it when |"
    )
    assert len(docs) >= 10 and set(readme) == set(docs)
    assert set(docs) <= have, set(docs) - have


def test_readme_links_the_integrations_page():
    readme = (REPO / "README.md").read_text(encoding="utf-8")
    assert "docs/integrations.md" in readme
    assert "## Integrations" in readme


# --- install -------------------------------------------------------------------------------------


@needs_uv
def test_install_snippet(tmp_path):
    lines = [ln for ln in SNIPPETS["install"].body.splitlines() if ln.strip()]
    assert all(GIT_URL in ln for ln in lines)
    project = tmp_path / "app"
    project.mkdir()
    env = {
        "UV_TOOL_DIR": str(tmp_path / "tools"),
        "UV_TOOL_BIN_DIR": str(tmp_path / "bin"),
    }
    assert bash("uv init --bare --no-workspace -q", project, **env).returncode == 0
    for line in lines:
        cmd = localise(line.split("#")[0])
        proc = bash(cmd, project, **env)
        assert proc.returncode == 0, (cmd, proc.stderr)
        if "--version" in cmd:
            assert proc.stdout.strip() == f"carveout {carveout.__version__}"
    proc = bash(f"{tmp_path / 'bin' / 'carveout'} packs", tmp_path)
    assert proc.returncode == 0 and "us-rule-144" in proc.stdout
    proc = bash(
        "uv run python -c 'import carveout; print(carveout.load_pack(\"us-rule-144\").pack)'",
        project,
    )
    assert proc.returncode == 0 and proc.stdout.strip() == "us-rule-144", proc.stderr


# --- Python --------------------------------------------------------------------------------------


def test_python_quickstart_snippet(tmp_path):
    out = exec_python(SNIPPETS["python-quickstart"].body, tmp_path)
    assert out.strip() == (
        "us.144.d.holding_period violation "
        "['ecfr:17-CFR-230.144(d)(1)(i)', 'ecfr:17-CFR-230.144(d)(1)(ii)']"
    )
    # The comment in the snippet shows exactly that output.
    assert "# " + out.strip() in SNIPPETS["python-quickstart"].body


@needs_uv
def test_python_example_snippet(tmp_path):
    cmd = SNIPPETS["python-example"].body
    proc = bash(cmd, REPO, UV_PROJECT_ENVIRONMENT=str(VENV_BIN.parent))
    try:
        assert proc.returncode == 1, proc.stderr  # hold
        out = json.loads(proc.stdout)
        assert out["send"] is False and out["verdict"] == "violation"
        assert (REPO / "audit" / f"{out['decision_id']}.json").is_file()
    finally:
        shutil.rmtree(REPO / "audit", ignore_errors=True)


def test_python_example_core_is_the_example():
    src = (REPO / "examples" / "python" / "gate_promotion.py").read_text(encoding="utf-8")
    for line in SNIPPETS["python-example-core"].body.splitlines():
        assert line.strip() in src.replace("send=decision", "send = decision"), line


# --- CLI, CI and hooks ---------------------------------------------------------------------------


@needs_jq
def test_shell_gate_snippet(tmp_path):
    (tmp_path / "examples").mkdir()
    shutil.copy(REPO / "examples" / "rule-144-resale.yaml", tmp_path / "examples")
    proc = bash(SNIPPETS["shell-gate"].body, tmp_path)
    assert proc.returncode == 4 and proc.stdout.strip() == "escalate: a human must decide"
    assert json.loads((tmp_path / "decision.json").read_text())["verdict"] == "escalate"
    # Every branch: compliant, violation, not_applicable and an error.
    script = SNIPPETS["shell-gate"].body.replace("us-rule-144", "$PACK")
    script = script.replace("examples/rule-144-resale.yaml", "$FACTS $FLAGS")
    facts = yaml.safe_load((REPO / "examples" / "rule-144-resale.yaml").read_text())
    cases = [
        ({**facts, "holding.full_months_elapsed": 7}, "us-rule-144", 0, "compliant: proceed"),
        (facts, "us-rule-144", 3, "violation: blocked"),
        ({**facts, "sale.relies_on_rule_144": False}, "us-rule-144", 5, "not_applicable"),
        (facts, "no-such-pack", 1, "error: pack 'no-such-pack' not found"),
    ]
    for i, (f, pack, code, said) in enumerate(cases):
        path = tmp_path / f"f{i}.yaml"
        path.write_text(yaml.safe_dump(f))
        proc = bash(script, tmp_path, PACK=pack, FACTS=str(path), FLAGS="--no-require-approved")
        assert proc.returncode == code, (pack, proc.stdout, proc.stderr)
        assert proc.stdout.startswith(said), proc.stdout


def test_ci_snippets_are_the_example_files():
    assert SNIPPETS["github-actions"].body + "\n" == (CI / "github-actions.yml").read_text()
    assert SNIPPETS["pre-commit"].body + "\n" == (CI / "pre-commit-config.yaml").read_text()


def _uk(tmp_path: Path, name: str, **changes) -> None:
    facts = yaml.safe_load(UK_FACTS.read_text())
    (tmp_path / "compliance").mkdir(exist_ok=True)
    (tmp_path / "compliance" / f"{name}.yaml").write_text(yaml.safe_dump({**facts, **changes}))


@needs_jq
def test_github_actions_gate(tmp_path):
    """Run the workflow's steps as the runner would (`bash -e`, the job env), with `carveout`
    from this checkout standing in for the install step."""
    wf = yaml.safe_load(SNIPPETS["github-actions"].body)
    job = wf["jobs"]["carveout"]
    steps = {s.get("id"): s for s in job["steps"]}
    assert steps["install"]["run"] == f"uv tool install {GIT_URL}"
    gate = steps["gate"]["run"]
    env = {k: str(v) for k, v in job["env"].items()}

    def run(**overrides: str) -> subprocess.CompletedProcess:
        shutil.rmtree(tmp_path / "decisions", ignore_errors=True)
        return subprocess.run(
            ["bash", "-e", "-c", gate],
            cwd=tmp_path,
            env=env_with_venv(**{**env, **overrides}),
            capture_output=True,
            text=True,
            check=False,
        )

    def verdicts() -> dict[str, str]:
        return {
            p.stem: json.loads(p.read_text())["verdict"]
            for p in (tmp_path / "decisions").glob("*.json")
        }

    _uk(tmp_path, "authorised", **{"communicator.is_authorised": True})
    # Default: draft rules never clear anything.
    proc = run()
    assert proc.returncode == 4, proc.stdout + proc.stderr
    assert verdicts() == {"authorised": "escalate"}
    assert "compliance/authorised.yaml: escalate (exit 4)" in proc.stdout
    # What the draft rules say: the authorised firm passes.
    proc = run(REQUIRE_APPROVED="--no-require-approved")
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert verdicts() == {"authorised": "compliant"}
    # One failing file fails the job; every record is still written.
    _uk(tmp_path, "unauthorised")
    proc = run(REQUIRE_APPROVED="--no-require-approved")
    assert proc.returncode == 3
    assert verdicts() == {"authorised": "compliant", "unauthorised": "violation"}
    for p in (tmp_path / "decisions").glob("*.json"):
        assert carveout.verify_record(json.loads(p.read_text()))
    # A facts file with a typo is an error (exit 1), reported from the JSON error.
    (tmp_path / "compliance" / "typo.yaml").write_text("no.such.fact: true\n")
    proc = run(REQUIRE_APPROVED="--no-require-approved")
    assert proc.returncode != 0
    assert "compliance/typo.yaml: invalid facts" in proc.stdout


def test_pre_commit_entry(tmp_path):
    """The hook's entry, invoked as pre-commit invokes it: shlex-split, filenames appended."""
    hook = yaml.safe_load(SNIPPETS["pre-commit"].body)["repos"][0]["hooks"][0]
    assert re.search(hook["files"], "compliance/promo.yaml")
    assert not re.search(hook["files"], "src/app.yaml")
    _uk(tmp_path, "a", **{"communicator.is_authorised": True})
    argv = [*shlex.split(hook["entry"]), "compliance/a.yaml"]
    proc = subprocess.run(argv, cwd=tmp_path, env=env_with_venv(), capture_output=True, text=True)
    assert proc.returncode == 4  # draft rules: escalate blocks the commit
    assert "verdict: ESCALATE" in proc.stdout


def _pre_commit() -> list[str] | None:
    if shutil.which("pre-commit"):
        return ["pre-commit"]
    if shutil.which("uvx"):
        return ["uvx", "pre-commit"]
    return None


@pytest.mark.skipif(_pre_commit() is None, reason="neither pre-commit nor uvx is installed")
def test_pre_commit_hook_real(tmp_path):
    """The config, run by pre-commit itself in a fresh git repository."""
    env = env_with_venv(PRE_COMMIT_HOME=str(tmp_path / ".pre-commit-home"))
    repo = tmp_path / "repo"
    repo.mkdir()

    def sh(*argv: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            argv, cwd=repo, env=env, capture_output=True, text=True, check=False, timeout=600
        )

    assert sh("git", "init", "-q").returncode == 0
    (repo / ".pre-commit-config.yaml").write_text(SNIPPETS["pre-commit"].body + "\n")
    _uk(repo, "promo")
    (repo / "notes.yaml").write_text("not: facts\n")
    sh("git", "add", "-A")
    proc = sh(*_pre_commit(), "run", "--all-files")
    out = proc.stdout + proc.stderr
    assert proc.returncode == 1, out
    assert "carveout check (uk-financial-promotion)" in out and "Failed" in out
    assert "exit code: 4" in out
    # Only files under compliance/ are checked.
    sh("git", "rm", "-q", "--cached", "compliance/promo.yaml")
    (repo / "compliance" / "promo.yaml").unlink()
    proc = sh(*_pre_commit(), "run", "--all-files")
    assert proc.returncode == 0, proc.stdout + proc.stderr


# --- MCP configs ---------------------------------------------------------------------------------


def _launches() -> dict[str, tuple[str, list[str]]]:
    out = {}
    for name in ("mcp-claude-code", "mcp-claude-code-checkout"):
        argv = shlex.split(SNIPPETS[name].body)
        assert argv[:4] == ["claude", "mcp", "add", "carveout"] and argv[4] == "--"
        out[name] = (argv[5], argv[6:])
    for name, key in (
        ("mcp-claude-desktop", "mcpServers"),
        ("mcp-cursor", "mcpServers"),
        ("mcp-vscode", "servers"),
    ):
        cfg = json.loads(SNIPPETS[name].body)[key]["carveout"]
        if name == "mcp-vscode":
            assert cfg["type"] == "stdio"
        out[name] = (cfg["command"], cfg["args"])
    return out


@pytest.mark.parametrize("name", sorted(_launches()))
def test_mcp_config_snippets_start_a_working_server(name, tmp_path):
    command, args = _launches()[name]
    if shutil.which(command) is None:
        pytest.skip(f"{command} not installed")
    args = [localise(a) for a in args]
    out = mcp_session_run(command, args, smoke, cwd=tmp_path)
    assert out["tools"] == [
        "check_action",
        "describe_facts",
        "explain_rule",
        "lint_pack",
        "list_packs",
    ]
    assert out["record"]["verdict"] == "violation"
    assert len(out["packs"]) == 11


def test_mcp_launch_table_matches_the_configs():
    """The launch table's command/args are the ones the client configs use."""
    text = DOCS.read_text(encoding="utf-8")
    launches = _launches()
    for command, args in {(c, tuple(a)) for c, a in launches.values()}:
        assert f"| `{command}` | `{json.dumps(list(args))}` |" in text, (command, args)
    assert '| `carveout` | `["mcp"]` |' in text


def test_mcp_python_client_snippet(tmp_path, monkeypatch):
    assert CARVEOUT
    monkeypatch.setenv("PATH", str(VENV_BIN) + os.pathsep + os.environ.get("PATH", ""))
    out = exec_python(SNIPPETS["mcp-python-client"].body, tmp_path)
    lines = out.strip().splitlines()
    assert (
        lines[0] == "['check_action', 'explain_rule', 'list_packs', 'lint_pack', 'describe_facts']"
    )
    assert lines[1].startswith("escalate ")


# --- HTTP ----------------------------------------------------------------------------------------


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@needs_uv
@needs_jq
@pytest.mark.skipif(shutil.which("curl") is None, reason="curl not installed")
def test_http_snippets(tmp_path):
    pytest.importorskip("starlette")
    port = str(_free_port())
    start = SNIPPETS["http-start"].body
    assert "--port 8765" in start
    proc = subprocess.Popen(
        ["bash", "-c", "exec " + start.replace("8765", port)],
        cwd=REPO,
        env=env_with_venv(UV_PROJECT_ENVIRONMENT=str(VENV_BIN.parent)),
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )
    try:
        deadline = time.monotonic() + 120
        while True:
            with socket.socket() as s:
                if s.connect_ex(("127.0.0.1", int(port))) == 0:
                    break
            assert proc.poll() is None, "carveout ui exited"
            assert time.monotonic() < deadline, "carveout ui did not start"
            time.sleep(0.2)
        curl = SNIPPETS["http-curl"].body.replace("8765", port)
        res = bash(curl, tmp_path)
        assert res.returncode == 0, res.stderr
        got = json.loads(res.stdout)
        assert got["verdict"] == "escalate"
        local = carveout.check(
            carveout.load_pack("us-rule-144"), {"holding.full_months_elapsed": 5}
        )
        assert got["decision_id"] == local.decision_id
        # The endpoints in the table answer.
        base = f"http://127.0.0.1:{port}"
        for path in (
            "/api/meta",
            "/api/packs/us-rule-144",
            "/api/packs/us-rule-144/rules/us.144.d.holding_period",
            "/api/packs/us-rule-144/report",
            "/api/packs/us-rule-144/lint",
        ):
            r = bash(f"curl -s -o /dev/null -w '%{{http_code}}' {base}{path}", tmp_path)
            assert r.stdout == "200", path
        r = bash(f"curl -s -w '\\n%{{http_code}}' -X POST {base}/api/check -d x", tmp_path)
        assert r.stdout.splitlines()[-1] == "415"
        r = bash(f"curl -s -w '\\n%{{http_code}}' {base}/api/packs/no-such-pack", tmp_path)
        assert r.stdout.splitlines()[-1] == "404" and '"error"' in r.stdout
    finally:
        os.killpg(proc.pid, signal.SIGTERM)
        proc.wait(timeout=30)


# --- decision records ----------------------------------------------------------------------------


def test_decision_record_snippet_is_real():
    """The documented record is exactly what the documented command prints today (apart from
    decided_at), and it verifies. If the pack or engine changes, regenerate it with that command."""
    doc = json.loads(SNIPPETS["decision-record"].body)
    assert carveout.verify_record(doc)
    proc = subprocess.run(
        [
            CARVEOUT,
            "check",
            "us-rule-144",
            "--facts",
            "examples/rule-144-resale.yaml",
            "--no-require-approved",
            "--json",
        ],
        cwd=REPO,
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 3
    now = json.loads(proc.stdout)
    assert {**now, "decided_at": doc["decided_at"]} == doc
    assert list(now) == list(doc)  # same field order as documented


def test_decision_id_recipe_in_the_docs():
    doc = json.loads(SNIPPETS["decision-record"].body)
    import hashlib

    body = {k: v for k, v in doc.items() if k not in ("decided_at", "decision_id")}
    canon = json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    assert hashlib.sha256(canon.encode()).hexdigest() == doc["decision_id"]
    text = DOCS.read_text(encoding="utf-8")
    assert 'sort_keys=True, separators=(",", ":"), ensure_ascii=False' in text


def test_decision_verify_snippet(tmp_path):
    """decision.json from the documented command, then the snippet verifies it."""
    rec = json.loads(SNIPPETS["decision-record"].body)
    proc = subprocess.run(
        [CARVEOUT, "check", "us-rule-144", "--facts", "-", "--no-require-approved", "--json"],
        input=json.dumps(rec["inputs"]),
        capture_output=True,
        text=True,
        check=False,
    )
    (tmp_path / "decision.json").write_text(proc.stdout)
    exec_python(SNIPPETS["decision-verify"].body, tmp_path)


def test_decision_sign_cli_snippet(tmp_path):
    """keygen, check --sign, verify (passes), tamper with one field, verify (fails)."""
    pytest.importorskip("cryptography")
    (tmp_path / "examples").mkdir()
    shutil.copy(REPO / "examples" / "rule-144-resale.yaml", tmp_path / "examples")
    proc = bash(SNIPPETS["decision-sign-cli"].body, tmp_path)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert proc.stdout.count("verify: PASSED") == 1
    assert proc.stdout.count("verify: FAILED") == 1
    assert (tmp_path / "audit-key.key").is_file() and (tmp_path / "audit-key.pub").is_file()
    assert json.loads((tmp_path / "decision.sig.json").read_text())["algorithm"] == "ed25519"


def test_compare_packs_snippet():
    proc = bash(SNIPPETS["compare-packs"].body, REPO)
    assert proc.returncode == 0, proc.stderr
    report = json.loads(proc.stdout)
    assert report["old"] == report["new"]
    assert report["rows"] and all(row["change"] == "same" for row in report["rows"])


def test_scenario_export_snippet():
    """`carveout scenarios <pack>` prints one parseable object per scenario, all matching."""
    proc = bash(SNIPPETS["scenario-export"].body, REPO)
    assert proc.returncode == 0, proc.stderr
    rows = [json.loads(line) for line in proc.stdout.splitlines() if line.strip()]
    assert rows, "the pack has scenarios"
    assert all(r["schema"] == "carveout-scenario/1" for r in rows)
    assert all(r["matches_expectation"] for r in rows)
    assert [r["scenario"] for r in rows] == [
        s.name for s in carveout.load_pack("us-rule-144").scenarios
    ]
