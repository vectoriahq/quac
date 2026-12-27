import '../tests/xmlParser.ts'

import { describe, expect, it } from 'vitest'

import { QUAC_FORM_ITEMS_FIELD, readCollectionFormLayout } from './normalizedProject.ts'
import { generateStacCatalogue } from './stacCatalogue.ts'
import { parseQgsXml } from '../parse/parseQgsXml.ts'
import { readQgisExpression } from '../parse/qgisExpression.ts'

import type { StacCollection, TableColumn } from '../model/Stac.ts'

/**
 * QGIS's Drag and Drop Designer form, through to `quac:form_order`,
 * `quac:visible_when`, `quac:form_section` and `quac:in_form` and back out again. The container and
 * field elements carry the attributes QGIS writes (`QgsAttributeEditorContainer::saveConfiguration`
 * and `QgsAttributeEditorField::saveConfiguration`), as the `tablayout` form of
 * `tests/testdata/project_translation/points_translation.qgs` in `qgis/QGIS@master`
 * does: a Tab holding fields and a GroupBox.
 */

const LAYER_TREE =
  '<layer-tree-group><layer-tree-layer id="assets_1" checked="Qt::Checked" name="Assets"/></layer-tree-group>'

const FIELDS = ['asset_id', 'condition', 'notes', 'repair_notes', 'removed_on']

function fieldXml(name: string): string {
  return `<attributeEditorField horizontalStretch="0" index="${FIELDS.indexOf(name)}" name="${name}" showLabel="1" verticalStretch="0"/>`
}

function containerXml(
  name: string,
  type: 'Tab' | 'GroupBox' | 'Row',
  expression: { enabled: boolean, text: string },
  children: string
): string {
  const text = expression.text.replaceAll('"', '&quot;')
  return `<attributeEditorContainer collapsed="0" collapsedExpression="" collapsedExpressionEnabled="0" columnCount="1" groupBox="${type === 'GroupBox' ? 1 : 0}" horizontalStretch="0" name="${name}" showLabel="1" type="${type}" verticalStretch="0" visibilityExpression="${text}" visibilityExpressionEnabled="${expression.enabled ? 1 : 0}">${children}</attributeEditorContainer>`
}

const NO_EXPRESSION = { enabled: false, text: '' }

function layerXml(layout: string, tree: string): string {
  return '<fieldConfiguration>'
    + FIELDS.map((name) => `<field name="${name}" configurationFlags="NoFlag"><editWidget type="TextEdit"><config><Option/></config></editWidget></field>`).join('')
    + '</fieldConfiguration>'
    + `<editorlayout>${layout}</editorlayout>`
    + `<attributeEditorForm>${tree}</attributeEditorForm>`
}

function projectFor(layerBody: string) {
  return parseQgsXml(
    '<?xml version="1.0" encoding="UTF-8"?>'
    + '<qgis version="3.44.8-Solothurn" projectname="Form">'
    + '<projectCrs><spatialrefsys><authid>EPSG:4326</authid></spatialrefsys></projectCrs>'
    + '<projectlayers><maplayer type="vector" geometry="Point">'
    + '<id>assets_1</id><layername>Assets</layername>'
    + '<datasource>./assets.geojson</datasource><provider>ogr</provider>'
    + '<srs><spatialrefsys><authid>EPSG:4326</authid></spatialrefsys></srs>'
    + layerBody
    + '</maplayer></projectlayers>'
    + LAYER_TREE
    + '</qgis>'
  )
}

function collectionFor(layout: string, tree: string): StacCollection {
  return generateStacCatalogue(projectFor(layerXml(layout, tree))).collections![0]!
}

function column(collection: StacCollection, name: string): TableColumn {
  return (collection['table:columns'] as TableColumn[]).find((entry) => entry.name === name)!
}

const REPAIR_BOX = containerXml('Repair', 'GroupBox', { enabled: true, text: '"condition" = \'P\'' }, fieldXml('repair_notes'))

describe('a Drag and Drop Designer form', () => {
  it('writes the placed fields in the layout\'s order, and the expression of the box around a field', () => {
    const collection = collectionFor('tablayout', fieldXml('asset_id') + fieldXml('condition') + fieldXml('notes') + REPAIR_BOX + fieldXml('removed_on'))

    expect(collection['quac:form_order']).toEqual(['asset_id', 'condition', 'notes', 'repair_notes', 'removed_on'])
    expect(column(collection, 'repair_notes')['quac:visible_when']).toEqual(['"condition" = \'P\''])
    expect(column(collection, 'notes')['quac:visible_when']).toBeUndefined()
    expect(column(collection, 'notes')['quac:in_form']).toBeUndefined()
  })

  it('keeps the order of the layout where it differs from the order of the fields', () => {
    const collection = collectionFor('tablayout', fieldXml('notes') + fieldXml('asset_id'))

    expect(collection['quac:form_order']).toEqual(['notes', 'asset_id'])
  })

  it('chains the expressions of nested containers, outermost first', () => {
    const tree = containerXml(
      'Details',
      'Tab',
      { enabled: true, text: '"asset_id" IS NOT NULL' },
      fieldXml('asset_id')
      + containerXml('Poor', 'GroupBox', { enabled: true, text: '"condition" = \'P\'' }, fieldXml('repair_notes')
        + containerXml('Removed', 'Row', { enabled: true, text: '"notes" IS NOT NULL' }, fieldXml('removed_on')))
    )
    const collection = collectionFor('tablayout', tree + fieldXml('condition') + fieldXml('notes'))

    expect(column(collection, 'asset_id')['quac:visible_when']).toEqual(['"asset_id" IS NOT NULL'])
    expect(column(collection, 'repair_notes')['quac:visible_when']).toEqual(['"asset_id" IS NOT NULL', '"condition" = \'P\''])
    expect(column(collection, 'removed_on')['quac:visible_when']).toEqual(['"asset_id" IS NOT NULL', '"condition" = \'P\'', '"notes" IS NOT NULL'])
    expect(column(collection, 'condition')['quac:visible_when']).toBeUndefined()
  })

  it('lists no expression for a container without an enabled one, but still goes through it', () => {
    const tree = containerXml(
      'Details',
      'Tab',
      NO_EXPRESSION,
      containerXml('Poor', 'GroupBox', { enabled: true, text: '"condition" = \'P\'' }, fieldXml('repair_notes'))
      + containerXml('Left over', 'GroupBox', { enabled: false, text: '"condition" = \'G\'' }, fieldXml('notes'))
      + containerXml('Blank', 'GroupBox', { enabled: true, text: '  ' }, fieldXml('asset_id'))
    )
    const collection = collectionFor('tablayout', tree + fieldXml('condition') + fieldXml('removed_on'))

    expect(collection['quac:form_order']).toEqual(['repair_notes', 'notes', 'asset_id', 'condition', 'removed_on'])
    expect(column(collection, 'repair_notes')['quac:visible_when']).toEqual(['"condition" = \'P\''])
    expect(column(collection, 'notes')['quac:visible_when']).toBeUndefined()
    expect(column(collection, 'asset_id')['quac:visible_when']).toBeUndefined()
  })

  it('keeps an expression the reader cannot read, as QGIS wrote it', () => {
    const unreadable = 'geom_to_wkt($geometry) = \'POINT(0 0)\''
    expect(readQgisExpression(unreadable)).toBeNull()

    const collection = collectionFor('tablayout', fieldXml('asset_id') + containerXml('Odd', 'GroupBox', { enabled: true, text: unreadable }, fieldXml('notes')))

    expect(column(collection, 'notes')['quac:visible_when']).toEqual([unreadable])
    expect(readCollectionFormLayout(collection)?.fields.find((field) => field.name === 'notes')?.visibleWhen).toEqual([unreadable])
  })

  it('marks a field the layout does not place', () => {
    const collection = collectionFor('tablayout', fieldXml('asset_id') + fieldXml('condition'))

    expect(column(collection, 'notes')['quac:in_form']).toBe(false)
    expect(column(collection, 'repair_notes')['quac:in_form']).toBe(false)
    expect(column(collection, 'asset_id')['quac:in_form']).toBeUndefined()
    expect(readCollectionFormLayout(collection)?.unplaced).toEqual(['notes', 'repair_notes', 'removed_on'])
  })

  it('ignores relation editors and other elements, and keeps a field\'s first place', () => {
    const tree = '<attributeEditorRelation name="inspections" relation="r1" showLabel="1"/>'
      + '<attributeEditorTextElement name="Heading" showLabel="1"/>'
      + fieldXml('asset_id')
      + containerXml('Again', 'GroupBox', { enabled: true, text: '1 = 2' }, fieldXml('asset_id') + fieldXml('notes'))
    const collection = collectionFor('tablayout', tree)

    expect(collection['quac:form_order']).toEqual(['asset_id', 'notes'])
    expect(column(collection, 'asset_id')['quac:visible_when']).toBeUndefined()
    expect(column(collection, 'notes')['quac:visible_when']).toEqual(['1 = 2'])
  })
})

describe('a form that is not a Drag and Drop Designer form', () => {
  it.each(['generatedlayout', 'uifilelayout', ''])('ignores a saved tree under the %j layout', (layout) => {
    const collection = collectionFor(layout, fieldXml('asset_id') + REPAIR_BOX)

    expect(collection['quac:form_order']).toBeUndefined()
    for (const name of FIELDS) {
      expect(column(collection, name)['quac:visible_when']).toBeUndefined()
      expect(column(collection, name)['quac:in_form']).toBeUndefined()
    }
    expect(readCollectionFormLayout(collection)).toBeNull()
    expect(projectFor(layerXml(layout, REPAIR_BOX)).layers[0]!.formLayout).toBeNull()
  })

  it('ignores a layer with no editorlayout at all', () => {
    const body = layerXml('tablayout', REPAIR_BOX).replace('<editorlayout>tablayout</editorlayout>', '')

    expect(projectFor(body).layers[0]!.formLayout).toBeNull()
  })

  it('reads a tablayout with an empty tree as no layout, because QGIS then places every field', () => {
    const collection = collectionFor('tablayout', '')

    expect(collection['quac:form_order']).toBeUndefined()
    expect(column(collection, 'notes')['quac:in_form']).toBeUndefined()
  })
})

describe('quac:form_section', () => {
  /** A container as QGIS writes it, with the kind and label attributes given and no expression. */
  function boxXml(name: string, attributes: string, children: string): string {
    return `<attributeEditorContainer columnCount="1" name="${name}" ${attributes} visibilityExpression="" visibilityExpressionEnabled="0">${children}</attributeEditorContainer>`
  }

  it('lists the titles of the tabs and group boxes around a field, outermost first', () => {
    const collection = collectionFor('tablayout', containerXml('Site', 'Tab', NO_EXPRESSION, fieldXml('asset_id') + containerXml('Access', 'GroupBox', NO_EXPRESSION, fieldXml('notes'))) + fieldXml('condition'))

    expect(column(collection, 'asset_id')['quac:form_section']).toEqual(['Site'])
    expect(column(collection, 'notes')['quac:form_section']).toEqual(['Site', 'Access'])
    expect(column(collection, 'condition')['quac:form_section']).toBeUndefined()
    expect(readCollectionFormLayout(collection)?.fields.find((field) => field.name === 'notes')?.section).toEqual(['Site', 'Access'])
  })

  it('leaves out a group box whose label is hidden, a row, a tab inside another container and a blank name', () => {
    const collection = collectionFor('tablayout',
      boxXml('Hidden', 'groupBox="1" type="GroupBox" showLabel="0"', fieldXml('asset_id'))
      + boxXml('Line', 'groupBox="0" type="Row" showLabel="1"', fieldXml('condition'))
      + boxXml('Outer', 'groupBox="1" type="GroupBox" showLabel="1"', boxXml('Inner', 'groupBox="0" type="Tab" showLabel="1"', fieldXml('notes')))
      + boxXml('  ', 'groupBox="1" type="GroupBox" showLabel="1"', fieldXml('repair_notes')))

    expect(column(collection, 'asset_id')['quac:form_section']).toBeUndefined()
    expect(column(collection, 'condition')['quac:form_section']).toBeUndefined()
    expect(column(collection, 'notes')['quac:form_section']).toEqual(['Outer'])
    expect(column(collection, 'repair_notes')['quac:form_section']).toBeUndefined()
  })

  it('reads a container\'s kind from groupBox without a type, and from its place without either', () => {
    const collection = collectionFor('tablayout',
      boxXml('Legacy tab', 'groupBox="0"', fieldXml('asset_id') + boxXml('Nested', '', fieldXml('notes')) + boxXml('Legacy nested tab', 'groupBox="0"', fieldXml('condition')))
      + boxXml('Bare', '', fieldXml('repair_notes'))
      + boxXml('Odd', 'type="Card" showLabel="yes"', fieldXml('removed_on')))

    expect(column(collection, 'asset_id')['quac:form_section']).toEqual(['Legacy tab'])
    expect(column(collection, 'notes')['quac:form_section']).toEqual(['Legacy tab', 'Nested'])
    expect(column(collection, 'condition')['quac:form_section']).toEqual(['Legacy tab'])
    expect(column(collection, 'repair_notes')['quac:form_section']).toEqual(['Bare'])
    expect(column(collection, 'removed_on')['quac:form_section']).toBeUndefined()
  })
})

describe('quac:form_section_collapsed', () => {
  function boxXml(name: string, attributes: string, children: string): string {
    return `<attributeEditorContainer columnCount="1" name="${name}" ${attributes} visibilityExpression="" visibilityExpressionEnabled="0">${children}</attributeEditorContainer>`
  }

  it('says which group boxes around a field start closed, one entry per title', () => {
    const collection = collectionFor('tablayout',
      boxXml('Site', 'groupBox="0" type="Tab" collapsed="0"', fieldXml('asset_id') + boxXml('Access', 'groupBox="1" type="GroupBox" collapsed="1"', fieldXml('notes')))
      + boxXml('Repairs', 'groupBox="1" type="GroupBox" collapsed="0"', fieldXml('repair_notes')))

    expect(column(collection, 'notes')['quac:form_section_collapsed']).toEqual([false, true])
    expect(column(collection, 'asset_id')['quac:form_section_collapsed']).toBeUndefined()
    expect(column(collection, 'repair_notes')['quac:form_section_collapsed']).toBeUndefined()
    const fields = readCollectionFormLayout(collection)?.fields
    expect(fields?.find((field) => field.name === 'notes')?.sectionCollapsed).toEqual([false, true])
    expect(fields?.find((field) => field.name === 'asset_id')?.sectionCollapsed).toBeUndefined()
  })

  it('reads any number but zero as collapsed, and never a tab or a group box with no title', () => {
    const collection = collectionFor('tablayout',
      boxXml('Tab', 'groupBox="0" type="Tab" collapsed="1"', fieldXml('asset_id'))
      + boxXml('Two', 'groupBox="1" type="GroupBox" collapsed="2"', fieldXml('condition'))
      + boxXml('Word', 'groupBox="1" type="GroupBox" collapsed="true"', fieldXml('notes'))
      + boxXml('Untitled', 'groupBox="1" type="GroupBox" showLabel="0" collapsed="1"', fieldXml('repair_notes')))

    expect(column(collection, 'asset_id')['quac:form_section_collapsed']).toBeUndefined()
    expect(column(collection, 'condition')['quac:form_section_collapsed']).toEqual([true])
    expect(column(collection, 'notes')['quac:form_section_collapsed']).toBeUndefined()
    expect(column(collection, 'repair_notes')['quac:form_section_collapsed']).toBeUndefined()
  })

  it('keeps each entry beside its title when a catalogue holds a blank title or a value that is not true', () => {
    const collection = {
      'quac:form_order': ['a', 'b', 'c'],
      'table:columns': [
        { name: 'a', 'quac:form_section': ['', 'Site', 'Access'], 'quac:form_section_collapsed': [true, false, true] },
        { name: 'b', 'quac:form_section': ['Site'], 'quac:form_section_collapsed': ['true'] },
        { name: 'c', 'quac:form_section': ['Site'], 'quac:form_section_collapsed': true }
      ]
    } as unknown as StacCollection

    const fields = readCollectionFormLayout(collection)?.fields
    expect(fields?.[0]).toEqual({ name: 'a', visibleWhen: [], section: ['Site', 'Access'], sectionCollapsed: [false, true] })
    expect(fields?.[1]).toEqual({ name: 'b', visibleWhen: [], section: ['Site'] })
    expect(fields?.[2]).toEqual({ name: 'c', visibleWhen: [], section: ['Site'] })
  })
})

describe('quac:form_section_color', () => {
  function boxXml(name: string, attributes: string, children: string): string {
    return `<attributeEditorContainer columnCount="1" name="${name}" ${attributes} visibilityExpression="" visibilityExpressionEnabled="0">${children}</attributeEditorContainer>`
  }

  it('gives the colours of the tabs and group boxes around a field, one entry per title, null where one has none', () => {
    const collection = collectionFor('tablayout',
      boxXml('Site', 'type="Tab" backgroundColor="#ffff99"', fieldXml('asset_id')
        + boxXml('Access', 'type="GroupBox"', fieldXml('condition')
          + boxXml('Gate', 'type="GroupBox" backgroundColor="#d0e8ff"', fieldXml('notes'))))
      + boxXml('Repairs', 'type="Tab"', fieldXml('repair_notes') + boxXml('Removal', 'type="GroupBox" backgroundColor="#ff0000"', fieldXml('removed_on'))))

    expect(column(collection, 'asset_id')['quac:form_section_color']).toEqual(['#ffff99'])
    expect(column(collection, 'condition')['quac:form_section_color']).toEqual(['#ffff99', null])
    expect(column(collection, 'notes')['quac:form_section_color']).toEqual(['#ffff99', null, '#d0e8ff'])
    expect(column(collection, 'repair_notes')).not.toHaveProperty('quac:form_section_color')
    expect(column(collection, 'removed_on')['quac:form_section_color']).toEqual([null, '#ff0000'])
    const fields = readCollectionFormLayout(JSON.parse(JSON.stringify(collection)) as StacCollection)?.fields
    expect(fields?.map((field) => field.sectionColor)).toEqual([['#ffff99'], ['#ffff99', null], ['#ffff99', null, '#d0e8ff'], undefined, [null, '#ff0000']])
  })

  it('leaves out the colour of a container that shows no title, and keeps the rest in step with their titles', () => {
    const collection = collectionFor('tablayout',
      boxXml('Untitled', 'type="GroupBox" showLabel="0" backgroundColor="#ffff99"', fieldXml('asset_id') + boxXml('Inner', 'type="GroupBox" backgroundColor="#d0e8ff"', fieldXml('condition')))
      + boxXml('Tab', 'type="Tab" backgroundColor="#ff0000"',
        boxXml('Row', 'type="Row" backgroundColor="#ffff99"', fieldXml('notes'))
        + boxXml('Nested tab', 'type="Tab" backgroundColor="#ffff99"', fieldXml('repair_notes'))
        + boxXml('', 'type="GroupBox" backgroundColor="#ffff99"', fieldXml('removed_on'))))

    expect(column(collection, 'asset_id')).not.toHaveProperty('quac:form_section_color')
    expect(column(collection, 'condition')).toMatchObject({ 'quac:form_section': ['Inner'], 'quac:form_section_color': ['#d0e8ff'] })
    for (const name of ['notes', 'repair_notes', 'removed_on']) {
      expect(column(collection, name)).toMatchObject({ 'quac:form_section': ['Tab'], 'quac:form_section_color': ['#ff0000'] })
    }
  })

  // What QGIS 3.34.4 reads each as: the hex forms as these colours, the name as yellow, and the rest as no colour.
  it.each([
    ['#FFFF99', '#ffff99'], ['#ff9', '#ffff99'], ['#80ff0000', '#ff0000'], ['#00ff0000', '#ff0000'], ['#ffffff999', '#ffff99'], ['#ffffffff9999', '#ffff99'],
    ['yellow', null], ['', null], ['#ffff9', null], ['#ggg', null], ['ffff99', null], [' #ffff99', null], ['#ffff99 ', null], ['255,255,153,255', null]
  ])('reads backgroundColor="%s" as %s', (written, color) => {
    const collection = collectionFor('tablayout', boxXml('Site', `type="Tab" backgroundColor="${written}"`, fieldXml('asset_id')))

    expect(column(collection, 'asset_id')['quac:form_section_color']).toEqual(color === null ? undefined : [color])
  })

  it('gives the colours around an item, as a field\'s', () => {
    const box = boxXml('Repair', 'type="GroupBox" backgroundColor="#ffff99"', textXml('', '0', 'x'))
    const collection = collectionFor('tablayout', fieldXml('asset_id') + boxXml('Asset', 'type="Tab"', textXml('', '0', 'y') + box))

    expect(collection['quac:form_items']).toEqual([
      { type: 'text', after: 'asset_id', section: ['Asset'], text: 'y' },
      { type: 'text', after: 'asset_id', section: ['Asset', 'Repair'], section_color: [null, '#ffff99'], text: 'x' }
    ])
    expect(readCollectionFormLayout(collection)?.items?.map((item) => item.sectionColor)).toEqual([undefined, [null, '#ffff99']])
  })

  it('keeps each entry beside its title when a catalogue holds a blank title or a value that is not a colour', () => {
    const collection = {
      'quac:form_order': ['a', 'b', 'c', 'd'],
      'table:columns': [
        { name: 'a', 'quac:form_section': ['', 'Site', 'Access'], 'quac:form_section_color': ['#ff0000', null, '#FFFF99'] },
        { name: 'b', 'quac:form_section': ['Site'], 'quac:form_section_color': ['yellow'] },
        { name: 'c', 'quac:form_section': ['Site'], 'quac:form_section_color': '#ffff99' },
        { name: 'd', 'quac:form_section': ['Site', 'Access'], 'quac:form_section_color': ['#ffff99'] }
      ]
    } as unknown as StacCollection

    expect(readCollectionFormLayout(collection)?.fields).toEqual([
      { name: 'a', visibleWhen: [], section: ['Site', 'Access'], sectionColor: [null, '#ffff99'] },
      { name: 'b', visibleWhen: [], section: ['Site'] },
      { name: 'c', visibleWhen: [], section: ['Site'] },
      { name: 'd', visibleWhen: [], section: ['Site', 'Access'], sectionColor: ['#ffff99', null] }
    ])
  })
})

describe('readCollectionFormLayout', () => {
  it('round trips the order, the chains and the unplaced columns', () => {
    const collection = collectionFor('tablayout', fieldXml('notes') + REPAIR_BOX + fieldXml('asset_id'))

    expect(readCollectionFormLayout(collection)).toEqual({
      fields: [
        { name: 'notes', visibleWhen: [] },
        { name: 'repair_notes', visibleWhen: ['"condition" = \'P\''], section: ['Repair'] },
        { name: 'asset_id', visibleWhen: [] }
      ],
      unplaced: ['condition', 'removed_on']
    })
  })

  it('reads the same layout after the Collection has been through JSON', () => {
    const collection = collectionFor('tablayout', fieldXml('asset_id') + REPAIR_BOX)

    expect(readCollectionFormLayout(JSON.parse(JSON.stringify(collection)) as StacCollection)).toEqual(readCollectionFormLayout(collection))
  })

  it('is null for a Collection with no layout', () => {
    expect(readCollectionFormLayout(collectionFor('generatedlayout', ''))).toBeNull()
    expect(readCollectionFormLayout({ 'quac:form_order': 'asset_id' } as unknown as StacCollection)).toBeNull()
  })

  it('skips what is not usable in a hand-written Collection', () => {
    const collection = {
      'quac:form_order': ['a', 3, '  ', 'a', 'b', 'c'],
      'table:columns': [
        { name: 'a', 'quac:visible_when': ['x = 1', '', 7, '  y = 2  '], 'quac:form_section': [' Site ', '', 4] },
        { name: 'b', 'quac:visible_when': 'x = 1', 'quac:form_section': [''] },
        { name: 'c', 'quac:in_form': false },
        { name: 'd', 'quac:in_form': false },
        { name: 'e', 'quac:in_form': true },
        null
      ]
    } as unknown as StacCollection

    expect(readCollectionFormLayout(collection)).toEqual({
      fields: [
        { name: 'a', visibleWhen: ['x = 1', 'y = 2'], section: ['Site'] },
        { name: 'b', visibleWhen: [] },
        { name: 'c', visibleWhen: [] }
      ],
      unplaced: ['d']
    })
  })
})

/**
 * The text, HTML and spacer elements carry the attributes `QgsAttributeEditorElement::toDomElement`
 * writes and each element's `saveConfiguration` (`src/core/editform/`, `qgis/QGIS@master`,
 * read 2026-12-08): a text's and an HTML's content as the element's text, after
 * the `<labelStyle>` it writes first, and a spacer's `drawLine`.
 */
const LABEL_STYLE = '<labelStyle labelColor="0,0,0,255,rgb:0,0,0,1" overrideLabelColor="0" overrideLabelFont="0">\n  <labelFont description="Sans Serif,9,-1,5,50,0,0,0,0,0" italic="0" bold="0" underline="0" strikethrough="0" style=""/>\n</labelStyle>'

function textXml(name: string, showLabel: string | null, text: string): string {
  return `<attributeEditorTextElement name="${name}"${showLabel === null ? '' : ` showLabel="${showLabel}"`} horizontalStretch="0" verticalStretch="0">\n${LABEL_STYLE}${text}</attributeEditorTextElement>`
}

function htmlXml(name: string, showLabel: string, html: string): string {
  return `<attributeEditorHtmlElement name="${name}" showLabel="${showLabel}" horizontalStretch="0" verticalStretch="0">${LABEL_STYLE}${html.replaceAll('&', '&amp;').replaceAll('<', '&lt;').replaceAll('"', '&quot;')}</attributeEditorHtmlElement>`
}

function spacerXml(drawLine: string): string {
  return `<attributeEditorSpacerElement name="Spacer" showLabel="1" horizontalStretch="0" verticalStretch="0" drawLine="${drawLine}">${LABEL_STYLE}</attributeEditorSpacerElement>`
}

describe('quac:form_items', () => {
  it('writes text, HTML and spacers in the form\'s order, each after the field before it', () => {
    const tree = textXml('Intro', '0', 'Check the asset first.')
      + fieldXml('asset_id')
      + textXml('Asset', '1', 'Asset [% "asset_id" %]')
      + spacerXml('1')
      + containerXml('Repair', 'GroupBox', { enabled: true, text: '"condition" = \'P\'' }, htmlXml('How', '1', '<p>Fix <b>it</b></p>') + fieldXml('repair_notes') + spacerXml('0'))
    const collection = collectionFor('tablayout', tree)

    expect(collection['quac:form_items']).toEqual([
      { type: 'text', text: 'Check the asset first.' },
      { type: 'text', after: 'asset_id', label: 'Asset', text: 'Asset [% "asset_id" %]' },
      { type: 'spacer', after: 'asset_id', line: true },
      { type: 'html', after: 'asset_id', label: 'How', section: ['Repair'], visible_when: ['"condition" = \'P\''], html: '<p>Fix <b>it</b></p>' },
      { type: 'spacer', after: 'repair_notes', section: ['Repair'], visible_when: ['"condition" = \'P\''] }
    ])
  })

  it('labels a text or HTML only where its name is not blank and its label is shown, reading showLabel as QGIS does', () => {
    const tree = textXml('Shown', null, 'a') + textXml('Hidden', '0', 'b') + textXml('Not a number', 'yes', 'c') + textXml('  ', '1', 'd') + htmlXml('Two', '2', 'e')
    const items = collectionFor('tablayout', fieldXml('asset_id') + tree)['quac:form_items'] as Array<{ label?: string }>

    expect(items.map((item) => item.label)).toEqual(['Shown', undefined, undefined, undefined, 'Two'])
  })

  it('keeps a text\'s white space inside its words, and drops the white space around the label style', () => {
    const items = collectionFor('tablayout', fieldXml('asset_id') + textXml('', '0', '  Two\n lines  '))['quac:form_items'] as Array<{ text?: string }>

    expect(items[0]!.text).toBe('  Two\n lines  ')
  })

  it('gives the collapsed group boxes around an item, as a field\'s', () => {
    const box = containerXml('Repair', 'GroupBox', NO_EXPRESSION, textXml('', '0', 'x')).replace('collapsed="0"', 'collapsed="1"')
    const items = collectionFor('tablayout', fieldXml('asset_id') + containerXml('Asset', 'Tab', NO_EXPRESSION, box))['quac:form_items']

    expect(items).toEqual([{ type: 'text', after: 'asset_id', section: ['Asset', 'Repair'], section_collapsed: [false, true], text: 'x' }])
  })

  it('writes nothing for a form with no such item, and skips relation, action and QML elements', () => {
    const tree = fieldXml('asset_id')
      + '<attributeEditorRelation name="inspections" relation="r1" showLabel="1"/>'
      + '<attributeEditorAction name="{0b0e8c1c-6f3a-4c39-9d0c-6b2f9b7d1a10}" showLabel="1"/>'
      + '<attributeEditorQmlElement name="Chart" showLabel="1">Item {}</attributeEditorQmlElement>'

    expect(collectionFor('tablayout', tree)).not.toHaveProperty('quac:form_items')
    expect(collectionFor('generatedlayout', textXml('Intro', '1', 'x'))).not.toHaveProperty('quac:form_items')
  })
})

describe('quac:show_label', () => {
  it('is false for a placed field whose label is hidden, reading a value that is not a number as hidden', () => {
    const tree = fieldXml('asset_id').replace('showLabel="1"', 'showLabel="0"')
      + fieldXml('condition').replace('showLabel="1"', 'showLabel="no"')
      + fieldXml('notes').replace(' showLabel="1"', '')
      + fieldXml('repair_notes')
    const collection = collectionFor('tablayout', tree)

    expect(column(collection, 'asset_id')['quac:show_label']).toBe(false)
    expect(column(collection, 'condition')['quac:show_label']).toBe(false)
    expect(column(collection, 'notes')['quac:show_label']).toBeUndefined()
    expect(column(collection, 'repair_notes')['quac:show_label']).toBeUndefined()
    expect(column(collection, 'removed_on')['quac:show_label']).toBeUndefined()
  })
})

describe('readCollectionFormLayout, for form items and labels', () => {
  it('round trips the items and a hidden label', () => {
    const tree = textXml('Intro', '1', 'Hello')
      + fieldXml('asset_id').replace('showLabel="1"', 'showLabel="0"')
      + containerXml('Repair', 'GroupBox', { enabled: true, text: '"condition" = \'P\'' }, htmlXml('', '1', '<p>x</p>') + fieldXml('repair_notes') + spacerXml('1'))
    const collection = collectionFor('tablayout', tree)

    expect(readCollectionFormLayout(JSON.parse(JSON.stringify(collection)) as StacCollection)).toEqual({
      fields: [
        { name: 'asset_id', visibleWhen: [], showLabel: false },
        { name: 'repair_notes', visibleWhen: ['"condition" = \'P\''], section: ['Repair'] }
      ],
      items: [
        { type: 'text', label: 'Intro', visibleWhen: [], text: 'Hello' },
        { type: 'html', after: 'asset_id', visibleWhen: ['"condition" = \'P\''], section: ['Repair'], html: '<p>x</p>' },
        { type: 'spacer', after: 'repair_notes', visibleWhen: ['"condition" = \'P\''], section: ['Repair'], line: true }
      ],
      unplaced: ['condition', 'notes', 'removed_on']
    })
  })

  it('skips an item it cannot use in a hand-written Collection', () => {
    const collection = {
      'quac:form_order': ['a'],
      'quac:form_items': [
        null,
        'text',
        { type: 'text' },
        { type: 'html', html: 3 },
        { type: 'relation', relation: 'r1' },
        { type: 'spacer', after: 'b' },
        { type: 'spacer', after: '  ' },
        { type: 'spacer', after: ' a ', label: '  ', line: 'yes', visible_when: ['', 'x = 1'], section: [' S ', ''], section_collapsed: [true, true] },
        { type: 'text', text: '' }
      ],
      'table:columns': [{ name: 'a', 'quac:show_label': 'false' }]
    } as unknown as StacCollection

    expect(readCollectionFormLayout(collection)).toEqual({
      fields: [{ name: 'a', visibleWhen: [] }],
      items: [
        { type: 'spacer', after: 'a', visibleWhen: ['x = 1'], section: ['S'], sectionCollapsed: [true] },
        { type: 'text', visibleWhen: [], text: '' }
      ],
      unplaced: []
    })
  })

  it('has no items where the Collection lists none', () => {
    expect(readCollectionFormLayout(collectionFor('tablayout', fieldXml('asset_id')))).not.toHaveProperty('items')
  })
})

/**
 * A relation editor and an action button, as `QgsAttributeEditorRelation::saveConfiguration`
 * and `QgsAttributeEditorAction::saveConfiguration` write them (`src/core/editform/`,
 * `qgis/QGIS@master`, read 2026-12-08), and a relation editor as QGIS 3.14 and
 * older wrote it, as `tests/testdata/relations.qgs` in `qgis/QGIS@master` holds one.
 */
describe('quac:form_items, relation editors and action buttons', () => {
  const RELATION = '<relations><relation strength="Association" referencingLayer="inspections_1" referencedLayer="assets_1" name="Inspections" id="asset_inspections"><fieldRef referencingField="asset_id" referencedField="asset_id"/></relation></relations>'
  const INSPECTIONS = '<maplayer type="vector" geometry="No geometry"><id>inspections_1</id><layername>Inspections</layername><datasource>./inspections.geojson</datasource><provider>ogr</provider>'
    + '<fieldConfiguration><field name="asset_id" configurationFlags="NoFlag"/></fieldConfiguration></maplayer>'
  const ACTIONS = '<attributeactions>'
    + '<actionsetting action="https://assets.example.test/[% &quot;asset_id&quot; %]" capture="0" icon="" id="{0b9b8a91-2547-4611-9851-8279358fbe6c}" isEnabledOnlyWhenEditable="0" name="Open asset" notificationMessage="" shortTitle="" type="5"><actionScope id="Form"/></actionsetting>'
    + '<actionsetting action="print(1)" capture="0" icon="" id="{8c1d7e2a-4b5f-4a69-9e03-6f2b8d1c7a55}" isEnabledOnlyWhenEditable="0" name="Python" notificationMessage="" shortTitle="" type="1"/>'
    + '</attributeactions>'

  function relationXml(attributes: string, config: string | null): string {
    return `<attributeEditorRelation name="asset_inspections" showLabel="1" ${attributes}>${config === null ? '' : `<editor_configuration type="Map">${config}</editor_configuration>`}</attributeEditorRelation>`
  }

  function buttonsOption(value: string): string {
    return `<Option type="QString" value="${value}" name="buttons"/>`
  }

  function catalogueFor(tree: string) {
    const project = parseQgsXml(
      '<?xml version="1.0" encoding="UTF-8"?><qgis version="3.44.8-Solothurn" projectname="Form">'
      + '<projectCrs><spatialrefsys><authid>EPSG:4326</authid></spatialrefsys></projectCrs>'
      + '<layer-tree-group><layer-tree-layer id="assets_1" checked="Qt::Checked" name="Assets"/><layer-tree-layer id="inspections_1" checked="Qt::Checked" name="Inspections"/></layer-tree-group>'
      + RELATION
      + '<projectlayers><maplayer type="vector" geometry="Point"><id>assets_1</id><layername>Assets</layername><datasource>./assets.geojson</datasource><provider>ogr</provider>'
      + '<srs><spatialrefsys><authid>EPSG:4326</authid></spatialrefsys></srs>'
      + layerXml('tablayout', fieldXml('asset_id') + tree) + ACTIONS
      + '</maplayer>' + INSPECTIONS + '</projectlayers></qgis>'
    )
    return generateStacCatalogue(project)
  }

  const itemsOf = (tree: string) => catalogueFor(tree).collections![0]![QUAC_FORM_ITEMS_FIELD] as Array<Record<string, unknown>> | undefined
  const buttonsOf = (tree: string) => itemsOf(tree)?.[0]?.buttons
  const ALL = ['Link', 'Unlink', 'SaveChildEdits', 'AddChildFeature', 'DuplicateChildFeature', 'DeleteChildFeature', 'ZoomToChildFeature']

  it('writes a relation editor with its relation\'s id, its buttons and its settings', () => {
    const config = '<Option type="bool" value="true" name="allow_add_child_feature_with_no_geometry"/>' + buttonsOption('AddChildFeature|ZoomToChildFeature') + '<Option type="bool" value="false" name="show_first_feature"/>'
    expect(itemsOf(relationXml('relation="asset_inspections" forceSuppressFormPopup="0" nmRelationId="inspection_inspectors" label="Visits" relationWidgetTypeId="custom_list"', config))).toEqual([{
      type: 'relation',
      after: 'asset_id',
      label: 'Visits',
      relation: 'asset_inspections',
      buttons: ['AddChildFeature', 'ZoomToChildFeature'],
      many_to_many: 'inspection_inspectors',
      show_first_feature: false,
      allow_add_without_geometry: true,
      widget: 'custom_list'
    }])
  })

  it('writes Force hide form on add feature as form_on_add, and the filter expression as written', () => {
    const filter = (value: string) => `<Option type="QString" value="${value}" name="filter_expression"/>`
    const item = (attributes: string, config: string) => itemsOf(relationXml(`relation="asset_inspections" ${attributes}`, config))?.[0]
    expect(item('forceSuppressFormPopup="1"', filter('&quot;done&quot; = 0 '))).toMatchObject({ form_on_add: 'hide', link_filter: '"done" = 0 ' })
    expect(item('forceSuppressFormPopup="2"', filter(''))).toMatchObject({ form_on_add: 'hide' })
    for (const [attributes, config] of [['forceSuppressFormPopup="0"', filter('  ')], ['forceSuppressFormPopup="yes"', ''], ['', '']]) {
      expect(item(attributes!, config!)).not.toHaveProperty('form_on_add')
      expect(item(attributes!, config!)).not.toHaveProperty('link_filter')
    }
  })

  it('labels a relation editor with the relation\'s name where it names none, and with nothing where its label is hidden', () => {
    expect(itemsOf(relationXml('relation="asset_inspections" label="" relationWidgetTypeId="relation_editor"', null))).toEqual([{ type: 'relation', after: 'asset_id', label: 'Inspections', relation: 'asset_inspections', buttons: ALL }])
    expect(itemsOf(relationXml('relation="asset_inspections" label="Visits"', null).replace('showLabel="1"', 'showLabel="0"'))?.[0]).not.toHaveProperty('label')
  })

  it('reads the buttons as QGIS reads its flags', () => {
    const withButtons = (value: string) => buttonsOf(relationXml('relation="asset_inspections"', buttonsOption(value)))
    expect(withButtons('')).toEqual(ALL)
    expect(withButtons('0')).toEqual([])
    expect(withButtons('AllButtons')).toEqual(ALL)
    expect(withButtons('ZoomToChildFeature|Link')).toEqual(['Link', 'ZoomToChildFeature'])
    expect(withButtons('Link|Bogus')).toEqual(ALL)
    expect(withButtons('6')).toEqual(['Link', 'Unlink'])
    expect(withButtons('1')).toEqual(ALL)
  })

  it('reads the buttons QGIS 3.17 and older saved on the element', () => {
    expect(buttonsOf(relationXml('relation="asset_inspections" buttons="Link|Unlink"', null))).toEqual(['Link', 'Unlink'])
    expect(buttonsOf('<attributeEditorRelation showLabel="1" relation="asset_inspections" showUnlinkButton="1" name="asset_inspections" showLinkButton="0"/>')).toEqual(ALL.filter((button) => button !== 'Link'))
    expect(buttonsOf('<attributeEditorRelation showLabel="1" relation="asset_inspections" showSaveChildEditsButton="no" name="asset_inspections"/>')).toEqual(ALL.filter((button) => button !== 'SaveChildEdits'))
    // A configuration that names its buttons wins over the old attributes.
    expect(buttonsOf(relationXml('relation="asset_inspections" showLinkButton="0"', buttonsOption('Link')))).toEqual(['Link'])
  })

  it('leaves out a relation editor whose relation is blank, [None] or not carried', () => {
    expect(itemsOf(relationXml('relation=""', null) + relationXml('relation="[None]"', null) + relationXml('relation="other"', null))).toBeUndefined()
  })

  it('writes an action button naming the action\'s id as written, and leaves out one whose action is not carried', () => {
    const button = (uuid: string) => `<attributeEditorAction name="${uuid}" showLabel="1" horizontalStretch="0" verticalStretch="0" ActionUUID="${uuid}"/>`
    const collection = catalogueFor(button('{0B9B8A91-2547-4611-9851-8279358FBE6C}') + button('{8c1d7e2a-4b5f-4a69-9e03-6f2b8d1c7a55}') + button(''))
      .collections![0]!

    expect(collection[QUAC_FORM_ITEMS_FIELD]).toEqual([{ type: 'action', after: 'asset_id', action: '{0b9b8a91-2547-4611-9851-8279358fbe6c}' }])
    expect(readCollectionFormLayout(collection)?.items).toEqual([{ type: 'action', after: 'asset_id', visibleWhen: [], action: '{0b9b8a91-2547-4611-9851-8279358fbe6c}' }])
  })

  it('reads a relation editor back, and an action button only where quac:actions holds its action', () => {
    const collection = {
      'quac:form_order': ['a'],
      'quac:actions': [{ id: 'x', name: 'Open', address: 'https://example.test/' }],
      'quac:form_items': [
        { type: 'relation', relation: 'r1', buttons: ['ZoomToChildFeature', 'Bogus', 'Link'], many_to_many: ' ', show_first_feature: false, allow_add_without_geometry: 'yes', widget: 'w', form_on_add: 'hide', link_filter: '"a" = 1' },
        { type: 'relation', relation: 'r3', buttons: [], form_on_add: 'show', link_filter: ' ' },
        { type: 'relation', relation: 'r2' },
        { type: 'action', action: 'x' },
        { type: 'action', action: 'y' }
      ]
    } as unknown as StacCollection

    expect(readCollectionFormLayout(collection)?.items).toEqual([
      { type: 'relation', visibleWhen: [], relation: 'r1', buttons: ['Link', 'ZoomToChildFeature'], showFirstFeature: false, widget: 'w', formOnAdd: 'hide', linkFilter: '"a" = 1' },
      { type: 'relation', visibleWhen: [], relation: 'r3', buttons: [] },
      { type: 'action', visibleWhen: [], action: 'x' }
    ])
  })
})
