"""
A Checkbox widget's states through to `quac:checkbox` on the column of the
project file's catalogue (`generate_stac_catalogue`): the cases
`widgetEditRules.test.ts` checks the JavaScript against. The served catalogue
has no `quac:checkbox`, as `declared_fields.json` lists it.
"""

from __future__ import annotations

import unittest

from quac_server import parse_qgs_xml
from quac_server.generate.stac_catalogue import generate_stac_catalogue

Y = '<Option type="QString" value="Y" name="CheckedState"/>'
EMPTY_CHECKED = '<Option type="QString" value="" name="CheckedState"/>'
EMPTY_UNCHECKED = '<Option type="QString" value="" name="UncheckedState"/>'


def _project(options: str):
    """A one-layer project whose field `heritage` has a Checkbox widget holding `options`."""
    return parse_qgs_xml(
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<qgis version="3.44.8-Solothurn" projectname="Widgets">'
        '<projectCrs><spatialrefsys><authid>EPSG:4326</authid></spatialrefsys></projectCrs>'
        '<projectlayers><maplayer type="vector" geometry="Point">'
        '<id>assets_1</id><layername>Assets</layername>'
        '<datasource>./assets.geojson</datasource><provider>ogr</provider>'
        '<srs><spatialrefsys><authid>EPSG:4326</authid></spatialrefsys></srs>'
        '<fieldConfiguration><field name="heritage" configurationFlags="NoFlag"><editWidget type="CheckBox"><config>'
        f'<Option type="Map">{options}</Option></config></editWidget></field></fieldConfiguration>'
        '</maplayer></projectlayers>'
        '<layer-tree-group><layer-tree-layer id="assets_1" checked="Qt::Checked" name="Assets"/></layer-tree-group>'
        '</qgis>'
    )


class CheckboxStates(unittest.TestCase):
    def test_tells_an_empty_unchecked_state_from_one_not_set(self) -> None:
        cases = (
            ('empty text beside a Checked state', Y + EMPTY_UNCHECKED, {'checked': 'Y', 'unchecked': ''}),
            ('unset beside a Checked state', Y + '<Option type="invalid" name="UncheckedState"/>', {'checked': 'Y'}),
            ('absent beside a Checked state', Y, {'checked': 'Y'}),
            ('both empty', EMPTY_CHECKED + EMPTY_UNCHECKED, {}),
            ('set beside an empty Checked state', EMPTY_CHECKED + '<Option type="QString" value="N" name="UncheckedState"/>', {'unchecked': 'N'}),
        )
        for label, options, expected in cases:
            with self.subTest(label):
                (column,) = generate_stac_catalogue(_project(options))['collections'][0]['table:columns']
                self.assertEqual(column['quac:checkbox'], expected)


if __name__ == '__main__':
    unittest.main()
