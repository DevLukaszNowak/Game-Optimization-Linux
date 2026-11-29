# GameOpti roadmap

Updated 29 November 2026.

## Current release

[GameOpti 2.4.0](docs/release-notes-2.4.0.md) ships one desktop app with HelixSR,
a unified compositor choice, GPU-memory setup and searchable Help. The Flatpak,
AppImage and native Arch package are distributed through GitHub Releases.

The Beta 2.0 feature set is already available: launcher profiles, Gamescope,
GameMode, MangoHud, OptiScaler and FSR variants, DLSS Enabler, post-processing,
frame generation, GPU-memory protection, Btrfs compression, performance
measurements, Proton tweaks and custom launch commands.

See the [README](README.md#features) for features and requirements, and the
[2.1 release notes](docs/release-notes-2.1.md) for the preceding release.

## Current work

- Collect compatibility reports from more GPUs, distributions and games.
- Fix reported bugs and improve the desktop layout.
- Check graphics tools together across Steam, Heroic, Lutris and their Flatpak runtimes.
- Make installation, configuration, errors and restore actions easier to follow.

## Later plans

Controller and TV use moves to the separate
[GameOpti LXB](https://github.com/DevVoidPL/GameOpti-LXB) project. Work on the
regular GameOpti application takes priority for now.

AI Graphics Remaster and broader game/engine recognition remain research
ideas without a release date. Existing resource-management tools have their
own kernel and driver requirements; they do not promise a performance gain.

[Report a problem](https://github.com/DevLukaszNowak/Game-Optimization-Linux/issues) ·
[YouTube](https://www.youtube.com/@Void_Developer_PL)
