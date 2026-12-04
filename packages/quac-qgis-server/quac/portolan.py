"""
What the plugin's QGIS Desktop part does for Portolan's rules on a
Collection's providers and licence, with no QGIS module, so its tests run
anywhere.

The catalogue (`generate_stac_catalogue`) gives each Collection its providers
and its licence from QGIS's metadata: a contact whose Role is `distributor` is
a `host` provider, any other a `producer`, and a licence is an SPDX identifier,
`other` with a `rel: "license"` link to the licence's web address, or `other`
alone (`stac_license`). Portolan asks more of a published catalogue:

- Exactly one provider with the `host` role, listed last (PORTO-CORE-047), and
  reachable by a `url` or an `email` (PORTO-CORE-051).
  `with_one_host_last` keeps the first host the catalogue gives, from the
  first distributor among the contacts the Collection takes, moves it to the
  end, and makes any later host a `producer`, written as any other producer
  is.
- A Collection is a mirror where no producer has the host's name, as
  Portolan derives it from the providers (core.md § Source Provenance), and a
  mirror links to the web page of its original source (PORTO-CORE-053).
  `source_page` takes the first link of QGIS's Metadata ▸ Links that is a web
  page, the layer's or else the project's, and `source_page_link` writes it as
  a `via` link with the type `text/html`.
- At least one `producer` (PORTO-CORE-046): the project's author, where the
  project asks for it to be named, or a contact that is not the host.
- A producer, a host, a licence that is an SPDX identifier or comes with a
  link (PORTO-CORE-059), and a mirror's source page are things only the
  project can give. `portolan_gaps` says which the project lacks, for the
  QUAC page.
- Every Catalog and Collection of a Portolan catalogue lists Portolan's schema,
  `PORTOLAN_SCHEMA_URL`, in its `stac_extensions` (PORTO-CORE-006). An export
  lists it where `declares_portolan` says, and the QUAC page says so: not
  with a PMTiles copy, which Portolan wants a MapLibre style beside
  (PORTO-FMT-014, PORTO-FMT-015) and the export does not write one.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Optional

from .quac_server.generate.stac_catalogue import _LICENSE_ADDRESS as _WEB_ADDRESS, stac_license
from .quac_server.js_compat import js_trim
from .quac_server.model.qgs_project import LayerContact, MetadataLink

# The version of Portolan an export declares it meets.
PORTOLAN_SCHEMA_URL = 'https://schemas.portolan-sdi.org/portolan/v0.3.0/schema.json'

HOST_ROLE = 'host'
PRODUCER_ROLE = 'producer'
DISTRIBUTOR_ROLE = 'distributor'

# Where QGIS keeps what the page asks for: Project Properties and Layer Properties share the Metadata tabs.
CONTACT_PLACE = 'Metadata ▸ Contact'
LINKS_PLACE = 'Metadata ▸ Links'
AUTHOR_PLACE = 'Metadata ▸ Author'
# The QUAC page's tickbox that names the project's author as the producer, where the page shows these sentences.
PUBLISH_AUTHOR_PLACE = 'the box on this page that names the author as the producer'

# The media type of a web page, which a mirror's `via` link to its source carries.
WEB_PAGE_TYPE = 'text/html'
# What a link's Format says, in any case, where it has no MIME type, for a web page.
_WEB_PAGE_FORMATS = ('html', WEB_PAGE_TYPE)
LICENCE_PLACE = 'Layer Properties ▸ Metadata ▸ Access ▸ Licenses'

# How many layers a sentence names before it counts the rest.
_NAMED = 4


def with_one_host_last(providers: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """
    `providers` with one `host`, the first, listed last, and any later host a
    `producer` with its email as a `mailto:` url, as the catalogue writes a
    producer. A list with no host is returned as it is.
    """
    host: Optional[dict[str, Any]] = None
    others: list[dict[str, Any]] = []
    for provider in providers:
        if HOST_ROLE not in (provider.get('roles') or []):
            others.append(provider)
        elif host is None:
            host = provider
        else:
            producer = {key: value for key, value in provider.items() if key not in ('roles', 'email')}
            producer['roles'] = [PRODUCER_ROLE]
            if provider.get('email'):
                producer['url'] = f"mailto:{provider['email']}"
            others.append(producer)
    return [*others, host] if host is not None else others


def _name_key(name: Any) -> Optional[str]:
    """A provider's name as Portolan compares two: trimmed and in any case; None where it has none."""
    return name.strip().casefold() if isinstance(name, str) and name.strip() else None


def _is_mirror(producers: list[Any], hosts: list[Any]) -> bool:
    """Whether a Collection with these producers' and hosts' names is a mirror: one named host, some producer, and none with the host's name."""
    if not producers or len(hosts) != 1 or _name_key(hosts[0]) is None:
        return False
    return all(_name_key(producer) != _name_key(hosts[0]) for producer in producers)


def is_mirror(providers: list[dict[str, Any]]) -> bool:
    """
    Whether a Collection with these providers is a mirror, as Portolan
    derives it: "A catalog is official when its producer and host are the
    same organization; it is a mirror when they differ" (core.md § Source
    Provenance). So it is one with exactly one `host`, with a name, and at
    least one `producer`, none of them named as the host is, trimmed and in
    any case. A Collection with no host or no producer is neither.
    """
    producers = [provider.get('name') for provider in providers if PRODUCER_ROLE in (provider.get('roles') or [])]
    hosts = [provider.get('name') for provider in providers if HOST_ROLE in (provider.get('roles') or [])]
    return _is_mirror(producers, hosts)


def is_web_page(link: MetadataLink) -> bool:
    """
    Whether a link of QGIS's Metadata ▸ Links is a web page: its MIME type is
    `text/html`, or it has no MIME type and its Format is `HTML` or
    `text/html`, in any case; and its URL is an http or https address with no
    user name or password and no space.
    """
    mime_type = link.mime_type.split(';')[0].strip().lower()
    says_web_page = mime_type == WEB_PAGE_TYPE if mime_type else link.format.strip().lower() in _WEB_PAGE_FORMATS
    return says_web_page and _WEB_ADDRESS.match(link.url) is not None


def source_page(layer_links: list[MetadataLink], project_links: list[MetadataLink]) -> Optional[MetadataLink]:
    """The first of the layer's links that is a web page, or else the first of the project's; None where neither has one."""
    return next((link for link in layer_links if is_web_page(link)), None) or next((link for link in project_links if is_web_page(link)), None)


def source_page_link(page: MetadataLink) -> dict[str, Any]:
    """A mirror's `via` link to the web page of its source, titled with the link's Name where it has one."""
    link: dict[str, Any] = {'rel': 'via', 'href': page.url, 'type': WEB_PAGE_TYPE}
    if page.name:
        link['title'] = page.name
    return link


@dataclass
class LayerMetadata:
    """What the QUAC page reads of a layer's metadata: its name, its first licence that is not blank, and its own contacts and links."""

    name: str
    licence: Optional[str] = None
    contacts: list[LayerContact] = field(default_factory=list)
    links: list[MetadataLink] = field(default_factory=list)


def _named_contacts(contacts: list[LayerContact]) -> list[LayerContact]:
    """The contacts with a name or an organisation, the ones the catalogue reads."""
    return [contact for contact in contacts if contact.name or contact.organization]


def _host_of(contacts: list[LayerContact]) -> Optional[LayerContact]:
    """The first contact whose Role is `distributor`, whatever its case, as the catalogue takes it."""
    return next((contact for contact in contacts if contact.role.lower() == DISTRIBUTOR_ROLE), None)


def _named(names: list[str]) -> str:
    """`Trees`, `Trees and Kerbs`, `Trees, Kerbs and Parks`, or the first few and how many others."""
    if len(names) > _NAMED:
        rest = len(names) - _NAMED + 1
        names = [*names[:_NAMED - 1], f'{rest} other layers']
    return names[0] if len(names) == 1 else f"{', '.join(names[:-1])} and {names[-1]}"


def _contact_name(contact: LayerContact) -> str:
    """The name the catalogue gives a contact's provider: its organisation, or else its name."""
    return contact.organization or contact.name


def _is_mirror_of(author: str, contacts: list[LayerContact], host: LayerContact) -> bool:
    """
    Whether the catalogue makes a layer a mirror, from what it builds the
    providers of: the project's author and every contact but the host are
    producers, the host the first contact with the role distributor.
    """
    producers = [*([author] if author else []), *(_contact_name(contact) for contact in contacts if contact is not host)]
    return _is_mirror(producers, [_contact_name(host)])


def portolan_gaps(project_contacts: list[LayerContact], layers: list[LayerMetadata], author: str = '', project_links: Optional[list[MetadataLink]] = None) -> list[str]:
    """
    What the project's metadata lacks for Portolan, as sentences for the QUAC
    page's suggestions, each saying what it leaves people reusing the data
    without and what to do about it: a layer with no producer, neither
    `author` nor a contact, its own or else the project's, other than the
    host; a layer whose contacts have none with the role distributor; a
    distributor with no email; a layer whose licence is written as `other`
    with no link; and a mirror with no link to a web page, its own or the
    project's. Empty where it lacks none of them, or has no layer. `author`
    is the project's author where the project asks for it to be named, as
    the catalogue names it, and blank otherwise.
    """
    no_producer: list[str] = []
    no_host: list[str] = []
    no_email: dict[str, None] = {}
    no_link: list[str] = []
    no_source: list[str] = []
    author = js_trim(author)
    project_contacts = _named_contacts(project_contacts)
    for layer in layers:
        contacts = _named_contacts(layer.contacts) or project_contacts
        host = _host_of(contacts)
        if not author and all(contact is host for contact in contacts):
            no_producer.append(layer.name)
        if host is None:
            no_host.append(layer.name)
        else:
            if not host.email:
                no_email.setdefault(_contact_name(host), None)
            if _is_mirror_of(author, contacts, host) and source_page(layer.links, project_links or []) is None:
                no_source.append(layer.name)
        license_id, link, _text = stac_license(layer.licence)
        if license_id == 'other' and link is None:
            no_link.append(layer.name)
    gaps = []
    if no_producer:
        which = '' if len(no_producer) == len(layers) else f' for {_named(no_producer)}'
        gaps.append(
            f"No contact names who made the data{which}, so people using it can't tell where it comes from. "
            f'Add one with a role other than distributor, such as originator, under {CONTACT_PLACE} in Project Properties, or in Layer Properties for a layer with contacts of its own. '
            f'Or, where {AUTHOR_PLACE} in Project Properties names who made it, tick {PUBLISH_AUTHOR_PLACE}.'
        )
    if no_host:
        which = '' if len(no_host) == len(layers) else f' for {_named(no_host)}'
        gaps.append(
            f"No contact has the role distributor{which}, so people using the data can't tell who hosts it. "
            f'Add one, with an email, under {CONTACT_PLACE} in Project Properties, or in Layer Properties for a layer with contacts of its own.'
        )
    for name in no_email:
        gaps.append(f"{name}, the contact with the role distributor, has no email, so people using the data can't reach them. Add it under {CONTACT_PLACE}.")
    if no_link:
        which = 'any layer' if len(no_link) == len(layers) else _named(no_link)
        gaps.append(
            f"No licence link for {which}, so people can't tell how they may use the data. "
            f'Give the licence as an SPDX identifier, such as CC-BY-4.0, or as the web address of its text, under {LICENCE_PLACE}.'
        )
    if no_source:
        which = 'any layer' if len(no_source) == len(layers) else _named(no_source)
        gaps.append(
            f'No source page for {which}. The distributor is a different organisation from {"the author and " if author else ""}the other contacts, so the data reads as a copy: '
            f'link the web page of the original under {LINKS_PLACE} in Layer Properties or Project Properties, with the MIME type {WEB_PAGE_TYPE}.'
        )
    return gaps


def declares_portolan(exported: bool, geoparquet: bool, gaps: Optional[list[str]], *, pmtiles: bool) -> bool:
    """
    Whether a catalogue is declared a Portolan catalogue: an export, with
    GeoParquet ticked and written by this QGIS and no PMTiles copy, of a
    project whose metadata lacks nothing `portolan_gaps` names. None for
    `gaps` is metadata not read, which is not declared.
    """
    # Portolan needs a MapLibre style beside each PMTiles copy (PORTO-FMT-014,
    # PORTO-FMT-015), which the export does not write. #132 writes and lists
    # it, and waits on portolan-spec#317 (a QGIS style beside it fails
    # PTL-VIZ-005). If #317 allows both styles, finish #132 and drop the
    # `pmtiles` condition. If it does not, keep the condition until #132
    # settles which style a PMTiles copy carries.
    return exported and geoparquet and not pmtiles and gaps is not None and not gaps
