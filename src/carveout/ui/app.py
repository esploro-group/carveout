"""The Starlette app behind ``carveout ui``: the built Vue front end plus a small JSON API.

Security: the server binds to 127.0.0.1 by default and, when it does, accepts only loopback Host
headers (no DNS rebinding). It accepts pack ids only, never paths, and keeps server paths out of
responses. POST bodies must be JSON (so a cross-site form cannot post to it) and are size-limited.
Everything is read-only apart from running checks and Lean certificates.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from starlette.applications import Starlette
from starlette.concurrency import run_in_threadpool
from starlette.middleware import Middleware
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.requests import Request
from starlette.responses import FileResponse, JSONResponse, Response
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles

from ..dsl import PackError
from ..engine import InputError, PackInvalid
from ..safety import public_error
from . import api, lean_jobs

STATIC = Path(__file__).resolve().parent / "static"
LOOPBACK_HOSTS = ["127.0.0.1", "localhost", "::1", "[::1]"]
MAX_BODY = 512 * 1024

CSP = (
    "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
    "connect-src 'self'; font-src 'self'; object-src 'none'; base-uri 'none'; "
    "frame-ancestors 'none'; form-action 'none'"
)


def _error(message: str, status: int) -> JSONResponse:
    return JSONResponse({"error": message}, status_code=status)


def _guard(fn):
    async def endpoint(request: Request) -> Response:
        try:
            return await fn(request)
        except api.ApiError as e:
            return _error(str(e), e.status)
        except PackError as e:
            status = 404 if "not found" in str(e) or "pack id" in str(e) else 400
            return _error(public_error(e), status)
        except InputError as e:
            return _error("invalid facts: " + public_error(e), 400)
        except PackInvalid as e:
            return _error("pack is invalid: " + public_error(e), 500)
        except RecursionError:
            # Deeply nested facts can get past the size check (json.dumps does not
            # recurse in Python on every version) and only blow the stack in the
            # engine; that is still the client's input, not a server error.
            return _error("facts are nested too deeply", 400)

    return endpoint


async def _json_body(request: Request) -> dict[str, Any]:
    ctype = request.headers.get("content-type", "").split(";")[0].strip().lower()
    if ctype != "application/json":
        raise api.ApiError("send JSON (Content-Type: application/json)", 415)
    body = await request.body()
    if len(body) > MAX_BODY:
        raise api.ApiError("request body is too large", 413)
    try:
        data = json.loads(body or b"{}")
    except RecursionError:
        raise api.ApiError("request body is nested too deeply") from None
    except ValueError:
        raise api.ApiError("request body is not valid JSON") from None
    if not isinstance(data, dict):
        raise api.ApiError("request body must be a JSON object")
    return data


@_guard
async def meta(request: Request) -> Response:
    return JSONResponse(await run_in_threadpool(api.meta))


@_guard
async def tour(request: Request) -> Response:
    return JSONResponse(await run_in_threadpool(api.tour))


@_guard
async def pack(request: Request) -> Response:
    return JSONResponse(await run_in_threadpool(api.pack_detail, request.path_params["pack"]))


@_guard
async def rule(request: Request) -> Response:
    p = request.path_params
    return JSONResponse(await run_in_threadpool(api.rule_detail, p["pack"], p["rule"]))


@_guard
async def report(request: Request) -> Response:
    return JSONResponse(await run_in_threadpool(api.report, request.path_params["pack"]))


@_guard
async def lint(request: Request) -> Response:
    return JSONResponse(await run_in_threadpool(api.lint, request.path_params["pack"]))


@_guard
async def check(request: Request) -> Response:
    return JSONResponse(await run_in_threadpool(api.run_check, await _json_body(request)))


@_guard
async def mcp(request: Request) -> Response:
    return JSONResponse(await run_in_threadpool(api.mcp_info))


@_guard
async def certify(request: Request) -> Response:
    body = await _json_body(request)
    if not lean_jobs.lean_status()["available"]:
        return JSONResponse(
            {"error": "Lean is not installed", "lean": lean_jobs.lean_status()}, status_code=409
        )
    job = await run_in_threadpool(
        lean_jobs.start_certify,
        body.get("pack"),
        api.parse_facts(body),
        api.require_approved_of(body),
    )
    return JSONResponse(job.to_dict(), status_code=202)


@_guard
async def job(request: Request) -> Response:
    j = lean_jobs.get_job(request.path_params["job"])
    if j is None:
        return _error("no such job", 404)
    return JSONResponse(j.to_dict())


async def index(request: Request) -> Response:
    page = STATIC / "index.html"
    if not page.is_file():
        return Response(
            "The web UI has not been built. Run: cd ui && npm ci && npm run build",
            status_code=500,
            media_type="text/plain",
        )
    return FileResponse(page)


async def api_not_found(request: Request) -> Response:
    return _error("not found", 404)


class SecurityHeaders:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)

        async def send_with_headers(message):
            if message["type"] == "http.response.start":
                headers = list(message.get("headers", []))
                headers += [
                    (b"content-security-policy", CSP.encode()),
                    (b"x-content-type-options", b"nosniff"),
                    (b"referrer-policy", b"no-referrer"),
                    (b"x-frame-options", b"DENY"),
                    (b"cache-control", b"no-store"),
                ]
                message["headers"] = headers
            await send(message)

        await self.app(scope, receive, send_with_headers)


def create_app(allowed_hosts: list[str] | None = None) -> Starlette:
    """``allowed_hosts``: Host headers to accept (default: loopback only)."""
    routes = [
        Route("/api/meta", meta),
        Route("/api/tour", tour),
        Route("/api/mcp", mcp),
        Route("/api/packs/{pack}", pack),
        Route("/api/packs/{pack}/rules/{rule:path}", rule),
        Route("/api/packs/{pack}/report", report),
        Route("/api/packs/{pack}/lint", lint),
        Route("/api/check", check, methods=["POST"]),
        Route("/api/certify", certify, methods=["POST"]),
        Route("/api/jobs/{job}", job),
        Route("/api/{rest:path}", api_not_found),
        Route("/", index),
    ]
    if (STATIC / "assets").is_dir():
        routes.append(Mount("/assets", StaticFiles(directory=STATIC / "assets"), name="assets"))
    for name in ("favicon.svg", "logo.svg"):
        if (STATIC / name).is_file():
            routes.append(Route(f"/{name}", lambda r, n=name: FileResponse(STATIC / n)))
    return Starlette(
        routes=routes,
        middleware=[
            Middleware(TrustedHostMiddleware, allowed_hosts=allowed_hosts or LOOPBACK_HOSTS),
            Middleware(SecurityHeaders),
        ],
    )
