"""Mirrors `packages/quac/src/parse/parseFormLayout.ts`."""

from __future__ import annotations

from typing import Optional
from xml.etree.ElementTree import Element  # nosec B405

from ..js_compat import is_finite, js_parse_int, js_trim
from ..model.qgs_project import FormLayoutField, LayerFormLayout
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

    fields: list[FormLayoutField] = []
    _collect_fields(form, [], [], [], fields, set())
    editable = parse_data_defined_editable(maplayer)
    for field in fields:
        field.editable_when = editable.get(field.name)
    return LayerFormLayout(fields=fields)


def _collect_fields(parent: Element, visible_when: list[str], section: list[str], section_collapsed: list[bool], fields: list[FormLayoutField], placed: set[str]) -> None:
    for child in parent:
        if child.tag == 'attributeEditorField':
            name = js_trim(child.get('name') or '')
            if not name or name in placed:
                continue
            placed.add(name)
            fields.append(FormLayoutField(name=name, visible_when=visible_when, section=section, section_collapsed=section_collapsed if True in section_collapsed else []))
        elif child.tag == 'attributeEditorContainer':
            expression = js_trim(child.get('visibilityExpression') or '')
            enabled = js_parse_int(child.get('visibilityExpressionEnabled') or '')
            inside = [*visible_when, expression] if expression and is_finite(enabled) and enabled != 0 else visible_when
            top_level = parent.tag == 'attributeEditorForm'
            title = _shown_title(child, top_level)
            if title:
                _collect_fields(child, inside, [*section, title], [*section_collapsed, _starts_collapsed(child, top_level)], fields, placed)
            else:
                _collect_fields(child, inside, section, section_collapsed, fields, placed)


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
    show_label = container.get('showLabel')
    if show_label is None:
        return title
    shown = js_parse_int(show_label)
    return title if is_finite(shown) and shown != 0 else None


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
