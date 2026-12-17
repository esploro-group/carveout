from collections import Counter
from types import SimpleNamespace

import pytest

from carveout import sensitivity as bs


@pytest.mark.parametrize(
    ("before", "after", "keys"),
    [
        ("compliant", "violation", ["reversal"]),
        ("violation", "compliant", ["reversal"]),
        ("escalate", "not_applicable", ["scope", "from_review"]),
        ("not_applicable", "escalate", ["scope", "to_review"]),
        ("violation", "escalate", ["to_review"]),
        ("escalate", "compliant", ["from_review"]),
        ("not_applicable", "violation", ["scope"]),
    ],
)
def test_transition_types(before, after, keys):
    counts = Counter()
    bs.tally(counts, before, after)
    assert counts == Counter(["tested", "changed", *keys])


def test_coverage_and_modes(monkeypatch):
    facts = {"x": True, "y": False, "numeric": 1, "unknown": None}
    pack = SimpleNamespace(
        scenarios=[
            SimpleNamespace(
                name="example",
                facts=facts,
                require_approved=mode,
                expect=SimpleNamespace(verdict="escalate" if mode else "compliant"),
            )
            for mode in [True, False, False]
        ]
    )

    def check(pack, values, require_approved):
        assert values["numeric"] == 1 and values["unknown"] is None
        assert values["x"] or not values["y"]
        answer = "escalate" if require_approved else "compliant"
        return SimpleNamespace(
            verdict=SimpleNamespace(value=answer if values["x"] else "violation")
        )

    monkeypatch.setattr(bs, "check", check)
    assert list(bs.boolean_rows(pack)) == [
        (True, "x", 1, 1, 0, 0, 0, 1),
        (True, "y", 1, 0, 0, 0, 0, 0),
        (False, "x", 2, 2, 2, 0, 0, 0),
        (False, "y", 2, 0, 0, 0, 0, 0),
    ]
    assert facts["x"] is True and facts["y"] is False
    pack.scenarios[0].expect.verdict = "compliant"
    with pytest.raises(ValueError, match="expected compliant"):
        list(bs.boolean_rows(pack))
