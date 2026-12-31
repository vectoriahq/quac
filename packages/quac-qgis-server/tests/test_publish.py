"""
What the plugin's QGIS Desktop part writes when a project is saved
(`quac/publish.py`): the documents and their paths, the data hrefs
and the folder rules, the styles, the thumbnails, the settings' paths, what an earlier
catalogue leaves to remove, and the message shown. The projects are made up,
apart from the whole-project fixtures, every one of which is checked for an
absolute path or a password in what it would write, an Attachment widget's
default folder among them.
"""

from __future__ import annotations

import hashlib
import io
import os
import json
import ntpath
import posixpath
import re
import tempfile
import unittest
import zipfile
from datetime import datetime, timezone
from typing import Any, Iterator, Optional
from xml.etree import ElementTree  # nosec B405
from xml.sax.saxutils import escape, quoteattr

from quac_server.generate.stac_catalogue import is_project_relative_folder
from quac_server.model.stac_projection import PROJECTION_EXTENSION as PROJECTION
from quac_server.parse.parse_style import read_style_key_lines

from .declared import FIXTURES, QUAC_PACKAGE
from .installed_plugin import installed_module

publish = installed_module('publish')

PROJECT_FOLDER = '/work/Parks Project'
PUBLISH_FOLDER = '/work/Parks Project/publish'
QML = b'<!DOCTYPE qgis PUBLIC \'http://mrcc.com/qgis.dtd\' \'SYSTEM\'>\n<qgis version="3.34.4"><renderer-v2 type="singleSymbol"/></qgis>\n'


def layer_xml(layer_id: str, name: str, source: str, provider: str = 'ogr', fields: tuple[str, ...] = ('id', 'name'), value_relation: Optional[tuple[str, str]] = None) -> str:
    """One `<maplayer>`; `value_relation` is the field and the lookup's layer id."""
    field_xml = []
    for field in fields:
        widget = ''
        if value_relation and value_relation[0] == field:
            widget = (
                '<editWidget type="ValueRelation"><config><Option type="Map">'
                f'<Option type="QString" value={quoteattr(value_relation[1])} name="Layer"/>'
                '<Option type="QString" value="id" name="Key"/><Option type="QString" value="name" name="Value"/>'
                '</Option></config></editWidget>'
            )
        field_xml.append(f'<field configurationFlags="NoFlag" name={quoteattr(field)}>{widget}</field>')
    return f'''
    <maplayer type="vector" geometry="Point" wkbType="Point" readOnly="0" hasScaleBasedVisibilityFlag="0" maxScale="0" minScale="100000000">
      <id>{escape(layer_id)}</id>
      <datasource>{escape(source)}</datasource>
      <layername>{escape(name)}</layername>
      <wgs84extent><xmin>115.8</xmin><ymin>-32.0</ymin><xmax>115.9</xmax><ymax>-31.9</ymax></wgs84extent>
      <srs><spatialrefsys nativeFormat="Wkt"><authid>EPSG:4326</authid></spatialrefsys></srs>
      <provider encoding="UTF-8">{escape(provider)}</provider>
      <fieldConfiguration>{''.join(field_xml)}</fieldConfiguration>
      <previewExpression>"name"</previewExpression>
    </maplayer>'''


def web_layer_xml(layer_id: str, name: str, source: str, provider: str = 'wms') -> str:
    """One raster `<maplayer>`, read from a web map service unless `provider` names another."""
    return f'''
    <maplayer type="raster" hasScaleBasedVisibilityFlag="0" maxScale="0" minScale="100000000">
      <id>{escape(layer_id)}</id>
      <datasource>{escape(source)}</datasource>
      <layername>{escape(name)}</layername>
      <provider encoding="">{escape(provider)}</provider>
    </maplayer>'''


def project_xml(groups: dict[str, list[tuple[str, str]]], layers: list[str], top: tuple[tuple[str, str], ...] = (), layouts: str = '') -> bytes:
    """A project: `groups` maps a group's name to its layers' ids and names, `top` lists layers outside any group, and `layouts` is its `<Layouts>` element's content."""
    tree = ''.join(f'<layer-tree-layer id={quoteattr(layer_id)} name={quoteattr(name)} checked="Qt::Checked"/>' for layer_id, name in top)
    for group, members in groups.items():
        inner = ''.join(f'<layer-tree-layer id={quoteattr(layer_id)} name={quoteattr(name)} checked="Qt::Checked"/>' for layer_id, name in members)
        tree += f'<layer-tree-group name={quoteattr(group)} checked="Qt::Checked">{inner}</layer-tree-group>'
    return f'''<!DOCTYPE qgis PUBLIC 'http://mrcc.com/qgis.dtd' 'SYSTEM'>
<qgis projectname="Parks" version="3.34.4-Prizren">
  <title>Parks</title>
  <layer-tree-group>{tree}</layer-tree-group>
  <projectlayers>{''.join(layers)}</projectlayers>
  <Layouts>{layouts}</Layouts>
</qgis>
'''.encode('utf-8')


PARKS = layer_xml('parks_1', 'Parks', './publish/vector/parks.geojson', value_relation=('kind', 'kinds_4'), fields=('id', 'name', 'kind'))
PLAYGROUNDS = layer_xml('playgrounds_2', 'Playgrounds', './publish/vector/playgrounds.gpkg|layername=playgrounds')
TRAILS = layer_xml('trails_3', 'Trails', '../Shared data/trails.geojson')
KINDS = layer_xml('kinds_4', 'Kinds', './publish/lookups/kinds.geojson')


def parks_project(*, kinds: str = KINDS, trails: str = TRAILS) -> bytes:
    return project_xml(
        {'Recreation': [('parks_1', 'Parks'), ('playgrounds_2', 'Playgrounds')], 'Base maps': [('trails_3', 'Trails')]},
        [PARKS, PLAYGROUNDS, trails, kinds],
        top=(('kinds_4', 'Kinds'),),
    )


def with_parts(project: bytes, parts: str) -> bytes:
    """The project with `parts`, such as `<relations>` or `<properties>`, before its layers."""
    return project.replace(b'<projectlayers>', parts.encode('utf-8') + b'<projectlayers>', 1)


def with_layer_parts(layer: str, parts: str) -> str:
    """A `<maplayer>` with `parts` added at its end."""
    return layer.replace('</maplayer>', f'{parts}</maplayer>', 1)


def layer_variables(**variables: str) -> str:
    """A layer's `<customproperties>` holding its variables."""
    names = ''.join(f'<Option type="QString" value={quoteattr(name)}/>' for name in variables)
    values = ''.join(f'<Option type="QString" value={quoteattr(value)}/>' for value in variables.values())
    return f'<customproperties><Option type="Map"><Option name="variableNames" type="StringList">{names}</Option><Option name="variableValues" type="StringList">{values}</Option></Option></customproperties>'


def relation_xml(relation_id: str, name: str, parent: str, child: str, field: str = 'id', strength: str = 'Association') -> str:
    return f'<relation id={quoteattr(relation_id)} name={quoteattr(name)} referencedLayer={quoteattr(parent)} referencingLayer={quoteattr(child)} strength={quoteattr(strength)}><fieldRef referencedField={quoteattr(field)} referencingField={quoteattr(field)}/></relation>'


def form_parts(fields: dict[str, dict[str, str]]) -> str:
    """
    A `<maplayer>`'s form settings for each field, by field name: `default`, a
    default expression; `constraint`, a constraint expression; `visible`, the
    visibility expression of a container holding the field alone; `editable`,
    the expression of its data-defined Editable property.
    """
    defaults = ''.join(f'<default field={quoteattr(name)} expression={quoteattr(rule["default"])} applyOnUpdate="0"/>' for name, rule in fields.items() if 'default' in rule)
    constraints = ''.join(f'<constraint field={quoteattr(name)} constraints="4" exp_strength="1"/>' for name, rule in fields.items() if 'constraint' in rule)
    expressions = ''.join(f'<constraint field={quoteattr(name)} exp={quoteattr(rule["constraint"])} desc=""/>' for name, rule in fields.items() if 'constraint' in rule)
    form = ''.join(
        f'<attributeEditorContainer name={quoteattr(name)} type="GroupBox" showLabel="0" visibilityExpressionEnabled="1" visibilityExpression={quoteattr(rule["visible"])}><attributeEditorField name={quoteattr(name)}/></attributeEditorContainer>'
        if 'visible' in rule else f'<attributeEditorField name={quoteattr(name)}/>'
        for name, rule in fields.items()
    )
    editable = ''.join(
        f'<field name={quoteattr(name)}><Option type="Map"><Option type="Map" name="properties"><Option type="Map" name="dataDefinedEditable">'
        f'<Option type="bool" value="true" name="active"/><Option type="QString" value={quoteattr(rule["editable"])} name="expression"/><Option type="int" value="3" name="type"/>'
        '</Option></Option></Option></field>'
        for name, rule in fields.items() if 'editable' in rule
    )
    return (
        f'<defaults>{defaults}</defaults><constraints>{constraints}</constraints><constraintExpressions>{expressions}</constraintExpressions>'
        f'<editorlayout>tablayout</editorlayout><attributeEditorForm>{form}</attributeEditorForm><dataDefinedFieldProperties>{editable}</dataDefinedFieldProperties>'
    )


def with_attachment(layer: str, field: str, default_root: str) -> str:
    """A `<maplayer>` whose field `field` takes QGIS's Attachment widget with `default_root` as its default folder."""
    widget = (
        '<editWidget type="ExternalResource"><config><Option type="Map">'
        f'<Option type="QString" value={quoteattr(default_root)} name="DefaultRoot"/><Option type="int" value="1" name="RelativeStorage"/>'
        '</Option></config></editWidget>'
    )
    empty = f'<field configurationFlags="NoFlag" name={quoteattr(field)}></field>'
    assert empty in layer
    return layer.replace(empty, f'<field configurationFlags="NoFlag" name={quoteattr(field)}>{widget}</field>', 1)


def plan(project: bytes, *, folder: str = PUBLISH_FOLDER, project_folder: str = PROJECT_FOLDER, existing: Optional[dict[str, bytes]] = None, styles: Optional[dict[str, Any]] = None, field_types: Optional[dict[str, Any]] = None, file_name: str = 'Parks.qgz', path: Any = posixpath, data_file: Any = None, read_file: Any = None):
    return publish.plan_publication(file_name, qgz(project) if file_name.endswith('.qgz') else project, field_types or {}, {}, project_folder, folder, styles or {}, (existing or {}).get, path, data_file=data_file, read_file=read_file or (lambda _path: None))


def qgz(project: bytes) -> bytes:
    """The project as QGIS stores a `.qgz`: a zip holding the `.qgs`."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, 'w') as archive:
        archive.writestr('Parks.qgs', project)
    return buffer.getvalue()


def documents(publication) -> dict[str, dict[str, Any]]:
    return {name: json.loads(data) for name, data in publication.files if name.endswith('.json')}


def beyond_left_out(publication) -> str:
    """The documents as JSON text, less the top-level Catalog's `quac:left_out`, which names each layer left out on purpose."""
    written = documents(publication)
    written[publication.root_file_name].pop(publish.QUAC_LEFT_OUT_FIELD, None)
    return json.dumps(written)


def collection(publication, layer_id: str) -> tuple[str, dict[str, Any]]:
    return next((name, document) for name, document in documents(publication).items() if document.get('id') == layer_id and document['type'] == 'Collection')


def resolve(document_path: str, href: str) -> str:
    return posixpath.normpath(posixpath.join(posixpath.dirname(document_path), href))


def strings(value: Any) -> Iterator[str]:
    """Every string in a document, with a print layout's template read as the names, values and text it holds."""
    if isinstance(value, str) and value.startswith('<Layout'):
        for element in ElementTree.fromstring(value).iter():  # nosec B314
            yield element.tag
            for name, attribute in element.attrib.items():
                yield name
                yield attribute
            for text in (element.text, element.tail):
                if text and text.strip():
                    yield text
    elif isinstance(value, str):
        yield value
    elif isinstance(value, list):
        for item in value:
            yield from strings(item)
    elif isinstance(value, dict):
        for key, item in value.items():
            yield key
            yield from strings(item)


class Names(unittest.TestCase):
    def test_root_and_folder_are_named_after_the_project(self) -> None:
        self.assertEqual(publish.catalogue_names('Parks.qgz'), ('Parks.stac.json', 'Parks.stac'))
        self.assertEqual(publish.catalogue_names('/work/Parks Project/Parks.QGS'), ('Parks.stac.json', 'Parks.stac'))
        self.assertEqual(publish.catalogue_names('C:\\work\\Parks.qgs'), ('Parks.stac.json', 'Parks.stac'))

    def test_a_character_no_file_name_may_hold_becomes_an_underscore(self) -> None:
        self.assertEqual(publish.catalogue_names('Parks: north.qgz'), ('Parks_ north.stac.json', 'Parks_ north.stac'))


class FolderSetting(unittest.TestCase):
    def test_the_project_folder_is_saved_as_empty(self) -> None:
        self.assertEqual(publish.folder_setting(PROJECT_FOLDER, PROJECT_FOLDER, posixpath), '')
        self.assertEqual(publish.folder_setting(PROJECT_FOLDER, '', posixpath), '')
        self.assertEqual(publish.chosen_folder(PROJECT_FOLDER, '', posixpath), PROJECT_FOLDER)

    def test_a_folder_is_saved_relative_to_the_project_and_read_back(self) -> None:
        for folder in (PUBLISH_FOLDER, '/work/Shared', '/elsewhere/out'):
            setting = publish.folder_setting(PROJECT_FOLDER, folder, posixpath)
            self.assertFalse(setting.startswith('/'))
            self.assertEqual(publish.chosen_folder(PROJECT_FOLDER, setting, posixpath), folder)

    def test_windows_folders_are_saved_with_forward_slashes(self) -> None:
        self.assertEqual(publish.folder_setting('C:\\Users\\a\\Parks', 'C:\\Users\\a\\Parks\\publish\\web', ntpath), 'publish/web')
        self.assertEqual(publish.chosen_folder('C:\\Users\\a\\Parks', 'publish/web', ntpath), 'C:\\Users\\a\\Parks\\publish\\web')

    def test_a_folder_on_another_drive_is_saved_as_it_is(self) -> None:
        self.assertEqual(publish.folder_setting('C:\\Users\\a\\Parks', 'D:\\Shared\\out', ntpath), 'D:\\Shared\\out')
        self.assertEqual(publish.chosen_folder('C:\\Users\\a\\Parks', 'D:\\Shared\\out', ntpath), 'D:\\Shared\\out')


class Layout(unittest.TestCase):
    def setUp(self) -> None:
        self.publication = plan(parks_project(trails=layer_xml('trails_3', 'Trails', './publish/vector/trails.geojson')))

    def test_writes_the_documents_in_the_layer_tree(self) -> None:
        self.assertEqual(sorted(documents(self.publication)), [
            'Parks.stac.json',
            'Parks.stac/catalogs/base-maps/catalog.json',
            'Parks.stac/catalogs/base-maps/collections/trails_3.json',
            'Parks.stac/catalogs/recreation/catalog.json',
            'Parks.stac/catalogs/recreation/collections/parks_1.json',
            'Parks.stac/catalogs/recreation/collections/playgrounds_2.json',
            'Parks.stac/collections/kinds_4.json',
        ])
        self.assertIsNone(self.publication.refusal)
        self.assertEqual(self.publication.left_out, [])

    def test_writes_the_root_last(self) -> None:
        self.assertEqual(self.publication.files[-1][0], 'Parks.stac.json')

    def test_links_each_data_file_from_the_document_it_sits_in(self) -> None:
        name, parks = collection(self.publication, 'parks_1')
        self.assertEqual(parks['assets']['data']['href'], '../../../../vector/parks.geojson')
        self.assertEqual(resolve(name, parks['assets']['data']['href']), 'vector/parks.geojson')
        name, playgrounds = collection(self.publication, 'playgrounds_2')
        self.assertEqual(resolve(name, playgrounds['assets']['data']['href']), 'vector/playgrounds.gpkg')
        self.assertEqual(playgrounds['assets']['data']['quac:layer_name'], 'playgrounds')
        name, kinds = collection(self.publication, 'kinds_4')
        self.assertEqual(kinds['assets']['data']['href'], '../../lookups/kinds.geojson')

    def test_every_child_link_finds_its_document(self) -> None:
        written = documents(self.publication)
        for name, document in written.items():
            for link in document['links']:
                if link['rel'] in ('child', 'parent', 'root', 'self'):
                    self.assertIn(resolve(name, link['href']), written, f'{name} {link}')

    def test_keeps_the_value_relation_whose_lookup_is_written(self) -> None:
        _name, parks = collection(self.publication, 'parks_1')
        kind = next(column for column in parks['table:columns'] if column['name'] == 'kind')
        self.assertEqual(kind['quac:value_relation']['collection'], 'kinds_4')

    def test_writes_no_names_qgis_server_gives(self) -> None:
        for document in documents(self.publication).values():
            self.assertFalse([key for key in document if key.startswith('quac:qgis_server_')])

    def test_lists_the_quac_schema_where_a_document_carries_a_quac_field(self) -> None:
        for name, document in documents(self.publication).items():
            carries = any(key.startswith('quac:') for key in strings({key: value for key, value in document.items() if key != 'stac_extensions'}))
            listed = publish.QUAC_SCHEMA_URL in document.get('stac_extensions', [])
            self.assertEqual(listed, carries or name == 'Parks.stac.json', name)


class FieldTypes(unittest.TestCase):
    def test_gives_each_column_the_type_qgis_reports(self) -> None:
        publication = plan(parks_project(), field_types={'parks_1': {'id': {'type': 'qlonglong', 'typeName': 'Integer64'}, 'name': {'type': 'QString', 'typeName': 'String'}}})
        _name, parks = collection(publication, 'parks_1')
        columns = {column['name']: column for column in parks['table:columns']}
        self.assertEqual((columns['id']['type'], columns['id']['data_type']), ('long', 'int64'))
        self.assertEqual(columns['name']['type'], 'string')
        self.assertNotIn('type', columns['kind'])

    def test_describes_a_column_by_the_comment_its_data_holds(self) -> None:
        publication = plan(parks_project(), field_types={'parks_1': {'name': {'type': 'QString', 'typeName': 'String', 'comment': 'The name on the park sign'}}})
        _name, parks = collection(publication, 'parks_1')
        columns = {column['name']: column for column in parks['table:columns']}
        self.assertEqual(columns['name']['description'], 'The name on the park sign')
        self.assertNotIn('description', columns['id'])


    def test_writes_field_sizes_filling_by_data_and_the_primary_key_qgis_gives(self) -> None:
        publication = plan(parks_project(), field_types={'parks_1': {
            'id': {'type': 'qlonglong', 'typeName': 'Integer64', 'filledByData': True, 'primaryKey': True},
            'name': {'type': 'QString', 'typeName': 'String', 'length': 80},
        }})
        _name, parks = collection(publication, 'parks_1')
        columns = {column['name']: column for column in parks['table:columns']}
        self.assertEqual(parks['table:primary_key'], ['id'])
        self.assertIs(columns['id']['quac:filled_by_data'], True)
        self.assertEqual(columns['name']['quac:length'], 80)


class DataFiles(unittest.TestCase):
    FILES = {
        f'{PROJECT_FOLDER}/publish/vector/parks.geojson': publish.DataFile(2048, '2026-11-20T01:02:03Z'),
        f'{PROJECT_FOLDER}/publish/vector/playgrounds.gpkg': publish.DataFile(0, '2026-11-21T04:05:06Z'),
    }

    def test_gives_a_file_layer_its_file_size_and_last_change(self) -> None:
        publication = plan(parks_project(), data_file=self.FILES.get)
        _name, parks = collection(publication, 'parks_1')
        self.assertEqual(parks['assets']['data']['file:size'], 2048)
        self.assertEqual(parks['assets']['data']['updated'], '2026-11-20T01:02:03Z')
        self.assertIn(publish.FILE_EXTENSION, parks['stac_extensions'])

    def test_writes_no_size_of_nothing_and_nothing_for_a_file_it_cannot_read(self) -> None:
        publication = plan(parks_project(), data_file=self.FILES.get)
        _name, playgrounds = collection(publication, 'playgrounds_2')
        self.assertNotIn('file:size', playgrounds['assets']['data'])
        self.assertEqual(playgrounds['assets']['data']['updated'], '2026-11-21T04:05:06Z')
        self.assertNotIn(publish.FILE_EXTENSION, playgrounds.get('stac_extensions', []))
        _name, kinds = collection(publication, 'kinds_4')
        self.assertFalse({'file:size', 'updated'} & set(kinds['assets']['data']))

    def test_reads_a_file_size_and_last_change_in_utc(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            target = os.path.join(folder, 'parks.geojson')
            with open(target, 'wb') as handle:
                handle.write(b'{}')
            os.utime(target, (0, 1764032645))
            self.assertEqual(publish.read_data_file(target), publish.DataFile(2, '2025-11-25T01:04:05Z'))
            self.assertIsNone(publish.read_data_file(os.path.join(folder, 'missing.geojson')))


class FolderRules(unittest.TestCase):
    def test_leaves_out_a_layer_whose_data_is_outside_the_chosen_folder(self) -> None:
        publication = plan(parks_project())
        self.assertEqual(publication.left_out, [publish.LeftOutLayer('Trails', publish.OUTSIDE_FOLDER)])
        self.assertFalse(any('trails' in name for name in documents(publication)))
        root = documents(publication)['Parks.stac.json']
        self.assertNotIn('Trails', beyond_left_out(publication))
        # The group it was alone in goes with it.
        self.assertEqual([link['title'] for link in root['links'] if link['rel'] == 'child'], ['Kinds', 'Recreation'])

    def test_drops_a_value_relation_whose_lookup_is_left_out_and_says_so(self) -> None:
        publication = plan(parks_project(kinds=layer_xml('kinds_4', 'Kinds', '../lookups/kinds.geojson')))
        _name, parks = collection(publication, 'parks_1')
        self.assertNotIn('quac:value_relation', next(column for column in parks['table:columns'] if column['name'] == 'kind'))
        self.assertEqual(publication.dropped_choices, [publish.DroppedChoices('Parks', 'kind', 'Kinds')])
        self.assertNotIn('kinds_4', beyond_left_out(publication))
        self.assertIn("Move Kinds's data into the chosen folder", ' '.join(publication.warnings()))

    def test_links_an_absolute_path_inside_the_chosen_folder_by_a_relative_one(self) -> None:
        publication = plan(parks_project(trails=layer_xml('trails_3', 'Trails', '/work/Parks Project/publish/vector/trails.geojson')))
        name, trails = collection(publication, 'trails_3')
        self.assertEqual(resolve(name, trails['assets']['data']['href']), 'vector/trails.geojson')

    def test_leaves_out_an_absolute_path_outside_the_chosen_folder(self) -> None:
        publication = plan(parks_project(trails=layer_xml('trails_3', 'Trails', '/work/Parks Project/trails.geojson')))
        self.assertIn(publish.LeftOutLayer('Trails', publish.OUTSIDE_FOLDER), publication.left_out)

    def test_leaves_out_a_path_that_climbs_out_and_back_in_only_where_it_ends_outside(self) -> None:
        publication = plan(parks_project(trails=layer_xml('trails_3', 'Trails', './publish/../publish/vector/trails.geojson')))
        self.assertEqual(publication.left_out, [])
        publication = plan(parks_project(trails=layer_xml('trails_3', 'Trails', './publish/../publish-old/trails.geojson')))
        self.assertEqual(publication.left_out, [publish.LeftOutLayer('Trails', publish.OUTSIDE_FOLDER)])

    def test_leaves_out_a_windows_path_on_a_system_with_no_drives(self) -> None:
        publication = plan(parks_project(trails=layer_xml('trails_3', 'Trails', 'C:/Users/a/Parks Project/publish/trails.geojson')))
        self.assertIn(publish.LeftOutLayer('Trails', publish.OUTSIDE_FOLDER), publication.left_out)

    def test_works_out_windows_paths_with_their_drives_and_either_slash(self) -> None:
        project = project_xml({}, [
            layer_xml('a_1', 'Absolute', 'C:/Users/a/Parks Project/publish/vector/a.geojson'),
            layer_xml('b_2', 'Backslashes', 'publish\\vector\\b.geojson'),
            layer_xml('c_3', 'Other case', 'c:/users/A/parks project/PUBLISH/vector/c.geojson'),
            layer_xml('d_4', 'Other drive', 'D:/Shared/d.geojson'),
            layer_xml('e_5', 'Network share', '//server/share/e.geojson'),
        ], top=(('a_1', 'Absolute'), ('b_2', 'Backslashes'), ('c_3', 'Other case'), ('d_4', 'Other drive'), ('e_5', 'Network share')))
        publication = plan(project, project_folder='C:\\Users\\a\\Parks Project', folder='C:\\Users\\a\\Parks Project\\publish', path=ntpath)
        self.assertEqual(publication.left_out, [publish.LeftOutLayer('Other drive', publish.OUTSIDE_FOLDER), publish.LeftOutLayer('Network share', publish.OUTSIDE_FOLDER)])
        for layer_id, file_name in (('a_1', 'vector/a.geojson'), ('b_2', 'vector/b.geojson'), ('c_3', 'vector/c.geojson')):
            name, written = collection(publication, layer_id)
            href = written['assets']['data']['href']
            self.assertNotRegex(href, r'[:\\]')
            self.assertEqual(resolve(name, href), file_name)

    def test_leaves_out_a_layer_held_in_a_database(self) -> None:
        source = "dbname='parks' host=db.example.test port=5432 user='editor' password='secret' table=\"public\".\"trails\" (geom)"
        publication = plan(parks_project(trails=layer_xml('trails_3', 'Trails', source, provider='postgres')))
        self.assertIn(publish.LeftOutLayer('Trails', publish.NOT_A_FILE), publication.left_out)

    def test_keeps_a_web_layer_without_a_password_and_leaves_out_one_with(self) -> None:
        open_wfs = "typename='parks:trails' url='https://maps.example.test/wfs' version='auto'"
        locked_wfs = "typename='parks:trails' url='https://editor:secret@maps.example.test/wfs' version='auto'"
        query_wfs = "typename='parks:trails' url='https://maps.example.test/wfs?password=secret' version='auto'"
        login_wfs = "authcfg=ab12cd3 typename='parks:trails' url='https://maps.example.test/wfs' version='auto'"
        user_wfs = "password='secret' typename='parks:trails' url='https://maps.example.test/wfs' user='editor' version='auto'"
        online = 'https://editor:secret@data.example.test/trails.geojson'
        publication = plan(parks_project(trails=layer_xml('trails_3', 'Trails', open_wfs, provider='WFS')))
        self.assertEqual(publication.left_out, [])
        self.assertTrue(collection(publication, 'trails_3')[1]['assets']['data']['href'].startswith('https://maps.example.test/wfs?'))
        for source, provider in ((locked_wfs, 'WFS'), (query_wfs, 'WFS'), (login_wfs, 'WFS'), (user_wfs, 'WFS'), (online, 'ogr'), (f'CSV:/vsicurl_streaming/{online}', 'ogr')):
            with self.subTest(source=source):
                publication = plan(parks_project(trails=layer_xml('trails_3', 'Trails', source, provider=provider)))
                self.assertEqual(publication.left_out, [publish.LeftOutLayer('Trails', publish.HOLDS_CREDENTIALS)])
                text = json.dumps(documents(publication))
                for word in ('secret', 'editor', 'ab12cd3'):
                    self.assertNotIn(word, text)

    def test_keeps_each_web_map_layer_by_its_address(self) -> None:
        layers = {
            'wms_5': ('crs=EPSG:3857&format=image/png&layers=parcels&styles&url=https://maps.example.test/wms?SERVICE%3DWMS&version=1.3.0', 'wms', {'rel': 'wms', 'href': 'https://maps.example.test/wms', 'type': 'image/png', 'wms:layers': ['parcels'], 'wms:styles': [''], 'wms:transparent': True, 'wms:dimensions': {}, 'quac:wms_crs': 'EPSG:3857', 'quac:wms_version': '1.3.0'}),
            'wmts_6': ('format=image/jpeg&layers=imagery&styles=natural&tileMatrixSet=WebMercatorQuad&url=https://tiles.example.test/wmts/1.0.0/WMTSCapabilities.xml', 'wms', {'rel': 'wmts', 'href': 'https://tiles.example.test/wmts/1.0.0/WMTSCapabilities.xml', 'type': 'application/xml', 'wmts:layer': 'imagery', 'wmts:encoding': 'rest', 'quac:wmts_tile_matrix_set': 'WebMercatorQuad', 'quac:wmts_style': 'natural'}),
            'xyz_7': ('type=xyz&url=https://tiles.example.test/%7Bz%7D/%7Bx%7D/%7By%7D.png&zmax=19&zmin=0', 'wms', {'rel': 'xyz', 'href': 'https://tiles.example.test/{z}/{x}/{y}.png'}),
            'vector_8': ('type=xyz&url=https://tiles.example.test/%7Bz%7D/%7Bx%7D/%7By%7D.pbf&zmax=14&zmin=0', 'xyzvectortiles', {'rel': 'xyz', 'href': 'https://tiles.example.test/{z}/{x}/{y}.pbf', 'type': 'application/vnd.mapbox-vector-tile'}),
        }
        project = project_xml({}, [web_layer_xml(layer_id, layer_id, source, provider) for layer_id, (source, provider, _link) in layers.items()], top=tuple((layer_id, layer_id) for layer_id in layers))
        publication = publish.plan_publication('Parks.qgs', project, {}, {}, PROJECT_FOLDER, PROJECT_FOLDER, {}, {}.get, posixpath)
        self.assertEqual(publication.left_out, [])
        for layer_id, (_source, _provider, link) in layers.items():
            with self.subTest(layer=layer_id):
                written = collection(publication, layer_id)[1]
                self.assertEqual([item for item in written['links'] if item['rel'] not in ('self', 'parent', 'root')], [link, {'rel': 'related', 'href': '../../Parks.qgs', 'title': 'QGIS project'}])
                self.assertIn('https://stac-extensions.github.io/web-map-links/v1.3.0/schema.json', written['stac_extensions'])
                self.assertEqual(written['assets'], {})
                self.assertFalse(written['quac:editable'])

    def test_keeps_an_xyz_template_addressed_by_quadkey_as_its_data_asset(self) -> None:
        project = project_xml({}, [web_layer_xml('aerial_5', 'Aerial', 'type=xyz&url=https://tiles.example.test/a%7Bq%7D.jpeg&zmax=19&zmin=1')], top=(('aerial_5', 'Aerial'),))
        written = collection(publish.plan_publication('Parks.qgs', project, {}, {}, PROJECT_FOLDER, PROJECT_FOLDER, {}, {}.get, posixpath), 'aerial_5')[1]
        self.assertEqual(written['assets']['data'], {'href': 'https://tiles.example.test/a{quadkey}.jpeg', 'title': 'XYZ tile template', 'roles': ['data']})
        self.assertEqual([item['rel'] for item in written['links']], ['self', 'parent', 'root', 'related'])

    def test_leaves_out_a_web_map_layer_whose_source_holds_credentials(self) -> None:
        for source, provider in (
            ('layers=parcels&styles&url=https://editor:secret@maps.example.test/wms', 'wms'),
            ('layers=parcels&password=secret&styles&url=https://maps.example.test/wms&username=editor', 'wms'),
            ('authcfg=ab12cd3&layers=parcels&styles&url=https://maps.example.test/wms', 'wms'),
            ('layers=parcels&styles&url=https://maps.example.test/wms?password%3Dsecret', 'wms'),
            ('layers=imagery&tileMatrixSet=WebMercatorQuad&url=https://editor:secret@tiles.example.test/wmts', 'wms'),
            ('authcfg=ab12cd3&type=xyz&url=https://tiles.example.test/%7Bz%7D/%7Bx%7D/%7By%7D.png', 'wms'),
            ('type=xyz&url=https://editor:secret@tiles.example.test/%7Bz%7D/%7Bx%7D/%7By%7D.pbf', 'xyzvectortiles'),
        ):
            with self.subTest(source=source):
                publication = plan(parks_project(trails=web_layer_xml('trails_3', 'Trails', source, provider)))
                self.assertEqual(publication.left_out, [publish.LeftOutLayer('Trails', publish.HOLDS_CREDENTIALS)])
                text = json.dumps(documents(publication))
                for word in ('secret', 'editor', 'ab12cd3', 'maps.example.test', 'tiles.example.test'):
                    self.assertNotIn(word, text)

    def test_keeps_an_online_file_by_its_address(self) -> None:
        publication = plan(parks_project(trails=layer_xml('trails_3', 'Trails', '/vsicurl/https://data.example.test/trails.geojson')))
        self.assertEqual(collection(publication, 'trails_3')[1]['assets']['data']['href'], 'https://data.example.test/trails.geojson')

    def test_keeps_an_online_csv_by_its_address(self) -> None:
        publication = plan(parks_project(trails=layer_xml('trails_3', 'Trails', 'CSV:/vsicurl_streaming/https://data.example.test/export?format=csv&tab=0')))
        self.assertEqual(publication.left_out, [])
        data = collection(publication, 'trails_3')[1]['assets']['data']
        self.assertEqual((data['href'], data['type']), ('https://data.example.test/export?format=csv&tab=0', 'text/csv'))

    def test_leaves_out_a_layer_qgis_could_not_open(self) -> None:
        publication = publish.plan_publication('Parks.qgs', parks_project(trails=layer_xml('trails_3', 'Trails', './publish/vector/trails.geojson')), {}, {}, PROJECT_FOLDER, PUBLISH_FOLDER, {}, {}.get, posixpath, {'parks_1', 'playgrounds_2', 'trails_3'})
        self.assertEqual(publication.left_out, [publish.LeftOutLayer('Kinds', publish.NOT_OPENED)])
        self.assertNotIn('kinds_4', beyond_left_out(publication))
        self.assertEqual(publication.dropped_choices, [publish.DroppedChoices('Parks', 'kind', 'Kinds')])
        self.assertEqual(publish.message(publication), ('warning', (
            'Wrote the STAC catalogue Parks.stac.json. '
            'One layer was left out: Kinds (QGIS could not open its data). '
            'Choices that come from a layer left out were left out too: Parks (kind, from Kinds). '
            'To include a layer QGIS could not open, fix its data source in QGIS and save again.'
        )))
        self.assertIn('Kinds was left out: QGIS could not open its data.', publication.warnings())

    def test_keeps_a_web_map_layer_qgis_could_not_open_by_its_address(self) -> None:
        wms = 'crs=EPSG:3857&format=image/png&layers=parcels&styles&url=https://maps.example.test/wms'
        project = parks_project(trails=web_layer_xml('trails_3', 'Trails', wms))
        publication = publish.plan_publication('Parks.qgs', project, {}, {}, PROJECT_FOLDER, PUBLISH_FOLDER, {}, {}.get, posixpath, {'parks_1', 'playgrounds_2', 'kinds_4'})
        self.assertEqual(publication.left_out, [])
        links = [link for link in collection(publication, 'trails_3')[1]['links'] if link['rel'] == 'wms']
        self.assertEqual([link['href'] for link in links], ['https://maps.example.test/wms'])
        self.assertEqual(publish.message(publication), ('info', 'Wrote the STAC catalogue Parks.stac.json.'))

    def test_leaves_out_a_web_map_layer_qgis_could_not_open_whose_source_holds_credentials(self) -> None:
        wms = 'layers=parcels&styles&url=https://editor:secret@maps.example.test/wms'
        project = parks_project(trails=web_layer_xml('trails_3', 'Trails', wms))
        publication = publish.plan_publication('Parks.qgs', project, {}, {}, PROJECT_FOLDER, PUBLISH_FOLDER, {}, {}.get, posixpath, {'parks_1', 'playgrounds_2', 'kinds_4'})
        self.assertEqual(publication.left_out, [publish.LeftOutLayer('Trails', publish.HOLDS_CREDENTIALS)])
        self.assertNotIn('secret', json.dumps(documents(publication)))

    def test_counts_the_layers_written(self) -> None:
        publication = plan(parks_project())
        self.assertEqual((publication.layer_count, len(publication.left_out)), (3, 1))
        self.assertEqual(plan(parks_project(), project_folder='/work/Parks Project/a', folder='/work').layer_count, 4)

    def test_writes_the_project_link_only_where_the_project_is_in_the_chosen_folder(self) -> None:
        inside = plan(parks_project(), folder=PROJECT_FOLDER)
        name, parks = collection(inside, 'parks_1')
        related = [link for link in parks['links'] if link['rel'] == 'related']
        self.assertEqual(len(related), 1)
        self.assertEqual(resolve(name, related[0]['href']), 'Parks.qgz')
        self.assertEqual(related[0]['title'], 'QGIS project')
        outside = plan(parks_project())
        for document in documents(outside).values():
            self.assertFalse([link for link in document['links'] if link['rel'] == 'related'])
            self.assertNotIn('qgz', json.dumps(document))


class Styles(unittest.TestCase):
    def test_links_each_layers_style_beside_its_document(self) -> None:
        publication = plan(parks_project(), styles={'parks_1': publish.LayerStyle('default', QML), 'kinds_4': publish.LayerStyle('default', QML), 'trails_3': publish.LayerStyle('default', QML)})
        files = dict(publication.files)
        name, parks = collection(publication, 'parks_1')
        style = parks['assets']['default']
        self.assertEqual(style, {'href': '../../../styles/parks_1.qml', 'type': 'application/x-qgis-qml+xml', 'title': 'default', 'roles': ['style', 'default']})
        self.assertEqual(files[resolve(name, style['href'])], QML)
        name, kinds = collection(publication, 'kinds_4')
        self.assertEqual(resolve(name, kinds['assets']['default']['href']), 'Parks.stac/styles/kinds_4.qml')
        # A layer left out has no style written.
        self.assertNotIn('Parks.stac/styles/trails_3.qml', files)

    def test_a_style_named_after_the_data_asset_takes_another_key(self) -> None:
        publication = plan(parks_project(), styles={'parks_1': publish.LayerStyle('data', QML)})
        _name, parks = collection(publication, 'parks_1')
        self.assertEqual(parks['assets']['data']['roles'], ['data'])
        self.assertEqual(parks['assets']['data (2)']['title'], 'data')

    def test_two_collections_with_one_file_name_get_two_style_files(self) -> None:
        project = project_xml({'A': [('same', 'One')], 'B': [('SAME', 'Two')]}, [
            layer_xml('same', 'One', './publish/one.geojson'),
            layer_xml('SAME', 'Two', './publish/two.geojson'),
        ])
        publication = plan(project, styles={'same': publish.LayerStyle('default', QML), 'SAME': publish.LayerStyle('default', QML)})
        styles = sorted(name for name, _data in publication.files if name.endswith('.qml'))
        self.assertEqual(len({name.lower() for name in styles}), 2)

    def test_keeps_a_line_to_another_layers_features_as_qgis_wrote_it(self) -> None:
        project = (QUAC_PACKAGE / 'spec' / 'examples' / 'style-key-line' / 'project.qgs').read_text(encoding='utf-8')
        qml = f"<qgis version=\"3.34.4\">{project[project.index('<renderer-v2'):project.index('</renderer-v2>')]}</renderer-v2></qgis>".encode('utf-8')
        # The style names a layer, Lots, that the project does not hold.
        publication = plan(parks_project(), styles={'parks_1': publish.LayerStyle('default', qml)})
        [written] = [data for name, data in publication.files if name.endswith('.qml')]
        self.assertEqual(written, qml)
        self.assertEqual([line['layer'] for line in read_style_key_lines(written.decode('utf-8'))], ['Lots'])
        self.assertEqual(publication.skipped_styles, [])

    def test_leaves_out_a_style_that_names_a_folder_on_this_computer(self) -> None:
        qml = b'<qgis><prop k="name" v="/work/Parks Project/symbols/tree.svg"/></qgis>'
        publication = plan(parks_project(), styles={'parks_1': publish.LayerStyle('default', qml)})
        self.assertEqual(publication.skipped_styles, ['Parks'])
        self.assertFalse([name for name, _data in publication.files if name.endswith('.qml')])
        self.assertNotIn('default', collection(publication, 'parks_1')[1]['assets'])

    def test_copies_each_image_file_a_style_names_in_the_projects_folder_beside_the_style(self) -> None:
        # QGIS writes a raster image marker's file by its full path, and an SVG marker's from the style's folder.
        qml = (
            b'<qgis><layer class="RasterMarker"><Option type="Map"><Option name="imageFile" type="QString" value="/work/Parks Project/symbols/tree.png"/></Option></layer>'
            b'<layer class="SvgMarker"><Option type="Map"><Option value="../../../symbols/bench.svg" type="QString" name="name"/></Option></layer>'
            b'<layer class="SvgMarker"><prop k="name" v="../../../symbols/tree.png"/></layer></qgis>'
        )
        files = {f'{PROJECT_FOLDER}/symbols/tree.png': PNG, f'{PROJECT_FOLDER}/symbols/bench.svg': SVG}
        publication = plan(parks_project(), styles={'parks_1': publish.LayerStyle('default', qml)}, read_file=files.get)
        written = dict(publication.files)
        self.assertEqual(publication.skipped_styles, [])
        self.assertEqual(written['Parks.stac/styles/tree.png'], PNG)
        self.assertEqual(written['Parks.stac/styles/bench.svg'], SVG)
        style = written['Parks.stac/styles/parks_1.qml']
        self.assertIn(b'name="imageFile" type="QString" value="./tree.png"', style)
        self.assertIn(b'value="./bench.svg"', style)
        self.assertIn(b'<prop k="name" v="./tree.png"/>', style)
        self.assertNotIn(b'/work/', style)
        # Each copy is written before the style that names it.
        names = [name for name, _data in publication.files]
        self.assertLess(names.index('Parks.stac/styles/bench.svg'), names.index('Parks.stac/styles/parks_1.qml'))

    def test_copies_a_file_two_styles_name_once_and_two_files_of_one_name_apart(self) -> None:
        first = b'<qgis><prop k="name" v="/work/Parks Project/symbols/tree.svg"/></qgis>'
        second = b'<qgis><prop k="name" v="/work/Parks Project/symbols/tree.svg"/><prop k="name" v="/work/Parks Project/publish/other/tree.svg"/></qgis>'
        files = {f'{PROJECT_FOLDER}/symbols/tree.svg': SVG, f'{PUBLISH_FOLDER}/other/tree.svg': b'<svg id="other"/>'}
        publication = plan(parks_project(), styles={'parks_1': publish.LayerStyle('default', first), 'kinds_4': publish.LayerStyle('default', second)}, read_file=files.get)
        written = dict(publication.files)
        self.assertEqual(sorted(name for name in written if not name.endswith(('.qml', '.json'))), ['Parks.stac/styles/tree-2.svg', 'Parks.stac/styles/tree.svg'])
        self.assertEqual(written['Parks.stac/styles/tree.svg'], SVG)
        self.assertIn(b'v="./tree.svg"/><prop k="name" v="./tree-2.svg"', written['Parks.stac/styles/kinds_4.qml'])

    def test_leaves_a_library_icon_an_address_and_a_file_elsewhere_as_they_are(self) -> None:
        qml = (
            b'<qgis><prop k="name" v="gpsicons/tree.svg"/><prop k="name" v="https://example.test/tree.svg"/>'
            b'<prop k="imageFile" v="/elsewhere/pictures/tree.png"/></qgis>'
        )
        read: list[str] = []
        publication = plan(parks_project(), styles={'parks_1': publish.LayerStyle('default', qml)}, read_file=lambda file_path: read.append(file_path) or PNG)
        self.assertEqual(dict(publication.files)['Parks.stac/styles/parks_1.qml'], qml)
        self.assertEqual(read, [])

    def test_copies_a_file_named_by_a_windows_path(self) -> None:
        project_folder = 'C:\\Work\\Parks Project'
        qml = b'<qgis><prop k="imageFile" v="C:/Work/Parks Project/symbols/tree.png"/></qgis>'
        publication = plan(
            parks_project(), styles={'parks_1': publish.LayerStyle('default', qml)}, path=ntpath, project_folder=project_folder,
            folder=f'{project_folder}\\publish', read_file={'C:\\Work\\Parks Project\\symbols\\tree.png': PNG}.get,
        )
        written = dict(publication.files)
        self.assertEqual(written['Parks.stac/styles/tree.png'], PNG)
        self.assertIn(b'v="./tree.png"', written['Parks.stac/styles/parks_1.qml'])

    def test_copies_an_exported_styles_images_into_its_layers_styles_folder(self) -> None:
        qml = b'<qgis><prop k="imageFile" v="/work/Parks Project/symbols/tree.png"/></qgis>'
        publication = copy_plan(parks_project(), copies=every_copy(*PARKS_LAYERS), styles={'parks_1': publish.LayerStyle('default', qml)}, read_file={f'{PROJECT_FOLDER}/symbols/tree.png': PNG}.get)
        written = dict(publication.files)
        style_path = next(name for name in written if name.endswith('.qml'))
        self.assertEqual(written[f'{posixpath.dirname(style_path)}/tree.png'], PNG)
        name, parks = collection(publication, 'parks_1')
        style = parks['assets']['default']
        self.assertEqual(style['file:checksum'], publish.file_fields(written[style_path])['file:checksum'])
        self.assertIn(b'v="./tree.png"', written[resolve(name, style['href'])])

    def test_removes_an_earlier_image_copy_no_style_names_any_more(self) -> None:
        files = {f'{PROJECT_FOLDER}/symbols/tree.png': PNG, f'{PROJECT_FOLDER}/symbols/bench.svg': SVG}
        earlier = plan(parks_project(), styles={'parks_1': publish.LayerStyle('default', b'<qgis><prop k="imageFile" v="/work/Parks Project/symbols/tree.png"/></qgis>')}, read_file=files.get)
        publication = plan(parks_project(), existing=dict(earlier.files), styles={'parks_1': publish.LayerStyle('default', b'<qgis><prop k="name" v="../../../symbols/bench.svg"/></qgis>')}, read_file=files.get)
        self.assertIn('Parks.stac/styles/tree.png', publication.removals)
        self.assertNotIn('Parks.stac/styles/bench.svg', publication.removals)


def table_xml(layer_id: str, name: str, source: str) -> str:
    """A `<maplayer>` with no geometry and so no box, as QGIS writes a table."""
    return layer_xml(layer_id, name, source).replace('geometry="Point" wkbType="Point"', 'wkbType="NoGeometry"').replace(
        '<wgs84extent><xmin>115.8</xmin><ymin>-32.0</ymin><xmax>115.9</xmax><ymax>-31.9</ymax></wgs84extent>', '')


def with_box(layer: str, box: tuple[float, float, float, float]) -> str:
    """A `<maplayer>` from `layer_xml` with another WGS84 box."""
    return layer.replace('<xmin>115.8</xmin><ymin>-32.0</ymin><xmax>115.9</xmax><ymax>-31.9</ymax>', '<xmin>{}</xmin><ymin>{}</ymin><xmax>{}</xmax><ymax>{}</ymax>'.format(*box))


INSPECTIONS = table_xml('inspections_8', 'Inspections', './publish/tables/inspections.csv')
VISITS = table_xml('visits_9', 'Visits', './publish/tables/visits.csv')
KINDS_ELSEWHERE = with_box(KINDS, (116.0, -33.0, 116.1, -32.9))


class TableAreas(unittest.TestCase):
    """A table's area, which Portolan asks to be the area the table is about rather than the whole world."""

    def project(self, layers: list[str], top: tuple[tuple[str, str], ...], relations: str = '') -> bytes:
        return with_parts(project_xml({}, layers, top=top), f'<relations>{relations}</relations>')

    def area(self, publication, layer_id: str) -> list[list[float]]:
        return collection(publication, layer_id)[1]['extent']['spatial']['bbox']

    def test_gives_a_table_the_area_of_its_first_relations_parent(self) -> None:
        project = self.project(
            [PARKS, KINDS_ELSEWHERE, INSPECTIONS],
            (('parks_1', 'Parks'), ('kinds_4', 'Kinds'), ('inspections_8', 'Inspections')),
            relation_xml('kind_inspections', 'Inspections', 'kinds_4', 'inspections_8') + relation_xml('park_inspections', 'Inspections', 'parks_1', 'inspections_8'),
        )
        publication = plan(project)
        self.assertEqual(self.area(publication, 'inspections_8'), [[116.0, -33.0, 116.1, -32.9]])
        self.assertEqual(documents(publication)['Parks.stac.json']['extent']['spatial']['bbox'], [[115.8, -33.0, 116.1, -31.9]])

    def test_follows_a_parent_that_is_a_table_to_its_own_parent(self) -> None:
        project = self.project(
            [PARKS, KINDS_ELSEWHERE, INSPECTIONS, VISITS],
            (('parks_1', 'Parks'), ('kinds_4', 'Kinds'), ('inspections_8', 'Inspections'), ('visits_9', 'Visits')),
            relation_xml('inspection_visits', 'Visits', 'inspections_8', 'visits_9') + relation_xml('kind_inspections', 'Inspections', 'kinds_4', 'inspections_8'),
        )
        self.assertEqual(self.area(plan(project), 'visits_9'), [[116.0, -33.0, 116.1, -32.9]])

    def test_gives_a_table_whose_relations_are_left_out_the_catalogues_area(self) -> None:
        project = self.project(
            [PARKS, KINDS_ELSEWHERE, TRAILS, INSPECTIONS],
            (('parks_1', 'Parks'), ('kinds_4', 'Kinds'), ('trails_3', 'Trails'), ('inspections_8', 'Inspections')),
            relation_xml('trail_inspections', 'Inspections', 'trails_3', 'inspections_8'),
        )
        publication = plan(project)
        self.assertNotIn('trails_3', beyond_left_out(publication))
        self.assertEqual(self.area(publication, 'inspections_8'), [[115.8, -33.0, 116.1, -31.9]])

    def test_leaves_the_whole_world_where_no_layer_has_an_area(self) -> None:
        project = self.project(
            [INSPECTIONS, web_layer_xml('streets_6', 'Streets', 'type=xyz&url=https://tiles.example.test/%7Bz%7D/%7Bx%7D/%7By%7D.png')],
            (('inspections_8', 'Inspections'), ('streets_6', 'Streets')),
        )
        publication = plan(project)
        self.assertEqual(self.area(publication, 'inspections_8'), [[-180, -90, 180, 90]])
        self.assertEqual(self.area(publication, 'streets_6'), [[-180, -90, 180, 90]])
        self.assertNotIn('extent', documents(publication)['Parks.stac.json'])

    def test_keeps_the_whole_world_for_a_layer_with_geometry_and_no_area(self) -> None:
        project = self.project(
            [PARKS, web_layer_xml('streets_6', 'Streets', 'type=xyz&url=https://tiles.example.test/%7Bz%7D/%7Bx%7D/%7By%7D.png')],
            (('parks_1', 'Parks'), ('streets_6', 'Streets')),
        )
        self.assertEqual(self.area(plan(project), 'streets_6'), [[-180, -90, 180, 90]])


class ProjectSettings(unittest.TestCase):
    """The settings that name another layer, and those that hold an address, under the folder rules."""

    def test_drops_a_relation_whose_parent_is_left_out_and_says_so(self) -> None:
        project = with_parts(parks_project(), f'<relations>{relation_xml("kind_parks", "Kind", "kinds_4", "parks_1")}{relation_xml("trail_parks", "Trail parks", "trails_3", "parks_1")}</relations>')
        publication = plan(project)
        _name, parks = collection(publication, 'parks_1')
        self.assertEqual(parks['quac:related_to'], [{'id': 'kind_parks', 'name': 'Kind', 'parent_collection_id': 'kinds_4', 'fields': [{'parent': 'id', 'child': 'id'}]}])
        self.assertEqual(publication.dropped_relations, [publish.DroppedRelation('Parks', 'Trail parks', 'Trails')])
        self.assertNotIn('trails_3', beyond_left_out(publication))
        self.assertIn('Relations to a layer left out were left out too: Parks (Trail parks, to Trails).', publish.message(publication)[1])

    def test_writes_a_compositions_strength_and_nothing_for_an_association(self) -> None:
        for strength, written in (('Composition', {'strength': 'composition'}), ('1', {'strength': 'composition'}), ('Association', {}), ('composition', {})):
            project = with_parts(parks_project(), f'<relations>{relation_xml("kind_parks", "Kind", "kinds_4", "parks_1", strength=strength)}</relations>')
            _name, parks = collection(plan(project), 'parks_1')
            self.assertEqual(parks['quac:related_to'], [{'id': 'kind_parks', 'name': 'Kind', 'parent_collection_id': 'kinds_4', 'fields': [{'parent': 'id', 'child': 'id'}], **written}], strength)

    def test_drops_the_field_where_every_relation_is_dropped(self) -> None:
        publication = plan(with_parts(parks_project(), f'<relations>{relation_xml("trail_parks", "", "trails_3", "parks_1")}</relations>'))
        self.assertNotIn('quac:related_to', collection(publication, 'parks_1')[1])
        self.assertEqual(publication.dropped_relations, [publish.DroppedRelation('Parks', 'trail_parks', 'Trails')])

    def test_drops_each_form_setting_that_reads_a_layer_left_out_and_says_so(self) -> None:
        parks = with_layer_parts(PARKS, form_parts({
            'id': {'default': "aggregate('Trails', 'count', \"id\", intersects($geometry, geometry(@parent)))", 'visible': "aggregate('trails_3', 'count', \"id\") > 0"},
            'name': {'constraint': "\"name\" <> 'trails_3'", 'editable': "aggregate('Trails', 'count', \"id\") = 0"},
            'kind': {'default': "aggregate('Kinds', 'max', \"name\", intersects($geometry, geometry(@parent)))", 'visible': "\"name\" = 'Trails'"},
        }))
        publication = plan(project_xml({'Recreation': [('parks_1', 'Parks')], 'Base maps': [('trails_3', 'Trails')]}, [parks, TRAILS, KINDS], top=(('kinds_4', 'Kinds'),)))
        columns = {column['name']: column for column in collection(publication, 'parks_1')[1]['table:columns']}
        self.assertEqual({key for key in columns['id'] if key.startswith('quac:')}, set())
        self.assertEqual({key for key in columns['name'] if key.startswith('quac:')}, set())
        # A setting that reads a layer written is kept. Any text naming a layer left out counts, whatever it is compared with.
        self.assertEqual(columns['kind']['quac:default'], {'kind': 'expression', 'expression': "aggregate('Kinds', 'max', \"name\", intersects($geometry, geometry(@parent)))", 'on_update': False})
        self.assertNotIn('quac:visible_when', columns['kind'])
        self.assertEqual(publication.dropped_settings, [
            publish.DroppedSetting('Parks', 'id', 'quac:default', 'Trails'),
            publish.DroppedSetting('Parks', 'id', 'quac:visible_when', 'Trails'),
            publish.DroppedSetting('Parks', 'name', 'quac:constraints', 'Trails'),
            publish.DroppedSetting('Parks', 'name', 'quac:editable_when', 'Trails'),
            publish.DroppedSetting('Parks', 'kind', 'quac:visible_when', 'Trails'),
        ])
        self.assertNotIn('trails_3', beyond_left_out(publication))
        self.assertNotIn("'Trails'", beyond_left_out(publication))
        self.assertIn('The default value of Parks, field id, was left out, because it reads Trails, which was left out.', publication.warnings())
        self.assertIn('Field settings that read a layer left out were left out too: Parks (id, its default value, from Trails),', publish.message(publication)[1])

    def test_keeps_the_other_conditions_and_constraints_of_a_field(self) -> None:
        parks = with_layer_parts(PARKS, form_parts({'name': {'constraint': "\"name\" <> 'Trails'"}}).replace('constraints="4"', 'constraints="5"'))
        parks = parks.replace('<attributeEditorField name="name"/>', '<attributeEditorContainer name="outer" visibilityExpressionEnabled="1" visibilityExpression="&quot;id&quot; &gt; 0"><attributeEditorContainer name="inner" visibilityExpressionEnabled="1" visibilityExpression="aggregate(\'Trails\', \'count\', &quot;id&quot;) &gt; 0"><attributeEditorField name="name"/></attributeEditorContainer></attributeEditorContainer>')
        publication = plan(project_xml({'Recreation': [('parks_1', 'Parks')], 'Base maps': [('trails_3', 'Trails')]}, [parks, TRAILS], ))
        name = next(column for column in collection(publication, 'parks_1')[1]['table:columns'] if column['name'] == 'name')
        self.assertEqual(name['quac:constraints'], {'not_null': 'enforced'})
        self.assertEqual(name['quac:visible_when'], ['"id" > 0'])

    def test_drops_a_form_setting_that_reads_a_layer_left_out_of_wms(self) -> None:
        trails = layer_xml('trails_3', 'Trails', './publish/vector/trails.geojson')
        parks = with_layer_parts(PARKS, form_parts({'id': {'default': "aggregate('Trails', 'count', \"id\", intersects($geometry, geometry(@parent)))"}}))
        project = with_parts(project_xml({'Recreation': [('parks_1', 'Parks')], 'Base maps': [('trails_3', 'Trails')]}, [parks, trails]), '<properties><WMSRestrictedLayers type="QStringList"><value>Trails</value></WMSRestrictedLayers></properties>')
        publication = plan(project)
        self.assertEqual(publication.dropped_settings, [publish.DroppedSetting('Parks', 'id', 'quac:default', 'Trails')])

    def test_takes_an_attachment_folder_as_relative_as_the_javascript_does(self) -> None:
        # The same cases as isProjectRelativeFolder's test in packages/quac/src/generate/stacCatalogue.test.ts.
        for folder in ('photos', 'photos/parks', './photos', '../shared/photos', ' photos '):
            self.assertTrue(is_project_relative_folder(folder), folder)
        for folder in ('/srv/photos', 'C:\\Survey\\sketches', 'c:/survey', 'D:', '\\\\server\\share', '~/photos', 'file:///home/someone/photos', 'https://files.example.test/photos', ' /srv/photos'):
            self.assertFalse(is_project_relative_folder(folder), folder)

    def test_writes_an_attachment_folder_only_where_it_is_relative_to_the_project(self) -> None:
        folders = {'id': '/work/Parks Project/photos', 'name': 'photos/parks'}
        parks = PARKS
        for field_name, root in folders.items():
            parks = with_attachment(parks, field_name, root)
        publication = plan(project_xml({'Recreation': [('parks_1', 'Parks')]}, [parks, KINDS], top=(('kinds_4', 'Kinds'),)))
        columns = {column['name']: column for column in collection(publication, 'parks_1')[1]['table:columns']}
        self.assertEqual(columns['id']['quac:attachment'], {'relative_storage': 'project'})
        self.assertEqual(columns['name']['quac:attachment'], {'default_root': 'photos/parks', 'relative_storage': 'project'})
        self.assertEqual(publication.dropped_folders, [publish.DroppedFolder('Parks', 'id')])
        self.assertIn('Attachment folders on this computer were not written: Parks (id).', publish.message(publication)[1])

    def test_drops_the_initial_active_layer_only_where_it_is_left_out(self) -> None:
        def active(layer_id: str) -> Optional[str]:
            properties = f'<properties><qfieldsync><initialActiveLayer type="QString">{layer_id}</initialActiveLayer></qfieldsync></properties>'
            return documents(plan(with_parts(parks_project(), properties)))['Parks.stac.json'].get('quac:active_collection')

        self.assertEqual(active('kinds_4'), 'kinds_4')
        self.assertIsNone(active('trails_3'))

    def test_keeps_a_filter_which_names_its_own_layer_only(self) -> None:
        filters = escape(json.dumps([{'filter_name': 'Kind', 'layer_id': 'parks_1', 'field_name': 'kind', 'filter_type': 'Single select', 'sql_expression': '"kind" IS @@value@@'}]))
        properties = f'<properties><Mergin><Filtering><Enabled type="bool">true</Enabled><Filters type="QString">{filters}</Filters></Filtering></Mergin></properties>'
        publication = plan(with_parts(parks_project(), properties))
        self.assertEqual(collection(publication, 'parks_1')[1]['quac:filters'], [{'field': 'kind', 'name': 'Kind'}])

    def test_writes_no_icon_whose_address_holds_a_user_name_or_password(self) -> None:
        parks = with_layer_parts(PARKS, layer_variables(quac_icon='https://editor:secret@icons.example.test/park.svg', quac_icon_kind='https://editor@icons.example.test/kind.svg', quac_icon_name='tabler:tag'))
        kinds = with_layer_parts(KINDS, layer_variables(quac_icon='https://icons.example.test/kinds.svg'))
        publication = plan(project_xml({'Recreation': [('parks_1', 'Parks')]}, [parks, kinds], top=(('kinds_4', 'Kinds'),)))
        _name, written = collection(publication, 'parks_1')
        self.assertNotIn('quac:icon', written)
        self.assertEqual({column['name']: column.get('quac:icon') for column in written['table:columns']}, {'id': None, 'name': 'https://cdn.jsdelivr.net/npm/@tabler/icons@3/icons/outline/tag.svg', 'kind': None})
        self.assertEqual(collection(publication, 'kinds_4')[1]['quac:icon'], 'https://icons.example.test/kinds.svg')
        self.assertNotIn('secret', json.dumps(documents(publication)))

    def test_writes_the_categorised_field_of_the_style_it_writes(self) -> None:
        manager = (
            '<map-layer-style-manager current="By kind"><map-layer-style name="By kind"/>'
            '<map-layer-style name="By name"><qgis><renderer-v2 type="categorizedSymbol" attr="name"/></qgis></map-layer-style></map-layer-style-manager>'
            '<renderer-v2 type="categorizedSymbol" attr="kind"/>'
        )
        project = project_xml({'Recreation': [('parks_1', 'Parks')]}, [with_layer_parts(PARKS, manager), KINDS], top=(('kinds_4', 'Kinds'),))
        publication = plan(project, styles={'parks_1': publish.LayerStyle('By kind', QML), 'kinds_4': publish.LayerStyle('default', QML)})
        self.assertEqual(collection(publication, 'parks_1')[1]['assets']['By kind']['quac:categorised_field'], 'kind')
        self.assertNotIn('quac:categorised_field', collection(publication, 'kinds_4')[1]['assets']['default'])

    def test_writes_the_initial_view_in_wgs84_where_it_is_given_one(self) -> None:
        canvas = '<mapcanvas><extent><xmin>12890000</xmin><ymin>-3760000</ymin><xmax>12900000</xmax><ymax>-3750000</ymax></extent><destinationsrs><spatialrefsys><authid>EPSG:3857</authid></spatialrefsys></destinationsrs></mapcanvas>'
        project = with_parts(parks_project(), canvas)
        given: list[Any] = []

        def wgs84_box(extent: Any) -> Any:
            given.append(extent)
            return publish.BoundingBox(115.8, -32.0, 115.9, -31.9)

        publication = publish.plan_publication('Parks.qgs', project, {}, {}, PROJECT_FOLDER, PUBLISH_FOLDER, {}, {}.get, posixpath, wgs84_box=wgs84_box)
        self.assertEqual(documents(publication)['Parks.stac.json']['quac:initial_view'], [115.8, -32.0, 115.9, -31.9])
        self.assertEqual([(extent.xmin, extent.ymax, extent.crs) for extent in given], [(12890000, -3750000, 'EPSG:3857')])
        self.assertNotIn('quac:initial_view', documents(plan(project))['Parks.stac.json'])
        unknown = publish.plan_publication('Parks.qgs', project, {}, {}, PROJECT_FOLDER, PUBLISH_FOLDER, {}, {}.get, posixpath, wgs84_box=lambda extent: None)
        self.assertNotIn('quac:initial_view', documents(unknown)['Parks.stac.json'])


class AnEarlierCatalogue(unittest.TestCase):
    def test_leaves_a_root_that_is_not_a_quac_catalogue_alone(self) -> None:
        for existing in (b'not json', b'[]', json.dumps({'type': 'Collection'}).encode(), json.dumps({'type': 'Catalog', 'stac_extensions': []}).encode()):
            with self.subTest(existing=existing):
                publication = plan(parks_project(), existing={'Parks.stac.json': existing})
                self.assertEqual(publication.files, [])
                self.assertEqual(publication.removals, [])
                self.assertIn('Parks.stac.json in the chosen folder is not a QUAC catalogue', publication.refusal)

    def test_writes_over_a_quac_catalogue_of_an_earlier_schema_version(self) -> None:
        existing = json.dumps({'type': 'Catalog', 'stac_extensions': ['https://vectoriahq.github.io/quac/v0.1.0/schema.json'], 'links': []}).encode()
        self.assertIsNone(plan(parks_project(), existing={'Parks.stac.json': existing}).refusal)

    def test_removes_only_what_the_earlier_catalogue_linked_and_this_one_does_not(self) -> None:
        styles = {layer_id: publish.LayerStyle('default', QML) for layer_id in ('parks_1', 'playgrounds_2', 'trails_3', 'kinds_4')}
        first = plan(parks_project(trails=layer_xml('trails_3', 'Trails', './publish/vector/trails.geojson')), styles=styles)
        on_disk = dict(first.files)
        on_disk['Parks.stac/notes.txt'] = b'kept'
        on_disk['vector/trails.geojson'] = b'{}'
        second = plan(project_xml({'Recreation': [('parks_1', 'Parks'), ('playgrounds_2', 'Playgrounds')]}, [PARKS, PLAYGROUNDS, KINDS], top=(('kinds_4', 'Kinds'),)), existing=on_disk, styles=styles)
        self.assertEqual(second.removals, [
            'Parks.stac/catalogs/base-maps/catalog.json',
            'Parks.stac/catalogs/base-maps/collections/trails_3.json',
            'Parks.stac/styles/trails_3.qml',
        ])
        self.assertEqual(publish.emptied_folders(second.removals, 'Parks.stac'), ['Parks.stac/catalogs/base-maps/collections', 'Parks.stac/catalogs/base-maps', 'Parks.stac/catalogs', 'Parks.stac/styles'])

    def test_never_removes_outside_its_own_folder(self) -> None:
        root = {
            'type': 'Catalog', 'stac_extensions': [publish.QUAC_SCHEMA_URL],
            'links': [
                {'rel': 'child', 'href': './vector/parks.json'},
                {'rel': 'child', 'href': './Parks.stac/../other.json'},
                {'rel': 'child', 'href': '/etc/passwd.json'},
                {'rel': 'child', 'href': 'https://example.test/catalog.json'},
                {'rel': 'child', 'href': './Parks.stac/old%20layer.json'},
            ],
        }
        old_layer = {'type': 'Collection', 'links': [], 'assets': {'s': {'href': '../vector/parks.qml', 'roles': ['style']}, 't': {'href': './styles/old.qml', 'roles': ['style']}}}
        publication = plan(parks_project(), existing={'Parks.stac.json': json.dumps(root).encode(), 'Parks.stac/old layer.json': json.dumps(old_layer).encode()})
        self.assertEqual(publication.removals, ['Parks.stac/old layer.json', 'Parks.stac/styles/old.qml'])

    def test_does_not_remove_a_document_written_again_in_another_case(self) -> None:
        root = {'type': 'Catalog', 'stac_extensions': [publish.QUAC_SCHEMA_URL], 'links': [{'rel': 'child', 'href': './Parks.stac/collections/KINDS_4.json'}]}
        publication = plan(parks_project(), existing={'Parks.stac.json': json.dumps(root).encode()})
        self.assertEqual(publication.removals, [])


def copy_plan(project: bytes, *, copies: Optional[dict[str, Any]] = None, existing: Optional[dict[str, bytes]] = None, opened: Optional[set[str]] = None, failures: Optional[set[str]] = None, unchanged: Optional[set[str]] = None, styles: Optional[dict[str, Any]] = None, thumbnail: Any = None, read_file: Any = None, **portolan: Any):
    return publish.plan_publication(
        'Parks.qgz', qgz(project), {}, {}, PROJECT_FOLDER, PUBLISH_FOLDER, styles or {}, (existing or {}).get, posixpath,
        opened_layer_ids=opened, copies=copies, copy_failures=failures, unchanged=unchanged, thumbnail=thumbnail, read_file=read_file or (lambda _path: None), **portolan,
    )


# The folder of each layer's Collection in an export of `parks_project()`, by layer id; a layer outside any group has a folder of its own in `Parks.stac`.
PARKS_FOLDERS = {
    'parks_1': 'Parks.stac/recreation/parks_1',
    'playgrounds_2': 'Parks.stac/recreation/playgrounds_2',
    'trails_3': 'Parks.stac/base-maps/trails_3',
    'kinds_4': 'Parks.stac/kinds_4',
}


def folder_of(layer_id: str, folders: Optional[dict[str, str]] = None) -> str:
    return (PARKS_FOLDERS if folders is None else folders).get(layer_id, f'Parks.stac/{layer_id}')


def copied_as(layer_id: str, extension: str, size: int = 2048, checksum: str = '1220' + 'cd' * 32, *rest: Any) -> Any:
    """A copy of a layer's data in its Collection's folder."""
    return publish.CopiedData(f'{folder_of(layer_id)}/{layer_id}.{extension}', size, checksum, *rest)


def parquet(layer_id: str, size: int = 4096, folders: Optional[dict[str, str]] = None) -> Any:
    return publish.CopiedData(f'{folder_of(layer_id, folders)}/{layer_id}.parquet', size, '1220' + 'ab' * 32)


def every_copy(*layer_ids: str, folders: Optional[dict[str, str]] = None) -> dict[str, list[Any]]:
    """A copy of each layer's data, in the folder `folders` gives its Collection, by default the one it has in `parks_project()`."""
    return {layer_id: [parquet(layer_id, folders=folders)] for layer_id in layer_ids}


PARKS_LAYERS = ('parks_1', 'playgrounds_2', 'trails_3', 'kinds_4')


def database_layer(layer_id: str, name: str, flags: dict[str, str]) -> str:
    """A PostgreSQL `<maplayer>` whose fields carry `configurationFlags`, by field name."""
    fields = ''.join(f'<field configurationFlags={quoteattr(flag)} name={quoteattr(field)}/>' for field, flag in flags.items())
    return f'''
    <maplayer type="vector" geometry="Point" wkbType="Point" readOnly="0">
      <id>{escape(layer_id)}</id>
      <datasource>dbname='council' host=db.example.test user='reader' password='example-secret' table="public"."{escape(layer_id)}" (geom)</datasource>
      <layername>{escape(name)}</layername>
      <srs><spatialrefsys nativeFormat="Wkt"><authid>EPSG:4326</authid></spatialrefsys></srs>
      <provider encoding="UTF-8">postgres</provider>
      <fieldConfiguration>{fields}</fieldConfiguration>
      <previewExpression>"owner"</previewExpression>
    </maplayer>'''


class AnExport(unittest.TestCase):
    def test_copies_every_vector_layer_wherever_its_data_is(self) -> None:
        publication = copy_plan(parks_project(), copies={})
        self.assertEqual(sorted(request.layer_id for request in publication.to_copy), sorted(PARKS_LAYERS))

    def test_points_each_layer_at_its_copy_and_makes_it_read_only(self) -> None:
        publication = copy_plan(parks_project(), copies=every_copy(*PARKS_LAYERS))
        self.assertEqual(publication.left_out, [])
        for layer_id in PARKS_LAYERS:
            name, written = collection(publication, layer_id)
            data = written['assets']['data']
            self.assertEqual(name, f'{folder_of(layer_id)}/collection.json')
            self.assertEqual(data['href'], f'./{layer_id}.parquet')
            self.assertEqual({key: value for key, value in data.items() if key != 'href'}, {
                'type': 'application/vnd.apache.parquet', 'roles': ['data'], 'proj:code': 'EPSG:4326', 'file:size': 4096, 'file:checksum': '1220' + 'ab' * 32,
                'table:primary_geometry': 'geometry',
            })
            self.assertFalse(written['quac:editable'])
            self.assertIn(publish.FILE_EXTENSION, written['stac_extensions'])
        self.assertEqual(publish.message(publication), ('info', 'Exported the STAC catalogue Parks.stac/catalog.json. Copied the data of 4 layers.'))

    def test_names_each_copys_coordinate_system_and_the_layers_apart(self) -> None:
        trails = TRAILS.replace('geometry="Point" wkbType="Point"', 'geometry="Line" wkbType="MultiLineString"').replace('EPSG:4326', 'EPSG:28355')
        project = project_xml({}, [PARKS, trails, INSPECTIONS], top=(('parks_1', 'Parks'), ('trails_3', 'Trails'), ('inspections_8', 'Inspections')))
        copies = {layer_id: [parquet(layer_id)] + [copied_as(layer_id, extension) for extension in ('fgb', 'pmtiles', 'csv')] for layer_id in ('parks_1', 'trails_3')}
        publication = copy_plan(project, copies=copies | {'inspections_8': [parquet('inspections_8'), copied_as('inspections_8', 'csv')]})
        parks, trails, inspections = (collection(publication, layer_id)[1] for layer_id in ('parks_1', 'trails_3', 'inspections_8'))
        crs_of = lambda written: {key: asset.get('proj:code') for key, asset in written['assets'].items() if key in ('data', 'flatgeobuf', 'pmtiles', 'csv')}
        self.assertEqual(crs_of(parks), {'data': 'EPSG:4326', 'flatgeobuf': 'EPSG:4326', 'pmtiles': 'EPSG:3857', 'csv': 'EPSG:4326'})
        self.assertEqual(crs_of(trails), {'data': 'EPSG:4326', 'flatgeobuf': 'EPSG:4326', 'pmtiles': 'EPSG:3857', 'csv': None})
        self.assertEqual(crs_of(inspections), {'data': None, 'csv': None})
        self.assertEqual((parks['quac:layer_crs'], trails['quac:layer_crs'], inspections.get('quac:layer_crs')), ('EPSG:4326', 'EPSG:28355', None))
        self.assertEqual([written['stac_extensions'].count(PROJECTION) for written in (parks, trails, inspections)], [1, 1, 0])

    def test_adds_a_copy_in_another_format_beside_the_data(self) -> None:
        copies = every_copy(*PARKS_LAYERS)
        copies['parks_1'] = [parquet('parks_1'), copied_as('parks_1', 'fgb')]
        name, parks = collection(copy_plan(parks_project(), copies=copies), 'parks_1')
        self.assertEqual(list(parks['assets']), ['data', 'flatgeobuf'])
        extra = parks['assets']['flatgeobuf']
        self.assertEqual((resolve(name, extra['href']), extra['type'], extra['roles']), ('Parks.stac/recreation/parks_1/parks_1.fgb', 'application/vnd.flatgeobuf', ['data']))

    def test_names_the_geometry_column_of_a_geoparquet_copy_of_a_layer_with_geometry_alone(self) -> None:
        copies = {
            'trails_3': [parquet('trails_3'), copied_as('trails_3', 'fgb')],
            'playgrounds_2': [copied_as('playgrounds_2', 'fgb')],
            'inspections_8': [parquet('inspections_8')],
        }
        project = project_xml({}, [TRAILS, PLAYGROUNDS, INSPECTIONS], top=(('trails_3', 'Trails'), ('playgrounds_2', 'Playgrounds'), ('inspections_8', 'Inspections')))
        publication = copy_plan(project, copies=copies)
        trails, playgrounds, inspections = (collection(publication, layer_id)[1] for layer_id in ('trails_3', 'playgrounds_2', 'inspections_8'))
        self.assertEqual(trails['assets']['data']['table:primary_geometry'], publish.GEOPARQUET_GEOMETRY_COLUMN)
        self.assertIn('https://stac-extensions.github.io/table/v1.4.0/schema.json', trails['stac_extensions'])
        self.assertNotIn('table:primary_geometry', trails['assets']['flatgeobuf'])
        self.assertNotIn('table:primary_geometry', playgrounds['assets']['data'])
        self.assertNotIn('table:primary_geometry', inspections['assets']['data'])
        self.assertNotIn('table:primary_geometry', trails)

    def test_adds_geopackage_geojson_and_csv_copies_keyed_by_format_the_csv_as_a_table(self) -> None:
        copies = every_copy(*PARKS_LAYERS)
        copies['parks_1'] = [parquet('parks_1')] + [copied_as('parks_1', extension) for extension in ('gpkg', 'geojson', 'csv')]
        name, parks = collection(copy_plan(parks_project(), copies=copies), 'parks_1')
        self.assertEqual(list(parks['assets']), ['data', 'geopackage', 'geojson', 'csv'])
        self.assertEqual(
            [(resolve(name, parks['assets'][key]['href']), parks['assets'][key]['type'], parks['assets'][key]['roles']) for key in ('geopackage', 'geojson', 'csv')],
            [
                ('Parks.stac/recreation/parks_1/parks_1.gpkg', 'application/geopackage+sqlite3', ['data']),
                ('Parks.stac/recreation/parks_1/parks_1.geojson', 'application/geo+json', ['data']),
                ('Parks.stac/recreation/parks_1/parks_1.csv', 'text/csv', ['table']),
            ],
        )

    def test_never_makes_a_csv_copy_the_layers_data(self) -> None:
        copies = {layer_id: [copied_as(layer_id, 'csv', 512, '1220' + '45' * 32)] for layer_id in PARKS_LAYERS}
        exported = copy_plan(parks_project(), copies=copies)
        self.assertEqual(exported.left_out, [])
        parks = collection(exported, 'parks_1')[1]
        self.assertEqual(list(parks['assets']), ['csv'])
        self.assertEqual(parks['assets']['csv']['roles'], ['table'])
        again = copy_plan(parks_project(), copies=every_copy(*PARKS_LAYERS), existing=dict(exported.files))
        self.assertIn('Parks.stac/recreation/parks_1/parks_1.csv', again.removals)

    def test_registers_a_pmtiles_copy_by_a_link_and_a_visual_asset(self) -> None:
        copies = every_copy(*PARKS_LAYERS)
        copies['parks_1'] = [parquet('parks_1'), copied_as('parks_1', 'pmtiles', 1024, '1220' + 'ef' * 32)]
        publication = copy_plan(parks_project(), copies=copies)
        name, parks = collection(publication, 'parks_1')
        self.assertEqual(list(parks['assets']), ['data', 'pmtiles'])
        visual = parks['assets']['pmtiles']
        self.assertEqual((resolve(name, visual['href']), visual['type'], visual['roles'], visual['file:size']), ('Parks.stac/recreation/parks_1/parks_1.pmtiles', 'application/vnd.pmtiles', ['visual'], 1024))
        links = [link for link in parks['links'] if link['rel'] == 'pmtiles']
        self.assertEqual(len(links), 1)
        self.assertEqual((resolve(name, links[0]['href']), links[0]['type'], links[0]['pmtiles:layers']), ('Parks.stac/recreation/parks_1/parks_1.pmtiles', 'application/vnd.pmtiles', ['parks_1']))
        self.assertIn('https://stac-extensions.github.io/web-map-links/v1.3.0/schema.json', parks['stac_extensions'])
        again = copy_plan(parks_project(), copies=every_copy(*PARKS_LAYERS), existing=dict(publication.files))
        self.assertIn('Parks.stac/recreation/parks_1/parks_1.pmtiles', again.removals)

    def test_publishes_a_layer_with_a_pmtiles_copy_alone_without_a_data_asset(self) -> None:
        copies = {layer_id: [copied_as(layer_id, 'pmtiles', 512, '1220' + '01' * 32)] for layer_id in PARKS_LAYERS}
        publication = copy_plan(parks_project(), copies=copies)
        self.assertEqual(publication.left_out, [])
        trails = collection(publication, 'trails_3')[1]
        self.assertEqual(list(trails['assets']), ['pmtiles'])
        self.assertEqual([link['rel'] for link in trails['links'] if link['rel'] == 'pmtiles'], ['pmtiles'])

    def test_says_where_geoparquet_could_not_be_written(self) -> None:
        publication = copy_plan(parks_project(), copies=every_copy(*PARKS_LAYERS))
        publication.geoparquet_fallback = True
        level, text = publish.message(publication)
        self.assertEqual(level, 'warning')
        self.assertIn("The vector layers were copied as FlatGeobuf, because this version of QGIS can't write GeoParquet.", text)

    def test_names_a_layer_whose_copy_failed(self) -> None:
        publication = copy_plan(parks_project(), copies=every_copy('parks_1', 'playgrounds_2', 'kinds_4'), failures={'trails_3'})
        self.assertEqual(publication.left_out, [publish.LeftOutLayer('Trails', publish.COPY_FAILED)])
        self.assertIn('To see why each copy failed, open the QUAC tab of the Log Messages panel.', publish.message(publication)[1])

    def test_removes_a_linked_catalogue_in_the_folder(self) -> None:
        styles = {layer_id: publish.LayerStyle('default', QML) for layer_id in PARKS_LAYERS}
        linked = plan(parks_project(), styles=styles)
        self.assertIn('Parks.stac.json', dict(linked.files))
        self.assertIn('Parks.stac/styles/parks_1.qml', dict(linked.files))
        exported = copy_plan(parks_project(), copies=every_copy(*PARKS_LAYERS), styles=styles, existing=dict(linked.files))
        self.assertEqual(exported.refusal, None)
        self.assertEqual(exported.removals, sorted(name for name, _data in linked.files))
        self.assertEqual(publish.emptied_folders(exported.removals, 'Parks.stac'), ['Parks.stac/catalogs/recreation/collections', 'Parks.stac/catalogs/recreation', 'Parks.stac/catalogs', 'Parks.stac/collections', 'Parks.stac/styles'])

    def test_is_removed_by_a_linked_catalogue_written_in_the_folder(self) -> None:
        styles = {layer_id: publish.LayerStyle('default', QML) for layer_id in PARKS_LAYERS}
        copies = every_copy(*PARKS_LAYERS)
        exported = copy_plan(parks_project(), copies=copies, styles=styles, thumbnail=lambda _ids: PNG)
        self.assertIn('Parks.stac/recreation/parks_1/thumbnail.png', dict(exported.files))
        linked = plan(parks_project(), styles=styles, existing=dict(exported.files))
        self.assertEqual(linked.refusal, None)
        self.assertEqual(linked.removals, sorted({name for name, _data in exported.files} | {copy.path for layer_copies in copies.values() for copy in layer_copies}))
        self.assertFalse({name for name, _data in linked.files} & set(linked.removals))

    def test_leaves_the_other_ways_root_where_it_is_not_a_quac_catalogue(self) -> None:
        exported = copy_plan(parks_project(), copies=every_copy(*PARKS_LAYERS), existing={'Parks.stac.json': b'{"type": "Catalog"}'})
        self.assertEqual((exported.refusal, exported.removals), (None, []))
        linked = plan(parks_project(), existing={'Parks.stac/catalog.json': b'not JSON'})
        self.assertEqual((linked.refusal, linked.removals), (None, []))

    def test_copies_a_database_layer_but_not_a_web_map_or_a_layer_qgis_could_not_open(self) -> None:
        owners = database_layer('owners_5', 'Owners', {'owner': 'NoFlag'})
        aerial = web_layer_xml('aerial_6', 'Aerial', 'layers=a&styles&url=https://maps.example.test/wms')
        project = project_xml({}, [PARKS, KINDS, TRAILS, owners, aerial], top=(('parks_1', 'Parks'), ('kinds_4', 'Kinds'), ('trails_3', 'Trails'), ('owners_5', 'Owners'), ('aerial_6', 'Aerial')))
        publication = copy_plan(project, copies=every_copy('parks_1', 'kinds_4', 'owners_5'), opened={'parks_1', 'kinds_4', 'owners_5', 'aerial_6'})
        self.assertEqual([request.layer_id for request in publication.to_copy], ['parks_1', 'kinds_4', 'owners_5'])
        self.assertEqual(publication.left_out, [publish.LeftOutLayer('Trails', publish.NOT_OPENED)])
        self.assertEqual([link['rel'] for link in collection(publication, 'aerial_6')[1]['links'] if link['rel'] == 'wms'], ['wms'])

    def test_copies_a_raster_layer_as_a_cog_wherever_its_data_is(self) -> None:
        elevation = web_layer_xml('elevation_8', 'Elevation', '../Shared data/elevation.tif', provider='gdal')
        depths = web_layer_xml('depths_9', 'Depths', "dbname='survey' host=db.example.test table=\"public\".\"depths\" (rast)", provider='postgresraster')
        aerial = web_layer_xml('aerial_6', 'Aerial', 'layers=a&styles&url=https://maps.example.test/wms')
        project = project_xml({}, [PARKS, KINDS, elevation, depths, aerial], top=(('parks_1', 'Parks'), ('kinds_4', 'Kinds'), ('elevation_8', 'Elevation'), ('depths_9', 'Depths'), ('aerial_6', 'Aerial')))
        copies = every_copy('parks_1', 'kinds_4')
        for layer_id in ('elevation_8', 'depths_9'):
            copies[layer_id] = [copied_as(layer_id, 'tif', 8192, '1220' + '23' * 32)]
        publication = copy_plan(project, copies=copies)
        self.assertEqual([request.layer_id for request in publication.to_copy], ['parks_1', 'kinds_4', 'elevation_8', 'depths_9'])
        self.assertEqual(publication.left_out, [])
        for layer_id in ('elevation_8', 'depths_9'):
            name, written = collection(publication, layer_id)
            data = written['assets']['data']
            self.assertEqual((resolve(name, data['href']), data['type'], data['roles']), (f'Parks.stac/{layer_id}/{layer_id}.tif', 'image/tiff; application=geotiff; profile=cloud-optimized', ['data']))
            self.assertFalse(written['quac:editable'])
        self.assertNotIn('survey', json.dumps(documents(publication)))
        self.assertEqual(publish.message(publication), ('info', 'Exported the STAC catalogue Parks.stac/catalog.json. Copied the data of 4 layers.'))

    def test_leaves_the_fields_qgis_server_excludes_out_of_a_copy_with_what_uses_them(self) -> None:
        owners = database_layer('owners_5', 'Owners', {'id': 'NoFlag', 'owner': 'HideFromWfs', 'parcel': 'NoFlag'})
        sales = database_layer('sales_7', 'Sales', {'id': 'NoFlag', 'owner': 'NoFlag'})
        project = with_parts(
            project_xml({}, [owners, sales], top=(('owners_5', 'Owners'), ('sales_7', 'Sales'))),
            f'<relations>{relation_xml("owner_sales", "Sales", "owners_5", "sales_7", "owner")}</relations>',
        )
        publication = copy_plan(project, copies=every_copy('owners_5', 'sales_7'))
        self.assertEqual(publication.to_copy[0], publish.CopyRequest('owners_5', 'Owners', frozenset({'owner'})))
        owners_written = collection(publication, 'owners_5')[1]
        self.assertEqual([column['name'] for column in owners_written['table:columns']], ['id', 'parcel'])
        self.assertNotIn('quac:display_field', owners_written)
        self.assertNotIn('quac:related_to', collection(publication, 'sales_7')[1])
        self.assertEqual(publication.dropped_for_hidden_fields, [publish.DroppedForHiddenField('Sales', 'the relation Sales')])
        self.assertIn('The relation Sales of Sales was left out, because it uses a field QGIS Server excludes, which the copy leaves out.', publication.warnings())
        self.assertNotIn('example-secret', json.dumps(documents(publication)))

    def test_gives_a_child_layer_the_fields_of_its_first_relation_to_be_sorted_by(self) -> None:
        owners = database_layer('owners_5', 'Owners', {'id': 'NoFlag', 'owner': 'NoFlag'})
        sales = database_layer('sales_7', 'Sales', {'id': 'NoFlag', 'owner': 'NoFlag'})
        project = with_parts(
            project_xml({}, [TRAILS, owners, sales], top=(('trails_3', 'Trails'), ('owners_5', 'Owners'), ('sales_7', 'Sales'))),
            f'<relations>{relation_xml("owner_sales", "Sales", "owners_5", "sales_7", "owner")}{relation_xml("trail_sales", "Trail sales", "trails_3", "sales_7")}</relations>',
        )
        # The parent of the first is not copied, and the table is sorted by its own field all the same.
        publication = copy_plan(project, copies={}, opened={'sales_7'})
        requests = {request.layer_id: request for request in publication.to_copy}
        self.assertEqual(sorted(requests), ['sales_7'])
        self.assertEqual(requests['sales_7'].sort_fields, ('owner',))

    def test_gives_a_parent_no_fields_to_be_sorted_by(self) -> None:
        owners = database_layer('owners_5', 'Owners', {'id': 'NoFlag', 'owner': 'NoFlag'})
        sales = database_layer('sales_7', 'Sales', {'id': 'NoFlag', 'owner': 'NoFlag'})
        project = with_parts(
            project_xml({}, [owners, sales], top=(('owners_5', 'Owners'), ('sales_7', 'Sales'))),
            f'<relations>{relation_xml("owner_sales", "Sales", "owners_5", "sales_7", "owner")}</relations>',
        )
        publication = copy_plan(project, copies={})
        self.assertEqual({request.layer_id: request.sort_fields for request in publication.to_copy}, {'owners_5': (), 'sales_7': ('owner',)})

    def test_gives_no_fields_to_be_sorted_by_where_the_relation_uses_an_excluded_one(self) -> None:
        owners = database_layer('owners_5', 'Owners', {'id': 'NoFlag', 'owner': 'HideFromWfs'})
        sales = database_layer('sales_7', 'Sales', {'id': 'NoFlag', 'owner': 'NoFlag'})
        project = with_parts(
            project_xml({}, [owners, sales], top=(('owners_5', 'Owners'), ('sales_7', 'Sales'))),
            f'<relations>{relation_xml("owner_sales", "Sales", "owners_5", "sales_7", "owner")}</relations>',
        )
        publication = copy_plan(project, copies={})
        self.assertEqual([request.sort_fields for request in publication.to_copy], [(), ()])

    def test_leaves_a_display_expression_that_uses_an_excluded_field_out_of_a_copy(self) -> None:
        def with_expression(layer_xml: str) -> str:
            return layer_xml.replace('<previewExpression>"owner"</previewExpression>', '<previewExpression>"id" || \' \' || "owner"</previewExpression>')

        owners = with_expression(database_layer('owners_5', 'Owners', {'id': 'NoFlag', 'owner': 'HideFromWfs'}))
        sales = with_expression(database_layer('sales_7', 'Sales', {'id': 'NoFlag', 'owner': 'NoFlag'}))
        project = project_xml({}, [owners, sales], top=(('owners_5', 'Owners'), ('sales_7', 'Sales')))
        publication = copy_plan(project, copies=every_copy('owners_5', 'sales_7'))
        self.assertNotIn('quac:display_expression', collection(publication, 'owners_5')[1])
        self.assertEqual(collection(publication, 'sales_7')[1]['quac:display_expression'], '"id" || \' \' || "owner"')

    def test_leaves_a_map_tip_that_uses_an_excluded_field_out_of_a_copy_and_says_so(self) -> None:
        def with_map_tip(layer_xml: str, template: str) -> str:
            return layer_xml.replace('</previewExpression>', f'</previewExpression><mapTip enabled="1">{escape(template)}</mapTip>')

        owners = with_map_tip(database_layer('owners_5', 'Owners', {'id': 'NoFlag', 'owner': 'HideFromWfs'}), 'Owned by [% "owner" %]')
        sales = with_map_tip(database_layer('sales_7', 'Sales', {'id': 'NoFlag', 'owner': 'NoFlag'}), 'Sold to [% "owner" %]')
        parcels = with_map_tip(database_layer('parcels_9', 'Parcels', {'id': 'NoFlag', 'owner': 'HideFromWms'}), 'owner withheld, parcel [% "id" %]')
        project = project_xml({}, [owners, sales, parcels], top=(('owners_5', 'Owners'), ('sales_7', 'Sales'), ('parcels_9', 'Parcels')))
        publication = copy_plan(project, copies=every_copy('owners_5', 'sales_7', 'parcels_9'))
        self.assertNotIn('quac:map_tip', collection(publication, 'owners_5')[1])
        self.assertEqual(collection(publication, 'sales_7')[1]['quac:map_tip'], 'Sold to [% "owner" %]')
        self.assertEqual(collection(publication, 'parcels_9')[1]['quac:map_tip'], 'owner withheld, parcel [% "id" %]')
        self.assertEqual(publication.dropped_for_hidden_fields, [publish.DroppedForHiddenField('Owners', 'the map tip')])
        self.assertIn('The map tip of Owners was left out, because it uses a field QGIS Server excludes, which the copy leaves out.', publication.warnings())
        self.assertIn('Relations, choices, map tips and field rules that use a field QGIS Server excludes, which a copy leaves out, were left out too: Owners (the map tip).', publish.message(publication)[1])

    def test_records_how_each_copy_was_made(self) -> None:
        made = {'processing:software': {'QUAC plugin for QGIS': '0.6.0', 'QGIS': '3.44.3', 'GDAL': '3.13.3'}, 'processing:version': '1', 'processing:lineage': 'Copied.'}
        copies = {layer_id: [copied_as(layer_id, 'parquet', 4096, '1220' + 'ab' * 32, '2026-11-20T01:02:03Z', made)] for layer_id in PARKS_LAYERS}
        parks = collection(copy_plan(parks_project(), copies=copies), 'parks_1')[1]
        self.assertEqual({key: parks['assets']['data'][key] for key in ('updated', 'processing:software', 'processing:version', 'processing:lineage')}, {'updated': '2026-11-20T01:02:03Z', **made})
        self.assertIn(publish.PROCESSING_EXTENSION, parks['stac_extensions'])

    def test_gives_a_copied_layer_its_feature_count(self) -> None:
        publication = publish.plan_publication('Parks.qgz', qgz(parks_project()), {}, {}, PROJECT_FOLDER, PUBLISH_FOLDER, {}, {}.get, posixpath, copies=every_copy(*PARKS_LAYERS), row_counts={'parks_1': 12, 'trails_3': 0})
        parks, trails, kinds = (collection(publication, layer_id)[1] for layer_id in ('parks_1', 'trails_3', 'kinds_4'))
        self.assertEqual((parks['table:row_count'], trails['table:row_count']), (12, 0))
        self.assertNotIn('table:row_count', kinds)
        self.assertIn('https://stac-extensions.github.io/table/v1.4.0/schema.json', trails['stac_extensions'])

    def test_names_the_layers_whose_copies_were_kept(self) -> None:
        publication = copy_plan(parks_project(), copies=every_copy(*PARKS_LAYERS), unchanged={'parks_1', 'kinds_4', 'trails_3'})
        self.assertEqual(publication.copied, ['Playgrounds'])
        self.assertEqual(sorted(publication.unchanged), ['Kinds', 'Parks', 'Trails'])
        self.assertEqual(publish.message(publication), ('info', 'Exported the STAC catalogue Parks.stac/catalog.json. Copied the data of one layer. 3 layers were unchanged and kept as they were.'))

    def test_writes_each_copy_in_its_collections_folder_by_layer_id(self) -> None:
        self.assertEqual(publish.copy_path('Parks.stac/base-maps/trails_3', 'trails_3', 'parquet'), 'Parks.stac/base-maps/trails_3/trails_3.parquet')
        self.assertEqual(publish.copy_path('Parks.stac/a_b', 'a:b', 'fgb'), 'Parks.stac/a_b/a_b.fgb')
        self.assertEqual(copy_plan(parks_project(), copies={}).layer_folders, PARKS_FOLDERS)
        self.assertEqual(publish.export_layer_folders('Parks.qgz', qgz(parks_project())), PARKS_FOLDERS)



def utc(*parts: int) -> datetime:
    return datetime(*parts, tzinfo=timezone.utc)


class TimeSpans(unittest.TestCase):
    """A copied vector layer's `extent.temporal`, the time span of its data, which Portolan asks of a table with a time dimension (PORTO-FMT-037)."""

    def plan(self, inspections: str = INSPECTIONS, **options: Any):
        project = project_xml({}, [PARKS, inspections], top=(('parks_1', 'Parks'), ('inspections_8', 'Inspections')))
        return copy_plan(project, copies=every_copy('parks_1', 'inspections_8'), **options)

    def interval(self, publication, layer_id: str) -> list[list[Optional[str]]]:
        return collection(publication, layer_id)[1]['extent']['temporal']['interval']

    def test_reads_the_fields_the_layers_temporal_settings_name(self) -> None:
        self.assertEqual(publish.time_span_columns(['visited'], ['visited', 'booked'], frozenset()), ['visited'])
        self.assertEqual(publish.time_span_columns(['opened', 'closed'], ['opened', 'closed', 'booked'], frozenset()), ['opened', 'closed'])

    def test_otherwise_reads_the_layers_one_date_column(self) -> None:
        self.assertEqual(publish.time_span_columns(None, ['visited'], frozenset()), ['visited'])
        self.assertEqual(publish.time_span_columns(None, ['visited', 'booked'], frozenset({'booked'})), ['visited'])

    def test_stays_open_for_several_date_columns_none_or_settings_it_cannot_follow(self) -> None:
        self.assertEqual(publish.time_span_columns(None, ['visited', 'booked'], frozenset()), [])
        self.assertEqual(publish.time_span_columns(None, [], frozenset()), [])
        self.assertEqual(publish.time_span_columns(None, ['visited'], frozenset({'visited'})), [])
        # Settings naming a field that is not a date or date-time column, one the copy leaves out, or none at all.
        self.assertEqual(publish.time_span_columns(['note'], ['visited'], frozenset()), [])
        self.assertEqual(publish.time_span_columns(['visited'], ['visited', 'booked'], frozenset({'visited'})), [])
        self.assertEqual(publish.time_span_columns([], ['visited'], frozenset()), [])

    def test_gives_the_earliest_and_latest_times_in_utc(self) -> None:
        self.assertEqual(publish.time_span([utc(2026, 5, 11), utc(2025, 4, 8), utc(2026, 4, 20)]), ['2025-04-08T00:00:00Z', '2026-05-11T00:00:00Z'])
        self.assertEqual(publish.time_span([utc(2025, 4, 8, 10, 30, 5, 250_000)]), ['2025-04-08T10:30:05.250Z', '2025-04-08T10:30:05.250Z'])
        self.assertIsNone(publish.time_span([]))

    def test_gives_a_copied_table_its_time_span(self) -> None:
        publication = self.plan(time_spans={'inspections_8': ['2025-04-08T00:00:00Z', '2026-05-11T00:00:00Z']})
        self.assertEqual(self.interval(publication, 'inspections_8'), [['2025-04-08T00:00:00Z', '2026-05-11T00:00:00Z']])
        self.assertEqual(self.interval(publication, 'parks_1'), [[None, None]])

    def test_gives_a_copied_layer_with_geometry_its_time_span(self) -> None:
        publication = self.plan(time_spans={'parks_1': ['2019-08-14T00:00:00Z', '2021-05-03T00:00:00Z']})
        self.assertEqual(self.interval(publication, 'parks_1'), [['2019-08-14T00:00:00Z', '2021-05-03T00:00:00Z']])

    def test_keeps_the_temporal_extent_the_layers_metadata_gives(self) -> None:
        period = '<resourceMetadata><extent><temporal><period><start>2020-01-01T00:00:00Z</start><end>2020-12-31T00:00:00Z</end></period></temporal></extent></resourceMetadata>'
        publication = self.plan(with_layer_parts(INSPECTIONS, period), time_spans={'inspections_8': ['2025-04-08T00:00:00Z', '2026-05-11T00:00:00Z']})
        self.assertEqual(self.interval(publication, 'inspections_8'), [['2020-01-01T00:00:00Z', '2020-12-31T00:00:00Z']])

    def test_names_a_copied_layers_one_date_column(self) -> None:
        columns = [column['name'] for column in collection(self.plan(), 'inspections_8')[1]['table:columns']]
        publication = self.plan(primary_datetimes={'inspections_8': columns[-1]})
        inspections = collection(publication, 'inspections_8')[1]
        self.assertEqual(inspections['table:primary_datetime'], columns[-1])
        self.assertEqual(inspections['stac_extensions'].count(publish.TABLE_EXTENSION), 1)
        self.assertNotIn('table:primary_datetime', collection(publication, 'parks_1')[1])

    def test_names_no_date_column_that_is_not_among_the_columns(self) -> None:
        publication = self.plan(primary_datetimes={'inspections_8': 'not_a_column'})
        self.assertNotIn('table:primary_datetime', collection(publication, 'inspections_8')[1])

    def test_writes_the_same_bytes_with_no_time_span(self) -> None:
        stamp = '2026-12-04T00:00:00Z'
        self.assertEqual(self.plan(updated_at=stamp).files, self.plan(updated_at=stamp, time_spans={}).files)
        self.assertEqual(self.interval(self.plan(), 'inspections_8'), [[None, None]])


class AnExportsLayout(unittest.TestCase):
    """An export writes `Parks.stac/` as a Portolan catalogue: its root `catalog.json`, a folder for each group and each layer, and each layer's files in its folder."""

    def setUp(self) -> None:
        self.publication = copy_plan(parks_project(), copies=every_copy(*PARKS_LAYERS), styles={layer_id: publish.LayerStyle('default', QML) for layer_id in PARKS_LAYERS})

    def test_writes_the_root_in_the_catalogues_folder_and_a_folder_for_each_group_and_layer(self) -> None:
        self.assertEqual((self.publication.root_file_name, self.publication.children_folder), ('Parks.stac/catalog.json', 'Parks.stac'))
        self.assertEqual(sorted(documents(self.publication)), [
            'Parks.stac/base-maps/catalog.json',
            'Parks.stac/base-maps/trails_3/collection.json',
            'Parks.stac/catalog.json',
            'Parks.stac/kinds_4/collection.json',
            'Parks.stac/recreation/catalog.json',
            'Parks.stac/recreation/parks_1/collection.json',
            'Parks.stac/recreation/playgrounds_2/collection.json',
        ])
        self.assertEqual(self.publication.files[-1][0], 'Parks.stac/catalog.json')
        self.assertTrue(all(name.startswith('Parks.stac/') for name, _data in self.publication.files))

    def test_every_link_between_documents_finds_its_document(self) -> None:
        written = documents(self.publication)
        root = written['Parks.stac/catalog.json']
        self.assertEqual([link['href'] for link in root['links'] if link['rel'] in ('self', 'root')], ['./catalog.json', './catalog.json'])
        self.assertEqual([link['href'] for link in root['links'] if link['rel'] == 'child'], ['./kinds_4/collection.json', './recreation/catalog.json', './base-maps/catalog.json'])
        for name, document in written.items():
            for link in document['links']:
                if link['rel'] in ('child', 'parent', 'root', 'self'):
                    self.assertIn(resolve(name, link['href']), written, f'{name} {link}')

    def test_puts_each_layers_copies_and_style_in_its_folder(self) -> None:
        name, parks = collection(self.publication, 'parks_1')
        self.assertEqual(name, 'Parks.stac/recreation/parks_1/collection.json')
        self.assertEqual(parks['assets']['data']['href'], './parks_1.parquet')
        self.assertEqual(parks['assets']['default']['href'], 'styles/parks_1.qml')
        self.assertEqual(dict(self.publication.files)['Parks.stac/recreation/parks_1/styles/parks_1.qml'], QML)
        self.assertEqual(sorted(name for name, _data in self.publication.files if name.endswith('.qml')), sorted(f'{folder}/styles/{layer_id}.qml' for layer_id, folder in PARKS_FOLDERS.items()))

    def test_gives_each_style_asset_the_size_and_checksum_of_the_file_written(self) -> None:
        written = dict(self.publication.files)
        for layer_id in PARKS_FOLDERS:
            name, document = collection(self.publication, layer_id)
            style = document['assets']['default']
            data = written[resolve(name, style['href'])]
            self.assertEqual((style['file:size'], style['file:checksum']), (len(data), '1220' + hashlib.sha256(data).hexdigest()), layer_id)
            self.assertEqual(style['roles'], ['style', 'default'])
            self.assertIn('https://stac-extensions.github.io/file/v2.1.0/schema.json', document['stac_extensions'])

    def test_keeps_a_style_file_that_says_the_same_and_writes_the_same_documents(self) -> None:
        # QGIS orders a style's attributes differently from one process to the next.
        first = copy_plan(parks_project(), copies=every_copy(*PARKS_LAYERS), styles={'parks_1': publish.LayerStyle('default', b'<qgis a="1" b="2"/>')})
        again = copy_plan(parks_project(), copies=every_copy(*PARKS_LAYERS), styles={'parks_1': publish.LayerStyle('default', b'<qgis b="2" a="1"/>')}, existing=dict(first.files))
        self.assertEqual(again.files, first.files)
        self.assertEqual(dict(again.files)['Parks.stac/recreation/parks_1/styles/parks_1.qml'], b'<qgis a="1" b="2"/>')

    def test_a_changed_style_gives_the_checksum_of_the_new_file(self) -> None:
        first = copy_plan(parks_project(), copies=every_copy(*PARKS_LAYERS), styles={'parks_1': publish.LayerStyle('default', b'<qgis a="1"/>')})
        again = copy_plan(parks_project(), copies=every_copy(*PARKS_LAYERS), styles={'parks_1': publish.LayerStyle('default', b'<qgis a="2"/>')}, existing=dict(first.files))
        self.assertEqual(dict(again.files)['Parks.stac/recreation/parks_1/styles/parks_1.qml'], b'<qgis a="2"/>')
        self.assertEqual(collection(again, 'parks_1')[1]['assets']['default']['file:checksum'], '1220' + hashlib.sha256(b'<qgis a="2"/>').hexdigest())

    def test_links_the_project_file_from_the_folder_it_is_in(self) -> None:
        publication = publish.plan_publication('Parks.qgz', qgz(parks_project()), {}, {}, PROJECT_FOLDER, PROJECT_FOLDER, {}, {}.get, posixpath, copies=every_copy(*PARKS_LAYERS))
        name, parks = collection(publication, 'parks_1')
        related = [link['href'] for link in parks['links'] if link['rel'] == 'related']
        self.assertEqual(related, ['../../../Parks.qgz'])
        self.assertEqual(resolve(name, related[0]), 'Parks.qgz')

    def test_copies_the_logos_into_the_assets_folder_beside_the_root(self) -> None:
        project = with_parts(parks_project(), project_variables(quac_logo='images/logo.svg', quac_logo_dark='images/Dark Logo.PNG'))
        files = {f'{PROJECT_FOLDER}/images/logo.svg': SVG, f'{PROJECT_FOLDER}/images/Dark Logo.PNG': PNG}
        publication = copy_plan(project, copies=every_copy(*PARKS_LAYERS), read_file=files.get)
        written = dict(publication.files)
        self.assertEqual((written['Parks.stac/_assets/logo.svg'], written['Parks.stac/_assets/logo-dark.png']), (SVG, PNG))
        root = documents(publication)['Parks.stac/catalog.json']
        self.assertEqual([link['href'] for link in root['links'] if link['rel'] == 'icon'], ['./_assets/logo.svg', './_assets/logo-dark.png'])
        again = copy_plan(parks_project(), copies=every_copy(*PARKS_LAYERS), existing=written)
        self.assertEqual(again.removals, ['Parks.stac/_assets/logo-dark.png', 'Parks.stac/_assets/logo.svg'])
        self.assertEqual(publish.emptied_folders(again.removals, 'Parks.stac'), ['Parks.stac/_assets'])

    def test_keeps_a_layers_folder_when_a_layer_whose_folder_it_clashed_with_is_left_out(self) -> None:
        lakes = layer_xml('lakes_1', 'Lakes', './publish/vector/lakes.geojson')
        upper = layer_xml('LAKES_1', 'Upper lakes', './publish/vector/upper.geojson')
        project = project_xml({}, [lakes, upper], top=(('lakes_1', 'Lakes'), ('LAKES_1', 'Upper lakes')))
        planned = publish.export_layer_folders('Parks.qgz', qgz(project))
        self.assertEqual(planned, {'lakes_1': 'Parks.stac/lakes_1', 'LAKES_1': 'Parks.stac/LAKES_1-2'})
        publication = copy_plan(project, copies=every_copy('LAKES_1', folders=planned))
        self.assertEqual(publication.left_out, [publish.LeftOutLayer('Lakes', publish.NOT_COPIED, 'lakes_1')])
        self.assertEqual(publication.layer_folders, planned)
        name, upper_lakes = collection(publication, 'LAKES_1')
        self.assertEqual(name, 'Parks.stac/LAKES_1-2/collection.json')
        self.assertEqual(resolve(name, upper_lakes['assets']['data']['href']), 'Parks.stac/LAKES_1-2/LAKES_1.parquet')

    def test_changes_nothing_when_exported_again_unchanged(self) -> None:
        again = copy_plan(parks_project(), copies=every_copy(*PARKS_LAYERS), styles={layer_id: publish.LayerStyle('default', QML) for layer_id in PARKS_LAYERS}, existing=dict(self.publication.files))
        self.assertEqual(again.removals, [])
        self.assertEqual(again.files, self.publication.files)

    def test_removes_a_group_left_empty_with_its_layers_folders(self) -> None:
        project = project_xml({'Base maps': [('trails_3', 'Trails')]}, [PARKS, TRAILS], top=(('parks_1', 'Parks'),))
        first = copy_plan(project, copies=every_copy('parks_1', 'trails_3', folders={}) | {'trails_3': [publish.CopiedData('Parks.stac/base-maps/trails_3/trails_3.parquet', 4096, '1220' + 'ab' * 32)]})
        second = copy_plan(project_xml({}, [PARKS], top=(('parks_1', 'Parks'),)), copies=every_copy('parks_1', folders={}), existing=dict(first.files))
        self.assertEqual(second.removals, [
            'Parks.stac/base-maps/AGENTS.md', 'Parks.stac/base-maps/README.md', 'Parks.stac/base-maps/catalog.json',
            'Parks.stac/base-maps/trails_3/AGENTS.md', 'Parks.stac/base-maps/trails_3/README.md', 'Parks.stac/base-maps/trails_3/collection.json', 'Parks.stac/base-maps/trails_3/trails_3.parquet',
        ])
        self.assertEqual(publish.emptied_folders(second.removals, 'Parks.stac'), ['Parks.stac/base-maps/trails_3', 'Parks.stac/base-maps'])

    def test_keeps_a_layers_folder_where_another_is_left_out(self) -> None:
        self.assertEqual(copy_plan(parks_project(), copies=every_copy('parks_1', 'trails_3'), failures={'playgrounds_2', 'kinds_4'}).layer_folders, PARKS_FOLDERS)

    def test_refuses_to_write_over_a_root_that_is_not_a_quac_catalogue(self) -> None:
        publication = copy_plan(parks_project(), copies={}, existing={'Parks.stac/catalog.json': b'{"type": "Catalog"}'})
        self.assertIn('Parks.stac/catalog.json in the chosen folder is not a QUAC catalogue', publication.refusal)
        self.assertEqual(publication.files, [])

    def test_names_the_root_in_the_catalogues_folder(self) -> None:
        self.assertEqual(publish.catalogue_names('Parks.qgz', exported=True), ('Parks.stac/catalog.json', 'Parks.stac'))
        self.assertEqual(publish.catalogue_names('Parks: north.qgz', exported=True), ('Parks_ north.stac/catalog.json', 'Parks_ north.stac'))


class APortolanDeclaration(unittest.TestCase):
    """An export lists Portolan's schema on every Catalog and Collection (PORTO-CORE-006) only with GeoParquet ticked, no PMTiles copy and nothing lacking in the project's metadata."""

    def declared_on(self, publication: Any) -> dict[str, bool]:
        return {name: publish.PORTOLAN_SCHEMA_URL in document.get('stac_extensions', []) for name, document in documents(publication).items()}

    def test_declares_it_on_every_catalog_and_collection_where_nothing_lacks(self) -> None:
        declared = self.declared_on(copy_plan(parks_project(), copies=every_copy(*PARKS_LAYERS), geoparquet=True, portolan_gaps=[]))
        self.assertEqual(len(declared), 7)
        self.assertTrue(all(declared.values()), declared)

    def test_declares_it_nowhere_when_linked_without_geoparquet_or_with_a_gap(self) -> None:
        linked = publish.plan_publication('Parks.qgz', qgz(parks_project()), {}, {}, PROJECT_FOLDER, PUBLISH_FOLDER, {}, {}.get, posixpath, geoparquet=True, portolan_gaps=[])
        for publication in (
            linked,
            copy_plan(parks_project(), copies=every_copy(*PARKS_LAYERS), geoparquet=False, portolan_gaps=[]),
            copy_plan(parks_project(), copies=every_copy(*PARKS_LAYERS), geoparquet=True, portolan_gaps=['No licence link for any layer.']),
            copy_plan(parks_project(), copies=every_copy(*PARKS_LAYERS), geoparquet=True),
        ):
            self.assertFalse(any(self.declared_on(publication).values()))

    def test_declares_it_nowhere_with_a_pmtiles_copy(self) -> None:
        # Portolan needs a MapLibre style beside a PMTiles copy (PORTO-FMT-014, PORTO-FMT-015), which the export does not write.
        copies = every_copy(*PARKS_LAYERS)
        copies['parks_1'] = [parquet('parks_1'), copied_as('parks_1', 'pmtiles', 1024, '1220' + 'ef' * 32)]
        self.assertFalse(any(self.declared_on(copy_plan(parks_project(), copies=copies, geoparquet=True, portolan_gaps=[])).values()))

    def test_writes_each_document_again_when_a_gap_comes_or_goes(self) -> None:
        declared = copy_plan(parks_project(), copies=every_copy(*PARKS_LAYERS), geoparquet=True, portolan_gaps=[], updated_at='2026-12-01T00:00:00Z')
        with_gap = copy_plan(parks_project(), copies=every_copy(*PARKS_LAYERS), geoparquet=True, portolan_gaps=['A gap.'], existing=dict(declared.files), updated_at='2026-12-02T00:00:00Z')
        changed = {name for name, data in with_gap.files if dict(declared.files)[name] != data}
        self.assertEqual(changed, set(documents(declared)))
        again = copy_plan(parks_project(), copies=every_copy(*PARKS_LAYERS), geoparquet=True, portolan_gaps=['A gap.'], existing=dict(with_gap.files), updated_at='2026-12-03T00:00:00Z')
        self.assertEqual(again.files, with_gap.files)


thumbnails = installed_module('thumbnails')

ELEVATION = web_layer_xml('elevation_8', 'Elevation', '../Shared data/elevation.tif', provider='gdal')


class Thumbnails(unittest.TestCase):
    """The thumbnail an export writes for each copied layer with geometry and each copied raster layer, which Portolan asks of every Collection."""

    def setUp(self) -> None:
        self.drawn: list[list[str]] = []

    def draw(self, layer_ids: list[str]) -> bytes:
        self.drawn.append(layer_ids)
        return b'\x89PNG ' + ' '.join(layer_ids).encode()

    def export(self, layers: list[str], top: tuple[tuple[str, str], ...], existing: Optional[dict[str, bytes]] = None, draw: Any = None):
        project = project_xml({}, layers, top=top)
        copies = every_copy(*(layer_id for layer_id, _name in top), folders={})
        return publish.plan_publication('Parks.qgz', qgz(project), {}, {}, PROJECT_FOLDER, PUBLISH_FOLDER, {}, (existing or {}).get, posixpath, copies=copies, thumbnail=draw or self.draw)

    def test_gives_each_copied_layer_with_geometry_and_each_raster_a_thumbnail_and_a_table_none(self) -> None:
        publication = self.export([PARKS, INSPECTIONS, ELEVATION], (('parks_1', 'Parks'), ('inspections_8', 'Inspections'), ('elevation_8', 'Elevation')))
        self.assertEqual(self.drawn, [['parks_1'], ['elevation_8']])
        name, parks = collection(publication, 'parks_1')
        png = b'\x89PNG parks_1'
        self.assertEqual(parks['assets']['thumbnail'], {
            'href': 'thumbnail.png',
            'type': 'image/png',
            'title': 'Thumbnail',
            'description': 'Parks, drawn in its QGIS style with no basemap.',
            'roles': ['thumbnail'],
            'file:size': len(png),
            'file:checksum': '1220' + hashlib.sha256(png).hexdigest(),
        })
        self.assertIn(publish.FILE_EXTENSION, parks['stac_extensions'])
        files = dict(publication.files)
        self.assertEqual(files[resolve(name, parks['assets']['thumbnail']['href'])], png)
        self.assertEqual(files['Parks.stac/elevation_8/thumbnail.png'], b'\x89PNG elevation_8')
        self.assertNotIn('thumbnail', collection(publication, 'inspections_8')[1]['assets'])
        self.assertEqual(sorted(name for name in files if name.endswith('.png')), ['Parks.stac/elevation_8/thumbnail.png', 'Parks.stac/parks_1/thumbnail.png'])

    def test_writes_no_thumbnail_where_the_project_links_its_data(self) -> None:
        project = project_xml({}, [PARKS], top=(('parks_1', 'Parks'),))
        publication = publish.plan_publication('Parks.qgz', qgz(project), {}, {}, PROJECT_FOLDER, PUBLISH_FOLDER, {}, {}.get, posixpath, thumbnail=self.draw)
        self.assertEqual(self.drawn, [])
        self.assertNotIn('thumbnail', collection(publication, 'parks_1')[1]['assets'])

    def test_writes_no_thumbnail_where_none_could_be_drawn(self) -> None:
        publication = self.export([PARKS], (('parks_1', 'Parks'),), draw=lambda _layer_ids: None)
        self.assertNotIn('thumbnail', collection(publication, 'parks_1')[1]['assets'])
        self.assertFalse([name for name, _data in publication.files if name.endswith('.png')])

    def test_removes_the_folder_of_a_layer_removed_with_its_thumbnail(self) -> None:
        first = self.export([PARKS, KINDS], (('parks_1', 'Parks'), ('kinds_4', 'Kinds')))
        second = self.export([PARKS], (('parks_1', 'Parks'),), existing=dict(first.files))
        self.assertEqual(second.removals, ['Parks.stac/kinds_4/AGENTS.md', 'Parks.stac/kinds_4/README.md', 'Parks.stac/kinds_4/collection.json', 'Parks.stac/kinds_4/kinds_4.parquet', 'Parks.stac/kinds_4/thumbnail.png'])
        self.assertEqual(publish.emptied_folders(second.removals, 'Parks.stac'), ['Parks.stac/kinds_4'])

    def test_sizes_a_thumbnail_by_its_extent_256_pixels_on_its_long_edge(self) -> None:
        self.assertEqual(thumbnails.output_size(1000, 500), (256, 128))
        self.assertEqual(thumbnails.output_size(10, 20), (128, 256))
        self.assertEqual(thumbnails.output_size(1000, 10), (256, 64))
        self.assertEqual(thumbnails.output_size(1000, 0), (256, 64))
        self.assertEqual(thumbnails.output_size(0, 0), (256, 256))


def with_metadata(layer: str, *, aliases: dict[str, str], comments: dict[str, str], licence: str, producer: str) -> str:
    """A `<maplayer>` from `layer_xml` with field aliases, field comments, and a licence and a producer in its metadata."""
    return with_layer_parts(layer, (
        '<aliases>' + ''.join(f'<alias field={quoteattr(field)} name={quoteattr(name)}/>' for field, name in aliases.items()) + '</aliases>'
        '<customComments>' + ''.join(f'<customComment field={quoteattr(field)} value={quoteattr(value)}/>' for field, value in comments.items()) + '</customComments>'
        f'<resourceMetadata><abstract>Parks the council looks after.</abstract><license>{escape(licence)}</license>'
        f'<contact><organization>{escape(producer)}</organization><role>owner</role></contact></resourceMetadata>'
    ))


class Documentation(unittest.TestCase):
    """The README.md and AGENTS.md an export writes beside each Catalog and Collection, which Portolan asks of each (PORTO-CORE-005)."""

    def setUp(self) -> None:
        parks = with_metadata(PARKS, aliases={'name': 'Park name'}, comments={'name': 'As signposted'}, licence='CC-BY-4.0', producer='Example Council')
        project = with_parts(
            project_xml({'Base maps': [('trails_3', 'Trails')]}, [parks, TRAILS, INSPECTIONS], top=(('parks_1', 'Parks'), ('inspections_8', 'Inspections'))),
            f'<relations>{relation_xml("park_inspections", "Inspections", "parks_1", "inspections_8")}</relations>',
        )
        copies = every_copy('parks_1', 'trails_3', 'inspections_8', folders={'trails_3': 'Parks.stac/base-maps/trails_3'})
        copies['parks_1'].append(publish.CopiedData('Parks.stac/parks_1/parks_1.pmtiles', 1024, '1220' + 'cd' * 32))
        self.publication = publish.plan_publication(
            'Parks.qgz', qgz(project), {}, {}, PROJECT_FOLDER, PROJECT_FOLDER, {}, {}.get, posixpath, copies=copies, row_counts={'parks_1': 1234, 'inspections_8': 90},
        )
        self.files = dict(self.publication.files)

    def text(self, path: str) -> str:
        return self.files[path].decode('utf-8')

    def test_writes_both_beside_each_document_and_links_them_with_their_size_and_checksum(self) -> None:
        written = documents(self.publication)
        self.assertEqual(sorted(posixpath.dirname(name) for name in written), ['Parks.stac', 'Parks.stac/base-maps', 'Parks.stac/base-maps/trails_3', 'Parks.stac/inspections_8', 'Parks.stac/parks_1'])
        for name, document in written.items():
            for file_name, rel in (('README.md', 'describedby'), ('AGENTS.md', 'agents')):
                data = self.files[f'{posixpath.dirname(name)}/{file_name}']
                self.assertEqual([link for link in document['links'] if link['rel'] == rel], [{
                    'rel': rel, 'href': f'./{file_name}', 'type': 'text/markdown', 'title': 'README' if rel == 'describedby' else 'Notes for agents',
                    'file:size': len(data), 'file:checksum': '1220' + hashlib.sha256(data).hexdigest(),
                }], f'{name} {rel}')
            self.assertIn(publish.FILE_EXTENSION, document['stac_extensions'])
        self.assertEqual(self.publication.files[-1][0], 'Parks.stac/catalog.json')

    def test_a_layers_readme_gives_its_title_description_licence_provenance_files_and_fields(self) -> None:
        readme = self.text('Parks.stac/parks_1/README.md')
        for expected in (
            '# Parks\n\nParks the council looks after.\n',
            '1,234 features with Point geometry.',
            '| [parks_1.parquet](./parks_1.parquet) | GeoParquet | EPSG:4326 |',
            '| [parks_1.pmtiles](./parks_1.pmtiles) | PMTiles | EPSG:3857 |',
            '| `name` | Park name | As signposted |',
            '## Licence\n\nLicensed under CC-BY-4.0, by its SPDX identifier.',
            '## Provenance\n\nProduced by Example Council. Exported from the QGIS project [`Parks.qgz`](../../Parks.qgz) by the QUAC plugin for QGIS.',
            '[Inspections](../inspections_8/README.md) holds records related to these: its `id` matches `id` here.',
        ):
            self.assertIn(expected, readme)

    def test_a_related_tables_readme_gives_the_join_and_a_duckdb_query_by_the_files_paths(self) -> None:
        readme = self.text('Parks.stac/inspections_8/README.md')
        self.assertIn('90 records with no geometry: a table.', readme)
        self.assertIn('| [inspections_8.parquet](./inspections_8.parquet) | Parquet | None |', readme)
        self.assertIn('The records here relate to the features of [Parks](../parks_1/README.md), through the relation Inspections in the QGIS project: `id` here matches `id` in Parks.', readme)
        self.assertIn(
            "```sql\nSELECT *\nFROM read_parquet('inspections_8.parquet') AS child\nJOIN read_parquet('../parks_1/parks_1.parquet') AS parent\n  ON child.\"id\" = parent.\"id\";\n```",
            readme,
        )
        self.assertIn('The project gives no description of these fields.', readme)
        self.assertIn('## Licence\n\nThe project gives no licence for this layer.', readme)
        self.assertIn("```sql\nSELECT *\nFROM read_parquet('inspections_8.parquet')\nLIMIT 10;\n```", self.text('Parks.stac/inspections_8/AGENTS.md'))

    def test_a_catalogs_readme_lists_its_layers_and_groups(self) -> None:
        readme = self.text('Parks.stac/README.md')
        self.assertIn('| [Parks](parks_1/README.md) | 1,234 features with Point geometry | CC-BY-4.0 |', readme)
        self.assertIn('| [Inspections](inspections_8/README.md) | 90 records with no geometry: a table | None given |', readme)
        self.assertIn('| [Base maps](base-maps/README.md) | A group of layers | |', readme)
        self.assertIn('Exported from the QGIS project [`Parks.qgz`](../Parks.qgz) by the QUAC plugin for QGIS. The project names Example Council as the producer of its layers.', readme)
        self.assertIn('| Trails | `trails_3/` | `trails_3/trails_3.parquet` |', self.text('Parks.stac/base-maps/AGENTS.md'))

    def test_a_layers_agents_names_its_data_coordinate_system_and_query(self) -> None:
        agents = self.text('Parks.stac/parks_1/AGENTS.md')
        self.assertIn('- The data is `parks_1.parquet`, in GeoParquet, with its geometry in the column `geometry`.', agents)
        self.assertIn('longitude and latitude in degrees (EPSG:4326)', agents)
        self.assertIn('- `parks_1.pmtiles` is a copy in PMTiles, in EPSG:3857, for a web map, with the tile layer `parks_1`.', agents)

    def test_a_linked_catalogue_writes_none(self) -> None:
        self.assertFalse([name for name, _data in plan(parks_project()).files if name.endswith('.md')])


class Message(unittest.TestCase):
    def test_names_the_root_file_when_everything_was_written(self) -> None:
        publication = plan(parks_project(trails=layer_xml('trails_3', 'Trails', './publish/vector/trails.geojson')))
        self.assertEqual(publish.message(publication), ('info', 'Wrote the STAC catalogue Parks.stac.json.'))

    def test_lists_the_layers_left_out_in_one_warning(self) -> None:
        publication = plan(parks_project(kinds=layer_xml('kinds_4', 'Kinds', '../lookups/kinds.geojson')))
        level, text = publish.message(publication)
        self.assertEqual(level, 'warning')
        self.assertEqual(text, (
            'Wrote the STAC catalogue Parks.stac.json. '
            '2 layers were left out: Kinds (its data file is outside the chosen folder), Trails (its data file is outside the chosen folder). '
            'Choices that come from a layer left out were left out too: Parks (kind, from Kinds). '
            'To include a layer, move its data file into the chosen folder, or choose a folder that holds it.'
        ))

    def test_gives_the_refusal(self) -> None:
        level, text = publish.message(plan(parks_project(), existing={'Parks.stac.json': b'{}'}))
        self.assertEqual(level, 'warning')
        self.assertTrue(text.startswith('The STAC catalogue was not written'))


_ABSOLUTE = re.compile(r'(^|[\s"\'(=])(/(?!/)[^\s]|[A-Za-z]:[\\/]|\\\\|file:)')
_CREDENTIALS = re.compile(r'://[^/\s]*@|password|passwd|\bpwd\s*=|\buser(name)?\s*=|authcfg', re.IGNORECASE)


class NoPathOrPasswordIsWritten(unittest.TestCase):
    """No written document holds an absolute path, a folder of this computer, a user name or a password."""

    def check(self, publication, folders: tuple[str, ...]) -> None:
        for name, data in publication.files:
            text = data.decode('utf-8')
            for folder in folders:
                self.assertNotIn(folder, text, name)
            for value in strings(json.loads(text)) if name.endswith('.json') else [text]:
                self.assertIsNone(_ABSOLUTE.search(value), f'{name}: {value}')
                self.assertIsNone(_CREDENTIALS.search(value), f'{name}: {value}')

    def test_every_fixture(self) -> None:
        projects = sorted(path for pattern in ('*/*.qgs', '*/*.qgz') for path in FIXTURES.glob(pattern))
        self.assertTrue(projects)
        for path in projects:
            for project_folder, folder, module in (
                ('/home/someone/maps', '/home/someone/maps', posixpath),
                ('/home/someone/maps', '/home/someone/maps/publish', posixpath),
                ('C:\\Users\\someone\\maps', 'C:\\Users\\someone\\maps', ntpath),
            ):
                with self.subTest(project=str(path.relative_to(FIXTURES)), folder=folder):
                    publication = publish.plan_publication(path.name, path.read_bytes(), {}, {}, project_folder, folder, {}, {}.get, module)
                    self.assertTrue(publication.files)
                    self.check(publication, ('someone', 'Users'))

    def test_a_project_holding_passwords_and_absolute_paths(self) -> None:
        project = project_xml({}, [
            layer_xml('a_1', 'Database', "dbname='parks' host=db.example.test user='editor' password='secret' table=\"public\".\"a\" (geom)", provider='postgres'),
            layer_xml('b_2', 'Web', "typename='b' url='https://editor:secret@maps.example.test/wfs'", provider='WFS'),
            layer_xml('c_3', 'Online', 'https://editor:secret@data.example.test/c.geojson'),
            layer_xml('d_4', 'Elsewhere', '/home/someone/elsewhere/d.geojson'),
            layer_xml('e_5', 'Here', '/home/someone/maps/e.geojson'),
            layer_xml('f_6', 'Windows', 'C:/Users/someone/f.geojson'),
            layer_xml('g_7', 'Lookup user', './g.geojson', value_relation=('name', 'a_1')),
            web_layer_xml('h_8', 'WMS user', 'layers=a&styles&url=https://editor:secret@maps.example.test/wms'),
            web_layer_xml('i_9', 'WMS keys', 'layers=a&password=secret&styles&url=https://maps.example.test/wms&username=editor'),
            web_layer_xml('j_10', 'WMS sign-in', 'authcfg=ab12cd3&layers=a&styles&url=https://maps.example.test/wms'),
            web_layer_xml('k_11', 'WMS open', 'layers=a&styles&url=https://maps.example.test/wms'),
            with_layer_parts(layer_xml('l_12', 'Icons', './l.geojson'), layer_variables(quac_icon='https://editor:secret@icons.example.test/l.svg', quac_icon_name='https://editor@icons.example.test/name.svg')),
            layer_xml('m_13', 'WFS layer', "authcfg='ab12cd3' srsname='EPSG:4326' typename='m' url='https://maps.example.test/wfs'", provider='WFS'),
            with_attachment(with_attachment(with_attachment(with_attachment(with_attachment(
                layer_xml('n_14', 'Attachments', './n.geojson', fields=('a', 'b', 'c', 'd', 'e')),
                'a', '/home/someone/maps/photos'), 'b', 'C:\\Users\\someone\\photos'), 'c', '\\\\server\\someone'), 'd', 'file:///home/someone/photos'), 'e', '~/photos'),
        ], top=(('a_1', 'Database'), ('b_2', 'Web'), ('c_3', 'Online'), ('d_4', 'Elsewhere'), ('e_5', 'Here'), ('f_6', 'Windows'), ('g_7', 'Lookup user'), ('h_8', 'WMS user'), ('i_9', 'WMS keys'), ('j_10', 'WMS sign-in'), ('k_11', 'WMS open'), ('l_12', 'Icons'), ('m_13', 'WFS layer'), ('n_14', 'Attachments')), layouts=(
            '<Layout name="Plan" units="mm">'
            '<LayoutItem type="65640" file="/home/someone/maps/logo.png"/>'
            '<LayoutItem type="65640" file="C:/Users/someone/logo.png"/>'
            '<LayoutItem type="65639"><LayerSet>'
            '<Layer name="Database" source="dbname=\'parks\' user=\'editor\' password=\'secret\'" provider="postgres">a_1</Layer>'
            '</LayerSet></LayoutItem>'
            '<Atlas enabled="1" coverageLayer="a_1" coverageLayerName="Database" coverageLayerSource="dbname=\'parks\' user=\'editor\' password=\'secret\'" coverageLayerProvider="postgres"/>'
            '</Layout>'
        ))
        publication = publish.plan_publication('Parks.qgs', project, {}, {}, '/home/someone/maps', '/home/someone/maps', {}, {}.get, posixpath)
        self.assertEqual([layer.name for layer in publication.left_out], ['Database', 'Web', 'Online', 'Elsewhere', 'Windows', 'WMS user', 'WMS keys', 'WMS sign-in', 'WFS layer'])
        self.assertIn('https://maps.example.test/wms', json.dumps(documents(publication)))
        self.assertEqual([dropped.field for dropped in publication.dropped_folders], ['a', 'b', 'c', 'd', 'e'])
        self.assertIn('Plan', json.dumps(documents(publication)))
        self.check(publication, ('someone', 'secret', 'editor', 'ab12cd3'))



MADE = {'processing:software': {'QUAC plugin for QGIS': '0.6.0', 'QGIS': '3.44.3', 'GDAL': '3.13.3'}, 'processing:version': '1', 'processing:lineage': 'Copied with the fields `id`, `name`.'}
EDITED = '2026-11-20T01:02:03Z'


class KeepingUnchangedCopies(unittest.TestCase):
    """`previous_copies` and `unchanged_copies`: which earlier copies an export keeps as they are."""

    def exported(self) -> tuple[dict[str, Any], dict[str, int]]:
        copies = {layer_id: [
            copied_as(layer_id, 'parquet', 4096, '1220' + 'ab' * 32, EDITED, MADE),
            copied_as(layer_id, 'pmtiles', 1024, '1220' + 'cd' * 32, EDITED, MADE),
        ] for layer_id in PARKS_LAYERS}
        exported = copy_plan(parks_project(), copies=copies, styles={'parks_1': publish.LayerStyle('default', QML)}, thumbnail=lambda _layer_ids: b'\x89PNG')
        files = dict(exported.files)
        self.assertIn('Parks.stac/recreation/parks_1/styles/parks_1.qml', files)
        self.assertIn('Parks.stac/recreation/parks_1/thumbnail.png', files)
        previous = publish.previous_copies('Parks.stac/catalog.json', 'Parks.stac', files.get)
        return previous, {path: 4096 if path.endswith('.parquet') else 1024 for copies_ in previous.values() for path in copies_}

    def test_reads_each_layers_copies_from_the_catalogue_in_the_folder(self) -> None:
        previous, _sizes = self.exported()
        self.assertEqual(sorted(previous), sorted(PARKS_LAYERS))
        self.assertEqual(sorted(previous['parks_1']), ['Parks.stac/recreation/parks_1/parks_1.parquet', 'Parks.stac/recreation/parks_1/parks_1.pmtiles'])
        self.assertEqual(previous['parks_1']['Parks.stac/recreation/parks_1/parks_1.parquet']['updated'], EDITED)

    def test_reads_nothing_where_the_folder_holds_no_quac_catalogue(self) -> None:
        self.assertEqual(publish.previous_copies('Parks.stac/catalog.json', 'Parks.stac', {}.get), {})
        self.assertEqual(publish.previous_copies('Parks.stac/catalog.json', 'Parks.stac', {'Parks.stac/catalog.json': b'{"type": "Catalog"}'}.get), {})

    def test_keeps_the_copies_of_a_layer_whose_data_has_not_changed(self) -> None:
        previous, sizes = self.exported()
        expected = ['Parks.stac/recreation/parks_1/parks_1.parquet', 'Parks.stac/recreation/parks_1/parks_1.pmtiles']
        kept = publish.unchanged_copies(previous['parks_1'], expected, EDITED, MADE, sizes.get)
        self.assertEqual(kept, [
            copied_as('parks_1', 'parquet', 4096, '1220' + 'ab' * 32, EDITED, MADE),
            copied_as('parks_1', 'pmtiles', 1024, '1220' + 'cd' * 32, EDITED, MADE),
        ])

    def test_keeps_the_copies_made_by_other_versions_of_the_software_with_the_versions_that_made_them(self) -> None:
        previous, sizes = self.exported()
        expected = ['Parks.stac/recreation/parks_1/parks_1.parquet', 'Parks.stac/recreation/parks_1/parks_1.pmtiles']
        cases = {
            'another version of the plugin': {'QUAC plugin for QGIS': '0.12.0'},
            'another version of QGIS': {'QGIS': '4.0.1'},
            'another bug-fix release of GDAL': {'GDAL': '3.13.4'},
        }
        for case, changed in cases.items():
            with self.subTest(case):
                now = {**MADE, 'processing:software': {**MADE['processing:software'], **changed}}
                kept = publish.unchanged_copies(previous['parks_1'], expected, EDITED, now, sizes.get)
                self.assertEqual([copied.processing for copied in kept or []], [MADE, MADE])

    def test_copies_again_where_anything_that_makes_the_copy_has_changed(self) -> None:
        previous, sizes = self.exported()
        earlier = previous['parks_1']
        expected = ['Parks.stac/recreation/parks_1/parks_1.parquet', 'Parks.stac/recreation/parks_1/parks_1.pmtiles']
        cases = {
            'the last change is not known': (expected, None, MADE, sizes.get),
            'the data changed since': (expected, '2026-11-21T00:00:00Z', MADE, sizes.get),
            'another format is ticked': ([*expected, 'Parks.stac/recreation/parks_1/parks_1.fgb'], EDITED, MADE, sizes.get),
            'a format is no longer ticked': (expected[:1], EDITED, MADE, sizes.get),
            'another copy format version': (expected, EDITED, {**MADE, 'processing:version': '2'}, sizes.get),
            'another feature release of GDAL': (expected, EDITED, {**MADE, 'processing:software': {**MADE['processing:software'], 'GDAL': '3.14.0'}}, sizes.get),
            'another filter or other fields': (expected, EDITED, {**MADE, 'processing:lineage': 'Copied with the fields `id`.'}, sizes.get),
            'a copy is missing': (expected, EDITED, MADE, lambda path: None if path.endswith('.pmtiles') else sizes.get(path)),
            'a copy is another size': (expected, EDITED, MADE, lambda path: 1 if path.endswith('.pmtiles') else sizes.get(path)),
        }
        for case, (paths, last_edit, processing, size_of) in cases.items():
            with self.subTest(case):
                self.assertIsNone(publish.unchanged_copies(earlier, paths, last_edit, processing, size_of))

    def test_copies_again_what_a_plugin_that_wrote_no_copy_format_version_made(self) -> None:
        previous, sizes = self.exported()
        earlier = {path: {key: value for key, value in asset.items() if key != 'processing:version'} for path, asset in previous['parks_1'].items()}
        self.assertIsNone(publish.unchanged_copies(earlier, sorted(earlier), EDITED, MADE, sizes.get))


class SameStyleDocument(unittest.TestCase):
    """`same_style_document`: an unchanged style whose attributes QGIS wrote in another order is not written again."""

    STYLE = b"""<!DOCTYPE qgis PUBLIC 'http://mrcc.com/qgis.dtd' 'SYSTEM'>
<qgis version="3.44.3" labelsEnabled="0" minScale="100000000">
  <renderer-v2 type="singleSymbol" symbollevels="0"><symbol type="marker" name="0" alpha="1"/></renderer-v2>
</qgis>
"""

    def test_is_the_same_with_the_attributes_in_another_order(self) -> None:
        reordered = self.STYLE.replace(b'version="3.44.3" labelsEnabled="0" minScale="100000000"', b'minScale="100000000" version="3.44.3" labelsEnabled="0"').replace(b'type="marker" name="0" alpha="1"', b'alpha="1" type="marker" name="0"')
        self.assertNotEqual(reordered, self.STYLE)
        self.assertTrue(publish.same_style_document(self.STYLE, reordered))

    def test_differs_where_a_value_does(self) -> None:
        self.assertFalse(publish.same_style_document(self.STYLE, self.STYLE.replace(b'alpha="1"', b'alpha="0.5"')))

    def test_differs_where_either_is_not_xml(self) -> None:
        self.assertFalse(publish.same_style_document(self.STYLE, b'<qgis'))
        self.assertFalse(publish.same_style_document(b'\xff', self.STYLE))

def project_variables(**variables: str) -> str:
    """A project's `<properties>` holding its variables, as `QgsProject::setCustomVariables` saves them."""
    names = ''.join(f'<value>{escape(name)}</value>' for name in variables)
    values = ''.join(f'<value>{escape(value)}</value>' for value in variables.values())
    return f'<properties><Variables><variableNames type="QStringList">{names}</variableNames><variableValues type="QStringList">{values}</variableValues></Variables></properties>'


SVG = b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10"/>'
PNG = b'\x89PNG\r\n\x1a\n'


class CatalogueFacts(unittest.TestCase):
    """What the catalogue says of the project as a whole: the layers left out, the logo, and each per-shape layer's style."""

    def test_lists_each_layer_left_out_with_its_id_and_why(self) -> None:
        root = documents(plan(parks_project()))['Parks.stac.json']
        self.assertEqual(root[publish.QUAC_LEFT_OUT_FIELD], [{'id': 'trails_3', 'title': 'Trails', 'reason': publish.OUTSIDE_FOLDER}])

    def test_gives_only_the_reasons_the_schema_names(self) -> None:
        schema = json.loads((QUAC_PACKAGE / 'src' / 'schema' / 'quac.schema.json').read_text(encoding='utf-8'))
        reasons = schema['definitions']['catalog']['properties'][publish.QUAC_LEFT_OUT_FIELD]['items']['properties']['reason']['enum']
        self.assertEqual(sorted(reasons), sorted(publish._REASONS))

    def test_lists_nothing_where_nothing_is_left_out(self) -> None:
        project = project_xml({'Recreation': [('parks_1', 'Parks')]}, [layer_xml('parks_1', 'Parks', './publish/vector/parks.geojson')])
        self.assertNotIn(publish.QUAC_LEFT_OUT_FIELD, documents(plan(project))['Parks.stac.json'])

    def test_copies_the_logos_into_the_documents_folder_and_links_the_copies(self) -> None:
        project = with_parts(parks_project(), project_variables(quac_logo='images/logo.svg', quac_logo_dark='images/Dark Logo.PNG'))
        files = {f'{PROJECT_FOLDER}/images/logo.svg': SVG, f'{PROJECT_FOLDER}/images/Dark Logo.PNG': PNG}
        publication = plan(project, read_file=files.get)
        written = dict(publication.files)
        self.assertEqual(written['Parks.stac/logo.svg'], SVG)
        self.assertEqual(written['Parks.stac/logo-dark.png'], PNG)
        icons = [link for link in documents(publication)['Parks.stac.json']['links'] if link['rel'] == 'icon']
        self.assertEqual(icons, [
            {'rel': 'icon', 'href': './Parks.stac/logo.svg', 'type': 'image/svg+xml', 'title': 'Logo'},
            {'rel': 'icon', 'href': './Parks.stac/logo-dark.png', 'type': 'image/png', 'title': 'Logo for a dark theme', 'quac:theme': 'dark'},
        ])
        self.assertEqual(publication.skipped_logos, [])

    def test_names_a_logo_it_could_not_read_and_writes_no_dark_logo_alone(self) -> None:
        project = with_parts(parks_project(), project_variables(quac_logo='images/logo.svg', quac_logo_dark='images/dark.svg'))
        only_dark = plan(project, read_file={f'{PROJECT_FOLDER}/images/dark.svg': SVG}.get)
        self.assertEqual([link for link in documents(only_dark)['Parks.stac.json']['links'] if link['rel'] == 'icon'], [])
        self.assertFalse(any('logo' in name for name, _data in only_dark.files))
        self.assertEqual(only_dark.skipped_logos, ['images/logo.svg'])
        self.assertIn('The logo images/logo.svg was not written, because its file could not be read.', only_dark.warnings())
        self.assertEqual(documents(only_dark)['Parks.stac.json'][publish.QUAC_LOGO_LEFT_OUT_FIELD], [
            {'variable': 'quac_logo', 'reason': 'not_read'},
            {'variable': 'quac_logo_dark', 'reason': 'no_logo'},
        ])
        only_light = plan(project, read_file={f'{PROJECT_FOLDER}/images/logo.svg': SVG}.get)
        self.assertEqual([link['href'] for link in documents(only_light)['Parks.stac.json']['links'] if link['rel'] == 'icon'], ['./Parks.stac/logo.svg'])
        self.assertEqual(documents(only_light)['Parks.stac.json'][publish.QUAC_LOGO_LEFT_OUT_FIELD], [{'variable': 'quac_logo_dark', 'reason': 'not_read'}])

    def test_keeps_the_reason_the_project_gives_for_a_logo_and_adds_its_own(self) -> None:
        project = with_parts(parks_project(), project_variables(quac_logo='images/logo.svg', quac_logo_dark='/srv/branding/dark.svg'))
        publication = plan(project, read_file={}.get)
        root = documents(publication)['Parks.stac.json']
        self.assertEqual(root[publish.QUAC_LOGO_LEFT_OUT_FIELD], [
            {'variable': 'quac_logo', 'reason': 'not_read'},
            {'variable': 'quac_logo_dark', 'reason': 'not_relative'},
        ])
        self.assertNotIn('/srv/branding/dark.svg', json.dumps(root))

    def test_lists_no_logo_where_each_is_linked_or_none_is_set(self) -> None:
        self.assertNotIn(publish.QUAC_LOGO_LEFT_OUT_FIELD, documents(plan(parks_project()))['Parks.stac.json'])
        project = with_parts(parks_project(), project_variables(quac_logo='images/logo.svg'))
        linked = plan(project, read_file={f'{PROJECT_FOLDER}/images/logo.svg': SVG}.get)
        self.assertNotIn(publish.QUAC_LOGO_LEFT_OUT_FIELD, documents(linked)['Parks.stac.json'])

    def test_writes_the_quac_variables_on_the_root_in_both_layouts_and_no_other(self) -> None:
        project = with_parts(parks_project(), project_variables(quac_site_name='Riverside Park', site_code='RP-04', quac_logo='/srv/branding/logo.svg'))
        for publication, root_name in ((plan(project, read_file={}.get), 'Parks.stac.json'), (copy_plan(project, copies=every_copy(*PARKS_LAYERS)), 'Parks.stac/catalog.json')):
            written = documents(publication)
            self.assertEqual(written[root_name]['quac:variables'], {'quac_site_name': 'Riverside Park'}, root_name)
            self.assertNotIn('RP-04', json.dumps(written), root_name)
            self.assertNotIn('/srv/branding', json.dumps(written), root_name)

    def test_removes_an_earlier_logo_copy_it_no_longer_writes(self) -> None:
        earlier = plan(with_parts(parks_project(), project_variables(quac_logo='images/logo.png')), read_file={f'{PROJECT_FOLDER}/images/logo.png': PNG}.get)
        project = with_parts(parks_project(), project_variables(quac_logo='images/logo.svg'))
        publication = plan(project, existing=dict(earlier.files), read_file={f'{PROJECT_FOLDER}/images/logo.svg': SVG}.get)
        self.assertIn('Parks.stac/logo.png', publication.removals)
        self.assertNotIn('Parks.stac/logo.svg', publication.removals)

    def test_writes_each_per_shape_layers_style_with_its_shape(self) -> None:
        shapes = (('sites_point', 'Point'), ('sites_line', 'LineString'), ('sites_polygon', 'Polygon'))
        layers = [layer_xml(layer_id, 'Sites', f'./publish/sites.geojson|geometrytype={shape}') for layer_id, shape in shapes]
        project = project_xml({'Sites': [(layer_id, 'Sites') for layer_id, _shape in shapes]}, layers)
        styles = {layer_id: publish.LayerStyle('Survey' if shape == 'Point' else 'default', QML.replace(b'singleSymbol', shape.encode())) for layer_id, shape in shapes}
        publication = plan(project, styles=styles)
        _name, sites = collection(publication, 'sites_point')
        style_assets = {key: asset for key, asset in sites['assets'].items() if 'style' in asset['roles']}
        self.assertEqual(
            [(key, asset['href'], asset['title'], asset['quac:geometry_filter'], asset['roles']) for key, asset in style_assets.items()],
            [
                ('Survey (Point)', '../styles/sites_point.Point.qml', 'Survey', ['Point'], ['style', 'default']),
                ('Survey (LineString)', '../styles/sites_point.LineString.qml', 'Survey', ['LineString'], ['style', 'default']),
                ('Survey (Polygon)', '../styles/sites_point.Polygon.qml', 'Survey', ['Polygon'], ['style', 'default']),
            ],
        )
        written = dict(publication.files)
        self.assertIn(b'LineString', written['Parks.stac/styles/sites_point.LineString.qml'])

    def test_writes_no_per_shape_style_where_a_layer_has_none(self) -> None:
        shapes = (('sites_point', 'Point'), ('sites_line', 'LineString'))
        layers = [layer_xml(layer_id, 'Sites', f'./publish/sites.geojson|geometrytype={shape}') for layer_id, shape in shapes]
        project = project_xml({'Sites': [(layer_id, 'Sites') for layer_id, _shape in shapes]}, layers)
        publication = plan(project, styles={'sites_point': publish.LayerStyle('default', QML)})
        _name, sites = collection(publication, 'sites_point')
        self.assertFalse(any('style' in asset['roles'] for asset in sites['assets'].values()))


# A default and a constraint that read the Pits layer by a key, as `quac:default` and `quac:constraints` in the field reference say.
KEY_DEFAULT = "attribute(get_feature('Pits', 'pit_no', \"up_pit_no\"), 'floor_level')"
KEY_CONSTRAINT = "\"us_level\" >= attribute(get_feature('Pits', 'pit_no', \"up_pit_no\"), 'floor_level')"
# A default that counts the pits a pipe's key finds.
KEY_AGGREGATE = "aggregate('Pits', 'count', \"floor_level\", \"pit_no\" = attribute(@parent, 'up_pit_no'))"
KEEP_KEY_LOOKUPS = '<quac><catalogue><key_lookups type="int">1</key_lookups></catalogue></quac>'


def pits(source: str = './publish/vector/pits.geojson', hidden: tuple[str, ...] = ()) -> str:
    """The Pits layer a pipe's rules read, with `hidden` the fields QGIS Server hides from WFS."""
    layer = layer_xml('pits_5', 'Pits', source, fields=('pit_no', 'floor_level'))
    for name in hidden:
        layer = layer.replace(f'configurationFlags="NoFlag" name="{name}"', f'configurationFlags="HideFromWfs" name="{name}"')
    return layer


def pipes(default: str = KEY_DEFAULT, constraint: str = KEY_CONSTRAINT) -> str:
    """The Pipes layer, whose `ds_level` defaults to a pit's floor level and whose `us_level` is checked against it."""
    layer = layer_xml('pipes_6', 'Pipes', './publish/vector/pipes.geojson', fields=('id', 'up_pit_no', 'us_level', 'ds_level'))
    return with_layer_parts(layer, form_parts({'us_level': {'constraint': constraint}, 'ds_level': {'default': default}}))


def pipes_project(*, keep: bool = True, pits_layer: Optional[str] = None, pipes_layer: Optional[str] = None, properties: str = '') -> bytes:
    project = project_xml({}, [pipes_layer or pipes(), pits_layer or pits()], top=(('pipes_6', 'Pipes'), ('pits_5', 'Pits')))
    settings = (KEEP_KEY_LOOKUPS if keep else '') + properties
    return with_parts(project, f'<properties>{settings}</properties>') if settings else project


def pipe_columns(publication) -> dict[str, dict[str, Any]]:
    return {column['name']: column for column in collection(publication, 'pipes_6')[1]['table:columns']}


class KeyLookups(unittest.TestCase):
    """A field's default or constraint that reads another layer by a key, kept only where the project asks for it (`catalogue/key_lookups`), and then still left out where the export cannot answer it."""

    def test_reads_the_setting_as_qgis_reads_a_bool_entry(self) -> None:
        def setting(value: str) -> bool:
            return publish.keeps_key_lookups(f'<qgis><properties><quac><catalogue>{value}</catalogue></quac></properties></qgis>')

        self.assertTrue(setting('<key_lookups type="int">1</key_lookups>'))
        self.assertTrue(setting('<key_lookups type="bool">true</key_lookups>'))
        self.assertFalse(setting('<key_lookups type="int">0</key_lookups>'))
        self.assertFalse(setting('<publish_author type="int">1</publish_author>'))
        self.assertFalse(publish.keeps_key_lookups('<qgis><properties/></qgis>'))
        self.assertFalse(publish.keeps_key_lookups('<qgis>'))

    def test_lists_the_rules_as_left_out_unless_the_project_asks_to_keep_them(self) -> None:
        for publication in (plan(pipes_project(keep=False)), copy_plan(pipes_project(keep=False), copies=every_copy('pipes_6', 'pits_5'))):
            columns = pipe_columns(publication)
            self.assertNotIn('quac:default', columns['ds_level'])
            self.assertNotIn('quac:constraints', columns['us_level'])
            self.assertEqual(columns['ds_level']['quac:rules_left_out'], [{'rule': 'default', 'text': KEY_DEFAULT}])
            self.assertEqual([rule['text'] for rule in columns['us_level']['quac:rules_left_out']], [KEY_CONSTRAINT])
            self.assertEqual((publication.dropped_settings, publication.dropped_for_hidden_fields), ([], []))

    def test_keeps_the_rules_where_the_project_asks(self) -> None:
        for publication in (plan(pipes_project()), copy_plan(pipes_project(), copies=every_copy('pipes_6', 'pits_5'))):
            columns = pipe_columns(publication)
            self.assertEqual(columns['ds_level']['quac:default'], {'kind': 'expression', 'expression': KEY_DEFAULT, 'on_update': False})
            self.assertEqual(columns['us_level']['quac:constraints'], {'expression': {'expression': KEY_CONSTRAINT, 'strength': 'enforced'}})
            self.assertNotIn('quac:rules_left_out', columns['ds_level'])
            self.assertNotIn('quac:rules_left_out', columns['us_level'])
            self.assertEqual((publication.dropped_settings, publication.dropped_for_hidden_fields), ([], []))
        self.assertEqual(publish.export_layer_folders('Parks.qgz', qgz(pipes_project())), {'pipes_6': 'Parks.stac/pipes_6', 'pits_5': 'Parks.stac/pits_5'})

    def test_still_leaves_out_a_kept_rule_whose_layer_is_left_out_and_says_so(self) -> None:
        publication = plan(pipes_project(pits_layer=pits('../Shared data/pits.geojson')))
        columns = pipe_columns(publication)
        self.assertNotIn('quac:default', columns['ds_level'])
        self.assertNotIn('quac:constraints', columns['us_level'])
        self.assertEqual(publication.dropped_settings, [
            publish.DroppedSetting('Pipes', 'us_level', 'quac:constraints', 'Pits'),
            publish.DroppedSetting('Pipes', 'ds_level', 'quac:default', 'Pits'),
        ])
        self.assertIn('The default value of Pipes, field ds_level, was left out, because it reads Pits, which was left out.', publication.warnings())
        self.assertNotIn("'Pits'", beyond_left_out(publication))

    def test_still_leaves_out_a_kept_rule_whose_layer_is_left_out_of_wms(self) -> None:
        publication = plan(pipes_project(properties='<WMSRestrictedLayers type="QStringList"><value>Pits</value></WMSRestrictedLayers>'))
        self.assertEqual(publication.dropped_settings, [
            publish.DroppedSetting('Pipes', 'us_level', 'quac:constraints', 'Pits'),
            publish.DroppedSetting('Pipes', 'ds_level', 'quac:default', 'Pits'),
        ])

    def test_still_leaves_out_a_kept_rule_naming_a_layer_left_out_by_its_id(self) -> None:
        by_id = KEY_DEFAULT.replace("'Pits'", "'pits_5'")
        publication = plan(pipes_project(pits_layer=pits('../Shared data/pits.geojson'), pipes_layer=pipes(default=by_id)))
        self.assertNotIn('quac:default', pipe_columns(publication)['ds_level'])
        self.assertIn(publish.DroppedSetting('Pipes', 'ds_level', 'quac:default', 'Pits'), publication.dropped_settings)
        self.assertNotIn('pits_5', beyond_left_out(publication))

    def test_leaves_out_a_kept_rule_reading_a_field_the_copy_leaves_out_and_says_so(self) -> None:
        # A copy leaves out each field QGIS Server excludes (`CopyRequest.hidden_fields`), so a lookup by that key, or of that field, finds nothing in the export.
        for hidden in (('floor_level',), ('pit_no',)):
            publication = copy_plan(pipes_project(pits_layer=pits(hidden=hidden)), copies=every_copy('pipes_6', 'pits_5'))
            columns = pipe_columns(publication)
            self.assertNotIn('quac:default', columns['ds_level'], hidden)
            self.assertNotIn('quac:constraints', columns['us_level'], hidden)
            self.assertEqual(publication.dropped_for_hidden_fields, [
                publish.DroppedForHiddenField('Pipes', 'the constraint of field us_level'),
                publish.DroppedForHiddenField('Pipes', 'the default value of field ds_level'),
            ])
            self.assertIn('The default value of field ds_level of Pipes was left out, because it uses a field QGIS Server excludes, which the copy leaves out.', publication.warnings())
            self.assertIn('field rules that use a field QGIS Server excludes, which a copy leaves out, were left out too: Pipes (the constraint of field us_level), Pipes (the default value of field ds_level).', publish.message(publication)[1])

    def test_leaves_out_a_kept_rule_written_in_upper_case_reading_a_field_the_copy_leaves_out(self) -> None:
        # QGIS takes a function's name in any case.
        for call in ('ATTRIBUTE(GET_FEATURE', 'Attribute(Get_Feature'):
            default, constraint = (rule.replace('attribute(get_feature', call) for rule in (KEY_DEFAULT, KEY_CONSTRAINT))
            publication = copy_plan(pipes_project(pits_layer=pits(hidden=('floor_level',)), pipes_layer=pipes(default=default, constraint=constraint)), copies=every_copy('pipes_6', 'pits_5'))
            columns = pipe_columns(publication)
            self.assertNotIn('quac:default', columns['ds_level'], default)
            self.assertNotIn('quac:constraints', columns['us_level'], constraint)
            self.assertEqual(len(publication.dropped_for_hidden_fields), 2, default)

    def test_still_leaves_out_a_kept_rule_in_upper_case_naming_a_layer_left_out(self) -> None:
        default = KEY_DEFAULT.replace('attribute(get_feature', 'ATTRIBUTE(GET_FEATURE')
        publication = plan(pipes_project(pits_layer=pits('../Shared data/pits.geojson'), pipes_layer=pipes(default=default)))
        self.assertNotIn('quac:default', pipe_columns(publication)['ds_level'])
        self.assertIn(publish.DroppedSetting('Pipes', 'ds_level', 'quac:default', 'Pits'), publication.dropped_settings)

    def test_treats_an_aggregate_of_the_features_a_key_finds_as_it_does_the_other_reads_by_a_key(self) -> None:
        def ds_level(publication) -> dict[str, Any]:
            return pipe_columns(publication)['ds_level']

        counts = pipes(default=KEY_AGGREGATE)
        self.assertEqual(ds_level(plan(pipes_project(keep=False, pipes_layer=counts)))['quac:rules_left_out'], [{'rule': 'default', 'text': KEY_AGGREGATE}])
        copies = every_copy('pipes_6', 'pits_5')
        for publication in (plan(pipes_project(pipes_layer=counts)), copy_plan(pipes_project(pipes_layer=counts), copies=copies)):
            self.assertEqual(ds_level(publication)['quac:default'], {'kind': 'expression', 'expression': KEY_AGGREGATE, 'on_update': False})

        elsewhere = plan(pipes_project(pits_layer=pits('../Shared data/pits.geojson'), pipes_layer=counts))
        self.assertNotIn('quac:default', ds_level(elsewhere))
        self.assertIn(publish.DroppedSetting('Pipes', 'ds_level', 'quac:default', 'Pits'), elsewhere.dropped_settings)
        for hidden in ('floor_level', 'pit_no'):
            for default in (KEY_AGGREGATE, KEY_AGGREGATE.replace('aggregate(', 'AGGREGATE(')):
                publication = copy_plan(pipes_project(pits_layer=pits(hidden=(hidden,)), pipes_layer=pipes(default=default)), copies=copies)
                self.assertNotIn('quac:default', ds_level(publication), (hidden, default))
                self.assertIn(publish.DroppedForHiddenField('Pipes', 'the default value of field ds_level'), publication.dropped_for_hidden_fields)

    def test_treats_an_aggregate_by_two_keys_and_a_distance_as_one_by_a_key(self) -> None:
        nearest = (
            "aggregate('Pits', 'min', distance(transform($geometry, 'EPSG:4326', 'EPSG:7899'), transform(geometry(@parent), 'EPSG:4326', 'EPSG:7899')), "
            "\"pit_no\" = attribute(@parent, 'up_pit_no') AND \"floor_level\" = attribute(@parent, 'us_level'))"
        )
        layer = pipes(default=nearest)
        copies = every_copy('pipes_6', 'pits_5')
        self.assertEqual(pipe_columns(plan(pipes_project(keep=False, pipes_layer=layer)))['ds_level']['quac:rules_left_out'], [{'rule': 'default', 'text': nearest}])
        for publication in (plan(pipes_project(pipes_layer=layer)), copy_plan(pipes_project(pipes_layer=layer), copies=copies)):
            self.assertEqual(pipe_columns(publication)['ds_level']['quac:default']['expression'], nearest)
        for hidden in ('pit_no', 'floor_level'):
            publication = copy_plan(pipes_project(pits_layer=pits(hidden=(hidden,)), pipes_layer=layer), copies=copies)
            self.assertNotIn('quac:default', pipe_columns(publication)['ds_level'], hidden)
            self.assertIn(publish.DroppedForHiddenField('Pipes', 'the default value of field ds_level'), publication.dropped_for_hidden_fields)

    def test_treats_a_test_of_two_features_found_by_a_key_as_one_by_a_key(self) -> None:
        test = "if(within(geometry(get_feature('Pits', 'pit_no', \"up_pit_no\")), geometry(get_feature('Pits', 'floor_level', \"us_level\"))), 1, 0)"
        layer = pipes(default=test)
        copies = every_copy('pipes_6', 'pits_5')
        self.assertEqual(pipe_columns(plan(pipes_project(keep=False, pipes_layer=layer)))['ds_level']['quac:rules_left_out'], [{'rule': 'default', 'text': test}])
        for publication in (plan(pipes_project(pipes_layer=layer)), copy_plan(pipes_project(pipes_layer=layer), copies=copies)):
            self.assertEqual(pipe_columns(publication)['ds_level']['quac:default']['expression'], test)
        for hidden in ('pit_no', 'floor_level'):
            publication = copy_plan(pipes_project(pits_layer=pits(hidden=(hidden,)), pipes_layer=layer), copies=copies)
            self.assertNotIn('quac:default', pipe_columns(publication)['ds_level'], hidden)
            self.assertIn(publish.DroppedForHiddenField('Pipes', 'the default value of field ds_level'), publication.dropped_for_hidden_fields)

    def test_lists_a_virtual_field_reading_by_a_key_only_where_no_reader_of_the_catalogue_could_work_it_out(self) -> None:
        copies = every_copy('pipes_6', 'pits_5')
        elsewhere = pits('../Shared data/pits.geojson')
        for expression in (KEY_DEFAULT, KEY_AGGREGATE):
            layer = with_layer_parts(pipes(), f'<expressionfields><field name="floor" expression={quoteattr(expression)} type="6" typeName="double precision" length="-1" precision="0" subType="0" comment=""/></expressionfields>')
            listed = [{'rule': 'computed', 'text': expression}]
            for publication, expected in (
                (plan(pipes_project(keep=False, pipes_layer=layer)), listed),
                (plan(pipes_project(pipes_layer=layer)), None),
                (copy_plan(pipes_project(pipes_layer=layer), copies=copies), None),
                (plan(pipes_project(pits_layer=elsewhere, pipes_layer=layer)), listed),
                (plan(pipes_project(keep=False, pits_layer=elsewhere, pipes_layer=layer)), listed),
                (copy_plan(pipes_project(pits_layer=pits(hidden=('floor_level',)), pipes_layer=layer), copies=copies), listed),
            ):
                floor = pipe_columns(publication)['floor']
                self.assertEqual(floor['quac:computed'], {'expression': expression})
                self.assertEqual(floor.get('quac:rules_left_out'), expected)

    def test_keeps_a_rule_reading_an_excluded_field_where_the_data_is_linked(self) -> None:
        # Linking writes no copy, so the layer's data keeps every field.
        publication = plan(pipes_project(pits_layer=pits(hidden=('floor_level',))))
        self.assertEqual(pipe_columns(publication)['ds_level']['quac:default']['expression'], KEY_DEFAULT)
        self.assertEqual(publication.dropped_for_hidden_fields, [])

    def test_keeps_a_rule_reading_a_field_the_copy_keeps(self) -> None:
        publication = copy_plan(pipes_project(pits_layer=pits(hidden=('pit_no',)), pipes_layer=pipes(default="attribute(get_feature('Pits', 'floor_level', \"us_level\"), 'floor_level')")), copies=every_copy('pipes_6', 'pits_5'))
        self.assertIn('quac:default', pipe_columns(publication)['ds_level'])
        self.assertEqual(publication.dropped_for_hidden_fields, [publish.DroppedForHiddenField('Pipes', 'the constraint of field us_level')])


class ChoicesWithoutHiddenExtras(unittest.TestCase):
    RELATION = {'collection': 'kinds', 'key': 'code', 'value': 'name', 'group': 'family', 'display_group_name': True, 'description': '"notes"', 'completer': 'contains'}

    def test_keeps_a_group_and_description_using_no_field_a_copy_leaves_out(self) -> None:
        self.assertEqual(publish._choices_without_hidden_extras(self.RELATION, {'other'}), self.RELATION)

    def test_drops_a_group_or_description_using_a_field_a_copy_leaves_out(self) -> None:
        self.assertEqual(
            publish._choices_without_hidden_extras(self.RELATION, {'family'}),
            {'collection': 'kinds', 'key': 'code', 'value': 'name', 'description': '"notes"', 'completer': 'contains'},
        )
        self.assertEqual(
            publish._choices_without_hidden_extras(self.RELATION, {'notes'}),
            {'collection': 'kinds', 'key': 'code', 'value': 'name', 'group': 'family', 'display_group_name': True, 'completer': 'contains'},
        )


if __name__ == '__main__':
    unittest.main()
