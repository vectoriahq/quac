import '../tests/xmlParser.ts'

import { describe, expect, it } from 'vitest'

import { splitCatalogue } from './splitCatalogue.ts'
import { generateCatalogueFiles, generateStacCatalogue } from './stacCatalogue.ts'
import { decodeAssetPath } from '../model/stacHref.ts'
import { collectCollectionStyles } from '../model/stacStyles.ts'
import { collectCatalogueCollections } from '../model/stacTreeWalk.ts'
import { parseQgsXml } from '../parse/parseQgsXml.ts'
import { readStyleKeyLines } from '../parse/parseStyle.ts'
import keyLineProject from '../../spec/examples/style-key-line/project.qgs?raw'
import annotationsXml from '../tests/fixtures/qgis/geometry-sublayers/annotations.qgs?raw'
import graffitiXml from '../tests/fixtures/qgis/graffiti/graffiti.qgs?raw'

import type { StacCatalog, StacCollection } from '../model/Stac.ts'

const GRAFFITI_ID = 'WA_Municipal_Graffiti_Vandalism_Register_89291f01_c9ba_4931_b24f_93694710eea9'

function styleAssetsOf(collection: StacCollection) {
  return Object.values(collection.assets ?? {}).filter((asset) => asset.roles?.includes('style'))
}

function parsedStyle(text: string): Element {
  const document = new DOMParser().parseFromString(text, 'application/xml')
  expect(document.getElementsByTagName('parsererror')).toHaveLength(0)
  return document.documentElement
}

/** A project of one layer whose maplayer holds `inside`, beside a renderer, saved as QGIS 3.44.8 saves one. */
function oneLayerProject(inside: string, extraStyles = ''): string {
  return `<qgis version="3.44.8-Solothurn"><title>Parks</title>
    <layer-tree-group><layer-tree-layer id="parks_1" name="Parks" checked="Qt::Checked"/></layer-tree-group>
    <projectlayers>
      <maplayer type="vector" geometry="Polygon" wkbType="MultiPolygon" labelsEnabled="1" minScale="50000" maxScale="0" hasScaleBasedVisibilityFlag="1" readOnly="0">
        <id>parks_1</id>
        <datasource>./parks.geojson</datasource>
        <layername>Parks</layername>
        <provider encoding="UTF-8">ogr</provider>
        <map-layer-style-manager current="Plain"><map-layer-style name="Plain"/>${extraStyles}</map-layer-style-manager>
        <renderer-v2 type="singleSymbol"><symbols><symbol type="fill" name="0"/></symbols></renderer-v2>
        ${inside}
        <fieldConfiguration><field name="name"/></fieldConfiguration>
        <blendMode>0</blendMode>
        <layerOpacity>0.8</layerOpacity>
      </maplayer>
    </projectlayers></qgis>`
}

describe('generateCatalogueFiles', () => {
  it('gives the catalogue generateStacCatalogue gives, but for its styles\' addresses', () => {
    const project = parseQgsXml(graffitiXml)
    const { catalogue } = generateCatalogueFiles(project, [], { projectPath: 'graffiti.qgs' })
    const withoutStyleHrefs = (catalog: StacCatalog) => {
      const copy = structuredClone(catalog)
      for (const collection of collectCatalogueCollections(copy)) for (const asset of styleAssetsOf(collection)) asset.href = ''
      return copy
    }
    expect(withoutStyleHrefs(catalogue)).toEqual(withoutStyleHrefs(generateStacCatalogue(project, [], { projectPath: 'graffiti.qgs' })))
  })

  it('keeps a line to another layer\'s features in the style file, as the project wrote it', () => {
    const { files } = generateCatalogueFiles(parseQgsXml(keyLineProject), [], { projectPath: 'meters.qgs' })
    const [style, ...others] = files.filter((file) => file.path.endsWith('.qml'))
    expect(others).toEqual([])
    const expression = parsedStyle(style!.text).querySelector('Option[name="geometryModifier"]')!.getAttribute('value')!
    expect(keyLineProject).toContain(expression.replaceAll('"', '&quot;'))
    expect(readStyleKeyLines(style!.text)).toMatchObject([{ layer: 'Lots', fromCrs: 'EPSG:7844', toCrs: 'EPSG:4326' }])
  })

  it('writes each named style as a style file the catalogue points at', () => {
    const { catalogue, files } = generateCatalogueFiles(parseQgsXml(graffitiXml), [], { filesFolder: 'Graffiti.stac' })
    const graffiti = collectCatalogueCollections(catalogue).find((collection) => collection.id === GRAFFITI_ID)!
    expect(styleAssetsOf(graffiti).map((asset) => [asset.title, asset.href, asset.roles])).toEqual([
      ['Asset Owner', `./Graffiti.stac/styles/${GRAFFITI_ID}/Asset%20Owner.qml`, ['style', 'default']],
      ['Priority', `./Graffiti.stac/styles/${GRAFFITI_ID}/Priority.qml`, ['style']]
    ])
    const paths = files.map((file) => file.path)
    for (const collection of collectCatalogueCollections(catalogue)) {
      for (const asset of styleAssetsOf(collection)) expect(paths).toContain(decodeAssetPath(asset.href))
    }
    expect(new Set(files.map((file) => file.mediaType))).toEqual(new Set(['application/x-qgis-qml+xml']))
    expect(paths).toHaveLength(new Set(paths).size)
  })

  it('writes a style QGIS saved apart as that document\'s style, and the active one from the layer itself', () => {
    const { files } = generateCatalogueFiles(parseQgsXml(graffitiXml))
    const [active, priority] = files.filter((file) => file.path.startsWith(`styles/${GRAFFITI_ID}/`)).map((file) => parsedStyle(file.text))
    for (const style of [active, priority]) {
      expect(style.tagName).toBe('qgis')
      expect(style.getAttribute('version')).toBe('3.44.8-Solothurn')
      expect(style.getAttribute('styleCategories')).toBe('Symbology|Symbology3D|Labeling|Diagrams|Rendering')
      expect(style.querySelector(':scope > renderer-v2')).not.toBeNull()
      // A layer's identity and data stay in the project.
      for (const tag of ['id', 'datasource', 'provider', 'fieldConfiguration', 'map-layer-style-manager']) {
        expect(style.querySelector(`:scope > ${tag}`)).toBeNull()
      }
    }
    expect(active.querySelector(':scope > renderer-v2')?.getAttribute('attr')).not.toBe(priority.querySelector(':scope > renderer-v2')?.getAttribute('attr'))
  })

  it('carries the labels, opacity and visibility scales, and leaves out what belongs to other categories', () => {
    const labeling = '<labeling type="simple"><settings calloutType="simple"><text-style fieldName="name"/></settings></labeling>'
    const { files } = generateCatalogueFiles(parseQgsXml(oneLayerProject(labeling)))
    const style = parsedStyle(files[0]!.text)
    expect([...style.children].map((child) => child.tagName)).toEqual(['renderer-v2', 'labeling', 'blendMode', 'layerOpacity'])
    expect(style.querySelector('labeling text-style')?.getAttribute('fieldName')).toBe('name')
    expect(['labelsEnabled', 'minScale', 'hasScaleBasedVisibilityFlag'].map((name) => style.getAttribute(name))).toEqual(['1', '50000', '1'])
    expect(style.hasAttribute('readOnly')).toBe(false)
  })

  it('writes a path on the computer that saved the project empty, and keeps a relative one', () => {
    const marker = (path: string) => `<Option type="QString" name="name" value="${path}"/>`
    const { files } = generateCatalogueFiles(parseQgsXml(oneLayerProject(`<labeling type="simple"><settings>${marker('/home/someone/icons/tree.svg')}${marker('C:\\Users\\someone\\tree.svg')}${marker('icons/tree.svg')}</settings></labeling>`)))
    const values = [...parsedStyle(files[0]!.text).querySelectorAll('labeling Option')].map((option) => option.getAttribute('value'))
    expect(values).toEqual(['', '', 'icons/tree.svg'])
  })

  it('writes each part of a per-shape style as a file of its own, named after its shape', () => {
    const { catalogue, files } = generateCatalogueFiles(parseQgsXml(annotationsXml))
    const [collection] = collectCatalogueCollections(catalogue)
    const [style] = collectCollectionStyles(collection)
    const folder = `styles/${collection.id}`
    expect(style.parts?.map((part) => [part.shapes, part.href])).toEqual([
      [['Point'], `./${folder}/default.Point.qml`],
      [['LineString'], `./${folder}/default.LineString.qml`],
      [['Polygon'], `./${folder}/default.Polygon.qml`]
    ])
    expect(files.map((file) => parsedStyle(file.text).querySelector('symbol')?.getAttribute('type'))).toEqual(['marker', 'line', 'fill'])
  })

  it('gives a second style file of the same name, in any case, its own name', () => {
    const extra = '<map-layer-style name="PLAIN"><qgis version="3.44.8-Solothurn"><renderer-v2 type="singleSymbol"/></qgis></map-layer-style>'
    const { catalogue, files } = generateCatalogueFiles(parseQgsXml(oneLayerProject('', extra)))
    expect(files.map((file) => file.path)).toEqual(['styles/parks_1/Plain.qml', 'styles/parks_1/PLAIN-2.qml'])
    expect(styleAssetsOf(collectCatalogueCollections(catalogue)[0]!).map((asset) => asset.href)).toEqual(['./styles/parks_1/Plain.qml', './styles/parks_1/PLAIN-2.qml'])
  })

  it('keeps each style file where it is when the catalogue is written as separate documents', () => {
    const { catalogue, files } = generateCatalogueFiles(parseQgsXml(graffitiXml), [], { filesFolder: 'Graffiti.stac' })
    const documents = splitCatalogue(catalogue, { rootFileName: 'Graffiti.stac.json', childrenFolder: 'Graffiti.stac' })
    const paths = new Set(files.map((file) => file.path))
    const collections = documents.filter((entry) => entry.document.type === 'Collection')
    expect(collections.length).toBeGreaterThan(0)
    for (const { path, document } of collections) {
      for (const asset of styleAssetsOf(document as StacCollection)) {
        const resolved = new URL(asset.href, `file:///root/${path}`).pathname.slice('/root/'.length)
        expect(paths).toContain(decodeURIComponent(resolved))
      }
    }
  })
})
