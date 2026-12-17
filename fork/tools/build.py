"""Build manifest.json from all layers, in the same shape upstream's generate_manifest.py produces."""

from __future__ import annotations

import argparse
import copy
import json
import sys
from typing import Any

from jsonschema import Draft202012Validator

from .common import MANIFEST_OUT, SCHEMAS_DIR, read_json
from .layers import Merged, load_merged

SCHEMA_VERSION = "1.1.1"


def build_manifest(merged: Merged) -> dict[str, Any]:
    objects: dict[str, Any] = {}
    for folder, author_info in merged.authors.items():
        objects[folder] = {"author": author_info["author"], "entries": {}}

    for mod in merged.mods.values():
        if mod.author not in objects:
            print(f"warning: {mod.id} skipped, author {mod.author} has no author.json", file=sys.stderr)
            continue
        entry = copy.deepcopy(mod.info)
        entry.pop("id", None)
        if isinstance(entry.get("additionalAuthors"), list):
            entry["additionalAuthors"] = {
                key: merged.authors[key]["author"] if key in merged.authors else {}
                for key in entry["additionalAuthors"]
            }
        objects[mod.author]["entries"][mod.id] = entry

    objects = {k: v for k, v in objects.items() if v["entries"]}
    return {"schemaVersion": SCHEMA_VERSION, "objects": objects}


def dump_manifest(manifest: dict[str, Any]) -> str:
    return json.dumps(manifest, indent=4, separators=(",", ": "), sort_keys=True)


def validate(merged: Merged) -> list[str]:
    mod_validator = Draft202012Validator(read_json(SCHEMAS_DIR / "mod-schema.json"))
    author_validator = Draft202012Validator(read_json(SCHEMAS_DIR / "author-schema.json"))
    errors = []
    for mod in merged.mods.values():
        for err in mod_validator.iter_errors(mod.info):
            path = "/".join(str(p) for p in err.absolute_path)
            errors.append(f"{mod.id}: {path}: {err.message}")
    for folder, author in merged.authors.items():
        errors.extend(f"author {folder}: {err.message}" for err in author_validator.iter_errors(author))
    return errors


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--validate", action="store_true", help="check merged entries against the schemas")
    parser.add_argument("--check", action="store_true", help="fail if manifest.json is out of date, write nothing")
    args = parser.parse_args()

    merged = load_merged()
    if args.validate:
        errors = validate(merged)
        for e in errors:
            print(f"error: {e}", file=sys.stderr)
        if errors:
            return 1

    text = dump_manifest(build_manifest(merged))
    current = MANIFEST_OUT.read_text(encoding="utf-8") if MANIFEST_OUT.exists() else None
    if args.check:
        if current != text:
            print("manifest.json is out of date", file=sys.stderr)
            return 1
        return 0
    if current != text:
        MANIFEST_OUT.write_text(text, encoding="utf-8")
        print("manifest.json updated")
    else:
        print("manifest.json unchanged")
    return 0


if __name__ == "__main__":
    sys.exit(main())
