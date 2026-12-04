"""
A layer's virtual fields, Open URL actions and reads of another layer by a
key, from the per-field examples (`packages/quac/spec/examples/`): what the
parser reads and what the project file's catalogue writes, each the value
`computedAndActions.test.ts` checks the JavaScript against.
"""

from __future__ import annotations

import unittest
from typing import Any

from quac_server import parse_qgs_xml
from quac_server.generate.stac_catalogue import generate_stac_catalogue
from quac_server.model.qgs_project import LayerAction, VirtualField

from .declared import QUAC_PACKAGE

EXAMPLES = QUAC_PACKAGE / 'spec' / 'examples'
GRADE = '("us_level" - "ds_level") / $length'
OPEN_DRAWING = '[% \'https://files.example.test/drawings/\' || "drawing_ref" || \'.pdf\' %]'
KEY_CONSTRAINT = '"us_level" >= attribute(get_feature(\'Pits\', \'pit_no\', "up_pit_no"), \'floor_level\')'
KEY_DEFAULT = 'attribute(get_feature(\'Pits\', \'pit_no\', "up_pit_no"), \'floor_level\')'


def xml_of(example: str) -> str:
    return (EXAMPLES / example / 'project.qgs').read_text(encoding='utf-8')


def collections_of(xml: str, **options: Any) -> list[dict[str, Any]]:
    return generate_stac_catalogue(parse_qgs_xml(xml, **options))['collections']


def column_of(collection: dict[str, Any], name: str) -> dict[str, Any]:
    return next(column for column in collection['table:columns'] if column['name'] == name)


class VirtualFields(unittest.TestCase):
    def test_are_read_from_the_project_with_the_type_qgis_saves(self) -> None:
        self.assertEqual(parse_qgs_xml(xml_of('computed')).layers[0].virtual_fields, [VirtualField(name='grade', expression=GRADE, type=6, type_name='double precision')])
        self.assertEqual(parse_qgs_xml(xml_of('actions')).layers[0].virtual_fields, [])

    def test_leave_out_a_field_with_a_blank_expression(self) -> None:
        blank = xml_of('computed').replace('expression="(&quot;us_level&quot; - &quot;ds_level&quot;) / $length"', 'expression="  "')
        self.assertEqual(parse_qgs_xml(blank).layers[0].virtual_fields, [])
        self.assertEqual(column_of(collections_of(blank)[0], 'grade'), {'name': 'grade', 'title': 'Grade'})

    def test_become_computed_columns_no_one_can_change(self) -> None:
        pipes = collections_of(xml_of('computed'))[0]
        self.assertEqual(list(column_of(pipes, 'grade').items()), [
            ('name', 'grade'),
            ('type', 'double'),
            ('title', 'Grade'),
            ('quac:editable', False),
            ('quac:computed', {'expression': GRADE}),
            ('data_type', 'float64'),
        ])
        self.assertEqual(column_of(pipes, 'us_level'), {'name': 'us_level'})
        self.assertEqual([column['name'] for column in pipes['table:columns']], ['us_level', 'ds_level', 'grade'])

    def test_are_written_where_qgis_did_not_list_them_among_the_fields(self) -> None:
        unlisted = xml_of('computed').replace('<field configurationFlags="NoFlag" name="grade"/>', '').replace('<alias field="grade" index="2" name="Grade"/>', '')
        self.assertEqual(column_of(collections_of(unlisted)[0], 'grade')['quac:computed'], {'expression': GRADE})

    def test_take_each_type_qgis_saves(self) -> None:
        def typed(number: str, type_name: str) -> Any:
            xml = xml_of('computed').replace('typeName="double precision" name="grade" type="6"', f'typeName="{type_name}" name="grade" type="{number}"')
            return column_of(collections_of(xml)[0], 'grade').get('type')

        self.assertEqual(typed('2', 'integer'), 'int')
        self.assertEqual(typed('4', 'int8'), 'long')
        self.assertEqual(typed('10', 'string'), 'string')
        self.assertEqual(typed('1', 'bool'), 'boolean')
        self.assertEqual(typed('14', 'date'), 'date')
        self.assertEqual(typed('16', 'datetime'), 'timestamp')
        self.assertEqual(typed('12', 'Binary'), 'binary')
        self.assertIsNone(typed('', ''))


class OpenUrlActions(unittest.TestCase):
    def test_are_read_from_the_project_every_other_type_left_out(self) -> None:
        self.assertEqual(parse_qgs_xml(xml_of('actions')).layers[0].actions, [LayerAction(name='Open drawing', address=OPEN_DRAWING)])
        self.assertEqual(parse_qgs_xml(xml_of('computed')).layers[0].actions, [])

    def test_leave_out_an_action_with_a_blank_name(self) -> None:
        self.assertEqual(parse_qgs_xml(xml_of('actions').replace('name="Open drawing"', 'name=" "')).layers[0].actions, [])

    def test_are_written_on_the_collection(self) -> None:
        self.assertEqual(collections_of(xml_of('actions'))[0]['quac:actions'], [{'name': 'Open drawing', 'address': OPEN_DRAWING}])
        self.assertNotIn('quac:actions', collections_of(xml_of('computed'))[0])


class KeyLookups(unittest.TestCase):
    def setUp(self) -> None:
        self.xml = xml_of('key-lookup').replace(
            '<constraints>',
            '<defaults><default field="us_level" expression="attribute(get_feature(\'Pits\', \'pit_no\', &quot;up_pit_no&quot;), \'floor_level\')" applyOnUpdate="0"/></defaults><constraints>',
        )

    def test_are_left_out_unless_the_caller_asks_for_them(self) -> None:
        for options in ({}, {'key_lookups': False}):
            with self.subTest(options=options):
                self.assertEqual(column_of(collections_of(self.xml, **options)[0], 'us_level'), {
                    'name': 'us_level',
                    'quac:rules_left_out': [{'rule': 'default', 'text': KEY_DEFAULT}, {'rule': 'constraint', 'text': KEY_CONSTRAINT, 'strength': 'enforced'}],
                })

    def test_are_kept_where_the_caller_asks_for_them(self) -> None:
        self.assertEqual(column_of(collections_of(self.xml, key_lookups=True)[0], 'us_level'), {
            'name': 'us_level',
            'quac:default': {'kind': 'expression', 'expression': KEY_DEFAULT, 'on_update': False},
            'quac:constraints': {'expression': {'expression': KEY_CONSTRAINT, 'description': 'Not below the floor of the upstream pit', 'strength': 'enforced'}},
        })


if __name__ == '__main__':
    unittest.main()
