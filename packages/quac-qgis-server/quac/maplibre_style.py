"""
A MapLibre GL style (style spec v8) for a layer's PMTiles copy, translated
from the layer's QGIS style, which Portolan asks of a collection with PMTiles
(PORTO-FMT-015: "For PMTiles the style is a MapLibre GL style file (MapLibre
GL style spec v8) in a `styles/` subdirectory, with media type
`application/vnd.mapbox.style+json`, a complete, self-contained JSON loadable
directly by MapLibre GL JS.").

The style is written in the `styles/` folder of the layer's Collection, as
`<the PMTiles copy's name>.maplibre.json` (`style_path`), beside the layer's
QML style. As Portolan's convention has it, it sets `version` 8, a `name`,
the layer's title, one source, `data`, whose `url` is the PMTiles copy's path
from the style's folder after `pmtiles://`,
`pmtiles://../<the PMTiles copy's name>.pmtiles`, and
gives each layer that source and the copy's one tile layer, the layer id
(`copy_layer_name`), as its `source-layer`. It names no glyphs, sprite or
other file, so it is drawn from the style and the PMTiles copy alone.

What it translates, read from the layer through PyQGIS (`translate`):

- A single symbol, categorised or graduated renderer, the categories and
  ranges by a field of the layer rather than an expression. A categorised
  style is a `match` on the field, its "all other values" category, the one
  with an empty value, the `match`'s default, as QGIS draws it for every value
  no other category names and for no value. A graduated style is a `case` over
  its ranges in their order, each from its lower to its upper value, both
  included, the first range holding a value drawing it, as QGIS draws one. A
  category or range not ticked to be drawn is left out by the layer's
  `filter`, and so is a feature no category or range draws.
- In each symbol, each simple marker, as a `circle`; each simple line, as a
  `line`; and each simple fill, as a `fill` for its inside and a `line` for
  its outline, in the order QGIS draws them, the first underneath. A symbol
  layer that is switched off is left out.
- Colours, sizes and widths. A size is converted to MapLibre's pixels, which
  are CSS pixels, a ninety-sixth of an inch: a millimetre is 96/25.4 pixels,
  about 3.78, a point 96/72, an inch 96, and a pixel one. A width of 0, which
  QGIS draws as a line one pixel wide, is one pixel. A circle is drawn as QGIS
  draws a simple marker: its size is the diameter of the middle of its
  outline, so its `circle-radius` is half the size less the outline's width,
  and its `circle-stroke-width` is the outline's width, which MapLibre draws
  outside the radius.
- A line's dashes, as QGIS's own styles of pen give them in multiples of the
  line's width, which `line-dasharray` takes, and the shape of its ends and
  corners.
- Opacity: a colour's own and the symbol's are multiplied into the colour,
  written `rgba(...)`, and the layer's is each layer's `*-opacity`.

A style it cannot translate is drawn plainly (`plain_translation`): its
geometry in one colour, `PLAIN_COLOUR`, and the reason is the translation's
`plain`, which `drawn_plainly` gives for each layer of a project without
writing anything. Such a style is one drawn by another renderer, such as a
rule-based one, or whose classes are worked out by an expression; one with
another kind of symbol layer, such as an SVG or font marker, a pattern fill or
a line of markers; one with a size in map units or a percentage, an offset, a
custom dash pattern or a setting worked out by an expression; or one whose
classes are built from different kinds of symbol layer, or draw a line's ends
or dashes differently, which a MapLibre layer draws the same for every
feature. A draw effect, such as a drop shadow, is left out.

Writing the style (`style_path`, `style_document`, `style_file`,
`plain_translation`) needs no QGIS module, so `publish.py`, whose tests run
anywhere, uses it; reading a layer's style imports QGIS's own when it runs.
"""

from __future__ import annotations

import json
import math
import posixpath
from dataclasses import dataclass
from typing import Any, Optional

from .quac_server.model.stac_href import encode_asset_path

# The suffix of a MapLibre style's file name, which no QML style's file name, ending `.qml`, has.
STYLE_SUFFIX = '.maplibre.json'
# The one colour a style that cannot be translated draws its geometry in.
PLAIN_COLOUR = '#3f6fb5'

# MapLibre's pixels for one of each QGIS unit, by the name `QgsUnitTypes.encodeUnit` gives it. A unit not here, such as map units, has no size in pixels.
_PIXELS = {'Pixel': 1.0, 'MM': 96 / 25.4, 'Point': 96 / 72, 'Inch': 96.0}
# Qt's pen styles as `line-dasharray`, in multiples of the line's width, as Qt draws them; None is a solid line. `Qt.PenStyle` by value.
_NO_PEN = 0
_DASHES: dict[int, Optional[list[float]]] = {1: None, 2: [4, 2], 3: [1, 2], 4: [4, 2, 1, 2], 5: [4, 2, 1, 2, 1, 2]}
# `Qt.PenCapStyle` and `Qt.PenJoinStyle` by value, as `line-cap` and `line-join`.
_CAPS = {0x00: 'butt', 0x10: 'square', 0x20: 'round'}
_JOINS = {0x00: 'miter', 0x40: 'bevel', 0x80: 'round', 0x100: 'miter'}
# `Qt.BrushStyle` by value: no fill, and a solid one.
_NO_BRUSH, _SOLID_BRUSH = 0, 1
# Properties a MapLibre layer draws the same for every feature in the versions of MapLibre GL JS that viewers use, so classes must agree on them.
_SAME_FOR_EVERY_FEATURE = ('line-cap', 'line-dasharray')
# Why a renderer other than a single symbol, categorised or graduated one is drawn plainly, by its type.
_RENDERERS = {
    'RuleRenderer': 'its style is rule-based',
    'pointDisplacement': 'its style moves points that overlap apart',
    'pointCluster': 'its style draws points that overlap as clusters',
    'heatmapRenderer': 'its style is a heatmap',
    'invertedPolygonRenderer': 'its style draws the area outside its polygons',
    'nullSymbol': 'its style draws no symbols',
    '25dRenderer': 'its style is 2.5D',
    'embeddedSymbol': 'its style draws the symbols its data holds',
}
# Why a kind of symbol layer is drawn plainly, by `QgsSymbolLayer.layerType`.
_SYMBOL_LAYERS = {
    'SvgMarker': 'it has an SVG marker',
    'FontMarker': 'it has a font marker',
    'RasterMarker': 'it has an image marker',
    'EllipseMarker': 'it has an ellipse marker',
    'FilledMarker': 'it has a filled marker',
    'VectorField': 'it has a vector field marker',
    'MarkerLine': 'it has a line of markers',
    'HashLine': 'it has a hashed line',
    'ArrowLine': 'it has an arrow',
    'InterpolatedLine': 'it has an interpolated line',
    'Lineburst': 'it has a lineburst',
    'RasterLine': 'it has a line drawn from an image',
    'GeometryGenerator': 'it has a geometry generator',
    'GradientFill': 'it has a gradient fill',
    'ShapeburstFill': 'it has a shapeburst fill',
    'SVGFill': 'it has an SVG fill',
    'LinePatternFill': 'it has a line pattern fill',
    'PointPatternFill': 'it has a point pattern fill',
    'RandomMarkerFill': 'it has a random marker fill',
    'RasterFill': 'it has an image fill',
    'CentroidFill': 'it has a centroid fill',
}


@dataclass(frozen=True)
class Translation:
    """
    A layer's QGIS style as MapLibre layers, each less its `id`, `source` and
    `source-layer`, which `style_document` gives it, the first drawn
    underneath; and, where the style could not be translated and these draw it
    plainly, why, as a phrase such as `its style is rule-based`.
    """

    layers: tuple[dict[str, Any], ...]
    plain: Optional[str] = None


class Untranslatable(Exception):
    """A style that cannot be translated; its message says why, as `Translation.plain` does."""


def style_path(pmtiles_path: str) -> str:
    """
    Where the MapLibre style for a PMTiles copy goes, relative to the chosen
    folder, given the copy's: `styles/<the copy's name>.maplibre.json` in the
    copy's own folder, its Collection's.
    """
    folder, name = posixpath.split(pmtiles_path)
    if name.lower().endswith('.pmtiles'):
        name = name[:-len('.pmtiles')]
    return posixpath.join(folder, 'styles', f'{name}{STYLE_SUFFIX}')


def style_document(translation: Translation, name: str, pmtiles_url: str, source_layer: str) -> dict[str, Any]:
    """The MapLibre style: `version` 8, its `name`, the PMTiles source `data` at `pmtiles_url`, and each layer drawing `source_layer` from it."""
    layers = []
    for index, layer in enumerate(translation.layers):
        layer_id = source_layer if len(translation.layers) == 1 else f'{source_layer}-{index + 1}'
        layers.append({'id': layer_id, 'type': layer['type'], 'source': 'data', 'source-layer': source_layer, **{key: value for key, value in layer.items() if key != 'type'}})
    return {
        'version': 8,
        'name': name,
        'sources': {'data': {'type': 'vector', 'url': pmtiles_url}},
        'layers': layers,
    }


def style_file(pmtiles_path: str, name: str, source_layer: str, translation: Translation) -> tuple[str, bytes]:
    """
    The MapLibre style file for a PMTiles copy, by its path relative to the
    chosen folder (`style_path`), and its bytes: the PMTiles copy at
    `pmtiles_path`, relative to the chosen folder too, is named by its path
    from the style's folder.
    """
    path = style_path(pmtiles_path)
    url = f'pmtiles://{encode_asset_path(posixpath.relpath(pmtiles_path, posixpath.dirname(path)))}'
    document = style_document(translation, name, url, source_layer)
    return path, (json.dumps(document, ensure_ascii=False, indent=2) + '\n').encode('utf-8')


def plain_translation(geometry: str, reason: str) -> Translation:
    """
    The plain style for a geometry, `point`, `line` or `polygon`: points as
    circles, lines and polygons' outlines one pixel wide, and polygons filled
    with the colour at 40% opacity, all in `PLAIN_COLOUR`.
    """
    if geometry == 'point':
        layers: tuple[dict[str, Any], ...] = ({'type': 'circle', 'paint': {'circle-radius': 4, 'circle-color': PLAIN_COLOUR, 'circle-stroke-width': 1, 'circle-stroke-color': '#ffffff'}},)
    elif geometry == 'line':
        layers = ({'type': 'line', 'paint': {'line-color': PLAIN_COLOUR, 'line-width': 1.5}},)
    else:
        layers = ({'type': 'fill', 'paint': {'fill-color': PLAIN_COLOUR, 'fill-opacity': 0.4}}, {'type': 'line', 'paint': {'line-color': PLAIN_COLOUR, 'line-width': 1}})
    return Translation(layers, reason)


def geometry_of_wkb_type(wkb_type: Optional[str]) -> str:
    """`point`, `line` or `polygon`, from the geometry type a project file gives a layer, such as `MultiLineString`; `polygon` where it names none of them."""
    name = (wkb_type or '').lower()
    if 'point' in name:
        return 'point'
    if 'line' in name or ('curve' in name and 'polygon' not in name):
        return 'line'
    return 'polygon'


def translations(project: Any) -> dict[str, Translation]:
    """Each vector layer of a QGIS project with geometry that QGIS opened, by layer id, translated (`translate`)."""
    return {layer_id: translate(layer) for layer_id, layer in project.mapLayers().items() if _drawn(layer)}


def drawn_plainly(project: Any) -> dict[str, str]:
    """Each vector layer of a QGIS project with geometry whose style cannot be translated, by layer id, with why: those a PMTiles copy would draw plainly."""
    return {layer_id: translation.plain for layer_id, translation in translations(project).items() if translation.plain is not None}


def translate(layer: Any) -> Translation:
    """A vector layer's QGIS style as MapLibre layers, or its plain style and why where it cannot be translated."""
    geometry = _geometry(layer)
    try:
        layers = _renderer_layers(layer)
    except Untranslatable as reason:
        return plain_translation(geometry, str(reason))
    opacity = layer.opacity()
    if opacity < 1:
        for translated in layers:
            for key in _OPACITIES[translated['type']]:
                translated['paint'][key] = _number(opacity)
    return Translation(tuple(layers))


# The opacity properties of each type of MapLibre layer this writes.
_OPACITIES = {'circle': ('circle-opacity', 'circle-stroke-opacity'), 'line': ('line-opacity',), 'fill': ('fill-opacity',)}


@dataclass
class _Part:
    """One MapLibre layer as one symbol layer of one symbol draws it: what kind of symbol layer made it, its type, its paint and layout, and whether it draws anything."""

    kind: str
    type: str
    paint: dict[str, Any]
    layout: dict[str, Any]
    visible: bool


def _drawn(layer: Any) -> bool:
    """Whether a layer is a vector layer with geometry that QGIS opened."""
    from qgis.core import QgsVectorLayer

    return isinstance(layer, QgsVectorLayer) and layer.isValid() and layer.isSpatial()


def _geometry(layer: Any) -> str:
    from qgis.core import QgsWkbTypes

    return geometry_of_wkb_type(QgsWkbTypes.geometryDisplayString(layer.geometryType()))


def _renderer_layers(layer: Any) -> list[dict[str, Any]]:
    """The MapLibre layers for a layer's renderer, or `Untranslatable`."""
    renderer = layer.renderer()
    kind = renderer.type() if renderer is not None else 'none'
    if kind == 'singleSymbol':
        return _combined([_symbol_parts(renderer.symbol())], None, None)
    if kind == 'categorizedSymbol':
        field = _field_of(layer, renderer.classAttribute())
        numeric = layer.fields().field(field).isNumeric()
        catch_all: Optional[tuple[bool, Any]] = None
        named: dict[Any, tuple[bool, Any]] = {}
        # PyQGIS gives copies of the categories, each holding its symbol, so they are kept until the symbols are read.
        categories = renderer.categories()
        for category in categories:
            values = category.value() if isinstance(category.value(), list) else [category.value()]
            for value in values:
                if _is_empty(value):
                    catch_all = (category.renderState(), category.symbol())
                    continue
                label = _label(value, numeric)
                if label is not None:
                    # QGIS draws a value named by two categories with the later one.
                    named.pop(label, None)
                    named[label] = (category.renderState(), category.symbol())
        return _categorised(field, named, catch_all)
    if kind == 'graduatedSymbol':
        field = _field_of(layer, renderer.classAttribute())
        if not layer.fields().field(field).isNumeric():
            raise Untranslatable('its ranges are of a field that does not hold numbers')
        # As with the categories, the copies of the ranges are kept until their symbols are read.
        kept = renderer.ranges()
        ranges = [(_exact(item.lowerValue()), _exact(item.upperValue()), item.renderState(), item.symbol()) for item in kept]
        return _graduated(field, ranges)
    raise Untranslatable(_RENDERERS.get(kind, f'its style is drawn by the {kind} renderer'))


def _field_of(layer: Any, attribute: str) -> str:
    """The field a categorised or graduated style is of, or `Untranslatable` where it is an expression."""
    if layer.fields().indexOf(attribute) < 0:
        raise Untranslatable("its classes are worked out by an expression rather than a field")
    return attribute


def _is_empty(value: Any) -> bool:
    """Whether a category's value is empty, which makes it the "all other values" category."""
    if value is None or value == '':
        return True
    is_null = getattr(value, 'isNull', None)
    return bool(is_null()) if callable(is_null) else False


def _label(value: Any, numeric: bool) -> Any:
    """A category's value as a `match` label: a number for a field of numbers, where it is one, and text otherwise."""
    if not numeric:
        return str(value)
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return _exact(number) if math.isfinite(number) else None


def _categorised(field: str, named: dict[Any, tuple[bool, Any]], catch_all: Optional[tuple[bool, Any]]) -> list[dict[str, Any]]:
    """
    The layers for a categorised style: a `match` on the field, or, where a
    category's value is a number with a fraction, which a `match` label cannot
    be, a `case` comparing the field with each value.
    """
    drawn = {label: symbol for label, (rendered, symbol) in named.items() if rendered}
    hidden = [label for label, (rendered, _symbol) in named.items() if not rendered]
    value = ['get', field]
    matched = all(isinstance(label, (str, int)) for label in named)

    def among(labels: list[Any]) -> list[Any]:
        return ['match', value, labels, True, False] if matched else ['any', *(['==', value, label] for label in labels)]

    if catch_all is not None and catch_all[0]:
        cases = [_symbol_parts(symbol) for symbol in drawn.values()] + [_symbol_parts(catch_all[1])]
        filter_ = ['!', among(hidden)] if hidden else None
    else:
        if not drawn:
            return []
        cases = [_symbol_parts(symbol) for symbol in drawn.values()]
        filter_ = among(list(drawn))

    def select(outputs: list[Any]) -> Any:
        branches: list[Any] = []
        for label, output in zip(drawn, outputs):
            branches += [label, output] if matched else [['==', value, label], output]
        default = outputs[-1] if catch_all is not None and catch_all[0] else outputs[0]
        return ['match' if matched else 'case', *([value] if matched else []), *branches, default]

    return _combined(cases, select, filter_)


def _graduated(field: str, ranges: list[tuple[float, float, bool, Any]]) -> list[dict[str, Any]]:
    if not any(rendered for _lower, _upper, rendered, _symbol in ranges):
        return []
    value = ['to-number', ['get', field]]
    conditions = [['all', ['>=', value, lower], ['<=', value, upper]] for lower, upper, _rendered, _symbol in ranges]
    drawn = [(condition, symbol) for condition, (_lower, _upper, rendered, symbol) in zip(conditions, ranges) if rendered]
    if len(drawn) == len(ranges):
        chosen: list[Any] = ['any', *conditions] if len(conditions) > 1 else conditions[0]
    else:
        # A value in a range not drawn is not drawn, though a later range holds it, as QGIS takes the first range holding a value.
        chosen = ['case']
        for condition, (_lower, _upper, rendered, _symbol) in zip(conditions, ranges):
            chosen += [condition, rendered]
        chosen.append(False)
    filter_ = ['all', ['==', ['typeof', ['get', field]], 'number'], chosen]

    def select(outputs: list[Any]) -> Any:
        branches: list[Any] = []
        for (condition, _symbol), output in zip(drawn, outputs):
            branches += [condition, output]
        return ['case', *branches[:-2], outputs[-1]]

    return _combined([_symbol_parts(symbol) for _condition, symbol in drawn], select, filter_)


def _combined(cases: list[list[_Part]], select: Any, filter_: Optional[list[Any]]) -> list[dict[str, Any]]:
    """
    The MapLibre layers drawing each case's symbol, one for each of the
    symbols' parts: a property the cases draw alike is a value, and one they
    draw differently is `select`'s expression over their values. A part no
    case draws is left out.
    """
    if not cases:
        return []
    shape = [(part.kind, part.type) for part in cases[0]]
    if any([(part.kind, part.type) for part in case] != shape for case in cases):
        raise Untranslatable('its classes are drawn with different kinds of symbol layer')
    layers = []
    for index, (_kind, type_) in enumerate(shape):
        parts = [case[index] for case in cases]
        if not any(part.visible for part in parts):
            continue
        layer: dict[str, Any] = {'type': type_}
        if filter_ is not None:
            layer['filter'] = filter_
        for group in ('layout', 'paint'):
            values: dict[str, Any] = {}
            for key in getattr(parts[0], group):
                outputs = [getattr(part, group)[key] for part in parts]
                if all(output == outputs[0] for output in outputs):
                    if outputs[0] is not None:
                        values[key] = outputs[0]
                elif key in _SAME_FOR_EVERY_FEATURE or select is None or any(output is None for output in outputs):
                    raise Untranslatable(f"its classes draw lines with different {'ends' if key == 'line-cap' else 'dashes'}")
                else:
                    values[key] = select(outputs)
            if values:
                layer[group] = values
        layers.append(layer)
    return layers


def _symbol_parts(symbol: Any) -> list[_Part]:
    """The parts a symbol draws, from its symbol layers in the order QGIS draws them, or `Untranslatable`."""
    if symbol is None:
        raise Untranslatable('a class has no symbol')
    if _data_defined(symbol):
        raise Untranslatable('a setting of its symbol is worked out by an expression')
    opacity = symbol.opacity()
    parts: list[_Part] = []
    for symbol_layer in symbol.symbolLayers():
        if not symbol_layer.enabled():
            continue
        kind = symbol_layer.layerType()
        if kind not in ('SimpleMarker', 'SimpleLine', 'SimpleFill'):
            raise Untranslatable(_SYMBOL_LAYERS.get(kind, f'it has a symbol layer of the kind {kind}'))
        if _data_defined(symbol_layer):
            raise Untranslatable('a setting of its symbol is worked out by an expression')
        offset = symbol_layer.offset()
        moved = offset.x() != 0 or offset.y() != 0 if hasattr(offset, 'x') else offset != 0
        if moved:
            raise Untranslatable('its symbol is drawn at an offset')
        if kind == 'SimpleMarker':
            parts.append(_marker(symbol_layer, opacity))
        elif kind == 'SimpleLine':
            parts.append(_line(kind, symbol_layer.color(), symbol_layer.width(), symbol_layer.widthUnit(), symbol_layer.penStyle(), symbol_layer.penCapStyle(), symbol_layer.penJoinStyle(), opacity, symbol_layer.useCustomDashPattern()))
        else:
            parts += _fill(symbol_layer, opacity)
    return parts


def _data_defined(item: Any) -> bool:
    properties = getattr(item, 'dataDefinedProperties', None)
    return bool(properties is not None and properties().hasActiveProperties())


def _marker(marker: Any, opacity: float) -> _Part:
    size = _pixels(marker.size(), marker.sizeUnit())
    pen = _enum(marker.strokeStyle())
    stroke = 0.0 if pen == _NO_PEN else _width(marker.strokeWidth(), marker.strokeWidthUnit())
    fill_alpha = _alpha(marker.color(), opacity)
    stroke_alpha = 0.0 if pen == _NO_PEN else _alpha(marker.strokeColor(), opacity)
    return _Part('SimpleMarker', 'circle', {
        'circle-radius': _number(max(size - stroke, 0.0) / 2),
        'circle-color': _colour(marker.color(), fill_alpha),
        'circle-stroke-width': _number(stroke),
        'circle-stroke-color': _colour(marker.strokeColor(), stroke_alpha),
    }, {}, fill_alpha > 0 or (stroke > 0 and stroke_alpha > 0))


def _line(kind: str, colour: Any, width: float, unit: Any, pen_style: Any, cap: Optional[Any], join: Any, opacity: float, custom_dashes: bool = False) -> _Part:
    pen = _enum(pen_style)
    if custom_dashes and pen != _NO_PEN:
        raise Untranslatable('it has a line with a custom dash pattern')
    if pen != _NO_PEN and pen not in _DASHES:
        raise Untranslatable('it has a line with a custom dash pattern')
    alpha = 0.0 if pen == _NO_PEN else _alpha(colour, opacity)
    layout = {'line-join': _JOINS.get(_enum(join), 'bevel')}
    if cap is not None:
        layout = {'line-cap': _CAPS.get(_enum(cap), 'square'), **layout}
    dashes = None if pen == _NO_PEN else _DASHES[pen]
    return _Part(kind, 'line', {
        'line-color': _colour(colour, alpha),
        'line-width': _number(_width(width, unit)),
        'line-dasharray': dashes,
    }, layout, alpha > 0)


def _fill(fill: Any, opacity: float) -> list[_Part]:
    brush = _enum(fill.brushStyle())
    if brush not in (_NO_BRUSH, _SOLID_BRUSH):
        raise Untranslatable('it has a fill with a pattern')
    alpha = 0.0 if brush == _NO_BRUSH else _alpha(fill.color(), opacity)
    inside = _Part('SimpleFill', 'fill', {'fill-color': _colour(fill.color(), alpha)}, {}, alpha > 0)
    outline = _line('SimpleFill', fill.strokeColor(), fill.strokeWidth(), fill.strokeWidthUnit(), fill.strokeStyle(), None, fill.penJoinStyle(), opacity)
    return [inside, outline]


def _pixels(size: float, unit: Any) -> float:
    """A size in MapLibre's pixels, or `Untranslatable` for a unit that has none, such as map units."""
    from qgis.core import QgsUnitTypes

    name = QgsUnitTypes.encodeUnit(unit)
    if name not in _PIXELS:
        raise Untranslatable('a size of its symbol is in map units' if name in ('MapUnit', 'RenderMetersInMapUnits') else 'a size of its symbol is not in millimetres, points, inches or pixels')
    return size * _PIXELS[name]


def _width(width: float, unit: Any) -> float:
    """A line's width in MapLibre's pixels: one pixel for a width of 0, which QGIS draws one pixel wide."""
    pixels = _pixels(width, unit)
    return pixels if pixels > 0 else 1.0


def _alpha(colour: Any, opacity: float) -> float:
    return colour.alphaF() * opacity


def _colour(colour: Any, alpha: float) -> str:
    """A colour as `#rrggbb`, or `rgba(r, g, b, a)` where it is not opaque."""
    if alpha >= 1:
        return colour.name().lower()
    return f'rgba({colour.red()}, {colour.green()}, {colour.blue()}, {_exact(round(alpha, 3))})'


def _number(value: float) -> Any:
    """A number rounded to two decimal places, written without a fraction where it has none."""
    rounded = round(float(value), 2)
    return int(rounded) if rounded.is_integer() else rounded


def _exact(value: float) -> Any:
    """A number as it is, written without a fraction where it has none: a category's value or a range's bound."""
    number = float(value)
    return int(number) if number.is_integer() else number


def _enum(value: Any) -> int:
    """A Qt or QGIS enumeration's value as a number, from Qt 5's or Qt 6's form."""
    return int(getattr(value, 'value', value))
