# Flatpak builds

GameOpti is built from one manifest, `io.github.DevVoidPL.GameOptimizationLinux.yml`.
It uses the Qt/QML frontend and the Freedesktop 25.08 runtime. Couch Edition is
retired, so there is no separate edition manifest any more.

The App ID stays `io.github.DevVoidPL.GameOptimizationLinux`. The bundle uses
the `stable` branch. Beta and stable share user data within the same installation
scope. See the [installation guide](../docs/install-2.4.0.md) before switching.

## Build from a clean source export

Install Flatpak Builder and the matching Freedesktop SDK/runtime first. Keep
build directories and repositories outside the source checkout. From its root:

```sh
flatpak run org.flatpak.Builder --user --force-clean --disable-rofiles-fuse   --default-branch=stable --repo=../gameopti-repo ../gameopti-build   flatpak/io.github.DevVoidPL.GameOptimizationLinux.yml
```

Export the bundle from the repository:

```sh
flatpak build-bundle ../gameopti-repo   ../Game-Optimization-Linux-2.5.0-x86_64.flatpak io.github.DevVoidPL.GameOptimizationLinux stable
```

## Host components and permissions

The bundle includes a Python-free host runner shim for Steam and a private
7-Zip helper for validated archive handling. Required licenses are retained.
The host provides optional graphics and monitoring tools; they must also be
available to the launcher environment that starts the game.

Steam connection uses the permissions already granted to the application.
It does not add overrides when access to Steam configuration or its runner is
denied. Game libraries outside the declared paths may need an explicit grant.

Use an isolated account or disposable installation to verify a build. Check
startup and shutdown, runner arguments, resources and backup/restore operations
before distributing it. Build logs, test fixtures, debug extensions and local
verification reports are not release assets.
