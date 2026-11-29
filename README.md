<p align="center">
  <img src="src/game_optimization_linux/assets/branding/game-optimization-linux-app-icon.svg" width="96" alt="GameOpti">
</p>

<h1 align="center">GameOpti 2.4.0</h1>

<p align="center">
  Manage your Linux games, per-game settings, graphics tools and performance measurements.
</p>

<p align="center">
  <a href="docs/release-notes-2.4.0.md"><img src="https://img.shields.io/badge/2.4.0-Stable-22c69a?style=for-the-badge" alt="2.4.0 stable"></a>
  <a href="https://github.com/DevLukaszNowak/Game-Optimization-Linux/releases/tag/v2.4.0"><img src="https://img.shields.io/badge/Download-2.4.0-2563eb?style=for-the-badge&amp;logo=linux&amp;logoColor=white" alt="Download GameOpti 2.4.0"></a>
  <a href="https://www.youtube.com/@Void_Developer_PL"><img src="https://img.shields.io/badge/YouTube-Project_updates-ff0033?style=for-the-badge&amp;logo=youtube&amp;logoColor=white" alt="Project updates on YouTube"></a>
</p>

<p align="center">
  <a href="#features">Features</a> ·
  <a href="#interface">Interface</a> ·
  <a href="#download-and-install">Download</a> ·
  <a href="#documentation">Documentation</a> ·
  <a href="#support-development">Support</a>
</p>

<p align="center">
  <img src="docs/screenshots/2.4.0-library.png" width="960" alt="GameOpti library with sample games">
</p>

I started GameOpti to manage my own Linux games, launch settings and tools in
one place. It keeps settings per game and helps me check what a change does.

GameOpti 2.4.0 adds HelixSR setup, expands GPU-memory setup options, and brings
Gamescope and Aqueous together in the Optimization tab. Open **Help** in the app
to find setup guides and measurement walkthroughs. The
[release notes](docs/release-notes-2.4.0.md) cover what changed since 2.3.0 Beta
and which games were tested.

Couch Edition is retired. GameOpti ships one desktop interface for mouse and
keyboard. Controller and TV development continues in
[GameOpti LXB](https://github.com/DevVoidPL/GameOpti-LXB).

Report problems through [GitHub Issues](https://github.com/DevLukaszNowak/Game-Optimization-Linux/issues).
Project updates, demonstrations and release news are on [YouTube](https://www.youtube.com/@Void_Developer_PL).

## Features

GameOpti handles per-game launching, performance analysis, Deep Compression
and resource management. It also manages external graphics and monitoring
tools, each with its own requirements and compatibility limits.

| | What it does |
| --- | --- |
| Game library and launchers | Finds games from Steam, Heroic and Lutris, including native and Flatpak installations. You can also add games manually. Includes library artwork, source filters and launcher backups. |
| Per-game profiles and launching | Keeps launch settings for each game instead of applying the same setup everywhere. GameOpti has its own Steam runner and can apply settings to Heroic and Lutris through their launch configuration. Profiles cover GameMode, display settings, resolution scaling, window modes and FPS limits. |
| Smart GPU Scope | Monitors resource pressure during a game session using Linux pressure and cgroup information. When CPU pressure stays high, it can adjust CPU weights for the isolated game and background processes you have opted in to. It tracks its own changes so they can be handled safely afterwards. This is not a custom GPU scheduler and it does not create extra VRAM. |
| GPU memory protection | On supported systems, GameOpti uses Linux `dmem.low` to give a game's GPU-memory allocations priority. This needs compatible kernel, driver and hardware support. It does not add physical VRAM or reduce a game's memory requirements. |
| Deep Compression | Analyses a game for files that may not be needed, such as unused language data, language-specific audio, old logs, caches, temporary files and installer leftovers. The analysis checks what can be handled safely; protected or uncertain files are not offered as ordinary cleanup targets. Selected files are moved to quarantine first, so you can test the game and restore them or remove the quarantine afterwards. Deep Compression does not require Btrfs. |
| Btrfs compression | Uses Btrfs zstd compression for game folders on Btrfs. GameOpti helps compare compression levels, measure storage before and after, track jobs and handle updates. This is separate from Deep Compression: it changes how files are stored, rather than deciding which game files can be removed. A separate deep-recompression operation is available for eligible Btrfs files. |
| Performance measurements | Lets you record a baseline, test a change and compare the results in the same game and scene. Measurements include FPS, 1% lows, frame times, power and memory where the required data is available. You can keep the change or go back to the previous setup. Results depend on the game and system; GameOpti does not promise an FPS increase for every title. |
| Gamescope and Aqueous | Supports Gamescope and Aqueous as optional compositor choices for runner launches. The Aqueous installer uses Seafoam Labs packages on supported Arch systems and offers source builds on regular Fedora and on Debian or Ubuntu with compatible dependencies. Per-game Aqueous settings cover window resolution and refresh rate, scaling, XWayland and GPU selection. |
| Upscaling and FSR | Manages OptiScaler installation, configuration, repair and restoration. Available FSR modes and variants include FSR 4 INT8 Lite and compatible community variants, subject to their own hardware and version requirements. |
| DLSS Enabler | Provides a separate per-game backend with configuration and diagnostics. Switching between DLSS Enabler and OptiScaler/Lite is explicit and reversible. |
| HelixSR | Downloads and verifies the official [HelixSR](https://github.com/lonewolf0622/HelixSR) release, resumes supported downloads and runs upstream model setup where needed. Install HLX DLSS or HLX FSR 4 per game, and enable HelixSR-FG where the game's DLSSG files are detected. GameOpti backs up files it replaces. |
| Frame generation | Select Off / lsfg-vk / MAKO Renderer / afmf-linux per game, with separate settings, on-demand component setup and compatibility checks. |
| Post-processing | Manages vkBasalt and ReShade presets, effects, effect order, parameters, shortcuts and per-game restoration. |
| MangoHud | Per-game configuration with a custom layout, colours, metric selection, placement, preview, FPS limiting and performance logging. |
| Proton tweaks | Per-game compatibility options applied through the launcher that starts the game. |
| Interface | Desktop interface for mouse and keyboard. Light and dark themes, searchable Help, and English, Polish and Spanish translations. |

Check these requirements before using the tools:

- Btrfs compression and deep recompression need the game files to be on Btrfs. Deep Compression does not.
- GPU-memory protection requires compatible `dmem` support from the kernel and hardware/driver stack.
- Gamescope, Aqueous and the graphics backends need their own host or runtime dependencies. Availability can differ between native and Flatpak launchers.
- **lsfg-vk and MAKO require a separately purchased copy of Lossless Scaling** and compatible files. **afmf-linux is an independent project**, not AMD's official Linux driver feature.
- Graphics backends can conflict with each other or with individual games. GameOpti checks for known conflicts before applying settings, but it cannot guarantee compatibility with every title. Anti-cheat is not bypassed.

## Interface

Each game page has sections for launch settings, Deep Compression, Btrfs tools,
graphics, MangoHud and performance measurements. Separate settings and status
indicators show which components are in use and what you can restore.

<table>
  <tr>
    <td width="50%"><img src="docs/screenshots/2.4.0-optimization.png" alt="Optimization tab with the launch plan preview and five sections"></td>
    <td width="50%"><img src="docs/screenshots/2.4.0-help.png" alt="Searchable Help page with the HelixSR article open"></td>
  </tr>
</table>

[Screenshot notes](docs/screenshots/README.md).

## Download and install

Download the package for your system and `SHA256SUMS` from
[GitHub Releases](https://github.com/DevLukaszNowak/Game-Optimization-Linux/releases/tag/v2.4.0).

| Package | Install or run |
| --- | --- |
| Flatpak | Install `GameOpti-2.4.0-x86_64.flatpak`. The runtime comes from Flathub. |
| AppImage | Make `GameOpti-2.4.0-x86_64.AppImage` executable and run it. |
| Arch Linux | Install `gameopti-2.4.0-1-x86_64.pkg.tar.zst` with `pacman -U`. |

The [installation guide](docs/install-2.4.0.md) shows the commands, checksum
verification and how to move an existing Couch or Desktop Flatpak to stable
while keeping your profiles. AppImage and Arch use the native settings paths.

For Steam, use the game's **Steam connection** panel to apply or restore
Launch Options. GameOpti asks before closing Steam and backs up the original
command. Heroic and Lutris use **Apply to launcher**. Make sure the tools a
game needs are available where its launcher runs.

## Future development

Controller and TV use moves to the separate
[GameOpti LXB](https://github.com/DevVoidPL/GameOpti-LXB) project. Work on the
main GameOpti application continues. See the [roadmap](ROADMAP.md) for current
work and future plans.

## Source layout

| Path | Contents |
| --- | --- |
| `src/game_optimization_linux/` | Application code, QML interface, translations and artwork. |
| `src/game_optimization_linux/qml/` | Qt/QML frontend. |
| `data/` | Desktop entry, AppStream metadata and installation assets. |
| `flatpak/` | Flatpak build manifest and build notes. |
| `libexec/` | Helper programs installed with the application. |
| `scripts/` | Asset build scripts and the runner installer. |
| `packaging/` | AppImage builder and Arch Linux recipe. |
| `docs/` | Feature guides and screenshots. |
| `.github/workflows/` | GitHub automation. |

## Documentation

- [Release status and plans](ROADMAP.md)
- [2.4.0 release notes](docs/release-notes-2.4.0.md)
- [Install and update](docs/install-2.4.0.md)
- [Architecture and launch flow](docs/architecture.md)
- [Previous release notes: 2.1](docs/release-notes-2.1.md)
- [Build the Flatpak](flatpak/README.md)
- [Sources for bundled components](docs/bundled-components.md)

For source development, use Python 3.12 or newer:

```bash
python -m venv .venv
.venv/bin/python -m pip install -e '.[dev]'
.venv/bin/game-optimization-linux
```

[Open an issue](https://github.com/DevLukaszNowak/Game-Optimization-Linux/issues)
with the application version, steps to reproduce the problem and **Copy system info**
from GameOpti. Remove personal data from any attached logs or screenshots.

## Support development

I build GameOpti and my other projects on my own, and they are free and open
source. I use AI as a coding tool; it helps me make better apps. On many days I
work on them from morning until late at night.

I pay for development myself, so I look out for promotions, free AI credits and
other ways to keep the costs down. If you want to help, your support goes toward
AI tools, games I buy to test compatibility and performance, and new features.

Supporting the project is completely optional. GameOpti stays free either way.

<p align="center">
  <a href="https://paypal.me/lukaszNowakPL"><img src="https://img.shields.io/badge/PayPal-Support_development-00457C?style=for-the-badge&amp;logo=paypal&amp;logoColor=white" alt="Support GameOpti development via PayPal"></a>
</p>

## Credits and license

Created and maintained by **DevVoidPL**. Game Optimization Linux is licensed under
[MIT](LICENSE).

Some features are GameOpti's own code; others use or manage separate projects.
Thanks to the developers and contributors behind [GameMode](https://github.com/FeralInteractive/gamemode),
[Gamescope](https://github.com/ValveSoftware/gamescope), [Aqueous](https://github.com/Seafoam-Labs/Aqueous),
[MangoHud](https://github.com/flightlessmango/MangoHud),
[OptiScaler](https://github.com/optiscaler/OptiScaler),
[DLSS Enabler](https://github.com/artur-graniszewski/DLSS-Enabler), [HelixSR](https://github.com/lonewolf0622/HelixSR),
[vkBasalt](https://github.com/DadSchoorse/vkBasalt), [ReShade](https://reshade.me/),
[lsfg-vk](https://lsfg-vk.dev/), [MAKO](https://github.com/eugeniosegala/MAKO),
[afmf-linux](https://github.com/serialexperimentslainnnn/afmf-linux),
[dmemcg-booster](https://gitlab.steamos.cloud/holo/dmemcg-booster), Wine/Proton,
DXVK, vkd3d-proton, Mesa and the Btrfs/compsize communities. The authors of the
FSR variants and shaders used by the integrations are credited as well.

Third-party tools, game artwork and trademarks remain the property of their
respective authors and retain their own licenses. Proprietary Lossless Scaling
files are not bundled with GameOpti.
