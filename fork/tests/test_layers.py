from pathlib import Path

from fork.tools.build import build_manifest
from fork.tools.common import newest, semver_key, sort_versions
from fork.tools.layers import DISCOVERED, FORK, UPSTREAM, ModEntry, Tree, merge

AUTHOR = {"author": {"Someone": {"url": "https://example.com"}}}


def artifact(url, sha="aa"):
    return {"url": url, "sha256": sha}


def tree(*mods, authors=("someone",)):
    t = Tree(authors=dict.fromkeys(authors, AUTHOR))
    for author, info in mods:
        t.mods[info["id"]] = ModEntry(info["id"], author, info, Path("info.json"))
    return t


def info(mod_id, versions, **meta):
    return {"id": mod_id, "name": mod_id, "versions": versions, **meta}


def test_semver_ordering():
    ordered = ["1.0.0-alpha", "1.0.0-alpha.1", "1.0.0-alpha.beta", "1.0.0-beta.2", "1.0.0-beta.11", "1.0.0", "1.10.0"]
    shuffled = [ordered[i] for i in (5, 2, 6, 0, 4, 1, 3)]
    assert sorted(shuffled, key=semver_key) == ordered
    assert newest(["not-a-version", "0.0.1"]) == "0.0.1"
    assert list(sort_versions({"1.0.0": 1, "2.0.0": 2, "1.5.0-rc.1": 3})) == ["2.0.0", "1.5.0-rc.1", "1.0.0"]


def test_upstream_wins_metadata_and_shared_versions():
    upstream = tree(
        ("someone", info("a.b", {"1.0.0": {"artifacts": [artifact("u1")], "changelog": "curated"}}, description="up"))
    )
    fork = tree(("someone", info("a.b", {"1.0.0": {"artifacts": [artifact("f1")]}, "1.1.0": {"artifacts": []}})))
    discovered = {"a.b": {"1.1.0": {"artifacts": [artifact("d")]}, "1.2.0": {"artifacts": [artifact("d2")]}}}
    mod = merge(upstream, fork, discovered).mods["a.b"]
    assert mod.info["description"] == "up"
    assert mod.info["versions"]["1.0.0"]["changelog"] == "curated"
    assert mod.origins == {"1.0.0": UPSTREAM, "1.1.0": FORK, "1.2.0": DISCOVERED}
    assert list(mod.info["versions"]) == ["1.2.0", "1.1.0", "1.0.0"]


def test_hash_overrides_apply_last():
    upstream = tree(("someone", info("a.b", {"1.0.0": {"artifacts": [artifact("u1", "stale")]}})))
    merged = merge(upstream, Tree(), {}, {"hashes": {"u1": "fixed"}})
    assert merged.mods["a.b"].info["versions"]["1.0.0"]["artifacts"] == [artifact("u1", "fixed")]


def test_discovered_for_unknown_mod_is_ignored():
    assert merge(Tree(), Tree(), {"gone.mod": {"1.0.0": {}}}).mods == {}


def test_build_shape_matches_upstream_generator():
    upstream = tree(
        ("someone", info("a.b", {"1.0.0": {"artifacts": []}}, additionalAuthors=["someone", "missing"])),
        ("empty", info("c.d", {"1.0.0": {"artifacts": []}})),
        authors=("someone", "unused"),
    )
    manifest = build_manifest(merge(upstream, Tree(), {}))
    assert manifest == {
        "schemaVersion": "1.1.1",
        "objects": {
            "someone": {
                "author": AUTHOR["author"],
                "entries": {
                    "a.b": {
                        "name": "a.b",
                        "versions": {"1.0.0": {"artifacts": []}},
                        "additionalAuthors": {"someone": AUTHOR["author"], "missing": {}},
                    }
                },
            }
        },
    }
