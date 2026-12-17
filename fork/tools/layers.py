"""Load the upstream, fork and discovered layers and merge them by mod id."""

from __future__ import annotations

import copy
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .common import (
    DISCOVERED_DIR,
    FORK_MANIFEST,
    OVERRIDES_PATH,
    UPSTREAM_MANIFEST,
    read_json,
    sort_versions,
)

UPSTREAM = "upstream"
FORK = "fork"
DISCOVERED = "discovered"


def warn(msg: str) -> None:
    print(f"warning: {msg}", file=sys.stderr)


@dataclass
class ModEntry:
    id: str
    author: str
    info: dict[str, Any]
    path: Path


@dataclass
class Tree:
    authors: dict[str, dict[str, Any]] = field(default_factory=dict)
    mods: dict[str, ModEntry] = field(default_factory=dict)


@dataclass
class MergedMod:
    id: str
    author: str
    layer: str
    info: dict[str, Any]
    # Which layer each version came from
    origins: dict[str, str]


@dataclass
class Merged:
    authors: dict[str, dict[str, Any]]
    mods: dict[str, MergedMod]


def load_tree(root: Path) -> Tree:
    tree = Tree()
    if not root.is_dir():
        return tree
    for author_dir in sorted(p for p in root.iterdir() if p.is_dir()):
        author_json = author_dir / "author.json"
        if author_json.exists():
            tree.authors[author_dir.name] = read_json(author_json)
        for mod_dir in sorted(p for p in author_dir.iterdir() if p.is_dir()):
            info_path = mod_dir / "info.json"
            if not info_path.exists():
                continue
            info = read_json(info_path)
            mod_id = info.get("id")
            if not mod_id:
                warn(f"{info_path} has no id, skipped")
                continue
            if mod_id in tree.mods:
                warn(f"duplicate mod id {mod_id} in {info_path}, skipped")
                continue
            tree.mods[mod_id] = ModEntry(mod_id, author_dir.name, info, info_path)
    return tree


def load_discovered(root: Path = DISCOVERED_DIR) -> dict[str, dict[str, Any]]:
    """Map of mod id to its discovered versions."""
    out: dict[str, dict[str, Any]] = {}
    if not root.is_dir():
        return out
    for path in sorted(root.glob("*.json")):
        data = read_json(path)
        out[data["id"]] = data.get("versions", {})
    return out


def load_overrides(path: Path = OVERRIDES_PATH) -> dict[str, Any]:
    data = read_json(path) if path.exists() else {}
    data.setdefault("hashes", {})
    return data


def apply_hash_overrides(info: dict[str, Any], hashes: dict[str, str]) -> None:
    for version in info.get("versions", {}).values():
        for artifact in version.get("artifacts", []):
            fixed = hashes.get(artifact.get("url"))
            if fixed:
                artifact["sha256"] = fixed


def merge(
    upstream: Tree,
    fork: Tree,
    discovered: dict[str, dict[str, Any]],
    overrides: dict[str, Any] | None = None,
) -> Merged:
    """Upstream wins for metadata and for any version key it has, the other layers only add."""
    authors = dict(fork.authors)
    authors.update(upstream.authors)

    mods: dict[str, MergedMod] = {}
    for layer, tree in ((UPSTREAM, upstream), (FORK, fork)):
        for mod_id, entry in tree.mods.items():
            if mod_id in mods:
                warn(f"{mod_id} exists upstream and in fork/manifest, upstream entry used")
                base = mods[mod_id]
                for key, version in entry.info.get("versions", {}).items():
                    if key not in base.info["versions"]:
                        base.info["versions"][key] = copy.deepcopy(version)
                        base.origins[key] = layer
                continue
            info = copy.deepcopy(entry.info)
            info.setdefault("versions", {})
            mods[mod_id] = MergedMod(mod_id, entry.author, layer, info, dict.fromkeys(info["versions"], layer))

    for mod_id, versions in discovered.items():
        mod = mods.get(mod_id)
        if mod is None:
            warn(f"discovered versions for unknown mod {mod_id} ignored")
            continue
        for key, version in versions.items():
            if key not in mod.info["versions"]:
                mod.info["versions"][key] = copy.deepcopy(version)
                mod.origins[key] = DISCOVERED

    hashes = (overrides or {}).get("hashes", {})
    for mod in mods.values():
        mod.info["versions"] = sort_versions(mod.info["versions"])
        if hashes:
            apply_hash_overrides(mod.info, hashes)

    return Merged(authors, mods)


def load_merged(with_overrides: bool = True) -> Merged:
    return merge(
        load_tree(UPSTREAM_MANIFEST),
        load_tree(FORK_MANIFEST),
        load_discovered(),
        load_overrides() if with_overrides else None,
    )
