"""Find releases newer than anything in the manifest layers and record them in fork/discovered."""

from __future__ import annotations

import argparse
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import PurePosixPath
from typing import Any
from urllib.parse import unquote, urlparse

from .common import add_discovered, is_prerelease, is_semver, mod_config, newest, semver_key
from .layers import MergedMod, load_merged
from .providers import Asset, ProviderError, Release, download_sha256, list_releases

# Longest first, so unanchored matches don't stop at a shorter prefix like "b" in "beta"
PRE_WORDS = "|".join(
    sorted(
        ("rc", "b", "beta", "alpha", "a", "preview", "pre", "dev", "test", "canary", "exp", "experimental"),
        key=len,
        reverse=True,
    )
)
TAG_RE = re.compile(r"^[vV]?(\d+)(?:\.(\d+))?(?:\.(\d+))?(?:[-_.+]?(.+))?$")
PRE_RE = re.compile(rf"^({PRE_WORDS})[-_.]?(\d+)?(?:[-_.]([0-9A-Za-z.\-_]+))?$", re.IGNORECASE)
VERSION_IN_NAME = re.compile(rf"[-_. ]?v?\d+(?:\.\d+)+(?:[-_.]?(?:{PRE_WORDS})(?:[-_.]?\d+)?)?", re.IGNORECASE)
JUNK_EXTS = (
    ".zip",
    ".tar.gz",
    ".tgz",
    ".tar",
    ".7z",
    ".rar",
    ".pdb",
    ".md",
    ".sha256",
    ".sha512",
    ".sig",
    ".asc",
    ".nupkg",
    ".snupkg",
)
JUNK_NAMES = re.compile(r"^(license|licence|readme|changelog|third_party_notices|sha256sums)", re.IGNORECASE)
# Alternative builds shipped next to the real dll, e.g. Mod-DEBUG.dll or Mod_BepInEx.dll
VARIANT_DLL = re.compile(r"[-_.](debug|bepinex|bepis)\.dll$", re.IGNORECASE)
COPIED_VERSION_KEYS = ("dependencies", "conflicts")


def log(mod_id: str, msg: str) -> None:
    print(f"[{mod_id}] {msg}", flush=True)


def normalize_prerelease(rest: str) -> str | None:
    m = PRE_RE.match(rest)
    if not m:
        return None
    parts = [m[1].lower()]
    if m[2]:
        parts.append(str(int(m[2])))
    if m[3]:
        parts += [str(int(p)) if p.isdigit() else p for p in re.split(r"[-_.]", m[3]) if p]
    return ".".join(parts)


def tag_to_version(tag: str, prerelease: bool = False) -> str | None:
    """Turn a release tag into a semver key, or None if it isn't a usable version."""
    m = TAG_RE.match(tag.strip())
    if not m:
        return None
    major, minor, patch, rest = m.groups()
    core = f"{int(major)}.{int(minor or 0)}.{int(patch or 0)}"
    if rest:
        pre = normalize_prerelease(rest)
        if pre is None:
            return None
        version = f"{core}-{pre}"
    elif prerelease:
        version = f"{core}-pre"
    else:
        version = core
    return version if is_semver(version) else None


def asset_name(url: str) -> str:
    return unquote(PurePosixPath(urlparse(url).path).name)


def name_key(name: str) -> str:
    """Asset name with embedded version numbers removed, for matching across releases."""
    return VERSION_IN_NAME.sub("", name).lower()


def norm(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", text.lower())


def is_junk(name: str, dll_stems: set[str]) -> bool:
    lower = name.lower()
    if lower.endswith(JUNK_EXTS) or JUNK_NAMES.match(lower) or VARIANT_DLL.search(lower):
        return True
    # XML docs ship next to a dll of the same name
    return lower.endswith(".xml") and lower[:-4] in dll_stems


Selection = list[tuple[Asset, dict[str, Any]]]
LIBS = {"installLocation": "/rml_libs"}


def is_dll(name: str) -> bool:
    return name.lower().endswith(".dll")


def previous_extras(previous: dict[str, Any] | None) -> dict[str, dict[str, Any]]:
    """Extra artifact keys of the previous version, keyed by version-less asset name."""
    prev: dict[str, dict[str, Any]] = {}
    for artifact in (previous or {}).get("artifacts", []):
        extras = {k: v for k, v in artifact.items() if k not in ("url", "sha256")}
        prev.setdefault(name_key(asset_name(artifact["url"])), extras)
    return prev


def fallback_selection(info: dict[str, Any], dlls: list[Asset], notes: list[str]) -> Selection:
    """Dll-only selection for releases that can't be matched against a previous version."""
    if info.get("category", "").lower() == "libraries":
        return [(a, dict(LIBS)) for a in dlls]
    mod_key = norm(info.get("name", ""))
    main = dlls if len(dlls) == 1 else [a for a in dlls if norm(a.name[:-4]) == mod_key]
    if not main and dlls:
        main = dlls
        notes.append("could not tell the mod dll from libraries, all dlls go to rml_mods")
    return [(a, {} if a in main else dict(LIBS)) for a in dlls]


def select_assets(
    info: dict[str, Any],
    previous: dict[str, Any] | None,
    assets: list[Asset],
    cfg: dict[str, Any],
) -> tuple[Selection, list[str]]:
    """Pick the assets to list and the extra artifact keys each one gets."""
    include = [re.compile(p) for p in cfg.get("include", [])]
    exclude = [re.compile(p) for p in cfg.get("exclude", [])]
    prev = previous_extras(previous)
    dll_stems = {a.name.lower()[:-4] for a in assets if is_dll(a.name)}

    matched: Selection = []
    forced: Selection = []
    unmatched: list[Asset] = []
    for a in assets:
        is_forced = any(p.search(a.name) for p in include)
        if any(p.search(a.name) for p in exclude) or (not is_forced and is_junk(a.name, dll_stems)):
            continue
        key = name_key(a.name)
        if key in prev:
            matched.append((a, dict(prev[key])))
        elif is_forced:
            forced.append((a, {}))
        else:
            unmatched.append(a)

    notes: list[str] = []
    new_dlls = [a for a in unmatched if is_dll(a.name)]
    if matched:
        # A new dll next to known artifacts is most likely a new dependency
        if new_dlls:
            notes.append(f"new dlls added to rml_libs: {', '.join(a.name for a in new_dlls)}")
        return matched + forced + [(a, dict(LIBS)) for a in new_dlls], notes
    selection = forced + fallback_selection(info, new_dlls, notes)
    if previous and selection:
        notes.append("no asset matched the previous version, used dll-only selection")
    return selection, notes


def release_candidates(mod: MergedMod, releases: list[Release], cfg: dict[str, Any]) -> list[tuple[str, Release]]:
    """Releases newer than the newest known version, oldest first."""
    known = mod.info["versions"]
    latest = newest(known)
    prefix = cfg.get("tagPrefix", "")
    found: dict[str, Release] = {}
    for r in releases:
        if r.draft:
            continue
        tag = r.tag
        if prefix:
            if not tag.startswith(prefix):
                continue
            tag = tag[len(prefix) :]
        version = tag_to_version(tag, r.prerelease)
        if version is None:
            continue
        if version in known or version in found:
            continue
        if latest and semver_key(version) <= semver_key(latest):
            continue
        if cfg.get("skipPrereleases") and is_prerelease(version):
            continue
        found[version] = r
    ordered = sorted(found.items(), key=lambda kv: semver_key(kv[0]))
    # A mod without any versions only gets its newest release, no backfill
    return ordered[-1:] if not latest else ordered


def update_mod(mod: MergedMod) -> dict[str, Any]:
    cfg = mod_config(mod.id)
    if cfg.get("ignore"):
        return {}
    if "deprecated" in mod.info.get("flags", []) and not cfg.get("updateDeprecated"):
        return {}
    source = cfg.get("releasesFrom") or mod.info.get("sourceLocation", "")
    try:
        releases = list_releases(source)
    except ProviderError as e:
        log(mod.id, f"skipped: {e}")
        return {}

    known = dict(mod.info["versions"])
    new: dict[str, Any] = {}
    for version, release in release_candidates(mod, releases, cfg):
        prev_key = newest(k for k in known if semver_key(k) < semver_key(version))
        previous = known.get(prev_key) if prev_key else None
        selected, notes = select_assets(mod.info, previous, release.assets, cfg)
        for note in notes:
            log(mod.id, f"{version}: {note}")
        if not selected:
            log(mod.id, f"{version}: no usable assets in {release.url}")
            continue
        try:
            artifacts = [
                {"url": a.url, "sha256": a.sha256 or download_sha256(a.url), **extras} for a, extras in selected
            ]
        except ProviderError as e:
            log(mod.id, f"{version}: download failed: {e}")
            continue
        entry: dict[str, Any] = {"releaseUrl": release.url, "artifacts": artifacts}
        for key in COPIED_VERSION_KEYS:
            if previous and key in previous:
                entry[key] = previous[key]
        log(mod.id, f"new version {version} ({len(artifacts)} artifacts)")
        new[version] = entry
        known[version] = entry
    return new


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true", help="print what would be added, write nothing")
    parser.add_argument("--only", action="append", default=[], help="only check this mod id (repeatable)")
    parser.add_argument("--workers", type=int, default=8)
    args = parser.parse_args()

    merged = load_merged()
    mods = [m for m in merged.mods.values() if not args.only or m.id in args.only]
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        results = list(zip(mods, pool.map(update_mod, mods), strict=True))

    added = 0
    for mod, new in results:
        if not new:
            continue
        added += len(new)
        if not args.dry_run:
            add_discovered(mod.id, new)
    print(f"{added} new versions across {sum(1 for _, n in results if n)} mods")
    return 0


if __name__ == "__main__":
    sys.exit(main())
