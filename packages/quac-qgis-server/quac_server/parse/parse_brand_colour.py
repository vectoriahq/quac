"""Mirrors `packages/quac/src/parse/parseBrandColour.ts`.

The project colour labelled Brand, as QGIS saved it, and the same colour as
the catalogue's `#rrggbb`, read as QGIS reads a project colour
(`QgsColorUtils::colorFromString`, `src/core/qgscolorutils.cpp`,
`qgis/QGIS@master`, read 2026-11-30).
"""

from __future__ import annotations

import re
from typing import Optional
from xml.etree.ElementTree import Element  # nosec B405

from .project_properties import property_list, read_property_block

BRAND_COLOUR_LABEL = 'Brand'

_MODEL = re.compile(r'^[a-z]+\Z')
_NUMBER = re.compile(r'^[\d.-]+\Z')
_OPTIONAL_NUMBER = re.compile(r'^[\d.-]*\Z')
_WHOLE_NUMBER = re.compile(r'^\s*[+-]?\d+\s*\Z')
_HEX_DIGITS = re.compile(r'^[0-9a-fA-F]+\Z')


def parse_brand_colour(qgis_root: Element) -> Optional[str]:
    """The first project colour labelled Brand, ignoring case and surrounding spaces, as QGIS saved it; None where there is none."""
    palette = read_property_block(qgis_root, 'Palette')
    if palette is None:
        return None
    colours = property_list(palette, 'Colors')
    labels = property_list(palette, 'Labels')
    for index, label in enumerate(labels):
        if label.strip().lower() == BRAND_COLOUR_LABEL.lower():
            colour = colours[index].strip() if index < len(colours) else ''
            return colour or None
    return None


def brand_color_of(text: Optional[str]) -> Optional[str]:
    """A project colour's text as `#rrggbb`, as `brandColorOf` reads it; None where QGIS reads no colour."""
    if not text:
        return None
    modelled = _read_modelled_colour(text)
    if modelled:
        leading_text, model, values = modelled
        leading = _channels_of(leading_text.split(','), True)
        if leading:
            return leading
        if model != 'rgb':
            return None
        fractions = [float(value) if _is_number(value) else -1.0 for value in values[:3]]
        return _hex([_round_half_up(value * 255) for value in fractions]) if all(0 <= value <= 1 for value in fractions) else None
    parts = text.split(',')
    if len(parts) >= 3:
        return _channels_of(parts, False)
    return hex_color_of(text)


def hex_color_of(text: str) -> Optional[str]:
    """A colour in one of Qt's hex forms as `#rrggbb` in lower case, without its opacity, as `hexColorOf` reads it; None for any other text."""
    return _from_hex_digits(text[1:]) if text.startswith('#') else None


def _read_modelled_colour(text: str) -> Optional[tuple[str, str, list[str]]]:
    """`colorToString`'s form taken apart, as `readModelledColour` takes it: the leading `r,g,b,a`, the colour model and its values; None for other text."""
    colon = text.rfind(':')
    if colon < 0:
        return None
    head = text[:colon]
    comma = head.rfind(',')
    if comma < 0:
        return None
    model = head[comma + 1:]
    values = text[colon + 1:].split(',')
    valid = (
        _MODEL.match(model) is not None
        and (len(values) == 4 or (len(values) == 5 and _OPTIONAL_NUMBER.match(values[4]) is not None))
        and all(_NUMBER.match(value) for value in values[:4])
    )
    return (head[:comma], model, values) if valid else None


def _channels_of(parts: list[str], strict: bool) -> Optional[str]:
    if len(parts) < 3:
        return None
    channels: list[Optional[int]] = []
    for part in parts[:4]:
        channels.append(int(part.strip()) if _WHOLE_NUMBER.match(part) else (None if strict else 0))
    if any(channel is None or channel < 0 or channel > 255 for channel in channels):
        return None
    return _hex([channel for channel in channels[:3] if channel is not None])


def _from_hex_digits(digits: str) -> Optional[str]:
    if not _HEX_DIGITS.match(digits):
        return None

    def read(start: int, length: int, top: int) -> int:
        return _round_half_up(int(digits[start:start + length], 16) / top * 255)

    layouts = {3: ((0, 1, 2), 1, 15), 6: ((0, 2, 4), 2, 255), 8: ((2, 4, 6), 2, 255), 9: ((0, 3, 6), 3, 4095), 12: ((0, 4, 8), 4, 65535)}
    layout = layouts.get(len(digits))
    if layout is None:
        return None
    starts, length, top = layout
    return _hex([read(start, length, top) for start in starts])


def _is_number(text: str) -> bool:
    try:
        float(text)
    except ValueError:
        return False
    return True


def _round_half_up(value: float) -> int:
    """`Math.round`, which rounds a half up where Python's `round` rounds it to even."""
    return int(value + 0.5) if value >= 0 else -int(-value + 0.5)


def _hex(channels: list[int]) -> str:
    return '#' + ''.join(f'{channel:02x}' for channel in channels)
