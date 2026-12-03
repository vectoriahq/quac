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
- A host, and a licence that is an SPDX identifier or comes with a link
  (PORTO-CORE-059), are things only the project can give. `portolan_gaps`
  says which the project lacks, for the QUAC page.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Optional

from .quac_server.generate.stac_catalogue import stac_license
from .quac_server.model.qgs_project import LayerContact

HOST_ROLE = 'host'
PRODUCER_ROLE = 'producer'
DISTRIBUTOR_ROLE = 'distributor'

# Where QGIS keeps what the page asks for: Project Properties and Layer Properties share the Metadata tabs.
CONTACT_PLACE = 'Metadata ▸ Contact'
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


@dataclass
class LayerMetadata:
    """What the QUAC page reads of a layer's metadata: its name, its first licence that is not blank, and its own contacts."""

    name: str
    licence: Optional[str] = None
    contacts: list[LayerContact] = field(default_factory=list)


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


def portolan_gaps(project_contacts: list[LayerContact], layers: list[LayerMetadata]) -> list[str]:
    """
    What the project's metadata lacks for Portolan, as sentences for the QUAC
    page, each saying what to do about it: a layer whose contacts, its own or
    else the project's, have none with the role distributor; a distributor
    with no email; and a layer whose licence is written as `other` with no
    link. Empty where it lacks none of them, or has no layer.
    """
    no_host: list[str] = []
    no_email: dict[str, None] = {}
    no_link: list[str] = []
    project_contacts = _named_contacts(project_contacts)
    for layer in layers:
        host = _host_of(_named_contacts(layer.contacts) or project_contacts)
        if host is None:
            no_host.append(layer.name)
        elif not host.email:
            no_email.setdefault(host.organization or host.name, None)
        license_id, link = stac_license(layer.licence)
        if license_id == 'other' and link is None:
            no_link.append(layer.name)
    gaps = []
    if no_host:
        which = '' if len(no_host) == len(layers) else f' for {_named(no_host)}'
        gaps.append(
            f'No contact has the role distributor{which}. Portolan needs one, with an email, for whoever hosts the data. '
            f'Add it under {CONTACT_PLACE} in Project Properties, or in Layer Properties for a layer with contacts of its own.'
        )
    for name in no_email:
        gaps.append(f'{name}, the contact with the role distributor, has no email. Portolan needs one to reach whoever hosts the data. Add it under {CONTACT_PLACE}.')
    if no_link:
        which = 'any layer' if len(no_link) == len(layers) else _named(no_link)
        gaps.append(
            f'No licence link for {which}. Portolan needs a licence as an SPDX identifier, such as CC-BY-4.0, or as the web address of its text. '
            f'Give it under {LICENCE_PLACE}.'
        )
    return gaps
