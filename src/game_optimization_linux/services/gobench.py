"""Read the GOBENCH1 blocks. CLI frame exports omit the sensor stream."""
from bisect import bisect_left
import json
import math
from pathlib import Path
import re
import struct
import zlib

# one hour, the longest recording, at 1000 FPS
MAX_FRAMES = 3_600_000
INVALID = "The VerseHUD recording is damaged or incomplete."
SENSORS = {
    "cpu.load": "cpu", "gpu.load": "gpu", "ram.used_bytes": "ram",
    "ram.total_bytes": "ramTotalMb", "swap.used_bytes": "swapUsedMb",
    "gpu.vram_total_bytes": "vramTotalMb",
    "gpu.vram_used_bytes": "vram", "cpu.mhz": "cpu_clock", "gpu.mhz": "gpu_clock",
    "cpu.temperature_c": "cpu_temp", "gpu.temperature_c": "gpu_temp",
    "cpu.power_w": "cpu_power", "gpu.power_w": "gpu_power",
    "gpu.hotspot_c": "gpuHotspotC", "gpu.memory_temperature_c": "vramTemperatureC",
    "gpu.fan_rpm": "gpuFanRpm", "gpu.fan_percent": "gpuFanPercent", "gpu.memory_mhz": "memoryClockMhz",
    "process.cpu_load": "gameCpuPercent", "process.rss_bytes": "gameRamMb", "process.vram_bytes": "gameVramMb",
}
GPU_LIMIT = {"OK": 0.0, "Temperature": 1.0, "Power": 2.0, "Current": 3.0, "Other": 4.0}
CORE = re.compile(r"cpu\.\d+\.load")


def read(path: Path) -> list[dict[str, float]]:
    try:
        with path.open("rb") as stream:
            return _decode(stream)
    except (ValueError, KeyError, TypeError, AttributeError, OverflowError, RecursionError, struct.error) as error:
        raise ValueError(INVALID) from error


def read_capture(path: Path) -> dict[str, str]:
    """Comparable facts from the metadata block; unknown values are left out."""
    try:
        with path.open("rb") as stream:
            if stream.read(8) != b"GOBENCH1":
                return {}
            kind, size, crc = struct.unpack("<III", stream.read(12))
            data = stream.read(size) if kind == 1 and size <= 16 << 20 else b""
        meta = json.loads(data) if data and zlib.crc32(data) == crc else {}
    except (OSError, ValueError, struct.error, RecursionError):
        return {}

    def section(name):
        value = meta.get(name) if isinstance(meta, dict) else None
        return value if isinstance(value, dict) else {}

    app, game, graphics, system = (section(name) for name in ("app", "game", "graphics", "system"))
    size = graphics.get("resolution")
    values = {
        "executable": app.get("executable"), "gameKey": game.get("key"),
        "resolution": "x".join(str(v) for v in size) if isinstance(size, list) and len(size) == 2 else None,
        "upscaler": graphics.get("upscaler"), "preset": graphics.get("preset"),
        "frameGeneration": graphics.get("frame_generation"),
        "gpu": system.get("gpu"), "driver": system.get("driver_version"),
    }
    return {key: str(value) for key, value in values.items() if value not in (None, "")}


def _decode(stream):
    if stream.read(8) != b"GOBENCH1":
        raise ValueError
    frames = 0
    previous = None
    rows, sensors = [], []
    metadata = False
    while True:
        kind, size, crc = struct.unpack("<III", stream.read(12))
        if size > 16 << 20 or (not metadata and kind != 1):
            raise ValueError
        data = stream.read(size)
        if len(data) != size or zlib.crc32(data) != crc:
            raise ValueError
        if kind == 1:
            if metadata or not isinstance(json.loads(data), dict):
                raise ValueError
            metadata = True
        elif kind == 2:
            count, = struct.unpack_from("<I", data)
            frames += count
            if len(data) != 8 + count * 16 or frames > MAX_FRAMES:
                raise ValueError
            for i in range(count):
                now, = struct.unpack_from("<Q", data, 8 + i * 8)
                flags, = struct.unpack_from("<I", data, 8 + count * 12 + i * 4)
                if previous is not None and now > previous and not flags & 1:
                    ms = (now - previous) / 1e6
                    rows.append({"time": now / 1e9, "frametime": ms, "fps": 1000 / ms})
                previous = now
        elif kind == 3:
            samples = json.loads(data)
            if not isinstance(samples, list):
                raise ValueError
            sensors.extend(samples)
        elif kind == 5:
            if not rows or json.loads(data)["frames"] != frames or stream.read(1):
                raise ValueError
            break
    # Attach each reading once so higher FPS does not give a sensor more weight.
    for sample in sensors:
        t = sample["t_ns"] / 1e9
        index = bisect_left(rows, t, key=lambda row: row["time"])
        row = rows[min(index, len(rows) - 1)]
        for name, value in sample["values"].items():
            if name in SENSORS and type(value) in (float, int) and math.isfinite(value):
                row[SENSORS[name]] = value / 1048576 if name.endswith("_bytes") else value
        limit = sample["values"].get("gpu.limit")
        if isinstance(limit, str) and limit in GPU_LIMIT:
            row["gpuLimit"] = GPU_LIMIT[limit]
        # every recording has the load of each core, also those made before 1.1.0
        cores = [value for name, value in sample["values"].items()
                 if CORE.fullmatch(name) and type(value) in (float, int) and math.isfinite(value)]
        if cores:
            row["busiestCorePercent"] = max(cores)
    return rows
