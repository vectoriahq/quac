"""Mirrors `packages/quac/src/parse/parseProjectVariables.ts`.

The project's own variables (Project Properties > Variables), by name. QGIS
saves them as two parallel lists, `<Variables><variableNames>` and
`<Variables><variableValues>` (`QgsProject::setCustomVariables`), and reads
none when the two differ in length, as this does.
"""

from __future__ import annotations

from xml.etree.ElementTree import Element  # nosec B405

from .project_properties import property_list, read_property_block


def parse_project_variables(qgis_root: Element) -> dict[str, str]:
    block = read_property_block(qgis_root, 'Variables')
    if block is None:
        return {}
    names = property_list(block, 'variableNames')
    values = property_list(block, 'variableValues')
    if len(names) != len(values):
        return {}
    return dict(zip(names, values))
