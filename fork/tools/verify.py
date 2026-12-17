"""Check artifact hashes against the hosts and record corrections."""

from __future__ import annotations

import argparse
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from typing import Any
from urllib.parse import unquote

from .common import OVERRIDES_PATH, discovered_path, read_json, write_json
from .layers import DISCOVERED, Merged, load_merged, load_overrides
from .providers import ProviderError, download_sha256, github_releases

GITHUB_ASSET = re.compile(r"^https://github\.com/([^/]+)/([^/]+)/releases/download/")
DEFAULT_RECENT = 3
GITHUB_RELEASE_PAGES = 3


@dataclass
class Check:
    mod_id: str
    version: str
    origin: str
    url: str
    listed: str
    actual: str | None = None
    error: str | None = None


def collect(merged: Merged, recent: int | None) -> list[Check]:
    checks = []
    for mod in merged.mods.values():
        keys = list(mod.info["versions"])[:recent] if recent else list(mod.info["versions"])
        checks.extend(
            Check(mod.id, key, mod.origins[key], artifact["url"], artifact["sha256"])
            for key in keys
            for artifact in mod.info["versions"][key].get("artifacts", [])
        )
    return checks


def github_digests(urls: list[str], workers: int) -> dict[str, str]:
    """Map of download url to sha256 for GitHub assets that report a digest."""
    repos = sorted({m.groups() for u in urls if (m := GITHUB_ASSET.match(u))})

    def fetch(repo: tuple[str, str]) -> dict[str, str]:
        try:
            releases = github_releases(*repo, pages=GITHUB_RELEASE_PAGES)
        except ProviderError as e:
            print(f"cannot list releases of {'/'.join(repo)}: {e}")
            return {}
        return {unquote(a.url): a.sha256 for r in releases for a in r.assets if a.sha256}

    digests: dict[str, str] = {}
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for part in pool.map(fetch, repos):
            digests.update(part)
    return digests


def resolve(check: Check, digests: dict[str, str]) -> Check:
    check.actual = digests.get(unquote(check.url))
    if check.actual is None:
        try:
            check.actual = download_sha256(check.url)
        except ProviderError as e:
            check.error = str(e)
    return check


def fix_discovered(check: Check) -> None:
    path = discovered_path(check.mod_id)
    data = read_json(path)
    for artifact in data["versions"][check.version]["artifacts"]:
        if artifact["url"] == check.url:
            artifact["sha256"] = check.actual
    write_json(path, data)


def apply(checks: list[Check], overrides: dict[str, Any], all_urls: set[str]) -> int:
    hashes: dict[str, str] = overrides["hashes"]
    changes = 0
    for c in checks:
        if c.error:
            print(f"[{c.mod_id}] {c.version}: {c.error}")
            continue
        if c.actual == c.listed.lower():
            if hashes.pop(c.url, None):
                print(f"[{c.mod_id}] {c.version}: listed hash is correct again, override removed")
                changes += 1
            continue
        if hashes.get(c.url) == c.actual:
            continue
        print(f"[{c.mod_id}] {c.version}: hash mismatch for {c.url}: {c.listed} -> {c.actual}")
        changes += 1
        if c.origin == DISCOVERED:
            fix_discovered(c)
        else:
            hashes[c.url] = c.actual
    for url in [u for u in hashes if u not in all_urls]:
        print(f"override for {url} no longer used, removed")
        del hashes[url]
        changes += 1
    overrides["hashes"] = dict(sorted(hashes.items()))
    return changes


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--all", action="store_true", help=f"check every version, not just the newest {DEFAULT_RECENT}")
    parser.add_argument("--workers", type=int, default=8)
    args = parser.parse_args()

    merged = load_merged(with_overrides=False)
    checks = collect(merged, None if args.all else DEFAULT_RECENT)
    digests = github_digests([c.url for c in checks], args.workers)
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        checks = list(pool.map(lambda c: resolve(c, digests), checks))

    overrides = load_overrides()
    all_urls = {c.url for c in collect(merged, None)}
    changes = apply(checks, overrides, all_urls)
    if overrides["hashes"] or OVERRIDES_PATH.exists():
        write_json(OVERRIDES_PATH, overrides)
    print(f"checked {len(checks)} artifacts, {changes} changes")
    return 0


if __name__ == "__main__":
    sys.exit(main())
