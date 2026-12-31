# Resonite Mod Manifest (auto-updating fork)
[![Update Manifest](https://github.com/ToasterUwU/resonite-mod-manifest/actions/workflows/fork-update.yml/badge.svg)](https://github.com/ToasterUwU/resonite-mod-manifest/actions/workflows/fork-update.yml)

## How to use

To use this fork as the mod manifest in Resolute, go to Resolute's advanced settings and put this URL in the "Custom manifest URL" field: https://raw.githubusercontent.com/ToasterUwU/resonite-mod-manifest/refs/heads/main/manifest.json

## Warning

This fork is bleeding edge. Nobody checks the mod updates here by hand, the repo updates itself. If you get a funky bug, a virus, or whatever, don't blame me, blame yourself.

## How it works

Everything from the [official manifest](https://github.com/resonite-modding-group/resonite-mod-manifest) is merged in automatically, and on top of that this fork:

- adds new releases of every listed mod as soon as they are published (GitHub, Codeberg/Forgejo/Gitea and GitLab)
- lists some mods the official manifest doesn't have
- corrects hashes of files that were re-uploaded after they were listed (currently 5)

Whenever the official manifest has a version too, its entry is used.

## Mods only in this fork

- [Gif Importer](https://github.com/LeCloutPanda/GifImporter) (by LeCloutPanda)
- [InventoryHelper](https://github.com/noblereign/InventoryHelper) (by noblereign)
- [NoSRanipal](https://github.com/zahndy/NoSRanipal) (by zahndy)
- [OperatorLikeNeos](https://github.com/ginjake/ResoniteOperatorLikeNeos) (by ginjake)
- [ProtoFluxContextualActions](https://github.com/IHaveAName2653/ProtoFluxContextualActions) (by IHaveAName2653)
- [ProxyVisuals](https://github.com/LeCloutPanda/ProxyVisuals) (by LeCloutPanda)
- [UnityPackageImporter](https://github.com/Artbyo3/ResoniteUnityPackagesImporter) (by Artbyo3)
- [VideoProxy](https://github.com/LeCloutPanda/VideoProxy) (by LeCloutPanda)

## Mods with newer versions than the official manifest

- [bHapticsLib](https://github.com/nalathethird/bHapticsLib) (by nalathethird) - 1.0.9 (upstream: 1.0.8)
- [HeadlessUserCulling](https://codeberg.org/Raidriar/HeadlessUserCulling) (by Raidriar) - 2.0.0-pre.3 (upstream: 1.1.3)
- [ProtoFluxOverhaul](https://github.com/DexyThePuppy/ProtoFluxOverhaul) (by DexyThePuppy) - 1.6.0 (upstream: 1.5.2)
- [ResoniteScreenshotExtensions](https://github.com/hantabaru1014/ResoniteScreenshotExtensions) (by hantabaru1014) - 2.4.0 (upstream: 2.3.0)
- [SessionCaptureBlocker](https://github.com/nalathethird/SessionCaptureBlocker) (by nalathethird) - 1.1.0 (upstream: 1.0.3)
- [VRCFTReceiver](https://github.com/hazre/VRCFTReceiver) (by hazre) - 2.0.0-rc.3 (upstream: 1.0.4)

## Adding a mod

Mods belong in the [official manifest](https://github.com/resonite-modding-group/resonite-mod-manifest), and this fork picks them up from there. If you want a mod listed here first, open a PR that adds it under `fork/manifest/<author>/<Mod>/info.json` (same format as `manifest/`).

## Finding Mods

For an easy way to find and manage mods, check out [Resolute](https://github.com/Gawdl3y/Resolute).
