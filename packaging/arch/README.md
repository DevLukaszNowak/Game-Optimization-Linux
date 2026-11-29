# Native Arch Linux package

The x86_64 package installs the desktop app and the native
`game-optimization-run` launcher. It uses the same XDG paths as other native
builds. See the [installation guide](../../docs/install-2.4.0.md).

To build from the release recipe on an updated Arch system, run
`makepkg --verifysource` and `makepkg -s` in this directory. The recipe uses a
checksum-pinned source archive from the matching GitHub release. Build and
package functions use Arch's Python dependencies.

Release maintainers generate the recipe's source archive from the tag's tree.
The archive includes the files that the native build reads. Build the package
from this archive and upload it alongside the binary.

```sh
git archive --format=tar --mtime=2026-11-29T00:00:00Z \
  --prefix=gameopti-2.4.0/ 'v2.4.0^{tree}' LICENSE README.md pyproject.toml data src \
  | gzip -n > gameopti-2.4.0.tar.gz
```
