"""
A layer's virtual fields, Open URL actions and reads of another layer by a
key, from the per-field examples (`packages/quac/spec/examples/`): what the
parser reads and what the project file's catalogue writes, each the value
`computedAndActions.test.ts` checks the JavaScript against.
"""

from __future__ import annotations

import re
import unittest
from typing import Any

from quac_server import parse_qgs_xml
from quac_server.generate.server_stac_catalogue import generate_server_stac_catalogue
from quac_server.generate.stac_catalogue import generate_stac_catalogue
from quac_server.model.qgs_project import FieldRuleLeftOut, LayerAction, VirtualField

from quac_server.parse.qgis_expression import KeyAggregateForms

from .declared import QUAC_PACKAGE

EXAMPLES = QUAC_PACKAGE / 'spec' / 'examples'
GRADE = '("us_level" - "ds_level") / $length'
OPEN_DRAWING = '[% \'https://files.example.test/drawings/\' || "drawing_ref" || \'.pdf\' %]'
REPORT_FAULT = 'https://faults.example.test/new?pipe=[% "drawing_ref" %]'
OPEN_ICON = ':/images/themes/default/mActionOpen.svg'
FAULT_ICON = 'https://icons.example.test/fault.svg'
KEY_CONSTRAINT = '"us_level" >= attribute(get_feature(\'Pits\', \'pit_no\', "up_pit_no"), \'floor_level\')'
KEY_DEFAULT = 'attribute(get_feature(\'Pits\', \'pit_no\', "up_pit_no"), \'floor_level\')'
# Virtual field expressions `read_qgis_expression(expression, geometry=True)` cannot read, each as `computedAndActions.test.ts` lists them too.
UNREADABLE_COMPUTED = [
    'sum("us_level")',
    'aggregate(\'Pits\', \'max\', "floor_level")',
    '"us_level" - @pit_floor',
    KEY_DEFAULT,
    'current_value(\'us_level\')',
    '"us_level" -',
]


def xml_of(example: str) -> str:
    return (EXAMPLES / example / 'project.qgs').read_text(encoding='utf-8')


def collections_of(xml: str, **options: Any) -> list[dict[str, Any]]:
    return generate_stac_catalogue(parse_qgs_xml(xml, **options))['collections']


def column_of(collection: dict[str, Any], name: str) -> dict[str, Any]:
    return next(column for column in collection['table:columns'] if column['name'] == name)


def with_grade(expression: str) -> str:
    """The computed example with its expression replaced, the replacement escaped as QGIS writes an attribute."""
    escaped = expression.replace('&', '&amp;').replace('"', '&quot;').replace('<', '&lt;')
    return xml_of('computed').replace('expression="(&quot;us_level&quot; - &quot;ds_level&quot;) / $length"', f'expression="{escaped}"')


class VirtualFields(unittest.TestCase):
    def test_are_read_from_the_project_with_the_type_qgis_saves(self) -> None:
        self.assertEqual(parse_qgs_xml(xml_of('computed')).layers[0].virtual_fields, [VirtualField(name='grade', expression=GRADE, type=6, type_name='double precision', length=-1, precision=0)])
        self.assertEqual(parse_qgs_xml(xml_of('computed-precision')).layers[0].virtual_fields, [VirtualField(name='area_ha', expression='"area_m2" / 10000', type=6, type_name='double precision', length=10, precision=2)])
        self.assertEqual(parse_qgs_xml(xml_of('actions')).layers[0].virtual_fields, [])

    def test_read_a_length_and_a_precision_as_qgis_reads_them(self) -> None:
        def sized(length: str, precision: str) -> tuple[int, int]:
            xml = xml_of('computed-precision').replace('length="10"', f'length="{length}"').replace('precision="2"', f'precision="{precision}"')
            field = parse_qgs_xml(xml).layers[0].virtual_fields[0]
            return field.length, field.precision

        self.assertEqual(sized(' 12 ', '+3'), (12, 3))
        self.assertEqual(sized('', 'two'), (0, 0))
        self.assertEqual(sized('1.5', '99999999999'), (0, 0))
        self.assertEqual(sized('١', '2'), (0, 2))

    def test_write_the_length_and_precision_qgis_holds_the_value_to(self) -> None:
        parcels = collections_of(xml_of('computed-precision'))[0]
        self.assertEqual(column_of(parcels, 'area_ha'), {
            'name': 'area_ha',
            'type': 'double',
            'data_type': 'float64',
            'title': 'Area (ha)',
            'quac:editable': False,
            'quac:computed': {'expression': '"area_m2" / 10000'},
            'quac:length': 10,
            'quac:precision': 2,
        })
        grade = column_of(collections_of(xml_of('computed'))[0], 'grade')
        self.assertNotIn('quac:length', grade)
        self.assertNotIn('quac:precision', grade)

        def as_type(number: str, type_name: str) -> dict[str, Any]:
            xml = xml_of('computed-precision').replace('typeName="double precision"', f'typeName="{type_name}"').replace('type="6"', f'type="{number}"')
            return column_of(collections_of(xml)[0], 'area_ha')

        self.assertEqual(as_type('2', 'integer').get('quac:length'), 10)
        self.assertNotIn('quac:precision', as_type('2', 'integer'))
        self.assertEqual(as_type('10', 'string').get('quac:length'), 10)
        self.assertNotIn('quac:length', as_type('14', 'date'))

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


class ComputedRulesLeftOut(unittest.TestCase):
    def test_list_an_expression_a_reader_cannot_read_and_still_write_it(self) -> None:
        for expression in UNREADABLE_COMPUTED:
            self.assertEqual(parse_qgs_xml(with_grade(expression)).layers[0].field_rules_left_out, {'grade': [FieldRuleLeftOut(rule='computed', text=expression)]}, expression)
            grade = column_of(collections_of(with_grade(expression))[0], 'grade')
            self.assertEqual(grade['quac:computed'], {'expression': expression}, expression)
            self.assertEqual(grade['quac:rules_left_out'], [{'rule': 'computed', 'text': expression}], expression)

    def test_do_not_list_an_expression_that_reads_by_a_key_in_a_form_the_caller_answers(self) -> None:
        one = 'aggregate(\'Pits\', \'max\', "floor_level", "pit_no" = attribute(@parent, \'up_pit_no\'))'
        several = one.replace('))', ') AND "area" = attribute(@parent, \'area\'))')
        distance = one.replace('"floor_level"', "distance(transform($geometry, 'EPSG:4326', 'EPSG:7899'), transform(geometry(@parent), 'EPSG:4326', 'EPSG:7899'))")

        def listed(**options: Any) -> list[str]:
            found = []
            for expression in (KEY_DEFAULT, one, several, distance):
                grade = column_of(collections_of(with_grade(expression), **options)[0], 'grade')
                self.assertEqual(grade['quac:computed'], {'expression': expression})
                if 'quac:rules_left_out' in grade:
                    self.assertEqual(grade['quac:rules_left_out'], [{'rule': 'computed', 'text': expression}])
                    found.append(expression)
            return found

        every = KeyAggregateForms(several_keys=True, distance=True)
        self.assertEqual(listed(), [KEY_DEFAULT, one, several, distance])
        self.assertEqual(listed(key_lookups=True), [one, several, distance])
        self.assertEqual(listed(key_aggregates=True), [KEY_DEFAULT, several, distance])
        self.assertEqual(listed(key_aggregates=KeyAggregateForms(several_keys=True)), [KEY_DEFAULT, distance])
        self.assertEqual(listed(key_lookups=True, key_aggregates=every), [])
        # Every other expression a computed column cannot use is listed as before.
        for expression in UNREADABLE_COMPUTED:
            if expression != KEY_DEFAULT:
                grade = column_of(collections_of(with_grade(expression), key_lookups=True, key_aggregates=every)[0], 'grade')
                self.assertEqual(grade['quac:rules_left_out'], [{'rule': 'computed', 'text': expression}], expression)

    def test_list_none_for_an_expression_a_reader_can_read(self) -> None:
        self.assertEqual(parse_qgs_xml(xml_of('computed')).layers[0].field_rules_left_out, {})
        self.assertEqual(parse_qgs_xml(with_grade('"us_level" - "ds_level"')).layers[0].field_rules_left_out, {})
        self.assertNotIn('quac:rules_left_out', column_of(collections_of(xml_of('computed'))[0], 'grade'))

    def test_are_listed_in_the_project_files_catalogue_and_not_in_a_served_catalogue(self) -> None:
        # A served catalogue lists no `computed` rule, because the server gives every virtual field's values.
        for expression in UNREADABLE_COMPUTED:
            self.assertEqual(column_of(collections_of(with_grade(expression))[0], 'grade')['quac:rules_left_out'], [{'rule': 'computed', 'text': expression}], expression)
            served = generate_server_stac_catalogue(parse_qgs_xml(with_grade(expression)), 'https://qgis.example.test/ows')['collections'][0]
            self.assertNotIn('quac:rules_left_out', column_of(served, 'grade'), expression)

    def test_list_none_in_a_served_catalogue_where_a_readable_expression_uses_a_hidden_field(self) -> None:
        shown = '<field configurationFlags="NoFlag" name="ds_level"/>'
        self.assertIn(shown, xml_of('computed'))
        hidden = xml_of('computed').replace(shown, '<field configurationFlags="HideFromWms|HideFromWfs" name="ds_level"/>')
        served = generate_server_stac_catalogue(parse_qgs_xml(hidden), 'https://qgis.example.test/ows')['collections'][0]
        self.assertEqual([column['name'] for column in served['table:columns']], ['us_level', 'grade'])
        self.assertNotIn('quac:rules_left_out', column_of(served, 'grade'))


class OpenUrlActions(unittest.TestCase):
    def test_are_read_from_the_project_every_other_type_left_out(self) -> None:
        self.assertEqual(parse_qgs_xml(xml_of('actions')).layers[0].actions, [
            LayerAction(name='Open drawing', address=OPEN_DRAWING, short_name='Drawing', icon=OPEN_ICON, scopes=('Canvas', 'Feature'), id='{0b9b8a91-2547-4611-9851-8279358fbe6c}'),
            LayerAction(name='Report a fault', address=REPORT_FAULT, icon=FAULT_ICON, scopes=('Canvas', 'Field', 'Feature'), editable_only=True, id='{5d0c2f7e-8a41-4b6e-9f3a-2c7d1e9b4a60}'),
        ])
        self.assertEqual(parse_qgs_xml(xml_of('computed')).layers[0].actions, [])

    def test_leave_out_an_action_with_a_blank_name(self) -> None:
        actions = parse_qgs_xml(xml_of('actions').replace('name="Open drawing"', 'name=" "')).layers[0].actions
        self.assertEqual([action.name for action in actions], ['Report a fault'])

    def test_keep_the_short_name_and_icon_as_written(self) -> None:
        def changed(old: str, new: str) -> LayerAction:
            self.assertIn(old, xml_of('actions'))
            return parse_qgs_xml(xml_of('actions').replace(old, new)).layers[0].actions[0]

        self.assertEqual(changed('shortTitle="Drawing"', 'shortTitle=" Drawing "').short_name, ' Drawing ')
        self.assertIsNone(changed('shortTitle="Drawing"', 'shortTitle=" "').short_name)
        self.assertIsNone(changed(f'icon="{OPEN_ICON}"', 'icon=""').icon)
        self.assertEqual(changed(f'icon="{OPEN_ICON}"', 'icon="/home/example/icons/drawing.svg"').icon, '/home/example/icons/drawing.svg')

    def test_read_the_scopes_in_the_order_saved(self) -> None:
        def scoped(scopes: str) -> tuple[str, ...]:
            xml = xml_of('actions').replace('<actionScope id="Canvas"/>\n          <actionScope id="Feature"/>', scopes)
            return parse_qgs_xml(xml).layers[0].actions[0].scopes

        self.assertEqual(scoped('<actionScope id="Layer"/><actionScope id="Form"/><actionScope id="Field"/>'), ('Layer', 'Form', 'Field'))
        self.assertEqual(scoped('<actionScope id="Feature"/><actionScope id=" "/><actionScope/><actionScope id="Feature"/><actionScope id="ExamplePluginScope"/>'), ('Feature', 'ExamplePluginScope'))
        self.assertEqual(scoped(''), ('Canvas', 'Field', 'Feature'))
        self.assertEqual(scoped('<actionScope id=""/>'), ())

    def test_read_enable_only_when_editable_as_qgis_does(self) -> None:
        def editable(value: str) -> bool:
            return parse_qgs_xml(xml_of('actions').replace('isEnabledOnlyWhenEditable="1"', f'isEnabledOnlyWhenEditable="{value}"')).layers[0].actions[1].editable_only

        self.assertTrue(editable('1'))
        self.assertTrue(editable('2'))
        self.assertFalse(editable('0'))
        self.assertFalse(editable('true'))

    def test_are_written_on_the_collection(self) -> None:
        self.assertEqual(collections_of(xml_of('actions'))[0]['quac:actions'], [
            {'id': '{0b9b8a91-2547-4611-9851-8279358fbe6c}', 'name': 'Open drawing', 'address': OPEN_DRAWING, 'short_name': 'Drawing', 'icon': OPEN_ICON, 'scopes': ['Canvas', 'Feature']},
            {'id': '{5d0c2f7e-8a41-4b6e-9f3a-2c7d1e9b4a60}', 'name': 'Report a fault', 'address': REPORT_FAULT, 'icon': FAULT_ICON, 'scopes': ['Canvas', 'Field', 'Feature'], 'editable_only': True},
        ])
        self.assertNotIn('quac:actions', collections_of(xml_of('computed'))[0])

    def test_write_an_icon_unless_it_is_a_path_on_the_computer(self) -> None:
        forms = [
            (OPEN_ICON, True),
            ('https://icons.example.test/drawing.svg', True),
            ('icons/drawing.svg', True),
            ('/home/example/icons/drawing.svg', False),
            ('~/icons/drawing.svg', False),
            ('C:\\Users\\example\\icons\\drawing.svg', False),
            ('\\\\fileserver.example.test\\icons\\drawing.svg', False),
            ('file:///srv/example/icons/drawing.svg', False),
        ]
        for icon, written in forms:
            with self.subTest(icon=icon):
                action = collections_of(xml_of('actions').replace(f'icon="{OPEN_ICON}"', f'icon="{icon}"'))[0]['quac:actions'][0]
                self.assertEqual(action.get('icon'), icon if written else None)
                self.assertEqual(action['short_name'], 'Drawing')


class OverlayConstraint(unittest.TestCase):
    def test_is_kept_without_the_caller_asking_for_key_lookups(self) -> None:
        xml = re.sub(
            r'exp="[^"]*" desc="[^"]*"',
            'exp="array_contains(overlay_intersects(\'Pits\', &quot;pit_no&quot;), &quot;up_pit_no&quot;)" desc="Not a pit the pipe meets"',
            xml_of('key-lookup').replace('exp_strength="1"', 'exp_strength="2"'),
            count=1,
        )
        self.assertEqual(column_of(collections_of(xml)[0], 'us_level'), {
            'name': 'us_level',
            'quac:constraints': {'expression': {'expression': 'array_contains(overlay_intersects(\'Pits\', "pit_no"), "up_pit_no")', 'description': 'Not a pit the pipe meets', 'strength': 'warn'}},
        })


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


class KeyAggregates(unittest.TestCase):
    COUNT = 'aggregate(layer:=\'Parcel links\', aggregate:=\'count\', expression:="parcel_pfi", filter:="property_pfi" = attribute(@parent, \'property_pfi\'))'

    def test_are_left_out_unless_the_caller_asks_for_them(self) -> None:
        for options in ({}, {'key_lookups': True}):
            with self.subTest(options=options):
                self.assertEqual(column_of(collections_of(xml_of('key-aggregate'), **options)[0], 'parcel_count'), {
                    'name': 'parcel_count',
                    'quac:rules_left_out': [{'rule': 'default', 'text': self.COUNT}],
                })

    def test_are_kept_where_the_caller_asks_for_them(self) -> None:
        self.assertEqual(column_of(collections_of(xml_of('key-aggregate'), key_aggregates=True)[0], 'parcel_count'), {
            'name': 'parcel_count',
            'quac:default': {'kind': 'expression', 'expression': self.COUNT, 'on_update': False},
        })

    def test_are_kept_with_two_keys_or_a_distance_only_where_the_caller_asks_for_both(self) -> None:
        for forms in (False, True, KeyAggregateForms(several_keys=True), KeyAggregateForms(distance=True)):
            with self.subTest(forms=forms):
                column = column_of(collections_of(xml_of('key-aggregate-distance'), key_aggregates=forms)[0], 'lot_distance')
                self.assertNotIn('quac:default', column)
                self.assertEqual([rule['rule'] for rule in column['quac:rules_left_out']], ['default'])
        column = column_of(collections_of(xml_of('key-aggregate-distance'), key_aggregates=KeyAggregateForms(several_keys=True, distance=True))[0], 'lot_distance')
        self.assertEqual((column['quac:default']['kind'], column['quac:default']['on_update']), ('expression', True))


class KeyShapeTests(unittest.TestCase):
    """A test of two features found by a key, kept only where the caller asks for it."""

    def test_is_left_out_of_a_constraint_and_listed_for_a_virtual_field_unless_the_caller_asks(self) -> None:
        for options in ({}, {'key_lookups': True, 'key_aggregates': KeyAggregateForms(several_keys=True, distance=True)}):
            changes = collections_of(xml_of('key-shape-test'), **options)[0]
            self.assertNotIn('quac:constraints', column_of(changes, 'parcel_pfi'))
            self.assertEqual([rule['rule'] for rule in column_of(changes, 'parcel_pfi')['quac:rules_left_out']], ['constraint'])
            self.assertEqual([rule['rule'] for rule in column_of(changes, 'meets_parcel')['quac:rules_left_out']], ['computed'])
        changes = collections_of(xml_of('key-shape-test'), key_shape_tests=True)[0]
        self.assertEqual(column_of(changes, 'parcel_pfi')['quac:constraints']['expression']['strength'], 'warn')
        self.assertNotIn('quac:rules_left_out', column_of(changes, 'parcel_pfi'))
        self.assertNotIn('quac:rules_left_out', column_of(changes, 'meets_parcel'))


if __name__ == '__main__':
    unittest.main()
