import '../tests/xmlParser.ts'

import { describe, expect, it } from 'vitest'

import { parseQgsXml } from './parseQgsXml.ts'

const IMAGE_WIDGET = '<editWidget type="ExternalResource"><config><Option type="Map"><Option type="int" value="1" name="DocumentViewer"/><Option type="int" value="1" name="RelativeStorage"/></Option></config></editWidget>'
const FILE_WIDGET = '<editWidget type="ExternalResource"><config><Option type="Map"><Option type="int" value="0" name="DocumentViewer"/><Option type="int" value="1" name="RelativeStorage"/></Option></config></editWidget>'

function escapeAttribute(text: string): string {
  return text.replace(/&/g, '&amp;').replace(/"/g, '&quot;').replace(/</g, '&lt;')
}

/** One layer, `trees_1`, with a `photo` image field and a `report` file field, and the custom properties and project properties given. */
function attachmentsOf({ customProperties = {}, properties = '' }: { customProperties?: Record<string, string>, properties?: string }) {
  const custom = Object.entries(customProperties)
    .map(([name, value]) => `<Option type="QString" name="${name}" value="${escapeAttribute(value)}"/>`)
    .join('')
  const project = parseQgsXml(
    '<qgis version="3.44.8-Solothurn" projectname="Trees"><title>Trees</title>'
    + '<projectCrs><spatialrefsys><authid>EPSG:4326</authid></spatialrefsys></projectCrs>'
    + '<layer-tree-group><layer-tree-layer id="trees_1" name="Trees" checked="Qt::Checked"/></layer-tree-group>'
    + '<projectlayers><maplayer type="vector" geometry="Point"><id>trees_1</id><layername>Trees</layername>'
    + '<datasource>./trees.geojson</datasource><provider>ogr</provider>'
    + `<fieldConfiguration><field name="photo">${IMAGE_WIDGET}</field><field name="report">${FILE_WIDGET}</field></fieldConfiguration>`
    + `<customproperties><Option type="Map">${custom}</Option></customproperties>`
    + `</maplayer></projectlayers><properties>${properties}</properties></qgis>`
  )
  return project.layers[0]!.fieldAttachments
}

const QFIELD_NAMING = "'DCIM/trees_' || format_date(now(),'yyyyMMddhhmmsszzz') || '.{extension}'"

describe('a field app\'s naming expression', () => {
  it('reads the one QFieldSync sets for the field', () => {
    const attachments = attachmentsOf({ customProperties: { 'QFieldSync/attachment_naming': JSON.stringify({ photo: QFIELD_NAMING }) } })
    expect(attachments.photo?.naming).toBe(QFIELD_NAMING)
    expect(attachments.report?.naming).toBeNull()
  })

  // QField reads the older key only where the newer one is absent.
  it('reads the key QFieldSync saved before 4.3 only where the newer one is absent', () => {
    expect(attachmentsOf({ customProperties: { 'QFieldSync/photo_naming': JSON.stringify({ photo: QFIELD_NAMING }) } }).photo?.naming).toBe(QFIELD_NAMING)
    expect(attachmentsOf({ customProperties: {
      'QFieldSync/attachment_naming': JSON.stringify({}),
      'QFieldSync/photo_naming': JSON.stringify({ photo: QFIELD_NAMING })
    } }).photo?.naming).toBeNull()
  })

  // The Mergin Maps app adds the file's extension to the expression's result.
  it('reads the one the Mergin Maps plugin sets, followed by the extension', () => {
    const attachments = attachmentsOf({ properties: '<Mergin><PhotoNaming><trees_1><photo type="QString">\'DCIM/tree_\' || "tree_id"</photo></trees_1></PhotoNaming></Mergin>' })
    expect(attachments.photo?.naming).toBe('(\'DCIM/tree_\' || "tree_id") || \'.{extension}\'')
  })

  it('reads the Mergin Maps plugin\'s entries in the shape QGIS 4 saves', () => {
    const attachments = attachmentsOf({ properties: '<properties name="Mergin"><properties name="PhotoNaming"><properties name="trees_1"><properties name="photo" type="QString">\'tree\'</properties></properties></properties></properties>' })
    expect(attachments.photo?.naming).toBe('(\'tree\') || \'.{extension}\'')
  })

  it('takes QFieldSync\'s where a project sets both', () => {
    const attachments = attachmentsOf({
      customProperties: { 'QFieldSync/attachment_naming': JSON.stringify({ photo: QFIELD_NAMING }) },
      properties: '<Mergin><PhotoNaming><trees_1><photo type="QString">\'tree\'</photo></trees_1></PhotoNaming></Mergin>'
    })
    expect(attachments.photo?.naming).toBe(QFIELD_NAMING)
  })

  it('reads none from a key that is not a JSON object, or a blank expression', () => {
    expect(attachmentsOf({ customProperties: { 'QFieldSync/attachment_naming': 'not json' } }).photo?.naming).toBeNull()
    expect(attachmentsOf({ customProperties: { 'QFieldSync/attachment_naming': JSON.stringify({ photo: '  ' }) } }).photo?.naming).toBeNull()
  })
})

describe('a photo\'s size limits', () => {
  it('reads QFieldSync\'s longest side and the Mergin Maps plugin\'s shortest side, for an image only', () => {
    const attachments = attachmentsOf({ properties: '<qfieldsync><maximumImageWidthHeight type="int">2000</maximumImageWidthHeight></qfieldsync><Mergin><PhotoQuality type="int">3</PhotoQuality></Mergin>' })
    expect(attachments.photo).toMatchObject({ maxLongSide: 2000, maxShortSide: 1000 })
    expect(attachments.report).toMatchObject({ maxLongSide: null, maxShortSide: null })
  })

  it.each([
    ['1', 3000],
    ['2', 1500],
    ['0', null]
  ])('reads Mergin Maps photo quality %s as a shortest side of %s', (quality, side) => {
    expect(attachmentsOf({ properties: `<Mergin><PhotoQuality type="int">${quality}</PhotoQuality></Mergin>` }).photo?.maxShortSide).toBe(side)
  })

  it('reads no limit where QFieldSync sets 0', () => {
    expect(attachmentsOf({ properties: '<qfieldsync><maximumImageWidthHeight type="int">0</maximumImageWidthHeight></qfieldsync>' }).photo?.maxLongSide).toBeNull()
  })
})
