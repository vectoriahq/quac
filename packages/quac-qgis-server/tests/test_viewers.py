"""The links that open the catalogue in a viewer (`quac/viewers.py`)."""

from __future__ import annotations

import unittest

from .installed_plugin import installed_module

viewers = installed_module('viewers')

ROOT = 'Parks.stac.json'


class CatalogueAddressTest(unittest.TestCase):
    def test_names_the_root_in_the_folder(self) -> None:
        for folder in ('https://parks-catalogue.s3.amazonaws.com/catalogues/parks', 'https://parks-catalogue.s3.amazonaws.com/catalogues/parks/'):
            self.assertEqual(viewers.catalogue_address(folder, ROOT), 'https://parks-catalogue.s3.amazonaws.com/catalogues/parks/Parks.stac.json')

    def test_takes_the_root_s_own_address_as_it_is(self) -> None:
        self.assertEqual(viewers.catalogue_address(' https://maps.example.test/Parks.stac.json ', ROOT), 'https://maps.example.test/Parks.stac.json')

    def test_encodes_a_name_with_a_space(self) -> None:
        self.assertEqual(viewers.catalogue_address('https://maps.example.test', 'Car Parks.stac.json'), 'https://maps.example.test/Car%20Parks.stac.json')

    def test_has_none_without_a_web_address(self) -> None:
        for address in ('', 'maps.example.test/parks', 'file:///C:/Maps/parks', 'C:\\Maps\\parks', 'https://', 'https://maps.example.test/?x=1'):
            self.assertIsNone(viewers.catalogue_address(address, ROOT), address)


class StacBrowserLinkTest(unittest.TestCase):
    def test_opens_an_https_catalogue_under_external_without_its_scheme(self) -> None:
        viewer = viewers.find_viewer('stac-browser')
        self.assertEqual(viewer.link('https://parks-catalogue.s3.amazonaws.com/catalogues/parks/Parks.stac.json'), 'https://browser.moregeo.it/external/parks-catalogue.s3.amazonaws.com/catalogues/parks/Parks.stac.json')

    def test_keeps_any_other_scheme(self) -> None:
        link = viewers.stac_browser_link('https://browser.example.test/')
        self.assertEqual(link('http://127.0.0.1:8000/Parks.stac.json'), 'https://browser.example.test/external/http:/127.0.0.1:8000/Parks.stac.json')

    def test_falls_back_to_the_first_viewer(self) -> None:
        self.assertIs(viewers.find_viewer('gone'), viewers.VIEWERS[0])


if __name__ == '__main__':
    unittest.main()
