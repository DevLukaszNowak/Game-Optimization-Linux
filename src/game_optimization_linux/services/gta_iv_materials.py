from __future__ import annotations

import re
import struct

from . import gta_iv_remaster as gta

TEXTURE_SAMPLER = 0x2B5170FD
NORMAL_SAMPLER = 0x46B7C64F
SPECULAR_SAMPLER = 0x608799C6
BASE_SHADERS = {b"gta_default", b"gta_spec", b"gta_normal", b"gta_normal_spec"}
AUXILIARY = re.compile(rb"(?:^|_)(?:n|ns|nrml|msk|spc|dudv|disp|h|b|m|s|a)\d*$|\dn$|"
                       rb"bulb|lightmap|illum|emiss|radar_|hud_|^test_|^dummy_")
SCENERY = re.compile(rb"road|asphalt|pav(e|ing)|tarmac|sidewalk|kerb|curb|street|concrete|brick|"
                      rb"wall|facad|window|building|roof|shop|door|sign(?!al)|billboard|poster|store|"
                      rb"garage|laundromat|discount|awning|awnparks|plaster|graffiti|cobble")
NON_SCENERY = re.compile(rb"^(?:radar_|hud_|[fm]_[ymoa]_)")


def scenery(name):
    return not NON_SCENERY.match(name) and bool(SCENERY.search(name))


def bindings(dictionary):
    """Map texture pointers to their sampler uses within this WDR only."""
    system = dictionary.system

    def pointer(offset, length):
        pos = gta._read_u32(system, offset) - gta.SYSTEM_BASE
        if not 0 <= pos <= len(system) - length:
            raise ValueError
        return pos

    def string(offset):
        pos = pointer(offset, 1)
        end = system.find(b"\0", pos, pos + 128)
        if end <= pos:
            raise ValueError
        return bytes(system[pos:end]).lower()

    uses = {}
    try:
        group = pointer(8, 16)
        count = struct.unpack_from("<H", system, group + 12)[0]
        if not 0 < count <= 4096:
            return {}
        shaders = pointer(group + 8, count * 4)
        for i in range(count):
            shader = pointer(shaders + i * 4, 0x48)
            n = gta._read_u32(system, shader + 0x1C)
            if n > 128:
                return {}
            if not n:
                continue
            params = pointer(shader + 0x14, n * 4)
            types = pointer(shader + 0x24, n)
            hashes = pointer(shader + 0x34, n * 4)
            shader_name = string(shader + 0x44)
            for j in range(n):
                if system[types + j] or not gta._read_u32(system, params + j * 4):
                    continue
                addr = pointer(params + j * 4, 24)
                sampler = gta._read_u32(system, hashes + j * 4)
                if sampler == TEXTURE_SAMPLER and shader_name not in BASE_SHADERS:
                    sampler = 0
                uses.setdefault(addr, set()).add(sampler)
    except (ValueError, struct.error):
        # A partial traversal could miss a second, incompatible use.
        return {}
    return uses


def external_bindings(dictionary):
    """Only references outside the model's own dictionary can refer to a WTD."""
    system = dictionary.system
    roles = bindings(dictionary)
    if not roles:
        return {}
    group = gta._read_u32(system, 8) - gta.SYSTEM_BASE
    if gta._read_u32(system, group + 4):
        try:
            for _, addr in dictionary.entries():
                roles.pop(addr, None)
        except gta.RemasterError:
            return {}
    by_name = {}
    for addr, uses in roles.items():
        start = gta._read_u32(system, addr + 20) - gta.SYSTEM_BASE
        end = system.find(b"\0", start, start + 512)
        if not 0 <= start < end:
            return {}
        name = bytes(system[start:end]).lower().removeprefix(b"pack:/").removesuffix(b".dds")
        by_name.setdefault(name, set()).update(uses)
    return by_name


def classify(name, reason, samplers):
    if NORMAL_SAMPLER in samplers:
        return "mapy normalnych i wypukłości"
    if SPECULAR_SAMPLER in samplers:
        return "maski i mapy pomocnicze"
    if len(samplers) > 1:
        return "różne zastosowania w materiałach"
    if (reason == "nierozpoznane przeznaczenie" and samplers == {TEXTURE_SAMPLER}
            and not AUXILIARY.search(name) and not NON_SCENERY.match(name)):
        return ""
    return reason
