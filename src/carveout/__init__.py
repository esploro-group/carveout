"""carveout: fail-closed checks of proposed actions against verbatim, hash-pinned regulation.

The public API is what ``__all__`` lists (see :mod:`carveout.api` and docs/integrations.md)::

    import carveout

    pack = carveout.load_pack("us-rule-144")
    decision = carveout.check(pack, facts)
    if decision.is_compliant():  # True only for the verdict "compliant"
        ...
"""

__version__ = "0.1.0"

# Imported after __version__: the engine reads it.
from .api import (
    Certificate,
    certify,
    compare_packs,
    load_approvals,
    load_pack,
    scenario_records,
    verify_record,
)
from .corpus import Provision
from .dsl import PackError, list_packs
from .engine import Decision, InputError, PackInvalid, check
from .model import ApprovalOverlay, ApprovalsError, CiteRef, Finding, Pack, Verdict

__all__ = [
    "ApprovalOverlay",
    "ApprovalsError",
    "Certificate",
    "CiteRef",
    "Decision",
    "Finding",
    "InputError",
    "Pack",
    "PackError",
    "PackInvalid",
    "Provision",
    "Verdict",
    "__version__",
    "certify",
    "check",
    "compare_packs",
    "list_packs",
    "load_approvals",
    "load_pack",
    "scenario_records",
    "verify_record",
]
