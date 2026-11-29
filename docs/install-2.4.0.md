# Install GameOpti 2.4.0 on x86_64 Linux

Download one package and `SHA256SUMS` from the
[2.4.0 release](https://github.com/DevLukaszNowak/Game-Optimization-Linux/releases/tag/v2.4.0).
If you downloaded only one package, verify the files you have from the download
directory:

```sh
sha256sum --ignore-missing -c SHA256SUMS
```

## Flatpak

Flathub supplies the Freedesktop 25.08 runtime. The GameOpti bundle comes from
GitHub.

```sh
flatpak remote-add --user --if-not-exists flathub https://dl.flathub.org/repo/flathub.flatpakrepo
flatpak install --user --bundle ./GameOpti-2.4.0-x86_64.flatpak
flatpak run --user io.github.DevVoidPL.GameOptimizationLinux//stable
```

For a system-wide installation, use `--system` in place of `--user`.
If stable is already installed, add `--reinstall` to the install command.

To move from the beta Desktop or Couch bundle, install stable in the same
scope. Keep the same App ID so GameOpti uses your existing settings and profiles
under `~/.var/app/io.github.DevVoidPL.GameOptimizationLinux/`. Back up that
directory before switching. If the beta branch is still present, select stable
as the default and check your profiles before removing the beta branch:

```sh
flatpak make-current --user io.github.DevVoidPL.GameOptimizationLinux stable
flatpak uninstall --user io.github.DevVoidPL.GameOptimizationLinux//beta
```

Leave application data in place when removing the beta. Existing shortcuts
that explicitly name the beta branch need to be updated to stable.

## AppImage

```sh
chmod +x ./GameOpti-2.4.0-x86_64.AppImage
./GameOpti-2.4.0-x86_64.AppImage
```

The image targets glibc 2.35 or newer with compatible host graphics and C++
libraries. If Steam Launch Options reference an AppImage, keep it at the same
path during upgrades or update those Launch Options to point to the new image.

## Arch Linux

```sh
sudo pacman -U ./gameopti-2.4.0-1-x86_64.pkg.tar.zst
```

Use a fully updated Arch system. Pacman resolves dependencies from the
configured Arch repositories. Start GameOpti from the app menu or with
`game-optimization-linux`. The package also installs `game-optimization-run`.

Arch and AppImage use the existing native XDG directories. Flatpak uses its
own XDG paths. Keep a backup when switching package formats.
