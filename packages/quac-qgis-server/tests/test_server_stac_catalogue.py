"""What the server route refuses, and the rules the saved catalogues cannot show."""

from __future__ import annotations

import json
import unittest
from unittest import mock

from quac_server import generate_server_stac_catalogue, parse_qgs_xml
from quac_server.generate.server_stac_catalogue import DECLARED_FIELDS, server_wms_endpoint
from quac_server.generate.stac_catalogue import generate_stac_catalogue, wms_excluded_layer_ids
from quac_server.parse.parse_data_source import parse_data_source

from .declared import FIXTURES

# The cases `serverStacCatalogue.test.ts` checks the JavaScript against.
SERVER_ADDRESSES = json.loads((FIXTURES.parent / 'server-addresses.json').read_text(encoding='utf-8'))['cases']


class ServerAddress(unittest.TestCase):
    def test_names_each_address_in_a_wms_link_as_the_javascript_does(self) -> None:
        self.assertGreater(len(SERVER_ADDRESSES), 0)
        for case in SERVER_ADDRESSES:
            with self.subTest(address=case['address']):
                self.assertEqual(server_wms_endpoint(case['address']), case['wms'])

    def test_refuses_an_address_holding_a_password_or_not_on_the_web(self) -> None:
        project = parse_qgs_xml((FIXTURES / 'related-datasets' / 'street-trees.qgs').read_text(encoding='utf-8'))
        for address in ('https://user:secret@qgis.example.com/ows', 'file:///projects/ows', 'https://qgis.example.com/ows?MAP=postgresql://user:secret@db/qgis'):
            with self.subTest(address=address), self.assertRaisesRegex(ValueError, 'no user name, password'):
                generate_server_stac_catalogue(project, address)


TREES_ID = 'street_trees_5b1d0a72_4e33_4c1a_9f6d_2c8b7a1e4d90'
INSPECTIONS_ID = 'tree_inspections_0a4f9c81_7b26_4f55_8ad3_16e0f9b25c47'
SERVER = 'https://qgis.example.com/ows'


def _published(xml: str, restricted: tuple[str, ...] = ()) -> str:
    """The street trees fixture with both layers published for WFS, and those named left out of WMS, as `serverStacCatalogue.test.ts` sets it up."""
    def values(name: str, items: tuple[str, ...]) -> str:
        return f'<{name} type="QStringList">' + ''.join(f'<value>{item}</value>' for item in items) + f'</{name}>'
    ids = (TREES_ID, INSPECTIONS_ID)
    transactions = f'<WFSTLayers>{values("Insert", ids)}{values("Update", ids)}{values("Delete", ids)}</WFSTLayers>'
    return xml.replace('</qgis>', f'<properties>{values("WFSLayers", ids)}{transactions}{values("WMSRestrictedLayers", restricted)}</properties></qgis>')


def _collections(catalog: dict) -> dict:
    found = {collection['id']: collection for collection in catalog.get('collections', [])}
    for child in catalog.get('catalogs', []):
        found.update(_collections(child))
    return found


class MapTip(unittest.TestCase):
    """A map tip, which the plugin's first release does not serve, is dropped where one of its expressions uses a hidden field, as the JavaScript drops it."""

    def setUp(self) -> None:
        self.xml = (FIXTURES / 'related-datasets' / 'street-trees.qgs').read_text(encoding='utf-8')

    def _trees(self, template: str, hidden: str = '') -> dict:
        xml = _published(self.xml).replace('<previewExpression>"species"</previewExpression>', f'<previewExpression>"species"</previewExpression><mapTip enabled="1">{template}</mapTip>')
        if hidden:
            xml = xml.replace(f'<field configurationFlags="NoFlag" name="{hidden}"/>', f'<field configurationFlags="HideFromWfs" name="{hidden}"/>')
        return _collections(generate_server_stac_catalogue(parse_qgs_xml(xml), SERVER))['Street trees']

    def test_serves_no_map_tip(self) -> None:
        self.assertNotIn('quac:map_tip', self._trees('Tree [% &quot;species&quot; %]'))

    def test_drops_a_map_tip_whose_expressions_use_a_hidden_field(self) -> None:
        with mock.patch.dict(DECLARED_FIELDS, {'collection': [*DECLARED_FIELDS['collection'], 'quac:map_tip']}):
            self.assertEqual(self._trees('Tree [% &quot;species&quot; %]')['quac:map_tip'], 'Tree [% "species" %]')
            hidden = self._trees('Tree [% &quot;species&quot; %]', hidden='species')
            self.assertNotIn('species', [column['name'] for column in hidden['table:columns']])
            self.assertNotIn('quac:map_tip', hidden)
            self.assertEqual(self._trees('species: unknown, planted [% &quot;planted&quot; %]', hidden='species')['quac:map_tip'], 'species: unknown, planted [% "planted" %]')


class TemplateExpressions(unittest.TestCase):
    def test_finds_each_expression_from_its_opening_to_the_first_closing(self) -> None:
        from quac_server.generate.server_stac_catalogue import _template_expressions
        self.assertEqual(_template_expressions('<b>[% "a" %]</b>[%\n b %] c [% d'), [' "a" ', '\n b '])
        self.assertEqual(_template_expressions('[% [% x %] %]'), [' [% x '])
        self.assertEqual(_template_expressions('no expression'), [])

    def test_reads_a_long_template_whose_last_opening_is_never_closed_in_one_pass(self) -> None:
        # A lazy pattern tried from every `[%` takes time that grows with the square of an unclosed template's length.
        import time
        from quac_server.generate.server_stac_catalogue import _template_mentions_any
        started = time.monotonic()
        self.assertTrue(_template_mentions_any('[% "email" %]' + '[%a' * 200_000, {'email'}))
        self.assertLess(time.monotonic() - started, 1)


class InputsFromQgisServer(unittest.TestCase):
    def setUp(self) -> None:
        self.xml = (FIXTURES / 'related-datasets' / 'street-trees.qgs').read_text(encoding='utf-8')

    def test_gives_each_column_the_type_qgis_server_reports(self) -> None:
        field_types = {TREES_ID: {'tree_id': {'type': 'qlonglong', 'typeName': 'Integer64'}, 'species': {'type': 'QString', 'typeName': 'String'}}}
        trees = _collections(generate_server_stac_catalogue(parse_qgs_xml(_published(self.xml)), SERVER, field_types=field_types))['Street trees']
        columns = {column['name']: column for column in trees['table:columns']}
        self.assertEqual((columns['tree_id']['type'], columns['tree_id']['data_type']), ('long', 'int64'))
        self.assertEqual((columns['species']['type'], columns['species']['data_type']), ('string', 'other'))
        self.assertEqual(sorted(name for name, column in columns.items() if 'type' in column), ['species', 'tree_id'])

    def test_describes_a_column_by_its_data_comment_where_the_project_saves_none_as_the_javascript_does(self) -> None:
        field_types = {TREES_ID: {
            'tree_id': {'type': 'qlonglong', 'typeName': 'Integer64', 'comment': ' The tree register number '},
            'species': {'type': 'QString', 'typeName': 'String', 'comment': 'From the data'},
            'planted': {'type': 'QDate', 'typeName': 'Date', 'comment': 'Also from the data'},
        }}
        comments = '<customComments><customComment field="species" value="From the project"/><customComment field="planted" value=""/></customComments>'
        xml = _published(self.xml).replace(f'<id>{TREES_ID}</id>', f'<id>{TREES_ID}</id>{comments}')
        trees = _collections(generate_server_stac_catalogue(parse_qgs_xml(xml), SERVER, field_types=field_types))['Street trees']
        descriptions = {column['name']: column.get('description') for column in trees['table:columns']}
        self.assertEqual(descriptions, {'tree_id': 'The tree register number', 'species': 'From the project', 'planted': None})

    def test_writes_a_fields_comment_and_label_on_top_from_the_project_and_nothing_for_a_field_hidden_from_wms_as_the_javascript_does(self) -> None:
        settings = (
            '<customComments><customComment field="species" value="Common name"/><customComment field="planted" value="Year planted"/></customComments>'
            '<labelOnTop><field name="tree_id" labelOnTop="0"/><field name="species" labelOnTop="1"/><field name="planted" labelOnTop="1"/></labelOnTop>'
        )
        xml = _published(self.xml).replace(f'<id>{TREES_ID}</id>', f'<id>{TREES_ID}</id>{settings}')
        xml = xml.replace('<field configurationFlags="NoFlag" name="planted"/>', '<field configurationFlags="HideFromWms" name="planted"/>')
        served = generate_server_stac_catalogue(parse_qgs_xml(xml), SERVER)
        columns = {column['name']: column for column in _collections(served)['Street trees']['table:columns']}
        self.assertEqual((columns['species'].get('description'), columns['species'].get('quac:label_on_top')), ('Common name', True))
        self.assertNotIn('quac:label_on_top', columns['tree_id'])
        self.assertNotIn('planted', columns)
        self.assertNotIn('Year planted', json.dumps(served))

    def test_writes_field_sizes_filling_by_data_and_the_primary_key_as_the_javascript_does(self) -> None:
        field_types = {TREES_ID: {
            'tree_id': {'type': 'qlonglong', 'typeName': 'Integer64', 'length': 10, 'precision': 0, 'filledByData': True, 'primaryKey': True},
            'species': {'type': 'QString', 'typeName': 'String', 'length': 50, 'precision': -1},
            'planted': {'type': 'QDate', 'typeName': 'Date', 'length': 10},
        }}
        trees = _collections(generate_server_stac_catalogue(parse_qgs_xml(_published(self.xml)), SERVER, field_types=field_types))['Street trees']
        columns = {column['name']: column for column in trees['table:columns']}
        self.assertEqual((columns['tree_id'].get('quac:length'), columns['tree_id'].get('quac:filled_by_data')), (10, True))
        self.assertNotIn('quac:precision', columns['tree_id'])
        self.assertEqual(columns['species'].get('quac:length'), 50)
        self.assertNotIn('quac:length', columns['planted'])
        self.assertEqual(trees['table:primary_key'], ['tree_id'])

    def test_writes_a_key_of_several_fields_in_its_order_and_in_the_columns_order_where_no_places_are_given(self) -> None:
        for places, expected in (((2, 1), ['species', 'tree_id']), ((1, 2), ['tree_id', 'species']), ((True, True), ['tree_id', 'species'])):
            with self.subTest(places=places):
                field_types = {TREES_ID: {'tree_id': {'type': 'qlonglong', 'typeName': 'Integer64', 'primaryKey': places[0]}, 'species': {'type': 'QString', 'typeName': 'String', 'primaryKey': places[1]}}}
                trees = _collections(generate_server_stac_catalogue(parse_qgs_xml(_published(self.xml)), SERVER, field_types=field_types))['Street trees']
                self.assertEqual(trees['table:primary_key'], expected)

    def test_writes_no_primary_key_where_a_field_of_it_is_not_among_the_columns(self) -> None:
        field_types = {TREES_ID: {'tree_id': {'type': 'qlonglong', 'typeName': 'Integer64', 'primaryKey': True}, 'register': {'type': 'QString', 'typeName': 'String', 'primaryKey': True}}}
        trees = _collections(generate_server_stac_catalogue(parse_qgs_xml(_published(self.xml)), SERVER, field_types=field_types))['Street trees']
        self.assertNotIn('table:primary_key', trees)

    def test_takes_a_missing_box_from_qgis_server_and_covers_only_served_layers(self) -> None:
        from quac_server.model.qgs_project import BoundingBox
        project = parse_qgs_xml(_published(self.xml, restricted=('Inspections',)))
        layers = {layer.id: layer for layer in project.layers}
        layers[TREES_ID].wgs84_extent = None
        layers[INSPECTIONS_ID].wgs84_extent = BoundingBox(0, 0, 1, 1)
        served = generate_server_stac_catalogue(project, SERVER, layer_wgs84_extents={TREES_ID: BoundingBox(115.8, -32.0, 115.9, -31.9)})
        self.assertEqual(_collections(served)['Street trees']['extent']['spatial']['bbox'], [[115.8, -32.0, 115.9, -31.9]])
        self.assertEqual(served['extent']['spatial']['bbox'], [[115.8, -32.0, 115.9, -31.9]])


_METADATA_TAB = '<resourceMetadata><abstract>From the Metadata tab.</abstract><keywords vocabulary="Keywords"><keyword>metadata keyword</keyword></keywords><license>Free to reuse with credit.</license></resourceMetadata>'
_PROJECT_METADATA = '<projectMetadata><abstract>The project from its Metadata tab.</abstract><keywords vocabulary="Keywords"><keyword>project keyword</keyword></keywords></projectMetadata>'
_SERVER_SETTINGS = '<abstract> Every street tree the council looks after. </abstract><keywordList><value>trees, urban forest</value><value> canopy </value><value>trees</value></keywordList>'


class DescribingLayers(unittest.TestCase):
    """The cases `serverStacCatalogue.test.ts` checks under 'describing layers'."""

    def described(self, with_server: bool) -> str:
        """The street trees fixture with the Street trees layer's and the project's Metadata tabs filled in, and, where asked, their QGIS Server descriptions."""
        xml = _published((FIXTURES / 'related-datasets' / 'street-trees.qgs').read_text(encoding='utf-8'))
        xml = xml.replace('<layername>Street trees</layername>', f'<layername>Street trees</layername>{_METADATA_TAB}{_SERVER_SETTINGS if with_server else ""}')
        xml = xml.replace('</qgis>', f'{_PROJECT_METADATA}</qgis>')
        if with_server:
            xml = xml.replace('<properties>', '<properties><WMSServiceAbstract type="QString">The project as the council serves it.</WMSServiceAbstract>')
        return xml

    def test_describes_a_layer_and_the_catalog_from_their_qgis_server_settings_and_gives_no_licence(self) -> None:
        served = generate_server_stac_catalogue(parse_qgs_xml(self.described(True)), SERVER)
        trees = _collections(served)['Street trees']
        self.assertEqual(served['description'], 'The project as the council serves it.')
        self.assertEqual(trees['description'], 'Every street tree the council looks after.')
        self.assertEqual(trees['keywords'], ['trees', 'urban forest', 'canopy'])
        self.assertEqual(trees['license'], 'other')
        self.assertNotIn('keywords', _collections(served)['Inspections'])

    def test_gives_the_description_a_layer_or_project_with_no_qgis_server_abstract_takes_and_no_keywords(self) -> None:
        served = generate_server_stac_catalogue(parse_qgs_xml(self.described(False)), SERVER)
        trees = _collections(served)['Street trees']
        self.assertEqual(served['description'], 'STAC catalogue generated from QGIS project "Street trees".')
        self.assertEqual(trees['description'], 'Layer "Street trees" from the QGIS project.')
        self.assertNotIn('keywords', trees)
        self.assertEqual(trees['license'], 'other')

    def test_leaves_the_project_files_catalogue_reading_the_metadata_tabs(self) -> None:
        catalogue = generate_stac_catalogue(parse_qgs_xml(self.described(True)))
        trees = _collections(catalogue)[TREES_ID]
        self.assertEqual(catalogue['description'], 'The project from its Metadata tab.')
        self.assertEqual(trees['description'], 'From the Metadata tab.')
        self.assertEqual(trees['keywords'], ['metadata keyword'])
        self.assertEqual(trees['quac:license_text'], 'Free to reuse with credit.')


class DataSourceKinds(unittest.TestCase):
    def test_reads_each_source_of_an_image_provider_as_the_javascript_does(self) -> None:
        for source, provider, kind in (
            ('url=https://maps.example.com/wms&layers=roads', 'wms', 'wms'),
            ('layers=roads&tileMatrixSet=WebMercatorQuad&url=https://tiles.example.com/wmts', 'wms', 'wmts'),
            ('type=xyz&url=https://tiles.example.com/%7Bz%7D/%7Bx%7D/%7By%7D.png', 'wms', 'xyz'),
            ('type=xyz&url=https://tiles.example.com/%7Bz%7D/%7Bx%7D/%7By%7D.pbf', 'xyzvectortiles', 'xyz'),
            ('url=not an address&layers=roads', 'wms', 'unsupported'),
            ('authcfg=ab12cd3&url=https://maps.example.com/wms&layers=roads', 'wms', 'unsupported'),
            ('password=secret&username=editor&url=https://maps.example.com/wms&layers=roads', 'wms', 'unsupported'),
            ('url=https://editor:secret@maps.example.com/wms&layers=roads', 'wms', 'unsupported'),
            ('type=mbtiles&url=file:///tiles.mbtiles', 'wms', 'unsupported'),
            ('type=xyz&url=https://tiles.example.com/%7Bz%7D/%7Bx%7D.pbf', 'xyzvectortiles', 'unsupported'),
        ):
            with self.subTest(source=source):
                parsed = parse_data_source(source, provider)
                self.assertEqual(parsed.kind, kind)
                if kind == 'unsupported':
                    self.assertEqual(parsed.hint, provider)

    def test_reads_a_wfs_source_that_signs_in_as_the_javascript_does(self) -> None:
        for source, kind in (
            ("authcfg=ab12cd typename='city:parks' url='https://data.example.test/wfs' version='auto'", 'unsupported'),
            ("authcfg='ab12cd' typename='city:parks' url='https://data.example.test/wfs'", 'unsupported'),
            ("password='secret' typename='city:parks' url='https://data.example.test/wfs' user='editor'", 'unsupported'),
            ("password='secret' typename='city:parks' url='https://data.example.test/wfs' username='editor'", 'unsupported'),
            ("authcfg='' typename='city:parks' url='https://data.example.test/wfs'", 'wfs'),
            ("http-header:referer= typename='city:parks' url='https://data.example.test/wfs'", 'wfs'),
        ):
            with self.subTest(source=source):
                parsed = parse_data_source(source, 'WFS')
                self.assertEqual(parsed.kind, kind)
                if kind == 'unsupported':
                    self.assertEqual(parsed.hint, 'WFS')

    def test_reads_an_arcgis_source_with_a_bare_sign_in_as_unsupported(self) -> None:
        parsed = parse_data_source("authcfg=ab12cd url='https://gis.example.test/arcgis/rest/services/Parks/FeatureServer/0'", 'arcgisfeatureserver')
        self.assertEqual(parsed.kind, 'unsupported')

    def test_reads_a_file_and_its_shape(self) -> None:
        source = parse_data_source('./notes.geojson|geometrytype=Point', 'ogr')
        self.assertEqual((source.kind, source.geometry_type_filter), ('file', 'Point'))


if __name__ == '__main__':
    unittest.main()


class LeftOutOfWms(unittest.TestCase):
    """The project file's catalogue leaves out what Exclude layers lists, as `stacCatalogue.test.ts` checks the JavaScript."""

    def _collection_ids(self, catalogue: dict) -> list[str]:
        ids = [collection['id'] for collection in catalogue.get('collections') or []]
        for child in catalogue.get('catalogs') or []:
            ids.extend(self._collection_ids(child))
        return ids

    def test_leaves_out_a_listed_group_with_every_layer_inside_it(self) -> None:
        project = parse_qgs_xml((FIXTURES / 'server-groups' / 'groups.qgs').read_text(encoding='utf-8'))
        staff_notes = next(layer for layer in project.layers if layer.name == 'Staff notes')
        catalogue = generate_stac_catalogue(project)
        self.assertEqual(wms_excluded_layer_ids(project), {staff_notes.id})
        self.assertNotIn(staff_notes.id, self._collection_ids(catalogue))
        self.assertNotIn('Internal', [child.get('title') for child in catalogue.get('catalogs') or []])

    def test_drops_a_value_relation_to_a_layer_it_leaves_out(self) -> None:
        project = parse_qgs_xml((FIXTURES / 'server-publishing' / 'publishing.qgs').read_text(encoding='utf-8'))
        zones = next(layer for layer in project.layers if layer.name == 'Zones')
        parcels = next(layer for layer in project.layers if layer.name == 'Parcels')
        catalogue = generate_stac_catalogue(project)
        self.assertNotIn(zones.id, self._collection_ids(catalogue))
        collection = next(c for c in catalogue.get('collections') or [] if c['id'] == parcels.id)
        self.assertNotIn(zones.id, json.dumps(collection))
