"""The project variables whose names start with `quac_`, which the project file's catalogue writes as `quac:variables`, as the JavaScript writes them."""

from __future__ import annotations

import json
import unittest
from html import escape

from quac.access import LayerAnswer, apply_access
from quac_server import generate_server_stac_catalogue
from quac_server.generate.stac_catalogue import QUAC_VARIABLES_FIELD, generate_stac_catalogue
from quac_server.parse.parse_qgs_xml import parse_qgs_xml


def _project(variables: list[tuple[str, str]]) -> str:
    names = ''.join(f'<value>{escape(name)}</value>' for name, _ in variables)
    values = ''.join(f'<value>{escape(value)}</value>' for _, value in variables)
    return f'<qgis version="3.44.8"><properties><Variables><variableNames type="QStringList">{names}</variableNames><variableValues type="QStringList">{values}</variableValues></Variables></properties></qgis>'


def _catalogue(variables: list[tuple[str, str]]) -> dict:
    return generate_stac_catalogue(parse_qgs_xml(_project(variables)))


class QuacVariables(unittest.TestCase):
    def test_writes_each_quac_variable_as_the_project_holds_it_in_its_order_and_no_other(self) -> None:
        catalogue = _catalogue([('quac_site_name', 'Riverside Park'), ('site_code', 'RP-04'), ('Quac_upper', 'x'), ('quacsite', 'y'), ('quac_blank', ''), ('quac_padded', ' a b ')])
        self.assertEqual(list(catalogue[QUAC_VARIABLES_FIELD].items()), [('quac_site_name', 'Riverside Park'), ('quac_blank', ''), ('quac_padded', ' a b ')])
        self.assertNotIn('RP-04', str(catalogue))

    def test_leaves_out_the_logo_variables(self) -> None:
        catalogue = _catalogue([('quac_logo', '/home/someone/logo.svg'), ('quac_logo_dark', 'images/dark.svg'), ('quac_logo_small', 's.svg')])
        self.assertEqual(catalogue[QUAC_VARIABLES_FIELD], {'quac_logo_small': 's.svg'})
        self.assertNotIn('/home/someone', str(catalogue))

    def test_writes_none_where_the_project_sets_no_quac_variable(self) -> None:
        self.assertNotIn(QUAC_VARIABLES_FIELD, _catalogue([]))
        self.assertNotIn(QUAC_VARIABLES_FIELD, _catalogue([('site_code', 'RP-04'), ('quac_logo', 'logo.svg')]))

    def test_the_plugin_on_qgis_server_serves_them_leaving_out_the_same_ones(self) -> None:
        project = parse_qgs_xml(_project([('quac_site_name', 'Riverside Park'), ('site_code', 'RP-04'), ('quac_logo', 'images/logo.svg')]))
        served = generate_server_stac_catalogue(project, 'https://qgis.example.com/ows')
        self.assertEqual(served[QUAC_VARIABLES_FIELD], {'quac_site_name': 'Riverside Park'})
        self.assertNotIn('RP-04', json.dumps(served))


def _layer_project(names: list[str], values: list[str]) -> str:
    def items(entries: list[str]) -> str:
        return ''.join(f'<Option type="QString" value="{escape(entry)}"/>' for entry in entries)
    properties = (
        '<customproperties><Option type="Map">'
        f'<Option name="variableNames" type="StringList">{items(names)}</Option>'
        f'<Option name="variableValues" type="StringList">{items(values)}</Option>'
        '</Option></customproperties>'
    )
    return (
        '<qgis version="3.44.8-Solothurn" projectname="Layer variables">'
        '<projectCrs><spatialrefsys><authid>EPSG:4326</authid></spatialrefsys></projectCrs>'
        '<layer-tree-group><layer-tree-layer id="trees_1" name="Trees" checked="Qt::Checked"/></layer-tree-group>'
        '<projectlayers><maplayer type="vector" geometry="Point">'
        '<id>trees_1</id><layername>Trees</layername><datasource>./trees.geojson</datasource><provider>ogr</provider>'
        '<srs><spatialrefsys><authid>EPSG:4326</authid></spatialrefsys></srs>'
        f'{properties}'
        '</maplayer></projectlayers></qgis>'
    )


def _layer_collection(names: list[str], values: list[str]) -> dict:
    return generate_stac_catalogue(parse_qgs_xml(_layer_project(names, values)))['collections'][0]


class FieldControls(unittest.TestCase):
    def _controls(self, *values: str) -> list:
        """What `quac:control` says of a field whose `quac_control_<field>` variable holds each value, None where it is not written."""
        names = [f'field_{index}' for index in range(len(values))]
        fields = ''.join(f'<field configurationFlags="NoFlag" name="{name}"/>' for name in names)
        project = _layer_project([f'quac_control_{name}' for name in names], list(values)).replace('</maplayer>', f'<fieldConfiguration>{fields}</fieldConfiguration></maplayer>')
        columns = generate_stac_catalogue(parse_qgs_xml(project))['collections'][0]['table:columns']
        self.assertEqual([column['name'] for column in columns], names)
        return [column.get('quac:control') for column in columns]

    def test_writes_each_control_whatever_its_case_or_surrounding_spaces(self) -> None:
        self.assertEqual(self._controls('buttons', 'dropdown', 'suggestions'), ['buttons', 'dropdown', 'suggestions'])
        self.assertEqual(self._controls(' Buttons ', 'DROPDOWN', ' Suggestions '), ['buttons', 'dropdown', 'suggestions'])

    def test_writes_nothing_for_a_value_that_names_no_control(self) -> None:
        self.assertEqual(self._controls('radio', 'suggestion', ''), [None, None, None])


class LayerQuacVariables(unittest.TestCase):
    def test_writes_each_quac_variable_as_the_layer_holds_it_in_its_order_and_no_other(self) -> None:
        collection = _layer_collection(
            ['quac_survey_team', 'site_code', 'Quac_upper', 'quacteam', 'quac_blank', 'quac_padded'],
            ['North crew', 'RP-04', 'x', 'y', '', ' a b '],
        )
        self.assertEqual(list(collection[QUAC_VARIABLES_FIELD].items()), [('quac_survey_team', 'North crew'), ('quac_blank', ''), ('quac_padded', ' a b ')])
        self.assertNotIn('RP-04', str(collection))

    def test_leaves_the_variables_quac_reads_for_its_own_settings_to_their_readers(self) -> None:
        collection = _layer_collection(
            ['quac_icon', 'quac_added_message', 'quac_icon_species', 'quac_control_status', 'quac_no_data_height', 'quac_icon_', 'quac_iconic', 'quac_survey_team'],
            ['tabler:tree', 'Thanks', 'tabler:leaf', 'buttons', '-9999', 'x', 'kept', 'North crew'],
        )
        self.assertEqual(collection[QUAC_VARIABLES_FIELD], {'quac_iconic': 'kept', 'quac_survey_team': 'North crew'})
        self.assertEqual(collection['quac:added_message'], 'Thanks')
        self.assertIn('quac:icon', collection)

    def test_reads_as_qgis_does_stopping_where_the_values_run_out_a_name_given_twice_taking_its_later_value(self) -> None:
        collection = _layer_collection(['quac_a', 'quac_b', 'quac_a', 'quac_c'], ['1', '2', '3'])
        self.assertEqual(list(collection[QUAC_VARIABLES_FIELD].items()), [('quac_a', '3'), ('quac_b', '2')])

    def test_writes_none_where_the_layer_sets_no_such_variable(self) -> None:
        self.assertNotIn(QUAC_VARIABLES_FIELD, _layer_collection([], []))
        self.assertNotIn(QUAC_VARIABLES_FIELD, _layer_collection(['site_code', 'quac_icon'], ['RP-04', 'tabler:tree']))

    def test_the_plugin_on_qgis_server_serves_them_leaving_out_the_same_ones(self) -> None:
        served = generate_server_stac_catalogue(parse_qgs_xml(_layer_project(['quac_survey_team', 'site_code', 'quac_icon'], ['North crew', 'RP-04', 'tabler:tree'])), 'https://qgis.example.com/ows')
        self.assertEqual(served['collections'][0][QUAC_VARIABLES_FIELD], {'quac_survey_team': 'North crew'})
        self.assertNotIn('RP-04', json.dumps(served))

    def test_the_plugin_on_qgis_server_serves_no_variable_of_a_layer_it_does_not_serve(self) -> None:
        xml = _layer_project(['quac_survey_team'], ['North crew']).replace(
            '</projectlayers>',
            '</projectlayers><properties><WMSRestrictedLayers type="QStringList"><value>Trees</value></WMSRestrictedLayers></properties>',
        )
        served = generate_server_stac_catalogue(parse_qgs_xml(xml), 'https://qgis.example.com/ows')
        self.assertEqual(served.get('collections', []), [])
        self.assertNotIn('North crew', json.dumps(served))

    def test_a_person_who_may_not_read_the_layer_is_served_none_of_its_variables(self) -> None:
        served = generate_server_stac_catalogue(parse_qgs_xml(_layer_project(['quac_survey_team'], ['North crew'])), 'https://qgis.example.com/ows')
        theirs = apply_access(served, {'Trees': LayerAnswer(read=False)})
        self.assertEqual(theirs.get('collections', []), [])
        self.assertNotIn('North crew', json.dumps(theirs))


if __name__ == '__main__':
    unittest.main()
