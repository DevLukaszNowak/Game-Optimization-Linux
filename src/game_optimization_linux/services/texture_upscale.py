"""Enlarge game textures on the CPU: no seams on repeating ones, no halo, clean edges of leaves and fences."""
from __future__ import annotations

from itertools import accumulate

from PIL import Image, ImageChops, ImageFilter, ImageStat

PADDING = 4
STEPS = 3  # corrections against the source picture
MARGIN = 2  # how far brightness may leave the range of the neighbouring source pixels
HIDDEN = 32  # below this alpha the colour from premultiplied data is too coarse


def _difference(image, box, other):
    a, b = (image.crop(part).convert("RGB") for part in (box, other))
    return ImageChops.difference(a, b).convert("L")


def _repeats(image, horizontal):
    """Opposite borders of a repeating texture differ no more than ordinary neighbours do."""
    w, h = image.size
    length = w if horizontal else h
    if length < 4:
        return False
    if horizontal:
        edge = _difference(image, (0, 0, 1, h), (w - 1, 0, w, h))
        inner = _difference(image, (0, 0, w - 1, h), (1, 0, w, h)).resize((w - 1, 1), Image.Resampling.BOX)
    else:
        edge = _difference(image, (0, 0, w, 1), (0, h - 1, w, h))
        inner = _difference(image, (0, 0, w, h - 1), (0, 1, w, h)).resize((1, h - 1), Image.Resampling.BOX)
    ordinary = next(value for value, seen in enumerate(accumulate(inner.histogram())) if seen >= (length - 1) * 0.9)
    return ImageStat.Stat(edge).mean[0] <= ordinary * 1.5 + 1


def _extend(image, horizontal, repeats):
    """Add a border: the other side of a repeating texture, otherwise the last row or column."""
    w, h = image.size
    length = w if horizontal else h
    size = (w + 2 * PADDING, h) if horizontal else (w, h + 2 * PADDING)
    out = Image.new(image.mode, size)
    if repeats:
        start = PADDING - (PADDING // length + 1) * length
        for offset in range(start, length + 2 * PADDING, length):
            out.paste(image, (offset, 0) if horizontal else (0, offset))
        return out
    out.paste(image, (PADDING, 0) if horizontal else (0, PADDING))
    if horizontal:
        for box, x in (((0, 0, 1, h), 0), ((w - 1, 0, w, h), w + PADDING)):
            out.paste(image.crop(box).resize((PADDING, h)), (x, 0))
    else:
        for box, y in (((0, 0, w, 1), 0), ((0, h - 1, w, h), h + PADDING)):
            out.paste(image.crop(box).resize((w, PADDING)), (0, y))
    return out


def _enlarge(image, size, repeats):
    padded = _extend(_extend(image, True, repeats[0]), False, repeats[1])
    x, y = (round(PADDING * new / old) for new, old in zip(size, image.size))
    big = padded.resize((size[0] + 2 * x, size[1] + 2 * y), Image.Resampling.LANCZOS)
    return big.crop((x, y, x + size[0], y + size[1]))


def _refine(source, size, repeats, low, high, mask=None):
    """Shrink the result, compare it with the source and add what was lost."""
    work = _enlarge(source, size, repeats)
    for _ in range(STEPS):
        small = work.resize(source.size, Image.Resampling.BOX)
        lost = ImageChops.subtract(source, small, offset=128).resize(size, Image.Resampling.BILINEAR)
        work = ImageChops.add(work, lost, offset=-128)
        brightness = work.convert("L")
        limited = ImageChops.darker(ImageChops.lighter(brightness, low), high)
        change = ImageChops.subtract(limited, brightness, offset=128)
        if mask is not None:
            change = Image.composite(change, Image.new("L", size, 128), mask)
        work = ImageChops.add(work, Image.merge("RGB", (change,) * 3), offset=-128)
    return work


def _cutout(alpha):
    """Leaves and fences are either visible or not. Games also keep gloss in alpha, which says nothing about colour."""
    counts = alpha.histogram()
    whole = sum(counts)
    return sum(counts[:9]) > whole * 0.02 and sum(counts[247:]) > whole * 0.05 and sum(counts[9:247]) < whole * 0.3


def upscale(image, size):
    image = image.convert("RGBA")
    if max(new / old for new, old in zip(size, image.size)) <= 1:
        return image.resize(size, Image.Resampling.LANCZOS)
    colour, alpha = image.convert("RGB"), image.getchannel("A")
    repeats = tuple(_repeats(colour, side) and _repeats(alpha, side) for side in (True, False))
    brightness = colour.convert("L")
    low, high = (brightness.filter(each).resize(size, Image.Resampling.BILINEAR)
                 for each in (ImageFilter.MinFilter(3), ImageFilter.MaxFilter(3)))
    low, high = low.point(lambda v: max(0, v - MARGIN)), high.point(lambda v: min(255, v + MARGIN))
    big_alpha = _enlarge(alpha, size, repeats) if alpha.getextrema()[0] < 255 else Image.new("L", size, 255)
    result = _refine(colour, size, repeats, low, high)
    if _cutout(alpha):
        # colours weighted by visibility, so the background does not leak into the edge
        weighted = _enlarge(image.convert("RGBa"), size, repeats).convert("RGBA").convert("RGB")
        edge = big_alpha.point(lambda v: 255 if HIDDEN <= v < 250 else 0).filter(ImageFilter.MaxFilter(3))
        visible = big_alpha.point(lambda v: 255 if v >= HIDDEN else 0)
        result.paste(weighted, mask=ImageChops.darker(edge, visible))
    result.putalpha(big_alpha)
    return result


__all__ = ["upscale"]
