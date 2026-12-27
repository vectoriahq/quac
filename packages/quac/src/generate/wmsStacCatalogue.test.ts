import '../tests/xmlParser.ts'

import { describe, expect, it } from 'vitest'

import { generateStacCatalogueFromWms } from './wmsStacCatalogue.ts'
import { collectCatalogueCollections } from '../model/stacTreeWalk.ts'
import { readCollectionWms } from '../model/stacWms.ts'
import { parseGetProjectSettings } from '../parse/parseGetProjectSettings.ts'
import fixtureXml from '../tests/fixtures/qgis/graffiti/graffiti-get-project-settings.xml?raw'

import type { WfsCapabilities } from '../model/wfs.ts'
import type { WmsLayerGroup, WmsLayerTreeNode } from '../model/WmsProject.ts'

const project = parseGetProjectSettings(fixtureXml)

const WFS_ENDPOINT = 'http://qgis.example/wms?map=%2Fprojects%2Fgraffiti.qgs'

/**
 * QGIS Server sanitises the WFS type name ("Graffiti Reports" →
 * "Graffiti_Reports") while copying the WMS title into the WFS Title, which
 * is exactly the mismatch the converter's title matching has to bridge.
 */
const capabilities = {
  version: '2.0.0',
  serviceTitle: 'Graffiti',
  operations: { GetCapabilities: true, DescribeFeatureType: true, GetFeature: true, Transaction: true },
  getFeatureOutputFormats: ['application/json'],
  featureTypes: [{
    name: 'Graffiti_Reports',
    title: 'Graffiti Reports',
    abstract: null,
    keywords: [],
    defaultSrs: 'EPSG:4326',
    otherSrs: [],
    supportedSrs: ['EPSG:4326'],
    wgs84BoundingBox: null,
    operations: null
  }]
} as unknown as WfsCapabilities

describe('generateStacCatalogueFromWms — WFS source options', () => {
  // STAC requires an asset's href, and a layer with no WFS type has none to give.
  it('emits no quac:wfs_* fields and no data asset without options', () => {
    const catalog = generateStacCatalogueFromWms(project)
    const collection = collectCatalogueCollections(catalog)
      .find((entry) => entry.title === 'Graffiti Reports')!
    expect(collection['quac:wfs_endpoint']).toBeUndefined()
    expect(collection['quac:wfs_type_name']).toBeUndefined()
    expect(collection.assets?.data).toBeUndefined()
  })

  it('declares the WFS source structurally when the endpoint and capabilities are given', () => {
    const catalog = generateStacCatalogueFromWms(project, {
      wfsEndpoint: WFS_ENDPOINT,
      wfsCapabilities: capabilities
    })
    const collection = collectCatalogueCollections(catalog)
      .find((entry) => entry.title === 'Graffiti Reports')!
    expect(collection['quac:wfs_endpoint']).toBe(WFS_ENDPOINT)
    // Resolved via the capabilities title match, not the WMS layer name.
    expect(collection['quac:wfs_type_name']).toBe('Graffiti_Reports')
    expect(collection.assets?.data?.href).toContain('REQUEST=GetFeature')
    expect(collection.assets?.data?.href).toContain('TYPENAMES=Graffiti_Reports')
  })

  it('leaves non-WFS-published layers without quac:wfs_* fields', () => {
    const catalog = generateStacCatalogueFromWms(
      { ...project, wfsLayerNames: [] },
      { wfsEndpoint: WFS_ENDPOINT, wfsCapabilities: capabilities }
    )
    for (const collection of collectCatalogueCollections(catalog)) {
      expect(collection['quac:wfs_endpoint']).toBeUndefined()
      expect(collection['quac:wfs_type_name']).toBeUndefined()
    }
  })
})

describe('generateStacCatalogueFromWms — layers published only over WMS', () => {
  const WMS_ENDPOINT = 'http://qgis.example/wms?map=/projects/graffiti.qgs&SERVICE=WMS&REQUEST=GetProjectSettings'

  it('links a layer not published for WFS to GetMap on the project address, with no data asset', () => {
    const catalog = generateStacCatalogueFromWms(
      { ...project, wfsLayerNames: [] },
      { wfsEndpoint: WFS_ENDPOINT, wfsCapabilities: capabilities, wmsEndpoint: WMS_ENDPOINT }
    )
    const collection = collectCatalogueCollections(catalog)
      .find((entry) => entry.title === 'Graffiti Reports')!
    expect(collection.assets).toEqual({})
    expect(collection['table:columns']).toBeUndefined()
    expect(collection['quac:editable']).toBe(false)
    expect(readCollectionWms(collection)).toEqual({
      url: 'http://qgis.example/wms?map=%2Fprojects%2Fgraffiti.qgs',
      layers: ['Graffiti Reports'],
      styles: [''],
      format: 'image/png',
      crs: 'EPSG:3857',
      version: null,
      transparent: true,
      dimensions: {}
    })
  })

  // GetProjectSettings lists a layer's styles in name order and does not say
  // which is current, so the blank-style link, which draws the current one,
  // stays first, where a reader taking one link takes it.
  it('adds a link for each named style after the one that draws the current style', () => {
    const catalog = generateStacCatalogueFromWms(
      { ...project, wfsLayerNames: [] },
      { wfsEndpoint: WFS_ENDPOINT, wfsCapabilities: capabilities, wmsEndpoint: WMS_ENDPOINT }
    )
    const collection = collectCatalogueCollections(catalog)
      .find((entry) => entry.title === 'Graffiti Reports')!
    const wmsLinks = collection.links.filter((link) => link.rel === 'wms')
    expect(wmsLinks.map((link) => [link['wms:styles'], link.title])).toEqual([
      [[''], undefined],
      [['Asset Owner'], 'Asset Owner'],
      [['Priority'], 'Priority']
    ])
    expect(readCollectionWms(collection)?.styles).toEqual([''])
  })

  it('writes only the current style\'s link for a layer with one style', () => {
    const oneStyle = (nodes: WmsLayerTreeNode[]): WmsLayerTreeNode[] => nodes.map((node) => node.kind === 'layer'
      ? { ...node, styles: node.styles.slice(0, 1) }
      : { ...node, children: oneStyle(node.children) })
    const catalog = generateStacCatalogueFromWms(
      { ...project, wfsLayerNames: [], layerTree: oneStyle(project.layerTree) },
      { wmsEndpoint: WMS_ENDPOINT }
    )
    const collection = collectCatalogueCollections(catalog)
      .find((entry) => entry.title === 'Graffiti Reports')!
    expect(collection.links.filter((link) => link.rel === 'wms').map((link) => link['wms:styles'])).toEqual([['']])
  })

  it('keeps a layer published for WFS as a feature layer', () => {
    const catalog = generateStacCatalogueFromWms(project, {
      wfsEndpoint: WFS_ENDPOINT,
      wfsCapabilities: capabilities,
      wmsEndpoint: WMS_ENDPOINT
    })
    const collection = collectCatalogueCollections(catalog)
      .find((entry) => entry.title === 'Graffiti Reports')!
    expect(readCollectionWms(collection)).toBeNull()
    expect(collection['quac:wfs_type_name']).toBe('Graffiti_Reports')
  })
})

describe('collectCatalogueCollections', () => {
  it('collects the fixture tree exactly once per Collection', () => {
    const catalog = generateStacCatalogueFromWms(project)
    const collections = collectCatalogueCollections(catalog)

    const directCount = (catalog.collections ?? []).length
    const groupCount = (catalog.catalogs ?? [])
      .reduce((sum, group) => sum + collectCatalogueCollections(group).length, 0)
    expect(collections).toHaveLength(directCount + groupCount)
    expect(new Set(collections.map((entry) => entry.id)).size).toBe(collections.length)
  })

  it('interleaves group members between top-level Collections, per the child links', () => {
    const catalog = generateStacCatalogueFromWms(parseGetProjectSettings(fixtureXml))
    // Rebuild a synthetic tree: [first, group(inner), last] with the links in
    // that order — the two flat arrays alone cannot express the interleaving.
    const collection = (id: string) => ({
      ...collectCatalogueCollections(catalog)[0]!,
      id,
      title: id,
      links: []
    })
    const group = {
      type: 'Catalog' as const,
      stac_version: '1.1.0' as const,
      id: 'group',
      description: 'group',
      links: [{ rel: 'child', href: './collections/inner.json', type: 'application/json', title: 'inner' }],
      collections: [collection('inner')]
    }
    const root = {
      type: 'Catalog' as const,
      stac_version: '1.1.0' as const,
      id: 'root',
      description: 'root',
      links: [
        { rel: 'child', href: './collections/first.json', type: 'application/json', title: 'first' },
        { rel: 'child', href: './catalogs/group/catalog.json', type: 'application/json', title: 'group' },
        { rel: 'child', href: './collections/last.json', type: 'application/json', title: 'last' }
      ],
      collections: [collection('first'), collection('last')],
      catalogs: [group]
    }

    expect(collectCatalogueCollections(root).map((entry) => entry.id)).toEqual(['first', 'inner', 'last'])
  })

  it('keeps every member of sibling groups whose slugified ids collide', () => {
    const catalog = generateStacCatalogueFromWms(parseGetProjectSettings(fixtureXml))
    const collection = (id: string) => ({
      ...collectCatalogueCollections(catalog)[0]!,
      id,
      title: id,
      links: []
    })
    // Two sibling groups named "Roads" and "roads" both slugify to the same
    // Catalog id. Links and children are in source order, so the two "roads"
    // links must claim the two group objects positionally — neither group's
    // Collections may be dropped.
    const group = (memberId: string) => ({
      type: 'Catalog' as const,
      stac_version: '1.1.0' as const,
      id: 'roads',
      description: 'group',
      links: [{ rel: 'child', href: `./collections/${memberId}.json`, type: 'application/json', title: memberId }],
      collections: [collection(memberId)]
    })
    const root = {
      type: 'Catalog' as const,
      stac_version: '1.1.0' as const,
      id: 'root',
      description: 'root',
      links: [
        { rel: 'child', href: './catalogs/roads/catalog.json', type: 'application/json', title: 'Roads' },
        { rel: 'child', href: './catalogs/roads/catalog.json', type: 'application/json', title: 'roads' }
      ],
      catalogs: [group('highways'), group('laneways')]
    }

    expect(collectCatalogueCollections(root).map((entry) => entry.id)).toEqual(['highways', 'laneways'])
  })
})

describe('generateStacCatalogueFromWms — groups', () => {
  it('marks a mutually exclusive group, and only that one', () => {
    const group = (title: string, mutuallyExclusive: boolean): WmsLayerGroup => ({
      kind: 'group',
      name: title,
      title,
      mutuallyExclusive,
      visibilityChecked: true,
      bbox: null,
      treeName: title,
      children: project.layerTree.filter((node) => node.kind === 'layer')
    })
    const catalog = generateStacCatalogueFromWms({ ...project, layerTree: [group('Basemaps', true), group('Assets', false)] })

    expect(catalog.catalogs?.map((child) => [child.id, child['quac:mutually_exclusive']])).toEqual([
      ['basemaps', true],
      ['assets', undefined]
    ])
  })
})

describe('generateStacCatalogueFromWms — column data types', () => {
  const xml = fixtureXml
    .replace('name="gir_number" type="QString"', 'name="gir_number" type="qlonglong"')
    .replace('typeName="String" editType="TextEdit" precision="0" name="asset_owner" type="QString"', 'typeName="Unsigned" editType="TextEdit" precision="0" name="asset_owner" type="uint"')

  it('writes the STAC data type beside each mapped column type, and none beside an unmapped one', () => {
    const collection = collectCatalogueCollections(generateStacCatalogueFromWms(parseGetProjectSettings(xml)))
      .find((entry) => entry.title === 'Graffiti Reports')!
    const columns = collection['table:columns'] as Array<{ name: string, type?: string, data_type?: string }>
    const byName = Object.fromEntries(columns.map((column) => [column.name, column]))
    expect(byName.incident_uid).toMatchObject({ type: 'string', data_type: 'other' })
    expect(byName.gir_number).toMatchObject({ type: 'long', data_type: 'int64' })
    expect(byName.offensive_flag).toMatchObject({ type: 'boolean', data_type: 'other' })
    expect(byName.asset_owner).toEqual({ name: 'asset_owner', type: 'unsigned' })
  })
})

describe('generateStacCatalogueFromWms — geometry types', () => {
  function geometryTypesFor(wkbName: string): unknown {
    const xml = fixtureXml.replace('geometryType="Point"', `geometryType="${wkbName}"`)
    const collection = collectCatalogueCollections(generateStacCatalogueFromWms(parseGetProjectSettings(xml)))
      .find((entry) => entry.title === 'Graffiti Reports')!
    return collection['vector:geometry_types']
  }

  it('writes the layer\'s WKB type as its GeoJSON geometry type, beside the QGIS name', () => {
    const collection = collectCatalogueCollections(generateStacCatalogueFromWms(project))
      .find((entry) => entry.title === 'Graffiti Reports')!
    expect(collection['vector:geometry_types']).toEqual(['Point'])
    expect(collection.summaries?.['quac:geometry_type']).toEqual(['Point'])
    expect(collection.stac_extensions).toContain('https://stac-extensions.github.io/vector/v0.1.0/schema.json')
  })

  it('drops a Z, M, ZM or 25D suffix', () => {
    expect(geometryTypesFor('MultiPolygonZ')).toEqual(['MultiPolygon'])
    expect(geometryTypesFor('LineStringZM')).toEqual(['LineString'])
    expect(geometryTypesFor('Point25D')).toEqual(['Point'])
  })

  it('writes none for a curved type or a layer with no geometry', () => {
    expect(geometryTypesFor('CompoundCurve')).toBeUndefined()
    expect(geometryTypesFor('NoGeometry')).toBeUndefined()
  })
})

describe('generateStacCatalogueFromWms — the names QGIS Server gives a layer', () => {
  it('writes the WMS layer name, and the WFS type name the WFS capabilities confirm', () => {
    const collection = collectCatalogueCollections(generateStacCatalogueFromWms(project, { wfsEndpoint: WFS_ENDPOINT, wfsCapabilities: capabilities }))
      .find((entry) => entry.title === 'Graffiti Reports')!
    expect(collection['quac:qgis_server_wms_name']).toBe(collection.id)
    expect(collection['quac:qgis_server_wfs_type_name']).toBe('Graffiti_Reports')
  })

  it('writes no WFS type name where nothing confirms one', () => {
    const collection = collectCatalogueCollections(generateStacCatalogueFromWms(project))
      .find((entry) => entry.title === 'Graffiti Reports')!
    expect(collection['quac:qgis_server_wms_name']).toBe(collection.id)
    expect(collection).not.toHaveProperty('quac:qgis_server_wfs_type_name')
  })
})

describe('generateStacCatalogueFromWms — field comments', () => {
  it('writes the comment GetProjectSettings gives an attribute as the column description, and none for a blank one', () => {
    const xml = fixtureXml
      .replace('comment="" typeName="String" editType="TextEdit" precision="0" name="tagger_moniker"', 'comment=" The name the tagger signs with " typeName="String" editType="TextEdit" precision="0" name="tagger_moniker"')
    expect(xml).not.toBe(fixtureXml)
    const collection = collectCatalogueCollections(generateStacCatalogueFromWms(parseGetProjectSettings(xml)))
      .find((entry) => entry.title === 'Graffiti Reports')!
    const columns = collection['table:columns'] as Array<{ name: string, description?: string }>

    expect(columns.find((column) => column.name === 'tagger_moniker')?.description).toBe('The name the tagger signs with')
    expect(columns.filter((column) => 'description' in column).map((column) => column.name)).toEqual(['tagger_moniker'])
  })
})

describe('generateStacCatalogueFromWms — field sizes and the primary key', () => {
  function graffiti(xml: string) {
    return collectCatalogueCollections(generateStacCatalogueFromWms(parseGetProjectSettings(xml))).find((entry) => entry.title === 'Graffiti Reports')!
  }

  it("writes a text field's length, and none for a field GetProjectSettings gives 0 or a yes/no field", () => {
    const xml = fixtureXml.replace('length="0" comment="" typeName="String" editType="TextEdit" precision="0" name="incident_uid"', 'length="36" comment="" typeName="String" editType="TextEdit" precision="0" name="incident_uid"')
    expect(xml).not.toBe(fixtureXml)
    const columns = graffiti(xml)['table:columns'] as Array<{ name: string, 'quac:length'?: number }>
    expect(columns.filter((column) => 'quac:length' in column).map((column) => [column.name, column['quac:length']])).toEqual([['incident_uid', 36]])
  })

  it('writes the primary key GetProjectSettings lists, in its order, and none where a field of it is not among the attributes', () => {
    const withKey = (names: string[]) => fixtureXml.replace('</Attributes>', `</Attributes><PrimaryKey>${names.map((name) => `<PrimaryKeyAttribute>${name}</PrimaryKeyAttribute>`).join('')}</PrimaryKey>`)
    expect(graffiti(withKey(['incident_uid']))['table:primary_key']).toEqual(['incident_uid'])
    expect(graffiti(withKey(['tagger_moniker', 'incident_uid']))['table:primary_key']).toEqual(['tagger_moniker', 'incident_uid'])
    expect(graffiti(withKey(['incident_uid', 'fid']))).not.toHaveProperty('table:primary_key')
    expect(graffiti(fixtureXml)).not.toHaveProperty('table:primary_key')
  })
})
