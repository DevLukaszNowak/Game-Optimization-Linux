# GameOpti roadmap

Updated December 2026.

## Current release

[GameOpti 2.7.0](https://github.com/DevLukaszNowak/Game-Optimization-Linux/releases/tag/v2.7.0) has a new interface, changes several game settings at once, records with the VerseHUD engine and compresses games on Btrfs, or with SquashFS in native Steam libraries on ext4 and XFS. The [changelog](CHANGELOG.md) lists the changes and the [website](https://devlukasznowak.github.io/Game-Optimization-Linux/features.html) describes each feature.

## Current work

- Collect compatibility reports from more GPUs, distributions and games.
- Fix reported bugs and improve the desktop layout.
- Check graphics tools together across Steam, Heroic, Lutris and their Flatpak runtimes.
- Make installation, configuration, errors and restore actions easier to follow.

## Plans for 3.0

### Texture and graphics remaster

The remaster is in beta. It can process the whole of GTA IV Complete Edition, and a single sample texture in Cyberpunk 2077, Quake and LibreQuake. We want to extend it to many games on different engines. Each engine has its own archives and texture formats, so the plan is to add engines one at a time. Some games may never fit.

### CPU optimization

We are working on GameOpti's own way of sharing the processor between a game and background programs. The aim is steadier frametimes in games limited by the CPU. Results will depend on the game, the processor and the kernel.

3.0 has no release date yet.

## Other projects

[VerseHUD](https://github.com/DevLukaszNowak/VerseHUD) develops the performance overlay and benchmarks. Controller and TV use belongs to [GameOptimization LXB](https://github.com/DevLukaszNowak/Game-Optimization-LXB).

[Report a problem](https://github.com/DevLukaszNowak/Game-Optimization-Linux/issues) ·
[YouTube](https://www.youtube.com/@Void_Developer_PL)
