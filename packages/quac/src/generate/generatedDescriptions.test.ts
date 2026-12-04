import '../tests/xmlParser.ts'

import { describe, expect, it } from 'vitest'

import { generateStacCatalogueFromArcgisLayers } from './arcgisStacCatalogue.ts'
import { normalizeExternalStacCatalogue } from './externalStacCatalogue.ts'
import { generateCollectionForDroppedFile, generateCollectionForLinkedFile } from './fileLayerCollection.ts'
import { generateStacCatalogueFromFolder } from './folderStacCatalogue.ts'
import { isGeneratedDescription } from './generatedDescriptions.ts'
import { generateStacCatalogueFromOgcCollections } from './ogcFeaturesStacCatalogue.ts'
import { generateStacCatalogue } from './stacCatalogue.ts'
import { generateStacCatalogueFromWfsCapabilities } from './wfsStacCatalogue.ts'
import { generateStacCatalogueFromWms } from './wmsStacCatalogue.ts'
import { isGeneratedDescription as isGeneratedDescriptionFromPackage } from '../index.ts'
import { listCatalogueChildren } from '../model/stacTreeWalk.ts'
import { parseGetProjectSettings } from '../parse/parseGetProjectSettings.ts'
import { parseQgsXml } from '../parse/parseQgsXml.ts'
import wmsXml from '../tests/fixtures/qgis/graffiti/graffiti-get-project-settings.xml?raw'
import capabilitiesJson from '../tests/fixtures/wfs/two-feature-types-capabilities.json?raw'
import groupsXml from '../tests/fixtures/qgis/server-groups/groups.qgs?raw'

import type { ArcgisLayerSet } from '../model/arcgis.ts'
import type { StacCatalog } from '../model/Stac.ts'
import type { WfsCapabilities } from '../model/wfs.ts'
import type { WmsLayerGroup } from '../model/WmsProject.ts'

/** The Catalog's description, then each Catalog's and Collection's beneath it, in order. */
function descriptionsOf(catalog: StacCatalog): string[] {
  return [
    catalog.description,
    ...listCatalogueChildren(catalog).flatMap((child) => (
      child.kind === 'collection' ? [child.collection.description] : descriptionsOf(child.catalog)
    ))
  ]
}

function expectAllGenerated(descriptions: string[]): void {
  expect(descriptions.filter((description) => !isGeneratedDescription(description))).toEqual([])
}

// Each producer is given a source that describes nothing, and every description
// it writes is listed, so a change to a sentence fails here as well as in the
// producer's own tests.
describe('isGeneratedDescription, for every description a producer writes where its source gives none', () => {
  it('is exported by the package', () => {
    expect(isGeneratedDescriptionFromPackage).toBe(isGeneratedDescription)
  })

  it('the QGIS project\'s', () => {
    // The fixture gives no abstract for the project or any layer.
    const titled = descriptionsOf(generateStacCatalogue(parseQgsXml(groupsXml)))
    const untitled = descriptionsOf(generateStacCatalogue(parseQgsXml(groupsXml.replace('<title>Server groups</title>', '<title></title>'))))

    expect(titled[0]).toBe('STAC catalogue generated from QGIS project "Server groups".')
    expect(untitled[0]).toBe('STAC catalogue generated from a QGIS project.')
    expect(titled).toContain('Layer group "Water" from the QGIS project.')
    expect(titled.some((description) => /^Layer "[^"]+" from the QGIS project\.$/.test(description))).toBe(true)
    expectAllGenerated([...titled, ...untitled])
  })

  it('the QGIS Server WMS producer\'s', () => {
    const project = parseGetProjectSettings(wmsXml)
    const group: WmsLayerGroup = {
      kind: 'group',
      name: 'Assets',
      title: 'Assets',
      mutuallyExclusive: false,
      visibilityChecked: true,
      bbox: null,
      treeName: 'Assets',
      children: project.layerTree.flatMap((node) => node.kind === 'group' ? node.children : [node])
    }
    const titled = descriptionsOf(generateStacCatalogueFromWms({ ...project, layerTree: [group] }))
    // A layer QGIS Server does not publish by WFS is written by another path.
    const wmsOnly = descriptionsOf(generateStacCatalogueFromWms({ ...project, title: '', wfsLayerNames: [] }, { wmsEndpoint: 'https://qgis.example.test/wms' }))

    expect(titled).toEqual([
      'STAC catalogue generated from QGIS Server WMS GetProjectSettings for "WA Municipal Graffiti Vandalism Register".',
      'Layer group "Assets" from the QGIS Server project.',
      'Layer "Graffiti Reports" from the QGIS Server project.'
    ])
    expect(wmsOnly).toEqual([
      'STAC catalogue generated from a QGIS Server WMS GetProjectSettings response.',
      'Layer group "WA Municipal Graffiti Vandalism Register" from the QGIS Server project.',
      'Layer "Graffiti Reports" from the QGIS Server project.'
    ])
    expectAllGenerated([...titled, ...wmsOnly])
  })

  it('the WFS producer\'s', () => {
    // The fixture's service has a title, and its Parks feature type no abstract.
    const capabilities = JSON.parse(capabilitiesJson) as WfsCapabilities
    const titled = descriptionsOf(generateStacCatalogueFromWfsCapabilities('https://example.test/wfs', capabilities))
    const untitled = descriptionsOf(generateStacCatalogueFromWfsCapabilities('https://example.test/wfs', { ...capabilities, serviceTitle: null }))

    expect(titled).toEqual([
      'STAC catalogue generated from the WFS GetCapabilities response for "City Open Data".',
      'Council-maintained street lighting assets.',
      'Layer "Parks" from a map server.'
    ])
    expect(untitled[0]).toBe('STAC catalogue generated from a WFS GetCapabilities response.')
    expect(isGeneratedDescription(titled[1])).toBe(false)
    expectAllGenerated([titled[0], titled[2], untitled[0], untitled[2]])
  })

  it('the OGC API - Features producer\'s', () => {
    const collections = [{ id: 'roads', title: 'Roads', itemType: 'feature', links: [{ rel: 'items', href: 'collections/roads/items' }] }]
    const titled = descriptionsOf(generateStacCatalogueFromOgcCollections('https://example.test/api/collections', collections, { title: 'City API' }))
    const untitled = descriptionsOf(generateStacCatalogueFromOgcCollections('https://example.test/api/collections', collections))

    expect(titled).toEqual([
      'STAC catalogue generated from the OGC API - Features service "City API".',
      'Layer "Roads" from a map server.'
    ])
    expect(untitled[0]).toBe('STAC catalogue generated from an OGC API - Features collections document.')
    expectAllGenerated([...titled, ...untitled])
  })

  it('the ArcGIS Online producer\'s', () => {
    const layer = {
      visible: true, opacity: 1, minScale: null, maxScale: null, layerUrl: null, itemId: null,
      id: 'trees', title: 'Trees', status: 'shown' as const,
      source: { layerUrl: 'https://services.example.test/arcgis/rest/services/Trees/FeatureServer/0', where: null },
      styleHref: null,
      groups: [{ id: 'vegetation', title: 'Vegetation' }]
    }
    const webMap: ArcgisLayerSet = { kind: 'layers', title: 'Street trees', itemId: null, itemType: 'Web Map', initialView: null, summary: null, layers: [layer] }
    const webMapDescriptions = descriptionsOf(generateStacCatalogueFromArcgisLayers(webMap))
    const service = descriptionsOf(generateStacCatalogueFromArcgisLayers({ ...webMap, itemType: 'Feature Service' }))

    expect(webMapDescriptions).toEqual([
      'STAC catalogue generated from the ArcGIS Online Web Map "Street trees".',
      'Group "Vegetation" of an ArcGIS Online map.',
      'Layer "Trees" of an ArcGIS Online map.'
    ])
    expect(service[0]).toBe('STAC catalogue generated from the ArcGIS Online Feature Service "Street trees".')
    expectAllGenerated([...webMapDescriptions, ...service])
  })

  it('the cloud folder producer\'s', () => {
    const descriptions = descriptionsOf(generateStacCatalogueFromFolder(
      [{ relPath: 'survey/roads.geojson', name: 'roads.geojson', layerName: 'roads', mediaType: 'application/geo+json', styleRelPath: null, size: null }],
      { folderName: 'Coastal Survey 2026' }
    ))

    expect(descriptions).toEqual(['Layers published from a cloud folder.', 'Layer from roads.geojson.'])
    expectAllGenerated(descriptions)
  })

  it('a dropped or linked file\'s', () => {
    const dropped = generateCollectionForDroppedFile({ collectionId: 'roads.geojson', relativePath: 'survey/roads.geojson', uploadedAt: '2026-10-21T04:14:00.000Z' })
    const linked = generateCollectionForLinkedFile({ collectionId: 'roads.geojson', url: 'https://data.example.test/roads.geojson', filename: 'roads.geojson', loadedAt: '2026-10-21T04:14:00.000Z' })

    expect([dropped.description, linked.description]).toEqual(['Layer from roads.geojson.', 'Layer from roads.geojson.'])
    expectAllGenerated([dropped.description, linked.description])
  })

  it('the Catalog wrapped round a STAC Collection at an endpoint\'s root', () => {
    const wrapped = normalizeExternalStacCatalogue({
      type: 'Collection',
      stac_version: '1.1.0',
      id: 'roads',
      description: 'Sealed and unsealed roads.',
      license: 'other',
      extent: { spatial: { bbox: [[115, -32, 116, -31]] }, temporal: { interval: [[null, null]] } },
      links: []
    })

    expect(descriptionsOf(wrapped)).toEqual(['Synthetic Catalog wrapping the Collection at the endpoint root.', 'Sealed and unsealed roads.'])
    expect(isGeneratedDescription(wrapped.description)).toBe(true)
  })
})

describe('isGeneratedDescription, for a source\'s own description', () => {
  it('is true for a generated sentence whatever the name in it holds', () => {
    expect(isGeneratedDescription('Layer "Trees, "old" and new\nplantings" from a map server.')).toBe(true)
    expect(isGeneratedDescription('Layer "" from the QGIS Server project.')).toBe(true)
  })

  it.each([
    ['a sentence of its own', 'Sealed and unsealed roads.'],
    ['an empty description', ''],
    ['a generated sentence with more after it', 'Layer "Parks" from a map server. Updated weekly.'],
    ['a generated sentence with text before it', 'Our layer "Parks" from a map server.'],
    ['a generated sentence without its full stop', 'STAC catalogue generated from a WFS GetCapabilities response'],
    ['a sentence like a generated one', 'Layer "Parks" from the city council.']
  ])('is false for %s', (_, description) => {
    expect(isGeneratedDescription(description)).toBe(false)
  })

  it('is false where there is no description', () => {
    expect(isGeneratedDescription(undefined)).toBe(false)
  })
})
