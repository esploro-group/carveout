"""Pack lint (blocking in CI). Rule numbers follow SPEC.md "Lint":

- L1 every exception marker of every provision a rule cites is handled by one of its exceptions;
- L2 citations resolve, facts are declared and well-typed, enum values exist, ``handles`` resolve;
- L3 stale hashes: corpus text vs its hash, and a rule's ``cited_sha256`` vs the corpus;
- L4 ``marked``/``excluded`` exceptions have a reason, ``encoded`` ones a ``when``;
- L5 scenarios produce the expected verdict and finding set;
- L6 (warning) a condition that is constant in two-valued logic but can be unknown under strong
  Kleene (``R OR NOT R``): it escalates spuriously when the shared fact is unknown.

Delegation (``{pack: [id, verdict]}``), shared exceptions (``use:``), scope handles and fact
handles are checked under L1/L2/L4 as described in SPEC.md.

Every issue carries the file and rule id it is about.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .corpus import split_marker_ref
from .model import (
    AllOf,
    AnyOf,
    Cmp,
    Condition,
    Eq,
    FactRef,
    In,
    Not,
    Pack,
    PackRef,
    Rule,
)


@dataclass(frozen=True)
class LintIssue:
    code: str  # L1..L5
    message: str
    file: str | None = None
    rule_id: str | None = None
    severity: str = "error"
    blocking: bool = True  # blocks engine.check (L3 staleness and L5 do not)

    def __str__(self) -> str:
        loc = ": ".join(x for x in (self.file, self.rule_id) if x)
        return f"{loc}: [{self.code}] {self.message}" if loc else f"[{self.code}] {self.message}"

    def to_dict(self) -> dict[str, Any]:
        return {
            "code": self.code,
            "severity": self.severity,
            "file": self.file,
            "rule_id": self.rule_id,
            "message": self.message,
        }


# ---------------------------------------------------------------------------
# Conditions vs fact schema (L2)
# ---------------------------------------------------------------------------


def _is_int(v: object) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


def _value_ok(spec_type: str, values: list[str] | None, v: object) -> bool:
    if spec_type == "bool":
        return isinstance(v, bool)
    if spec_type == "int":
        return _is_int(v)
    return isinstance(v, str) and v in (values or [])


def condition_problems(pack: Pack, cond: Condition) -> list[str]:
    """Undeclared facts, ill-typed uses and unknown enum values in a condition."""
    out: list[str] = []

    def spec_for(name: str):
        s = pack.facts.get(name)
        if s is None:
            out.append(f"fact {name!r} is not declared in pack.yaml")
        return s

    def walk(c: Condition) -> None:
        if isinstance(c, FactRef):
            s = spec_for(c.fact)
            if s is not None and s.type != "bool":
                out.append(
                    f"fact {c.fact!r} is {s.type}; only bool facts can be used bare "
                    f"(use eq/in/ge/gt/le/lt)"
                )
        elif isinstance(c, Not):
            walk(c.cond)
        elif isinstance(c, (AllOf, AnyOf)):
            for x in c.conds:
                walk(x)
        elif isinstance(c, (Eq, In)):
            s = spec_for(c.fact)
            vals = [c.value] if isinstance(c, Eq) else list(c.values)
            if s is not None:
                for v in vals:
                    if not _value_ok(s.type, s.values, v):
                        if s.type == "enum":
                            out.append(
                                f"value {v!r} is not one of the enum values of {c.fact!r}: "
                                f"{s.values}"
                            )
                        else:
                            out.append(f"value {v!r} does not match {s.type} fact {c.fact!r}")
        elif isinstance(c, Cmp):
            s = spec_for(c.fact)
            if s is not None and s.type != "int":
                out.append(f"{c.op} needs an int fact; {c.fact!r} is {s.type}")
        elif isinstance(c, PackRef) and c.pack not in pack.delegates:
            out.append(f"delegated pack {c.pack!r} is not loaded")

    walk(cond)
    return out


# ---------------------------------------------------------------------------
# Static checks
# ---------------------------------------------------------------------------


def fact_handles(pack: Pack, facts: set[str]) -> set[str]:
    """Markers accounted for by the definitions of ``facts`` (FactSpec ``handles``)."""
    return {h for f in facts if f in pack.facts for h in pack.facts[f].handles}


def _marker_issues(pack: Pack, what: str, h: str, cited: set[str]) -> str | None:
    """L2 problem with a ``handles`` entry, or None."""
    corpus = pack.corpus_index
    try:
        pid, mid = split_marker_ref(h)
    except ValueError as e:
        return f"{what}: {e}"
    prov = corpus.get(pid)
    if prov is None:
        return f"{what} handles {h!r}, but provision {pid!r} is not in the corpus"
    if prov.marker(mid) is None:
        return (
            f"{what} handles {h!r}, but {pid!r} has no marker {mid!r} "
            f"(markers: {[m.marker_id for m in prov.exception_markers]})"
        )
    if pid not in cited:
        return f"{what} handles {h!r}, but does not cite {pid!r}"
    return None


def _unhandled(pack: Pack, cites: list[str], handled: set[str]):
    corpus = pack.corpus_index
    for c in cites:
        prov = corpus.get(c)
        if prov is None:
            continue
        for m in prov.exception_markers:
            ref = f"{c}#{m.marker_id}"
            if ref not in handled:
                snippet = (m.text[:80] + "...") if len(m.text) > 80 else m.text
                yield ref, m, snippet


def _rule_static(pack: Pack, rule: Rule) -> list[LintIssue]:
    corpus = pack.corpus_index
    f, rid = rule.source_file, rule.id
    out: list[LintIssue] = []

    def add(code: str, msg: str, *, blocking: bool = True) -> None:
        out.append(LintIssue(code, msg, f, rid, blocking=blocking))

    # L2: citations resolve.
    for c in rule.cites:
        if c not in corpus:
            add(
                "L2",
                f"citation {c!r} does not resolve to a corpus provision "
                f"(pack corpus docs: {pack.corpus})",
            )
    for ex in rule.exceptions:
        for c in ex.cites:
            if c not in corpus:
                add(
                    "L2",
                    f"exception {ex.id!r}: citation {c!r} does not resolve to a corpus provision",
                )

    # L2: facts and enum values.
    for label, cond in (("applies", rule.applies), ("violated", rule.violated)):
        for p in condition_problems(pack, cond):
            add("L2", f"{label}: {p}")
    for ex in rule.exceptions:
        if ex.when is not None:
            for p in condition_problems(pack, ex.when):
                add("L2", f"exception {ex.id!r} when: {p}")

    # L2: duplicate exception ids; handles resolve to a marker of a provision this rule cites.
    for ex_id, n in Counter(ex.id for ex in rule.exceptions).items():
        if n > 1:
            add("L2", f"exception id {ex_id!r} is used {n} times")
    cited_here = set(rule.cites)
    for ex in rule.exceptions:
        for h in ex.handles:
            try:
                pid, mid = split_marker_ref(h)
            except ValueError as e:
                add("L2", f"exception {ex.id!r}: {e}")
                continue
            prov = corpus.get(pid)
            if prov is None:
                add(
                    "L2",
                    f"exception {ex.id!r} handles {h!r}, but provision {pid!r} is not in "
                    f"the corpus",
                )
            elif prov.marker(mid) is None:
                add(
                    "L2",
                    f"exception {ex.id!r} handles {h!r}, but {pid!r} has no marker "
                    f"{mid!r} (markers: {[m.marker_id for m in prov.exception_markers]})",
                )
            elif pid not in cited_here and pid not in ex.cites:
                add(
                    "L2",
                    f"exception {ex.id!r} handles {h!r}, but neither the rule nor the "
                    f"exception cites {pid!r}",
                )

    # L1: every marker of every provision the rule cites -- its own ``cites`` and every
    # exception's ``cites`` (``rule.all_cites()``) -- is handled by some exception of the rule,
    # or by the definition of a fact the rule uses (FactSpec ``handles``).
    handled = {h for ex in rule.exceptions for h in ex.handles}
    handled |= fact_handles(pack, rule.facts())
    for c in rule.all_cites():
        prov = corpus.get(c)
        if prov is None:
            continue
        for m in prov.exception_markers:
            ref = f"{c}#{m.marker_id}"
            if ref not in handled:
                snippet = (m.text[:80] + "...") if len(m.text) > 80 else m.text
                add(
                    "L1",
                    f"exception marker {ref} ({m.kind}: {snippet!r}) is not handled by "
                    f"any exception of this rule; encode it, mark it, or exclude it "
                    f"with a reason",
                )

    # L3: recorded review hashes vs corpus (stale -> the rule counts as draft).
    all_cites = rule.all_cites()
    for c, recorded in sorted(rule.cited_sha256.items()):
        if c not in all_cites:
            add("L3", f"cited_sha256 has an entry for {c!r}, which the rule does not cite")
            continue
        current = corpus.sha256_of(c)
        if current is not None and recorded != current:
            add(
                "L3",
                f"stale: {c!r} changed since review (recorded {recorded[:12]}..., corpus "
                f"{current[:12]}...); the rule counts as draft until re-reviewed",
                blocking=False,
            )
    if rule.status in ("reviewed", "approved"):
        missing = [c for c in all_cites if c not in rule.cited_sha256]
        if missing:
            add(
                "L3",
                f"rule is {rule.status} but has no cited_sha256 for {missing}; it counts "
                f"as draft until the reviewed text is pinned",
                blocking=False,
            )
        if not rule.review.by or not rule.review.at:
            add("L4", f"rule is {rule.status} but review.by / review.at are not recorded")

    # L4: exception completeness.
    for ex in rule.exceptions:
        if ex.status in ("marked", "excluded") and not (ex.reason or "").strip():
            add("L4", f"exception {ex.id!r} is {ex.status} but has no reason")
        if ex.status == "encoded" and ex.when is None:
            add("L4", f"exception {ex.id!r} is encoded but has no 'when' condition")
    return out


def static_issues(pack: Pack) -> list[LintIssue]:
    """L1-L4 (everything except running scenarios)."""
    corpus = pack.corpus_index
    hf = pack.header_file
    out: list[LintIssue] = []
    if corpus is None:
        return [LintIssue("L2", "no corpus attached to pack", hf)]
    for doc in corpus.missing_docs:
        out.append(LintIssue("L2", f"corpus doc {doc!r} not found in any corpus root", hf))
    for err in corpus.errors:
        out.append(LintIssue("L2", f"corpus error: {err}", hf))
    for pid in corpus.duplicates:
        out.append(LintIssue("L2", f"duplicate corpus provision id {pid!r}", hf))
    # L3: corpus text vs its own hash.
    for pid, prov in corpus.provisions.items():
        computed = prov.computed_sha256()
        if computed is not None and computed != prov.sha256:
            src = corpus.files.get(corpus.doc_of(pid) or "")
            out.append(
                LintIssue(
                    "L3",
                    f"corpus provision {pid!r}: sha256 does not match its normalised text",
                    str(src) if src else hf,
                )
            )
    # Header.
    if pack.scope is not None:
        for p in condition_problems(pack, pack.scope):
            out.append(LintIssue("L2", f"scope: {p}", hf))
    for c in pack.scope_cites:
        if c not in corpus:
            out.append(LintIssue("L2", f"scope citation {c!r} does not resolve", hf))
    # Scope handles: L2 resolution, L4 reasons, L1 every scope_cites marker handled.
    for sh_id, n in Counter(sh.id for sh in pack.scope_handles).items():
        if n > 1:
            out.append(LintIssue("L2", f"scope_handles id {sh_id!r} is used {n} times", hf))
    for sh in pack.scope_handles:
        for h in sh.handles:
            p = _marker_issues(pack, f"scope_handles {sh.id!r}", h, set(pack.scope_cites))
            if p:
                out.append(LintIssue("L2", p, hf))
        if not (sh.reason or "").strip():
            out.append(
                LintIssue("L4", f"scope_handles {sh.id!r} is {sh.status} but has no reason", hf)
            )
    scope_facts = pack.scope.facts() if pack.scope is not None else set()
    scope_handled = {h for sh in pack.scope_handles for h in sh.handles}
    scope_handled |= fact_handles(pack, scope_facts)
    for ref, m, snippet in _unhandled(pack, list(pack.scope_cites), scope_handled):
        out.append(
            LintIssue(
                "L1",
                f"exception marker {ref} ({m.kind}: {snippet!r}) in a scope "
                f"citation is not handled by scope_handles or by a scope "
                f"fact's definition",
                hf,
            )
        )
    # Fact definitions: L2 cites/handles resolve, L4 doc. A fact handles only the markers its
    # definition folds in; the other markers of a cited provision stay with the rules (L1).
    for name, spec in pack.facts.items():
        # The top-level `evidence` key in a facts file is reserved for source references
        # (issue #126); a fact named `evidence` or `evidence.*` would collide with it.
        if name == "evidence" or name.startswith("evidence."):
            out.append(
                LintIssue("L2", f"fact {name!r} is in the reserved 'evidence' namespace", hf)
            )
        for c in spec.cites:
            if c not in corpus:
                out.append(LintIssue("L2", f"fact {name!r}: citation {c!r} does not resolve", hf))
        for h in spec.handles:
            p = _marker_issues(pack, f"fact {name!r}", h, set(spec.cites))
            if p:
                out.append(LintIssue("L2", p, hf))
        if (spec.cites or spec.handles) and not (spec.doc or "").strip():
            out.append(
                LintIssue(
                    "L4",
                    f"fact {name!r} handles carve-outs but has no doc "
                    f"saying how they are folded into its definition",
                    hf,
                )
            )
    # Shared exceptions that no rule uses.
    used = {ex.shared for r in pack.rules for ex in r.exceptions if ex.shared}
    for sid, ex in pack.shared_exceptions.items():
        if sid not in used:
            out.append(
                LintIssue(
                    "L2",
                    f"shared exception {sid!r} is not used by any rule",
                    ex._shared_file,
                    severity="warning",
                    blocking=False,
                )
            )
    if pack.path:
        pdir = Path(pack.path)
        for sub in ("rules", "exceptions", "scenarios"):
            for yml in sorted((pdir / sub).glob("*.yml")):
                if not yml.is_file():
                    continue
                rel = yml.relative_to(pdir).as_posix()
                out.append(
                    LintIssue(
                        "L2",
                        f"{rel!r} uses '.yml' and is ignored; rename it to '.yaml'",
                        str(yml),
                        severity="warning",
                        blocking=False,
                    )
                )
    out.extend(_delegation_issues(pack))
    out.extend(_kleene_warnings(pack))
    for rid, n in Counter(r.id for r in pack.rules).items():
        if n > 1:
            out.append(LintIssue("L2", f"rule id {rid!r} is defined {n} times", hf, rid))
    for rule in pack.rules:
        out.extend(_rule_static(pack, rule))
    return out


def _delegation_issues(pack: Pack) -> list[LintIssue]:
    """L2: delegated packs load, are acyclic, lint clean (blocking issues), and declare shared
    facts with the same type; L2 warning: ``{pack: [id, escalate]}`` can never be yes."""
    hf = pack.header_file
    out = [LintIssue("L2", e, hf) for e in pack._delegation_errors]
    for pid, sub in sorted(pack.delegates.items()):
        if sub is None:
            continue
        bad = blocking_issues(sub)
        if bad:
            out.append(
                LintIssue(
                    "L2",
                    f"delegated pack {pid!r} has {len(bad)} blocking lint error(s), e.g. {bad[0]}",
                    hf,
                )
            )
        for name, spec in sub.all_fact_specs().items():
            mine = pack.facts.get(name)
            if mine is not None and (mine.type, mine.values) != (spec.type, spec.values):
                out.append(
                    LintIssue(
                        "L2",
                        f"fact {name!r} is declared differently here "
                        f"({mine.type} {mine.values or ''}) and by delegated "
                        f"pack {pid!r} ({spec.type} {spec.values or ''}); "
                        f"the same input feeds both",
                        hf,
                    )
                )
    conds = [("scope", None, pack.scope)] if pack.scope is not None else []
    for r in pack.rules:
        conds += [(r.source_file, r.id, c) for c in r.conditions()]

    def refs(c: Condition):
        if isinstance(c, PackRef):
            yield c
        elif isinstance(c, Not):
            yield from refs(c.cond)
        elif isinstance(c, (AllOf, AnyOf)):
            for x in c.conds:
                yield from refs(x)

    for f, rid, c in conds:
        for ref in refs(c):
            if ref.verdict == "escalate":
                out.append(
                    LintIssue(
                        "L2",
                        f"{{pack: [{ref.pack}, escalate]}} is never yes (an escalated "
                        f"sub-verdict is unknown); it is no or unknown only",
                        hf if f == "scope" else f,
                        rid,
                        severity="warning",
                        blocking=False,
                    )
                )
    return out


# ---------------------------------------------------------------------------
# L6 (warning): two-valued constants that Kleene logic leaves unknown
# ---------------------------------------------------------------------------

_MAX_ASSIGNMENTS = 4096


def _domains(pack: Pack, cond: Condition) -> dict[str, list[Any]] | None:
    consts: dict[str, set[int]] = {}

    def walk(c: Condition) -> None:
        if isinstance(c, Cmp):
            consts.setdefault(c.fact, set()).update({c.value - 1, c.value, c.value + 1})
        elif (
            isinstance(c, (Eq, In))
            and pack.facts.get(c.fact) is not None
            and pack.facts[c.fact].type == "int"
        ):
            for v in [c.value] if isinstance(c, Eq) else c.values:
                if _is_int(v):
                    consts.setdefault(c.fact, set()).update({v - 1, v, v + 1})
        elif isinstance(c, Not):
            walk(c.cond)
        elif isinstance(c, (AllOf, AnyOf)):
            for x in c.conds:
                walk(x)

    walk(cond)
    out: dict[str, list[Any]] = {}
    for f in sorted(cond.facts()):
        spec = pack.facts.get(f)
        if spec is None:
            return None
        out[f] = (
            [True, False]
            if spec.type == "bool"
            else list(spec.values or [])
            if spec.type == "enum"
            else sorted(consts.get(f, {0}))
        )
    return out


def kleene_gap(pack: Pack, cond: Condition) -> Any:
    """``(value, facts)`` if ``cond`` (no delegation) is constant ``value`` over every two-valued
    assignment of its facts, yet unknown when they are all unknown; else None."""
    import itertools

    from .engine import eval_condition
    from .model import Tri

    # L2 reports ill-typed conditions; L6 must not evaluate them.
    if cond.packs() or not cond.facts() or condition_problems(pack, cond):
        return None
    doms = _domains(pack, cond)
    if doms is None:
        return None
    n = 1
    for d in doms.values():
        n *= max(len(d), 1)
    if n > _MAX_ASSIGNMENTS:
        return None
    names = list(doms)
    seen: set[Tri] = set()
    for combo in itertools.product(*(doms[k] for k in names)):
        seen.add(eval_condition(cond, dict(zip(names, combo, strict=True))))
        if len(seen) > 1:
            return None
    if len(seen) == 1 and eval_condition(cond, {}) is Tri.UNKNOWN:
        return next(iter(seen)), names
    return None


def _kleene_warnings(pack: Pack) -> list[LintIssue]:
    out: list[LintIssue] = []

    def check(f: str | None, rid: str | None, label: str, c: Condition) -> bool:
        """Warn on the innermost compound sub-conditions with a gap; True if any warned."""
        warned = False
        if isinstance(c, Not):
            return check(f, rid, label, c.cond)
        if isinstance(c, (AllOf, AnyOf)):
            for x in c.conds:
                warned |= check(f, rid, label, x)
            if not warned:
                gap = kleene_gap(pack, c)
                if gap is not None:
                    val, facts = gap
                    out.append(
                        LintIssue(
                            "L6",
                            f"{label}: {c.render()!r} is always {val} in two-valued logic "
                            f"but unknown under Kleene logic when {', '.join(facts)} "
                            f"is unknown; rewrite it (it escalates spuriously)",
                            f,
                            rid,
                            severity="warning",
                            blocking=False,
                        )
                    )
                    warned = True
        return warned

    if pack.scope is not None:
        check(pack.header_file, None, "scope", pack.scope)
    for r in pack.rules:
        w = check(r.source_file, r.id, "applies", r.applies)
        w |= check(r.source_file, r.id, "violated", r.violated)
        for ex in r.exceptions:
            if ex.when is not None:
                w |= check(r.source_file, r.id, f"exception {ex.id!r} when", ex.when)
        if w:
            continue
        # The rule as a whole: A AND V AND NOT (encoded exceptions) can be a two-valued
        # contradiction (never fires) that Kleene logic still escalates.
        enc = [ex.when for ex in r.exceptions if ex.status == "encoded" and ex.when]
        whole = AllOf((r.applies, r.violated, Not(AnyOf(tuple(enc)))))
        if not any(ex.status == "marked" for ex in r.exceptions):
            gap = kleene_gap(pack, whole)
            if gap is not None and gap[0].name == "NO":
                out.append(
                    LintIssue(
                        "L6",
                        f"rule can never fire in two-valued logic, but escalates under "
                        f"Kleene logic when {', '.join(gap[1])} is unknown (an exception "
                        f"restates the negation of applies/violated?)",
                        r.source_file,
                        r.id,
                        severity="warning",
                        blocking=False,
                    )
                )
    return out


def blocking_issues(pack: Pack) -> list[LintIssue]:
    """Static issues that make the pack unusable for decisions (cached on the pack)."""
    if pack._blocking_cache is None:
        pack._blocking_cache = [i for i in static_issues(pack) if i.blocking]
    return list(pack._blocking_cache)


# ---------------------------------------------------------------------------
# L5: scenarios
# ---------------------------------------------------------------------------


def scenario_issues(pack: Pack) -> list[LintIssue]:
    from .engine import InputError, PackInvalid, check

    out: list[LintIssue] = []
    for sc in pack.scenarios:
        f = sc.source_file
        try:
            d = check(
                pack,
                sc.facts,
                require_approved=sc.require_approved,
                decided_at="1970-01-01T00:00:00Z",
            )
        except PackInvalid:
            out.append(
                LintIssue("L5", "cannot run scenarios: pack has blocking lint errors", f, sc.name)
            )
            return out
        except InputError as e:
            out.append(LintIssue("L5", f"scenario facts invalid: {e}", f, sc.name))
            continue
        got = {x.rule: x.kind for x in d.findings}
        problems = []
        if d.verdict.value != sc.expect.verdict:
            problems.append(f"verdict {d.verdict.value!r}, expected {sc.expect.verdict!r}")
        if got != sc.expect.findings:
            missing = {k: v for k, v in sc.expect.findings.items() if got.get(k) != v}
            extra = {k: v for k, v in got.items() if sc.expect.findings.get(k) != v}
            problems.append(
                f"findings differ: missing/wrong {missing or '{}'}, unexpected {extra or '{}'}"
            )
        if problems:
            out.append(LintIssue("L5", "; ".join(problems), f, sc.name))
    return out


def lint_pack(pack: Pack, scenarios: bool = True) -> list[LintIssue]:
    issues = static_issues(pack)
    if scenarios:
        issues += scenario_issues(pack)
    return issues


# ---------------------------------------------------------------------------
# Reports (coverage and rule explanations)
# ---------------------------------------------------------------------------


def pack_report(pack: Pack, run_scenarios: bool = True) -> dict[str, Any]:
    """Coverage report: rules by (declared and effective) status, exceptions by status with their
    reasons, markers and whether each is handled, and lint results."""
    from .engine import effective_status
    from .provenance import pack_digest

    corpus = pack.corpus_index
    issues = lint_pack(pack, scenarios=run_scenarios)
    rules_by_status: dict[str, list[str]] = {"draft": [], "reviewed": [], "approved": []}
    effective: dict[str, list[str]] = {"draft": [], "reviewed": [], "approved": []}
    exceptions: dict[str, list[dict[str, Any]]] = {"encoded": [], "marked": [], "excluded": []}
    markers: list[dict[str, Any]] = []
    for r in pack.rules:
        rules_by_status[r.status].append(r.id)
        effective[effective_status(pack, r)].append(r.id)
        for ex in r.exceptions:
            exceptions[ex.status].append(
                {
                    "rule": r.id,
                    "id": ex.id,
                    "shared": ex.shared,
                    "handles": list(ex.handles),
                    "cites": list(ex.cites),
                    "when": ex.when.render() if ex.when else None,
                    "reason": (ex.reason or "").strip() or None,
                }
            )
        handled_by: dict[str, tuple[str, str]] = {}
        for f in sorted(r.facts()):
            for h in pack.facts[f].handles if f in pack.facts else []:
                handled_by.setdefault(h, (f"fact:{f}", "definitional"))
        for ex in r.exceptions:
            for h in ex.handles:
                handled_by[h] = (ex.id, ex.status)
        for c in r.all_cites():
            prov = corpus.get(c) if corpus is not None else None
            if prov is None:
                continue
            for m in prov.exception_markers:
                ref = f"{c}#{m.marker_id}"
                ex_id, status = handled_by.get(ref, (None, None))
                markers.append(
                    {
                        "rule": r.id,
                        "marker": ref,
                        "kind": m.kind,
                        "text": m.text,
                        "handled_by": ex_id,
                        "status": status,
                    }
                )
    scope_by = {h: (f"scope:{sh.id}", sh.status) for sh in pack.scope_handles for h in sh.handles}
    for f in sorted(pack.scope.facts() if pack.scope is not None else set()):
        for h in pack.facts[f].handles if f in pack.facts else []:
            scope_by.setdefault(h, (f"fact:{f}", "definitional"))
    for c in pack.scope_cites:
        prov = corpus.get(c) if corpus is not None else None
        for m in prov.exception_markers if prov is not None else []:
            ref = f"{c}#{m.marker_id}"
            ex_id, status = scope_by.get(ref, (None, None))
            markers.append(
                {
                    "rule": "(scope)",
                    "marker": ref,
                    "kind": m.kind,
                    "text": m.text,
                    "handled_by": ex_id,
                    "status": status,
                }
            )
    scen = [i for i in issues if i.code == "L5"]
    blocked = bool(blocking_issues(pack)) if run_scenarios else False
    return {
        "pack": pack.pack,
        "version": pack.version,
        "title": pack.title,
        "pack_digest": pack_digest(pack),
        "corpus": {
            "docs": {d: str(p) for d, p in corpus.files.items()} if corpus else {},
            "missing_docs": list(corpus.missing_docs) if corpus else [],
            "licences": sorted({p.licence or "?" for p in corpus.provisions.values()})
            if corpus
            else [],
        },
        "rules": {
            "total": len(pack.rules),
            "by_status": rules_by_status,
            "by_effective_status": effective,
        },
        "exceptions": exceptions,
        "shared_exceptions": {
            sid: {
                "status": ex.status,
                "file": ex._shared_file,
                "used_by": [r.id for r in pack.rules if any(e.shared == sid for e in r.exceptions)],
            }
            for sid, ex in sorted(pack.shared_exceptions.items())
        },
        "scope_handles": [sh.model_dump() for sh in pack.scope_handles],
        "fact_definitions": {
            f: {"cites": list(spec.cites), "handles": list(spec.handles), "doc": spec.doc}
            for f, spec in pack.facts.items()
            if spec.cites or spec.handles
        },
        "delegates": {
            pid: ({"version": sub.version, "path": sub.path} if sub is not None else None)
            for pid, sub in sorted(pack.delegates.items())
        },
        "markers": markers,
        "unhandled_markers": [m for m in markers if m["handled_by"] is None],
        "scenarios": {
            "total": len(pack.scenarios),
            "failing": 0 if blocked else len(scen),
            "run": not blocked,
        }
        if run_scenarios
        else None,
        "lint": [i.to_dict() for i in issues],
    }


def explain_rule(pack: Pack, rule_id: str) -> dict[str, Any]:
    """Everything needed to read a rule against its sources."""
    from .engine import effective_status

    rule = pack.rule(rule_id)
    corpus = pack.corpus_index

    def cite_info(c: str) -> dict[str, Any]:
        prov = corpus.get(c) if corpus is not None else None
        if prov is None:
            return {"id": c, "resolved": False}
        return {
            "id": c,
            "resolved": True,
            "sha256": prov.sha256,
            "heading": prov.heading,
            "kind": prov.kind,
            "licence": prov.licence,
            "as_of": prov.as_of,
            "source_url": prov.source_url,
            "text": prov.text if prov.store_text else None,
            "recorded_sha256": rule.cited_sha256.get(c),
            "markers": [
                {"ref": f"{c}#{m.marker_id}", "kind": m.kind, "text": m.text}
                for m in prov.exception_markers
            ],
        }

    return {
        "pack": pack.pack,
        "rule": rule.id,
        "title": rule.title,
        "file": rule.source_file,
        "status": rule.status,
        "effective_status": effective_status(pack, rule),
        "review": rule.review.model_dump(),
        "notes": (rule.notes or "").strip() or None,
        "cites": [cite_info(c) for c in rule.cites],
        "applies": rule.applies.render(),
        "violated": rule.violated.render(),
        "exceptions": [
            {
                "id": ex.id,
                "status": ex.status,
                "shared": ex.shared,
                "handles": ex.handles,
                "cites": [cite_info(c) for c in ex.cites],
                "when": ex.when.render() if ex.when else None,
                "reason": (ex.reason or "").strip() or None,
            }
            for ex in rule.exceptions
        ],
        "facts": {
            f: pack.facts[f].model_dump() if f in pack.facts else None for f in sorted(rule.facts())
        },
        "semantics": "fires = applies AND violated AND NOT (any exception); exception value: "
        "encoded = its 'when', marked = 'when' AND unknown (unknown without "
        "'when'), excluded = no; {pack: [id, v]} = unknown if that pack "
        "escalates, else whether its verdict is v",
        "raw": rule.to_raw(),
    }
