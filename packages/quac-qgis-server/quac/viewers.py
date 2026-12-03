"""
The web apps the QUAC page offers to open the catalogue in, and the links
that open it there. Python's standard library only.

A viewer is a web app, so it opens the catalogue from the web, not from the
computer's disk: the page asks for the folder's web address
(`WEB_ADDRESS_KEY`), such as the bucket an export is uploaded to, and the
catalogue's address is the root document's name under it. The web server or
bucket must let other websites read the catalogue (CORS) for a viewer to
open it.

Before a viewer opens, the QUAC page asks for the catalogue as the viewer
would, from the viewer's own website (`viewer_check.py`, which only QGIS
Desktop imports), and `reach_problem` says from the answer why the viewer may
fail to open it: not found, not public, not readable by other websites (no
CORS), another error, or no answer.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Mapping, Optional
from urllib.parse import quote, urlsplit

# The folder's web address, saved in the project (`QgsProject.writeEntry`, scope `quac`).
WEB_ADDRESS_KEY = 'catalogue/web_address'
# The viewer last opened, saved in the user's QGIS settings (`QgsSettings`), not the project's.
LAST_VIEWER_SETTING = 'quac/viewer'
# What the plugin's README says a bucket needs for a viewer to read it: public reads and a CORS rule.
BUCKET_SETUP_ADDRESS = 'https://github.com/vectoriahq/quac/blob/main/packages/quac-qgis-server/README.md#setting-up-the-bucket'

# Why a viewer may fail to open the catalogue (`reach_problem`).
NOT_FOUND = 'not-found'
NOT_PUBLIC = 'not-public'
NO_CORS = 'no-cors'
FAILED = 'failed'
NO_ANSWER = 'no-answer'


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
    """A web app that opens a catalogue: its saved key, its name, the link that opens a catalogue's address in it, and its origin, the website it reads the catalogue from."""

    key: str
    name: str
    link: Callable[[str], str]
    origin: str


STAC_BROWSER = 'https://browser.moregeo.it'

VIEWERS = (
    Viewer('stac-browser', 'STAC Browser', stac_browser_link(STAC_BROWSER), STAC_BROWSER),
)


def find_viewer(key: str) -> Viewer:
    """The viewer saved as `key`, or the first where none is."""
    return next((viewer for viewer in VIEWERS if viewer.key == key), VIEWERS[0])


def catalogue_address(web_address: str, root_file_name: str) -> Optional[str]:
    """
    The catalogue's address on the web: `root_file_name`, the root
    document's path in the chosen folder joined by `/`, such as
    `Parks.stac.json` or an export's `Parks.stac/catalog.json`, under the
    folder at `web_address`, with or without a slash at its end. A
    `web_address` that ends in that path is the catalogue's address already.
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


@dataclass(frozen=True)
class ReachProblem:
    """
    Why a viewer may fail to open the catalogue: its `kind`, one of
    `NOT_FOUND`, `NOT_PUBLIC`, `NO_CORS`, `FAILED` and `NO_ANSWER`, a
    `headline` saying the viewer may fail, and `detail`, saying why and
    what to do.
    """

    kind: str
    headline: str
    detail: str

    @property
    def message(self) -> str:
        return f'{self.headline} {self.detail}'


def allows_origin(allowed: Optional[str], origin: str) -> bool:
    """Whether an answer's `Access-Control-Allow-Origin`, `allowed`, lets a page at `origin` read it, as a browser decides: `*`, or `origin` itself."""
    if allowed is None:
        return False
    value = allowed.strip()
    return value == '*' or value == origin


def reach_problem(address: str, viewer: Viewer, status: Optional[int], headers: Mapping[str, str], error: str = '') -> Optional[ReachProblem]:
    """
    Why `viewer` may fail to open the catalogue at `address`, from the answer
    to a request for it sent with the viewer's origin: its HTTP `status`, or
    None where none came, with `error` saying why, and its `headers`, by
    name in any case. None where the viewer can read it: an answer of 2xx
    whose `Access-Control-Allow-Origin` allows any origin or the viewer's.

    A 401 or 403 is a catalogue that is not public, or not there: a bucket
    that does not let anyone list it answers 403 for a file it does not hold.
    """
    headline = f'{viewer.name} may fail to open the catalogue.'
    if status is None:
        return ReachProblem(NO_ANSWER, headline, f'QUAC could not reach {address}{f" ({error})" if error else ""}. Check the web address and the connection.')
    if status in (404, 410):
        return ReachProblem(NOT_FOUND, headline, f'{address} was not found ({status}). Check the web address, and that the catalogue has been uploaded there.')
    if status in (401, 403):
        return ReachProblem(NOT_PUBLIC, headline, f'{address} is not public: the server refused it to anyone not signed in ({status}). Let anyone read the bucket or folder, and check that the catalogue has been uploaded there.')
    if not 200 <= status < 300:
        return ReachProblem(FAILED, headline, f'{address} answered {status}. Check the web address, and that the catalogue has been uploaded there.')
    allowed = next((value for name, value in headers.items() if name.lower() == 'access-control-allow-origin'), None)
    if allows_origin(allowed, viewer.origin):
        return None
    why = f'its answer allows only {allowed.strip()}' if allowed is not None and allowed.strip() else 'its answer has no Access-Control-Allow-Origin header'
    return ReachProblem(NO_CORS, headline, f"{address} doesn't let other websites read it (CORS): {why}. Give the bucket or web server a CORS rule that allows GET from any website.")
