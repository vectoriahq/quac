"""
The SPDX licence identifiers the Python bundles (`quac_server/util/spdx_license_ids.py`)
are the ones the JavaScript bundles (`packages/quac/src/util/spdxLicenseIds.ts`),
from the same version of the SPDX License List.
"""

from __future__ import annotations

import re
import unittest

from quac_server.util.spdx_license_ids import SPDX_LICENSE_IDS, SPDX_LICENSE_LIST_VERSION

from .declared import QUAC_PACKAGE

JAVASCRIPT = QUAC_PACKAGE / 'src' / 'util' / 'spdxLicenseIds.ts'


class SpdxLicenseIdsMatchTheJavaScript(unittest.TestCase):
    def test_the_same_list(self) -> None:
        text = JAVASCRIPT.read_text(encoding='utf-8')
        version = re.search(r"SPDX_LICENSE_LIST_VERSION = '([^']+)'", text)
        assert version is not None
        self.assertEqual(SPDX_LICENSE_LIST_VERSION, version.group(1))
        listed = text[text.index('SPDX_LICENSE_IDS'):]
        self.assertEqual(list(SPDX_LICENSE_IDS), re.findall(r"'([^']+)'", listed))

    def test_each_identifier_once_whatever_its_case(self) -> None:
        self.assertEqual(len({spdx_id.lower() for spdx_id in SPDX_LICENSE_IDS}), len(SPDX_LICENSE_IDS))
