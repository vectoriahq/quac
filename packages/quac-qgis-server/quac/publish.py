"""
What the plugin's QGIS Desktop part writes when a project is saved, with no
QGIS module, so its tests run anywhere. `desktop.py` reads the inputs from
QGIS and writes the files.

`plan_publication` takes the saved project's file name and bytes, the field
types and WGS84 boxes QGIS gives (`qgis_inputs.field_types` and
`layer_extents`), the project file's folder, the chosen folder, each layer's
current style as QML, a way to read a file already in the chosen folder, and
a way to give the map canvas extent the project saves in WGS84
(`qgis_inputs.wgs84_box`), the catalogue's `quac:initial_view`, and a way to
read a data file's size and last change (`read_data_file`).
It returns a `Publication`: the files to write, each by its path relative to
the chosen folder, the files to remove, and what was left out and why.

The catalogue is the project file's (`generate_stac_catalogue`), with what
QGIS gives for each column (`with_field_type`) and the layer's primary key
(`primary_key_of`), and less the names QGIS Server would give a layer. It
is written as separate documents (`split_catalogue`), in one of two layouts
(`catalogue_names`):

- Linked, the root Catalog is `<project>.stac.json` in the chosen folder and
  every other document is under `<project>.stac/`, laid out by kind. Each
  layer's style is `<project>.stac/styles/<stem>.qml`, `<stem>` being the
  Collection's file name less `.json`, and the logo files are copied into
  `<project>.stac/`.
- Exported, the folder `<project>.stac/` is a Portolan catalogue (Portolan's
  core.md § Catalogs, § Collections, § Single-File Collections and § Nested
  Catalogs, Flat Collections): the root Catalog is
  `<project>.stac/catalog.json` (PORTO-CORE-001, PORTO-CORE-013), a QGIS
  group is a nested Catalog in a folder of its own, and each layer's
  Collection is the `collection.json` (PORTO-CORE-015) of a folder of its own
  named by its id, `<stem>`, holding the layer's copies, its thumbnail and,
  in `styles/`, its style, `<stem>.qml` (`export_layer_folders`). The logo
  files are copied into `<project>.stac/_assets/`, where Portolan's core.md
  § Catalog Logo keeps a catalogue's logo. Each Catalog and Collection has a
  README.md and an AGENTS.md beside it, which it links
  (`readme.place_documentation`). Where `portolan.declares_portolan` says,
  each Catalog and Collection lists Portolan's schema in its
  `stac_extensions` (PORTO-CORE-006).

Each style asset carries the `quac:categorised_field` that style has in the
project file, and in an export the size and checksum of the file written
(`file_fields`), which is the style file already in the chosen folder where
it says the same (`same_style_document`). A Collection made from QGIS's
per-shape layers over one file has each layer's current style, as
`<stem>.<shape>.qml`, each asset carrying its layer's shape as
`quac:geometry_filter`. The logo files are the ones the
project's `quac_logo` and `quac_logo_dark` variables name, copied as
`logo.<extension>` and `logo-dark.<extension>`, which the top-level Catalog's
`icon` links point at. The layers left out, as the rules below say, are listed
on the top-level Catalog as `quac:left_out`, each with the id its Collection
would have had, its title and the reason.

The folder rules:

- A file layer's data asset names its file by a path relative to the
  document, worked out from the project's folder and the chosen folder. A
  layer whose file is not in the chosen folder or below it is left out. The
  asset carries the file's size as `file:size`, from the File extension, and
  when it last changed as `updated`, which STAC's common metadata gives an
  asset as the date of its data.
- A layer read from a web address keeps it, unless the address holds a user
  name or password (`server_wms_endpoint` refuses it), and then it is left out.
  So does a WMS, WMTS or XYZ layer, whose address is written as a web map link,
  or for an XYZ template addressed by `{quadkey}` as its data asset. One whose
  source holds a user name, a password or an `authcfg`, and a WFS layer whose
  source does (`wfs_source_signs_in`), is left out the same way: the catalogue
  never names the source, and it carries no link for it.
- A layer whose data is not in a file or at a web address, such as one held in
  a database, is left out.
- A layer QGIS could not open is left out, unless it is a WMS, WMTS or XYZ
  layer. QGIS opens a WMS or WMTS layer by reading its server's capabilities,
  so it cannot open one whose server it could not reach at that moment; such
  a layer is written with its address all the same, without the extent and
  field types QGIS would have given, or left out where its source holds a
  user name, a password or an `authcfg`.
- A Value Relation reading its choices from a layer left out is not written,
  nor is a relation whose parent layer is left out, nor the initial active
  layer (`quac:active_collection`) where it is left out. A field's default,
  constraint, condition for showing it or condition for editing it whose
  expression names a layer not written, by its id or name in a text literal,
  is not written either.
- An Attachment widget's default folder (`default_root` in
  `quac:attachment`) that is not a path relative to the project, such as an
  absolute path or a drive, which `generate_stac_catalogue` leaves out, is
  named in a warning saying how to keep it.
- Each Collection's `related` link to the project file is written only where the
  project file is in the chosen folder or below it.
- Each Collection's providers hold one `host`, listed last, as Portolan asks
  (`portolan.with_one_host_last`). A Collection Portolan counts as a mirror,
  whose producers do not include its host (`portolan.is_mirror`), gets a `via`
  link with the type `text/html` to the first web page among the layer's
  Metadata ▸ Links, or else the project's (`portolan.source_page`), beside
  its `related` link to the project file.
- Each Catalog and Collection carries `updated`, the time it was written,
  kept from the document already in the chosen folder where nothing else in
  it changed (`_place_updated`).
- A table with no geometry takes the area of the parent layer of its first
  relation written (`_place_table_areas`), following a parent that is a table
  in turn, or the catalogue's area where none has one, in place of the whole
  world: the bounds of the area a table is about, as Portolan asks of a table.
- In an export, a copied vector layer, with or without geometry, whose
  layer metadata gives no temporal extent takes the time span of its data as
  `extent.temporal` (`time_span_columns`, `_place_time_span`), as Portolan
  asks of a table with a time dimension (PORTO-FMT-037). One whose times are
  read from one column names it as the Table extension's
  `table:primary_datetime` (`_place_primary_datetime`), whatever its
  temporal extent.
"""

from __future__ import annotations

import html
import json
import os
import posixpath
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Callable, Iterable, Optional
from urllib.parse import unquote
from xml.etree import ElementTree  # nosec B405
from xml.etree.ElementTree import ParseError, canonicalize  # nosec B405

from .file_fields import FILE_CHECKSUM_FIELD, declare_file_extension, file_fields
from .portolan import PORTOLAN_SCHEMA_URL, declares_portolan, is_mirror, source_page, source_page_link, with_one_host_last
from .quac_server.generate.normalized_project import TABLE_EXTENSION, _geojson_geometry_types, build_stac_extent
from .quac_server.js_compat import url_search_params
from .quac_server.generate.server_stac_catalogue import _SOURCE_FIELDS, _hidden_fields_of, _mentions_any, _template_mentions_any, primary_key_of, server_wms_endpoint, with_field_type
from .quac_server.generate.split_catalogue import PORTOLAN, PORTOLAN_ASSETS_FOLDER, FolderNames, _is_path_href, _resolve_path, _safe_name, split_catalogue
from .quac_server.generate.stac_catalogue import _layer_crs_field, LOGO_DARK_VARIABLE, LOGO_VARIABLE, QUAC_CATEGORISED_FIELD, QUAC_GEOMETRY_FILTER, QUAC_LOGO_LEFT_OUT_FIELD, QUAC_THEME_FIELD, generate_stac_catalogue, is_project_relative_folder, wms_excluded_layer_ids
from .quac_server.model.qgs_project import BoundingBox, LayerEntry, MapExtent
from .quac_server.model.quac_extension import QUAC_SCHEMA_URL, declare_quac_extension
from .quac_server.model.stac_href import encode_asset_path
from .quac_server.model.stac_projection import PROJ_CODE, PROJECTION_EXTENSION, QUAC_LAYER_CRS
from .quac_server.model.stac_size_and_count import FILE_EXTENSION, FILE_SIZE_FIELD, TABLE_ROW_COUNT_FIELD
from .quac_server.model.stac_styles import DEFAULT_STYLE_ROLE, style_asset_key
from .quac_server.model.stac_wms import WEB_MAP_LINKS_EXTENSION
from .quac_server.parse.geometry_siblings import find_geometry_siblings, read_sibling_shapes, sibling_collection_id
from .quac_server.parse.parse_data_source import wfs_source_signs_in
from .quac_server.parse.parse_qgs_xml import parse_qgs_xml
from .quac_server.parse.project_properties import property_bool, property_child, read_property_block
from .quac_server.parse.qgis_expression import KeyAggregateForms, read_expression_fields, read_key_aggregates, read_key_lookups, read_key_shape_tests, read_qgis_expression
from .quac_server.parse.read_project_file import read_project_xml
from .quac_server.util.catalogue_file_formats import CATALOGUE_FILE_FORMATS, PROJECT_DATA_ROLES, QML_STYLE_MEDIA_TYPE, declared_media_type_for_file
from .readme import AGENTS_REL, README_REL, place_documentation
from .thumbnails import THUMBNAIL_FILE_NAME, THUMBNAIL_ROLE, draws_thumbnail, place_thumbnail

# Where the project keeps the settings (`QgsProject.writeEntry`): on or off, and the folder relative to the project file.
SETTINGS_SCOPE = 'quac'
WRITE_ON_SAVE_KEY = 'catalogue/write_on_save'
FOLDER_KEY = 'catalogue/folder'
# How the project publishes: `link`, the default, links each layer's data where it is and writes on save;
# `export` copies every layer's data into the chosen folder, in the formats `catalogue/formats` lists, when it is written.
MODE_KEY = 'catalogue/mode'
LINK = 'link'
EXPORT = 'export'
FORMATS_KEY = 'catalogue/formats'
# Whether the catalogue names the project's author as the producer of its layers, off by default. The catalogue reads it
# from the project file, where QGIS saves it as `<properties><quac><catalogue><publish_author>` (`parse_qgs_xml`).
PUBLISH_AUTHOR_KEY = 'catalogue/publish_author'
# Whether the catalogue keeps a field's default or constraint expression that reads another layer by a key
# (`attribute(get_feature(…), …)`, an `aggregate` with the filter `"field" = attribute(@parent, 'field')`, or `within` or `intersects` of two `geometry(get_feature(…))`), off by default, which leaves each in `quac:rules_left_out`. The catalogue reads it from
# the project file, where QGIS saves it as `<properties><quac><catalogue><key_lookups>` (`keeps_key_lookups`).
KEY_LOOKUPS_KEY = 'catalogue/key_lookups'
# Every form of an `aggregate` with a filter by a key, which the setting keeps: several pairs joined by `AND`, and a distance to the record, among them.
EVERY_KEY_AGGREGATE = KeyAggregateForms(several_keys=True, distance=True)

# The root Catalog's file name in an export's folder, which Portolan names (PORTO-CORE-001).
EXPORT_ROOT_FILE_NAME = 'catalog.json'

# The key the top-level Catalog lists the layers left out under, each with its id, title and reason.
QUAC_LEFT_OUT_FIELD = 'quac:left_out'

# Why a layer is left out.
OUTSIDE_FOLDER = 'outside_folder'
NOT_A_FILE = 'not_a_file'
HOLDS_CREDENTIALS = 'holds_credentials'
NOT_OPENED = 'not_opened'
NOT_COPIED = 'not_copied'
COPY_FAILED = 'copy_failed'

_REASONS = {
    OUTSIDE_FOLDER: 'its data file is outside the chosen folder',
    NOT_A_FILE: 'its data is not in a file, such as a layer held in a database',
    HOLDS_CREDENTIALS: 'its web address holds a user name or password',
    NOT_OPENED: 'QGIS could not open its data',
    NOT_COPIED: 'its data was not copied',
    COPY_FAILED: 'QGIS could not copy its data',
}

_NEXT_STEPS = {
    OUTSIDE_FOLDER: "To include a layer, move its data file into the chosen folder, or choose a folder that holds it.",
    NOT_A_FILE: 'To include a layer held in a database, save its data as a file in the chosen folder.',
    HOLDS_CREDENTIALS: 'To include a web layer, give it an address without a user name or password.',
    NOT_OPENED: 'To include a layer QGIS could not open, fix its data source in QGIS and save again.',
    COPY_FAILED: 'To see why each copy failed, open the QUAC tab of the Log Messages panel.',
}

# The kinds of source written as a web map link, which a reader contacts itself: written whether or not QGIS opened the layer.
_WEB_MAP_KINDS = ('wms', 'wmts', 'xyz')

# The title of the `related` link to the project file, as the JavaScript's `QGIS_PROJECT_LINK_TITLE` writes it.
QGIS_PROJECT_LINK_TITLE = 'QGIS project'

# The names QGIS Server would give a layer, which the served catalogue reads and this one does not carry.
_SERVER_FIELDS = ('quac:qgis_server_wms_name', 'quac:qgis_server_wfs_type_name')

# The extent a Collection takes where its source gives no box.
_WHOLE_WORLD = [-180, -90, 180, 90]

# Any version of the QUAC schema, so a catalogue an earlier version wrote is still recognised.
_QUAC_SCHEMA = re.compile(r'^https://vectoriahq\.github\.io/quac/v[^/]+/schema\.json\Z')

_DRIVE = re.compile(r'^[A-Za-z]:([\\/]|\Z)')
_SCHEME = re.compile(r'^[A-Za-z][A-Za-z0-9+.-]+:')
# A path that is not relative: from the root, a drive, a share or the home folder, or an address such as `file:`.
# A QGIS expression's double-quoted field names, skipped, and its text literals, whose text is the first group.
_EXPRESSION_TEXT = re.compile(r'"(?:""|[^"])*"|\'((?:\'\'|\\.|[^\'\\])*)\'', re.DOTALL)
# The column settings holding an expression, and how a warning names each.
_SETTING_NAMES = {
    'quac:default': 'default value',
    'quac:constraints': 'constraint',
    'quac:visible_when': 'condition for showing it',
    'quac:editable_when': 'condition for editing it',
}

# An address whose authority holds a user name or password.
_USERINFO = re.compile(r'^[A-Za-z][A-Za-z0-9+.-]*:[/\\\\]*[^/\\\\?#]*@')


@dataclass(frozen=True)
class LayerStyle:
    """A layer's current style: its name in QGIS's style manager and the QML QGIS writes for it."""

    name: str
    qml: bytes


@dataclass(frozen=True)
class LeftOutLayer:
    """A layer left out of the catalogue: its title, why, and the id its Collection would have had."""

    name: str
    reason: str
    id: Optional[str] = field(default=None, compare=False)


@dataclass(frozen=True)
class DroppedChoices:
    """A Value Relation not written because the layer it reads its choices from was left out."""

    layer: str
    field: str
    lookup: str


@dataclass(frozen=True)
class DroppedRelation:
    """A relation not written because its parent layer was left out: the layer holding it, the relation's name, and the parent's."""

    layer: str
    relation: str
    parent: str


@dataclass(frozen=True)
class DroppedSetting:
    """A field's setting not written because its expression names a layer left out: the layer holding it, the field, the setting's key and the layer it names."""

    layer: str
    field: str
    setting: str
    lookup: str


@dataclass(frozen=True)
class DroppedForHiddenField:
    """A relation, a field's choices, a map tip, or a field's default or constraint that reads another layer by a key, not written because it uses a field QGIS Server excludes, which a copy leaves out: the layer holding it and what it is, such as `the relation Inspections`."""

    layer: str
    what: str


@dataclass(frozen=True)
class ParentOrder:
    """
    The relation whose parent a copied table's rows follow: the parent
    layer's id and title, and each pair of the table's field and the
    parent's field it joins by.
    """

    parent_id: str
    parent_title: str
    fields: tuple[tuple[str, str], ...]


@dataclass(frozen=True)
class CopyRequest:
    """
    A layer whose data an export copies: its id and title, the fields QGIS
    Server excludes, which the copy leaves out, and, for a layer that is a
    relation's child, the first of its relations whose parent is also copied
    (`parent_order`).
    """

    layer_id: str
    title: str
    hidden_fields: frozenset[str] = frozenset()
    parent_order: Optional[ParentOrder] = None


@dataclass(frozen=True)
class CopiedData:
    """
    A layer's data copied into the chosen folder: its path relative to the
    folder, joined by `/` (`copy_path`), its size in bytes, its checksum as a
    multihash in hex, when its source's data last changed where that is known,
    and the Processing extension's fields saying how it was made
    (`processing:software`, `processing:version` and `processing:lineage`).
    """

    path: str
    size: int
    checksum: str
    updated: Optional[str] = None
    processing: Optional[dict[str, Any]] = None


@dataclass(frozen=True)
class DroppedFolder:
    """An Attachment widget's default folder not written because it is not a path relative to the project: the layer and the field."""

    layer: str
    field: str


@dataclass
class Publication:
    # The root document's path relative to the chosen folder, joined by `/`, and the folder holding every other document (`catalogue_names`).
    root_file_name: str
    children_folder: str
    # Each file's path relative to the chosen folder, joined by `/`, and its bytes, in the order to write them: the root last.
    files: list[tuple[str, bytes]] = field(default_factory=list)
    # Files under `children_folder` that the previous catalogue linked, or the other way of publishing's catalogue in the folder did, with that catalogue's root, and that this one does not write.
    removals: list[str] = field(default_factory=list)
    left_out: list[LeftOutLayer] = field(default_factory=list)
    dropped_choices: list[DroppedChoices] = field(default_factory=list)
    dropped_relations: list[DroppedRelation] = field(default_factory=list)
    dropped_settings: list[DroppedSetting] = field(default_factory=list)
    dropped_folders: list[DroppedFolder] = field(default_factory=list)
    dropped_for_hidden_fields: list[DroppedForHiddenField] = field(default_factory=list)
    # Whether this is an export, which copies every layer's data.
    exported: bool = False
    # The layers whose data the export copied, by title, and those whose copies it kept as they were, as their data had not changed.
    copied: list[str] = field(default_factory=list)
    unchanged: list[str] = field(default_factory=list)
    # Whether the project asks for GeoParquet and this QGIS cannot write it, so the vector layers were copied as FlatGeobuf (`desktop.py` sets it).
    geoparquet_fallback: bool = False
    # The layers an export copies: every vector layer QGIS opened, and every raster layer but a WMS, WMTS or XYZ one.
    to_copy: list[CopyRequest] = field(default_factory=list)
    # Layers whose style was not written because its QML names a folder on this computer.
    skipped_styles: list[str] = field(default_factory=list)
    # The logo files, by the path the project variable gives, that were not written because they could not be read.
    skipped_logos: list[str] = field(default_factory=list)
    # Why nothing is written, where nothing is.
    refusal: Optional[str] = None
    # How many layers the catalogue holds.
    layer_count: int = 0
    # In an export, the folder of each layer's Collection, by its id, relative to the chosen folder, joined by `/`, where its copies go (`copy_path`).
    layer_folders: dict[str, str] = field(default_factory=dict)

    def warnings(self) -> list[str]:
        """A sentence for each thing left out, for the log."""
        sentences = [f'{layer.name} was left out: {_REASONS[layer.reason]}.' for layer in self.left_out]
        reasons = {layer.name: layer.reason for layer in self.left_out}
        for dropped in self.dropped_choices:
            reason = reasons.get(dropped.lookup, OUTSIDE_FOLDER)
            step = f"Move {dropped.lookup}'s data into the chosen folder to keep them." if reason == OUTSIDE_FOLDER else _NEXT_STEPS[reason]
            sentences.append(f'The choices for {dropped.layer}, field {dropped.field}, were left out, because they come from {dropped.lookup}, which was left out. {step}')
        for relation in self.dropped_relations:
            sentences.append(f'The relation {relation.relation} of {relation.layer} was left out, because its parent layer, {relation.parent}, was left out.')
        for dropped in self.dropped_settings:
            sentences.append(f'The {_SETTING_NAMES[dropped.setting]} of {dropped.layer}, field {dropped.field}, was left out, because it reads {dropped.lookup}, which was left out.')
        for dropped in self.dropped_for_hidden_fields:
            sentences.append(f'{_capitalised(dropped.what)} of {dropped.layer} was left out, because it uses a field QGIS Server excludes, which the copy leaves out.')
        for dropped in self.dropped_folders:
            sentences.append(
                f"The attachment folder of {dropped.layer}, field {dropped.field}, was not written, because it is a folder on this computer. "
                "To keep it, give the field's Attachment widget a default path relative to the project's folder."
            )
        sentences += [f"The style of {name} was not written, because it names a folder on this computer." for name in self.skipped_styles]
        sentences += [f'The logo {logo} was not written, because its file could not be read.' for logo in self.skipped_logos]
        return sentences


def catalogue_names(project_file_name: str, exported: bool = False) -> tuple[str, str]:
    """
    The root document's path relative to the chosen folder, joined by `/`, and
    the folder holding every other document, from the project file's name. A
    linked catalogue's root sits beside that folder: `Parks.qgz` gives
    `Parks.stac.json` and `Parks.stac`. An export's sits inside it, as the
    root of the Portolan catalogue the folder is: `Parks.stac/catalog.json`
    and `Parks.stac`. A character no file name may hold on some system
    becomes `_`.
    """
    base = re.split(r'[\\/]', project_file_name)[-1]
    stem = _safe_name(re.sub(r'\.(qgs|qgz)\Z', '', base, flags=re.IGNORECASE))
    if exported:
        return f'{stem}.stac/{EXPORT_ROOT_FILE_NAME}', f'{stem}.stac'
    return f'{stem}.stac.json', f'{stem}.stac'


def export_layer_folders(project_file_name: str, project_bytes: bytes) -> dict[str, str]:
    """
    The folder of each layer's Collection in an export of the saved project,
    by layer id, relative to the chosen folder and joined by `/`, as
    `plan_publication` lays the export out: a QGIS group's folder holds the
    folders of its layers. Each of QGIS's per-shape layers over one file has
    the folder of the Collection they make.
    """
    project = _parse_project(project_file_name, project_bytes)
    _root, children_folder = catalogue_names(project_file_name, exported=True)
    folders = _collection_folders(generate_stac_catalogue(project), children_folder)
    siblings = find_geometry_siblings(project)
    return {layer.id: folders[sibling_collection_id(siblings, layer.id)] for layer in project.layers if sibling_collection_id(siblings, layer.id) in folders}


def keeps_key_lookups(xml_text: str) -> bool:
    """
    Whether the project asks for the catalogue to keep a field's default or
    constraint expression that reads another layer by a key: the setting
    saved as `<properties><quac><catalogue><key_lookups>`, read as QGIS's
    `readBoolEntry` reads it. False where the project saves none, or its XML
    cannot be read, which `parse_qgs_xml` then reports.
    """
    try:
        qgis_root = ElementTree.fromstring(xml_text)  # nosec B314
    except ParseError:
        return False
    block = read_property_block(qgis_root, SETTINGS_SCOPE)
    settings = property_child(block, KEY_LOOKUPS_KEY.split('/')[0]) if block is not None else None
    return property_bool(settings, KEY_LOOKUPS_KEY.split('/')[1]) if settings is not None else False


def _parse_project(project_file_name: str, project_bytes: bytes) -> Any:
    """The saved project, read with the reads of another layer by a key it asks the catalogue to keep (`keeps_key_lookups`), an `aggregate` by a key and a test of two features found by a key among them."""
    xml_text = read_project_xml(project_file_name, project_bytes)
    keeps = keeps_key_lookups(xml_text)
    return parse_qgs_xml(xml_text, key_lookups=keeps, key_aggregates=EVERY_KEY_AGGREGATE if keeps else False, key_shape_tests=keeps)


def _collection_folders(catalogue: dict[str, Any], children_folder: str, child_folders: Optional[FolderNames] = None) -> dict[str, str]:
    """The folder of each Collection, by its id, where an export writes `catalogue`: `children_folder` laid out as Portolan lays a catalogue out, each child's folder name added to `child_folders`."""
    return {
        entry['document']['id']: posixpath.dirname(f'{children_folder}/{entry["path"]}')
        for entry in split_catalogue(catalogue, EXPORT_ROOT_FILE_NAME, '', PORTOLAN, child_folders)
        if entry['document'].get('type') == 'Collection'
    }


def chosen_folder(project_folder: str, setting: str, path: Any = os.path) -> str:
    """The chosen folder from the saved setting: empty is the project's folder, and a relative path is relative to it."""
    if not setting:
        return path.normpath(project_folder)
    return path.normpath(setting if path.isabs(setting) else path.join(project_folder, setting))


def folder_setting(project_folder: str, folder: str, path: Any = os.path) -> str:
    """
    The setting saved for a chosen folder: its path relative to the project's
    folder, joined by `/`, or empty for the project's folder itself. A folder
    on another drive, which has no relative path, is saved as it is.
    """
    if not folder:
        return ''
    try:
        relative = path.relpath(folder, project_folder)
    except ValueError:
        return path.normpath(folder)
    if relative == path.curdir:
        return ''
    return relative.replace(path.sep, '/')


def plan_publication(
    project_file_name: str,
    project_bytes: bytes,
    field_types: dict[str, dict[str, dict[str, str]]],
    layer_wgs84_extents: dict[str, BoundingBox],
    project_folder: str,
    folder: str,
    styles: dict[str, LayerStyle],
    read_existing: Callable[[str], Optional[bytes]],
    path: Any = os.path,
    opened_layer_ids: Optional[set[str]] = None,
    wgs84_box: Optional[Callable[[MapExtent], Optional[BoundingBox]]] = None,
    data_file: Optional[Callable[[str], Optional[DataFile]]] = None,
    copies: Optional[dict[str, list[CopiedData]]] = None,
    copy_failures: Optional[set[str]] = None,
    unchanged: Optional[set[str]] = None,
    row_counts: Optional[dict[str, int]] = None,
    time_spans: Optional[dict[str, list[str]]] = None,
    primary_datetimes: Optional[dict[str, str]] = None,
    read_file: Optional[Callable[[str], Optional[bytes]]] = None,
    updated_at: Optional[str] = None,
    thumbnail: Optional[Callable[[list[str]], Optional[bytes]]] = None,
    geoparquet: bool = False,
    portolan_gaps: Optional[list[str]] = None,
) -> Publication:
    """
    What to write into `folder`, the chosen folder, for a saved project.

    `project_folder` and `folder` are absolute paths, both read with `path`,
    `os.path` by default (`ntpath` or `posixpath` in the tests). `styles` holds
    each layer's current style by layer id. `read_existing` gives the bytes of
    a file in the chosen folder by its path relative to it, joined by `/`, or
    None where there is none. `opened_layer_ids` holds the layers QGIS opened,
    its valid layers; a layer of the project not in it is left out, unless it
    is a WMS, WMTS or XYZ layer. None takes every layer as opened.
    `wgs84_box` gives the project's map canvas extent in WGS84, or None where
    it cannot; with none given, the catalogue has no initial view.
    `data_file` gives a data file's size and last change by its absolute path,
    or None where it cannot; with none given, a data asset carries neither.

    With `copies`, an export: every vector layer QGIS opened, and every
    raster layer other than a WMS, WMTS or XYZ layer, wherever its data is, is
    published from the copies of its data an export made in its Collection's
    folder (`layer_folders`, `copy_path`), by layer id, the first in each list
    the layer's data and any others copies in other formats. An export is
    written in Portolan's layout, as `catalogue_names` says, and each Catalog
    and Collection is placed as the module's description says. Every such layer is named in
    `to_copy`; one with no copy is left out, for its copy failing where its
    id is in `copy_failures`. A copied layer is read-only, and the fields
    QGIS Server excludes are left out of it, with whatever uses them. A layer
    in `unchanged` is named among the layers whose copies were kept. A copied
    layer in `row_counts` gives that count as the Table extension's
    `table:row_count`: how many features its copy holds. A copied layer in
    `time_spans` takes that span, its earliest and latest times as RFC 3339,
    as its `extent.temporal` where the layer's metadata gives none. A copied
    layer in `primary_datetimes` names that column as the Table extension's
    `table:primary_datetime`.

    `read_file` gives a file's bytes by its absolute path, or None where it
    cannot be read, `read_file_bytes` by default: the logo files the project's
    variables name, which are copied into the documents' folder, or for an
    export into its `_assets` folder, and the image files the styles name in
    the project's folder or the chosen folder, which are copied beside each
    style (`_place_style_images`).

    Each Catalog and Collection carries `updated`, `updated_at` or else the
    time now, as RFC 3339 in UTC, where it is new or says anything other than
    the document of that path in the chosen folder says; where it says the
    same, it keeps that document's `updated` (`_place_updated`).

    `thumbnail` gives the PNG of a Collection's layers by their ids, or None
    where it cannot draw them (`thumbnails.render_thumbnail`). In an export,
    each copied Collection that `thumbnails.draws_thumbnail` names is given
    it, as `thumbnail.png` in the Collection's folder.

    `geoparquet` says GeoParquet is ticked and this QGIS writes it, and
    `portolan_gaps` is what the project's metadata lacks for Portolan
    (`portolan.portolan_gaps`), None where it was not read. Where
    `portolan.declares_portolan` takes them, and whether `copies` holds a
    PMTiles copy, as a Portolan catalogue, every
    Catalog and Collection lists `PORTOLAN_SCHEMA_URL` in its `stac_extensions`.

    `removals` names the files under `children_folder` the previous
    catalogue linked that this one does not write. Where the chosen folder
    also holds the other way of publishing's root, an export's while linking
    or a linked catalogue's while exporting, and it is a QUAC Catalog, that
    root and the files it links are among them.

    Where the chosen folder already holds a root document of that name that is
    not a QUAC Catalog, nothing is written and `refusal` says why.
    """
    root_file_name, children_folder = catalogue_names(project_file_name, exported=copies is not None)
    publication = Publication(root_file_name, children_folder)
    previous_root = read_existing(root_file_name)
    previous: Optional[dict[str, Any]] = None
    if previous_root is not None:
        previous = _json_object(previous_root)
        if previous is None or not _is_quac_catalog(previous):
            publication.refusal = (
                f'The STAC catalogue was not written: {root_file_name} in the chosen folder is not a QUAC catalogue, so it was left as it is. '
                'Rename or move that file, or choose another folder, and save again.'
            )
            return publication

    project = _parse_project(project_file_name, project_bytes)
    initial_view = wgs84_box(project.map_extent) if wgs84_box is not None and project.map_extent is not None else None
    catalogue = generate_stac_catalogue(project, layer_wgs84_extents, initial_view)
    layers_by_id = {layer.id: layer for layer in project.layers}
    project_folder = path.normpath(project_folder)
    folder = path.normpath(folder)

    publication.exported = copies is not None
    # Each group's and layer's folder in an export is decided here, once, from every layer before any is left out, and the
    # export's split below takes each as given, so the copies and the documents are in the same folder whatever is left out.
    child_folders = FolderNames()
    if publication.exported:
        publication.layer_folders = _collection_folders(catalogue, children_folder, child_folders)

    left_out_ids: set[str] = set()
    copied_hidden: dict[str, set[str]] = {}
    copy_paths: set[str] = set()
    titles: dict[str, str] = {}
    for collection in _collections(catalogue):
        titles[collection['id']] = collection.get('title', collection['id'])
        layer = layers_by_id.get(collection['id'])
        web_map = layer is not None and (layer.data_source.kind in _WEB_MAP_KINDS or (layer.data_source.kind == 'unsupported' and _web_map_source_holds_credentials(layer.data_source.raw, layer.data_source.hint)))
        if opened_layer_ids is not None and collection['id'] not in opened_layer_ids and not web_map:
            reason: Optional[str] = NOT_OPENED
        else:
            reason = _place_data(layer, collection, project_folder, folder, path, data_file)
        if copies is not None and reason != NOT_OPENED and layer is not None and (layer.type == 'vector' or (layer.type == 'raster' and not web_map)):
            publication.to_copy.append(CopyRequest(collection['id'], titles[collection['id']], frozenset(_hidden_fields_of(layer))))
            copied = copies.get(collection['id'])
            if not copied:
                reason = COPY_FAILED if copy_failures and collection['id'] in copy_failures else NOT_COPIED
            else:
                _place_copy(collection, copied, layer)
                if row_counts and collection['id'] in row_counts:
                    _place_row_count(collection, row_counts[collection['id']])
                if time_spans and collection['id'] in time_spans:
                    _place_time_span(collection, time_spans[collection['id']])
                if primary_datetimes and collection['id'] in primary_datetimes:
                    _place_primary_datetime(collection, primary_datetimes[collection['id']])
                copied_hidden[collection['id']] = _hidden_fields_of(layer)
                copy_paths.update(copy.path.lower() for copy in copied)
                (publication.unchanged if unchanged and collection['id'] in unchanged else publication.copied).append(titles[collection['id']])
                reason = None
        if reason is not None:
            left_out_ids.add(collection['id'])
            publication.left_out.append(LeftOutLayer(collection.get('title', collection['id']), reason, collection['id']))
    publication.to_copy = _with_parent_orders(publication.to_copy, catalogue)
    _leave_out(catalogue, left_out_ids)
    if catalogue.get('quac:active_collection') in left_out_ids:
        del catalogue['quac:active_collection']
    if publication.left_out:
        catalogue[QUAC_LEFT_OUT_FIELD] = [{'id': layer.id, 'title': layer.name, 'reason': layer.reason} for layer in publication.left_out]

    project_href = _inside(path.join(project_folder, project_file_name), folder, path)
    unwritten = _unwritten_layers(project, catalogue)
    lookup_collections = _lookup_collections(project) if copied_hidden else {}
    for collection in _collections(catalogue):
        for key in _SERVER_FIELDS:
            collection.pop(key, None)
        title = collection.get('title', collection['id'])
        relations = collection.get('quac:related_to')
        if isinstance(relations, list):
            kept_relations = []
            for relation in relations:
                parent = relation.get('parent_collection_id') if isinstance(relation, dict) else None
                if parent in left_out_ids:
                    publication.dropped_relations.append(DroppedRelation(title, relation.get('name') or relation.get('id'), titles.get(parent, parent)))
                elif _relation_uses_hidden(relation, copied_hidden.get(collection['id'], set()), copied_hidden.get(parent, set())):
                    publication.dropped_for_hidden_fields.append(DroppedForHiddenField(title, f"the relation {relation.get('name') or relation.get('id')}"))
                else:
                    kept_relations.append(relation)
            if kept_relations:
                collection['quac:related_to'] = kept_relations
            else:
                del collection['quac:related_to']
        columns = collection.get('table:columns')
        if isinstance(columns, list):
            types = field_types.get(collection['id'], {})
            entry = layers_by_id.get(collection['id'])
            project_comments = entry.field_comments if entry is not None else {}
            hidden = copied_hidden.get(collection['id'], set())
            kept = []
            for column in columns:
                if column['name'] in hidden:
                    continue
                relation = column.get('quac:value_relation')
                if isinstance(relation, dict) and relation.get('collection') in left_out_ids:
                    column = {key: value for key, value in column.items() if key != 'quac:value_relation'}
                    publication.dropped_choices.append(DroppedChoices(title, column['name'], titles.get(relation['collection'], relation['collection'])))
                elif isinstance(relation, dict) and _choices_use_hidden(relation, hidden, copied_hidden.get(relation.get('collection'), set())):
                    column = {key: value for key, value in column.items() if key != 'quac:value_relation'}
                    publication.dropped_for_hidden_fields.append(DroppedForHiddenField(title, f"the choices for field {column['name']}"))
                elif isinstance(relation, dict):
                    column = {**column, 'quac:value_relation': _choices_without_hidden_extras(relation, copied_hidden.get(relation.get('collection'), set()))}
                column = _without_unwritten_lookups(column, unwritten, title, publication)
                column = _without_hidden_key_lookups(column, copied_hidden, lookup_collections, title, publication)
                column = _with_unanswered_computed(column, unwritten, copied_hidden, lookup_collections)
                _note_local_folder(column, layers_by_id.get(collection['id']), title, publication)
                kept.append(with_field_type(column, types.get(column['name']), project_comments))
            collection['table:columns'] = kept
            if str(collection.get('quac:display_field')) in hidden:
                collection.pop('quac:display_field', None)
            if _mentions_any(collection.get('quac:display_expression'), hidden):
                collection.pop('quac:display_expression', None)
            if _template_mentions_any(collection.get('quac:map_tip'), hidden):
                del collection['quac:map_tip']
                publication.dropped_for_hidden_fields.append(DroppedForHiddenField(title, 'the map tip'))
            primary_key = primary_key_of(kept, types)
            if primary_key:
                collection['table:primary_key'] = primary_key
        if isinstance(collection.get('providers'), list):
            collection['providers'] = with_one_host_last(collection['providers'])
            if is_mirror(collection['providers']):
                entry = layers_by_id.get(collection['id'])
                page = source_page(entry.resource_metadata.links if entry is not None else [], project.metadata.links)
                if page is not None:
                    collection['links'] = [*collection['links'], source_page_link(page)]
        if project_href is not None:
            collection['links'] = [*collection['links'], {'rel': 'related', 'href': f'./{encode_asset_path(project_href)}', 'title': QGIS_PROJECT_LINK_TITLE}]
    publication.layer_count = sum(1 for _ in _collections(catalogue))
    logo_folder = f'{children_folder}/{PORTOLAN_ASSETS_FOLDER}' if publication.exported else children_folder
    logo_files = _place_logos(catalogue, project_folder, logo_folder, path, read_file or read_file_bytes, publication)
    tables = {layer.id for layer in project.layers if layer.type == 'vector' and layer.wkb_type == 'NoGeometry'}
    _place_table_areas(catalogue, tables)
    _refit_extent(catalogue)
    _place_table_areas(catalogue, tables, catalogue.get('extent', {}).get('spatial', {}).get('bbox', [None])[0])
    _declare_quac_again(catalogue)

    if publication.exported:
        _rebase_hrefs(catalogue, children_folder)
        documents = [{'path': f'{children_folder}/{entry["path"]}', 'document': entry['document']} for entry in split_catalogue(catalogue, EXPORT_ROOT_FILE_NAME, '', PORTOLAN, child_folders)]
    else:
        documents = split_catalogue(catalogue, root_file_name, children_folder)
    style_folders = [path.normpath(project_folder), folder]
    # The style file names taken, in lower case, by folder.
    style_names: dict[str, set[str]] = {}
    style_files: list[tuple[str, bytes]] = []
    # The image files copied beside the styles, and the name of each copy by the full path of the file it copies, by folder.
    style_image_files: list[tuple[str, bytes]] = []
    style_images: dict[str, dict[str, str]] = {}
    thumbnail_files: list[tuple[str, bytes]] = []
    siblings_by_id = find_geometry_siblings(project)
    for entry in documents:
        document = entry['document']
        if document.get('type') != 'Collection':
            continue
        # A Collection made from per-shape layers draws each shape with its own layer's style.
        siblings = siblings_by_id.get(document['id'])
        parts = [(layer.id, shape) for layer, shape in zip(siblings, read_sibling_shapes(siblings))] if siblings else [(document['id'], None)]
        # An export's Collection is the `collection.json` of a folder of its own, and its files go in that folder.
        document_folder = posixpath.dirname(entry['path'])
        stem = posixpath.basename(document_folder) if publication.exported else posixpath.basename(entry['path'])[:-len('.json')]
        styles_folder = f'{document_folder}/styles' if publication.exported else f'{children_folder}/styles'
        if thumbnail is not None and copies and copies.get(document['id']) and draws_thumbnail([layers_by_id.get(layer_id) for layer_id, _shape in parts]):
            png = thumbnail([layer_id for layer_id, _shape in parts])
            if png is not None:
                thumbnail_path = f'{document_folder}/{THUMBNAIL_FILE_NAME}'
                place_thumbnail(document, entry['path'], thumbnail_path, png)
                thumbnail_files.append((thumbnail_path, png))
        layer_styles = [styles.get(layer_id) for layer_id, _shape in parts]
        if any(style is None for style in layer_styles):
            continue
        # The image files the styles name in the project's folder or the chosen folder are copied beside them, so the
        # folder holds every file its styles name; the copies are kept only where every style is written.
        known_images = dict(style_images.get(styles_folder, {}))
        images: list[tuple[str, bytes]] = []
        layer_qmls: list[bytes] = []
        for style in (style for style in layer_styles if style is not None):
            qml, copied = _place_style_images(style.qml, styles_folder, path.join(folder, *styles_folder.split('/')), style_folders, path, read_file or read_file_bytes, known_images)
            layer_qmls.append(qml)
            images.extend(copied)
        if any(_names_a_folder(qml, style_folders) for qml in layer_qmls):
            publication.skipped_styles.append(document.get('title', document['id']))
            continue
        style_images[styles_folder] = known_images
        style_image_files.extend(images)
        assets = document.setdefault('assets', {})
        name = layer_styles[0].name if layer_styles[0] is not None else 'default'
        for (layer_id, shape), style, layer_qml in zip(parts, layer_styles, layer_qmls):
            if style is None:
                continue
            style_path = f'{styles_folder}/{_unclaimed(f"{stem}.{shape}" if shape else stem, ".qml", style_names.setdefault(styles_folder, set()))}'
            asset: dict[str, Any] = {
                'href': encode_asset_path(posixpath.relpath(style_path, posixpath.dirname(entry['path']))),
                'type': QML_STYLE_MEDIA_TYPE,
                'title': name,
                'roles': ['style', DEFAULT_STYLE_ROLE],
            }
            if shape:
                asset[QUAC_GEOMETRY_FILTER] = [shape]
            categorised_field = _categorised_field(layers_by_id.get(layer_id), style.name)
            if categorised_field:
                asset[QUAC_CATEGORISED_FIELD] = categorised_field
            qml = layer_qml
            if publication.exported:
                qml = _style_to_write(style_path, qml, read_existing)
                asset.update(file_fields(qml))
                declare_file_extension(document)
            assets[style_asset_key(assets, f'{name} ({shape})' if shape else name)] = asset
            style_files.append((style_path, qml))

    documentation_files = place_documentation(documents, layers_by_id, lambda collection_id, file_name: copy_crs(layers_by_id.get(collection_id), file_name)) if publication.exported else []
    pmtiles = any(copy.path.lower().endswith('.pmtiles') for layer_copies in (copies or {}).values() for copy in layer_copies)
    if declares_portolan(publication.exported, geoparquet, portolan_gaps, pmtiles=pmtiles):
        for entry in documents:
            entry['document']['stac_extensions'] = [*entry['document'].get('stac_extensions', []), PORTOLAN_SCHEMA_URL]

    stamp = updated_at or datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
    for entry in documents:
        _place_updated(entry['document'], read_existing(entry['path']), stamp)

    publication.files = [*logo_files, *style_image_files, *style_files, *thumbnail_files, *documentation_files, *((entry['path'], _encode(entry['document'])) for entry in documents[1:]), (documents[0]['path'], _encode(documents[0]['document']))]
    linked = _previously_linked(root_file_name, previous, children_folder, read_existing) if previous is not None else set()
    # Linking and exporting name their roots apart, so a switch from one to the other removes the other's catalogue.
    other_root_file_name, _children_folder = catalogue_names(project_file_name, exported=not publication.exported)
    other_root = read_existing(other_root_file_name)
    other = _json_object(other_root) if other_root is not None else None
    if other is not None and _is_quac_catalog(other):
        linked |= {other_root_file_name, *_previously_linked(other_root_file_name, other, children_folder, read_existing)}
    written = {name.lower() for name, _data in publication.files} | copy_paths
    publication.removals = sorted(name for name in linked if name.lower() not in written)
    return publication


def emptied_folders(removals: list[str], children_folder: str) -> list[str]:
    """The folders under `children_folder` that held a removed file, deepest first: the ones to remove where they are left empty."""
    folders: set[str] = set()
    for name in removals:
        parent = posixpath.dirname(name)
        while parent.startswith(f'{children_folder}/'):
            folders.add(parent)
            parent = posixpath.dirname(parent)
    return sorted(folders, key=lambda name: (-name.count('/'), name))


def message(publication: Publication) -> tuple[str, str]:
    """
    The message bar's one entry for a publication, `('info', text)` or
    `('warning', text)`: what was written, each layer left out and why, and
    what to do next.
    """
    if publication.refusal:
        return 'warning', publication.refusal
    sentences = [f"{'Exported' if publication.exported else 'Wrote'} the STAC catalogue {publication.root_file_name}."]
    if publication.copied:
        count = len(publication.copied)
        sentences.append(f"Copied the data of {'one layer' if count == 1 else f'{count} layers'}.")
    if publication.unchanged:
        count = len(publication.unchanged)
        sentences.append(f"{'One layer was' if count == 1 else f'{count} layers were'} unchanged and kept as {'it was' if count == 1 else 'they were'}.")
    if not (publication.left_out or publication.dropped_choices or publication.dropped_relations or publication.dropped_settings or publication.dropped_folders or publication.dropped_for_hidden_fields or publication.skipped_styles or publication.geoparquet_fallback):
        return 'info', ' '.join(sentences)
    if publication.geoparquet_fallback:
        sentences.append("The vector layers were copied as FlatGeobuf, because this version of QGIS can't write GeoParquet.")
    if publication.left_out:
        count = len(publication.left_out)
        listed = ', '.join(f'{layer.name} ({_REASONS[layer.reason]})' for layer in publication.left_out)
        sentences.append(f"{'One layer was' if count == 1 else f'{count} layers were'} left out: {listed}.")
    if publication.dropped_choices:
        listed = ', '.join(f'{dropped.layer} ({dropped.field}, from {dropped.lookup})' for dropped in publication.dropped_choices)
        sentences.append(f'Choices that come from a layer left out were left out too: {listed}.')
    if publication.dropped_relations:
        listed = ', '.join(f'{relation.layer} ({relation.relation}, to {relation.parent})' for relation in publication.dropped_relations)
        sentences.append(f'Relations to a layer left out were left out too: {listed}.')
    if publication.dropped_settings:
        listed = ', '.join(f'{dropped.layer} ({dropped.field}, its {_SETTING_NAMES[dropped.setting]}, from {dropped.lookup})' for dropped in publication.dropped_settings)
        sentences.append(f'Field settings that read a layer left out were left out too: {listed}.')
    if publication.dropped_folders:
        listed = ', '.join(f'{dropped.layer} ({dropped.field})' for dropped in publication.dropped_folders)
        sentences.append(
            f"Attachment folders on this computer were not written: {listed}. "
            "To keep one, give the field's Attachment widget a default path relative to the project's folder."
        )
    if publication.dropped_for_hidden_fields:
        listed = ', '.join(f'{dropped.layer} ({dropped.what})' for dropped in publication.dropped_for_hidden_fields)
        sentences.append(f'Relations, choices, map tips and field rules that use a field QGIS Server excludes, which a copy leaves out, were left out too: {listed}.')
    if publication.skipped_styles:
        sentences.append(f"The style of {', '.join(publication.skipped_styles)} was not written, because it names a folder on this computer.")
    sentences += [_NEXT_STEPS[reason] for reason in (NOT_OPENED, COPY_FAILED, OUTSIDE_FOLDER, NOT_A_FILE, HOLDS_CREDENTIALS) if any(layer.reason == reason for layer in publication.left_out)]
    return 'warning', ' '.join(sentences)


def _unwritten_layers(project: Any, catalogue: dict[str, Any]) -> dict[str, str]:
    """
    The ids and names of the project's layers the catalogue does not write, a
    layer it leaves out of WMS among them, each with the layer's name. A
    geometry sibling is written where the Collection standing for its set is.
    """
    written = {collection['id'] for collection in _collections(catalogue)}
    excluded = wms_excluded_layer_ids(project)
    siblings = find_geometry_siblings(project)
    unwritten: dict[str, str] = {}
    for layer in project.layers:
        if layer.id in excluded or sibling_collection_id(siblings, layer.id) not in written:
            unwritten[layer.id] = layer.name
            if layer.name:
                unwritten[layer.name] = layer.name
    return unwritten


def _named_layer(expression: Any, unwritten: dict[str, str]) -> Optional[str]:
    """The name of the first layer not written that a text literal of the expression names by its id or name, as a lookup such as `aggregate` names a layer."""
    if not isinstance(expression, str):
        return None
    for match in _EXPRESSION_TEXT.finditer(expression):
        text = match.group(1)
        if text is None:
            continue
        text = re.sub(r'\\(.)', r'\1', text.replace("''", "'"), flags=re.DOTALL)
        for candidate in (text, text.strip()):
            if candidate in unwritten:
                return unwritten[candidate]
    return None


def _without_unwritten_lookups(column: dict[str, Any], unwritten: dict[str, str], title: str, publication: Publication) -> dict[str, Any]:
    """
    The column less each expression in `quac:default`, `quac:constraints`,
    `quac:visible_when` and `quac:editable_when` that names a layer not
    written: a constraint expression is taken out of `quac:constraints`, and a
    condition out of `quac:visible_when`, the field going where nothing is left.
    """
    if not unwritten:
        return column
    column = dict(column)

    def drop(setting: str, lookup: str) -> None:
        publication.dropped_settings.append(DroppedSetting(title, column['name'], setting, lookup))

    default = column.get('quac:default')
    lookup = _named_layer(default.get('expression'), unwritten) if isinstance(default, dict) else None
    if lookup is not None:
        del column['quac:default']
        drop('quac:default', lookup)
    constraints = column.get('quac:constraints')
    expression = constraints.get('expression') if isinstance(constraints, dict) else None
    lookup = _named_layer(expression.get('expression'), unwritten) if isinstance(expression, dict) else None
    if lookup is not None:
        kept = {key: value for key, value in constraints.items() if key != 'expression'}
        if kept:
            column['quac:constraints'] = kept
        else:
            del column['quac:constraints']
        drop('quac:constraints', lookup)
    conditions = column.get('quac:visible_when')
    if isinstance(conditions, list):
        kept_conditions = []
        for condition in conditions:
            lookup = _named_layer(condition, unwritten)
            if lookup is None:
                kept_conditions.append(condition)
            else:
                drop('quac:visible_when', lookup)
        if kept_conditions:
            column['quac:visible_when'] = kept_conditions
        else:
            del column['quac:visible_when']
    lookup = _named_layer(column.get('quac:editable_when'), unwritten)
    if lookup is not None:
        del column['quac:editable_when']
        drop('quac:editable_when', lookup)
    return column


def _lookup_collections(project: Any) -> dict[str, str]:
    """
    The Collection each layer of the project is written in, by the layer's id
    and by its name, as `get_feature` names a layer: an id before a name, and
    the first of several layers with one name (`QgsExpressionUtils::getVectorLayer`).
    """
    siblings = find_geometry_siblings(project)
    found: dict[str, str] = {}
    for layer in project.layers:
        if layer.name:
            found.setdefault(layer.name, sibling_collection_id(siblings, layer.id))
    for layer in project.layers:
        found[layer.id] = sibling_collection_id(siblings, layer.id)
    return found


def _key_reads(expression: Any) -> list[tuple[str, list[str]]]:
    """
    Each layer an expression reads by a key (`attribute(get_feature(…), …)`,
    an `aggregate` with a filter by a key, or either shape of a `within` or
    `intersects`), as the expression names it, with that layer's fields it reads:
    each key field, and each field read.
    """
    # QGIS takes a function's name in any case, as `read_qgis_expression` does.
    if not isinstance(expression, str) or not any(name in expression.lower() for name in ('get_feature', 'aggregate')):
        return []
    node = read_qgis_expression(
        expression, current_value=True, represent_value=True, geometry=True, aggregates=True, lookups=True,
        key_lookups=True, key_aggregates=EVERY_KEY_AGGREGATE, key_shape_tests=True, scales=True, variables=True, coordinates=True, dates=True,
    )
    if node is None:
        return []
    reads = [(lookup['layer'], [lookup['field'], lookup['attribute']]) for lookup in read_key_lookups(node)]
    reads += [(lookup['layer'], [*(pair['field'] for pair in lookup['keys']), *read_expression_fields(lookup['expression'])]) for lookup in read_key_aggregates(node)]
    reads += [(shape['layer'], [shape['field']]) for test in read_key_shape_tests(node) for shape in test['shapes']]
    return reads


def _reads_hidden_key_field(expression: Any, copied_hidden: dict[str, set[str]], lookup_collections: dict[str, str]) -> bool:
    """
    Whether an expression reads another layer by a key through a field the
    layer's copy leaves out, as a field QGIS Server excludes, so the lookup
    would find nothing in the export.
    """
    return any(not copied_hidden.get(lookup_collections.get(layer, ''), set()).isdisjoint(fields) for layer, fields in _key_reads(expression))


def _with_unanswered_computed(column: dict[str, Any], unwritten: dict[str, str], copied_hidden: dict[str, set[str]], lookup_collections: dict[str, str]) -> dict[str, Any]:
    """
    The column with its `quac:computed` expression listed in
    `quac:rules_left_out` where it reads, by a key, a layer not written or a
    field that layer's copy leaves out: no reader of the catalogue can work it
    out, whatever the project asks to keep. The expression stays, as it does
    for any `computed` rule.
    """
    computed = column.get('quac:computed')
    expression = computed.get('expression') if isinstance(computed, dict) else None
    listed = column.get('quac:rules_left_out') or []
    if any(rule.get('rule') == 'computed' for rule in listed):
        return column
    if not (any(layer in unwritten for layer, _fields in _key_reads(expression)) or _reads_hidden_key_field(expression, copied_hidden, lookup_collections)):
        return column
    return {**column, 'quac:rules_left_out': [*listed, {'rule': 'computed', 'text': expression}]}


def _without_hidden_key_lookups(column: dict[str, Any], copied_hidden: dict[str, set[str]], lookup_collections: dict[str, str], title: str, publication: Publication) -> dict[str, Any]:
    """
    The column less a kept `quac:default` or constraint expression that reads
    another layer by a key through a field that layer's copy leaves out
    (`_reads_hidden_key_field`), the field's constraints going where nothing
    is left. Only an export's copies leave fields out.
    """
    if not copied_hidden:
        return column
    default = column.get('quac:default')
    constraints = column.get('quac:constraints')
    expression = constraints.get('expression') if isinstance(constraints, dict) else None
    drops_default = isinstance(default, dict) and _reads_hidden_key_field(default.get('expression'), copied_hidden, lookup_collections)
    drops_constraint = isinstance(expression, dict) and _reads_hidden_key_field(expression.get('expression'), copied_hidden, lookup_collections)
    if not (drops_default or drops_constraint):
        return column
    column = dict(column)
    if drops_default:
        del column['quac:default']
        publication.dropped_for_hidden_fields.append(DroppedForHiddenField(title, f"the default value of field {column['name']}"))
    if drops_constraint:
        kept = {key: value for key, value in constraints.items() if key != 'expression'}
        if kept:
            column['quac:constraints'] = kept
        else:
            del column['quac:constraints']
        publication.dropped_for_hidden_fields.append(DroppedForHiddenField(title, f"the constraint of field {column['name']}"))
    return column


def _note_local_folder(column: dict[str, Any], layer: Optional[LayerEntry], title: str, publication: Publication) -> None:
    """Notes an Attachment widget whose default folder the catalogue leaves out, as `generate_stac_catalogue` does one not relative to the project, so the message bar says how to keep it."""
    attachment = layer.field_attachments.get(column['name']) if layer is not None else None
    root = attachment.default_root if attachment is not None else None
    if root and not is_project_relative_folder(root):
        publication.dropped_folders.append(DroppedFolder(title, column['name']))


def _categorised_field(layer: Optional[LayerEntry], style_name: str) -> Optional[str]:
    """The field the layer's style of this name classifies by in the project file, where it is a categorised or graduated one."""
    if layer is None:
        return None
    return next((style.categorised_field for style in layer.styles if style.name == style_name), None)


def _place_data(layer: Optional[LayerEntry], collection: dict[str, Any], project_folder: str, folder: str, path: Any, data_file: Optional[Callable[[str], Optional[DataFile]]]) -> Optional[str]:
    """
    Rewrites a Collection's data asset for the chosen folder, or returns why
    the layer is left out. A file's href becomes its path from the chosen
    folder, which `split_catalogue` then writes from each document, and the
    asset takes the file's size and last change where `data_file` gives them.
    """
    if layer is None:
        return NOT_A_FILE
    source = layer.data_source
    data = (collection.get('assets') or {}).get('data')
    if source.kind in _WEB_MAP_KINDS:
        return None if source.url and server_wms_endpoint(source.url) else HOLDS_CREDENTIALS
    if source.kind == 'unsupported' and _web_map_source_holds_credentials(source.raw, source.hint):
        return HOLDS_CREDENTIALS
    if source.kind == 'unsupported' and (source.hint or '').lower() == 'wfs' and wfs_source_signs_in(source.raw):
        return HOLDS_CREDENTIALS
    if data is None:
        return NOT_A_FILE
    if source.kind in ('wfs', 'arcgis') or source.url is not None:
        return None if source.url and server_wms_endpoint(source.url) else HOLDS_CREDENTIALS
    written = source.rel_path or ''
    if not _DRIVE.match(written) and (_SCHEME.match(written) or written.lower().startswith('/vsi')):
        # An address the parser did not take as an online file: one holding a user name or password, or a GDAL virtual path.
        return HOLDS_CREDENTIALS if '@' in written else NOT_A_FILE
    if _DRIVE.match(written) and path.sep != '\\':
        # A Windows path, read on a system with no drives.
        return OUTSIDE_FOLDER
    target = path.normpath(path.join(project_folder, written))
    relative = _inside(target, folder, path)
    if relative is None:
        return OUTSIDE_FOLDER
    data['href'] = f'./{encode_asset_path(relative)}'
    facts = data_file(target) if data_file is not None else None
    if facts is not None:
        # A size of nothing is not written, as `readDataAssetFileSize` reads none.
        if facts.size > 0:
            data[FILE_SIZE_FIELD] = facts.size
            extensions = collection.setdefault('stac_extensions', [])
            if FILE_EXTENSION not in extensions:
                extensions.append(FILE_EXTENSION)
        data['updated'] = facts.updated
    return None


# The Processing extension, whose `processing:software`, `processing:version` and `processing:lineage` say how a copy was made.
PROCESSING_EXTENSION = 'https://stac-extensions.github.io/processing/v1.3.0/schema.json'
# The Processing fields that say what a copy holds, which an earlier copy must share to be kept: the copy format
# version and the lineage, naming the fields copied and the filter. `processing:software` is not among them.
_WHAT_A_COPY_HOLDS = ('processing:version', 'processing:lineage')


def previous_copies(root_file_name: str, children_folder: str, read_existing: Callable[[str], Optional[bytes]]) -> dict[str, dict[str, dict[str, Any]]]:
    """
    The copies the export already in the chosen folder names, by layer id:
    each Collection's assets with the `data`, `visual` or `table` role whose
    file is under `children_folder`, by that file's path from the chosen
    folder. Nothing where the folder holds no QUAC catalogue at
    `root_file_name`.
    """
    data = read_existing(root_file_name)
    root = _json_object(data) if data is not None else None
    if root is None or not _is_quac_catalog(root):
        return {}
    found: dict[str, dict[str, dict[str, Any]]] = {}
    for document_path, document in _previous_documents(root_file_name, root, children_folder, read_existing):
        if document is None or document.get('type') != 'Collection' or not isinstance(document.get('assets'), dict):
            continue
        copies = {}
        for asset in document['assets'].values():
            if not isinstance(asset, dict) or not any(role in (asset.get('roles') or []) for role in _COPY_ROLES):
                continue
            target = _resolve_inside(asset.get('href'), document_path, children_folder)
            if target is not None:
                copies[target] = asset
        if copies:
            found[str(document.get('id'))] = copies
    return found


def unchanged_copies(previous: dict[str, dict[str, Any]], expected: list[str], last_edit: Optional[str], processing: dict[str, Any], size_of: Callable[[str], Optional[int]]) -> Optional[list[CopiedData]]:
    """
    A layer's earlier copies, to keep as they are, where its data has not
    changed since they were made, in the order of `expected`; None where it
    must be copied again. They are kept only where the source's last change,
    `last_edit`, is known and is each copy's `updated`; the copies are the
    files `expected`, the paths this export would write, each still the size
    its asset gives (`size_of` gives a file's size by its path from the chosen
    folder); and each copy would hold the same as a copy made now
    (`_holds_the_same`). A kept copy keeps the Processing fields it was made
    with, so its `processing:software` still names the versions that made it.
    """
    if last_edit is None or sorted(previous) != sorted(expected):
        return None
    kept = []
    for path in expected:
        asset = previous[path]
        if asset.get('updated') != last_edit or not _holds_the_same(asset, processing):
            return None
        size = size_of(path)
        if size is None or size != asset.get(FILE_SIZE_FIELD, 0) or not isinstance(asset.get(FILE_CHECKSUM_FIELD), str):
            return None
        kept.append(CopiedData(path, size, asset[FILE_CHECKSUM_FIELD], last_edit, {key: asset[key] for key in processing if key in asset}))
    return kept


def _holds_the_same(asset: dict[str, Any], processing: dict[str, Any]) -> bool:
    """
    Whether an earlier copy, by its asset, holds what a copy made now with
    `processing` would: the same copy format version and lineage, so the same
    fields and filter, and the same GDAL feature release, as a feature release
    can change what a driver writes, as GDAL 3.9 added GeoParquet's
    bounding-box column. Another version of the plugin or QGIS, or another
    GDAL bug-fix release, keeps it. A copy whose asset gives no copy format
    version, made before the plugin wrote one, is made again.
    """
    if any(not isinstance(processing.get(key), str) or asset.get(key) != processing[key] for key in _WHAT_A_COPY_HOLDS):
        return False
    return _gdal_release(asset.get('processing:software')) == _gdal_release(processing.get('processing:software'))


def _gdal_release(software: Any) -> Optional[str]:
    """GDAL's feature release, its major and minor version such as `3.9`, from a `processing:software`; None where it names no GDAL."""
    version = software.get('GDAL') if isinstance(software, dict) else None
    return '.'.join(version.split('.')[:2]) if isinstance(version, str) else None


# The roles of a copy's asset (`_place_copy`), by which an export finds its earlier copies.
_COPY_ROLES = ('data', 'visual', 'table')

# PMTiles, per Portolan's media-type registry, as `PMTILES_MEDIA_TYPE` in the JavaScript's `stacPmtiles.ts` names it.
PMTILES_MEDIA_TYPE = 'application/vnd.pmtiles'


def copy_layer_name(layer_id: str) -> str:
    """The name of the one layer in each copy of a layer's data, such as its PMTiles copy's tile layer: its layer id, with a character no file name may hold as `_`."""
    return _safe_name(layer_id)


def copy_path(layer_folder: str, layer_id: str, extension: str) -> str:
    """
    Where a layer's copied data goes, relative to the chosen folder: its
    Collection's folder (`Publication.layer_folders`) and `<layer id>.<extension>`,
    with a character no file name may hold as `_`.
    """
    return f'{layer_folder}/{_safe_name(layer_id)}.{extension}'


# The geometry column of a GeoParquet copy, which `copy_data` names in GDAL's layer creation options (`GEOMETRY_NAME`, whose
# default it is) and the copy's asset declares as `table:primary_geometry` (`_place_copy`).
GEOPARQUET_GEOMETRY_COLUMN = 'geometry'
TABLE_PRIMARY_GEOMETRY_FIELD = 'table:primary_geometry'


def _place_copy(collection: dict[str, Any], copied: list[CopiedData], layer: LayerEntry) -> None:
    """
    Points a Collection's data asset, keyed `data`, at the first copy of its
    data, and adds each other copy as an asset keyed by its format's id, such
    as `flatgeobuf`, by its path from the chosen folder as `_place_data` writes
    a file's. A PMTiles copy is registered as Portolan does, by a
    `rel: "pmtiles"` link (web-map-links v1.3.0) naming its tile layer, and an
    asset keyed `pmtiles` with the `visual` role, which gives its size and
    checksum. A CSV copy, a table for spreadsheets holding a point layer's X
    and Y and no other geometry, is never the layer's data: it is keyed `csv`
    with the `table` role, as QUAC's file formats name a CSV. Where the layer
    has geometry, a GeoParquet copy's asset names its geometry column as the
    Table extension's `table:primary_geometry`. Each copy's asset names the
    coordinate system its file is in as `proj:code` (`copy_crs`), and the
    Collection names the layer's, which QGIS gives `$x`, `$y` and `$geometry`
    in, as `quac:layer_crs`. Makes the layer read-only,
    since an edit to a copy is lost at the next export, and leaves out the
    fields that name where the layer's own data comes from, as the copy is the
    data.
    """
    has_geometry = layer.type == 'vector' and layer.wkb_type != 'NoGeometry'
    assets = {key: value for key, value in (collection.get('assets') or {}).items() if key != 'data'}
    data_copies = [copy for copy in copied if not copy.path.lower().endswith(('.pmtiles', '.csv'))]
    for copy in copied:
        href = f'./{encode_asset_path(copy.path)}'
        tiles = copy.path.lower().endswith('.pmtiles')
        table = copy.path.lower().endswith('.csv')
        asset: dict[str, Any] = {'href': href, 'type': PMTILES_MEDIA_TYPE if tiles else declared_media_type_for_file(copy.path, PROJECT_DATA_ROLES), 'roles': ['visual' if tiles else 'table' if table else 'data']}
        crs = copy_crs(layer, copy.path)
        if crs:
            asset[PROJ_CODE] = crs
        if copy.size > 0:
            asset[FILE_SIZE_FIELD] = copy.size
        asset[FILE_CHECKSUM_FIELD] = copy.checksum
        if copy.updated:
            asset['updated'] = copy.updated
        asset.update(copy.processing or {})
        if has_geometry and copy.path.lower().endswith('.parquet'):
            asset[TABLE_PRIMARY_GEOMETRY_FIELD] = GEOPARQUET_GEOMETRY_COLUMN
        if tiles:
            assets['pmtiles'] = asset
            collection['links'] = [*collection.get('links', []), {'rel': 'pmtiles', 'href': href, 'type': PMTILES_MEDIA_TYPE, 'pmtiles:layers': [copy_layer_name(collection['id'])]}]
        elif data_copies and copy is data_copies[0]:
            assets = {'data': asset, **assets}
        else:
            assets[_format_id(copy.path)] = asset
    collection['assets'] = assets
    for key in _SOURCE_FIELDS:
        collection.pop(key, None)
    collection['quac:editable'] = False
    layer_crs = _layer_crs_field(layer).get(PROJ_CODE)
    if layer_crs:
        collection[QUAC_LAYER_CRS] = layer_crs
    extensions = collection.setdefault('stac_extensions', [])
    wanted = [FILE_EXTENSION]
    # Listed exactly where an asset names its coordinate system, as `normalized_project` lists it.
    if any(isinstance(asset.get(PROJ_CODE), str) for asset in assets.values()):
        wanted.append(PROJECTION_EXTENSION)
    elif PROJECTION_EXTENSION in extensions:
        extensions.remove(PROJECTION_EXTENSION)
    if any(copy.path.lower().endswith('.pmtiles') for copy in copied):
        wanted.append(WEB_MAP_LINKS_EXTENSION)
    if any(copy.processing for copy in copied):
        wanted.append(PROCESSING_EXTENSION)
    if any(TABLE_PRIMARY_GEOMETRY_FIELD in asset for asset in assets.values()):
        wanted.append(TABLE_EXTENSION)
    for extension in wanted:
        if extension not in extensions:
            extensions.append(extension)


# The key a Collection takes for the column its records' dates or times are in, from the Table extension.
TABLE_PRIMARY_DATETIME_FIELD = 'table:primary_datetime'


def _place_row_count(collection: dict[str, Any], count: int) -> None:
    """Gives a copied Collection how many features its copy holds, as `table:row_count`, with the Table extension listed."""
    collection[TABLE_ROW_COUNT_FIELD] = count
    extensions = collection.setdefault('stac_extensions', [])
    if TABLE_EXTENSION not in extensions:
        extensions.append(TABLE_EXTENSION)


def _place_primary_datetime(collection: dict[str, Any], column: str) -> None:
    """Names a copied Collection's one date or date-time column as `table:primary_datetime`, with the Table extension listed, where the column is among its `table:columns`."""
    if not any(entry['name'] == column for entry in collection.get('table:columns') or []):
        return
    collection[TABLE_PRIMARY_DATETIME_FIELD] = column
    extensions = collection.setdefault('stac_extensions', [])
    if TABLE_EXTENSION not in extensions:
        extensions.append(TABLE_EXTENSION)


def _place_time_span(collection: dict[str, Any], span: list[str]) -> None:
    """Gives a copied Collection the time span of its data as `extent.temporal`, where it is open at both ends, as the layer's metadata gives none."""
    temporal = collection['extent']['temporal']
    if temporal['interval'] == [[None, None]]:
        temporal['interval'] = [list(span)]


def time_span_columns(settings_columns: Optional[list[str]], date_columns: list[str], excluded: frozenset[str]) -> list[str]:
    """
    The columns a copied vector layer's time span is read from: where it has
    QGIS temporal settings that read fields (`settings_columns`, None where
    it has none), the fields they name, each of them a date or date-time
    column; otherwise its one date or date-time column, where it has exactly
    one. A column the copy leaves out (`excluded`) does not count.
    Empty where the span stays open.
    """
    columns = [name for name in date_columns if name not in excluded]
    if settings_columns is not None:
        return list(settings_columns) if settings_columns and all(name in columns for name in settings_columns) else []
    return columns if len(columns) == 1 else []


def time_span(values: Iterable[datetime]) -> Optional[list[str]]:
    """The earliest and latest of `values`, times in UTC, as RFC 3339 in UTC, to the millisecond where it is not whole seconds; None where there are none."""
    earliest: Optional[datetime] = None
    latest: Optional[datetime] = None
    for value in values:
        earliest = value if earliest is None or value < earliest else earliest
        latest = value if latest is None or value > latest else latest
    if earliest is None or latest is None:
        return None
    return [_rfc3339(earliest), _rfc3339(latest)]


def _rfc3339(value: datetime) -> str:
    whole = value.astimezone(timezone.utc).strftime('%Y-%m-%dT%H:%M:%S')
    return f'{whole}.{value.microsecond // 1000:03d}Z' if value.microsecond else f'{whole}Z'


# The coordinate systems `copy_data` writes a vector layer's copies in: WGS84, and Web Mercator for PMTiles, as tiles are.
COPY_CRS = 'EPSG:4326'
PMTILES_CRS = 'EPSG:3857'


def copy_crs(layer: Optional[LayerEntry], file_name: str) -> Optional[str]:
    """
    The coordinate system of a layer's copy, by the copy's file name: a
    vector layer's `COPY_CRS`, or `PMTILES_CRS` for its PMTiles copy, and a
    raster layer's its own, as QGIS holds it. A CSV copy holds coordinates,
    its X and Y columns in `COPY_CRS`, only for a layer of single points.
    None for a table with no geometry, and for a raster layer whose
    coordinate system has no authority code.
    """
    if layer is None:
        return None
    if layer.type == 'raster':
        return _layer_crs_field(layer).get(PROJ_CODE)
    if layer.type != 'vector' or layer.wkb_type == 'NoGeometry':
        return None
    if file_name.lower().endswith('.csv') and _geojson_geometry_types([layer.wkb_type or '']) != ['Point']:
        return None
    return PMTILES_CRS if file_name.lower().endswith('.pmtiles') else COPY_CRS


def _format_id(file_path: str) -> str:
    """The id of a data file's format by its extension, such as `flatgeobuf` for a `.fgb`."""
    extension = file_path.rsplit('.', 1)[-1].lower()
    return next((str(format_['id']) for format_ in CATALOGUE_FILE_FORMATS if extension in format_['extensions']), extension)


def _with_parent_orders(requests: list[CopyRequest], catalogue: dict[str, Any]) -> list[CopyRequest]:
    """
    Each copy request, with the first relation of its layer whose parent is
    also copied and whose fields the copies hold, as `parent_order`.
    """
    copied = {request.layer_id: request for request in requests}
    relations_of = {collection['id']: collection.get('quac:related_to') for collection in _collections(catalogue)}
    ordered = []
    for request in requests:
        found = None
        relations = relations_of.get(request.layer_id)
        for relation in relations if isinstance(relations, list) else []:
            parent = copied.get(relation.get('parent_collection_id')) if isinstance(relation, dict) else None
            pairs = tuple((pair.get('child'), pair.get('parent')) for pair in relation.get('fields') or [] if isinstance(pair, dict)) if parent is not None else ()
            if parent is None or parent.layer_id == request.layer_id or not pairs or not all(isinstance(child, str) and isinstance(parent_field, str) for child, parent_field in pairs):
                continue
            if _relation_uses_hidden(relation, set(request.hidden_fields), set(parent.hidden_fields)):
                continue
            found = ParentOrder(parent.layer_id, parent.title, pairs)
            break
        ordered.append(CopyRequest(request.layer_id, request.title, request.hidden_fields, found) if found else request)
    return ordered


def _relation_uses_hidden(relation: Any, child_hidden: set[str], parent_hidden: set[str]) -> bool:
    """Whether a relation pairs a field QGIS Server excludes from a copied layer, its own or its parent's."""
    if not isinstance(relation, dict):
        return False
    return any(
        isinstance(pair, dict) and (pair.get('child') in child_hidden or pair.get('parent') in parent_hidden)
        for pair in relation.get('fields') or []
    )


def _choices_use_hidden(relation: dict[str, Any], hidden: set[str], lookup_hidden: set[str]) -> bool:
    """Whether a Value Relation uses a field a copy leaves out: the lookup's key, value or order field, or in its filter, a field of either layer."""
    return (
        any(name is not None and name in lookup_hidden for name in (relation.get('key'), relation.get('value'), relation.get('order_field')))
        or _mentions_any(relation.get('filter'), lookup_hidden)
        or _mentions_any(relation.get('filter'), hidden)
    )


def _choices_without_hidden_extras(relation: dict[str, Any], lookup_hidden: set[str]) -> dict[str, Any]:
    """A Value Relation without a `group` naming a lookup field a copy leaves out, or a `description` mentioning one; the list works without them."""
    kept = dict(relation)
    if kept.get('group') in lookup_hidden:
        kept.pop('group', None)
        kept.pop('display_group_name', None)
    if _mentions_any(kept.get('description'), lookup_hidden):
        kept.pop('description', None)
    return kept


def _capitalised(text: str) -> str:
    return text[:1].upper() + text[1:]


@dataclass(frozen=True)
class DataFile:
    """A data file's size in bytes, and when it last changed as an RFC 3339 time in UTC, such as `2026-11-25T03:04:05Z`."""

    size: int
    updated: str


def read_data_file(file_path: str) -> Optional[DataFile]:
    """The size and last change the file system gives a file, or None where it cannot be read."""
    try:
        status = os.stat(file_path)
    except OSError:
        return None
    return DataFile(status.st_size, datetime.fromtimestamp(status.st_mtime, timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'))


def _web_map_source_holds_credentials(raw: str, provider: Optional[str]) -> bool:
    """
    Whether a `wms` or `xyzvectortiles` source names a user name, a password or
    an `authcfg`, as its own keys or in its address, which `parse_data_source`
    reads as `unsupported`.
    """
    if (provider or '').lower() not in ('wms', 'xyzvectortiles'):
        return False
    params = url_search_params(raw.strip())
    if any(key in ('authcfg', 'username', 'password') and value.strip() for key, value in params):
        return True
    return any(key == 'url' and _USERINFO.match(value.strip()) for key, value in params)


def _inside(target: str, folder: str, path: Any) -> Optional[str]:
    """`target`'s path from `folder`, joined by `/`, where it is in `folder` or below it, and None otherwise."""
    try:
        relative = path.relpath(path.normpath(target), folder)
    except ValueError:
        return None
    if path.isabs(relative):
        return None
    parts = relative.replace(path.sep, '/').split('/')
    if any(part in ('', path.curdir, path.pardir) for part in parts) or _DRIVE.match(parts[0]):
        return None
    return '/'.join(parts)


def _collections(catalog: dict[str, Any]):
    yield from catalog.get('collections') or []
    for child in catalog.get('catalogs') or []:
        yield from _collections(child)


def _self_href(node: dict[str, Any]) -> Optional[str]:
    return next((link.get('href') for link in node.get('links') or [] if link.get('rel') == 'self'), None)


def _leave_out(catalog: dict[str, Any], ids: set[str]) -> bool:
    """Takes the Collections in `ids` out with their child links; false where a Catalog held a layer and now holds none, so its parent leaves it out."""
    held = any(True for _ in _collections(catalog))
    removed_hrefs: set[Any] = set()
    collections = []
    for collection in catalog.get('collections') or []:
        if collection['id'] in ids:
            removed_hrefs.add(_self_href(collection))
        else:
            collections.append(collection)
    catalogs = []
    for child in catalog.get('catalogs') or []:
        if _leave_out(child, ids):
            catalogs.append(child)
        else:
            removed_hrefs.add(_self_href(child))
    catalog['links'] = [link for link in catalog['links'] if not (link.get('rel') == 'child' and link.get('href') in removed_hrefs)]
    for key, kept in (('collections', collections), ('catalogs', catalogs)):
        if kept:
            catalog[key] = kept
        else:
            catalog.pop(key, None)
    return bool(collections or catalogs) or not held


def _place_table_areas(catalogue: dict[str, Any], tables: set[str], fallback: Optional[list[float]] = None) -> None:
    """
    Gives each Collection in `tables` that has the whole world as its area the
    area of the parent of its first relation that has one, a parent that is a
    table taking its own parent's in turn, or `fallback` where none has one.
    """
    by_id = {collection['id']: collection for collection in _collections(catalogue)}

    def area(collection_id: Any, seen: frozenset[str]) -> Optional[list[float]]:
        collection = by_id.get(collection_id)
        if collection is None or collection_id in seen:
            return None
        box = collection['extent']['spatial']['bbox'][0]
        if box != _WHOLE_WORLD:
            return box
        if collection_id not in tables:
            return None
        relations = collection.get('quac:related_to')
        for relation in relations if isinstance(relations, list) else []:
            found = area(relation.get('parent_collection_id'), seen | {collection_id}) if isinstance(relation, dict) else None
            if found is not None:
                return found
        return None

    for collection_id in tables & set(by_id):
        box = area(collection_id, frozenset()) or fallback
        if box is not None:
            by_id[collection_id]['extent']['spatial']['bbox'] = [list(box)]


def _refit_extent(catalogue: dict[str, Any]) -> None:
    """The top-level extent, worked out again from the layers written."""
    boxes = [collection['extent']['spatial']['bbox'][0] for collection in _collections(catalogue)]
    boxes = [box for box in boxes if box != _WHOLE_WORLD]
    if boxes:
        catalogue['extent'] = build_stac_extent(BoundingBox(min(box[0] for box in boxes), min(box[1] for box in boxes), max(box[2] for box in boxes), max(box[3] for box in boxes)))
    else:
        catalogue.pop('extent', None)


def _declare_quac_again(catalogue: dict[str, Any]) -> None:
    """Lists the QUAC schema afresh, now that the names QGIS Server would give a layer are taken out."""

    def clear(node: dict[str, Any]) -> None:
        extensions = [url for url in node.get('stac_extensions') or [] if url != QUAC_SCHEMA_URL]
        if extensions:
            node['stac_extensions'] = extensions
        else:
            node.pop('stac_extensions', None)
        for child in [*(node.get('collections') or []), *(node.get('catalogs') or [])]:
            clear(child)

    clear(catalogue)
    declare_quac_extension(catalogue)


def read_file_bytes(file_path: str) -> Optional[bytes]:
    """A file's bytes, or None where it cannot be read."""
    try:
        with open(file_path, 'rb') as handle:
            return handle.read()
    except OSError:
        return None


def _place_logos(catalogue: dict[str, Any], project_folder: str, children_folder: str, path: Any, read_file: Callable[[str], Optional[bytes]], publication: Publication) -> list[tuple[str, bytes]]:
    """
    Copies the logo files the top-level Catalog's `icon` links name, each a
    path relative to the project, into `children_folder` as `logo.<extension>`
    and, for the one carrying `quac:theme`, `logo-dark.<extension>`, and points
    each link at its copy. A link whose file cannot be read is not written, is
    named in `skipped_logos`, and is added to `quac:logo_left_out` as
    `not_read`; a dark logo left without its logo so is added as `no_logo`.
    Returns the copies to write.
    """
    files: list[tuple[str, bytes]] = []
    links = []
    left_out = {entry['variable']: entry for entry in catalogue.get(QUAC_LOGO_LEFT_OUT_FIELD) or []}
    for link in catalogue.get('links') or []:
        if link.get('rel') != 'icon':
            links.append(link)
            continue
        dark = link.get(QUAC_THEME_FIELD) == 'dark'
        relative = unquote(link['href'][len('./'):])
        data = read_file(path.join(project_folder, *relative.split('/')))
        if data is None:
            publication.skipped_logos.append(relative)
            variable = LOGO_DARK_VARIABLE if dark else LOGO_VARIABLE
            left_out[variable] = {'variable': variable, 'reason': 'not_read'}
            continue
        name = 'logo-dark' if dark else 'logo'
        target = f'{children_folder}/{name}.{relative.rsplit(".", 1)[-1].lower()}'
        files.append((target, data))
        links.append({**link, 'href': f'./{encode_asset_path(target)}'})
    # A dark logo is written only beside a logo.
    if not any(link.get('rel') == 'icon' and QUAC_THEME_FIELD not in link for link in links):
        if any(link.get('rel') == 'icon' for link in links):
            left_out[LOGO_DARK_VARIABLE] = {'variable': LOGO_DARK_VARIABLE, 'reason': 'no_logo'}
        links = [link for link in links if link.get('rel') != 'icon']
        files = []
    catalogue['links'] = links
    ordered = [left_out[variable] for variable in (LOGO_VARIABLE, LOGO_DARK_VARIABLE) if variable in left_out]
    if ordered:
        catalogue[QUAC_LOGO_LEFT_OUT_FIELD] = ordered
    return files


# The extensions of the image files a style's settings can name, such as an SVG marker's or a raster image marker's, in lower case.
_STYLE_IMAGE_EXTENSIONS = ('.svg', '.png', '.jpg', '.jpeg', '.gif', '.webp', '.bmp')
# A setting's value in a style's QML: an `<Option>`'s `value`, or a `<prop>`'s `v`, as QGIS wrote settings before 3.28.
_STYLE_SETTING_VALUE = re.compile(rb'(<(?:Option|prop)\s[^>]*?\b(?:value|v)=")([^"]*)(")')


def _place_style_images(qml: bytes, styles_folder: str, styles_dir: str, roots: list[str], path: Any, read_file: Callable[[str], Optional[bytes]], copies: dict[str, str]) -> tuple[bytes, list[tuple[str, bytes]]]:
    """
    The style's QML with each setting that names an image file in one of
    `roots`, the project's folder and the chosen folder, pointed at a copy of
    the file beside the style, as `./<file name>`, and the copies to write,
    by their path from the chosen folder. `styles_folder` is the style's
    folder from the chosen folder, and `styles_dir` the same folder on this
    computer, which `desktop.export_styles` gave QGIS to write the style's
    paths from: a setting is read as a full path, or as a path from
    `styles_dir` where it starts `./` or `../`. Any other value, such as an
    icon of QGIS's own SVG library, an address or an embedded image, is left
    as it is, and so is a file `read_file` cannot read. `copies` holds the
    copies already made in `styles_folder`, by the full path of the file each
    copies, and takes each new one, so a file two styles name is copied once.
    """
    files: list[tuple[str, bytes]] = []

    def place(match: re.Match[bytes]) -> bytes:
        source = _style_image_source(html.unescape(match.group(2).decode('utf-8', errors='replace')), styles_dir, path)
        if source is None or not any(_inside(source, root, path) is not None for root in roots):
            return match.group(0)
        key = path.normcase(source)
        name = copies.get(key)
        if name is None:
            data = read_file(source)
            if data is None:
                return match.group(0)
            stem, extension = path.splitext(path.basename(source))
            name = _unclaimed(stem, extension, {copy.lower() for copy in copies.values()})
            copies[key] = name
            files.append((f'{styles_folder}/{name}', data))
        return match.group(1) + html.escape(f'./{name}').encode('utf-8') + match.group(3)

    return _STYLE_SETTING_VALUE.sub(place, qml), files


def _style_image_source(value: str, styles_dir: str, path: Any) -> Optional[str]:
    """The full path of the image file a style's setting names, as `_place_style_images` reads it, or None where it names none."""
    text = value.strip()
    if not text.lower().endswith(_STYLE_IMAGE_EXTENSIONS):
        return None
    if path.isabs(text) or _DRIVE.match(text):
        return path.normpath(text)
    if text.startswith(('./', '../')):
        return path.normpath(path.join(styles_dir, *text.split('/')))
    return None


def _style_image_copies(style_path: str, qml: Optional[bytes]) -> set[str]:
    """The copies beside the style at `style_path`, a path from the chosen folder, that its QML names as `./<file name>` (`_place_style_images`), by their paths from the chosen folder."""
    if qml is None:
        return set()
    folder = posixpath.dirname(style_path)
    copies: set[str] = set()
    for match in _STYLE_SETTING_VALUE.finditer(qml):
        value = html.unescape(match.group(2).decode('utf-8', errors='replace'))
        if value.startswith('./') and '/' not in value[2:] and value.lower().endswith(_STYLE_IMAGE_EXTENSIONS):
            copies.add(f'{folder}/{value[2:]}')
    return copies


def _names_a_folder(qml: bytes, folders: list[str]) -> bool:
    """Whether a style's QML holds the path of the project's folder or the chosen folder, written with either slash."""
    text = qml.decode('utf-8', errors='replace')
    for folder in folders:
        for spelling in {folder, folder.replace('\\', '/'), folder.replace('/', '\\')}:
            if len(spelling) > 3 and spelling in text:
                return True
    return False


def _unclaimed(name: str, suffix: str, taken: set[str]) -> str:
    """`name` and `suffix`, or with `-2`, `-3` and so on before the suffix, whichever is first not in `taken`, compared in lower case."""
    candidate = f'{name}{suffix}'
    count = 2
    while candidate.lower() in taken:
        candidate = f'{name}-{count}{suffix}'
        count += 1
    taken.add(candidate.lower())
    return candidate


def _style_to_write(style_path: str, qml: bytes, read_existing: Callable[[str], Optional[bytes]]) -> bytes:
    """
    The bytes an export writes for a style: the file already at
    `style_path` in the chosen folder where it says the same as `qml`
    (`same_style_document`), which is then left as it is, and otherwise
    `qml`. The style asset's size and checksum are of these bytes, so they
    describe the file in the folder, and an export of an unchanged style
    gives the same checksum.
    """
    earlier = read_existing(style_path)
    return earlier if earlier is not None and same_style_document(earlier, qml) else qml


def same_style_document(earlier: bytes, style: bytes) -> bool:
    """
    Whether two QML style documents say the same, in their canonical XML
    form (C14N 2.0), which orders each element's attributes. QGIS writes a
    style's attributes in an order that differs from one QGIS process to the
    next, so an unchanged style is left as it is rather than written again.
    """
    try:
        return canonicalize(earlier.decode('utf-8')) == canonicalize(style.decode('utf-8'))
    except (ParseError, UnicodeDecodeError, ValueError):
        return False


def _place_updated(document: dict[str, Any], previous: Optional[bytes], stamp: str) -> None:
    """
    Gives a Catalog's or Collection's document `updated`: the previous
    document's, where it is a QUAC document of the same type and id and,
    `updated` aside, says the same, so an export that changes nothing rewrites
    and uploads nothing; `stamp` otherwise.
    """
    document.pop('updated', None)
    earlier = _json_object(previous) if previous is not None else None
    kept = earlier.get('updated') if earlier is not None else None
    if isinstance(kept, str) and {key: value for key, value in earlier.items() if key != 'updated'} == json.loads(_encode(document)):
        document['updated'] = kept
    else:
        document['updated'] = stamp


def _encode(document: dict[str, Any]) -> bytes:
    return (json.dumps(document, ensure_ascii=False, indent=2) + '\n').encode('utf-8')


def _json_object(data: bytes) -> Optional[dict[str, Any]]:
    try:
        value = json.loads(data.decode('utf-8'))
    except (UnicodeDecodeError, ValueError):
        return None
    return value if isinstance(value, dict) else None


def _is_quac_catalog(document: dict[str, Any]) -> bool:
    extensions = document.get('stac_extensions')
    return document.get('type') == 'Catalog' and isinstance(extensions, list) and any(isinstance(url, str) and _QUAC_SCHEMA.match(url) for url in extensions)


def _previous_documents(root_file_name: str, root: dict[str, Any], children_folder: str, read_existing: Callable[[str], Optional[bytes]]) -> list[tuple[str, Optional[dict[str, Any]]]]:
    """
    The root and each document the previous catalogue's `child` links reach
    under `children_folder`, from the root down, by its path, with its content,
    or None where it is not there or not a JSON object.
    """
    documents: list[tuple[str, Optional[dict[str, Any]]]] = [(root_file_name, root)]
    seen = {root_file_name.lower()}
    queue = [(root_file_name, root)]
    while queue:
        document_path, document = queue.pop()
        for link in document.get('links') or []:
            if not isinstance(link, dict) or link.get('rel') != 'child':
                continue
            target = _resolve_inside(link.get('href'), document_path, children_folder)
            if target is None or not target.lower().endswith('.json') or target.lower() in seen:
                continue
            seen.add(target.lower())
            data = read_existing(target)
            child = _json_object(data) if data is not None else None
            documents.append((target, child))
            if child is not None:
                queue.append((target, child))
    return documents


def _previously_linked(root_file_name: str, root: dict[str, Any], children_folder: str, read_existing: Callable[[str], Optional[bytes]]) -> set[str]:
    """
    The files under `children_folder` the previous catalogue linked: each
    document a `child` link names, from the root down, each style asset,
    thumbnail and copied data, PMTiles and CSV asset of a Collection among
    them, each image copy a style names beside it, each logo copy an `icon`
    link names, and each README.md and AGENTS.md a document links.
    """
    linked: set[str] = set()
    for document_path, document in _previous_documents(root_file_name, root, children_folder, read_existing):
        if document_path != root_file_name:
            linked.add(document_path)
        for link in (document or {}).get('links') or []:
            if isinstance(link, dict) and link.get('rel') in _FILE_LINK_RELS:
                target = _resolve_inside(link.get('href'), document_path, children_folder)
                if target is not None:
                    linked.add(target)
        if document is not None and document.get('type') == 'Collection' and isinstance(document.get('assets'), dict):
            for asset in document['assets'].values():
                roles = (asset.get('roles') or []) if isinstance(asset, dict) else []
                if any(role in roles for role in ('style', 'data', 'visual', 'table', THUMBNAIL_ROLE)):
                    target = _resolve_inside(asset.get('href'), document_path, children_folder)
                    if target is not None:
                        linked.add(target)
                        if 'style' in roles:
                            linked |= _style_image_copies(target, read_existing(target))
    return linked


# The links naming a file the export writes: a logo, and the README.md and AGENTS.md beside each document.
_FILE_LINK_RELS = ('icon', README_REL, AGENTS_REL)


def _resolve_inside(href: Any, document_path: str, children_folder: str) -> Optional[str]:
    """A relative href in the document at `document_path`, as a path from the chosen folder, where it is under `children_folder`, and None otherwise."""
    if not isinstance(href, str) or not href or href[0] in '/?#' or _SCHEME.match(href) or _DRIVE.match(href):
        return None
    relative = unquote(re.split(r'[?#]', href, maxsplit=1)[0])
    if '\\' in relative or '\x00' in relative:
        return None
    resolved = posixpath.normpath(posixpath.join(posixpath.dirname(document_path), relative))
    return resolved if resolved.startswith(f'{children_folder}/') else None


# The links `split_catalogue` writes from each document's own place.
_PLACED_RELS = ('self', 'root', 'parent', 'child')


def _rebase_hrefs(catalogue: dict[str, Any], children_folder: str) -> None:
    """
    Rewrites every other relative href in the catalogue, in each link and
    asset, which names a file from the chosen folder, to name it from
    `children_folder`, where an export's root document is: a file under that
    folder by its path inside it, and any other through `..`.
    """
    for node in _nodes(catalogue):
        for link in node.get('links') or []:
            if isinstance(link, dict) and link.get('rel') not in _PLACED_RELS and isinstance(link.get('href'), str):
                link['href'] = _rebased(link['href'], children_folder)
        for asset in (node.get('assets') or {}).values():
            if isinstance(asset, dict) and isinstance(asset.get('href'), str):
                asset['href'] = _rebased(asset['href'], children_folder)


def _rebased(href: str, children_folder: str) -> str:
    """A relative href from the chosen folder as an href from `children_folder`, one folder inside it; any other href as it is."""
    if not _is_path_href(href):
        return href
    cut = re.search(r'[?#]', href)
    rest = href[cut.start():] if cut else ''
    ups, segments = _resolve_path(href[:cut.start()] if cut else href)
    if ups == 0 and len(segments) > 1 and unquote(segments[0]) == children_folder:
        return './' + '/'.join(segments[1:]) + rest
    return '../' * (ups + 1) + '/'.join(segments) + rest


def _nodes(catalog: dict[str, Any]):
    """The Catalog and every Catalog and Collection in it."""
    yield catalog
    yield from catalog.get('collections') or []
    for child in catalog.get('catalogs') or []:
        yield from _nodes(child)
