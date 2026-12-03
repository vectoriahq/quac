"""
The README.md and AGENTS.md an export writes beside each Catalog and
Collection, as Portolan asks (core.md § Catalogs, § AGENTS.md and
§ README.md): each a link from its document, `rel: "describedby"` for the
README (PORTO-CORE-062) and `rel: "agents"` for AGENTS.md (PORTO-CORE-061),
with the `text/markdown` media type and the file's size and checksum, in the
document's own folder (PORTO-CORE-005).

Both are written from the documents as the export writes them, and from the
project's layers, and from nothing else, so the same export writes the same
bytes and an unchanged export uploads nothing.

- A README is for a person who knows the data. It holds a title, the
  description, the licence and where the data comes from (PORTO-CORE-063).
  A Collection's also holds what the layer holds, its row count, each copy's
  file, format and coordinate system, and its fields with their aliases and
  comments. A Catalog's lists its layers and groups.
- A Collection whose `quac:related_to` names a parent, a table of related
  records among them, gives the fields each relation joins by, and, where
  both layers' data are files of the export, a DuckDB query joining the two
  files by their paths from the README's folder (PORTO-FMT-038). The
  parent's README names the layers whose records relate to it.
- An AGENTS.md is for an automated reader: which file holds the data and a
  query reading it, the geometry column, the coordinate system, the key, the
  joins and the fields that hold coded values. It leaves out what
  `collection.json` already says plainly, such as the extent.

This module has no QGIS module, so its tests run anywhere.
"""

from __future__ import annotations

import hashlib
import posixpath
import re
from typing import Any, Callable, Optional
from urllib.parse import unquote

from .quac_server.model.qgs_project import LayerEntry
from .quac_server.model.stac_size_and_count import FILE_EXTENSION, FILE_SIZE_FIELD, TABLE_ROW_COUNT_FIELD

README_FILE_NAME = 'README.md'
AGENTS_FILE_NAME = 'AGENTS.md'
MARKDOWN_MEDIA_TYPE = 'text/markdown'
README_REL = 'describedby'
AGENTS_REL = 'agents'

_FILE_CHECKSUM_FIELD = 'file:checksum'

# The roles of a copy's asset, as `publish._place_copy` gives them.
_COPY_ROLES = ('data', 'visual', 'table')

# Each copy's format by its media type, as a person names it.
_FORMAT_NAMES = {
    'application/vnd.apache.parquet': 'Parquet',
    'application/vnd.flatgeobuf': 'FlatGeobuf',
    'application/geopackage+sqlite3': 'GeoPackage',
    'application/geo+json': 'GeoJSON',
    'text/csv': 'CSV',
    'application/vnd.pmtiles': 'PMTiles',
    'image/tiff; application=geotiff; profile=cloud-optimized': 'COG (cloud-optimised GeoTIFF)',
}

_NO_GEOMETRY = 'No geometry'
_PROJECT_FILE = re.compile(r'\.(qgs|qgz)\Z', re.IGNORECASE)


def place_documentation(documents: list[dict[str, Any]], layers: dict[str, LayerEntry], crs_of: Callable[[str, str], Optional[str]]) -> list[tuple[str, bytes]]:
    """
    Writes a README.md and an AGENTS.md beside each document of an export,
    given as `split_catalogue` gives them with each path from the chosen
    folder, and links each from its document. `layers` holds the project's
    layers by id, and `crs_of` gives the coordinate system of a Collection's
    copy by the Collection's id and the copy's file name, or None where
    there is none. Returns the files to write. Every text is written before
    any link is added, so none depends on another's link.
    """
    by_path = {entry['path']: entry['document'] for entry in documents}
    collections = {document['id']: path for path, document in by_path.items() if document.get('type') == 'Collection'}
    context = _Context(by_path, collections, layers, crs_of)
    texts = []
    for entry in documents:
        path, document = entry['path'], entry['document']
        if document.get('type') == 'Collection':
            texts.append((path, document, _collection_readme(context, path, document), _collection_agents(context, path, document)))
        else:
            texts.append((path, document, _catalog_readme(context, path, document), _catalog_agents(context, path, document)))
    files: list[tuple[str, bytes]] = []
    for path, document, readme, agents in texts:
        folder = posixpath.dirname(path)
        for name, rel, title, text in ((README_FILE_NAME, README_REL, 'README', readme), (AGENTS_FILE_NAME, AGENTS_REL, 'Notes for agents', agents)):
            data = text.encode('utf-8')
            document['links'] = [*document.get('links', []), {
                'rel': rel,
                'href': f'./{name}',
                'type': MARKDOWN_MEDIA_TYPE,
                'title': title,
                FILE_SIZE_FIELD: len(data),
                _FILE_CHECKSUM_FIELD: '1220' + hashlib.sha256(data).hexdigest(),
            }]
            files.append((f'{folder}/{name}', data))
        extensions = document.setdefault('stac_extensions', [])
        if FILE_EXTENSION not in extensions:
            extensions.append(FILE_EXTENSION)
    return files


class _Context:
    def __init__(self, by_path: dict[str, dict[str, Any]], collections: dict[str, str], layers: dict[str, LayerEntry], crs_of: Callable[[str, str], Optional[str]]) -> None:
        self.by_path = by_path
        self.collections = collections
        self.layers = layers
        self.crs_of = crs_of

    def children(self, path: str, document: dict[str, Any]) -> list[tuple[str, dict[str, Any]]]:
        """The documents a Catalog's `child` links name, in order, each with its path."""
        found = []
        for link in document.get('links') or []:
            if link.get('rel') == 'child' and isinstance(link.get('href'), str):
                target = _resolve(path, link['href'])
                if target in self.by_path:
                    found.append((target, self.by_path[target]))
        return found

    def collections_under(self, path: str, document: dict[str, Any]) -> list[tuple[str, dict[str, Any]]]:
        """Every Collection under a Catalog, depth first."""
        found = []
        for child_path, child in self.children(path, document):
            found += [(child_path, child)] if child.get('type') == 'Collection' else self.collections_under(child_path, child)
        return found


def _collection_readme(context: _Context, path: str, collection: dict[str, Any]) -> str:
    title = _title(collection)
    lines = [f'# {_line(title)}', '', *_paragraph(collection.get('description')), f'For automated readers, [{AGENTS_FILE_NAME}]({AGENTS_FILE_NAME}) says how to query the data.', '', f'{_holds(context, collection)}.', '']
    copies = _copies(collection)
    if copies:
        lines += ['## Files', '', '| File | Format | Coordinate system |', '| --- | --- | --- |']
        for asset in copies:
            name = _file_name(asset['href'])
            lines.append(f"| [{_cell(name)}]({asset['href']}) | {_cell(_format_name(asset))} | {_cell(context.crs_of(collection['id'], name) or 'None')} |")
        lines.append('')
    lines += _fields_table(collection)
    lines += _related_readme(context, path, collection)
    lines += ['## Licence', '', _licence(collection, context.layers.get(collection['id'])), '']
    lines += ['## Provenance', '', *_provenance(collection, path)]
    return '\n'.join(lines) + '\n'


def _collection_agents(context: _Context, path: str, collection: dict[str, Any]) -> str:
    lines = [f'# {_line(_title(collection))}: notes for agents', '', *_paragraph(collection.get('description'))]
    data = _data_asset(collection)
    notes = []
    if data is not None:
        name = _file_name(data['href'])
        notes.append(f'The data is {_code(name)}, in {_format_name(data)}{_geometry_column(data)}.')
        crs = context.crs_of(collection['id'], name)
        if crs == 'EPSG:4326':
            notes.append('Its coordinates are longitude and latitude in degrees (EPSG:4326), so a length or an area worked out on them directly is in degrees: transform them to a projected coordinate system first.')
        elif crs:
            notes.append(f'Its coordinate system is {crs}.')
    for asset in _copies(collection):
        if asset is not data:
            name = _file_name(asset['href'])
            crs = context.crs_of(collection['id'], name)
            notes.append(f"{_code(name)} is a copy in {_format_name(asset)}{f', in {crs}' if crs else ''}{_tile_layer(collection, asset)}.")
    key = collection.get('quac:primary_key')
    if isinstance(key, list) and key:
        notes.append(f"{_fields_list(key)} {'identifies' if len(key) == 1 else 'identify'} each record.")
    columns = _columns(collection)
    coded = [column['name'] for column in columns if column.get('quac:values')]
    if columns:
        notes.append('`collection.json` lists each field in `table:columns`, with its type, its alias as `title` and its description where the project gives them.')
    if coded:
        notes.append(f'{_fields_list(coded)} {"holds" if len(coded) == 1 else "hold"} coded values; `quac:values` on the field in `collection.json` gives the label of each.')
    if collection.get('quac:editable') is False:
        notes.append('The files are a read-only copy exported from a QGIS project: an edit to them is not taken back into the project.')
    lines += [f'- {note}' for note in notes]
    lines.append('')
    if data is not None:
        lines += ['## Query it', '', 'Run from this folder:', '']
        lines += _query_block(data['href'])
    for relation, parent_path, parent in _relations(context, collection):
        lines += [f'## Records related to {_line(_title(parent))}', '', _relation_sentence(context, collection, path, relation, parent_path, parent), '']
        lines += _join_block(path, collection, relation, parent_path, parent)
    for child_path, child, relation in _related_children(context, collection):
        lines += [f'## Related records in {_line(_title(child))}', '', _child_sentence(path, child_path, child, relation), '']
    return '\n'.join(lines).rstrip('\n') + '\n'


def _catalog_readme(context: _Context, path: str, catalog: dict[str, Any]) -> str:
    lines = [f'# {_line(_title(catalog))}', '', *_paragraph(catalog.get('description')), f'For automated readers, [{AGENTS_FILE_NAME}]({AGENTS_FILE_NAME}) says how the catalogue is laid out.', '']
    children = context.children(path, catalog)
    if children:
        lines += ['## Layers', '', '| Layer | Holds | Licence |', '| --- | --- | --- |']
        for child_path, child in children:
            href = _relative(path, f'{posixpath.dirname(child_path)}/{README_FILE_NAME}')
            if child.get('type') == 'Collection':
                lines.append(f'| [{_cell(_title(child))}]({href}) | {_cell(_holds(context, child))} | {_cell(_licence_short(child, context.layers.get(child['id'])))} |')
            else:
                lines.append(f'| [{_cell(_title(child))}]({href}) | A group of layers | |')
        lines.append('')
    lines += ['## Licence', '', 'Each layer gives its own licence: the table above names it, and the layer\'s README says more.', '']
    collections = context.collections_under(path, catalog)
    project = next((link for link in (_project_link(collection, collection_path, path) for collection_path, collection in collections) if link), None)
    provenance = [f"Exported from {f'the QGIS project {project}' if project else 'a QGIS project'} by the QUAC plugin for QGIS."]
    producers = list(dict.fromkeys(name for _path, collection in collections for name in _provider_names(collection, 'producer')))
    if producers:
        provenance.append(f'The project names {_and(producers)} as {"the producer" if len(producers) == 1 else "the producers"} of its layers.')
    lines += ['## Provenance', '', ' '.join(provenance)]
    return '\n'.join(lines) + '\n'


def _catalog_agents(context: _Context, path: str, catalog: dict[str, Any]) -> str:
    lines = [f'# {_line(_title(catalog))}: notes for agents', '', *_paragraph(catalog.get('description'))]
    lines += [
        'Each layer is a folder holding its `collection.json`, its data and its own README.md and AGENTS.md, and a group of layers is a folder holding a `catalog.json`. '
        'The asset keyed `data` in a `collection.json` is the layer\'s data. Each path below is from this folder.',
        '',
    ]
    children = context.children(path, catalog)
    if children:
        lines += ['| Layer | Folder | Data |', '| --- | --- | --- |']
        for child_path, child in children:
            folder = _relative(path, posixpath.dirname(child_path)) + '/'
            data = _data_asset(child) if child.get('type') == 'Collection' else None
            file = _code(unquote(_relative(path, _resolve(child_path, data['href'])))) if data is not None else ''
            title = _title(child) if child.get('type') == 'Collection' else f'{_title(child)} (a group)'
            lines.append(f'| {_cell(title)} | {_cell(_code(unquote(folder)))} | {_cell(file)} |')
    return '\n'.join(lines).rstrip('\n') + '\n'


def _fields_table(collection: dict[str, Any]) -> list[str]:
    columns = _columns(collection)
    if not columns:
        return []
    headings = [('Field', lambda column: _code(column['name']))]
    if any(column.get('title') for column in columns):
        headings.append(('Alias', lambda column: column.get('title') or ''))
    if any(column.get('type') for column in columns):
        headings.append(('Type', lambda column: column.get('type') or ''))
    described = any(column.get('description') for column in columns)
    if described:
        headings.append(('Description', lambda column: column.get('description') or ''))
    lines = ['## Fields', '', '| ' + ' | '.join(name for name, _value in headings) + ' |', '|' + ' --- |' * len(headings)]
    lines += ['| ' + ' | '.join(_cell(str(value(column))) for _name, value in headings) + ' |' for column in columns]
    lines.append('')
    if not described:
        lines += ['The project gives no description of these fields.', '']
    return lines


def _related_readme(context: _Context, path: str, collection: dict[str, Any]) -> list[str]:
    lines = []
    for relation, parent_path, parent in _relations(context, collection):
        lines += [_relation_sentence(context, collection, path, relation, parent_path, parent), '']
        lines += _join_block(path, collection, relation, parent_path, parent)
    for child_path, child, relation in _related_children(context, collection):
        lines += [_child_sentence(path, child_path, child, relation), '']
    return ['## Related records', '', *lines] if lines else []


def _relations(context: _Context, collection: dict[str, Any]) -> list[tuple[dict[str, Any], str, dict[str, Any]]]:
    """Each relation in the Collection's `quac:related_to` whose parent the export holds, with the parent's path and document."""
    found = []
    relations = collection.get('quac:related_to')
    for relation in relations if isinstance(relations, list) else []:
        parent_id = relation.get('parent_collection_id') if isinstance(relation, dict) else None
        parent_path = context.collections.get(parent_id) if isinstance(parent_id, str) else None
        if parent_path is not None and _pairs(relation):
            found.append((relation, parent_path, context.by_path[parent_path]))
    return found


def _related_children(context: _Context, collection: dict[str, Any]) -> list[tuple[str, dict[str, Any], dict[str, Any]]]:
    """Each Collection with a relation whose parent is this one, with its path and the relation."""
    found = []
    for child_path in context.collections.values():
        child = context.by_path[child_path]
        for relation, _parent_path, parent in _relations(context, child):
            if parent is collection:
                found.append((child_path, child, relation))
    return found


def _relation_sentence(context: _Context, collection: dict[str, Any], path: str, relation: dict[str, Any], parent_path: str, parent: dict[str, Any]) -> str:
    pairs = _pairs(relation)
    matches = _and([f"{_code(child)} here matches {_code(parent_field)} in {_line(_title(parent))}" for child, parent_field in pairs])
    record = 'record' if _kind(context, collection) == _NO_GEOMETRY else 'feature'
    belongs = 'record' if _kind(context, parent) == _NO_GEOMETRY else 'feature'
    name = relation.get('name') or relation.get('id')
    through = f', through the relation {_line(str(name))} in the QGIS project' if name else ''
    return f'The {record}s here relate to the {belongs}s of [{_line(_title(parent))}]({_relative(path, posixpath.dirname(parent_path) + "/" + README_FILE_NAME)}){through}: {matches}.'


def _child_sentence(path: str, child_path: str, child: dict[str, Any], relation: dict[str, Any]) -> str:
    pairs = _pairs(relation)
    matches = _and([f'its {_code(child_field)} matches {_code(parent_field)} here' for child_field, parent_field in pairs])
    return f'[{_line(_title(child))}]({_relative(path, posixpath.dirname(child_path) + "/" + README_FILE_NAME)}) holds records related to these: {matches}.'


def _join_block(path: str, collection: dict[str, Any], relation: dict[str, Any], parent_path: str, parent: dict[str, Any]) -> list[str]:
    """A DuckDB query joining the two layers' data files by their paths from this folder, where both are files of the export."""
    data, parent_data = _data_asset(collection), _data_asset(parent)
    if data is None or parent_data is None:
        return []
    child_file = unquote(_relative(path, _resolve(path, data['href'])))
    parent_file = unquote(_relative(path, _resolve(parent_path, parent_data['href'])))
    condition = ' AND '.join(f'child.{_identifier(child)} = parent.{_identifier(parent_field)}' for child, parent_field in _pairs(relation))
    spatial = not (_is_parquet(child_file) and _is_parquet(parent_file))
    return [
        'To join them in [DuckDB](https://duckdb.org), run this from this folder:',
        '',
        '```sql',
        *(['INSTALL spatial;', 'LOAD spatial;'] if spatial else []),
        'SELECT *',
        f'FROM {_reader(child_file)} AS child',
        f'JOIN {_reader(parent_file)} AS parent',
        f'  ON {condition};',
        '```',
        '',
    ]


def _query_block(href: str) -> list[str]:
    name = _file_name(href)
    if name.lower().endswith(('.tif', '.tiff')):
        return ['```sh', f'gdalinfo {_shell(name)}', '```', '']
    return ['```sql', *([] if _is_parquet(name) else ['INSTALL spatial;', 'LOAD spatial;']), 'SELECT *', f'FROM {_reader(name)}', 'LIMIT 10;', '```', '']


def _reader(file_name: str) -> str:
    """DuckDB's reader of a file: `read_parquet` for Parquet, and the spatial extension's `ST_Read` for any other format GDAL reads."""
    return f"{'read_parquet' if _is_parquet(file_name) else 'ST_Read'}('{file_name.replace(chr(39), chr(39) * 2)}')"


def _provenance(collection: dict[str, Any], path: str) -> list[str]:
    lines = []
    for role, verb in (('producer', 'Produced by'), ('licensor', 'Credited to'), ('host', 'Hosted by')):
        names = _provider_names(collection, role)
        if names:
            lines.append(f'{verb} {_and(names)}.')
    for link in collection.get('links') or []:
        if link.get('rel') == 'via' and link.get('type') == 'text/html':
            lines.append(f"The original is at {_link(link)}.")
    project = _project_link(collection, path, path)
    exported = f"Exported from {f'the QGIS project {project}' if project else 'a QGIS project'}"
    data = _data_asset(collection) or next(iter(_copies(collection)), None)
    lineage = data.get('processing:lineage') if data is not None else None
    # The lineage, where a copy gives one, names the plugin itself.
    lines += [f'{exported}.', lineage] if isinstance(lineage, str) and lineage else [f'{exported} by the QUAC plugin for QGIS.']
    return [' '.join(lines)]


def _project_link(collection: dict[str, Any], collection_path: str, from_path: str) -> Optional[str]:
    """The Collection's `related` link to the project file, as a Markdown link from the document at `from_path`."""
    for link in collection.get('links') or []:
        href = link.get('href')
        if link.get('rel') == 'related' and isinstance(href, str) and _PROJECT_FILE.search(href) and not re.match(r'^[A-Za-z][A-Za-z0-9+.-]*:', href):
            target = _resolve(collection_path, href)
            return f'[{_code(posixpath.basename(unquote(target)))}]({_relative(from_path, target)})'
    return None


def _licence(collection: dict[str, Any], layer: Optional[LayerEntry]) -> str:
    licence = collection.get('license')
    links = [link for link in collection.get('links') or [] if link.get('rel') == 'license' and isinstance(link.get('href'), str)]
    if links:
        return f"The licence is at {_and([_link(link) for link in links])}."
    if isinstance(licence, str) and licence not in ('other', 'various'):
        return f'Licensed under {licence}, by its SPDX identifier.'
    text = ' '.join((layer.resource_metadata.license or '').split()) if layer is not None else ''
    if text:
        return f'The licence, as the project gives it: {text}'
    return 'The project gives no licence for this layer.'


def _licence_short(collection: dict[str, Any], layer: Optional[LayerEntry]) -> str:
    licence = collection.get('license')
    if isinstance(licence, str) and licence not in ('other', 'various'):
        return licence
    links = [link for link in collection.get('links') or [] if link.get('rel') == 'license' and isinstance(link.get('href'), str)]
    if links:
        return _link(links[0])
    return 'See its README' if layer is not None and (layer.resource_metadata.license or '').strip() else 'None given'


def _holds(context: _Context, collection: dict[str, Any]) -> str:
    """What a layer holds, such as `30 features with Point geometry`."""
    kind = _kind(context, collection)
    value = collection.get(TABLE_ROW_COUNT_FIELD)
    count = value if isinstance(value, int) and not isinstance(value, bool) else None
    if kind is None:
        data = _data_asset(collection)
        return 'A raster' if data is not None and str(data.get('type', '')).startswith('image/tiff') else 'A layer'
    if kind == _NO_GEOMETRY:
        return f"{_count(count, 'record')} with no geometry: a table" if count is not None else 'Records with no geometry: a table'
    return f"{_count(count, 'feature')} with {kind} geometry" if count is not None else f'Features with {kind} geometry'


def _kind(context: _Context, collection: dict[str, Any]) -> Optional[str]:
    """A vector layer's geometry type as the Collection's `quac:geometry_type` summary gives it, `No geometry` for a table, or None."""
    kinds = (collection.get('summaries') or {}).get('quac:geometry_type')
    if isinstance(kinds, list) and kinds and isinstance(kinds[0], str):
        return kinds[0]
    layer = context.layers.get(collection['id'])
    return _NO_GEOMETRY if layer is not None and layer.type == 'vector' and layer.wkb_type == 'NoGeometry' else None


def _copies(collection: dict[str, Any]) -> list[dict[str, Any]]:
    """The assets of the layer's copies, its data first, each a file beside its document."""
    return [
        asset for asset in (collection.get('assets') or {}).values()
        if isinstance(asset, dict) and isinstance(asset.get('href'), str) and _is_local(asset['href']) and any(role in (asset.get('roles') or []) for role in _COPY_ROLES)
    ]


def _data_asset(collection: dict[str, Any]) -> Optional[dict[str, Any]]:
    data = (collection.get('assets') or {}).get('data')
    return data if isinstance(data, dict) and isinstance(data.get('href'), str) and _is_local(data['href']) else None


def _columns(collection: dict[str, Any]) -> list[dict[str, Any]]:
    columns = collection.get('table:columns')
    return [column for column in columns if isinstance(column, dict) and isinstance(column.get('name'), str)] if isinstance(columns, list) else []


def _pairs(relation: dict[str, Any]) -> list[tuple[str, str]]:
    return [(pair['child'], pair['parent']) for pair in relation.get('fields') or [] if isinstance(pair, dict) and isinstance(pair.get('child'), str) and isinstance(pair.get('parent'), str)]


def _format_name(asset: dict[str, Any]) -> str:
    name = _FORMAT_NAMES.get(str(asset.get('type')), str(asset.get('type') or 'a file'))
    return 'GeoParquet' if name == 'Parquet' and asset.get('table:primary_geometry') else name


def _geometry_column(asset: dict[str, Any]) -> str:
    column = asset.get('table:primary_geometry')
    return f', with its geometry in the column {_code(column)}' if isinstance(column, str) else ''


def _tile_layer(collection: dict[str, Any], asset: dict[str, Any]) -> str:
    for link in collection.get('links') or []:
        if link.get('rel') == 'pmtiles' and link.get('href') == asset.get('href') and link.get('pmtiles:layers'):
            return f", for a web map, with the tile layer {_code(str(link['pmtiles:layers'][0]))}"
    return ''


def _provider_names(collection: dict[str, Any], role: str) -> list[str]:
    providers = collection.get('providers')
    return [_line(provider['name']) for provider in providers if isinstance(provider, dict) and isinstance(provider.get('name'), str) and role in (provider.get('roles') or [])] if isinstance(providers, list) else []


def _title(document: dict[str, Any]) -> str:
    return str(document.get('title') or document.get('id'))


def _paragraph(text: Any) -> list[str]:
    return [text.strip(), ''] if isinstance(text, str) and text.strip() else []


def _resolve(document_path: str, href: str) -> str:
    """An href relative to a document, as a path from the chosen folder."""
    return posixpath.normpath(posixpath.join(posixpath.dirname(document_path), re.split(r'[?#]', href, maxsplit=1)[0]))


def _relative(from_document: str, target: str) -> str:
    """A path from the chosen folder as a path from the document's folder, joined by `/`."""
    return posixpath.relpath(target, posixpath.dirname(from_document))


def _file_name(href: str) -> str:
    return unquote(posixpath.basename(re.split(r'[?#]', href, maxsplit=1)[0]))


def _is_local(href: str) -> bool:
    return not re.match(r'^[A-Za-z][A-Za-z0-9+.-]*:', href) and not href.startswith(('/', '#', '?'))


def _is_parquet(file_name: str) -> bool:
    return file_name.lower().endswith('.parquet')


def _count(count: int, noun: str) -> str:
    return f'{count:,} {noun}' + ('' if count == 1 else 's')


def _and(items: list[str]) -> str:
    return items[0] if len(items) == 1 else f"{', '.join(items[:-1])} and {items[-1]}"


def _fields_list(names: list[str]) -> str:
    return _and([_code(name) for name in names])


def _link(link: dict[str, Any]) -> str:
    title = link.get('title')
    return f"[{_line(title)}]({link['href']})" if isinstance(title, str) and title.strip() else f"<{link['href']}>"


def _line(text: str) -> str:
    """Text on one line."""
    return ' '.join(text.split())


def _cell(text: str) -> str:
    """Text for a cell of a Markdown table: on one line, with each `|` escaped."""
    return _line(text).replace('|', '\\|')


def _code(text: str) -> str:
    """Text as inline code, fenced by more backticks than it holds in a row."""
    longest = max((len(run) for run in re.findall(r'`+', text)), default=0)
    fence = '`' * (longest + 1)
    return f'{fence} {text} {fence}' if longest else f'{fence}{text}{fence}'


def _identifier(name: str) -> str:
    """A field name as a quoted SQL identifier."""
    return '"' + name.replace('"', '""') + '"'


def _shell(name: str) -> str:
    """A file name quoted for a POSIX shell."""
    return "'" + name.replace("'", "'\\''") + "'" if re.search(r"[^\w./-]", name) else name
