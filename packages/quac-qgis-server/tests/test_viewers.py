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

    def test_names_an_exports_root_in_its_catalogues_folder(self) -> None:
        for folder in ('https://parks-catalogue.s3.amazonaws.com/catalogues/parks', 'https://parks-catalogue.s3.amazonaws.com/catalogues/parks/'):
            self.assertEqual(viewers.catalogue_address(folder, 'Parks.stac/catalog.json'), 'https://parks-catalogue.s3.amazonaws.com/catalogues/parks/Parks.stac/catalog.json')
        self.assertEqual(viewers.catalogue_address('https://maps.example.test/Parks.stac/catalog.json', 'Parks.stac/catalog.json'), 'https://maps.example.test/Parks.stac/catalog.json')
        self.assertEqual(viewers.catalogue_address('https://maps.example.test', 'Car Parks.stac/catalog.json'), 'https://maps.example.test/Car%20Parks.stac/catalog.json')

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

    def test_reads_from_its_own_website(self) -> None:
        self.assertEqual(viewers.find_viewer('stac-browser').origin, 'https://browser.moregeo.it')


ADDRESS = 'https://parks-catalogue.s3.amazonaws.com/catalogues/parks/Parks.stac.json'


class ReachProblemTest(unittest.TestCase):
    """What the QUAC page says before opening a viewer, from the answer to a request for the catalogue sent with the viewer's origin."""

    viewer = viewers.find_viewer('stac-browser')

    def problem(self, status: object, headers: dict[str, str] | None = None, error: str = '') -> object:
        return viewers.reach_problem(ADDRESS, self.viewer, status, headers or {}, error)

    def test_says_nothing_where_any_website_may_read_it(self) -> None:
        for status in (200, 206):
            self.assertIsNone(self.problem(status, {'Access-Control-Allow-Origin': '*'}))

    def test_says_nothing_where_the_viewer_s_website_may_read_it(self) -> None:
        self.assertIsNone(self.problem(200, {'access-control-allow-origin': 'https://browser.moregeo.it', 'Vary': 'Origin'}))
        self.assertIsNone(self.problem(200, {'ACCESS-CONTROL-ALLOW-ORIGIN': ' * '}))

    def test_names_a_catalogue_other_websites_may_not_read(self) -> None:
        problem = self.problem(200, {'Content-Type': 'application/json'})
        self.assertEqual(problem.kind, viewers.NO_CORS)
        self.assertIn("doesn't let other websites read it (CORS)", problem.message)
        self.assertIn('no Access-Control-Allow-Origin header', problem.message)
        self.assertIn('a CORS rule that allows GET', problem.message)
        self.assertEqual(problem.headline, 'STAC Browser may fail to open the catalogue.')
        self.assertTrue(problem.message.startswith(f"STAC Browser may fail to open the catalogue. {ADDRESS} doesn't let"), problem.message)

    def test_names_the_only_website_allowed(self) -> None:
        for allowed in ('https://maps.example.test', 'https://browser.moregeo.it/', 'http://browser.moregeo.it', 'null'):
            problem = self.problem(200, {'Access-Control-Allow-Origin': allowed})
            self.assertEqual(problem.kind, viewers.NO_CORS, allowed)
            self.assertIn(f'its answer allows only {allowed}', problem.message)

    def test_takes_an_empty_header_for_none(self) -> None:
        self.assertIn('no Access-Control-Allow-Origin header', self.problem(200, {'Access-Control-Allow-Origin': ''}).message)

    def test_names_a_catalogue_not_found(self) -> None:
        for status in (404, 410):
            problem = self.problem(status, {'Access-Control-Allow-Origin': '*'})
            self.assertEqual(problem.kind, viewers.NOT_FOUND)
            self.assertIn(f'{ADDRESS} was not found ({status})', problem.message)

    def test_names_a_catalogue_that_is_not_public(self) -> None:
        for status in (401, 403):
            problem = self.problem(status)
            self.assertEqual(problem.kind, viewers.NOT_PUBLIC)
            self.assertIn(f'{ADDRESS} is not public', problem.message)
            self.assertIn(f'({status})', problem.message)

    def test_names_any_other_error(self) -> None:
        for status in (301, 500, 503):
            problem = self.problem(status, {'Access-Control-Allow-Origin': '*'})
            self.assertEqual(problem.kind, viewers.FAILED)
            self.assertIn(f'answered {status}', problem.message)

    def test_names_a_catalogue_it_could_not_reach(self) -> None:
        problem = self.problem(None, error='Connection refused')
        self.assertEqual(problem.kind, viewers.NO_ANSWER)
        self.assertIn(f'could not reach {ADDRESS} (Connection refused)', problem.message)
        self.assertIn(f'could not reach {ADDRESS}. ', self.problem(None).message)

    def test_links_to_how_to_set_up_the_bucket(self) -> None:
        self.assertTrue(viewers.BUCKET_SETUP_ADDRESS.endswith('/packages/quac-qgis-server/README.md#setting-up-the-bucket'))


if __name__ == '__main__':
    unittest.main()
