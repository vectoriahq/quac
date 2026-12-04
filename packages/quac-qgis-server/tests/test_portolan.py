"""
`quac/portolan.py`: one `host` provider, listed last, in what the QGIS
Desktop part writes, and what the QUAC page says the project's metadata lacks
for Portolan.
"""

from __future__ import annotations

import json
import posixpath
import unittest
from typing import Any

from quac_server.model.qgs_project import LayerContact, MetadataLink
from quac_server.parse.parse_qgs_xml import parse_qgs_xml

from .declared import FIXTURES
from .installed_plugin import installed_module

portolan = installed_module('portolan')
publish = installed_module('publish')

HOSTING = {'name': 'Example Hosting', 'roles': ['host'], 'email': 'opendata@example.test'}
MIRROR = {'name': 'Example Mirror', 'roles': ['host'], 'email': 'mirror@example.test'}
COUNCIL = {'name': 'Example Council', 'roles': ['producer'], 'url': 'mailto:data@example.test'}
AUTHOR = {'name': 'Example Council', 'roles': ['producer']}


def distributor(email: str = 'opendata@example.test') -> LayerContact:
    return LayerContact(name='Open data', organization='Example Hosting', email=email, role='distributor')


ORIGINATOR = LayerContact(name='Data team', organization='Example Council', email='data@example.test', role='originator')
# A producer of the host's own organisation, so a layer it produced is no mirror.
HOSTS_OWN = LayerContact(name='Data team', organization='Example Hosting', email='data@example.test', role='originator')


class OneHostLast(unittest.TestCase):
    def test_moves_the_host_last(self) -> None:
        self.assertEqual(portolan.with_one_host_last([AUTHOR, HOSTING, COUNCIL]), [AUTHOR, COUNCIL, HOSTING])

    def test_keeps_the_first_host_and_makes_a_later_one_a_producer(self) -> None:
        self.assertEqual(
            portolan.with_one_host_last([AUTHOR, HOSTING, COUNCIL, MIRROR, {'name': 'Example Relay', 'roles': ['host']}]),
            [AUTHOR, COUNCIL, {'name': 'Example Mirror', 'roles': ['producer'], 'url': 'mailto:mirror@example.test'}, {'name': 'Example Relay', 'roles': ['producer']}, HOSTING],
        )

    def test_leaves_a_list_with_no_host_as_it_is(self) -> None:
        self.assertEqual(portolan.with_one_host_last([AUTHOR, COUNCIL]), [AUTHOR, COUNCIL])

    def test_the_desktop_catalogue_has_one_host_last(self) -> None:
        project = (FIXTURES / 'project-settings' / 'settings.qgs').read_bytes()
        publication = publish.plan_publication('settings.qgs', project, {}, {}, '/home/parks', '/home/parks', {}, {}.get, posixpath)
        collections = {document['id']: document for document in (json.loads(data) for _name, data in publication.files if _name.endswith('.json')) if document.get('type') == 'Collection'}
        self.assertEqual(collections['inspections_a8e12b9c']['providers'], [COUNCIL, {'name': 'Example Mirror', 'roles': ['producer'], 'url': 'mailto:mirror@example.test'}, HOSTING])
        self.assertEqual(collections['trees_7d3b4f60']['providers'], [{'name': 'Example Council', 'roles': ['producer'], 'url': 'mailto:trees@example.test'}])


SETTINGS = FIXTURES / 'project-settings' / 'settings.qgs'
WEB_PAGE = MetadataLink(name='Council open data', url='https://example.test/open-data', format='HTML')


def desktop_documents(project: bytes, existing: Any = None, updated_at: str = '2026-12-01T00:00:00Z') -> Any:
    """The settings fixture's Desktop publication, and its documents by path."""
    publication = publish.plan_publication('settings.qgs', project, {}, {}, '/home/parks', '/home/parks', {}, (existing or {}).get, posixpath, updated_at=updated_at)
    return publication, {name: json.loads(data) for name, data in publication.files if name.endswith('.json')}


def desktop_collections(project: bytes) -> dict[str, Any]:
    return {document['id']: document for document in desktop_documents(project)[1].values() if document.get('type') == 'Collection'}


def layer(name: str, licence: Any = 'CC-BY-4.0', contacts: Any = (), links: Any = ()) -> Any:
    return portolan.LayerMetadata(name, licence, list(contacts), list(links))


class Gaps(unittest.TestCase):
    def test_nothing_where_every_layer_has_a_host_and_a_licence_portolan_takes(self) -> None:
        self.assertEqual(portolan.portolan_gaps([ORIGINATOR, distributor()], [layer('Trees'), layer('Kerbs', 'https://example.test/licence')], project_links=[WEB_PAGE]), [])

    def test_nothing_for_a_project_with_no_layer(self) -> None:
        self.assertEqual(portolan.portolan_gaps([], []), [])

    def test_no_distributor_for_any_layer(self) -> None:
        gaps = portolan.portolan_gaps([ORIGINATOR], [layer('Trees'), layer('Kerbs')])
        self.assertEqual(gaps, [
            "No contact has the role distributor, so people using the data can't tell who hosts it. "
            'Add one, with an email, under Metadata ▸ Contact in Project Properties, or in Layer Properties for a layer with contacts of its own.'
        ])

    def test_no_distributor_among_a_layers_own_contacts(self) -> None:
        gaps = portolan.portolan_gaps([HOSTS_OWN, distributor()], [layer('Trees', contacts=[ORIGINATOR]), layer('Kerbs'), layer('Parks', contacts=[LayerContact(role='distributor', email='x@example.test')])])
        self.assertEqual(len(gaps), 1)
        self.assertTrue(gaps[0].startswith('No contact has the role distributor for Trees, so '), gaps[0])

    def test_a_distributor_with_no_email_once_whatever_the_layers(self) -> None:
        gaps = portolan.portolan_gaps([HOSTS_OWN, distributor(email='')], [layer('Trees'), layer('Kerbs')])
        self.assertEqual(gaps, ["Example Hosting, the contact with the role distributor, has no email, so people using the data can't reach them. Add it under Metadata ▸ Contact."])

    def test_a_role_in_any_case(self) -> None:
        self.assertEqual(portolan.portolan_gaps([LayerContact(name='Data team', organization='Open data', role='originator'), LayerContact(name='Open data', email='opendata@example.test', role='Distributor')], [layer('Trees')]), [])

    def test_the_layers_with_no_licence_link(self) -> None:
        layers = [layer('Trees', 'Licensed to council staff only'), layer('Kerbs', None), layer('Parks', 'proprietary'), layer('Lakes', 'cc-by-4.0'), layer('Paths', 'Free text'), layer('Bins', None)]
        gaps = portolan.portolan_gaps([HOSTS_OWN, distributor()], layers)
        self.assertEqual(gaps, [
            "No licence link for Trees, Kerbs, Parks and 2 other layers, so people can't tell how they may use the data. "
            'Give the licence as an SPDX identifier, such as CC-BY-4.0, or as the web address of its text, under Layer Properties ▸ Metadata ▸ Access ▸ Licenses.'
        ])
        self.assertTrue(portolan.portolan_gaps([HOSTS_OWN, distributor()], [layer('Trees', None), layer('Kerbs', None)])[0].startswith('No licence link for any layer, so '))
        self.assertTrue(portolan.portolan_gaps([HOSTS_OWN, distributor()], [layer('Trees', None), layer('Kerbs', None), layer('Parks')])[0].startswith('No licence link for Trees and Kerbs, so '))

    def test_no_producer_for_any_layer(self) -> None:
        gaps = portolan.portolan_gaps([distributor()], [layer('Trees'), layer('Kerbs')])
        self.assertEqual(gaps, [
            "No contact names who made the data, so people using it can't tell where it comes from. "
            'Add one with a role other than distributor, such as originator, under Metadata ▸ Contact in Project Properties, or in Layer Properties for a layer with contacts of its own. '
            'Or, where Metadata ▸ Author in Project Properties names who made it, tick the box on this page that names the author as the producer.'
        ])

    def test_no_producer_for_a_layer_with_no_contacts(self) -> None:
        gaps = portolan.portolan_gaps([], [layer('Trees')])
        self.assertTrue(gaps[0].startswith('No contact names who made the data, so '), gaps)
        self.assertTrue(gaps[1].startswith('No contact has the role distributor, so '), gaps)

    def test_no_producer_among_a_layers_own_contacts(self) -> None:
        gaps = portolan.portolan_gaps([HOSTS_OWN, distributor()], [layer('Trees', contacts=[distributor()]), layer('Kerbs')])
        self.assertEqual([gap for gap in gaps if gap.startswith('No contact names')], [gaps[0]])
        self.assertTrue(gaps[0].startswith('No contact names who made the data for Trees, so '), gaps[0])

    def test_a_named_author_or_a_second_distributor_is_a_producer(self) -> None:
        self.assertEqual(portolan.portolan_gaps([distributor()], [layer('Trees')], author=' Alex Example ', project_links=[WEB_PAGE]), [])
        self.assertEqual(portolan.portolan_gaps([distributor(), LayerContact(name='Relay', organization='Example Relay', email='relay@example.test', role='distributor')], [layer('Trees')], project_links=[WEB_PAGE]), [])

    def test_a_blank_author_is_no_producer(self) -> None:
        self.assertTrue(portolan.portolan_gaps([distributor()], [layer('Trees')], author='  ')[0].startswith('No contact names who made the data, so '))

    def test_a_mirror_with_no_web_page(self) -> None:
        source = 'No source page for '
        self.assertEqual([gap for gap in portolan.portolan_gaps([ORIGINATOR, distributor()], [layer('Trees'), layer('Kerbs')], author='Example Council') if gap.startswith(source)], [
            'No source page for any layer. The distributor is a different organisation from the author and the other contacts, so the data reads as a copy: '
            'link the web page of the original under Metadata ▸ Links in Layer Properties or Project Properties, with the MIME type text/html.'
        ])
        self.assertEqual([gap for gap in portolan.portolan_gaps([ORIGINATOR, distributor()], [layer('Trees')]) if gap.startswith(source)], [
            'No source page for any layer. The distributor is a different organisation from the other contacts, so the data reads as a copy: '
            'link the web page of the original under Metadata ▸ Links in Layer Properties or Project Properties, with the MIME type text/html.'
        ], 'without the author named, the sentence does not name it')
        own_page = MetadataLink(name='Trees register', url='https://example.test/trees', mime_type='text/html')
        service = MetadataLink(name='Map service', url='https://example.test/wms', mime_type='image/png')
        gaps = portolan.portolan_gaps([ORIGINATOR, distributor()], [layer('Trees', links=[own_page]), layer('Kerbs', links=[service])])
        self.assertTrue([gap for gap in gaps if gap.startswith(source)][0].startswith('No source page for Kerbs. '))
        self.assertEqual(portolan.portolan_gaps([ORIGINATOR, distributor()], [layer('Kerbs', links=[service])], project_links=[WEB_PAGE]), [])

    def test_no_web_page_asked_of_a_layer_its_host_produced(self) -> None:
        hosting = LayerContact(name='Data team', organization=' example hosting ', email='data@example.test', role='originator')
        self.assertEqual(portolan.portolan_gaps([hosting, distributor()], [layer('Trees')]), [])
        self.assertEqual(portolan.portolan_gaps([distributor()], [layer('Trees')], author='Example Hosting'), [])
        self.assertEqual([gap for gap in portolan.portolan_gaps([distributor()], [layer('Trees')]) if gap.startswith('No source page')], [], 'a host and no producer is neither official nor a mirror')

    def test_the_page_finds_the_mirrors_the_catalogue_writes(self) -> None:
        project = SETTINGS.read_bytes()
        mirrors = sorted(document['title'] for document in desktop_collections(project).values() if portolan.is_mirror(document['providers']))
        self.assertEqual(mirrors, ['Inspections', 'Parks'])
        parsed = parse_qgs_xml(project.decode('utf-8'))
        layers = [layer(entry.name, entry.resource_metadata.license, entry.resource_metadata.contacts) for entry in parsed.layers if entry.name != 'Kerbs']
        gaps = portolan.portolan_gaps(parsed.metadata.contacts, layers, author=(parsed.metadata.author or '') if parsed.metadata.publish_author else '')
        self.assertIn('No source page for Inspections and Parks. ', ' '.join(gaps))


class Mirrors(unittest.TestCase):
    def test_a_host_no_producer_shares_its_name_with(self) -> None:
        self.assertTrue(portolan.is_mirror([COUNCIL, HOSTING]))
        self.assertFalse(portolan.is_mirror([COUNCIL, {'name': ' example council ', 'roles': ['host']}]))
        self.assertFalse(portolan.is_mirror([COUNCIL]), 'no host')
        self.assertFalse(portolan.is_mirror([HOSTING]), 'no producer')
        self.assertFalse(portolan.is_mirror([COUNCIL, HOSTING, MIRROR]), 'two hosts')
        self.assertFalse(portolan.is_mirror([COUNCIL, {'name': ' ', 'roles': ['host']}]), 'a host with no name')

    def test_a_web_page_by_its_mime_type_or_else_its_format(self) -> None:
        pages = [
            MetadataLink(url='https://example.test/a', mime_type='text/html'),
            MetadataLink(url='http://example.test/a', mime_type='Text/HTML; charset=utf-8'),
            MetadataLink(url='https://example.test/a', format='HTML'),
            MetadataLink(url='https://example.test/a', format='text/html'),
        ]
        not_pages = [
            MetadataLink(url='https://example.test/a'),
            MetadataLink(url='https://example.test/a', mime_type='image/png', format='HTML'),
            MetadataLink(url='https://example.test/a', mime_type='application/xhtml+xml'),
            MetadataLink(url='https://example.test/a', format='Web page'),
            MetadataLink(url='ftp://example.test/a', mime_type='text/html'),
            MetadataLink(url='https://user:secret@example.test/a', mime_type='text/html'),
            MetadataLink(url='example.test/a', mime_type='text/html'),
        ]
        self.assertEqual([portolan.is_web_page(link) for link in pages], [True] * len(pages))
        self.assertEqual([portolan.is_web_page(link) for link in not_pages], [False] * len(not_pages))

    def test_the_layers_web_page_or_else_the_projects(self) -> None:
        own = MetadataLink(url='https://example.test/own', mime_type='text/html')
        service = MetadataLink(url='https://example.test/wms', mime_type='image/png')
        self.assertEqual(portolan.source_page([service, own], [WEB_PAGE]), own)
        self.assertEqual(portolan.source_page([service], [WEB_PAGE]), WEB_PAGE)
        self.assertIsNone(portolan.source_page([service], []))
        self.assertEqual(portolan.source_page_link(WEB_PAGE), {'rel': 'via', 'href': 'https://example.test/open-data', 'type': 'text/html', 'title': 'Council open data'})
        self.assertEqual(portolan.source_page_link(own), {'rel': 'via', 'href': 'https://example.test/own', 'type': 'text/html'})

    def test_the_desktop_catalogue_links_each_mirror_to_its_source_page(self) -> None:
        collections = desktop_collections(SETTINGS.read_bytes())
        vias = {document['title']: [link for link in document['links'] if link['rel'] in ('via', 'related')] for document in collections.values()}
        project_file = {'rel': 'related', 'href': '../../settings.qgs', 'title': 'QGIS project'}
        self.assertEqual(vias, {
            'Trees': [project_file],
            'Inspections': [{'rel': 'via', 'href': 'https://example.test/open-data', 'type': 'text/html', 'title': 'Council open data'}, project_file],
            'Parcels': [project_file],
            'Parks': [{'rel': 'via', 'href': 'https://example.test/parks', 'type': 'text/html', 'title': 'Parks register'}, project_file],
        })


class Updated(unittest.TestCase):
    def test_every_catalog_and_collection_has_the_time_it_was_written(self) -> None:
        _publication, documents = desktop_documents(SETTINGS.read_bytes())
        self.assertTrue(documents)
        self.assertEqual({document['updated'] for document in documents.values()}, {'2026-12-01T00:00:00Z'})

    def test_the_time_now_in_utc(self) -> None:
        publication = publish.plan_publication('settings.qgs', SETTINGS.read_bytes(), {}, {}, '/home/parks', '/home/parks', {}, {}.get, posixpath)
        root = json.loads(dict(publication.files)[publication.root_file_name])
        self.assertRegex(root['updated'], r'\A\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ\Z')

    def test_a_document_that_says_the_same_keeps_its_time(self) -> None:
        project = SETTINGS.read_bytes()
        first, _documents = desktop_documents(project)
        again, documents = desktop_documents(project, dict(first.files), updated_at='2026-12-03T00:00:00Z')
        self.assertEqual({document['updated'] for document in documents.values()}, {'2026-12-01T00:00:00Z'})
        self.assertEqual(dict(again.files), dict(first.files))

    def test_only_a_document_that_changed_takes_the_new_time(self) -> None:
        project = SETTINGS.read_bytes()
        first, _documents = desktop_documents(project)
        changed = project.replace(b'<license> CC-BY-4.0 </license>', b'<license>MIT</license>')
        self.assertNotEqual(changed, project)
        _again, documents = desktop_documents(changed, dict(first.files), updated_at='2026-12-03T00:00:00Z')
        self.assertEqual({document['title']: document['updated'] for document in documents.values() if document.get('type') == 'Collection'}, {
            'Trees': '2026-12-03T00:00:00Z', 'Inspections': '2026-12-01T00:00:00Z', 'Parcels': '2026-12-01T00:00:00Z', 'Parks': '2026-12-01T00:00:00Z',
        })
        self.assertEqual({document['updated'] for document in documents.values() if document.get('type') == 'Catalog'}, {'2026-12-01T00:00:00Z'})
