"""Mirrors `packages/quac/src/parse/parseDataDefinedEditable.ts`."""

from __future__ import annotations

from typing import Optional
from xml.etree.ElementTree import Element  # nosec B405

from ..js_compat import js_parse_int, js_trim
from .custom_properties import is_true_value
from .xml_text import direct_child


def parse_data_defined_editable(maplayer: Element) -> dict[str, str]:
    """The Editable property alone, as `parse_data_defined_field_properties` reads it."""
    return {name: props['editable'] for name, props in parse_data_defined_field_properties(maplayer).items() if 'editable' in props}


def parse_data_defined_field_properties(maplayer: Element) -> dict[str, dict[str, str]]:
    """
    Each field's active data-defined **Editable**, **Alias** and **Comment**
    properties, the buttons beside those boxes in QGIS's Attributes Form, as
    one QGIS expression each under `editable`, `alias` and `comment`, from the
    layer's `<dataDefinedFieldProperties>`: one `<field name>` per field
    holding a property collection, whose `dataDefinedEditable`,
    `dataDefinedAlias` and `dataDefinedCustomComment` properties are read.

    The property's `type` is `Qgis::PropertyType`: 1 static (`val`), 2 field
    (`field`), 3 expression (`expression`). A field-type property becomes the
    field named in double quotes. A static Editable becomes `true` or `false`,
    read as Qt reads a string as a Boolean, and a static Alias or Comment its
    text in single quotes, a blank one left out. A property that is not
    active, of an unknown type, or with no field or expression is left out.
    Where two `<field>`s name a field, the first decides it, and a field with
    none of the three is left out.
    """
    result: dict[str, dict[str, str]] = {}
    seen: set[str] = set()
    block = direct_child(maplayer, 'dataDefinedFieldProperties')
    for field in block if block is not None else []:
        name = js_trim(field.get('name') or '')
        if field.tag != 'field' or not name or name in seen:
            continue
        properties: dict[str, str] = {}
        for key, prop_name, kind in (('editable', 'dataDefinedEditable', 'boolean'), ('alias', 'dataDefinedAlias', 'text'), ('comment', 'dataDefinedCustomComment', 'text')):
            prop = _named_property(field, prop_name)
            expression = _read_property(prop, kind) if prop is not None else None
            if expression:
                properties[key] = expression
        if properties:
            seen.add(name)
            result[name] = properties
    return result


def _named_property(field: Element, prop_name: str) -> Optional[Element]:
    """The first `:scope > Option[type="Map"] > Option[name="properties"] > Option[name=prop_name]` of a `<field>`."""
    for collection in field:
        if collection.tag != 'Option' or collection.get('type') != 'Map':
            continue
        for properties in collection:
            if properties.tag != 'Option' or properties.get('name') != 'properties':
                continue
            for prop in properties:
                if prop.tag == 'Option' and prop.get('name') == prop_name:
                    return prop
    return None


def _read_property(prop: Element, kind_of_value: str) -> Optional[str]:
    values: dict[str, str] = {}
    for option in prop:
        key = option.get('name')
        if key and option.tag == 'Option':
            values[key] = option.get('value') or ''
    active = js_trim(values['active']).lower() if 'active' in values else None
    if active not in ('true', '1'):
        return None
    kind = js_parse_int(values.get('type', ''))
    if kind == 1:
        value = values.get('val', '')
        if kind_of_value == 'text':
            return "'" + value.replace("'", "''") + "'" if js_trim(value) else None
        return 'true' if is_true_value(js_trim(value)) else 'false'
    if kind == 2:
        field = js_trim(values['field']) if 'field' in values else ''
        return '"' + field.replace('"', '""') + '"' if field else None
    if kind == 3:
        return (js_trim(values['expression']) if 'expression' in values else '') or None
    return None
