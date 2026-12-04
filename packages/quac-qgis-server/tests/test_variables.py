"""The project variables whose names start with `quac_`, which the project file's catalogue writes as `quac:variables`, as the JavaScript writes them."""

from __future__ import annotations

import unittest
from html import escape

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

    def test_the_plugin_on_qgis_server_does_not_serve_them(self) -> None:
        project = parse_qgs_xml(_project([('quac_site_name', 'Riverside Park')]))
        self.assertNotIn(QUAC_VARIABLES_FIELD, generate_server_stac_catalogue(project, 'https://qgis.example.com/ows'))


if __name__ == '__main__':
    unittest.main()
