# Game Optimization Linux 2.6.0 Beta

This prerelease contains the HelixSR, Aqueous and desktop GUI changes validated from the Arch-tested v6 candidate. It targets x86_64 Linux and keeps the existing application ID and package name so it can update an installed 2.5.x build.

## Changes

- HelixSR installation applies the safe shader path on the first attempt, reports a single readable failure, and exposes the Scaler build and apply path from the game card.
- Aqueous can be installed beside another version and selected for the next game launch. The panel reports the active version, selected version and retry details for package download failures.
- Fullscreen and cursor capture handling is available through the compositor profile.
- Hidden desktop polling uses less CPU and keeps runner state updates consistent across Flatpak PID namespaces.

## Packages

| File | Use |
| --- | --- |
| `GameOpti-2.6.0-x86_64.flatpak` | Flatpak desktop application with app ID `io.github.DevVoidPL.GameOptimizationLinux` |
| `Game-Optimization-Linux-2.6.0-x86_64.AppImage` | Portable desktop application |
| `gameopti-2.6.0-1.fc45.x86_64.rpm` | Fedora 45 package |
| `gameopti-2.6.0-1-x86_64.pkg.tar.zst` | Arch Linux package |
| `gameopti-2.6.0.tar.gz` | Source archive |
| `SHA256SUMS` | Checksums for the release assets |

## Verification

The v6 Flatpak was installed on Arch with the HelixSR and Aqueous panels exercised. Native packaging uses the existing desktop entry, command names and application ID. Fullscreen on the tested RX 6600 XT required selecting the display resolution again after switching modes.
