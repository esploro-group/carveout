from pathlib import Path

import pytest
import yaml

from carveout.dsl import PackError, load_pack, pack_from_data
from carveout.lint import blocking_issues, lint_pack, static_issues
from carveout.provenance import text_sha256

from .conftest import FIXTURE_CORPUS, make_pack, provision, rule

MARKED_TEXT = "Firms must do X unless the client is a professional, except as provided in (b)."


def codes(issues):
    return sorted(i.code for i in issues)


def marker_pack(exceptions):
    provs = [
        provision(
            "t:1",
            MARKED_TEXT,
            markers=[
                ("m1", "unless", "unless the client is a professional"),
                ("m2", "cross_ref_exception", "except as provided in (b)"),
            ],
        ),
        provision("t:2"),
    ]
    return make_pack([rule(exceptions=exceptions)], provisions=provs)


def test_clean_pack_has_no_issues():
    assert lint_pack(make_pack([rule()])) == []


# --------------------------------------------------------------------------- L1


def test_l1_unhandled_markers():
    issues = static_issues(marker_pack([]))
    assert codes(issues) == ["L1", "L1"]
    msg = str(issues[0])
    assert "r1" in msg and "[L1]" in msg and "t:1#m1" in msg and "unless" in msg


def test_l1_all_markers_handled():
    p = marker_pack(
        [
            {"id": "pro", "handles": ["t:1#m1"], "status": "encoded", "when": "c"},
            {
                "id": "xref",
                "handles": ["t:1#m2"],
                "status": "marked",
                "reason": "para (b) not encoded",
            },
        ]
    )
    assert static_issues(p) == []


def test_l1_partially_handled():
    p = marker_pack([{"id": "pro", "handles": ["t:1#m1"], "status": "encoded", "when": "c"}])
    issues = static_issues(p)
    assert codes(issues) == ["L1"] and "t:1#m2" in issues[0].message


def test_l1_covers_markers_of_exception_cites():
    """A provision cited only by an exception still has its markers checked (all_cites)."""
    provs = [provision("t:1"), provision("t:2", MARKED_TEXT, markers=[("m1", "unless", "unless")])]
    p = make_pack(
        [rule(exceptions=[{"id": "e", "cites": ["t:2"], "status": "encoded", "when": "c"}])],
        provisions=provs,
    )
    (issue,) = static_issues(p)
    assert issue.code == "L1" and "t:2#m1" in issue.message
    p = make_pack(
        [
            rule(
                exceptions=[
                    {
                        "id": "e",
                        "cites": ["t:2"],
                        "handles": ["t:2#m1"],
                        "status": "encoded",
                        "when": "c",
                    }
                ]
            )
        ],
        provisions=provs,
    )
    assert static_issues(p) == []


# --------------------------------------------------------------------------- L2


def test_l2_dangling_citation_rule_exception_scope():
    p = make_pack(
        [
            rule(
                cites=["t:nope"],
                exceptions=[{"id": "e", "cites": ["t:gone"], "status": "encoded", "when": "c"}],
            )
        ],
        scope_cites=["t:where"],
    )
    msgs = [i.message for i in static_issues(p)]
    assert any("'t:nope'" in m for m in msgs)
    assert any("'t:gone'" in m for m in msgs)
    assert any("'t:where'" in m for m in msgs)
    assert all(i.code == "L2" and i.blocking for i in static_issues(p))


def test_l2_undeclared_fact_and_bad_enum_value_and_types():
    p = make_pack(
        [
            rule(
                applies={"all": ["zzz", {"eq": ["k", "w"]}, "k", {"ge": ["a", 1]}]},
                violated={"in": ["n", ["x"]]},
                exceptions=[{"id": "e", "status": "encoded", "when": {"eq": ["a", 3]}}],
            )
        ],
        scope={"eq": ["k", "nope"]},
    )
    msgs = "\n".join(str(i) for i in static_issues(p))
    assert "fact 'zzz' is not declared" in msgs
    assert "'w' is not one of the enum values of 'k'" in msgs
    assert "only bool facts can be used bare" in msgs
    assert "ge needs an int fact" in msgs
    assert "'x' does not match int fact 'n'" in msgs
    assert "exception 'e' when: value 3 does not match bool fact 'a'" in msgs
    assert "scope: value 'nope'" in msgs


def test_l2_handles_must_resolve():
    p = marker_pack(
        [
            {
                "id": "a1",
                "handles": ["t:1#m1", "t:1#m9", "bogus", "t:none#m1", "t:2#m1"],
                "status": "encoded",
                "when": "c",
            },
            {"id": "a1", "handles": ["t:1#m2"], "status": "marked", "reason": "r"},
        ]
    )
    msgs = [i.message for i in static_issues(p) if i.code == "L2"]
    assert any("has no marker 'm9'" in m for m in msgs)
    assert any("not of the form" in m for m in msgs)
    assert any("provision 't:none' is not in the corpus" in m for m in msgs)
    assert any("'t:2' has no marker 'm1'" in m for m in msgs)
    assert any("exception id 'a1' is used 2 times" in m for m in msgs)


def test_l2_handles_provision_not_cited():
    provs = [provision("t:1"), provision("t:2", MARKED_TEXT, markers=[("m1", "unless", "unless")])]
    p = make_pack(
        [rule(exceptions=[{"id": "e", "handles": ["t:2#m1"], "status": "encoded", "when": "c"}])],
        provisions=provs,
    )
    assert "neither the rule nor the exception cites" in static_issues(p)[0].message


def test_l2_duplicate_rule_ids_and_missing_corpus(tmp_path):
    p = make_pack([rule("r1"), rule("r1")])
    assert any("defined 2 times" in i.message for i in static_issues(p))
    pk = tmp_path / "pk"
    pk.mkdir()
    (pk / "pack.yaml").write_text(
        yaml.safe_dump(
            {
                "pack": "pk",
                "version": "0",
                "title": "t",
                "corpus": ["nowhere/doc"],
                "corpus_roots": ["corpus"],
            }
        )
    )
    loaded = load_pack(pk)
    assert any("corpus doc 'nowhere/doc' not found" in i.message for i in static_issues(loaded))


def test_l2_broken_corpus_file(tmp_path):
    pk = tmp_path / "pk"
    (tmp_path / "corpus" / "src").mkdir(parents=True)
    (tmp_path / "corpus" / "src" / "doc.jsonl").write_text('{"id": "x"}\n')
    pk.mkdir()
    (pk / "pack.yaml").write_text(
        yaml.safe_dump(
            {
                "pack": "pk",
                "version": "0",
                "title": "t",
                "corpus": ["src/doc"],
                "corpus_roots": ["../corpus"],
            }
        )
    )
    assert any("corpus error" in i.message for i in static_issues(load_pack(pk)))


def test_l2_mica_art_72_dangling_citation_is_caught():
    """Audit bug f: a clause citing a provision absent from the corpus must fail lint."""
    provs = [provision("eurlex:MiCA Art 72")]
    bad = make_pack([rule(cites=["MICA_ART_72"])], provisions=provs)
    assert [i.code for i in static_issues(bad)] == ["L2"]
    good = make_pack([rule(cites=["eurlex:MiCA Art 72"])], provisions=provs)
    assert static_issues(good) == []


def test_l2_warns_on_ignored_yml_files(tmp_path):
    pk = write_pack(
        tmp_path,
        yaml.safe_dump(
            [
                {
                    "id": "r1",
                    "title": "t",
                    "cites": ["eurlex:MiCA Art 7"],
                    "applies": "a",
                    "violated": "a",
                }
            ]
        ),
        header={"corpus": ["eurlex/MiCA"]},
    )
    (pk / "exceptions").mkdir()
    (pk / "scenarios").mkdir()
    (pk / "rules" / "dir.yml").mkdir()
    ymls = [
        pk / "rules" / "extra.yml",
        pk / "exceptions" / "extra.yml",
        pk / "scenarios" / "extra.yml",
    ]
    ymls[0].write_text("- {id: extra}\n")
    ymls[1].write_text("- {id: extra}\n")
    ymls[2].write_text("- {name: extra}\n")

    p = load_pack(pk, corpus_roots=[FIXTURE_CORPUS])
    issues = lint_pack(p)
    assert [(i.code, i.severity, i.blocking) for i in issues] == [("L2", "warning", False)] * 3
    assert {i.file for i in issues} == {str(y) for y in ymls}
    msgs = "\n".join(i.message for i in issues)
    assert "'rules/extra.yml'" in msgs
    assert "'exceptions/extra.yml'" in msgs
    assert "'scenarios/extra.yml'" in msgs
    assert blocking_issues(p) == []


# --------------------------------------------------------------------------- L3


def test_l3_corpus_hash_mismatch():
    bad = provision("t:1", "Text.", sha256="f" * 64)
    p = make_pack([rule()], provisions=[bad])
    issues = static_issues(p)
    assert codes(issues) == ["L3"] and issues[0].blocking
    hidden = provision("t:1", "", sha256="f" * 64, store_text=False)
    assert static_issues(make_pack([rule()], provisions=[hidden])) == []


def test_l3_stale_review_hash():
    h = text_sha256("Some provision text.")
    ok = make_pack(
        [rule(status="approved", review={"by": "a", "at": "2026-01-01"}, cited_sha256={"t:1": h})]
    )
    assert static_issues(ok) == []
    stale = make_pack(
        [
            rule(
                status="approved",
                review={"by": "a", "at": "2026-01-01"},
                cited_sha256={"t:1": "0" * 64},
            )
        ]
    )
    issues = static_issues(stale)
    assert codes(issues) == ["L3"] and "stale" in issues[0].message
    assert not issues[0].blocking and blocking_issues(stale) == []
    extra = make_pack([rule(cited_sha256={"t:2": h})])
    assert "does not cite" in static_issues(extra)[0].message


def test_l3_approved_without_pinned_hashes():
    p = make_pack([rule(status="approved", review={"by": "a", "at": "2026-01-01"})])
    issues = static_issues(p)
    assert codes(issues) == ["L3"] and "no cited_sha256" in issues[0].message


# --------------------------------------------------------------------------- L4


@pytest.mark.parametrize("status", ["marked", "excluded"])
def test_l4_reason_required(status):
    p = make_pack([rule(exceptions=[{"id": "e", "status": status, "reason": "  "}])])
    issues = static_issues(p)
    assert codes(issues) == ["L4"] and f"is {status} but has no reason" in issues[0].message
    ok = make_pack([rule(exceptions=[{"id": "e", "status": status, "reason": "because"}])])
    assert static_issues(ok) == []


def test_l4_encoded_needs_when():
    p = make_pack([rule(exceptions=[{"id": "e", "status": "encoded"}])])
    assert "encoded but has no 'when'" in static_issues(p)[0].message


def test_l4_approved_needs_review_metadata():
    h = text_sha256("Some provision text.")
    p = make_pack([rule(status="approved", cited_sha256={"t:1": h})])
    issues = static_issues(p)
    assert codes(issues) == ["L4"] and "review.by" in issues[0].message


# --------------------------------------------------------------------------- L5


def scen(name, facts, verdict, findings=None, require_approved=False):
    return {
        "name": name,
        "facts": facts,
        "require_approved": require_approved,
        "expect": {"verdict": verdict, "findings": findings or {}},
    }


def test_l5_passing_and_failing_scenarios():
    p = make_pack(
        [rule()],
        scenarios=[
            scen("ok", {"a": True, "b": True}, "violation", {"r1": "violation"}),
            scen("wrong verdict", {"a": True, "b": False}, "violation"),
            scen("wrong findings", {"a": True}, "escalate", {"r1": "violation"}),
            scen("bad facts", {"zzz": True}, "compliant"),
        ],
    )
    issues = lint_pack(p)
    assert [i.rule_id for i in issues] == ["wrong verdict", "wrong findings", "bad facts"]
    assert all(i.code == "L5" for i in issues)
    assert "verdict 'compliant', expected 'violation'" in issues[0].message
    assert "findings differ" in issues[1].message
    assert "scenario facts invalid" in issues[2].message
    assert lint_pack(p, scenarios=False) == []


def test_l5_reports_blocked_pack():
    p = make_pack([rule(cites=["t:none"])], scenarios=[scen("s", {}, "escalate")])
    assert any(i.code == "L5" and "blocking" in i.message for i in lint_pack(p))


# --------------------------------------------------------------------------- parse errors


def write_pack(root: Path, rules_yaml: str, header: dict | None = None) -> Path:
    pk = root / "pk"
    (pk / "rules").mkdir(parents=True)
    h = {"pack": "pk", "version": "0", "title": "t", "facts": {"a": {"type": "bool"}}}
    h.update(header or {})
    (pk / "pack.yaml").write_text(yaml.safe_dump(h))
    (pk / "rules" / "r.yaml").write_text(rules_yaml)
    return pk


@pytest.mark.parametrize(
    "rules_yaml,needle",
    [
        (
            "- {id: r1, title: t, cites: [x], applies: a, violated: {bogus: a}}",
            "unknown condition operator",
        ),
        ("- {id: r1, title: t, cites: [x], applies: a, violated: a, exeptions: []}", "exeptions"),
        ("- {id: r1, title: t, cites: [], applies: a, violated: a}", "cites"),
        ("- {id: r1, title: t, cites: [x], applies: a}", "violated"),
        ("- {id: r1, title: t, cites: [x], applies: a, violated: a, status: final}", "status"),
        (
            "- {id: r1, title: t, cites: [x], applies: a, violated: a, "
            "exceptions: [{id: e, status: maybe}]}",
            "status",
        ),
        ("- {id: r1, title: t, cites: [x], applies: ~, violated: a}", "applies"),
        ("[: bad yaml", "invalid YAML"),
        ("just a string", "expected a list"),
    ],
)
def test_parse_errors_name_file_and_rule(tmp_path, rules_yaml, needle):
    pk = write_pack(tmp_path, rules_yaml)
    with pytest.raises(PackError) as e:
        load_pack(pk)
    assert needle in str(e.value)
    assert "r.yaml" in str(e.value)


def test_header_errors(tmp_path):
    with pytest.raises(PackError, match=r"no pack\.yaml"):
        load_pack(tmp_path)
    (tmp_path / "pack.yaml").write_text("- not a mapping")
    with pytest.raises(PackError, match="must be a mapping"):
        load_pack(tmp_path)
    for bad in (
        {"facts": {"k": {"type": "enum"}}},
        {"facts": {"k": {"type": "bool", "values": ["x"]}}},
        {"facts": {"k": {"type": "enum", "values": ["x", "x"]}}},
        {"surprise": 1},
    ):
        with pytest.raises(PackError):
            pack_from_data({"pack": "p", "version": "0", "title": "t", **bad})
