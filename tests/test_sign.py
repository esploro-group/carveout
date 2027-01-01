"""Signed decision records: `carveout.provenance.{sign_record,verify_signature}`,
`Decision.sign`, `carveout check --sign` and `carveout verify` (issue #43).

Signing needs the `sign` extra (`cryptography`); every test here is skipped without it, as
`tests/test_ui.py` does for the `ui` extra.
"""

from __future__ import annotations

import json
import os
import stat
import sys

import pytest
from typer.testing import CliRunner

from carveout.cli import app
from carveout.engine import check
from carveout.provenance import (
    Signature,
    SigningUnavailable,
    generate_signing_key,
    sign_record,
    verify_signature,
    write_signing_keypair,
)

from .conftest import make_pack, rule
from .integration_support import RULE_144_FACTS

pytest.importorskip("cryptography")

runner = CliRunner()


def _signed_decision():
    """A decision plus a fresh keypair: ``(decision, private_key_hex, public_key_hex)``."""
    pack = make_pack([rule()])
    decision = check(pack, {"a": True, "b": True})
    key_hex, pub_hex = generate_signing_key()
    return decision, key_hex, pub_hex


# --------------------------------------------------------------------------- provenance.sign_record


def test_generate_signing_key_is_two_distinct_32_byte_hex_keys():
    priv, pub = generate_signing_key()
    assert len(priv) == len(pub) == 64
    assert bytes.fromhex(priv) and bytes.fromhex(pub)  # valid hex
    assert priv != pub
    other_priv, other_pub = generate_signing_key()
    assert {priv, pub}.isdisjoint({other_priv, other_pub})  # fresh every time


def test_sign_record_round_trips():
    decision, key_hex, pub_hex = _signed_decision()
    record = decision.to_record()
    signature = sign_record(record, key_hex)
    assert signature.algorithm == "ed25519"
    assert signature.decision_id == record["decision_id"]
    assert verify_signature(record, signature, pub_hex)


def test_signature_to_dict_and_from_dict_round_trip():
    decision, key_hex, _ = _signed_decision()
    signature = sign_record(decision.to_record(), key_hex)
    again = Signature.from_dict(json.loads(json.dumps(signature.to_dict())))
    assert again == signature


@pytest.mark.parametrize(
    "mutate",
    [
        lambda rec: {**rec, "verdict": "compliant"},
        lambda rec: {**rec, "decided_at": "2099-01-01T00:00:00Z"},  # not covered by decision_id
        lambda rec: {**rec, "inputs": {**rec["inputs"], "a": False}},
        lambda rec: {**rec, "reasons": [*rec["reasons"], "extra"]},
    ],
)
def test_verify_signature_fails_on_any_tamper(mutate):
    decision, key_hex, pub_hex = _signed_decision()
    record = decision.to_record()
    signature = sign_record(record, key_hex)
    assert verify_signature(record, signature, pub_hex)  # the untouched record still verifies
    assert not verify_signature(mutate(record), signature, pub_hex)


def test_verify_signature_fails_when_resigned_with_a_different_key():
    """The forgery the trusted key exists to stop: edit the record, sign it again with a fresh
    key of your own. The forged signature is internally consistent (valid under the key it
    carries) but must fail against the signer's trusted public key."""
    decision, key_hex, pub_hex = _signed_decision()
    record = decision.to_record()
    assert verify_signature(record, sign_record(record, key_hex), pub_hex)

    edited = {**record, "verdict": "compliant"}
    attacker_key, attacker_pub = generate_signing_key()
    forged = sign_record(edited, attacker_key)
    assert verify_signature(edited, forged, attacker_pub)  # self-consistent...
    assert not verify_signature(edited, forged, pub_hex)  # ...but not by the trusted key
    # Re-signing the untouched record with another key fails too: it binds the signer.
    assert not verify_signature(record, sign_record(record, attacker_key), pub_hex)


def test_verify_signature_fails_when_embedded_key_is_swapped():
    """Relabelling a real signature with someone else's key gets nowhere, under either key."""
    decision, key_hex, pub_hex = _signed_decision()
    record = decision.to_record()
    signature = sign_record(record, key_hex)
    _, other_pub = generate_signing_key()
    relabelled = Signature(**{**signature.__dict__, "public_key": other_pub})
    assert not verify_signature(record, relabelled, pub_hex)  # embedded key != trusted key
    assert not verify_signature(record, relabelled, other_pub)  # bytes not made by other_pub


def test_verify_signature_accepts_raw_bytes_or_any_case_hex_trusted_key():
    decision, key_hex, pub_hex = _signed_decision()
    record = decision.to_record()
    signature = sign_record(record, key_hex)
    assert verify_signature(record, signature, bytes.fromhex(pub_hex))
    assert verify_signature(record, signature, f"  {pub_hex.upper()}\n")


def test_verify_signature_rejects_malformed_trusted_key():
    decision, key_hex, _ = _signed_decision()
    record = decision.to_record()
    signature = sign_record(record, key_hex)
    with pytest.raises(ValueError, match="public key"):
        verify_signature(record, signature, "zz")
    with pytest.raises(ValueError, match="32 bytes"):
        verify_signature(record, signature, b"short")


def test_verify_signature_rejects_unknown_algorithm():
    decision, key_hex, pub_hex = _signed_decision()
    record = decision.to_record()
    signature = sign_record(record, key_hex)
    forged = Signature(**{**signature.__dict__, "algorithm": "not-a-real-algorithm"})
    assert not verify_signature(record, forged, pub_hex)


def test_verify_signature_rejects_malformed_key_or_signature():
    decision, key_hex, pub_hex = _signed_decision()
    record = decision.to_record()
    signature = sign_record(record, key_hex)
    bad_key = Signature(**{**signature.__dict__, "public_key": "zz"})
    bad_sig = Signature(**{**signature.__dict__, "signature": "zz"})
    assert not verify_signature(record, bad_key, pub_hex)
    assert not verify_signature(record, bad_sig, pub_hex)


def test_sign_record_rejects_malformed_key():
    decision, _, _ = _signed_decision()
    with pytest.raises(ValueError, match="hex characters"):
        sign_record(decision.to_record(), "not valid hex")
    with pytest.raises(ValueError, match="32 bytes"):
        sign_record(decision.to_record(), "ab")  # valid hex, but only 1 byte


def test_signature_from_dict_requires_every_field():
    with pytest.raises(ValueError, match="missing"):
        Signature.from_dict({"algorithm": "ed25519"})


def test_write_signing_keypair_writes_hex_files(tmp_path):
    priv_path, pub_path = tmp_path / "k.key", tmp_path / "k.pub"
    pub_hex = write_signing_keypair(priv_path, pub_path)
    assert pub_path.read_text().strip() == pub_hex
    priv_hex = priv_path.read_text().strip()
    assert len(priv_hex) == 64 and len(pub_hex) == 64
    # The written private key actually signs for the written public key.
    decision, _, _ = _signed_decision()
    record = decision.to_record()
    signature = sign_record(record, priv_hex)
    assert signature.public_key == pub_hex
    assert verify_signature(record, signature, pub_hex)


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX permissions")
def test_write_signing_keypair_private_key_is_0600(tmp_path):
    old_umask = os.umask(0o022)
    try:
        write_signing_keypair(tmp_path / "k.key", tmp_path / "k.pub")
    finally:
        os.umask(old_umask)
    assert stat.S_IMODE((tmp_path / "k.key").stat().st_mode) == 0o600


def test_write_signing_keypair_never_overwrites(tmp_path):
    priv_path, pub_path = tmp_path / "k.key", tmp_path / "k.pub"
    write_signing_keypair(priv_path, pub_path)
    before = priv_path.read_text()
    with pytest.raises(FileExistsError):
        write_signing_keypair(priv_path, tmp_path / "other.pub")
    with pytest.raises(FileExistsError):
        write_signing_keypair(tmp_path / "other.key", pub_path)
    assert priv_path.read_text() == before
    assert not (tmp_path / "other.key").exists() and not (tmp_path / "other.pub").exists()


# --------------------------------------------------------------------------- engine.Decision.sign


def test_decision_sign_matches_provenance_sign_record():
    decision, key_hex, pub_hex = _signed_decision()
    via_decision = decision.sign(key_hex)
    via_provenance = sign_record(decision.to_record(), key_hex)
    assert via_decision == via_provenance
    assert verify_signature(decision.to_record(), via_decision, pub_hex)


def test_decision_sign_is_opt_in_check_never_signs_by_default():
    pack = make_pack([rule()])
    decision = check(pack, {"a": True, "b": True})
    assert "signature" not in decision.to_record()


# ------------------------------------------------------------------------- CLI: keygen/sign/verify


def test_cli_keygen_writes_keypair(tmp_path):
    out = tmp_path / "audit"
    r = runner.invoke(app, ["keygen", str(out)])
    assert r.exit_code == 0, r.output
    assert (tmp_path / "audit.key").is_file() and (tmp_path / "audit.pub").is_file()
    assert (tmp_path / "audit.pub").read_text().strip() in r.output

    r_json = runner.invoke(app, ["keygen", str(tmp_path / "audit2"), "--json"])
    assert r_json.exit_code == 0, r_json.output
    out_data = json.loads(r_json.stdout)
    assert out_data["public_key"] == (tmp_path / "audit2.pub").read_text().strip()


def _write_facts(tmp_path, facts):
    path = tmp_path / "facts.json"
    path.write_text(json.dumps(facts))
    return str(path)


def test_cli_check_sign_and_verify_round_trip(tmp_path):
    keygen = runner.invoke(app, ["keygen", str(tmp_path / "k")])
    assert keygen.exit_code == 0, keygen.output
    facts = _write_facts(tmp_path, RULE_144_FACTS)
    record_path = tmp_path / "decision.json"
    sig_path = tmp_path / "decision.sig.json"

    r = runner.invoke(
        app,
        [
            "check",
            "us-rule-144",
            "-f",
            facts,
            "--no-require-approved",
            "--sign",
            str(tmp_path / "k.key"),
            "--sign-out",
            str(sig_path),
            "--json",
        ],
    )
    assert r.exit_code == 3, r.output  # violation
    record_path.write_text(r.stdout)
    assert json.loads(sig_path.read_text())["algorithm"] == "ed25519"

    pub_file = str(tmp_path / "k.pub")
    pub_hex = (tmp_path / "k.pub").read_text().strip()

    ok = runner.invoke(app, ["verify", str(record_path), str(sig_path), "--public-key", pub_file])
    assert ok.exit_code == 0, ok.output
    assert "verify: PASSED" in ok.output

    # The trusted key may also be given as its hex.
    ok_json = runner.invoke(
        app, ["verify", str(record_path), str(sig_path), "--public-key", pub_hex, "--json"]
    )
    assert ok_json.exit_code == 0
    assert json.loads(ok_json.stdout) == {
        "ok": True,
        "decision_id_ok": True,
        "signature_ok": True,
        "decision_id": json.loads(record_path.read_text())["decision_id"],
        "signed_decision_id": json.loads(record_path.read_text())["decision_id"],
        "public_key": pub_hex,
    }

    tampered = {**json.loads(record_path.read_text()), "verdict": "compliant"}
    tampered_path = tmp_path / "tampered.json"
    tampered_path.write_text(json.dumps(tampered))
    bad = runner.invoke(
        app, ["verify", str(tampered_path), str(sig_path), "--public-key", pub_file]
    )
    assert bad.exit_code == 1, bad.output
    assert "verify: FAILED" in bad.output


def test_cli_verify_fails_when_resigned_with_a_different_key(tmp_path):
    """Edit the record, recompute decision_id so it is self-consistent, re-sign with a fresh
    key: `verify` against the original signer's public key must still fail."""
    from carveout.provenance import decision_id

    write_signing_keypair(tmp_path / "real.key", tmp_path / "real.pub")
    facts = _write_facts(tmp_path, RULE_144_FACTS)
    r = runner.invoke(app, ["check", "us-rule-144", "-f", facts, "--no-require-approved", "--json"])
    edited = {**json.loads(r.stdout), "verdict": "compliant"}
    edited["decision_id"] = decision_id(edited)
    record_path = tmp_path / "edited.json"
    record_path.write_text(json.dumps(edited))
    attacker_key, attacker_pub = generate_signing_key()
    sig_path = tmp_path / "forged.sig.json"
    sig_path.write_text(json.dumps(sign_record(edited, attacker_key).to_dict()))

    forged = runner.invoke(
        app,
        ["verify", str(record_path), str(sig_path), "--public-key", str(tmp_path / "real.pub")],
    )
    assert forged.exit_code == 1, forged.output
    assert "decision_id: OK" in forged.output  # the edit is internally consistent...
    assert "signature:   INVALID" in forged.output  # ...but not signed by the trusted key
    assert "verify: FAILED" in forged.output
    # Against the attacker's own key it verifies, which is why that key cannot be the default.
    self_signed = runner.invoke(
        app, ["verify", str(record_path), str(sig_path), "--public-key", attacker_pub]
    )
    assert self_signed.exit_code == 0, self_signed.output


def _signed_files(tmp_path):
    write_signing_keypair(tmp_path / "k.key", tmp_path / "k.pub")
    decision, _, _ = _signed_decision()
    record = decision.to_record()
    signature = sign_record(record, (tmp_path / "k.key").read_text())
    (tmp_path / "r.json").write_text(json.dumps(record))
    (tmp_path / "s.json").write_text(json.dumps(signature.to_dict()))
    return str(tmp_path / "r.json"), str(tmp_path / "s.json")


def test_cli_verify_without_public_key_is_a_usage_error(tmp_path):
    record_path, sig_path = _signed_files(tmp_path)
    r = runner.invoke(app, ["verify", record_path, sig_path])
    assert r.exit_code == 2, r.output
    assert "--public-key" in r.output
    r_json = runner.invoke(app, ["verify", record_path, sig_path, "--json"])
    assert r_json.exit_code == 2
    assert json.loads(r_json.stdout)["error"]["type"] == "usage"


def test_cli_verify_rejects_unreadable_or_malformed_public_key(tmp_path):
    record_path, sig_path = _signed_files(tmp_path)
    for bad in ("not-hex-and-not-a-file.pub", "ab" * 16):
        r = runner.invoke(app, ["verify", record_path, sig_path, "--public-key", bad, "--json"])
        assert r.exit_code == 2, r.output
        assert json.loads(r.stdout)["error"]["type"] == "usage"


def test_cli_keygen_refuses_to_overwrite(tmp_path):
    assert runner.invoke(app, ["keygen", str(tmp_path / "k")]).exit_code == 0
    before = (tmp_path / "k.key").read_text()
    r = runner.invoke(app, ["keygen", str(tmp_path / "k"), "--json"])
    assert r.exit_code == 1, r.output
    assert json.loads(r.stdout)["error"]["type"] == "sign_error"
    assert (tmp_path / "k.key").read_text() == before


def test_cli_check_sign_needs_sign_out():
    r = runner.invoke(
        app,
        ["check", "us-rule-144", "-f", "-", "--sign", "k.key"],
        input=json.dumps(RULE_144_FACTS),
    )
    assert r.exit_code == 2, r.output
    assert "--sign-out" in r.output


def test_cli_check_sign_out_needs_sign(tmp_path):
    out = tmp_path / "out.sig.json"
    r = runner.invoke(
        app,
        ["check", "us-rule-144", "-f", "-", "--sign-out", str(out)],
        input=json.dumps(RULE_144_FACTS),
    )
    assert r.exit_code == 2, r.output
    assert "--sign" in r.output
    assert not out.exists()

    r_json = runner.invoke(
        app,
        ["check", "us-rule-144", "-f", "-", "--sign-out", str(out), "--json"],
        input=json.dumps(RULE_144_FACTS),
    )
    assert r_json.exit_code == 2, r_json.output
    assert json.loads(r_json.stdout)["error"]["type"] == "usage"
    assert not out.exists()


def test_cli_check_sign_out_refuses_to_overwrite_signing_key(tmp_path):
    assert runner.invoke(app, ["keygen", str(tmp_path / "k")]).exit_code == 0
    key = tmp_path / "k.key"
    before = key.read_text()
    r = runner.invoke(
        app,
        [
            "check",
            "us-rule-144",
            "-f",
            "-",
            "--no-require-approved",
            "--sign",
            str(key),
            "--sign-out",
            str(key),
            "--json",
        ],
        input=json.dumps(RULE_144_FACTS),
    )
    assert r.exit_code == 2, r.output
    assert json.loads(r.stdout)["error"]["type"] == "usage"
    assert key.read_text() == before


def test_cli_check_sign_out_refuses_to_overwrite_facts_file(tmp_path):
    assert runner.invoke(app, ["keygen", str(tmp_path / "k")]).exit_code == 0
    facts = tmp_path / "facts.json"
    facts.write_text(json.dumps(RULE_144_FACTS))
    before = facts.read_text()
    r = runner.invoke(
        app,
        [
            "check",
            "us-rule-144",
            "-f",
            str(facts),
            "--no-require-approved",
            "--sign",
            str(tmp_path / "k.key"),
            "--sign-out",
            str(facts),
            "--json",
        ],
    )
    assert r.exit_code == 2, r.output
    assert json.loads(r.stdout)["error"]["type"] == "usage"
    assert facts.read_text() == before


def test_cli_check_sign_out_refuses_to_overwrite_approvals_file(tmp_path):
    from .test_approvals import _write_rule_144_overlay

    assert runner.invoke(app, ["keygen", str(tmp_path / "k")]).exit_code == 0
    approvals = _write_rule_144_overlay(tmp_path)
    before = approvals.read_bytes()
    r = runner.invoke(
        app,
        [
            "check",
            "us-rule-144",
            "-f",
            "-",
            "--approvals",
            str(approvals),
            "--sign",
            str(tmp_path / "k.key"),
            "--sign-out",
            str(approvals),
            "--json",
        ],
        input=json.dumps(RULE_144_FACTS),
    )
    assert r.exit_code == 2, r.output
    assert json.loads(r.stdout)["error"]["type"] == "usage"
    assert approvals.read_bytes() == before


def test_cli_check_sign_missing_key_file_errors(tmp_path):
    r = runner.invoke(
        app,
        [
            "check",
            "us-rule-144",
            "-f",
            "-",
            "--no-require-approved",
            "--sign",
            str(tmp_path / "no-such.key"),
            "--sign-out",
            str(tmp_path / "out.sig.json"),
            "--json",
        ],
        input=json.dumps(RULE_144_FACTS),
    )
    assert r.exit_code == 1, r.output
    assert json.loads(r.stdout)["error"]["type"] == "sign_error"


def test_cli_check_sign_non_utf8_key_errors_as_json(tmp_path):
    key = tmp_path / "bad.key"
    key.write_bytes(b"\xff\xfe" * 16)
    r = runner.invoke(
        app,
        [
            "check",
            "us-rule-144",
            "-f",
            "-",
            "--no-require-approved",
            "--sign",
            str(key),
            "--sign-out",
            str(tmp_path / "out.sig.json"),
            "--json",
        ],
        input=json.dumps(RULE_144_FACTS),
    )
    assert r.exit_code == 1, r.output
    assert json.loads(r.stdout)["error"]["type"] == "sign_error"
    assert "Traceback" not in r.output


def test_cli_verify_rejects_non_object_record(tmp_path):
    record_path = tmp_path / "r.json"
    record_path.write_text("[1, 2, 3]")
    sig_path = tmp_path / "s.json"
    sig_path.write_text(json.dumps(Signature("ed25519", "00" * 32, "00" * 64, "x").to_dict()))
    r = runner.invoke(
        app, ["verify", str(record_path), str(sig_path), "--public-key", "00" * 32, "--json"]
    )
    assert r.exit_code == 1
    assert json.loads(r.stdout)["error"]["type"] == "invalid_record"


def test_cli_verify_rejects_record_with_lone_surrogate(tmp_path):
    write_signing_keypair(tmp_path / "k.key", tmp_path / "k.pub")
    decision, _, _ = _signed_decision()
    record = decision.to_record()
    signature = sign_record(record, (tmp_path / "k.key").read_text())
    record["inputs"] = {**record["inputs"], "x": "\ud800"}
    record_path = tmp_path / "bad.json"
    record_path.write_text(json.dumps(record), encoding="utf-8")
    sig_path = tmp_path / "s.json"
    sig_path.write_text(json.dumps(signature.to_dict()), encoding="utf-8")
    pub_path = str(tmp_path / "k.pub")

    r_json = runner.invoke(
        app, ["verify", str(record_path), str(sig_path), "--public-key", pub_path, "--json"]
    )
    assert r_json.exit_code == 1, r_json.output
    assert json.loads(r_json.stdout)["error"]["type"] == "invalid_record"

    r_text = runner.invoke(
        app, ["verify", str(record_path), str(sig_path), "--public-key", pub_path]
    )
    assert r_text.exit_code == 1, r_text.output
    assert "Traceback" not in r_text.output
    assert "UnicodeEncodeError" not in r_text.output


def test_cli_verify_rejects_malformed_signature_file(tmp_path):
    facts = _write_facts(tmp_path, RULE_144_FACTS)
    record = runner.invoke(
        app, ["check", "us-rule-144", "-f", facts, "--no-require-approved", "--json"]
    )
    record_path = tmp_path / "decision.json"
    record_path.write_text(record.stdout)
    sig_path = tmp_path / "bad-sig.json"
    sig_path.write_text(json.dumps({"algorithm": "ed25519"}))  # missing fields
    r = runner.invoke(
        app, ["verify", str(record_path), str(sig_path), "--public-key", "00" * 32, "--json"]
    )
    assert r.exit_code == 1
    assert json.loads(r.stdout)["error"]["type"] == "invalid_signature"


def test_signing_unavailable_is_a_runtime_error():
    assert issubclass(SigningUnavailable, RuntimeError)


def test_without_cryptography_every_entry_point_raises_signing_unavailable(monkeypatch):
    """The base install has no `cryptography`: each signing entry point must fail with the
    friendly install hint, never a bare ImportError from an earlier `cryptography` import."""
    for name in [m for m in sys.modules if m == "cryptography" or m.startswith("cryptography.")]:
        monkeypatch.delitem(sys.modules, name)
    monkeypatch.setitem(sys.modules, "cryptography", None)  # makes `import cryptography` fail
    sig = Signature("ed25519", "00" * 32, "00" * 64, "x")
    for call in (
        generate_signing_key,
        lambda: sign_record({}, "00" * 32),
        lambda: verify_signature({}, sig, "00" * 32),
    ):
        with pytest.raises(SigningUnavailable, match=r"carveout\[sign\]"):
            call()
