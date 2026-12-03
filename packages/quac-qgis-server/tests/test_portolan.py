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

from quac_server.model.qgs_project import LayerContact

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
        self.assertEqual(collections['inspections_a8e12b9c']['providers'], [AUTHOR, COUNCIL, {'name': 'Example Mirror', 'roles': ['producer'], 'url': 'mailto:mirror@example.test'}, HOSTING])
        self.assertEqual(collections['trees_7d3b4f60']['providers'], [AUTHOR, {'name': 'Example Council', 'roles': ['producer'], 'url': 'mailto:trees@example.test'}])


def layer(name: str, licence: Any = 'CC-BY-4.0', contacts: Any = ()) -> Any:
    return portolan.LayerMetadata(name, licence, list(contacts))


class Gaps(unittest.TestCase):
    def test_nothing_where_every_layer_has_a_host_and_a_licence_portolan_takes(self) -> None:
        self.assertEqual(portolan.portolan_gaps([ORIGINATOR, distributor()], [layer('Trees'), layer('Kerbs', 'https://example.test/licence')]), [])

    def test_nothing_for_a_project_with_no_layer(self) -> None:
        self.assertEqual(portolan.portolan_gaps([], []), [])

    def test_no_distributor_for_any_layer(self) -> None:
        gaps = portolan.portolan_gaps([ORIGINATOR], [layer('Trees'), layer('Kerbs')])
        self.assertEqual(gaps, [
            'No contact has the role distributor. Portolan needs one, with an email, for whoever hosts the data. '
            'Add it under Metadata ▸ Contact in Project Properties, or in Layer Properties for a layer with contacts of its own.'
        ])

    def test_no_distributor_among_a_layers_own_contacts(self) -> None:
        gaps = portolan.portolan_gaps([distributor()], [layer('Trees', contacts=[ORIGINATOR]), layer('Kerbs'), layer('Parks', contacts=[LayerContact(role='distributor', email='x@example.test')])])
        self.assertEqual(len(gaps), 1)
        self.assertTrue(gaps[0].startswith('No contact has the role distributor for Trees. '), gaps[0])

    def test_a_distributor_with_no_email_once_whatever_the_layers(self) -> None:
        gaps = portolan.portolan_gaps([distributor(email='')], [layer('Trees'), layer('Kerbs')])
        self.assertEqual(gaps, ['Example Hosting, the contact with the role distributor, has no email. Portolan needs one to reach whoever hosts the data. Add it under Metadata ▸ Contact.'])

    def test_a_role_in_any_case(self) -> None:
        self.assertEqual(portolan.portolan_gaps([LayerContact(name='Open data', email='opendata@example.test', role='Distributor')], [layer('Trees')]), [])

    def test_the_layers_with_no_licence_link(self) -> None:
        layers = [layer('Trees', 'Licensed to council staff only'), layer('Kerbs', None), layer('Parks', 'proprietary'), layer('Lakes', 'cc-by-4.0'), layer('Paths', 'Free text'), layer('Bins', None)]
        gaps = portolan.portolan_gaps([distributor()], layers)
        self.assertEqual(gaps, [
            'No licence link for Trees, Kerbs, Parks and 2 other layers. Portolan needs a licence as an SPDX identifier, such as CC-BY-4.0, or as the web address of its text. '
            'Give it under Layer Properties ▸ Metadata ▸ Access ▸ Licenses.'
        ])
        self.assertTrue(portolan.portolan_gaps([distributor()], [layer('Trees', None), layer('Kerbs', None)])[0].startswith('No licence link for any layer. '))
        self.assertTrue(portolan.portolan_gaps([distributor()], [layer('Trees', None), layer('Kerbs', None), layer('Parks')])[0].startswith('No licence link for Trees and Kerbs. '))
