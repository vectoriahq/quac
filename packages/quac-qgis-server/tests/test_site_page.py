"""
The site's pages: the QGIS plugin's, `site/qgis/index.html`, which the
plugin's metadata names as its homepage, and the front page,
`site/index.html`. Each README section they link to is a heading in that
README, each file they name is in the site, and each image on the QGIS page
is the size its tag gives.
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
FRONT_PAGE = SITE / 'index.html'
README_ADDRESS = 'https://github.com/vectoriahq/quac/blob/main/packages/quac-qgis-server/README.md'
ROOT_README_ADDRESS = 'https://github.com/vectoriahq/quac'
PAGE_ADDRESS = 'https://vectoriahq.github.io/quac/qgis/'


def github_anchor(heading: str) -> str:
    """The anchor GitHub gives a Markdown heading: lower case, punctuation dropped, spaces as hyphens."""
    return re.sub(r'[^\w\- ]', '', heading.strip().lower()).replace(' ', '-')


def readme_anchors(readme: Path = PACKAGE / 'README.md') -> set[str]:
    text = readme.read_text(encoding='utf-8')
    text = re.sub(r'```.*?```', '', text, flags=re.DOTALL)
    return {github_anchor(match) for match in re.findall(r'^#{1,6} (.+)$', text, flags=re.MULTILINE)}


def local_file(page: Path, link: str) -> Path:
    """The file in the repository a link on `page` names, as the workflow publishes the site: site/ at the top, with assets/quac-mark.svg beside it."""
    path = urlsplit(link).path
    target = (page.parent / path).resolve()
    if target.name == 'quac-mark.svg' and target.parent == SITE:
        return REPOSITORY / 'assets' / 'quac-mark.svg'
    return target / 'index.html' if path.endswith('/') else target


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
        for page in (PAGE, FRONT_PAGE):
            for link in re.findall(r'(?:href|src)="([^"]+)"', page.read_text(encoding='utf-8')):
                if urlsplit(link).scheme or link.startswith('#'):
                    continue
                self.assertTrue(local_file(page, link).is_file(), f'{page.name}: {link}')

    def test_front_page_links_only_to_sections_the_root_readme_has(self) -> None:
        anchors = readme_anchors(REPOSITORY / 'README.md')
        links = re.findall(r'href="([^"]+)"', FRONT_PAGE.read_text(encoding='utf-8'))
        linked = [urlsplit(link).fragment for link in links if link.startswith(ROOT_README_ADDRESS + '#')]
        self.assertTrue(linked)
        self.assertEqual([anchor for anchor in linked if anchor not in anchors], [])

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
