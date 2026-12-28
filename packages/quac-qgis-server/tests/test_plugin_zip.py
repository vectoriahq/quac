"""The plugin's zip holds what the QGIS plugin repository's validation asks of an upload."""

from __future__ import annotations

import ast
import re
import tempfile
import unittest
import zipfile
from pathlib import Path

from build_plugin import build_zip, read_metadata

# The fields QGIS's PyQGIS Developer Cookbook marks required in metadata.txt.
REQUIRED = ('name', 'qgisMinimumVersion', 'description', 'about', 'version', 'author', 'email', 'repository')


class PluginZipTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._work = tempfile.TemporaryDirectory()
        cls.archive = build_zip(Path(cls._work.name))
        with zipfile.ZipFile(cls.archive) as zip_file:
            cls.names = zip_file.namelist()

    @classmethod
    def tearDownClass(cls) -> None:
        cls._work.cleanup()

    def test_is_named_for_the_version(self) -> None:
        self.assertEqual(self.archive.name, f"quac-{read_metadata()['version']}.zip")

    def test_holds_one_folder_with_a_name_the_repository_accepts(self) -> None:
        folders = {name.split('/')[0] for name in self.names}
        self.assertEqual(folders, {'quac'})
        self.assertRegex('quac', r'^[A-Za-z_-][A-Za-z0-9_-]*$')

    def test_holds_the_files_the_repository_requires_and_the_python_it_runs(self) -> None:
        for name in ('metadata.txt', '__init__.py', 'LICENSE', 'quac_server/__init__.py'):
            self.assertIn(f'quac/{name}', self.names)

    def test_holds_the_server_and_desktop_parts(self) -> None:
        for name in ('service.py', 'catalogue.py', 'access.py', 'qgis_inputs.py', 'desktop.py', 'publish.py', 'viewers.py', 'viewer_check.py', 'quac_server/model/stac_styles.py'):
            self.assertIn(f'quac/{name}', self.names)

    def test_holds_the_settings_page_logos_as_the_repository_keeps_them(self) -> None:
        # The QUAC page shows the QUAC mark and the Vectoria logo, light and dark, from the plugin's own copies of `assets/`.
        assets = Path(__file__).resolve().parents[3] / 'assets'
        with zipfile.ZipFile(self.archive) as zip_file:
            for name in ('quac-mark.svg', 'vectoria-logo.svg', 'vectoria-logo-dark.svg'):
                self.assertEqual(zip_file.read(f'quac/icons/{name}'), (assets / name).read_bytes(), name)

    def test_starts_in_qgis_server_and_in_qgis_desktop(self) -> None:
        source = (Path(__file__).resolve().parent.parent / 'quac' / '__init__.py').read_text(encoding='utf-8')
        self.assertRegex(source, r'def serverClassFactory\(')
        self.assertRegex(source, r'def classFactory\(')

    def test_metadata_states_qgis_4_support_by_its_maximum_version_alone(self) -> None:
        # The QGIS plugin repository reads QGIS 4 support from qgisMaximumVersion and flags supportsQt6 as deprecated.
        metadata = {key.lower(): value for key, value in read_metadata().items()}
        self.assertNotIn('supportsqt6', metadata)
        self.assertGreaterEqual(float(metadata['qgismaximumversion']), 4.99)

    def test_holds_no_scan_settings_file(self) -> None:
        # The QGIS plugin repository marks a version holding one of these files as a configured scan.
        for name in ('.bandit', '.secrets.baseline', '.flake8'):
            self.assertNotIn(f'quac/{name}', self.names)

    def test_skips_bandit_on_each_xml_etree_line_and_nowhere_else(self) -> None:
        # Without a `.bandit` file, each import of xml.etree (B405) and each parse with it (B314) carries its own skip.
        with zipfile.ZipFile(self.archive) as zip_file:
            for name in self.names:
                if not name.endswith('.py'):
                    continue
                for number, line in enumerate(zip_file.read(name).decode('utf-8').splitlines(), start=1):
                    where = f'{name}:{number}'
                    if re.match(r'\s*(from xml\.etree\b|import xml\.etree\b)', line):
                        self.assertTrue(line.endswith('# nosec B405'), where)
                    elif re.search(r'\bElementTree\.(fromstring|parse|XML|iterparse)\(', line):
                        self.assertTrue(line.endswith('# nosec B314'), where)
                    else:
                        self.assertNotIn('# nosec', line, where)

    def test_the_service_reports_the_version_in_metadata(self) -> None:
        service = (Path(__file__).resolve().parent.parent / 'quac' / 'service.py').read_text(encoding='utf-8')
        reported = re.search(r"def version\(self\) -> str:\s*return '([^']+)'", service)
        self.assertIsNotNone(reported)
        self.assertEqual(reported.group(1), read_metadata()['version'])

    def test_metadata_reads_as_the_plugin_manager_shows_it(self) -> None:
        # QGIS's Plugin Manager shows `description` in bold as the plugin's subheading, then `about`, then a
        # table of the other fields, ending with `changelog`. It reads the text as HTML, so a `<project>` vanishes.
        metadata = {key.lower(): value for key, value in read_metadata().items()}
        self.assertLessEqual(len(metadata['description']), 120, 'the description is one short line')
        self.assertLessEqual(len(metadata['about'].split()), 200, 'about is a few short paragraphs; the README holds the detail')
        self.assertEqual([key for key, value in metadata.items() if '<' in value or '>' in value], [], 'no field holds an angle bracket')
        self.assertTrue(metadata.get('changelog', '').startswith(f"{metadata['version']} ("), 'the changelog starts with this version')
        changelog = metadata['changelog']
        self.assertLessEqual(len(re.findall(r'^\d+\.\d+\.\d+ \(', changelog, re.MULTILINE)), 3, 'the changelog holds the last three versions')
        self.assertTrue(changelog.rstrip().endswith('Earlier versions: https://github.com/vectoriahq/quac/releases'), 'the changelog ends with where the earlier versions are')

    def test_every_python_file_parses(self) -> None:
        # No other test here loads the files that import QGIS, such as desktop.py and algorithm.py.
        with zipfile.ZipFile(self.archive) as zip_file:
            for name in self.names:
                if name.endswith('.py'):
                    with self.subTest(name):
                        ast.parse(zip_file.read(name), name)

    def test_holds_no_compiled_python(self) -> None:
        self.assertEqual([name for name in self.names if re.search(r'__pycache__|\.pyc$', name)], [])

    def test_metadata_has_every_required_field_and_its_icon(self) -> None:
        metadata = {key.lower(): value for key, value in read_metadata().items()}
        self.assertEqual([field for field in REQUIRED if not metadata.get(field.lower())], [])
        self.assertIn(f"quac/{metadata['icon']}", self.names)


if __name__ == '__main__':
    unittest.main()
