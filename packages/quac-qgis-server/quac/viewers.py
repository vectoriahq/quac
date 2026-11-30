"""
The web apps the QUAC page offers to open the catalogue in, and the links
that open it there. Python's standard library only.

A viewer is a web app, so it opens the catalogue from the web, not from the
computer's disk: the page asks for the folder's web address
(`WEB_ADDRESS_KEY`), such as the bucket an export is uploaded to, and the
catalogue's address is the root document's name under it. The web server or
bucket must let other websites read the catalogue (CORS) for a viewer to
open it.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Optional
from urllib.parse import quote, urlsplit

# The folder's web address, saved in the project (`QgsProject.writeEntry`, scope `quac`).
WEB_ADDRESS_KEY = 'catalogue/web_address'
# The viewer last opened, saved in the user's QGIS settings (`QgsSettings`), not the project's.
LAST_VIEWER_SETTING = 'quac/viewer'


def stac_browser_link(app: str) -> Callable[[str], str]:
    """
    The link that opens a catalogue in the STAC Browser at `app`: its
    address under `/external/`, without `https://`, the way STAC Browser
    writes the path to a catalogue it was not built for
    (`toBrowserPath`, in history mode). Any other scheme is kept, as
    `http:/`.
    """
    def link(address: str) -> str:
        parts = urlsplit(address)
        path = ['external']
        if parts.scheme != 'https':
            path.append(f'{parts.scheme}:')
        path.append(parts.netloc)
        path.append(parts.path.lstrip('/'))
        query = f'?{parts.query}' if parts.query else ''
        return f"{app.rstrip('/')}/{'/'.join(path)}{query}"
    return link


@dataclass(frozen=True)
class Viewer:
    key: str
    name: str
    link: Callable[[str], str]


VIEWERS = (
    Viewer('stac-browser', 'STAC Browser', stac_browser_link('https://browser.moregeo.it')),
)


def find_viewer(key: str) -> Viewer:
    """The viewer saved as `key`, or the first where none is."""
    return next((viewer for viewer in VIEWERS if viewer.key == key), VIEWERS[0])


def catalogue_address(web_address: str, root_file_name: str) -> Optional[str]:
    """
    The catalogue's address on the web: `root_file_name` in the folder at
    `web_address`, with or without a slash at its end. A `web_address`
    that ends in the root's own name is the catalogue's address already.
    None for anything but an http or https address with a host.
    """
    address = web_address.strip()
    parts = urlsplit(address)
    if parts.scheme not in ('http', 'https') or not parts.netloc or parts.query or parts.fragment:
        return None
    name = quote(root_file_name)
    if parts.path.endswith(f'/{name}') or parts.path.endswith(f'/{root_file_name}'):
        return address
    return f"{address.rstrip('/')}/{name}"
