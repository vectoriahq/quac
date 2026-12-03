"""
The thumbnail an export writes for each layer with geometry and each raster
layer it copies: a small PNG of the layer drawn in its current QGIS style,
with no basemap, as a Collection-level asset with the `thumbnail` role and
the `image/png` media type, as Portolan asks of every Collection
(PORTO-CORE-067, PORTO-CORE-027, PORTO-CORE-026). A table with no geometry
gets none.

How it is drawn (`render_thumbnail`):

- Its long edge is `LONG_EDGE` pixels, and its short edge follows the shape
  of the layer's extent, no shorter than `SHORTEST_EDGE` pixels, so a long,
  thin layer is not drawn as a sliver. STAC Browser shows a thumbnail small,
  in a list, and a few hundred pixels is plenty for that.
- It shows the layer's own extent, in the project's coordinate system, with
  a margin of `MARGIN` of its width and height on each side, so a symbol at
  the edge is not cut off. A layer of one point is drawn over 200 metres
  around it.
- It draws the layer whatever the layer's scale range, so a layer whose
  scale-dependent visibility hides it at that extent still shows its
  features. It draws a copy of the layer with its scale range off, so the
  project's layer is left as it is. The scale ranges inside its style, such
  as a rule's or its labels', apply as they are.
- Its background is plain: the project's background colour, white unless the
  project sets another, as QGIS draws the map canvas. A layer drawn over a
  transparent background in dark colours would vanish in a viewer with a
  dark theme.
- It is drawn by QGIS's map renderer onto an image, with no window
  (`QgsMapRendererCustomPainterJob`), so the Processing algorithm draws one
  as the menu does. The same layer in the same style gives the same bytes,
  so an export with nothing changed leaves the file as it is, and the upload
  sends it once.

`draws_thumbnail` and `place_thumbnail` have no QGIS module, so their tests
run anywhere; QGIS is imported only inside `render_thumbnail`.
"""

from __future__ import annotations

import hashlib
import posixpath
from typing import Any, Optional, Sequence

from .quac_server.model.qgs_project import LayerEntry
from .quac_server.model.stac_href import encode_asset_path
from .quac_server.model.stac_size_and_count import FILE_EXTENSION, FILE_SIZE_FIELD

# The thumbnail's file name in its Collection's folder, as Portolan's core.md § Single-File Collections names it.
THUMBNAIL_FILE_NAME = 'thumbnail.png'
THUMBNAIL_ROLE = 'thumbnail'
THUMBNAIL_MEDIA_TYPE = 'image/png'
THUMBNAIL_ASSET_KEY = 'thumbnail'
THUMBNAIL_TITLE = 'Thumbnail'

LONG_EDGE = 256
SHORTEST_EDGE = 64
MARGIN = 0.05
# Half the width of the area drawn around a layer of one point, in metres.
_POINT_REACH = 100
_DPI = 96

_FILE_CHECKSUM_FIELD = 'file:checksum'


def draws_thumbnail(layers: Sequence[Optional[LayerEntry]]) -> bool:
    """Whether a Collection made from `layers` gets a thumbnail: each is a raster layer, or a vector layer with geometry."""
    return bool(layers) and all(
        layer is not None and (layer.type == 'raster' or (layer.type == 'vector' and layer.wkb_type != 'NoGeometry'))
        for layer in layers
    )


def place_thumbnail(collection: dict[str, Any], document_path: str, thumbnail_path: str, png: bytes) -> None:
    """
    Gives the Collection written at `document_path` the thumbnail written at
    `thumbnail_path`, both relative to the chosen folder: an asset keyed
    `thumbnail`, with its size and checksum, the file's SHA-256 as a multihash,
    as the export's copies give theirs.
    """
    title = collection.get('title') or collection['id']
    collection.setdefault('assets', {})[THUMBNAIL_ASSET_KEY] = {
        'href': encode_asset_path(posixpath.relpath(thumbnail_path, posixpath.dirname(document_path))),
        'type': THUMBNAIL_MEDIA_TYPE,
        'title': THUMBNAIL_TITLE,
        'description': f'{title}, drawn in its QGIS style with no basemap.',
        'roles': [THUMBNAIL_ROLE],
        FILE_SIZE_FIELD: len(png),
        _FILE_CHECKSUM_FIELD: '1220' + hashlib.sha256(png).hexdigest(),
    }
    extensions = collection.setdefault('stac_extensions', [])
    if FILE_EXTENSION not in extensions:
        extensions.append(FILE_EXTENSION)


def output_size(width: float, height: float) -> tuple[int, int]:
    """The thumbnail's size in pixels for an extent of `width` by `height`: `LONG_EDGE` on its long edge, the other edge in proportion, no shorter than `SHORTEST_EDGE`."""
    if width <= 0 and height <= 0:
        return LONG_EDGE, LONG_EDGE
    if width >= height:
        return LONG_EDGE, max(SHORTEST_EDGE, round(LONG_EDGE * height / width))
    return max(SHORTEST_EDGE, round(LONG_EDGE * width / height)), LONG_EDGE


def render_thumbnail(project: Any, layer_ids: Sequence[str]) -> Optional[bytes]:
    """
    The PNG of the layers of `project` in `layer_ids`, drawn together in their
    current styles over their combined extent, as the module says; None where
    none of them is valid and drawn on a map, or none has an extent.
    """
    from qgis.core import Qgis, QgsExpressionContext, QgsExpressionContextUtils, QgsMapLayer, QgsMapRendererCustomPainterJob, QgsMapSettings, QgsRectangle, QgsUnitTypes
    from qgis.PyQt.QtCore import QBuffer, QByteArray, QIODevice, QSize
    from qgis.PyQt.QtGui import QColor, QImage, QPainter

    raster = getattr(getattr(Qgis, 'LayerType', None), 'Raster', None) or QgsMapLayer.RasterLayer
    layers = [project.mapLayer(layer_id) for layer_id in layer_ids]
    layers = [layer for layer in layers if layer is not None and layer.isValid() and (layer.type() == raster or layer.isSpatial())]
    if not layers:
        return None
    crs = project.crs() if project.crs().isValid() else layers[0].crs()
    settings = QgsMapSettings()
    settings.setDestinationCrs(crs)
    settings.setTransformContext(project.transformContext())
    boxes = []
    for layer in layers:
        box = settings.layerExtentToOutputExtent(layer, layer.extent())
        if not box.isNull() and all(value == value and abs(value) != float('inf') for value in (box.xMinimum(), box.yMinimum(), box.xMaximum(), box.yMaximum())):
            boxes.append(box)
    if not boxes:
        return None
    x_min, y_min = min(box.xMinimum() for box in boxes), min(box.yMinimum() for box in boxes)
    x_max, y_max = max(box.xMaximum() for box in boxes), max(box.yMaximum() for box in boxes)
    if x_max - x_min <= 0 and y_max - y_min <= 0:
        reach = _POINT_REACH * QgsUnitTypes.fromUnitToUnitFactor(Qgis.DistanceUnit.Meters, crs.mapUnits())
        x_min, y_min, x_max, y_max = x_min - reach, y_min - reach, x_max + reach, y_max + reach
    width, height = x_max - x_min, y_max - y_min
    columns, rows = output_size(width, height)
    # The extent drawn has the image's shape, around the layers' centre, so one with no height, such as points in a row, is drawn too.
    per_pixel = max(width / columns, height / rows) * (1 + 2 * MARGIN)
    x_centre, y_centre = (x_min + x_max) / 2, (y_min + y_max) / 2
    x_reach, y_reach = per_pixel * columns / 2, per_pixel * rows / 2

    background = QColor(project.backgroundColor())
    background.setAlpha(255)
    drawn = [layer.clone() for layer in layers]
    for copy in drawn:
        copy.setScaleBasedVisibility(False)
    settings.setLayers(drawn)
    settings.setExtent(QgsRectangle(x_centre - x_reach, y_centre - y_reach, x_centre + x_reach, y_centre + y_reach))
    settings.setOutputSize(QSize(columns, rows))
    settings.setOutputDpi(_DPI)
    settings.setBackgroundColor(background)
    context = QgsExpressionContext()
    context.appendScope(QgsExpressionContextUtils.globalScope())
    context.appendScope(QgsExpressionContextUtils.projectScope(project))
    context.appendScope(QgsExpressionContextUtils.mapSettingsScope(settings))
    settings.setExpressionContext(context)

    image = QImage(QSize(columns, rows), getattr(QImage, 'Format_RGB32', None) or QImage.Format.Format_RGB32)
    image.fill(background)
    painter = QPainter(image)
    try:
        job = QgsMapRendererCustomPainterJob(settings, painter)
        job.renderSynchronously()
    finally:
        painter.end()
    data = QByteArray()
    buffer = QBuffer(data)
    buffer.open(getattr(QIODevice, 'WriteOnly', None) or QIODevice.OpenModeFlag.WriteOnly)
    saved = image.save(buffer, 'PNG')
    buffer.close()
    return bytes(data) if saved else None
