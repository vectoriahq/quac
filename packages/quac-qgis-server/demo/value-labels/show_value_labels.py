"""
Shows what a web map that reads a QGIS Server layer over WFS learns from the
QUAC catalogue that GetProjectSettings does not tell it, and what that gives
it for the layer's features.

It prints in Markdown, for each layer with a Value Map or Value Relation
field, what GetProjectSettings says of the layer's fields, as its XML gives
it, and the layer's Collection in the catalogue, cut down to its display
field and columns. Then two tables:

- For each field with a Value Map or a Value Relation, what GetProjectSettings
  says (the widget's name, `editType="ValueMap"` or `"ValueRelation"`) beside
  what the catalogue says (the column's `quac:values` list, or the lookup its
  `quac:value_relation` names), and each layer's display field as each gives
  it.
- For each feature WFS GetFeature gives, each such field's stored value and
  the label read through the catalogue: from `quac:values`, or from the
  lookup layer read over WFS. Where that label is not the one WMS
  GetFeatureInfo gives for the same feature, the cell gives both.

`python3 show_value_labels.py <server> <MAP>` asks the QGIS Server at
`<server>/ows/` for the project `<MAP>`, and exits with 1 where a label read
through the catalogue differs from GetFeatureInfo's, including where the
catalogue gives no list. The server needs the QUAC plugin. It uses Python's
standard library only.
"""

from __future__ import annotations

import json
import sys
import urllib.parse
import urllib.request
from typing import Any, Optional
from xml.etree import ElementTree
from xml.sax.saxutils import escape

CODED_WIDGETS = ('ValueMap', 'ValueRelation')
NO_LIST = '— (no list)'


def ask(server: str, project: str, **params: str) -> bytes:
    query = urllib.parse.urlencode({'MAP': project, **params})
    with urllib.request.urlopen(f'{server.rstrip("/")}/ows/?{query}', timeout=60) as answer:
        return answer.read()


def local(element: ElementTree.Element) -> str:
    return element.tag.rsplit('}', 1)[-1]


def as_text(value: Any) -> str:
    """A stored value as the text QGIS compares it with: a blank for null, and a whole number without a decimal point."""
    if value is None:
        return ''
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value)


def label_of(value: Any, labels: Optional[dict[str, str]]) -> str:
    """The label for a stored value, the value in brackets where the labels hold none, as QGIS shows it, or a dash with no labels."""
    if labels is None:
        return NO_LIST
    text = as_text(value)
    return labels.get(text, f'({text})')


def coded_layers(server: str, project: str) -> dict[str, dict[str, Any]]:
    """Each WMS layer with a Value Map or Value Relation field, from GetProjectSettings: its display field, and each such field's alias and widget by its name."""
    root = ElementTree.fromstring(ask(server, project, SERVICE='WMS', REQUEST='GetProjectSettings'))
    layers: dict[str, dict[str, Any]] = {}
    for layer in root.iter():
        if local(layer) != 'Layer':
            continue
        name = next((child.text for child in layer if local(child) == 'Name'), None)
        coded = {
            attribute.get('name', ''): {'alias': attribute.get('alias') or attribute.get('name', ''), 'widget': attribute.get('editType')}
            for block in layer if local(block) == 'Attributes'
            for attribute in block
            if local(attribute) == 'Attribute' and attribute.get('editType') in CODED_WIDGETS
        }
        if name and coded:
            layers[name] = {'display_field': layer.get('displayField'), 'coded': coded, 'element': layer}
    return layers


def collections_of(catalog: dict[str, Any]) -> list[dict[str, Any]]:
    found = list(catalog.get('collections', []))
    for child in catalog.get('catalogs', []):
        found.extend(collections_of(child))
    return found


def wfs_features(server: str, project: str, type_name: str) -> dict[str, dict[str, Any]]:
    """Each feature's properties from WFS GetFeature as GeoJSON, by the feature id QGIS gives it."""
    answer = json.loads(ask(server, project, SERVICE='WFS', VERSION='1.1.0', REQUEST='GetFeature', TYPENAME=type_name, OUTPUTFORMAT='GeoJSON'))
    return {str(feature['id']).rsplit('.', 1)[-1]: feature['properties'] for feature in answer['features']}


def feature_info(server: str, project: str, wms_name: str, key_field: str, bbox: list[float]) -> dict[str, dict[str, str]]:
    """Each feature's attributes from WMS GetFeatureInfo, by its feature id, keyed by the name GetFeatureInfo gives them: the alias where there is one."""
    west, south, east, north = bbox
    answer = ask(
        server, project, SERVICE='WMS', VERSION='1.3.0', REQUEST='GetFeatureInfo', LAYERS=wms_name, QUERY_LAYERS=wms_name,
        CRS='EPSG:4326', BBOX=f'{south},{west},{north},{east}', WIDTH='100', HEIGHT='100', INFO_FORMAT='text/xml',
        FEATURE_COUNT='1000', FILTER=f'{wms_name}:"{key_field}" IS NOT NULL',
    )
    root = ElementTree.fromstring(answer)
    return {
        feature.get('id', ''): {attribute.get('name', ''): attribute.get('value', '') for attribute in feature.iter('Attribute')}
        for feature in root.iter('Feature')
    }


def labels_for(column: dict[str, Any], by_id: dict[str, dict[str, Any]], server: str, project: str) -> Optional[dict[str, str]]:
    """
    A column's labels by stored value: from `quac:values`, or from the lookup
    layer `quac:value_relation` names, read over WFS. None where the
    catalogue gives neither, or the lookup is not published for WFS.
    """
    values = column.get('quac:values')
    if values:
        return {as_text(entry['value']): entry['label'] for entry in values}
    relation = column.get('quac:value_relation')
    lookup = by_id.get(relation['collection']) if relation else None
    type_name = lookup.get('quac:qgis_server_wfs_type_name') if lookup else None
    if not relation or not type_name:
        return None
    records = wfs_features(server, project, type_name).values()
    return {as_text(record.get(relation['key'])): as_text(record.get(relation['value'])) for record in records}


def tag(element: ElementTree.Element, close: str = '>') -> str:
    """An element's start tag as the server wrote it, without its namespace."""
    attributes = ''.join(f' {name}="{escape(value, {chr(34): "&quot;"})}"' for name, value in element.attrib.items())
    return f'<{local(element)}{attributes}{close}'


def settings_excerpt(layer: ElementTree.Element) -> list[str]:
    """A layer in GetProjectSettings, cut down to its start tag, its name and its fields."""
    lines = ['```xml', tag(layer)]
    for child in layer:
        if local(child) == 'Name':
            lines.append(f'  <Name>{child.text}</Name>')
        elif local(child) == 'Attributes':
            lines.append('  <Attributes>')
            lines.extend(f'    {tag(attribute, "/>")}' for attribute in child if local(attribute) == 'Attribute')
            lines.append('  </Attributes>')
    lines.extend(['  <!-- the layer\'s other elements left out -->', '</Layer>', '```'])
    return lines


def catalogue_excerpt(collection: dict[str, Any]) -> list[str]:
    """A Collection in the catalogue, cut down to its id, its display field and its columns, a column to a line."""
    columns = collection.get('table:columns', [])
    return [
        '```json',
        '{',
        f'  "id": {json.dumps(collection["id"], ensure_ascii=False)},',
        f'  "quac:display_field": {json.dumps(collection.get("quac:display_field"), ensure_ascii=False)},',
        '  "table:columns": [',
        *(f'    {json.dumps(column, ensure_ascii=False)}' + (',' if index < len(columns) - 1 else '') for index, column in enumerate(columns)),
        '  ]',
        '}',
        '```',
    ]


def described(column: Optional[dict[str, Any]]) -> str:
    """What the catalogue says of a column's labels, for a table cell."""
    if column is None:
        return '— (not in the catalogue)'
    values = column.get('quac:values')
    if values:
        return '`quac:values`: ' + ', '.join(f'`{json.dumps(entry["value"])}` {entry["label"]}' for entry in values)
    relation = column.get('quac:value_relation')
    if relation:
        return f'`quac:value_relation`: stores `{relation["key"]}` and shows `{relation["value"]}` from the layer {relation["collection"]}'
    return '— (nothing)'


def settings_table(layers: dict[str, dict[str, Any]], by_id: dict[str, dict[str, Any]]) -> list[str]:
    """For each coded field, what GetProjectSettings says beside what the catalogue says, and each layer's display field as each gives it."""
    rows = ['| Layer | Field | GetProjectSettings | QUAC catalogue |', '|---|---|---|---|']
    for wms_name, settings in layers.items():
        collection = by_id.get(wms_name, {})
        columns = {column['name']: column for column in collection.get('table:columns', [])}
        for name, field in settings['coded'].items():
            rows.append(f'| {wms_name} | `{name}` | `editType="{field["widget"]}"` | {described(columns.get(name) if collection else None)} |')
        display = collection.get('quac:display_field')
        rows.append(
            f'| {wms_name} | display field | `{settings["display_field"]}` | '
            + (f'`quac:display_field`: `{display}`' if display else '—')
            + ' |'
        )
    return rows


def main(server: str, project: str) -> int:
    catalogue = json.loads(ask(server, project, SERVICE='QUAC', REQUEST='GetCatalogue'))
    by_id = {collection['id']: collection for collection in collections_of(catalogue)}
    layers = coded_layers(server, project)
    for wms_name, settings in layers.items():
        print(f'What GetProjectSettings says of {wms_name}:')
        print()
        print('\n'.join(settings_excerpt(settings['element'])))
        print()
        if wms_name in by_id:
            print('What the catalogue says of it:')
            print()
            print('\n'.join(catalogue_excerpt(by_id[wms_name])))
            print()
    print('\n'.join(settings_table(layers, by_id)))
    differences = 0
    for wms_name, settings in layers.items():
        collection = by_id.get(wms_name)
        type_name = collection.get('quac:qgis_server_wfs_type_name') if collection else None
        print()
        if not collection or not type_name:
            print(f'{wms_name} is not published for WFS, so its features are not shown.')
            continue
        columns = {column['name']: column for column in collection.get('table:columns', [])}
        key_field = collection.get('quac:display_field') or next(iter(columns))
        labels = {name: labels_for(columns.get(name, {}), by_id, server, project) for name in settings['coded']}
        from_wfs = wfs_features(server, project, type_name)
        from_wms = feature_info(server, project, wms_name, key_field, collection['extent']['spatial']['bbox'][0])
        print(f'{wms_name} over WFS, each stored value and the label read through the catalogue:')
        print()
        print('| Feature | ' + ' | '.join(field['alias'] for field in settings['coded'].values()) + ' |')
        print('|---|' + '---|' * len(settings['coded']))
        for feature_id, properties in sorted(from_wfs.items()):
            cells = []
            for name, field in settings['coded'].items():
                stored = properties.get(name)
                shown = from_wms.get(feature_id, {}).get(field['alias'], '—')
                read = label_of(stored, labels[name])
                cell = f'`{json.dumps(stored)}` → {read}'
                if read != shown:
                    differences += 1
                    cell += f' (GetFeatureInfo: {shown})'
                cells.append(cell)
            print(f'| {properties.get(key_field, feature_id)} | ' + ' | '.join(cells) + ' |')
    print()
    if differences:
        print(f'{differences} label(s) read through the catalogue differ from the ones WMS GetFeatureInfo gives.')
        return 1
    print('Each label read through the catalogue is the one WMS GetFeatureInfo gives for the same feature.')
    return 0


if __name__ == '__main__':
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    sys.stdout.reconfigure(encoding='utf-8')
    sys.exit(main(sys.argv[1], sys.argv[2]))
