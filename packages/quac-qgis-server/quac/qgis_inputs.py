"""What the plugin reads from QGIS rather than from the project's text: the stored text itself, what QGIS gives for each field, each layer's WGS84 box, the map canvas extent in WGS84, and a vector layer's time span and the column it is read from."""

from __future__ import annotations

import os
from datetime import datetime, timezone
from typing import Any, Callable, Optional

from qgis.core import Qgis, QgsCoordinateReferenceSystem, QgsCoordinateTransform, QgsCsException, QgsFeatureRequest, QgsReadWriteContext, QgsRectangle, QgsVectorLayer
from qgis.PyQt.QtCore import QBuffer, QDate, QDateTime, QIODevice, QMetaType, Qt, QVariant

from .access import LayerAnswer
from .publish import time_span, time_span_columns
from .quac_server.model.qgs_project import BoundingBox, MapExtent


def _read_write_mode() -> Any:
    flags = getattr(QIODevice, 'OpenModeFlag', QIODevice)
    return flags.ReadWrite


def stored_project(project: Any) -> tuple[str, bytes]:
    """
    The project's stored bytes, with the name `read_project_xml` reads them by:
    the file for a `.qgs` or `.qgz`, and the zip `QgsProjectStorage.readProject`
    gives for a project held in a storage backend such as PostgreSQL. It never
    writes or changes the project.
    """
    storage = project.projectStorage()
    if storage is not None:
        buffer = QBuffer()
        buffer.open(_read_write_mode())
        context = QgsReadWriteContext()
        if not storage.readProject(project.fileName(), buffer, context):
            messages = '; '.join(message.message() for message in context.takeMessages())
            raise RuntimeError(f'The project storage could not read the project: {messages}')
        return 'stored.qgz', bytes(buffer.data())
    path = project.fileName()
    with open(path, 'rb') as handle:
        return os.path.basename(path), handle.read()


def qt_type_name(field: Any) -> str:
    """A field's Qt type name, as GetProjectSettings writes it (`QVariant::typeToName`), such as `qlonglong` or `QString`."""
    field_type = field.type()
    type_to_name = getattr(QVariant, 'typeToName', None)
    if type_to_name is not None:
        try:
            name = type_to_name(field_type)
            if name:
                return name.decode() if isinstance(name, bytes) else str(name)
        except TypeError:
            pass
    name = QMetaType(int(getattr(field_type, 'value', field_type))).name()
    return name.decode() if isinstance(name, bytes) else str(name)


def field_types(project: Any) -> dict[str, dict[str, dict[str, Any]]]:
    """
    What QGIS gives for each field of each valid vector layer, by layer id and
    field name, as the server route takes it (`with_field_type`): the field's
    type, the comment its data holds, such as a PostgreSQL column comment, its
    length and precision, and its place in the layer's primary key, from 1, or
    False where it is not part of it, as GetProjectSettings reports them; and
    whether its data source states a default for it
    (`QgsVectorDataProvider.defaultValueClause`, asked by the field's index in
    the provider), which GetProjectSettings does not report.
    """
    types: dict[str, dict[str, dict[str, Any]]] = {}
    for layer in project.mapLayers().values():
        if not isinstance(layer, QgsVectorLayer) or not layer.isValid():
            continue
        provider = layer.dataProvider()
        provider_fields = provider.fields() if provider is not None else None
        key = {index: place for place, index in enumerate(layer.primaryKeyAttributes(), start=1)}
        layer_types: dict[str, dict[str, Any]] = {}
        for index, field in enumerate(layer.fields()):
            # The data source's own field of that name: a field a join or an expression adds has no default of the source's.
            provider_index = provider_fields.lookupField(field.name()) if provider_fields is not None else -1
            clause = provider.defaultValueClause(provider_index) if provider_index >= 0 else ''
            layer_types[field.name()] = {
                'type': qt_type_name(field),
                'typeName': field.typeName(),
                'comment': field.comment() or '',
                'length': field.length(),
                'precision': field.precision(),
                'filledByData': bool(clause),
                'primaryKey': key.get(index, False),
            }
        types[layer.id()] = layer_types
    return types


def layer_extents(project: Any) -> dict[str, BoundingBox]:
    """Each valid layer's WGS84 box as QGIS works it out, by layer id; the server route uses it only where the project saves none."""
    extents: dict[str, BoundingBox] = {}
    for layer in project.mapLayers().values():
        if not layer.isValid():
            continue
        box = layer.wgs84Extent()
        if box.isNull() or box.isEmpty():
            continue
        extents[layer.id()] = BoundingBox(box.xMinimum(), box.yMinimum(), box.xMaximum(), box.yMaximum())
    return extents


def _type_number(field_type: Any) -> int:
    """A field's type by its number, which a `QMetaType.Type`, as QGIS gives it from QGIS 3.38, and a `QVariant.Type`, as before it, share."""
    return int(getattr(field_type, 'value', field_type))


_DATE_TYPES = {_type_number(QMetaType.Type.QDate), _type_number(QMetaType.Type.QDateTime)}

# A request that reads no geometry: `Qgis.FeatureRequestFlag` where QGIS has it, and `QgsFeatureRequest.Flag` before it.
NO_GEOMETRY = (getattr(Qgis, 'FeatureRequestFlag', None) or QgsFeatureRequest.Flag).NoGeometry


def layer_time_span(layer: QgsVectorLayer, excluded: frozenset[str]) -> Optional[list[str]]:
    """
    The time span of a vector layer's data, with or without geometry, as its
    copy holds it, the layer's filter applied and the fields in `excluded`
    left out: the earliest and latest values of the columns
    `publish.time_span_columns` names, as RFC 3339 in UTC. A date is read as
    midnight UTC, and a date-time with no time zone as UTC. None where no
    column is named or none holds a value.
    """
    columns = _time_columns(layer, excluded)
    if not columns:
        return None
    request = QgsFeatureRequest().setFlags(NO_GEOMETRY).setSubsetOfAttributes(columns, layer.fields())
    values = (_in_utc(feature[name]) for feature in layer.getFeatures(request) for name in columns)
    return time_span(value for value in values if value is not None)


def layer_primary_datetime(layer: QgsVectorLayer, excluded: frozenset[str]) -> Optional[str]:
    """
    The column a vector layer's time span is read from (`layer_time_span`),
    where it is one column, whether or not it holds a value. None where no
    column is named, or where the span runs from a start field to an end field.
    """
    columns = _time_columns(layer, excluded)
    return columns[0] if len(columns) == 1 else None


def _time_columns(layer: QgsVectorLayer, excluded: frozenset[str]) -> list[str]:
    """The columns `publish.time_span_columns` names for a vector layer, the fields in `excluded` left out."""
    dates = [field.name() for field in layer.fields() if _type_number(field.type()) in _DATE_TYPES]
    return time_span_columns(temporal_settings_columns(layer), dates, excluded)


def temporal_settings_columns(layer: QgsVectorLayer) -> Optional[list[str]]:
    """
    The fields a layer's QGIS temporal settings (Layer Properties ▸ Temporal)
    read its times from, where they are on and read fields: the one field of
    an instant, the start and end fields, or the start field of a start and
    a duration. None where it has no such settings, such as settings off, a
    fixed range or expressions.
    """
    properties = layer.temporalProperties()
    if properties is None or not properties.isActive():
        return None
    mode = properties.mode()
    modes = Qgis.VectorTemporalMode
    if mode in (modes.FeatureDateTimeInstantFromField, modes.FeatureDateTimeStartAndDurationFromFields):
        names = [properties.startField()]
    elif mode == modes.FeatureDateTimeStartAndEndFromFields:
        names = [properties.startField(), properties.endField()]
    else:
        return None
    return [name for name in names if name]


def _in_utc(value: Any) -> Optional[datetime]:
    """A field's date or date-time value as a time in UTC: a date at midnight, a date-time with no time zone as UTC. None for any other value."""
    if isinstance(value, QDate) and value.isValid():
        return datetime(value.year(), value.month(), value.day(), tzinfo=timezone.utc)
    if not isinstance(value, QDateTime) or not value.isValid():
        return None
    if value.timeSpec() == Qt.TimeSpec.LocalTime:
        value = QDateTime(value.date(), value.time(), Qt.TimeSpec.UTC)
    utc = value.toUTC()
    day, time = utc.date(), utc.time()
    return datetime(day.year(), day.month(), day.day(), time.hour(), time.minute(), time.second(), time.msec() * 1000, tzinfo=timezone.utc)


def wgs84_box(project: Any) -> Callable[[MapExtent], Optional[BoundingBox]]:
    """
    A way to give the map canvas extent a project saves (`QgsProject.map_extent`
    of the parsed project) in WGS84, through the project's transform settings:
    None where QGIS does not know its coordinate system or cannot transform it.
    """

    def to_wgs84(extent: MapExtent) -> Optional[BoundingBox]:
        crs = QgsCoordinateReferenceSystem(extent.crs or '')
        if not crs.isValid():
            return None
        transform = QgsCoordinateTransform(crs, QgsCoordinateReferenceSystem('EPSG:4326'), project.transformContext())
        try:
            box = transform.transformBoundingBox(QgsRectangle(extent.xmin, extent.ymin, extent.xmax, extent.ymax))
        except QgsCsException:
            return None
        if box.isNull() or box.isEmpty():
            return None
        return BoundingBox(box.xMinimum(), box.yMinimum(), box.xMaximum(), box.yMaximum())

    return to_wgs84


def access_answers(project: Any, access_controls: Any, layer_ids_by_name: dict[str, list[str]], columns_by_name: dict[str, list[str]]) -> dict[str, LayerAnswer]:
    """
    QGIS's combined access answers for the person on this request, for each
    served layer by its WMS name: read, insert, update and delete, and which of
    the catalogue's columns `QgsAccessControl.layerAttributes` lets through.
    Two layers served under one name are combined, each answer allowing only
    what both allow. With no access controls every answer allows everything,
    except for a layer the project cannot find, which is refused everything.
    """
    answers: dict[str, LayerAnswer] = {}
    for name, layer_ids in layer_ids_by_name.items():
        combined: LayerAnswer | None = None
        for layer_id in layer_ids:
            layer = project.mapLayer(layer_id)
            answer = _answer_for(layer, access_controls, columns_by_name.get(name, []))
            combined = answer if combined is None else combined.combine(answer)
        if combined is not None:
            answers[name] = combined
    return answers


def _answer_for(layer: Any, access_controls: Any, columns: list[str]) -> LayerAnswer:
    if layer is None:
        return LayerAnswer(read=False, insert=False, update=False, delete=False, fields=frozenset())
    if access_controls is None:
        return LayerAnswer()
    read = bool(access_controls.layerReadPermission(layer))
    # QGIS answers editing and fields for a vector layer only; an image layer is never editable, and has no fields.
    if not isinstance(layer, QgsVectorLayer):
        return LayerAnswer(read=read)
    fields = frozenset(access_controls.layerAttributes(layer, list(columns))) if columns else None
    return LayerAnswer(
        read=read,
        insert=bool(access_controls.layerInsertPermission(layer)),
        update=bool(access_controls.layerUpdatePermission(layer)),
        delete=bool(access_controls.layerDeletePermission(layer)),
        fields=fields,
    )
