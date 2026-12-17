"""Release listing for GitHub, Forgejo/Gitea and GitLab, mapped to one common model."""

from __future__ import annotations

import hashlib
import os
import threading
import time
from dataclasses import dataclass, field
from http import HTTPStatus
from urllib.parse import quote, urlparse

import requests

from .common import load_config

USER_AGENT = "resonite-mod-manifest-updater"
TIMEOUT = 60
MAX_ATTEMPTS = 5
GITHUB_PAGE_SIZE = 100
MIN_REPO_PATH_PARTS = 2
RATE_LIMIT_STATUSES = (HTTPStatus.FORBIDDEN, HTTPStatus.TOO_MANY_REQUESTS)


@dataclass
class Asset:
    name: str
    url: str
    sha256: str | None = None


@dataclass
class Release:
    tag: str
    url: str
    prerelease: bool = False
    draft: bool = False
    assets: list[Asset] = field(default_factory=list)


class ProviderError(Exception):
    pass


class RequestFailedError(ProviderError):
    def __init__(self, url: str, reason: object) -> None:
        super().__init__(f"{url}: {reason}")


class HttpStatusError(ProviderError):
    def __init__(self, url: str, status: int) -> None:
        super().__init__(f"{url}: HTTP {status}")
        self.status = status


class InvalidJsonError(ProviderError):
    def __init__(self, url: str) -> None:
        super().__init__(f"{url}: invalid JSON")


class UnparseableSourceError(ProviderError):
    def __init__(self, source: str) -> None:
        super().__init__(f"cannot parse repository from {source}")


class UnsupportedHostError(ProviderError):
    def __init__(self, host: str) -> None:
        super().__init__(f"unsupported host {host}")


_session_local = threading.local()


def session() -> requests.Session:
    s = getattr(_session_local, "session", None)
    if s is None:
        s = requests.Session()
        s.headers["User-Agent"] = USER_AGENT
        _session_local.session = s
    return s


def _github_headers() -> dict[str, str]:
    headers = {"Accept": "application/vnd.github+json"}
    token = os.environ.get("GH_TOKEN")
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return headers


def _rate_limit_wait(resp: requests.Response) -> int | None:
    if resp.status_code in RATE_LIMIT_STATUSES and resp.headers.get("X-RateLimit-Remaining") == "0":
        return max(0, int(resp.headers.get("X-RateLimit-Reset", "0")) - int(time.time())) + 1
    return None


def get(url: str, headers: dict[str, str] | None = None, *, stream: bool = False) -> requests.Response:
    """GET with retries on transient errors and GitHub rate limits."""
    last_error: object = "no attempts made"
    for attempt in range(MAX_ATTEMPTS):
        try:
            resp = session().get(url, headers=headers, timeout=TIMEOUT, stream=stream)
        except requests.RequestException as e:
            last_error = e
            time.sleep(2**attempt)
            continue
        wait = _rate_limit_wait(resp)
        if wait is not None:
            print(f"rate limited, sleeping {wait}s")
            time.sleep(wait)
            continue
        if resp.status_code >= HTTPStatus.INTERNAL_SERVER_ERROR:
            last_error = f"HTTP {resp.status_code}"
            time.sleep(2**attempt)
            continue
        return resp
    raise RequestFailedError(url, last_error)


def get_json(url: str, headers: dict[str, str] | None = None):
    resp = get(url, headers=headers)
    if resp.status_code != HTTPStatus.OK:
        raise HttpStatusError(url, resp.status_code)
    try:
        return resp.json()
    except ValueError as e:
        raise InvalidJsonError(url) from e


def download_sha256(url: str) -> str:
    resp = get(url, stream=True)
    if resp.status_code != HTTPStatus.OK:
        raise HttpStatusError(url, resp.status_code)
    h = hashlib.sha256()
    for chunk in resp.iter_content(chunk_size=65536):
        h.update(chunk)
    return h.hexdigest()


def _https(url: str) -> str:
    return "https://" + url.removeprefix("http://") if url.startswith("http://") else url


def _digest(value: str | None) -> str | None:
    if value and value.startswith("sha256:"):
        return value.removeprefix("sha256:")
    return None


def _github_release(r: dict) -> Release:
    return Release(
        tag=r["tag_name"],
        url=r["html_url"],
        prerelease=r.get("prerelease", False),
        draft=r.get("draft", False),
        assets=[Asset(a["name"], a["browser_download_url"], _digest(a.get("digest"))) for a in r.get("assets", [])],
    )


def github_releases(owner: str, repo: str, pages: int = 1) -> list[Release]:
    releases: list[Release] = []
    for page in range(1, pages + 1):
        data = get_json(
            f"https://api.github.com/repos/{owner}/{repo}/releases?per_page={GITHUB_PAGE_SIZE}&page={page}",
            _github_headers(),
        )
        releases.extend(_github_release(r) for r in data)
        if len(data) < GITHUB_PAGE_SIZE:
            break
    return releases


def forgejo_releases(host: str, owner: str, repo: str) -> list[Release]:
    data = get_json(f"https://{host}/api/v1/repos/{owner}/{repo}/releases?limit=50")
    return [
        Release(
            tag=r["tag_name"],
            url=r["html_url"],
            prerelease=r.get("prerelease", False),
            draft=r.get("draft", False),
            assets=[Asset(a["name"], _https(a["browser_download_url"])) for a in r.get("assets", [])],
        )
        for r in data
    ]


def gitlab_releases(host: str, path: str) -> list[Release]:
    data = get_json(f"https://{host}/api/v4/projects/{quote(path, safe='')}/releases?per_page=50")
    return [
        Release(
            tag=r["tag_name"],
            url=r.get("_links", {}).get("self") or f"https://{host}/{path}/-/releases/{r['tag_name']}",
            prerelease=bool(r.get("upcoming_release")),
            assets=[Asset(link["name"], _https(link["url"])) for link in r.get("assets", {}).get("links", [])],
        )
        for r in data
    ]


_probe_cache: dict[str, str | None] = {}
_probe_lock = threading.Lock()


def _probe_forgejo(host: str) -> bool:
    try:
        resp = get(f"https://{host}/api/v1/version")
        return resp.status_code == HTTPStatus.OK and "version" in resp.json()
    except (ProviderError, ValueError):
        return False


def host_kind(host: str) -> str | None:
    if host == "github.com":
        return "github"
    configured = load_config().get("hosts", {}).get(host)
    if configured:
        return configured
    with _probe_lock:
        if host not in _probe_cache:
            _probe_cache[host] = "forgejo" if _probe_forgejo(host) else None
        return _probe_cache[host]


def repo_path(source: str) -> tuple[str, list[str]] | None:
    """Split a repo URL into its host and path parts, dropping GitLab's /-/ suffix and .git."""
    parsed = urlparse(source)
    path = parsed.path.split("/-/", 1)[0]
    parts = [p for p in path.split("/") if p]
    if not parsed.hostname or len(parts) < MIN_REPO_PATH_PARTS:
        return None
    parts[-1] = parts[-1].removesuffix(".git")
    return parsed.hostname, parts


def list_releases(source: str) -> list[Release]:
    split = repo_path(source)
    if split is None:
        raise UnparseableSourceError(source)
    host, parts = split
    kind = host_kind(host)
    if kind == "gitlab":
        # GitLab allows nested groups, the whole path is the project
        return gitlab_releases(host, "/".join(parts))
    owner, name = parts[0], parts[1].removesuffix(".git")
    if kind == "github":
        return github_releases(owner, name)
    if kind == "forgejo":
        return forgejo_releases(host, owner, name)
    raise UnsupportedHostError(host)
