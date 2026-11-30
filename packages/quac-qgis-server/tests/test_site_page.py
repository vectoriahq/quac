"""
The site's page for the QGIS plugin, `site/qgis/index.html`, which the plugin's
metadata names as its homepage: each section of this README it links to is a
heading here, each file it names is in the site, and each image is the size
its tag gives.
"""

from __future__ import annotations

import re
import struct
import unittest
from pathlib import Path
from urllib.parse import urlsplit

from build_plugin import read_metadata

PACKAGE = Path(__file__).resolve().parent.parent
REPOSITORY = PACKAGE.parent.parent
SITE = REPOSITORY / 'site'
PAGE = SITE / 'qgis' / 'index.html'
README_ADDRESS = 'https://github.com/vectoriahq/quac/blob/main/packages/quac-qgis-server/README.md'
PAGE_ADDRESS = 'https://vectoriahq.github.io/quac/qgis/'


def github_anchor(heading: str) -> str:
    """The anchor GitHub gives a Markdown heading: lower case, punctuation dropped, spaces as hyphens."""
    return re.sub(r'[^\w\- ]', '', heading.strip().lower()).replace(' ', '-')


def readme_anchors() -> set[str]:
    text = (PACKAGE / 'README.md').read_text(encoding='utf-8')
    text = re.sub(r'```.*?```', '', text, flags=re.DOTALL)
    return {github_anchor(match) for match in re.findall(r'^#{1,6} (.+)$', text, flags=re.MULTILINE)}


def webp_size(path: Path) -> tuple[int, int]:
    """A WebP image's width and height, from its VP8, VP8L or VP8X header."""
    data = path.read_bytes()[:30]
    kind = data[12:16]
    if kind == b'VP8 ':
        width, height = struct.unpack('<HH', data[26:30])
        return width & 0x3FFF, height & 0x3FFF
    if kind == b'VP8L':
        bits = int.from_bytes(data[21:25], 'little')
        return (bits & 0x3FFF) + 1, ((bits >> 14) & 0x3FFF) + 1
    if kind == b'VP8X':
        return int.from_bytes(data[24:27], 'little') + 1, int.from_bytes(data[27:30], 'little') + 1
    raise ValueError(f'{path.name} is not a WebP image')


class SitePageTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.html = PAGE.read_text(encoding='utf-8')
        cls.links = re.findall(r'(?:href|src)="([^"]+)"', cls.html)

    def test_is_the_plugin_s_homepage(self) -> None:
        self.assertEqual(read_metadata()['homepage'], PAGE_ADDRESS)

    def test_links_only_to_sections_the_readme_has(self) -> None:
        anchors = readme_anchors()
        linked = [urlsplit(link).fragment for link in self.links if link.startswith(README_ADDRESS + '#')]
        self.assertTrue(linked)
        self.assertEqual([anchor for anchor in linked if anchor not in anchors], [])

    def test_names_only_files_the_site_publishes(self) -> None:
        # The workflow publishes site/qgis/ as qgis/, site/demo/ as demo/, and assets/quac-mark.svg at the top.
        for link in self.links:
            if urlsplit(link).scheme or link.startswith('#'):
                continue
            path = urlsplit(link).path
            if path == '../quac-mark.svg':
                target = REPOSITORY / 'assets' / 'quac-mark.svg'
            elif path == '../':
                target = SITE / 'index.html'
            else:
                target = (PAGE.parent / path).resolve()
            self.assertTrue(target.is_file(), link)

    def test_gives_each_image_its_size(self) -> None:
        for tag in re.findall(r'<img [^>]+>', self.html):
            source = re.search(r'src="([^"]+)"', tag).group(1)
            if not source.endswith('.webp'):
                continue
            width, height = int(re.search(r'width="(\d+)"', tag).group(1)), int(re.search(r'height="(\d+)"', tag).group(1))
            self.assertEqual(webp_size(PAGE.parent / source), (width, height), source)
            self.assertIn('alt="', tag)


if __name__ == '__main__':
    unittest.main()
