"""
Copying a layer's data into the chosen folder, for an export of the catalogue
with its data (`desktop.export_catalogue`). `publish.plan_publication` says
which layers to copy; this writes each copy with QGIS and gives what the
catalogue records of it.

- The formats are the ones the project ticks, GeoParquet, FlatGeobuf,
  GeoPackage and GeoJSON for the layer's data, CSV as a table for
  spreadsheets, and PMTiles for viewing it on a web map (`copy_formats`). GeoParquet is written only where this QGIS's GDAL writes
  it with the bounding-box column Portolan asks for, with its rows sorted in
  space and compressed with zstd where GDAL offers them; where it cannot,
  FlatGeobuf is written in its place. The first format is the layer's data.
- The GeoParquet copy of a table with no geometry that is a relation's
  child holds its rows in the order of their parent features in the
  parent's copy, in row groups of `TABLE_ROW_GROUP_SIZE` rows
  (`_in_parent_order`), so the records of parent features near one another
  sit in the same few row groups. Its other copies keep the table's order,
  as a GeoPackage lists its records by their ids. A parent is copied before
  the tables that follow it.
- The FlatGeobuf copy of a table with no geometry has no spatial index, as
  GDAL refuses a feature with no geometry in a file with one.
- PMTiles is written by tippecanoe where it is installed, which thins the
  features evenly at the smaller zooms, and by GDAL otherwise, from the
  smallest zoom at which no tile needs thinning (`fitting_zooms`), as GDAL
  thins tile by tile.
- A copy holds what the project shows: the layer's filter applies, as QGIS
  reads the layer, and the fields QGIS Server excludes are left out. Its
  geometry is in WGS84 (`publish.COPY_CRS`).
- A raster layer is copied as a cloud-optimised GeoTIFF whatever the formats
  ticked (`_write_cog`): its cell values as QGIS reads them, in its own
  coordinate system, with overviews and each band's statistics in the file.
  It keeps every value unless the project's imagery quality or the layer's
  own error limit says otherwise (`raster_copies.py`), and its lineage says
  how it was compressed where it keeps less.
- Each copy is written to a temporary file beside where it goes, and moved
  into place only once every copy is made (`place_copies`), so a cancelled
  export changes nothing.
- A copy the same as the one already in place is not moved: the earlier
  file is kept as it is, so a sync sees nothing to upload. A copy is the
  same where its checksum is the earlier copy's, or, for FlatGeobuf and
  GeoPackage, whose headers hold the coordinate system as GDAL writes it on
  that thread and, for GeoPackage, the time of writing, where it holds the
  same layer, coordinate system, fields and features (`_same_data`). So
  that an unchanged layer gives an identical file, GDAL's PMTiles is named
  by the layer id and tippecanoe runs on fixed file names in a folder of its
  own, as both write a name into the file. A GeoPackage copy's
  `last_change` is the source's last change where known
  (`source_last_edit`).
- Each copy says how it was made (`copy_processing`): the software's
  versions, the fields and filter, and `COPY_FORMAT_VERSION`, raised when a
  change to this module changes what a copy of the same data holds, so an
  export copies a layer again for that and not for a new plugin version.

`copy_layers` makes no use of a project, so it can run in a `QgsTask` off the
main thread: it opens each layer afresh from its source.
"""

from __future__ import annotations

import configparser
import math
import os
import shutil
import sqlite3
import tempfile
import uuid
from dataclasses import dataclass, field
from typing import Any, Optional

from qgis.core import (
    Qgis,
    QgsCoordinateReferenceSystem,
    QgsFeatureRequest,
    QgsCoordinateTransform,
    QgsCoordinateTransformContext,
    QgsField,
    QgsFields,
    QgsProviderRegistry,
    QgsRasterBlockFeedback,
    QgsRasterDataProvider,
    QgsRasterFileWriter,
    QgsRasterLayer,
    QgsRasterPipe,
    QgsVectorFileWriter,
    QgsVectorLayer,
    QgsWkbTypes,
)

from qgis.PyQt.QtCore import QMetaType, QProcess, Qt, QVariant

from .file_fields import file_checksum
from .publish import COPY_CRS, GEOPARQUET_GEOMETRY_COLUMN, PMTILES_CRS, CopiedData, ParentOrder, copy_layer_name, copy_path, read_data_file
from .qgis_inputs import NO_GEOMETRY
from .raster_copies import FLOATING_POINT, LOSSLESS_OPTIONS, Compression, RasterShape


# The formats a copy can be written in, by id, in the order a layer's copies are listed: the first ticked is the layer's data.
GEOPARQUET = 'geoparquet'
FLATGEOBUF = 'flatgeobuf'
GEOPACKAGE = 'geopackage'
GEOJSON = 'geojson'
CSV = 'csv'
PMTILES = 'pmtiles'
FORMAT_IDS = (GEOPARQUET, FLATGEOBUF, GEOPACKAGE, GEOJSON, CSV, PMTILES)
# The formats a layer's data is written in; PMTiles is a copy for viewing.
DATA_FORMAT_IDS = (GEOPARQUET, FLATGEOBUF, GEOPACKAGE, GEOJSON, CSV)
# A raster layer's one copy, and its file extension.
COG = 'cog'
COG_EXTENSION = 'tif'
# The COG's options, DEFLATE with a predictor unless a choice of the project's or the layer's says otherwise, come from
# `raster_copies.raster_compression`.

# The version of how this plugin makes a copy, written as each copy's `processing:version` (`copy_processing`).
# Raise it with any change that changes what a copy of the same data holds, such as a format's GDAL creation
# options, the CSV's columns, the PMTiles zooms or tippecanoe's options, or the COG's options; a change of the
# plugin's version alone does not. An export copies again each layer whose copies give another (`publish.unchanged_copies`).
COPY_FORMAT_VERSION = '1'

# The rows in each row group of a GeoParquet copy of a table that follows its parent's order (`_in_parent_order`), where
# GDAL's default is 65,536: small enough that one map view's parents have their records in a few row groups, and large
# enough that the file is not much larger than in the table's order.
TABLE_ROW_GROUP_SIZE = 8_192


@dataclass(frozen=True)
class CopyFormat:
    """A format a copy is written in: its id, the GDAL driver, its file extension and its layer creation options."""

    id: str
    driver: str
    extension: str
    layer_options: tuple[str, ...]


@dataclass(frozen=True)
class LayerSource:
    """
    What opens a layer again: its id, name, source and provider as QGIS gives
    them, and the fields its copy leaves out; whether it is a raster layer;
    when its source's data last changed, where known (`source_last_edit`);
    the checksum of each earlier copy, by its path from the chosen folder;
    how its copies are made (`copy_processing`); and, for a table with no
    geometry that is a relation's child, the relation whose parent's order
    its rows follow (`parent_order`); and, for a raster layer, how its copy
    is compressed (`raster_copies.raster_compression`).
    """

    layer_id: str
    name: str
    source: str
    provider: str
    hidden_fields: frozenset[str] = frozenset()
    raster: bool = False
    last_edit: Optional[str] = None
    previous: dict[str, str] = field(default_factory=dict)
    processing: Optional[dict[str, Any]] = None
    parent_order: Optional[ParentOrder] = None
    compression: Optional[Compression] = None


@dataclass
class Copies:
    """
    What `copy_layers` made: each layer's copies by layer id, each with its
    temporary file, or an empty path where the earlier file is identical and
    kept; the layers all of whose copies were identical; and each failure with
    why.
    """

    made: dict[str, list[tuple[str, CopiedData]]] = field(default_factory=dict)
    unchanged: set[str] = field(default_factory=set)
    failed: dict[str, str] = field(default_factory=dict)
    cancelled: bool = False


def _creation_options(driver_name: str) -> str:
    from osgeo import gdal

    driver = gdal.GetDriverByName(driver_name)
    if driver is None or driver.GetMetadataItem('DCAP_CREATE') != 'YES':
        return ''
    return driver.GetMetadataItem('DS_LAYER_CREATIONOPTIONLIST') or ''


def writable_formats() -> dict[str, CopyFormat]:
    """
    The formats this QGIS writes a copy in, by id: GeoParquet where GDAL's
    Parquet driver writes the bounding-box column (`WRITE_COVERING_BBOX`, GDAL
    3.9 and later), with its rows sorted in space (`SORT_BY_BBOX`) and zstd
    where offered, FlatGeobuf, GeoPackage, GeoJSON (RFC 7946) and CSV, and
    PMTiles where tippecanoe or GDAL writes it.
    """
    formats: dict[str, CopyFormat] = {}
    options = _creation_options('Parquet')
    if 'WRITE_COVERING_BBOX' in options:
        # The geometry column is named as the copy's asset declares it, `GEOPARQUET_GEOMETRY_COLUMN`, GDAL's default name.
        layer_options = ['WRITE_COVERING_BBOX=YES', f'GEOMETRY_NAME={GEOPARQUET_GEOMETRY_COLUMN}']
        if 'SORT_BY_BBOX' in options:
            layer_options.append('SORT_BY_BBOX=YES')
        if 'ZSTD' in options:
            layer_options.append('COMPRESSION=ZSTD')
        formats[GEOPARQUET] = CopyFormat(GEOPARQUET, 'Parquet', 'parquet', tuple(layer_options))
    formats[FLATGEOBUF] = CopyFormat(FLATGEOBUF, 'FlatGeobuf', 'fgb', ('SPATIAL_INDEX=YES',))
    formats[GEOPACKAGE] = CopyFormat(GEOPACKAGE, 'GPKG', 'gpkg', ())
    formats[GEOJSON] = CopyFormat(GEOJSON, 'GeoJSON', 'geojson', ('RFC7946=YES',))
    # A table for spreadsheets: a byte order mark, so Excel reads it as UTF-8, no geometry, and X and Y columns last for a point layer (`_write_points_csv`).
    formats[CSV] = CopyFormat(CSV, 'CSV', 'csv', ('WRITE_BOM=YES',))
    if tippecanoe() is not None or _creation_options('PMTiles'):
        formats[PMTILES] = CopyFormat(PMTILES, 'PMTiles', 'pmtiles', ())
    return formats


def tippecanoe() -> Optional[str]:
    """tippecanoe's path, where it is installed on the PATH."""
    return shutil.which('tippecanoe')


def default_formats() -> list[str]:
    """The formats a project ticks until it chooses: GeoParquet where this QGIS writes it and FlatGeobuf otherwise, and PMTiles where it can be written."""
    writable = writable_formats()
    return [GEOPARQUET if GEOPARQUET in writable else FLATGEOBUF] + ([PMTILES] if PMTILES in writable else [])


def copy_formats(chosen: list[str]) -> tuple[list[CopyFormat], bool]:
    """
    The formats to copy in, from the ids the project ticks, the layer's data
    first, and whether GeoParquet was ticked and FlatGeobuf written in its
    place, as this QGIS cannot write it. None where none is ticked.
    """
    writable = writable_formats()
    ids = [format_id for format_id in DATA_FORMAT_IDS if format_id in chosen and format_id in writable]
    fallback = GEOPARQUET in chosen and GEOPARQUET not in writable
    if fallback and FLATGEOBUF not in ids:
        ids.insert(0, FLATGEOBUF)
    if PMTILES in chosen and PMTILES in writable:
        ids.append(PMTILES)
    return [writable[format_id] for format_id in ids], fallback


def copy_layers(
    sources: list[LayerSource],
    folder: str,
    layer_folders: dict[str, str],
    formats: list[CopyFormat],
    transform_context: Optional[QgsCoordinateTransformContext] = None,
    feedback: Any = None,
) -> Copies:
    """
    Copies each vector layer in each format, and each raster layer as a COG,
    to a temporary file beside where its copy goes under `folder`, in the
    folder `layer_folders` gives its Collection by layer id (`copy_path`), and keeps
    the earlier file where the copy is identical to it. Stops between copies
    where `feedback` is cancelled, and removes what it made then.

    A layer with a `parent_order` is copied after its parent, its GeoParquet
    copy in the order of the parent's data copy: the one just made, or, for a
    parent not copied again, the one already in `folder`. Where there is none
    to read, as where the parent's copy failed, it keeps its own order and
    its copies' lineage does not say otherwise.
    """
    copies = Copies()
    context = transform_context or QgsCoordinateTransformContext()
    sources = _parents_first(sources)
    copied_ids = {source.layer_id for source in sources}
    data_format = next((format_ for format_ in formats if format_.id in DATA_FORMAT_IDS), None)
    # Each layer's data copy made by this export, by layer id: its temporary file, or the earlier file where that was kept.
    data_copies: dict[str, str] = {}
    for index, source in enumerate(sources):
        made: list[tuple[str, CopiedData]] = []
        ordered: Optional[QgsVectorLayer] = None
        processing = source.processing
        if source.parent_order is not None and not source.raster and any(format_.id == GEOPARQUET for format_ in formats):
            parent = source.parent_order.parent_id
            parent_copy = data_copies.get(parent)
            if parent_copy is None and parent not in copied_ids and parent in layer_folders and data_format is not None:
                earlier = os.path.join(folder, *copy_path(layer_folders[parent], parent, data_format.extension).split('/'))
                parent_copy = earlier if os.path.isfile(earlier) else None
            try:
                ordered = _in_parent_order(source, source.parent_order, parent_copy) if parent_copy is not None else None
            except Exception:  # noqa: BLE001 - a table that cannot follow its parent's order is copied in its own
                ordered = None
            if ordered is None:
                processing = _without_parent_order(processing, source.parent_order)
        for format_ in (_COG_FORMAT,) if source.raster else formats:
            if feedback is not None and feedback.isCanceled():
                copies.cancelled = True
                break
            relative = copy_path(layer_folders[source.layer_id], source.layer_id, format_.extension)
            target = os.path.join(folder, *relative.split('/'))
            try:
                if format_.id == COG:
                    temporary = _write_cog(source, target, feedback)
                elif format_.id == PMTILES:
                    temporary = _write_pmtiles(source, target, context, feedback)
                else:
                    temporary = _copy_one(source, target, format_, context, feedback, ordered if format_.id == GEOPARQUET else None)
            except Exception as error:  # noqa: BLE001 - one layer's failure is reported and the export goes on
                copies.failed[source.layer_id] = f'{type(error).__name__}: {error}'
                break
            if temporary is None:
                copies.cancelled = True
                break
            if temporary == '':
                continue
            if format_.id == GEOPACKAGE and source.last_edit is not None:
                _stamp_geopackage(temporary, source.last_edit)
            digest = file_checksum(temporary)
            earlier = source.previous.get(relative)
            if earlier is not None and os.path.isfile(target) and (earlier == digest or (format_.id in (FLATGEOBUF, GEOPACKAGE) and _same_data(target, temporary))):
                _remove(temporary)
                made.append(('', CopiedData(relative, os.path.getsize(target), earlier, source.last_edit, processing)))
                if format_ is data_format:
                    data_copies[source.layer_id] = target
                continue
            made.append((temporary, CopiedData(relative, os.path.getsize(temporary), digest, source.last_edit, processing)))
            if format_ is data_format:
                data_copies[source.layer_id] = temporary
        if source.layer_id in copies.failed or copies.cancelled:
            data_copies.pop(source.layer_id, None)
            for temporary, _copied in made:
                _remove(temporary)
            if copies.cancelled:
                break
            continue
        copies.made[source.layer_id] = made
        if made and all(temporary == '' for temporary, _copied in made):
            copies.unchanged.add(source.layer_id)
        if feedback is not None:
            feedback.setProgress(100 * (index + 1) / len(sources))
    if copies.cancelled:
        discard(copies)
    return copies


def _open(source: LayerSource) -> QgsVectorLayer:
    layer = QgsVectorLayer(source.source, source.name, source.provider)
    if not layer.isValid():
        raise RuntimeError(f'QGIS could not open {source.name} from its source')
    return layer


def _temporary_beside(target: str, extension: str) -> str:
    folder = os.path.dirname(target)
    os.makedirs(folder, exist_ok=True)
    return os.path.join(folder, f'.{os.path.basename(target)}.{uuid.uuid4().hex}.tmp.{extension}')


def _copy_one(source: LayerSource, target: str, format_: CopyFormat, context: QgsCoordinateTransformContext, feedback: Any, ordered: Optional[QgsVectorLayer] = None) -> Optional[str]:
    """
    Writes one layer's copy to a temporary file beside `target`, in WGS84,
    and returns its path, or None where `feedback` was cancelled during it.
    `ordered`, given for a GeoParquet copy, is the layer's rows in its
    parent's order (`_in_parent_order`), written in their place in row groups
    of `TABLE_ROW_GROUP_SIZE` rows.
    """
    layer = ordered if ordered is not None else _open(source)
    temporary = _temporary_beside(target, format_.extension)
    if format_.id == CSV and is_point_layer(layer):
        return _write_points_csv(layer, source, target, temporary, format_, context, feedback)
    layer_options = list(format_.layer_options)
    if format_.id == FLATGEOBUF and not layer.isSpatial():
        # GDAL refuses a feature with no geometry in a FlatGeobuf with a spatial index.
        layer_options = ['SPATIAL_INDEX=NO' if option == 'SPATIAL_INDEX=YES' else option for option in layer_options]
    if ordered is not None:
        layer_options.append(f'ROW_GROUP_SIZE={TABLE_ROW_GROUP_SIZE}')
    return _write(layer, source, temporary, format_.driver, layer_options, [], COPY_CRS, context, feedback, copy_layer_name(source.layer_id))


def _parents_first(sources: list[LayerSource]) -> list[LayerSource]:
    """The sources in their order, except that a layer with a `parent_order` comes after its parent, and its parent's parent."""
    by_id = {source.layer_id: source for source in sources}
    placed: list[LayerSource] = []
    done: set[str] = set()

    def place(source: LayerSource, seen: frozenset[str]) -> None:
        if source.layer_id in done:
            return
        parent = by_id.get(source.parent_order.parent_id) if source.parent_order is not None else None
        if parent is not None and parent.layer_id not in seen:
            place(parent, seen | {source.layer_id})
        if source.layer_id not in done:
            done.add(source.layer_id)
            placed.append(source)

    for source in sources:
        place(source, frozenset())
    return placed


def _in_parent_order(source: LayerSource, parent_order: ParentOrder, parent_copy: str) -> Optional[QgsVectorLayer]:
    """
    A table with no geometry as a memory layer with its rows in the order of
    their parent features in `parent_copy`, the parent's data copy, joined by
    `parent_order`'s fields: the records of the parent's first feature
    first, each parent's records in the table's order, and the records with
    no parent in the copy last, in the table's order. None for a layer with
    geometry, which its GeoParquet copy sorts in space, and where the parent's
    copy cannot be read or lacks one of the fields.
    """
    layer = _open(source)
    if layer.isSpatial():
        return None
    positions = _parent_positions(parent_copy, [parent for _child, parent in parent_order.fields])
    if positions is None:
        return None
    indexes = [layer.fields().indexOf(child) for child, _parent in parent_order.fields]
    if any(index < 0 for index in indexes):
        return None
    unmatched = len(positions)
    features = sorted(layer.getFeatures(QgsFeatureRequest()), key=lambda feature: positions.get(_join_key([feature.attribute(index) for index in indexes]), unmatched))
    ordered = QgsVectorLayer('None', layer.name(), 'memory')
    provider = ordered.dataProvider()
    if not provider.addAttributes(layer.fields().toList()):
        return None
    ordered.updateFields()
    if [field_.name() for field_ in ordered.fields()] != [field_.name() for field_ in layer.fields()] or not provider.addFeatures(features):
        return None
    return ordered


def _parent_positions(parent_copy: str, fields: list[str]) -> Optional[dict[tuple[Any, ...], int]]:
    """Each join key in the parent's data copy, by the position of its first feature; None where the copy cannot be opened or lacks one of `fields`."""
    parent = QgsVectorLayer(parent_copy, 'parent', 'ogr')
    if not parent.isValid():
        return None
    indexes = [parent.fields().indexOf(name) for name in fields]
    if any(index < 0 for index in indexes):
        return None
    request = QgsFeatureRequest()
    request.setFlags(NO_GEOMETRY)
    request.setSubsetOfAttributes(indexes)
    positions: dict[tuple[Any, ...], int] = {}
    for position, feature in enumerate(parent.getFeatures(request)):
        key = _join_key([feature.attribute(index) for index in indexes])
        if key is not None:
            positions.setdefault(key, position)
    return positions


def _join_key(values: list[Any]) -> Optional[tuple[Any, ...]]:
    """
    The values a feature joins by, as a key a parent's copy and a child's
    source give alike: a whole number as an integer, whether it was read as
    one or as a decimal, a date or time in ISO 8601, and anything else as its
    text. None where one is NULL, as a relation joins no feature by NULL.
    """
    key = []
    for value in values:
        if value is None or (hasattr(value, 'isNull') and value.isNull()):
            return None
        if isinstance(value, bool):
            key.append(str(value))
        elif isinstance(value, float) and value.is_integer():
            key.append(int(value))
        elif isinstance(value, (int, float)):
            key.append(value)
        elif hasattr(value, 'toString') and hasattr(value, 'isValid'):
            key.append(value.toString(Qt.DateFormat.ISODate))
        else:
            key.append(str(value))
    return tuple(key)


def _without_parent_order(processing: Optional[dict[str, Any]], parent_order: ParentOrder) -> Optional[dict[str, Any]]:
    """How a copy was made, for a table that was to follow its parent's order and keeps its own: its lineage without saying so."""
    if processing is None:
        return None
    lineage = processing.get('processing:lineage')
    clause = parent_order_lineage(parent_order)
    if not isinstance(lineage, str) or clause not in lineage:
        return processing
    return {**processing, 'processing:lineage': lineage.replace(clause, '')}


def parent_order_lineage(parent_order: ParentOrder) -> str:
    """What a table's lineage adds where its GeoParquet copy's rows follow its parent's order (`copy_processing`)."""
    return f', its GeoParquet rows in the order of their parent features in {parent_order.parent_title}'


def is_point_layer(layer: QgsVectorLayer) -> bool:
    """Whether a layer holds one point a feature, the one kind whose CSV copy gets coordinate columns; a multipoint layer does not."""
    return layer.isSpatial() and QgsWkbTypes.displayString(QgsWkbTypes.flatType(layer.wkbType())) == 'Point'


def coordinate_columns(field_names: list[str]) -> tuple[str, str]:
    """The names of a point layer's CSV coordinate columns: `X` and `Y`, or `X_WGS84` and `Y_WGS84` where a field of the layer is named `X` or `Y` in any case."""
    return ('X_WGS84', 'Y_WGS84') if {name.lower() for name in field_names} & {'x', 'y'} else ('X', 'Y')


def _write_points_csv(layer: QgsVectorLayer, source: LayerSource, target: str, temporary: str, format_: CopyFormat, context: QgsCoordinateTransformContext, feedback: Any) -> Optional[str]:
    """
    Writes a point layer's CSV copy with its longitude and latitude as the
    last two columns (`coordinate_columns`). The points are first written in
    WGS84 to a temporary FlatGeobuf, as every copy's geometry is, and the
    columns read from it, so they match the other copies.
    """
    points = _temporary_beside(target, 'fgb')
    try:
        # Without a spatial index, which would sort the points by place, so the rows keep the layer's order.
        if _write(layer, source, points, 'FlatGeobuf', ['SPATIAL_INDEX=NO'], [], COPY_CRS, context, feedback) is None:
            return None
        located = QgsVectorLayer(points, source.name, 'ogr')
        if not located.isValid():
            raise RuntimeError(f'QGIS could not read the points of {source.name} back')
        x, y = coordinate_columns(located.fields().names())
        located.addExpressionField('x($geometry)', QgsField(x, _DOUBLE))
        located.addExpressionField('y($geometry)', QgsField(y, _DOUBLE))
        return _write(located, source, temporary, format_.driver, list(format_.layer_options), [], COPY_CRS, context, feedback)
    finally:
        _remove(points)


def _write(layer: QgsVectorLayer, source: LayerSource, temporary: str, driver: str, layer_options: list[str], dataset_options: list[str], crs: str, context: QgsCoordinateTransformContext, feedback: Any, layer_name: str = '') -> Optional[str]:
    """Writes the layer, with its filter and without its hidden fields, to `temporary` with GDAL's `driver` in `crs`; None where `feedback` was cancelled."""
    options = QgsVectorFileWriter.SaveVectorOptions()
    options.driverName = driver
    options.fileEncoding = 'UTF-8'
    options.layerOptions = layer_options
    options.datasourceOptions = dataset_options
    if layer_name:
        options.layerName = layer_name
    options.attributes = [index for index, field_ in enumerate(layer.fields()) if field_.name() not in source.hidden_fields]
    options.ct = QgsCoordinateTransform(layer.crs(), QgsCoordinateReferenceSystem(crs), context)
    if feedback is not None:
        options.feedback = feedback
    result = QgsVectorFileWriter.writeAsVectorFormatV3(layer, temporary, context, options)
    error_code, error_message = result[0], result[1]
    if feedback is not None and feedback.isCanceled():
        _remove(temporary)
        return None
    if error_code != _NO_ERROR:
        _remove(temporary)
        raise RuntimeError(error_message or f'QGIS could not write {source.name} as {driver}')
    return temporary


# GDAL's MVT and PMTiles writers thin a tile over 500,000 bytes (`MAX_SIZE`) or 200,000 features (`MAX_FEATURES`).
# A zoom is taken to fit where the densest tile's estimated size is within 80% of the first, and its features within the second.
_TILE_BYTES = 400_000
_TILE_FEATURES = 200_000
# The largest zoom: no smaller than 13, where a tile's 4096 units are about a metre on the ground, and no larger than 16,
# at the first zoom from 13 where the densest tile holds 2,000 features or fewer.
_PRECISE_ZOOM = 13
_DETAILED_TILE_FEATURES = 2_000
_LARGEST_ZOOM = 16
# A tile range wider than this many tiles for one feature is not counted: such a feature is rare and its share of any one tile small.
_COUNTED_TILES = 4_096


def fitting_zooms(features: Any) -> tuple[int, int]:
    """
    The smallest and largest zoom to write PMTiles for with GDAL, from each
    feature's WGS84 box and estimated encoded size in bytes, as
    `(xmin, ymin, xmax, ymax, size)`. The smallest is the first at which the
    densest tile fits within what GDAL writes without thinning; where none
    does, both are the largest.
    """
    counts: list[dict[tuple[int, int], int]] = [{} for _ in range(_LARGEST_ZOOM + 1)]
    sizes: list[dict[tuple[int, int], int]] = [{} for _ in range(_LARGEST_ZOOM + 1)]
    for xmin, ymin, xmax, ymax, size in features:
        for zoom in range(_LARGEST_ZOOM + 1):
            x0, y1 = _tile(xmin, ymin, zoom)
            x1, y0 = _tile(xmax, ymax, zoom)
            if (x1 - x0 + 1) * (y1 - y0 + 1) > _COUNTED_TILES:
                continue
            for x in range(x0, x1 + 1):
                for y in range(y0, y1 + 1):
                    counts[zoom][(x, y)] = counts[zoom].get((x, y), 0) + 1
                    sizes[zoom][(x, y)] = sizes[zoom].get((x, y), 0) + size
    densest = [max(level.values(), default=0) for level in counts]
    largest_size = [max(level.values(), default=0) for level in sizes]
    largest = next((zoom for zoom in range(_PRECISE_ZOOM, _LARGEST_ZOOM + 1) if densest[zoom] <= _DETAILED_TILE_FEATURES), _LARGEST_ZOOM)
    smallest = next((zoom for zoom in range(largest + 1) if densest[zoom] <= _TILE_FEATURES and largest_size[zoom] <= _TILE_BYTES), largest)
    return smallest, largest


def _tile(longitude: float, latitude: float, zoom: int) -> tuple[int, int]:
    """The Web Mercator tile holding a point at a zoom."""
    latitude = max(-85.0511, min(85.0511, latitude))
    count = 1 << zoom
    x = int((longitude + 180.0) / 360.0 * count)
    y = int((1.0 - math.asinh(math.tan(math.radians(latitude))) / math.pi) / 2.0 * count)
    return min(max(x, 0), count - 1), min(max(y, 0), count - 1)


def _feature_boxes(layer: QgsVectorLayer, source: LayerSource, context: QgsCoordinateTransformContext) -> Any:
    """Each feature's WGS84 box and estimated encoded size: 8 bytes, 4 for each vertex, and the text of each attribute the copy keeps."""
    transform = QgsCoordinateTransform(layer.crs(), QgsCoordinateReferenceSystem('EPSG:4326'), context)
    kept = [index for index, field_ in enumerate(layer.fields()) if field_.name() not in source.hidden_fields]
    for feature in layer.getFeatures(QgsFeatureRequest()):
        geometry = feature.geometry()
        if geometry is None or geometry.isEmpty():
            continue
        box = transform.transformBoundingBox(geometry.boundingBox())
        attributes = feature.attributes()
        size = 8 + 4 * geometry.constGet().nCoordinates() + sum(len(str(attributes[index])) for index in kept if attributes[index] is not None)
        yield box.xMinimum(), box.yMinimum(), box.xMaximum(), box.yMaximum(), size


def _write_pmtiles(source: LayerSource, target: str, context: QgsCoordinateTransformContext, feedback: Any) -> Optional[str]:
    """
    Writes a layer's PMTiles copy, its one tile layer named by
    `copy_layer_name`, to a temporary file beside `target`, and returns its
    path; None where `feedback` was cancelled, and an empty path for a layer
    with no geometry, which has no PMTiles copy.
    """
    layer = _open(source)
    if not layer.isSpatial():
        return ''
    name = copy_layer_name(source.layer_id)
    temporary = _temporary_beside(target, 'pmtiles')
    program = tippecanoe()
    if program is None:
        smallest, largest = fitting_zooms(_feature_boxes(layer, source, context))
        return _write(layer, source, temporary, 'PMTiles', [], [f'MINZOOM={smallest}', f'MAXZOOM={largest}', f'NAME={name}'], PMTILES_CRS, context, feedback, name)
    # tippecanoe writes its command line into the file, so it runs on the same file names each time, in a folder of its own.
    work = tempfile.mkdtemp(prefix='.quac-', dir=os.path.dirname(temporary))
    features = os.path.join(work, 'features.fgb')
    tiles = os.path.join(work, 'tiles.pmtiles')
    try:
        if _write(layer, source, features, 'FlatGeobuf', [], [], 'EPSG:4326', context, feedback) is None:
            return None
        arguments = [
            '--quiet', '--force', '--output=tiles.pmtiles', f'--layer={name}',
            '--minimum-zoom=0', '-zg', f'--smallest-maximum-zoom-guess={_PRECISE_ZOOM}',
            '--drop-densest-as-needed', '--extend-zooms-if-still-dropping', 'features.fgb',
        ]
        process = QProcess()
        process.setWorkingDirectory(work)
        process.start(program, arguments)
        if not process.waitForStarted(30_000):
            raise RuntimeError(f'tippecanoe could not be started: {process.errorString()}')
        while not process.waitForFinished(500):
            if process.state() == _NOT_RUNNING:
                break
            if feedback is not None and feedback.isCanceled():
                process.kill()
                process.waitForFinished(30_000)
                return None
        errors = bytes(process.readAllStandardError()).decode('utf-8', 'replace').strip()
        if process.exitCode() != 0 or not os.path.isfile(tiles):
            raise RuntimeError(f'tippecanoe could not write {source.name}: {errors or process.errorString()}')
        os.replace(tiles, temporary)
        return temporary
    finally:
        shutil.rmtree(work, ignore_errors=True)


_COG_FORMAT = CopyFormat(COG, 'COG', COG_EXTENSION, ())


def _write_cog(source: LayerSource, target: str, feedback: Any) -> Optional[str]:
    """
    Writes a raster layer's copy as a cloud-optimised GeoTIFF to a temporary
    file beside `target`, and returns its path, or None where `feedback` was
    cancelled. QGIS writes the cell values its provider reads to a tiled
    GeoTIFF, GDAL works out each band's statistics into it, and GDAL's COG
    driver copies that with overviews, compressed as `source.compression`
    says. A copy written as WebP keeps no no-data value, since WebP changes
    the cells at an area's edge: a fourth band the layer marks as alpha
    stays one, and where the compression says so, the cells the first band's
    no-data value leaves out become an alpha band.
    """
    from osgeo import gdal

    if gdal.GetDriverByName('COG') is None:
        raise RuntimeError("this version of QGIS can't write a cloud-optimised GeoTIFF")
    layer = QgsRasterLayer(source.source, source.name, source.provider)
    if not layer.isValid():
        raise RuntimeError(f'QGIS could not open {source.name} from its source')
    provider = layer.dataProvider()
    if not provider.capabilities() & _SIZE:
        raise RuntimeError(f'{source.name} gives an image to draw rather than cells to copy, as a map service does')
    temporary = _temporary_beside(target, COG_EXTENSION)
    cells = _temporary_beside(target, 'cells.tif')
    with_alpha = _temporary_beside(target, 'alpha.vrt')
    compression = source.compression or Compression(LOSSLESS_OPTIONS)
    webp = 'COMPRESS=WEBP' in compression.options
    cells_feedback = None
    try:
        writer = QgsRasterFileWriter(cells)
        writer.setOutputFormat('GTiff')
        (getattr(writer, 'setCreationOptions', None) or writer.setCreateOptions)(['TILED=YES', 'COMPRESS=DEFLATE', 'BIGTIFF=IF_SAFER'])
        pipe = QgsRasterPipe()
        if not pipe.set(provider.clone()):
            raise RuntimeError(f'QGIS could not read the cells of {source.name}')
        # `writeRaster` takes a raster block feedback, which follows the export's: its cancel, and its progress for the first half.
        if feedback is not None and feedback.isCanceled():
            return None
        cells_feedback = QgsRasterBlockFeedback()
        if feedback is not None:
            feedback.canceled.connect(cells_feedback.cancel)
            cells_feedback.progressChanged.connect(lambda done: feedback.setProgress(done / 2))
        error = writer.writeRaster(pipe, provider.xSize(), provider.ySize(), provider.extent(), provider.crs(), QgsCoordinateTransformContext(), cells_feedback)
        if feedback is not None and feedback.isCanceled():
            return None
        if error != _RASTER_NO_ERROR:
            raise RuntimeError(f'QGIS could not write the cells of {source.name}: {error}')
        dataset = gdal.Open(cells, gdal.GA_Update)
        if dataset is None:
            raise RuntimeError(f'GDAL could not read the cells of {source.name}: {gdal.GetLastErrorMsg()}')
        for band in range(1, dataset.RasterCount + 1):
            dataset.GetRasterBand(band).ComputeStatistics(False)
        if webp and dataset.RasterCount == 4:
            # QGIS's writer may not mark the layer's alpha band as one, and WebP keeps a fourth band only as alpha.
            dataset.GetRasterBand(4).SetColorInterpretation(gdal.GCI_AlphaBand)
        no_data = dataset.GetRasterBand(1).GetNoDataValue() is not None
        dataset = None
        copy_from = cells
        if compression.alpha_from_no_data and no_data:
            # The first band's no-data cells as a fourth band, an alpha band, which WebP keeps exactly as it blurs the rest.
            alpha = gdal.Translate(with_alpha, cells, format='VRT', bandList=[1, 2, 3, 'mask,1'], noData='none')
            if alpha is None:
                raise RuntimeError(f'GDAL could not mark the no-data cells of {source.name}: {gdal.GetLastErrorMsg()}')
            alpha.GetRasterBand(4).SetColorInterpretation(gdal.GCI_AlphaBand)
            # Letting go of the dataset writes the VRT.
            alpha = None
            copy_from = with_alpha

        def progress(done: float, _message: Any, _data: Any) -> int:
            if feedback is None:
                return 1
            feedback.setProgress(50 + 50 * done)
            return 0 if feedback.isCanceled() else 1

        # Lossy WebP keeps no no-data value, since it can turn a cell inside the area into that value; lossless WebP keeps it.
        copied = gdal.Translate(temporary, copy_from, format='COG', creationOptions=list(compression.options), callback=progress, **({'noData': 'none'} if webp and compression.lossy else {}))
        failure = gdal.GetLastErrorMsg()
        written = copied is not None
        # Letting go of the dataset closes the file.
        copied = None
        if feedback is not None and feedback.isCanceled():
            _remove(temporary)
            return None
        if not written:
            _remove(temporary)
            raise RuntimeError(f'GDAL could not write {source.name} as a cloud-optimised GeoTIFF: {failure}')
        return temporary
    finally:
        if cells_feedback is not None and feedback is not None:
            feedback.canceled.disconnect(cells_feedback.cancel)
        _remove(with_alpha)
        _remove(cells)
        _remove(f'{cells}.aux.xml')


def place_copies(copies: Copies, folder: str) -> dict[str, list[CopiedData]]:
    """Moves each copy from its temporary file into place, over the earlier copy, leaving an identical earlier copy as it is, and returns the copies by layer id."""
    placed: dict[str, list[CopiedData]] = {}
    for layer_id, made in copies.made.items():
        for temporary, copied in made:
            if temporary:
                os.replace(temporary, os.path.join(folder, *copied.path.split('/')))
        placed[layer_id] = [copied for _temporary, copied in made]
    return placed


def discard(copies: Copies) -> None:
    """Removes every temporary file the copies were written to."""
    for made in copies.made.values():
        for temporary, _copied in made:
            if temporary:
                _remove(temporary)
    copies.made.clear()


# Each by its scoped name, which Qt 5 and Qt 6 both take. A raster provider's capabilities are in `Qgis.RasterInterfaceCapability` where QGIS has it, and in `QgsRasterDataProvider.Capability` before it.
_NOT_RUNNING = QProcess.ProcessState.NotRunning
_SIZE = (getattr(Qgis, 'RasterInterfaceCapability', None) or QgsRasterDataProvider.Capability).Size
_RASTER_NO_ERROR = Qgis.RasterFileWriterResult.Success

# A field of decimal numbers: `QgsField` takes a `QMetaType.Type` from QGIS 3.38 and a `QVariant.Type` before it.
_DOUBLE = QMetaType.Type.Double if Qgis.QGIS_VERSION_INT >= 33800 else QVariant.Double

_NO_ERROR = QgsVectorFileWriter.WriterError.NoError


# The parts of a shapefile whose change changes the layer.
_SHAPEFILE_PARTS = ('.shp', '.shx', '.dbf', '.prj', '.cpg')


def source_last_edit(layer: Any) -> Optional[str]:
    """
    When a layer's source data last changed, as an RFC 3339 time in UTC, or
    None where it cannot be told, such as for a database table or a web
    service. A GeoPackage table gives its `last_change` in `gpkg_contents`,
    which GDAL updates when the table is edited; a shapefile, the latest
    change to its parts; any other file read through GDAL or as delimited
    text, the file's last change.
    """
    provider = layer.providerType()
    if provider not in ('ogr', 'gdal', 'delimitedtext'):
        return None
    path = QgsProviderRegistry.instance().decodeUri(provider, layer.source()).get('path') or ''
    if not os.path.isfile(path):
        return None
    if provider == 'ogr' and path.lower().endswith('.gpkg'):
        table = QgsProviderRegistry.instance().decodeUri(provider, layer.source()).get('layerName')
        changed = _last_change(path, table)
        if changed is not None:
            return changed
    stem, extension = os.path.splitext(path)
    files = [stem + part for part in _SHAPEFILE_PARTS] if extension.lower() == '.shp' else [path]
    times = [facts.updated for facts in map(read_data_file, files) if facts is not None]
    return max(times) if times else None


def _last_change(path: str, table: Optional[str]) -> Optional[str]:
    """A GeoPackage table's `last_change`, or its one table's where `table` is None; None where the file is not a GeoPackage that gives it."""
    if not os.path.isfile(path):
        return None
    try:
        connection = sqlite3.connect(f'file:{path}?mode=ro', uri=True)
        try:
            rows = connection.execute('SELECT table_name, last_change FROM gpkg_contents').fetchall()
        finally:
            connection.close()
    except sqlite3.Error:
        return None
    values = [changed for name, changed in rows if table is None or name == table]
    return values[0] if len(values) == 1 and isinstance(values[0], str) else None


def _same_data(earlier: str, made: str) -> bool:
    """
    Whether two vector files hold the same data: the same layers, by name,
    each with the same geometry type, an equivalent coordinate system, the
    same fields, and the same features in the same order, each with the same
    geometry and values.
    """
    from osgeo import ogr

    first = ogr.Open(earlier)
    second = ogr.Open(made)
    try:
        if first is None or second is None or first.GetLayerCount() != second.GetLayerCount():
            return False
        for index in range(first.GetLayerCount()):
            one, other = first.GetLayer(index), second.GetLayer(index)
            if one.GetName() != other.GetName() or one.GetGeomType() != other.GetGeomType() or not _same_system(one.GetSpatialRef(), other.GetSpatialRef()):
                return False
            if _schema(one) != _schema(other) or one.GetFeatureCount() != other.GetFeatureCount():
                return False
            one.ResetReading()
            other.ResetReading()
            for feature, twin in zip(one, other):
                if _feature_data(feature) != _feature_data(twin):
                    return False
        return True
    finally:
        first = second = None


def _same_system(one: Any, other: Any) -> bool:
    if one is None or other is None:
        return one is None and other is None
    return bool(one.IsSame(other)) or (one.GetAuthorityName(None), one.GetAuthorityCode(None)) == (other.GetAuthorityName(None), other.GetAuthorityCode(None)) != (None, None)


def _schema(layer: Any) -> list[tuple[str, int, int, int]]:
    definition = layer.GetLayerDefn()
    return [(field_.GetName(), field_.GetType(), field_.GetSubType(), field_.GetWidth()) for field_ in (definition.GetFieldDefn(index) for index in range(definition.GetFieldCount()))]


def _feature_data(feature: Any) -> tuple[Any, ...]:
    geometry = feature.GetGeometryRef()
    return (bytes(geometry.ExportToIsoWkb()) if geometry is not None else None, *(feature.GetField(index) for index in range(feature.GetFieldCount())))


def _stamp_geopackage(path: str, when: str) -> None:
    """Sets the `last_change` of each table in a GeoPackage copy, in the GeoPackage's form, with milliseconds."""
    if when.endswith('Z') and '.' not in when:
        when = f'{when[:-1]}.000Z'
    connection = sqlite3.connect(path)
    try:
        with connection:
            connection.execute('UPDATE gpkg_contents SET last_change = ?', (when,))
    finally:
        connection.close()


def copy_processing(layer: Any, hidden_fields: frozenset[str], parent_order: Optional[ParentOrder] = None, compression: Optional[Compression] = None) -> dict[str, Any]:
    """
    The Processing extension's fields for a layer's copies: the software that
    made them, the plugin's, QGIS's and GDAL's versions, as
    `processing:software`; the copy format version, `COPY_FORMAT_VERSION`, as
    `processing:version`; and how, as `processing:lineage`: for a raster
    layer, how its copy is compressed, `compression`, where it keeps less
    than every value; for a vector
    layer, the fields copied, the layer's filter, and, for a table with no
    geometry with a `parent_order`, that its GeoParquet rows follow its
    parent's order (`_in_parent_order`), so an export copies such a table
    again where that changes. `parent_order` is given only where a
    GeoParquet copy is made. An export keeps a
    layer's copies where the copy format version, the lineage and GDAL's
    feature release are unchanged (`publish.unchanged_copies`).
    """
    from osgeo import gdal

    software = {'QUAC plugin for QGIS': plugin_version(), 'QGIS': Qgis.version().split('-')[0], 'GDAL': gdal.__version__}
    if isinstance(layer, QgsRasterLayer):
        lineage = (compression or Compression(LOSSLESS_OPTIONS)).lineage
    else:
        fields = layer.fields()
        names = [fields.at(index).name() for index in range(fields.count()) if fields.fieldOrigin(index) == _PROVIDER_ORIGIN and fields.at(index).name() not in hidden_fields]
        lineage = f"Copied from the layer's data by the QUAC plugin for QGIS, with the fields {', '.join(f'`{name}`' for name in names)}"
        if layer.subsetString():
            lineage += f', filtered by `{layer.subsetString()}`'
        if parent_order is not None and not layer.isSpatial():
            lineage += parent_order_lineage(parent_order)
        lineage += '.'
    return {'processing:software': software, 'processing:version': COPY_FORMAT_VERSION, 'processing:lineage': lineage}


def raster_shape(layer: QgsRasterLayer) -> RasterShape:
    """
    What decides how a raster layer's copy is compressed, from its provider:
    its bands, the first band's data type as the provider reads it, which is
    what its copy holds, whether the first band has a colour table, whether
    the last band is an alpha band, and whether the first band's source has a
    no-data value.
    """
    provider = layer.dataProvider()
    count = layer.bandCount()
    data_type = provider.dataType(1)
    names = {Qgis.DataType.Byte: 'Byte', Qgis.DataType.Float32: FLOATING_POINT[0], Qgis.DataType.Float64: FLOATING_POINT[1]}
    interpretation = Qgis.RasterColorInterpretation
    return RasterShape(
        count,
        next((name for type_, name in names.items() if data_type == type_), str(data_type)),
        colour_table=provider.colorInterpretation(1) == interpretation.PaletteIndex or bool(provider.colorTable(1)),
        alpha=count > 1 and provider.colorInterpretation(count) == interpretation.AlphaBand,
        no_data=provider.sourceHasNoDataValue(1),
    )


def has_cells(layer: Any) -> bool:
    """Whether a layer is a raster layer whose cells an export can copy, rather than one giving an image to draw, as a map service does (`_write_cog`)."""
    return isinstance(layer, QgsRasterLayer) and layer.isValid() and bool(layer.dataProvider().capabilities() & _SIZE)


def lossy_codecs() -> tuple[bool, bool]:
    """Whether this GDAL's COG driver writes WebP, and LERC_DEFLATE, which a copy compressed with some loss is written with (`raster_copies`)."""
    from osgeo import gdal

    driver = gdal.GetDriverByName('COG')
    options = (driver.GetMetadataItem('DMD_CREATIONOPTIONLIST') or '') if driver is not None else ''
    return 'WEBP' in options, 'LERC_DEFLATE' in options


def plugin_version() -> str:
    """The plugin's version, from its `metadata.txt`."""
    metadata = configparser.ConfigParser(interpolation=None)
    metadata.read(os.path.join(os.path.dirname(__file__), 'metadata.txt'), encoding='utf-8')
    return metadata.get('general', 'version', fallback='unknown')


# A field read from the layer's data rather than added by the project: `Qgis.FieldOrigin.Provider` where QGIS has it, and `QgsFields.FieldOrigin.OriginProvider` before it.
_FIELD_ORIGIN = getattr(Qgis, 'FieldOrigin', None)
_PROVIDER_ORIGIN = _FIELD_ORIGIN.Provider if _FIELD_ORIGIN is not None else QgsFields.FieldOrigin.OriginProvider


def _remove(file_path: str) -> None:
    try:
        os.remove(file_path)
    except OSError:
        pass

