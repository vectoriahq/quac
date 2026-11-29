"""Mirrors `packages/quac/src/parse/parseMergin.ts`."""

from __future__ import annotations

from typing import Any, Optional
from xml.etree.ElementTree import Element  # nosec B405

from ..js_compat import js_json_parse, js_number, js_trim
from ..model.qgs_project import PresetFilter
from .custom_properties import is_true_value
from .project_properties import property_child, property_text, read_property_block
from .xml_text import text_content

# The Mergin Maps filter types the filter row has a control for; `Text`, a "contains" search, is not one.
READ_FILTER_TYPES = ('Number', 'Date', 'Checkbox', 'Single select', 'Multi select')


def parse_mergin_filters(qgis_root: Element, text_filters: Optional[list[PresetFilter]] = None) -> list[PresetFilter]:
    """
    The filters the Mergin Maps plugin sets up on its **Mergin Maps** tab of
    Project Properties: the project entries `Mergin/Filtering/Enabled` and
    `Mergin/Filtering/Filters`, the second a JSON list of filters, each with
    `filter_name`, `layer_id`, `field_name`, `filter_type` and
    `sql_expression`. They are read only while `Enabled` is true, and a filter
    lacking `layer_id`, `field_name`, `sql_expression` or `filter_type` is
    skipped. A `Text` filter is left out, and added to `text_filters`. Empty
    where the project sets none, or the list does not read as JSON.
    """
    block = read_property_block(qgis_root, 'Mergin')
    filtering = property_child(block, 'Filtering') if block is not None else None
    if filtering is None or not is_true_value(property_text(filtering, 'Enabled')):
        return []
    try:
        entries = js_json_parse(property_text(filtering, 'Filters') or '[]')
    except ValueError:
        return []
    if not isinstance(entries, list):
        return []

    filters: list[PresetFilter] = []
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        layer_id = _text(entry, 'layer_id')
        field = _text(entry, 'field_name')
        filter_type = _text(entry, 'filter_type')
        if not layer_id or not field or not _text(entry, 'sql_expression') or not filter_type:
            continue
        name = _text(entry, 'filter_name')
        preset = PresetFilter(layer_id=layer_id, field=field, name=js_trim(name) if name is not None else None)
        if filter_type == 'Text' and text_filters is not None:
            text_filters.append(preset)
        if filter_type in READ_FILTER_TYPES:
            filters.append(preset)
    return filters


def _text(entry: dict[str, Any], key: str) -> Optional[str]:
    value = entry.get(key)
    return value if isinstance(value, str) and js_trim(value) != '' else None


def _property_entries(parent: Element) -> list[tuple[str, Element]]:
    """A property block's direct entries by key, in either shape `property_child` reads."""
    return [((child.get('name') or '') if child.tag == 'properties' else child.tag, child) for child in parent]


def parse_mergin_photo_naming(qgis_root: Element) -> dict[str, dict[str, str]]:
    """
    The photo naming expressions the Mergin Maps plugin sets, keyed by layer id
    and then field name: the project entries `Mergin/PhotoNaming/<layer id>/<field
    name>`. The app takes the result as the file's name without its
    extension, so each is given in QField's form, the result followed by
    `.{extension}`. A blank expression gives none.
    """
    block = read_property_block(qgis_root, 'Mergin')
    naming = property_child(block, 'PhotoNaming') if block is not None else None
    by_layer: dict[str, dict[str, str]] = {}
    if naming is None:
        return by_layer
    for layer_id, layer in _property_entries(naming):
        for field, entry in _property_entries(layer):
            expression = js_trim(text_content(entry))
            if not layer_id or not field or not expression:
                continue
            by_layer.setdefault(layer_id, {})[field] = f"({expression}) || '.{{extension}}'"
    return by_layer


# The shorter side, in pixels, each Mergin Maps photo quality shrinks a photo to; 0, Original, shrinks none.
MERGIN_PHOTO_SHORT_SIDES = {1: 3000, 2: 1500, 3: 1000}


def parse_mergin_photo_short_side(qgis_root: Element) -> Optional[int]:
    """
    The shorter side, in pixels, the Mergin Maps app shrinks a photo to: the
    project entry `Mergin/PhotoQuality`, 0 for Original and 1, 2 and 3 for
    High, Medium and Low. None for Original and where the project sets none.
    """
    block = read_property_block(qgis_root, 'Mergin')
    quality = js_number(property_text(block, 'PhotoQuality') if block is not None else None)
    return MERGIN_PHOTO_SHORT_SIDES[int(quality)] if quality in (1, 2, 3) else None
