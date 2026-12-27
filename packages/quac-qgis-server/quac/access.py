"""
A person's catalogue, from the catalogue a project serves and QGIS's access
answers for that person.
No QGIS module, so its tests run anywhere; `qgis_inputs.access_answers` asks
QGIS for the answers.

`LayerAnswer` holds what QGIS's combined access controls (`QgsAccessControl`)
answer for one served layer: whether the person may read it, add, change and
delete its features, and which of its fields they may see. `apply_access`
applies them to a finished catalogue:

- A layer they may not read is left out, with its link. A group left with no
  layer they may read, where it held one, is left out too. The top-level extent
  is worked out again from the layers left.
- A field they may not see is left out of the columns and is no longer the
  display field; a display expression or a map tip whose expressions name it
  is left out, and a lock whose expression names it becomes `True`.
- An edit they may not make is locked in `quac:locks`: adding, changing (both
  attributes and geometry, as QGIS answers one permission for both) and
  deleting. Where all three are refused, `quac:editable` is `false`.
- A column's `quac:value_relation` is dropped where they may not read its
  lookup layer, may not see the lookup's key, shown or order field, or its
  filter names a field they may not see, of either layer.

A served layer with no answer is left out, so a layer QGIS was not asked about
is never shown. QGIS answers nothing finer: which fields a person may see but
not change, whether they may change attributes but not move shapes, and which
features they may edit stay with the access plugin, which refuses such a save.
"""

from __future__ import annotations

import copy
import re
from dataclasses import dataclass
from typing import Any, Optional
from urllib.parse import quote

# The extent a Collection takes where its source gives no box.
_WHOLE_WORLD = [-180, -90, 180, 90]


@dataclass(frozen=True)
class LayerAnswer:
    read: bool = True
    insert: bool = True
    update: bool = True
    delete: bool = True
    # The fields the person may see, or None where QGIS was not asked, which leaves every field.
    fields: Optional[frozenset[str]] = None

    def combine(self, other: 'LayerAnswer') -> 'LayerAnswer':
        """Two layers served under one name: each permission only where both allow it, and the fields both show."""
        if self.fields is None or other.fields is None:
            fields = self.fields if other.fields is None else other.fields
        else:
            fields = self.fields & other.fields
        return LayerAnswer(self.read and other.read, self.insert and other.insert, self.update and other.update, self.delete and other.delete, fields)


def apply_access(catalogue: dict[str, Any], answers: dict[str, LayerAnswer]) -> dict[str, Any]:
    """The catalogue as the person the answers are for may see it, by each Collection's id, the layer's WMS name."""
    served = copy.deepcopy(catalogue)
    hidden_by_id = {collection['id']: _hidden_fields(collection, answers.get(collection['id'])) for collection in _collections(served)}
    _apply_to_catalog(served, answers)
    _serve_value_relations(served, answers, hidden_by_id)
    boxes = [collection['extent']['spatial']['bbox'][0] for collection in _collections(served)]
    boxes = [box for box in boxes if box != _WHOLE_WORLD]
    if 'extent' in served:
        if boxes:
            served['extent']['spatial']['bbox'] = [[min(box[0] for box in boxes), min(box[1] for box in boxes), max(box[2] for box in boxes), max(box[3] for box in boxes)]]
        else:
            del served['extent']
    return served


def _apply_to_catalog(node: dict[str, Any], answers: dict[str, LayerAnswer]) -> bool:
    """Applies the answers inside one Catalog; false where it held a layer and now holds none, so its parent leaves it out."""
    held_layer = bool(node.get('collections'))
    collections = []
    for collection in node.get('collections', []):
        answer = answers.get(collection['id'])
        if answer is None or not answer.read:
            continue
        collections.append(_apply_to_collection(collection, answer))
    catalogs = []
    for child in node.get('catalogs', []):
        held_layer = held_layer or _holds_layer(child)
        if _apply_to_catalog(child, answers):
            catalogs.append(child)
    node['links'] = [link for link in node['links'] if link.get('rel') != 'child'] + _child_links(_folder(node), collections, catalogs)
    for key, kept in (('collections', collections), ('catalogs', catalogs)):
        if kept:
            node[key] = kept
        else:
            node.pop(key, None)
    return bool(collections or catalogs) or not held_layer


def _holds_layer(node: dict[str, Any]) -> bool:
    return bool(node.get('collections')) or any(_holds_layer(child) for child in node.get('catalogs', []))


def _hidden_fields(collection: dict[str, Any], answer: Optional[LayerAnswer]) -> set[str]:
    """The fields of a Collection, its columns and its display field, that the answer does not let the person see."""
    if answer is None or answer.fields is None:
        return set()
    named = {column['name'] for column in collection.get('table:columns', [])}
    if 'quac:display_field' in collection:
        named.add(collection['quac:display_field'])
    return named - answer.fields


def _serve_value_relations(catalog: dict[str, Any], answers: dict[str, LayerAnswer], hidden_by_id: dict[str, set[str]]) -> None:
    """
    Drops each Value Relation whose lookup the person may not read, or that
    uses a field of either layer they may not see. A kept one loses a `group`
    naming a lookup field they may not see, or a `description` mentioning one,
    as the list still works without it.
    """
    kept = {collection['id'] for collection in _collections(catalog)}
    for collection in _collections(catalog):
        own_hidden = hidden_by_id.get(collection['id'], set())
        for column in collection.get('table:columns', []):
            relation = column.get('quac:value_relation')
            if not isinstance(relation, dict):
                continue
            lookup = relation.get('collection')
            lookup_answer = answers.get(lookup) if isinstance(lookup, str) else None
            lookup_hidden = hidden_by_id.get(lookup, set()) if isinstance(lookup, str) else set()
            named = [field for field in (relation.get('key'), relation.get('value'), relation.get('order_field')) if field is not None]
            unseen = lookup_answer is not None and lookup_answer.fields is not None and any(field not in lookup_answer.fields for field in named)
            if (
                lookup not in kept
                or unseen
                or _mentions_any(relation.get('filter'), lookup_hidden)
                or _mentions_any(relation.get('filter'), own_hidden)
            ):
                del column['quac:value_relation']
                continue
            group = relation.get('group')
            if group is not None and (group in lookup_hidden or (lookup_answer is not None and lookup_answer.fields is not None and group not in lookup_answer.fields)):
                relation.pop('group', None)
                relation.pop('display_group_name', None)
            if _mentions_any(relation.get('description'), lookup_hidden):
                relation.pop('description', None)


def _apply_to_collection(collection: dict[str, Any], answer: LayerAnswer) -> dict[str, Any]:
    if answer.fields is not None:
        hidden = {column['name'] for column in collection.get('table:columns', [])} - answer.fields
        hidden |= {collection['quac:display_field']} - answer.fields if 'quac:display_field' in collection else set()
        if hidden:
            columns = [column for column in collection.get('table:columns', []) if column['name'] not in hidden]
            if columns:
                collection['table:columns'] = columns
            else:
                collection.pop('table:columns', None)
            if collection.get('quac:display_field') in hidden:
                del collection['quac:display_field']
            if _mentions_any(collection.get('quac:display_expression'), hidden):
                del collection['quac:display_expression']
            if _template_mentions_any(collection.get('quac:map_tip'), hidden):
                del collection['quac:map_tip']
            # Part of a key identifies nothing, so a key with a field they may not see is left out whole.
            if any(name in hidden for name in collection.get('table:primary_key') or []):
                del collection['table:primary_key']
            locks = collection.get('quac:locks')
            if isinstance(locks, dict):
                collection['quac:locks'] = {edit: True if isinstance(lock, dict) and _mentions_any(lock.get('expression'), hidden) else lock for edit, lock in locks.items()}

    refused = {'add': not answer.insert, 'attributes': not answer.update, 'geometry': not answer.update, 'delete': not answer.delete}
    if any(refused.values()):
        locks = dict(collection.get('quac:locks') or {})
        for edit, is_refused in refused.items():
            if is_refused:
                locks[edit] = True
        collection['quac:locks'] = locks
    if not (answer.insert or answer.update or answer.delete):
        collection['quac:editable'] = False
    return collection


def _mentions_any(expression: Any, fields: set[str]) -> bool:
    """Whether an expression names one of the fields, erring towards yes, as the server route's own check does."""
    if not isinstance(expression, str):
        return False
    return any(re.search(rf'(^|[^A-Za-z0-9_]){re.escape(field)}(\Z|[^A-Za-z0-9_])', expression) for field in fields)


# The expressions in a template, found as the server route's `_template_expressions` finds them.
def _template_expressions(template: str) -> list[str]:
    """The expressions between `[%` and `%]` in a template: from each `[%` to the first `%]` after it, then on from there, so the scan reads the template once."""
    expressions = []
    start = template.find('[%')
    while start != -1:
        end = template.find('%]', start + 2)
        if end == -1:
            break
        expressions.append(template[start + 2:end])
        start = template.find('[%', end + 2)
    return expressions


def _template_mentions_any(template: Any, fields: set[str]) -> bool:
    """Whether one of a template's expressions between `[%` and `%]` names one of the fields, as the server route's own check reads a map tip."""
    if not isinstance(template, str):
        return False
    return any(_mentions_any(expression, fields) for expression in _template_expressions(template))


def _collections(catalog: dict[str, Any]):
    yield from catalog.get('collections', [])
    for child in catalog.get('catalogs', []):
        yield from _collections(child)


def _folder(node: dict[str, Any]) -> str:
    """
    Where a Catalog would sit as a file of its own, relative to the top-level
    document, as `catalogue_folder` in `quac_server/model/stac_tree_walk.py`
    reads it from the Catalog's `self` link, and `./` where that names no
    `catalog.json`.
    """
    self_href = next((link.get('href') for link in node.get('links') or [] if link.get('rel') == 'self'), None)
    if not isinstance(self_href, str) or (self_href != 'catalog.json' and not self_href.endswith('/catalog.json')):
        return './'
    return self_href[:len(self_href) - len('catalog.json')]


def _child_links(folder: str, collections: list[dict[str, Any]], catalogs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The links to a Catalog's children, written as the server route writes them, from the top-level document."""
    links = []
    for href, title in [(f'{folder}collections/{_escape(collection["id"])}.json', collection.get('title')) for collection in collections] + \
            [(f'{folder}catalogs/{_escape(catalog["id"])}/catalog.json', catalog.get('title')) for catalog in catalogs]:
        link: dict[str, Any] = {'rel': 'child', 'href': href, 'type': 'application/json'}
        if title is not None:
            link['title'] = title
        links.append(link)
    return links


def _escape(text: str) -> str:
    """`encodeURIComponent`, as the server route escapes an id in a link."""
    return quote(text, safe="-_.!~*'()")
