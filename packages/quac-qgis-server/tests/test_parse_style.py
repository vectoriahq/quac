"""`quac_server/parse/parse_style.py` gives the lines to another layer's features that `parseStyle.ts` read from each style in `answers/parseStyle.json`."""

from __future__ import annotations

import unittest

from quac_server.parse.parse_style import read_style_key_lines

from .answers import as_json, load


class StyleKeyLinesAgree(unittest.TestCase):
    def test_reads_the_lines_of_each_style(self) -> None:
        answers = load('parseStyle')
        self.assertTrue(any(case['lines'] for case in answers))
        for case in answers:
            with self.subTest(style=case['name']):
                self.assertEqual(as_json(read_style_key_lines(case['style'])), case['lines'])


if __name__ == '__main__':
    unittest.main()
