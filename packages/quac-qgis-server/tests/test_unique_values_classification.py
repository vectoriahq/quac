"""
The Unique Values and Classification widgets through to `quac:unique_values`
and `quac:values` on the column of the project file's catalogue
(`generate_stac_catalogue`): the cases `uniqueValuesClassification.test.ts`
checks the JavaScript against. The served catalogue keeps `quac:values` alone
of these, as `declared_fields.json` lists it.
"""

from __future__ import annotations

import unittest

from quac_server import generate_server_stac_catalogue, parse_qgs_xml
from quac_server.generate.stac_catalogue import generate_stac_catalogue

SERVER = 'https://qgis.example.test/ows'

CLASSIFICATION = '<field name="priority" configurationFlags="NoFlag"><editWidget type="Classification"><config><Option/></config></editWidget></field>'

CATEGORIES = (
    '<category uuid="{1}" label="Urgent (Offensive)" render="true" value="Urgent (Offensive)" type="string" symbol="0"/>'
    '<category uuid="{2}" label="" render="true" value="Routine" type="string" symbol="1"/>'
    '<category uuid="{3}" label="Two kinds" render="true" symbol="2"><val value="a" type="string"/><val value="b" type="string"/></category>'
    '<category uuid="{4}" label="Other" render="false" value="NULL" type="NULL" symbol="3"/>'
    '<category uuid="{5}" label="" render="true" value="" type="string" symbol="4"/>'
)


def _unique_values(name: str, editable: str) -> str:
    return (
        f'<field name="{name}" configurationFlags="NoFlag"><editWidget type="UniqueValues"><config>'
        f'<Option type="Map"><Option type="bool" value="{editable}" name="Editable"/></Option>'
        '</config></editWidget></field>'
    )


def _renderer(kind: str, categories: str) -> str:
    return f'<renderer-v2 type="{kind}" attr="kind" forceraster="0" symbollevels="0" enableorderby="0"><categories>{categories}</categories><symbols/></renderer-v2>'


def _project(fields_xml: str, style_xml: str = ''):
    """A one-layer project holding `fields_xml`, with `style_xml` inside its `<maplayer>`."""
    return parse_qgs_xml(
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<qgis version="3.44.8-Solothurn" projectname="Widgets">'
        '<projectCrs><spatialrefsys><authid>EPSG:4326</authid></spatialrefsys></projectCrs>'
        '<projectlayers><maplayer type="vector" geometry="Point">'
        '<id>assets_1</id><layername>Assets</layername>'
        '<datasource>./assets.geojson</datasource><provider>ogr</provider>'
        '<srs><spatialrefsys><authid>EPSG:4326</authid></spatialrefsys></srs>'
        f'{style_xml}<fieldConfiguration>{fields_xml}</fieldConfiguration>'
        '</maplayer></projectlayers>'
        '<layer-tree-group><layer-tree-layer id="assets_1" checked="Qt::Checked" name="Assets"/></layer-tree-group>'
        '</qgis>'
    )


def _columns(catalogue: dict) -> dict[str, dict]:
    return {column['name']: column for column in catalogue['collections'][0].get('table:columns', [])}


def _file_columns(fields_xml: str, style_xml: str = '') -> dict[str, dict]:
    """The columns of the project file's catalogue."""
    return _columns(generate_stac_catalogue(_project(fields_xml, style_xml)))


def _served_columns(fields_xml: str, style_xml: str = '') -> dict[str, dict]:
    """The columns of the catalogue QGIS Server serves."""
    return _columns(generate_server_stac_catalogue(_project(fields_xml, style_xml), SERVER))


class UniqueValuesOnAColumn(unittest.TestCase):
    def test_writes_an_empty_object_for_a_list_and_editable_for_editable(self) -> None:
        columns = _file_columns(_unique_values('species', 'false') + _unique_values('surveyor', 'true'))
        self.assertEqual(columns['species']['quac:unique_values'], {})
        self.assertEqual(columns['surveyor']['quac:unique_values'], {'editable': True})
        self.assertNotIn('quac:rules_left_out', columns['species'])


class ClassificationOnAColumn(unittest.TestCase):
    def test_lists_the_active_style_categories_as_qgis_does(self) -> None:
        expected = [
            {'value': 'Urgent (Offensive)', 'label': 'Urgent (Offensive)'},
            {'value': 'Routine', 'label': 'Routine'},
            {'value': '', 'label': 'Two kinds'},
            {'value': '', 'label': 'Other'},
        ]
        style = _renderer('categorizedSymbol', CATEGORIES)
        columns = _file_columns(CLASSIFICATION, style)
        self.assertEqual(columns['priority']['quac:values'], expected)
        self.assertNotIn('quac:rules_left_out', columns['priority'])
        self.assertEqual(_served_columns(CLASSIFICATION, style)['priority']['quac:values'], expected)

    def test_writes_nothing_and_is_left_out_without_a_categorised_style(self) -> None:
        for style in (_renderer('graduatedSymbol', CATEGORIES), _renderer('categorizedSymbol', ''), ''):
            columns = _file_columns(CLASSIFICATION, style)
            self.assertNotIn('quac:values', columns['priority'])
            self.assertEqual(columns['priority']['quac:rules_left_out'], [{'rule': 'widget', 'text': 'Classification'}])


if __name__ == '__main__':
    unittest.main()
