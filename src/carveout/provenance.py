"""Hashing helpers: provision text hashes, pack digests and content-addressed decision ids.

Also signing: an optional, offline way to bind a decision record to a key its holder controls
(``sign_record``/``verify_signature``, Ed25519). Signing needs the ``sign`` extra
(``pip install 'carveout[sign]'``); nothing else in this module does.
"""

from __future__ import annotations

import hmac
import json
import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace
from typing import Any

# The provision hash rule is lexcore's (vendored in vendor/lexcore); every consumer shares it.
from lexcore.hashing import normalise_text, sha256_hex, text_sha256

__all__ = [
    "SIGNATURE_ALGORITHM",
    "Signature",
    "SigningUnavailable",
    "canonical_json",
    "decision_id",
    "digest",
    "generate_signing_key",
    "normalise_text",
    "pack_digest",
    "sha256_hex",
    "sign_record",
    "text_sha256",
    "verify_signature",
    "write_signing_keypair",
]


def canonical_json(obj: Any) -> str:
    """Canonical JSON: sorted keys, no insignificant whitespace, UTF-8 (not ASCII-escaped)."""
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def digest(obj: Any) -> str:
    return sha256_hex(canonical_json(obj))


def pack_digest(pack: Any) -> str:
    """Digest of everything in a pack that can change a decision: the header (facts, scope,
    citations) and every rule (sorted by id, shared exceptions expanded), the corpus hashes of
    everything cited, and the digests of delegated packs.
    Scenarios and YAML formatting/comments are not included."""
    corpus = pack.corpus_index
    cited: dict[str, str | None] = {}
    for r in pack.rules:
        for c in r.all_cites():
            cited[c] = corpus.sha256_of(c) if corpus is not None else None
    for c in pack.scope_cites:
        cited[c] = corpus.sha256_of(c) if corpus is not None else None
    payload = {
        "header": pack.header_raw(),
        "rules": sorted((r.to_raw() for r in pack.rules), key=lambda d: d["id"]),
        "cited": cited,
    }
    delegates = getattr(pack, "delegates", None) or {}
    if delegates:  # a delegated pack's content can change this pack's decisions
        payload["delegates"] = {
            k: (pack_digest(v) if v is not None else None) for k, v in sorted(delegates.items())
        }
    return digest(payload)


def decision_id(record: dict[str, Any]) -> str:
    """Content address of a decision record: sha256 of the canonical JSON of the record without
    ``decided_at`` (and without ``decision_id`` itself)."""
    body = {k: v for k, v in record.items() if k not in ("decided_at", "decision_id")}
    return digest(body)


# ---------------------------------------------------------------------------
# Signing: an audit record bound to a key its holder controls (opt-in, offline)
# ---------------------------------------------------------------------------

SIGNATURE_ALGORITHM = "ed25519"
_KEY_BYTES = 32  # Ed25519 private and public keys are both 32 raw bytes
_SIG_BYTES = 64  # an Ed25519 signature is 64 raw bytes


class SigningUnavailable(RuntimeError):
    """The ``sign`` extra (``cryptography``) is not installed."""


def _ed25519() -> SimpleNamespace:
    """The ``cryptography`` pieces signing needs, imported lazily so the base install never needs
    it. Raises :class:`SigningUnavailable` (with the install hint) before anything else from
    ``cryptography`` is touched."""
    try:
        from cryptography.exceptions import InvalidSignature
        from cryptography.hazmat.primitives import serialization
        from cryptography.hazmat.primitives.asymmetric.ed25519 import (
            Ed25519PrivateKey,
            Ed25519PublicKey,
        )
    except ImportError as e:
        raise SigningUnavailable(
            "signing a decision record needs the 'sign' extra: pip install 'carveout[sign]'"
        ) from e

    return SimpleNamespace(
        InvalidSignature=InvalidSignature,
        serialization=serialization,
        Ed25519PrivateKey=Ed25519PrivateKey,
        Ed25519PublicKey=Ed25519PublicKey,
    )


def _raw_bytes(name: str, hex_value: str, expected: int) -> bytes:
    try:
        raw = bytes.fromhex(hex_value.strip())
    except ValueError as e:
        raise ValueError(f"{name} must be {expected * 2} hex characters") from e
    if len(raw) != expected:
        raise ValueError(f"{name} must be {expected} bytes; got {len(raw)}")
    return raw


def _public_key_bytes(public_key: str | bytes) -> bytes:
    """A trusted Ed25519 public key as its raw 32 bytes, from hex text or the raw bytes."""
    if isinstance(public_key, bytes | bytearray):
        if len(public_key) != _KEY_BYTES:
            raise ValueError(f"public key must be {_KEY_BYTES} bytes; got {len(public_key)}")
        return bytes(public_key)
    return _raw_bytes("public key", public_key, _KEY_BYTES)


@dataclass(frozen=True)
class Signature:
    """A detached signature over a decision record's exact canonical JSON. Changing any field of
    the record it was made for, including ``decided_at`` (which ``decision_id`` does not cover),
    invalidates it.

    ``public_key`` names the key that made it, for information only: anyone can sign an edited
    record with a fresh key of their own, so ``verify_signature`` never trusts it and always
    checks against a public key the verifier already trusts.
    """

    algorithm: str
    public_key: str  # hex, raw 32 bytes; informational, never trusted on its own
    signature: str  # hex
    decision_id: str  # the record's decision_id at signing time, for a quick look without it

    def to_dict(self) -> dict[str, str]:
        return {
            "algorithm": self.algorithm,
            "public_key": self.public_key,
            "signature": self.signature,
            "decision_id": self.decision_id,
        }

    @staticmethod
    def from_dict(data: Mapping[str, Any]) -> Signature:
        if not isinstance(data, Mapping):
            raise ValueError("signature must be a JSON object")
        try:
            return Signature(
                algorithm=str(data["algorithm"]),
                public_key=str(data["public_key"]),
                signature=str(data["signature"]),
                decision_id=str(data["decision_id"]),
            )
        except KeyError as e:
            raise ValueError(f"signature is missing {e.args[0]!r}") from e


def generate_signing_key() -> tuple[str, str]:
    """A fresh Ed25519 keypair as ``(private_key_hex, public_key_hex)``, both the raw 32 bytes,
    hex-encoded. Offline, no network, nothing persisted. Keep the private key secret; both
    ``sign_record`` and ``write_signing_keypair`` accept the hex form returned here."""
    c = _ed25519()
    ser = c.serialization
    key = c.Ed25519PrivateKey.generate()
    priv = key.private_bytes(ser.Encoding.Raw, ser.PrivateFormat.Raw, ser.NoEncryption())
    pub = key.public_key().public_bytes(ser.Encoding.Raw, ser.PublicFormat.Raw)
    return priv.hex(), pub.hex()


def write_signing_keypair(private_path: Path, public_path: Path) -> str:
    """Generate a keypair and write it to two new hex-encoded files: ``private_path`` (created
    with mode 0600 from the start, on systems with POSIX permissions; keep it secret and out of
    version control) and ``public_path`` (hand this to whoever runs ``verify``). Refuses to
    overwrite either file (``FileExistsError``), so an existing key is never lost. Returns the
    public key hex."""
    for path in (private_path, public_path):
        if path.exists():
            raise FileExistsError(f"{path} already exists; not overwriting it")
    priv_hex, pub_hex = generate_signing_key()
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0)
    fd = os.open(private_path, flags, 0o600)
    with os.fdopen(fd, "wb") as fh:
        fh.write((priv_hex + "\n").encode("ascii"))
    with public_path.open("x", encoding="utf-8") as fh:
        fh.write(pub_hex + "\n")
    return pub_hex


def sign_record(record: Mapping[str, Any], private_key_hex: str) -> Signature:
    """Sign a decision record (``Decision.to_record()`` or its JSON) with a raw-hex Ed25519
    private key, from ``generate_signing_key`` or a ``private_path`` written by
    ``write_signing_keypair``. The signature covers the record's full canonical JSON, every
    field, so any later edit invalidates it (``verify_signature``)."""
    c = _ed25519()
    ser = c.serialization
    key = c.Ed25519PrivateKey.from_private_bytes(
        _raw_bytes("signing key", private_key_hex, _KEY_BYTES)
    )
    payload = canonical_json(dict(record)).encode("utf-8")
    sig_bytes = key.sign(payload)
    pub_bytes = key.public_key().public_bytes(ser.Encoding.Raw, ser.PublicFormat.Raw)
    return Signature(
        algorithm=SIGNATURE_ALGORITHM,
        public_key=pub_bytes.hex(),
        signature=sig_bytes.hex(),
        decision_id=str(record.get("decision_id", "")),
    )


def verify_signature(
    record: Mapping[str, Any], signature: Signature, public_key: str | bytes
) -> bool:
    """True only if ``signature`` is a valid Ed25519 signature, made by the trusted
    ``public_key`` (hex text or the raw 32 bytes, obtained out of band, e.g. the ``.pub`` file
    from ``carveout keygen``), over ``record``'s exact canonical JSON today.

    False on a wrong algorithm, a malformed signature, a signature made by any other key
    (including one whose embedded ``public_key`` names a different key, as a record edited and
    re-signed by someone else would), or any change to ``record`` since it was signed (whether or
    not ``decision_id`` covers the changed field). Raises ``ValueError`` if ``public_key``
    itself is malformed, and :class:`SigningUnavailable` without the ``sign`` extra."""
    c = _ed25519()
    trusted = _public_key_bytes(public_key)
    if signature.algorithm != SIGNATURE_ALGORITHM:
        return False
    try:
        embedded = _raw_bytes("public key", signature.public_key, _KEY_BYTES)
        sig_bytes = _raw_bytes("signature", signature.signature, _SIG_BYTES)
    except ValueError:
        return False
    if not hmac.compare_digest(embedded, trusted):
        return False
    payload = canonical_json(dict(record)).encode("utf-8")
    try:
        c.Ed25519PublicKey.from_public_bytes(trusted).verify(sig_bytes, payload)
    except c.InvalidSignature:
        return False
    return True
