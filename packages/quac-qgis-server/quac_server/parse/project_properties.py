"""Mirrors `packages/quac/src/parse/projectProperties.ts`.

Reads `<qgis><properties>`, which QGIS writes in two shapes. QGIS 3 names each
element after its key (`<Measurement><AreaUnits>`); QGIS 4 writes every key as
a `<properties name="...">` element.
"""

from __future__ import annotations

import math
import re
from typing import Optional
from xml.etree.ElementTree import Element  # nosec B405

from ..js_compat import js_number, js_trim
from .xml_text import direct_child, text_content


def property_child(parent: Element, name: str) -> Optional[Element]:
    """The child of `parent` holding `name`, in either shape."""
    named = direct_child(parent, name)
    if named is not None:
        return named
    for child in parent:
        if child.tag == 'properties' and child.get('name') == name:
            return child
    return None


def read_property_block(qgis_root: Element, name: str) -> Optional[Element]:
    """A top-level block of `<qgis><properties>`, such as `Measurement` or `Palette`."""
    properties = direct_child(qgis_root, 'properties')
    return property_child(properties, name) if properties is not None else None


def property_text(parent: Element, name: str) -> Optional[str]:
    """A key's text, trimmed; None where the key is absent or blank."""
    key = property_child(parent, name)
    if key is None:
        return None
    return text_content(key).strip() or None


def property_list(parent: Element, name: str) -> list[str]:
    """A string-list key's members, one per `<value>` element."""
    key = property_child(parent, name)
    if key is None:
        return []
    return [text_content(value) for value in key if value.tag == 'value']


_WHOLE_NUMBER = re.compile(r'[+-]?[0-9]+')


def property_bool(parent: Element, name: str) -> bool:
    """
    A boolean key, read as QGIS's `QgsProject::readBoolEntry` reads it: a key
    saved with the type `int` or `uint`, as QGIS saves a value PyQGIS passes
    as a Python `True`, is true where its text is a whole number other than
    0; a key saved with the type `double`, where its text is a number other
    than 0; any other, such as one saved with the type `bool`, where its text
    is not empty, `0` or `false` in any case. False where the key is absent.
    """
    key = property_child(parent, name)
    if key is None:
        return False
    text = text_content(key)
    kind = key.get('type')
    number = js_trim(text)
    if kind in ('int', 'uint'):
        return _WHOLE_NUMBER.fullmatch(number) is not None and int(number) != 0
    if kind == 'double':
        value = js_number(number)
        return number != '' and math.isfinite(value) and value != 0
    return text.lower() not in ('', '0', 'false')
