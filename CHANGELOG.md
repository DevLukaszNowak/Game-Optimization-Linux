# Changelog

## [2.7.0](https://github.com/DevLukaszNowak/Game-Optimization-Linux/releases/tag/v2.7.0)

### Interface

- New graphite and emerald look, a new black icon and the short name GameOpti. The App ID is unchanged, so the Flatpak updates in place.
- Each game has six tabs: Overview, Optimize, Launch & Proton, Upscaling & effects, Graphics and Compression.
- Covers are cropped to fill their frames, so the app no longer adds black bars around them.
- Icons in the light theme are also visible when the system renders the app without a graphics card.

### Optimization

- Game settings has two goals, Quality and Performance. Tick several settings and apply them together. A backup is made first and no recording is needed.
- GameOpti reads and writes settings files for Cyberpunk 2077, Dying Light 2 and compatible Unreal Engine games, plus motion blur in The Witcher 3. In other games you change settings in the game menu.
- The performance diagnosis can list several causes at once, checks the busiest processor core and names the data it did not have.
- In VerseHUD recordings, stutters are counted against neighbouring frames, so a fast menu before a slower scene no longer adds false stutters.

### MangoHud and VerseHUD

- GameOpti no longer manages MangoHud. For an overlay there is now a separate project, [VerseHUD](https://github.com/DevLukaszNowak/VerseHUD), with built-in benchmarks and frametime analysis.
- Benchmark uses the VerseHUD recording engine included with GameOpti. It records Vulkan games, including Direct3D games through DXVK or VKD3D-Proton. OpenGL games and games with detected anti-cheat are not recorded. For Lutris games, import a VerseHUD recording.
- Recordings from VerseHUD (`.gobench`) and old MangoHud CSV logs can be imported.

### Compression

- GameOpti detects the filesystem and picks the method: Zstandard on Btrfs, SquashFS for native Steam libraries on ext4 and XFS. SquashFS needs `squashfuse`, `fuse-overlayfs` and FUSE 3 on the system. Native packages also need `squashfs-tools`. The app lists what is missing and the command to install it.
- The Compression tab says why an exact measurement is unavailable.

### Graphics (beta)

- Texture remaster and upscaling for the whole of GTA IV Complete Edition, with texture categories, a time estimate and an option to skip distant textures.
- In Cyberpunk 2077 (needs WolvenKit), Quake and LibreQuake it installs a single sample texture for now, after a preview.
- GameOpti keeps backups and restores the original files, unless they were changed after the installation.

### Licence

- GameOpti is now licensed under GPL-3.0-only with additional terms. Versions up to 2.6.0 stay under MIT.

### Plans for 3.0

- Extend the texture remaster to many games on different engines. This is a goal, not a finished feature.
- Our own CPU optimization: sharing the processor between a game and background programs.

## Earlier releases

- [2.6.0 Beta](https://github.com/DevLukaszNowak/Game-Optimization-Linux/releases/tag/v2.6.0)
- [2.5.0 prerelease](https://github.com/DevLukaszNowak/Game-Optimization-Linux/releases/tag/v2.5.0): compression choices, redesigned game panels, Steam launch options, Aqueous updates and session comparisons.
- [2.4.0](https://github.com/DevLukaszNowak/Game-Optimization-Linux/releases/tag/v2.4.0): HelixSR, compositor setup, GPU-memory
  readiness, searchable Help and one desktop edition.
- [2.3.0 Beta](https://github.com/DevLukaszNowak/Game-Optimization-Linux/releases/tag/v2.3.0-beta)
- [Earlier releases](https://github.com/DevLukaszNowak/Game-Optimization-Linux/releases)
