"""
`stac_license` gives the `license`, link and text the JavaScript's `stacLicense`
gives, for the cases `packages/quac/src/generate/qgsMetadata.test.ts` checks.
"""

from __future__ import annotations

import unittest

from quac_server.generate.stac_catalogue import stac_license


class StacLicense(unittest.TestCase):
    def test_an_spdx_identifier_as_the_list_spells_it(self) -> None:
        for text, license_id in (('CC-BY-4.0', 'CC-BY-4.0'), (' Apache-2.0 ', 'Apache-2.0'), ('cc-by-sa-4.0', 'CC-BY-SA-4.0'), ('mit', 'MIT'), ('GPL-2.0', 'GPL-2.0')):
            with self.subTest(text=text):
                self.assertEqual(stac_license(text), (license_id, None, None))

    def test_a_web_address_as_other_with_a_link(self) -> None:
        for text in ('https://example.test/licence', 'http://example.test/licences/open?version=2#terms', 'HTTPS://Example.test/licence'):
            with self.subTest(text=text):
                self.assertEqual(stac_license(f' {text} '), ('other', {'rel': 'license', 'href': text}, None))

    def test_other_text_as_other_with_its_text(self) -> None:
        for text in ('proprietary', 'Licensed to council staff only', 'MIT OR Apache-2.0', 'www.example.test/licence'):
            with self.subTest(text=text):
                self.assertEqual(stac_license(f' {text} '), ('other', None, text))

    def test_no_licence_or_an_address_as_other_with_no_link_or_text(self) -> None:
        for text in (
            None,
            '',
            '   ',
            'https://reader:example-secret@example.test/licence',
            'https://example.test/a licence',
            'ftp://example.test/licence',
        ):
            with self.subTest(text=text):
                self.assertEqual(stac_license(text), ('other', None, None))
