"""`quac_server/parse/parse_brand_colour.py` gives the answers `parseBrandColour.ts` saved in `answers/parseBrandColour.json`."""

from __future__ import annotations

import unittest
from xml.etree.ElementTree import fromstring  # nosec B405: the test's own projects.

from quac_server.parse.parse_brand_colour import brand_color_of, parse_brand_colour

from .answers import load

ANSWERS = load('parseBrandColour')


class ParseBrandColourAgrees(unittest.TestCase):
    def test_reads_each_project(self) -> None:
        self.assertGreater(len(ANSWERS['parsed']), 0)
        for case in ANSWERS['parsed']:
            with self.subTest(project=case['project']):
                colour = parse_brand_colour(fromstring(case['project']))  # nosec B314: the test's own projects.
                self.assertEqual(colour, case['colour'])
                self.assertEqual(brand_color_of(colour), case['color'])

    def test_reads_each_colour(self) -> None:
        self.assertGreater(len(ANSWERS['read']), 0)
        for case in ANSWERS['read']:
            with self.subTest(text=case['text']):
                self.assertEqual(brand_color_of(case['text']), case['color'])


if __name__ == '__main__':
    unittest.main()
