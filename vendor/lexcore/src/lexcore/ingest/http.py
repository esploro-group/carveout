"""Polite HTTP fetching: descriptive User-Agent, robots.txt, per-host rate limit, retries with
backoff, and a raw-download cache outside the repository.

Cache layout: ``<cache_dir>/<host>/<sha256(url + accept)>.body`` plus ``.meta.json`` holding the
final URL, status, content type and ``retrieved_at``. Cached responses are reused until the caller
asks for ``refresh=True``, so re-ingestion is reproducible offline.

Every response is streamed, and reading stops once its body passes ``max_bytes`` (default
``DEFAULT_MAX_BYTES``, or ``$LEXCORE_INGEST_MAX_BYTES``). The limit counts the body after gzip is
decoded, so a small compressed response cannot expand past it. A response over the limit raises
``FetchTooLarge``, which names the URL and the limit, and nothing is cached.
"""

from __future__ import annotations

import hashlib
import json
import os
import time
import urllib.robotparser
import zlib
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit

USER_AGENT = "lexcore-fetch/0.1 (+https://github.com/esploro-group/lexcore)"
DEFAULT_MIN_INTERVAL = 1.0  # seconds between requests to one host, unless robots asks for more
# Per response body, after gzip is decoded. Measured on 2026-12-18 (lexcore fetch --all on an empty
# cache): the largest whole file fetched is the HK e-Legislation ZIP, 560,591,115 bytes, which is
# read only by Range (largest part 522,751 bytes); the largest full response is 3,374,465 bytes.
# 1 GiB still fits the whole ZIP, so a server that ignored Range would not break the build.
DEFAULT_MAX_BYTES = 1024 * 1024 * 1024


class FetchError(RuntimeError):
    """A download failed after retries."""


class FetchBlocked(FetchError):
    """The source refused us (robots.txt, bot challenge, auth wall). Not retried further."""


class FetchRateLimited(FetchBlocked):
    """The source kept answering HTTP 429 (too many requests) after polite retries."""


class FetchTooLarge(FetchError):
    """A response body passed the size limit. Not retried: the same URL would do it again."""


def default_max_bytes() -> int:
    env = os.environ.get("LEXCORE_INGEST_MAX_BYTES")
    return int(env) if env else DEFAULT_MAX_BYTES


def _too_large(url: str, limit: int) -> FetchTooLarge:
    return FetchTooLarge(
        f"response from {url} is larger than the {limit:,}-byte limit "
        "(set max_bytes, or LEXCORE_INGEST_MAX_BYTES, to raise it)"
    )


def _read_body(r, url: str, limit: int) -> bytes:
    """The body of a streamed httpx response, decoded, stopping once it passes ``limit``."""
    if r.is_stream_consumed:  # already read into memory (a test transport with fixed content)
        if len(r.content) > limit:
            raise _too_large(url, limit)
        return r.content
    encoding = r.headers.get("content-encoding", "").strip().lower()
    if encoding in ("", "identity"):
        declared = r.headers.get("content-length", "")
        if declared.isdigit() and int(declared) > limit:
            raise _too_large(url, limit)
        chunks, size = [], 0
        for chunk in r.iter_raw():
            size += len(chunk)
            if size > limit:
                raise _too_large(url, limit)
            chunks.append(chunk)
        return b"".join(chunks)
    if encoding in ("gzip", "x-gzip"):
        # Decode here rather than in httpx, so no chunk is ever expanded past the limit.
        d = zlib.decompressobj(zlib.MAX_WBITS | 16)
        out = bytearray()
        for chunk in r.iter_raw():
            data = chunk
            while data and not d.eof:
                out += d.decompress(data, limit + 1 - len(out))
                if len(out) > limit:
                    raise _too_large(url, limit)
                data = d.unconsumed_tail
            if d.eof:
                break
        if not d.eof:
            out += d.flush()
            if len(out) > limit:
                raise _too_large(url, limit)
        return bytes(out)
    # Any other encoding (we only ask for gzip): let httpx decode, checking chunk by chunk.
    chunks, size = [], 0
    for chunk in r.iter_bytes():
        size += len(chunk)
        if size > limit:
            raise _too_large(url, limit)
        chunks.append(chunk)
    return b"".join(chunks)


def default_cache_dir() -> Path:
    env = os.environ.get("LEXCORE_INGEST_CACHE")
    if env:
        return Path(env)
    return Path.home() / ".cache" / "lexcore" / "ingest"


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


@dataclass
class Response:
    url: str
    final_url: str
    status: int
    content_type: str
    content: bytes
    retrieved_at: str
    from_cache: bool

    @property
    def text(self) -> str:
        return self.content.decode("utf-8", errors="replace")


class Fetcher:
    def __init__(
        self,
        cache_dir: str | os.PathLike | None = None,
        *,
        offline: bool = False,
        refresh: bool = False,
        min_interval: float = DEFAULT_MIN_INTERVAL,
        timeout: float = 90.0,
        retries: int = 4,
        user_agent: str = USER_AGENT,
        max_bytes: int | None = None,
    ) -> None:
        self.cache_dir = Path(cache_dir) if cache_dir else default_cache_dir()
        self.offline = offline
        self.refresh = refresh
        self.min_interval = min_interval
        self.timeout = timeout
        self.retries = retries
        self.user_agent = user_agent
        self.max_bytes = default_max_bytes() if max_bytes is None else max_bytes
        self._client = None
        self._last_request: dict[str, float] = {}
        self._robots: dict[str, urllib.robotparser.RobotFileParser | None] = {}

    # -- plumbing -------------------------------------------------------------------------
    def _http(self):
        if self._client is None:
            import httpx  # imported lazily so offline parsing/tests need no network stack

            self._client = httpx.Client(
                headers={"User-Agent": self.user_agent, "Accept-Encoding": "gzip"},
                timeout=self.timeout,
                follow_redirects=True,
            )
        return self._client

    def _cache_paths(self, url: str, accept: str) -> tuple[Path, Path]:
        host = urlsplit(url).netloc or "local"
        key = hashlib.sha256(
            f"{url}\n{accept}".encode()
        ).hexdigest()  # accept may carry extra headers
        d = self.cache_dir / host
        return d / f"{key}.body", d / f"{key}.meta.json"

    def _wait(self, host: str) -> None:
        interval = self.min_interval
        rp = self._robots.get(host)
        if rp is not None:
            delay = rp.crawl_delay(self.user_agent)
            if delay:
                interval = max(interval, float(delay))
        last = self._last_request.get(host)
        if last is not None:
            remaining = interval - (time.monotonic() - last)
            if remaining > 0:
                time.sleep(remaining)
        self._last_request[host] = time.monotonic()

    def robots_allows(self, url: str) -> bool:
        parts = urlsplit(url)
        host = parts.netloc
        if host not in self._robots:
            robots_url = f"{parts.scheme}://{host}/robots.txt"
            rp: urllib.robotparser.RobotFileParser | None = urllib.robotparser.RobotFileParser()
            try:
                resp = self._raw_get(robots_url, accept="text/plain", check_robots=False)
                body = resp.text
                if resp.status >= 400 or "<html" in body[:500].lower():
                    rp = None  # no usable robots.txt (404 or an SPA shell): nothing disallowed
                else:
                    rp.parse(body.splitlines())
            except FetchError:
                rp = None
            self._robots[host] = rp
        rp = self._robots[host]
        return True if rp is None else rp.can_fetch(self.user_agent, url)

    def _raw_get(
        self,
        url: str,
        *,
        accept: str,
        check_robots: bool = True,
        headers: dict[str, str] | None = None,
    ) -> Response:
        key = accept + "".join(f"\n{k}: {v}" for k, v in sorted((headers or {}).items()))
        body_path, meta_path = self._cache_paths(url, key)
        if body_path.exists() and meta_path.exists() and not self.refresh:
            meta = json.loads(meta_path.read_text())
            return Response(
                url=url,
                final_url=meta["final_url"],
                status=meta["status"],
                content_type=meta.get("content_type", ""),
                content=body_path.read_bytes(),
                retrieved_at=meta["retrieved_at"],
                from_cache=True,
            )
        if self.offline:
            raise FetchError(f"offline and not cached: {url}")
        if check_robots and not self.robots_allows(url):
            raise FetchBlocked(f"robots.txt disallows {url} for {self.user_agent}")

        import httpx

        host = urlsplit(url).netloc
        last_exc: Exception | None = None
        for attempt in range(self.retries + 1):
            self._wait(host)
            try:
                with self._http().stream(
                    "GET", url, headers={"Accept": accept, **(headers or {})}
                ) as r:
                    status = r.status_code
                    content_type = r.headers.get("content-type", "")
                    retry_after = r.headers.get("retry-after", "")
                    # 206: the partial content a Range request asked for (HK e-Legislation ZIPs).
                    ok = status == 200 or (status == 206 and "Range" in (headers or {}))
                    returned = status in (401, 403, 404, 410, 451) or (
                        status == 202 and attempt >= 1
                    )
                    body = _read_body(r, url, self.max_bytes) if ok or returned else b""
                    final_url = str(r.url)
            except (httpx.TransportError, httpx.TimeoutException) as exc:
                last_exc = exc
            else:
                if ok:
                    resp = Response(
                        url=url,
                        final_url=final_url,
                        status=status,
                        content_type=content_type,
                        content=body,
                        retrieved_at=utc_now(),
                        from_cache=False,
                    )
                    body_path.parent.mkdir(parents=True, exist_ok=True)
                    body_path.write_bytes(resp.content)
                    meta_path.write_text(
                        json.dumps(
                            {
                                "url": url,
                                "final_url": resp.final_url,
                                "status": resp.status,
                                "content_type": resp.content_type,
                                "retrieved_at": resp.retrieved_at,
                            },
                            indent=1,
                        )
                    )
                    return resp
                if returned:
                    # 202 with an HTML body is how EUR-Lex serves its bot challenge.
                    return Response(url, final_url, status, content_type, body, utc_now(), False)
                if status == 429:
                    last_exc = FetchRateLimited(f"HTTP 429 (rate limited) for {url}")
                    if retry_after.isdigit() and attempt < self.retries:
                        time.sleep(min(120, int(retry_after)))
                        continue
                else:
                    last_exc = FetchError(f"HTTP {status} for {url}")
            if attempt < self.retries:
                time.sleep(min(60, 2 ** (attempt + 1)))
        if isinstance(last_exc, FetchRateLimited):
            raise FetchRateLimited(f"giving up on {url}: {last_exc}")
        raise FetchError(f"giving up on {url}: {last_exc}")

    # -- public ---------------------------------------------------------------------------
    def get(
        self, url: str, *, accept: str = "*/*", headers: dict[str, str] | None = None
    ) -> Response:
        """GET with cache, robots and retries. Raises FetchBlocked/FetchError on failure."""
        resp = self._raw_get(url, accept=accept, headers=headers)
        if resp.status == 200 or (resp.status == 206 and "Range" in (headers or {})):
            return resp
        if resp.status in (202, 401, 403, 451):
            raise FetchBlocked(f"HTTP {resp.status} from {url} (bot challenge or auth wall)")
        raise FetchError(f"HTTP {resp.status} from {url}")

    def close(self) -> None:
        if self._client is not None:
            self._client.close()
            self._client = None
