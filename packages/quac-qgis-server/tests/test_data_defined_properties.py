"""
`parse_data_defined_field_properties` reads a static Alias or Comment as its
text in single quotes, as `parseDataDefinedFieldProperties` does
(`packages/quac/src/generate/fieldEditRules.test.ts`), which no example covers.
"""

from __future__ import annotations

import unittest
from xml.etree.ElementTree import fromstring  # nosec B405

from quac_server.parse.parse_data_defined_editable import parse_data_defined_editable, parse_data_defined_field_properties


def _layer(properties: str) -> str:
    return (
        '<maplayer><dataDefinedFieldProperties><field name="notes"><Option type="Map">'
        '<Option type="QString" value="" name="name"/>'
        f'<Option type="Map" name="properties">{properties}</Option>'
        '<Option type="QString" value="collection" name="type"/>'
        '</Option></field></dataDefinedFieldProperties></maplayer>'
    )


def _property(name: str, kind: int, key: str, value: str) -> str:
    return (
        f'<Option type="Map" name="{name}"><Option type="bool" value="true" name="active"/>'
        f'<Option type="QString" value="{value}" name="{key}"/><Option type="int" value="{kind}" name="type"/></Option>'
    )


class DataDefinedFieldProperties(unittest.TestCase):
    def test_static_alias_is_quoted_text_and_static_editable_a_boolean(self) -> None:
        layer = fromstring(_layer(  # nosec B314
            _property('dataDefinedAlias', 1, 'val', "Site's notes")
            + _property('dataDefinedEditable', 1, 'val', '0')
            + _property('dataDefinedCustomComment', 2, 'field', 'status')
        ))
        self.assertEqual(
            parse_data_defined_field_properties(layer),
            {'notes': {'editable': 'false', 'alias': "'Site''s notes'", 'comment': '"status"'}},
        )
        self.assertEqual(parse_data_defined_editable(layer), {'notes': 'false'})

    def test_blank_static_alias_is_left_out(self) -> None:
        layer = fromstring(_layer(_property('dataDefinedAlias', 1, 'val', ' ')))  # nosec B314
        self.assertEqual(parse_data_defined_field_properties(layer), {})


if __name__ == '__main__':
    unittest.main()
