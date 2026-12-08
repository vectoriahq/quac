"""
A Relation Reference widget's settings through to `quac:relation_reference`:
the cases `relationReference.test.ts` checks the JavaScript against, on the
`relation-reference` example's project.
"""

from __future__ import annotations

import re
import unittest
from typing import Any

from quac_server import parse_qgs_xml
from quac_server.generate.stac_catalogue import generate_stac_catalogue

from .declared import QUAC_PACKAGE

EXAMPLE = QUAC_PACKAGE / 'spec' / 'examples' / 'relation-reference' / 'project.qgs'
PROJECT = EXAMPLE.read_text(encoding='utf-8')
OPTION_MAP = re.compile(r'(<editWidget type="RelationReference">\s*<config>\s*<Option type="Map">)[\s\S]*?(</Option>\s*</config>)')


def tree_id_reference(options: str) -> dict[str, Any]:
    """The `tree_id` column's `quac:relation_reference`, with the widget's whole option map replaced by its relation and `options`."""
    xml = OPTION_MAP.sub(lambda match: f'{match.group(1)}<Option type="QString" value="tree_inspections" name="Relation"/>{options}{match.group(2)}', PROJECT)
    catalogue = generate_stac_catalogue(parse_qgs_xml(xml))
    inspections = next(collection for collection in catalogue['collections'] if collection['id'] == 'inspections_1')
    column = next(column for column in inspections['table:columns'] if column['name'] == 'tree_id')
    return column['quac:relation_reference']


class RelationReferenceSettings(unittest.TestCase):
    def test_carries_the_settings_qgis_saves_off_their_defaults(self) -> None:
        reference = tree_id_reference('''
            <Option type="StringList" name="FilterFields"><Option type="QString" value="district"/><Option type="QString" value=" species "/></Option>
            <Option type="bool" value="true" name="ChainFilters"/>
            <Option type="QString" value="&quot;planted&quot;" name="OrderExpression"/>
            <Option type="bool" value="true" name="OrderDescending"/>
            <Option type="bool" value="true" name="MapIdentification"/>
            <Option type="bool" value="true" name="ShowForm"/>
            <Option type="bool" value="false" name="ShowOpenFormButton"/>
            <Option type="bool" value="true" name="AllowAddFeatures"/>
            <Option type="bool" value="true" name="ReadOnly"/>
            <Option type="bool" value="true" name="FetchLimitActive"/>
            <Option type="int" value="50" name="FetchLimitNumber"/>''')
        self.assertEqual(reference, {
            'relation': 'tree_inspections',
            'allow_null': True,
            'filter_fields': ['district', 'species'],
            'chain_filters': True,
            'order_expression': '"planted"',
            'descending': True,
            'map_identification': True,
            'show_form': True,
            'show_open_form_button': False,
            'allow_add_features': True,
            'read_only': True,
            'fetch_limit': 50,
        })

    def test_writes_none_at_qgis_defaults(self) -> None:
        reference = tree_id_reference('''
            <Option name="FilterFields"/>
            <Option type="bool" value="true" name="ChainFilters"/>
            <Option type="bool" value="true" name="ShowOpenFormButton"/>
            <Option type="bool" value="false" name="FetchLimitActive"/>
            <Option type="int" value="50" name="FetchLimitNumber"/>
            <Option type="QString" value="" name="OrderExpression"/>''')
        self.assertEqual(reference, {'relation': 'tree_inspections', 'allow_null': True})


if __name__ == '__main__':
    unittest.main()
