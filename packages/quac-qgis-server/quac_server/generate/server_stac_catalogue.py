"""Mirrors `packages/quac/src/generate/serverStacCatalogue.ts`, for the plugin's first-release fields.

The catalogue a QGIS Server serves for a project, as a pure function of the
project's text and the server's address. It starts from the catalogue the
project file gives (`generate_stac_catalogue`) and applies the project's own
QGIS Server settings, as GetProjectSettings does:

- A layer or group whose name the project leaves out of WMS is left out, with
  every layer inside the group. A layer published for WFS but left out of WMS
  is left out too, because a server's Collection id is the WMS name. A file
  the project splits into a layer per shape is left out.
- Each Collection's id is the layer's WMS name.
- Its data is reached through the server only: a WFS GetFeature data asset
  where the project publishes the layer for WFS, and a WMS link always, to
  `server_wms_endpoint`, in the CRS `choose_wms_crs` picks from
  `server_wms_crs_list`.
- The top-level Catalog's extent covers the served layers only.
- Layers and the top-level Catalog are described as QGIS Server's
  GetCapabilities describes them, not from the Metadata tabs
  (`_described_as_served`).
- A field the project hides from WMS or from WFS is left out of
  `table:columns`, and dropped as the display field, with a display
  expression or a map tip whose expressions use one; a lock whose expression
  uses one becomes `True`, so that hiding a field never unlocks an edit.
- A Value Relation names its lookup by the lookup's WMS name, and is dropped
  where the lookup is not served or the relation uses a hidden field.
- Each Catalog, Collection and column keeps only the fields the plugin's
  first release declares, `declared_fields.json`, so a setting the project
  file's catalogue carries beyond them, such as `quac:related_to`, is not
  served.

The access answers of the person asking are not applied.

Raises ValueError for a server address `server_wms_endpoint` refuses: one
that is not an `http` or `https` address, has no host, holds a space or a
control character, or holds a user name or password.
"""

from __future__ import annotations

import json
import re
from dataclasses import replace
from pathlib import Path
from typing import Any, Optional

from ..js_compat import encode_uri_component, js_trim
from ..model.qgs_project import BoundingBox, LayerEntry, QgsProject
from ..model.quac_extension import QUAC_SCHEMA_URL, declare_quac_extension
from ..model.stac_projection import PROJECTION_EXTENSION
from ..model.stac_tree_walk import catalogue_folder
from ..model.stac_wms import WEB_MAP_LINKS_EXTENSION, WMS_REQUEST_PARAMETERS, choose_wms_crs
from .server_layer_tree import server_layer_tree, wms_published_layer_ids
from .normalized_project import QUAC_GEOMETRY_OPTIONS_FIELD, build_stac_extent, union_bboxes, with_data_type, with_field_size
from .stac_catalogue import effective_wgs84_bbox, generate_stac_catalogue
from .wfs_stac_catalogue import wfs_get_feature_asset
from .wms_stac_catalogue import map_qt_type_to_stac_table_type


# The fields the plugin's first release serves, by where they sit.
DECLARED_FIELDS: dict[str, list[str]] = json.loads((Path(__file__).resolve().parents[1] / 'declared_fields.json').read_text(encoding='utf-8'))


def _declared(value: dict[str, Any], place: str) -> dict[str, Any]:
    """`value` less every field `declared_fields.json` does not list for `place`, the rest in their order."""
    return {key: item for key, item in value.items() if key in DECLARED_FIELDS[place]}


def generate_server_stac_catalogue(
    project: QgsProject,
    server_address: str,
    field_types: Optional[dict[str, dict[str, dict[str, str]]]] = None,
    layer_wgs84_extents: Optional[dict[str, BoundingBox]] = None,
) -> dict[str, Any]:
    """
    The catalogue a QGIS Server would serve for `project` from `server_address`.

    `field_types` holds each layer's fields' types and comments as
    GetProjectSettings reports them, `{'type': ..., 'typeName': ..., 'comment': ...}`
    by layer id and field name, the comment optional, and
    `layer_wgs84_extents` the WGS84 box of a layer whose project saves no
    `<wgs84extent>`, by layer id: the two inputs the plugin takes from QGIS
    rather than the project's text, as the JavaScript's `fieldTypes` and
    `layerWgs84Extents` are.
    """
    wms_href = server_wms_endpoint(server_address)
    if not wms_href:
        raise ValueError('The server address must be an http or https address with a host, and hold no user name, password, space or control character, in its query either.')
    extents = layer_wgs84_extents or {}
    catalogue = generate_stac_catalogue(_described_as_served(project), extents)
    served_layer_ids = wms_published_layer_ids(server_layer_tree(project))

    served_ids: dict[str, str] = {}

    def walk_ids(node: dict[str, Any]) -> None:
        for collection in node.get('collections') or []:
            wms_name = collection.get('quac:qgis_server_wms_name')
            if collection['id'] in served_layer_ids and isinstance(wms_name, str):
                served_ids[collection['id']] = wms_name
        for child in node.get('catalogs') or []:
            walk_ids(child)

    walk_ids(catalogue)

    context = _ServeContext(
        layers_by_id={layer.id: layer for layer in project.layers},
        served_ids=served_ids,
        wfs_published=set(project.wfs_transaction_layers.published if project.wfs_transaction_layers else []),
        server_address=server_address,
        wms_href=wms_href,
        wms_crs=choose_wms_crs(server_wms_crs_list(project)),
        field_types=field_types or {},
    )

    def serve_catalog(node: dict[str, Any]) -> dict[str, Any]:
        collections = [_serve_collection(collection, context) for collection in node.get('collections') or [] if collection['id'] in served_ids]
        catalogs = [serve_catalog(child) for child in node.get('catalogs') or []]
        served = {key: value for key, value in _declared(node, 'catalog').items() if key not in ('collections', 'catalogs', 'stac_extensions')}
        served['links'] = [*(link for link in node['links'] if link['rel'] not in ('child', 'icon')), *_child_links(catalogue_folder(node) or './', collections, catalogs)]
        if collections:
            served['collections'] = collections
        if catalogs:
            served['catalogs'] = catalogs
        return served

    served = serve_catalog(catalogue)
    served_box = union_bboxes([effective_wgs84_bbox(context.layers_by_id[layer_id], extents) if layer_id in context.layers_by_id else None for layer_id in served_ids])
    if served_box:
        served['extent'] = build_stac_extent(served_box)
    else:
        served.pop('extent', None)
    return declare_quac_extension(served)


def _described_as_served(project: QgsProject) -> QgsProject:
    """
    The project as QGIS Server's WMS and WFS GetCapabilities describe it, as
    the JavaScript's `describedAsServed` gives it: each layer's abstract and
    keywords from Layer Properties → QGIS Server in place of its Metadata
    tab's, and no licence, since GetCapabilities gives a layer none; the
    project's abstract from Project Properties → QGIS Server → Service
    capabilities in place of Project Properties → Metadata, and none of the
    Metadata tab's keywords, so a layer with no keywords of its own has none.
    Where QGIS Server has no abstract, the Catalog or Collection takes the
    description `generate_stac_catalogue` gives one with none.
    """
    return replace(
        project,
        metadata=replace(project.metadata, abstract=project.wms_service_abstract, keywords=[]),
        layers=[
            replace(layer, resource_metadata=replace(layer.resource_metadata, abstract=layer.server_abstract, keywords=list(layer.server_keywords), license=None))
            for layer in project.layers
        ],
    )


_SERVER_ADDRESS = re.compile(r'^(https?)://([^/?#]*)([^?#]*)(?:\?([^#]*))?', re.IGNORECASE)


def server_wms_endpoint(server_address: str) -> Optional[str]:
    """
    The address a served layer's WMS link names: the server's address as
    written, its scheme lower-cased, less its fragment and any query parameter
    a WMS request sets, such as `SERVICE` or `REQUEST`. Other parameters, such
    as `MAP`, are kept as written. None for an address that is not `http` or
    `https`, has no host, holds a user name or password, or holds a space or a
    control character. A query holding `@` or the word `password`, in any case
    and escaped or not, is refused too: it may hold a project's database
    connection, which every served address would repeat.
    """
    if any(ord(char) <= 0x20 or ord(char) == 0x7F for char in server_address):
        return None
    match = _SERVER_ADDRESS.match(server_address)
    if match is None:
        return None
    scheme, authority, path, query = match.groups()
    if not authority or '@' in authority:
        return None
    if re.search(r'@|%40|password', query or '', re.IGNORECASE):
        return None
    kept = [pair for pair in (query or '').split('&') if pair != '' and pair.split('=')[0].upper() not in WMS_REQUEST_PARAMETERS]
    return f'{scheme.lower()}://{authority}{path}{"?" + "&".join(kept) if kept else ""}'


def server_wms_crs_list(project: QgsProject) -> list[str]:
    """
    The CRSs QGIS Server offers a project's WMS layers in: the project's
    restriction where it saves one, else the project's own CRS, EPSG:4326 and
    EPSG:3857. The list is the same for every layer.
    """
    if project.wms_crs_list:
        return list(project.wms_crs_list)
    project_crs = project.project_crs or ''
    crs_list = [project_crs]
    if project_crs.upper() != 'EPSG:4326':
        crs_list.append('EPSG:4326')
    if project_crs.upper() != 'EPSG:3857':
        crs_list.append('EPSG:3857')
    return crs_list


class _ServeContext:
    def __init__(self, layers_by_id: dict[str, LayerEntry], served_ids: dict[str, str], wfs_published: set[str], server_address: str, wms_href: str, wms_crs: str, field_types: dict[str, dict[str, dict[str, str]]]) -> None:
        self.field_types = field_types
        self.layers_by_id = layers_by_id
        # The project's layer id of each served Collection, mapped to its WMS name.
        self.served_ids = served_ids
        self.wfs_published = wfs_published
        self.server_address = server_address
        self.wms_href = wms_href
        # The CRS every layer's WMS link asks for.
        self.wms_crs = wms_crs


def _child_links(folder: str, collections: list[dict[str, Any]], catalogs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """A served Catalog's child links, from the top-level document as every relative href is: `folder` is the Catalog's own."""
    links = [_child_link(f'{folder}collections/{encode_uri_component(collection["id"])}.json', collection.get('title')) for collection in collections]
    links += [_child_link(f'{folder}catalogs/{encode_uri_component(catalog["id"])}/catalog.json', catalog.get('title')) for catalog in catalogs]
    return links


def _child_link(href: str, title: Optional[str]) -> dict[str, Any]:
    link: dict[str, Any] = {'rel': 'child', 'href': href, 'type': 'application/json'}
    if title is not None:
        link['title'] = title
    return link


def _hidden_fields_of(layer: Optional[LayerEntry]) -> set[str]:
    """The fields of a layer QGIS Server hides from either service."""
    hidden = layer.server_hidden_fields if layer is not None else None
    return set([*hidden.wms, *hidden.wfs]) if hidden else set()


def _mentions_any(expression: Any, fields: set[str]) -> bool:
    """
    Whether an expression names one of the fields, in double quotes or bare.
    It errs towards yes: a word inside a string literal that matches a field
    name counts, so a hidden name is never kept by mistake.
    """
    if not isinstance(expression, str) or not fields:
        return False
    return any(re.search(rf'(^|[^A-Za-z0-9_]){re.escape(field)}(\Z|[^A-Za-z0-9_])', expression) for field in fields)


# An expression in a template, as `QgsExpression::replaceExpressionText` finds one (`src/core/expression/qgsexpression.cpp`).
def _template_expressions(template: str) -> list[str]:
    """The expressions between `[%` and `%]` in a template: from each `[%` to the first `%]` after it, then on from there, so the scan reads the template once."""
    expressions = []
    start = template.find('[%')
    while start != -1:
        end = template.find('%]', start + 2)
        if end == -1:
            break
        expressions.append(template[start + 2:end])
        start = template.find('[%', end + 2)
    return expressions


def _template_mentions_any(template: Any, fields: set[str]) -> bool:
    """
    Whether a template, such as a map tip, names one of the fields in an
    expression between `[%` and `%]`. A name in the text around the
    expressions, such as a label beside one, does not count.
    """
    if not isinstance(template, str):
        return False
    return any(_mentions_any(expression, fields) for expression in _template_expressions(template))


# Fields that name where a layer's own data comes from, which a server's catalogue never carries.
_SOURCE_FIELDS = ('quac:wfs_endpoint', 'quac:wfs_type_name', 'quac:wfs_srs_name', 'quac:arcgis_layer_url', 'quac:arcgis_where', 'quac:max_zoom')


def _serve_collection(source: dict[str, Any], context: _ServeContext) -> dict[str, Any]:
    layer_id = source['id']
    hidden = _hidden_fields_of(context.layers_by_id.get(layer_id))
    wms_name = context.served_ids[layer_id]
    wfs_type_name = source.get('quac:qgis_server_wfs_type_name') if layer_id in context.wfs_published else None

    collection = {**_declared(source, 'collection'), 'id': wms_name}
    for key in _SOURCE_FIELDS:
        collection.pop(key, None)
    collection['links'] = [{
        'rel': 'wms',
        'href': context.wms_href,
        'type': 'image/png',
        'wms:layers': [wms_name],
        'wms:styles': [''],
        'wms:transparent': True,
        'quac:wms_crs': context.wms_crs,
    }]

    if isinstance(wfs_type_name, str):
        collection['assets'] = {'data': wfs_get_feature_asset(context.server_address, wfs_type_name, wms_name)}
        collection['quac:wfs_endpoint'] = context.server_address
        collection['quac:wfs_type_name'] = wfs_type_name
    else:
        collection.pop('assets', None)
        collection['quac:editable'] = False

    # The Allowed Gaps layer is named by its served id, and left out where it is not served.
    geometry_options = collection.get(QUAC_GEOMETRY_OPTIONS_FIELD)
    if isinstance(geometry_options, dict) and isinstance(geometry_options.get('allowed_gaps'), dict):
        allowed_gaps = geometry_options['allowed_gaps']
        served = {key: value for key, value in geometry_options.items() if key != 'allowed_gaps'}
        served_gaps_id = context.served_ids.get(allowed_gaps['collection'])
        if served_gaps_id:
            served['allowed_gaps'] = {**allowed_gaps, 'collection': served_gaps_id}
        if served:
            collection[QUAC_GEOMETRY_OPTIONS_FIELD] = served
        else:
            collection.pop(QUAC_GEOMETRY_OPTIONS_FIELD, None)

    # The served Collection gives the data asset afresh, without `proj:code`.
    extensions = [url for url in source.get('stac_extensions') or [] if url not in (QUAC_SCHEMA_URL, WEB_MAP_LINKS_EXTENSION, PROJECTION_EXTENSION)]
    extensions.append(WEB_MAP_LINKS_EXTENSION)
    collection['stac_extensions'] = extensions

    if str(collection.get('quac:display_field')) in hidden:
        collection.pop('quac:display_field', None)
    if _mentions_any(collection.get('quac:display_expression'), hidden):
        collection.pop('quac:display_expression', None)
    if _template_mentions_any(collection.get('quac:map_tip'), hidden):
        collection.pop('quac:map_tip', None)
    _serve_locks(collection, hidden)
    _serve_columns(collection, hidden, context, layer_id)
    return collection


def _serve_column(source: dict[str, Any], hidden: set[str], context: _ServeContext) -> dict[str, Any]:
    """
    The column as served. A Value Relation names its lookup by the lookup's
    WMS name, and is dropped where QGIS Server does not serve the lookup, or
    where it uses a field the project hides, of the lookup's or, in its filter,
    of this layer's. Its `group` naming a hidden lookup field, or its
    `description` mentioning one, is dropped from it, as the list still works
    without it.
    """
    column = _declared(source, 'column')
    relation = column.get('quac:value_relation')
    if isinstance(relation, dict):
        lookup_id = context.served_ids.get(relation['collection'])
        lookup_hidden = _hidden_fields_of(context.layers_by_id.get(relation['collection']))
        uses_hidden = (
            any(field is not None and field in lookup_hidden for field in (relation.get('key'), relation.get('value'), relation.get('order_field')))
            or _mentions_any(relation.get('filter'), lookup_hidden)
            or _mentions_any(relation.get('filter'), hidden)
        )
        if not lookup_id or uses_hidden:
            del column['quac:value_relation']
        else:
            served = {**relation, 'collection': lookup_id}
            if served.get('group') in lookup_hidden:
                served.pop('group', None)
                served.pop('display_group_name', None)
            if _mentions_any(served.get('description'), lookup_hidden):
                del served['description']
            column['quac:value_relation'] = served
    return column


def _serve_locks(collection: dict[str, Any], hidden: set[str]) -> None:
    locks = collection.get('quac:locks')
    if not isinstance(locks, dict):
        return
    collection['quac:locks'] = {
        edit: True if isinstance(lock, dict) and _mentions_any(lock.get('expression'), hidden) else lock
        for edit, lock in locks.items()
    }


def with_field_type(column: dict[str, Any], field_type: Optional[dict[str, Any]], project_comments: dict[str, str]) -> dict[str, Any]:
    """
    The column with what QGIS gives for its field, as `field_types` holds it
    (`{'type', 'typeName', 'comment', 'length', 'precision', 'filledByData', 'primaryKey'}`,
    each but the first two optional), as the JavaScript's `withFieldType` writes it:
    the `type` and the `data_type` beside it, where QGIS reports one; the
    comment the field's data holds as its `description`, where the project
    saves no comment of its own for the field, `project_comments` holding
    those, a blank one included; `quac:length` and `quac:precision`
    (`with_field_size`); and `quac:filled_by_data` where the data fills the field.
    The plugin's QGIS Desktop catalogue (`quac/publish.py`) gives its columns all of these by it too.
    """
    if not field_type:
        return column
    column_type = map_qt_type_to_stac_table_type(field_type.get('type', ''), field_type.get('typeName', ''))
    typed = with_data_type({**column, 'type': column_type}) if column_type else dict(column)
    comment = js_trim(field_type.get('comment') or '')
    if comment and column['name'] not in project_comments:
        typed['description'] = comment
    sized = with_field_size(typed, field_type.get('length'), field_type.get('precision'))
    if field_type.get('filledByData'):
        sized['quac:filled_by_data'] = True
    return sized


def primary_key_of(columns: list[dict[str, Any]], field_types: dict[str, dict[str, Any]]) -> Optional[list[str]]:
    """
    The names of the fields QGIS gives as the layer's primary key, in the
    key's order, or None where it gives none or where a key field is not among
    the columns, such as one hidden: part of a key identifies nothing. Fields
    whose place in the key is not known (`primaryKey` is True rather than a
    number from 1) are in the columns' order. The JavaScript's `primaryKeyOf`
    gives the same.
    """
    keys = [name for name, field_type in field_types.items() if field_type.get('primaryKey')]
    names = {column['name'] for column in columns}
    if not keys or any(name not in names for name in keys):
        return None
    return sorted((column['name'] for column in columns if column['name'] in keys), key=lambda name: field_types[name]['primaryKey'])


def _serve_columns(collection: dict[str, Any], hidden: set[str], context: _ServeContext, layer_id: str) -> None:
    columns = collection.get('table:columns')
    if not isinstance(columns, list):
        return
    field_types = context.field_types.get(layer_id, {})
    layer = context.layers_by_id.get(layer_id)
    project_comments = layer.field_comments if layer is not None else {}
    kept = [with_field_type(_serve_column(column, hidden, context), field_types.get(column['name']), project_comments) for column in columns if column['name'] not in hidden]
    if kept:
        collection['table:columns'] = kept
    else:
        collection.pop('table:columns', None)
    primary_key = primary_key_of(kept, field_types)
    if primary_key:
        collection['table:primary_key'] = primary_key
