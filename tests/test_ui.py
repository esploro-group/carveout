"""The web UI's JSON API (carveout ui), through starlette's TestClient."""

import json
import shutil
from pathlib import Path

import pytest

pytest.importorskip("starlette")
pytest.importorskip("httpx")

from starlette.testclient import TestClient

from carveout.tour import STEPS
from carveout.ui import api, lean_jobs
from carveout.ui.app import create_app

ROOT = str(Path(__file__).resolve().parents[1])
HOME = str(Path.home())


@pytest.fixture(scope="module")
def client():
    return TestClient(create_app(), base_url="http://127.0.0.1:8765")


def no_paths(resp) -> None:
    assert ROOT not in resp.text and HOME not in resp.text


def test_meta_lists_folder_id(client, tmp_path, monkeypatch):
    packs = tmp_path / "packs"
    shutil.copytree(Path(ROOT) / "packs" / "us-rule-144", packs / "my-fork")
    corpus = Path("vendor/lexcore/corpus")
    shutil.copytree(Path(ROOT) / corpus, tmp_path / corpus)
    monkeypatch.setenv("CARVEOUT_PACKS_PATH", str(packs))
    monkeypatch.setattr(api, "_packs", {})

    listing = client.get("/api/meta").json()["packs"]
    assert any(
        p["id"] == "my-fork" and p.get("pack") == "us-rule-144" and "error" not in p
        for p in listing
    )
    assert client.get("/api/packs/my-fork").json()["id"] == "my-fork"


def test_meta_lists_every_pack_with_caveat(client):
    r = client.get("/api/meta")
    assert r.status_code == 200
    m = r.json()
    assert "Draft rules, no legal review" in m["caveat"]
    ids = {p["id"] for p in m["packs"]}
    assert len(ids) >= 11 and {"uk-crypto-promotions", "us-rule-144", "eu-mica-crypto"} <= ids
    uk = next(p for p in m["packs"] if p["id"] == "uk-financial-promotion")
    assert uk["delegated_by"] == ["uk-crypto-promotions"]
    assert set(m["verdicts"]) == {"compliant", "violation", "escalate", "not_applicable"}
    assert set(m["lean"]) == {"available", "how_to_enable"}
    no_paths(r)


def test_security_headers_and_loopback_only(client):
    r = client.get("/api/meta")
    assert "script-src 'self'" in r.headers["content-security-policy"]
    assert r.headers["x-content-type-options"] == "nosniff"
    evil = TestClient(create_app(), base_url="http://attacker.example")
    assert evil.get("/api/meta").status_code == 400  # DNS rebinding guard


@pytest.mark.parametrize(
    "pack", ["..", "..%2F..%2Fetc", "%2Fetc%2Fpasswd", "packs%2Fus-rule-144", "no-such-pack"]
)
def test_pack_ids_only(client, pack):
    r = client.get(f"/api/packs/{pack}")
    assert r.status_code == 404
    no_paths(r)
    r = client.post("/api/check", json={"pack": pack.replace("%2F", "/"), "facts": {}})
    assert r.status_code == 404
    no_paths(r)


def test_check_rejects_paths_in_body(client):
    for pack in [ROOT + "/packs/us-rule-144", "../packs/us-rule-144", "/etc"]:
        r = client.post("/api/check", json={"pack": pack, "facts": {}})
        assert r.status_code == 404 and "bare pack id" in r.json()["error"]
        no_paths(r)


def test_pack_detail_rule_and_report(client):
    p = client.get("/api/packs/uk-crypto-promotions").json()
    assert p["delegates"] == ["uk-financial-promotion"]
    assert any(r["delegates_to"] == ["uk-financial-promotion"] for r in p["rules_detail"])
    assert p["scenarios_detail"] and p["facts"]
    r = client.get(
        "/api/packs/uk-financial-promotion/rules/uk.fsma.s21.financial_promotion_restriction"
    )
    assert r.status_code == 200
    info = r.json()
    s21 = next(c for c in info["cites"] if c["id"] == "legislation-uk:ukpga/2000/8/section/21(1)")
    assert s21["source"] == "legislation.gov.uk" and len(s21["sha256"]) == 64
    assert s21["text"].startswith("A person")
    assert info["markers"] and all(m["handled_by"] for m in info["markers"])  # lint L1
    assert info["file"].startswith("packs/")
    no_paths(r)
    r = client.get("/api/packs/us-rule-144/report")
    rep = r.json()
    assert rep["unhandled_markers"] == [] and rep["scenarios"]["failing"] == 0
    no_paths(r)
    assert client.get("/api/packs/us-rule-144/lint").json()["ok"] is True
    assert client.get("/api/packs/us-rule-144/rules/no.such.rule").status_code == 404


def test_report_marks_scenarios_not_run_when_lint_blocks_them(client, tmp_path, monkeypatch):
    pk = tmp_path / "blocked"
    (pk / "rules").mkdir(parents=True)
    (pk / "scenarios").mkdir(parents=True)
    (pk / "pack.yaml").write_text(
        "pack: blocked\nversion: '0'\ntitle: Blocked\nfacts:\n  a:\n    type: bool\n"
    )
    (pk / "rules" / "r.yaml").write_text(
        "- id: r1\n  title: Rule\n  cites: [missing:1]\n  applies: a\n  violated: a\n"
    )
    (pk / "scenarios" / "s.yaml").write_text(
        "- name: one\n  facts: {a: true}\n  expect: {verdict: violation}\n"
    )

    from carveout.dsl import load_pack

    monkeypatch.setattr(api, "get_pack", lambda _: load_pack(pk))
    api._reports.pop("blocked", None)
    r = client.get("/api/packs/blocked/report")
    assert r.status_code == 200
    assert r.json()["scenarios"] == {"total": 1, "failing": 0, "run": False}


@pytest.mark.parametrize("s", STEPS, ids=[s.id for s in STEPS])
def test_check_every_tour_step(client, s):
    body = {"pack": s.pack, "facts": s.facts(), "require_approved": s.require_approved}
    r = client.post("/api/check", json=body)
    assert r.status_code == 200, r.text
    out = r.json()
    rec = out["record"]
    assert rec["verdict"] == s.expect
    assert len(rec["decision_id"]) == 64
    cited = {c["id"] for f in rec["findings"] for c in f["cites"]}
    assert set(out["provisions"]) == cited
    if rec["scope"] != "no":
        fired = {t["rule"] for t in out["trace"] if t["fires"] != "no"}
        assert fired == {f["rule"] for f in rec["findings"]}
    no_paths(r)


def test_check_facts_text_yaml_and_same_decision_id(client):
    s = STEPS[0]
    import yaml

    text = yaml.safe_dump(s.facts())
    a = client.post(
        "/api/check", json={"pack": s.pack, "facts_text": text, "require_approved": False}
    )
    b = client.post(
        "/api/check",
        json={"pack": s.pack, "facts_text": json.dumps(s.facts()), "require_approved": False},
    )
    assert a.json()["record"]["decision_id"] == b.json()["record"]["decision_id"]


@pytest.mark.parametrize("value", [None, 0, 1, "", "false", "true", [], {}, 1.0])
def test_check_rejects_a_require_approved_that_is_not_a_boolean(client, value):
    s = STEPS[0]
    r = client.post(
        "/api/check",
        json={"pack": s.pack, "facts": s.facts(), "require_approved": value},
    )
    assert r.status_code == 400
    assert "require_approved" in r.json()["error"]
    no_paths(r)


def test_check_without_require_approved_still_requires_approval(client):
    s = STEPS[0]
    default = client.post("/api/check", json={"pack": s.pack, "facts": s.facts()})
    explicit = client.post(
        "/api/check", json={"pack": s.pack, "facts": s.facts(), "require_approved": True}
    )
    assert default.status_code == 200 and explicit.status_code == 200
    assert default.json()["record"]["decision_id"] == explicit.json()["record"]["decision_id"]


def test_require_approved_of_reads_a_boolean_and_refuses_the_rest():
    from carveout.ui.api import ApiError, require_approved_of

    assert require_approved_of({}) is True
    assert require_approved_of({"require_approved": True}) is True
    assert require_approved_of({"require_approved": False}) is False
    for value in (None, 0, 1, "", "false", "true"):
        with pytest.raises(ApiError) as exc:
            require_approved_of({"require_approved": value})
        assert "require_approved" in str(exc.value)


def test_check_duplicate_fact_paths(client):
    facts = "seller: {affiliate: true}\nseller.affiliate: false"
    r = client.post("/api/check", json={"pack": "us-rule-144", "facts_text": facts})
    assert r.status_code == 400
    assert r.json()["error"] == "invalid facts: fact 'seller.affiliate' is given more than once"

    for payload in (
        "sale.relies_on_rule_144: true\nsale.relies_on_rule_144: false\n",
        "seller:\n  affiliate: true\n  affiliate: false\n",
        '{"sale.relies_on_rule_144": true, "sale.relies_on_rule_144": false}',
    ):
        dup = client.post("/api/check", json={"pack": "us-rule-144", "facts_text": payload})
        assert dup.status_code == 400
        assert "duplicate key" in dup.json()["error"]


def test_check_yaml_merge_override(client):
    merged = (
        "<<: {sale.relies_on_rule_144: true, seller.affiliate: true}\nseller.affiliate: false\n"
    )
    flat = {"sale.relies_on_rule_144": True, "seller.affiliate": False}
    actual = client.post("/api/check", json={"pack": "us-rule-144", "facts_text": merged})
    expected = client.post("/api/check", json={"pack": "us-rule-144", "facts": flat})
    assert actual.status_code == expected.status_code == 200, actual.text
    for field in ("inputs", "verdict", "findings", "unapproved_rules"):
        assert actual.json()["record"][field] == expected.json()["record"][field]
    no_paths(actual)


def test_check_input_errors(client):
    r = client.post("/api/check", json={"pack": "us-rule-144", "facts": {"no.such.fact": 1}})
    assert r.status_code == 400 and "no.such.fact" in r.json()["error"]
    r = client.post("/api/check", json={"pack": "us-rule-144", "facts_text": "[1, 2]"})
    assert r.status_code == 400
    r = client.post("/api/check", json={"pack": "us-rule-144", "facts_text": "a: [unclosed"})
    assert r.status_code == 400
    r = client.post(
        "/api/check", json={"pack": "us-rule-144", "facts_text": "some.fact: 2026-02-30\n"}
    )
    assert r.status_code == 400
    r = client.post(
        "/api/check", content=b"pack=us-rule-144", headers={"content-type": "text/plain"}
    )
    assert r.status_code == 415  # JSON only: a cross-site form post cannot reach it
    big = "x: " + "a" * (600 * 1024)
    r = client.post("/api/check", json={"pack": "us-rule-144", "facts_text": big})
    assert r.status_code == 413


def test_check_deeply_nested_facts_are_a_400_not_a_500(client):
    deep_text = "a: " + "[" * 5000 + "]" * 5000
    r = client.post("/api/check", json={"pack": "us-rule-144", "facts_text": deep_text})
    assert r.status_code == 400 and "nested too deeply" in r.json()["error"]

    nested_facts = '{"pack": "us-rule-144", "facts": ' + '{"a": ' * 5000 + "1" + "}" * 5000 + "}"
    r = client.post(
        "/api/check", content=nested_facts, headers={"content-type": "application/json"}
    )
    assert r.status_code == 400 and "nested too deeply" in r.json()["error"]

    deep_body = '{"facts": ' + "[" * 100000 + "]" * 100000 + "}"
    r = client.post("/api/check", content=deep_body, headers={"content-type": "application/json"})
    assert r.status_code == 400 and "nested too deeply" in r.json()["error"]


def test_check_lone_surrogate_facts_text_is_a_400_not_a_500(client):
    # Raw JSON text, so the \ud800 escape reaches the server unchanged:
    # json.loads keeps the lone surrogate in the str, and measuring the
    # size of facts_text must not blow up trying to encode it as UTF-8.
    body = '{"pack": "us-rule-144", "facts_text": "a: \\ud800"}'
    r = client.post("/api/check", content=body, headers={"content-type": "application/json"})
    assert r.status_code == 400 and "surrogate" in r.json()["error"]
    no_paths(r)


def test_mcp_view_is_a_real_call(client):
    r = client.get("/api/mcp")
    m = r.json()
    assert {t["name"] for t in m["tools"]} == {
        "check_action",
        "describe_facts",
        "explain_rule",
        "list_packs",
        "lint_pack",
    }
    assert all(t["annotations"]["read_only_hint"] for t in m["tools"])
    assert m["example"]["result"]["verdict"] == "violation"
    no_paths(r)


def test_certify_without_lean(client, monkeypatch):
    monkeypatch.setattr(
        lean_jobs, "lean_status", lambda: {"available": False, "how_to_enable": ["install elan"]}
    )
    s = STEPS[0]
    r = client.post("/api/certify", json={"pack": s.pack, "facts": s.facts()})
    assert r.status_code == 409 and r.json()["lean"]["how_to_enable"]


def test_unknown_api_and_job(client):
    assert client.get("/api/nope").status_code == 404
    assert client.get("/api/jobs/999999").status_code == 404


@pytest.mark.skipif(not lean_jobs.lean_status()["available"], reason="Lean (lake) not installed")
def test_certify_job_with_lean(client):
    import time

    s = STEPS[0]
    r = client.post(
        "/api/certify", json={"pack": s.pack, "facts": s.facts(), "require_approved": False}
    )
    assert r.status_code == 202
    job = r.json()
    deadline = time.time() + 900
    while job["state"] not in ("done", "error") and time.time() < deadline:
        time.sleep(0.5)
        job = client.get(f"/api/jobs/{job['id']}").json()
    assert job["state"] == "done", job
    assert job["result"]["passed"] is True
    assert job["result"]["expected"]["verdict"] == "violation"
    assert "theorem certified" in job["result"]["certificate_source"]
    assert ROOT not in json.dumps(job) and HOME not in json.dumps(job)
