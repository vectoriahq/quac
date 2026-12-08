"""A layer's Digitizing tab, which the catalogue writes as `quac:geometry_options`, as the JavaScript writes it (`packages/quac/src/generate/geometryOptions.test.ts`)."""

from __future__ import annotations

import json
import unittest
from typing import Optional

from quac_server import generate_server_stac_catalogue
from quac_server.generate.normalized_project import QUAC_GEOMETRY_OPTIONS_FIELD
from quac_server.generate.stac_catalogue import generate_stac_catalogue
from quac_server.parse.parse_qgs_xml import parse_qgs_xml

SERVER = 'https://qgis.example.test/ows?MAP=/projects/digitizing.qgs'
ENABLED = '<Option type="bool" value="true" name="allowedGapsEnabled"/>'


def _options(precision: str = '0', duplicates: str = '0', checks: tuple[str, ...] = (), gap: Optional[str] = None) -> str:
    items = ''.join('<Option type="QString" value="' + check + '"/>' for check in checks)
    active = f'<activeChecks type="StringList">{items}</activeChecks>' if checks else '<activeChecks/>'
    configuration = '<checkConfiguration/>' if gap is None else f'<checkConfiguration type="Map"><Option type="Map" name="QgsGeometryGapCheck">{gap}</Option></checkConfiguration>'
    return f'<geometryOptions removeDuplicateNodes="{duplicates}" geometryPrecision="{precision}">{active}{configuration}</geometryOptions>'


def _gap(layer: str, enabled: str = ENABLED, buffer: str = '0.5') -> str:
    return f'<Option type="double" value="{buffer}" name="allowedGapsBuffer"/>{enabled}<Option type="QString" value="{layer}" name="allowedGapsLayer"/>'


def _layer(layer_id: str, name: str, xml: str) -> str:
    return (
        f'<maplayer type="vector" geometry="Polygon" wkbType="Polygon"><id>{layer_id}</id><layername>{name}</layername>'
        f'<datasource>./{layer_id}.geojson</datasource><provider>ogr</provider>'
        '<srs><spatialrefsys><authid>EPSG:4326</authid></spatialrefsys></srs>'
        f'{xml}<fieldConfiguration><field name="parcel_id"/></fieldConfiguration></maplayer>'
    )


def _project(parcels: str, restricted: tuple[str, ...] = ()) -> str:
    values = ''.join('<value>' + name + '</value>' for name in restricted)
    properties = f'<WMSRestrictedLayers type="QStringList">{values}</WMSRestrictedLayers>' if restricted else ''
    return (
        '<qgis version="3.44.8-Solothurn" projectname="Digitizing">'
        '<projectCrs><spatialrefsys><authid>EPSG:4326</authid></spatialrefsys></projectCrs>'
        '<layer-tree-group><layer-tree-layer id="parcels_1" name="Parcels" checked="Qt::Checked"/><layer-tree-layer id="easements_1" name="Easements" checked="Qt::Checked"/></layer-tree-group>'
        '<projectlayers>' + _layer('parcels_1', 'Parcels', parcels) + _layer('easements_1', 'Easements', _options()) + '</projectlayers>'
        f'<properties>{properties}</properties></qgis>'
    )


def _parcels(xml: str) -> dict:
    return next(collection for collection in generate_stac_catalogue(parse_qgs_xml(_project(xml)))['collections'] if collection['id'] == 'parcels_1')


def _served(restricted: tuple[str, ...] = ()) -> dict:
    xml = _project(_options(precision='0.01', checks=('QgsGeometryGapCheck',), gap=_gap('easements_1')), restricted)
    return next(collection for collection in generate_server_stac_catalogue(parse_qgs_xml(xml), SERVER)['collections'] if collection['id'] == 'Parcels')


class GeometryOptions(unittest.TestCase):
    def test_writes_nothing_for_qgis_defaults_or_no_block(self) -> None:
        for xml in (_options(), '', _options(precision='0.0')):
            with self.subTest(xml=xml):
                self.assertNotIn(QUAC_GEOMETRY_OPTIONS_FIELD, _parcels(xml))

    def test_writes_each_setting_away_from_its_default(self) -> None:
        collection = _parcels(_options('0.0001', '1', ('QgsIsValidCheck', 'QgsGeometryGapCheck'), _gap('easements_1')))
        self.assertEqual(collection[QUAC_GEOMETRY_OPTIONS_FIELD], {
            'precision': 0.0001, 'remove_duplicate_nodes': True, 'checks': ['QgsIsValidCheck', 'QgsGeometryGapCheck'],
            'allowed_gaps': {'collection': 'easements_1', 'buffer': 0.5},
        })

    def test_writes_each_setting_on_its_own_and_a_whole_number_as_javascript_does(self) -> None:
        self.assertEqual(_parcels(_options(precision=' 2.5 '))[QUAC_GEOMETRY_OPTIONS_FIELD], {'precision': 2.5})
        self.assertEqual(json.dumps(_parcels(_options(precision='1.0'))[QUAC_GEOMETRY_OPTIONS_FIELD]), '{"precision": 1}')
        self.assertEqual(_parcels(_options(duplicates='1'))[QUAC_GEOMETRY_OPTIONS_FIELD], {'remove_duplicate_nodes': True})
        self.assertEqual(_parcels(_options(checks=('QgsGeometryOverlapCheck',)))[QUAC_GEOMETRY_OPTIONS_FIELD], {'checks': ['QgsGeometryOverlapCheck']})

    def test_reads_the_attributes_as_qgis_does(self) -> None:
        for precision in ('abc', '0x10', '-1', 'Infinity', ''):
            with self.subTest(precision=precision):
                self.assertNotIn(QUAC_GEOMETRY_OPTIONS_FIELD, _parcels(_options(precision=precision)))
        for duplicates in ('true', '2', ''):
            with self.subTest(duplicates=duplicates):
                self.assertNotIn(QUAC_GEOMETRY_OPTIONS_FIELD, _parcels(_options(duplicates=duplicates)))

    def test_writes_each_check_id_once_and_no_blank_one(self) -> None:
        self.assertEqual(_parcels(_options(checks=('QgsIsValidCheck', ' ', 'QgsIsValidCheck')))[QUAC_GEOMETRY_OPTIONS_FIELD], {'checks': ['QgsIsValidCheck']})
        self.assertNotIn(QUAC_GEOMETRY_OPTIONS_FIELD, _parcels(_options(checks=(' ',))))

    def test_writes_the_allowed_gaps_only_where_the_gap_check_and_its_box_are_ticked_and_the_layer_is_in_the_project(self) -> None:
        self.assertEqual(_parcels(_options(checks=('QgsIsValidCheck',), gap=_gap('easements_1')))[QUAC_GEOMETRY_OPTIONS_FIELD], {'checks': ['QgsIsValidCheck']})
        gap = ('QgsGeometryGapCheck',)
        for configuration in (_gap('easements_1', '<Option type="bool" value="false" name="allowedGapsEnabled"/>'), _gap('easements_1', ''), _gap(''), _gap('not_in_project')):
            with self.subTest(configuration=configuration):
                self.assertEqual(_parcels(_options(checks=gap, gap=configuration))[QUAC_GEOMETRY_OPTIONS_FIELD], {'checks': list(gap)})

    def test_reads_a_non_boolean_tick_as_qt_does_and_a_buffer_that_is_no_number_as_0(self) -> None:
        configuration = _gap('easements_1', '<Option type="QString" value="1" name="allowedGapsEnabled"/>', 'wide')
        self.assertEqual(_parcels(_options(checks=('QgsGeometryGapCheck',), gap=configuration))[QUAC_GEOMETRY_OPTIONS_FIELD],
                         {'checks': ['QgsGeometryGapCheck'], 'allowed_gaps': {'collection': 'easements_1', 'buffer': 0}})

    def test_the_plugin_on_qgis_server_names_the_allowed_gaps_layer_by_its_served_id(self) -> None:
        self.assertEqual(_served()[QUAC_GEOMETRY_OPTIONS_FIELD], {'precision': 0.01, 'checks': ['QgsGeometryGapCheck'], 'allowed_gaps': {'collection': 'Easements', 'buffer': 0.5}})

    def test_the_plugin_on_qgis_server_leaves_the_allowed_gaps_out_where_that_layer_is_not_served(self) -> None:
        self.assertEqual(_served(('Easements',))[QUAC_GEOMETRY_OPTIONS_FIELD], {'precision': 0.01, 'checks': ['QgsGeometryGapCheck']})


if __name__ == '__main__':
    unittest.main()
