# Security policy

## Reporting a vulnerability

Please report vulnerabilities through GitHub private vulnerability reporting:
[open a report](https://github.com/esploro-group/carveout/security/advisories/new) (Security tab,
"Report a vulnerability"). Don't open a public issue.

Include what you found, how to reproduce it, and the version or commit you tested. We aim to
acknowledge a report within a few working days and will keep you updated until it is fixed.

## Scope

Security issues include, for example:

- a way to make `carveout check` or the MCP tools return `compliant` when the fail-closed rules
  in [SPEC.md](SPEC.md) say they must not;
- a certificate that the Lean kernel accepts for a decision the pack does not make;
- corpus or pack loading that reads or writes outside the intended paths, or runs untrusted code.

A rule that reads the regulation wrongly is a correctness bug, not a security issue. Report it as
a normal issue with the provision citation.

## Trust model of the servers

The CLI trusts whoever runs it: it accepts a pack id or a pack directory. The servers answer
clients they do not control, so:

- the MCP server (`carveout mcp`) and the web UI (`carveout ui`) accept only a bare pack id found
  on the pack search path (`$CARVEOUT_PACKS_PATH`, `./packs`, the bundled packs), never a
  filesystem path, and keep the server's absolute paths out of results and error messages
  (`src/carveout/safety.py`);
- both refuse `facts` larger than 256 KiB, measured as compact UTF-8 JSON
  (`safety.MAX_FACTS_BYTES`), with an error that gives the size and the limit;
- the web UI binds to 127.0.0.1 by default, accepts only loopback `Host` headers when it does
  (against DNS rebinding), only takes JSON request bodies (so a cross-site form cannot post to
  it), limits their size, and sends a strict Content-Security-Policy. It is read-only apart from
  running checks and Lean certificates. Binding it to another interface with `--host` prints a
  warning: anyone who can reach that address can then use it.

## Software bill of materials

Every CI run exports a CycloneDX 1.5 SBOM of the locked runtime dependencies (core and all extras,
no dev tools) from `uv.lock` and uploads it as the `carveout-sbom-cyclonedx` workflow artifact.
To make one locally: `uv export --frozen --no-dev --all-extras --format cyclonedx1.5 -o sbom.cdx.json`.

## Supported versions

carveout is pre-1.0. Only the latest commit on `main` is supported.
