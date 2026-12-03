"""
`quac/maplibre_style.py` in QGIS's own Python: each layer here is made in
memory with a QGIS style and translated into MapLibre layers. It needs
QGIS's Python bindings, so it is not one of the unit tests `npm run
test:server` runs; `check_desktop.py` runs it, and so does, from
`packages/quac-qgis-server`:

    QT_QPA_PLATFORM=offscreen python3 -m unittest tests.desktop.test_maplibre_style
"""

from __future__ import annotations

import json
import os
import unittest
from typing import Any, Optional

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from qgis.core import (  # noqa: E402
    Qgis,
    QgsApplication,
    QgsCategorizedSymbolRenderer,
    QgsFillSymbol,
    QgsFontMarkerSymbolLayer,
    QgsGraduatedSymbolRenderer,
    QgsLineSymbol,
    QgsMarkerSymbol,
    QgsProject,
    QgsProperty,
    QgsRendererCategory,
    QgsRendererRange,
    QgsRuleBasedRenderer,
    QgsSimpleFillSymbolLayer,
    QgsSimpleLineSymbolLayer,
    QgsSimpleMarkerSymbolLayer,
    QgsSingleSymbolRenderer,
    QgsSvgMarkerSymbolLayer,
    QgsSymbolLayer,
    QgsVectorLayer,
)
from qgis.PyQt.QtCore import QPointF, Qt  # noqa: E402
from qgis.PyQt.QtGui import QColor  # noqa: E402

from tests.installed_plugin import installed_module  # noqa: E402

maplibre_style = installed_module('maplibre_style')

_APP: Optional[QgsApplication] = None
MM = 96 / 25.4


def setUpModule() -> None:  # noqa: N802 - the name unittest calls
    global _APP
    if QgsApplication.instance() is None:
        _APP = QgsApplication([], False)
        _APP.initQgis()


def tearDownModule() -> None:  # noqa: N802 - the name unittest calls
    if _APP is not None:
        _APP.exitQgis()


def memory_layer(geometry: str, fields: str = 'field=kind:string&field=height:double&field=count:integer') -> QgsVectorLayer:
    layer = QgsVectorLayer(f'{geometry}?crs=EPSG:4326&{fields}', geometry, 'memory')
    assert layer.isValid()
    return layer


def marker(colour: str, size: float = 4, stroke: str = '#000000', stroke_width: float = 0.5, unit: Any = Qgis.RenderUnit.Millimeters) -> QgsMarkerSymbol:
    layer = QgsSimpleMarkerSymbolLayer(Qgis.MarkerShape.Circle, size)
    layer.setColor(QColor(colour))
    layer.setStrokeColor(QColor(stroke))
    layer.setStrokeWidth(stroke_width)
    layer.setSizeUnit(unit)
    layer.setStrokeWidthUnit(unit)
    return QgsMarkerSymbol([layer])


def line(colour: str, width: float = 0.5, unit: Any = Qgis.RenderUnit.Millimeters, pen: Any = Qt.PenStyle.SolidLine) -> QgsSimpleLineSymbolLayer:
    layer = QgsSimpleLineSymbolLayer(QColor(colour), width, pen)
    layer.setWidthUnit(unit)
    return layer


def fill(colour: str, stroke: str = '#000000', stroke_width: float = 0.26, brush: Any = Qt.BrushStyle.SolidPattern, pen: Any = Qt.PenStyle.SolidLine) -> QgsFillSymbol:
    layer = QgsSimpleFillSymbolLayer(QColor(colour), brush, QColor(stroke), pen, stroke_width)
    return QgsFillSymbol([layer])


def px(millimetres: float) -> Any:
    rounded = round(millimetres * MM, 2)
    return int(rounded) if rounded.is_integer() else rounded


def translated(layer: QgsVectorLayer) -> Any:
    return maplibre_style.translate(layer)


class ASingleSymbol(unittest.TestCase):
    def test_draws_a_simple_marker_as_a_circle_with_its_outline(self) -> None:
        layer = memory_layer('Point')
        layer.setRenderer(QgsSingleSymbolRenderer(marker('#2e7d32', size=4, stroke='#ffffff', stroke_width=0.5)))
        result = translated(layer)
        self.assertIsNone(result.plain)
        # QGIS's size is the diameter of the middle of the outline; MapLibre draws the outline outside the radius.
        self.assertEqual(result.layers, ({'type': 'circle', 'paint': {
            'circle-radius': px(3.5 / 2),
            'circle-color': '#2e7d32',
            'circle-stroke-width': px(0.5),
            'circle-stroke-color': '#ffffff',
        }},))

    def test_draws_every_marker_shape_as_a_circle(self) -> None:
        layer = memory_layer('Point')
        symbol = marker('#7b1fa2')
        symbol.symbolLayer(0).setShape(Qgis.MarkerShape.Triangle)
        layer.setRenderer(QgsSingleSymbolRenderer(symbol))
        self.assertEqual([(part['type'], part['paint']['circle-color']) for part in translated(layer).layers], [('circle', '#7b1fa2')])

    def test_draws_a_simple_line_with_its_dashes_ends_and_corners(self) -> None:
        layer = memory_layer('LineString')
        dashed = line('#e77148', 1, Qgis.RenderUnit.Points, Qt.PenStyle.DashLine)
        dashed.setPenCapStyle(Qt.PenCapStyle.RoundCap)
        dashed.setPenJoinStyle(Qt.PenJoinStyle.MiterJoin)
        layer.setRenderer(QgsSingleSymbolRenderer(QgsLineSymbol([dashed])))
        self.assertEqual(translated(layer).layers, ({'type': 'line', 'layout': {'line-cap': 'round', 'line-join': 'miter'}, 'paint': {'line-color': '#e77148', 'line-width': 1.33, 'line-dasharray': [4, 2]}},))

    def test_draws_a_line_of_width_0_one_pixel_wide(self) -> None:
        layer = memory_layer('LineString')
        layer.setRenderer(QgsSingleSymbolRenderer(QgsLineSymbol([line('#000000', 0)])))
        self.assertEqual(translated(layer).layers[0]['paint']['line-width'], 1)

    def test_draws_each_simple_line_of_a_symbol_in_order(self) -> None:
        layer = memory_layer('LineString')
        layer.setRenderer(QgsSingleSymbolRenderer(QgsLineSymbol([line('#333333', 6, Qgis.RenderUnit.Pixels), line('#ffcc00', 3, Qgis.RenderUnit.Pixels)])))
        self.assertEqual([(part['paint']['line-color'], part['paint']['line-width']) for part in translated(layer).layers], [('#333333', 6), ('#ffcc00', 3)])

    def test_draws_a_simple_fill_as_a_fill_and_its_outline(self) -> None:
        layer = memory_layer('Polygon')
        layer.setRenderer(QgsSingleSymbolRenderer(fill('#becf50', '#232323', 0.26)))
        self.assertEqual(translated(layer).layers, (
            {'type': 'fill', 'paint': {'fill-color': '#becf50'}},
            {'type': 'line', 'layout': {'line-join': 'bevel'}, 'paint': {'line-color': '#232323', 'line-width': px(0.26)}},
        ))

    def test_leaves_out_an_outline_with_no_pen_and_a_fill_with_no_brush(self) -> None:
        layer = memory_layer('Polygon')
        layer.setRenderer(QgsSingleSymbolRenderer(fill('#becf50', pen=Qt.PenStyle.NoPen)))
        self.assertEqual([part['type'] for part in translated(layer).layers], ['fill'])
        layer.setRenderer(QgsSingleSymbolRenderer(fill('#becf50', brush=Qt.BrushStyle.NoBrush)))
        self.assertEqual([part['type'] for part in translated(layer).layers], ['line'])

    def test_converts_each_unit_to_pixels(self) -> None:
        layer = memory_layer('LineString')
        for unit, width, expected in ((Qgis.RenderUnit.Millimeters, 1, 3.78), (Qgis.RenderUnit.Points, 3, 4), (Qgis.RenderUnit.Inches, 0.5, 48), (Qgis.RenderUnit.Pixels, 2.5, 2.5)):
            layer.setRenderer(QgsSingleSymbolRenderer(QgsLineSymbol([line('#000000', width, unit)])))
            self.assertEqual(translated(layer).layers[0]['paint']['line-width'], expected, unit)

    def test_leaves_out_a_symbol_layer_that_is_switched_off(self) -> None:
        layer = memory_layer('LineString')
        hidden = line('#ff0000')
        hidden.setEnabled(False)
        layer.setRenderer(QgsSingleSymbolRenderer(QgsLineSymbol([hidden, line('#0000ff')])))
        self.assertEqual([part['paint']['line-color'] for part in translated(layer).layers], ['#0000ff'])


class Opacity(unittest.TestCase):
    def test_multiplies_a_colours_own_and_the_symbols_into_the_colour(self) -> None:
        layer = memory_layer('Point')
        symbol = marker('#80ff0000', stroke='#0000ff')
        symbol.setOpacity(0.5)
        layer.setRenderer(QgsSingleSymbolRenderer(symbol))
        paint = translated(layer).layers[0]['paint']
        self.assertEqual((paint['circle-color'], paint['circle-stroke-color']), ('rgba(255, 0, 0, 0.251)', 'rgba(0, 0, 255, 0.5)'))
        self.assertNotIn('circle-opacity', paint)

    def test_gives_the_layers_opacity_to_each_part(self) -> None:
        layer = memory_layer('Polygon')
        layer.setRenderer(QgsSingleSymbolRenderer(fill('#becf50')))
        layer.setOpacity(0.7)
        self.assertEqual([part['paint'].get(f"{part['type']}-opacity") for part in translated(layer).layers], [0.7, 0.7])
        points = memory_layer('Point')
        points.setRenderer(QgsSingleSymbolRenderer(marker('#2e7d32')))
        points.setOpacity(0.25)
        paint = translated(points).layers[0]['paint']
        self.assertEqual((paint['circle-opacity'], paint['circle-stroke-opacity']), (0.25, 0.25))


class Categorised(unittest.TestCase):
    def test_matches_each_category_with_the_other_values_as_the_default(self) -> None:
        layer = memory_layer('Point')
        layer.setRenderer(QgsCategorizedSymbolRenderer('kind', [
            QgsRendererCategory('Eucalyptus', marker('#2e7d32'), 'Eucalyptus'),
            QgsRendererCategory('Jacaranda', marker('#7b1fa2'), 'Jacaranda'),
            QgsRendererCategory('', marker('#9e9e9e'), 'Other'),
        ]))
        (circles,) = translated(layer).layers
        self.assertNotIn('filter', circles)
        self.assertEqual(circles['paint']['circle-color'], ['match', ['get', 'kind'], 'Eucalyptus', '#2e7d32', 'Jacaranda', '#7b1fa2', '#9e9e9e'])
        self.assertEqual(circles['paint']['circle-radius'], px(3.5 / 2))

    def test_draws_only_the_categories_ticked_and_named(self) -> None:
        layer = memory_layer('Point')
        layer.setRenderer(QgsCategorizedSymbolRenderer('kind', [
            QgsRendererCategory('Eucalyptus', marker('#2e7d32'), 'Eucalyptus'),
            QgsRendererCategory('Jacaranda', marker('#7b1fa2'), 'Jacaranda', False),
            QgsRendererCategory('Peppermint', marker('#00897b'), 'Peppermint'),
        ]))
        (circles,) = translated(layer).layers
        self.assertEqual(circles['filter'], ['match', ['get', 'kind'], ['Eucalyptus', 'Peppermint'], True, False])
        self.assertEqual(circles['paint']['circle-color'], ['match', ['get', 'kind'], 'Eucalyptus', '#2e7d32', 'Peppermint', '#00897b', '#2e7d32'])

    def test_leaves_out_a_category_not_ticked_where_the_other_values_are_drawn(self) -> None:
        layer = memory_layer('Point')
        layer.setRenderer(QgsCategorizedSymbolRenderer('kind', [
            QgsRendererCategory('Jacaranda', marker('#7b1fa2'), 'Jacaranda', False),
            QgsRendererCategory('', marker('#9e9e9e'), 'Other'),
        ]))
        (circles,) = translated(layer).layers
        self.assertEqual(circles['filter'], ['!', ['match', ['get', 'kind'], ['Jacaranda'], True, False]])
        self.assertEqual(circles['paint']['circle-color'], '#9e9e9e')

    def test_matches_a_field_of_numbers_by_number(self) -> None:
        layer = memory_layer('Point')
        layer.setRenderer(QgsCategorizedSymbolRenderer('count', [
            QgsRendererCategory(1, marker('#ff0000'), 'one'),
            QgsRendererCategory('2', marker('#00ff00'), 'two'),
            QgsRendererCategory([3, 4], marker('#0000ff'), 'three or four'),
        ]))
        (circles,) = translated(layer).layers
        self.assertEqual(circles['filter'], ['match', ['get', 'count'], [1, 2, 3, 4], True, False])
        self.assertEqual(circles['paint']['circle-color'], ['match', ['get', 'count'], 1, '#ff0000', 2, '#00ff00', 3, '#0000ff', 4, '#0000ff', '#ff0000'])

    def test_compares_a_value_with_a_fraction_one_by_one(self) -> None:
        layer = memory_layer('Point')
        layer.setRenderer(QgsCategorizedSymbolRenderer('height', [
            QgsRendererCategory(1.5, marker('#ff0000'), 'low'),
            QgsRendererCategory(2, marker('#00ff00'), 'high'),
        ]))
        (circles,) = translated(layer).layers
        height = ['get', 'height']
        self.assertEqual(circles['filter'], ['any', ['==', height, 1.5], ['==', height, 2]])
        self.assertEqual(circles['paint']['circle-color'], ['case', ['==', height, 1.5], '#ff0000', ['==', height, 2], '#00ff00', '#ff0000'])

    def test_varies_a_fills_outline_by_category(self) -> None:
        layer = memory_layer('Polygon')
        layer.setRenderer(QgsCategorizedSymbolRenderer('kind', [
            QgsRendererCategory('park', fill('#a5d6a7', '#1b5e20', 0.5), 'Park'),
            QgsRendererCategory('reserve', fill('#c5e1a5', '#33691e', 0.26), 'Reserve'),
        ]))
        inside, outline = translated(layer).layers
        self.assertEqual(inside['paint']['fill-color'], ['match', ['get', 'kind'], 'park', '#a5d6a7', 'reserve', '#c5e1a5', '#a5d6a7'])
        self.assertEqual(outline['paint']['line-width'], ['match', ['get', 'kind'], 'park', px(0.5), 'reserve', px(0.26), px(0.5)])


class Graduated(unittest.TestCase):
    def ranges(self, rendered: bool = True) -> list[QgsRendererRange]:
        return [
            QgsRendererRange(0, 5, marker('#eff3ff', size=2), '0 to 5'),
            QgsRendererRange(5, 10, marker('#6baed6', size=3), '5 to 10', rendered),
            QgsRendererRange(10, 20, marker('#08306b', size=4), '10 to 20'),
        ]

    def test_draws_each_range_first_match_first_both_ends_included(self) -> None:
        layer = memory_layer('Point')
        layer.setRenderer(QgsGraduatedSymbolRenderer('height', self.ranges()))
        (circles,) = translated(layer).layers
        height = ['to-number', ['get', 'height']]
        within = [['all', ['>=', height, low], ['<=', height, high]] for low, high in ((0, 5), (5, 10), (10, 20))]
        self.assertEqual(circles['filter'], ['all', ['==', ['typeof', ['get', 'height']], 'number'], ['any', *within]])
        self.assertEqual(circles['paint']['circle-color'], ['case', within[0], '#eff3ff', within[1], '#6baed6', '#08306b'])

    def test_leaves_out_a_range_not_ticked(self) -> None:
        layer = memory_layer('Point')
        layer.setRenderer(QgsGraduatedSymbolRenderer('height', self.ranges(rendered=False)))
        (circles,) = translated(layer).layers
        height = ['to-number', ['get', 'height']]
        within = [['all', ['>=', height, low], ['<=', height, high]] for low, high in ((0, 5), (5, 10), (10, 20))]
        self.assertEqual(circles['filter'][2], ['case', within[0], True, within[1], False, within[2], True, False])
        self.assertEqual(circles['paint']['circle-color'], ['case', within[0], '#eff3ff', '#08306b'])


class DrawnPlainly(unittest.TestCase):
    def assert_plain(self, layer: QgsVectorLayer, reason: str) -> None:
        result = translated(layer)
        self.assertEqual(result.plain, reason)
        self.assertEqual(result.layers, maplibre_style.plain_translation(maplibre_style._geometry(layer), reason).layers)

    def test_a_rule_based_style(self) -> None:
        layer = memory_layer('Point')
        layer.setRenderer(QgsRuleBasedRenderer(marker('#ff0000')))
        self.assert_plain(layer, 'its style is rule-based')

    def test_an_svg_or_font_marker(self) -> None:
        layer = memory_layer('Point')
        layer.setRenderer(QgsSingleSymbolRenderer(QgsMarkerSymbol([QgsSvgMarkerSymbolLayer('example.svg')])))
        self.assert_plain(layer, 'it has an SVG marker')
        layer.setRenderer(QgsSingleSymbolRenderer(QgsMarkerSymbol([QgsFontMarkerSymbolLayer()])))
        self.assert_plain(layer, 'it has a font marker')

    def test_a_pattern_fill(self) -> None:
        layer = memory_layer('Polygon')
        layer.setRenderer(QgsSingleSymbolRenderer(fill('#000000', brush=Qt.BrushStyle.BDiagPattern)))
        self.assert_plain(layer, 'it has a fill with a pattern')

    def test_a_size_in_map_units(self) -> None:
        layer = memory_layer('Point')
        layer.setRenderer(QgsSingleSymbolRenderer(marker('#ff0000', unit=Qgis.RenderUnit.MapUnits)))
        self.assert_plain(layer, 'a size of its symbol is in map units')

    def test_a_size_worked_out_by_an_expression(self) -> None:
        layer = memory_layer('Point')
        symbol = marker('#ff0000')
        symbol.symbolLayer(0).setDataDefinedProperty(QgsSymbolLayer.Property.Size, QgsProperty.fromExpression('"height" / 2'))
        layer.setRenderer(QgsSingleSymbolRenderer(symbol))
        self.assert_plain(layer, 'a setting of its symbol is worked out by an expression')

    def test_an_offset(self) -> None:
        layer = memory_layer('Point')
        symbol = marker('#ff0000')
        symbol.symbolLayer(0).setOffset(QPointF(1, 0))
        layer.setRenderer(QgsSingleSymbolRenderer(symbol))
        self.assert_plain(layer, 'its symbol is drawn at an offset')

    def test_categories_by_an_expression(self) -> None:
        layer = memory_layer('Point')
        layer.setRenderer(QgsCategorizedSymbolRenderer('upper("kind")', [QgsRendererCategory('A', marker('#ff0000'), 'A')]))
        self.assert_plain(layer, 'its classes are worked out by an expression rather than a field')

    def test_classes_built_from_different_kinds_of_symbol_layer(self) -> None:
        layer = memory_layer('Polygon')
        outline_only = QgsFillSymbol([line('#000000')])
        layer.setRenderer(QgsCategorizedSymbolRenderer('kind', [QgsRendererCategory('a', fill('#ff0000'), 'a'), QgsRendererCategory('b', outline_only, 'b')]))
        self.assert_plain(layer, 'its classes are drawn with different kinds of symbol layer')

    def test_classes_with_different_dashes(self) -> None:
        layer = memory_layer('LineString')
        layer.setRenderer(QgsCategorizedSymbolRenderer('kind', [
            QgsRendererCategory('path', QgsLineSymbol([line('#000000', pen=Qt.PenStyle.DashLine)]), 'path'),
            QgsRendererCategory('road', QgsLineSymbol([line('#000000')]), 'road'),
        ]))
        self.assert_plain(layer, 'its classes draw lines with different dashes')

    def test_the_plain_style_of_each_geometry(self) -> None:
        self.assertEqual([part['type'] for part in maplibre_style.plain_translation('point', '').layers], ['circle'])
        self.assertEqual([part['type'] for part in maplibre_style.plain_translation('line', '').layers], ['line'])
        self.assertEqual([part['type'] for part in maplibre_style.plain_translation('polygon', '').layers], ['fill', 'line'])
        colours = {value for part in [*maplibre_style.plain_translation('point', '').layers, *maplibre_style.plain_translation('polygon', '').layers] for key, value in part['paint'].items() if key in ('circle-color', 'fill-color', 'line-color')}
        self.assertEqual(colours, {maplibre_style.PLAIN_COLOUR})

    def test_names_each_layer_of_a_project_drawn_plainly_and_why(self) -> None:
        project = QgsProject()
        simple, ruled, table = memory_layer('Point'), memory_layer('LineString'), memory_layer('None')
        ruled.setRenderer(QgsRuleBasedRenderer(QgsLineSymbol([line('#000000')])))
        for layer in (simple, ruled, table):
            project.addMapLayer(layer)
        self.assertEqual(maplibre_style.drawn_plainly(project), {ruled.id(): 'its style is rule-based'})
        self.assertEqual(sorted(maplibre_style.translations(project)), sorted([simple.id(), ruled.id()]))


class AStyleDocument(unittest.TestCase):
    def test_names_the_pmtiles_copy_by_its_path_from_the_styles_folder(self) -> None:
        layer = memory_layer('Point')
        layer.setRenderer(QgsSingleSymbolRenderer(marker('#2e7d32')))
        path, data = maplibre_style.style_file('Trees.stac', 'Trees.stac/data/trees_1.pmtiles', 'Trees', 'trees_1', translated(layer))
        document = json.loads(data)
        self.assertEqual(path, 'Trees.stac/styles/trees_1.maplibre.json')
        self.assertEqual((document['version'], document['name'], document['sources']), (8, 'Trees', {'data': {'type': 'vector', 'url': 'pmtiles://../data/trees_1.pmtiles'}}))
        self.assertEqual([(part['id'], part['source'], part['source-layer']) for part in document['layers']], [('trees_1', 'data', 'trees_1')])
        self.assertNotIn('glyphs', document)
        self.assertNotIn('sprite', document)


if __name__ == '__main__':
    unittest.main()
