import { hexColorOf } from './parseBrandColour.ts'
import { parseDataDefinedEditable } from './parseDataDefinedEditable.ts'

import type { FormLayoutItem, FormLayoutItemPlace, FormLayoutRelationItem, LayerFormLayout, RelationEditorButton } from '../model/QgsProject.ts'

/**
 * Reads a layer's Drag and Drop Designer form: the fields its `<attributeEditorForm>`
 * tree places, in the tree's order, each with the visibility expressions of the
 * containers around it.
 *
 * QGIS saves the tree under every layer but uses it only where `<editorlayout>`
 * is `tablayout` (`QgsEditFormConfig::readXml`, `src/core/editform/qgseditformconfig.cpp`,
 * `qgis/QGIS@master`, read 2026-10-24), so any other layout reads as none. A
 * `tablayout` whose tree is empty reads as none too: `readXml` then leaves the
 * tree to `setFields`, which places every field.
 *
 * Only `<attributeEditorContainer>` (tab, group box and row alike) and
 * `<attributeEditorField>` are read. A container's expression counts only when
 * its `visibilityExpressionEnabled` is non-zero and its `visibilityExpression`
 * is not blank, as `QgsAttributeEditorContainer::loadConfiguration` reads them.
 * The expression is kept as written, readable or not.
 *
 * A field's `section` lists the titles QGIS shows for the containers around it,
 * outermost first. QGIS shows a top-level tab's name on its tab, and a group
 * box's name as its title unless its `showLabel` reads as `0` (a value that is
 * not a number reads as `0`); it shows no title for
 * a row, or for a tab inside another container (`QgsAttributeForm::init` and
 * `createWidgetFromDef`, `src/gui/qgsattributeform.cpp`, `qgis/QGIS@master`,
 * read 2026-12-02). A container's kind is its `type` (`Tab`, `GroupBox` or
 * `Row`, any other value a group box); without one, its `groupBox`; without
 * either, a tab at the top level and a group box inside another container
 * (`QgsAttributeEditorContainer::loadConfiguration`). A blank name shows no title.
 *
 * A field's `sectionCollapsed` says which of those containers start closed,
 * one entry per title: a group box whose `collapsed` reads as a number other
 * than zero (`QgsAttributeEditorContainer::loadConfiguration`). QGIS closes
 * only a group box (`createWidgetFromDef`, read 2026-12-04), so a tab's entry
 * is false. It is left out where no entry is true. A group box that shows no
 * title has no entry, collapsed or not.
 *
 * A field's `sectionColor` gives those containers' background colours, one
 * entry per title: the container's `backgroundColor` as `#rrggbb`, or null
 * where it has none. It is left out where every entry is null, and a container
 * that shows no title has no entry, coloured or not. QGIS writes
 * `backgroundColor` as `#rrggbb` and reads it as a `QColor`, filling the
 * container without its opacity (tested with QGIS 3.34.4), so any of Qt's hex
 * forms is read (`hexColorOf`). A colour name, which QGIS reads but never
 * writes there, is read as none, as is text QGIS reads no colour from.
 *
 * A field whose `showLabel` reads as `0` (a value that is not a number reads
 * as `0`) has `showLabel` false: QGIS shows it without its label
 * (`QgsAttributeEditorElement::create`, `src/core/editform/qgsattributeeditorelement.cpp`,
 * and `createWidgetFromDef`, read 2026-12-08).
 *
 * Text, HTML and spacer elements are read as `items`, in the tree's order,
 * in the same walk: each with the placed field before it as `after`, and the
 * `visibleWhen`, `section`, `sectionCollapsed` and `sectionColor` a field in
 * its place would have. A text or HTML element's text is kept as written, its expressions
 * unfilled (`QgsAttributeEditorTextElement::loadConfiguration` and
 * `QgsAttributeEditorHtmlElement::loadConfiguration` read the element's text).
 * Its `label` is its `name` where that is not blank and its `showLabel` reads
 * as non-zero or is absent: QGIS shows a text element's label beside it and
 * an HTML element's above it (`createWidgetFromDef`). A spacer shows no label,
 * and draws a line where its `drawLine` is a number other than zero
 * (`QgsAttributeEditorSpacerElement::loadConfiguration`).
 *
 * A relation editor is read as a `relation` item (`readRelationItem`), and an
 * action button as an `action` item naming its `ActionUUID` as written, the
 * one attribute `QgsAttributeEditorAction::loadConfiguration` reads; one with
 * a blank `ActionUUID` is skipped. QGIS shows no label for an action button.
 *
 * QML elements are skipped, as are collapsed expressions, columns and label
 * styles. A field placed twice keeps its first place.
 *
 * A placed field also carries its active data-defined Editable property as
 * `editableWhen` (`parseDataDefinedEditable`). QGIS registers it only for a field
 * in this form, so a field the tree does not place, and every field of a layer
 * with no layout read, has none.
 */
export function parseFormLayout(maplayer: Element): LayerFormLayout | null {
  const layout = Array.from(maplayer.children).find((child) => child.tagName === 'editorlayout')
  if (layout?.textContent?.trim() !== 'tablayout') return null
  const form = Array.from(maplayer.children).find((child) => child.tagName === 'attributeEditorForm')
  if (!form || form.children.length === 0) return null

  const walk: FormWalk = { fields: [], items: [], placed: new Set(), lastField: null }
  collectFields(form, [], [], [], [], walk)
  const editable = parseDataDefinedEditable(maplayer)
  return {
    fields: walk.fields.map((field) => {
      const editableWhen = editable.get(field.name)
      return editableWhen ? { ...field, editableWhen } : field
    }),
    ...(walk.items.length > 0 ? { items: walk.items } : {})
  }
}

/** What the walk of a form's tree has found so far. */
interface FormWalk {
  fields: LayerFormLayout['fields']
  items: FormLayoutItem[]
  placed: Set<string>
  /** The last field placed, which an item found next follows. */
  lastField: string | null
}

function collectFields(parent: Element, visibleWhen: string[], section: string[], sectionCollapsed: boolean[], sectionColor: Array<string | null>, walk: FormWalk): void {
  for (const child of Array.from(parent.children)) {
    if (child.tagName === 'attributeEditorField') {
      const name = child.getAttribute('name')?.trim()
      if (!name || walk.placed.has(name)) continue
      walk.placed.add(name)
      walk.lastField = name
      walk.fields.push({
        name,
        visibleWhen,
        ...(section.length > 0 ? { section } : {}),
        ...(sectionCollapsed.includes(true) ? { sectionCollapsed } : {}),
        ...(sectionColor.some((color) => color !== null) ? { sectionColor } : {}),
        ...(showsLabel(child) ? {} : { showLabel: false as const })
      })
    } else if (child.tagName === 'attributeEditorContainer') {
      const expression = child.getAttribute('visibilityExpression')?.trim()
      const enabled = Number.parseInt(child.getAttribute('visibilityExpressionEnabled') ?? '', 10)
      const inside = expression && Number.isFinite(enabled) && enabled !== 0 ? [...visibleWhen, expression] : visibleWhen
      const topLevel = parent.tagName === 'attributeEditorForm'
      const title = shownTitle(child, topLevel)
      if (title) collectFields(child, inside, [...section, title], [...sectionCollapsed, startsCollapsed(child, topLevel)], [...sectionColor, hexColorOf(child.getAttribute('backgroundColor') ?? '')], walk)
      else collectFields(child, inside, section, sectionCollapsed, sectionColor, walk)
    } else {
      const place: FormLayoutItemPlace = {
        ...(walk.lastField !== null ? { after: walk.lastField } : {}),
        visibleWhen,
        ...(section.length > 0 ? { section } : {}),
        ...(sectionCollapsed.includes(true) ? { sectionCollapsed } : {}),
        ...(sectionColor.some((color) => color !== null) ? { sectionColor } : {})
      }
      const item = readItem(child, place)
      if (item) walk.items.push(item)
    }
  }
}

/** A text, HTML or spacer element as an item at `place`, or null for any other element. */
function readItem(element: Element, place: FormLayoutItemPlace): FormLayoutItem | null {
  if (element.tagName === 'attributeEditorSpacerElement') {
    const drawLine = Number.parseInt(element.getAttribute('drawLine') ?? '', 10)
    return { type: 'spacer', ...place, ...(Number.isFinite(drawLine) && drawLine !== 0 ? { line: true as const } : {}) }
  }
  if (element.tagName === 'attributeEditorRelation') return readRelationItem(element, place)
  if (element.tagName === 'attributeEditorAction') {
    const action = element.getAttribute('ActionUUID')?.trim()
    return action ? { type: 'action', ...place, action } : null
  }
  if (element.tagName !== 'attributeEditorTextElement' && element.tagName !== 'attributeEditorHtmlElement') return null
  const name = element.getAttribute('name')?.trim()
  const labelled = name && showsLabel(element) ? { label: name } : {}
  const text = ownText(element)
  return element.tagName === 'attributeEditorTextElement' ? { type: 'text', ...place, ...labelled, text } : { type: 'html', ...place, ...labelled, html: text }
}

/** `QgsRelationEditorWidget::Button`'s names, in its order. */
const RELATION_EDITOR_BUTTONS: readonly RelationEditorButton[] = ['Link', 'Unlink', 'SaveChildEdits', 'AddChildFeature', 'DuplicateChildFeature', 'DeleteChildFeature', 'ZoomToChildFeature']

/**
 * A relation editor as an item, as `QgsAttributeEditorRelation::loadConfiguration`
 * (`src/core/editform/qgsattributeeditorrelation.cpp`) and
 * `QgsRelationEditorWidget::setConfig` (`src/gui/qgsrelationeditorwidget.cpp`,
 * both `qgis/QGIS@master`, read 2026-12-08) read it, or null where its
 * `relation` is blank or `[None]`, QGIS's own value for none.
 *
 * The buttons are `buttons` in `<editor_configuration>`, read by
 * `relationEditorButtons`. Where the configuration has no `buttons`, they are
 * the element's own `buttons`, read the same way, which QGIS 3.16 and 3.17
 * wrote; without that either, every button but those whose `showLinkButton`,
 * `showUnlinkButton` or `showSaveChildEditsButton` reads as 0, as QGIS 3.14
 * and older wrote them, an absent one reading as 1.
 *
 * `showFirstFeature` is false where the configuration's `show_first_feature`
 * reads as false, and `allowAddWithoutGeometry` true where its
 * `allow_add_child_feature_with_no_geometry` reads as true; absent, QGIS takes
 * true and false. `manyToMany` is `nmRelationId` where not blank, and
 * `widget` is `relationWidgetTypeId` where neither blank nor `relation_editor`.
 * `formOnAdd` is `hide` where `forceSuppressFormPopup` reads as a whole number
 * other than 0, and `linkFilter` is the configuration's `filter_expression`,
 * as written, where not blank.
 * Its `label` is the element's `label` where not blank and its label is
 * shown; where the label is shown and the element names none,
 * `labelFromRelation` says QGIS shows the relation's name
 * (`QgsAttributeForm::createWidgetFromDef`).
 */
function readRelationItem(element: Element, place: FormLayoutItemPlace): FormLayoutRelationItem | null {
  const relation = element.getAttribute('relation')?.trim()
  if (!relation || relation === '[None]') return null
  const config = readEditorConfiguration(element)
  const buttons = config.has('buttons')
    ? relationEditorButtons(config.get('buttons')!.value)
    : element.hasAttribute('buttons')
      ? relationEditorButtons(element.getAttribute('buttons')!)
      : RELATION_EDITOR_BUTTONS.filter((button) => {
        const attribute = button === 'Link' ? 'showLinkButton' : button === 'Unlink' ? 'showUnlinkButton' : button === 'SaveChildEdits' ? 'showSaveChildEditsButton' : null
        return attribute === null || readQtInt(element.getAttribute(attribute) ?? '1') !== 0
      })
  const showFirst = config.get('show_first_feature')
  const allowNoGeometry = config.get('allow_add_child_feature_with_no_geometry')
  const manyToMany = element.getAttribute('nmRelationId')?.trim()
  const widget = element.getAttribute('relationWidgetTypeId')?.trim()
  const linkFilter = config.get('filter_expression')?.value
  const label = element.getAttribute('label')?.trim()
  const shown = showsLabel(element)
  return {
    type: 'relation',
    ...place,
    ...(shown && label ? { label } : {}),
    relation,
    buttons,
    ...(manyToMany ? { manyToMany } : {}),
    ...(showFirst && !variantToBool(showFirst) ? { showFirstFeature: false as const } : {}),
    ...(allowNoGeometry && variantToBool(allowNoGeometry) ? { allowAddWithoutGeometry: true as const } : {}),
    ...(widget && widget !== 'relation_editor' ? { widget } : {}),
    ...(readQtInt(element.getAttribute('forceSuppressFormPopup') ?? '0') !== 0 ? { formOnAdd: 'hide' as const } : {}),
    ...(linkFilter?.trim() ? { linkFilter } : {}),
    ...(shown && !label ? { labelFromRelation: true as const } : {})
  }
}

/** A saved option's type and value. */
interface SavedOption {
  type: string
  value: string
}

/**
 * The members of a relation editor's `<editor_configuration type="Map">`, as
 * `QgsXmlUtils::writeVariant` saves a map: an `<Option>` with a `name`, a
 * `type` and a `value` each.
 */
function readEditorConfiguration(element: Element): Map<string, SavedOption> {
  const config = new Map<string, SavedOption>()
  const saved = Array.from(element.children).find((child) => child.tagName === 'editor_configuration')
  if (saved?.getAttribute('type') !== 'Map') return config
  for (const option of Array.from(saved.children)) {
    const name = option.getAttribute('name')
    const value = option.getAttribute('value')
    if (option.tagName === 'Option' && name && value !== null) config.set(name, { type: option.getAttribute('type') ?? '', value })
  }
  return config
}

/**
 * A saved option as `QVariant::toBool` reads it: a `bool` is true where its
 * value is `true` (`QgsXmlUtils::readVariant`), and text is false where it is
 * empty, `0` or `false` in any case.
 */
function variantToBool(option: SavedOption): boolean {
  if (option.type === 'bool') return option.value === 'true'
  if (option.type === 'int' || option.type === 'uint' || option.type === 'qlonglong' || option.type === 'qulonglong') return readQtInt(option.value) !== 0
  return !['', '0', 'false'].includes(option.value.toLowerCase())
}

/**
 * The relation editor buttons a `buttons` value leaves on, as
 * `qgsFlagKeysToValue` reads it with every button as its default
 * (`src/core/qgis.h`): empty is every button and `0` none; otherwise names
 * joined by `|`, each a button or `AllButtons`, or else a whole number whose
 * bits are all buttons. Any other value is every button.
 */
function relationEditorButtons(keys: string): RelationEditorButton[] {
  if (keys === '') return [...RELATION_EDITOR_BUTTONS]
  if (keys === '0') return []
  const names = keys.split('|').map((key) => key.trim())
  if (names.every((name) => name === 'AllButtons' || (RELATION_EDITOR_BUTTONS as readonly string[]).includes(name))) {
    return names.includes('AllButtons') ? [...RELATION_EDITOR_BUTTONS] : RELATION_EDITOR_BUTTONS.filter((button) => names.includes(button))
  }
  if (/^\s*[+-]?\d+\s*$/.test(keys)) {
    const bits = readQtInt(keys)
    if (bits > 0 && (bits & ~0xfe) === 0) return RELATION_EDITOR_BUTTONS.filter((_, index) => (bits & (2 << index)) !== 0)
  }
  return [...RELATION_EDITOR_BUTTONS]
}

/** A whole number as Qt's `QString::toInt` reads one, 0 where it reads none. */
function readQtInt(value: string): number {
  const text = value.trim()
  if (!/^[+-]?\d+$/.test(text)) return 0
  const number = Number(text)
  return Number.isSafeInteger(number) && Math.abs(number) <= 2147483647 ? number : 0
}

/** Whether an element's `showLabel` leaves its label shown: absent, or a number other than zero. */
function showsLabel(element: Element): boolean {
  const showLabel = element.getAttribute('showLabel')
  if (showLabel === null) return true
  const shown = Number.parseInt(showLabel, 10)
  return Number.isFinite(shown) && shown !== 0
}

/**
 * An element's text as QGIS reads it, `QDomElement::text`: the text of every
 * text node inside it, in order. QGIS reads a project without the text nodes
 * that hold only white space (`QDomDocument::setContent`), such as the line
 * breaks QGIS writes around the `<labelStyle>` it saves before the text, so
 * those are skipped.
 */
function ownText(element: Element): string {
  let text = ''
  const walk = (node: Node): void => {
    for (const child of Array.from(node.childNodes)) {
      if (child.nodeType === 3 || child.nodeType === 4) {
        const data = child.nodeValue ?? ''
        if (!/^[ \t\r\n]*$/.test(data)) text += data
      } else if (child.nodeType === 1) walk(child)
    }
  }
  walk(element)
  return text
}

/** The title QGIS shows for a container, or null where it shows none. */
function shownTitle(container: Element, topLevel: boolean): string | null {
  const title = container.getAttribute('name')?.trim()
  if (!title) return null
  const kind = containerKind(container, topLevel)
  if (kind === 'Tab') return topLevel ? title : null
  if (kind === 'Row') return null
  return showsLabel(container) ? title : null
}

/** Whether QGIS opens the form with the container closed: a group box whose `collapsed` is a number other than zero. */
function startsCollapsed(container: Element, topLevel: boolean): boolean {
  if (containerKind(container, topLevel) !== 'GroupBox') return false
  const collapsed = Number.parseInt(container.getAttribute('collapsed') ?? '', 10)
  return Number.isFinite(collapsed) && collapsed !== 0
}

function containerKind(container: Element, topLevel: boolean): 'Tab' | 'GroupBox' | 'Row' {
  const type = container.getAttribute('type')
  if (type !== null) return type === 'Tab' || type === 'Row' ? type : 'GroupBox'
  const groupBox = Number.parseInt(container.getAttribute('groupBox') ?? '', 10)
  if (Number.isFinite(groupBox)) return groupBox !== 0 ? 'GroupBox' : 'Tab'
  return topLevel ? 'Tab' : 'GroupBox'
}
