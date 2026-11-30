"""
Draws the QUAC page of Project Properties for the site's QGIS page, from the
demo's made-up street-trees project. Needs QGIS's Python, so it is run by
hand when the page changes, not by the site's workflow:

    QT_QPA_PLATFORM=offscreen python3 site/qgis/draw_screenshots.py <work folder>

It copies `site/demo/` into `<work folder>/Street trees/`, whose path the
drawings show in Folder, writes the project's catalogue there, and saves
`settings-link.webp` and `settings-export.webp` beside this script, at
twice their size in pixels. Inter stands in for Segoe UI, the font QGIS uses on
Windows.
"""

from __future__ import annotations

import os
import shutil
import sys
import tempfile
from pathlib import Path

os.environ.setdefault('QT_SCALE_FACTOR', '2')

HERE = Path(__file__).resolve().parent
REPOSITORY = HERE.parent.parent
WIDTH = 640
WEB_ADDRESS = 'https://maps.example.test/street-trees'
EXPORT_WEB_ADDRESS = 'https://street-trees-catalogue.s3.amazonaws.com'


def main(work: Path) -> None:
    from qgis.core import QgsApplication, QgsProject
    from qgis.PyQt.QtGui import QFont

    app = QgsApplication([], True)
    app.initQgis()
    app.setFont(QFont('Inter', 9))

    plugins = Path(tempfile.mkdtemp())
    sys.path.insert(0, str(REPOSITORY / 'packages' / 'quac-qgis-server'))
    from build_plugin import lay_out_plugin

    lay_out_plugin(REPOSITORY / 'packages' / 'quac-qgis-server' / 'quac', plugins)
    sys.path.insert(0, str(plugins))
    from quac.desktop import SettingsPage, write_as_set

    home = work / 'Street trees'
    if home.exists():
        shutil.rmtree(home)
    shutil.copytree(REPOSITORY / 'site' / 'demo', home, ignore=shutil.ignore_patterns('catalog.json', 'catalogue.json', 'collections', 'README.md'))
    project = QgsProject.instance()
    if not project.read(str(home / 'street-trees.qgs')):
        sys.exit('QGIS could not read the demo project.')
    project.writeEntry('quac', 'catalogue/mode', 'link')
    project.writeEntry('quac', 'catalogue/write_on_save', True)
    project.writeEntry('quac', 'catalogue/folder', '')
    project.writeEntry('quac', 'catalogue/web_address', WEB_ADDRESS)
    write_as_set(project)

    def draw(page, name: str) -> None:
        page.resize(WIDTH, max(page.heightForWidth(WIDTH), page.minimumSizeHint().height()))
        page.show()
        app.processEvents()
        page.web_address.setCursorPosition(0)
        app.processEvents()
        target = HERE / name
        if not page.grab().save(str(target), 'webp', 86):
            sys.exit(f'{target} could not be saved.')
        print(target)
        page.close()

    draw(SettingsPage(None), 'settings-link.webp')

    project.writeEntry('quac', 'catalogue/mode', 'export')
    project.writeEntry('quac', 'catalogue/formats', ['geoparquet', 'pmtiles'])
    project.writeEntry('quac', 'upload/enabled', True)
    project.writeEntry('quac', 'upload/bucket', 'street-trees-catalogue')
    project.writeEntry('quac', 'upload/folder', '')
    project.writeEntry('quac', 'catalogue/web_address', EXPORT_WEB_ADDRESS)
    draw(SettingsPage(None), 'settings-export.webp')

    app.exitQgis()


if __name__ == '__main__':
    if len(sys.argv) != 2:
        sys.exit('Usage: python3 site/qgis/draw_screenshots.py <work folder>')
    main(Path(sys.argv[1]).resolve())
