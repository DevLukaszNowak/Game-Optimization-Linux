# Third-party components

GameOpti is licensed under GPL-3.0-only with [additional terms](LICENSES/GameOpti-additional-terms.md). Versions up to 2.6.0 were published [under MIT](LICENSES/MIT-up-to-2.6.0.txt).

## In the Flatpak

| Component | License | Source |
|---|---|---|
| VerseHUD recording engine 1.1.0 | GPL-3.0-only with [additional terms](LICENSES/VerseHUD-additional-terms.md) | https://github.com/DevLukaszNowak/VerseHUD |
| Lucide icons 1.96.0 (stroke colour and width changed) | ISC; icons derived from Feather are MIT, see [the license](src/game_optimization_linux/assets/ui-icons/LICENSE-lucide.txt) | https://github.com/lucide-icons/lucide |
| Qt 6.11.1, PySide6 and Shiboken 6.11.1 | LGPL-3.0-only | https://download.qt.io/official_releases/qt/6.11/6.11.1/single/ , https://code.qt.io/cgit/pyside/pyside-setup.git/tag/?h=v6.11.1 |
| Pillow 13.0.0 | MIT-CMU | https://github.com/python-pillow/Pillow |
| py7zr 1.1.3, multivolumefile 0.2.3, pybcj 1.0.8, pyppmd 1.3.1, inflate64 1.0.4 | LGPL-2.1-or-later | https://codeberg.org/miurahr/py7zr |
| pycryptodomex 3.23.0 | BSD-2-Clause and public domain | https://github.com/Legrandin/pycryptodome |
| PyYAML 6.0.3, brotli 1.2.0, texttable 1.7.0 | MIT | https://pypi.org |
| psutil 7.1.1 | BSD-3-Clause | https://github.com/giampaolo/psutil |
| backports.zstd 1.6.0 | PSF-2.0 | https://github.com/rogdham/backports.zstd |
| 7-Zip 26.02 | LGPL-2.1-or-later with the unRAR restriction | https://www.7-zip.org/a/7z2602-src.tar.xz |
| btrfs-progs 6.17.1 | GPL-2.0-only | https://kernel.googlesource.com/pub/scm/linux/kernel/git/kdave/btrfs-progs |
| mksquashfs 4.7.5 | GPL-2.0-or-later | https://github.com/plougher/squashfs-tools/releases/tag/4.7.5 |
| SPIRV-Tools 2025.1 | Apache-2.0 | https://github.com/KhronosGroup/SPIRV-Tools |
| MIT Kerberos 1.22.2 | MIT | https://web.mit.edu/kerberos/dist/krb5/1.22/krb5-1.22.2.tar.gz |

btrfs-progs, 7-Zip, mksquashfs and spirv-val are separate programs that GameOpti starts.

## Not included

OptiScaler, HelixSR, DLSS, Lossless Scaling, WolvenKit, realesrgan-ncnn-vulkan and similar tools are not part of GameOpti. They are downloaded only at your request or come from your own installation, under their own licenses. No game files or keys are included.
