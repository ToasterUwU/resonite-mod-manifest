import pytest
from fork.tools.layers import MergedMod
from fork.tools.providers import Asset, Release
from fork.tools.update import name_key, release_candidates, select_assets, tag_to_version

GH = "https://github.com/x/y/releases/download"


@pytest.mark.parametrize(
    ("tag", "prerelease", "expected"),
    [
        ("v1.2.3", False, "1.2.3"),
        ("1.2", False, "1.2.0"),
        ("V2.0.0-alpha.0", True, "2.0.0-alpha.0"),
        ("1.2.2-beta", False, "1.2.2-beta"),
        ("v2.0.0-rc.3", True, "2.0.0-rc.3"),
        ("v1.0.0-alpha.1", False, "1.0.0-alpha.1"),
        ("4.0.2-preview", False, "4.0.2-preview"),
        ("1.0b2", False, "1.0.0-b.2"),
        ("1.0.0-rc10", False, "1.0.0-rc.10"),
        ("1.2.0", True, "1.2.0-pre"),
        ("1.2.3.4", False, None),
        ("v0.1.0.0", False, None),
        ("1.0.0_final", False, None),
        ("latest", False, None),
        ("release-1.0.0", False, None),
    ],
)
def test_tag_to_version(tag, prerelease, expected):
    assert tag_to_version(tag, prerelease) == expected


def test_name_key_strips_versions():
    assert name_key("Mod-1.2.3.dll") == name_key("Mod-v1.3.0-beta.dll") == "mod.dll"
    assert name_key("0Harmony.dll") == "0harmony.dll"


def assets(*names):
    return [Asset(n, f"{GH}/v1/{n}") for n in names]


def picked(selection):
    return [(a.name, extras) for a, extras in selection]


def test_inherits_previous_artifacts_and_drops_junk():
    previous = {
        "artifacts": [
            {"url": f"{GH}/v0/ResoniteModLoader.dll", "sha256": "a"},
            {"url": f"{GH}/v0/vrc_parameters.json", "sha256": "b", "installLocation": "/rml_config"},
        ]
    }
    release = assets(
        "ResoniteModLoader.dll", "ResoniteModLoader.xml", "vrc_parameters.json", "README.md", "Mod.pdb", "src.zip"
    )
    selection, _ = select_assets({"name": "RML"}, previous, release, {})
    assert picked(selection) == [
        ("ResoniteModLoader.dll", {}),
        ("vrc_parameters.json", {"installLocation": "/rml_config"}),
    ]


def test_new_dll_next_to_known_artifact_goes_to_libs():
    previous = {"artifacts": [{"url": f"{GH}/v0/VRCFTReceiver.dll", "sha256": "a", "filename": "VRCFTReceiver.dll"}]}
    selection, notes = select_assets(
        {"name": "VRCFTReceiver"}, previous, assets("VRCFTReceiver.dll", "MeaMod.DNS.dll"), {}
    )
    assert picked(selection) == [
        ("VRCFTReceiver.dll", {"filename": "VRCFTReceiver.dll"}),
        ("MeaMod.DNS.dll", {"installLocation": "/rml_libs"}),
    ]
    assert notes == ["new dlls added to rml_libs: MeaMod.DNS.dll"]


def test_variant_builds_are_skipped():
    previous = {"artifacts": [{"url": f"{GH}/v0/ProtoFluxContextualActions.dll", "sha256": "a"}]}
    release = assets("ProtoFluxContextualActions-DEBUG.dll", "ProtoFluxContextualActions.dll", "Fix_BepInEx.dll")
    selection, _ = select_assets({"name": "ProtoFluxContextualActions"}, previous, release, {})
    assert picked(selection) == [("ProtoFluxContextualActions.dll", {})]


def test_fallback_without_previous():
    release = assets("UnityPackageImporter.dll", "YamlDotNet.dll", "LICENSE", "THIRD_PARTY_NOTICES.md")
    selection, _ = select_assets({"name": "UnityPackageImporter"}, None, release, {})
    assert picked(selection) == [("UnityPackageImporter.dll", {}), ("YamlDotNet.dll", {"installLocation": "/rml_libs"})]


def test_fallback_for_libraries():
    selection, _ = select_assets({"name": "Lib", "category": "Libraries"}, None, assets("A.dll", "B.dll"), {})
    assert picked(selection) == [
        ("A.dll", {"installLocation": "/rml_libs"}),
        ("B.dll", {"installLocation": "/rml_libs"}),
    ]


def test_config_include_and_exclude():
    cfg = {"include": [r"\.json$"], "exclude": ["Extra"]}
    selection, _ = select_assets({"name": "Mod"}, None, assets("Mod.dll", "Extra.dll", "config.json"), cfg)
    assert picked(selection) == [("config.json", {}), ("Mod.dll", {})]


def mod_with(*versions):
    info = {"id": "x.y", "name": "Y", "versions": {v: {} for v in versions}}
    return MergedMod("x.y", "x", "upstream", info, dict.fromkeys(versions, "upstream"))


def releases(*tags):
    return [Release(tag, f"https://github.com/x/y/releases/tag/{tag}") for tag in tags]


def test_only_newer_releases_oldest_first():
    found = release_candidates(mod_with("1.2.1", "1.1.0"), releases("1.3.0", "1.2.2-beta", "1.2.1", "1.0.0"), {})
    assert [v for v, _ in found] == ["1.2.2-beta", "1.3.0"]


def test_release_after_its_prerelease():
    found = release_candidates(mod_with("1.2.2-beta"), releases("1.2.2", "1.2.2-beta"), {})
    assert [v for v, _ in found] == ["1.2.2"]


def test_mod_without_versions_gets_only_newest():
    found = release_candidates(mod_with(), releases("2.0.0", "1.0.0"), {})
    assert [v for v, _ in found] == ["2.0.0"]


def test_tag_prefix_and_skip_prereleases():
    cfg = {"tagPrefix": "ModA-", "skipPrereleases": True}
    found = release_candidates(mod_with("1.0.0"), releases("ModA-1.1.0", "ModB-2.0.0", "ModA-1.2.0-rc.1"), cfg)
    assert [v for v, _ in found] == ["1.1.0"]
