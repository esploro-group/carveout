"""Acceptance scenarios for review records (carveout discussion #57).

Formatting-only changes should preserve review if the record uses canonical
content. That case is documented here, not asserted while the format is open.
"""

from typing import Any

import pytest

from carveout.engine import effective_status, stale_cites
from carveout.model import Pack

from .conftest import make_pack, provision, rule

TEXT = provision("t:1", "Synthetic provision. A reviewed exception may affect this rule.")
MISSING_REVIEW_BINDING = (
    "https://github.com/esploro-group/carveout/discussions/57: "
    "review is not yet bound to the rule's reading"
)


class ReviewStatusMismatch(AssertionError):
    """Only a mismatch of effective review states can trigger the expected failure."""


review_record_pending = pytest.mark.xfail(
    strict=True, raises=ReviewStatusMismatch, reason=MISSING_REVIEW_BINDING
)


def _exception(status: str) -> dict[str, Any]:
    return {
        "id": "route",
        "status": status,
        "when": "c",
        "reason": "Synthetic route for review-record acceptance scenarios.",
    }


def _approved(rid: str, exception: dict[str, Any]) -> dict[str, Any]:
    # Seed the agreed review record here, against the original reading, when
    # its format lands. Copy that original record unchanged to edited packs.
    return rule(
        rid,
        status="approved",
        review={"by": "test-reviewer", "at": "2026-12-01"},
        cited_sha256={"t:1": TEXT.sha256},
        exceptions=[exception],
    )


def _statuses(pack: Pack) -> dict[str, str]:
    for r in pack.rules:
        assert r.status == "approved"
        assert r.cited_sha256 == {"t:1": TEXT.sha256}
        assert stale_cites(pack, r) == []
    return {r.id: effective_status(pack, r) for r in pack.rules}


def _expect(actual: object, expected: object) -> None:
    if actual != expected:
        raise ReviewStatusMismatch(f"effective review states: {actual!r}; expected {expected!r}")


@review_record_pending
def test_changed_reading_drops_review_with_cited_text_unchanged():
    before = make_pack([_approved("r1", _exception("marked"))], provisions=[TEXT])
    after = make_pack([_approved("r1", _exception("encoded"))], provisions=[TEXT])

    assert before.rules[0].exceptions[0].status == "marked"
    assert after.rules[0].exceptions[0].status == "encoded"
    _expect((_statuses(before)["r1"], _statuses(after)["r1"]), ("approved", "draft"))


@review_record_pending
def test_editing_another_rule_drops_only_that_rules_review():
    unchanged = _approved("r1", _exception("marked"))
    before = make_pack([unchanged, _approved("r2", _exception("marked"))], provisions=[TEXT])
    after = make_pack([unchanged, _approved("r2", _exception("encoded"))], provisions=[TEXT])

    assert before.rules[0] == after.rules[0]
    assert before.rules[1].exceptions[0].status != after.rules[1].exceptions[0].status
    _expect(
        (_statuses(before), _statuses(after)),
        ({"r1": "approved", "r2": "approved"}, {"r1": "approved", "r2": "draft"}),
    )


@review_record_pending
def test_reverting_to_original_reading_matches_review_again():
    original = _approved("r1", _exception("marked"))
    before = make_pack([original], provisions=[TEXT])
    edited = make_pack([_approved("r1", _exception("encoded"))], provisions=[TEXT])
    reverted = make_pack([original], provisions=[TEXT])

    assert reverted.rules[0] == before.rules[0]
    assert before.rules[0].exceptions[0].status != edited.rules[0].exceptions[0].status
    _expect(
        tuple(_statuses(p)["r1"] for p in (before, edited, reverted)),
        ("approved", "draft", "approved"),
    )


@review_record_pending
def test_changing_shared_exception_drops_review_of_unchanged_rule_entry():
    unchanged = _approved("r1", {"use": "route"})
    before = make_pack([unchanged], provisions=[TEXT], shared_exceptions=[_exception("marked")])
    after = make_pack([unchanged], provisions=[TEXT], shared_exceptions=[_exception("encoded")])

    assert before.rules[0].exceptions[0].shared == after.rules[0].exceptions[0].shared == "route"
    assert before.rules[0].exceptions[0].status != after.rules[0].exceptions[0].status
    _expect((_statuses(before)["r1"], _statuses(after)["r1"]), ("approved", "draft"))
