# GameOpti 2.4.0

GameOpti 2.4.0 is the stable desktop release for x86_64 Linux. The Flatpak,
AppImage and native Arch package are available on GitHub.

## Changes since 2.3.0 Beta

- The per-game HelixSR panel supports HLX DLSS, HLX FSR 4 and HelixSR-FG.
  GameOpti fetches the official archive, checks its SHA-256 digest, resumes
  interrupted downloads when the server allows it, and can import an archive
  you already have. It runs the upstream setup for variants that need local
  model preparation and keeps backups of game files it replaces.
- GPU Memory Protection now explains missing host requirements and offers
  distro-specific setup for `dmemcg-booster`. Game launches can continue if
  GameOpti cannot apply protection. Smart GPU Scope remains the separate
  resource controller. The two tools report their own status.
- The Aqueous installer shows what it will change before it runs and checks the
  installed compositor. It uses Seafoam Labs packages on supported Arch hosts
  with an x86-64-v3 CPU, builds from source on non-Atomic Fedora, and checks
  dependency versions on Debian and Ubuntu before offering a source build.
  Per-game settings include scaling, output, workspace and XWayland handling.
- Optimization has five tabs and a launch command preview. Each profile saves
  one compositor choice: Gamescope, Aqueous or None. GameMode can be used
  alongside either compositor. The tab bars in game details, Optimization and
  Upscaling & effects now use the same layout.
- The searchable Help page covers graphics setup, game profiles, MangoHud
  recordings and how to compare a change with a baseline.
- Couch Edition and its controller interface have been retired. Existing
  launch shortcuts still open the desktop app. The game runner is included.
- Fixed clearing the Aqueous workspace in a saved profile and recognition of
  the new AppImage in Steam Launch Options. Older reviewed AppImages still work
  with the Steam connection panel.

## GPU-memory setup on different distributions

- CachyOS can install `dmemcg-booster` from its package repositories. On
  standard Arch Linux, GameOpti shows the manual AUR steps.
- On regular Fedora, GameOpti offers a consented installation from COPR after
  checking for a matching build. Fedora 44 and 45 builds are documented.
  Fedora Atomic uses manual package layering.
- On Debian and Ubuntu, the panel points to a source build when the running
  kernel exposes the `dmem` controller. Ubuntu 24.04 HWE and Ubuntu 26.04 can
  expose it. Debian 13 and Ubuntu 24.04 GA lack it in their stock kernels.
- Effective protection still depends on the kernel or backports, the GPU driver
  exposing a memory region, and working systemd user scopes. The
  [GPU-memory guide](https://github.com/DevLukaszNowak/Game-Optimization-Linux/blob/v2.4.0/docs/gpu-memory.md)
  lists the full requirements and supported launcher paths.

## Game checks and known issues

HLX DLSS and HLX FSR 4 were tested in The Witcher 3 DX12 on a Radeon RX 6600 XT.
HelixSR-FG 2× ran in RoboCop: Rogue City on the same GPU. The HelixSR overlay can
still say frame generation is missing while the game log shows it is active.
Frame generation remains unreliable in The Witcher 3. Launching that game
through Aqueous also needs further investigation.

Game, GPU and driver support varies. Check a game with your own settings before
keeping a graphics change. HelixSR and other optional graphics components are
downloaded separately under their upstream terms.

## Download and update

Choose one x86_64 package and verify it with `SHA256SUMS`. Follow the
[installation guide](https://github.com/DevLukaszNowak/Game-Optimization-Linux/blob/v2.4.0/docs/install-2.4.0.md)
for installation commands and the Flatpak beta-to-stable transition. The Flatpak
App ID and profile formats are the same as before. Standalone bundles are updated
by downloading a new release. The Arch package is distributed here on GitHub.
