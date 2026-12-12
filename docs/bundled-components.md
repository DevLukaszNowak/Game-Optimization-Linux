# Source and licenses for bundled components

The build recipes pin the dependencies used for the Flatpak and AppImage.
License files are installed with the components or in the package's
`share/licenses/gameopti` directory. The Arch package uses distribution
dependencies.

| Component | Source |
| --- | --- |
| GameOpti (MIT) | [Release source](https://github.com/DevLukaszNowak/Game-Optimization-Linux/tree/v2.4.0) and [license](../LICENSE) |
| Qt 6.11.1 | [Qt 6.11.1 source](https://download.qt.io/official_releases/qt/6.11/6.11.1/single/) |
| PySide6 and Shiboken 6.11.1 | [Qt for Python source at v6.11.1](https://code.qt.io/cgit/pyside/pyside-setup.git/tag/?h=v6.11.1) |
| 7-Zip 26.02 | [7-Zip source](https://www.7-zip.org/a/7z2602-src.tar.xz) and [license](https://www.7-zip.org/license.txt) |
| Btrfs tools 6.17.1 (Flatpak) | [Pinned btrfs-progs source](https://kernel.googlesource.com/pub/scm/linux/kernel/git/kdave/btrfs-progs/+/06981428c08f78f019a2f4956407fd84b495e21e) |
| mksquashfs 4.7.5 (Flatpak, GPL-2.0-or-later) | [SquashFS tools source](https://github.com/plougher/squashfs-tools/releases/tag/4.7.5) |
| MIT Kerberos 1.22.2 (Flatpak) | [Kerberos source](https://web.mit.edu/kerberos/dist/krb5/1.22/krb5-1.22.2.tar.gz) |
| Python 3.13.18 (AppImage) | [CPython source](https://github.com/python/cpython/tree/v3.13.18) and [standalone build](https://github.com/astral-sh/python-build-standalone/releases/tag/20261110) |
| Type 2 runtime (AppImage) | [AppImage runtime source](https://github.com/AppImage/type2-runtime) |

The [Flatpak manifest](../flatpak/io.github.DevVoidPL.GameOptimizationLinux.yml)
lists the Python wheels and their digests. The [AppImage builder](../packaging/appimage/build.py)
uses those wheels with libraries from Ubuntu 22.04. The AppImage contains
the Ubuntu copyright notices for baseline libraries. Their corresponding
sources are in the [Ubuntu source archive](https://archive.ubuntu.com/ubuntu/pool/).

Game-specific graphics components such as HelixSR models, OptiScaler and
Lossless Scaling files come from separate downloads or existing user
installations and are outside the GameOpti packages.
