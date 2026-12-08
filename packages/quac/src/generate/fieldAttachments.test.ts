import '../tests/xmlParser.ts'

import { describe, expect, it } from 'vitest'

import { readCollectionFieldAttachments } from './normalizedProject.ts'
import { generateServerStacCatalogue } from './serverStacCatalogue.ts'
import { generateStacCatalogue } from './stacCatalogue.ts'
import { parseQgsXml } from '../parse/parseQgsXml.ts'

import type { TableColumn } from '../model/Stac.ts'

/**
 * QGIS's Attachment edit widget, which it registers as `ExternalResource`,
 * through to `quac:attachment` on the field's `table:columns` entry and
 * back out again.
 *
 * No `.qgs` in this repo has one, so the widget XML is authored here — the
 * same way `qgsMetadata.test.ts` authors the ValueMap widget no fixture has.
 * Its shape is the flat `<Option>` map the real QGIS-written `TextEdit` and
 * `CheckBox` configs use in `packages/quac/src/tests/fixtures/qgis/graffiti/graffiti.qgs`;
 * the key names and the two enumerations are cited beside
 * `parseFieldAttachments` in `packages/quac/src/parse/parseLayers.ts`.
 */

// A layer absent from the layer tree never reaches the catalogue.
const LAYER_TREE =
  '<layer-tree-group><layer-tree-layer id="inspections_1" checked="Qt::Checked" name="Inspections"/></layer-tree-group>'

function attachmentWidget(options: string): string {
  return `<editWidget type="ExternalResource"><config><Option type="Map">${options}</Option></config></editWidget>`
}

function projectWithFieldConfig(fieldConfigXml: string) {
  return parseQgsXml(
    '<?xml version="1.0" encoding="UTF-8"?>'
    + '<qgis version="3.44.8-Solothurn" projectname="Attachments">'
    + '<title>Attachments</title>'
    + '<projectCrs><spatialrefsys><authid>EPSG:4326</authid></spatialrefsys></projectCrs>'
    + '<projectlayers><maplayer type="vector" geometry="Point">'
    + '<id>inspections_1</id><layername>Inspections</layername>'
    + '<datasource>./inspections.geojson</datasource><provider>ogr</provider>'
    + '<srs><spatialrefsys><authid>EPSG:4326</authid></spatialrefsys></srs>'
    + `<fieldConfiguration>${fieldConfigXml}</fieldConfiguration>`
    + '</maplayer></projectlayers>'
    + LAYER_TREE
    + '</qgis>'
  )
}

function columnsFor(fieldConfigXml: string): TableColumn[] {
  const catalog = generateStacCatalogue(projectWithFieldConfig(fieldConfigXml))
  return catalog.collections![0]!['table:columns'] as TableColumn[]
}

function attachmentFor(fieldConfigXml: string, fieldName: string) {
  return columnsFor(fieldConfigXml).find((column) => column.name === fieldName)?.['quac:attachment']
}

const PHOTO_FIELD = `
  <field name="photo" configurationFlags="NoFlag">
    ${attachmentWidget(`
      <Option type="QString" value="photos" name="DefaultRoot"/>
      <Option type="int" value="1" name="DocumentViewer"/>
      <Option type="QString" value="Images (*.jpg *.jpeg *.png)" name="FileWidgetFilter"/>
      <Option type="int" value="1" name="RelativeStorage"/>
    `)}
  </field>`

const PLAIN_FIELD = `
  <field name="condition" configurationFlags="NoFlag">
    <editWidget type="TextEdit"><config><Option type="Map">
      <Option type="bool" value="false" name="IsMultiline"/>
    </Option></config></editWidget>
  </field>`

describe('quac:attachment on a table:columns entry', () => {
  it('carries every member the widget declares', () => {
    expect(attachmentFor(PHOTO_FIELD + PLAIN_FIELD, 'photo')).toEqual({
      viewer: 'image',
      filter: 'Images (*.jpg *.jpeg *.png)',
      default_root: 'photos',
      relative_storage: 'project'
    })
  })

  it('leaves a field with no Attachment widget undeclared', () => {
    const column = columnsFor(PHOTO_FIELD + PLAIN_FIELD).find((c) => c.name === 'condition')
    expect(column).toBeDefined()
    expect(column?.['quac:attachment']).toBeUndefined()
  })

  // DocumentViewer counts NoContent, Image, Web, Audio, Video from zero.
  it('reads DocumentViewer 2 as web', () => {
    const field = `<field name="photo" configurationFlags="NoFlag">${
      attachmentWidget('<Option type="int" value="2" name="DocumentViewer"/>')
    }</field>`
    expect(attachmentFor(field, 'photo')?.viewer).toBe('web')
  })

  it('writes no viewer for NoContent, which is a file the source does not show inline', () => {
    const field = `<field name="report" configurationFlags="NoFlag">${
      attachmentWidget('<Option type="int" value="0" name="DocumentViewer"/>')
    }</field>`
    const attachment = attachmentFor(field, 'report')
    expect(attachment).toBeDefined()
    expect(attachment?.viewer).toBeUndefined()
  })

  // QGIS writes an unset key as a value-less `<Option type="invalid">`, which
  // the CheckBox config in graffiti.qgs does for CheckedState.
  it('leaves a value-less option off rather than reading it as blank', () => {
    const field = `<field name="photo" configurationFlags="NoFlag">${
      attachmentWidget('<Option type="invalid" name="DefaultRoot"/><Option type="int" value="1" name="DocumentViewer"/>')
    }</field>`
    expect(attachmentFor(field, 'photo')).toEqual({ viewer: 'image', relative_storage: 'absolute' })
  })

  it('leaves a directory-picking widget undeclared, since an attachment is one file', () => {
    const field = `<field name="folder" configurationFlags="NoFlag">${
      attachmentWidget('<Option type="int" value="1" name="DocumentViewer"/><Option type="int" value="1" name="StorageMode"/>')
    }</field>`
    expect(attachmentFor(field, 'folder')).toBeUndefined()
  })

  it('declares a widget that saves one file, which is StorageMode 3', () => {
    const field = `<field name="photo" configurationFlags="NoFlag">${
      attachmentWidget('<Option type="int" value="1" name="DocumentViewer"/><Option type="int" value="3" name="StorageMode"/>')
    }</field>`
    expect(attachmentFor(field, 'photo')?.viewer).toBe('image')
  })

  it('falls back to absolute when the widget declares no RelativeStorage', () => {
    const field = `<field name="photo" configurationFlags="NoFlag">${
      attachmentWidget('<Option type="int" value="1" name="DocumentViewer"/>')
    }</field>`
    expect(attachmentFor(field, 'photo')?.relative_storage).toBe('absolute')
  })

  // The same trap parseFieldValueMaps guards: a saved alternate style embeds
  // its own <fieldConfiguration>, which can disagree with the layer's own and
  // comes first in document order here.
  it('reads the layer’s own field configuration, not a saved style’s decoy', () => {
    const project = parseQgsXml(
      '<?xml version="1.0" encoding="UTF-8"?>'
      + '<qgis version="3.44.8-Solothurn"><title>Attachments</title>'
      + '<projectlayers><maplayer type="vector" geometry="Point">'
      + '<id>inspections_1</id><layername>Inspections</layername>'
      + '<datasource>./inspections.geojson</datasource><provider>ogr</provider>'
      + '<map-layer-style-manager current="default"><map-layer-style name="Archived"><qgis>'
      + `<fieldConfiguration><field name="photo" configurationFlags="NoFlag">${
        attachmentWidget('<Option type="QString" value="decoy" name="DefaultRoot"/>')
      }</field></fieldConfiguration>`
      + '</qgis></map-layer-style></map-layer-style-manager>'
      + `<fieldConfiguration>${PHOTO_FIELD}</fieldConfiguration>`
      + '</maplayer></projectlayers>'
      + LAYER_TREE
      + '</qgis>'
    )
    const columns = generateStacCatalogue(project).collections![0]!['table:columns'] as TableColumn[]
    expect(columns.find((c) => c.name === 'photo')?.['quac:attachment']?.default_root).toBe('photos')
  })
})

/** What `readCollectionFieldAttachments` reads for a column that sets none of the storage and display settings. */
const READ_DEFAULTS = {
  storage: null,
  defaultRootExpression: null,
  viewerExpression: null,
  link: null,
  showPath: true,
  showButton: true,
  viewerWidth: null,
  viewerHeight: null
}

describe('readCollectionFieldAttachments', () => {
  it('reads back what the generator wrote', () => {
    const collection = generateStacCatalogue(projectWithFieldConfig(PHOTO_FIELD + PLAIN_FIELD)).collections![0]!
    expect(readCollectionFieldAttachments(collection)).toEqual({
      photo: {
        viewer: 'image',
        filter: 'Images (*.jpg *.jpeg *.png)',
        defaultRoot: 'photos',
        relativeStorage: 'project',
        naming: null,
        maxLongSide: null,
        maxShortSide: null,
        ...READ_DEFAULTS
      }
    })
  })

  it('returns nothing for a Collection whose columns declare no attachment', () => {
    const collection = generateStacCatalogue(projectWithFieldConfig(PLAIN_FIELD)).collections![0]!
    expect(readCollectionFieldAttachments(collection)).toEqual({})
  })

  it('ignores a column whose attachment is an array rather than an object', () => {
    const collection = { 'table:columns': [{ name: 'photo', 'quac:attachment': [] }] } as never
    expect(readCollectionFieldAttachments(collection)).toEqual({})
  })

  // A catalogue written by somebody else can have anything under the key.
  it('falls back rather than trusting a viewer or relative_storage it does not know', () => {
    const collection = {
      'table:columns': [
        { name: 'photo', 'quac:attachment': { viewer: 'hologram', relative_storage: 'sideways' } }
      ]
    } as never
    expect(readCollectionFieldAttachments(collection)).toEqual({
      photo: { viewer: null, filter: null, defaultRoot: null, relativeStorage: 'absolute', naming: null, maxLongSide: null, maxShortSide: null, ...READ_DEFAULTS }
    })
  })

  it('reads a naming expression and photo sizes, and drops a size that is not a whole number above 0', () => {
    const collection = {
      'table:columns': [
        { name: 'photo', 'quac:attachment': { viewer: 'image', relative_storage: 'project', naming: "'DCIM/a.{extension}'", max_long_side: 2000, max_short_side: 1.5 } }
      ]
    } as never
    expect(readCollectionFieldAttachments(collection).photo).toMatchObject({ naming: "'DCIM/a.{extension}'", maxLongSide: 2000, maxShortSide: null })
  })
})

/** A data-defined property of the widget, as `QgsPropertyCollection::toVariant` writes it. */
function property(name: string, expression: string, options: { active?: string, type?: string, field?: string } = {}): string {
  return `<Option type="Map" name="${name}">`
    + `<Option type="bool" value="${options.active ?? 'true'}" name="active"/>`
    + `<Option type="QString" value="${expression}" name="expression"/>`
    + (options.field !== undefined ? `<Option type="QString" value="${options.field}" name="field"/>` : '')
    + `<Option type="int" value="${options.type ?? '3'}" name="type"/>`
    + '</Option>'
}

function propertyCollection(...properties: string[]): string {
  return '<Option type="Map" name="PropertyCollection"><Option type="QString" value="" name="name"/>'
    + `<Option type="Map" name="properties">${properties.join('')}</Option>`
    + '<Option type="QString" value="collection" name="type"/></Option>'
}

function reportField(options: string): string {
  return `<field name="report" configurationFlags="NoFlag">${attachmentWidget(options)}</field>`
}

describe('quac:attachment storage and display settings', () => {
  it('writes the external storage, the link, the hidden path and button, the viewer size and the data-defined expressions, and reads them back', () => {
    const xml = reportField(
      '<Option type="int" value="2" name="DocumentViewer"/>'
      + '<Option type="int" value="480" name="DocumentViewerHeight"/>'
      + '<Option type="int" value="640" name="DocumentViewerWidth"/>'
      + '<Option type="bool" value="false" name="FileWidget"/>'
      + '<Option type="bool" value="false" name="FileWidgetButton"/>'
      + '<Option type="bool" value="true" name="FullUrl"/>'
      + propertyCollection(
        property('propertyRootPath', '\'reports/\' || &quot;zone&quot;'),
        property('documentViewerContent', '', { type: '2', field: 'kind' })
      )
      + '<Option type="int" value="0" name="RelativeStorage"/>'
      + '<Option type="QString" value="a1b2c3d" name="StorageAuthConfigId"/>'
      + '<Option type="QString" value="AWSS3" name="StorageType"/>'
      + '<Option type="QString" value="https://bucket.example.test/reports/" name="StorageUrl"/>'
      + '<Option type="bool" value="true" name="UseLink"/>'
    )
    const attachment = attachmentFor(xml, 'report')
    expect(attachment).toEqual({
      viewer: 'web',
      relative_storage: 'absolute',
      storage: { type: 'AWSS3', url: 'https://bucket.example.test/reports/' },
      default_root_expression: '\'reports/\' || "zone"',
      viewer_expression: '"kind"',
      link: 'full_path',
      show_path: false,
      show_button: false,
      viewer_width: 640,
      viewer_height: 480
    })
    const collection = generateStacCatalogue(projectWithFieldConfig(xml)).collections![0]!
    expect(readCollectionFieldAttachments(collection).report).toMatchObject({
      storage: { type: 'AWSS3', url: 'https://bucket.example.test/reports/', urlExpression: null },
      defaultRootExpression: '\'reports/\' || "zone"',
      viewerExpression: '"kind"',
      link: 'full_path',
      showPath: false,
      showButton: false,
      viewerWidth: 640,
      viewerHeight: 480
    })
  })

  it('writes none of them for the settings QGIS starts a widget with', () => {
    const attachment = attachmentFor(reportField(
      '<Option type="int" value="0" name="DocumentViewer"/><Option type="int" value="0" name="DocumentViewerHeight"/><Option type="int" value="0" name="DocumentViewerWidth"/>'
      + '<Option type="bool" value="true" name="FileWidget"/><Option type="bool" value="true" name="FileWidgetButton"/>'
      + propertyCollection() + '<Option type="QString" value="" name="StorageAuthConfigId"/><Option type="QString" value="" name="StorageType"/>'
    ), 'report')
    expect(attachment).toEqual({ relative_storage: 'absolute' })
  })

  it('writes the storage address expression in place of the address, as QGIS uses it where it is active', () => {
    const attachment = attachmentFor(reportField(
      propertyCollection(property('storageUrl', '\'https://files.example.test/\' || &quot;zone&quot;'))
      + '<Option type="QString" value="WebDAV" name="StorageType"/><Option type="QString" value="https://files.example.test/" name="StorageUrl"/>'
    ), 'report')
    expect(attachment?.storage).toEqual({ type: 'WebDAV', url_expression: '\'https://files.example.test/\' || "zone"' })
  })

  it('never writes an authentication, nor an address carrying a user name or password, in the address or its expression', () => {
    for (const storage of [
      '<Option type="QString" value="https://surveyor:s3cret@files.example.test/" name="StorageUrl"/>',
      propertyCollection(property('storageUrl', '\'https://surveyor:s3cret@files.example.test/\' || &quot;zone&quot;'))
    ]) {
      const xml = reportField(`<Option type="QString" value="a1b2c3d" name="StorageAuthConfigId"/><Option type="QString" value="WebDAV" name="StorageType"/>${storage}`)
      const text = JSON.stringify(generateStacCatalogue(projectWithFieldConfig(xml)))
      expect(attachmentFor(xml, 'report')?.storage).toEqual({ type: 'WebDAV' })
      expect(text).not.toContain('s3cret')
      expect(text).not.toContain('a1b2c3d')
    }
  })

  it('never writes an address with a query string, which can carry a signature, a token or a key, in the address or its expression', () => {
    for (const storage of [
      '<Option type="QString" value="https://store.example.test/docs?sv=2024&amp;sig=abc" name="StorageUrl"/>',
      propertyCollection(property('storageUrl', '\'https://store.example.test/docs?sv=2024&amp;sig=abc\' || &quot;zone&quot;'))
    ]) {
      const xml = reportField(`<Option type="QString" value="WebDAV" name="StorageType"/>${storage}`)
      const catalogue = JSON.stringify(generateStacCatalogue(projectWithFieldConfig(xml)))
      const served = JSON.stringify(generateServerStacCatalogue(projectWithFieldConfig(xml), { serverAddress: 'https://qgis.example.test/ows?MAP=/projects/attachments.qgs' }))
      expect(attachmentFor(xml, 'report')?.storage).toEqual({ type: 'WebDAV' })
      for (const text of [catalogue, served]) {
        expect(text).toContain('WebDAV')
        expect(text).not.toContain('sig=abc')
      }
    }
  })

  it('reads a data-defined property only while it is active, and an expression or a field', () => {
    for (const inactive of [property('documentViewerContent', '\'image\'', { active: 'false' }), property('documentViewerContent', '\'image\'', { type: '1' }), property('documentViewerContent', ' ')]) {
      expect(attachmentFor(reportField(propertyCollection(inactive)), 'report')).toEqual({ relative_storage: 'absolute' })
    }
  })

  it('reads a viewer size only as a whole number above 0', () => {
    for (const size of ['-5', '12.5', 'wide', '']) {
      expect(attachmentFor(reportField(`<Option type="int" value="${size}" name="DocumentViewerHeight"/>`), 'report')).toEqual({ relative_storage: 'absolute' })
    }
  })

  it('reads a link by its file name where Display the full path is not ticked, and none where the hyperlink is not', () => {
    expect(attachmentFor(reportField('<Option type="bool" value="true" name="UseLink"/>'), 'report')?.link).toBe('file_name')
    expect(attachmentFor(reportField('<Option type="bool" value="false" name="UseLink"/><Option type="bool" value="true" name="FullUrl"/>'), 'report')).toEqual({ relative_storage: 'absolute' })
  })

  it('reads nothing of the wrong kind from a hand-written column', () => {
    const collection = {
      'table:columns': [{ name: 'report', 'quac:attachment': { relative_storage: 'absolute', storage: { url: 'https://files.example.test/' }, link: 'icon', show_path: 'no', viewer_width: 0 } }]
    } as never
    expect(readCollectionFieldAttachments(collection).report).toMatchObject({ storage: null, link: null, showPath: true, viewerWidth: null })
  })
})

describe('quac:attachment in a catalogue QGIS Server serves', () => {
  const SERVER = 'https://qgis.example.test/ows?MAP=/projects/attachments.qgs'
  const KIND = '<field name="kind" configurationFlags="HideFromWms"/>'
  const served = (xml: string) => {
    const catalog = generateServerStacCatalogue(projectWithFieldConfig(xml), { serverAddress: SERVER })
    return { text: JSON.stringify(catalog), column: (catalog.collections![0]!['table:columns'] as TableColumn[]).find((column) => column.name === 'report') }
  }

  it('drops an expression naming a hidden field and lists the widget as left out, and drops the default folder expression', () => {
    const { column } = served(KIND + reportField(
      propertyCollection(
        property('documentViewerContent', '&quot;kind&quot;'),
        property('storageUrl', '\'https://files.example.test/\' || &quot;kind&quot;'),
        property('propertyRootPath', '\'reports/\'')
      )
      + '<Option type="QString" value="WebDAV" name="StorageType"/><Option type="bool" value="true" name="UseLink"/>'
    ))
    expect(column?.['quac:attachment']).toEqual({ relative_storage: 'absolute', storage: { type: 'WebDAV' }, link: 'file_name' })
    expect(column?.['quac:rules_left_out']).toEqual([{ rule: 'widget', text: 'ExternalResource' }])
  })

  it('keeps an expression naming no hidden field, and the storage address', () => {
    const { column } = served(KIND + reportField(
      propertyCollection(property('documentViewerContent', '\'image\''))
      + '<Option type="QString" value="WebDAV" name="StorageType"/><Option type="QString" value="https://files.example.test/" name="StorageUrl"/>'
    ))
    expect(column?.['quac:attachment']).toEqual({ relative_storage: 'absolute', storage: { type: 'WebDAV', url: 'https://files.example.test/' }, viewer_expression: "'image'" })
    expect(column).not.toHaveProperty('quac:rules_left_out')
  })

  it('serves no authentication, nor an address carrying a user name or password', () => {
    const { text } = served(reportField(
      '<Option type="QString" value="a1b2c3d" name="StorageAuthConfigId"/><Option type="QString" value="WebDAV" name="StorageType"/>'
      + '<Option type="QString" value="https://surveyor:s3cret@files.example.test/" name="StorageUrl"/>'
    ))
    expect(text).toContain('WebDAV')
    expect(text).not.toContain('s3cret')
    expect(text).not.toContain('a1b2c3d')
  })
})
