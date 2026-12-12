#!/usr/bin/env python3
"""Prepare, never publish, an AUR recipe from an explicitly approved archive.

The caller supplies the reviewed SHA256 and full commit. This tool does not
approve source, create a tag/release, upload files or contact AUR/GitHub.
"""
import argparse
import hashlib
import json
from pathlib import Path
import re
import tarfile

REPOSITORY = "DevLukaszNowak/Game-Optimization-Linux"


def prepare(archive: Path, digest: str, commit: str, tag: str, output: Path) -> None:
    if not re.fullmatch(r"[0-9a-f]{64}", digest):
        raise ValueError("SHA256 must be a reviewed lowercase digest")
    if hashlib.sha256(archive.read_bytes()).hexdigest() != digest:
        raise ValueError("SHA256 does not match the approved archive")
    if not re.fullmatch(r"[0-9a-f]{40}", commit):
        raise ValueError("A full approved Git commit is required")
    if tag != "v2.3.0-beta":
        raise ValueError("This recipe prepares only v2.3.0-beta")
    root = "gameopti-2.3.0beta"
    with tarfile.open(archive) as handle:
        members = handle.getmembers()
        if not members or any(m.name != root and not m.name.startswith(root + "/")
                              for m in members):
            raise ValueError("Unexpected archive root")
        if any(".." in Path(m.name).parts or m.issym() or m.islnk() or m.isdev()
               for m in members):
            raise ValueError("Unsafe archive member")
        names = [m.name for m in members]
        if len(names) != len(set(names)):
            raise ValueError("Duplicate archive member")
        for required in ("pyproject.toml", "LICENSE", "RELEASE-SOURCE.json",
                         "src/game_optimization_linux/config.py",
                         "data/io.github.DevVoidPL.GameOptimizationLinux.desktop"):
            if root + "/" + required not in names or not handle.getmember(root + "/" + required).isfile():
                raise ValueError(f"Missing source file: {required}")
        provenance = json.load(handle.extractfile(root + "/RELEASE-SOURCE.json"))
        if provenance != {"commit": commit, "tag": tag, "repository": REPOSITORY}:
            raise ValueError("Archive provenance differs from approved commit/tag")
    recipe = Path(__file__).with_name("PKGBUILD-2.3.0-beta").read_text()
    recipe = re.sub(r"\A# Local beta candidate.*?(?=pkgname=)",
                    f"# Source reviewed at {commit}; publication requires separate approval.\n",
                    recipe, flags=re.S)
    recipe = recipe.replace('source=("gameopti-${pkgver}.tar.gz")',
        'source=("gameopti-${pkgver}.tar.gz::${url}/releases/download/' + tag + '/gameopti-${pkgver}.tar.gz")')
    recipe, substitutions = re.subn(r"# Updated by the local candidate preparation;.*?sha256sums=\('[0-9a-f]+'\)",
                                   f"sha256sums=('{digest}')", recipe, flags=re.S)
    if "releases/download/" not in recipe or substitutions != 1:
        raise ValueError("Recipe source substitution failed")
    output.mkdir(parents=True, exist_ok=False)
    (output / "PKGBUILD").write_text(recipe)
    (output / "APPROVAL.json").write_text(json.dumps({**provenance, "sha256": digest}, indent=2) + "\n")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, required=True)
    parser.add_argument("--sha256", required=True)
    parser.add_argument("--commit", required=True)
    parser.add_argument("--tag", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        prepare(args.archive, args.sha256, args.commit, args.tag, args.output)
    except (ValueError, OSError, KeyError, tarfile.TarError) as error:
        parser.exit(1, f"Refusing release preparation: {error}\n")


if __name__ == "__main__":
    main()