"""Mirrors `packages/quac/src/generate/stacCatalogue.ts`, as far as a QGIS project's catalogue needs.

`generate_stac_catalogue` is the project file's catalogue, which the server
route starts from and the QGIS Desktop part writes (`quac/publish.py`): each
layer's settings, its fields' and form's settings in `table:columns`, its data
asset and its web map link, as `qgsLayerToNormalized` writes them, with a file layer's relative path or online address, a WFS layer's
GetFeature request or an ArcGIS layer's query, as `buildAssets` writes it, and a
WMS, WMTS or XYZ layer's web-map-links link, or for an XYZ template addressed by
`{quadkey}` its data asset. It writes no style asset and no `via` link to the
project. The server route keeps only the fields it declares, replaces the
links and replaces or drops the data asset, so a served catalogue never names
a data file or another service.
"""

from __future__ import annotations

import math
import re
from dataclasses import replace
from typing import Any, Optional, Union


from ..js_compat import JS_SPACE, js_trim
from ..model.qgs_project import (
    BoundingBox,
    EditLock,
    FieldAttachment,
    FieldConstraintExpression,
    FieldDefaultValue,
    FieldEditRule,
    FieldFixedValue,
    FieldRelationReference,
    FieldRuleLeftOut,
    FieldValueMapEntry,
    FieldValueRelation,
    FormLayoutItem,
    LayerAction,
    LayerContact,
    LayerEntry,
    LayerGeometryOptions,
    LayerFormLayout,
    LayerGroup,
    LayerTreeNode,
    PresetFilter,
    ProjectMeasurement,
    QgsProject,
    QgsRelation,
    ServerHiddenFields,
    VirtualField,
    WfsTransactionLayers,
    WmsPublishing,
)
from ..model.stac_href import encode_asset_path
from ..model.stac_projection import PROJ_CODE
from ..model.stac_wms import WEB_MAP_LINKS_EXTENSION, build_wms_link
from ..model.stac_wmts import build_wmts_link
from ..model.stac_xyz import build_xyz_link
from ..parse.geometry_siblings import find_geometry_siblings, read_sibling_shapes, sibling_collection_id
from ..parse.parse_brand_colour import brand_color_of
from ..parse.project_notes import find_relation_reference_relation, find_value_relation_lookup, is_filter_in_project, is_relation_in_project
from ..util.spdx_license_ids import SPDX_LICENSE_IDS
from ..util.catalogue_file_formats import CSV_MEDIA_TYPE, PROJECT_DATA_ROLES, declared_media_type_for_file, is_layer_file_of_format
from .arcgis_stac_catalogue import arcgis_query_asset
from .normalized_project import (
    QUAC_MEASUREMENT_FIELD,
    QUAC_VARIABLES_FIELD,
    CollectionFilter,
    CollectionRelation,
    CollectionRelationField,
    NormalizedGroup,
    NormalizedLayer,
    NormalizedNode,
    NormalizedProject,
    QgisServerNames,
    generate_stac_from_normalized,
    slugify,
    union_bboxes,
    with_field_size,
)
from .wfs_stac_catalogue import wfs_get_feature_asset
from .wms_stac_catalogue import map_qt_type_to_stac_table_type

# The keys a data asset takes for the shapes its Collection holds, the GeoPackage table it reads, its Delimited Text options and its feature filter.
QUAC_GEOMETRY_FILTER = 'quac:geometry_filter'
QUAC_LAYER_NAME = 'quac:layer_name'
QUAC_DELIMITED_TEXT = 'quac:delimited_text'
QUAC_FEATURE_FILTER = 'quac:feature_filter'
QUAC_PRINT_LAYOUTS_FIELD = 'quac:print_layouts'
# The colour the project names as its brand, on the top-level Catalog, as `#rrggbb`.
QUAC_BRAND_COLOR_FIELD = 'quac:brand_color'
# The key an `icon` link takes for the theme its image is for: `dark` for the logo shown in a dark theme.
QUAC_THEME_FIELD = 'quac:theme'
# The project variables naming the map's logo, and the logo shown in a dark theme.
LOGO_VARIABLE = 'quac_logo'
LOGO_DARK_VARIABLE = 'quac_logo_dark'
# The top-level Catalog's field listing the logo variables that write no `icon` link, and why.
QUAC_LOGO_LEFT_OUT_FIELD = 'quac:logo_left_out'
# The start of the name of every variable `quac:variables` holds.
QUAC_VARIABLE_PREFIX = 'quac_'
# The logo files a catalogue links, by extension, with the media type of each.
LOGO_MEDIA_TYPES = {'svg': 'image/svg+xml', 'png': 'image/png', 'jpg': 'image/jpeg', 'jpeg': 'image/jpeg', 'webp': 'image/webp'}

# The key a style asset takes for the field its renderer classifies by, when that renderer is a categorised one.
QUAC_CATEGORISED_FIELD = 'quac:categorised_field'

# The source kinds that are images: a layer of one has no features to edit.
_IMAGE_KINDS = ('wms', 'wmts', 'xyz')


def generate_stac_catalogue(
    project: QgsProject,
    layer_wgs84_extents: Optional[dict[str, BoundingBox]] = None,
    initial_view: Optional[BoundingBox] = None,
) -> dict[str, Any]:
    """
    The catalogue a project file gives. `layer_wgs84_extents` is the WGS84 box
    of a layer whose project saves no `<wgs84extent>`, by layer id, as the
    JavaScript's `layerWgs84Extents` is, and `initial_view` the project's map
    canvas extent (`QgsProject.map_extent`) already in WGS84, as its
    `initialView` is: this package holds no reprojection, so the caller
    converts both.

    A layer or group the project leaves out of WMS (**Exclude layers**) is left
    out: the catalogue is built as if the project did not hold it, so a
    relation, Value Relation, filter or initial active layer naming it is
    dropped too (`wms_excluded_layer_ids`).
    """
    return generate_stac_from_normalized(_qgs_project_to_normalized(_without_wms_excluded_layers(project), layer_wgs84_extents or {}, initial_view))


class _LayerContext:
    def __init__(self, project: QgsProject, siblings_by_id: dict[str, list[LayerEntry]], layer_wgs84_extents: dict[str, BoundingBox]) -> None:
        layers_by_id = {layer.id: layer for layer in project.layers}
        self.siblings_by_id = siblings_by_id
        self.layer_wgs84_extents = layer_wgs84_extents
        self.wfs_transaction_layers = project.wfs_transaction_layers
        self.wms_publishing = project.wms_publishing
        # The project's area and distance units, written onto every layer's Collection.
        self.measurement = project.measurement
        self.value_relations_by_layer_id = _collect_value_relations_by_layer_id(project.layers, siblings_by_id)
        self.relation_references_by_layer_id = _collect_relation_references_by_layer_id(project.layers, project.relations, layers_by_id)
        self.relations_by_child_layer_id = _collect_relations_by_child_layer_id(project.relations, layers_by_id, siblings_by_id)
        # The relations the catalogue carries, by id: those whose two layers the project holds.
        self.carried_relations = {relation.id: relation for relation in project.relations if is_relation_in_project(relation, layers_by_id)}
        # The filters the project sets up, by the id of the Collection each goes onto.
        self.filters_by_collection_id = _collect_filters_by_collection_id(project.mergin_filters, layers_by_id, siblings_by_id)
        # The project's own keywords and contacts, which a layer with none of its own takes.
        self.project_keywords = project.metadata.keywords
        self.project_contacts = project.metadata.contacts
        self._layers_by_id = layers_by_id

    def collection_id_of_layer(self, layer_id: str) -> Optional[str]:
        """The id of the Collection a project layer is written as, or None where the project has no such layer."""
        return sibling_collection_id(self.siblings_by_id, layer_id) if layer_id in self._layers_by_id else None


def _qgs_project_to_normalized(project: QgsProject, layer_wgs84_extents: dict[str, BoundingBox], initial_view: Optional[BoundingBox]) -> NormalizedProject:
    layers_by_id = {layer.id: layer for layer in project.layers}
    context = _LayerContext(project, find_geometry_siblings(project), layer_wgs84_extents)
    nodes = _walk_qgs_group(project.layer_tree, layers_by_id, context)

    # A layer the layers panel does not list comes after every listed one, in the order the project file holds it.
    listed: set[str] = set()

    def collect_listed(group: LayerGroup) -> None:
        for child in group.children:
            if isinstance(child, LayerGroup):
                collect_listed(child)
            else:
                listed.add(child.layer_id)

    collect_listed(project.layer_tree)
    for layer in project.layers:
        if layer.id in listed:
            continue
        node = _layer_to_normalized(layer, context)
        if node is not None:
            nodes.append(node)

    logo_links, logos_left_out = _project_logos(project.variables)
    title = project.title
    return NormalizedProject(
        id=slugify(title or 'qgs-project') or 'qgs-project',
        title=title,
        description=project.metadata.abstract if project.metadata.abstract is not None else qgis_placeholder_description('project', title),
        bbox=union_bboxes([effective_wgs84_bbox(layer, layer_wgs84_extents) for layer in project.layers]),
        initial_view=initial_view,
        active_collection_id=sibling_collection_id(context.siblings_by_id, project.initial_active_layer_id)
        if project.initial_active_layer_id and project.initial_active_layer_id in layers_by_id
        else None,
        nodes=nodes,
        vendor_fields=_project_vendor_fields(project, logos_left_out),
        links=logo_links,
        # The author only where the project asks for it to be named (`publish_author`).
        providers=[{'name': project.metadata.author, 'roles': ['producer']}] if project.metadata.author and project.metadata.publish_author else [],
    )


def _project_vendor_fields(project: QgsProject, logos_left_out: list[dict[str, str]]) -> dict[str, Any]:
    """The top-level Catalog's fields the project sets: its print layouts, its Brand colour, the logos it leaves out and its `quac_` variables."""
    fields: dict[str, Any] = {}
    if project.print_layouts:
        fields[QUAC_PRINT_LAYOUTS_FIELD] = [{'name': layout.name, 'template': layout.template} for layout in project.print_layouts]
    brand_color = brand_color_of(project.brand_colour)
    if brand_color:
        fields[QUAC_BRAND_COLOR_FIELD] = brand_color
    if logos_left_out:
        fields[QUAC_LOGO_LEFT_OUT_FIELD] = logos_left_out
    variables = _published_variables(project.variables)
    if variables:
        fields[QUAC_VARIABLES_FIELD] = variables
    return fields


def _published_variables(variables: dict[str, str]) -> dict[str, str]:
    """
    The project variables `quac:variables` holds: each whose name starts with
    `quac_`, other than `quac_logo` and `quac_logo_dark`, with its value as the
    project holds it, in the project's order. Every other variable is left out.
    """
    return {name: value for name, value in variables.items() if name.startswith(QUAC_VARIABLE_PREFIX) and name not in (LOGO_VARIABLE, LOGO_DARK_VARIABLE)}


def _collect_filters_by_collection_id(
    filters: list[PresetFilter],
    layers_by_id: dict[str, LayerEntry],
    siblings_by_id: dict[str, list[LayerEntry]],
) -> dict[str, list[CollectionFilter]]:
    """
    Sorts a project's filters by the Collection each goes onto: its layer's,
    the first sibling's for a layer QGIS split by shape. A filter whose layer
    is not in the project, or does not have its field, goes nowhere.
    """
    by_collection_id: dict[str, list[CollectionFilter]] = {}
    for preset in filters:
        if not is_filter_in_project(preset, layers_by_id):
            continue
        by_collection_id.setdefault(sibling_collection_id(siblings_by_id, preset.layer_id), []).append(CollectionFilter(field=preset.field, name=preset.name))
    return by_collection_id


def _carried_form_items(items: list[FormLayoutItem], actions: list[LayerAction], relations: dict[str, QgsRelation]) -> list[FormLayoutItem]:
    """
    A layer's form items as the catalogue carries them, as `carriedFormItems`
    does: a relation editor where the catalogue carries its relation, labelled
    with the relation's name where QGIS shows that, and an action button where
    the layer's `quac:actions` carries its action, naming the action's `id` as
    written, the UUIDs compared with their braces and case set aside.
    """
    carried: list[FormLayoutItem] = []
    for item in items:
        if item.type == 'relation':
            relation = relations.get(item.relation)
            if relation is None:
                continue
            label = relation.name if item.label_from_relation and relation.name else item.label
            carried.append(replace(item, label=label, label_from_relation=False))
        elif item.type == 'action':
            action = next((entry for entry in actions if entry.id is not None and _uuid_key(entry.id) == _uuid_key(item.action)), None)
            if action is not None and action.id is not None:
                carried.append(replace(item, action=action.id))
        else:
            carried.append(item)
    return carried


def _uuid_key(text: str) -> str:
    """A UUID's text as `QUuid` reads it, with its braces and case set aside."""
    key = js_trim(text)
    if len(key) >= 2 and key.startswith('{') and key.endswith('}'):
        key = key[1:-1]
    return key.lower()


def _collect_relations_by_child_layer_id(
    relations: list[QgsRelation],
    layers_by_id: dict[str, LayerEntry],
    siblings_by_id: dict[str, list[LayerEntry]],
) -> dict[str, list[CollectionRelation]]:
    """
    Groups the project's relations under the child layer each one hangs off a
    parent, which is the layer whose Collection has them. A relation naming a
    layer the project does not hold is dropped: it would point at a Collection
    this catalogue has no entry for.
    """
    by_child_layer_id: dict[str, list[CollectionRelation]] = {}
    for relation in relations:
        if not is_relation_in_project(relation, layers_by_id):
            continue
        by_child_layer_id.setdefault(sibling_collection_id(siblings_by_id, relation.child_layer_id), []).append(CollectionRelation(
            id=relation.id,
            name=relation.name,
            parent_collection_id=sibling_collection_id(siblings_by_id, relation.parent_layer_id),
            fields=[CollectionRelationField(parent=pair.parent_field, child=pair.child_field) for pair in relation.field_pairs],
            strength='composition' if _is_composition(relation.strength) else None,
        ))
    return by_child_layer_id


def _is_composition(strength: Optional[str]) -> bool:
    """
    Whether a relation's `strength` makes it a Composition. QGIS reads the
    attribute with `qgsEnumKeyToValue`, which takes the key `Composition` or its
    number, `1`, and reads anything else as an association
    (`QgsRelation::createFromXml`, `src/core/qgsrelation.cpp`).
    """
    return strength in ('Composition', '1')


def _walk_qgs_group(group: LayerGroup, layers_by_id: dict[str, LayerEntry], context: _LayerContext) -> list[NormalizedNode]:
    nodes: list[NormalizedNode] = []
    for node in group.children:
        if not isinstance(node, LayerGroup):
            layer = layers_by_id.get(node.layer_id)
            if layer is None:
                continue
            normalized = _layer_to_normalized(layer, context)
            if normalized is not None:
                nodes.append(normalized)
            continue
        siblings = _whole_group_siblings(node, context.siblings_by_id)
        if siblings is not None:
            nodes.append(_siblings_to_normalized(siblings, node.name, context))
            continue
        nodes.append(NormalizedGroup(
            id=slugify(node.name) or 'group',
            title=node.name,
            description=qgis_placeholder_description('group', node.name),
            mutually_exclusive=node.mutually_exclusive,
            children=_walk_qgs_group(node, layers_by_id, context),
        ))
    return nodes


def _whole_group_siblings(group: LayerGroup, siblings_by_id: dict[str, list[LayerEntry]]) -> Optional[list[LayerEntry]]:
    """The set of geometry siblings that is the whole of `group`'s contents, or None."""
    first = group.children[0] if group.children else None
    siblings = siblings_by_id.get(first.layer_id) if first is not None and not isinstance(first, LayerGroup) else None
    if not siblings or len(group.children) != len(siblings):
        return None
    sibling_ids = {sibling.id for sibling in siblings}
    whole_group = all(not isinstance(child, LayerGroup) and child.layer_id in sibling_ids for child in group.children)
    return siblings if whole_group else None


def _layer_to_normalized(layer: LayerEntry, context: _LayerContext) -> Optional[NormalizedLayer]:
    """A layer's Collection: its own, or for a geometry sibling the set's, which its first sibling stands for."""
    siblings = context.siblings_by_id.get(layer.id)
    if not siblings:
        return _qgs_layer_to_normalized(layer, context, _geometry_filter_of(layer))
    return _siblings_to_normalized(siblings, layer.name, context) if siblings[0] is layer else None


def _siblings_to_normalized(siblings: list[LayerEntry], title: str, context: _LayerContext) -> NormalizedLayer:
    """
    One Collection for layers QGIS split out of one file by shape: the first
    sibling's settings, every sibling's extent, and a data asset keeping the
    siblings' shapes. With all three shapes it keeps none, so the layer reads
    the whole file. QGIS Server names each sibling separately, so the one
    Collection has no name of its own, and the server route does not serve it.
    """
    first = siblings[0]
    shapes = read_sibling_shapes(siblings)
    wkb_types = [layer.wkb_type for layer in siblings if layer.wkb_type]
    normalized = _qgs_layer_to_normalized(first, context, None if len(shapes) == 3 else shapes)
    normalized.title = title
    normalized.description = first.resource_metadata.abstract if first.resource_metadata.abstract is not None else qgis_placeholder_description('layer', title)
    normalized.bbox = union_bboxes([effective_wgs84_bbox(layer, context.layer_wgs84_extents) for layer in siblings])
    # A sibling that names no WKB type leaves the list unknown, so none is written.
    normalized.wkb_types = wkb_types if len(wkb_types) == len(siblings) else []
    normalized.qgis_server_names = None
    # Each layer's own, so the Collection says every shape it holds; a layer that names none leaves the first layer's alone.
    geometry_types = [layer.geometry_type for layer in siblings if layer.geometry_type]
    if len(geometry_types) == len(siblings):
        normalized.geometry_types = geometry_types
    return normalized


def qgis_server_names_of(layer: LayerEntry, wms_publishing: Optional[WmsPublishing], wfs_transaction_layers: Optional[WfsTransactionLayers]) -> QgisServerNames:
    """
    The names QGIS Server would give the layer if it served the project. Its
    WMS name is its layer id where the project ticks **Use layer ids as
    names**, else its short name, else its name, and none where the project
    leaves it out of WMS. Its WFS type name, given only where the project
    publishes it for WFS, is its short name or else its name, with each space
    made `_` and each `:` and em dash made `-`.
    """
    own_name = layer.short_name or layer.name
    if wms_publishing is not None and layer.name in wms_publishing.restricted_layers:
        wms_name: Optional[str] = None
    elif wms_publishing is not None and wms_publishing.use_layer_ids:
        wms_name = layer.id
    else:
        wms_name = own_name
    wfs_published = wfs_transaction_layers is not None and layer.id in wfs_transaction_layers.published
    wfs_type_name = own_name.replace(' ', '_').replace(':', '-').replace('—', '-') if wfs_published else None
    return QgisServerNames(wms_name=wms_name or None, wfs_type_name=wfs_type_name or None)


def wms_excluded_layer_ids(project: QgsProject) -> set[str]:
    """
    The layers a project leaves out of WMS under **Exclude layers**
    (`WMSRestrictedLayers`): each layer whose name it lists, wherever the layer
    sits, and every layer inside a group whose name it lists. Neither route's
    catalogue holds them.
    """
    restricted = set(project.wms_publishing.restricted_layers if project.wms_publishing else [])
    excluded: set[str] = set()
    if not restricted:
        return excluded
    for layer in project.layers:
        if layer.name in restricted:
            excluded.add(layer.id)

    def walk(group: LayerGroup, in_excluded_group: bool) -> None:
        for node in group.children:
            if isinstance(node, LayerGroup):
                walk(node, in_excluded_group or node.name in restricted)
            elif in_excluded_group:
                excluded.add(node.layer_id)

    walk(project.layer_tree, False)
    return excluded


def _without_wms_excluded_layers(project: QgsProject) -> QgsProject:
    """The project less the layers and groups it leaves out of WMS (`wms_excluded_layer_ids`)."""
    excluded = wms_excluded_layer_ids(project)
    if not excluded:
        return project
    restricted = set(project.wms_publishing.restricted_layers if project.wms_publishing else [])

    def prune(group: LayerGroup) -> LayerGroup:
        children: list[LayerTreeNode] = []
        for node in group.children:
            if isinstance(node, LayerGroup):
                if node.name not in restricted:
                    children.append(prune(node))
            elif node.layer_id not in excluded:
                children.append(node)
        return replace(group, children=children)

    return replace(project, layers=[layer for layer in project.layers if layer.id not in excluded], layer_tree=prune(project.layer_tree))


def _geometry_filter_of(layer: LayerEntry) -> Optional[list[str]]:
    shapes = read_sibling_shapes([layer])
    return shapes or None


def _qgs_layer_to_normalized(layer: LayerEntry, context: _LayerContext, geometry_filter: Optional[list[str]]) -> NormalizedLayer:
    """A layer's Collection. `geometry_filter` is the shapes its data asset keeps: its own `|geometrytype=` (`_geometry_filter_of`), or a set of siblings'."""
    metadata = layer.resource_metadata
    source = layer.data_source
    web_map_link = (
        build_wms_link(source) if source.kind == 'wms'
        else build_wmts_link(source) if source.kind == 'wmts'
        else build_xyz_link(source.url or '', source.tiles or 'image') if source.kind == 'xyz'
        else None
    )
    license_value, license_link, license_text = stac_license(metadata.license)
    return NormalizedLayer(
        id=layer.id,
        title=layer.name,
        description=metadata.abstract if metadata.abstract is not None else qgis_placeholder_description('layer', layer.name),
        bbox=effective_wgs84_bbox(layer, context.layer_wgs84_extents),
        geometry_type=layer.geometry_type,
        wkb_types=[layer.wkb_type] if layer.wkb_type else [],
        qgis_server_names=qgis_server_names_of(layer, context.wms_publishing, context.wfs_transaction_layers),
        table_columns=_derive_table_columns(
            layer.field_names,
            layer.field_aliases,
            layer.field_value_maps,
            layer.field_attachments,
            layer.field_edit_rules,
            context.value_relations_by_layer_id.get(layer.id, {}),
            layer.form_layout,
            layer.field_icons,
            layer.field_controls,
            layer.field_no_data,
            layer.field_comments,
            layer.server_hidden_fields,
            _field_rules_left_out_of(layer, context.value_relations_by_layer_id.get(layer.id, {}), context.relation_references_by_layer_id.get(layer.id, {})),
            context.relation_references_by_layer_id.get(layer.id, {}),
            layer.virtual_fields,
        ),
        form_order=[field.name for field in layer.form_layout.fields] if layer.form_layout is not None else None,
        form_items=_carried_form_items(layer.form_layout.items, layer.actions, context.carried_relations) if layer.form_layout is not None else [],
        license=license_value,
        license_text=license_text,
        temporal_interval=metadata.temporal_interval,
        display_field=layer.display_field,
        display_expression=layer.display_expression,
        visibility_checked=layer.is_visible,
        editable=False if layer.data_source.kind in _IMAGE_KINDS else layer.editable,
        identifiable=layer.queryable,
        scale_range=layer.scale_range,
        opacity=layer.opacity,
        related_to=context.relations_by_child_layer_id.get(layer.id, []),
        is_private=layer.is_private,
        legend_image=layer.legend_image,
        icon=layer.icon,
        added_message=layer.added_message,
        geometry_options=_geometry_options_to_json(layer.geometry_options, context),
        variables=layer.variables,
        form_on_add=layer.form_on_add,
        map_tip=layer.map_tip,
        actions=layer.actions,
        locks=_combine_locks(layer.locks, _wfs_transaction_locks(layer.id, context.wfs_transaction_layers)),
        filters=context.filters_by_collection_id.get(layer.id, []),
        vendor_fields=_build_vendor_fields(layer, context.measurement),
        assets=_build_assets(layer, geometry_filter),
        links=[link for link in (web_map_link, license_link) if link],
        extensions=[WEB_MAP_LINKS_EXTENSION] if web_map_link else [],
        # A layer's own keywords, or else the project's.
        keywords=list(metadata.keywords or context.project_keywords),
        providers=_build_layer_providers(layer, context.project_contacts),
    )


def _geometry_options_to_json(options: Optional[LayerGeometryOptions], context: _LayerContext) -> Optional[dict[str, Any]]:
    """
    A layer's Digitizing tab as `quac:geometry_options` stores it, each member only away from
    QGIS's default; the Allowed Gaps layer named by its Collection's id, and left out where the
    project has no such layer. None where nothing is left to write.
    """
    if options is None:
        return None
    json: dict[str, Any] = {}
    if options.precision is not None:
        json['precision'] = options.precision
    if options.remove_duplicate_nodes:
        json['remove_duplicate_nodes'] = True
    if options.checks:
        json['checks'] = list(options.checks)
    if options.allowed_gaps is not None:
        collection = context.collection_id_of_layer(options.allowed_gaps.layer_id)
        if collection is not None:
            json['allowed_gaps'] = {'collection': collection, 'buffer': options.allowed_gaps.buffer}
    return json or None


def _build_layer_providers(layer: LayerEntry, project_contacts: list[LayerContact]) -> list[dict[str, Any]]:
    """
    A layer's providers beyond the project-wide author: its `<attribution>`
    credit line as a `licensor`, then each contact identifying an
    organisation or a person, the layer's own where it has any and the
    project's where it has none. A contact whose Role is `distributor` is a
    `host`, with its email as `email`, the field Portolan reads for a host's
    maintainer address (PORTO-CORE-051); any other is a `producer`, with its
    email as a `mailto:` url.
    """
    providers: list[dict[str, Any]] = []
    if layer.attribution is not None:
        providers.append({'name': layer.attribution.text, 'roles': ['licensor'], **({'url': layer.attribution.href} if layer.attribution.href else {})})
    for contact in layer.resource_metadata.contacts or project_contacts:
        name = contact.organization or contact.name
        if not name:
            continue
        if _is_distributor(contact):
            providers.append({'name': name, 'roles': ['host'], **({'email': contact.email} if contact.email else {})})
        else:
            providers.append({'name': name, 'roles': ['producer'], **({'url': f'mailto:{contact.email}'} if contact.email else {})})
    return providers


def _is_distributor(contact: LayerContact) -> bool:
    """Whether a contact's Role is QGIS's `distributor`, the party that distributes the data, whatever its case."""
    return contact.role.lower() == 'distributor'


# A licence that is a web address: http or https, a host with no user name or password, and no space.
_LICENSE_ADDRESS = re.compile(f'^https?://[^{JS_SPACE}/?#@]+(?:[/?#][^{JS_SPACE}]*)?\\Z', re.IGNORECASE)

# Text that starts as an address does, such as `https://` or `ftp://`, which may hold a user name and password.
_ADDRESS_SCHEME = re.compile(r'^[a-z][a-z0-9+.-]*://', re.IGNORECASE)

_SPDX_IDS_BY_LOWER_CASE = {spdx_id.lower(): spdx_id for spdx_id in SPDX_LICENSE_IDS}


def stac_license(text: Optional[str]) -> tuple[str, Optional[dict[str, Any]], Optional[str]]:
    """
    The `license` a Collection takes from the licence its QGIS layer gives,
    the `rel: "license"` link that goes with it, and the licence's text where
    neither carries it, as the JavaScript's `stacLicense` gives them: an SPDX
    License List identifier, in any case, as the list spells it, with no link;
    a web address as `other`, with a `license` link to it; any other text as
    `other` with no link and the text, trimmed; an address that is no licence
    link, such as one with a user name and password, and no licence, as
    `other` with no link and no text.
    """
    value = js_trim(text or '')
    spdx = _SPDX_IDS_BY_LOWER_CASE.get(value.lower())
    if spdx:
        return spdx, None, None
    if _LICENSE_ADDRESS.match(value):
        return 'other', {'rel': 'license', 'href': value}, None
    return 'other', None, value if value and not _ADDRESS_SCHEME.match(value) else None


def _build_vendor_fields(layer: LayerEntry, measurement: Optional[ProjectMeasurement]) -> dict[str, Any]:
    """
    The project's measurement units as `quac:measurement`, an XYZ layer's
    deepest zoom level as `quac:max_zoom`, a WFS layer's service, feature type
    and coordinate system as `quac:wfs_*` fields, and an ArcGIS layer's address
    and filter as `quac:arcgis_*` fields, so a reader reads them directly
    instead of taking them back apart out of the asset href.
    """
    source = layer.data_source
    shared: dict[str, Any] = {QUAC_MEASUREMENT_FIELD: {'area_unit': measurement.area_unit, 'distance_unit': measurement.distance_unit}} if measurement else {}
    if source.kind == 'xyz':
        return shared if source.max_zoom is None else {**shared, 'quac:max_zoom': source.max_zoom}
    # The same fields an ArcGIS Online layer's Collection carries, so one reader loads both.
    if source.kind == 'arcgis':
        return {**shared, 'quac:arcgis_layer_url': source.url, **({'quac:arcgis_where': source.where} if source.where else {})}
    if source.kind != 'wfs':
        return shared
    fields: dict[str, Any] = {**shared, 'quac:wfs_endpoint': source.url, 'quac:wfs_type_name': source.type_name}
    if source.srs_name:
        fields['quac:wfs_srs_name'] = source.srs_name
    return fields


def _layer_crs_field(layer: LayerEntry) -> dict[str, str]:
    """
    The layer's coordinate system as QGIS holds it, as `proj:code`. Nothing
    for a table with no geometry, which holds no coordinates, where the project
    names none, or where it names one with no authority code, such as a
    user-defined system.
    """
    if layer.wkb_type == 'NoGeometry':
        return {}
    return {PROJ_CODE: layer.crs} if layer.crs and re.match(r'^[A-Za-z]+:\S+\Z', layer.crs) else {}


def _build_assets(layer: LayerEntry, geometry_filter: Optional[list[str]]) -> dict[str, Any]:
    """
    The layer's data asset, as the JavaScript's `buildAssets` writes it: for a
    file, the path the project gives, not just the file's name, or an online
    file's own address; for a WFS layer, its GetFeature request; for an ArcGIS
    layer, its query; for an XYZ template addressed by `{quadkey}`, which no
    `rel: "xyz"` link can hold, the template. A WMS or WMTS layer, and an XYZ
    layer its link holds, has none, and neither has a source the catalogue
    cannot address, such as a database.
    """
    source = layer.data_source
    if source.kind in ('wms', 'wmts'):
        return {}
    if source.kind == 'xyz':
        if build_xyz_link(source.url or ''):
            return {}
        return {'data': {'href': source.url, 'title': 'XYZ tile template', 'roles': ['data']}}
    if source.kind == 'file':
        filename = source.filename or ''
        asset: dict[str, Any] = {
            'href': source.url if source.url is not None else f'./{encode_asset_path(source.rel_path or "")}',
            'type': CSV_MEDIA_TYPE if source.file_format == 'csv' else declared_media_type_for_file(filename, PROJECT_DATA_ROLES),
            'title': filename,
            'roles': ['data'],
        }
        if geometry_filter:
            asset[QUAC_GEOMETRY_FILTER] = geometry_filter
        # Only a GeoPackage's: QGIS also writes `|layername=` for a GeoJSON file, which holds one layer.
        if source.layer_name and is_layer_file_of_format(filename, 'geopackage'):
            asset[QUAC_LAYER_NAME] = source.layer_name
        if source.delimited_text:
            asset[QUAC_DELIMITED_TEXT] = dict(source.delimited_text)
        if source.feature_filter:
            asset[QUAC_FEATURE_FILTER] = dict(source.feature_filter)
        return {'data': {**asset, **_layer_crs_field(layer)}}
    if source.kind == 'arcgis' and source.url:
        return {'data': {**arcgis_query_asset(source.url, source.where, layer.name), **_layer_crs_field(layer)}}
    if source.kind == 'wfs' and source.url and source.type_name:
        asset = wfs_get_feature_asset(source.url, source.type_name, source.type_name)
        if source.feature_filter:
            asset[QUAC_FEATURE_FILTER] = dict(source.feature_filter)
        return {'data': {**asset, **_layer_crs_field(layer)}}
    return {}


def effective_wgs84_bbox(layer: LayerEntry, layer_wgs84_extents: dict[str, BoundingBox]) -> Optional[BoundingBox]:
    """A layer's WGS84 box: QGIS's own `<wgs84extent>` where it wrote one, otherwise the one given for it, otherwise None."""
    return layer.wgs84_extent or layer_wgs84_extents.get(layer.id)


def qgis_placeholder_description(kind: str, name: str) -> str:
    """
    The description a Catalog or Collection takes where its QGIS project, layer
    or group has no abstract of its own, since STAC requires one: a project's
    names it by its title, or as a QGIS project where it has none.
    """
    if kind == 'project':
        return f'STAC catalogue generated from QGIS project "{name}".' if name else 'STAC catalogue generated from a QGIS project.'
    return f'{"Layer group" if kind == "group" else "Layer"} "{name}" from the QGIS project.'


def _wfs_transaction_locks(layer_id: str, layers: Optional[WfsTransactionLayers]) -> dict[str, EditLock]:
    """
    The edits a layer published for WFS does not take: an unticked **Insert**
    locks adding, **Update** both attributes and geometry, and **Delete**
    deleting. A layer the project does not publish locks nothing.
    """
    if layers is None or layer_id not in layers.published:
        return {}
    locks: dict[str, EditLock] = {}
    if layer_id not in layers.insert:
        locks['add'] = True
    if layer_id not in layers.update:
        locks['attributes'] = True
        locks['geometry'] = True
    if layer_id not in layers.delete:
        locks['delete'] = True
    return locks


def _combine_locks(first: dict[str, EditLock], second: dict[str, EditLock]) -> dict[str, EditLock]:
    """Either source's locks, where `True` from either wins over the other's expression."""
    locks = dict(first)
    for edit, lock in second.items():
        if lock is True or not locks.get(edit):
            locks[edit] = lock
    return locks


def _collect_value_relations_by_layer_id(
    layers: list[LayerEntry],
    siblings_by_id: dict[str, list[LayerEntry]],
) -> dict[str, dict[str, dict[str, Any]]]:
    """
    Each layer's Value Relation widgets as `quac:value_relation` writes them,
    keyed by layer id and then field name, naming the lookup by its
    Collection's id. A widget whose lookup is in no layer of the project writes
    nothing.
    """
    layers_by_id = {layer.id: layer for layer in layers}
    by_layer_id: dict[str, dict[str, dict[str, Any]]] = {}
    for layer in layers:
        relations: dict[str, dict[str, Any]] = {}
        for field, widget in layer.field_value_relations.items():
            lookup = find_value_relation_lookup(widget, layers, layers_by_id)
            if lookup is not None:
                relations[field] = _value_relation_to_json(sibling_collection_id(siblings_by_id, lookup.id), widget)
        if relations:
            by_layer_id[layer.id] = relations
    return by_layer_id


def _relation_reference_settings_to_json(widget: FieldRelationReference) -> dict[str, Any]:
    """
    A Relation Reference widget's settings besides its relation, blank and
    filter, as `quac:relation_reference` stores them, as the JavaScript's
    `relationReferenceSettingsToJson` gives them: a member at QGIS's default
    is left off.
    """
    settings: dict[str, Any] = {}
    if widget.filter_fields:
        settings['filter_fields'] = list(widget.filter_fields)
        if widget.chain_filters:
            settings['chain_filters'] = True
    if widget.order_expression:
        settings['order_expression'] = widget.order_expression
    if widget.order_descending:
        settings['descending'] = True
    if widget.map_identification:
        settings['map_identification'] = True
    if widget.show_form:
        settings['show_form'] = True
    if not widget.show_open_form_button:
        settings['show_open_form_button'] = False
    if widget.allow_add_features:
        settings['allow_add_features'] = True
    if widget.read_only:
        settings['read_only'] = True
    if widget.fetch_limit is not None:
        settings['fetch_limit'] = widget.fetch_limit
    return settings


def _collect_relation_references_by_layer_id(
    layers: list[LayerEntry],
    relations: list[QgsRelation],
    layers_by_id: dict[str, LayerEntry],
) -> dict[str, dict[str, dict[str, Any]]]:
    """
    Each layer's Relation Reference widgets as `quac:relation_reference`
    writes them, keyed by layer id and then field name, as the JavaScript's
    `collectRelationReferencesByLayerId` gives them. A widget with no
    relation writes nothing; one that does not say whether a blank is allowed
    allows one unless a field the relation joins has a Not null constraint.
    """
    by_layer_id: dict[str, dict[str, dict[str, Any]]] = {}
    for layer in layers:
        references: dict[str, dict[str, Any]] = {}
        for field, widget in layer.field_relation_references.items():
            relation = find_relation_reference_relation(layer.id, field, widget, relations, layers_by_id)
            if relation is None:
                continue
            allow_null = widget.allow_null
            if allow_null is None:
                allow_null = all(not (layer.field_edit_rules.get(pair.child_field) and layer.field_edit_rules[pair.child_field].not_null) for pair in relation.field_pairs)
            reference: dict[str, Any] = {'relation': relation.id}
            if allow_null:
                reference['allow_null'] = True
            if widget.filter_expression:
                reference['filter'] = widget.filter_expression
            reference.update(_relation_reference_settings_to_json(widget))
            references[field] = reference
        if references:
            by_layer_id[layer.id] = references
    return by_layer_id


def _value_relation_to_json(collection_id: str, widget: FieldValueRelation) -> dict[str, Any]:
    """A Value Relation widget as `quac:value_relation` stores it: a member at its default is left off."""
    relation: dict[str, Any] = {'collection': collection_id, 'key': widget.key_field, 'value': widget.value_field}
    if widget.filter_expression:
        relation['filter'] = widget.filter_expression
    if widget.allow_null:
        relation['allow_null'] = True
    if widget.allow_multi:
        relation['allow_multi'] = True
    if widget.order_by != 'key':
        relation['order_by'] = widget.order_by
    if widget.order_by == 'field' and widget.order_field:
        relation['order_field'] = widget.order_field
    if widget.descending:
        relation['descending'] = True
    if widget.group_field:
        relation['group'] = widget.group_field
        if widget.display_group_name:
            relation['display_group_name'] = True
    if widget.description_expression:
        relation['description'] = widget.description_expression
    if widget.columns > 1:
        relation['columns'] = widget.columns
    if widget.completer:
        relation['completer'] = widget.completer
    return relation


def _derive_table_columns(
    field_names: list[str],
    field_aliases: dict[str, str],
    field_value_maps: dict[str, list[FieldValueMapEntry]],
    field_attachments: dict[str, FieldAttachment],
    field_edit_rules: dict[str, FieldEditRule],
    field_value_relations: dict[str, dict[str, Any]],
    form_layout: Optional[LayerFormLayout],
    field_icons: dict[str, str],
    field_controls: dict[str, str],
    field_no_data: dict[str, str],
    field_comments: dict[str, str],
    server_hidden_fields: Optional[ServerHiddenFields] = None,
    field_rules_left_out: Optional[dict[str, list[FieldRuleLeftOut]]] = None,
    field_relation_references: Optional[dict[str, dict[str, Any]]] = None,
    virtual_fields: Optional[list[VirtualField]] = None,
) -> list[dict[str, Any]]:
    """
    `table:columns` from the fields QGIS declares in `<fieldConfiguration>`,
    then any field only an alias names and any virtual field, as the JavaScript's
    `deriveTableColumns` writes them with no data to read, so with no `type`
    but a virtual field's, which the project saves:
    each with its alias as `title`, its custom comment as `description`, its
    Value Map's or Classification's list as `quac:values`, its Value Relation as
    `quac:value_relation`, its Attachment widget as `quac:attachment`, its
    Attributes Form settings as `quac:editable`, `quac:default`,
    `quac:constraints`, `quac:hidden`, `quac:searchable`,
    `quac:reuse_last_value`, `quac:duplicate_policy`, `quac:checkbox`,
    `quac:range`, `quac:date_format`, `quac:display_format`,
    `quac:calendar_popup`, `quac:color`, `quac:unique_values`, `quac:label_on_top`,
    `quac:multiline`, `quac:html`, `quac:title_expression` and `quac:description_expression`,
    the icon, control and no-data value its layer variables name as
    `quac:icon`, `quac:control` and `quac:no_data`, and where the layer has a Drag and Drop Designer form,
    `quac:in_form`, `quac:visible_when`, `quac:form_section`,
    `quac:form_section_collapsed`, `quac:form_section_color`, `quac:editable_when` and `quac:show_label`, then the
    QGIS Server services that hide it as `quac:qgis_server_hidden` and the
    rules the Collection leaves out as `quac:rules_left_out`. A virtual field
    is `quac:editable` false and carries its expression as `quac:computed`.
    """
    computed = {virtual.name: virtual for virtual in reversed(virtual_fields or [])}
    ordered = list(dict.fromkeys([*field_names, *field_aliases, *[virtual.name for virtual in virtual_fields or []]]))
    placed_fields = {field.name: field for field in form_layout.fields} if form_layout is not None else {}
    columns: list[dict[str, Any]] = []
    for name in ordered:
        column: dict[str, Any] = {'name': name}
        virtual = computed.get(name)
        virtual_type = _virtual_field_type(virtual) if virtual is not None else None
        if virtual_type:
            column['type'] = virtual_type
        alias = field_aliases.get(name)
        if alias:
            column['title'] = alias
        comment = field_comments.get(name)
        if comment:
            column['description'] = comment
        values = field_value_maps.get(name)
        if values:
            column['quac:values'] = [{'value': entry.value, 'label': entry.label} for entry in values]
        value_relation = field_value_relations.get(name)
        if value_relation:
            column['quac:value_relation'] = value_relation
        relation_reference = (field_relation_references or {}).get(name)
        if relation_reference:
            column['quac:relation_reference'] = relation_reference
        attachment = field_attachments.get(name)
        if attachment is not None:
            column['quac:attachment'] = _attachment_to_json(attachment)
        rule = field_edit_rules.get(name)
        # QGIS never lets a virtual field be edited.
        if virtual is not None and (rule is None or not rule.read_only):
            column['quac:editable'] = False
        if rule is not None:
            _write_edit_rule(column, rule)
        icon = field_icons.get(name)
        if icon:
            column['quac:icon'] = icon
        control = field_controls.get(name)
        if control:
            column['quac:control'] = control
        no_data = field_no_data.get(name)
        if no_data:
            column['quac:no_data'] = no_data
        if rule is not None and rule.label_on_top:
            column['quac:label_on_top'] = True
        if rule is not None and rule.multiline:
            column['quac:multiline'] = True
        if rule is not None and rule.html:
            column['quac:html'] = True
        if rule is not None and rule.alias_expression:
            column['quac:title_expression'] = rule.alias_expression
        if rule is not None and rule.comment_expression:
            column['quac:description_expression'] = rule.comment_expression
        if form_layout is not None:
            placed = placed_fields.get(name)
            if placed is None:
                column['quac:in_form'] = False
            elif placed.visible_when:
                column['quac:visible_when'] = list(placed.visible_when)
            if placed is not None and placed.section:
                column['quac:form_section'] = list(placed.section)
            if placed is not None and placed.section and True in placed.section_collapsed:
                column['quac:form_section_collapsed'] = list(placed.section_collapsed)
            if placed is not None and placed.section and any(placed.section_color):
                column['quac:form_section_color'] = list(placed.section_color)
            if placed is not None and placed.editable_when:
                column['quac:editable_when'] = placed.editable_when
            if placed is not None and not placed.show_label:
                column['quac:show_label'] = False
        hidden_from = [service for service, names in (('wms', server_hidden_fields.wms), ('wfs', server_hidden_fields.wfs)) if name in names] if server_hidden_fields is not None else []
        if hidden_from:
            column['quac:qgis_server_hidden'] = hidden_from
        left_out = (field_rules_left_out or {}).get(name)
        if left_out:
            column['quac:rules_left_out'] = [_rule_left_out_to_json(rule) for rule in left_out]
        if virtual is not None:
            column['quac:computed'] = {'expression': virtual.expression}
            # QGIS holds a virtual field's value rounded to its precision and text cut to its length, as QGIS gives them on the server route.
            column = with_field_size(column, virtual.length, virtual.precision)
        columns.append(column)
    return columns


# The `QMetaType` numbers a virtual field's `type` saves, as the Qt type names `map_qt_type_to_stac_table_type` reads.
_QT_TYPE_NAMES = {1: 'bool', 2: 'int', 4: 'qlonglong', 6: 'double', 10: 'QString', 14: 'QDate', 15: 'QTime', 16: 'QDateTime', 38: 'float'}


def _virtual_field_type(field: VirtualField) -> Optional[str]:
    """A virtual field's column type, from the type the project saves for it, or None where it saves none."""
    return map_qt_type_to_stac_table_type(_QT_TYPE_NAMES.get(field.type, '') if field.type is not None else '', field.type_name)


def _field_rules_left_out_of(
    layer: LayerEntry,
    value_relations: dict[str, dict[str, Any]],
    relation_references: dict[str, dict[str, Any]],
) -> dict[str, list[FieldRuleLeftOut]]:
    """
    A layer's field rules its Collection leaves out: those its parsing left
    out, then each Value Relation whose lookup layer is not in the catalogue,
    unnamed, then each Relation Reference with no relation, as a widget, as
    the JavaScript's `fieldRulesLeftOutOf` gives them.
    """
    left_out = {field: list(rules) for field, rules in layer.field_rules_left_out.items()}
    for field in layer.field_value_relations:
        if field not in value_relations:
            left_out.setdefault(field, []).append(FieldRuleLeftOut(rule='value_relation'))
    for field in layer.field_relation_references:
        if field not in relation_references:
            left_out.setdefault(field, []).append(FieldRuleLeftOut(rule='widget', text='RelationReference'))
    return left_out


def _rule_left_out_to_json(rule: FieldRuleLeftOut) -> dict[str, Any]:
    """A left-out field rule as `quac:rules_left_out` stores it: a blank text is left off."""
    return {'rule': rule.rule, **({'text': rule.text} if rule.text else {}), **({'strength': rule.strength} if rule.strength else {})}


def _write_edit_rule(column: dict[str, Any], rule: FieldEditRule) -> None:
    """A field's Attributes Form settings onto its column, from `quac:editable` to `quac:color`, in the order `deriveTableColumns` writes them."""
    if rule.read_only:
        column['quac:editable'] = False
    if rule.default_value is not None:
        column['quac:default'] = _default_to_json(rule.default_value)
    elif rule.default_expression is not None:
        column['quac:default'] = {'kind': 'expression', 'expression': rule.default_expression.expression, 'on_update': rule.default_expression.on_update}
    if rule.not_null or rule.unique or rule.constraint_expression is not None:
        constraints: dict[str, Any] = {}
        if rule.not_null:
            constraints['not_null'] = rule.not_null
        if rule.unique:
            constraints['unique'] = rule.unique
        if rule.constraint_expression is not None:
            constraints['expression'] = _constraint_expression_to_json(rule.constraint_expression)
        column['quac:constraints'] = constraints
    if rule.hidden:
        column['quac:hidden'] = True
    if rule.not_searchable:
        column['quac:searchable'] = False
    if rule.reuse_last_value:
        column['quac:reuse_last_value'] = True
    elif rule.reuse_last_value_off:
        column['quac:reuse_last_value'] = False
    if rule.duplicate_policy:
        column['quac:duplicate_policy'] = rule.duplicate_policy
    if rule.checkbox is not None:
        checkbox: dict[str, Any] = {}
        if rule.checkbox.checked_value:
            checkbox['checked'] = rule.checkbox.checked_value
        if rule.checkbox.unchecked_value is not None:
            checkbox['unchecked'] = rule.checkbox.unchecked_value
        if rule.checkbox.show_stored_value:
            checkbox['show_stored'] = True
        if rule.checkbox.allow_null:
            checkbox['allow_null'] = True
        column['quac:checkbox'] = checkbox
    if rule.range:
        column['quac:range'] = dict(rule.range)
    if rule.date_format:
        column['quac:date_format'] = rule.date_format
    if rule.display_format:
        column['quac:display_format'] = rule.display_format
    if not rule.calendar_popup:
        column['quac:calendar_popup'] = False
    if rule.colour:
        column['quac:color'] = True
    if rule.unique_values:
        column['quac:unique_values'] = {'editable': True} if rule.unique_values.editable else {}


def _constraint_expression_to_json(constraint: FieldConstraintExpression) -> dict[str, Any]:
    """A field's constraint expression as `quac:constraints` stores it: a description the source left blank is left off."""
    return {'expression': constraint.expression, **({'description': constraint.description} if constraint.description else {}), 'strength': constraint.strength}


def _default_to_json(default: FieldDefaultValue) -> dict[str, Any]:
    """A field's default value as `quac:default` stores it."""
    if default.kind == 'uuid':
        return {'kind': 'uuid', 'format': default.format, 'on_update': default.on_update}
    if default.kind == 'fixed':
        return {'kind': 'fixed', 'value': _json_value(default.value), 'on_update': default.on_update}
    return {'kind': 'now', 'on_update': default.on_update}


def _json_value(value: FieldFixedValue) -> FieldFixedValue:
    """A fixed default as JSON writes it: a number that is not finite, such as the NaN `Number('e5')` gives, is null, as `JSON.stringify` writes it."""
    return None if isinstance(value, float) and not math.isfinite(value) else value


_NOT_PROJECT_RELATIVE = re.compile(r'^(?:[/\\~]|[A-Za-z][A-Za-z0-9+.-]*:)')


def _project_logos(variables: dict[str, str]) -> tuple[list[dict[str, Any]], list[dict[str, str]]]:
    """
    The top-level Catalog's `icon` links to the map's logo, and the logo
    variables set that write none with why, as `quac:logo_left_out` lists
    them, as the JavaScript's `projectLogos` gives both.
    """
    links: list[dict[str, Any]] = []
    left_out: list[dict[str, str]] = []
    light = _logo_link(variables.get(LOGO_VARIABLE))
    if isinstance(light, str):
        left_out.append({'variable': LOGO_VARIABLE, 'reason': light})
    elif light is not None:
        links.append(light)
    dark = _logo_link(variables.get(LOGO_DARK_VARIABLE))
    if isinstance(dark, str):
        left_out.append({'variable': LOGO_DARK_VARIABLE, 'reason': dark})
    elif dark is not None and not links:
        left_out.append({'variable': LOGO_DARK_VARIABLE, 'reason': 'no_logo'})
    elif dark is not None:
        links.append({**dark, 'title': 'Logo for a dark theme', QUAC_THEME_FIELD: 'dark'})
    return links, left_out


def _logo_link(value: Optional[str]) -> Union[dict[str, Any], str, None]:
    """A logo variable's link, why it writes none, or None where the variable is unset or blank."""
    text = js_trim(value or '')
    if not text:
        return None
    if not is_project_relative_folder(text):
        return 'not_relative'
    if _leaves_folder(text):
        return 'outside_folder'
    path = project_relative_file(text)
    media_type = LOGO_MEDIA_TYPES.get(path.rsplit('.', 1)[-1].lower()) if path else None
    if path is None or media_type is None:
        return 'not_an_image'
    return {'rel': 'icon', 'href': f'./{encode_asset_path(path)}', 'type': media_type, 'title': 'Logo'}


def _leaves_folder(text: str) -> bool:
    """Whether a relative path's `..` names climb above the folder it starts in."""
    depth = 0
    for name in re.split(r'[\\/]', text):
        if name in ('', '.'):
            continue
        depth += -1 if name == '..' else 1
        if depth < 0:
            return True
    return False


def project_relative_file(value: str) -> Optional[str]:
    """A path relative to the project and inside its folder, with `/` between its names and no `.` names, or None for anything else."""
    text = js_trim(value)
    if not text or not is_project_relative_folder(text):
        return None
    names: list[str] = []
    for name in re.split(r'[\\/]', text):
        if name in ('', '.'):
            continue
        if name == '..':
            if not names:
                return None
            names.pop()
        else:
            names.append(name)
    return '/'.join(names) if names else None


def is_project_relative_folder(folder: str) -> bool:
    """Whether an Attachment widget's default folder is a path relative to the project, and not a path on the computer that saved it, a network share or an address."""
    return _NOT_PROJECT_RELATIVE.match(js_trim(folder)) is None


def _attachment_to_json(attachment: FieldAttachment) -> dict[str, Any]:
    """A field's Attachment widget as `quac:attachment` stores it: a member the source said nothing about is left off rather than written null, and a default folder not relative to the project is left off."""
    out: dict[str, Any] = {}
    if attachment.viewer:
        out['viewer'] = attachment.viewer
    if attachment.filter:
        out['filter'] = attachment.filter
    if attachment.default_root and is_project_relative_folder(attachment.default_root):
        out['default_root'] = attachment.default_root
    out['relative_storage'] = attachment.relative_storage
    if attachment.naming:
        out['naming'] = attachment.naming
    if attachment.max_long_side:
        out['max_long_side'] = attachment.max_long_side
    if attachment.max_short_side:
        out['max_short_side'] = attachment.max_short_side
    if attachment.storage is not None:
        # The address only where no expression gives it, as QGIS uses the expression where it has one.
        storage: dict[str, Any] = {'type': attachment.storage.type}
        if attachment.storage.url_expression:
            storage['url_expression'] = attachment.storage.url_expression
        elif attachment.storage.url:
            storage['url'] = attachment.storage.url
        out['storage'] = storage
    if attachment.default_root_expression:
        out['default_root_expression'] = attachment.default_root_expression
    if attachment.viewer_expression:
        out['viewer_expression'] = attachment.viewer_expression
    if attachment.link:
        out['link'] = attachment.link
    if not attachment.show_path:
        out['show_path'] = False
    if not attachment.show_button:
        out['show_button'] = False
    if attachment.viewer_width:
        out['viewer_width'] = attachment.viewer_width
    if attachment.viewer_height:
        out['viewer_height'] = attachment.viewer_height
    return out
