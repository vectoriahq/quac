"""An Attachment widget's external storage and display settings, which the catalogue writes in `quac:attachment`, as the JavaScript writes them (`packages/quac/src/generate/fieldAttachments.test.ts`)."""

from __future__ import annotations

import json
import unittest
from typing import Optional

from quac_server import generate_server_stac_catalogue
from quac_server.generate.stac_catalogue import generate_stac_catalogue
from quac_server.parse.parse_qgs_xml import parse_qgs_xml

SERVER = 'https://qgis.example.test/ows?MAP=/projects/attachments.qgs'


def _property(name: str, expression: str, active: str = 'true', kind: str = '3', field: Optional[str] = None) -> str:
    field_option = f'<Option type="QString" value="{field}" name="field"/>' if field is not None else ''
    return (
        f'<Option type="Map" name="{name}"><Option type="bool" value="{active}" name="active"/>'
        f'<Option type="QString" value="{expression}" name="expression"/>{field_option}'
        f'<Option type="int" value="{kind}" name="type"/></Option>'
    )


def _collection(*properties: str) -> str:
    return (
        '<Option type="Map" name="PropertyCollection"><Option type="QString" value="" name="name"/>'
        f'<Option type="Map" name="properties">{"".join(properties)}</Option>'
        '<Option type="QString" value="collection" name="type"/></Option>'
    )


def _report(options: str) -> str:
    return f'<field name="report" configurationFlags="NoFlag"><editWidget type="ExternalResource"><config><Option type="Map">{options}</Option></config></editWidget></field>'


def _project(fields: str) -> str:
    return (
        '<qgis version="3.44.8-Solothurn" projectname="Attachments">'
        '<projectCrs><spatialrefsys><authid>EPSG:4326</authid></spatialrefsys></projectCrs>'
        '<layer-tree-group><layer-tree-layer id="inspections_1" checked="Qt::Checked" name="Inspections"/></layer-tree-group>'
        '<projectlayers><maplayer type="vector" geometry="Point"><id>inspections_1</id><layername>Inspections</layername>'
        '<datasource>./inspections.geojson</datasource><provider>ogr</provider>'
        '<srs><spatialrefsys><authid>EPSG:4326</authid></spatialrefsys></srs>'
        f'<fieldConfiguration>{fields}</fieldConfiguration></maplayer></projectlayers></qgis>'
    )


def _attachment(options: str) -> Optional[dict]:
    columns = generate_stac_catalogue(parse_qgs_xml(_project(_report(options))))['collections'][0]['table:columns']
    return next(column for column in columns if column['name'] == 'report').get('quac:attachment')


class AttachmentStorage(unittest.TestCase):
    def test_writes_each_setting_as_the_javascript_does(self) -> None:
        options = (
            '<Option type="int" value="2" name="DocumentViewer"/>'
            '<Option type="int" value="480" name="DocumentViewerHeight"/>'
            '<Option type="int" value="640" name="DocumentViewerWidth"/>'
            '<Option type="bool" value="false" name="FileWidget"/>'
            '<Option type="bool" value="false" name="FileWidgetButton"/>'
            '<Option type="bool" value="true" name="FullUrl"/>'
            + _collection(_property('propertyRootPath', "'reports/' || &quot;zone&quot;"), _property('documentViewerContent', '', kind='2', field='kind'))
            + '<Option type="int" value="0" name="RelativeStorage"/>'
            '<Option type="QString" value="a1b2c3d" name="StorageAuthConfigId"/>'
            '<Option type="QString" value="AWSS3" name="StorageType"/>'
            '<Option type="QString" value="https://bucket.example.test/reports/" name="StorageUrl"/>'
            '<Option type="bool" value="true" name="UseLink"/>'
        )
        self.assertEqual(_attachment(options), {
            'viewer': 'web',
            'relative_storage': 'absolute',
            'storage': {'type': 'AWSS3', 'url': 'https://bucket.example.test/reports/'},
            'default_root_expression': '\'reports/\' || "zone"',
            'viewer_expression': '"kind"',
            'link': 'full_path',
            'show_path': False,
            'show_button': False,
            'viewer_width': 640,
            'viewer_height': 480,
        })

    def test_writes_none_of_them_for_the_settings_qgis_starts_with(self) -> None:
        options = (
            '<Option type="int" value="0" name="DocumentViewer"/><Option type="int" value="0" name="DocumentViewerHeight"/><Option type="int" value="0" name="DocumentViewerWidth"/>'
            '<Option type="bool" value="true" name="FileWidget"/><Option type="bool" value="true" name="FileWidgetButton"/>'
            + _collection() + '<Option type="QString" value="" name="StorageAuthConfigId"/><Option type="QString" value="" name="StorageType"/>'
        )
        self.assertEqual(_attachment(options), {'relative_storage': 'absolute'})

    def test_writes_the_storage_address_expression_in_place_of_the_address(self) -> None:
        options = _collection(_property('storageUrl', "'https://files.example.test/' || &quot;zone&quot;")) + '<Option type="QString" value="WebDAV" name="StorageType"/><Option type="QString" value="https://files.example.test/" name="StorageUrl"/>'
        self.assertEqual(_attachment(options)['storage'], {'type': 'WebDAV', 'url_expression': '\'https://files.example.test/\' || "zone"'})

    def test_never_writes_an_authentication_nor_an_address_carrying_a_user_name_or_password(self) -> None:
        for storage in (
            '<Option type="QString" value="https://surveyor:s3cret@files.example.test/" name="StorageUrl"/>',
            _collection(_property('storageUrl', "'https://surveyor:s3cret@files.example.test/' || &quot;zone&quot;")),
        ):
            with self.subTest(storage=storage):
                xml = _project(_report(f'<Option type="QString" value="a1b2c3d" name="StorageAuthConfigId"/><Option type="QString" value="WebDAV" name="StorageType"/>{storage}'))
                catalogue = json.dumps(generate_stac_catalogue(parse_qgs_xml(xml)))
                served = json.dumps(generate_server_stac_catalogue(parse_qgs_xml(xml), SERVER))
                self.assertIn('WebDAV', catalogue)
                for text in (catalogue, served):
                    self.assertNotIn('s3cret', text)
                    self.assertNotIn('a1b2c3d', text)

    def test_never_writes_an_address_with_a_query_string_in_the_address_or_its_expression(self) -> None:
        for storage in (
            '<Option type="QString" value="https://store.example.test/docs?sv=2024&amp;sig=abc" name="StorageUrl"/>',
            _collection(_property('storageUrl', "'https://store.example.test/docs?sv=2024&amp;sig=abc' || &quot;zone&quot;")),
        ):
            with self.subTest(storage=storage):
                xml = _project(_report(f'<Option type="QString" value="WebDAV" name="StorageType"/>{storage}'))
                self.assertEqual(_attachment(f'<Option type="QString" value="WebDAV" name="StorageType"/>{storage}')['storage'], {'type': 'WebDAV'})
                catalogue = json.dumps(generate_stac_catalogue(parse_qgs_xml(xml)))
                served = json.dumps(generate_server_stac_catalogue(parse_qgs_xml(xml), SERVER))
                self.assertIn('WebDAV', catalogue)
                for text in (catalogue, served):
                    self.assertNotIn('sig=abc', text)

    def test_reads_a_data_defined_property_only_while_it_is_an_active_expression_or_field(self) -> None:
        for prop in (_property('documentViewerContent', "'image'", active='false'), _property('documentViewerContent', "'image'", kind='1'), _property('documentViewerContent', ' ')):
            with self.subTest(prop=prop):
                self.assertEqual(_attachment(_collection(prop)), {'relative_storage': 'absolute'})

    def test_reads_a_viewer_size_only_as_a_whole_number_above_0(self) -> None:
        for size in ('-5', '12.5', 'wide', ''):
            with self.subTest(size=size):
                self.assertEqual(_attachment(f'<Option type="int" value="{size}" name="DocumentViewerHeight"/>'), {'relative_storage': 'absolute'})

    def test_reads_a_link_by_its_file_name_and_none_without_the_hyperlink(self) -> None:
        self.assertEqual(_attachment('<Option type="bool" value="true" name="UseLink"/>')['link'], 'file_name')
        self.assertEqual(_attachment('<Option type="bool" value="false" name="UseLink"/><Option type="bool" value="true" name="FullUrl"/>'), {'relative_storage': 'absolute'})


if __name__ == '__main__':
    unittest.main()
