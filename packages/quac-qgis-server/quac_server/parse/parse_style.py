"""Mirrors `packages/quac/src/parse/parseStyle.ts`, as far as `quac:categorised_field` reads a layer's styles.

Each style keeps its name, whether it is the one applied, and the field a
categorised or graduated renderer classifies by, not the renderer's XML: the
QGIS Desktop part writes each layer's current style as a QML file of its own
(`quac/publish.py`), a departure recorded in `port-exemptions.json`.
`read_style_key_lines` reads such a file's text.
"""

from __future__ import annotations

from typing import Optional
from xml.etree import ElementTree  # nosec B405
from xml.etree.ElementTree import Element, ParseError  # nosec B405

from ..js_compat import js_json_stringify, js_trim
from ..model.qgs_project import FieldValueMapEntry, LayerStyle
from .qgis_expression import KeyLine, read_key_line
from .xml_text import direct_child, first_descendant


def parse_layer_styles(maplayer: Element) -> tuple[list[LayerStyle], int]:
    """
    A layer's named styles from its `<map-layer-style-manager>`, and the index
    of the active one: the manager's `current`. The active style's renderer
    is the one directly inside `<maplayer>`, another style's the one inside its
    `<map-layer-style>`. With no manager, one style named `default` from the
    renderer directly inside `<maplayer>`. A vector tile layer's renderer is
    `<renderer>`, which has no categorised field. `([], -1)` where nothing is
    found.
    """
    try:
        manager = direct_child(maplayer, 'map-layer-style-manager')
        tag = 'renderer' if maplayer.get('type') == 'vector-tile' else 'renderer-v2'

        if manager is None:
            direct = _capture_maplayer_renderer(maplayer, tag)
            if direct is None:
                return [], -1
            return [LayerStyle(name='default', is_active=True, categorised_field=_categorised_field_of(direct, tag))], 0

        current_name = manager.get('current') or ''
        styles: list[LayerStyle] = []
        active_index = -1
        for node in manager:
            if node.tag != 'map-layer-style':
                continue
            name = node.get('name') or ''
            is_active = name == current_name
            renderer = _capture_maplayer_renderer(maplayer, tag) if is_active else first_descendant(node, tag)
            if is_active:
                active_index = len(styles)
            styles.append(LayerStyle(name=name, is_active=is_active, categorised_field=_categorised_field_of(renderer, tag)))
        return styles, active_index
    except Exception:  # noqa: BLE001 - as the JavaScript, unreadable styles are no styles
        return [], -1


def read_active_style_categories(maplayer: Element) -> Optional[list[FieldValueMapEntry]]:
    """
    The categories of the layer's active style, as a QGIS Classification widget
    lists them, as the JavaScript's `readActiveStyleCategories` reads them: each
    category's label, or its value where the label is blank, with the value as
    text, in the style's order; the "all other values" category and one of
    several values store blank. None where the renderer directly inside
    `<maplayer>` is not a categorised one.
    """
    renderer = direct_child(maplayer, 'renderer-v2')
    if renderer is None or renderer.get('type') != 'categorizedSymbol':
        return None
    categories = direct_child(renderer, 'categories')
    entries: list[FieldValueMapEntry] = []
    for category in categories if categories is not None else []:
        if category.tag != 'category':
            continue
        value = '' if category.get('type') == 'NULL' else category.get('value') or ''
        label = category.get('label') or value
        if label:
            entries.append(FieldValueMapEntry(value=value, label=label))
    return entries


# The renderers whose symbols `read_style_key_lines` reads: each keeps every symbol it draws with under its `<symbols>`.
_SYMBOL_RENDERERS = ('singleSymbol', 'categorizedSymbol', 'graduatedSymbol', 'RuleRenderer')


def read_style_key_lines(style_xml: str) -> list[KeyLine]:
    """
    Each distinct `KeyLine` a style's marker symbols draw, in the order the
    style holds them, from a QGIS style document or a `<renderer-v2>` alone, as
    the JavaScript's `readStyleKeyLines` reads them. Empty where it draws none
    or cannot be read.
    """
    try:
        root = ElementTree.fromstring(style_xml)  # nosec B314
    except ParseError:
        return []
    renderer = root if root.tag == 'renderer-v2' else direct_child(root, 'renderer-v2')
    if renderer is None or renderer.get('type') not in _SYMBOL_RENDERERS:
        return []
    lines: dict[str, KeyLine] = {}
    for layer in renderer.findall('./symbols/symbol[@type="marker"]/layer[@class="GeometryGenerator"]'):
        if layer.get('enabled') == '0' or _symbol_layer_setting(layer, 'SymbolType') != 'Line':
            continue
        if _symbol_layer_setting(layer, 'units') not in (None, 'MapUnit'):
            continue
        line = read_key_line(_symbol_layer_setting(layer, 'geometryModifier') or '')
        if line is not None:
            lines.setdefault(js_json_stringify(line), line)
    return list(lines.values())


def _symbol_layer_setting(layer: Element, name: str) -> Optional[str]:
    """A symbol layer's own setting: an `<Option name value>` in its `<Option type="Map">`, or the `<prop k v>` of an older project. None where it saves none."""
    for option in layer.findall('./Option/Option'):
        if option.get('name') == name:
            return option.get('value')
    for prop in layer.findall('./prop'):
        if prop.get('k') == name:
            return prop.get('v')
    return None


def _capture_maplayer_renderer(maplayer: Element, tag: str) -> Optional[Element]:
    """The renderer directly inside `<maplayer>`, or else the first inside its style manager."""
    direct = direct_child(maplayer, tag)
    if direct is not None:
        return direct
    manager = direct_child(maplayer, 'map-layer-style-manager')
    return first_descendant(manager, tag) if manager is not None else None


def _categorised_field_of(renderer: Optional[Element], tag: str) -> Optional[str]:
    """
    The field a categorised or graduated renderer classifies by, its `attr`.
    Read only from those two renderer types: another type's `attr` would not
    mean the same.
    """
    if renderer is None or tag == 'renderer':
        return None
    if renderer.get('type') not in ('categorizedSymbol', 'graduatedSymbol'):
        return None
    return js_trim(renderer.get('attr') or '') or None
