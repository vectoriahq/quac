"""
The project- and layer-level settings in the project file's catalogue
(`generate_stac_catalogue`) are the ones the JavaScript wrote: for every
whole-project fixture, those of the `<name>.catalogue.json` saved beside it
(`packages/quac/src/tests/catalogueGoldens.test.ts`), and for every QGIS
project among the per-field examples, those of its `expected.json`
(`packages/quac/src/tests/firstTier.test.ts`), given the initial view that test
gives. A style's `quac:categorised_field`, which the JavaScript writes on a
style asset pointing into the project file, is compared with the style of the
same name the Python reads (`parse_layer_styles`), which the QGIS Desktop part
writes on its QML style asset (`test_publish.py`). The served catalogue gives
none of these fields (`test_catalogues.py`).

Each Collection's STAC metadata a project's and its layers' QGIS metadata
give, its `license` and the `rel: "license"` link that goes with it, its
`providers` and its `keywords`, is compared with each fixture's too. An
example's `expected.json` shows only the `quac:` fields, so not with those.
The top-level Catalog's `description` and `providers`, the project's abstract
or its placeholder and the project's author, are compared with each
fixture's, and with an example's where it shows them.
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path
from typing import Any, Iterator, Optional

from quac_server import parse_qgs_xml, read_project_xml
from quac_server.generate.stac_catalogue import QUAC_CATEGORISED_FIELD, generate_stac_catalogue
from quac_server.model.qgs_project import BoundingBox, QgsProject

from .declared import FIXTURES, QUAC_PACKAGE

EXAMPLES = QUAC_PACKAGE / 'spec' / 'examples'

CATALOG_FIELDS = ('quac:initial_view', 'quac:active_collection')
COLLECTION_FIELDS = (
    'quac:related_to',
    'quac:private',
    'quac:filters',
    'quac:legend_image',
    'quac:icon',
    'quac:added_message',
    'quac:form_on_add',
    'quac:max_zoom',
    'quac:wfs_endpoint',
    'quac:wfs_type_name',
    'quac:wfs_srs_name',
    'quac:arcgis_layer_url',
    'quac:arcgis_where',
)
COLUMN_FIELDS = ('quac:icon', 'quac:color')


def _collections(catalog: dict[str, Any]) -> Iterator[dict[str, Any]]:
    yield from catalog.get('collections', [])
    for child in catalog.get('catalogs', []):
        yield from _collections(child)


def _pick(value: dict[str, Any], fields: tuple[str, ...]) -> dict[str, Any]:
    return {name: value[name] for name in fields if name in value}


def settings(catalog: dict[str, Any]) -> dict[str, Any]:
    """
    The catalogue's settings this test compares: the Catalog's, and each
    Collection's and its columns', by Collection id. A column is listed only
    where it has one, as an example shows only a column with a `quac:` field.
    """
    return {
        'catalog': _pick(catalog, CATALOG_FIELDS),
        'collections': {
            collection['id']: {
                **_pick(collection, COLLECTION_FIELDS),
                'columns': [{'name': column['name'], **_pick(column, COLUMN_FIELDS)} for column in collection.get('table:columns') or [] if _pick(column, COLUMN_FIELDS)],
            }
            for collection in _collections(catalog)
        },
    }


METADATA_FIELDS = ('license', 'providers', 'keywords')

# The top-level Catalog's STAC fields a project's own metadata gives: its abstract, or the placeholder, and its author.
PROJECT_FIELDS = ('description', 'providers')


def metadata(catalog: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Each Collection's `license`, `rel: "license"` links, `providers` and `keywords`, by Collection id."""
    return {
        collection['id']: {
            **_pick(collection, METADATA_FIELDS),
            'license links': [link for link in collection.get('links') or [] if link.get('rel') == 'license'],
        }
        for collection in _collections(catalog)
    }


def _style_fields(catalog: dict[str, Any]) -> dict[str, dict[str, Optional[str]]]:
    """Each Collection's style assets' `quac:categorised_field`, by Collection id and style title."""
    return {
        collection['id']: {asset['title']: asset.get(QUAC_CATEGORISED_FIELD) for asset in (collection.get('assets') or {}).values() if 'style' in (asset.get('roles') or [])}
        for collection in _collections(catalog)
    }


def _parsed_style_fields(project: QgsProject, expected: dict[str, dict[str, Optional[str]]]) -> dict[str, dict[str, Optional[str]]]:
    """The categorised field of the Python's style of each title `expected` lists, by Collection id."""
    layers = {layer.id: layer for layer in project.layers}
    return {
        collection_id: {title: next((style.categorised_field for style in layers[collection_id].styles if style.name == title), 'no such style') for title in titles}
        for collection_id, titles in expected.items()
    }


def _project_of(path: Path) -> QgsProject:
    return parse_qgs_xml(read_project_xml(path.name, path.read_bytes()))


def _initial_view(project: QgsProject, manifest: dict[str, Any]) -> Optional[BoundingBox]:
    """The initial view `firstTier.test.ts` gives: the canvas extent where the example asks and the canvas is in WGS84, the conversion being none."""
    extent = project.map_extent
    if not manifest.get('canvasAsInitialView') or extent is None or extent.crs != 'EPSG:4326':
        return None
    return BoundingBox(extent.xmin, extent.ymin, extent.xmax, extent.ymax)


class ProjectSettingsMatchTheJavaScript(unittest.TestCase):
    def test_every_fixture(self) -> None:
        projects = sorted(FIXTURES.glob('*/*.qgs'))
        self.assertTrue(projects)
        for path in projects:
            with self.subTest(project=str(path.relative_to(FIXTURES))):
                saved = json.loads(path.with_suffix('.catalogue.json').read_text(encoding='utf-8'))
                project = _project_of(path)
                self.assertEqual(settings(generate_stac_catalogue(project)), settings(saved))
                styles = _style_fields(saved)
                self.assertEqual(_parsed_style_fields(project, styles), styles)

    def test_the_metadata_of_every_fixture(self) -> None:
        projects = sorted(FIXTURES.glob('*/*.qgs'))
        written: set[str] = set()
        for path in projects:
            with self.subTest(project=str(path.relative_to(FIXTURES))):
                saved_catalogue = json.loads(path.with_suffix('.catalogue.json').read_text(encoding='utf-8'))
                catalogue = generate_stac_catalogue(_project_of(path))
                self.assertEqual(_pick(catalogue, PROJECT_FIELDS), _pick(saved_catalogue, PROJECT_FIELDS))
                saved = metadata(saved_catalogue)
                self.assertEqual(metadata(catalogue), saved)
                for fields in saved.values():
                    written.update(name for name, value in fields.items() if value and value != 'other')
        # Each is written somewhere among the fixtures, so one the Python stopped writing fails above.
        self.assertEqual(written, {*METADATA_FIELDS, 'license links'})

    def test_every_qgis_example(self) -> None:
        checked = 0
        for manifest_path in sorted(EXAMPLES.glob('*/example.json')):
            manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
            if manifest['source'] != 'qgis-project':
                continue
            with self.subTest(example=manifest_path.parent.name):
                expected = json.loads((manifest_path.parent / 'expected.json').read_text(encoding='utf-8'))
                project = _project_of(manifest_path.parent / manifest['input'])
                catalogue = generate_stac_catalogue(project, initial_view=_initial_view(project, manifest))
                self.assertEqual(settings(catalogue), settings(expected))
                shown = tuple(name for name in PROJECT_FIELDS if name in expected)
                self.assertEqual(_pick(catalogue, shown), _pick(expected, PROJECT_FIELDS))
                styles = _style_fields_of_example(expected)
                self.assertEqual(_parsed_style_fields(project, styles), styles)
                checked += 1
        self.assertGreater(checked, 0)

    def test_an_example_shows_the_projects_author_and_abstract(self) -> None:
        """An example shows both fields, with an abstract rather than the placeholder, so the Python writing either differently fails above."""
        shown = [
            json.loads((path.parent / 'expected.json').read_text(encoding='utf-8'))
            for path in EXAMPLES.glob('*/example.json')
            if json.loads(path.read_text(encoding='utf-8'))['source'] == 'qgis-project'
        ]
        self.assertTrue(any(
            set(PROJECT_FIELDS) <= set(expected) and not expected['description'].startswith('STAC catalogue generated from')
            for expected in shown
        ))

    def test_the_comparisons_cover_every_field(self) -> None:
        """Each field compared is written somewhere among the fixtures and examples, so one the Python stopped writing fails above."""
        saved = [json.loads(path.with_suffix('.catalogue.json').read_text(encoding='utf-8')) for path in FIXTURES.glob('*/*.qgs')]
        examples = [
            json.loads((path.parent / 'expected.json').read_text(encoding='utf-8'))
            for path in EXAMPLES.glob('*/example.json')
            if json.loads(path.read_text(encoding='utf-8'))['source'] == 'qgis-project'
        ]
        seen: set[str] = set()
        for catalog in [*saved, *examples]:
            found = settings(catalog)
            seen.update(found['catalog'])
            for collection in found['collections'].values():
                seen.update(name for name in collection if name != 'columns')
                seen.update(f'column {name}' for column in collection['columns'] for name in column if name != 'name')
        styles = [*(_style_fields(catalog) for catalog in saved), *(_style_fields_of_example(catalog) for catalog in examples)]
        if any(field for by_title in styles for fields in by_title.values() for field in fields.values()):
            seen.add(QUAC_CATEGORISED_FIELD)
        self.assertEqual(seen, {*CATALOG_FIELDS, *COLLECTION_FIELDS, *(f'column {name}' for name in COLUMN_FIELDS), QUAC_CATEGORISED_FIELD})


def _style_fields_of_example(expected: dict[str, Any]) -> dict[str, dict[str, Optional[str]]]:
    """
    An example's style assets' `quac:categorised_field`, by Collection id and
    asset key: an example shows only an asset with a `quac:` field, by its key,
    which for a style is its title.
    """
    return {
        collection['id']: {key: asset[QUAC_CATEGORISED_FIELD] for key, asset in (collection.get('assets') or {}).items() if QUAC_CATEGORISED_FIELD in asset}
        for collection in _collections(expected)
        if any(QUAC_CATEGORISED_FIELD in asset for asset in (collection.get('assets') or {}).values())
    }


def _publish_author_xml(value: str, kind: str = 'int') -> str:
    """The QUAC page's tickbox that names the project's author, as QGIS 3.44 saves the value the plugin writes for it."""
    return f'<properties><quac><catalogue><publish_author type="{kind}">{value}</publish_author></catalogue></quac></properties>'


def _project_with_author(author: str, properties: str) -> str:
    return f"""<qgis version="3.44.8-Solothurn"><title>Trees</title>
  <projectMetadata><author>{author}</author><contact><name>Open data</name><organization>Example Hosting</organization><email>opendata@example.test</email><role>distributor</role></contact></projectMetadata>
  <projectlayers><maplayer type="vector" geometry="Point"><id>trees</id><layername>Trees</layername><datasource>./trees.geojson</datasource><provider>ogr</provider></maplayer></projectlayers>
  <layer-tree-group><layer-tree-layer id="trees" checked="Qt::Checked" name="Trees"/></layer-tree-group>
  {properties}
</qgis>"""


class PublishAuthor(unittest.TestCase):
    """The project's author is named, on the top-level Catalog and every Collection, only where the project asks."""

    HOST = {'name': 'Example Hosting', 'roles': ['host'], 'email': 'opendata@example.test'}

    def named(self, xml: str) -> tuple[Any, Any]:
        catalog = generate_stac_catalogue(parse_qgs_xml(xml))
        return catalog.get('providers'), catalog['collections'][0].get('providers')

    def test_names_it_where_the_tickbox_is_on(self) -> None:
        self.assertEqual(self.named(_project_with_author('Alex Example', _publish_author_xml('1'))), ([{'name': 'Alex Example', 'roles': ['producer']}], [{'name': 'Alex Example', 'roles': ['producer']}, self.HOST]))

    def test_names_it_nowhere_where_the_tickbox_is_off(self) -> None:
        self.assertEqual(self.named(_project_with_author('Alex Example', _publish_author_xml('0'))), (None, [self.HOST]))

    def test_names_it_nowhere_where_the_project_saves_no_such_setting(self) -> None:
        self.assertEqual(self.named(_project_with_author('Alex Example', '')), (None, [self.HOST]))

    def test_names_no_one_where_the_author_is_blank(self) -> None:
        self.assertEqual(self.named(_project_with_author('  ', _publish_author_xml('1'))), (None, [self.HOST]))

    def test_reads_the_setting_as_qgis_reads_it(self) -> None:
        for value, kind, expected in (
            ('1', 'int', True), ('0', 'int', False), (' 2 ', 'int', True), ('true', 'int', False),
            ('true', 'bool', True), ('false', 'bool', False), ('FALSE', 'QString', False), ('', 'bool', False),
            ('0.5', 'double', True), ('0', 'double', False),
        ):
            with self.subTest(value=value, kind=kind):
                self.assertEqual(parse_qgs_xml(_project_with_author('Alex Example', _publish_author_xml(value, kind))).metadata.publish_author, expected)

    def test_reads_it_as_qgis_4_saves_it(self) -> None:
        qgis4 = '<properties><properties name="quac"><properties name="catalogue"><properties name="publish_author" type="bool">true</properties></properties></properties></properties>'
        self.assertTrue(parse_qgs_xml(_project_with_author('Alex Example', qgis4)).metadata.publish_author)

    def test_reads_it_with_no_metadata_block(self) -> None:
        xml = _project_with_author('Alex Example', _publish_author_xml('1')).replace('<projectMetadata>', '<ignored>').replace('</projectMetadata>', '</ignored>')
        self.assertTrue(parse_qgs_xml(xml).metadata.publish_author)


if __name__ == '__main__':
    unittest.main()
