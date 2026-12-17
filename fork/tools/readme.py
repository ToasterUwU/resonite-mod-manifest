"""Render README.md from fork/README_TEMPLATE.md with what the fork adds on top of upstream."""

from __future__ import annotations

import sys

from .common import FORK_DIR, REPO_ROOT, UPSTREAM_MANIFEST, newest, semver_key
from .layers import FORK, Merged, MergedMod, load_merged, load_overrides, load_tree

TEMPLATE = FORK_DIR / "README_TEMPLATE.md"
README = REPO_ROOT / "README.md"


def author_name(merged: Merged, mod: MergedMod) -> str:
    author = merged.authors.get(mod.author, {}).get("author", {})
    return next(iter(author), mod.author)


def line(merged: Merged, mod: MergedMod, suffix: str = "") -> str:
    return f"- [{mod.info['name']}]({mod.info['sourceLocation']}) (by {author_name(merged, mod)}){suffix}"


def render(merged: Merged, upstream_versions: dict[str, list[str]], hash_fixes: int) -> str:
    by_name = sorted(merged.mods.values(), key=lambda m: m.info["name"].lower())
    fork_only = [line(merged, m) for m in by_name if m.layer == FORK]
    newer = []
    for mod in by_name:
        ours = newest(mod.info["versions"])
        theirs = newest(upstream_versions.get(mod.id, []))
        if theirs and ours and semver_key(ours) > semver_key(theirs):
            newer.append(line(merged, mod, f" - {ours} (upstream: {theirs})"))
    text = TEMPLATE.read_text(encoding="utf-8")
    text = text.replace("%FORK_ONLY%", "\n".join(fork_only) or "None right now.")
    text = text.replace("%NEWER%", "\n".join(newer) or "None right now, upstream is up to date.")
    return text.replace("%HASH_FIXES%", str(hash_fixes))


def main() -> int:
    upstream = load_tree(UPSTREAM_MANIFEST)
    upstream_versions = {mod_id: list(e.info.get("versions", {})) for mod_id, e in upstream.mods.items()}
    text = render(load_merged(), upstream_versions, len(load_overrides()["hashes"]))
    if not README.exists() or README.read_text(encoding="utf-8") != text:
        README.write_text(text, encoding="utf-8")
        print("README.md updated")
    return 0


if __name__ == "__main__":
    sys.exit(main())
