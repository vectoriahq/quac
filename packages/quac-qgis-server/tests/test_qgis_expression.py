"""`quac_server/parse/qgis_expression.py` gives the answers `qgisExpression.ts` saved in `answers/qgisExpression.json`, under each set of options."""

from __future__ import annotations

import math
import unittest
from typing import Any

from quac_server.parse.parse_measurement import MeasureFactors
from quac_server.parse.qgis_expression import (
    expression_to_geo_styler_function,
    expression_to_template,
    is_qgis_condition_filter,
    qgis_condition_to_filter,
    read_current_value_fields,
    read_expression_fields,
    evaluate_scale,
    read_key_aggregates,
    read_key_line,
    read_key_lookups,
    read_key_shape_tests,
    read_layer_lookups,
    read_qgis_expression,
    unescape_string_literal,
)

from .answers import as_json, key_aggregates_of, load

ANSWERS = load('qgisExpression')
_KEYWORDS = {'currentValue': 'current_value', 'representValue': 'represent_value', 'geometry': 'geometry', 'aggregates': 'aggregates', 'lookups': 'lookups', 'keyLookups': 'key_lookups', 'keyAggregates': 'key_aggregates', 'keyShapeTests': 'key_shape_tests', 'scales': 'scales', 'variables': 'variables', 'coordinates': 'coordinates', 'dates': 'dates'}


def keywords_of(options: dict[str, Any]) -> dict[str, Any]:
    """The JavaScript's options as `read_qgis_expression`'s keyword arguments, a unit's factors as `MeasureFactors`."""
    out = {_KEYWORDS[name]: value for name, value in options.items()}
    if isinstance(out.get('geometry'), dict):
        out['geometry'] = MeasureFactors(area=out['geometry']['area'], distance=out['geometry']['distance'])
    if 'key_aggregates' in out:
        out['key_aggregates'] = key_aggregates_of(out['key_aggregates'])
    return out


OPTIONS = {name: keywords_of(options) for name, options in ANSWERS['options'].items()}


def read(expression: str, options: dict[str, Any]) -> Any:
    node = read_qgis_expression(expression, **options)
    shape_tests = read_key_shape_tests(node) if node else []
    return node and {
        'node': node,
        'geoStyler': expression_to_geo_styler_function(node),
        'template': expression_to_template(node),
        'fields': read_expression_fields(node),
        'currentValueFields': read_current_value_fields(node),
        'lookups': read_layer_lookups(node),
        'keyLookups': read_key_lookups(node),
        'keyAggregates': read_key_aggregates(node),
        **({'keyShapeTests': shape_tests} if shape_tests else {}),
    }


class QgisExpressionAgrees(unittest.TestCase):
    def test_reads_each_expression_under_each_set_of_options(self) -> None:
        self.assertGreater(len(ANSWERS['expressions']), 0)
        for case in ANSWERS['expressions']:
            for group in case['reads']:
                for name in group['options']:
                    with self.subTest(expression=case['expression'], options=name):
                        self.assertEqual(as_json(read(case['expression'], OPTIONS[name])), group['read'])

    def test_works_out_each_scale(self) -> None:
        self.assertGreater(len(ANSWERS['scales']), 0)
        for case in ANSWERS['scales']:
            with self.subTest(args=case['args']):
                name, *numbers = [float('nan') if arg == 'NaN' else arg for arg in case['args']]
                value = evaluate_scale(name, *numbers)
                if case['value'] is None or value is None:
                    self.assertEqual(value, case['value'])
                else:
                    self.assertTrue(math.isclose(value, case['value'], rel_tol=1e-12, abs_tol=1e-12), (value, case['value']))

    def test_reads_each_line_to_another_layers_features(self) -> None:
        self.assertTrue(any(case['line'] for case in ANSWERS['keyLines']))
        for case in ANSWERS['keyLines']:
            with self.subTest(expression=case['expression']):
                self.assertEqual(as_json(read_key_line(case['expression'])), case['line'])
                self.assertEqual(any(read_qgis_expression(case['expression'], **options) is not None for options in OPTIONS.values()), case['isRead'])

    def test_writes_each_condition_as_a_filter(self) -> None:
        hectares = OPTIONS['hectares']['geometry']
        for case in ANSWERS['expressions']:
            with self.subTest(expression=case['expression']):
                self.assertEqual(as_json(qgis_condition_to_filter(case['expression'])), case['condition'])
                self.assertEqual(as_json(qgis_condition_to_filter(case['expression'], hectares)), case['conditionInHectares'])

    def test_tells_a_condition_filter(self) -> None:
        for case in ANSWERS['conditionFilters']:
            with self.subTest(filter=case['filter']):
                self.assertEqual(is_qgis_condition_filter(case['filter']), case['isCondition'])

    def test_unescapes_each_literal(self) -> None:
        for case in ANSWERS['literals']:
            with self.subTest(text=case['text']):
                self.assertEqual(unescape_string_literal(case['text']), case['unescaped'])


if __name__ == '__main__':
    unittest.main()
