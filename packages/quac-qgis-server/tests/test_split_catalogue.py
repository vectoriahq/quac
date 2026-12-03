"""
A catalogue written as separate documents is the one the JavaScript's
`splitCatalogue` wrote: for every whole-project fixture's saved catalogue,
`<name>.catalogue.json`, and for the made-up catalogue of awkward ids in
`fixtures/split/`, the JavaScript saved its documents beside it as
`<name>.split.json`, each form with the options it was split with
(`packages/quac/src/tests/savedSplit.ts`).
"""

from __future__ import annotations

import json
import time
import unittest
from pathlib import Path

from quac_server.generate.split_catalogue import PORTOLAN, FolderNames, split_catalogue

from .declared import FIXTURES, QUAC_PACKAGE

SPLIT_FIXTURES = QUAC_PACKAGE / 'src' / 'tests' / 'fixtures' / 'split'


def saved_splits() -> list[Path]:
    return sorted([*FIXTURES.glob('*/*.split.json'), *SPLIT_FIXTURES.glob('*.split.json')])


class SplitMatchesTheJavaScript(unittest.TestCase):
    def test_has_fixtures_to_check(self) -> None:
        self.assertIn(SPLIT_FIXTURES / 'awkward-ids.split.json', saved_splits())
        self.assertIn(FIXTURES / 'server-groups' / 'groups.split.json', saved_splits())

    def test_every_saved_split(self) -> None:
        for path in saved_splits():
            catalogue = json.loads(path.with_name(path.name.replace('.split.json', '.catalogue.json')).read_text(encoding='utf-8'))
            for form in json.loads(path.read_text(encoding='utf-8')):
                options = form['options']
                with self.subTest(fixture=path.name, options=options):
                    documents = split_catalogue(catalogue, options.get('rootFileName', 'catalog.json'), options.get('childrenFolder', ''), options.get('layout', 'by-kind'))
                    self.assertEqual(documents, form['documents'])

    def test_refuses_an_unsafe_path(self) -> None:
        catalogue = json.loads((SPLIT_FIXTURES / 'awkward-ids.catalogue.json').read_text(encoding='utf-8'))
        for root_file_name, children_folder in (('out/catalog.json', ''), ('catalog', ''), ('', ''), ('catalog.json', '/srv'), ('catalog.json', '../elsewhere'), ('catalog.json', 'a/../../b'), ('catalog.json', './a'), ('catalog.json', 'a//b'), ('catalog.json', 'a\\b'), ('catalog.json', 'C:'), ('catalog.json', 'Catalog.JSON/x')):
            with self.subTest(root_file_name=root_file_name, children_folder=children_folder):
                with self.assertRaises(ValueError):
                    split_catalogue(catalogue, root_file_name, children_folder)


    def test_refuses_another_layout(self) -> None:
        catalogue = json.loads((SPLIT_FIXTURES / 'awkward-ids.catalogue.json').read_text(encoding='utf-8'))
        with self.assertRaises(ValueError):
            split_catalogue(catalogue, layout='flat')

    def test_gives_each_child_the_folder_its_folder_names_hold_so_a_child_taken_out_moves_no_other(self) -> None:
        catalogue = json.loads((SPLIT_FIXTURES / 'awkward-ids.catalogue.json').read_text(encoding='utf-8'))
        child_folders = FolderNames()
        every = [entry['path'] for entry in split_catalogue(catalogue, layout=PORTOLAN, child_folders=child_folders)]
        roads, water = catalogue['collections'][0], catalogue['catalogs'][0]
        self.assertEqual((roads['id'], water['id']), ('survey/roads.geojson', 'water'))
        taken_out = {link['href'] for node in (roads, water) for link in node['links'] if link['rel'] == 'self'}
        catalogue['links'] = [link for link in catalogue['links'] if not (link['rel'] == 'child' and link['href'] in taken_out)]
        catalogue['collections'] = catalogue['collections'][1:]
        catalogue['catalogs'] = catalogue['catalogs'][1:]
        self.assertIn('Survey_Roads.geojson/collection.json', [entry['path'] for entry in split_catalogue(catalogue, layout=PORTOLAN)])
        fewer = [entry['path'] for entry in split_catalogue(catalogue, layout=PORTOLAN, child_folders=child_folders)]
        self.assertEqual(fewer, [path for path in every if not path.startswith(('survey_roads.geojson/', 'water/'))])
        self.assertIn('Survey_Roads.geojson-2/collection.json', fewer)
        self.assertIn('Water-2/catalog.json', fewer)

    def test_makes_a_long_run_of_spaces_safe_in_linear_time(self) -> None:
        # A pattern for the dots and spaces ending a name took time growing with the square of a run of spaces inside it.
        catalogue = json.loads((SPLIT_FIXTURES / 'awkward-ids.catalogue.json').read_text(encoding='utf-8'))
        root_file_name = 'a' + ' ' * 100_000 + 'b.json'
        started = time.perf_counter()
        self.assertEqual(split_catalogue(catalogue, root_file_name)[0]['path'], root_file_name)
        self.assertLess(time.perf_counter() - started, 1.0)


if __name__ == '__main__':
    unittest.main()
