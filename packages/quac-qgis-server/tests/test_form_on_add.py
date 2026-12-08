"""Whether QGIS opens a layer's form once a feature is added, which the catalogue writes as `quac:form_on_add`, as the JavaScript writes it."""

from __future__ import annotations

import unittest

from quac_server import generate_server_stac_catalogue
from quac_server.generate.normalized_project import QUAC_FORM_ON_ADD_FIELD
from quac_server.generate.stac_catalogue import generate_stac_catalogue
from quac_server.parse.parse_qgs_xml import parse_qgs_xml


def _project(layer_xml: str) -> str:
    return (
        '<qgis version="3.44.8-Solothurn" projectname="Form on add">'
        '<projectCrs><spatialrefsys><authid>EPSG:4326</authid></spatialrefsys></projectCrs>'
        '<layer-tree-group><layer-tree-layer id="trees_1" name="Trees" checked="Qt::Checked"/></layer-tree-group>'
        '<projectlayers><maplayer type="vector" geometry="Point">'
        '<id>trees_1</id><layername>Trees</layername><datasource>./trees.geojson</datasource><provider>ogr</provider>'
        '<srs><spatialrefsys><authid>EPSG:4326</authid></spatialrefsys></srs>'
        f'{layer_xml}'
        '</maplayer></projectlayers></qgis>'
    )


def _collection(layer_xml: str) -> dict:
    return generate_stac_catalogue(parse_qgs_xml(_project(layer_xml)))['collections'][0]


def _suppress(value: str) -> str:
    return f'<featformsuppress>{value}</featformsuppress>'


class FormOnAdd(unittest.TestCase):
    def test_writes_hide_for_1_and_show_for_2(self) -> None:
        self.assertEqual(_collection(_suppress('1'))[QUAC_FORM_ON_ADD_FIELD], 'hide')
        self.assertEqual(_collection(_suppress(' 2 '))[QUAC_FORM_ON_ADD_FIELD], 'show')

    def test_writes_nothing_for_the_users_own_setting_no_element_or_another_value(self) -> None:
        for xml in (_suppress('0'), '', _suppress(''), _suppress('3'), _suppress('-1'), _suppress('1.5'), _suppress('hide'), _suppress('١')):
            with self.subTest(xml=xml):
                self.assertNotIn(QUAC_FORM_ON_ADD_FIELD, _collection(xml))

    def test_the_plugin_on_qgis_server_serves_it(self) -> None:
        served = generate_server_stac_catalogue(parse_qgs_xml(_project(_suppress('1'))), 'https://qgis.example.com/ows')
        collections = served.get('collections', [])
        self.assertTrue(collections)
        self.assertEqual(collections[0][QUAC_FORM_ON_ADD_FIELD], 'hide')


if __name__ == '__main__':
    unittest.main()
