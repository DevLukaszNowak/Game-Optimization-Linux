from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timezone

from .remaster_text import translate

MODES = ("Remaster Tekstur", "Remaster AI Light", "Remaster AI Max")
SUPPORTED = {".png", ".tga", ".jpg", ".jpeg"}


class RemasterError(RuntimeError):
    def __init__(self, message, detail=""):
        super().__init__(translate(message))
        self.detail = detail


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def discover(source: Path) -> list[Path]:
    paths = [source] if source.is_file() else sorted(path for path in source.rglob("*") if path.is_file())
    return [path for path in paths if path.suffix.casefold() in SUPPORTED]


def _run(command: list[str], cancel_event=None, progress=None) -> None:
    process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    try:
        for line in process.stdout or ():
            if progress:
                progress(line.strip())
            if cancel_event and cancel_event.is_set():
                process.terminate()
                raise RemasterError("cancelled")
        status = process.wait()
    finally:
        if process.poll() is None:
            process.kill()
    if status:
        raise RemasterError(f"command failed ({status}): {' '.join(command)}")


def _image_resize(source: Path, destination: Path, scale: int, max_size: int, *, sharpen=False) -> None:
    try:
        from PIL import Image
    except ImportError as error:
        raise RemasterError("Pillow is missing from this Flatpak") from error
    from .texture_upscale import upscale

    with Image.open(source) as image:
        width = max(1, round(image.width * scale))
        height = max(1, round(image.height * scale))
        if max(width, height) > max_size:
            factor = max_size / max(width, height)
            width = max(1, round(width * factor))
            height = max(1, round(height * factor))
        converted = image.convert("RGBA")
        size = width, height
        resized = upscale(converted, size) if sharpen else converted.resize(size, Image.Resampling.LANCZOS)
        destination.parent.mkdir(parents=True, exist_ok=True)
        resized.save(destination)


def image_command(source: Path, destination: Path, mode: str, scale: int, max_size: int, ai_command: str | None,
                  *, legacy_lanczos=False) -> list[str]:
    destination.parent.mkdir(parents=True, exist_ok=True)
    if mode == "Remaster Tekstur":
        _image_resize(source, destination, scale, max_size, sharpen=not legacy_lanczos)
        return ["pillow", "Lanczos" if legacy_lanczos else "Seamless back-projection", str(source), str(destination)]
    if ai_command:
        return shlex.split(ai_command.format(input=str(source), output=str(destination), scale=scale, max_size=max_size))
    command = shutil.which("realesrgan-ncnn-vulkan")
    if not command:
        raise RemasterError("AI model tool is missing. Install realesrgan-ncnn-vulkan or configure an AI command.")
    return [command, "-i", str(source), "-o", str(destination), "-s", str(scale)]


def prepare(source: Path, workdir: Path, mode: str, scale: int = 2, max_size: int = 4096, limit: int | None = None,
            ai_command: str | None = None, cancel_event=None, progress=None, *, legacy_lanczos=False) -> dict:
    if mode not in MODES:
        raise RemasterError(f"unknown mode: {mode}")
    if not 1 <= max_size <= 4096:
        raise RemasterError("max_size must be between 1 and 4096")
    if not source.exists():
        raise RemasterError(f"source does not exist: {source}")
    images = discover(source)
    if limit is not None:
        images = images[:limit]
    if not images:
        raise RemasterError("no supported PNG, TGA, JPG or JPEG textures found")
    workdir.mkdir(parents=True, exist_ok=True)
    output_root = workdir / "output"
    records = []
    for image in images:
        if cancel_event and cancel_event.is_set():
            raise RemasterError("cancelled")
        relative = image.name if source.is_file() else image.relative_to(source).as_posix()
        destination = output_root / relative
        command = image_command(image, destination, mode, scale, max_size, ai_command, legacy_lanczos=legacy_lanczos)
        if progress:
            progress(f"processing {relative}")
        if mode != "Remaster Tekstur":
            _run(command, cancel_event, progress)
        if not destination.is_file():
            raise RemasterError(f"processor did not create output: {destination}")
        if mode.startswith("Remaster AI"):
            with tempfile.NamedTemporaryFile(dir=destination.parent, suffix=destination.suffix, delete=False) as temporary:
                resized = Path(temporary.name)
            try:
                _image_resize(destination, resized, 1, max_size)
                resized.replace(destination)
            finally:
                resized.unlink(missing_ok=True)
        records.append({"source": str(image.resolve()), "relative": relative, "output": str(destination), "source_sha256": sha256(image), "output_sha256": sha256(destination), "command": command, "status": "ready"})
    manifest = {"format": 1, "created_at": datetime.now(timezone.utc).isoformat(), "mode": mode, "source_root": str(source.resolve()), "workdir": str(workdir.resolve()), "output_root": str(output_root.resolve()), "records": records, "applied": False}
    (workdir / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return manifest


def load_manifest(workdir: Path) -> dict:
    path = workdir / "manifest.json"
    if not path.is_file():
        raise RemasterError(f"manifest not found: {path}")
    return json.loads(path.read_text(encoding="utf-8"))


def apply(workdir: Path, target: Path) -> dict:
    manifest = load_manifest(workdir)
    if manifest.get("applied"):
        raise RemasterError("manifest is already applied")
    backup_root = workdir / "backup"
    target.mkdir(parents=True, exist_ok=True)
    for record in manifest["records"]:
        source = Path(record["output"])
        destination = target / record["relative"]
        if not source.is_file():
            raise RemasterError(f"generated output is missing: {source}")
        destination.parent.mkdir(parents=True, exist_ok=True)
        backup = backup_root / record["relative"]
        if destination.exists():
            backup.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(destination, backup)
            record["backup"] = str(backup)
        else:
            record["backup"] = None
        shutil.copy2(source, destination)
        record["target"] = str(destination)
    manifest["target_root"] = str(target.resolve())
    manifest["applied"] = True
    (workdir / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return manifest


def rollback(workdir: Path) -> dict:
    manifest = load_manifest(workdir)
    if not manifest.get("applied"):
        raise RemasterError("manifest is not applied")
    for record in manifest["records"]:
        target = Path(record["target"])
        backup = record.get("backup")
        if backup:
            shutil.copy2(backup, target)
        elif target.exists():
            target.unlink()
    manifest["applied"] = False
    (workdir / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return manifest


def parser() -> argparse.ArgumentParser:
    result = argparse.ArgumentParser(description="Stage and rollback Cyberpunk 2077 texture remasters")
    subparsers = result.add_subparsers(dest="action", required=True)
    item = subparsers.add_parser("prepare")
    item.add_argument("source", type=Path)
    item.add_argument("--workdir", type=Path, required=True)
    item.add_argument("--mode", choices=MODES, default=MODES[0])
    item.add_argument("--scale", type=int, choices=(2, 4), default=2)
    item.add_argument("--max-size", type=int, default=4096)
    item.add_argument("--limit", type=int)
    item.add_argument("--ai-command")
    item = subparsers.add_parser("apply")
    item.add_argument("workdir", type=Path)
    item.add_argument("--target", type=Path, required=True)
    item = subparsers.add_parser("rollback")
    item.add_argument("workdir", type=Path)
    return result


def main(argv: list[str] | None = None) -> int:
    arguments = parser().parse_args(argv)
    try:
        if arguments.action == "prepare":
            prepare(arguments.source, arguments.workdir, arguments.mode, arguments.scale, arguments.max_size, arguments.limit, arguments.ai_command)
        elif arguments.action == "apply":
            apply(arguments.workdir, arguments.target)
        else:
            rollback(arguments.workdir)
        return 0
    except RemasterError as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
