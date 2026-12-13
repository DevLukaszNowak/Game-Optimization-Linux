# GameOpti 2.5.0 — Storage, launch profiles and the game details redesign

**Prerelease for x86_64 Linux.** If you want the stable build, stay on [2.4.0](https://github.com/DevLukaszNowak/Game-Optimization-Linux/releases/tag/v2.4.0). This preview includes an AppImage, a Fedora 45 RPM, a native Arch package, a source archive and SHA-256 checksums. **There is no Flatpak attached to this release.**

> **Aqueous safety notice:** On Fedora with a Radeon RX 6600 XT, Cyberpunk 2077 displayed an image and the desktop stopped responding shortly afterwards. Aqueous 1.4.1 includes upstream VSync input and frame pacing fixes, but we have not established the cause of that incident or verified a fix on that GPU. Aqueous remains optional. Existing profiles keep their compositor choice. If you have an affected profile, select **None** before launching and avoid reproducing the freeze on your primary machine.

## What's different from 2.4.0?

The biggest changes are in the screens you use before and after a game. You can choose how to compress a library, check which GPU a recording monitored, compare two sessions and see whether the upscaler a game actually loaded matches your profile. Steam integration now separates the runner entry from your other launch options.

## Compression: choose the storage layout

- **Automatic** explains the method GameOpti selected for the library. If a method is unavailable, the panel explains why instead of leaving you with an unexplained disabled control.
- **Native Btrfs** uses filesystem compression. This is the path for libraries that should remain ordinary files on Btrfs.
- **SquashFS with a writable layer** puts the compressed base in a read-only image and keeps writes separate. This gives supported ext4 libraries a compression option without converting the filesystem. Verified layouts cover ext4 and Btrfs with native Steam; do not assume the same support for XFS or sandboxed Steam.
- **Settings → Compression tools** shows which tools are present on the host and which packages are missing. Check this first if you cannot select a method.
- The compression screen uses shorter labels and simpler measurements. Progress polling reuses library artwork. Routine helper output moves to debug logging while warnings and failures remain visible. This targets the journal noise reported in #14.

Keep a backup before changing a library layout. Archive creation, remounting and recovery were exercised on synthetic libraries. Recovery across an actual Steam game update still needs validation. A successful compression job does not guarantee a particular saving, especially for already packed game data.

## A redesigned game details workflow

- The Steam connection panel puts account selection and the proposed launch change together. You can review the change for the account that owns the game.
- The compression panel brings the automatic decision, manual method choice and availability checks into the same workflow. Settings provides the separate host-tool inventory.
- The OptiScaler summary separates the profile you saved from the runtime evidence found in the latest log. The performance view lets you select a recording and inspect individual samples instead of relying on an average alone.
- Custom launch fields include examples for variables, multi-word arguments and wrapper programs. The Aqueous panel shows the active and available versions side by side. These changes build on the desktop tabs introduced in 2.4.0.

## Steam, wrappers and existing mods

GameOpti can replace its managed runner entry while preserving other launch options. The confirmation and restore flow keeps a backup of the game's previous options. This addresses the overwrite scenario in #11. Check the preview before applying a change, particularly if you use a custom wrapper.

- To pass a DLL override in the structured editor, enter `WINEDLLOVERRIDES` as the name and `winmm,version=n,b` as the value. Do not add quotes or `%command%` to these fields.
- Enter one argument per field. For example, `--label` and `two words` are two arguments. The second stays together when the runner starts the client.
- Enter the wrapper executable separately from its arguments. GameOpti appends the game command. Keep compositor, GameMode, MangoHud and frame-generation settings in their own sections.
- The AppImage launcher separates its bundled runtime libraries from the game environment. The runner restores game-specific library settings across the compositor boundary.

## Aqueous: update the component, not the game profile

**Replacing GameOpti alone does not upgrade an existing Aqueous installation.** Open the game's Aqueous panel. On a supported source-build system with the older compositor installed, the row shows `Active: 1.2.1 → Available: 1.4.1` and an **Update** button.

1. Click **Update**. The private build uses the existing build dependencies and does not run a system package upgrade. It can take several minutes.
2. GameOpti checks the pinned source revision and runs the staged compositor with `-version`. The previous 1.2.1 directory stays in place.
3. After installation, GameOpti checks the executable selected by the runner. **Up to date** appears only after the selected binary reports the expected version. A failed build leaves the previous installation available; the panel shows the error and build log.

The private 1.4.1 build takes priority over an older executable on `PATH`. Updating does not rewrite the game profile or Steam Launch Options. The optional launch report records the selected binary, its checksum, output configuration and renderer environment. Review reports for private paths before sharing them.

## Language cleanup and game file verification

**Always keep these languages** lets you protect several languages from cleanup, not just the current selection (#10). The analysis explains when that list protects a file. This is useful if you switch between languages or keep a second voice pack. After Steam verifies or restores files, review a fresh analysis before removing anything again.

## OptiScaler, FSR and frame generation

- Compare the saved upscaler and frame-generation settings with the latest game log, including its date and reported fallback. An old log describes an earlier launch, not necessarily the current profile.
- When Steam has replaced the installed OptiScaler files, you can clear a stale installation record. The action is restricted to missing installations (#13).
- The FSR detection path recognises AMD Strix Halo / `gfx1151`, including the Radeon 8060S report in #12. Hardware identification does not prove that a particular game loaded an FSR model; check the runtime log.
- **MAKO 5.5** can use its own frame-generation model without `Lossless.dll`. The MAKO FG model by Eugenio Segala is licensed for non-commercial use under CC BY-NC 4.0. Other modes can still require Lossless Scaling.
- The panel offers model and performance choices, shows installed and available component versions, and supports returning to 4.6 without discarding per-game profiles. A lighter model can trade image quality for less GPU work.

## Performance analysis: compare the runs you care about

Choose any two saved sessions for the same game. For a useful comparison, record the same scene with the same resolution and change one setting. Select a logged sample to see its time in milliseconds and its position in the session. This makes it easier to locate a hitch that a session average hides.

Compatible MangoHud installations can monitor a GPU by PCI address. This controls **which device is measured**, not which GPU renders the game. On hybrid systems, check the device before comparing recordings.

## Downloads and upgrade checks

| File | Intended use |
| --- | --- |
| `Game-Optimization-Linux-2.5.0-x86_64.AppImage` | Portable build. Make it executable, keep it at a stable path and check any saved Steam command that points to a different filename. |
| `gameopti-2.5.0-6.fc45.x86_64.rpm` | Native Fedora 45 package. Install the local file through DNF. |
| `gameopti-2.5.0-3-x86_64.pkg.tar.zst` | Native Arch package. Install the local file with `pacman -U`. |
| `gameopti-2.5.0.tar.gz` | Source archive used by the native packaging recipes. |
| `SHA256SUMS` | Checksums for these four files. |

To check a single download, put it next to `SHA256SUMS` and run `sha256sum --ignore-missing -c SHA256SUMS`. Confirm that the filename you downloaded is listed as `OK`.

## What we verified and what remains open

- AppImage startup through FUSE, installation and GUI startup of the Fedora and Arch packages, and comparison of the packaged application files against the release sources.
- A real click on **Update** in the Aqueous panel under Fedora 45 in a VM. A forced source failure kept 1.2.1 available. A subsequent build from the pinned local mirror installed 1.4.1. A separate process confirmed the runner selection. Checksums of the test profile, Steam configuration and previous binary were unchanged.
- Earlier integration checks replayed saved Steam Launch Options with a test client. A software Vulkan run recorded 4,359 presentation confirmations and buffer releases in 100 seconds. Freedoom on Chocolate Doom responded to input and exited back to a responsive virtual desktop. These were not Cyberpunk, Proton or physical Radeon tests.
- Still open: the reported desktop freeze, hardware validation of generated frames, recovery through a real Steam update and additional filesystem layouts. Issue references above describe the changes being tested; they do not imply that every report has been closed.

For a useful report, include the package filename, distribution, desktop session, GPU and driver, and the first step that failed. For launch problems, distinguish a failure before the first frame from one during play or on exit. If a desktop freeze has already occurred, preserve the available logs rather than triggering it again.