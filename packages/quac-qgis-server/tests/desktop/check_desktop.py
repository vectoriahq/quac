"""
The plugin's QGIS Desktop part in QGIS's own Python, with no window: run with
QGIS's Python bindings and `QT_QPA_PLATFORM=offscreen`.

    QT_QPA_PLATFORM=offscreen python3 tests/desktop/check_desktop.py [screenshot.png]

It lays out the plugin as QGIS installs it, starts it through `classFactory`
with a stand-in for QGIS's `iface`, and saves a made-up project:

1. with the option off, and checks nothing is written;
2. with the option on and `publish/` chosen, and checks the documents, the
   data hrefs and the size and last change of Parks's data file, the QML styles
   and a categorised one's field, the map
   canvas's extent in WGS84 as the initial view, a default and the form's
   order and conditions, a condition reading a layer left out not being
   written, the web map links of an XYZ
   layer and of a WMS layer whose made-up server QGIS cannot reach, and the
   message bar's one warning for a layer whose data is outside the folder;
3. after removing a layer, and closed as soon as it is saved, and checks only
   that layer's document and style are removed;
4. after a layer's data file is deleted and the project read again, and checks
   that layer is left out with its own warning;
5. with the option off, through Project ▸ Write STAC: saved, with
   changes not yet saved, and for a project not saved as a file;
6. through the Processing algorithm, on two made-up project files one after
   the other, as batch mode runs them, and on a file that is not a project,
   checking the project on screen is untouched;
7. a project of its own holding a GeoPackage layer, and checks its primary
   key, its feature id filled by the data, and a text field's length; and
   the time span QGIS gives a made-up layer's export
   (`qgis_inputs.layer_time_span`), by its temporal settings, its one date
   column, its filter and the fields its copy leaves out, in UTC, with or
   without geometry, and the one column it is read from
   (`qgis_inputs.layer_primary_datetime`);
8. a project set to export a copy of every layer, with GeoParquet and
   FlatGeobuf ticked, holding a layer outside its folder and one inside it:
   through Project ▸ Write STAC, in QGIS's task manager, and
   the Processing algorithm, checking each layer is copied in each format
   this QGIS writes, the filter, the field QGIS Server excludes left out,
   WGS84, each copy's and style's size and checksum in the catalogue and the
   layer made read-only; each layer's thumbnail, a PNG drawn in its style, kept as it is
   when nothing changed, and removed with its layer's folder; a save writing
   nothing; the export removed once the project links its data again, and
   the linked catalogue once it exports again. It prints the formats this QGIS writes; then a project of a parent
   layer and a table of its related records with no geometry, checking the
   table has no thumbnail, the parent's is drawn though its scale range
   hides it at its whole extent, and drawn the same in another process, where
   the parent's style file and its document are left as they are, the
   table's Collection giving the time span of its date column as its
   `extent.temporal` and naming that column as its `table:primary_datetime`, and the table's GeoParquet copy follows the parent copy's order
   in row groups of `TABLE_ROW_GROUP_SIZE` rows, where this QGIS writes
   GeoParquet; and a project with an author, exported with the QUAC page's
   author tick box off, by default, and on, checking the author is named
   nowhere and then as the producer, that the tick box names the author and
   saves its setting, and the page with the author blank; and a project of
   Pipes whose default and constraint read Pits by a key, exported with the
   QUAC page's tick box for such rules off, by default, and on, checking they
   are listed as left out and then kept, and that the tick box saves its setting;
   and a project whose style names an SVG and a picture in its folder by
   their full paths, linked and then exported, checking each file is copied
   beside the style, which names the copy from there; and a project of a
   floating-point raster, imagery with a no-data value and a raster of
   classes, with the QUAC page's raster choices made, checking the page
   lists the floating-point raster alone for an error limit, beside its
   range, and warns of a limit that is not a number or is too wide, and that
   the copies are LERC within the limit, WebP with an alpha band where no
   cell changes sides, and every value kept, each lineage saying how, that a
   new limit copies that raster alone again, and that lossless WebP copies
   the imagery alone again with every cell kept;
9. where `QUAC_S3_ENDPOINT` gives an S3 emulator's address, such as
   `http://127.0.0.1:5055`, an export uploaded to a bucket on it, with
   credentials from QGIS's Authentication Manager: from the menu, into a
   folder holding the record of an upload by 0.12.0 or earlier, whose files it
   removes from the bucket, then by the algorithm with nothing changed, with GeoParquet ticked and the metadata
   Portolan needs given, where this QGIS writes GeoParquet, which declares
   every document a Portolan catalogue's and uploads it again, after a layer
   changes and after one is removed; to a bucket that does not exist; through a separate process given
   the master password by `QGIS_AUTH_PASSWORD_FILE`, and one given none; and,
   where `QUAC_S3_REFUSING_ENDPOINT` gives an emulator that checks
   credentials, refused by it;
10. with the same emulator, a catalogue opened in STAC Browser from the QUAC
   page, with the viewer's link caught rather than opened: from a bucket
   whose CORS rule allows any website, with no warning, and from one with no
   CORS rule, a file that is not public, a folder that holds none and an
   address that does not answer, each with its own warning on the page's
   message bar, the viewer opened all the same; and from a page closed while
   the check waits;
11. after `unload`, and checks nothing more is written, the menu action and the
   Processing provider are gone.

It also draws the QUAC page of Project Properties and, given a path, saves it
as a PNG, with a web address given, its menu of viewers as
`<name>-viewers.png`, the page for a project not saved as a file beside it as
`<name>-unsaved.png`, and with the S3 check, the page with an upload set, as
`<name>-upload.png`, and with a viewer's warning, as `<name>-viewer-warning.png`. Exporting
with GeoParquet ticked, it draws the page with its box of suggestions for the
metadata closed, as `<name>-suggestions-closed.png`, and open, for a project
with no metadata as `<name>-suggestions-empty.png` and for one lacking some as
`<name>-suggestions.png`, and for one lacking none, with the Portolan mark, as
`<name>-portolan.png`. It draws the page with the author tick box naming
the author as `<name>-author.png`, and with the author blank as
`<name>-author-blank.png`, and with the tick box that keeps rules reading
another layer by a key as `<name>-key-lookups.png`. It prints what it checked and exits non-zero on a failure. It is not
one of the unit tests: it needs QGIS and its Processing plugin, which it looks
for in QGIS's own `python/plugins` folder.
"""

from __future__ import annotations

import json
import os
import posixpath
import shutil
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional
from urllib.parse import unquote

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
# Draws the settings page at twice the size, as on a high-density screen.
os.environ.setdefault('QT_SCALE_FACTOR', '2')
# A credential store of the check's own, apart from the profile of whoever runs it.
os.environ.setdefault('QGIS_AUTH_DB_DIR_PATH', tempfile.mkdtemp(prefix='quac-auth-'))

PACKAGE = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PACKAGE))

from build_plugin import CATALOGUE_PLUGIN, lay_out_plugin, read_metadata  # noqa: E402

from qgis.core import (  # noqa: E402
    Qgis,
    QgsAbstractMetadataBase,
    QgsApplication,
    QgsAttributeEditorContainer,
    QgsAttributeEditorField,
    QgsCategorizedSymbolRenderer,
    QgsCoordinateReferenceSystem,
    QgsDefaultValue,
    QgsEditFormConfig,
    QgsEditorWidgetSetup,
    QgsExpression,
    QgsExpressionContextUtils,
    QgsFeature,
    QgsField,
    QgsGeometry,
    QgsLayerMetadata,
    QgsOptionalExpression,
    QgsPointXY,
    QgsProcessingException,
    QgsProcessingFeedback,
    QgsProject,
    QgsProjectMetadata,
    QgsRasterLayer,
    QgsRectangle,
    QgsRelation,
    QgsVectorFileWriter,
    QgsVectorLayer,
)
from qgis.gui import QgsMapCanvas  # noqa: E402
from qgis.PyQt.QtWidgets import QGroupBox, QLabel, QMainWindow, QMenu, QWidget  # noqa: E402

try:
    from qgis.PyQt.QtGui import QAction  # noqa: E402
except ImportError:
    from qgis.PyQt.QtWidgets import QAction  # noqa: E402

FAILURES: list[str] = []


def contact(name: str, organization: str, email: str, role: str) -> Any:
    """A contact of QGIS's metadata."""
    found = QgsAbstractMetadataBase.Contact(name)
    found.organization = organization
    found.email = email
    found.role = role
    return found


def set_licence(layer: Any, licence: str, contacts: Any = None) -> None:
    """Gives `layer` a licence, and contacts where given, in its QGIS metadata."""
    metadata = QgsLayerMetadata(layer.metadata())
    metadata.setLicenses([licence])
    if contacts is not None:
        metadata.setContacts(contacts)
    layer.setMetadata(metadata)


def check_suggestions(page: Any, project: Any, screenshot: Any) -> None:
    """
    The box of suggestions for the project's metadata, read again each time
    the page is shown: closed until opened, its heading counting what the
    metadata lacks for people reusing the data, for the project with no
    metadata and for one lacking some, a mirror's source page among them, and
    hidden for one lacking none; and the Portolan mark in the status panel,
    shown only for an export with GeoParquet and without PMTiles of a project
    lacking nothing. Nothing on the page says the export is not a Portolan
    catalogue.
    """
    def shown_again() -> str:
        page.hide()
        page.show()
        QgsApplication.processEvents()
        return page.suggestions.text()

    def drawn(suffix: str, open_box: bool = True) -> None:
        if screenshot:
            opened = open_box and page.suggestions_box.isVisibleTo(page)
            if opened:
                page.suggestions_box.setCollapsed(False)
            show_whole(page)
            if opened:
                # A window taller than the page's least height but shorter than the lines need must not squeeze them.
                host = QWidget()
                page.setParent(host)
                host.resize(860, 1000)
                page.setGeometry(0, 0, 860, 1000)
                host.show()
                page.show()
                QgsApplication.processEvents()
                check(page.suggestions.height() >= page.suggestions.heightForWidth(page.suggestions.width()), f'in a window as tall as the page asks, the suggestions keep the height their lines wrap to: {page.suggestions.height()}')
                page.setParent(None)
                host.deleteLater()
                show_whole(page)
                check(page.suggestions.height() >= page.suggestions.heightForWidth(page.suggestions.width()), 'the suggestions have the height their lines wrap to')
            check(page.grab().save(str(Path(screenshot).with_name(f'{Path(screenshot).stem}-{suffix}.png'))), f'the page is saved as -{suffix}.png')
            page.suggestions_box.setCollapsed(True)

    def says_nothing_against_portolan() -> bool:
        return not any('Not a Portolan' in label.text() for label in page.findChildren(QLabel) if label.isVisibleTo(page))

    layers = {layer.name(): layer for layer in project.mapLayers().values()}
    text = shown_again()
    print('      suggestions:', page.suggestions_box.title(), text)
    check(page.suggestions_box.isVisibleTo(page) and page.suggestions_box.isCollapsed() and not page.suggestions.isVisibleTo(page), 'the suggestions are in a box that is closed when the page opens')
    check(page.suggestions_box.title() == 'Help others reuse this data: 3 suggestions', f'its heading counts them: {page.suggestions_box.title()}')
    check("No contact names who made the data, so people using it can't tell where it comes from." in text and "No contact has the role distributor, so people using the data can't tell who hosts it." in text and "No licence link for any layer, so people can't tell how they may use the data." in text, 'for a project with no metadata, and its author not named, no layer has a producer, a distributor or a licence link')
    check('Benches' not in text and 'Portolan' not in text, 'the suggestions leave out Benches, which QGIS could not open, and do not name Portolan')
    check(not page.portolan_mark.isVisibleTo(page) and says_nothing_against_portolan(), 'with something lacking, the page has no Portolan mark and says nothing against Portolan')
    drawn('suggestions-closed', open_box=False)
    page.suggestions_box.setCollapsed(False)
    check(page.suggestions.isVisibleTo(page), 'opened, the box shows the suggestions')
    page.suggestions_box.setCollapsed(True)
    drawn('suggestions-empty')

    metadata = QgsProjectMetadata(project.metadata())
    metadata.setContacts([contact('Data team', 'Example Council', 'data@example.test', 'originator'), contact('Open data', 'Example Hosting', '', 'distributor')])
    project.setMetadata(metadata)
    set_licence(layers['Parks'], 'CC-BY-4.0')
    set_licence(layers['Trails'], 'https://example.test/licence')
    set_licence(layers['Kinds'], 'cc0-1.0', [contact('Lookups', 'Example Council', 'lookups@example.test', 'owner')])
    project.writeEntry('WMSRestrictedLayers', '/', ['Streets'])
    text = shown_again()
    print('      suggestions:', page.suggestions_box.title(), text)
    check(page.suggestions_box.title() == 'Help others reuse this data: 4 suggestions', f'its heading counts four: {page.suggestions_box.title()}')
    check('No contact has the role distributor for Kinds, so ' in text, 'Kinds, whose own contacts have no distributor, is named')
    check("Example Hosting, the contact with the role distributor, has no email, so people using the data can't reach them." in text, 'the distributor with no email is named')
    check('No licence link for Parcels WMS, so ' in text, f'only Parcels WMS lacks a licence link; Streets, left out of WMS, is not named: {text}')
    check('No source page for ' in text and 'with the MIME type text/html' in text and 'No source page for Kinds' not in text, 'the layers Example Hosting distributes for Example Council have no source page; Kinds, with no distributor, is not named')
    drawn('suggestions')

    page_link = QgsAbstractMetadataBase.Link('Council open data', 'WWW:LINK', 'https://example.test/open-data')
    page_link.mimeType = 'text/html'
    metadata.setContacts([contact('Data team', 'Example Council', 'data@example.test', 'originator'), contact('Open data', 'Example Hosting', 'opendata@example.test', 'distributor')])
    metadata.setLinks([page_link])
    project.setMetadata(metadata)
    set_licence(layers['Kinds'], 'cc0-1.0', [])
    set_licence(layers['Parcels WMS'], 'https://example.test/licence')
    shown_again()
    check(not page.suggestions_box.isVisibleTo(page), 'with nothing lacking, a web page among the project\'s links among it, there is no box of suggestions')
    check(page.portolan_mark.isVisibleTo(page) and '✓ Portolan catalogue' in page.portolan_mark.text() and 'href="https://portolan-sdi.org/"' in page.portolan_mark.text(), f'and the status panel marks the export a Portolan catalogue, linked to Portolan\'s site: {page.portolan_mark.text()}')
    drawn('portolan')
    if page.pmtiles.isEnabled():
        page.pmtiles.setChecked(True)
        check(not page.portolan_mark.isVisibleTo(page) and says_nothing_against_portolan(), 'with PMTiles ticked too, the mark goes, and nothing says why')
        page.pmtiles.setChecked(False)
        check(page.portolan_mark.isVisibleTo(page), 'with PMTiles unticked again, the mark is back')
    page.geoparquet.setChecked(False)
    page.flatgeobuf.setChecked(True)
    check(not page.portolan_mark.isVisibleTo(page) and not page.format_note.isVisibleTo(page) and says_nothing_against_portolan(), 'without GeoParquet, the mark goes, and nothing says why')
    page.flatgeobuf.setChecked(False)
    page.geoparquet.setChecked(True)
    check(page.portolan_mark.isVisibleTo(page), 'with GeoParquet ticked again, the mark is back')
    page.link.setChecked(True)
    check(not page.portolan_mark.isVisibleTo(page), 'while linking, there is no mark')
    page.export.setChecked(True)
    metadata.setLinks([])
    project.removeEntry('WMSRestrictedLayers', '/')
    metadata.setContacts([])
    project.setMetadata(metadata)
    shown_again()
    check(page.suggestions_box.isVisibleTo(page) and page.suggestions_box.isCollapsed(), 'with the metadata gone again, the box of suggestions is back, closed')


def show_whole(page: Any, width: int = 640) -> None:
    """
    Shows `page` `width` pixels wide and as tall as its contents at that
    width, as QGIS's scroll area for a plugin's page lets it be, so that a
    drawing of it shows the whole page as it scrolls in Project Properties.
    A label's new text reaches the page's height only once the events it
    posts have run, so the page is laid out and resized again until its
    height holds.
    """
    height = None
    for _ in range(5):
        QgsApplication.processEvents()
        wanted = max(page.heightForWidth(width), page.minimumSizeHint().height())
        if wanted == height:
            break
        height = wanted
        page.resize(width, height)
        page.show()
    QgsApplication.processEvents()


def save(project: Any, file_name: Optional[str] = None) -> bool:
    """Saves the project on screen as QGIS Desktop's Save does: QGIS writes it, and the event loop then turns once."""
    saved = project.write(file_name) if file_name is not None else project.write()
    QgsApplication.processEvents()
    return saved


def check(condition: bool, what: str) -> None:
    print(('ok    ' if condition else 'FAIL  ') + what)
    if not condition:
        FAILURES.append(what)


class MessageBar:
    def __init__(self) -> None:
        self.messages: list[tuple[str, str, Any]] = []

    def pushMessage(self, title: str, text: str, level: Any = None, duration: int = 0) -> None:  # noqa: N802 - QGIS's name
        self.messages.append((title, text, level))


class Iface:
    """The parts of `QgisInterface` the plugin uses, with a Project menu holding Save, Save As and Close."""

    def __init__(self) -> None:
        self.bar = MessageBar()
        self.factories: list[Any] = []
        self.window = QMainWindow()
        self.project_menu = QMenu('Project', self.window)
        self.save_as = QAction('Save As…', self.window)
        for action in (QAction('Save', self.window), self.save_as, QAction('Close', self.window)):
            self.project_menu.addAction(action)

    def messageBar(self) -> MessageBar:  # noqa: N802 - QGIS's name
        return self.bar

    def mainWindow(self) -> QMainWindow:  # noqa: N802 - QGIS's name
        return self.window

    def projectMenu(self) -> QMenu:  # noqa: N802 - QGIS's name
        return self.project_menu

    def actionSaveProjectAs(self) -> QAction:  # noqa: N802 - QGIS's name
        return self.save_as

    def registerProjectPropertiesWidgetFactory(self, factory: Any) -> None:  # noqa: N802 - QGIS's name
        self.factories.append(factory)

    def unregisterProjectPropertiesWidgetFactory(self, factory: Any) -> None:  # noqa: N802 - QGIS's name
        self.factories.remove(factory)


def points(features: list[dict[str, Any]]) -> str:
    return json.dumps({'type': 'FeatureCollection', 'features': [
        {'type': 'Feature', 'properties': properties, 'geometry': {'type': 'Point', 'coordinates': [115.85 + index * 0.01, -31.95]}}
        for index, properties in enumerate(features)
    ]})


def write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding='utf-8')
    return path


def files_under(folder: Path) -> set[str]:
    return {path.relative_to(folder).as_posix() for path in folder.rglob('*') if path.is_file()}


def export_documents(publish: Path, stem: str) -> dict[str, dict[str, Any]]:
    """The documents an export's root, `<stem>.stac/catalog.json`, links as its children, by their paths under `publish`."""
    root = json.loads((publish / f'{stem}.stac' / 'catalog.json').read_text(encoding='utf-8'))
    paths = [posixpath.normpath(posixpath.join(f'{stem}.stac', link['href'])) for link in root['links'] if link['rel'] == 'child']
    return {path: json.loads((publish / path).read_text(encoding='utf-8')) for path in paths}


def export_copies(folder: Path) -> list[Path]:
    """The copies in an export's `<stem>.stac` folder: each file in a layer's folder but its Collection document, thumbnail, README.md and AGENTS.md."""
    return sorted(path for path in folder.glob('*/*') if path.is_file() and path.parent.name != '_assets' and path.name not in ('collection.json', 'catalog.json', 'thumbnail.png', 'README.md', 'AGENTS.md'))


def layer(project: Any, path: Path, name: str, group: Any) -> QgsVectorLayer:
    added = QgsVectorLayer(str(path), name, 'ogr')
    assert added.isValid(), name
    project.addMapLayer(added, False)
    group.addLayer(added)
    return added


# Made-up web map layers, as QGIS writes their sources. QGIS reaches neither host.
XYZ_SOURCE = 'type=xyz&url=https://tiles.example.test/%7Bz%7D/%7Bx%7D/%7By%7D.png&zmax=19&zmin=0'
WMS_SOURCE = 'crs=EPSG:3857&format=image/png&layers=parcels&styles&url=https://maps.example.test/wms'


def web_layer(project: Any, source: str, name: str, group: Any) -> QgsRasterLayer:
    added = QgsRasterLayer(source, name, 'wms')
    project.addMapLayer(added, False)
    group.addLayer(added)
    return added


class Feedback(QgsProcessingFeedback):
    """Keeps what an algorithm reports."""

    def __init__(self) -> None:
        super().__init__()
        self.warnings: list[str] = []
        self.infos: list[str] = []

    def pushWarning(self, text: str) -> None:  # noqa: N802 - QGIS's name
        self.warnings.append(text)

    def pushInfo(self, text: str) -> None:  # noqa: N802 - QGIS's name
        self.infos.append(text)


def check_field_facts(home: Path) -> None:
    """
    Saves a made-up project holding one GeoPackage layer, with a text field of
    at most 20 characters, writes its catalogue, and checks what QGIS gives
    about the layer's data beyond the project's text: the feature id column as
    the primary key, filled by the data, and the text field's length.
    """
    from quac.desktop import write_catalogue

    home.mkdir(parents=True)
    data = home / 'sites.gpkg'
    source = QgsVectorLayer('Point?crs=EPSG:4326&field=name:string(20)', 'sites', 'memory')
    feature = QgsFeature(source.fields())
    feature.setAttributes(['Site A'])
    feature.setGeometry(QgsGeometry.fromPointXY(QgsPointXY(115.85, -31.95)))
    source.dataProvider().addFeatures([feature])
    options = QgsVectorFileWriter.SaveVectorOptions()
    options.driverName = 'GPKG'
    options.layerName = 'sites'
    written = QgsVectorFileWriter.writeAsVectorFormatV3(source, str(data), QgsProject.instance().transformContext(), options)
    sites = QgsVectorLayer(f'{data}|layername=sites', 'Sites', 'ogr')
    check(sites.isValid(), f'QGIS writes and opens the made-up GeoPackage: {written}')
    project = QgsProject()
    project.addMapLayer(sites)
    project.setFileName(str(home / 'Sites.qgs'))
    check(project.write(), 'the GeoPackage project saves')
    _folder, publication = write_catalogue(project, str(home))
    documents = [json.loads(content) for name, content in publication.files if name.endswith('.json')]
    collection = next((document for document in documents if document.get('type') == 'Collection'), {})
    columns = {column['name']: column for column in collection.get('table:columns', [])}
    check(collection.get('table:primary_key') == ['fid'], f"the GeoPackage layer's primary key is its feature id: {collection.get('table:primary_key')}")
    check(columns.get('fid', {}).get('quac:filled_by_data') is True, f"the feature id is filled by the data: {columns.get('fid')}")
    check(columns.get('name', {}).get('quac:length') == 20, f"the text field holds at most 20 characters: {columns.get('name')}")
    project.clear()


def check_time_spans(home: Path) -> None:
    """
    Checks the time span QGIS gives a made-up layer's export
    (`qgis_inputs.layer_time_span`): Bookings, a GeoJSON table of three
    records with two date columns and a date-time column whose values carry
    a time zone, Visits, one with a single date column, and Trees, points
    with a single date column. Visits gives its date column's span, its
    filter applied, and none where its copy leaves that column out; Trees,
    with geometry, gives its date column's span as a table does; Bookings
    gives none, until its temporal settings are on and name its fields: an
    instant, its start and end fields, and its date-time field, in UTC.
    Settings that are off, or a fixed range, count as none. Each span read
    from one column names it (`qgis_inputs.layer_primary_datetime`).
    """
    from quac.qgis_inputs import layer_primary_datetime, layer_time_span

    home.mkdir(parents=True)
    bookings_file = write(home / 'bookings.geojson', json.dumps({'type': 'FeatureCollection', 'features': [
        {'type': 'Feature', 'geometry': None, 'properties': {'id': 1, 'booked': '2025-03-01', 'arrived': '2025-03-10', 'paid': '2025-03-01T09:00:00+08:00'}},
        {'type': 'Feature', 'geometry': None, 'properties': {'id': 2, 'booked': '2025-01-15', 'arrived': '2025-06-30', 'paid': '2025-01-15T23:30:00Z'}},
        {'type': 'Feature', 'geometry': None, 'properties': {'id': 3, 'booked': '2025-02-20', 'arrived': None, 'paid': None}},
    ]}))
    visits_file = write(home / 'visits.geojson', json.dumps({'type': 'FeatureCollection', 'features': [
        {'type': 'Feature', 'geometry': None, 'properties': {'site': 'A', 'visited': '2024-11-02'}},
        {'type': 'Feature', 'geometry': None, 'properties': {'site': 'B', 'visited': '2025-07-19'}},
        {'type': 'Feature', 'geometry': None, 'properties': {'site': 'A', 'visited': '2024-05-23'}},
    ]}))
    trees_file = write(home / 'trees.geojson', json.dumps({'type': 'FeatureCollection', 'features': [
        {'type': 'Feature', 'geometry': {'type': 'Point', 'coordinates': [115.86, -31.95]}, 'properties': {'species': 'Jarrah', 'planted': '2019-08-14'}},
        {'type': 'Feature', 'geometry': {'type': 'Point', 'coordinates': [115.87, -31.96]}, 'properties': {'species': 'Marri', 'planted': '2021-05-03'}},
    ]}))
    bookings = QgsVectorLayer(str(bookings_file), 'Bookings', 'ogr')
    visits = QgsVectorLayer(str(visits_file), 'Visits', 'ogr')
    trees = QgsVectorLayer(str(trees_file), 'Trees', 'ogr')
    kinds = {field_.name(): field_.typeName() for field_ in bookings.fields()}
    check(bookings.isValid() and visits.isValid() and not bookings.isSpatial() and kinds.get('booked') == 'Date' and kinds.get('paid') == 'DateTime', f'QGIS opens the made-up tables, reading their dates as dates: {kinds}')

    span = layer_time_span(visits, frozenset())
    check(span == ['2024-05-23T00:00:00Z', '2025-07-19T00:00:00Z'], f'Visits gives the span of its one date column: {span}')
    column = layer_primary_datetime(visits, frozenset())
    check(column == 'visited', f'and names that column: {column}')
    span = layer_time_span(visits, frozenset({'visited'}))
    check(span is None, f'and none where its copy leaves that column out: {span}')
    column = layer_primary_datetime(visits, frozenset({'visited'}))
    check(column is None, f'nor names it there: {column}')
    visits.setSubsetString('"site" = \'A\'')
    span = layer_time_span(visits, frozenset())
    check(span == ['2024-05-23T00:00:00Z', '2024-11-02T00:00:00Z'], f'and the span of the records its filter keeps: {span}')

    span = layer_time_span(trees, frozenset())
    check(trees.isValid() and trees.isSpatial() and span == ['2019-08-14T00:00:00Z', '2021-05-03T00:00:00Z'], f'Trees, points with one date column, gives the span of that column: {span}')

    span = layer_time_span(bookings, frozenset())
    check(span is None, f'Bookings, with several date columns and no temporal settings, gives none: {span}')
    column = layer_primary_datetime(bookings, frozenset())
    check(column is None, f'and names no column: {column}')
    settings = bookings.temporalProperties()
    modes = Qgis.VectorTemporalMode
    settings.setMode(modes.FeatureDateTimeInstantFromField)
    settings.setStartField('arrived')
    span = layer_time_span(bookings, frozenset())
    check(span is None, f'nor with temporal settings that are off: {span}')
    settings.setIsActive(True)
    span = layer_time_span(bookings, frozenset())
    check(span == ['2025-03-10T00:00:00Z', '2025-06-30T00:00:00Z'], f'with its temporal settings on, an instant from arrived, it gives the span of arrived: {span}')
    column = layer_primary_datetime(bookings, frozenset())
    check(column == 'arrived', f'and names arrived: {column}')
    span = layer_time_span(bookings, frozenset({'arrived'}))
    check(span is None, f'and none where its copy leaves arrived out: {span}')
    settings.setMode(modes.FeatureDateTimeStartAndEndFromFields)
    settings.setStartField('booked')
    settings.setEndField('arrived')
    span = layer_time_span(bookings, frozenset())
    check(span == ['2025-01-15T00:00:00Z', '2025-06-30T00:00:00Z'], f'from booked to arrived, the earliest and latest of both: {span}')
    column = layer_primary_datetime(bookings, frozenset())
    check(column is None, f'and with two columns names neither: {column}')
    settings.setMode(modes.FeatureDateTimeInstantFromField)
    settings.setStartField('paid')
    span = layer_time_span(bookings, frozenset())
    check(span == ['2025-01-15T23:30:00Z', '2025-03-01T01:00:00Z'], f'an instant from paid, a date-time, in UTC: {span}')
    settings.setMode(modes.FixedTemporalRange)
    span = layer_time_span(bookings, frozenset())
    check(span is None, f'a fixed range counts as no settings, so with several date columns it gives none: {span}')


def check_export(home: Path, processing: Any, iface: Any, plugin: Any, write_now: Any) -> None:
    """
    Saves a made-up project set to export a copy of every layer, with
    every format ticked: Roads outside its folder,
    filtered to the roads with `keep` = 1 and with `owner` excluded from QGIS
    Server, Benches inside it, and Elevation, a raster outside it. Exports it
    from the menu and the algorithm.
    """
    import hashlib
    import time

    from osgeo import ogr

    from quac.copy_data import coordinate_columns, is_point_layer, writable_formats
    from quac.publish import copy_layer_name

    writable = writable_formats()
    print('      writes copies as:', list(writable))
    roads_file = write(home / 'outside' / 'roads.geojson', points([
        {'id': 1, 'name': 'Main road', 'keep': 1, 'owner': 'Example Council'},
        {'id': 2, 'name': 'Old track', 'keep': 0, 'owner': 'Example Trust'},
    ]))
    publish = home / 'publish'
    # Benches has an easting of its own named `x`, so its CSV's coordinate columns are X_WGS84 and Y_WGS84.
    benches_file = write(publish / 'benches.geojson', points([{'id': 1, 'name': 'Bench', 'x': 391234.5}, {'id': 2, 'name': 'Bench', 'x': 392234.5}, {'id': 3, 'name': 'Bench', 'x': 390234.5}]))
    project = QgsProject.instance()
    project.clear()
    roads = layer(project, roads_file, 'Roads', project.layerTreeRoot())
    benches = layer(project, benches_file, 'Benches', project.layerTreeRoot())
    elevation_file = elevation_raster(home / 'outside' / 'elevation.tif')
    elevation = QgsRasterLayer(str(elevation_file), 'Elevation', 'gdal')
    check(elevation.isValid(), 'the made-up raster opens')
    project.addMapLayer(elevation)
    roads.setSubsetString('"keep" = 1')
    hide = getattr(getattr(Qgis, 'FieldConfigurationFlag', None), 'HideFromWfs', None) or QgsField.ConfigurationFlag.HideFromWfs
    roads.setFieldConfigurationFlags(roads.fields().indexOf('owner'), hide)
    project.writeEntry('quac', 'catalogue/folder', 'publish')
    project.writeEntry('quac', 'catalogue/mode', 'export')
    project.writeEntry('quac', 'catalogue/formats', EVERY_FORMAT)
    project.writeEntry('quac', 'catalogue/write_on_save', True)
    check(save(project, str(home / 'Roads.qgz')), 'the export project saves, set to export a copy of every layer')
    check(not (publish / 'Roads.stac').exists() and not (publish / 'Roads.stac.json').exists(), 'a save of a project set to export writes nothing')
    extensions = [extension for format_id, extension in (('geoparquet', 'parquet'), ('flatgeobuf', 'fgb'), ('geopackage', 'gpkg'), ('geojson', 'geojson')) if format_id in writable]
    check(
        is_point_layer(QgsVectorLayer('PointZ?crs=EPSG:4326', 'p', 'memory'))
        and not any(is_point_layer(QgsVectorLayer(kind, 'other', 'memory')) for kind in ('MultiPoint?crs=EPSG:4326', 'LineString?crs=EPSG:4326', 'Polygon?crs=EPSG:4326', 'None')),
        'a CSV copy gives a point layer coordinate columns, and no other layer',
    )
    check(coordinate_columns(['id', 'name']) == ('X', 'Y') and coordinate_columns(['id', 'x']) == ('X_WGS84', 'Y_WGS84') and coordinate_columns(['Y']) == ('X_WGS84', 'Y_WGS84'), 'the coordinate columns are X and Y, or X_WGS84 and Y_WGS84 where the layer has a field named X or Y')

    def check_copies(how: str) -> None:
        documents = export_documents(publish, 'Roads')
        check(not (publish / 'Roads.stac.json').exists(), f'{how}: the export writes no Roads.stac.json')
        for name, copied_layer in (('Roads', roads), ('Benches', benches)):
            document_path, collection = next((path, document) for path, document in documents.items() if document.get('title') == name)
            check(collection['quac:editable'] is False, f'{how}: {name} is read-only')
            check(collection.get('table:row_count') == {'Roads': 1, 'Benches': 3}[name], f'{how}: {name} gives its copy\'s feature count, its filter applied: {collection.get("table:row_count")}')
            made = collection['assets']['data']
            lineage = made.get('processing:lineage', '')
            check('QUAC plugin for QGIS' in made.get('processing:software', {}) and 'GDAL' in made['processing:software'] and (name != 'Roads' or ('filtered by `"keep" = 1`' in lineage and '`owner`' not in lineage)), f'{how}: {name}\'s data says how it was copied: {made.get("processing:software")}, {lineage}')
            assets = [collection['assets']['data'], *(asset for key, asset in collection['assets'].items() if key not in ('data',) and 'data' in asset.get('roles', []))]
            files = [publish / posixpath.normpath(posixpath.join(posixpath.dirname(document_path), unquote(asset['href']))) for asset in assets]
            check([file_.suffix[1:] for file_ in files] == extensions, f'{how}: {name} is copied as {extensions}, the data first: {[file_.name for file_ in files]}')
            for asset, file_ in zip(assets, files):
                check(file_.is_file() and file_.parent == (publish / document_path).parent and asset['file:size'] == file_.stat().st_size and asset['file:checksum'] == '1220' + hashlib.sha256(file_.read_bytes()).hexdigest(), f'{how}: {file_.name} is in the folder of {name}\'s Collection, with its size and checksum')
                copied = QgsVectorLayer(str(file_), 'copy', 'ogr')
                names = [field_.name() for field_ in copied.fields()]
                check(copied.isValid() and copied.crs().authid() == 'EPSG:4326', f'{how}: {file_.name} opens, in WGS84')
                if file_.suffix in ('.gpkg', '.fgb'):
                    dataset = ogr.Open(str(file_))
                    inner = dataset.GetLayer(0).GetName()
                    check(inner == copy_layer_name(copied_layer.id()), f'{how}: {file_.name} names its layer by the layer id: {inner}')
                if name == 'Roads':
                    check(copied.featureCount() == 1 and 'owner' not in names and 'name' in names, f'{how}: {file_.name} holds the filtered road, without the excluded field: {names}, {copied.featureCount()}')
                    if file_.suffix == '.parquet':
                        check_geoparquet(file_)
            table = collection['assets'].get('csv', {})
            table_file = publish / posixpath.normpath(posixpath.join(posixpath.dirname(document_path), unquote(table.get('href', 'missing'))))
            check(table.get('roles') == ['table'] and table.get('type') == 'text/csv' and table_file.is_file() and table['file:checksum'] == '1220' + hashlib.sha256(table_file.read_bytes()).hexdigest(), f'{how}: {name} has a CSV copy, a table asset with its checksum')
            lines = table_file.read_bytes().strip().split(b'\n')
            header = lines[0]
            columns = b',X_WGS84,Y_WGS84' if name == 'Benches' else b',X,Y'
            check(header.startswith(b'\xef\xbb\xbfid,name') and header.endswith(columns), f'{how}: the CSV starts with a byte order mark and ends with the coordinate columns: {header!r}')
            check(lines[1].endswith(b',115.85,-31.95'), f'{how}: the coordinate columns hold the point in WGS84: {lines[1]!r}')
            if name == 'Benches':
                check([line.split(b',')[0] for line in lines[1:]] == [b'1', b'2', b'3'], f'{how}: the CSV keeps the layer\'s order: {lines[1:]}')
            if name == 'Roads':
                check(b'owner' not in header and len(table_file.read_bytes().strip().split(b'\n')) == 2, f'{how}: the CSV holds the filtered road, without the excluded field')
                check('owner' not in [column['name'] for column in collection.get('table:columns', [])], f'{how}: the catalogue leaves the excluded field out')
            if 'pmtiles' in writable:
                check_pmtiles(how, name, collection, document_path, publish)
            check_thumbnail(how, name, collection, document_path, publish)
            check_style_file(how, name, collection, document_path, publish)
        document_path, collection = next((path, document) for path, document in documents.items() if document.get('title') == 'Elevation')
        check_thumbnail(how, 'Elevation', collection, document_path, publish)
        check_style_file(how, 'Elevation', collection, document_path, publish)
        data = collection['assets']['data']
        file_ = publish / posixpath.normpath(posixpath.join(posixpath.dirname(document_path), unquote(data['href'])))
        check(collection['quac:editable'] is False and 'pmtiles' not in collection['assets'] and 'table:row_count' not in collection, f'{how}: Elevation is read-only, with no PMTiles copy and no feature count')
        check(file_.name == f'{elevation.id()}.tif' and data['type'] == 'image/tiff; application=geotiff; profile=cloud-optimized', f'{how}: Elevation is copied as a COG: {file_.name}, {data["type"]}')
        check(file_.is_file() and file_.parent == (publish / document_path).parent and data['file:size'] == file_.stat().st_size and data['file:checksum'] == '1220' + hashlib.sha256(file_.read_bytes()).hexdigest(), f'{how}: {file_.name} is in the folder of Elevation\'s Collection, with its size and checksum')
        check_cog(how, file_)

    if os.environ.get('QUAC_EXPECT_GEOPARQUET'):
        check('geoparquet' in writable, f'this QGIS writes GeoParquet: {list(writable)}')
    iface.bar.messages.clear()
    write_now.trigger()
    waited = time.monotonic()
    while plugin._task is not None and time.monotonic() - waited < 120:
        QgsApplication.processEvents()
        time.sleep(0.05)
    print('      message:', iface.bar.messages[-1][1] if iface.bar.messages else None)
    check(plugin._task is None, 'the export task finishes')
    check_copies('from the menu')
    expected = 'Exported the STAC catalogue Roads.stac/catalog.json. Copied the data of 3 layers.'
    if 'geoparquet' not in writable:
        expected += " The vector layers were copied as FlatGeobuf, because this version of QGIS can't write GeoParquet."
    check(bool(iface.bar.messages) and iface.bar.messages[-1][1] == expected, f'the message bar says what was exported: {expected}')
    check_unchanged(home, processing, publish, roads_file)
    page = iface.factories[0].createWidget(None)
    check(page.status.isVisibleTo(page) and 'Exports when you ask.' in page.status.text() and 'Last changed today at ' in page.status.text(), f'the page says it exports when asked, and when the export last changed files: {page.status.text()}')
    check(not page.link_settings.isVisibleTo(page) and page.export_settings.isVisibleTo(page), "while exporting, the page shows the export's settings and hides linking's")
    page.close()

    for file_ in export_copies(publish / 'Roads.stac'):
        file_.unlink()
    # The algorithm's run writes PMTiles with GDAL, as where tippecanoe is not installed.
    import quac.copy_data
    with_tippecanoe = quac.copy_data.tippecanoe
    print('      tippecanoe:', with_tippecanoe())
    quac.copy_data.tippecanoe = lambda: None
    result = processing.run('quac:writequaccatalogue', {'PROJECT': str(home / 'Roads.qgz')}, feedback=Feedback())
    print('      result:', result)
    check(result['LAYERS_COPIED'] == 3 and result['LAYERS_LEFT_OUT'] == 0, 'the algorithm exports, as the project is set to')
    check_copies('from the algorithm' + (' (GDAL)' if with_tippecanoe() else ''))
    quac.copy_data.tippecanoe = with_tippecanoe

    exported = publish / 'Roads.stac'
    kept = sorted(path.parent.name for path in exported.glob('*/thumbnail.png') if not path.parent.name.startswith(benches.id()))
    project.removeMapLayer(benches.id())
    check(save(project), 'the project saves with Benches removed')
    processing.run('quac:writequaccatalogue', {'PROJECT': str(home / 'Roads.qgz')}, feedback=Feedback())
    left = sorted(path.parent.name for path in exported.glob('*/thumbnail.png'))
    folders = sorted(path.name for path in exported.iterdir() if path.is_dir())
    check(left == kept and len(kept) == 2 and folders == kept, f"with Benches removed, its folder is removed with its thumbnail, and the others' are kept: {folders}, thumbnails in {left}")

    before = files_under(publish)
    check(save(project), 'the project saves')
    check(files_under(publish) == before, 'a save of a project set to export changes nothing')

    project.writeEntry('quac', 'catalogue/formats', [])
    check(save(project), 'the project saves with no format ticked')
    refused = ''
    try:
        processing.run('quac:writequaccatalogue', {'PROJECT': str(home / 'Roads.qgz')}, feedback=Feedback())
    except QgsProcessingException as error:
        refused = str(error)
    check('no format is ticked' in refused and files_under(publish) == before, f'with no format ticked, the export is refused and nothing changes: {refused}')
    project.writeEntry('quac', 'catalogue/formats', EVERY_FORMAT)

    exported = sorted(name for name in files_under(publish) if name.startswith('Roads.stac/'))
    layer_folders = sorted(path.name for path in (publish / 'Roads.stac').iterdir() if path.is_dir())
    project.writeEntry('quac', 'catalogue/mode', 'link')
    layer(project, benches_file, 'Benches', project.layerTreeRoot())
    check(save(project), 'the project saves, set to link its data, with Benches in the folder again')
    left = [name for name in exported if (publish / name).exists()] + [name for name in layer_folders if (publish / 'Roads.stac' / name).exists()]
    check(not left, f'the export and its layers\' folders are removed once the project links its data: {left}')
    linked = sorted(name for name in files_under(publish) if name == 'Roads.stac.json' or name.startswith('Roads.stac/'))
    check('Roads.stac.json' in linked and any(name.startswith('Roads.stac/collections/') for name in linked) and any(name.startswith('Roads.stac/styles/') for name in linked), f'and the linked catalogue is written in its place: {linked}')
    children = [link['title'] for link in json.loads((publish / 'Roads.stac.json').read_text(encoding='utf-8'))['links'] if link['rel'] == 'child']
    check(children == ['Benches'], f'the save writes the catalogue of the .qgz as just saved, with Benches, which the save before it did not hold: {children}')
    check((publish / 'benches.geojson').is_file(), 'the data in the folder is untouched')
    project.writeEntry('quac', 'catalogue/mode', 'export')
    check(save(project), 'the project saves, set to export again')
    processing.run('quac:writequaccatalogue', {'PROJECT': str(home / 'Roads.qgz')}, feedback=Feedback())
    left = [name for name in linked if (publish / name).exists()]
    check(not left and (publish / 'Roads.stac' / 'catalog.json').is_file() and not (publish / 'Roads.stac' / 'collections').exists(), f'exported again, the linked catalogue is removed and the export written: {left}')
    check((publish / 'benches.geojson').is_file(), 'and the data in the folder is untouched')
    project.clear()


# A made-up name for the project's author.
AUTHOR = 'Alex Example'


def check_publish_author(home: Path, processing: Any, iface: Any, screenshot: Any) -> None:
    """
    The project's author, which QGIS holds, is named in an export only where
    the QUAC page's tickbox asks: off by default, the export names it nowhere,
    in its catalogue, its README.md files or its AGENTS.md files, and the
    page's suggestions say no contact names who made the data, with both ways
    to give one. The tickbox names the author, saves its setting in the
    project, and ticked, the export names the author as the producer, on the
    top-level Catalog, on the layer's Collection and in the README. Where the
    author is blank, the page says so, read again as it is shown, and the
    tickbox is off and cannot be ticked.
    """
    import zipfile
    from html import unescape

    from quac_server import parse_qgs_xml

    publish = home / 'publish'
    trees_file = write(publish / 'trees.geojson', points([{'id': 1, 'name': 'Oak'}]))
    project = QgsProject.instance()
    project.clear()
    layer(project, trees_file, 'Trees', project.layerTreeRoot())
    metadata = QgsProjectMetadata(project.metadata())
    metadata.setAuthor(AUTHOR)
    metadata.setContacts([contact('Open data', 'Example Hosting', 'opendata@example.test', 'distributor')])
    project.setMetadata(metadata)
    project.writeEntry('quac', 'catalogue/folder', 'publish')
    project.writeEntry('quac', 'catalogue/mode', 'export')
    project.writeEntry('quac', 'catalogue/formats', ['geojson'])
    project_file = home / 'Trees.qgz'
    check(save(project, str(project_file)), 'the author project saves, with an author and a distributor, and no setting to name the author')

    def exported_text() -> dict[str, str]:
        processing.run('quac:writequaccatalogue', {'PROJECT': str(project_file)}, feedback=Feedback())
        return {path.relative_to(publish).as_posix(): path.read_text(encoding='utf-8') for path in sorted((publish / 'Trees.stac').rglob('*')) if path.suffix in ('.json', '.md')}

    texts = exported_text()
    named = sorted(name for name, text in texts.items() if AUTHOR in text)
    documents = sorted(name for name in texts if name.endswith(('README.md', 'AGENTS.md', 'catalog.json', 'collection.json')))
    check(len(documents) == 6 and not named, f'by default, the export names the author nowhere, in {documents}: {named}')
    check(any('Example Hosting' in text for name, text in texts.items() if name.endswith('README.md')), 'and its README still names the distributor, a contact on the Metadata tab')

    page = iface.factories[0].createWidget(None)
    page.show()
    QgsApplication.processEvents()
    label = page.publish_author.text()
    print('      tickbox:', label, '|', page.author_note.text())
    check(page.publish_author.parent() is page.author_row and page.author_row.parent() is not page.upload and not isinstance(page.author_row, QGroupBox), 'the tickbox is in a row of its own, in no box')
    check(not page.publish_author.isChecked() and page.publish_author.isEnabled() and label == f"Name the project's author, {AUTHOR}, as the producer of its layers", f'the tickbox is off by default and names the author: {label}')
    note = unescape(page.author_note.text())
    check("QGIS fills this in from your computer's account name." in note and 'Change it under Project Properties ▸ Metadata ▸ Author.' in note, f'the note says QGIS fills in the author from the account name, and where to change it: {note}')
    gaps = page.suggestions.text()
    print('      suggestions:', page.suggestions_box.title(), gaps)
    check("No contact names who made the data, so people using it can't tell where it comes from." in gaps and 'with a role other than distributor' in gaps and 'tick the box on this page that names the author as the producer' in gaps, 'the suggestions say no contact names who made the data, and both ways to name one')
    check(not page.portolan_mark.isVisibleTo(page), 'with no producer, the export is not marked a Portolan catalogue')
    if screenshot:
        show_whole(page)
        check(page.grab().save(str(Path(screenshot).with_name(f'{Path(screenshot).stem}-author.png'))), 'the page with the tickbox is saved as -author.png')
    page.publish_author.setChecked(True)
    check('No contact names who made the data' not in page.suggestions.text(), 'ticked, the page no longer says no contact names who made the data')
    page.apply()
    check(project.readBoolEntry('quac', 'catalogue/publish_author', False)[0] is True, 'the tickbox is saved in the project')
    check(save(project), 'the author project saves, set to name the author')
    with zipfile.ZipFile(project_file) as archive:
        saved = archive.read(next(name for name in archive.namelist() if name.endswith('.qgs'))).decode('utf-8')
    at = saved.find('publish_author')
    setting = saved[max(at - 160, 0):at + 80] if at >= 0 else ''
    print('      saved as:', ' '.join(setting.split()))
    # QGIS 3 writes the entry as <quac><catalogue><publish_author type="int">1, and QGIS 4 as nested <properties name="..."> elements.
    check(parse_qgs_xml(saved).metadata.publish_author is True, f'the setting QGIS saves reads back as ticked: {" ".join(setting.split())}')

    texts = exported_text()
    catalog = json.loads(texts['Trees.stac/catalog.json'])
    collections = [json.loads(text) for name, text in texts.items() if name.endswith('collection.json')]
    producer = {'name': AUTHOR, 'roles': ['producer']}
    check(catalog.get('providers') == [producer], f'ticked, the top-level Catalog names the author as its producer: {catalog.get("providers")}')
    check(len(collections) == 1 and collections[0]['providers'][0] == producer, f"and the layer's Collection lists the author first among its providers: {[collection.get('providers') for collection in collections]}")
    check(f'The project names {AUTHOR} as the producer of its layers.' in texts['Trees.stac/README.md'], 'and the README names the author as the producer of its layers')

    metadata.setAuthor('')
    project.setMetadata(metadata)
    page.hide()
    page.show()
    QgsApplication.processEvents()
    print('      tickbox:', page.publish_author.text(), '|', page.author_note.text())
    check(not page.publish_author.isChecked() and not page.publish_author.isEnabled() and page.publish_author.text() == "Name the project's author as the producer of its layers", 'shown again with the author blank, the tickbox is off, cannot be ticked, and names no one')
    check(page.author_note.text().startswith('The project has no author.'), f'and the page says the project has no author: {page.author_note.text()}')
    if screenshot:
        show_whole(page)
        check(page.grab().save(str(Path(screenshot).with_name(f'{Path(screenshot).stem}-author-blank.png'))), 'the page with no author is saved as -author-blank.png')
    page.close()
    project.clear()


# A made-up default and constraint that read the Pits layer by a key, as the field reference's examples do.
KEY_DEFAULT = "attribute(get_feature('Pits', 'pit_no', \"up_pit_no\"), 'floor_level')"
KEY_CONSTRAINT = '"us_level" >= ' + KEY_DEFAULT


def check_style_images(home: Path, processing: Any) -> None:
    """
    The image files a layer's style names in the project's folder, an SVG
    marker's and a raster image marker's picture, each chosen by its full
    path, are copied beside the style file, in a linked catalogue and in an
    export, and the style names each copy as `./<file name>` and no path of
    this computer. Once the project exports, the linked catalogue's copies are
    removed with its styles.
    """
    import base64

    from qgis.core import QgsMarkerSymbol, QgsRasterMarkerSymbolLayer, QgsSingleSymbolRenderer, QgsSvgMarkerSymbolLayer

    publish = home / 'publish'
    trees_file = write(publish / 'trees.geojson', points([{'id': 1, 'name': 'Oak'}]))
    svg = write(home / 'symbols' / 'tree.svg', '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10"><circle cx="5" cy="5" r="4"/></svg>')
    png = home / 'symbols' / 'tree.png'
    png.write_bytes(base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAIAAAACCAYAAABytg0kAAAAEUlEQVR4nGP4z8DwH4QZYAwAR8oH+WdZbrcAAAAASUVORK5CYII='))
    project = QgsProject.instance()
    project.clear()
    trees = layer(project, trees_file, 'Trees', project.layerTreeRoot())
    symbol = QgsMarkerSymbol()
    symbol.changeSymbolLayer(0, QgsSvgMarkerSymbolLayer(str(svg)))
    symbol.appendSymbolLayer(QgsRasterMarkerSymbolLayer(str(png)))
    trees.setRenderer(QgsSingleSymbolRenderer(symbol))
    project.writeEntry('quac', 'catalogue/folder', 'publish')
    project.writeEntry('quac', 'catalogue/write_on_save', True)
    project_file = home / 'Trees.qgz'
    check(save(project, str(project_file)), 'the style images project saves, linking its data')

    def copies_beside(how: str, qml_file: Path) -> None:
        qml = qml_file.read_text(encoding='utf-8')
        names = sorted(path.name for path in qml_file.parent.iterdir())
        check((qml_file.parent / 'tree.svg').read_bytes() == svg.read_bytes() and (qml_file.parent / 'tree.png').read_bytes() == png.read_bytes(), f'{how}: the SVG and the picture are copied beside the style: {names}')
        check('"./tree.svg"' in qml and '"./tree.png"' in qml and str(home) not in qml and str(home).replace(os.sep, '/') not in qml, f'{how}: the style names each copy beside it, and no path of this computer')

    linked = sorted((publish / 'Trees.stac' / 'styles').glob('*.qml'))
    check(len(linked) == 1, f'linked: the style is written: {linked}')
    if linked:
        copies_beside('linked', linked[0])

    project.writeEntry('quac', 'catalogue/mode', 'export')
    project.writeEntry('quac', 'catalogue/formats', ['geojson'])
    check(save(project), 'the style images project saves, set to export')
    processing.run('quac:writequaccatalogue', {'PROJECT': str(project_file)}, feedback=Feedback())
    exported = sorted((publish / 'Trees.stac').glob('*/styles/*.qml'))
    check(len(exported) == 1, f'exported: the style is written in the layer\'s folder: {exported}')
    if exported:
        copies_beside('exported', exported[0])
    check(not (publish / 'Trees.stac' / 'styles').exists(), 'the linked catalogue\'s styles and their copies are removed once the project exports')


def made_up_raster(path: Path, data_type: int, bands: list[list[float]], no_data: Optional[float] = None, size: int = 1024) -> Path:
    """A made-up raster of `size` by `size` cells in EPSG:28355, each band's cells given row by row, with `no_data` as every band's no-data value where given."""
    from array import array

    from osgeo import gdal, osr

    path.parent.mkdir(parents=True, exist_ok=True)
    dataset = gdal.GetDriverByName('GTiff').Create(str(path), size, size, len(bands), data_type, ['TILED=YES', 'COMPRESS=DEFLATE'])
    dataset.SetGeoTransform((390000, 5, 0, 6460000, 0, -5))
    system = osr.SpatialReference()
    system.ImportFromEPSG(28355)
    dataset.SetProjection(system.ExportToWkt())
    code = {gdal.GDT_Byte: 'B', gdal.GDT_Float32: 'f'}[data_type]
    for index, cells in enumerate(bands, 1):
        band = dataset.GetRasterBand(index)
        if no_data is not None:
            band.SetNoDataValue(no_data)
        band.WriteRaster(0, 0, size, size, array(code, cells).tobytes())
    dataset = None
    return path


def read_cells(path: Path, band_index: int = 1) -> list[float]:
    """A raster band's cells, row by row, as numbers."""
    from array import array

    from osgeo import gdal

    dataset = gdal.Open(str(path))
    band = dataset.GetRasterBand(band_index)
    floating = band.DataType in (gdal.GDT_Float32, gdal.GDT_Float64)
    cells = array('f' if floating else 'B')
    cells.frombytes(band.ReadRaster(buf_type=gdal.GDT_Float32 if floating else gdal.GDT_Byte))
    return cells.tolist()


def check_raster_compression(home: Path, processing: Any, iface: Any, screenshot: Any) -> None:
    """
    A raster layer's copy keeps every cell value by default, and keeps less
    only where the QUAC page asks: the project's imagery quality, which writes
    imagery as WebP, and a floating-point raster's own error limit, which
    writes it with LERC (`quac/raster_copies.py`). The page lists Elevation,
    a made-up floating-point raster, beside its range of values, and not
    Aerial, made-up imagery, or Zones, a raster of classes; it warns of a
    limit that is not a number above 0 and of one wider than 1% of the range,
    and saves the imagery quality in the project and the limit as Elevation's
    custom property. Exported, Elevation is within its limit of its source,
    its no-data cells kept; Aerial is WebP, the cells its no-data value left
    out an alpha band, no cell changing sides; and Zones keeps every value,
    each copy's lineage saying how. Exported again, nothing changes; with a
    new limit, Elevation alone is copied again; with none, it keeps every
    value; and with imagery as lossless WebP, Aerial alone is copied again,
    as WebP with every cell and its no-data value kept. Where this QGIS writes no WebP or no LERC, the page says so and the
    copies keep every value.
    """
    import math

    from osgeo import gdal

    import quac.copy_data
    from quac.raster_copies import MAX_Z_ERROR_PROPERTY

    webp, lerc = quac.copy_data.lossy_codecs()
    print('      WebP, LERC:', webp, lerc)
    size = 1024
    inside = [(row - 512) ** 2 + (column - 512) ** 2 < 400 ** 2 for row in range(size) for column in range(size)]
    elevation_cells = [-9999.0] * size + [row * 0.37 + column * 0.11 + ((row * 7919 + column * 104729) % 1000) * 0.000003 for row in range(1, size) for column in range(size)]
    elevation_file = made_up_raster(home / 'data' / 'elevation.tif', gdal.GDT_Float32, [elevation_cells], no_data=-9999)
    # The cells as the file holds them, in single precision.
    elevation_cells = read_cells(elevation_file)
    colours = [
        [max((column // 4) % 256, 1) if inside[row * size + column] else 0 for row in range(size) for column in range(size)],
        [max((row // 4) % 256, 1) if inside[row * size + column] else 0 for row in range(size) for column in range(size)],
        [max(((row + column) // 8) % 256, 1) if inside[row * size + column] else 0 for row in range(size) for column in range(size)],
    ]
    aerial_file = made_up_raster(home / 'data' / 'aerial.tif', gdal.GDT_Byte, colours, no_data=0)
    zones_file = made_up_raster(home / 'data' / 'zones.tif', gdal.GDT_Byte, [[row // 128 + 1 for row in range(size) for _column in range(size)]])
    project = QgsProject.instance()
    project.clear()
    layers = {}
    for name, path in (('Elevation', elevation_file), ('Aerial', aerial_file), ('Zones', zones_file)):
        layers[name] = QgsRasterLayer(str(path), name, 'gdal')
        check(layers[name].isValid(), f'the made-up raster {name} opens')
        project.addMapLayer(layers[name])
    (home / 'publish').mkdir(parents=True, exist_ok=True)
    project.writeEntry('quac', 'catalogue/folder', 'publish')
    project.writeEntry('quac', 'catalogue/mode', 'export')
    project.writeEntry('quac', 'catalogue/formats', ['geojson'])
    project_file = home / 'Rasters.qgz'
    check(save(project, str(project_file)), 'the rasters project saves, set to export, with no raster choice made')

    page = iface.factories[0].createWidget(None)
    page.show()
    QgsApplication.processEvents()
    choices = [page.imagery_quality.itemText(index) for index in range(page.imagery_quality.count())]
    ranges = {layer_id: label.text() for layer_id, label in page._ranges.items()}
    print('      imagery:', choices, '| ranges:', ranges)
    check(page.raster_settings.isVisibleTo(page) and page.imagery_quality.isVisibleTo(page) and page.imagery_quality.currentText() == 'Keep every cell value', 'the page shows the raster choices, imagery keeping every cell value by default')
    check(choices == ['Keep every cell value', 'Smaller, keeping every value: lossless WebP', 'Smaller, with some loss: WebP at quality 90', 'Smaller, with some loss: WebP at quality 75'], f'the page offers lossless WebP and WebP at quality 90 and 75, from the largest copy to the smallest: {choices}')
    check(page.imagery_quality.isEnabled() == webp, 'the imagery choice is on where this QGIS writes WebP')
    check(list(page.error_limits) == [layers['Elevation'].id()], f'the page lists Elevation alone for an error limit, not Aerial or Zones: {list(page.error_limits)}')
    elevation_limit = page.error_limits[layers['Elevation'].id()]
    warning = page._limit_warnings[layers['Elevation'].id()]
    check(elevation_limit.text() == '' and elevation_limit.placeholderText() == 'Keep every cell value', "Elevation's limit is blank by default, which keeps every value")
    elevation_range = ranges.get(layers['Elevation'].id(), '')
    check(elevation_range.startswith('0.') and ' to 4' in elevation_range, f"Elevation's range of values is shown beside its limit, its no-data cells left out: {ranges}")
    elevation_limit.setText('abc')
    check(warning.isVisibleTo(page) and warning.text() == 'Not a number above 0, so every value is kept.', f'the page says a limit that is not a number keeps every value: {warning.text()}')
    elevation_limit.setText('10')
    check(warning.isVisibleTo(page) and warning.text() == "More than 1% of the layer's range of values.", f'the page warns of a limit wider than 1% of the range: {warning.text()}')
    elevation_limit.setText('0.01')
    check(not warning.isVisibleTo(page), 'and says nothing of a limit of 0.01')
    page.imagery_quality.setCurrentIndex(page.imagery_quality.findData(75))
    if screenshot:
        show_whole(page)
        check(page.grab().save(str(Path(screenshot).with_name(f'{Path(screenshot).stem}-rasters.png'))), 'the page with the raster choices is saved as -rasters.png')
    page.apply()
    page.close()
    check(project.readEntry('quac', 'catalogue/imagery_quality', '')[0] == ('75' if webp else '0'), f"the imagery quality is saved in the project: {project.readEntry('quac', 'catalogue/imagery_quality', '')[0]}")
    check(layers['Elevation'].customProperty(MAX_Z_ERROR_PROPERTY) == ('0.01' if lerc else None), f"Elevation's limit is saved as its custom property: {layers['Elevation'].customProperty(MAX_Z_ERROR_PROPERTY)}")
    check(save(project), 'the rasters project saves, with the raster choices made')

    publish = home / 'publish'

    def export() -> dict[str, tuple[Path, dict[str, Any]]]:
        """Exports the project, and gives each layer's copy and its data asset, by the layer's name."""
        processing.run('quac:writequaccatalogue', {'PROJECT': str(project_file)}, feedback=Feedback())
        copies = {}
        for path in sorted((publish / 'Rasters.stac').glob('*/collection.json')):
            collection = json.loads(path.read_text(encoding='utf-8'))
            data = collection['assets']['data']
            copies[collection['title']] = (path.parent / unquote(data['href']), data)
        return copies

    def compression_of(path: Path) -> str:
        return gdal.Open(str(path)).GetMetadata('IMAGE_STRUCTURE').get('COMPRESSION', '')

    copies = export()
    check(sorted(copies) == ['Aerial', 'Elevation', 'Zones'], f'each raster is copied: {sorted(copies)}')
    elevation_copy, elevation_data = copies['Elevation']
    lineage = elevation_data.get('processing:lineage', '')
    print('      Elevation:', compression_of(elevation_copy), '|', lineage)
    if lerc:
        check(compression_of(elevation_copy) == 'LERC_DEFLATE' and lineage.endswith('compressed with some loss, by LERC: each cell is within 0.01 of its value in the layer, and no-data cells are kept.'), f"Elevation is written with LERC, and its lineage says within what: {lineage}")
        copied = read_cells(elevation_copy)
        worst = max(abs(a - b) for a, b in zip(copied, elevation_cells) if b != -9999)
        # Single precision holds a value near 500 to about 0.00003, so a cell can be that much further off.
        check(0 < worst <= 0.01 + 0.0001, f'each cell of Elevation is within 0.01 of its source, give or take single precision: at worst {worst}')
        copied_dataset = gdal.Open(str(elevation_copy))
        check(all((a == -9999) == (b == -9999) for a, b in zip(copied, elevation_cells)) and copied_dataset.GetRasterBand(1).GetNoDataValue() == -9999, 'and its no-data cells are kept, with its no-data value')
        copied_dataset = None
    else:
        check(compression_of(elevation_copy) == 'DEFLATE', 'where this QGIS writes no LERC, Elevation keeps every value')
    aerial_copy, aerial_data = copies['Aerial']
    lineage = aerial_data.get('processing:lineage', '')
    aerial = gdal.Open(str(aerial_copy))
    print('      Aerial:', compression_of(aerial_copy), aerial.RasterCount, '|', lineage)
    if webp:
        check(compression_of(aerial_copy) == 'WEBP' and lineage.endswith('compressed with some loss, as WebP at quality 75, its no-data cells left out by an alpha band.'), f'Aerial is written as WebP, and its lineage says at what quality: {lineage}')
        alpha = read_cells(aerial_copy, 4)
        check(aerial.RasterCount == 4 and aerial.GetRasterBand(4).GetColorInterpretation() == gdal.GCI_AlphaBand and aerial.GetRasterBand(1).GetNoDataValue() is None, 'its no-data cells are an alpha band, and it keeps no no-data value')
        changed = sum(1 for shown, kept in zip(alpha, inside) if (shown > 0) != kept)
        check(changed == 0, f'no cell of Aerial changes sides: {changed} do')
        red = read_cells(aerial_copy, 1)
        error = math.sqrt(sum((a - b) ** 2 for a, b, kept in zip(red, colours[0], inside) if kept) / sum(inside))
        check(error < 8, f"Aerial's red band is near its source: {error:.2f} apart on average")
    else:
        check(compression_of(aerial_copy) == 'DEFLATE', 'where this QGIS writes no WebP, Aerial keeps every value')
    zones_copy, zones_data = copies['Zones']
    check(compression_of(zones_copy) == 'DEFLATE' and read_cells(zones_copy) == read_cells(zones_file), 'Zones, a raster of classes, keeps every value')
    check(zones_data.get('processing:lineage') == "Copied from the layer's data by the QUAC plugin for QGIS, as a cloud-optimised GeoTIFF.", f"and its lineage is as before these choices: {zones_data.get('processing:lineage')}")
    for name, (path, _data) in copies.items():
        check(gdal.Open(str(path)).GetMetadata('IMAGE_STRUCTURE').get('LAYOUT') == 'COG', f'{name} is a COG')

    def made() -> dict[str, tuple[int, str]]:
        return {name: (path.stat().st_mtime_ns, data['file:checksum']) for name, (path, data) in export().items()}

    before = {name: (path.stat().st_mtime_ns, data['file:checksum']) for name, (path, data) in copies.items()}
    check(made() == before, 'exported again with nothing changed, every copy is kept as it is')
    if lerc:
        layers['Elevation'].setCustomProperty(MAX_Z_ERROR_PROPERTY, '0.05')
        check(save(project), 'the rasters project saves, with a new limit for Elevation')
        after = made()
        check(after['Elevation'] != before['Elevation'] and after['Aerial'] == before['Aerial'] and after['Zones'] == before['Zones'], f'with a new limit, Elevation alone is copied again: {before} {after}')
        check('within 0.05 of its value' in export()['Elevation'][1].get('processing:lineage', ''), 'and its lineage gives the new limit')
        layers['Elevation'].removeCustomProperty(MAX_Z_ERROR_PROPERTY)
        check(save(project), 'the rasters project saves, with no limit for Elevation')
        elevation_copy, elevation_data = export()['Elevation']
        check(compression_of(elevation_copy) == 'DEFLATE' and read_cells(elevation_copy) == elevation_cells and elevation_data.get('processing:lineage') == "Copied from the layer's data by the QUAC plugin for QGIS, as a cloud-optimised GeoTIFF.", 'with no limit, Elevation keeps every value again')
    if webp:
        before = made()
        project.writeEntry('quac', 'catalogue/imagery_quality', 100)
        check(save(project), 'the rasters project saves, with imagery as lossless WebP')
        page = iface.factories[0].createWidget(None)
        check(page.imagery_quality.currentData() == 100 and page.imagery_quality.currentText() == 'Smaller, keeping every value: lossless WebP', f'the page shows lossless WebP chosen: {page.imagery_quality.currentText()}')
        page.close()
        copies = export()
        aerial_copy, aerial_data = copies['Aerial']
        after = {name: (path.stat().st_mtime_ns, data['file:checksum']) for name, (path, data) in copies.items()}
        lineage = aerial_data.get('processing:lineage', '')
        aerial = gdal.Open(str(aerial_copy))
        print('      Aerial, lossless:', compression_of(aerial_copy), aerial.RasterCount, aerial.GetMetadata('IMAGE_STRUCTURE').get('COMPRESSION_REVERSIBILITY'), '|', lineage)
        check(compression_of(aerial_copy) == 'WEBP' and aerial.GetMetadata('IMAGE_STRUCTURE').get('COMPRESSION_REVERSIBILITY') == 'LOSSLESS' and lineage.endswith('compressed without loss as WebP.'), f'Aerial is written as lossless WebP, and its lineage says so: {lineage}')
        check(aerial.RasterCount == 3 and aerial.GetRasterBand(1).GetNoDataValue() == 0, 'it keeps its three bands and its no-data value')
        aerial = None
        check(all(read_cells(aerial_copy, band) == colours[band - 1] for band in (1, 2, 3)), 'and every cell of Aerial is as in its source')
        check(after['Aerial'] != before['Aerial'] and after['Elevation'] == before['Elevation'] and after['Zones'] == before['Zones'], f'Aerial alone is copied again: {before} {after}')
    project.clear()


def check_key_lookups(home: Path, processing: Any, iface: Any, screenshot: Any) -> None:
    """
    A field's default and constraint that read another layer by a key are kept
    in an export only where the QUAC page's tick box asks: off by default, the
    Collection lists each in `quac:rules_left_out`; ticked, it writes them as
    QGIS holds them. The tick box carries its label alone, with a tooltip, and
    saves its setting in the project, read back from the file QGIS saves.
    """
    import zipfile

    from qgis.core import QgsDefaultValue, QgsFieldConstraints

    from qgis.PyQt.QtCore import QObject, Qt, QUrl, pyqtSlot
    from qgis.PyQt.QtGui import QDesktopServices
    from qgis.PyQt.QtTest import QTest

    from quac.publish import keeps_key_lookups

    publish = home / 'publish'
    pits_file = write(publish / 'pits.geojson', points([{'pit_no': 'P1', 'floor_level': 10.5}]))
    pipes_file = write(publish / 'pipes.geojson', points([{'id': 1, 'up_pit_no': 'P1', 'us_level': 11.0, 'ds_level': 10.0}]))
    project = QgsProject.instance()
    project.clear()
    root = project.layerTreeRoot()
    pipes = layer(project, pipes_file, 'Pipes', root)
    layer(project, pits_file, 'Pits', root)
    pipes.setDefaultValueDefinition(pipes.fields().indexOf('ds_level'), QgsDefaultValue(KEY_DEFAULT))
    pipes.setConstraintExpression(pipes.fields().indexOf('us_level'), KEY_CONSTRAINT, 'Above the pit floor')
    pipes.setFieldConstraint(pipes.fields().indexOf('us_level'), QgsFieldConstraints.ConstraintExpression, QgsFieldConstraints.ConstraintStrengthHard)
    project.writeEntry('quac', 'catalogue/folder', 'publish')
    project.writeEntry('quac', 'catalogue/mode', 'export')
    project.writeEntry('quac', 'catalogue/formats', ['geojson'])
    project_file = home / 'Pipes.qgz'
    check(save(project, str(project_file)), 'the Pipes project saves, with a default and a constraint reading Pits by a key')

    def pipe_columns() -> dict[str, Any]:
        processing.run('quac:writequaccatalogue', {'PROJECT': str(project_file)}, feedback=Feedback())
        found = [json.loads(path.read_text(encoding='utf-8')) for path in (publish / 'Pipes.stac').rglob('collection.json')]
        pipes_collection = next(document for document in found if document.get('title') == 'Pipes')
        return {column['name']: column for column in pipes_collection['table:columns']}

    columns = pipe_columns()
    left_out = [rule.get('text') for name in ('us_level', 'ds_level') for rule in columns[name].get('quac:rules_left_out', [])]
    check('quac:default' not in columns['ds_level'] and 'quac:constraints' not in columns['us_level'] and left_out == [KEY_CONSTRAINT, KEY_DEFAULT], f'by default, the export lists both rules as left out: {left_out}')

    page = iface.factories[0].createWidget(None)
    page.show()
    QgsApplication.processEvents()
    box = page.key_lookups
    print('      tick box:', box.text(), '|', box.toolTip())
    check(not box.isChecked() and box.isEnabled() and box.text() == 'Keep rules that read another layer by a key', f'the tick box is off by default and carries its label alone: {box.text()}')
    check(box.toolTip() == 'Tick this if your app can look up a feature of another layer. QUAC then keeps the default values and constraints that need it.', f'and its tooltip says what ticking it does: {box.toolTip()}')
    check(box.parent() is page.key_lookups_row and page.key_lookups_row.parent() is page.author_row.parent() and not isinstance(page.key_lookups_row, QGroupBox), 'the tick box is in a row of its own, in no box')
    link = page.key_lookups_link
    href = link.text().split('href="', 1)[-1].split('"', 1)[0] if link is not None else ''
    print('      link:', link.text() if link is not None else None)
    anchor = '#rules-that-read-another-layer'
    check(link is not None and link.parent() is page.key_lookups_row and '>About these rules</a>' in link.text() and href == read_metadata()['homepage'] + anchor, f"beside the tick box, About these rules opens the plugin page's section: {href}")
    site_page = (Path(__file__).resolve().parents[4] / 'site' / 'qgis' / 'index.html').read_text(encoding='utf-8')
    check(f'id="{anchor[1:]}"' in site_page, f'and site/qgis/index.html holds an element with the id {anchor[1:]}')
    caught: list[str] = []

    class Catcher(QObject):
        @pyqtSlot(QUrl)
        def catch(self, url: Any) -> None:
            caught.append(url.toString())

    catcher = Catcher()
    QDesktopServices.setUrlHandler('https', catcher, 'catch')
    try:
        QTest.mouseClick(link, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, link.rect().center())
        QgsApplication.processEvents()
    finally:
        QDesktopServices.unsetUrlHandler('https')
    check(caught == [href] and not box.isChecked(), f'a click on the link opens it in the browser and leaves the tick box as it is: {caught}')
    if screenshot:
        box.setChecked(True)
        show_whole(page)
        check(page.grab().save(str(Path(screenshot).with_name(f'{Path(screenshot).stem}-key-lookups.png'))), 'the page with the tick box ticked is saved as -key-lookups.png')
    box.setChecked(True)
    page.apply()
    check(project.readBoolEntry('quac', 'catalogue/key_lookups', False)[0] is True, 'the tick box is saved in the project')
    check(save(project), 'the Pipes project saves, set to keep the rules')
    with zipfile.ZipFile(project_file) as archive:
        saved = archive.read(next(name for name in archive.namelist() if name.endswith('.qgs'))).decode('utf-8')
    check(keeps_key_lookups(saved), 'the setting QGIS saves reads back as ticked')

    columns = pipe_columns()
    default = columns['ds_level'].get('quac:default', {})
    constraint = columns['us_level'].get('quac:constraints', {}).get('expression', {})
    check(default.get('expression') == KEY_DEFAULT and constraint.get('expression') == KEY_CONSTRAINT, f'ticked, the export keeps both rules: {default}, {constraint}')
    check('quac:rules_left_out' not in columns['ds_level'] and 'quac:rules_left_out' not in columns['us_level'], 'and lists neither as left out')
    page.close()
    project.clear()


def check_sorted_table(home: Path, processing: Any) -> None:
    """
    Exports a made-up project of 600 Sites, points whose ids do not follow
    their place, and Visits, a GeoPackage table with no geometry of 20,000
    records of them in a shuffled order, two of whose records have no site,
    in every format: every copy of Visits holds its 20,000 records and keeps
    its fields as they are, its FlatGeobuf copy among them, which GDAL
    refuses for a table with a spatial index. Where this QGIS writes
    GeoParquet, the GeoParquet copy of Visits holds its records sorted by
    their site's id, those of one site in the table's order and those with
    none last, in row groups of `TABLE_ROW_GROUP_SIZE` rows whose statistics
    place every site in one or two, and its lineage says so; its other copies
    keep the table's order, and the GeoParquet copy of Sites alone declares
    its geometry column, as `table:primary_geometry`, the one its `geo`
    metadata names. Exported again with nothing changed, both are kept as
    they are. Where it does not, FlatGeobuf is written in GeoParquet's place,
    in the table's order, and no asset declares a geometry column.
    """
    import random
    import subprocess

    from osgeo import ogr

    from quac.copy_data import TABLE_ROW_GROUP_SIZE, writable_formats

    publish = home / 'publish'
    publish.mkdir(parents=True)
    shuffle = random.Random(7)
    ids = shuffle.sample(range(1, 100_000), 600)
    sites_file = write(publish / 'sites.geojson', json.dumps({'type': 'FeatureCollection', 'features': [
        {'type': 'Feature', 'properties': {'id': site, 'name': f'Site {site}'}, 'geometry': {'type': 'Point', 'coordinates': [115.8 + shuffle.random() / 10, -32 + shuffle.random() / 10]}}
        for site in ids
    ]}))
    visits = [(ids[index % len(ids)], f'2025-{index % 12 + 1:02d}-01', f'Visit {index}') for index in range(20_000 - 2)] + [(None, '2025-01-01', 'No site'), (None, '2025-02-01', 'No site either')]
    shuffle.shuffle(visits)
    without_site = [note for site, _visited, note in visits if site is None]
    visits_file = publish / 'visits.gpkg'
    dataset = ogr.GetDriverByName('GPKG').CreateDataSource(str(visits_file))
    table = dataset.CreateLayer('visits', geom_type=ogr.wkbNone)
    for name, kind in (('site_id', ogr.OFTInteger), ('visited', ogr.OFTDate), ('note', ogr.OFTString)):
        table.CreateField(ogr.FieldDefn(name, kind))
    table.StartTransaction()
    for site, visited, note in visits:
        row = ogr.Feature(table.GetLayerDefn())
        if site is not None:
            row.SetField('site_id', site)
        row.SetField('visited', visited)
        row.SetField('note', note)
        table.CreateFeature(row)
    table.CommitTransaction()
    dataset = None

    project = QgsProject.instance()
    project.clear()
    sites = layer(project, sites_file, 'Sites', project.layerTreeRoot())
    visits_layer = layer(project, visits_file, 'Visits', project.layerTreeRoot())
    check(not visits_layer.isSpatial() and visits_layer.featureCount() == 20_000, 'Visits is a table of 20,000 records with no geometry')
    # Sites is shown only closer than 1:1,000, which hides it at its whole extent.
    sites.setScaleBasedVisibility(True)
    sites.setMinimumScale(1000)
    relation = QgsRelation()
    relation.setId('site_visits')
    relation.setName('Visits')
    relation.setReferencedLayer(sites.id())
    relation.setReferencingLayer(visits_layer.id())
    relation.addFieldPair('site_id', 'id')
    check(relation.isValid(), 'the relation from Visits to Sites is valid')
    project.relationManager().addRelation(relation)
    project.writeEntry('quac', 'catalogue/folder', 'publish')
    project.writeEntry('quac', 'catalogue/mode', 'export')
    project.writeEntry('quac', 'catalogue/formats', EVERY_FORMAT)
    check(save(project, str(home / 'Sites.qgz')), 'the project of Sites and their Visits saves')
    result = processing.run('quac:writequaccatalogue', {'PROJECT': str(home / 'Sites.qgz')}, feedback=Feedback())
    print('      result:', result)
    check(result['LAYERS_COPIED'] == 2, 'Sites and Visits are copied')

    documents = {document['title']: (path, document) for path, document in export_documents(publish, 'Sites').items()}

    def copies_of(name: str) -> list[Path]:
        path, collection = documents[name]
        assets = [collection['assets']['data'], *(asset for key, asset in collection['assets'].items() if key != 'data' and ('data' in asset.get('roles', []) or asset.get('roles') == ['table']))]
        return [publish / posixpath.normpath(posixpath.join(posixpath.dirname(path), unquote(asset['href']))) for asset in assets]

    check_thumbnail('Sites, hidden at its whole extent by its scale range', 'Sites', documents['Sites'][1], documents['Sites'][0], publish)
    visits_interval = documents['Visits'][1]['extent']['temporal']['interval']
    check(visits_interval == [['2025-01-01T00:00:00Z', '2025-12-01T00:00:00Z']], f'Visits gives the time span of its one date column as its extent.temporal: {visits_interval}')
    primary_datetimes = {name: documents[name][1].get('table:primary_datetime') for name in ('Visits', 'Sites')}
    check(primary_datetimes['Visits'] in [column['name'] for column in documents['Visits'][1]['table:columns']] and primary_datetimes['Sites'] is None, f'Visits names its one date column as its table:primary_datetime, and Sites none: {primary_datetimes}')
    sites_interval = documents['Sites'][1]['extent']['temporal']['interval']
    check(sites_interval == [[None, None]], f'Sites, a layer with geometry and no temporal extent in its metadata, keeps extent.temporal open: {sites_interval}')
    check('thumbnail' not in documents['Visits'][1]['assets'], 'Visits, a table with no geometry, has no thumbnail')
    sites_thumbnail = (publish / documents['Sites'][0]).parent / 'thumbnail.png'
    drawn = sites_thumbnail.read_bytes(), sites_thumbnail.stat().st_mtime_ns
    sites_style = check_style_file('Sites', 'Sites', documents['Sites'][1], documents['Sites'][0], publish)
    styled = {file_: (file_.read_bytes(), file_.stat().st_mtime_ns) for file_ in (sites_style, publish / documents['Sites'][0])}
    import quac
    plugins = str(Path(quac.__file__).resolve().parent.parent)
    elsewhere = subprocess.run([sys.executable, __file__, '--unattended', plugins, str(home / 'Sites.qgz')], capture_output=True, text=True, timeout=300)
    print('      in another process:', elsewhere.stdout.strip().splitlines()[-1:] or elsewhere.stderr[-400:])
    check(elsewhere.returncode == 0 and (sites_thumbnail.read_bytes(), sites_thumbnail.stat().st_mtime_ns) == drawn, "exported again in another process, Sites's thumbnail is drawn byte for byte the same and left as it is")
    check({file_: (file_.read_bytes(), file_.stat().st_mtime_ns) for file_ in styled} == styled, "and Sites's style file, and its collection.json giving the style's checksum, are left as they are")

    geoparquet = 'geoparquet' in writable_formats()
    check(copies_of('Visits')[0].suffix == ('.parquet' if geoparquet else '.fgb') and any(copy_file.suffix == '.fgb' for copy_file in copies_of('Visits')), f"Visits has a FlatGeobuf copy: {[copy_file.name for copy_file in copies_of('Visits')]}")
    lineage = documents['Visits'][1]['assets']['data'].get('processing:lineage', '')
    if geoparquet:
        check('its GeoParquet rows sorted by `site_id`' in lineage, f"Visits's lineage says what its rows are sorted by: {lineage}")
    else:
        check('sorted by' not in lineage, f"with no GeoParquet copy, Visits's lineage says nothing of an order: {lineage}")
    check('sorted by' not in documents['Sites'][1]['assets']['data'].get('processing:lineage', ''), "Sites's lineage says nothing of an order")

    def rows_of(copy_file: Path) -> list[tuple[Any, str]]:
        def site_of(value: Any) -> Any:
            text = '' if value is None or (hasattr(value, 'isNull') and value.isNull()) else str(value)
            return int(float(text)) if text else None
        return [(site_of(feature['site_id']), str(feature['note'])) for feature in QgsVectorLayer(str(copy_file), 'visits copy', 'ogr').getFeatures()]

    def as_sorted(rows: list[tuple[Any, str]]) -> list[tuple[Any, str]]:
        return sorted(rows, key=lambda row: (row[0] is None, row[0] or 0))

    in_table_order = [(site, note) for site, _visited, note in visits]
    source_fields = [(field_.name(), field_.typeName().lower()) for field_ in visits_layer.fields() if field_.name() != 'fid']
    for copy_file in copies_of('Visits'):
        copied = QgsVectorLayer(str(copy_file), 'visits copy', 'ogr')
        rows = rows_of(copy_file)
        if copy_file.suffix == '.parquet':
            check(rows == as_sorted(in_table_order) and [note for _site, note in rows[-2:]] == without_site, f"{copy_file.name}: the records are sorted by their site, those of one site in the table's order and those with none last: {len(rows)} records, the last {rows[-2:]}")
        else:
            check(rows == in_table_order, f'{copy_file.name}: the records keep the table\'s order')
        names = [field_.name() for field_ in copied.fields() if field_.name() != 'fid']
        check(names == [name for name, _kind in source_fields], f'{copy_file.name}: holds the fields of Visits: {names}')
        if copy_file.suffix in ('.parquet', '.gpkg'):
            kinds = [(field_.name(), field_.typeName().lower()) for field_ in copied.fields() if field_.name() != 'fid']
            check(kinds == source_fields, f'{copy_file.name}: each field keeps its type: {kinds} against {source_fields}')
    declared = {(name, key): asset['table:primary_geometry'] for name in ('Sites', 'Visits') for key, asset in documents[name][1]['assets'].items() if 'table:primary_geometry' in asset}
    if geoparquet:
        sites_parquet = ogr.Open(str(copies_of('Sites')[0]))
        geo = json.loads(sites_parquet.GetLayer(0).GetMetadataItem('geo', '_PARQUET_METADATA_') or '{}')
        sites_parquet = None
        check(list(declared) == [('Sites', 'data')] and declared[('Sites', 'data')] == geo.get('primary_column'), f"the GeoParquet copy of Sites alone declares its geometry column, the one the file holds: {declared} against {geo.get('primary_column')!r}")
    else:
        check(declared == {}, f'with no GeoParquet copy, no asset declares a geometry column: {declared}')
    if not geoparquet:
        print('      this QGIS writes no GeoParquet, so the order and row groups are not checked')
        return
    try:
        import pyarrow.parquet as parquet
    except ImportError:
        print('      pyarrow is not installed, so the row groups are not read')
    else:
        metadata = parquet.ParquetFile(str(copies_of('Visits')[0])).metadata
        sizes = [metadata.row_group(group).num_rows for group in range(metadata.num_row_groups)]
        check(len(sizes) == 3 and max(sizes) == TABLE_ROW_GROUP_SIZE, f'the GeoParquet copy of Visits is in row groups of {TABLE_ROW_GROUP_SIZE} rows: {sizes}')
        column = [metadata.schema.column(index).name for index in range(metadata.num_columns)].index('site_id')
        spans = [(statistics.min, statistics.max) for statistics in (metadata.row_group(group).column(column).statistics for group in range(metadata.num_row_groups))]
        most = max(sum(1 for low, high in spans if low <= site <= high) for site in ids)
        check(most <= 2, f"its statistics place each site's records in one or two row groups: {spans}")

    def files() -> dict[str, int]:
        return {path.name: path.stat().st_mtime_ns for path in export_copies(publish / 'Sites.stac')}

    before = files()
    visits_document = publish / documents['Visits'][0]
    visits_written = visits_document.read_bytes()
    result = processing.run('quac:writequaccatalogue', {'PROJECT': str(home / 'Sites.qgz')}, feedback=Feedback())
    check(result['LAYERS_COPIED'] == 0 and result['LAYERS_UNCHANGED'] == 2 and files() == before, f'exported again with nothing changed, Sites and Visits are kept as they are: {result}')
    check(visits_document.read_bytes() == visits_written, "and Visits's collection.json, giving its time span, is written byte for byte the same")

    dataset = ogr.Open(str(visits_file), 1)
    dataset.ExecuteSQL("UPDATE visits SET note = 'Visit again' WHERE note = 'Visit 0'")
    dataset = None
    later = os.stat(visits_file).st_mtime + 2
    os.utime(visits_file, (later, later))
    result = processing.run('quac:writequaccatalogue', {'PROJECT': str(home / 'Sites.qgz')}, feedback=Feedback())
    changed = sorted(name for name, when in files().items() if before.get(name) != when)
    rows = rows_of(copies_of('Visits')[0])
    check(
        result['LAYERS_COPIED'] == 1 and all(name.startswith('Visits') for name in changed) and rows == as_sorted(rows) and ('Visit again' in [note for _site, note in rows]),
        f'after Visits changes, Visits alone is copied again, sorted as before: {result}, changed {changed}',
    )
    project.clear()


S3_BUCKET = 'quac-check'
# A folder of each run's own, so a run against an emulator that is still running finds it empty.
S3_FOLDER = f'catalogues/benches-{os.getpid()}'
MASTER_PASSWORD = 'made-up-master-password'


def s3_options(endpoint: str) -> dict[str, str]:
    from quac.upload import Credentials, UploadTarget, gdal_options

    return gdal_options(UploadTarget(S3_BUCKET, endpoint=endpoint), Credentials('quac-check-key', 'quac-check-secret'))


def bucket_files(endpoint: str) -> dict[str, bytes]:
    """What the bucket's folder holds, by path under it, read through GDAL with the check's own credentials."""
    from osgeo import gdal

    # A listing is a request to the bucket, so the options are the bucket's.
    bucket = f'/vsis3/{S3_BUCKET}'
    prefix = f'{bucket}/{S3_FOLDER}'
    for name, value in s3_options(endpoint).items():
        gdal.SetPathSpecificOption(bucket, name, value)
    try:
        gdal.VSICurlPartialClearCache(bucket)
        found = {}
        for name in gdal.ReadDirRecursive(prefix) or []:
            if name.endswith('/'):
                continue
            handle = gdal.VSIFOpenL(f'{prefix}/{name}', 'rb')
            size = gdal.VSIStatL(f'{prefix}/{name}').size
            found[name] = bytes(gdal.VSIFReadL(1, size, handle)) if size else b''
            gdal.VSIFCloseL(handle)
        headers = {name.lower(): value for name, value in (gdal.GetFileMetadata(f'{prefix}/Benches.stac/catalog.json', 'HEADERS') or {}).items()}
        found['(root content type)'] = headers.get('content-type', '').encode()
        return found
    finally:
        gdal.ClearPathSpecificOptions(bucket)


def exported_files(publish: Path) -> dict[str, bytes]:
    return {name: (publish / name).read_bytes() for name in files_under(publish) if name.startswith('Benches.stac/') and '/.' not in name}


VIEWER_OPEN_BUCKET = 'quac-viewer-cors'
VIEWER_CLOSED_BUCKET = 'quac-viewer-no-cors'
# Any website may read the bucket with it, as README.md § "Setting up the bucket" sets it.
CORS_RULE = (
    b'<CORSConfiguration><CORSRule><AllowedOrigin>*</AllowedOrigin><AllowedMethod>GET</AllowedMethod><AllowedMethod>HEAD</AllowedMethod>'
    b'<AllowedHeader>Range</AllowedHeader></CORSRule></CORSConfiguration>'
)


def check_viewer(home: Path, iface: Any, endpoint: str, screenshot: Any) -> None:
    """
    Opens a made-up project's catalogue, held in two buckets on the emulator
    at `endpoint`, in STAC Browser from the QUAC page, as section 10 of the
    module's description says.
    """
    import base64
    import hashlib
    import time
    import urllib.request

    from qgis.PyQt import sip
    from qgis.PyQt.QtCore import QUrl

    from quac.viewers import BUCKET_SETUP_ADDRESS, find_viewer

    def put(path: str, body: bytes = b'', headers: dict[str, str] | None = None) -> None:
        urllib.request.urlopen(urllib.request.Request(f'{endpoint}/{path}', data=body, method='PUT', headers=headers or {}), timeout=10).close()

    folder = f'catalogues/viewer-{os.getpid()}'
    for bucket in (VIEWER_OPEN_BUCKET, VIEWER_CLOSED_BUCKET):
        put(bucket)
        put(f'{bucket}/{folder}/Viewer.stac.json', b'{"type": "Catalog"}', {'x-amz-acl': 'public-read', 'Content-Type': 'application/json'})
    put(f'{VIEWER_CLOSED_BUCKET}/{folder}/private/Viewer.stac.json', b'{"type": "Catalog"}')
    # S3 asks for the rule's MD5 checksum.
    put(f'{VIEWER_OPEN_BUCKET}?cors', CORS_RULE, {'Content-MD5': base64.b64encode(hashlib.md5(CORS_RULE, usedforsecurity=False).digest()).decode(), 'Content-Type': 'application/xml'})

    project = QgsProject.instance()
    project.clear()
    home.mkdir(parents=True, exist_ok=True)
    # Its catalogue in the bucket is a linked one, Viewer.stac.json.
    project.writeEntry('quac', 'catalogue/mode', 'link')
    check(save(project, str(home / 'Viewer.qgz')), 'the viewer project saves')
    stac_browser = find_viewer('stac-browser')
    opened: list[str] = []

    def wait(done: Any) -> None:
        waited = time.monotonic()
        while not done() and time.monotonic() - waited < 20:
            QgsApplication.processEvents()
            time.sleep(0.02)

    page = iface.factories[0].createWidget(None)
    page.open_link = lambda url: opened.append(url.toString())
    show_whole(page)

    def open_from(web_address: str) -> tuple[bool, list[str]]:
        """Opens the catalogue at `web_address` in STAC Browser from the button, and gives whether the button was off while the check waited, and the message bar's texts."""
        page.web_address.setText(web_address)
        opened.clear()
        page.open_in.click()
        waiting = page._check is not None and not page.open_in.isEnabled() and 'Checking' in page.open_in.toolTip()
        wait(lambda: page._check is None)
        check(page._check is None and page.open_in.isEnabled(), f'the check of {web_address} ends, and the button is on again')
        check(opened == [QUrl(page.viewer_link(stac_browser)).toString()], f'the catalogue at {web_address} opens in STAC Browser: {opened}')
        return waiting, [item.widget().text() for item in page.message_bar.items()]

    waiting, warnings = open_from(f'{endpoint}/{VIEWER_CLOSED_BUCKET}/{folder}')
    print('      no CORS:', warnings)
    check(waiting, 'while the check waits, the button is off and says it is checking')
    check(len(warnings) == 1 and "doesn't let other websites read it (CORS)" in warnings[0] and 'no Access-Control-Allow-Origin header' in warnings[0], 'from a bucket with no CORS rule, the warning says other websites may not read it')
    check(f'href="{BUCKET_SETUP_ADDRESS}"' in warnings[0] and 'a CORS rule that allows GET' in warnings[0], 'and says to add a CORS rule, with a link to how to set up the bucket')
    check(page.message_bar.isVisibleTo(page), 'the page shows its message bar')
    if screenshot:
        show_whole(page)
        warning_screenshot = str(Path(screenshot).with_name(f'{Path(screenshot).stem}-viewer-warning.png'))
        check(page.grab().save(warning_screenshot), f'the page with the warning is saved as {warning_screenshot}')
    _waiting, warnings = open_from(f'{endpoint}/{VIEWER_CLOSED_BUCKET}/{folder}/private')
    print('      not public:', warnings)
    check(len(warnings) == 1 and 'is not public' in warnings[0] and '(403)' in warnings[0], 'a file that is not public is named, and the earlier warning is gone')
    _waiting, warnings = open_from(f'{endpoint}/{VIEWER_OPEN_BUCKET}/catalogues/nowhere')
    print('      not found:', warnings)
    check(len(warnings) == 1 and 'was not found (404)' in warnings[0], 'a folder that holds no catalogue is named')
    _waiting, warnings = open_from('http://127.0.0.1:9/catalogues/parks')
    print('      no answer:', warnings)
    check(len(warnings) == 1 and 'could not reach http://127.0.0.1:9/catalogues/parks/Viewer.stac.json' in warnings[0], 'an address that does not answer is named')
    _waiting, warnings = open_from(f'{endpoint}/{VIEWER_OPEN_BUCKET}/{folder}/')
    check(warnings == [] and not page.message_bar.isVisibleTo(page), f'from a bucket whose CORS rule allows any website, it opens with no warning: {warnings}')
    page.close()

    closing = iface.factories[0].createWidget(None)
    closing.open_link = lambda url: opened.append(url.toString())
    closing.web_address.setText(f'{endpoint}/{VIEWER_CLOSED_BUCKET}/{folder}')
    opened.clear()
    closing.open_in.click()
    sip.delete(closing)
    wait(lambda: bool(opened))
    check(len(opened) == 1, 'a page closed while the check waits still opens the viewer, without a warning')
    project.clear()


def check_upload(home: Path, processing: Any, iface: Any, plugin: Any, write_now: Any, endpoint: str, screenshot: Any) -> None:
    """
    Exports a made-up project of two layers, Benches and Trees, as FlatGeobuf
    and uploads it to the emulator at `endpoint`, as section 9 of the
    module's description says.
    """
    import subprocess
    import time
    import urllib.request

    from qgis.core import QgsAuthMethodConfig

    from quac.upload import earlier_record_name, record_name

    manager = QgsApplication.authManager()
    check(manager.setMasterPassword(MASTER_PASSWORD, True), 'a master password is set on the check\'s own credential store')
    config = QgsAuthMethodConfig('AWSS3')
    config.setName('Made-up bucket')
    config.setConfig('username', 'quac-check-key')
    config.setConfig('password', 'quac-check-secret')
    config.setConfig('region', 'us-east-1')
    stored = manager.storeAuthenticationConfig(config)
    authcfg = config.id()
    check(bool(stored[0] if isinstance(stored, tuple) else stored) and bool(authcfg), f'an "AWS S3" configuration is stored: {authcfg}')
    urllib.request.urlopen(urllib.request.Request(f'{endpoint}/{S3_BUCKET}', method='PUT'), timeout=10).close()

    publish = home / 'publish'
    benches_file = write(publish / 'benches.geojson', points([{'id': 1, 'name': 'Bench by the lake'}, {'id': 2, 'name': 'Bench by the gate'}]))
    trees_file = write(publish / 'trees.geojson', points([{'id': 1, 'name': 'Example gum'}]))
    project = QgsProject.instance()
    project.clear()
    layer(project, benches_file, 'Benches', project.layerTreeRoot())
    trees = layer(project, trees_file, 'Trees', project.layerTreeRoot())
    project.writeEntry('quac', 'catalogue/folder', 'publish')
    project.writeEntry('quac', 'catalogue/mode', 'export')
    project.writeEntry('quac', 'catalogue/formats', ['flatgeobuf'])
    project.writeEntry('quac', 'upload/enabled', True)
    project.writeEntry('quac', 'upload/bucket', S3_BUCKET)
    project.writeEntry('quac', 'upload/folder', S3_FOLDER)
    project.writeEntry('quac', 'upload/endpoint', endpoint)
    project.writeEntry('quac', 'upload/authcfg', authcfg)
    check(save(project, str(home / 'Benches.qgz')), 'the upload project saves, set to export and upload')

    page = iface.factories[0].createWidget(None)
    check(page.upload.isChecked() and page.bucket.text() == S3_BUCKET and page.bucket_folder.text() == S3_FOLDER and page.endpoint.text() == endpoint and page.credentials.configId() == authcfg, 'the page shows the upload\'s settings')
    check(page.bucket.isEnabled() and page.credentials.isEnabled(), 'the upload\'s settings can be changed while exporting with the upload on')
    check(f'uploads it to {S3_BUCKET}.' in page.status.text(), f'the status line names the bucket the export uploads to: {page.status.text()}')
    show_whole(page)
    QgsApplication.processEvents()
    if screenshot:
        upload_screenshot = str(Path(screenshot).with_name(f'{Path(screenshot).stem}-upload.png'))
        check(page.grab().save(upload_screenshot), f'the page with an upload is saved as {upload_screenshot}')
    check(not page.upload.isCollapsed() and page.upload_settings.isVisibleTo(page), 'with the upload ticked, its box is open')
    page.upload.setChecked(False)
    check(page.upload.isCollapsed() and not page.bucket.isEnabled() and not page.credentials.isEnabled() and not page.upload_settings.isVisibleTo(page), 'with the upload off, its box closes and its settings are off')
    page.upload.setChecked(True)
    check(not page.upload.isCollapsed() and page.bucket.isEnabled(), 'ticked again, it opens with its settings on')
    page.upload.setChecked(False)
    page.link.setChecked(True)
    check(not page.upload.isEnabled(), 'while linking, the upload is off')
    page.close()

    where = f's3://{S3_BUCKET}/{S3_FOLDER} at {endpoint}'
    # An upload by 0.12.0 or earlier to the same folder: its files in the bucket, and its record beside the export.
    earlier_files = ['Benches.stac.json', 'Benches.stac/collections/benches.json']
    for name in earlier_files:
        urllib.request.urlopen(urllib.request.Request(f'{endpoint}/{S3_BUCKET}/{S3_FOLDER}/{name}', data=b'{}', method='PUT'), timeout=10).close()
    earlier_record = publish / earlier_record_name('Benches.stac/catalog.json')
    earlier_record.write_text(json.dumps({'version': 1, 'target': {'endpoint': endpoint, 'bucket': S3_BUCKET, 'folder': S3_FOLDER}, 'files': {name: '1220' + '0' * 64 for name in earlier_files}}), encoding='utf-8')
    check(set(earlier_files) <= set(bucket_files(endpoint)), 'the bucket holds the files of an earlier upload')
    iface.bar.messages.clear()
    write_now.trigger()
    waited = time.monotonic()
    while plugin._task is not None and time.monotonic() - waited < 120:
        QgsApplication.processEvents()
        time.sleep(0.05)
    messages = [text for _title, text, _level in iface.bar.messages]
    print('      messages:', messages)
    exported = exported_files(publish)
    check(plugin._task is None and messages[-1:] == [f'Uploaded {len(exported)} files to {where}. Removed 2 files the catalogue no longer names.'], 'from the menu, the export is uploaded in a background task, and the message bar says where')
    uploaded = bucket_files(endpoint)
    check({name: data for name, data in uploaded.items() if not name.startswith('(')} == exported, f'the bucket holds the export, byte for byte, and none of the earlier upload\'s files: {sorted(uploaded)}')
    check(not earlier_record.exists(), f'the earlier upload\'s record is deleted: {earlier_record.name}')
    check(uploaded['(root content type)'] == b'application/json', f'the root is served as JSON: {uploaded["(root content type)"]!r}')
    record = record_name('Benches.stac/catalog.json')
    check(record == 'Benches.stac/.catalog.upload.json' and (publish / record).is_file() and record not in uploaded, f'the record of the upload is beside the export\'s root, and not uploaded: {record}')

    def run(**parameters: Any) -> Any:
        return processing.run('quac:writequaccatalogue', {'PROJECT': str(home / 'Benches.qgz'), **parameters}, feedback=Feedback())

    def refused(**parameters: Any) -> str:
        try:
            run(**parameters)
        except QgsProcessingException as error:
            return str(error)
        return ''

    result = run()
    check(result['FILES_UPLOADED'] == 0 and result['FILES_REMOVED'] == 0, f'by the algorithm with nothing changed, nothing is uploaded: {result}')

    from quac.copy_data import writable_formats
    from quac.portolan import PORTOLAN_SCHEMA_URL

    def declared() -> list[bool]:
        root = json.loads((publish / 'Benches.stac' / 'catalog.json').read_text(encoding='utf-8'))
        return [PORTOLAN_SCHEMA_URL in document.get('stac_extensions', []) for document in [root, *export_documents(publish, 'Benches').values()]]

    if 'geoparquet' in writable_formats():
        project.writeEntry('quac', 'catalogue/formats', ['geoparquet'])
        check(save(project), 'the project saves with GeoParquet ticked')
        run()
        check(not any(declared()), 'with GeoParquet and no metadata, the export is not declared a Portolan catalogue')
        metadata = QgsProjectMetadata(project.metadata())
        metadata.setAuthor('Example Council')
        metadata.setContacts([contact('Open data', 'Example Council', 'opendata@example.test', 'distributor')])
        project.setMetadata(metadata)
        # The author is the producer only where the project asks for it to be named.
        project.writeEntry('quac', 'catalogue/publish_author', True)
        for each in project.mapLayers().values():
            set_licence(each, 'CC-BY-4.0')
        check(save(project), 'the project saves with the metadata Portolan needs')
        result = run()
        check(all(declared()) and result['FILES_UPLOADED'] >= len(declared()) and result['FILES_REMOVED'] == 0, f'once the metadata has what Portolan needs, every document declares it and is uploaded again: {result}')
        check({name: data for name, data in bucket_files(endpoint).items() if not name.startswith('(')} == exported_files(publish), 'and the bucket holds the export')
        result = run()
        check(result['FILES_UPLOADED'] == 0 and result['FILES_REMOVED'] == 0, f'exported again unchanged, nothing is uploaded: {result}')

    write(benches_file, points([{'id': 1, 'name': 'Bench by the lake'}, {'id': 2, 'name': 'Bench by the gate'}, {'id': 3, 'name': 'Bench by the hill'}]))
    later = os.stat(benches_file).st_mtime + 2
    os.utime(benches_file, (later, later))
    result = run()
    exported = exported_files(publish)
    check(0 < result['FILES_UPLOADED'] < len(exported) and result['FILES_REMOVED'] == 0, f'after Benches changes, only the files that changed are uploaded: {result}')
    check({name: data for name, data in bucket_files(endpoint).items() if not name.startswith('(')} == exported, 'and the bucket holds the export again')

    project.removeMapLayer(trees.id())
    check(save(project), 'the project saves without Trees')
    result = run()
    exported = exported_files(publish)
    check(result['FILES_REMOVED'] >= 2, f'after Trees is removed, its files are removed from the bucket: {result}')
    check({name: data for name, data in bucket_files(endpoint).items() if not name.startswith('(')} == exported, 'and the bucket holds the export alone')

    # GDAL's Python bindings report a failure by its return code, or raise it where they are set to, as QGIS 3.44 and 4 set them.
    from osgeo import gdal

    raising = gdal.GetUseExceptions()
    for raises in (False, True):
        (gdal.UseExceptions if raises else gdal.DontUseExceptions)()
        how = 'with GDAL raising its errors' if raises else 'with GDAL returning its errors'
        missing = refused(UPLOAD_BUCKET='quac-missing', UPLOAD_ENDPOINT=endpoint, UPLOAD_CREDENTIALS=authcfg)
        print('      missing bucket:', missing)
        check('the bucket quac-missing' in missing and 'does not exist' in missing and missing.startswith(f'The STAC catalogue was exported, but not uploaded to s3://quac-missing at {endpoint}, because'), f'{how}, a bucket that does not exist is named, and the export is said to be written')
        refusing = os.environ.get('QUAC_S3_REFUSING_ENDPOINT')
        if refusing:
            refusal = refused(UPLOAD_BUCKET=S3_BUCKET, UPLOAD_ENDPOINT=refusing, UPLOAD_CREDENTIALS=authcfg)
            print('      refused:', refusal)
            check(f'to s3://{S3_BUCKET} at {refusing}: the store refused' in refusal and 'Check that the chosen credentials may write to the bucket' in refusal, f'{how}, a store that refuses the credentials is named, with what to check')
    (gdal.UseExceptions if raising else gdal.DontUseExceptions)()

    # A run with no one at the computer: a process of its own, as a scheduled task starts qgis_process.
    password_file = home / 'master-password.txt'
    password_file.write_text(MASTER_PASSWORD, encoding='utf-8')
    password_file.chmod(0o600)
    write(benches_file, points([{'id': 1, 'name': 'Bench by the lake'}]))
    later = os.stat(benches_file).st_mtime + 4
    os.utime(benches_file, (later, later))
    plugins = Path(sys.modules['quac'].__file__).resolve().parents[1]
    environment = {**os.environ, 'QGIS_AUTH_PASSWORD_FILE': str(password_file)}
    unattended = subprocess.run([sys.executable, __file__, '--unattended', str(plugins), str(home / 'Benches.qgz')], env=environment, capture_output=True, text=True, timeout=300)
    print('      unattended:', unattended.stdout.strip().splitlines()[-1:] or unattended.stderr[-400:])
    check(unattended.returncode == 0 and '"FILES_UPLOADED": ' in unattended.stdout and '"FILES_UPLOADED": 0' not in unattended.stdout, 'a separate process given the master password by QGIS_AUTH_PASSWORD_FILE uploads the change')
    check({name: data for name, data in bucket_files(endpoint).items() if not name.startswith('(')} == exported_files(publish), 'and the bucket holds the export')
    del environment['QGIS_AUTH_PASSWORD_FILE']
    started = time.monotonic()
    locked = subprocess.run([sys.executable, __file__, '--unattended', str(plugins), str(home / 'Benches.qgz')], env=environment, capture_output=True, text=True, timeout=300)
    print('      no password:', locked.stdout.strip().splitlines()[-1:] or locked.stderr[-400:])
    check(locked.returncode != 0 and 'could not read the credentials' in locked.stdout and 'QGIS_AUTH_PASSWORD_FILE' in locked.stdout, f'a process given no master password says it could not read the credentials, and how to give it, in {time.monotonic() - started:.0f} seconds')
    project.clear()


def unattended(plugins: str, project_file: str) -> int:
    """Runs the algorithm on `project_file` in a QGIS of its own, as a scheduled task does, and prints its result or its error."""
    app = QgsApplication([], False)
    app.initQgis()
    try:
        processing = start_processing()
        sys.path.insert(0, plugins)
        import quac

        # Held until the run ends: the provider goes with the plugin.
        desktop = quac.classFactory(None)
        desktop.initProcessing()
        try:
            result = processing.run('quac:writequaccatalogue', {'PROJECT': project_file}, feedback=Feedback())
        except QgsProcessingException as error:
            print(f'ERROR {error}')
            return 1
        print(json.dumps({name: value for name, value in result.items() if name != 'ROOT_FILE'}))
        return 0
    finally:
        app.exitQgis()


def check_unchanged(home: Path, processing: Any, publish: Path, roads_file: Path) -> None:
    """
    Exports the Roads project again: with nothing changed, every copy is kept
    as it is, by its source's last change; with no last change known, as for
    a database table, by checksum, or for FlatGeobuf and GeoPackage by what
    the file holds; and after Roads's file changes, Roads alone is copied
    again, found by its last change and, with none known, by what it holds.
    Then, as `check_versions` says, which copies a new version of the
    software, the copy format or Roads's filter keeps.
    """
    import quac.desktop

    def files() -> dict[str, int]:
        return {path.name: path.stat().st_mtime_ns for path in export_copies(publish / 'Roads.stac')}

    def export() -> dict[str, Any]:
        return processing.run('quac:writequaccatalogue', {'PROJECT': str(home / 'Roads.qgz')}, feedback=Feedback())

    def thumbnails() -> dict[str, int]:
        return {path.parent.name: path.stat().st_mtime_ns for path in (publish / 'Roads.stac').glob('*/thumbnail.png')}

    def documentation() -> dict[str, int]:
        return {path.relative_to(publish).as_posix(): path.stat().st_mtime_ns for path in (publish / 'Roads.stac').rglob('*.md')}

    before = files()
    drawn = thumbnails()
    written = documentation()
    beside = {(document.parent / name).relative_to(publish).as_posix() for pattern in ('catalog.json', 'collection.json') for document in (publish / 'Roads.stac').rglob(pattern) for name in ('README.md', 'AGENTS.md')}
    check(set(written) == beside, f'a README.md and an AGENTS.md are beside each Catalog and Collection: {sorted(written)}')
    result = export()
    print('      again:', result)
    check(result['LAYERS_COPIED'] == 0 and result['LAYERS_UNCHANGED'] == 3 and files() == before, 'exported again with nothing changed, every copy is kept as it is')
    check(len(drawn) == 3 and thumbnails() == drawn, 'and every thumbnail, drawn the same, is left as it is')
    check(documentation() == written, 'and every README.md and AGENTS.md, written the same, is left as it is')
    with_last_edit = quac.desktop.source_last_edit
    quac.desktop.source_last_edit = lambda _layer: None
    try:
        result = export()
    finally:
        quac.desktop.source_last_edit = with_last_edit
    changed = sorted(name for name, when in files().items() if before.get(name) != when)
    check(result['LAYERS_COPIED'] == 0 and result['LAYERS_UNCHANGED'] == 3 and not changed, f'with no last change known, every copy is made again, found identical and kept as it is: {result}, changed {changed}')
    roads_file.write_text(roads_file.read_text(encoding='utf-8').replace('Main road', 'Main street'), encoding='utf-8')
    later = os.stat(roads_file).st_mtime + 2
    os.utime(roads_file, (later, later))
    result = export()
    changed = sorted(name for name, when in files().items() if before.get(name) != when)
    check(result['LAYERS_COPIED'] == 1 and result['LAYERS_UNCHANGED'] == 2 and changed and all(name.startswith('Roads') for name in changed), f'after Roads changes, Roads alone is copied again: {result}, changed {changed}')
    before = files()
    roads_file.write_text(roads_file.read_text(encoding='utf-8').replace('Main street', 'Main avenue'), encoding='utf-8')
    quac.desktop.source_last_edit = lambda _layer: None
    try:
        result = export()
    finally:
        quac.desktop.source_last_edit = with_last_edit
    changed = sorted(name for name, when in files().items() if before.get(name) != when)
    check(result['LAYERS_COPIED'] == 1 and result['LAYERS_UNCHANGED'] == 2 and len(changed) == len([name for name in before if name.startswith('Roads')]) and all(name.startswith('Roads') for name in changed), f'with no last change known, a change to Roads is found and Roads alone is copied again, every format of it: {result}, changed {changed}')
    check_versions(home, processing, publish, files)


def check_versions(home: Path, processing: Any, publish: Path, files: Any) -> None:
    """
    Exports the Roads project with the plugin's version, GDAL's, the copy
    format version and Roads's filter each changed in turn. A new plugin
    version or GDAL bug-fix release keeps every copy as it is, still naming
    the versions that made it; a new GDAL feature release or copy format
    version copies every layer again, and a new filter Roads alone. A layer
    copied again says so by naming the plugin version of that export, and a
    copy the same as before is left as it is.
    """
    import quac.copy_data
    from osgeo import gdal

    real_plugin, real_gdal = quac.copy_data.plugin_version(), gdal.__version__
    major, minor = real_gdal.split('.')[:2]
    bug_fix, feature = f'{major}.{minor}.99', f'{major}.{int(minor) + 1}.0'

    def export(plugin: str = '', gdal_version: str = '', format_version: str = '') -> dict[str, Any]:
        real = (quac.copy_data.plugin_version, gdal.__version__, quac.copy_data.COPY_FORMAT_VERSION)
        if plugin:
            quac.copy_data.plugin_version = lambda: plugin
        if gdal_version:
            gdal.__version__ = gdal_version
        if format_version:
            quac.copy_data.COPY_FORMAT_VERSION = format_version
        try:
            return processing.run('quac:writequaccatalogue', {'PROJECT': str(home / 'Roads.qgz')}, feedback=Feedback())
        finally:
            quac.copy_data.plugin_version, gdal.__version__, quac.copy_data.COPY_FORMAT_VERSION = real

    def made_by() -> dict[str, list[tuple[str, str, str, str]]]:
        """Each layer's copies, by its title, as the plugin version, GDAL version, copy format version and lineage they give."""
        found = {}
        for document in export_documents(publish, 'Roads').values():
            found[document.get('title')] = [
                (asset['processing:software'].get('QUAC plugin for QGIS'), asset['processing:software'].get('GDAL'), asset.get('processing:version'), asset.get('processing:lineage'))
                for asset in document.get('assets', {}).values() if 'processing:software' in asset
            ]
        return found

    def made_with(plugin: str, gdal_version: str, format_version: str, layers: tuple[str, ...] = ('Roads', 'Benches', 'Elevation')) -> bool:
        made = made_by()
        return all(made.get(name) and all(copy[:3] == (plugin, gdal_version, format_version) for copy in made[name]) for name in layers)

    # The copies were last made with no last change known; this gives them theirs.
    export()
    before = files()
    version = quac.copy_data.COPY_FORMAT_VERSION
    check(made_with(real_plugin, real_gdal, version), f'each copy names the plugin, GDAL and copy format versions that made it: {made_by()}')
    result = export(plugin='99.0.0', gdal_version=bug_fix)
    print('      new plugin and GDAL bug-fix release:', result)
    check(result['LAYERS_COPIED'] == 0 and result['LAYERS_UNCHANGED'] == 3 and files() == before and made_with(real_plugin, real_gdal, version), f'with a new plugin version and GDAL bug-fix release, every copy is kept as it is and names the versions that made it: {made_by()}')
    export(plugin='99.0.0', gdal_version=feature)
    check(files() == before and made_with('99.0.0', feature, version), f'with a new GDAL feature release, every layer is copied again, and each copy the same as before is left as it is: {made_by()}')
    export(plugin='98.0.0', gdal_version=feature, format_version='check')
    check(files() == before and made_with('98.0.0', feature, 'check'), f'with a new copy format version, every layer is copied again: {made_by()}')
    export()
    check(files() == before and made_with(real_plugin, real_gdal, version), f'back on this plugin, every layer is copied again: {made_by()}')

    project = QgsProject.instance()
    roads = project.mapLayersByName('Roads')[0]
    filter_ = roads.subsetString()
    roads.setSubsetString(f'{filter_} AND "id" > 0')
    check(save(project), "the project saves with Roads's filter changed")
    try:
        export(plugin='99.0.0')
    finally:
        roads.setSubsetString(filter_)
        check(save(project), "the project saves with Roads's filter as it was")
    made = made_by()
    check(made_with('99.0.0', real_gdal, version, ('Roads',)) and all('"id" > 0' in copy[3] for copy in made['Roads']) and made_with(real_plugin, real_gdal, version, ('Benches', 'Elevation')), f'with a new filter, Roads alone is copied again: {made}')
    export()
    check(files() == before and made_with(real_plugin, real_gdal, version), f'with the filter as it was, Roads is copied again: {made_by()}')


def elevation_raster(path: Path) -> Path:
    """A made-up one-band raster of 1,024 by 1,024 cells in EPSG:28355, rising to the east, with its first row no data."""
    from array import array

    from osgeo import gdal, osr

    path.parent.mkdir(parents=True, exist_ok=True)
    dataset = gdal.GetDriverByName('GTiff').Create(str(path), 1024, 1024, 1, gdal.GDT_Byte)
    dataset.SetGeoTransform((390000, 5, 0, 6460000, 0, -5))
    system = osr.SpatialReference()
    system.ImportFromEPSG(28355)
    dataset.SetProjection(system.ExportToWkt())
    band = dataset.GetRasterBand(1)
    band.SetNoDataValue(255)
    cells = array('B', [255] * 1024 + [column // 5 for _row in range(1023) for column in range(1024)])
    band.WriteRaster(0, 0, 1024, 1024, cells.tobytes())
    dataset = None
    return path


def check_cog(how: str, copy_file: Path) -> None:
    """Checks a raster's COG copy: GDAL reads it as a COG, with overviews and its band's statistics in the file, in its own coordinate system, keeping its no-data value."""
    from osgeo import gdal

    dataset = gdal.Open(str(copy_file))
    band = dataset.GetRasterBand(1)
    statistics = {key: value for key, value in band.GetMetadata().items() if key.startswith('STATISTICS_')}
    print('      COG:', dataset.GetMetadata('IMAGE_STRUCTURE'), band.GetOverviewCount(), statistics)
    check(dataset.GetMetadata('IMAGE_STRUCTURE').get('LAYOUT') == 'COG' and band.GetOverviewCount() >= 1, f'{how}: the copy is a COG with overviews')
    check(statistics.get('STATISTICS_MINIMUM') == '0' and statistics.get('STATISTICS_MAXIMUM') == '204', f'{how}: the COG holds its band statistics, the no-data cells left out: {statistics}')
    check(dataset.GetSpatialRef().GetAuthorityCode(None) == '28355' and band.GetNoDataValue() == 255, f'{how}: the COG keeps its coordinate system and no-data value')


# Every format a vector layer's copy can be written in.
EVERY_FORMAT = ['geoparquet', 'flatgeobuf', 'geopackage', 'geojson', 'csv', 'pmtiles']


def check_pmtiles(how: str, name: str, collection: dict[str, Any], document_path: str, publish: Path) -> None:
    """Checks a layer's PMTiles copy: registered by a `pmtiles` link naming its tile layer and a `visual` asset, both naming a file GDAL reads with the layer's features."""
    from osgeo import ogr

    links = [link for link in collection['links'] if link['rel'] == 'pmtiles']
    asset = collection['assets'].get('pmtiles', {})
    check(len(links) == 1 and asset.get('roles') == ['visual'] and links[0]['href'] == asset.get('href'), f'{how}: {name} has a PMTiles link and a visual asset, to the same file')
    file_ = publish / posixpath.normpath(posixpath.join(posixpath.dirname(document_path), unquote(links[0]['href'])))
    archive = ogr.Open(str(file_))
    tile_layer = archive.GetLayerByName(links[0]['pmtiles:layers'][0]) if archive is not None else None
    count = tile_layer.GetFeatureCount() if tile_layer is not None else -1
    check(file_.suffix == '.pmtiles' and count == {'Roads': 1, 'Benches': 3}.get(name, count), f'{how}: {name}\'s PMTiles holds its tile layer with its features at the largest zoom: {count}')


def check_style_file(how: str, name: str, collection: dict[str, Any], document_path: str, publish: Path) -> Path:
    """
    Checks a layer's style asset, keyed `default`, with the `style` and
    `default` roles, names a QML file in the `styles` folder beside the
    Collection's document, with its size and checksum. Returns the file.
    """
    import hashlib

    asset = collection['assets'].get('default', {})
    file_ = publish / posixpath.normpath(posixpath.join(posixpath.dirname(document_path), unquote(asset.get('href', 'missing'))))
    check(
        asset.get('roles') == ['style', 'default'] and file_.is_file() and file_.suffix == '.qml' and file_.parent == (publish / document_path).parent / 'styles'
        and asset.get('file:size') == file_.stat().st_size and asset.get('file:checksum') == '1220' + hashlib.sha256(file_.read_bytes()).hexdigest(),
        f'{how}: {name} has a style asset, with its size and checksum, in the styles folder beside its Collection: {asset}',
    )
    return file_


def check_thumbnail(how: str, name: str, collection: dict[str, Any], document_path: str, publish: Path) -> None:
    """
    Checks a layer's thumbnail: an asset with the `thumbnail` role, `image/png`
    and a title, naming `thumbnail.png` in the folder of the Collection's
    document, with its size and checksum, 256 pixels on its long
    edge and drawing more than its background.
    """
    import hashlib

    from qgis.PyQt.QtGui import QImage

    asset = collection['assets'].get('thumbnail', {})
    file_ = publish / posixpath.normpath(posixpath.join(posixpath.dirname(document_path), unquote(asset.get('href', 'missing'))))
    check(
        asset.get('roles') == ['thumbnail'] and asset.get('type') == 'image/png' and bool(asset.get('title'))
        and file_.is_file() and file_.name == 'thumbnail.png' and file_.parent == (publish / document_path).parent
        and asset.get('file:size') == file_.stat().st_size and asset.get('file:checksum') == '1220' + hashlib.sha256(file_.read_bytes()).hexdigest(),
        f'{how}: {name} has a thumbnail asset, with its size and checksum, beside its Collection: {asset}',
    )
    image = QImage(str(file_))
    colours = {image.pixel(x, y) for x in range(image.width()) for y in range(image.height())}
    check(not image.isNull() and max(image.width(), image.height()) == 256 and len(colours) > 1, f'{how}: {name}\'s thumbnail is a PNG of {image.width()} by {image.height()} pixels drawing the layer, in {len(colours)} colours')


def check_geoparquet(copy_file: Path) -> None:
    """Checks a GeoParquet copy against Portolan's rules: GeoParquet 1.1 with a bounding-box covering column, zstd, and no row group over 150,000 rows."""
    try:
        import pyarrow.parquet as parquet
    except ImportError:
        print('      pyarrow is not installed, so the GeoParquet file itself is not read')
        return
    file_ = parquet.ParquetFile(str(copy_file))
    geo = json.loads(file_.schema_arrow.metadata[b'geo'])
    column = geo['columns'][geo['primary_column']]
    print('      geo metadata:', geo['version'], column.get('covering'), column.get('encoding'))
    check(geo['version'].startswith('1.1') and 'bbox' in (column.get('covering') or {}), f"the copy is GeoParquet 1.1 with a bounding-box covering column: {geo['version']}")
    metadata = file_.metadata
    compressions = {metadata.row_group(group).column(index).compression for group in range(metadata.num_row_groups) for index in range(metadata.num_columns)}
    check(compressions == {'ZSTD'}, f'the copy is compressed with zstd: {compressions}')
    check(all(metadata.row_group(group).num_rows <= 150000 for group in range(metadata.num_row_groups)), 'no row group holds more than 150,000 rows')


def start_processing() -> Any:
    """QGIS's Processing framework, from QGIS's own `python/plugins` folder, started as a standalone script starts it."""
    plugins = Path(QgsApplication.pkgDataPath()) / 'python' / 'plugins'
    if str(plugins) not in sys.path:
        sys.path.append(str(plugins))
    from processing.core.Processing import Processing

    Processing.initialize()
    import processing

    return processing


def save_apart(path: Path, layers: list[tuple[Path, str]], folder_setting: str = '', mode: str = '') -> None:
    """Saves a made-up project file holding `layers`, each a data file and a name, through a `QgsProject` of its own, with the folder and the way to publish it chooses, if any."""
    project = QgsProject()
    for data, name in layers:
        added = QgsVectorLayer(str(data), name, 'ogr')
        assert added.isValid(), name
        project.addMapLayer(added)
    if folder_setting:
        project.writeEntry('quac', 'catalogue/folder', folder_setting)
    if mode:
        project.writeEntry('quac', 'catalogue/mode', mode)
    assert project.write(str(path)), path
    project.clear()


def main() -> int:
    screenshot = sys.argv[1] if len(sys.argv) > 1 else None
    work = Path(tempfile.mkdtemp())
    app = QgsApplication([], True)
    app.initQgis()
    try:
        plugins = work / 'plugins'
        plugins.mkdir()
        lay_out_plugin(CATALOGUE_PLUGIN, plugins)
        sys.path.insert(0, str(plugins))
        import quac

        home = work / 'Parks Project'
        publish = home / 'publish'
        parks = write(publish / 'vector' / 'parks.geojson', points([{'id': 1, 'name': 'Example Park', 'kind': 'dog'}, {'id': 2, 'name': 'Sample Reserve', 'kind': 'nature'}]))
        playgrounds = write(publish / 'vector' / 'playgrounds.geojson', points([{'id': 1, 'name': 'Swings'}]))
        kinds = write(publish / 'lookups' / 'kinds.geojson', points([{'code': 'dog', 'label': 'Dog park'}, {'code': 'nature', 'label': 'Nature reserve'}]))
        benches = write(publish / 'vector' / 'benches.geojson', points([{'id': 1, 'name': 'Bench by the lake'}]))
        trails = write(home / 'outside' / 'trails.geojson', points([{'id': 1, 'name': 'Lake loop'}]))

        processing = start_processing()
        iface = Iface()
        plugin = quac.classFactory(iface)
        plugin.initGui()
        check(len(iface.factories) == 1, 'initGui registers the QUAC page of Project Properties')
        labels = [action.text() for action in iface.project_menu.actions()]
        check(labels == ['Save', 'Save As…', 'Write STAC', 'Close'], f'the Project menu has Write STAC after Save As: {labels}')
        write_now = iface.project_menu.actions()[2]
        provider = QgsApplication.processingRegistry().providerById('quac')
        algorithm = QgsApplication.processingRegistry().algorithmById('quac:writequaccatalogue')
        check(provider is not None and provider.name() == 'QUAC' and not provider.icon().isNull(), 'initGui adds the QUAC Processing provider, with the icon')
        check(algorithm is not None and algorithm.displayName() == 'Write QUAC catalogue', 'the provider holds Write QUAC catalogue')

        project = QgsProject.instance()
        project.clear()
        root = project.layerTreeRoot()
        recreation = root.addGroup('Recreation')
        base = root.addGroup('Base maps')
        parks_layer = layer(project, parks, 'Parks', recreation)
        playgrounds_layer = layer(project, playgrounds, 'Playgrounds', recreation)
        layer(project, benches, 'Benches', recreation)
        layer(project, trails, 'Trails', base)
        kinds_layer = layer(project, kinds, 'Kinds', root)
        streets_layer = web_layer(project, XYZ_SOURCE, 'Streets', root)
        parcels_wms_layer = web_layer(project, WMS_SOURCE, 'Parcels WMS', root)
        check(streets_layer.isValid(), 'QGIS opens the XYZ layer without reaching its host')
        check(not parcels_wms_layer.isValid(), 'QGIS cannot open the WMS layer, whose host it cannot reach')
        parks_layer.setEditorWidgetSetup(parks_layer.fields().indexOf('kind'), QgsEditorWidgetSetup('ValueRelation', {
            'Layer': kinds_layer.id(), 'LayerName': 'Kinds', 'Key': 'code', 'Value': 'label',
            'AllowNull': False, 'AllowMulti': False, 'OrderByValue': False, 'FilterExpression': '',
        }))
        parks_layer.setRenderer(QgsCategorizedSymbolRenderer('kind', []))
        # A default, and a Drag and Drop Designer form whose containers show a field on a condition: one on Parks's own field,
        # one reading Trails, which is left out.
        parks_fields = parks_layer.fields()
        parks_layer.setDefaultValueDefinition(parks_fields.indexOf('name'), QgsDefaultValue("'Unnamed park'"))
        form = parks_layer.editFormConfig()
        form.setLayout(QgsEditFormConfig.TabLayout)
        form_root = form.invisibleRootContainer()
        form_root.clear()
        form_root.addChildElement(QgsAttributeEditorField('id', parks_fields.indexOf('id'), form_root))
        for title, condition, field_name in (('Details', '"kind" = \'dog\'', 'name'), ('Trail', 'aggregate(\'Trails\', \'count\', "id") > 0', 'kind')):
            container = QgsAttributeEditorContainer(title, form_root)
            container.setVisibilityExpression(QgsOptionalExpression(QgsExpression(condition)))
            container.addChildElement(QgsAttributeEditorField(field_name, parks_fields.indexOf(field_name), container))
            form_root.addChildElement(container)
        parks_layer.setEditFormConfig(form)
        # A map canvas writes its extent into the project on save, as QGIS Desktop's does. Frozen, it draws nothing: a drawing job it started as the event loop turned was deleted only as QGIS 4.2 exited, and QGIS crashed.
        canvas = QgsMapCanvas()
        canvas.freeze(True)
        canvas.setDestinationCrs(QgsCoordinateReferenceSystem('EPSG:3857'))
        canvas.setExtent(QgsRectangle(12890000, -3760000, 12900000, -3750000))
        project_file = home / 'Parks.qgz'
        # A variable whose name starts with quac_ is written on the root, and any other is not.
        QgsExpressionContextUtils.setProjectVariable(project, 'quac_site_name', 'Riverside Park')
        QgsExpressionContextUtils.setProjectVariable(project, 'site_code', 'RP-04')

        # 1. The option off.
        check(save(project, str(project_file)), 'the project saves with the option off')
        check(not (publish / 'Parks.stac.json').exists() and not (home / 'Parks.stac.json').exists(), 'nothing is written with the option off')
        check(iface.bar.messages == [], 'no message with the option off')

        from quac.desktop import read_mode

        fresh = iface.factories[0].createWidget(None)
        check(read_mode(project) == 'export' and fresh.export.isChecked() and not fresh.link.isChecked(), 'a project never set up exports, and the page shows it')
        fresh.close()
        for key, value in (('catalogue/write_on_save', False), ('catalogue/folder', 'publish')):
            earlier = QgsProject()
            earlier.writeEntry('quac', key, value)
            check(read_mode(earlier) == 'link', f'a project with {key} and no way to publish saved links its data')
            earlier.writeEntry('quac', 'catalogue/mode', 'export')
            check(read_mode(earlier) == 'export', f'and exports once it is chosen, with {key} saved')
            earlier.clear()

        # 2. The option on, with publish/ chosen.
        project.writeEntry('quac', 'catalogue/write_on_save', True)
        project.writeEntry('quac', 'catalogue/folder', 'publish')
        check(save(project), 'the project saves with the option on')
        written = files_under(publish)
        root_document = json.loads((publish / 'Parks.stac.json').read_text(encoding='utf-8'))
        print('      written:', ', '.join(sorted(name for name in written if name.startswith('Parks.stac'))))
        check(root_document['type'] == 'Catalog' and [link['title'] for link in root_document['links'] if link['rel'] == 'child'] == ['Recreation', 'Kinds', 'Streets', 'Parcels WMS'], 'the root links the Recreation group, Kinds, Streets and Parcels WMS; Base maps, left with no layer, is left out')
        collections = {}
        for name in written:
            if name.endswith('.json') and name.startswith('Parks.stac/'):
                document = json.loads((publish / name).read_text(encoding='utf-8'))
                if document['type'] == 'Collection':
                    collections[document['title']] = (name, document)
        check(sorted(collections) == ['Benches', 'Kinds', 'Parcels WMS', 'Parks', 'Playgrounds', 'Streets'], 'a Collection for each layer in the folder, for Streets and for Parcels WMS, none for Trails')
        streets_document = collections['Streets'][1]
        web_links = [link for link in streets_document['links'] if link['rel'] in ('wms', 'wmts', 'xyz')]
        check(web_links == [{'rel': 'xyz', 'href': 'https://tiles.example.test/{z}/{x}/{y}.png'}], f'Streets links its tile address: {web_links}')
        check('https://stac-extensions.github.io/web-map-links/v1.3.0/schema.json' in streets_document.get('stac_extensions', []), 'Streets lists the Web Map Links extension')
        check('data' not in streets_document['assets'] and streets_document.get('quac:editable') is False, 'Streets has no data asset and is not editable')
        parcels_document = collections['Parcels WMS'][1]
        wms_links = [link for link in parcels_document['links'] if link['rel'] in ('wms', 'wmts', 'xyz')]
        check([(link['rel'], link['href'], link.get('wms:layers')) for link in wms_links] == [('wms', 'https://maps.example.test/wms', ['parcels'])], f'Parcels WMS, which QGIS could not open, links its WMS address: {wms_links}')
        check('https://stac-extensions.github.io/web-map-links/v1.3.0/schema.json' in parcels_document.get('stac_extensions', []), 'Parcels WMS lists the Web Map Links extension')
        hrefs_resolve = True
        for name, document in collections.values():
            for key, asset in document['assets'].items():
                target = publish / posixpath.normpath(posixpath.join(posixpath.dirname(name), unquote(asset['href'])))
                hrefs_resolve = hrefs_resolve and target.is_file() and str(publish) in str(target.resolve())
        check(hrefs_resolve, 'every data and style href resolves to a file inside publish/')
        parks_name, parks_document = collections['Parks']
        check(parks_document['assets']['data']['href'] == '../../../../vector/parks.geojson', f"Parks's data href is relative to its document: {parks_document['assets']['data']['href']}")
        parks_status = parks.stat()
        parks_changed = datetime.fromtimestamp(parks_status.st_mtime, timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
        parks_data = parks_document['assets']['data']
        check((parks_data.get('file:size'), parks_data.get('updated')) == (parks_status.st_size, parks_changed), f"Parks's data carries its file's size and last change: {parks_data.get('file:size')}, {parks_data.get('updated')}")
        style = parks_document['assets'].get('default', {})
        check(style.get('roles') == ['style', 'default'] and style.get('type') == 'application/x-qgis-qml+xml', 'Parks has a QML style asset with the style and default roles')
        check(style.get('quac:categorised_field') == 'kind', f"Parks's categorised style names the field it classifies by: {style}")
        check(root_document.get('quac:variables') == {'quac_site_name': 'Riverside Park'}, f"the root holds the project's quac_ variables and no other: {root_document.get('quac:variables')}")
        view = root_document.get('quac:initial_view')
        print('      initial view:', view)
        # The canvas widens the extent to its own shape, so the view is checked to be around the extent's centre, 115.838, -31.936, in degrees.
        around_centre = isinstance(view, list) and len(view) == 4 and 115.7 < view[0] < 115.838 < view[2] < 116 and -32.1 < view[1] < -31.936 < view[3] < -31.8
        check(around_centre, "the root's initial view is the canvas's extent in WGS84")
        qml = (publish / 'Parks.stac' / 'styles' / f'{posixpath.basename(parks_name)[:-5]}.qml').read_text(encoding='utf-8')
        check('<renderer-v2' in qml and '<!DOCTYPE qgis' in qml, 'the QML is the style QGIS writes')
        check('ValueRelation' not in qml and str(work) not in qml, "the QML holds no form settings and no path of this computer")
        kind = next(column for column in parks_document['table:columns'] if column['name'] == 'kind')
        check(kind.get('quac:value_relation', {}).get('collection') == kinds_layer.id(), 'the Value Relation names Kinds')
        check({column['name']: column.get('type') for column in parks_document['table:columns']} == {'id': 'int', 'name': 'string', 'kind': 'string'}, 'each column has the type QGIS reports')
        name_column = next(column for column in parks_document['table:columns'] if column['name'] == 'name')
        check(name_column.get('quac:default') == {'kind': 'fixed', 'value': 'Unnamed park', 'on_update': False}, f"the name's default reaches the document: {name_column.get('quac:default')}")
        check(name_column.get('quac:visible_when') == ['"kind" = \'dog\''], f"the condition for showing the name reaches the document: {name_column.get('quac:visible_when')}")
        check(parks_document.get('quac:form_order') == ['id', 'name', 'kind'], f"the form's order reaches the document: {parks_document.get('quac:form_order')}")
        check('quac:visible_when' not in kind and 'Trails' not in json.dumps(parks_document), 'the condition reading Trails, which is left out, is not written')
        all_text = ''.join((publish / name).read_text(encoding='utf-8') for name in written if name.startswith('Parks.stac'))
        check(str(work) not in all_text and 'Parks.qgz' not in all_text, 'no document names a folder of this computer or the project file, which is outside publish/')
        check(not [name for name in written if name.endswith('.tmp')], 'no temporary file is left')
        check(len(iface.bar.messages) == 1, 'one message bar entry')
        print('      message:', iface.bar.messages[-1][1])
        check('Trails (its data file is outside the chosen folder)' in iface.bar.messages[-1][1], 'the warning names Trails and why it was left out')
        check('Parks (kind, its condition for showing it, from Trails)' in iface.bar.messages[-1][1], 'the warning names the condition left out with Trails')
        check('Parcels WMS' not in iface.bar.messages[-1][1] and 'could not open' not in iface.bar.messages[-1][1], 'the warning does not name Parcels WMS')

        # 3. A layer removed.
        before = files_under(publish)
        project.removeMapLayer(playgrounds_layer.id())
        # Saved from QGIS's prompt for unsaved changes on closing, the project is cleared before the event loop turns.
        check(project.write(), 'the project saves after Playgrounds is removed')
        project.clear()
        after = files_under(publish)
        removed = sorted(before - after)
        playgrounds_files = sorted(name for name in before if 'playgrounds_' in posixpath.basename(name).lower() and name.startswith('Parks.stac/'))
        check(removed == playgrounds_files and len(removed) == 2, f'closed as soon as it is saved, only the Playgrounds document and style are removed: {removed}')
        check('vector/playgrounds.geojson' in after, "Playgrounds's data file is kept")

        # 4. A layer whose data file is deleted.
        benches.unlink()
        check(project.read(str(project_file)), 'the project reads again with the benches file gone')
        check(not [loaded for loaded in project.mapLayers().values() if loaded.name() == 'Benches' and loaded.isValid()], 'QGIS could not open Benches')
        iface.bar.messages.clear()
        check(save(project), 'the project saves with Benches unopened')
        check(not [name for name in files_under(publish) if 'benches_' in name.lower()], "Benches's document and style are removed")
        print('      message:', iface.bar.messages[-1][1] if iface.bar.messages else None)
        check(bool(iface.bar.messages) and 'Benches (QGIS could not open its data)' in iface.bar.messages[-1][1] and 'fix its data source in QGIS and save again' in iface.bar.messages[-1][1], 'the warning names Benches and says to fix its data source')

        # The settings page.
        page = iface.factories[0].createWidget(None)
        check(page.write_on_save.isChecked() and Path(page.folder.filePath()).resolve() == publish.resolve(), 'the page shows the option on and publish/ chosen')
        check(page.root_file.text() == 'Parks.stac.json, with the other documents in Parks.stac/', f'the page names the root file and the folder beside it: {page.root_file.text()}')
        check('Writes on each save.' in page.status.text() and 'Last changed today at ' in page.status.text() and page.open_folder.isEnabled(), f'the page says it writes on each save, and when the catalogue last changed: {page.status.text()}')
        check(page.link_settings.isVisibleTo(page) and not page.export_settings.isVisibleTo(page), "while linking, the page shows linking's settings and hides the export's")
        check('Publish this project' in page.purpose.text() and 'href="https://stacspec.org/"' in page.purpose.text(), 'the page says what QUAC does, with a link to what STAC is')
        check(page.about.text().startswith(f"QUAC {read_metadata()['version']}") and 'href="https://github.com/vectoriahq/quac/issues"' in page.about.text(), f'the page gives the version and where to report a problem: {page.about.text()}')
        check('href="https://vectoria.com.au"' in page.maker.text(), 'the page says who made it, with a link')
        margins = page.layout().contentsMargins()
        check(min(margins.left(), margins.top(), margins.right(), margins.bottom()) >= 12, 'the page keeps 12 pixels from the edges of the scroll area QGIS puts it in')
        check((page.how_box.title(), page.where_box.title()) == ('How to publish', 'Where') and page.link.parent() is page.how_box and page.folder.parent() is page.where_box, 'How to publish and Where are each in a box, as on QGIS\'s own pages')
        page.write_on_save.setChecked(False)
        check('Writes when you ask.' in page.status.text(), f'with writing on save off, the status line says it writes when asked: {page.status.text()}')
        page.write_on_save.setChecked(True)
        check(not page.open_in.isEnabled() and 'web address' in page.open_in.toolTip() and page.viewer_link(page._viewer) is None, f'without a web address the viewer button is off and says why: {page.open_in.toolTip()}')
        check(page.web_address.placeholderText().startswith('Optional.') and 'without it' in page.web_address.toolTip(), f'the web address says it is optional, and its tooltip what it is for: {page.web_address.toolTip()}')
        page.web_address.setText('example.test/parks')
        check(not page.open_in.isEnabled(), 'an address without http or https leaves the viewer button off')
        page.web_address.setText('https://parks-catalogue.s3.amazonaws.com/catalogues/parks/')
        from quac.viewers import find_viewer

        stac_browser = find_viewer('stac-browser')
        check(page.open_in.isEnabled() and page.open_in.text() == 'Open in STAC Browser', f'with a web address the button opens the catalogue in STAC Browser: {page.open_in.text()}')
        check(page.catalogue_address() == 'https://parks-catalogue.s3.amazonaws.com/catalogues/parks/Parks.stac.json', f'the catalogue is the root under the web address: {page.catalogue_address()}')
        check(page.viewer_link(stac_browser) == 'https://browser.moregeo.it/external/parks-catalogue.s3.amazonaws.com/catalogues/parks/Parks.stac.json', f'the STAC Browser link opens it as an external catalogue: {page.viewer_link(stac_browser)}')
        check([action.text() for action in page.viewer_menu.actions() if not action.isSeparator()] == ['Open in STAC Browser', "Copy the catalogue's address"], 'the menu lists the viewers and copying the address')
        page.copy_address.trigger()
        check(QgsApplication.clipboard().text() == page.catalogue_address(), 'Copy the catalogue\'s address puts it on the clipboard')
        page.web_address.setCursorPosition(0)
        show_whole(page)
        if screenshot:
            image = page.grab()
            print(f'      device pixel ratio {image.devicePixelRatio()}, {image.width()} x {image.height()} pixels')
            check(image.save(screenshot), f'the page is saved as {screenshot}')
            page.viewer_menu.popup(page.open_in.mapToGlobal(page.open_in.rect().bottomLeft()))
            app.processEvents()
            check(page.viewer_menu.grab().save(str(Path(screenshot).with_name(f'{Path(screenshot).stem}-viewers.png'))), 'the viewer menu is saved beside it')
            page.viewer_menu.hide()
        from quac.copy_data import GEOPARQUET, writable_formats

        page.export.setChecked(True)
        check(page.root_file.text() == 'Parks.stac/catalog.json, with a folder for each layer beside it', f'while exporting, the page names the root file in its folder: {page.root_file.text()}')
        check(page.catalogue_address() == 'https://parks-catalogue.s3.amazonaws.com/catalogues/parks/Parks.stac/catalog.json', f'and the catalogue is that root under the web address: {page.catalogue_address()}')
        for box in (*page._format_boxes.values(), page.pmtiles):
            box.setChecked(False)
        check(page.format_note.isVisibleTo(page) and page.format_note.text() == 'Tick a format to export.', f'with no format ticked, the page says to tick one: {page.format_note.text()}')
        page.flatgeobuf.setChecked(True)
        check(not page.format_note.isVisibleTo(page), f'with FlatGeobuf alone, the format note says nothing: {page.format_note.text()}')
        page.flatgeobuf.setChecked(False)
        page.csv.setChecked(True)
        check(page.format_note.text().startswith("No format holds the vector layers' data."), f'with CSV alone, the page says no format holds the data: {page.format_note.text()}')
        if GEOPARQUET in writable_formats():
            page.geoparquet.setChecked(True)
            check(not page.format_note.isVisibleTo(page), 'with GeoParquet ticked, the format note says nothing more')
            check_suggestions(page, project, screenshot)
        page.link.setChecked(True)
        check(not page.format_note.isVisibleTo(page) and not page.portolan_mark.isVisibleTo(page) and not page.upload.isVisibleTo(page), 'while linking, the format note, the Portolan mark and the upload are hidden')
        check(page.suggestions_box.isVisibleTo(page), 'and the suggestions stay, as they are about the metadata whichever way the project publishes')
        page.folder.setFilePath(str(home))
        page.apply()
        check(project.readEntry('quac', 'catalogue/folder', 'x')[0] == '', "choosing the project's own folder saves an empty folder setting")
        check(project.readEntry('quac', 'catalogue/web_address', '')[0] == 'https://parks-catalogue.s3.amazonaws.com/catalogues/parks/', 'the web address is saved in the project')
        page.close()

        unsaved_project = home / 'unsaved'
        project.clear()
        unsaved = iface.factories[0].createWidget(None)
        check(not unsaved.write_on_save.isEnabled() and not unsaved.folder.isEnabled() and not unsaved.not_saved.isHidden() and unsaved.status_panel.isHidden(), 'for a project not saved as a file the controls are off and the page says to save it first in place of the status line')
        if screenshot:
            show_whole(unsaved)
            check(unsaved.grab().save(str(Path(screenshot).with_name(f'{Path(screenshot).stem}-unsaved.png'))), 'the page for a project not saved as a file is saved beside it')
        unsaved.close()
        iface.bar.messages.clear()
        check(not write_now.isEnabled() and 'Save the project as a .qgz or .qgs file first' in write_now.toolTip(), 'for a project not saved as a file the menu action is off and says to save it first')
        plugin.write_now()
        check([text for _title, text, _level in iface.bar.messages] == ['Save the project as a .qgz or .qgs file first, then write its STAC catalogue.'], 'asked directly, a project not saved as a file is told to save it first')
        check(not unsaved_project.exists(), 'nothing is written for a project not saved as a file')

        # 5. Project ▸ Write STAC, with the option off.
        check(project.read(str(project_file)), 'the project reads again')
        check(write_now.isEnabled() and write_now.toolTip() == 'Write STAC', 'the menu action is on once the project is saved as a file')
        project.writeEntry('quac', 'catalogue/write_on_save', False)
        project.writeEntry('quac', 'catalogue/folder', 'publish')
        check(save(project), 'the project saves with the option off and publish/ chosen')
        shutil.rmtree(publish / 'Parks.stac')
        (publish / 'Parks.stac.json').unlink()
        iface.bar.messages.clear()
        check(not project.isDirty(), 'the project has no unsaved changes')
        write_now.trigger()
        print('      message:', iface.bar.messages[-1][1] if iface.bar.messages else None)
        check((publish / 'Parks.stac.json').is_file() and (publish / 'Parks.stac').is_dir(), 'the menu action writes the catalogue with the option off')
        check(len(iface.bar.messages) == 1 and iface.bar.messages[0][1].startswith('Wrote the STAC catalogue Parks.stac.json.') and 'as last saved' not in iface.bar.messages[0][1], 'the menu action gives the message a save gives, with no note on unsaved changes')
        saved_files = files_under(publish)

        project.removeMapLayer(next(loaded.id() for loaded in project.mapLayers().values() if loaded.name() == 'Kinds'))
        # QGIS Desktop marks the project changed when a layer is removed; a project on its own does not.
        project.setDirty(True)
        check(project.isDirty(), 'removing Kinds leaves the project with unsaved changes')
        iface.bar.messages.clear()
        write_now.trigger()
        print('      message:', iface.bar.messages[-1][1] if iface.bar.messages else None)
        check(files_under(publish) == saved_files, 'with unsaved changes, the menu action writes the project as last saved: Kinds is still written')
        check(len(iface.bar.messages) == 1 and iface.bar.messages[0][1].endswith('It follows the project as last saved. To include your unsaved changes, save the project.'), 'the message says the catalogue follows the project as last saved, and to save to include the changes')
        check(project.isDirty() and not [loaded for loaded in project.mapLayers().values() if loaded.name() == 'Kinds'], 'the project on screen keeps its unsaved changes')

        # 6. The Processing algorithm, on two project files one after the other, as batch mode runs them.
        batch = work / 'Batch'
        sites = write(batch / 'data' / 'sites.geojson', points([{'id': 1, 'name': 'Site A'}]))
        wells = write(batch / 'data' / 'wells.geojson', points([{'id': 1, 'name': 'Well 1'}]))
        elsewhere = write(work / 'Elsewhere' / 'roads.geojson', points([{'id': 1, 'name': 'Main road'}]))
        save_apart(batch / 'Alpha.qgz', [(sites, 'Sites')], mode='link')
        save_apart(batch / 'Beta.qgs', [(wells, 'Wells'), (elsewhere, 'Roads')], folder_setting='not-made')
        (batch / 'Broken.qgz').write_bytes(b'not a project')
        on_screen = (project.fileName(), sorted(project.mapLayers()), project.isDirty())
        alpha_feedback, beta_feedback = Feedback(), Feedback()
        alpha = processing.run('quac:writequaccatalogue', {'PROJECT': str(batch / 'Alpha.qgz')}, feedback=alpha_feedback)
        beta = processing.run('quac:writequaccatalogue', {'PROJECT': str(batch / 'Beta.qgs'), 'FOLDER': str(batch)}, feedback=beta_feedback)
        print('      results:', alpha, beta)
        print('      warning:', beta_feedback.warnings)
        batch_files = files_under(batch)
        check(alpha == {'ROOT_FILE': str(batch.resolve() / 'Alpha.stac.json'), 'LAYERS_WRITTEN': 1, 'LAYERS_LEFT_OUT': 0, 'LAYERS_COPIED': 0, 'LAYERS_UNCHANGED': 0, 'FILES_UPLOADED': 0, 'FILES_REMOVED': 0}, "Alpha, with no folder given, writes into its own folder, and gives the root file's path and the counts")
        check(beta == {'ROOT_FILE': str(batch.resolve() / 'Beta.stac.json'), 'LAYERS_WRITTEN': 1, 'LAYERS_LEFT_OUT': 1, 'LAYERS_COPIED': 0, 'LAYERS_UNCHANGED': 0, 'FILES_UPLOADED': 0, 'FILES_REMOVED': 0}, 'Beta, with the folder given, writes there rather than its own setting, and counts Roads left out')
        for stem, title in (('Alpha', 'Sites'), ('Beta', 'Wells')):
            names = sorted(name for name in batch_files if name.startswith(f'{stem}.stac'))
            documents = [json.loads((batch / name).read_text(encoding='utf-8')) for name in names if name.endswith('.json')]
            check(f'{stem}.stac.json' in names and all(name == f'{stem}.stac.json' or name.startswith(f'{stem}.stac/') for name in names), f'{stem} writes {stem}.stac.json and its own {stem}.stac/: {names}')
            check([document['title'] for document in documents if document['type'] == 'Collection'] == [title], f'{stem} holds its own layer, {title}, only')
        print('      infos:', alpha_feedback.infos)
        check('Wrote the STAC catalogue Alpha.stac.json.' in alpha_feedback.infos and alpha_feedback.warnings == [], 'Alpha reports what it wrote')
        check(len(beta_feedback.warnings) == 1 and 'Roads (its data file is outside the chosen folder)' in beta_feedback.warnings[0] and 'move its data file into the chosen folder' in beta_feedback.warnings[0], 'Beta warns that Roads was left out, with the message bar\'s reason and next step')
        check((project.fileName(), sorted(project.mapLayers()), project.isDirty()) == on_screen and QgsProject.instance() is project, 'the project on screen is untouched')
        broken_error = ''
        try:
            processing.run('quac:writequaccatalogue', {'PROJECT': str(batch / 'Broken.qgz')}, feedback=Feedback())
        except QgsProcessingException as error:
            broken_error = str(error)
        print('      error:', broken_error)
        check('Broken.qgz could not be read' in broken_error, 'a file QGIS cannot read as a project gives a clear error')
        check(files_under(batch) == batch_files, 'and writes no file')
        missing_error = ''
        try:
            processing.run('quac:writequaccatalogue', {'PROJECT': str(batch / 'Beta.qgs')}, feedback=Feedback())
        except QgsProcessingException as error:
            missing_error = str(error)
        check('its folder does not exist' in missing_error and 'not-made' in missing_error, f"Beta, with no folder given, names its own chosen folder, which does not exist: {missing_error}")

        # 7. A GeoPackage layer, in a project of its own.
        check_field_facts(work / 'Sites Project')
        check_time_spans(work / 'Time Span Project')

        # 8. A project that copies the data of a layer outside its folder.
        check_export(work / 'Export Project', processing, iface, plugin, write_now)
        check(project.read(str(project_file)), 'the Parks project reads again after the export')
        check_sorted_table(work / 'Visits Project', processing)
        check(project.read(str(project_file)), 'the Parks project reads again after the Visits export')
        check_publish_author(work / 'Author Project', processing, iface, screenshot)
        check(project.read(str(project_file)), 'the Parks project reads again after the author export')
        check_key_lookups(work / 'Pipes Project', processing, iface, screenshot)
        check(project.read(str(project_file)), 'the Parks project reads again after the Pipes export')
        check_style_images(work / 'Style Images Project', processing)
        check(project.read(str(project_file)), 'the Parks project reads again after the style images export')
        check_raster_compression(work / 'Rasters Project', processing, iface, screenshot)
        check(project.read(str(project_file)), 'the Parks project reads again after the rasters export')

        # 9. An export uploaded to a bucket on an S3 emulator.
        endpoint = os.environ.get('QUAC_S3_ENDPOINT')
        if endpoint:
            check_upload(work / 'Upload Project', processing, iface, plugin, write_now, endpoint, screenshot)
            check(project.read(str(project_file)), 'the Parks project reads again after the upload')
        else:
            print('      no QUAC_S3_ENDPOINT: the upload is not checked')

        # 10. Opening the catalogue in a viewer, from buckets on the S3 emulator.
        if endpoint:
            check_viewer(work / 'Viewer Project', iface, endpoint, screenshot)
            check(project.read(str(project_file)), 'the Parks project reads again after opening a viewer')
        else:
            print('      no QUAC_S3_ENDPOINT: opening the catalogue in a viewer is not checked')

        # 11. After unload.
        project.writeEntry('quac', 'catalogue/write_on_save', True)
        plugin.unload()
        check(iface.factories == [], 'unload unregisters the page')
        check([action.text() for action in iface.project_menu.actions()] == ['Save', 'Save As…', 'Close'], 'unload takes Write STAC out of the Project menu')
        check(QgsApplication.processingRegistry().providerById('quac') is None, 'unload removes the QUAC Processing provider')
        shutil.rmtree(publish / 'Parks.stac')
        (publish / 'Parks.stac.json').unlink()
        check(save(project), 'the project saves after unload')
        check(not (publish / 'Parks.stac.json').exists(), 'nothing is written after unload')
    finally:
        QgsProject.instance().clear()
        app.exitQgis()
        shutil.rmtree(work, ignore_errors=True)
    print(f'{len(FAILURES)} failed' if FAILURES else 'all passed')
    return 1 if FAILURES else 0


if __name__ == '__main__':
    if sys.argv[1:2] == ['--unattended']:
        sys.exit(unattended(sys.argv[2], sys.argv[3]))
    sys.exit(main())
