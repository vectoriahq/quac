import { parseDataDefinedEditable } from './parseDataDefinedEditable.ts'

import type { LayerFormLayout } from '../model/QgsProject.ts'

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
 * Relation, action, text, HTML, QML and spacer elements are skipped, as are
 * collapsed expressions, columns and label styles. A field placed twice keeps
 * its first place.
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

  const fields: LayerFormLayout['fields'] = []
  const placed = new Set<string>()
  collectFields(form, [], [], [], fields, placed)
  const editable = parseDataDefinedEditable(maplayer)
  return {
    fields: fields.map((field) => {
      const editableWhen = editable.get(field.name)
      return editableWhen ? { ...field, editableWhen } : field
    })
  }
}

function collectFields(parent: Element, visibleWhen: string[], section: string[], sectionCollapsed: boolean[], fields: LayerFormLayout['fields'], placed: Set<string>): void {
  for (const child of Array.from(parent.children)) {
    if (child.tagName === 'attributeEditorField') {
      const name = child.getAttribute('name')?.trim()
      if (!name || placed.has(name)) continue
      placed.add(name)
      fields.push({ name, visibleWhen, ...(section.length > 0 ? { section } : {}), ...(sectionCollapsed.includes(true) ? { sectionCollapsed } : {}) })
    } else if (child.tagName === 'attributeEditorContainer') {
      const expression = child.getAttribute('visibilityExpression')?.trim()
      const enabled = Number.parseInt(child.getAttribute('visibilityExpressionEnabled') ?? '', 10)
      const inside = expression && Number.isFinite(enabled) && enabled !== 0 ? [...visibleWhen, expression] : visibleWhen
      const topLevel = parent.tagName === 'attributeEditorForm'
      const title = shownTitle(child, topLevel)
      if (title) collectFields(child, inside, [...section, title], [...sectionCollapsed, startsCollapsed(child, topLevel)], fields, placed)
      else collectFields(child, inside, section, sectionCollapsed, fields, placed)
    }
  }
}

/** The title QGIS shows for a container, or null where it shows none. */
function shownTitle(container: Element, topLevel: boolean): string | null {
  const title = container.getAttribute('name')?.trim()
  if (!title) return null
  const kind = containerKind(container, topLevel)
  if (kind === 'Tab') return topLevel ? title : null
  if (kind === 'Row') return null
  const showLabel = container.getAttribute('showLabel')
  if (showLabel === null) return title
  const shown = Number.parseInt(showLabel, 10)
  return Number.isFinite(shown) && shown !== 0 ? title : null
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
