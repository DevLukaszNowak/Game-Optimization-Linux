"""Read encrypted GTA IV archive indexes with the key from the player's own GTAIV.exe.

GameOpti ships no key, only its SHA-1 sum, which tells the right 32 bytes from the rest.
"""
from __future__ import annotations

from hashlib import sha1
from pathlib import Path
import mmap

from Cryptodome.Cipher import AES

KEY_SHA1 = bytes.fromhex("dea375ef1e6ef2223a1221c2c575c47bf17efa5e")
REPETITIONS = 16

_executable: Path | None = None
_known: tuple[tuple, bytes | None] | None = None


def use_executable(path: Path) -> None:
    """Remember the game program. It is searched only when an encrypted index appears."""
    global _executable
    _executable = path


def find_key(path: Path) -> bytes | None:
    try:
        with path.open("rb") as source, mmap.mmap(source.fileno(), 0, access=mmap.ACCESS_READ) as data:
            # the compiler aligns the key table to 4 bytes
            for offset in range(0, len(data) - 31, 4):
                key = data[offset:offset + 32]
                if sha1(key).digest() == KEY_SHA1:
                    return key
    except (OSError, ValueError):  # ValueError: empty file
        pass
    return None


def _key() -> bytes | None:
    global _known
    if _executable is None:
        return None
    try:
        stat = _executable.stat()
    except OSError:
        return None
    stamp = (_executable, stat.st_mtime_ns, stat.st_size)
    if _known is None or _known[0] != stamp:
        _known = (stamp, find_key(_executable))
    return _known[1]


def _apply(data: bytes, method: str) -> bytes:
    key = _key()
    if key is None:
        return data
    full = len(data) // 16 * 16
    step = getattr(AES.new(key, AES.MODE_ECB), method)
    head = data[:full]
    for _ in range(REPETITIONS):
        head = step(head)
    return head + data[full:]


def decrypt(data: bytes) -> bytes:
    """Decrypt whole 16-byte blocks. Without a key the data comes back unchanged and is then not a valid index."""
    return _apply(data, "decrypt")


def encrypt(data: bytes) -> bytes:
    return _apply(data, "encrypt")


__all__ = ["decrypt", "encrypt", "find_key", "use_executable"]
