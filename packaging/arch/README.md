# Native Arch Linux package

The x86_64 package installs the desktop app and the native
`game-optimization-run` launcher. It uses the same XDG paths as other native
builds. See the [installation guide](../../docs/install-2.4.0.md).

For a local 2.5.1 candidate, create the archive from the reviewed source
revision using the command below and place it next to PKGBUILD. The recorded
checksum pins the resulting archive. On Arch run `makepkg --verifysource`,
then `makepkg -s`. Install the binary package with `pacman -U`.

```sh
git archive --format=tar --mtime=2026-12-12T00:00:00Z \
  --prefix=gameopti-2.5.1/ 'HEAD^{tree}' LICENSE README.md pyproject.toml data src \
  | gzip -n > gameopti-2.5.1.tar.gz
```

The `prepare-release.py` helper and its separate template verify historical
2.3.0 beta source archives. They do not publish artifacts.
