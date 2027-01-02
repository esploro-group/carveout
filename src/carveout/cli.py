"""Command line: ``carveout demo|guide|packs|scenarios|check|keygen|verify|explain|report|lint|
certify|export-lean|ingest|ui|mcp``. Bare ``carveout`` prints an overview.

``carveout check`` exit codes (only ``compliant`` exits 0, so a script can never mistake any
other answer for a pass): 0 compliant, 3 violation, 4 escalate, 5 not_applicable, 1 pack or input
error, 2 usage error.

``carveout export-lean`` and ``carveout certify`` need Lean 4 (``lake`` on PATH or in
~/.elan/bin) only for ``--build`` and for certifying; ``certify`` exits 0 only when the kernel
checks the certificate (and the certificates of every delegated pack).

``carveout check --sign`` and ``carveout verify`` need the ``sign`` extra (``cryptography``),
offline Ed25519 signing of decision records; ``carveout keygen`` makes a keypair.
``carveout verify`` requires ``--public-key``, the signer's key the verifier already trusts.
"""

from __future__ import annotations

import json
import os
import sys
import textwrap
from pathlib import Path
from typing import Annotated, Any

import typer
import yaml

from . import __version__
from .dsl import PackError, list_packs, load_approvals, load_facts_yaml, load_pack, resolve_pack
from .engine import InputError, PackInvalid, check
from .lint import explain_rule, lint_pack, pack_report
from .model import ApprovalOverlay, ApprovalsError, Pack, Verdict
from .provenance import Signature, SigningUnavailable
from .sensitivity import sensitivity_report

app = typer.Typer(
    add_completion=False,
    help="Fail-closed checks of proposed actions against verbatim, hash-pinned regulation. "
    "Verdicts: compliant (exit 0), violation (3), escalate (4), not_applicable (5). "
    "Start with `carveout demo`; agents: `carveout guide --json`.",
)

OVERVIEW = f"""carveout {__version__}: check a financial action against the exact regulation text.

Give it facts about a proposed action (a promotion, an offering, a resale, an order) and a rule
pack, and it returns one verdict: compliant, violation, escalate or not_applicable. Every finding
cites the provision, pinned by the sha256 of its verbatim text. Unknown facts escalate; they never
pass. Draft rules, no legal review: do not rely on any verdict for a real decision.

Start here:
  carveout demo           every verdict on bundled UK, EU and US packs, offline, in seconds
  carveout guide          commands, verdicts, exit codes and JSON, for people and coding agents
  carveout packs          the 11 bundled rule packs
  carveout ui             the local web UI (pip install 'carveout[ui]')
  carveout --help         all commands
"""


def _version(value: bool) -> None:
    if value:
        typer.echo(f"carveout {__version__}")
        raise typer.Exit()


@app.callback(invoke_without_command=True)
def _root(
    ctx: typer.Context,
    version: Annotated[
        bool,
        typer.Option("--version", callback=_version, is_eager=True, help="Print the version"),
    ] = False,
) -> None:
    if ctx.invoked_subcommand is None:
        typer.echo(OVERVIEW.rstrip())
        raise typer.Exit()


EXIT_CODES = {
    Verdict.COMPLIANT: 0,
    Verdict.VIOLATION: 3,
    Verdict.ESCALATE: 4,
    Verdict.NOT_APPLICABLE: 5,
}

PackArg = Annotated[str, typer.Argument(help="Pack id (looked up under packs/) or directory")]
CorpusOpt = Annotated[
    list[Path] | None,
    typer.Option("--corpus", help="Extra corpus root searched first (repeatable)"),
]
JsonOpt = Annotated[bool, typer.Option("--json", help="Machine-readable JSON output")]
ApprovalsOpt = Annotated[
    Path | None,
    typer.Option(
        "--approvals",
        help="Deployer approval overlay (YAML/JSON) for this pack and pack_digest; its rules "
        "count as approved while their cited hashes match (SPEC.md, 'Approval overlay')",
    ),
]


def _fail(msg: str, code: int = 1, as_json: bool = False, kind: str = "error") -> typer.Exit:
    """Print an error and return the Exit to raise. With ``--json`` the error also goes to stdout
    as ``{"error": {"type": ..., "message": ...}}``, so a caller parsing stdout always gets JSON."""
    typer.echo(msg, err=True)
    if as_json:
        text = msg.removeprefix("error: ")
        typer.echo(json.dumps({"error": {"type": kind, "message": text}}, ensure_ascii=False))
    return typer.Exit(code)


def _load(pack: str, corpus: list[Path] | None, as_json: bool = False) -> Pack:
    try:
        return load_pack(resolve_pack(pack), corpus_roots=corpus or [])
    except PackError as e:
        kind = "pack_not_found" if "not found" in str(e) else "pack_error"
        raise _fail(f"error: {e}", as_json=as_json, kind=kind) from e


def _load_approvals(path: Path | None, as_json: bool) -> ApprovalOverlay | None:
    if path is None:
        return None
    try:
        return load_approvals(path)
    except ApprovalsError as e:
        raise _fail(f"error: {e}", as_json=as_json, kind="approvals_error") from e


def _dump(obj: Any) -> None:
    typer.echo(json.dumps(obj, indent=2, ensure_ascii=False))


@app.command()
def demo(
    show_facts: Annotated[
        bool, typer.Option("--show-facts", help="Print the facts of a tour step as YAML and exit")
    ] = False,
    step: Annotated[
        str | None, typer.Option(help="Tour step for --show-facts (default: violation)")
    ] = None,
    certify: Annotated[
        bool | None,
        typer.Option(
            "--certify/--no-certify",
            help="Prove step 1 in Lean (default: if Lean is installed)",
            show_default=False,
        ),
    ] = None,
    as_json: JsonOpt = False,
) -> None:
    """Guided tour on bundled packs, offline: every verdict, cited verbatim text, decision ids,
    delegation, and a Lean certificate when Lean is installed. Exit 0 if every step behaved."""
    from . import demo as demo_mod
    from .tour import STEPS, data_text
    from .tour import step as tour_step

    if step is not None and not show_facts:
        raise _fail("error: --step needs --show-facts", 2, as_json, "usage")
    if show_facts:
        try:
            s = tour_step(step or "violation")
        except KeyError as e:
            ids = ", ".join(x.id for x in STEPS)
            raise _fail(f"error: {e.args[0]} (steps: {ids})", 2, as_json, "usage") from e
        if as_json:
            _dump({"step": s.id, "pack": s.pack, "facts": s.facts()})
            return
        if s.set or s.drop:
            typer.echo(f"# tour step {s.id!r}: {s.title}")
            typer.echo(yaml.safe_dump(s.facts(), sort_keys=False).rstrip())
        else:
            typer.echo(data_text(s.facts_file).rstrip())
        return
    raise typer.Exit(demo_mod.demo(certify=certify, as_json=as_json))


@app.command()
def guide(as_json: JsonOpt = False) -> None:
    """Concise, stable usage for people and coding agents: commands, verdicts, exit codes, JSON."""
    from .guide import guide_data, render_text

    if as_json:
        _dump(guide_data())
    else:
        typer.echo(render_text())


@app.command()
def lint(
    pack: PackArg,
    corpus: CorpusOpt = None,
    as_json: JsonOpt = False,
    scenarios: Annotated[bool, typer.Option(help="Run scenario files (lint 5)")] = True,
) -> None:
    """Lint a pack using L1-L6 checks.

    L1 markers, L2 citations/facts, L3 review hashes, L4 exceptions,
    L5 scenarios; L6 warns about conditions that become unknown under
    Kleene logic despite being constant in two-valued logic.
    """
    p = _load(pack, corpus, as_json)
    issues = lint_pack(p, scenarios=scenarios)
    errors = [i for i in issues if i.severity == "error"]
    if as_json:
        _dump({"pack": p.pack, "ok": not errors, "issues": [i.to_dict() for i in issues]})
    else:
        for i in issues:
            typer.echo(str(i))
        n_sc = len(p.scenarios) if scenarios else 0
        typer.echo(
            f"{p.pack}: {len(p.rules)} rules, {n_sc} scenarios checked, "
            f"{len(errors)} error(s)" + ("" if errors else " - OK")
        )
    raise typer.Exit(1 if errors else 0)


@app.command("scenarios")
def scenarios_cmd(
    pack: PackArg,
    corpus: CorpusOpt = None,
    as_json: JsonOpt = False,
) -> None:
    """Export each scenario with the decision carveout reaches on it, as JSON Lines.

    One object per scenario, in the order of the scenario files: its facts, what the pack
    expects, and the verdict carveout actually reaches. Each decision is reached the way lint L5
    reaches it, with ``decided_at`` pinned, so the output is deterministic. ``--json`` prints them
    as one array instead. The format is documented in docs/integrations.md, "Scenario export".
    """
    from .api import scenario_records

    p = _load(pack, corpus, as_json)
    try:
        records = scenario_records(p)
    except PackInvalid as e:
        # The exception already lists the blocking issues, so the reader does not have to run
        # `carveout lint` to find out which one stopped the export.
        raise _fail(
            f"error: cannot run scenarios: {e}", as_json=as_json, kind="pack_invalid"
        ) from None
    except InputError as e:
        raise _fail(
            f"error: scenario facts invalid: {e}", as_json=as_json, kind="invalid_facts"
        ) from None
    if as_json:
        _dump(records)
    else:
        for record in records:
            typer.echo(json.dumps(record, ensure_ascii=False))


@app.command("compare")
def compare_cmd(
    old_pack: PackArg, new_pack: PackArg, corpus: CorpusOpt = None, as_json: JsonOpt = False
) -> None:
    """Run both packs on the same scenarios. Exit 3 if any decision loosened."""
    from .api import compare_packs

    old = _load(old_pack, corpus, as_json)
    new = _load(new_pack, corpus, as_json)
    try:
        report = compare_packs(old, new)
    except PackInvalid as e:
        raise _fail(
            f"error: cannot compare packs: {e}", as_json=as_json, kind="pack_invalid"
        ) from None
    except InputError as e:
        raise _fail(
            f"error: invalid scenario: {e}", as_json=as_json, kind="invalid_facts"
        ) from None
    if as_json:
        _dump(report)
    else:
        for side in ("old", "new"):
            pack = report[side]
            typer.echo(f"{side}: {pack['pack']} {pack['pack_version']} {pack['pack_digest']}")
        for row in report["rows"]:
            label = row["change"]
            if row["occurrence"] > 1:
                label += f", occurrence {row['occurrence']}"
            if row["loosened"] and row["change"] != "loosened":
                label += ", loosened"
            if row["inputs_changed"]:
                label += ", inputs changed (using old inputs)"
            typer.echo(f"{row['scenario']} [{label}]")
            for side in ("old", "new"):
                result = row[side]
                findings = ", ".join(f"{k}={v}" for k, v in result["findings"].items())
                unknown = ", ".join(result["unknown_facts"])
                line = f"  {side}: {result['verdict']}"
                if findings:
                    line += f" ({findings})"
                if unknown:
                    line += f" (unknown: {unknown})"
                typer.echo(line)
    if any(row["loosened"] for row in report["rows"]):
        raise typer.Exit(3)


def _read_facts(path: Path, as_json: bool = False) -> dict[str, Any]:
    try:
        text = sys.stdin.read() if str(path) == "-" else path.read_text(encoding="utf-8")
        data = load_facts_yaml(text)
    except (OSError, ValueError, yaml.YAMLError, RecursionError) as e:
        msg = f"error: cannot read facts from {path}: {e}"
        raise _fail(msg, as_json=as_json, kind="invalid_facts") from e
    if data is None:
        return {}
    if not isinstance(data, dict):
        msg = f"error: facts file {path} must be a mapping of fact name to value"
        raise _fail(msg, as_json=as_json, kind="invalid_facts")
    return data


def _pop_evidence(raw: dict[str, Any], as_json: bool) -> dict[str, Any] | None:
    """Split the optional top-level ``evidence`` map out of a facts file."""
    evidence = raw.pop("evidence", None)
    if evidence is not None and not isinstance(evidence, dict):
        raise _fail(
            "error: the top-level 'evidence' key in a facts file must be a mapping of fact name "
            "to a list of source entries",
            as_json,
            "invalid_facts",
        )
    return evidence


@app.command("check")
def check_cmd(
    pack: PackArg,
    facts: Annotated[
        Path, typer.Option("--facts", "-f", help="YAML/JSON facts file ('-' = stdin)")
    ],
    require_approved: Annotated[
        bool,
        typer.Option(
            "--require-approved/--no-require-approved",
            help="Only approved rules can support a verdict other than escalate (default on)",
        ),
    ] = True,
    pack_digest: Annotated[
        str | None,
        typer.Option(
            "--pack-digest",
            help="Expected pack_digest (sha256 hex); fail closed on mismatch",
        ),
    ] = None,
    sign: Annotated[
        Path | None,
        typer.Option(
            "--sign",
            help="Sign the decision record with this Ed25519 private key file (hex, from "
            "`carveout keygen`); needs --sign-out and the `sign` extra",
        ),
    ] = None,
    sign_out: Annotated[
        Path | None,
        typer.Option("--sign-out", help="Where to write the signature JSON (required with --sign)"),
    ] = None,
    approvals: ApprovalsOpt = None,
    corpus: CorpusOpt = None,
    as_json: JsonOpt = False,
) -> None:
    """Decide a proposed action. Exit 0 compliant, 3 violation, 4 escalate, 5 not_applicable.

    With --sign KEYFILE --sign-out SIGFILE, also writes a detached signature of the record to
    SIGFILE (stdout is still exactly one JSON document: the record, unchanged)."""
    if sign is not None and sign_out is None:
        raise _fail("error: --sign needs --sign-out FILE", 2, as_json, "usage")
    if sign_out is not None and sign is None:
        raise _fail("error: --sign-out needs --sign KEYFILE", 2, as_json, "usage")
    if sign_out is not None:
        out = os.path.normcase(sign_out.resolve())
        if os.path.normcase(sign.resolve()) == out:
            raise _fail(
                f"error: --sign-out would overwrite an input file: {sign_out}",
                2,
                as_json,
                "usage",
            )
        if str(facts) != "-" and os.path.normcase(facts.resolve()) == out:
            raise _fail(
                f"error: --sign-out would overwrite an input file: {sign_out}",
                2,
                as_json,
                "usage",
            )
        if approvals is not None and os.path.normcase(approvals.resolve()) == out:
            raise _fail(
                f"error: --sign-out would overwrite an input file: {sign_out}",
                2,
                as_json,
                "usage",
            )
    p = _load(pack, corpus, as_json)
    raw = _read_facts(facts, as_json)
    evidence = _pop_evidence(raw, as_json)
    overlay = _load_approvals(approvals, as_json)
    try:
        d = check(
            p,
            raw,
            require_approved=require_approved,
            expect_digest=pack_digest,
            approvals=overlay,
            evidence=evidence,
        )
    except PackError as e:
        raise _fail(f"error: {e}", as_json=as_json, kind="pack_digest_mismatch") from e
    except ApprovalsError as e:
        raise _fail(f"error: {e}", as_json=as_json, kind="approvals_error") from e
    except PackInvalid as e:
        raise _fail(f"error: {e}", as_json=as_json, kind="pack_invalid") from e
    except InputError as e:
        raise _fail(f"error: invalid facts: {e}", as_json=as_json, kind="invalid_facts") from e
    sig_path: Path | None = None
    if sign is not None:
        try:
            key_hex = sign.read_text(encoding="utf-8")
        except OSError as e:
            raise _fail(
                f"error: cannot read signing key {sign}: {e}", as_json=as_json, kind="sign_error"
            ) from e
        try:
            signature = d.sign(key_hex)
        except (SigningUnavailable, ValueError) as e:
            raise _fail(f"error: {e}", as_json=as_json, kind="sign_error") from e
        try:
            sign_out.write_text(
                json.dumps(signature.to_dict(), indent=2, ensure_ascii=False) + "\n",
                encoding="utf-8",
            )
        except OSError as e:
            raise _fail(
                f"error: cannot write signature {sign_out}: {e}", as_json=as_json, kind="sign_error"
            ) from e
        sig_path = sign_out
    if as_json:
        _dump(d.to_record())
    else:
        typer.echo(f"verdict: {d.verdict.value.upper()}")
        typer.echo(f"pack: {d.pack} {d.pack_version} (digest {d.pack_digest[:16]})")
        typer.echo(f"decision_id: {d.decision_id}")
        if not require_approved:
            typer.echo("note: --no-require-approved: draft/reviewed rules counted as approved")
        if d.approvals is not None:
            in_force = ", ".join(a["rule"] for a in d.approvals["in_force"]) or "none"
            typer.echo(f"approvals: sha256 {d.approvals['sha256'][:16]}; in force: {in_force}")
            if d.approvals["not_in_force"]:
                typer.echo(
                    "  not in force (cited text changed since approval): "
                    + ", ".join(d.approvals["not_in_force"])
                )
        for f in d.findings:
            cites = ", ".join(c.id for c in f.cites)
            typer.echo(f"  [{f.kind}] {f.rule} ({f.rule_status}) cites {cites}")
            if f.unknown_facts:
                typer.echo(f"      unknown facts: {', '.join(f.unknown_facts)}")
            if f.marked_exceptions:
                typer.echo(f"      unencoded (marked) exceptions: {', '.join(f.marked_exceptions)}")
            if f.escalated_packs:
                typer.echo(f"      delegated packs that escalated: {', '.join(f.escalated_packs)}")
        for sid, sd in d.sub_decisions.items():
            typer.echo(
                f"  delegated: {sid} {sd.pack_version} -> {sd.verdict.value} "
                f"(decision_id {sd.decision_id})"
            )
        for r in d.reasons:
            typer.echo(f"  - {r}")
        if sig_path is not None:
            typer.echo(f"signed: wrote {sig_path} (ed25519)")
    raise typer.Exit(EXIT_CODES[d.verdict])


@app.command()
def explain(
    pack: PackArg, rule_id: str, corpus: CorpusOpt = None, as_json: JsonOpt = False
) -> None:
    """Show a rule with its cited provisions, conditions and exceptions."""
    p = _load(pack, corpus, as_json)
    try:
        info = explain_rule(p, rule_id)
    except KeyError as e:
        raise _fail(f"error: {e.args[0]}", as_json=as_json, kind="rule_not_found") from e
    if as_json:
        _dump(info)
        return
    w = textwrap.TextWrapper(width=96, initial_indent="      ", subsequent_indent="      ")
    typer.echo(f"{info['rule']}: {info['title']}")
    typer.echo(
        f"  status: {info['status']} (effective: {info['effective_status']})   file: {info['file']}"
    )
    if info["notes"]:
        typer.echo("  notes:")
        typer.echo(w.fill(info["notes"]))
    for c in info["cites"]:
        if not c["resolved"]:
            typer.echo(f"  cites {c['id']}: UNRESOLVED")
            continue
        typer.echo(
            f"  cites {c['id']} - {c['heading']} [{c['kind']}, {c['licence']}, as of {c['as_of']}]"
        )
        typer.echo(f"      sha256 {c['sha256']}")
        if c["text"]:
            typer.echo(w.fill(c["text"]))
        for m in c["markers"]:
            typer.echo(f"      marker {m['ref']} ({m['kind']}): {m['text']!r}")
    typer.echo(f"  applies:  {info['applies']}")
    typer.echo(f"  violated: {info['violated']}")
    if not info["exceptions"]:
        typer.echo("  exceptions: none")
    for ex in info["exceptions"]:
        typer.echo(f"  exception {ex['id']} [{ex['status']}] handles {ex['handles'] or '-'}")
        if ex["when"]:
            typer.echo(f"      when: {ex['when']}")
        if ex["reason"]:
            typer.echo(w.fill("reason: " + ex["reason"]))
    typer.echo(f"  {info['semantics']}")


@app.command()
def keygen(
    out: Annotated[
        Path,
        typer.Argument(help="Prefix for the key files: writes PREFIX.key and PREFIX.pub"),
    ],
    as_json: JsonOpt = False,
) -> None:
    """Generate an Ed25519 keypair for `check --sign` / `verify` (needs the `sign` extra). No
    network; nothing but the two files is written. PREFIX.key is secret and should not be
    committed; hand PREFIX.pub (or its hex) to whoever runs `verify`."""
    from .provenance import write_signing_keypair

    priv_path = Path(f"{out}.key")
    pub_path = Path(f"{out}.pub")
    try:
        pub_hex = write_signing_keypair(priv_path, pub_path)
    except SigningUnavailable as e:
        raise _fail(f"error: {e}", as_json=as_json, kind="sign_unavailable") from e
    except OSError as e:  # includes FileExistsError: never overwrite an existing key
        raise _fail(f"error: {e}", as_json=as_json, kind="sign_error") from e
    if as_json:
        _dump(
            {
                "private_key_file": str(priv_path),
                "public_key_file": str(pub_path),
                "public_key": pub_hex,
            }
        )
    else:
        typer.echo(f"wrote {priv_path} (secret, keep it out of version control)")
        typer.echo(f"wrote {pub_path}")
        typer.echo(f"public key: {pub_hex}")


@app.command()
def verify(
    record: Annotated[
        Path, typer.Argument(help="Decision record JSON file written by `check --json`")
    ],
    signature: Annotated[
        Path, typer.Argument(help="Signature JSON file written by `check --sign-out`")
    ],
    public_key: Annotated[
        str | None,
        typer.Option(
            "--public-key",
            help="Required. The signer's trusted public key: a .pub file from `carveout keygen`, "
            "or its 64-character hex",
        ),
    ] = None,
    as_json: JsonOpt = False,
) -> None:
    """Verify a decision record against a detached signature and a trusted public key (needs the
    `sign` extra): the record still hashes to its own decision_id, and the signature (over the
    record's exact canonical JSON) was made by --public-key. Exit 0 only if both hold; any edit to
    the record, including decided_at, or a signature by any other key, fails this."""
    from .api import verify_record as _verify_record
    from .provenance import verify_signature

    if public_key is None:
        raise _fail(
            "error: verify needs --public-key PUBFILE_OR_HEX (the signer's trusted public key)",
            2,
            as_json,
            "usage",
        )
    key_path = Path(public_key)
    if key_path.is_file():
        try:
            trusted_hex = key_path.read_text(encoding="utf-8").strip()
        except (OSError, UnicodeDecodeError) as e:
            raise _fail(
                f"error: cannot read public key {key_path}: {e}", as_json=as_json, kind="sign_error"
            ) from e
    else:
        trusted_hex = public_key.strip()
    try:
        rec_data = json.loads(record.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, UnicodeDecodeError) as e:
        raise _fail(
            f"error: cannot read record {record}: {e}", as_json=as_json, kind="invalid_record"
        ) from e
    if not isinstance(rec_data, dict):
        raise _fail(
            f"error: record {record} must be a JSON object", as_json=as_json, kind="invalid_record"
        )
    try:
        json.dumps(rec_data, ensure_ascii=False).encode("utf-8")
    except UnicodeEncodeError as e:
        raise _fail(
            f"error: record {record} contains invalid UTF-8: {e}",
            as_json=as_json,
            kind="invalid_record",
        ) from e
    try:
        sig = Signature.from_dict(json.loads(signature.read_text(encoding="utf-8")))
    except (OSError, json.JSONDecodeError, UnicodeDecodeError, ValueError) as e:
        raise _fail(
            f"error: cannot read signature {signature}: {e}",
            as_json=as_json,
            kind="invalid_signature",
        ) from e
    decision_id_ok = _verify_record(rec_data)
    try:
        signature_ok = verify_signature(rec_data, sig, trusted_hex)
    except SigningUnavailable as e:
        raise _fail(f"error: {e}", as_json=as_json, kind="sign_unavailable") from e
    except ValueError as e:
        raise _fail(
            f"error: --public-key is neither a readable file nor valid hex: {e}",
            2,
            as_json,
            "usage",
        ) from e
    ok = decision_id_ok and signature_ok
    result = {
        "ok": ok,
        "decision_id_ok": decision_id_ok,
        "signature_ok": signature_ok,
        "decision_id": rec_data.get("decision_id"),
        "signed_decision_id": sig.decision_id,
        "public_key": trusted_hex.lower(),
    }
    if as_json:
        _dump(result)
    else:
        state = "OK" if decision_id_ok else "MISMATCH"
        typer.echo(f"decision_id: {state} ({result['decision_id']})")
        typer.echo(
            f"signature:   {'OK' if signature_ok else 'INVALID'} "
            f"({sig.algorithm}, trusted key {trusted_hex.lower()[:16]}...)"
        )
        typer.echo(f"verify: {'PASSED' if ok else 'FAILED'}")
    raise typer.Exit(0 if ok else 1)


@app.command()
def report(
    pack: PackArg,
    corpus: CorpusOpt = None,
    as_json: JsonOpt = False,
    summary: Annotated[
        bool, typer.Option("--summary", help="Omit individual exceptions from the text report.")
    ] = False,
    scenarios: Annotated[bool, typer.Option(help="Run scenario files")] = True,
    sensitivity: Annotated[
        bool,
        typer.Option(
            "--sensitivity",
            help="Add which single facts reverse a bundled scenario's verdict (runs every "
            "scenario many times)",
        ),
    ] = False,
    sensitivity_top: Annotated[
        int,
        typer.Option(
            "--sensitivity-top", min=1, help="Facts shown per approval mode in the text report"
        ),
    ] = 10,
) -> None:
    """Coverage report: rules by status, exceptions by status with reasons, unhandled markers."""
    p = _load(pack, corpus, as_json)
    rep = pack_report(p, run_scenarios=scenarios)
    sens = None
    if sensitivity:
        try:
            sens = sensitivity_report(p)
        except (ValueError, InputError, PackInvalid) as e:
            raise _fail(f"error: sensitivity: {e}", as_json=as_json, kind="pack_error") from e
        rep["sensitivity"] = sens
    if as_json:
        _dump(rep)
        return
    w = textwrap.TextWrapper(width=96, initial_indent="        ", subsequent_indent="        ")
    typer.echo(f"{rep['pack']} {rep['version']} - {rep['title']}")
    typer.echo(f"  digest {rep['pack_digest']}")
    c = rep["corpus"]
    typer.echo(
        f"  corpus: {len(c['docs'])} doc(s) loaded, licences {c['licences']}"
        + (f", MISSING {c['missing_docs']}" if c["missing_docs"] else "")
    )
    r = rep["rules"]
    typer.echo(f"Rules: {r['total']}")
    for st in ("draft", "reviewed", "approved"):
        eff = len(r["by_effective_status"][st])
        typer.echo(f"  {st:9s} {len(r['by_status'][st]):3d}   (effective {eff})")
    ex = rep["exceptions"]
    typer.echo(f"Exceptions: {sum(len(v) for v in ex.values())}")
    for st in ("encoded", "marked", "excluded"):
        typer.echo(f"  {st:9s} {len(ex[st]):3d}")
        if summary:
            continue
        for e in ex[st]:
            typer.echo(f"    - {e['rule']}#{e['id']}  handles {e['handles'] or '-'}")
            if e["when"]:
                typer.echo(f"        when: {e['when']}")
            if e["reason"]:
                typer.echo(w.fill("reason: " + e["reason"]))
    typer.echo(
        f"Exception markers in cited provisions: {len(rep['markers'])}, "
        f"unhandled: {len(rep['unhandled_markers'])}"
    )
    for m in rep["unhandled_markers"]:
        typer.echo(f"  - {m['rule']}: {m['marker']} ({m['kind']}) {m['text']!r}")
    if rep["scenarios"] is not None:
        s = rep["scenarios"]
        if s.get("run", True):
            typer.echo(f"Scenarios: {s['total']}, failing: {s['failing']}")
        else:
            typer.echo(f"Scenarios: {s['total']}, not run (the pack has blocking lint errors)")
    errs = [i for i in rep["lint"] if i["severity"] == "error"]
    typer.echo(f"Lint: {len(errs)} error(s)")
    for i in errs:
        loc = ": ".join(x for x in (i["file"], i["rule_id"]) if x)
        typer.echo(f"  {loc}: [{i['code']}] {i['message']}")
    if sens is not None:
        _echo_sensitivity(sens, sensitivity_top)


def _echo_sensitivity(sens: dict[str, Any], top: int) -> None:
    w = textwrap.TextWrapper(width=96, initial_indent="  ", subsequent_indent="    ")
    for mode in sens["modes"].values():
        typer.echo(
            f"Sensitivity, require_approved={str(mode['require_approved']).lower()} "
            f"({mode['scenarios']} scenarios): facts with the most direct reversals"
        )
        shown = [r for r in mode["facts"] if r["scenarios"]][:top]
        if shown:
            typer.echo(
                f"  {'fact':44s} {'kind':8s} {'scen':>5s} {'rev.in':>6s} {'rev':>5s} "
                f"{'scope':>5s} {'->esc':>5s} {'esc->':>5s}"
            )
        for r in shown:
            typer.echo(
                f"  {r['fact'][:44]:44s} {r['kind']:8s} {r['scenarios']:5d} "
                f"{r['scenarios_reversed']:6d} {r['reversals']:5d} {r['scope']:5d} "
                f"{r['to_review']:5d} {r['from_review']:5d}"
            )
        if len(mode["facts"]) > len(shown):
            typer.echo(f"  ... {len(mode['facts']) - len(shown)} more facts in --json")
        if mode["untested"]:
            typer.echo(
                w.fill(
                    f"Not tested in any scenario ({len(mode['untested'])}): "
                    + ", ".join(mode["untested"])
                )
            )
    typer.echo(
        "  scen: distinct scenarios the fact was changed in. rev.in: distinct scenarios whose "
        "verdict reversed."
    )
    typer.echo(
        "  rev: trials that switched compliant and violation. ->esc, esc->: trials moving into and "
        "out of escalate (human review)."
    )
    typer.echo(f"  {sens['caveat']}")


@app.command()
def packs(as_json: JsonOpt = False) -> None:
    """List the packs found in the pack search path."""
    found = list_packs()
    if as_json:
        out = []
        for d in found:
            item: dict[str, Any] = {"id": d.name, "path": str(d)}
            try:
                p = load_pack(d)
                item.update(
                    title=p.title,
                    version=p.version,
                    jurisdictions=p.jurisdictions,
                    rules=len(p.rules),
                    scenarios=len(p.scenarios),
                    delegates=sorted(p.delegates),
                )
            except PackError as e:
                item["error"] = str(e)
            out.append(item)
        _dump(out)
        return
    for d in found:
        typer.echo(f"{d.name}\t{d}")


@app.command(
    context_settings={"allow_extra_args": True, "ignore_unknown_options": True},
)
def ingest(ctx: typer.Context) -> None:
    """Ingest a regulatory document into the corpus (needs the `ingest` extra).

    Arguments are passed through:
    `carveout ingest <source> <doc> [--as-of YYYY-MM-DD] [--corpus DIR]`.
    """
    try:
        from carveout.ingest.__main__ import main as ingest_main
    except ImportError as exc:  # httpx / lxml missing
        msg = f"ingestion needs the 'ingest' extra: pip install 'carveout[ingest]' ({exc})"
        raise _fail(msg) from exc
    raise typer.Exit(ingest_main(list(ctx.args)))


@app.command("export-lean")
def export_lean(
    pack: PackArg,
    out: Annotated[Path, typer.Argument(help="Directory for the generated Lake project")],
    build: Annotated[bool, typer.Option("--build", help="Run `lake build` on the project")] = False,
    corpus: Annotated[
        Path | None,
        typer.Option("--corpus", help="Corpus dir (*.jsonl); default: pack.yaml corpus_roots"),
    ] = None,
    as_json: JsonOpt = False,
) -> None:
    """Export a pack as a Lean 4 project (rule statuses: the engine's effective statuses)."""
    from .engine import effective_statuses
    from .lean import export, packio

    p = _load(pack, None, as_json)
    try:
        res = export.export_pack(p.path, out, corpus, status_overrides=effective_statuses(p))
    except packio.PackError as e:
        raise _fail(f"error: {e}", as_json=as_json, kind="pack_error") from e
    summary: dict[str, Any] = {
        "out_dir": str(res.out_dir),
        "pack": res.pack.id,
        "rules": len(res.pack.rules),
        "subpacks": res.pack.subpacks,
        "lint": res.lint.as_dict(),
    }
    if build:
        try:
            summary["build_s"] = round(export.build(res.out_dir), 2)
        except (RuntimeError, FileNotFoundError) as e:
            raise _fail(f"error: {e}", as_json=as_json, kind="lean_error") from e
    if as_json:
        _dump(summary)
    else:
        typer.echo(f"exported {res.pack.id} ({len(res.pack.rules)} rules) to {res.out_dir}")
        if res.pack.subpacks:
            typer.echo(f"  delegates to {', '.join(res.pack.subpacks)} (sub-verdicts are inputs)")
        if build:
            typer.echo(f"  lake build: {summary['build_s']}s")


@app.command("certify")
def certify_cmd(
    pack: PackArg,
    facts: Annotated[
        Path, typer.Option("--facts", "-f", help="YAML/JSON facts file ('-' = stdin)")
    ],
    expect: Annotated[
        str | None,
        typer.Option(
            "--expect",
            help="Expected decision (JSON file or inline JSON; a bare "
            "verdict is allowed). Default: the engine's decision",
        ),
    ] = None,
    require_approved: Annotated[
        bool, typer.Option("--require-approved/--no-require-approved")
    ] = True,
    project: Annotated[
        Path | None, typer.Option("--project", help="Lake project dir (default: a cache)")
    ] = None,
    approvals: ApprovalsOpt = None,
    as_json: JsonOpt = False,
) -> None:
    """Prove a decision in Lean: the kernel checks that the exported pack decides these facts
    as expected (by default, as the engine did). Exit 0 only if every certificate checks."""
    from .engine import effective_statuses
    from .lean import certify as lean_certify
    from .lean import packio

    p = _load(pack, None, as_json)
    raw = _read_facts(facts, as_json)
    evidence = _pop_evidence(raw, as_json)
    overlay = _load_approvals(approvals, as_json)
    try:
        d = check(p, raw, require_approved=require_approved, approvals=overlay, evidence=evidence)
    except ApprovalsError as e:
        raise _fail(f"error: {e}", as_json=as_json, kind="approvals_error") from e
    except PackInvalid as e:
        raise _fail(f"error: {e}", as_json=as_json, kind="pack_invalid") from e
    except InputError as e:
        raise _fail(f"error: invalid facts: {e}", as_json=as_json, kind="invalid_facts") from e
    exp: Any = (
        expect
        if expect is not None
        else {
            "verdict": d.verdict.value,
            "findings": [{"rule": f.rule, "kind": f.kind} for f in d.findings],
            "unapproved_rules": list(d.unapproved_rules),
        }
    )
    try:
        res = lean_certify.certify(
            p.path,
            raw,
            exp,
            project=project,
            require_approved=require_approved,
            status_overrides=effective_statuses(p, overlay),
        )
    except (packio.PackError, ValueError, KeyError, RuntimeError, FileNotFoundError) as e:
        raise _fail(f"error: {e}", as_json=as_json, kind="lean_error") from e
    out = res.as_dict()
    if res.passed:
        out.pop("output")
    out["decision_id"] = d.decision_id
    if as_json:
        _dump(out)
    else:
        typer.echo(f"certificate: {'PASSED' if res.passed else 'FAILED'} ({res.cert_file})")
        typer.echo(
            f"  expected verdict: {res.expected['verdict']} (engine: {d.verdict.value}, "
            f"decision_id {d.decision_id})"
        )
        typer.echo(f"  sha256 {res.cert_sha256}")
        for sid, sub in (res.sub_certificates or {}).items():
            typer.echo(
                f"  delegated {sid}: {'PASSED' if sub['passed'] else 'FAILED'} "
                f"({sub['cert_file']}, sha256 {sub['cert_sha256']})"
            )
        if not res.passed:
            typer.echo(res.output, err=True)
    raise typer.Exit(0 if res.passed else 1)


@app.command()
def ui(
    host: Annotated[str, typer.Option(help="Interface to bind (default: loopback only)")] = (
        "127.0.0.1"
    ),
    port: Annotated[int, typer.Option(help="Port (0 = any free port)")] = 8765,
    browser: Annotated[bool, typer.Option("--browser/--no-browser", help="Open a browser")] = True,
) -> None:
    """Start the local web UI (needs the `ui` extra) and open it in a browser."""
    try:
        import uvicorn

        from .ui.app import LOOPBACK_HOSTS, create_app
    except ImportError as exc:
        msg = f"the web UI needs the 'ui' extra: pip install 'carveout[ui]' ({exc})"
        raise _fail(msg) from exc
    import socket
    import threading
    import webbrowser

    loopback = host in ("127.0.0.1", "localhost", "::1")
    allowed = LOOPBACK_HOSTS if loopback else ["*"]
    if not loopback:
        typer.echo(
            f"warning: binding to {host}: anyone who can reach this address can use the UI "
            "(read-only, but it runs checks and Lean on this machine)",
            err=True,
        )
    family = socket.AF_INET6 if ":" in host else socket.AF_INET
    sock = socket.socket(family, socket.SOCK_STREAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        sock.bind((host, port))
    except OSError:
        if port == 0:
            raise
        sock.bind((host, 0))  # the default port is busy: take any free one
    port = sock.getsockname()[1]
    shown = "127.0.0.1" if host in ("0.0.0.0", "::") else host
    url = f"http://{'[' + shown + ']' if ':' in shown else shown}:{port}/"
    typer.echo(f"carveout UI on {url}  (Ctrl-C to stop)")
    if browser:
        threading.Timer(0.8, webbrowser.open, args=(url,)).start()
    config = uvicorn.Config(create_app(allowed), log_level="warning")
    uvicorn.Server(config).run(sockets=[sock])


@app.command()
def mcp() -> None:
    """Run the read-only MCP server on stdio (needs the `mcp` extra)."""
    try:
        from .mcp_server import main as serve
    except ImportError as exc:
        msg = f"the MCP server needs the 'mcp' extra: pip install 'carveout[mcp]' ({exc})"
        raise _fail(msg) from exc

    serve()


def main() -> None:  # console-script entry point
    app()


if __name__ == "__main__":
    main()
