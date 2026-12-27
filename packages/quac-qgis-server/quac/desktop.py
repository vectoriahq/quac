"""
The plugin's QGIS Desktop part: a QUAC page in Project Properties (`SettingsPage`), Project ▸
Write STAC, the QUAC Processing provider (`algorithm.py`), and
the catalogue written into the chosen folder as STAC documents (`publish.py`
works out what to write).

A project publishes one of two ways, chosen on its QUAC page:

- Linking the data in the folder, the default: each layer's data is linked
  where it is, a layer whose data is not in the folder is left out, and each
  save writes the catalogue where the option is on.
- Exporting a copy of every layer: the menu action and the algorithm copy
  every layer's data into the folder, a vector layer's in the formats ticked
  and a raster layer's as a cloud-optimised GeoTIFF (`copy_data.py`), from
  the menu in a background task, and then write the catalogue. A save writes
  nothing. Where the QUAC page turns an upload on, the export is then
  uploaded to an S3 bucket (`upload.py`), from the menu in a background task
  of its own.

The save, the menu action and the Processing algorithm all write through
`write_catalogue`:

- Only for a project saved as a `.qgs` or `.qgz` file.
- A layer QGIS could not open, or that it does not hold, is left out, except a
  WMS, WMTS or XYZ layer.
- The saved file is read from disk, the field types and comments, the
  layers' WGS84 boxes and the map canvas extent in WGS84 from QGIS
  (`qgis_inputs.py`), each layer's current style as QML, and each data file's
  size and last change from the file system (`publish.read_data_file`).
- Each file is written to a temporary file in its own folder and then renamed
  over the old one, so a sync client never sees half a file. A file whose
  bytes have not changed is left as it is.
- After writing, the documents and styles the previous catalogue linked under
  `<project>.stac/` and this one does not are removed, and so is each folder
  under `<project>.stac/` they leave empty. So is the other way of
  publishing's catalogue, a linked one's root or an export's, where the folder
  holds one, with what it links (`plan_publication`).

On save, and from the menu, any error is caught, so the save itself is never
affected: the message bar says what happened and what to do, and the details
go to the QGIS log under the tag `QUAC`. The menu writes the project as last
saved: it reads the saved file into a project of its own (`saved_project`), as
the algorithm does, so a change not yet saved, such as a layer removed, does
not reach the catalogue.
"""

from __future__ import annotations

import configparser
import os
import tempfile
import traceback
import warnings
from datetime import datetime
from contextlib import contextmanager
from html import escape
from typing import Any, Callable, Iterator, Optional, Union

from dataclasses import dataclass, field

from qgis.core import Qgis, QgsApplication, QgsCoordinateTransformContext, QgsFeedback, QgsMapLayer, QgsMessageLog, QgsPathResolver, QgsProject, QgsRasterBandStats, QgsRasterLayer, QgsReadWriteContext, QgsRectangle, QgsSettings, QgsTask, QgsVectorLayer
from qgis.gui import QgsAuthConfigSelect, QgsCollapsibleGroupBox, QgsFileWidget, QgsMessageBar, QgsMessageBarItem, QgsOptionsPageWidget, QgsOptionsWidgetFactory
from qgis.PyQt import sip
from qgis.PyQt.QtCore import QSize, Qt, QTimer, QUrl
from qgis.PyQt.QtGui import QColor, QDesktopServices, QIcon, QPalette
from qgis.PyQt.QtWidgets import QButtonGroup, QCheckBox, QComboBox, QFormLayout, QFrame, QGridLayout, QGroupBox, QHBoxLayout, QLabel, QLineEdit, QMenu, QPushButton, QRadioButton, QSizePolicy, QStyle, QToolButton, QVBoxLayout, QWidget
from qgis.PyQt.QtXml import QDomDocument

try:
    from qgis.PyQt.QtGui import QAction  # Qt 6, QGIS 4
except ImportError:
    from qgis.PyQt.QtWidgets import QAction  # Qt 5, QGIS 3

from .copy_data import COG_EXTENSION, CSV, FLATGEOBUF, FORMAT_IDS, GEOJSON, GEOPACKAGE, GEOPARQUET, PMTILES, Copies, CopyFormat, LayerSource, copy_formats, copy_layers, copy_processing, default_formats, discard, has_cells, lossy_codecs, place_copies, raster_shape, source_last_edit, writable_formats
from .publish import (
    EXPORT,
    FOLDER_KEY,
    FORMATS_KEY,
    KEY_LOOKUPS_KEY,
    LINK,
    MODE_KEY,
    PUBLISH_AUTHOR_KEY,
    SETTINGS_SCOPE,
    WRITE_ON_SAVE_KEY,
    CopiedData,
    LayerStyle,
    Publication,
    catalogue_names,
    chosen_folder,
    copy_path,
    emptied_folders,
    export_layer_folders,
    folder_setting,
    message,
    plan_publication,
    previous_copies,
    read_data_file,
    same_style_document,
    unchanged_copies,
)
from .portolan import LayerMetadata, declares_portolan, portolan_gaps
from .qgis_inputs import field_types, layer_extents, stored_project, layer_primary_datetime, layer_time_span, wgs84_box
from .raster_copies import IMAGERY_QUALITIES, IMAGERY_QUALITY_KEY, LOSSLESS_WEBP, MAX_Z_ERROR_PROPERTY, Compression, error_text, is_imagery, raster_compression, read_imagery_quality, read_max_z_error, takes_error_limit, wide_error
from .quac_server.js_compat import js_trim
from .quac_server.model.qgs_project import LayerContact, MetadataLink
from .thumbnails import render_thumbnail
from .upload import (
    AUTHCFG_KEY,
    AWS_S3_PROVIDER,
    BUCKET_FOLDER_KEY,
    BUCKET_KEY,
    ENDPOINT_KEY,
    NEXT_RUN_NOTE,
    NOT_UPLOADED,
    UPLOAD_KEY,
    Credentials,
    PendingUpload,
    UploadProblem,
    UploadFailed,
    UploadResult,
    pending_upload,
    read_credentials,
    result_message,
    run_upload,
)
from .viewer_check import CatalogueCheck
from .viewers import BUCKET_SETUP_ADDRESS, LAST_VIEWER_SETTING, VIEWERS, WEB_ADDRESS_KEY, Viewer, catalogue_address, find_viewer, reach_problem

LOG_TAG = 'QUAC'
TITLE = 'QUAC'
ICON = os.path.join(os.path.dirname(__file__), 'icon.png')

FAILURE_MESSAGE = 'The STAC catalogue could not be written. The project itself was saved. The QUAC tab of the Log Messages panel has the details.'
WRITE_NOW_LABEL = 'Write STAC'
WRITE_NOW_FAILURE_MESSAGE = 'The STAC catalogue could not be written. The QUAC tab of the Log Messages panel has the details.'
NOT_SAVED_MESSAGE = 'Save the project as a .qgz or .qgs file first, then write its STAC catalogue.'
EXPORT_CANCELLED_MESSAGE = 'The export of the STAC catalogue was cancelled. Nothing was changed.'
UNSAVED_CHANGES_MESSAGE = 'It follows the project as last saved. To include your unsaved changes, save the project.'

# The parts of a layer's style that draw it. A layer's form settings are left out: a Value Relation's there names its lookup's data source, which can hold a password.
_STYLE_CATEGORIES = ('Symbology', 'Symbology3D', 'Labeling', 'Diagrams', 'Rendering')


def _level(name: str) -> Any:
    levels = getattr(Qgis, 'MessageLevel', Qgis)
    return getattr(levels, name)


def saved_as_file(project: Any) -> bool:
    """Whether the project is saved as a `.qgs` or `.qgz` file, rather than not saved or kept in a database."""
    return project.projectStorage() is None and bool(project.fileName()) and project.fileName().lower().endswith(('.qgs', '.qgz'))


def read_settings(project: Any) -> tuple[bool, str]:
    """Whether the option is on, and the saved folder setting."""
    write_on_save, _found = project.readBoolEntry(SETTINGS_SCOPE, WRITE_ON_SAVE_KEY, False)
    folder, _found = project.readEntry(SETTINGS_SCOPE, FOLDER_KEY, '')
    return bool(write_on_save), folder or ''


def read_mode(project: Any) -> str:
    """
    How the project publishes: `EXPORT`, every layer's data copied, until
    `LINK`, its data linked where it is, is chosen. A project with other QUAC
    settings and no choice was set up before the plugin could export, so it
    links its data as it did then.
    """
    mode, found = project.readEntry(SETTINGS_SCOPE, MODE_KEY, '')
    if found:
        return EXPORT if mode == EXPORT else LINK
    _write_on_save, set_up = project.readBoolEntry(SETTINGS_SCOPE, WRITE_ON_SAVE_KEY, False)
    _folder, folder_set = project.readEntry(SETTINGS_SCOPE, FOLDER_KEY, '')
    return LINK if set_up or folder_set else EXPORT


def read_formats(project: Any) -> list[str]:
    """The formats the project ticks for its copies, none among them, or the default where it has never chosen."""
    formats, found = project.readListEntry(SETTINGS_SCOPE, FORMATS_KEY, [])
    if not found:
        return default_formats()
    return [format_id for format_id in formats if format_id in FORMAT_IDS]


def read_project_imagery_quality(project: Any) -> Optional[int]:
    """The quality the project writes imagery's copies at, as WebP, or None where it keeps every value, the default (`raster_copies`)."""
    value, _found = project.readEntry(SETTINGS_SCOPE, IMAGERY_QUALITY_KEY, '')
    return read_imagery_quality(value)


def read_layer_max_z_error(layer: Any) -> Optional[float]:
    """The error limit a raster layer's copy is written within, or None where it keeps every value, the default (`raster_copies`)."""
    return read_max_z_error(layer.customProperty(MAX_Z_ERROR_PROPERTY))


def layer_compression(layer: Any, imagery_quality: Optional[int]) -> Compression:
    """How a raster layer's copy is compressed: by the project's imagery quality, the layer's own error limit, and what this GDAL writes."""
    webp, lerc = lossy_codecs()
    return raster_compression(raster_shape(layer), imagery_quality, read_layer_max_z_error(layer), webp=webp, lerc=lerc)


def project_folder(project: Any) -> str:
    return os.path.dirname(os.path.abspath(project.fileName()))


def export_styles(project: Any, styles_folder: Callable[[str], str]) -> dict[str, LayerStyle]:
    """
    Each layer's current style as QML, by layer id, as QGIS writes it to a
    `.qml` file. A path a style names, such as a marker's SVG, is written
    relative to the folder `styles_folder` gives by layer id, where the file
    goes.
    """
    categories = None
    for name in _STYLE_CATEGORIES:
        category = getattr(QgsMapLayer, name, None) or getattr(QgsMapLayer.StyleCategory, name)
        categories = category if categories is None else categories | category
    styles: dict[str, LayerStyle] = {}
    for layer in project.mapLayers().values():
        if not layer.isValid():
            continue
        document = QDomDocument('qgis')
        context = QgsReadWriteContext()
        context.setPathResolver(QgsPathResolver(os.path.join(styles_folder(layer.id()), 'style.qml')))
        error = layer.exportNamedStyle(document, context, categories)
        if error:
            QgsMessageLog.logMessage(f'The style of {layer.name()} could not be read: {error}', LOG_TAG, _level('Warning'))
            continue
        styles[layer.id()] = LayerStyle(layer.styleManager().currentStyle() or 'default', bytes(document.toByteArray(2)))
    return styles


def write_catalogue(project: Any, folder: Optional[str] = None, copies: Optional[dict[str, Any]] = None, copy_failures: Optional[set[str]] = None, unchanged: Optional[set[str]] = None, row_counts: Optional[dict[str, int]] = None, time_spans: Optional[dict[str, list[str]]] = None, primary_datetimes: Optional[dict[str, str]] = None) -> tuple[str, Publication]:
    """
    Writes the catalogue of `project`, saved as a file, from its saved file and
    what QGIS gives for its layers, into `folder`, or where its settings say
    where `folder` is None. Returns the folder and what was written, or why
    nothing was. `copies` holds the copies an export just made, by layer id,
    and makes this an export; None links each layer's data where it is.
    `unchanged` holds the layers whose earlier copies the export kept,
    `row_counts` each copied vector layer's feature count, `time_spans` each
    copied vector layer's time span (`qgis_inputs.layer_time_span`), and
    `primary_datetimes` the one column that span is read from
    (`qgis_inputs.layer_primary_datetime`).
    """
    folder, publication = plan_catalogue(project, folder, copies, copy_failures, unchanged, row_counts, time_spans, primary_datetimes)
    if publication.refusal is None:
        write_publication(folder, publication)
    return folder, publication


def plan_catalogue(project: Any, folder: Optional[str] = None, copies: Optional[dict[str, Any]] = None, copy_failures: Optional[set[str]] = None, unchanged: Optional[set[str]] = None, row_counts: Optional[dict[str, int]] = None, time_spans: Optional[dict[str, list[str]]] = None, primary_datetimes: Optional[dict[str, str]] = None) -> tuple[str, Publication]:
    """What `write_catalogue` writes, and into which folder, without writing it."""
    _write_on_save, setting = read_settings(project)
    home = os.path.realpath(project_folder(project))
    folder = os.path.realpath(chosen_folder(home, setting) if folder is None else folder)
    _root_file_name, children_folder = catalogue_names(project.fileName(), exported=copies is not None)
    if not os.path.isdir(folder):
        raise FolderMissing(folder)
    file_name, data = stored_project(project)
    # An export writes each layer's style into its Collection's folder, a linked catalogue all of them into one.
    layer_folders = export_layer_folders(file_name, data) if copies is not None else {}

    def styles_folder(layer_id: str) -> str:
        return os.path.join(folder, *layer_folders.get(layer_id, children_folder).split('/'), 'styles')

    publication = plan_publication(
        file_name,
        data,
        field_types(project),
        layer_extents(project),
        home,
        folder,
        export_styles(project, styles_folder),
        lambda name: _read_inside(folder, name),
        opened_layer_ids={layer_id for layer_id, layer in project.mapLayers().items() if layer.isValid()},
        wgs84_box=wgs84_box(project),
        data_file=read_data_file,
        copies=copies,
        copy_failures=copy_failures,
        unchanged=unchanged,
        row_counts=row_counts,
        time_spans=time_spans,
        primary_datetimes=primary_datetimes,
        thumbnail=lambda layer_ids: render_thumbnail(project, layer_ids),
        geoparquet=GEOPARQUET in read_formats(project) and GEOPARQUET in writable_formats(),
        portolan_gaps=metadata_gaps(project) if copies is not None else None,
    )
    return folder, publication


@dataclass
class ExportJob:
    """
    What an export copies, worked out on the main thread from the project as
    saved: the folder, the folder of each layer's Collection, by its id,
    where its copies go (`Publication.layer_folders`), each layer to copy, the
    formats, whether GeoParquet was ticked and cannot be written, the
    project's datum transformations, the earlier copies kept, by layer id,
    of each layer whose data has not changed (`unchanged_copies`), the
    raster layers among them all, each vector layer's feature count, its
    filter applied, where QGIS gives one, its time span, where it has one
    (`qgis_inputs.layer_time_span`), and the column that is read from, where
    it is one column (`qgis_inputs.layer_primary_datetime`).
    """

    folder: str
    layer_folders: dict[str, str]
    formats: list[CopyFormat]
    geoparquet_fallback: bool = False
    sources: list[LayerSource] = field(default_factory=list)
    transform_context: Any = None
    kept: dict[str, list[CopiedData]] = field(default_factory=dict)
    rasters: set[str] = field(default_factory=set)
    row_counts: dict[str, int] = field(default_factory=dict)
    time_spans: dict[str, list[str]] = field(default_factory=dict)
    primary_datetimes: dict[str, str] = field(default_factory=dict)


def prepare_export(project: Any, folder: Optional[str] = None) -> ExportJob:
    """
    Every layer an export of `project` copies, with the formats it ticks, less
    each whose earlier copies can be kept as they are. Raises `FolderMissing`
    as `write_catalogue` does.
    """
    formats, fallback = copy_formats(read_formats(project))
    if not formats:
        raise NoFormatTicked()
    planned_folder, publication = plan_catalogue(project, folder, copies={})
    job = ExportJob(planned_folder, publication.layer_folders, formats, fallback, transform_context=QgsCoordinateTransformContext(project.transformContext()))
    if publication.refusal is not None:
        return job
    previous = previous_copies(publication.root_file_name, publication.children_folder, lambda name: _read_inside(job.folder, name))
    imagery_quality = read_project_imagery_quality(project)
    for request in publication.to_copy:
        layer = project.mapLayer(request.layer_id)
        if not isinstance(layer, (QgsVectorLayer, QgsRasterLayer)) or not layer.isValid():
            continue
        raster = isinstance(layer, QgsRasterLayer)
        if raster:
            job.rasters.add(request.layer_id)
        else:
            count = layer.featureCount()
            if count >= 0:
                job.row_counts[request.layer_id] = count
            span = layer_time_span(layer, request.hidden_fields)
            if span is not None:
                job.time_spans[request.layer_id] = span
            primary_datetime = layer_primary_datetime(layer, request.hidden_fields)
            if primary_datetime is not None:
                job.primary_datetimes[request.layer_id] = primary_datetime
        last_edit = source_last_edit(layer)
        # A table follows its parent's order in its GeoParquet copy alone (`copy_data._in_parent_order`).
        parent_order = request.parent_order if isinstance(layer, QgsVectorLayer) and not layer.isSpatial() and any(format_.id == GEOPARQUET for format_ in formats) else None
        compression = layer_compression(layer, imagery_quality) if raster else None
        processing = copy_processing(layer, request.hidden_fields, parent_order, compression)
        earlier = previous.get(request.layer_id, {})
        extensions = [COG_EXTENSION] if raster else [format_.extension for format_ in formats if format_.id != PMTILES or layer.isSpatial()]
        expected = [copy_path(job.layer_folders[request.layer_id], request.layer_id, extension) for extension in extensions]
        kept = unchanged_copies(earlier, expected, last_edit, processing, lambda path: _size_inside(job.folder, path))
        if kept is not None:
            job.kept[request.layer_id] = kept
            continue
        job.sources.append(LayerSource(
            request.layer_id, layer.name(), layer.source(), layer.providerType(), request.hidden_fields, raster,
            last_edit=last_edit,
            previous={path: asset['file:checksum'] for path, asset in earlier.items() if isinstance(asset.get('file:checksum'), str)},
            processing=processing,
            parent_order=parent_order,
            compression=compression,
        ))
    return job


def finish_export(project: Any, job: ExportJob, copies: Copies) -> Publication:
    """Moves the copies into place and writes the catalogue that names them, with each failed copy logged and left out."""
    for layer_id, reason in copies.failed.items():
        layer = project.mapLayer(layer_id)
        QgsMessageLog.logMessage(f'{project.baseName()}: the data of {layer.name() if layer is not None else layer_id} could not be copied: {reason}', LOG_TAG, _level('Warning'))
    placed = {**job.kept, **place_copies(copies, job.folder)}
    publication = write_catalogue(project, job.folder, copies=placed, copy_failures=set(copies.failed), unchanged=set(job.kept) | copies.unchanged, row_counts=job.row_counts, time_spans=job.time_spans, primary_datetimes=job.primary_datetimes)[1]
    # A failed copy leaves its layer's folder empty where nothing else was in it.
    for layer_id in copies.failed:
        if layer_id in job.layer_folders:
            try:
                os.rmdir(_path_inside(job.folder, job.layer_folders[layer_id]))
            except (OSError, ValueError):
                pass
    publication.geoparquet_fallback = job.geoparquet_fallback and any(layer_id not in job.rasters for layer_id in placed)
    return publication


def export_catalogue(project: Any, folder: Optional[str] = None, feedback: Any = None) -> tuple[str, Optional[Publication]]:
    """
    Exports the catalogue of `project` on this thread: copies every layer's
    data, then writes the catalogue. Returns the folder and what was written,
    or None where `feedback` was cancelled, which leaves the folder as it was.
    """
    job = prepare_export(project, folder)
    copies = copy_layers(job.sources, job.folder, job.layer_folders, job.formats, job.transform_context, feedback)
    if copies.cancelled:
        return job.folder, None
    return job.folder, finish_export(project, job, copies)


def write_as_set(project: Any, folder: Optional[str] = None, feedback: Any = None) -> tuple[str, Optional[Publication]]:
    """Writes the catalogue as the project's choice says: linked where its data is, or exported with every layer's data copied."""
    if read_mode(project) == EXPORT:
        return export_catalogue(project, folder, feedback)
    return write_catalogue(project, folder)


def publish_project(project: Any) -> Optional[Publication]:
    """Writes the project's catalogue where its settings say, on save: only where it links its data and the option is on, and it is saved as a file."""
    write_on_save, _setting = read_settings(project)
    if not write_on_save or read_mode(project) != LINK or not saved_as_file(project):
        return None
    return write_catalogue(project)[1]


class ProjectUnreadable(Exception):
    def __init__(self, file_name: str, reason: str) -> None:
        super().__init__(file_name)
        self.file_name = file_name
        self.reason = reason


@contextmanager
def saved_project(file_name: str) -> Iterator[Any]:
    """
    The project file read into a `QgsProject` of its own, apart from the one on
    screen, without its layouts; its layers are released when the block ends.
    Raises `ProjectUnreadable` where QGIS cannot read the file.
    """
    project = QgsProject()
    try:
        flags = getattr(Qgis, 'ProjectReadFlag', None)
        dont_load_layouts = getattr(flags, 'DontLoadLayouts', None) if flags is not None else getattr(QgsProject, 'FlagDontLoadLayouts', None)
        try:
            read = project.read(file_name, dont_load_layouts)
        except TypeError:
            read = project.read(file_name)
        if not read:
            raise ProjectUnreadable(file_name, project.error() or 'QGIS could not read it')
        yield project
    finally:
        project.clear()


class NoFormatTicked(Exception):
    """An export of a project that ticks no format, which would copy nothing."""


NO_FORMAT_MESSAGE = 'The STAC catalogue was not exported, because no format is ticked. Tick a format on the QUAC page of Project Properties. Nothing was changed.'


class FolderMissing(Exception):
    def __init__(self, folder: str) -> None:
        super().__init__(folder)
        self.folder = folder


def write_publication(folder: str, publication: Publication) -> None:
    """Writes each file, then removes what the previous catalogue linked and this one does not, and the folders that leaves empty."""
    for name, data in publication.files:
        _write_atomically(_path_inside(folder, name), data)
    for name in publication.removals:
        target = _path_inside(folder, name)
        if os.path.isfile(target):
            os.remove(target)
    for name in emptied_folders(publication.removals, publication.children_folder):
        try:
            os.rmdir(_path_inside(folder, name))
        except OSError:
            pass


def _path_inside(folder: str, name: str) -> str:
    """A path relative to `folder`, joined by `/`, as a path on this system; refused where it would leave `folder`."""
    target = os.path.normpath(os.path.join(folder, *name.split('/')))
    if os.path.commonpath([folder, target]) != os.path.normpath(folder) or target == os.path.normpath(folder):
        raise ValueError(f'{name} is not inside the chosen folder')
    return target


def _size_inside(folder: str, name: str) -> Optional[int]:
    """The size of a file in the chosen folder by its path relative to it, joined by `/`, or None where there is none."""
    try:
        return os.path.getsize(_path_inside(folder, name))
    except (OSError, ValueError):
        return None


def _read_inside(folder: str, name: str) -> Optional[bytes]:
    target = _path_inside(folder, name)
    if not os.path.isfile(target):
        return None
    with open(target, 'rb') as handle:
        return handle.read()


def _write_atomically(target: str, data: bytes) -> None:
    """Writes `data` to a temporary file beside `target` and renames it over `target`; leaves an unchanged file alone, and a style that says the same (`same_style_document`)."""
    if os.path.isfile(target):
        with open(target, 'rb') as handle:
            earlier = handle.read()
        if earlier == data or (target.lower().endswith('.qml') and same_style_document(earlier, data)):
            return
    folder = os.path.dirname(target)
    os.makedirs(folder, exist_ok=True)
    handle, temporary = tempfile.mkstemp(prefix=f'.{os.path.basename(target)}.', suffix='.tmp', dir=folder)
    try:
        with os.fdopen(handle, 'wb') as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, target)
    except BaseException:
        try:
            os.remove(temporary)
        except OSError:
            pass
        raise


class QuacDesktop:
    """
    The plugin in QGIS Desktop, which starts it through `classFactory` and
    `initGui`. `qgis_process` starts it with no `iface` and calls
    `initProcessing` alone, which adds the Processing provider.
    """

    def __init__(self, iface: Any) -> None:
        self.iface = iface
        self._factory: Optional[SettingsPageFactory] = None
        self._provider: Any = None
        self._write_now: Optional[QAction] = None
        self._menu: Any = None
        self._task: Optional[QgsTask] = None
        self._saved_file: Optional[str] = None
        self._write_timer: Optional[QTimer] = None

    def initProcessing(self) -> None:  # noqa: N802 - the name QGIS calls
        from .algorithm import QuacProvider

        if self._provider is None:
            self._provider = QuacProvider()
            QgsApplication.processingRegistry().addProvider(self._provider)

    def initGui(self) -> None:  # noqa: N802 - the name QGIS calls
        self.initProcessing()
        self._factory = SettingsPageFactory()
        self.iface.registerProjectPropertiesWidgetFactory(self._factory)
        QgsProject.instance().projectSaved.connect(self.project_saved)
        QgsProject.instance().aboutToBeCleared.connect(self.write_saved)
        self._write_timer = QTimer()
        self._write_timer.setSingleShot(True)
        self._write_timer.setInterval(0)
        self._write_timer.timeout.connect(self.write_saved)
        self._write_now = QAction(QIcon(ICON), WRITE_NOW_LABEL, self.iface.mainWindow())
        self._write_now.setObjectName('quacWriteCatalogueNow')
        self._write_now.triggered.connect(self.write_now)
        self._menu = self._add_to_project_menu(self._write_now)
        project = QgsProject.instance()
        for signal in (project.fileNameChanged, project.cleared, project.readProject, project.projectSaved):
            signal.connect(self.refresh_write_now)
        self.refresh_write_now()

    def refresh_write_now(self, *_args: Any) -> None:
        """Turns Project ▸ Write STAC off for a project not saved as a file, where there is no catalogue to write, and says why."""
        if self._write_now is None:
            return
        saved = saved_as_file(QgsProject.instance())
        self._write_now.setEnabled(saved)
        self._write_now.setToolTip('' if saved else NOT_SAVED_MESSAGE)
        self._write_now.setStatusTip(self._write_now.toolTip())

    def unload(self) -> None:
        self._saved_file = None
        if self._write_timer is not None:
            # No write is left waiting once the plugin is unloaded.
            self._write_timer.stop()
            self._write_timer.timeout.disconnect(self.write_saved)
            self._write_timer = None
        project = QgsProject.instance()
        for signal, slot in ((project.projectSaved, self.project_saved), (project.aboutToBeCleared, self.write_saved), (project.fileNameChanged, self.refresh_write_now), (project.cleared, self.refresh_write_now), (project.readProject, self.refresh_write_now), (project.projectSaved, self.refresh_write_now)):
            try:
                signal.disconnect(slot)
            except (TypeError, RuntimeError):
                pass
        if self._write_now is not None:
            if self._menu is not None:
                self._menu.removeAction(self._write_now)
            else:
                self.iface.removePluginMenu(TITLE, self._write_now)
            self._write_now.deleteLater()
            self._write_now = None
            self._menu = None
        if self._factory is not None:
            self.iface.unregisterProjectPropertiesWidgetFactory(self._factory)
            self._factory = None
        if self._provider is not None:
            QgsApplication.processingRegistry().removeProvider(self._provider)
            self._provider = None

    def _add_to_project_menu(self, action: QAction) -> Any:
        """Puts the action in the Project menu after Save As, and returns the menu; or, where QGIS gives no Project menu, in the Plugins menu under QUAC, and returns None."""
        project_menu = getattr(self.iface, 'projectMenu', None)
        menu = project_menu() if project_menu is not None else None
        if menu is None:
            self.iface.addPluginToMenu(TITLE, action)
            return None
        actions = menu.actions()
        save_as = self.iface.actionSaveProjectAs() if hasattr(self.iface, 'actionSaveProjectAs') else None
        index = actions.index(save_as) if save_as in actions else -1
        if 0 <= index < len(actions) - 1:
            menu.insertAction(actions[index + 1], action)
        else:
            menu.addAction(action)
        return menu

    def project_saved(self) -> None:
        """
        Notes the saved file, and writes its catalogue once the save has
        returned, on the event loop's next turn, or before the project is
        cleared where that comes first. QGIS signals a `.qgz` saved when it has
        written the project into a temporary `.qgs`, before it zips that into
        the `.qgz`, so the file on disk holds the save only once the save has
        returned.
        """
        self._saved_file = QgsProject.instance().fileName()
        if self._write_timer is not None:
            self._write_timer.start()

    def write_saved(self) -> None:
        """Writes the catalogue of the save `project_saved` noted, where one is still to write and the project is still that file."""
        file_name, self._saved_file = self._saved_file, None
        if self._write_timer is not None:
            self._write_timer.stop()
        project = QgsProject.instance()
        if file_name is None or project.fileName() != file_name:
            return
        self._report(project, lambda: publish_project(project), FAILURE_MESSAGE)

    def write_now(self) -> None:
        """
        Project ▸ Write STAC: the project as last saved, into its
        chosen folder, as the project's choice says. Linked, it is written at
        once. Exported, every layer's data is copied first in a background
        task, which QGIS's task manager shows with its progress and a cancel
        button, and the catalogue is written once the copies are made.
        """
        project = QgsProject.instance()
        if not saved_as_file(project):
            self._show('warning', NOT_SAVED_MESSAGE)
            return
        if self._task is not None:
            self._show('warning', 'The STAC catalogue is already being exported or uploaded. Wait for that to finish, or cancel it in the task manager.')
            return
        note = UNSAVED_CHANGES_MESSAGE if project.isDirty() else None
        file_name = project.fileName()
        job: Optional[ExportJob] = None
        upload: Union[PendingUpload, UploadProblem, None] = None

        def start() -> Optional[Publication]:
            nonlocal job, upload
            with saved_project(file_name) as saved:
                if read_mode(saved) != EXPORT:
                    return write_catalogue(saved)[1]
                job = prepare_export(saved)
                upload = pending_upload(saved, job.folder, *catalogue_names(file_name, exported=True))
                if not job.sources:
                    return finish_export(saved, job, Copies())
            return None

        if not self._report(project, start, WRITE_NOW_FAILURE_MESSAGE, note) or job is None:
            return
        if not job.sources:
            self._upload(upload)
            return
        self._task = ExportTask(job, lambda copies: self._finish_export(file_name, job, copies, note, upload))
        QgsApplication.taskManager().addTask(self._task)

    def _finish_export(self, file_name: str, job: ExportJob, copies: Copies, note: Optional[str], upload: Union[PendingUpload, UploadProblem, None]) -> None:
        self._task = None
        if copies.cancelled:
            self._show('info', EXPORT_CANCELLED_MESSAGE)
            return

        def finish() -> Publication:
            with saved_project(file_name) as saved:
                return finish_export(saved, job, copies)

        if self._report(QgsProject.instance(), finish, WRITE_NOW_FAILURE_MESSAGE, note):
            self._upload(upload)

    def _upload(self, pending: Union[PendingUpload, UploadProblem, None]) -> None:
        """
        Uploads the export just written, where the project turns an upload on:
        the credentials read here, on the main thread, and the files uploaded
        in a background task, which QGIS's task manager shows with its
        progress and a cancel button.
        """
        if pending is None:
            return
        if isinstance(pending, UploadProblem):
            self._show('warning', pending.message)
            return
        try:
            credentials = read_credentials(pending.target)
        except UploadFailed as failed:
            QgsMessageLog.logMessage(failed.message, LOG_TAG, _level('Warning'))
            self._show('warning', failed.message)
            return
        self._task = UploadTask(pending, credentials, self._finish_upload)
        QgsApplication.taskManager().addTask(self._task)

    def _finish_upload(self, task: 'UploadTask') -> None:
        self._task = None
        if task.failure is not None:
            QgsMessageLog.logMessage(f'{task.failure}{task.details}', LOG_TAG, _level('Warning'))
            self._show('warning', task.failure)
        elif task.uploaded is not None:
            text = result_message(task.pending.target, task.uploaded)
            self._show('warning' if task.uploaded.cancelled else 'info', text)

    def _report(self, project: Any, write: Any, failure_message: str, note: Optional[str] = None) -> bool:
        """
        Runs `write` and shows the message bar's one entry for what it wrote,
        with `note` after it; catches any error, so it never reaches a save.
        Returns whether `write` finished without an error or a refusal.
        """
        try:
            publication = write()
        except FolderMissing as missing:
            self._show('warning', f'The STAC catalogue was not written, because its folder does not exist: {missing.folder}. Choose a folder on the QUAC page of Project Properties, and save again.')
            return False
        except NoFormatTicked:
            self._show('warning', NO_FORMAT_MESSAGE)
            return False
        except Exception as error:  # noqa: BLE001 - a failure here must never reach the save
            QgsMessageLog.logMessage(f'The STAC catalogue for {project.baseName()} could not be written: {type(error).__name__}: {error}\n{traceback.format_exc()}', LOG_TAG, _level('Critical'))
            self._show('warning', failure_message)
            return False
        if publication is None:
            return True
        for sentence in publication.warnings():
            QgsMessageLog.logMessage(f'{project.baseName()}: {sentence}', LOG_TAG, _level('Warning'))
        level, text = message(publication)
        if note and publication.refusal is None:
            level, text = 'warning', f'{text} {note}'
        self._show(level, text)
        return publication.refusal is None

    def _show(self, level: str, text: str) -> None:
        if level == 'info':
            self.iface.messageBar().pushMessage(TITLE, text, _level('Info'), 5)
        else:
            self.iface.messageBar().pushMessage(TITLE, text, _level('Warning'), 0)


class ExportTask(QgsTask):
    """The copies of an export, made off the main thread; `done` runs on the main thread with what was made, or with `cancelled` set."""

    def __init__(self, job: ExportJob, done: Any) -> None:
        super().__init__(f'Exporting the STAC catalogue: {len(job.sources)} layers to copy')
        self.job = job
        self.done = done
        self.copies = Copies()
        self.feedback = QgsFeedback()
        self.feedback.progressChanged.connect(self.setProgress)

    def cancel(self) -> None:
        self.feedback.cancel()
        super().cancel()

    def run(self) -> bool:
        self.copies = copy_layers(self.job.sources, self.job.folder, self.job.layer_folders, self.job.formats, self.job.transform_context, self.feedback)
        return not self.copies.cancelled

    def finished(self, result: bool) -> None:
        if not result:
            self.copies.cancelled = True
            discard(self.copies)
        self.done(self.copies)


class UploadTask(QgsTask):
    """An export's upload, made off the main thread; `done` runs on the main thread with the task, which holds what was uploaded or why it failed."""

    def __init__(self, pending: PendingUpload, credentials: Credentials, done: Any) -> None:
        super().__init__(f'Uploading the STAC catalogue to {pending.target.where()}')
        self.pending = pending
        self.credentials = credentials
        self.done = done
        self.uploaded: Optional[UploadResult] = None
        self.failure: Optional[str] = None
        self.details = ''

    def run(self) -> bool:
        try:
            self.uploaded = run_upload(self.pending, self.credentials, self.isCanceled, self.setProgress)
        except UploadFailed as failed:
            self.failure = failed.message
        except Exception as error:  # noqa: BLE001 - reported on the main thread
            self.failure = f'{NOT_UPLOADED} to {self.pending.target.where()}. The QUAC tab of the Log Messages panel has the details. {NEXT_RUN_NOTE}'
            self.details = f'\n{type(error).__name__}: {error}'
            self.details += f'\n{traceback.format_exc()}'
        return True

    def finished(self, result: bool) -> None:
        self.done(self)


class SettingsPageFactory(QgsOptionsWidgetFactory):
    """The QUAC page of Project Properties."""

    def __init__(self) -> None:
        super().__init__(TITLE, QIcon(ICON))

    def icon(self) -> QIcon:
        return QIcon(ICON)

    def title(self) -> str:
        return TITLE

    def createWidget(self, parent: Any = None) -> 'SettingsPage':  # noqa: N802 - the name QGIS calls
        return SettingsPage(parent)


GEOPARQUET_UNAVAILABLE = "This version of QGIS can't write GeoParquet."
PMTILES_UNAVAILABLE = "This version of QGIS can't write PMTiles."
PMTILES_PURPOSE = 'Map tiles for viewing the layer on a web map.'
CSV_PURPOSE = 'A table for spreadsheets. Point layers get X and Y columns.'
KEY_LOOKUPS_LABEL = 'Keep rules that read another layer by a key'
# The plugin page's section that explains these rules, after its homepage (`site/qgis/index.html`).
KEY_LOOKUPS_ANCHOR = '#rules-that-read-another-layer'
KEY_LOOKUPS_LINK = 'About these rules'
KEY_LOOKUPS_PURPOSE = 'Tick this if your app can look up a feature of another layer. QUAC then keeps the default values and constraints that need it.'
PORTOLAN_ADDRESS = 'https://portolan-sdi.org/'
ENDPOINT_PURPOSE = 'Leave this empty for Amazon S3. For another S3-compatible store, such as Cloudflare R2 or MinIO, give its address, such as https://storage.example.test.'
NO_FORMAT_NOTE = 'Tick a format to export.'
NO_DATA_NOTE = "No format holds the vector layers' data."
PORTOLAN_MARK = '✓ Portolan catalogue'
UPLOAD_LABEL = 'Upload to an S3 bucket after each export'
AUTHOR_SOURCE = "QGIS fills this in from your computer's account name. Change it under Project Properties ▸ Metadata ▸ Author."
NO_AUTHOR_NOTE = 'The project has no author. Add one under Project Properties ▸ Metadata ▸ Author.'
# The QUAC page's choices for how a raster layer's copy is compressed (`raster_copies`).
KEEP_EVERY_VALUE = 'Keep every cell value'
IMAGERY_PURPOSE = 'Imagery is a raster of three colour bands, or four with transparency. Lossless WebP makes its copy smaller, keeping every value, and takes longer to export. WebP at a quality makes it much smaller, and changes its colours slightly.'
WEBP_UNAVAILABLE = "This version of QGIS can't write WebP, so imagery keeps every cell value."
ERROR_LIMIT_NOTE = "Floating-point rasters, such as elevation, are copied with each cell within this much of its value, in the layer's own units. Leave it blank to keep every value."
LERC_UNAVAILABLE = "This version of QGIS can't write LERC, so these rasters keep every cell value."
NOT_A_LIMIT = 'Not a number above 0, so every value is kept.'
WIDE_LIMIT = "More than 1% of the layer's range of values."


def imagery_choice_label(quality: int) -> str:
    """An imagery quality in the QUAC page's list."""
    if quality == LOSSLESS_WEBP:
        return 'Smaller, keeping every value: lossless WebP'
    return f'Smaller, with some loss: WebP at quality {quality}'


def value_range_text(minimum: float, maximum: float) -> str:
    """A floating-point raster's range of values beside its error limit, such as `0 to 812.5`."""
    return f'{minimum:.6g} to {maximum:.6g}'


def publish_author_label(author: str) -> str:
    """The tickbox that names the project's author as the producer of its layers, naming the author, or without a name where it is blank."""
    return f"Name the project's author, {author}, as the producer of its layers" if author else "Name the project's author as the producer of its layers"


def suggestions_title(count: int) -> str:
    """The heading of the box of suggestions for the project's metadata, with how many it holds."""
    return f'Help others reuse this data: {count} suggestion{"" if count == 1 else "s"}'

PURPOSE = "Publish this project's layers as a STAC catalogue, so people can browse, download and use the data."
STAC_ADDRESS = 'https://stacspec.org/'
LINK_LABEL = 'Link the data where it is'
LINK_PURPOSE = "For a folder you sync or serve yourself, with the project's data inside it. QUAC links to the data and doesn't copy it."
EXPORT_LABEL = 'Export a copy of every layer'
EXPORT_PURPOSE = "For web storage. QUAC copies each layer's data into the folder in the formats you tick. The copies are read-only."
NOT_SAVED_NOTE = 'Save the project as a .qgz or .qgs file to choose where its catalogue goes. QUAC writes a catalogue only for a project saved as a file.'
UNSAVED_CATALOGUE = 'QUAC names it after the project once you save it.'
WRITE_NOW_PATH = f'Project ▸ {WRITE_NOW_LABEL}'
# QGIS puts a plugin's page in a scroll area without a frame or a margin, so the
# page keeps its own distance from the list of pages and the dialog's edges.
PAGE_MARGIN = 12
PAGE_LEFT_MARGIN = 24
BOX_MARGIN = 10
WEB_ADDRESS_HINT = 'Optional. Only for opening it in a viewer'
# Rich text, so that Qt wraps the tooltip rather than showing it on one long line.
WEB_ADDRESS_PURPOSE = (
    '<p>Optional. You can write, export and upload the catalogue without it.</p>'
    "<p>You need it only for Open in STAC Browser. A viewer is a web app, so it opens the catalogue from the web, not from this computer. "
    "Give the folder's address on the web, such as https://parks-catalogue.s3.amazonaws.com/catalogues/parks after an upload. "
    'The web server or bucket must let other websites read the catalogue (CORS).</p>'
)
NO_WEB_ADDRESS = "To open the catalogue in a viewer, give the folder's web address under Where. A viewer is a web app, so it can't open the catalogue from this computer's disk."
COPY_ADDRESS_LABEL = "Copy the catalogue's address"
BUCKET_SETUP_LABEL = 'Setting up the bucket'
MAKER = 'Vectoria'
MAKER_ADDRESS = 'https://vectoria.com.au'

_ICONS = os.path.join(os.path.dirname(__file__), 'icons')
MARK = os.path.join(_ICONS, 'quac-mark.svg')
MAKER_LOGO = os.path.join(_ICONS, 'vectoria-logo.svg')
MAKER_LOGO_ON_DARK = os.path.join(_ICONS, 'vectoria-logo-dark.svg')

_MONTHS = ('Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec')


def _contacts(metadata: Any) -> list[LayerContact]:
    """The contacts of a project's or a layer's QGIS metadata, trimmed."""
    return [LayerContact(name=js_trim(contact.name or ''), organization=js_trim(contact.organization or ''), email=js_trim(contact.email or ''), role=js_trim(contact.role or '')) for contact in metadata.contacts()]


def _links(metadata: Any) -> list[MetadataLink]:
    """The links of a project's or a layer's QGIS metadata that have a URL, trimmed."""
    links = [MetadataLink(name=js_trim(link.name or ''), url=js_trim(link.url or ''), format=js_trim(link.format or ''), mime_type=js_trim(link.mimeType or '')) for link in metadata.links()]
    return [link for link in links if link.url]


def read_publish_author(project: Any) -> bool:
    """Whether the project asks for its author to be named as the producer of its layers; off where it saves no such setting."""
    publish_author, _found = project.readBoolEntry(SETTINGS_SCOPE, PUBLISH_AUTHOR_KEY, False)
    return bool(publish_author)


def read_key_lookups(project: Any) -> bool:
    """Whether the project asks the catalogue to keep the rules that read another layer by a key; off where it saves no such setting."""
    key_lookups, _found = project.readBoolEntry(SETTINGS_SCOPE, KEY_LOOKUPS_KEY, False)
    return bool(key_lookups)


def metadata_gaps(project: Any, publish_author: Optional[bool] = None) -> list[str]:
    """
    What the project's metadata lacks for Portolan (`portolan.portolan_gaps`),
    from the project's author, where `publish_author` asks for it to be named,
    or the project's setting where it is None, its contacts and links, and
    each layer's licence, contacts and links, as QGIS
    holds them now: every layer in the layers panel, less those QGIS could not
    open, other than a WMS, WMTS or XYZ layer, and those the project leaves
    out of WMS, by its name or a group's, which the catalogue leaves out.
    """
    restricted = set(project.readListEntry('WMSRestrictedLayers', '/')[0] or [])
    layers = []
    for tree_layer in project.layerTreeRoot().findLayers():
        layer = tree_layer.layer()
        if layer is None or (not layer.isValid() and layer.providerType() != 'wms'):
            continue
        group, excluded = tree_layer.parent(), layer.name() in restricted
        while group is not None and group.parent() is not None and not excluded:
            excluded = group.name() in restricted
            group = group.parent()
        if excluded:
            continue
        metadata = layer.metadata()
        licence = next((js_trim(text) for text in metadata.licenses() if js_trim(text)), None)
        layers.append(LayerMetadata(layer.name(), licence, _contacts(metadata), _links(metadata)))
    project_metadata = project.metadata()
    named = read_publish_author(project) if publish_author is None else publish_author
    author = (project_metadata.author() or '') if named else ''
    return portolan_gaps(_contacts(project_metadata), layers, author=author, project_links=_links(project_metadata))


def last_change(folder: str, root_file_name: str) -> Optional[str]:
    """
    When the catalogue in `folder` last changed, in local time, such as
    `today at 2:05 pm` or `27 Nov 2026 at 2:05 am`: the last change of its
    root document, at `root_file_name`, a path relative to `folder` joined by
    `/`, where the folder holds it. None otherwise.
    """
    if not folder:
        return None
    root = os.path.join(folder, *root_file_name.split('/'))
    try:
        if not os.path.isfile(root):
            return None
        when = datetime.fromtimestamp(os.path.getmtime(root))
    except OSError:
        return None
    day = 'today' if when.date() == datetime.now().date() else f'{when.day} {_MONTHS[when.month - 1]} {when.year}'
    return f'{day} at {when.hour % 12 or 12}:{when.minute:02d} {"am" if when.hour < 12 else "pm"}'


def status_text(exporting: bool, write_on_save: bool, bucket: Optional[str], changed: Optional[str]) -> tuple[str, str]:
    """
    The QUAC page's status line, as the page's choices stand: what the chosen
    way does, then the rest, ending with when the catalogue in the folder last
    changed (`last_change`). `bucket` is the bucket an export uploads to, empty
    where none is named yet, or None where it uploads nowhere.
    """
    if exporting:
        upload = '' if bucket is None else f' and uploads it to {bucket or "an S3 bucket"}'
        when = f'Last changed {changed}.' if changed else 'Not exported yet.'
        return 'Exports when you ask.', f'{WRITE_NOW_PATH} exports a copy{upload}. {when}'
    when = f'Last changed {changed}.' if changed else 'Not written yet.'
    if write_on_save:
        return 'Writes on each save.', when
    return 'Writes when you ask.', f'Choose {WRITE_NOW_PATH}. {when}'


def plugin_metadata() -> dict[str, str]:
    """The `[general]` section of the plugin's `metadata.txt`: its version, homepage and tracker among them."""
    parser = configparser.ConfigParser(interpolation=None)
    parser.read(os.path.join(os.path.dirname(__file__), 'metadata.txt'), encoding='utf-8')
    return dict(parser['general']) if parser.has_section('general') else {}


def _mix(base: QColor, other: QColor, amount: float) -> QColor:
    """`base` moved `amount` of the way to `other`."""
    return QColor(*(round(getattr(base, part)() * (1 - amount) + getattr(other, part)() * amount) for part in ('red', 'green', 'blue')))


class WrappedLabel(QLabel):
    """
    A label that wraps its text and keeps the height its lines need at its
    width as its minimum, so a page that is no taller than its window does not
    squeeze the text, and the page's own minimum height holds all of it.
    """

    def resizeEvent(self, event: Any) -> None:  # noqa: N802 - the name Qt calls
        super().resizeEvent(event)
        wanted = self.heightForWidth(self.width())
        if wanted != self.minimumHeight():
            self.setMinimumHeight(wanted)


class SettingsPage(QgsOptionsPageWidget):
    """
    The QUAC page of Project Properties, from the top:

    - What QUAC does, beside its mark, with a link to what STAC is.
    - A status line, as the page's choices stand: what the chosen way does,
      and when the catalogue in the folder last changed, with a button that
      opens the folder and one that opens the catalogue in a viewer, a web
      app such as STAC Browser, the one last opened, with the others and
      copying the catalogue's address in its menu (`viewers.py`). That one
      is off until the folder has a web address. Before a viewer opens, the
      catalogue is asked for as the viewer would ask for it
      (`viewer_check.py`), and where the answer says the viewer may fail to
      open it, the page's own message bar, under the status line, says why
      and links to how to set up the bucket; the viewer opens all the same.
      Under the status line, a mark says the export is a Portolan catalogue
      where it is one, and nothing is said where it is not.
      For a project not saved as a file, a note to save it first takes its
      place, and every control is off.
    - How the project publishes, in a box of its own: linking its data where
      it is, with writing on save, or exporting a copy of every layer, in the
      formats ticked. Each way says when to choose it, and only the chosen
      way's settings show. While exporting, where the project has a raster
      layer they apply to, the choices for how raster layers' copies are
      compressed (`raster_copies`): the project's imagery quality, keeping
      every cell value by default, lossless WebP, or WebP at a quality, and, for each
      floating-point raster, beside its range of values, an error limit in
      its own units, blank by default, which keeps every value, saved as the
      layer's custom property, with a warning beside a limit that is not a
      number above 0 or is more than 1% of the range.
    - Where, in a box of its own: the folder, the root document's name, and
      the folder's web address, if it has one, for opening it in a viewer.
    - While exporting, uploading the export to an S3 bucket, in QGIS's
      collapsible box with a tick box in its heading, open while ticked: the
      bucket's name, the folder in it, an S3-compatible store's endpoint, and
      an "AWS S3" configuration from QGIS's Authentication Manager, saved by
      its id.
    - A tickbox in a row of its own, off by default, that names the
      project's author, which it shows, as the producer of its layers in the
      catalogue, with a note that QGIS fills in the author from the
      computer's account name and where to change it. Where the author is
      blank, the note says so and the tickbox is off and cannot be ticked.
    - Where the project's metadata lacks something that helps people reuse
      the data, such as a licence or a contact for whoever hosts it, a
      collapsible box, closed each time the page opens, whose heading counts
      the suggestions and which lists them (`portolan.portolan_gaps`).
    - The plugin's version, links to its documentation and its issues, and
      who made it.

    The colours come from QGIS's palette, so the page follows its theme. The
    settings are saved in the project (`QgsProject.writeEntry`), the folder
    relative to the project file, when Project Properties is closed with OK
    or Apply.
    """

    def __init__(self, parent: Any = None) -> None:
        super().__init__(parent)
        project = QgsProject.instance()
        self._saved_as_file = saved_as_file(project)
        write_on_save, setting = read_settings(project)
        self._project_file_name = project.fileName() or 'project.qgz'
        palette = self.palette()
        window = palette.color(QPalette.ColorRole.Window)
        text = palette.color(QPalette.ColorRole.WindowText)
        self._muted_colour = _mix(text, window, 0.3)
        on_dark = window.lightness() < 128
        style = self.style()
        indent = style.pixelMetric(QStyle.PixelMetric.PM_ExclusiveIndicatorWidth) + style.pixelMetric(QStyle.PixelMetric.PM_RadioButtonLabelSpacing)

        # What QUAC does.
        mark = QLabel()
        mark.setPixmap(QIcon(MARK).pixmap(QSize(44, 44)))
        mark.setFixedSize(44, 44)
        name = QLabel(TITLE)
        title_font = name.font()
        if title_font.pointSizeF() > 0:
            title_font.setPointSizeF(title_font.pointSizeF() * 1.3)
        title_font.setBold(True)
        name.setFont(title_font)
        self.purpose = self._label(f'{escape(PURPOSE)} <a href="{STAC_ADDRESS}">What is STAC?</a>', muted=True)
        about = QVBoxLayout()
        about.setSpacing(2)
        about.addWidget(name)
        about.addWidget(self.purpose)
        header = QHBoxLayout()
        header.setSpacing(14)
        header.addWidget(mark, 0, Qt.AlignmentFlag.AlignTop)
        header.addLayout(about, 1)

        # The status line, or the note to save the project first.
        self.status = self._label('')
        self.open_folder = QPushButton('Open folder')
        self.open_folder.clicked.connect(self._open_folder)
        self._viewer = find_viewer(str(QgsSettings().value(LAST_VIEWER_SETTING, '') or ''))
        self.open_in = QToolButton()
        self.open_in.setPopupMode(QToolButton.ToolButtonPopupMode.MenuButtonPopup)
        self.open_in.setMinimumHeight(self.open_folder.sizeHint().height())
        self.open_in.clicked.connect(lambda _checked=False: self._open_in(self._viewer))
        self.viewer_menu = QMenu(self.open_in)
        for viewer in VIEWERS:
            self.viewer_menu.addAction(f'Open in {viewer.name}').triggered.connect(lambda _checked=False, viewer=viewer: self._open_in(viewer))
        self.viewer_menu.addSeparator()
        self.copy_address = self.viewer_menu.addAction(COPY_ADDRESS_LABEL)
        self.copy_address.triggered.connect(self._copy_address)
        self.open_in.setMenu(self.viewer_menu)
        self._check: Optional[CatalogueCheck] = None
        # Opens a viewer's link; a check without a browser puts its own here.
        self.open_link: Any = QDesktopServices.openUrl
        # The page's own message bar, since QGIS's sits behind Project Properties.
        self.message_bar = QgsMessageBar()
        self.status_panel = self._panel('quacStatus', _mix(window, text, 0.04), _mix(window, text, 0.16))
        status_buttons = QHBoxLayout()
        status_buttons.setSpacing(8)
        status_buttons.addStretch(1)
        status_buttons.addWidget(self.open_folder)
        status_buttons.addWidget(self.open_in)
        status_row = QVBoxLayout(self.status_panel)
        status_row.setContentsMargins(12, 8, 10, 8)
        status_row.setSpacing(6)
        status_row.addWidget(self.status)
        # Shown only where the export is a Portolan catalogue (`declares_portolan`); nothing is said where it is not.
        self.portolan_mark = self._label(f'{escape(PORTOLAN_MARK)} <a href="{PORTOLAN_ADDRESS}">About Portolan</a>', muted=True)
        status_row.addWidget(self.portolan_mark)
        status_row.addLayout(status_buttons)
        highlight = palette.color(QPalette.ColorRole.Highlight)
        self.not_saved = self._panel('quacNotSaved', _mix(window, highlight, 0.14), _mix(window, highlight, 0.5))
        not_saved_row = QHBoxLayout(self.not_saved)
        not_saved_row.setContentsMargins(12, 9, 12, 9)
        not_saved_row.addWidget(self._label(escape(NOT_SAVED_NOTE)), 1)

        # How the project publishes.
        self.link = QRadioButton(LINK_LABEL)
        self.link_note = self._label(escape(LINK_PURPOSE), muted=True, indent=indent)
        self.write_on_save = QCheckBox('Write the catalogue each time the project is saved')
        self.write_on_save.setChecked(write_on_save)
        self.export = QRadioButton(EXPORT_LABEL)
        self.export_note = self._label(escape(EXPORT_PURPOSE), muted=True, indent=indent)
        self._mode = QButtonGroup(self)
        self._mode.addButton(self.link)
        self._mode.addButton(self.export)
        (self.export if read_mode(project) == EXPORT else self.link).setChecked(True)

        writable = writable_formats()
        chosen = read_formats(project)
        self.geoparquet = QCheckBox('GeoParquet')
        self.flatgeobuf = QCheckBox('FlatGeobuf')
        self.geopackage = QCheckBox('GeoPackage')
        self.geojson = QCheckBox('GeoJSON')
        self.csv = QCheckBox('CSV')
        self.csv.setToolTip(CSV_PURPOSE)
        self._format_boxes = {GEOPARQUET: self.geoparquet, FLATGEOBUF: self.flatgeobuf, GEOPACKAGE: self.geopackage, GEOJSON: self.geojson, CSV: self.csv}
        for format_id, box in self._format_boxes.items():
            box.setChecked(format_id in chosen and format_id in writable)
        self._geoparquet_writable = GEOPARQUET in writable
        if not self._geoparquet_writable:
            self.flatgeobuf.setChecked(self.flatgeobuf.isChecked() or GEOPARQUET in chosen)
            self.geoparquet.setToolTip(GEOPARQUET_UNAVAILABLE)
        self.pmtiles = QCheckBox('PMTiles')
        self._pmtiles_writable = PMTILES in writable
        self.pmtiles.setChecked(PMTILES in chosen and self._pmtiles_writable)
        self.pmtiles.setToolTip(PMTILES_PURPOSE if self._pmtiles_writable else PMTILES_UNAVAILABLE)
        formats = QGridLayout()
        formats.setHorizontalSpacing(16)
        for index, box in enumerate((self.geoparquet, self.flatgeobuf, self.pmtiles, self.geopackage, self.geojson, self.csv)):
            formats.addWidget(box, index // 3, index % 3)
        formats.setColumnStretch(3, 1)
        self.format_note = QLabel()
        self.format_note.setWordWrap(True)
        self.format_note.setOpenExternalLinks(True)
        # What the project's metadata lacks, read once the page is laid out (`_show_author`).
        self._portolan_gaps: list[str] = []
        format_choice = QVBoxLayout()
        format_choice.setSpacing(2)
        format_choice.addLayout(formats)
        format_choice.addWidget(self.format_note)
        self._show_raster_choices(project, indent)

        upload_on, _found = project.readBoolEntry(SETTINGS_SCOPE, UPLOAD_KEY, False)
        # A box whose heading is the tick box, as on QGIS's own pages; it opens while ticked.
        self.upload = self._collapsible(UPLOAD_LABEL)
        self.upload.setCheckable(True)
        self.upload.setChecked(bool(upload_on))
        self.upload.setCollapsed(not upload_on)
        self.bucket = QLineEdit(project.readEntry(SETTINGS_SCOPE, BUCKET_KEY, '')[0])
        self.bucket.setPlaceholderText('parks-catalogue')
        self.bucket_folder = QLineEdit(project.readEntry(SETTINGS_SCOPE, BUCKET_FOLDER_KEY, '')[0])
        self.bucket_folder.setPlaceholderText("The bucket's top level")
        self.endpoint = QLineEdit(project.readEntry(SETTINGS_SCOPE, ENDPOINT_KEY, '')[0])
        self.endpoint.setPlaceholderText('Amazon S3')
        self.endpoint.setToolTip(ENDPOINT_PURPOSE)
        self.credentials = QgsAuthConfigSelect(self, AWS_S3_PROVIDER)
        self.credentials.setConfigId(project.readEntry(SETTINGS_SCOPE, AUTHCFG_KEY, '')[0])
        self.upload_settings = QWidget()
        upload_form = QFormLayout(self.upload_settings)
        upload_form.setContentsMargins(0, 0, 0, 0)
        upload_form.addRow('Bucket', self.bucket)
        upload_form.addRow('Folder in bucket', self.bucket_folder)
        upload_form.addRow('Endpoint', self.endpoint)
        upload_form.addRow('Credentials', self.credentials)
        self._upload_fields = (self.bucket, self.bucket_folder, self.endpoint, self.credentials)
        upload_box = QVBoxLayout(self.upload)
        upload_box.setContentsMargins(BOX_MARGIN, BOX_MARGIN, BOX_MARGIN, BOX_MARGIN)
        upload_box.addWidget(self.upload_settings)

        # Whether the catalogue names the project's author as the producer of its layers (`_show_author`).
        self.publish_author = QCheckBox()
        self.publish_author.setChecked(read_publish_author(project))
        self.author_note = self._label('', muted=True, indent=indent)
        self.author_row = QWidget()
        author_layout = QVBoxLayout(self.author_row)
        author_layout.setContentsMargins(0, 0, 0, 0)
        author_layout.setSpacing(0)
        author_layout.addWidget(self.publish_author)
        author_layout.addWidget(self.author_note)

        # Whether the catalogue keeps a field's default or constraint that reads another layer by a key (`catalogue/key_lookups`).
        self.key_lookups = QCheckBox(KEY_LOOKUPS_LABEL)
        self.key_lookups.setToolTip(KEY_LOOKUPS_PURPOSE)
        self.key_lookups.setChecked(read_key_lookups(project))
        # A link to the plugin page's section on these rules, beside the tick box rather than in its text, so a click on it
        # opens the browser and leaves the box as it is; none where the plugin's metadata gives no homepage.
        homepage = plugin_metadata().get('homepage')
        self.key_lookups_link = self._label(f'<a href="{escape(homepage + KEY_LOOKUPS_ANCHOR)}">{KEY_LOOKUPS_LINK}</a>', small=True) if homepage else None
        self.key_lookups_row = QWidget()
        key_lookups_layout = QHBoxLayout(self.key_lookups_row)
        key_lookups_layout.setContentsMargins(0, 0, 0, 0)
        key_lookups_layout.setSpacing(8)
        key_lookups_layout.addWidget(self.key_lookups)
        if self.key_lookups_link is not None:
            key_lookups_layout.addWidget(self.key_lookups_link)
        key_lookups_layout.addStretch(1)

        # What the project's metadata lacks for people reusing the data (`portolan_gaps`), closed until opened.
        self.suggestions_box = self._collapsible(suggestions_title(0))
        self.suggestions_box.setCollapsed(True)
        self.suggestions = WrappedLabel()
        self.suggestions.setTextFormat(Qt.TextFormat.RichText)
        self.suggestions.setWordWrap(True)
        self.suggestions.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        suggestions_layout = QVBoxLayout(self.suggestions_box)
        suggestions_layout.setContentsMargins(BOX_MARGIN, BOX_MARGIN, BOX_MARGIN, BOX_MARGIN)
        suggestions_layout.addWidget(self.suggestions)

        self.link_settings = QWidget()
        link_form = QVBoxLayout(self.link_settings)
        link_form.setContentsMargins(indent, 2, 0, 0)
        link_form.addWidget(self.write_on_save)
        self.export_settings = QWidget()
        export_form = QFormLayout(self.export_settings)
        export_form.setContentsMargins(indent, 4, 0, 0)
        export_form.addRow('Formats', format_choice)
        export_form.addRow('Rasters', self.raster_settings)
        export_form.labelForField(self.raster_settings).setVisible(not self.raster_settings.isHidden())

        self.how_box = QGroupBox('How to publish')
        how = QVBoxLayout(self.how_box)
        how.setContentsMargins(BOX_MARGIN, BOX_MARGIN, BOX_MARGIN, BOX_MARGIN)
        how.setSpacing(0)
        for index, (radio, note, settings) in enumerate(((self.export, self.export_note, self.export_settings), (self.link, self.link_note, self.link_settings))):
            if index:
                how.addSpacing(10)
            how.addWidget(radio)
            how.addWidget(note)
            how.addWidget(settings)

        # Where.
        self.folder = QgsFileWidget()
        self.folder.setStorageMode(getattr(QgsFileWidget, 'GetDirectory', None) or QgsFileWidget.StorageMode.GetDirectory)
        self.folder.setDialogTitle('Folder for the STAC catalogue')
        # Its text follows the way chosen (`_show_catalogue`).
        self.root_file = self._label('', muted=True)
        self.where_box = QGroupBox('Where')
        where_form = QFormLayout(self.where_box)
        where_form.setContentsMargins(BOX_MARGIN, BOX_MARGIN, BOX_MARGIN, BOX_MARGIN)
        where_form.addRow('Folder', self.folder)
        where_form.addRow('Catalogue', self.root_file)
        self.web_address = QLineEdit(project.readEntry(SETTINGS_SCOPE, WEB_ADDRESS_KEY, '')[0])
        self.web_address.setPlaceholderText(WEB_ADDRESS_HINT)
        self.web_address.setToolTip(WEB_ADDRESS_PURPOSE)
        self.web_address.setCursorPosition(0)
        where_form.addRow('Web address', self.web_address)
        where_form.labelForField(self.web_address).setToolTip(WEB_ADDRESS_PURPOSE)

        # The plugin's version, its links, and who made it.
        metadata = plugin_metadata()
        links = [escape(f'{TITLE} {metadata.get("version", "")}'.strip())]
        links += [f'<a href="{escape(address)}">{label}</a>' for label, address in (('Documentation', metadata.get('homepage')), ('Report a problem', metadata.get('tracker'))) if address]
        self.about = self._label(' · '.join(links), muted=True, small=True)
        made_by = self._label('Made by', muted=True, small=True)
        maker_logo = QLabel()
        maker_logo.setPixmap(QIcon(MAKER_LOGO_ON_DARK if on_dark else MAKER_LOGO).pixmap(QSize(22, 14)))
        self.maker = self._label(f'<a href="{MAKER_ADDRESS}" style="color: {self._muted_colour.name()}; text-decoration: none">{MAKER}</a>', muted=True, small=True)
        footer = QHBoxLayout()
        footer.setSpacing(5)
        footer.addWidget(self.about)
        footer.addStretch(1)
        footer.addWidget(made_by)
        footer.addWidget(maker_logo)
        footer.addWidget(self.maker)
        rule = QFrame()
        rule.setFrameShape(QFrame.Shape.HLine)
        rule.setFrameShadow(QFrame.Shadow.Plain)
        rule_palette = rule.palette()
        rule_palette.setColor(QPalette.ColorRole.WindowText, _mix(window, text, 0.16))
        rule.setPalette(rule_palette)

        body = QWidget()
        body.setMaximumWidth(680)
        layout = QVBoxLayout(body)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(16)
        layout.addLayout(header)
        layout.addWidget(self.status_panel)
        layout.addWidget(self.message_bar)
        layout.addWidget(self.not_saved)
        layout.addWidget(self.how_box)
        layout.addWidget(self.where_box)
        layout.addWidget(self.upload)
        layout.addWidget(self.author_row)
        layout.addWidget(self.key_lookups_row)
        layout.addWidget(self.suggestions_box)
        layout.addStretch(1)
        layout.addWidget(rule)
        layout.addLayout(footer)
        page = QHBoxLayout(self)
        page.setContentsMargins(PAGE_LEFT_MARGIN, PAGE_MARGIN, PAGE_MARGIN, PAGE_MARGIN)
        page.addWidget(body, 1)
        page.addStretch(0)

        if self._saved_as_file:
            home = project_folder(project)
            self.folder.setDefaultRoot(home)
            self.folder.setFilePath(chosen_folder(home, setting))
        self.status_panel.setVisible(self._saved_as_file)
        self.not_saved.setVisible(not self._saved_as_file)

        self.link.toggled.connect(self._enable_options)
        self.upload.toggled.connect(self._upload_toggled)
        self.write_on_save.toggled.connect(self._show_status)
        self.bucket.textChanged.connect(self._show_status)
        self.folder.fileChanged.connect(self._show_status)
        self.web_address.textChanged.connect(self._show_viewer)
        for box in (*self._format_boxes.values(), self.pmtiles):
            box.toggled.connect(self._show_format_note)
        self._show_author(project)
        self.publish_author.toggled.connect(self._read_gaps)
        self._enable_options()
        self._show_viewer()
        if not self._saved_as_file:
            for control in (self.folder, self.root_file, self.web_address, self.open_in, self.link, self.link_note, self.export, self.export_note, self.write_on_save, *self._format_boxes.values(), self.pmtiles, self.upload, *self._upload_fields, self.publish_author, self.author_note, self.key_lookups, self.imagery_quality, *self.error_limits.values()):
                control.setEnabled(False)

    def _label(self, text: str, muted: bool = False, small: bool = False, indent: int = 0) -> QLabel:
        """A label of rich text that wraps, opens its links in the browser, and is in the muted colour where `muted`."""
        label = QLabel(text)
        label.setTextFormat(Qt.TextFormat.RichText)
        label.setWordWrap(not small)
        label.setOpenExternalLinks(True)
        label.setContentsMargins(indent, 0, 0, 0)
        if muted:
            palette = label.palette()
            for group in (QPalette.ColorGroup.Active, QPalette.ColorGroup.Inactive):
                palette.setColor(group, QPalette.ColorRole.WindowText, self._muted_colour)
            label.setPalette(palette)
        if small:
            font = label.font()
            if font.pointSizeF() > 0:
                font.setPointSizeF(font.pointSizeF() * 0.92)
            label.setFont(font)
        return label

    @staticmethod
    def _panel(name: str, background: QColor, border: QColor) -> QFrame:
        """A panel with a faint background and border, in colours worked out from QGIS's palette."""
        panel = QFrame()
        panel.setObjectName(name)
        panel.setStyleSheet(f'QFrame#{name} {{ background-color: {background.name()}; border: 1px solid {border.name()}; border-radius: 3px; }}')
        return panel

    @staticmethod
    def _collapsible(title: str) -> Any:
        """QGIS's collapsible box, which starts as the page sets it each time rather than as it was last left."""
        box = QgsCollapsibleGroupBox(title)
        box.setSaveCollapsedState(False)
        box.setSaveCheckedState(False)
        return box

    def _show_raster_choices(self, project: Any, indent: int) -> None:
        """
        Lays out the choices for how raster layers' copies are compressed
        (`raster_copies`), shown while exporting where the project has a
        raster they apply to: the project's imagery quality, where it has
        imagery, and an error limit for each floating-point raster, beside its
        range of values, which is read once the page is shown (`_read_ranges`).
        """
        webp, lerc = lossy_codecs()
        rasters = [layer for layer in project.mapLayers().values() if has_cells(layer)]
        shapes = {layer.id(): raster_shape(layer) for layer in rasters}
        self._limit_layers = sorted((layer for layer in rasters if takes_error_limit(shapes[layer.id()])), key=lambda layer: layer.name().lower())
        has_imagery = any(is_imagery(shape) for shape in shapes.values())

        self.raster_settings = QWidget()
        grid = QGridLayout(self.raster_settings)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(4)
        row = 0
        self.imagery_quality = QComboBox()
        self.imagery_quality.addItem(KEEP_EVERY_VALUE, 0)
        chosen = read_project_imagery_quality(project)
        # From the largest copy to the smallest: lossless WebP, then each quality, highest first.
        for quality in sorted({*IMAGERY_QUALITIES, *([chosen] if chosen else [])}, reverse=True):
            self.imagery_quality.addItem(imagery_choice_label(quality), quality)
        self.imagery_quality.setCurrentIndex(max(self.imagery_quality.findData(chosen if webp and chosen else 0), 0))
        self.imagery_quality.setToolTip(IMAGERY_PURPOSE if webp else WEBP_UNAVAILABLE)
        self.imagery_quality.setEnabled(webp)
        self._webp = webp
        self.imagery_label = QLabel('Imagery')
        if has_imagery:
            grid.addWidget(self.imagery_label, row, 0)
            grid.addWidget(self.imagery_quality, row, 1, 1, 3)
            row += 1
        else:
            self.imagery_label.setVisible(False)
            self.imagery_quality.setVisible(False)

        # Each floating-point raster's error limit, by layer id, with its range and the warning beside it.
        self.error_limits: dict[str, QLineEdit] = {}
        self._ranges: dict[str, QLabel] = {}
        self._limit_warnings: dict[str, QLabel] = {}
        self._value_ranges: dict[str, tuple[float, float]] = {}
        self._lerc = lerc
        self.error_limit_note = self._label(escape(ERROR_LIMIT_NOTE if lerc else LERC_UNAVAILABLE, quote=False), muted=True)
        if self._limit_layers:
            grid.addWidget(self.error_limit_note, row, 0, 1, 4)
            row += 1
        for layer in self._limit_layers:
            limit = read_layer_max_z_error(layer)
            edit = QLineEdit(error_text(limit) if limit is not None else '')
            edit.setPlaceholderText(KEEP_EVERY_VALUE)
            edit.setEnabled(lerc)
            edit.setMaximumWidth(140)
            value_range = self._label('…', muted=True, small=True)
            warning = self._label('', muted=True, small=True)
            name = QLabel(layer.name())
            name.setToolTip(layer.name())
            grid.addWidget(name, row, 0)
            grid.addWidget(value_range, row, 1)
            grid.addWidget(edit, row, 2)
            grid.addWidget(warning, row + 1, 1, 1, 3)
            warning.setVisible(False)
            edit.textChanged.connect(lambda _text, layer_id=layer.id(): self._show_limit_warning(layer_id))
            self.error_limits[layer.id()] = edit
            self._ranges[layer.id()] = value_range
            self._limit_warnings[layer.id()] = warning
            row += 2
        grid.setColumnStretch(3, 1)
        self.raster_settings.setVisible(has_imagery or bool(self._limit_layers))
        if self._limit_layers:
            QTimer.singleShot(0, self._read_ranges)

    def _read_ranges(self) -> None:
        """Reads each floating-point raster's range of values, from a sample of its cells as the layer styling panel does, and shows it beside its error limit."""
        if sip.isdeleted(self):
            return
        statistic = getattr(Qgis, 'RasterBandStatistic', None) or QgsRasterBandStats
        for layer in self._limit_layers:
            if sip.isdeleted(layer) or not layer.isValid():
                continue
            with warnings.catch_warnings():
                # QGIS's Python marks the whole method deprecated, for its old form whose statistics are an int.
                warnings.simplefilter('ignore', DeprecationWarning)
                statistics = layer.dataProvider().bandStatistics(1, statistic.Min | statistic.Max, QgsRectangle(), 250_000)
            self._value_ranges[layer.id()] = (statistics.minimumValue, statistics.maximumValue)
            self._ranges[layer.id()].setText(escape(value_range_text(statistics.minimumValue, statistics.maximumValue), quote=False))
            self._show_limit_warning(layer.id())

    def _show_limit_warning(self, layer_id: str) -> None:
        """Under a layer's error limit, says where it is not a number above 0, so every value is kept, or more than 1% of the layer's range of values."""
        text = self.error_limits[layer_id].text().strip()
        limit = read_max_z_error(text)
        value_range = self._value_ranges.get(layer_id)
        if text and limit is None:
            warning = NOT_A_LIMIT
        elif limit is not None and value_range is not None and wide_error(limit, *value_range):
            warning = WIDE_LIMIT
        else:
            warning = ''
        label = self._limit_warnings[layer_id]
        label.setText(escape(warning, quote=False))
        label.setVisible(bool(warning))

    def _apply_raster_choices(self, project: Any) -> None:
        """Saves the imagery quality in the project, 0 for keeping every value, and each floating-point raster's error limit as its custom property, removed where blank or not a number above 0."""
        quality = self.imagery_quality.currentData() if self._webp else None
        project.writeEntry(SETTINGS_SCOPE, IMAGERY_QUALITY_KEY, int(quality or 0))
        if not self._lerc:
            return
        for layer in self._limit_layers:
            if sip.isdeleted(layer):
                continue
            limit = read_max_z_error(self.error_limits[layer.id()].text())
            if limit is None:
                layer.removeCustomProperty(MAX_Z_ERROR_PROPERTY)
            elif read_layer_max_z_error(layer) != limit:
                layer.setCustomProperty(MAX_Z_ERROR_PROPERTY, error_text(limit))

    def _enable_options(self) -> None:
        """Shows the chosen way's own settings and hides the other's, and the upload's while it is on; turns off what cannot be used."""
        linking = self.link.isChecked()
        self.link_settings.setVisible(linking)
        self.export_settings.setVisible(not linking)
        self.upload.setVisible(not linking)
        self.write_on_save.setEnabled(linking)
        for box in (self.flatgeobuf, self.geopackage, self.geojson, self.csv):
            box.setEnabled(not linking)
        self.geoparquet.setEnabled(not linking and self._geoparquet_writable)
        self.pmtiles.setEnabled(not linking and self._pmtiles_writable)
        self.upload.setEnabled(not linking)
        for control in self._upload_fields:
            control.setEnabled(not linking and self.upload.isChecked())
        self._show_format_note()
        self._show_catalogue()
        self._show_status()

    def _root_file_name(self) -> str:
        """The root document's path in the folder, for the way chosen (`catalogue_names`)."""
        return catalogue_names(self._project_file_name, exported=self.export.isChecked())[0]

    def _show_catalogue(self) -> None:
        """Names the catalogue's root document and where the other documents go, for the way chosen, and the viewer's address with it."""
        root_file_name, children_folder = catalogue_names(self._project_file_name, exported=self.export.isChecked())
        if not self._saved_as_file:
            catalogue = UNSAVED_CATALOGUE
        elif self.export.isChecked():
            catalogue = f'{root_file_name}, with a folder for each layer beside it'
        else:
            catalogue = f'{root_file_name}, with the other documents in {children_folder}/'
        self.root_file.setText(escape(catalogue))
        self._show_viewer()

    def _show_status(self, *_args: Any) -> None:
        """The status line, as the page's choices stand (`status_text`), and the Open folder button, on where the folder exists."""
        if not self._saved_as_file:
            return
        exporting = self.export.isChecked()
        folder = self.folder.filePath()
        bucket = self.bucket.text().strip() if exporting and self.upload.isChecked() else None
        lead, rest = status_text(exporting, self.write_on_save.isChecked(), bucket, last_change(folder, self._root_file_name()))
        self.status.setText(f'<b>{escape(lead)}</b> <span style="color: {self._muted_colour.name()}">{escape(rest)}</span>')
        self.open_folder.setEnabled(bool(folder) and os.path.isdir(folder))

    def _open_folder(self) -> None:
        QDesktopServices.openUrl(QUrl.fromLocalFile(self.folder.filePath()))

    def catalogue_address(self) -> Optional[str]:
        """The catalogue's address on the web, from the web address as typed (`viewers.catalogue_address`), or None."""
        return catalogue_address(self.web_address.text(), self._root_file_name())

    def viewer_link(self, viewer: Viewer) -> Optional[str]:
        """The link that opens the catalogue in `viewer`, or None without a web address."""
        address = self.catalogue_address()
        return viewer.link(address) if address else None

    def _show_viewer(self, *_args: Any) -> None:
        """Names the viewer the button opens, the last one opened, and turns the button on where the folder has a web address and no check is waiting."""
        address = self.catalogue_address()
        self.open_in.setText(f'Open in {self._viewer.name}')
        self.open_in.setEnabled(self._saved_as_file and bool(address) and self._check is None)
        if self._check is not None:
            self.open_in.setToolTip(f'Checking that {self._viewer.name} can read {address}…')
        else:
            self.open_in.setToolTip(f'Opens {address} in {self._viewer.name}. The arrow lists the other ways to open it.' if address else NO_WEB_ADDRESS)

    def _open_in(self, viewer: Viewer) -> None:
        """
        Makes `viewer` the button's viewer, here and next time, asks for the
        catalogue as it would (`viewer_check.py`), and then opens the
        catalogue in it, in the browser, with a warning first where the
        answer says it may fail (`_checked`).
        """
        address = self.catalogue_address()
        link = self.viewer_link(viewer)
        if not address or not link or self._check is not None:
            return
        self._viewer = viewer
        QgsSettings().setValue(LAST_VIEWER_SETTING, viewer.key)
        self.message_bar.clearWidgets()
        self._check = CatalogueCheck(address, viewer.origin, lambda status, headers, error: self._checked(viewer, address, link, status, headers, error))
        self._show_viewer()

    def _checked(self, viewer: Viewer, address: str, link: str, status: Optional[int], headers: dict[str, str], error: str) -> None:
        """
        Shows, on the page's message bar, why `viewer` may fail to open the
        catalogue, from the answer (`viewers.reach_problem`), with a link to
        how to set up the bucket, and opens it in `viewer` all the same.
        Where the page has closed while waiting, only opens it.
        """
        if not sip.isdeleted(self):
            self._check = None
            self._show_viewer()
            problem = reach_problem(address, viewer, status, headers, error)
            if problem is not None:
                QgsMessageLog.logMessage(problem.message, LOG_TAG, _level('Warning'))
                # A label of its own, which wraps, since the bar's own text box shows two lines and scrolls the rest.
                # Made with a parent, so Qt, not Python, owns it, and the bar deletes it with the message.
                warning = QLabel(f'<b>{escape(problem.headline, quote=False)}</b> {escape(problem.detail, quote=False)} <a href="{BUCKET_SETUP_ADDRESS}">{BUCKET_SETUP_LABEL}</a>', self.message_bar)
                warning.setTextFormat(Qt.TextFormat.RichText)
                warning.setWordWrap(True)
                warning.setOpenExternalLinks(True)
                warning.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
                self.message_bar.pushItem(QgsMessageBarItem(warning, _level('Warning'), 0))
        self.open_link(QUrl(link))

    def _copy_address(self) -> None:
        address = self.catalogue_address()
        if address:
            QgsApplication.clipboard().setText(address)

    def _upload_toggled(self, checked: bool) -> None:
        """Opens the upload's box while it is ticked and closes it otherwise, which QGIS's box does not do itself."""
        self.upload.setCollapsed(not checked)
        self._enable_options()

    def _show_format_note(self) -> None:
        """
        Says, while exporting, where the ticked formats would export nothing
        or no vector layer's data, and shows whether the export is a Portolan
        catalogue (`_show_portolan`).
        """
        sentences = []
        data_ticked = any(box.isChecked() for format_id, box in self._format_boxes.items() if format_id != CSV)
        if not data_ticked and not self.csv.isChecked() and not self.pmtiles.isChecked():
            sentences.append(NO_FORMAT_NOTE)
        elif not data_ticked:
            sentences.append(NO_DATA_NOTE)
        self.format_note.setText(' '.join(sentences))
        self.format_note.setVisible(self.export.isChecked() and bool(sentences))
        # The box's layout keeps the export settings' height for their old text until it is invalidated, which clips a note that grows.
        self.how_box.layout().invalidate()
        self._show_portolan()

    def _show_portolan(self) -> None:
        """
        Shows the mark in the status panel where the export is a Portolan
        catalogue (`declares_portolan`), and nothing where it is not; and,
        whichever way the project publishes, what its metadata lacks for
        people reusing the data, each on a line of its own, in a box that
        stays closed until opened, its heading counting them.
        """
        declared = declares_portolan(self.export.isChecked(), self.geoparquet.isChecked() and self._geoparquet_writable, self._portolan_gaps, pmtiles=self.pmtiles.isChecked())
        self.portolan_mark.setVisible(declared)
        gaps = self._portolan_gaps
        self.suggestions_box.setTitle(suggestions_title(len(gaps)))
        self.suggestions.setText(''.join(f'<p style="margin: 0 0 6px 0">{escape(gap, quote=False)}</p>' for gap in gaps))
        self.suggestions_box.setVisible(self._saved_as_file and bool(gaps))

    def _show_author(self, project: Any) -> None:
        """
        Names the project's author on the tickbox, with where QGIS takes it
        from and where to change it; where the author is blank, says so, and
        unticks the tickbox and turns it off. Reads what the project's
        metadata says it lacks with the tickbox as it stands (`_read_gaps`).
        """
        author = js_trim(project.metadata().author() or '')
        # A check box takes `&` as the mark of its shortcut key, so a name's own is doubled.
        self.publish_author.setText(publish_author_label(author).replace('&', '&&'))
        self.author_note.setText(escape(AUTHOR_SOURCE if author else NO_AUTHOR_NOTE))
        if not author:
            self.publish_author.setChecked(False)
        self.publish_author.setEnabled(self._saved_as_file and bool(author))
        self._read_gaps()

    def _read_gaps(self, *_args: Any) -> None:
        """What the project's metadata lacks for Portolan, with the author named where the tickbox is ticked, and shows it (`_show_portolan`)."""
        self._portolan_gaps = metadata_gaps(QgsProject.instance(), self.publish_author.isChecked())
        self._show_portolan()

    def showEvent(self, event: Any) -> None:  # noqa: N802 - the name Qt calls
        """Reads the project's author and metadata again each time the page is shown, as they may have changed under Metadata."""
        self._show_author(QgsProject.instance())
        super().showEvent(event)

    def apply(self) -> None:
        if not self._saved_as_file:
            return
        project = QgsProject.instance()
        project.writeEntry(SETTINGS_SCOPE, MODE_KEY, EXPORT if self.export.isChecked() else LINK)
        project.writeEntry(SETTINGS_SCOPE, WRITE_ON_SAVE_KEY, self.write_on_save.isChecked())
        project.writeEntry(SETTINGS_SCOPE, FOLDER_KEY, folder_setting(project_folder(project), self.folder.filePath()))
        project.writeEntry(SETTINGS_SCOPE, FORMATS_KEY, [format_id for format_id, box in (*self._format_boxes.items(), (PMTILES, self.pmtiles)) if box.isChecked()])
        project.writeEntry(SETTINGS_SCOPE, UPLOAD_KEY, self.upload.isChecked())
        project.writeEntry(SETTINGS_SCOPE, BUCKET_KEY, self.bucket.text().strip())
        project.writeEntry(SETTINGS_SCOPE, BUCKET_FOLDER_KEY, self.bucket_folder.text().strip())
        project.writeEntry(SETTINGS_SCOPE, ENDPOINT_KEY, self.endpoint.text().strip())
        project.writeEntry(SETTINGS_SCOPE, AUTHCFG_KEY, self.credentials.configId())
        project.writeEntry(SETTINGS_SCOPE, WEB_ADDRESS_KEY, self.web_address.text().strip())
        project.writeEntry(SETTINGS_SCOPE, PUBLISH_AUTHOR_KEY, self.publish_author.isChecked())
        project.writeEntry(SETTINGS_SCOPE, KEY_LOOKUPS_KEY, self.key_lookups.isChecked())
        self._apply_raster_choices(project)
