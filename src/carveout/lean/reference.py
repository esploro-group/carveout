"""A tiny reference evaluator transcribing SPEC.md § "Semantics", for differential testing only.

It works on the raw pack YAML (not on ``packio``'s typed AST, and not on ``carveout.engine``) so
that it is an independent reading of the SPEC: the Lean model is tested against it, and so is the
core engine (``difftest --engine``). Inputs map fact names (nested mappings are flattened with dots)
to values; an absent (or ``None``) fact is unknown.

Readings of points the SPEC leaves open (the Lean model and carveout.engine make the same ones):

* ``all: []`` is yes, ``any: []`` is no; an absent ``applies``/``scope`` is yes.
* ``require_approved`` is a check-time option (default true; a ``require_approved`` key in pack.yaml
  is honoured as the default). With it, any non-approved rule whose ``applies`` is not
  definitely ``no`` blocks ``compliant`` (``unapproved_rules``). Without it, a definite (``yes``)
  finding from a non-approved rule is a ``violation`` (as ``carveout.engine`` does; the SPEC text
  is silent).
* ``encoded`` exceptions without ``when`` evaluate to unknown (lint rejects them anyway);
  ``marked`` ones are ``when AND unknown`` (unknown without ``when``).
* ``{pack: [id, v]}`` runs pack ``id`` (``<pack-dir>/../<id>``, else ``$CARVEOUT_PACKS_PATH``) on
  the same input restricted to the facts it accepts, with the same ``require_approved``; an
  escalated sub-verdict is unknown, otherwise yes iff it equals ``v``.
* ``{ref: name}`` is the pack.yaml ``conditions`` entry ``name``; ``{use: id}`` in a rule's
  exceptions is the ``exceptions/*.yaml`` entry ``id``.
* Findings are listed in pack rule order (``rules/*.yaml`` sorted by file name, then file order),
  and only when the scope is ``yes``.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import yaml

YES, NO, UNKNOWN = "yes", "no", "unknown"


def t_not(a: str) -> str:
    return {YES: NO, NO: YES, UNKNOWN: UNKNOWN}[a]


def t_all(xs) -> str:
    xs = list(xs)
    if NO in xs:
        return NO
    return YES if all(x == YES for x in xs) else UNKNOWN


def t_any(xs) -> str:
    xs = list(xs)
    if YES in xs:
        return YES
    return NO if all(x == NO for x in xs) else UNKNOWN


def flatten(raw: dict[str, Any], prefix: str = "") -> dict[str, Any]:
    """``{promo: {targets_gb: true}}`` -> ``{"promo.targets_gb": true}``."""
    out: dict[str, Any] = {}
    for k, v in raw.items():
        if isinstance(v, dict):
            out.update(flatten(v, f"{prefix}{k}."))
        else:
            out[f"{prefix}{k}"] = v
    return out


def _find_pack(pack_id: str, near: Path) -> Path:
    cands = [near.parent / pack_id]
    cands += [
        Path(d) / pack_id for d in os.environ.get("CARVEOUT_PACKS_PATH", "").split(os.pathsep) if d
    ]
    for c in cands:
        if (c / "pack.yaml").is_file():
            return c
    raise FileNotFoundError(f"delegated pack {pack_id!r} not found near {near}")


class RefPack:
    def __init__(self, pack_dir: Path | str, _stack: tuple[str, ...] = ()):
        pack_dir = Path(pack_dir)
        self.dir = pack_dir
        head = yaml.safe_load((pack_dir / "pack.yaml").read_text(encoding="utf-8"))
        self.id = head["pack"]
        if self.id in _stack:
            raise ValueError("delegation cycle: " + " -> ".join((*_stack, self.id)))
        self._stack = (*_stack, self.id)
        self.facts: dict[str, dict] = head["facts"]
        self.defs: dict[str, Any] = head.get("conditions") or {}
        self.scope = head.get("scope")
        self.require_approved = head.get("require_approved", True)
        self.rules: list[dict] = []
        self.subs: dict[str, RefPack] = {}
        shared: dict[str, dict] = {}
        exc_dir = pack_dir / "exceptions"
        for f in sorted(exc_dir.glob("*.yaml")):
            for e in yaml.safe_load(f.read_text(encoding="utf-8")) or []:
                shared[e["id"]] = e
        files = sorted((pack_dir / "rules").glob("*.yaml"))
        for f in files:
            doc = yaml.safe_load(f.read_text(encoding="utf-8")) or []
            for r in [doc] if isinstance(doc, dict) else doc:
                r = dict(r)
                r["exceptions"] = [
                    shared[e["use"]] if isinstance(e, dict) and "use" in e else e
                    for e in r.get("exceptions") or []
                ]
                self.rules.append(r)

    def sub(self, pack_id: str) -> RefPack:
        if pack_id not in self.subs:
            self.subs[pack_id] = RefPack(_find_pack(pack_id, self.dir), self._stack)
        return self.subs[pack_id]

    def all_facts(self) -> dict[str, dict]:
        """Facts accepted as input: this pack's and those of the packs it delegates to."""
        out = dict(self.facts)
        for pid in self.delegated():
            for k, v in self.sub(pid).all_facts().items():
                out.setdefault(k, v)
        return out

    def delegated(self) -> list[str]:
        found: set[str] = set()

        def walk(c: Any) -> None:
            if isinstance(c, dict) and len(c) == 1:
                ((op, arg),) = c.items()
                if op == "pack":
                    found.add(arg[0])
                elif op == "ref":
                    walk(self.defs[arg])
                elif op == "not":
                    walk(arg)
                elif op in ("all", "any"):
                    for x in arg:
                        walk(x)

        walk(self.scope)
        for r in self.rules:
            walk(r.get("applies"))
            walk(r.get("violated"))
            for e in r.get("exceptions") or []:
                walk(e.get("when"))
        return sorted(found)

    # -- input validation ------------------------------------------------------------------
    def check_input(self, env: dict[str, Any]) -> None:
        facts = self.all_facts()
        for k, v in env.items():
            if k not in facts:
                raise KeyError(f"undeclared fact {k!r}")
            if v is None:
                continue
            ty = facts[k]["type"]
            ok = (
                (ty == "bool" and isinstance(v, bool))
                or (ty == "int" and isinstance(v, int) and not isinstance(v, bool))
                or (ty == "enum" and isinstance(v, str) and v in facts[k]["values"])
            )
            if not ok:
                raise ValueError(f"fact {k!r}: value {v!r} does not match {facts[k]}")

    # -- conditions ------------------------------------------------------------------------
    def cond(self, c: Any, env: dict[str, Any]) -> str:
        if isinstance(c, str):
            v = env.get(c)
            return UNKNOWN if v is None else (YES if v is True else NO)
        ((op, arg),) = c.items()
        if op == "ref":
            return self.cond(self.defs[arg], env)
        if op == "pack":
            got = self.sub_verdicts.get(arg[0])
            if got is None or got == "escalate":
                return UNKNOWN
            return YES if got == arg[1] else NO
        if op == "not":
            return t_not(self.cond(arg, env))
        if op == "all":
            return t_all(self.cond(x, env) for x in arg)
        if op == "any":
            return t_any(self.cond(x, env) for x in arg)
        fact, rhs = arg
        v = env.get(fact)
        if v is None:
            return UNKNOWN
        if op == "eq":
            res = v == rhs and type(v) is type(rhs)
        elif op == "in":
            res = any(v == x and type(v) is type(x) for x in rhs)
        elif op == "ge":
            res = v >= rhs
        elif op == "gt":
            res = v > rhs
        elif op == "le":
            res = v <= rhs
        elif op == "lt":
            res = v < rhs
        else:  # pragma: no cover
            raise ValueError(op)
        return YES if res else NO

    def exception_value(self, e: dict, env: dict[str, Any]) -> str:
        st = e["status"]
        if st == "encoded":
            return self.cond(e["when"], env) if e.get("when") is not None else UNKNOWN
        if st == "marked":
            if e.get("when") is None:
                return UNKNOWN
            return t_all([self.cond(e["when"], env), UNKNOWN])
        return NO  # excluded

    def fires(self, r: dict, env: dict[str, Any]) -> str:
        a = self.cond(r["applies"], env) if r.get("applies") is not None else YES
        v = self.cond(r["violated"], env)
        e = t_any(self.exception_value(x, env) for x in r.get("exceptions") or [])
        return t_all([a, v, t_not(e)])

    # -- pack verdict ----------------------------------------------------------------------
    def decide(
        self,
        env: dict[str, Any],
        require_approved: bool | None = None,
        status: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        """``status`` optionally overrides rule statuses (e.g. the engine's effective status)."""
        env = {k: v for k, v in flatten(env).items()}
        self.check_input(env)
        env = {k: v for k, v in env.items() if v is not None}
        req = self.require_approved if require_approved is None else require_approved
        self.sub_verdicts: dict[str, str] = {}
        for pid in self.delegated():
            sp = self.sub(pid)
            sf = sp.all_facts()
            self.sub_verdicts[pid] = sp.decide(  # rule ids are global: same overrides
                {k: v for k, v in env.items() if k in sf}, req, status
            )["verdict"]
        scope = self.cond(self.scope, env) if self.scope is not None else YES
        # `sub_verdicts` only for a delegating pack (keeps plain decisions unchanged).
        subs = {"sub_verdicts": dict(self.sub_verdicts)} if self.sub_verdicts else {}
        if scope == NO:
            return {"verdict": "not_applicable", "findings": [], "unapproved_rules": [], **subs}
        if scope == UNKNOWN:
            return {"verdict": "escalate", "findings": [], "unapproved_rules": [], **subs}
        findings, unapproved, violation = [], [], False
        for r in self.rules:
            st = (status or {}).get(r["id"], r.get("status", "draft"))
            f = self.fires(r, env)
            if f != NO:
                findings.append({"rule": r["id"], "kind": "violation" if f == YES else "escalate"})
                if f == YES and (st == "approved" or not req):
                    violation = True
            applies = self.cond(r["applies"], env) if r.get("applies") is not None else YES
            if req and st != "approved" and applies != NO:
                unapproved.append(r["id"])
        if violation:
            verdict = "violation"
        elif findings or unapproved:
            verdict = "escalate"
        else:
            verdict = "compliant"
        return {"verdict": verdict, "findings": findings, "unapproved_rules": unapproved, **subs}


def decide(
    pack_dir: Path | str, env: dict[str, Any], require_approved: bool | None = None
) -> dict[str, Any]:
    return RefPack(pack_dir).decide(env, require_approved)
