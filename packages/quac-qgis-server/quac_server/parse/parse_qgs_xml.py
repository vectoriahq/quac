"""Mirrors `packages/quac/src/parse/parseQgsXml.ts`, as far as the plugin's catalogues read a project."""

from __future__ import annotations

import dataclasses
from typing import Optional, Union
from xml.etree import ElementTree  # nosec B405
from xml.etree.ElementTree import Element  # nosec B405

from ..js_compat import js_trim
from ..model.qgs_project import ProjectMetadata, QgsProject
from .collect_layer_visibility import collect_layer_visibility
from .parse_extent import parse_map_extent
from .parse_layers import parse_metadata_contacts, parse_metadata_keywords, parse_metadata_links, parse_project_layers
from .parse_legend_tree import parse_legend_tree
from .parse_measurement import parse_project_measurement
from .parse_mergin import parse_mergin_filters
from .parse_brand_colour import parse_brand_colour
from .parse_print_layouts import parse_print_layouts
from .parse_project_variables import parse_project_variables
from .parse_qfield_sync import parse_initial_active_layer_id, parse_wfs_transaction_layers
from .parse_relations import parse_project_relations
from .parse_wms_publishing import parse_wms_crs_list, parse_wms_publishing, parse_wms_service_abstract
from .qgis_expression import KeyAggregateForms
from .project_properties import property_bool, property_child, read_property_block
from .xml_text import direct_child, direct_child_text, first_descendant, text_content


def parse_qgs_xml(xml_text: str, *, key_lookups: bool = False, key_aggregates: Union[bool, KeyAggregateForms] = False, key_shape_tests: bool = False) -> QgsProject:
    """
    Reads a `.qgs` file's text. Raises ValueError where the XML cannot be read
    or has no `<qgis>` root. `key_lookups`, `key_aggregates` and
    `key_shape_tests` are the JavaScript's `ParseOptions`: they keep a default value or a constraint
    expression that reads another layer by a key, that works out an
    `aggregate` of the features found by one (True, or the
    `KeyAggregateForms`), or that asks whether a feature found by a key lies
    within, or meets, another found by one, which is otherwise left out.

    The text is a project file its author saved, read where QGIS Server or
    QGIS Desktop opened it, and Python's XML reader resolves no external
    entity. So Bandit's findings on reading it with xml.etree (B405, B314)
    are skipped on their lines, not in a `.bandit` file, which the QGIS
    plugin repository reports as a configured scan.
    """
    try:
        qgis_root = ElementTree.fromstring(xml_text)  # nosec B314
    except ElementTree.ParseError as error:
        raise ValueError(f'Failed to parse QGS XML: {error}') from error
    if qgis_root.tag != 'qgis':
        raise ValueError(f'Expected <qgis> root element, got <{qgis_root.tag}>')

    project_crs = _read_project_crs(qgis_root)
    map_extent = parse_map_extent(qgis_root, project_crs)
    layer_tree = parse_legend_tree(qgis_root)
    # Visibility flows from the layer tree, where the checked state is stored, not from the maplayer itself.
    visibility_by_layer_id = collect_layer_visibility(layer_tree)
    layers = [dataclasses.replace(layer, is_visible=visibility_by_layer_id.get(layer.id, True)) for layer in parse_project_layers(qgis_root, key_lookups=key_lookups, key_aggregates=key_aggregates, key_shape_tests=key_shape_tests)]

    return QgsProject(
        qgis_version=qgis_root.get('version') or None,
        title=direct_child_text(qgis_root, 'title') or '',
        project_crs=project_crs,
        map_extent=map_extent,
        layers=layers,
        layer_tree=layer_tree,
        relations=parse_project_relations(qgis_root),
        metadata=_parse_project_metadata(qgis_root),
        measurement=parse_project_measurement(qgis_root),
        initial_active_layer_id=parse_initial_active_layer_id(qgis_root),
        wfs_transaction_layers=parse_wfs_transaction_layers(qgis_root),
        wms_publishing=parse_wms_publishing(qgis_root),
        wms_crs_list=parse_wms_crs_list(qgis_root),
        wms_service_abstract=parse_wms_service_abstract(qgis_root),
        mergin_filters=parse_mergin_filters(qgis_root),
        print_layouts=parse_print_layouts(qgis_root),
        brand_colour=parse_brand_colour(qgis_root),
        variables=parse_project_variables(qgis_root),
    )


def _read_project_crs(qgis_root: Element) -> Optional[str]:
    """`<qgis><projectCrs><spatialrefsys><authid>`, each found anywhere inside the one before, as `querySelector('projectCrs spatialrefsys authid')` finds it."""
    for project_crs in qgis_root.iter('projectCrs'):
        for spatialrefsys in project_crs.iter('spatialrefsys'):
            if spatialrefsys is project_crs:
                continue
            authid = first_descendant(spatialrefsys, 'authid')
            if authid is not None:
                return js_trim(text_content(authid)) or None
    return None


def _parse_project_metadata(qgis_root: Element) -> ProjectMetadata:
    """`<qgis><projectMetadata>`: its abstract and author, None where blank or absent, its keywords, its contacts and its links."""
    block = direct_child(qgis_root, 'projectMetadata')
    if block is None:
        return ProjectMetadata(publish_author=_parse_publish_author(qgis_root))
    abstract = direct_child_text(block, 'abstract')
    author = direct_child(block, 'author')
    return ProjectMetadata(
        abstract=abstract or None,
        author=(js_trim(text_content(author)) or None) if author is not None else None,
        keywords=parse_metadata_keywords(block),
        contacts=parse_metadata_contacts(block),
        links=parse_metadata_links(block),
        publish_author=_parse_publish_author(qgis_root),
    )


def _parse_publish_author(qgis_root: Element) -> bool:
    """
    Whether the project asks for its author to be named as the producer of its
    layers: the tickbox on the QUAC page of Project Properties, saved as
    `<properties><quac><catalogue><publish_author>`. False where the project
    saves none.
    """
    block = read_property_block(qgis_root, 'quac')
    settings = property_child(block, 'catalogue') if block is not None else None
    return property_bool(settings, 'publish_author') if settings is not None else False
