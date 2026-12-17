"""Drop fork data that upstream covers by now, so the fork only carries what upstream lacks."""

from __future__ import annotations

import shutil
import sys

from .common import DISCOVERED_DIR, FORK_MANIFEST, UPSTREAM_MANIFEST, add_discovered, read_json, write_json
from .layers import Tree, load_tree


def prune_discovered(upstream: Tree, fork: Tree) -> None:
    for path in sorted(DISCOVERED_DIR.glob("*.json")) if DISCOVERED_DIR.is_dir() else []:
        data = read_json(path)
        mod_id = data["id"]
        owner = upstream.mods.get(mod_id) or fork.mods.get(mod_id)
        if owner is None:
            print(f"[{mod_id}] no longer listed anywhere, discovered versions removed")
            path.unlink()
            continue
        listed = set(owner.info.get("versions", {}))
        if mod_id in upstream.mods and mod_id in fork.mods:
            listed |= set(fork.mods[mod_id].info.get("versions", {}))
        kept = {k: v for k, v in data["versions"].items() if k not in listed}
        dropped = sorted(set(data["versions"]) - set(kept))
        if dropped:
            print(f"[{mod_id}] now listed in its manifest entry: {', '.join(dropped)}")
        if kept:
            data["versions"] = kept
            write_json(path, data)
        else:
            path.unlink()


def prune_fork_mods(upstream: Tree, fork: Tree) -> None:
    for mod_id, entry in fork.mods.items():
        if mod_id not in upstream.mods:
            continue
        upstream_versions = upstream.mods[mod_id].info.get("versions", {})
        extra = {k: v for k, v in entry.info.get("versions", {}).items() if k not in upstream_versions}
        if extra:
            add_discovered(mod_id, extra)
        print(f"[{mod_id}] added upstream, fork entry removed ({len(extra)} extra versions kept)")
        shutil.rmtree(entry.path.parent)


def prune_authors() -> None:
    """Remove fork author folders without mods; upstream supplies the author when it has one."""
    for author_dir in sorted(p for p in FORK_MANIFEST.iterdir() if p.is_dir()) if FORK_MANIFEST.is_dir() else []:
        if any(p.is_dir() for p in author_dir.iterdir()):
            continue
        print(f"author {author_dir.name} has no fork mods left, removed")
        shutil.rmtree(author_dir)


def main() -> int:
    upstream = load_tree(UPSTREAM_MANIFEST)
    prune_fork_mods(upstream, load_tree(FORK_MANIFEST))
    prune_authors()
    prune_discovered(upstream, load_tree(FORK_MANIFEST))
    return 0


if __name__ == "__main__":
    sys.exit(main())
