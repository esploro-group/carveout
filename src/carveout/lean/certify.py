# ruff: noqa: E501  (embedded generated-Lean templates / fixture prose)
"""Per-decision certificates: a Lean file proving ``pack.decision input = expected`` by kernel evaluation.

    python -m carveout.lean.certify <pack-dir> <facts.yaml> <expected-verdict-json> [--project DIR]

* ``facts.yaml``: a mapping ``fact -> value`` (``null``/absent = unknown); a scenario file with an
  ``input:`` (or ``facts:``) key is accepted too.
* ``expected-verdict-json``: a path to a JSON file or an inline JSON string: either a bare verdict
  (``"violation"``) or ``{"verdict": ..., "findings": [{"rule": id, "kind": violation|escalate}],
  "unapproved_rules": [...]}`` (``findings`` may also be a ``{rule: kind}`` mapping, as in scenario
  files). The certificate pins exactly the parts given.

The pack is exported (and its ``CarveoutPack.Pack`` module built) once into ``--project`` or a cache
directory keyed by the pack digest; each certificate then costs one ``lake env lean`` on a file that
imports only ``CarveoutPack.Pack`` (and through it ``Lexcore.Core``). Prints a JSON result and exits 0
iff the certificate checks.

Delegation (``{pack: [id, verdict]}``): the verdict of each delegated pack is an *input* of the
parent's Lean model. ``certify`` first certifies every delegated pack on the same facts (its own
project, its own certificate, proving its verdict), then writes the parent certificate with those
sub-verdicts in its input and the sub-certificates (file, sha256, statement) in its docstring.
Trust boundary: the Lean kernel checks each certificate separately; that the parent's sub-verdict
input equals the verdict the sub-certificate proves, and that both were run on the same facts,
is checked by this Python driver (it builds both from one facts mapping), not by Lean.

lexcore bridge (``packs/<id>/lean/LexcoreBridge.lean``, see ``export.bridge_file``): when the
input is in the pack's scope, the certificate also proves ``lexcore_agrees``: the lexcore model
the bridge imports (e.g. ``Lexcore.US.CFR17.Rule144Conditions``) gives verdict ``V`` on this input,
derived through the bridge's general theorem ``agrees`` from the pack's own verdict without the
approval gate. Out of scope there is nothing to compare (the bridge only claims agreement in
scope), and the certificate says so.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import yaml

from . import export, packio
from .export import LEAN_VERDICT, lean_name, lean_str, sub_field
from .reference import YES, RefPack, _find_pack, flatten

VERDICTS = {
    "compliant": "compliant",
    "violation": "violation",
    "escalate": "escalate",
    "not_applicable": "notApplicable",
}
KINDS = ("violation", "escalate")
_BAD_AXIOMS = ("sorryAx", "ofReduceBool", "ofReduceNat")


def default_cache_dir(pack: packio.Pack) -> Path:
    base = Path(os.environ.get("CARVEOUT_LEAN_CACHE", Path.home() / ".cache" / "carveout" / "lean"))
    return base / f"{pack.id}-{pack.digest[:16]}"


def ensure_project(
    pack_dir: Path, project: Path | None = None, status_overrides: dict[str, str] | None = None
) -> tuple[Path, packio.Pack, float]:
    """Export the pack (if pack, overrides or exporter changed) and build ``CarveoutPack.Pack``.
    Returns (project, pack, build seconds)."""
    pack = export.load_with_overrides(pack_dir, status_overrides)
    project = Path(project) if project else default_cache_dir(pack)
    marker = project / ".carveout-digest"
    if not marker.exists() or marker.read_text().strip() != pack.digest:
        export.export_pack(pack_dir, project, status_overrides=status_overrides)
    targets = ["CarveoutPack.Pack"]
    if export.bridge_file(pack_dir) is not None:
        targets.append("CarveoutPack.LexcoreBridge")
    build_s = export.build(project, *targets)
    return project, pack, build_s


def load_facts(path_or_obj: Path | str | dict) -> tuple[dict[str, Any], bool | None]:
    """Facts (nested mappings flattened with dots; ``null`` dropped) and an optional
    ``require_approved`` taken from a scenario file."""
    if isinstance(path_or_obj, dict):
        doc = path_or_obj
    else:
        doc = yaml.safe_load(Path(path_or_obj).read_text(encoding="utf-8")) or {}
    if not isinstance(doc, dict):
        raise ValueError("facts must be a mapping")
    req = None
    for key in ("input", "facts"):
        if isinstance(doc.get(key), dict):
            req = doc.get("require_approved")
            doc = doc[key]
            break
    flat = {k: v for k, v in flatten(doc).items() if v is not None}
    return flat, req


def load_expected(arg: str | dict, pack: packio.Pack | None = None) -> dict[str, Any]:
    """Expected decision: a bare verdict, or ``{verdict, findings?, unapproved_rules?}``.
    ``findings`` may be a list of ``{rule, kind}`` or a ``{rule: kind}`` mapping (scenario style),
    which is put in pack rule order. ``expect`` is accepted as an alias of the whole object."""
    if isinstance(arg, dict):
        exp = arg
    elif arg.strip() in VERDICTS:  # a bare verdict, unquoted: --expect violation
        exp = arg.strip()
    else:
        p = Path(arg)
        text = p.read_text(encoding="utf-8") if p.is_file() else arg
        try:
            exp = json.loads(text)
        except json.JSONDecodeError as e:
            raise ValueError(
                f"expected decision {arg!r} is not a verdict ({', '.join(VERDICTS)}), "
                f"a JSON file or inline JSON: {e}"
            ) from None
    if not isinstance(exp, (str, dict)):
        raise ValueError(f"expected decision must be a verdict or a JSON object, got {exp!r}")
    if isinstance(exp, str):
        exp = {"verdict": exp}
    if isinstance(exp.get("expect"), dict):
        exp = exp["expect"]
    if isinstance(exp.get("expected"), dict):
        exp = exp["expected"]
    exp = dict(exp)
    if isinstance(exp.get("findings"), dict):
        if pack is None:
            raise ValueError("a findings mapping needs the pack to order it")
        order = {r.id: i for i, r in enumerate(pack.rules)}
        unknown = set(exp["findings"]) - set(order)
        if unknown:
            raise ValueError(f"expected findings name unknown rules {sorted(unknown)}")
        exp["findings"] = [
            {"rule": k, "kind": v}
            for k, v in sorted(exp["findings"].items(), key=lambda kv: order[kv[0]])
        ]
    if exp.get("verdict") not in VERDICTS:
        raise ValueError(
            f"expected verdict must be one of {list(VERDICTS)}, got {exp.get('verdict')!r}"
        )
    findings = exp.get("findings", [])
    if not isinstance(findings, list):
        raise ValueError(f"bad expected finding {findings!r}")
    for f in findings:
        if (
            not isinstance(f, dict)
            or not isinstance(f.get("rule"), str)
            or f.get("kind") not in KINDS
        ):
            raise ValueError(f"bad expected finding {f!r}")
    unapproved = exp.get("unapproved_rules", [])
    if not isinstance(unapproved, list):
        raise ValueError(f"expected unapproved_rules to be a list, got {unapproved!r}")
    for rule in unapproved:
        if not isinstance(rule, str):
            raise ValueError(f"bad unapproved_rules entry {rule!r}")
    return exp


def input_literal(
    pack: packio.Pack, facts: dict[str, Any], subs: dict[str, str] | None = None
) -> str:
    """``subs``: verdicts of the delegated packs (inputs of this pack's model). Facts that only
    delegated packs declare are not part of this pack's input."""
    fields = []
    accepted = RefPack(pack.path).all_facts() if pack.subpacks else {}
    for name, v in facts.items():
        f = pack.by_name.get(name)
        if f is None and name in accepted:
            continue
        if f is None:
            raise ValueError(f"undeclared fact {name!r}")
        if v is None:
            continue
        if f.type == "bool":
            if not isinstance(v, bool):
                raise ValueError(f"fact {name!r} is bool, got {v!r}")
            lit = "true" if v else "false"
        elif f.type == "int":
            if isinstance(v, bool) or not isinstance(v, int):
                raise ValueError(f"fact {name!r} is int, got {v!r}")
            lit = f"({v})"
        else:
            if not isinstance(v, str) or v not in f.values:
                raise ValueError(f"fact {name!r}: {v!r} not in {list(f.values)}")
            lit = f"V.{lean_name(f.name)}.{lean_name(v)}"
        fields.append(f"{lean_name(name)} := some {lit}")
    for sp, verdict in (subs or {}).items():
        fields.append(f"{sub_field(sp)} := some .{LEAN_VERDICT[verdict]}")
    if not fields:
        return "{}"
    return "{ " + ",\n    ".join(fields) + " }"


def expected_statement(exp: dict[str, Any]) -> tuple[str, str]:
    """(statement, proof term) about ``pk.decision input.toEnv``."""
    d = "(pk.decision input.toEnv)"
    parts = [f"{d}.verdict = .{VERDICTS[exp['verdict']]}"]
    if "findings" in exp:
        fs = ", ".join(f"({lean_str(f['rule'])}, .{f['kind']})" for f in exp["findings"])
        parts.append(f"{d}.findings = [{fs}]")
    if "unapproved_rules" in exp:
        parts.append(
            f"{d}.unapproved = [{', '.join(lean_str(r) for r in exp['unapproved_rules'])}]"
        )
    proof = "rfl" if len(parts) == 1 else "⟨" + ", ".join("rfl" for _ in parts) + "⟩"
    return " ∧\n      ".join(parts), proof


def certificate_source(
    pack: packio.Pack,
    facts: dict[str, Any],
    exp: dict[str, Any],
    label: str = "",
    require_approved: bool | None = None,
    subs: dict[str, CertResult] | None = None,
    lexcore: str | None = None,
    bridged: bool = False,
) -> str:
    """``lexcore``: the verdict the bridged lexcore model gives on this input (in scope), or
    ``None``; ``bridged``: the pack has a lexcore bridge."""
    stmt, proof = expected_statement(exp)
    pk = (
        "pack"
        if require_approved is None
        else (f"{{ pack with requireApproved := {'true' if require_approved else 'false'} }}")
    )
    facts_json = json.dumps(facts, sort_keys=True)
    sub_doc = ""
    for sp, res in (subs or {}).items():
        sub_doc += (
            f"Delegated pack `{sp}`: verdict `{res.expected['verdict']}` (an input below), proved "
            f"on the same facts by `{res.cert_file}` (sha256:{res.cert_sha256}), theorem "
            f"`CarveoutCert.certified`. This certificate is conditional on that one.\n"
        )
    sub_verdicts = {sp: r.expected["verdict"] for sp, r in (subs or {}).items()}
    imports = "import CarveoutPack.Pack\n" + (
        "import CarveoutPack.LexcoreBridge\n" if bridged else ""
    )
    lex = ""
    if lexcore is not None:
        lex = f"""
set_option maxRecDepth 100000 in
/-- lexcore: the lexcore model the pack's bridge imports gives `{lexcore}` on this input. Proved
through the bridge's general theorem `CarveoutPack.LexcoreBridge.agrees` (in scope, the pack
without the approval gate decides exactly as lexcore's model) from the pack's own evaluation. -/
theorem lexcore_agrees : LexcoreBridge.lexcoreVerdict input.toEnv = .{VERDICTS[lexcore]} := by
  rw [← LexcoreBridge.agrees input.toEnv (by first | rfl | decide +kernel)]
  first
  | rfl
  | decide +kernel

#print axioms CarveoutCert.lexcore_agrees
"""
    elif bridged:
        lex = (
            "\n-- lexcore: the input is not in the pack's scope; the bridge claims nothing here.\n"
        )
    return f"""{imports}
/-! Certificate {doc_label(label)}— GENERATED by carveout.lean.certify.
Pack `{pack.id}` (sha256:{pack.digest}).
Input (sha256:{hashlib.sha256(facts_json.encode()).hexdigest()}): {comment_safe(facts_json)}
{comment_safe(sub_doc)}The kernel re-evaluates the SPEC semantics (`Lexcore.Pack.decision`) on this input
(by definitional unfolding, `rfl`; `decide +kernel` as a fallback). -/

namespace CarveoutCert
open Lexcore CarveoutPack

def input : Input :=
  {input_literal(pack, facts, sub_verdicts)}

/-- The pack as checked (`require_approved` = {"pack default" if require_approved is None else require_approved}). -/
def pk : Pack := {pk}

-- Large packs (e.g. uk-financial-promotion's FPO exemptions) unfold past the default depth.
set_option maxRecDepth 100000 in
theorem certified :
    {stmt} := by
  first
  | exact {proof}
  | decide +kernel

{lex}
end CarveoutCert

#print axioms CarveoutCert.certified
"""


def comment_safe(text: str) -> str:
    """Text for a Lean block comment: block comments nest, so neither ``/-`` (e.g. in a path
    such as ``/tmp/-home``) nor ``-/`` may appear."""
    return text.replace("/-", "/ -").replace("-/", "- /")


def doc_label(label: str) -> str:
    return f"`{comment_safe(label)}` " if label else ""


@dataclass
class CertResult:
    passed: bool
    wall_s: float
    build_s: float
    cert_file: str
    expected: dict
    output: str
    cert_sha256: str = ""
    sub_certificates: dict | None = None
    # The lexcore model's verdict on this input, proved by `lexcore_agrees` (bridged packs, in
    # scope only).
    lexcore_verdict: str | None = None

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


def run_certificate(
    project: Path, src: str, name: str, theorems: tuple[str, ...] = ("certified",)
) -> tuple[bool, float, str, Path]:
    certs = Path(project) / "Certs"
    certs.mkdir(exist_ok=True)
    path = certs / f"{name}.lean"
    path.write_text(src, encoding="utf-8")
    t0 = time.perf_counter()
    proc, _ = export.run_lake(Path(project), "env", "lean", str(path.relative_to(project)))
    dt = time.perf_counter() - t0
    out = (proc.stdout + proc.stderr).strip()
    ok = (
        proc.returncode == 0
        and all(f"'CarveoutCert.{t}'" in out for t in theorems)
        and not any(b in out for b in _BAD_AXIOMS)
    )
    return ok, dt, out, path


def certify(
    pack_dir: Path | str,
    facts: Path | str | dict,
    expected: str | dict,
    project: Path | None = None,
    name: str | None = None,
    require_approved: bool | None = None,
    status_overrides: dict[str, str] | None = None,
) -> CertResult:
    """``require_approved``: check-time option (default: the scenario's, else the pack's, else true).
    ``status_overrides`` (rule id -> status) applies to this pack and to its delegated packs."""
    project, pack, build_s = ensure_project(Path(pack_dir), project, status_overrides)
    bridged = export.bridge_file(pack_dir) is not None
    fx, req = load_facts(facts)
    if require_approved is None:
        require_approved = req
    exp = load_expected(expected, pack)
    # Delegated packs: certify each on the same facts first (their verdict is our input).
    subs: dict[str, CertResult] = {}
    ref = RefPack(pack.path) if pack.subpacks else None
    for sp in pack.subpacks:
        sub_dir = _find_pack(sp, Path(pack.path))
        sub_ref = ref.sub(sp) if ref is not None else RefPack(sub_dir)
        sf = sub_ref.all_facts()
        sfx = {k: v for k, v in fx.items() if k in sf}
        req = require_approved if require_approved is not None else ref.require_approved
        verdict = sub_ref.decide(sfx, req, status_overrides)["verdict"]
        sub_rules = {r["id"] for r in sub_ref.rules}
        sub_ov = {k: v for k, v in (status_overrides or {}).items() if k in sub_rules}
        subs[sp] = certify(
            sub_dir,
            sfx,
            {"verdict": verdict},
            None,
            f"{name or 'cert'}__{sp}",
            require_approved=req,
            status_overrides=sub_ov or None,
        )
    lexcore = lexcore_verdict(pack, fx) if bridged else None
    src = certificate_source(
        pack,
        fx,
        exp,
        label=name or "",
        require_approved=require_approved,
        subs=subs,
        lexcore=lexcore,
        bridged=bridged,
    )
    stem = name or hashlib.sha256(src.encode()).hexdigest()[:12]
    stem = "Cert_" + re.sub(r"[^A-Za-z0-9_]", "_", stem)
    thms = ("certified", "lexcore_agrees") if lexcore is not None else ("certified",)
    ok, dt, out, path = run_certificate(project, src, stem, thms)
    ok = ok and all(r.passed for r in subs.values())
    return CertResult(
        ok,
        round(dt, 3),
        round(build_s, 3),
        str(path),
        exp,
        out,
        hashlib.sha256(src.encode()).hexdigest(),
        {k: r.as_dict() for k, r in subs.items()} or None,
        lexcore,
    )


def lexcore_verdict(pack: packio.Pack, facts: dict[str, Any]) -> str | None:
    """The verdict a bridged pack's lexcore model gives on ``facts``: by the bridge's ``agrees``
    theorem, the pack's own verdict without the approval gate, when the input is in scope (else
    ``None``: the bridge claims nothing). The certificate re-proves it in Lean."""
    ref = RefPack(pack.path)
    env = {k: v for k, v in flatten(facts).items() if v is not None}
    if ref.scope is not None and ref.cond(ref.scope, env) != YES:
        return None
    return ref.decide(env, require_approved=False)["verdict"]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        prog="python -m carveout.lean.certify", description=__doc__.split("\n")[0]
    )
    ap.add_argument("pack_dir", type=Path)
    ap.add_argument("facts", type=Path)
    ap.add_argument("expected", help="path to a JSON file, or inline JSON")
    ap.add_argument("--project", type=Path, default=None, help="Lake project dir (default: cache)")
    ap.add_argument("--name", default=None, help="certificate name")
    ap.add_argument(
        "--require-approved", dest="require_approved", action="store_true", default=None
    )
    ap.add_argument("--no-require-approved", dest="require_approved", action="store_false")
    a = ap.parse_args(argv)
    try:
        res = certify(a.pack_dir, a.facts, a.expected, a.project, a.name, a.require_approved)
    except (packio.PackError, ValueError, KeyError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    d = res.as_dict()
    if res.passed:
        d.pop("output")
    print(json.dumps(d, indent=2))
    return 0 if res.passed else 1


if __name__ == "__main__":
    sys.exit(main())
