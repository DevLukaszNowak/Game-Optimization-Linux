<p align="center">
  <img src="src/game_optimization_linux/assets/branding/game-optimization-linux-app-icon.svg" width="96" alt="GameOpti logo">
</p>

# GameOpti

GameOpti is a Linux desktop app by **DevŁukaszNowak** for people who play through Steam, Heroic or Lutris. It keeps launch settings per game, changes graphics settings in supported games, records frametimes and compresses installed games.

**[Website and documentation](https://devlukasznowak.github.io/Game-Optimization-Linux/)** · **[Download 2.7.0](https://github.com/DevLukaszNowak/Game-Optimization-Linux/releases/tag/v2.7.0)**

![GameOpti 2.7.0 library with Cyberpunk 2077, Dying Light 2, Elden Ring and Grand Theft Auto V](site/assets/screens/library.webp)

## What is new in 2.7.0

The interface has been redone in graphite and emerald, with a new icon. Each game has six tabs: Overview, Optimize, Launch & Proton, Upscaling & effects, Graphics and Compression.

**Game settings.** Choose Quality or Performance, tick the settings you want to change and apply them together. GameOpti backs up the file first. It can read and write settings in Cyberpunk 2077, Dying Light 2 and compatible Unreal Engine games. In The Witcher 3 it changes only motion blur for now. In other games you change settings in the game menu.

![Game settings for Cyberpunk 2077 with three changes selected](site/assets/screens/settings.webp)

**Benchmark.** Record a scene before and after a change and compare both frametime graphs. It works with Vulkan games, including Direct3D games that run through DXVK or VKD3D-Proton. OpenGL games are not recorded, and recording is off when GameOpti detects anti-cheat. For Lutris games, record with VerseHUD and import the file.

![Benchmark tab with two simulated recordings on one frametime graph](site/assets/screens/benchmark.webp)

The recordings in this picture are simulated. They are not a benchmark result.

**Compression.** GameOpti checks the filesystem and picks the method: Zstandard on Btrfs, or a SquashFS image for native Steam libraries on ext4 and XFS. You can choose the other method yourself where it is supported.

![Compression tab for a game on ext4, with SquashFS selected automatically](site/assets/screens/compression.webp)

**Graphics (beta).** Texture remaster and upscaling. In GTA IV Complete Edition you can process the whole game by texture category. In Cyberpunk 2077 (needs WolvenKit), Quake and LibreQuake it installs a single sample texture for now, after a preview. GameOpti keeps backups and restores the original files, unless they were changed after the installation.

There is also a light theme:

![GameOpti library in the light theme](site/assets/screens/light.webp)

## MangoHud and VerseHUD

From 2.7.0, GameOpti no longer manages MangoHud. For an overlay there is now a separate project, **[VerseHUD](https://github.com/DevLukaszNowak/VerseHUD)**: a light performance overlay with built-in benchmarks and frametime analysis, in the spirit of CapFrameX and MSI Afterburner, for Linux.

GameOpti uses the VerseHUD recording engine, which is included in every package. You only need to install VerseHUD if you want the on-screen overlay. Old MangoHud CSV logs can still be imported.

## Install

Packages are for Linux x86_64. For the Flatpak:

```sh
flatpak install --user ./GameOpti-2.7.0-x86_64.flatpak
flatpak run io.github.DevVoidPL.GameOptimizationLinux
```

The [release page](https://github.com/DevLukaszNowak/Game-Optimization-Linux/releases/tag/v2.7.0) also has an AppImage (glibc 2.35 or newer), a Fedora 45 RPM, an Arch package and the source archive. The [installation guide](https://devlukasznowak.github.io/Game-Optimization-Linux/documentation.html#install) covers requirements and the first launch from Steam.

## Plans for 3.0

- **Texture and graphics remaster.** It is in beta: GTA IV is covered as a whole, a few other games only with a sample. We want it to work in many games on different engines. This is an ambitious goal, because each engine stores textures in its own way.
- **CPU optimization.** We are working on GameOpti's own way of sharing the processor between a game and background programs.

There is no release date for 3.0 yet. See the [roadmap](ROADMAP.md).

## Licence

From 2.7.0, GameOpti is [GPL-3.0-only](LICENSE) with [additional terms](LICENSES/GameOpti-additional-terms.md). Versions up to 2.6.0 stay under MIT. Other components are listed in [THIRD_PARTY.md](THIRD_PARTY.md). Game titles and cover art in the screenshots belong to their respective owners.

GameOpti is free. You can [support development through PayPal](https://paypal.me/lukaszNowakPL).
