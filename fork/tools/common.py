"""Shared paths, JSON IO and semver ordering for the fork tools."""

from __future__ import annotations

import json
import re
import tomllib
from functools import cache
from pathlib import Path
from typing import Any
from urllib.parse import quote

REPO_ROOT = Path(__file__).resolve().parents[2]
UPSTREAM_MANIFEST = REPO_ROOT / "manifest"
FORK_DIR = REPO_ROOT / "fork"
FORK_MANIFEST = FORK_DIR / "manifest"
DISCOVERED_DIR = FORK_DIR / "discovered"
OVERRIDES_PATH = FORK_DIR / "overrides.json"
CONFIG_PATH = FORK_DIR / "config.toml"
SCHEMAS_DIR = REPO_ROOT / "schemas"
MANIFEST_OUT = REPO_ROOT / "manifest.json"

# Same pattern the mod schema enforces on version keys.
SEMVER_RE = re.compile(
    r"^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)"
    r"(?:-((?:0|[1-9]\d*|\d*[a-zA-Z-][0-9a-zA-Z-]*)(?:\.(?:0|[1-9]\d*|\d*[a-zA-Z-][0-9a-zA-Z-]*))*))?"
    r"(?:\+([0-9a-zA-Z-]+(?:\.[0-9a-zA-Z-]+)*))?$"
)


def read_json(path: Path) -> Any:
    with path.open(encoding="utf-8-sig") as f:
        return json.load(f)


def write_json(path: Path, data: Any) -> None:
    """Write JSON in the fork's own style: tabs, raw unicode, trailing newline."""
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(data, indent="\t", ensure_ascii=False) + "\n"
    if path.exists() and path.read_text(encoding="utf-8") == text:
        return
    path.write_text(text, encoding="utf-8")


def is_semver(version: str) -> bool:
    return SEMVER_RE.match(version) is not None


def semver_key(version: str) -> tuple:
    """Sort key following semver precedence; unparseable versions sort lowest."""
    m = SEMVER_RE.match(version)
    if not m:
        return (0, (), (), version)
    core = (int(m[1]), int(m[2]), int(m[3]))
    if m[4] is None:
        # A release sorts above every pre-release of the same core version.
        return (1, core, (1,), "")
    idents = tuple((0, int(p), "") if p.isdigit() else (1, 0, p) for p in m[4].split("."))
    return (1, core, (0, idents), "")


def is_prerelease(version: str) -> bool:
    m = SEMVER_RE.match(version)
    return bool(m and m[4])


def newest(versions: list[str] | Any) -> str | None:
    versions = list(versions)
    return max(versions, key=semver_key) if versions else None


def sort_versions(versions: dict[str, Any]) -> dict[str, Any]:
    """Newest first."""
    return dict(sorted(versions.items(), key=lambda kv: semver_key(kv[0]), reverse=True))


def discovered_path(mod_id: str) -> Path:
    # Mod ids may contain "/" or spaces, the real id is stored inside the file.
    return DISCOVERED_DIR / f"{quote(mod_id, safe='.-_')}.json"


def add_discovered(mod_id: str, versions: dict[str, Any]) -> None:
    path = discovered_path(mod_id)
    data = read_json(path) if path.exists() else {"id": mod_id, "versions": {}}
    data["versions"].update(versions)
    data["versions"] = sort_versions(data["versions"])
    write_json(path, data)


@cache
def load_config() -> dict[str, Any]:
    if not CONFIG_PATH.exists():
        return {}
    with CONFIG_PATH.open("rb") as f:
        return tomllib.load(f)


def mod_config(mod_id: str) -> dict[str, Any]:
    return load_config().get("mods", {}).get(mod_id, {})
