"""Mirrors `packages/quac/src/parse/parseFormLayout.ts`."""

from __future__ import annotations

import re
from typing import Optional
from xml.etree.ElementTree import Element  # nosec B405

from ..js_compat import is_finite, js_parse_int, js_trim
from ..model.qgs_project import FormLayoutField, FormLayoutItem, LayerFormLayout
from .parse_data_defined_editable import parse_data_defined_editable
from .xml_text import direct_child, text_content


def parse_form_layout(maplayer: Element) -> Optional[LayerFormLayout]:
    """
    A layer's Drag and Drop Designer form: the fields its `<attributeEditorForm>`
    tree places, in the tree's order, each with the visibility expressions of
    the containers around it.

    QGIS uses the tree only where `<editorlayout>` is `tablayout`, so any other
    layout reads as none, and so does a `tablayout` whose tree is empty, which
    QGIS fills with every field. Only `<attributeEditorContainer>` (tab, group
    box and row alike) and `<attributeEditorField>` are read. A container's
    expression counts only where its `visibilityExpressionEnabled` is a number
    other than zero and its `visibilityExpression` is not blank; it is kept as
    written, readable or not. A field placed twice keeps its first place.

    A field's `section` lists the titles QGIS shows for the containers around
    it, outermost first: a top-level tab's name, and a group box's name unless
    its `showLabel` reads as 0; never a row's, or a tab's inside another
    container. A container's kind is its `type`, else its `groupBox`, else a
    tab at the top level and a group box inside another container. A blank
    name shows no title.

    A field's `section_collapsed` says which of those containers start closed,
    one entry per title: a group box whose `collapsed` reads as a number other
    than zero. QGIS closes only a group box, so a tab's entry is False. It is
    empty where no entry is True.

    A field whose `showLabel` reads as 0 (a value that is not a number reads as
    0) has `show_label` False: QGIS shows it without its label.

    Text, HTML and spacer elements are read as `items`, in the tree's order, in
    the same walk: each with the placed field before it as `after`, and the
    `visible_when`, `section` and `section_collapsed` a field in its place
    would have. A text's or HTML's content is the element's text as QGIS reads
    it, its expressions unfilled. Its `label` is its `name` where that is not
    blank and its `showLabel` reads as non-zero or is absent. A spacer has no
    label, and draws a line where its `drawLine` is a number other than zero.
    Relation, action and QML elements are skipped.

    A placed field also carries its active data-defined Editable property as
    `editable_when` (`parse_data_defined_editable`). QGIS registers it only for
    a field in this form, so a field the tree does not place has none.
    """
    layout = direct_child(maplayer, 'editorlayout')
    if layout is None or js_trim(text_content(layout)) != 'tablayout':
        return None
    form = direct_child(maplayer, 'attributeEditorForm')
    if form is None or len(form) == 0:
        return None

    walk = _FormWalk()
    _collect_fields(form, [], [], [], walk)
    editable = parse_data_defined_editable(maplayer)
    for field in walk.fields:
        field.editable_when = editable.get(field.name)
    return LayerFormLayout(fields=walk.fields, items=walk.items)


class _FormWalk:
    """What the walk of a form's tree has found so far, and the last field placed, which an item found next follows."""

    def __init__(self) -> None:
        self.fields: list[FormLayoutField] = []
        self.items: list[FormLayoutItem] = []
        self.placed: set[str] = set()
        self.last_field: Optional[str] = None


def _collect_fields(parent: Element, visible_when: list[str], section: list[str], section_collapsed: list[bool], walk: _FormWalk) -> None:
    for child in parent:
        if child.tag == 'attributeEditorField':
            name = js_trim(child.get('name') or '')
            if not name or name in walk.placed:
                continue
            walk.placed.add(name)
            walk.last_field = name
            walk.fields.append(FormLayoutField(name=name, visible_when=visible_when, section=section, section_collapsed=section_collapsed if True in section_collapsed else [], show_label=_shows_label(child)))
        elif child.tag == 'attributeEditorContainer':
            expression = js_trim(child.get('visibilityExpression') or '')
            enabled = js_parse_int(child.get('visibilityExpressionEnabled') or '')
            inside = [*visible_when, expression] if expression and is_finite(enabled) and enabled != 0 else visible_when
            top_level = parent.tag == 'attributeEditorForm'
            title = _shown_title(child, top_level)
            if title:
                _collect_fields(child, inside, [*section, title], [*section_collapsed, _starts_collapsed(child, top_level)], walk)
            else:
                _collect_fields(child, inside, section, section_collapsed, walk)
        else:
            item = _read_item(child)
            if item is not None:
                item.after = walk.last_field
                item.visible_when = visible_when
                item.section = section
                item.section_collapsed = section_collapsed if True in section_collapsed else []
                walk.items.append(item)


def _read_item(element: Element) -> Optional[FormLayoutItem]:
    """A text, HTML or spacer element as an item, its place still to be set, or None for any other element."""
    if element.tag == 'attributeEditorSpacerElement':
        draw_line = js_parse_int(element.get('drawLine') or '')
        return FormLayoutItem(type='spacer', visible_when=[], line=is_finite(draw_line) and draw_line != 0)
    if element.tag not in ('attributeEditorTextElement', 'attributeEditorHtmlElement'):
        return None
    name = js_trim(element.get('name') or '')
    return FormLayoutItem(
        type='text' if element.tag == 'attributeEditorTextElement' else 'html',
        visible_when=[],
        label=name if name and _shows_label(element) else None,
        text=_own_text(element),
    )


def _shows_label(element: Element) -> bool:
    """Whether an element's `showLabel` leaves its label shown: absent, or a number other than zero."""
    show_label = element.get('showLabel')
    if show_label is None:
        return True
    shown = js_parse_int(show_label)
    return is_finite(shown) and shown != 0


_SPACING_ONLY = re.compile(r'[ \t\r\n]*')


def _own_text(element: Element) -> str:
    """
    An element's text as QGIS reads it, `QDomElement::text`: the text of every
    text node inside it, in order, without those that hold only white space,
    which `QDomDocument::setContent` does not keep, such as the line breaks
    QGIS writes around the `<labelStyle>` it saves before the text.
    """
    parts: list[str] = []

    def walk(node: Element) -> None:
        if node.text and not _SPACING_ONLY.fullmatch(node.text):
            parts.append(node.text)
        for child in node:
            walk(child)
            if child.tail and not _SPACING_ONLY.fullmatch(child.tail):
                parts.append(child.tail)

    walk(element)
    return ''.join(parts)


def _shown_title(container: Element, top_level: bool) -> Optional[str]:
    """The title QGIS shows for a container, or None where it shows none."""
    title = js_trim(container.get('name') or '')
    if not title:
        return None
    kind = _container_kind(container, top_level)
    if kind == 'Tab':
        return title if top_level else None
    if kind == 'Row':
        return None
    return title if _shows_label(container) else None


def _starts_collapsed(container: Element, top_level: bool) -> bool:
    """Whether QGIS opens the form with the container closed: a group box whose `collapsed` is a number other than zero."""
    if _container_kind(container, top_level) != 'GroupBox':
        return False
    collapsed = js_parse_int(container.get('collapsed') or '')
    return is_finite(collapsed) and collapsed != 0


def _container_kind(container: Element, top_level: bool) -> str:
    kind = container.get('type')
    if kind is not None:
        return kind if kind in ('Tab', 'Row') else 'GroupBox'
    group_box = js_parse_int(container.get('groupBox') or '')
    if is_finite(group_box):
        return 'GroupBox' if group_box != 0 else 'Tab'
    return 'Tab' if top_level else 'GroupBox'
