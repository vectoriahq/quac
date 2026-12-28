"""Mirrors `packages/quac/src/parse/parseLayers.ts`, as far as the plugin's catalogues read a layer.

It reads a layer's id, names, geometry, WGS84 extent, coordinate system, data source, display
field, identifiable, read-only and Private flags, opacity, scale range, field names, aliases and
comments, Value Map lists, Value Relations, Attachment widgets and the rest of each field's form
settings (`FieldEditRule`), its Drag and Drop Designer form (`parse_form_layout.py`), abstract,
licence, keywords, contacts, attribution and temporal extent, styles (`parse_style.py`), legend placeholder image, the icons,
field controls and added message its variables set, QFieldSync locks, and the fields it hides
from QGIS Server. It writes none of the notes the JavaScript gives on what a Collection does
not carry, but keeps each field's rules among them as `field_rules_left_out`, and reads none of
the layer's other metadata.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from typing import Any, Iterator, Optional, Union
from xml.etree.ElementTree import Element  # nosec B405

import base64
import binascii

from ..js_compat import JS_SPACE, is_finite, js_number, js_parse_int, js_trim, whole
from ..model.field_icon_address import resolve_field_icon_address
from ..model.qgs_project import (
    BoundingBox,
    AttachmentStorage,
    FieldAttachment,
    FieldCheckbox,
    FieldUniqueValues,
    FieldConstraintExpression,
    FieldDefaultExpression,
    FieldDefaultValue,
    FieldEditRule,
    FieldFixedValue,
    FieldRuleLeftOut,
    FieldValueMapEntry,
    FieldRelationReference,
    FieldValueRelation,
    LayerAction,
    LayerAttribution,
    LayerContact,
    MetadataLink,
    LayerEntry,
    LayerResourceMetadata,
    LayerAllowedGaps,
    LayerGeometryOptions,
    LayerScaleRange,
    ServerHiddenFields,
    VirtualField,
)
from .custom_properties import is_true_value, read_custom_property_list
from .parse_data_defined_editable import parse_data_defined_field_properties
from .parse_data_source import parse_data_source
from .parse_form_layout import parse_form_layout
from .parse_mergin import parse_mergin_photo_naming, parse_mergin_photo_short_side
from .parse_qfield_sync import parse_qfield_sync_attachment_naming, parse_qfield_sync_locks, parse_qfield_sync_max_image_size
from .parse_style import parse_layer_styles, read_active_style_categories
from .qgis_expression import KeyAggregateForms, read_qgis_expression, unescape_string_literal
from .xml_text import children_of_kind, direct_child, direct_child_text, first_descendant, text_content


def parse_project_layers(qgis_root: Element, *, key_lookups: bool = False, key_aggregates: Union[bool, KeyAggregateForms] = False, key_shape_tests: bool = False) -> list[LayerEntry]:
    """Parses the `<projectlayers>` block into a list of layers, skipping a `<maplayer>` with no id, or one that fails to read. `key_lookups` keeps a default or constraint expression that reads another layer by a key, and `key_aggregates` one that works out an `aggregate` of the features found by one, in the forms it says, and `key_shape_tests` one that asks whether a feature found by a key lies within, or meets, another found by one (the JavaScript's `ParseOptions`)."""
    project_layers = first_descendant(qgis_root, 'projectlayers')
    if project_layers is None:
        return []
    photo_settings = _ProjectPhotoSettings(
        mergin_naming=parse_mergin_photo_naming(qgis_root),
        max_long_side=parse_qfield_sync_max_image_size(qgis_root),
        max_short_side=parse_mergin_photo_short_side(qgis_root),
    )
    layers: list[LayerEntry] = []
    for node in project_layers:
        if node.tag != 'maplayer':
            continue
        try:
            layer = _parse_map_layer(node, photo_settings, key_lookups, key_aggregates, key_shape_tests)
        except Exception:  # noqa: BLE001 - as the JavaScript, one bad layer does not take down the project
            layer = None
        if layer is not None:
            layers.append(layer)
    return layers


@dataclass(frozen=True)
class _ProjectPhotoSettings:
    """What a project's field-app settings say about new files, for every layer."""

    mergin_naming: dict[str, dict[str, str]]
    max_long_side: Optional[int]
    max_short_side: Optional[int]


def _parse_map_layer(maplayer: Element, photo_settings: _ProjectPhotoSettings, key_lookups: bool = False, key_aggregates: Union[bool, KeyAggregateForms] = False, key_shape_tests: bool = False) -> Optional[LayerEntry]:
    id_element = first_descendant(maplayer, 'id')
    layer_id = js_trim(text_content(id_element)) if id_element is not None else ''
    name_element = first_descendant(maplayer, 'layername')
    name = js_trim(text_content(name_element)) if name_element is not None else ''
    if not layer_id:
        return None
    datasource_text = direct_child_text(maplayer, 'datasource') or ''
    provider_hint = direct_child_text(maplayer, 'provider')
    styles, active_style_index = parse_layer_styles(maplayer)
    field_value_relations = _parse_field_value_relations(maplayer)
    field_attachments = _parse_field_attachments(maplayer, photo_settings.mergin_naming.get(layer_id, {}), photo_settings)
    field_value_maps = _parse_field_value_maps(maplayer)
    left_out: dict[str, list[FieldRuleLeftOut]] = {}
    _note_unread_widgets(maplayer, field_value_relations, field_attachments, field_value_maps, left_out)
    field_edit_rules = _parse_field_edit_rules(maplayer, left_out, key_lookups, key_aggregates, key_shape_tests)
    virtual_fields = _parse_virtual_fields(maplayer)
    # A reader works a computed column out with `read_qgis_expression`'s geometry, and the reads by a key the caller says it answers, so one it cannot read is listed as left out, and still written.
    for virtual_field in virtual_fields:
        if read_qgis_expression(virtual_field.expression, geometry=True, key_lookups=key_lookups, key_aggregates=key_aggregates, key_shape_tests=key_shape_tests) is None:
            left_out.setdefault(virtual_field.name, []).append(FieldRuleLeftOut(rule='computed', text=virtual_field.expression))
    return LayerEntry(
        id=layer_id,
        name=name,
        short_name=direct_child_text(maplayer, 'shortname') or None,
        server_abstract=_child_text(maplayer, 'abstract') or None,
        server_keywords=_parse_server_keywords(maplayer),
        server_hidden_fields=_server_hidden_fields_of(maplayer),
        type=maplayer.get('type') or '',
        geometry_type=maplayer.get('geometry') or None,
        wkb_type=maplayer.get('wkbType') or None,
        wgs84_extent=_parse_bounding_box(maplayer, 'wgs84extent'),
        crs=_parse_crs(maplayer),
        data_source=parse_data_source(datasource_text, provider_hint),
        display_field=_parse_display_field(maplayer),
        display_expression=_parse_display_expression(maplayer),
        queryable=_parse_queryable(maplayer),
        opacity=_parse_opacity(maplayer),
        editable=maplayer.get('readOnly') != '1',
        field_names=_parse_field_names(maplayer),
        field_aliases=_parse_field_aliases(maplayer),
        field_value_maps=field_value_maps,
        styles=styles,
        active_style_index=active_style_index,
        resource_metadata=_parse_layer_resource_metadata(maplayer),
        attribution=_parse_attribution(maplayer),
        is_private=_parse_private(maplayer),
        legend_image=_parse_legend_image(maplayer),
        field_value_relations=field_value_relations,
        field_relation_references=_parse_field_relation_references(maplayer),
        field_attachments=field_attachments,
        field_edit_rules=field_edit_rules,
        field_rules_left_out=left_out,
        field_comments=_parse_field_comments(maplayer),
        icon=_parse_layer_icon(maplayer),
        added_message=_parse_added_message(maplayer),
        geometry_options=_parse_geometry_options(maplayer),
        variables=_parse_layer_variables(maplayer),
        form_on_add=_parse_form_on_add(maplayer),
        map_tip=_parse_map_tip(maplayer),
        virtual_fields=virtual_fields,
        actions=_parse_actions(maplayer),
        field_icons=_parse_field_icons(maplayer),
        field_controls=_parse_field_controls(maplayer),
        field_no_data=_parse_field_no_data(maplayer),
        form_layout=parse_form_layout(maplayer),
        scale_range=_parse_scale_range(maplayer),
        locks=parse_qfield_sync_locks(maplayer),
    )


# The edit widgets whose settings a Collection carries, by the type QGIS saves in `<editWidget type>`; an empty type is a field with no widget set.
_READ_WIDGET_TYPES = frozenset({'', 'TextEdit', 'ValueMap', 'ValueRelation', 'RelationReference', 'ExternalResource', 'Hidden', 'Color', 'CheckBox', 'Range', 'DateTime', 'UuidGenerator', 'UniqueValues', 'Classification'})


def _note_unread_widgets(
    maplayer: Element,
    field_value_relations: dict[str, FieldValueRelation],
    field_attachments: dict[str, FieldAttachment],
    field_value_maps: dict[str, list[FieldValueMapEntry]],
    left_out: dict[str, list[FieldRuleLeftOut]],
) -> None:
    """
    Adds to `left_out` each field's widget the Collection does not carry: one
    of a type not in `_READ_WIDGET_TYPES`, and a Value Relation, Attachment or
    Classification widget its reader passed over, as the JavaScript's
    `noteUnreadWidgets` notes them.
    """
    seen: set[str] = set()
    for name, field in _layer_fields(maplayer):
        edit_widget = direct_child(field, 'editWidget')
        if name in seen or edit_widget is None:
            continue
        seen.add(name)
        widget_type = edit_widget.get('type') or ''
        passed_over = (
            (widget_type == 'ValueRelation' and name not in field_value_relations)
            or (widget_type == 'ExternalResource' and name not in field_attachments)
            or (widget_type == 'Classification' and name not in field_value_maps)
        )
        if widget_type not in _READ_WIDGET_TYPES or passed_over:
            left_out.setdefault(name, []).append(FieldRuleLeftOut(rule='widget', text=widget_type))


def _parse_crs(maplayer: Element) -> Optional[str]:
    """The layer's coordinate system, the first `<authid>` inside a `<spatialrefsys>` inside an `<srs>`, as `querySelector('srs spatialrefsys authid')` finds it."""
    for srs in maplayer.iter('srs'):
        for spatial_ref_sys in srs.iter('spatialrefsys'):
            for authid in spatial_ref_sys.iter('authid'):
                return js_trim(text_content(authid)) or None
    return None


def _server_hidden_fields_of(maplayer: Element) -> Optional[ServerHiddenFields]:
    """
    The fields QGIS Server hides from WMS and from WFS: `configurationFlags` on
    each `<fieldConfiguration><field>`, holding `HideFromWms` and `HideFromWfs`
    joined by `|`, and the lists `<excludeAttributesWMS>` and
    `<excludeAttributesWFS>` of `<attribute>` names that QGIS 3.14 and older
    saved. Only the layer's own blocks are read, never a saved style's.
    """
    wms: dict[str, None] = {}
    wfs: dict[str, None] = {}
    field_config = direct_child(maplayer, 'fieldConfiguration')
    if field_config is not None:
        for field in field_config:
            if field.tag != 'field':
                continue
            name = field.get('name')
            if not name:
                continue
            flags = [flag.strip() for flag in (field.get('configurationFlags') or '').split('|')]
            if 'HideFromWms' in flags:
                wms[name] = None
            if 'HideFromWfs' in flags:
                wfs[name] = None
    for element, into in (('excludeAttributesWMS', wms), ('excludeAttributesWFS', wfs)):
        block = direct_child(maplayer, element)
        if block is None:
            continue
        for attribute in block:
            if attribute.tag != 'attribute':
                continue
            name = js_trim(text_content(attribute))
            if name:
                into[name] = None
    if not wms and not wfs:
        return None
    return ServerHiddenFields(wms=list(wms), wfs=list(wfs))


def _parse_layer_resource_metadata(maplayer: Element) -> LayerResourceMetadata:
    """A layer's `<resourceMetadata>`: its abstract, its first licence that is not blank, its keywords, its contacts and its temporal extent."""
    block = direct_child(maplayer, 'resourceMetadata')
    if block is None:
        return LayerResourceMetadata()
    abstract = direct_child_text(block, 'abstract')
    license_text = next((text for text in (js_trim(text_content(node)) for node in block if node.tag == 'license') if text), None)
    return LayerResourceMetadata(
        abstract=abstract or None,
        license=license_text,
        keywords=parse_metadata_keywords(block),
        contacts=parse_metadata_contacts(block),
        links=parse_metadata_links(block),
        temporal_interval=_parse_resource_metadata_temporal(block),
    )


def parse_metadata_keywords(block: Element) -> list[str]:
    """
    Every `<keyword>` of a project's `<projectMetadata>` or a layer's
    `<resourceMetadata>` block, in any of its `<keywords>` vocabularies,
    trimmed, each once, in order.
    """
    keywords: dict[str, None] = {}
    for keyword in (keyword for vocabulary in block if vocabulary.tag == 'keywords' for keyword in vocabulary if keyword.tag == 'keyword'):
        text = js_trim(text_content(keyword))
        if text:
            keywords.setdefault(text, None)
    return list(keywords)


def parse_metadata_contacts(block: Element) -> list[LayerContact]:
    """Every `<contact>` of a project's `<projectMetadata>` or a layer's `<resourceMetadata>` block that has a name or an organisation."""
    contacts = []
    for contact in block:
        if contact.tag != 'contact':
            continue
        name, organization, email, role = (_child_text(contact, tag) for tag in ('name', 'organization', 'email', 'role'))
        if name or organization:
            contacts.append(LayerContact(name=name, organization=organization, email=email, role=role))
    return contacts


def parse_metadata_links(block: Element) -> list[MetadataLink]:
    """Every `<links><link>` of a project's `<projectMetadata>` or a layer's `<resourceMetadata>` block that has a url."""
    links = []
    for wrapper in block:
        if wrapper.tag != 'links':
            continue
        for link in wrapper:
            if link.tag != 'link':
                continue
            url = js_trim(link.get('url') or '')
            if url:
                links.append(MetadataLink(name=js_trim(link.get('name') or ''), url=url, format=js_trim(link.get('format') or ''), mime_type=js_trim(link.get('mimeType') or '')))
    return links


def _child_text(parent: Element, tag: str) -> str:
    """The first child named `tag`'s text, trimmed as JavaScript trims, or empty where there is none."""
    child = direct_child(parent, tag)
    return js_trim(text_content(child)) if child is not None else ''


def _parse_server_keywords(maplayer: Element) -> list[str]:
    """
    The layer's Keyword list under Layer Properties → QGIS Server,
    `<maplayer><keywordList><value>`, as QGIS Server's GetCapabilities gives
    it: each value split at commas, each keyword trimmed, a blank one left out
    and a repeated one kept once.
    """
    keyword_list = direct_child(maplayer, 'keywordList')
    keywords: dict[str, None] = {}
    for value in keyword_list if keyword_list is not None else []:
        for part in text_content(value).split(','):
            keyword = js_trim(part)
            if keyword:
                keywords.setdefault(keyword, None)
    return list(keywords)


def _parse_attribution(maplayer: Element) -> Optional[LayerAttribution]:
    """`<attribution href="...">text</attribution>`, a direct child of `<maplayer>`; None where its text is blank."""
    node = direct_child(maplayer, 'attribution')
    text = js_trim(text_content(node)) if node is not None else ''
    if node is None or not text:
        return None
    href = js_trim(node.get('href') or '')
    return LayerAttribution(text=text, href=href or None)


def _parse_resource_metadata_temporal(block: Element) -> Optional[list[Optional[str]]]:
    """`<resourceMetadata><extent><temporal>`'s range: a `<period><start>`/`<end>`, or an `<instant>` read as both ends. None where it declares neither."""
    temporal = next((node for extent in block if extent.tag == 'extent' for node in extent if node.tag == 'temporal'), None)
    if temporal is None:
        return None
    period = direct_child(temporal, 'period')
    if period is not None:
        start = direct_child_text(period, 'start')
        end = direct_child_text(period, 'end')
        if not start and not end:
            return None
        return [start or None, end or None]
    instant = direct_child_text(temporal, 'instant')
    return [instant, instant] if instant else None


def _parse_bounding_box(maplayer: Element, tag: str) -> Optional[BoundingBox]:
    node = direct_child(maplayer, tag)
    if node is None:
        return None
    values = [_read_number(node, side) for side in ('xmin', 'ymin', 'xmax', 'ymax')]
    if any(value is None for value in values):
        return None
    xmin, ymin, xmax, ymax = values
    return BoundingBox(xmin=xmin, ymin=ymin, xmax=xmax, ymax=ymax)  # type: ignore[arg-type]


def _parse_field_names(maplayer: Element) -> list[str]:
    """Each field name in the layer's own `<fieldConfiguration>`, not a saved style's copy, once each, in the order first seen."""
    ordered: dict[str, None] = {}
    for node in _children(direct_child(maplayer, 'fieldConfiguration'), 'field'):
        name = node.get('name')
        if name:
            ordered.setdefault(name, None)
    return list(ordered)


def _parse_field_aliases(maplayer: Element) -> dict[str, str]:
    """Each alias in the layer's own `<aliases>`, not a saved style's copy; an alias with an empty name is no alias."""
    out: dict[str, str] = {}
    for node in _children(direct_child(maplayer, 'aliases'), 'alias'):
        field = node.get('field')
        name = node.get('name')
        if field and name:
            out[field] = name
    return out


# `QgsValueMapFieldFormatter::NULL_VALUE`: the stored value of a value map's blank entry.
_VALUE_MAP_NULL_CODE = '{2839923C-8B7D-419E-B84B-CA2FE9B80EC7}'


def _parse_field_value_maps(maplayer: Element) -> dict[str, list[FieldValueMapEntry]]:
    """
    Each field's Value Map widget as its list, keyed by field name, from the
    layer's own `<fieldConfiguration><field><editWidget type="ValueMap">`. The
    list is the widget's `map`: in the form QGIS saves now, a `List` of
    one-entry `Map`s, and in older projects one flat `Map`. Each entry's `name`
    is the label and its `value` the stored value, QGIS's blank code read as
    `''`. An entry with no label is left out, and so is a field whose widget
    leaves no entry. A Classification widget's list is the active style's
    categories (`read_active_style_categories`). Where `<field>`s share a name,
    the first that gives a list decides it.
    """
    result: dict[str, list[FieldValueMapEntry]] = {}
    categories: Optional[list[FieldValueMapEntry]] = None
    field_config = direct_child(maplayer, 'fieldConfiguration')
    if field_config is None:
        return result
    for node in field_config:
        name = node.get('name') if node.tag == 'field' else None
        if not name or name in result:
            continue
        edit_widget = direct_child(node, 'editWidget')
        if edit_widget is not None and edit_widget.get('type') == 'Classification':
            # A Classification widget's choices are the active style's categories.
            if categories is None:
                categories = read_active_style_categories(maplayer) or []
            if categories:
                result[name] = [FieldValueMapEntry(value=entry.value, label=entry.label) for entry in categories]
            continue
        if edit_widget is None or edit_widget.get('type') != 'ValueMap':
            continue
        entries = [
            FieldValueMapEntry(value='' if value == _VALUE_MAP_NULL_CODE else value, label=label)
            for label, value in ((entry.get('name'), entry.get('value')) for entry in _value_map_options(edit_widget))
            if label and value is not None
        ]
        if entries:
            result[name] = entries
    return result


def _value_map_options(edit_widget: Element) -> list[Element]:
    """The `<Option>` entries of a Value Map widget's `map`, the `List` form found first and the flat `Map` form otherwise."""
    maps = [
        option
        for config in edit_widget if config.tag == 'config'
        for option in config if option.tag == 'Option' and option.get('type') == 'Map'
    ]
    for wrapper in maps:
        for map_list in wrapper:
            if map_list.tag == 'Option' and map_list.get('type') == 'List' and map_list.get('name') == 'map':
                return [entry for item in map_list if item.tag == 'Option' and item.get('type') == 'Map' for entry in item if entry.tag == 'Option']
    for wrapper in maps:
        for flat_map in wrapper:
            if flat_map.tag == 'Option' and flat_map.get('type') == 'Map' and flat_map.get('name') == 'map':
                return [entry for entry in flat_map if entry.tag == 'Option']
    return []


# `Qt::MatchContains`, as a Value Relation's `CompleterMatchFlags` saves it.
_QT_MATCH_CONTAINS = 1


def _parse_field_value_relations(maplayer: Element) -> dict[str, FieldValueRelation]:
    """
    Each field's Value Relation widget, keyed by field name, from the layer's
    own `<fieldConfiguration><field><editWidget type="ValueRelation">`, whose
    config is a flat map of `<Option name value>`. The lookup is named by
    `Layer`, its id, and `LayerName`; a widget naming neither, or with no
    `Key` or no `Value`, is left out. The order is `OrderByValue` first, then
    `OrderByField` where it names a field, and the key otherwise. `Group`,
    `DisplayGroupName`, `Description` and `NofColumns` (at least 1) are read
    as they stand, and where `UseCompleter` is on the completer matches
    anywhere in an entry where `CompleterMatchFlags` holds `Qt::MatchContains`
    (1), and from its start otherwise, as `QgsValueRelationWidgetWrapper`
    reads it. Where `<field>`s share a name, the first that gives a widget
    decides it.
    """
    result: dict[str, FieldValueRelation] = {}
    field_config = direct_child(maplayer, 'fieldConfiguration')
    if field_config is None:
        return result
    for node in field_config:
        name = node.get('name') if node.tag == 'field' else None
        if not name or name in result:
            continue
        edit_widget = direct_child(node, 'editWidget')
        if edit_widget is None or edit_widget.get('type') != 'ValueRelation':
            continue
        options = _read_option_map(edit_widget)
        layer_id = _read_trimmed_option(options, 'Layer') or ''
        layer_name = _read_trimmed_option(options, 'LayerName') or ''
        key_field = _read_trimmed_option(options, 'Key')
        value_field = _read_trimmed_option(options, 'Value')
        if (not layer_id and not layer_name) or not key_field or not value_field:
            continue
        by_value = _read_flag(options, 'OrderByValue')
        order_field = _read_trimmed_option(options, 'OrderByFieldName') if _read_flag(options, 'OrderByField') else None
        result[name] = FieldValueRelation(
            layer_id=layer_id,
            layer_name=layer_name,
            key_field=key_field,
            value_field=value_field,
            filter_expression=_read_trimmed_option(options, 'FilterExpression') or '',
            allow_null=_read_flag(options, 'AllowNull'),
            allow_multi=_read_flag(options, 'AllowMulti'),
            order_by='value' if by_value else 'field' if order_field else 'key',
            order_field=None if by_value else order_field,
            descending=_read_flag(options, 'OrderByDescending'),
            group_field=_read_trimmed_option(options, 'Group'),
            display_group_name=_read_flag(options, 'DisplayGroupName'),
            description_expression=_read_trimmed_option(options, 'Description') or '',
            columns=max(1, _read_qt_int(options.get('NofColumns'))),
            completer=(
                None if not _read_flag(options, 'UseCompleter')
                else 'contains' if _read_qt_int(options.get('CompleterMatchFlags')) & _QT_MATCH_CONTAINS
                else 'starts_with'
            ),
        )
    return result


def _parse_field_relation_references(maplayer: Element) -> dict[str, FieldRelationReference]:
    """
    Each field's Relation Reference widget, keyed by field name, from the
    layer's own `<fieldConfiguration><field><editWidget type="RelationReference">`:
    `Relation`, `AllowNULL`, None where the widget does not set it,
    `FilterExpression`, and the widget's other settings as the JavaScript's
    `parseFieldRelationReferences` reads them. Every such widget is read; the catalogue finds its
    relation and its blank. Where `<field>`s share a name, the first that
    gives a widget decides it.
    """
    result: dict[str, FieldRelationReference] = {}
    field_config = direct_child(maplayer, 'fieldConfiguration')
    if field_config is None:
        return result
    for node in field_config:
        name = node.get('name') if node.tag == 'field' else None
        if not name or name in result:
            continue
        edit_widget = direct_child(node, 'editWidget')
        if edit_widget is None or edit_widget.get('type') != 'RelationReference':
            continue
        options = _read_option_map(edit_widget)
        filter_fields = [field for field in (js_trim(entry) for entry in _read_option_string_list(edit_widget, 'FilterFields')) if field]
        fetch_limit = js_parse_int(options.get('FetchLimitNumber')) if _read_flag(options, 'FetchLimitActive') else math.nan
        result[name] = FieldRelationReference(
            relation_id=_read_trimmed_option(options, 'Relation') or '',
            allow_null=_read_flag(options, 'AllowNULL') if 'AllowNULL' in options else None,
            filter_expression=_read_trimmed_option(options, 'FilterExpression') or '',
            filter_fields=filter_fields,
            chain_filters=bool(filter_fields) and _read_flag(options, 'ChainFilters'),
            order_expression=_read_trimmed_option(options, 'OrderExpression') or '',
            order_descending=_read_flag(options, 'OrderDescending'),
            map_identification=_read_flag(options, 'MapIdentification'),
            show_form=_read_flag(options, 'ShowForm'),
            show_open_form_button=_read_flag(options, 'ShowOpenFormButton', True),
            allow_add_features=_read_flag(options, 'AllowAddFeatures'),
            read_only=_read_flag(options, 'ReadOnly'),
            fetch_limit=whole(float(fetch_limit)) if is_finite(fetch_limit) and fetch_limit > 0 else None,
        )
    return result


def _read_option_string_list(edit_widget: Element, key: str) -> list[str]:
    """
    The entries of a widget option saved as a string list (`<Option name="…"
    type="StringList">` holding an `<Option value="…">` per entry), as the
    JavaScript's `readOptionStringList` reads them. Empty where the option is
    absent or holds none.
    """
    for config in edit_widget:
        if config.tag != 'config':
            continue
        for wrapper in config:
            if wrapper.tag != 'Option' or wrapper.get('type') != 'Map':
                continue
            for option in wrapper:
                if option.tag != 'Option' or option.get('name') != key or option.get('type') != 'StringList':
                    continue
                return [entry.get('value') or '' for entry in option if entry.tag == 'Option']
    return []


def _read_option_map(edit_widget: Element) -> dict[str, str]:
    """A flat widget config as key and value: the members of the widget's `<Option type="Map">` that have a name and a `value`, a later one of a name winning."""
    options: dict[str, str] = {}
    for config in edit_widget:
        if config.tag != 'config':
            continue
        for wrapper in config:
            if wrapper.tag != 'Option' or wrapper.get('type') != 'Map':
                continue
            for option in wrapper:
                key = option.get('name') if option.tag == 'Option' else None
                value = option.get('value')
                if key and value is not None:
                    options[key] = value
    return options


def _read_trimmed_option(options: dict[str, str], key: str) -> Optional[str]:
    value = js_trim(options.get(key) or '')
    return value or None


def _read_flag(options: dict[str, str], key: str, fallback: bool = False) -> bool:
    """A Boolean widget option: `true` or `1` is on, any other value off, and an absent key `fallback`."""
    value = options.get(key)
    return fallback if value is None else value in ('true', '1')


def _layer_fields(maplayer: Element) -> Iterator[tuple[str, Element]]:
    """
    The layer's own `<fieldConfiguration>` fields that have a name, as
    `(name, <field>)`, in document order. A saved alternate style embeds its
    own `<fieldConfiguration>`, which can disagree with the layer's own, so
    only the direct child of `<maplayer>` is read.
    """
    field_config = direct_child(maplayer, 'fieldConfiguration')
    for field in field_config if field_config is not None else []:
        name = field.get('name') if field.tag == 'field' else None
        if name:
            yield name, field


def _configuration_flags_of(field: Element) -> list[str]:
    """A `<fieldConfiguration><field>`'s `configurationFlags`, the Fields tab's Configuration column, as `Qgis::FieldConfigurationFlag` names."""
    return [js_trim(flag) for flag in (field.get('configurationFlags') or '').split('|')]


def _children(parent: Optional[Element], tag: str) -> list[Element]:
    """The children of `parent` named `tag`, as `:scope > tag` selects them; none where there is no parent."""
    return [child for child in parent if child.tag == tag] if parent is not None else []


def _js_index(values: list[Any], text: Optional[str]) -> Any:
    """`values[Number(text)]`, None where JavaScript's index finds no entry, an absent option reading as `Number(undefined)`, NaN."""
    if text is None:
        return None
    number = js_number(text)
    return values[number] if isinstance(number, int) and 0 <= number < len(values) else None


# QGIS's `DocumentViewerContent`, by its own order from zero (`src/gui/qgsexternalresourcewidget.h`). `NoContent` is index 0 and reads as None.
_DOCUMENT_VIEWERS: list[Optional[str]] = [None, 'image', 'web', 'audio', 'video']

# QGIS's `QgsFileWidget::RelativeStorage`, by its own order from zero (`src/gui/qgsfilewidget.h`).
_RELATIVE_STORAGE = ['absolute', 'project', 'default-root']

# The `QgsFileWidget::StorageMode` values that pick one file, `GetFile` and `SaveFile`.
_SINGLE_FILE_STORAGE_MODES = (0, 3)


def _parse_field_attachments(
    maplayer: Element,
    mergin_naming: dict[str, str],
    sizes: _ProjectPhotoSettings,
) -> dict[str, FieldAttachment]:
    """
    Each field's Attachment widget, which QGIS registers as `ExternalResource`,
    keyed by field name: its `DocumentViewer`, `FileWidgetFilter`,
    `DefaultRoot`, written as it is, and `RelativeStorage`. A widget whose
    `StorageMode` picks a directory or several files is not an attachment.
    Where `<field>`s share a name, the first that gives a widget decides it.
    The field apps' settings for a new file are added: QFieldSync's naming
    expression for the field, else the Mergin Maps plugin's, and for an image
    the project's size limits.
    """
    result: dict[str, FieldAttachment] = {}
    qfield_naming = parse_qfield_sync_attachment_naming(maplayer)
    for name, field in _layer_fields(maplayer):
        if name in result:
            continue
        edit_widget = direct_child(field, 'editWidget')
        if edit_widget is None or edit_widget.get('type') != 'ExternalResource':
            continue
        options = _read_option_map(edit_widget)
        storage_mode = options.get('StorageMode')
        if storage_mode is not None and js_number(storage_mode) not in _SINGLE_FILE_STORAGE_MODES:
            continue
        relative_storage = _js_index(_RELATIVE_STORAGE, options.get('RelativeStorage'))
        viewer = _js_index(_DOCUMENT_VIEWERS, options.get('DocumentViewer'))
        storage_type = _read_trimmed_option(options, 'StorageType')
        storage_url = _read_trimmed_option(options, 'StorageUrl')
        storage_url_expression = _read_widget_property(edit_widget, 'storageUrl')
        use_link = _read_flag(options, 'UseLink')
        result[name] = FieldAttachment(
            viewer=viewer,
            filter=_read_trimmed_option(options, 'FileWidgetFilter'),
            default_root=_read_trimmed_option(options, 'DefaultRoot'),
            relative_storage=relative_storage or 'absolute',
            # QFieldSync's first where a project sets both.
            naming=qfield_naming.get(name, mergin_naming.get(name)),
            # Both apps shrink only a photo.
            max_long_side=sizes.max_long_side if viewer == 'image' else None,
            max_short_side=sizes.max_short_side if viewer == 'image' else None,
            storage=AttachmentStorage(
                type=storage_type,
                url=storage_url if storage_url and not _may_carry_credential(storage_url) else None,
                url_expression=storage_url_expression if storage_url_expression and not _may_carry_credential(storage_url_expression) else None,
            ) if storage_type else None,
            default_root_expression=_read_widget_property(edit_widget, 'propertyRootPath'),
            viewer_expression=_read_widget_property(edit_widget, 'documentViewerContent'),
            link=('full_path' if _read_flag(options, 'FullUrl') else 'file_name') if use_link else None,
            show_path=_read_flag(options, 'FileWidget', True),
            show_button=_read_flag(options, 'FileWidgetButton', True),
            viewer_width=_read_viewer_size(options.get('DocumentViewerWidth')),
            viewer_height=_read_viewer_size(options.get('DocumentViewerHeight')),
        )
    return result


def _read_widget_property(edit_widget: Element, key: str) -> Optional[str]:
    """
    One of an edit widget's data-defined properties, from the `PropertyCollection` in its
    config, as `QgsPropertyCollection::toVariant` writes it: an active expression (type 3) as
    written, an active field (type 2) as its name in double quotes; None otherwise or where blank.
    """
    for config in edit_widget:
        if config.tag != 'config':
            continue
        for wrapper in config:
            if wrapper.tag != 'Option' or wrapper.get('type') != 'Map':
                continue
            for collection in wrapper:
                if collection.tag != 'Option' or collection.get('name') != 'PropertyCollection':
                    continue
                for properties in collection:
                    if properties.tag != 'Option' or properties.get('name') != 'properties':
                        continue
                    for prop in properties:
                        if prop.tag == 'Option' and prop.get('name') == key:
                            return _read_property(prop)
    return None


def _read_property(prop: Element) -> Optional[str]:
    values: dict[str, str] = {}
    for option in prop:
        name = option.get('name')
        if name and option.tag == 'Option':
            values[name] = option.get('value') or ''
    if js_trim(values.get('active', '')).lower() not in ('true', '1'):
        return None
    kind = re.match(r'[ \t\n\r]*([+-]?\d+)', values.get('type', ''))
    kind_value = int(kind.group(1)) if kind and kind.group(1).isascii() else None
    if kind_value == 2:
        field_name = js_trim(values.get('field', ''))
        return '"' + field_name.replace('"', '""') + '"' if field_name else None
    if kind_value == 3:
        return js_trim(values.get('expression', '')) or None
    return None


# An address with a user name, or a name and a password after a colon, before an `@` ahead of its host.
_USER_INFO = re.compile(r'[a-z][a-z0-9+.-]*://[^/\s\'"@]*@', re.IGNORECASE)
# An address with a query string, which can hold a signature, a token or a key.
_QUERY = re.compile(r'[a-z][a-z0-9+.-]*://[^\s\'"?]*\?', re.IGNORECASE)


def _may_carry_credential(text: str) -> bool:
    """
    Whether text holds an address that may carry a credential, which a catalogue never
    writes: one with a user name or password before its host, or one with a query string.
    Text holding several addresses, such as an expression, is tested at each.
    """
    return _USER_INFO.search(text) is not None or _QUERY.search(text) is not None


def _read_viewer_size(value: Optional[str]) -> Optional[int]:
    """The document viewer's width or height: a whole number above 0, or None for Auto."""
    if value is None or not value.isascii() or re.fullmatch(r'\s*\+?\d+\s*', value) is None:
        return None
    size = int(value.strip())
    return size if 0 < size <= 2 ** 53 - 1 else None


# The default-value expressions read as `now`, compared with spaces removed and in lower case. `$now` is QGIS's older spelling of `now()`.
_NOW_EXPRESSIONS = ('now()', '$now', 'to_date(now())', 'to_datetime(now())')
_SPACES = re.compile(f'[{JS_SPACE}]+')


def _parse_field_edit_rules(maplayer: Element, left_out: dict[str, list[FieldRuleLeftOut]], key_lookups: bool = False, key_aggregates: Union[bool, KeyAggregateForms] = False, key_shape_tests: bool = False) -> dict[str, FieldEditRule]:
    """
    The Attributes Form settings the catalogue records for every field, keyed
    by field name, from the layer's own `<fieldConfiguration>`, `<defaults>`,
    `<constraints>`, `<constraintExpressions>`, `<editable>`,
    `<reuseLastValue>`, `<reuseLastValuePolicy>`, `<duplicatePolicies>` and
    `<labelOnTop>`. A default is kept as a `default_value` where
    `_parse_default_expression` reads it, as a `default_expression` where only
    `read_qgis_expression` does, and otherwise added to `left_out`; a
    constraint expression is kept only where `read_qgis_expression` reads it,
    with its reads of another layer by geometry, and otherwise added to
    `left_out` with its strength. Either is read with
    its reads of another layer by a key only where `key_lookups`, `key_aggregates` or
    `key_shape_tests` is given. A field the
    `<editable>` block does not list is editable. A field with none of these
    settings is absent.
    """
    result: dict[str, FieldEditRule] = {}

    def rule_for(name: str) -> FieldEditRule:
        return result.setdefault(name, FieldEditRule())

    fields_with_expression: set[str] = set()
    for node in _children(direct_child(maplayer, 'defaults'), 'default'):
        name = node.get('field')
        expression = node.get('expression') or ''
        if not name or not js_trim(expression):
            continue
        fields_with_expression.add(name)
        on_update = node.get('applyOnUpdate') == '1'
        default_value = _parse_default_expression(expression, on_update)
        if default_value:
            rule_for(name).default_value = default_value
        elif read_qgis_expression(expression, geometry=True, aggregates=True, lookups=True, key_lookups=key_lookups, key_aggregates=key_aggregates, key_shape_tests=key_shape_tests, variables=True, coordinates=True, dates=True):
            rule_for(name).default_expression = FieldDefaultExpression(expression=js_trim(expression), on_update=on_update)
        else:
            left_out.setdefault(name, []).append(FieldRuleLeftOut(rule='default', text=js_trim(expression)))

    # The UUID Generator widget fills a null field with an identifier in braces; a default expression fills the field first.
    seen_widgets: set[str] = set()
    allow_null_off: set[str] = set()
    for name, field in _layer_fields(maplayer):
        if name in seen_widgets:
            continue
        seen_widgets.add(name)
        edit_widget = direct_child(field, 'editWidget')
        widget_type = edit_widget.get('type') if edit_widget is not None else None
        if widget_type == 'Hidden':
            rule_for(name).hidden = True
        # The Fields tab's Not searchable, which QGIS's search of the active layer's features skips.
        if 'NotSearchable' in _configuration_flags_of(field):
            rule_for(name).not_searchable = True
        if widget_type == 'Color':
            rule_for(name).colour = True
        # A Unique Values widget lists the values the layer holds; with `Editable` it is a text box suggesting them.
        if widget_type == 'UniqueValues' and edit_widget is not None:
            rule_for(name).unique_values = FieldUniqueValues(editable=_read_flag(_read_option_map(edit_widget), 'Editable'))
        # A Text Edit widget is a box of several lines where `IsMultiline` is on, and a rich text box, which shows and stores HTML, where `UseHtml` is on as well.
        if widget_type == 'TextEdit' and edit_widget is not None:
            text_options = _read_option_map(edit_widget)
            if _read_flag(text_options, 'IsMultiline'):
                rule_for(name).multiline = True
                if _read_flag(text_options, 'UseHtml'):
                    rule_for(name).html = True
        if widget_type in ('CheckBox', 'Range', 'DateTime'):
            _read_widget_options(edit_widget, name, widget_type, rule_for, allow_null_off)
        if widget_type == 'UuidGenerator':
            rule = rule_for(name)
            rule.read_only = True
            if name not in fields_with_expression:
                rule.default_value = FieldDefaultValue(kind='uuid', format='with_braces', on_update=False)

    # `constraints` is a bit mask with Not null as 1, Unique as 2 and Expression as 4; a missing strength reads as 1, hard, 2 is soft and 0 not set.
    constraint_expressions: dict[str, tuple[str, str]] = {}
    for node in _children(direct_child(maplayer, 'constraintExpressions'), 'constraint'):
        name = node.get('field')
        expression = js_trim(node.get('exp') or '')
        if name and expression:
            constraint_expressions[name] = (expression, js_trim(node.get('desc') or ''))
    for node in _children(direct_child(maplayer, 'constraints'), 'constraint'):
        name = node.get('field')
        constraints = js_number(node.get('constraints') if node.get('constraints') is not None else '0')
        if not name or not _is_integer(constraints):
            continue
        mask = int(constraints)
        if mask & 1:
            not_null = _constraint_strength(node.get('notnull_strength'))
            if not_null:
                rule_for(name).not_null = not_null
        if mask & 2:
            unique = _constraint_strength(node.get('unique_strength'))
            if unique:
                rule_for(name).unique = unique
        written = constraint_expressions.get(name)
        strength = _constraint_strength(node.get('exp_strength'))
        if mask & 4 and written and strength:
            if read_qgis_expression(written[0], geometry=True, lookups=True, key_lookups=key_lookups, key_aggregates=key_aggregates, key_shape_tests=key_shape_tests, dates=True):
                rule_for(name).constraint_expression = FieldConstraintExpression(expression=written[0], strength=strength, description=written[1] or None)
            else:
                left_out.setdefault(name, []).append(FieldRuleLeftOut(rule='constraint', text=written[0], strength=strength))

    # A Range or a Date/Time with Allow NULL off is a required field, which also raises a Not null that only warns.
    for name in allow_null_off:
        rule_for(name).not_null = 'enforced'

    # A field absent from `<duplicatePolicies>`, or holding a key QGIS does not know, reads as `Duplicate`.
    for node in _children(direct_child(maplayer, 'duplicatePolicies'), 'policy'):
        name = node.get('field')
        policy = node.get('policy')
        if name and policy in ('DefaultValue', 'UnsetField'):
            rule_for(name).duplicate_policy = 'default' if policy == 'DefaultValue' else 'unset'

    for node in _children(direct_child(maplayer, 'editable'), 'field'):
        name = node.get('name')
        if name and node.get('editable') == '0':
            rule_for(name).read_only = True

    for name, reuse in _parse_reuse_last_value(maplayer).items():
        if reuse == 'on':
            rule_for(name).reuse_last_value = True
        if reuse == 'off':
            rule_for(name).reuse_last_value_off = True

    # QGIS works the Alias and Comment out for every field of the form, placed by a layout or generated.
    for name, properties in parse_data_defined_field_properties(maplayer).items():
        if 'alias' in properties:
            rule_for(name).alias_expression = properties['alias']
        if 'comment' in properties:
            rule_for(name).comment_expression = properties['comment']

    # QGIS reads the flag as a number, any but zero setting it.
    for node in _children(direct_child(maplayer, 'labelOnTop'), 'field'):
        name = node.get('name')
        flag = js_number(node.get('labelOnTop'))
        if name and _is_integer(flag) and flag != 0:
            rule_for(name).label_on_top = True

    return result


def _is_integer(value: float) -> bool:
    """`Number.isInteger`."""
    return is_finite(value) and value == int(value)


def _read_range_style(style: Optional[str]) -> str:
    """A Range widget's `Style`: QGIS draws a slider for `Slider`, a dial for `Dial` and a spin box for any other value or none."""
    if style == 'Slider':
        return 'slider'
    if style == 'Dial':
        return 'dial'
    return 'spin_box'


def _read_widget_options(
    edit_widget: Optional[Element],
    name: str,
    widget_type: str,
    rule_for: Any,
    allow_null_off: set[str],
) -> None:
    """
    A Checkbox, Range or Date/Time widget's config, read into the field's rule.
    An untouched widget writes an empty `<Option/>`, which reads as every
    default. Range's `AllowNull` and Date/Time's `allow_null` both default to
    true; a field with either off goes in `allow_null_off`.
    """
    options = _read_option_map(edit_widget) if edit_widget is not None else {}

    def number(key: str) -> Optional[float]:
        text = js_trim(options[key]) if key in options else ''
        if not text:
            return None
        value = js_number(text)
        return value if is_finite(value) else None

    if widget_type == 'CheckBox':
        checked_value = _read_trimmed_option(options, 'CheckedState')
        # Empty text beside a Checked state is a box that clears its field; two empty states are a widget nobody gave any.
        clears = checked_value is not None and options.get('UncheckedState') == ''
        rule_for(name).checkbox = FieldCheckbox(
            checked_value=checked_value,
            unchecked_value='' if clears else _read_trimmed_option(options, 'UncheckedState'),
            show_stored_value=options.get('TextDisplayMethod') == '1',
            allow_null=_read_flag(options, 'AllowNullState', False),
        )
        return
    if widget_type == 'Range':
        field_range: dict[str, Any] = {}
        for key, member in (('Min', 'min'), ('Max', 'max'), ('Step', 'step')):
            value = number(key)
            if value is not None:
                field_range[member] = value
        precision = number('Precision')
        if precision is not None and _is_integer(precision) and precision >= 0:
            field_range['precision'] = precision
        suffix = options.get('Suffix')
        if suffix:
            field_range['suffix'] = suffix
        field_range['style'] = _read_range_style(options.get('Style'))
        rule_for(name).range = field_range
        if not _read_flag(options, 'AllowNull', True):
            allow_null_off.add(name)
        return
    # A date or date-time field ignores `field_format`, which this reader cannot tell here. ISO 8601 and the default for a date write nothing.
    date_format = js_trim(options['field_format']) if 'field_format' in options else ''
    if date_format and date_format != 'yyyy-MM-dd' and not _read_flag(options, 'field_iso_format', False):
        rule_for(name).date_format = date_format
    # The pattern QGIS shows the value in, QGIS's default for the field's type included, as Vectoria decided on 2026-12-08.
    display_format = js_trim(options['display_format']) if 'display_format' in options else ''
    if display_format:
        rule_for(name).display_format = display_format
    if not _read_flag(options, 'calendar_popup', True):
        rule_for(name).calendar_popup = False
    if not _read_flag(options, 'allow_null', True):
        allow_null_off.add(name)


def _constraint_strength(strength: Optional[str]) -> Optional[str]:
    """A constraint's strength: 1, or absent, is hard; 2 is soft; 0 or anything else is not set."""
    value = '1' if strength is None else strength
    return 'enforced' if value == '1' else 'warn' if value == '2' else None


def _parse_reuse_last_value(maplayer: Element) -> dict[str, str]:
    """
    Each field's reuse policy, from either of QGIS's two forms: `on`, `off`
    (allowed but off until someone turns it on) or `none`. An older project's
    `<reuseLastValue>` is read first, any non-zero number as `on` and zero as
    `none`, and `<reuseLastValuePolicy>` wins, `AllowedDefaultOn` as `on`,
    `AllowedDefaultOff` as `off` and any other key as `none`.
    """
    reuse: dict[str, str] = {}
    for node in _children(direct_child(maplayer, 'reuseLastValue'), 'field'):
        name = node.get('name')
        flag = js_number(node.get('reuseLastValue'))
        if name:
            reuse[name] = 'on' if _is_integer(flag) and flag != 0 else 'none'
    for node in _children(direct_child(maplayer, 'reuseLastValuePolicy'), 'field'):
        name = node.get('name')
        policy = node.get('reuseLastValuePolicy')
        if name:
            reuse[name] = 'on' if policy == 'AllowedDefaultOn' else 'off' if policy == 'AllowedDefaultOff' else 'none'
    return reuse


def _parse_default_expression(expression: str, on_update: bool) -> Optional[FieldDefaultValue]:
    """
    A default-value expression an application can fill: one of
    `_NOW_EXPRESSIONS`, `uuid()` or `$uuid` with an optional format, or a lone
    literal. Anything else, such as a field reference, a variable or a
    calculation, is None. `uuid()` takes `format` and `version` by position or
    by name; a version other than 4 is None.
    """
    if _SPACES.sub('', expression).lower() in _NOW_EXPRESSIONS:
        return FieldDefaultValue(kind='now', on_update=on_update)
    tokens = _tokenize_expression(expression)
    if tokens is None:
        return None
    literal = _read_literal(tokens, 0)
    if literal is not None and literal[1] == len(tokens):
        return FieldDefaultValue(kind='fixed', value=literal[0], on_update=on_update)
    uuid_format = _read_uuid_call(tokens)
    return FieldDefaultValue(kind='uuid', format=uuid_format, on_update=on_update) if uuid_format else None


# One token of a literal or a `uuid()` call: its type, `string`, `number`, `name`, `named` (a name followed by `:=`) or `punct`, and its value.
_Token = tuple[str, Any]

# JavaScript's `.` outside Unicode mode: anything but a line terminator.
_NOT_LINE_TERMINATOR = '[^\\n\\r\\u2028\\u2029]'

# The tokens `parseLayers.ts`'s own `tokenizeExpression` reads, apart from `qgisExpression.ts`'s: spaces, a string, a number, a name with
# an optional `:=` after it, and `(`, `)`, `,` and `-`.
_DEFAULT_TOKEN = re.compile(
    f'[{JS_SPACE}]+'
    f"|'((?:''|\\\\{_NOT_LINE_TERMINATOR}|[^'\\\\])*)'"
    '|([0-9]*(?:\\.[0-9]+(?:[eE][-+]?[0-9]+)?|[eE][-+]?[0-9]+)|[0-9]+)'
    f'|([A-Za-z_\\x80-\\U0010FFFF$][A-Za-z0-9_\\x80-\\U0010FFFF]*)([{JS_SPACE}]*:=[{JS_SPACE}]*)?'
    '|([(),-])'
)


def _tokenize_expression(expression: str) -> Optional[list[_Token]]:
    """
    Splits an expression into the tokens a literal or a `uuid()` call is made
    of, following QGIS's lexer, which ignores case. None where the expression
    holds anything else, such as an operator, a quoted field name or a comment.
    This is `parseLayers.ts`'s own small tokenizer, not `qgis_expression.py`'s.
    """
    tokens: list[_Token] = []
    position = 0
    while position < len(expression):
        match = _DEFAULT_TOKEN.match(expression, position)
        if match is None:
            return None
        position = match.end()
        text, number, name, named, punct = match.groups()
        if text is not None:
            tokens.append(('string', unescape_string_literal(text)))
        elif number is not None:
            tokens.append(('number', js_number(number)))
        elif name is not None:
            tokens.append(('named' if named else 'name', name.lower()))
        elif punct is not None:
            tokens.append(('punct', punct))
    return tokens


def _read_literal(tokens: list[_Token], index: int) -> Optional[tuple[FieldFixedValue, int]]:
    """The literal starting at `index`, a string, a number with or without a minus, `TRUE`, `FALSE` or `NULL`, and the index after it."""
    token = tokens[index] if index < len(tokens) else None
    after = tokens[index + 1] if index + 1 < len(tokens) else None
    if token == ('punct', '-') and after is not None and after[0] == 'number':
        return -after[1], index + 2
    if token is not None and token[0] in ('string', 'number'):
        return token[1], index + 1
    if token is None or token[0] != 'name':
        return None
    literals: dict[str, FieldFixedValue] = {'true': True, 'false': False, 'null': None}
    return (literals[token[1]], index + 1) if token[1] in literals else None


def _read_uuid_call(tokens: list[_Token]) -> Optional[str]:
    """The format of a whole-expression `uuid()` or `$uuid`, or None where the expression is not one."""
    if not tokens or tokens[0][0] != 'name':
        return None
    head = tokens[0][1]
    if head == '$uuid':
        return 'with_braces' if len(tokens) == 1 else None
    if head != 'uuid' or len(tokens) < 2 or tokens[1] != ('punct', '('):
        return None
    if tokens[-1] != ('punct', ')'):
        return None

    args: dict[str, FieldFixedValue] = {}
    positions = ('format', 'version')
    index = 2
    position = 0
    while index < len(tokens) - 1:
        if position > 0:
            if tokens[index] != ('punct', ','):
                return None
            index += 1
        token = tokens[index] if index < len(tokens) else None
        parameter = positions[position] if position < len(positions) else None
        if token is not None and token[0] == 'named':
            if token[1] not in positions:
                return None
            parameter = token[1]
            index += 1
        literal = _read_literal(tokens, index)
        if parameter is None or literal is None or parameter in args:
            return None
        args[parameter] = literal[0]
        index = literal[1]
        position += 1

    if 'version' in args and not _is_number(args['version'], 4):
        return None
    if 'format' not in args:
        return 'with_braces'
    if not isinstance(args['format'], str):
        return None
    chosen = args['format'].lower()
    return 'without_braces' if chosen == 'withoutbraces' else 'id128' if chosen == 'id128' else 'with_braces'


def _is_number(value: FieldFixedValue, number: int) -> bool:
    """`value === number`, where Python would also take `True` as 1."""
    return isinstance(value, (int, float)) and not isinstance(value, bool) and value == number


def _parse_field_comments(maplayer: Element) -> dict[str, str]:
    """
    Each field's custom comment, from the Attributes Form's Comment, which QGIS
    4.2 and later saves as `<customComments><customComment field value/>`, a
    direct child of `<maplayer>`. A blank comment, which hides the comment the
    field's data gives, is kept as an empty string, and where two entries name
    a field, the later stands.
    """
    out: dict[str, str] = {}
    for node in _children(direct_child(maplayer, 'customComments'), 'customComment'):
        field = node.get('field')
        if not field:
            continue
        out[field] = js_trim(node.get('value') or '')
    return out


# The start of the name of a layer variable that sets a field's icon, `quac_icon_species`, and the names of the variables that set the
# layer's own icon and hold the message shown once a feature is added.
_FIELD_ICON_VARIABLE_PREFIX = 'quac_icon_'
_LAYER_ICON_VARIABLE = 'quac_icon'
_ADDED_MESSAGE_VARIABLE = 'quac_added_message'


def _parse_field_icons(maplayer: Element) -> dict[str, str]:
    """
    The icon each field's `quac_icon_<field>` variable names, as an address
    (`resolve_field_icon_address`). QGIS keeps a layer's variables as two lists
    of the same length in its custom properties, `variableNames` and
    `variableValues`. A variable whose value names no icon is left out.
    """
    icons: dict[str, str] = {}
    for field, value in _read_field_variables(maplayer, _FIELD_ICON_VARIABLE_PREFIX):
        address = resolve_field_icon_address(value)
        if address:
            icons[field] = address
    return icons


# The start of the name of a layer variable that chooses a field's control: `quac_control_condition`.
_FIELD_CONTROL_VARIABLE_PREFIX = 'quac_control_'


def _parse_field_controls(maplayer: Element) -> dict[str, str]:
    """
    The control each field's `quac_control_<field>` variable asks for,
    `buttons`, `dropdown` or `suggestions`, compared without regard to case or
    surrounding spaces. A value that names no control is left out.
    """
    controls: dict[str, str] = {}
    for field, value in _read_field_variables(maplayer, _FIELD_CONTROL_VARIABLE_PREFIX):
        control = js_trim(value).lower()
        if control in ('buttons', 'dropdown', 'suggestions'):
            controls[field] = control
    return controls


# The start of the name of a layer variable that names the stored value meaning a field holds no value: `quac_no_data_height`.
_FIELD_NO_DATA_VARIABLE_PREFIX = 'quac_no_data_'


def _parse_field_no_data(maplayer: Element) -> dict[str, str]:
    """
    The value each field's `quac_no_data_<field>` variable names, as
    text without its surrounding spaces. A blank one is left out.
    """
    values: dict[str, str] = {}
    for field, value in _read_field_variables(maplayer, _FIELD_NO_DATA_VARIABLE_PREFIX):
        text = js_trim(value)
        if text:
            values[field] = text
    return values


def _read_layer_variable(maplayer: Element, variable: str) -> Optional[str]:
    """The value of the layer variable of this name; None where the layer has none."""
    properties = direct_child(maplayer, 'customproperties')
    if properties is None:
        return None
    names = read_custom_property_list(properties, 'variableNames')
    values = read_custom_property_list(properties, 'variableValues')
    index = names.index(variable) if variable in names else -1
    return None if index == -1 or index >= len(values) else values[index]


def _parse_layer_icon(maplayer: Element) -> Optional[str]:
    """The icon the layer's `quac_icon` variable names, as an address; None where it has none or it names no icon."""
    value = _read_layer_variable(maplayer, _LAYER_ICON_VARIABLE)
    return None if value is None else resolve_field_icon_address(value)


def _parse_virtual_fields(maplayer: Element) -> list[VirtualField]:
    """
    A layer's virtual fields from its own `<expressionfields>`, in the order
    QGIS saved them, as `QgsExpressionFieldBuffer::writeXml` writes them:
    `name`, `expression`, `type`, a `QMetaType` number, `typeName`, and
    `length` and `precision`, read as `QString::toInt` reads them, 0 for
    anything but a whole number. QGIS holds a virtual field's value rounded to
    `precision` places and text cut to `length` characters, each where it is
    above 0 (`QgsField::convertCompatible`). The expression is kept as
    written, spaces around it trimmed, and none of it is checked. A field with no name or a blank expression is left out, and a
    name given twice keeps its first.
    """
    fields: list[VirtualField] = []
    seen: set[str] = set()
    for node in _children(direct_child(maplayer, 'expressionfields'), 'field'):
        name = node.get('name')
        expression = js_trim(node.get('expression') or '')
        if not name or not expression or name in seen:
            continue
        seen.add(name)
        written = node.get('type')
        number = js_number(written) if written is not None and js_trim(written) else None
        fields.append(VirtualField(
            name=name,
            expression=expression,
            type=int(number) if number is not None and _is_integer(number) else None,
            type_name=node.get('typeName') or '',
            length=_read_qt_int(node.get('length')),
            precision=_read_qt_int(node.get('precision')),
        ))
    return fields


_QT_INT = re.compile(r'[+-]?[0-9]+', re.ASCII)


def _read_qt_int(value: Optional[str]) -> int:
    """An attribute read as `QString::toInt` reads it: a whole number, spaces around it ignored, and 0 for anything else or none."""
    text = js_trim(value or '')
    if not _QT_INT.fullmatch(text):
        return 0
    number = int(text)
    return number if abs(number) <= 2147483647 else 0


# `Qgis::AttributeActionType::OpenUrl`, as `<actionsetting type>` saves it.
_OPEN_URL_ACTION_TYPE = '5'


def _parse_actions(maplayer: Element) -> list[LayerAction]:
    """
    A layer's Open URL actions from its own `<attributeactions>`, in the order
    QGIS saved them, as `QgsAction::writeXml` writes them: `name` is the
    action's description and `action` its address, text holding QGIS
    expressions between `[%` and `%]`, kept as written, unfilled and
    unchecked. Any other type of action is left out, and so is one with a
    blank name or address. `id`, `shortTitle` and `icon` are kept as written,
    None where blank; the scopes are the `<actionScope>` ids in the order saved, a
    blank one or one given twice left out, and `Canvas`, `Field` and `Feature`
    where none is saved, as `QgsAction::readXml` reads such an action; and the
    action is enabled only when editable where `isEnabledOnlyWhenEditable` is
    a whole number other than 0.
    """
    actions: list[LayerAction] = []
    for node in _children(direct_child(maplayer, 'attributeactions'), 'actionsetting'):
        action_type = node.get('type')
        if action_type is None or js_trim(action_type) != _OPEN_URL_ACTION_TYPE:
            continue
        name = js_trim(node.get('name') or '')
        address = js_trim(node.get('action') or '')
        if not name or not address:
            continue
        short_name = node.get('shortTitle') or ''
        icon = node.get('icon') or ''
        actions.append(LayerAction(
            name=name,
            address=address,
            short_name=short_name if js_trim(short_name) else None,
            icon=icon if js_trim(icon) else None,
            scopes=_read_action_scopes(node),
            editable_only=_read_qt_int(node.get('isEnabledOnlyWhenEditable')) != 0,
            id=(node.get('id') or '') if js_trim(node.get('id') or '') else None,
        ))
    return actions


# The scopes `QgsAction::readXml` gives an action that saves no `<actionScope>`.
_DEFAULT_ACTION_SCOPES = ('Canvas', 'Field', 'Feature')


def _read_action_scopes(actionsetting: Element) -> tuple[str, ...]:
    nodes = _children(actionsetting, 'actionScope')
    if not nodes:
        return _DEFAULT_ACTION_SCOPES
    scopes: list[str] = []
    for node in nodes:
        scope = node.get('id') or ''
        if js_trim(scope) and scope not in scopes:
            scopes.append(scope)
    return tuple(scopes)


def _parse_map_tip(maplayer: Element) -> Optional[str]:
    """A vector layer's HTML Map Tip from `<mapTip>`, as written and unfilled.

    None where Enable Map Tips is off, which QGIS saves as an `enabled` other than `1`, where the template is
    blank, and for a layer that is not a vector layer. A missing `enabled` is on, as `QgsVectorLayer::readSymbology`
    reads it. This is the map tip of the layer's current style; another named style's own is not read.
    """
    if maplayer.get('type') != 'vector':
        return None
    node = direct_child(maplayer, 'mapTip')
    if node is None:
        return None
    template = text_content(node)
    if js_trim(template) == '':
        return None
    enabled = node.get('enabled')
    return template if enabled is None or js_trim(enabled) == '1' else None


def _parse_added_message(maplayer: Element) -> Optional[str]:
    """The message the layer's `quac_added_message` variable holds, as written; None where it has none or it is blank."""
    value = _read_layer_variable(maplayer, _ADDED_MESSAGE_VARIABLE)
    return None if value is None or js_trim(value) == '' else value


# The start of the name of every layer variable `_parse_layer_variables` reads.
_QUAC_LAYER_VARIABLE_PREFIX = 'quac_'
# The layer variables QUAC reads for a setting of its own, by name and by the start of a name a field's name follows.
_OWN_LAYER_VARIABLES = frozenset((_LAYER_ICON_VARIABLE, _ADDED_MESSAGE_VARIABLE))
_OWN_LAYER_VARIABLE_PREFIXES = (_FIELD_ICON_VARIABLE_PREFIX, _FIELD_CONTROL_VARIABLE_PREFIX, _FIELD_NO_DATA_VARIABLE_PREFIX)


def _parse_layer_variables(maplayer: Element) -> dict[str, str]:
    """
    The layer's variables whose names start with `quac_`, each value as the
    layer holds it, in the layer's order, as QGIS reads them: each name with the
    value at its place, stopping where the values run out, a name given twice
    taking its later value. Those QUAC reads for a setting of its own are left
    to their own readers: `quac_icon`, `quac_added_message`, and those starting
    `quac_icon_`, `quac_control_` or `quac_no_data_`.
    """
    properties = direct_child(maplayer, 'customproperties')
    variables: dict[str, str] = {}
    if properties is None:
        return variables
    names = read_custom_property_list(properties, 'variableNames')
    values = read_custom_property_list(properties, 'variableValues')
    for index, name in enumerate(names):
        if index >= len(values) or not name.startswith(_QUAC_LAYER_VARIABLE_PREFIX):
            continue
        if name in _OWN_LAYER_VARIABLES or name.startswith(_OWN_LAYER_VARIABLE_PREFIXES):
            continue
        variables[name] = values[index]
    return variables


def _read_field_variables(maplayer: Element, prefix: str) -> list[tuple[str, str]]:
    """Each of the layer's variables named `prefix` and a field's name, as that field's name and the variable's value."""
    properties = direct_child(maplayer, 'customproperties')
    if properties is None:
        return []
    names = read_custom_property_list(properties, 'variableNames')
    values = read_custom_property_list(properties, 'variableValues')
    return [
        (variable[len(prefix):], values[index])
        for index, variable in enumerate(names)
        if variable.startswith(prefix) and index < len(values) and variable[len(prefix):]
    ]


# The whitespace JavaScript's `\s` matches, as far as a project's text and a decoded image's opening bytes hold it.
_JS_SPACE = '\t\n\v\f\r \xa0\u1680\u2000-\u200a\u2028\u2029\u202f\u205f\u3000\ufeff'
_DATA_URL = re.compile(rf'^data:image/[A-Za-z0-9_+.-]+;base64,[A-Za-z0-9+/={_JS_SPACE}]+\Z')
_EMBEDDED = re.compile(rf'^base64:([A-Za-z0-9+/={_JS_SPACE}]+)\Z', re.IGNORECASE)
_SVG_OPENING = re.compile(rf'^[{_JS_SPACE}]*(?:<\?xml|<svg)')

# The image types an embedded legend image is read as, by the bytes it opens with.
_IMAGE_SIGNATURES = (
    ('image/png', lambda opening: opening.startswith('\x89PNG')),
    ('image/jpeg', lambda opening: opening.startswith('\xff\xd8\xff')),
    ('image/gif', lambda opening: opening.startswith('GIF8')),
    ('image/webp', lambda opening: opening.startswith('RIFF') and opening[8:12] == 'WEBP'),
    ('image/svg+xml', lambda opening: _SVG_OPENING.match(opening) is not None),
)


def _parse_legend_image(maplayer: Element) -> Optional[str]:
    """
    The layer's legend placeholder image where QGIS embeds it. **Embed File…**
    saves the file as `base64:` and its contents, with no type, so the type is
    read from the bytes the image opens with; a `data:` URL is kept as
    written. A file path or web address is not read: it names a file rather
    than holding one.
    """
    source = js_trim(maplayer.get('legendPlaceholderImage') or '')
    if _DATA_URL.match(source):
        return source
    match = _EMBEDDED.match(source)
    if match is None:
        return None
    data = re.sub(f'[{_JS_SPACE}]', '', match.group(1))
    opening = _atob(data[:24])
    if opening is None:
        return None
    image_type = next((name for name, matches in _IMAGE_SIGNATURES if matches(opening)), None)
    return f'data:{image_type};base64,{data}' if image_type else None


def _atob(text: str) -> Optional[str]:
    """`atob`: the forgiving base64 decoder's bytes, one character each, or None where it throws."""
    if len(text) % 4 == 0:
        text = text[:-2] if text.endswith('==') else text[:-1] if text.endswith('=') else text
    if len(text) % 4 == 1 or not re.fullmatch(r'[A-Za-z0-9+/]*', text):
        return None
    try:
        return base64.b64decode(text + '=' * (-len(text) % 4)).decode('latin-1')
    except (binascii.Error, ValueError):
        return None


def _parse_private(maplayer: Element) -> bool:
    """`<flags><Private>1</Private></flags>`, the **Private** column of Project Properties → Data Sources; false where absent."""
    flags = direct_child(maplayer, 'flags')
    if flags is None:
        return False
    private = direct_child(flags, 'Private')
    return private is not None and js_trim(text_content(private)) == '1'


_SINGLE_FIELD = re.compile(r'^"([^"]+)"$')


def _parse_display_field(maplayer: Element) -> Optional[str]:
    """The layer's Display Name, where it is a single field in double quotes."""
    text = direct_child_text(maplayer, 'previewExpression')
    if not text:
        return None
    match = _SINGLE_FIELD.match(text)
    return match.group(1) if match else None


def _parse_display_expression(maplayer: Element) -> Optional[str]:
    """The layer's Display Name, as written, where it is an expression other than a single field in double quotes."""
    text = direct_child_text(maplayer, 'previewExpression')
    return text if text and not _SINGLE_FIELD.match(text) else None


# The id of QGIS's Gap check, the one check whose configuration the Digitizing tab sets.
_GAP_CHECK = 'QgsGeometryGapCheck'
# A decimal number as Qt's `QString::toDouble` reads one QGIS wrote.
_DECIMAL = re.compile(r'[+-]?(\d+\.?\d*|\.\d+)([eE][+-]?\d+)?')
_WHOLE = re.compile(r'\+?\d+')


def _read_decimal(text: Optional[str]) -> float:
    """A decimal number as Qt reads one, surrounding spaces allowed; 0 where it is not one."""
    trimmed = js_trim(text or '')
    if not trimmed.isascii() or _DECIMAL.fullmatch(trimmed) is None:
        return 0
    value = js_number(trimmed)
    return value if is_finite(value) else 0


def _parse_geometry_options(maplayer: Element) -> Optional[LayerGeometryOptions]:
    """
    The layer's Digitizing tab, from `<geometryOptions>`, as `QgsGeometryOptions::readXml`
    reads it: a precision that is no number is 0 and one below 0 is none, only
    `removeDuplicateNodes="1"` removes them, and a check id is read once, a blank one not at all.
    None where the block is absent or every setting is QGIS's default.
    """
    block = direct_child(maplayer, 'geometryOptions')
    if block is None:
        return None
    precision_value = _read_decimal(block.get('geometryPrecision'))
    precision = precision_value if precision_value > 0 else None
    duplicates = js_trim(block.get('removeDuplicateNodes') or '')
    remove_duplicate_nodes = duplicates.isascii() and _WHOLE.fullmatch(duplicates) is not None and int(duplicates) == 1

    checks_block = direct_child(block, 'activeChecks')
    checks: list[str] = []
    if checks_block is not None and checks_block.get('type') in ('StringList', 'List'):
        for option in checks_block:
            check_id = js_trim(option.get('value') or '') if option.tag == 'Option' else ''
            if check_id and check_id not in checks:
                checks.append(check_id)

    allowed_gaps = _read_allowed_gaps(block) if _GAP_CHECK in checks else None
    if precision is None and not remove_duplicate_nodes and not checks:
        return None
    return LayerGeometryOptions(precision=precision, remove_duplicate_nodes=remove_duplicate_nodes, checks=checks, allowed_gaps=allowed_gaps)


def _read_allowed_gaps(block: Element) -> Optional[LayerAllowedGaps]:
    """The Gap check's Allowed Gaps, where `allowedGapsEnabled` is true and `allowedGapsLayer` names a layer; the buffer 0 where it is no number."""
    configuration = direct_child(block, 'checkConfiguration')
    if configuration is None or configuration.get('type') != 'Map':
        return None
    gap = next((option for option in configuration if option.tag == 'Option' and option.get('name') == _GAP_CHECK and option.get('type') == 'Map'), None)
    if gap is None:
        return None

    def option(name: str) -> Optional[Element]:
        return next((entry for entry in gap if entry.tag == 'Option' and entry.get('name') == name), None)

    enabled = option('allowedGapsEnabled')
    enabled_value = enabled.get('value') if enabled is not None else None
    if not (enabled_value == 'true' if enabled is not None and enabled.get('type') == 'bool' else is_true_value(enabled_value)):
        return None
    layer = option('allowedGapsLayer')
    layer_id = js_trim(layer.get('value') or '') if layer is not None else ''
    if not layer_id:
        return None
    buffer = option('allowedGapsBuffer')
    return LayerAllowedGaps(layer_id=layer_id, buffer=_read_decimal(buffer.get('value') if buffer is not None else None))


# QGIS's `Qgis::AttributeFormSuppression`, by its own order from zero: `Default` (0) reads as None, `On` (1) hides the form, `Off` (2) shows it.
_FORM_ON_ADD: tuple[Optional[str], ...] = (None, 'hide', 'show')


def _parse_form_on_add(maplayer: Element) -> Optional[str]:
    """`<featformsuppress>`: 'hide' for 1 (Hide Form on Add Feature), 'show' for 2 (Show Form on Add Feature); None for 0, an absent element or anything else."""
    text = direct_child_text(maplayer, 'featformsuppress')
    if text is None:
        return None
    text = js_trim(text)
    if not text.isascii() or not text.isdigit():
        return None
    index = int(text)
    return _FORM_ON_ADD[index] if index < len(_FORM_ON_ADD) else None


def _parse_queryable(maplayer: Element) -> bool:
    """`<flags><Identifiable>1</Identifiable></flags>`; true where the flags are absent."""
    flags = direct_child(maplayer, 'flags')
    if flags is None:
        return True
    identifiable = direct_child(flags, 'Identifiable')
    if identifiable is None:
        return True
    return js_trim(text_content(identifiable)) == '1'


def _parse_scale_range(maplayer: Element) -> Optional[LayerScaleRange]:
    """The scales the layer is drawn between, where `hasScaleBasedVisibilityFlag` is on. A value of 0 means no limit on that side."""
    if maplayer.get('hasScaleBasedVisibilityFlag') != '1':
        return None
    min_scale = _parse_scale_denominator(maplayer.get('minScale'))
    max_scale = _parse_scale_denominator(maplayer.get('maxScale'))
    if min_scale is None and max_scale is None:
        return None
    return LayerScaleRange(min_scale=min_scale, max_scale=max_scale)


def _parse_scale_denominator(text: Optional[str]) -> Optional[float]:
    value = js_number(text)
    return value if text and is_finite(value) and value > 0 else None


def _parse_opacity(maplayer: Element) -> float:
    """`<layerOpacity>`, or a raster renderer's `opacity`; 1 where absent or unreadable."""
    text = direct_child_text(maplayer, 'layerOpacity')
    if text is None:
        renderer = next(iter(children_of_kind(maplayer, 'pipe', 'rasterrenderer')), None)
        text = renderer.get('opacity') if renderer is not None else None
    if not text:
        return 1
    value = js_number(text)
    return whole(max(0, min(1, value))) if is_finite(value) else 1


def _read_number(parent: Element, tag: str) -> Optional[float]:
    node = first_descendant(parent, tag)
    text = js_trim(text_content(node)) if node is not None else ''
    if not text:
        return None
    value = js_number(text)
    return value if is_finite(value) else None
