"""The logo variables, field rules and hidden fields the project file's catalogue records, as the JavaScript records them."""

from __future__ import annotations

import unittest
from pathlib import Path
from xml.sax.saxutils import quoteattr

from quac_server.generate.stac_catalogue import QUAC_LOGO_LEFT_OUT_FIELD, _project_logos, generate_stac_catalogue
from quac_server.parse.parse_qgs_xml import parse_qgs_xml

EXAMPLES = Path(__file__).resolve().parents[2] / 'quac' / 'spec' / 'examples'


def _columns(example: str) -> dict[str, dict]:
    catalogue = generate_stac_catalogue(parse_qgs_xml((EXAMPLES / example / 'project.qgs').read_text(encoding='utf-8')))
    return {column['name']: column for column in catalogue['collections'][0]['table:columns']}


class LogosLeftOut(unittest.TestCase):
    def test_gives_each_reason_by_the_variable_never_its_value(self) -> None:
        cases = {
            '/home/someone/logo.svg': 'not_relative',
            'C:\\Maps\\logo.svg': 'not_relative',
            'https://example.test/logo.svg': 'not_relative',
            'brand/../../logo.svg': 'outside_folder',
            'logo.gif': 'not_an_image',
            'brand/..': 'not_an_image',
        }
        for value, reason in cases.items():
            links, left_out = _project_logos({'quac_logo': value})
            self.assertEqual((links, left_out), ([], [{'variable': 'quac_logo', 'reason': reason}]), value)

    def test_lists_a_dark_logo_without_its_logo_and_nothing_where_each_is_linked(self) -> None:
        self.assertEqual(_project_logos({'quac_logo_dark': 'dark.svg'}), ([], [{'variable': 'quac_logo_dark', 'reason': 'no_logo'}]))
        links, left_out = _project_logos({'quac_logo': 'logo.svg', 'quac_logo_dark': 'dark.svg', 'other': 'x'})
        self.assertEqual((len(links), left_out), (2, []))
        self.assertEqual(_project_logos({'quac_logo': '  '}), ([], []))

    def test_writes_the_field_on_the_top_level_catalog(self) -> None:
        catalogue = generate_stac_catalogue(parse_qgs_xml((EXAMPLES / 'logo-left-out' / 'project.qgs').read_text(encoding='utf-8')))
        self.assertEqual(catalogue[QUAC_LOGO_LEFT_OUT_FIELD], [{'variable': 'quac_logo', 'reason': 'not_relative'}, {'variable': 'quac_logo_dark', 'reason': 'not_an_image'}])
        self.assertNotIn('example.test', str(catalogue))


class FieldRulesLeftOut(unittest.TestCase):
    def test_lists_each_rule_the_catalogue_leaves_out(self) -> None:
        columns = _columns('rules-left-out')
        self.assertEqual(columns['condition']['quac:rules_left_out'], [{'rule': 'widget', 'text': 'Enumeration'}])
        self.assertEqual(columns['species']['quac:rules_left_out'], [{'rule': 'constraint', 'text': 'array_length(string_to_array("species", \',\')) < 3', 'strength': 'enforced'}])
        self.assertEqual(columns['planted']['quac:rules_left_out'], [{'rule': 'default', 'text': 'make_date(2020, 1, 1)'}])
        self.assertEqual(columns['zone']['quac:rules_left_out'], [{'rule': 'value_relation'}])
        self.assertNotIn('quac:value_relation', columns['zone'])
        self.assertEqual(columns['zone_trees']['quac:rules_left_out'], [{'rule': 'computed', 'text': 'count("species", group_by:="zone")'}])
        self.assertEqual(columns['zone_trees']['quac:computed'], {'expression': 'count("species", group_by:="zone")'})


def _constraint_column(expression: str) -> dict:
    """The `notes` column of a one-layer project whose constraint expression on it warns."""
    xml = (
        '<?xml version="1.0" encoding="UTF-8"?><qgis version="3.44.8-Solothurn" projectname="Rules">'
        '<projectCrs><spatialrefsys><authid>EPSG:4326</authid></spatialrefsys></projectCrs>'
        '<projectlayers><maplayer type="vector" geometry="Point"><id>assets_1</id><layername>Assets</layername>'
        '<datasource>./assets.geojson</datasource><provider>ogr</provider>'
        '<srs><spatialrefsys><authid>EPSG:4326</authid></spatialrefsys></srs>'
        '<fieldConfiguration><field name="notes" configurationFlags="NoFlag"><editWidget type="TextEdit"><config><Option/></config></editWidget></field></fieldConfiguration>'
        '<constraints><constraint field="notes" constraints="4" notnull_strength="0" unique_strength="0" exp_strength="2"/></constraints>'
        f'<constraintExpressions><constraint field="notes" exp={quoteattr(expression)} desc="Later than today"/></constraintExpressions>'
        '</maplayer></projectlayers>'
        '<layer-tree-group><layer-tree-layer id="assets_1" checked="Qt::Checked" name="Assets"/></layer-tree-group></qgis>'
    )
    catalogue = generate_stac_catalogue(parse_qgs_xml(xml))
    return next(column for column in catalogue['collections'][0]['table:columns'] if column['name'] == 'notes')


class ConstraintsWithNow(unittest.TestCase):
    def test_keeps_a_comparison_with_now_as_a_default_reads_it(self) -> None:
        expression = '"planted" IS NULL OR "planted" <= now()'
        column = _constraint_column(expression)
        self.assertEqual(column['quac:constraints'], {'expression': {'expression': expression, 'description': 'Later than today', 'strength': 'warn'}})
        self.assertNotIn('quac:rules_left_out', column)

    def test_leaves_out_now_used_as_text(self) -> None:
        column = _constraint_column('"notes" <> to_string(now())')
        self.assertNotIn('quac:constraints', column)
        self.assertEqual(column['quac:rules_left_out'], [{'rule': 'constraint', 'text': '"notes" <> to_string(now())', 'strength': 'warn'}])


class QgisServerHidden(unittest.TestCase):
    def test_names_the_services_that_hide_each_field_wms_first(self) -> None:
        columns = _columns('qgis-server-hidden')
        self.assertEqual({name: column.get('quac:qgis_server_hidden') for name, column in columns.items()}, {
            'parcel_id': None,
            'owner_phone': ['wfs'],
            'valuation': ['wms'],
            'owner_email': ['wms', 'wfs'],
        })


if __name__ == '__main__':
    unittest.main()
