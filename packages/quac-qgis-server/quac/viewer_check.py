"""
Asks for the catalogue as a viewer would, before the QUAC page opens it there:
a GET of its address sent with the viewer's origin in an `Origin` header,
as a browser sends it for a page on the viewer's website. Only QGIS Desktop
imports this module; `viewers.reach_problem` says from the answer why the
viewer may fail to open the catalogue.

The request goes through `QgsNetworkAccessManager`, so QGIS's proxy and SSL
settings apply, without credentials, since a viewer reads the catalogue as
anyone, and without the cache, so the answer is the server's own. It follows a
redirect as a browser does, but not from https to http. It waits on the main
thread's event loop, so QGIS stays responsive, and gives up after
`TIMEOUT_MS`.
"""

from __future__ import annotations

from typing import Any, Callable, Optional

from qgis.core import QgsNetworkAccessManager
from qgis.PyQt.QtCore import QTimer, QUrl
from qgis.PyQt.QtNetwork import QNetworkReply, QNetworkRequest

TIMEOUT_MS = 5000

# Called with the answer's HTTP status, or None where none came, its headers by name, and why none came.
Done = Callable[[Optional[int], dict[str, str], str], None]


class CatalogueCheck:
    """
    One request for the catalogue at `address`, sent with `origin`; `done`
    runs on the main thread once the answer comes, the request fails or
    `timeout_ms` passes.
    """

    def __init__(self, address: str, origin: str, done: Done, timeout_ms: int = TIMEOUT_MS) -> None:
        self.done = done
        self.timeout_ms = timeout_ms
        self.timed_out = False
        request = QNetworkRequest(QUrl(address))
        request.setRawHeader(b'Origin', origin.encode('ascii'))
        request.setAttribute(QNetworkRequest.Attribute.CacheLoadControlAttribute, QNetworkRequest.CacheLoadControl.AlwaysNetwork)
        request.setAttribute(QNetworkRequest.Attribute.CacheSaveControlAttribute, False)
        request.setAttribute(QNetworkRequest.Attribute.RedirectPolicyAttribute, QNetworkRequest.RedirectPolicy.NoLessSafeRedirectPolicy)
        self.reply: Any = QgsNetworkAccessManager.instance().get(request)
        self.timer = QTimer()
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self._time_out)
        self.reply.finished.connect(self._finished)
        self.timer.start(timeout_ms)

    def cancel(self) -> None:
        """Stops waiting; `done` is not called."""
        self.done = lambda *_answer: None
        self.timer.stop()
        self.reply.abort()

    def _time_out(self) -> None:
        self.timed_out = True
        self.reply.abort()

    def _finished(self) -> None:
        self.timer.stop()
        reply = self.reply
        status = reply.attribute(QNetworkRequest.Attribute.HttpStatusCodeAttribute)
        headers = {bytes(name).decode('latin-1'): bytes(value).decode('latin-1') for name, value in reply.rawHeaderPairs()}
        error = ''
        if status is None:
            if self.timed_out:
                error = f'no answer in {self.timeout_ms // 1000} seconds'
            elif reply.error() != QNetworkReply.NetworkError.NoError:
                error = reply.errorString()
        reply.deleteLater()
        self.done(int(status) if status is not None else None, headers, error)
