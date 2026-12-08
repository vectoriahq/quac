import '../tests/xmlParser.ts'

import { describe, expect, it } from 'vitest'

import { readCollectionGeometryOptions } from './normalizedProject.ts'
import { generateServerStacCatalogue } from './serverStacCatalogue.ts'
import { generateStacCatalogue } from './stacCatalogue.ts'
import { parseQgsXml } from '../parse/parseQgsXml.ts'

import type { StacCollection } from '../model/Stac.ts'

/** A layer's `<geometryOptions>`, written as `QgsGeometryOptions::writeXml` writes it. */
function options(attributes: { precision?: string, duplicates?: string }, checks: string[] = [], gap: string | null = null): string {
  const active = checks.length > 0
    ? `<activeChecks type="StringList">${checks.map((id) => `<Option type="QString" value="${id}"/>`).join('')}</activeChecks>`
    : '<activeChecks/>'
  const configuration = gap === null ? '<checkConfiguration/>' : `<checkConfiguration type="Map"><Option type="Map" name="QgsGeometryGapCheck">${gap}</Option></checkConfiguration>`
  return `<geometryOptions removeDuplicateNodes="${attributes.duplicates ?? '0'}" geometryPrecision="${attributes.precision ?? '0'}">${active}${configuration}</geometryOptions>`
}

function gapConfiguration(layer: string, enabled = '<Option type="bool" value="true" name="allowedGapsEnabled"/>', buffer = '0.5'): string {
  return `<Option type="double" value="${buffer}" name="allowedGapsBuffer"/>${enabled}<Option type="QString" value="${layer}" name="allowedGapsLayer"/>`
}

function layer(id: string, name: string, xml: string): string {
  return `<maplayer type="vector" geometry="Polygon" wkbType="Polygon"><id>${id}</id><layername>${name}</layername>`
    + `<datasource>./${id}.geojson</datasource><provider>ogr</provider>`
    + '<srs><spatialrefsys><authid>EPSG:4326</authid></spatialrefsys></srs>'
    + `${xml}<fieldConfiguration><field name="parcel_id"/></fieldConfiguration></maplayer>`
}

function project(parcels: string, properties = ''): string {
  return '<qgis version="3.44.8-Solothurn" projectname="Digitizing">'
    + '<projectCrs><spatialrefsys><authid>EPSG:4326</authid></spatialrefsys></projectCrs>'
    + '<layer-tree-group><layer-tree-layer id="parcels_1" name="Parcels" checked="Qt::Checked"/><layer-tree-layer id="easements_1" name="Easements" checked="Qt::Checked"/></layer-tree-group>'
    + `<projectlayers>${layer('parcels_1', 'Parcels', parcels)}${layer('easements_1', 'Easements', options({}))}</projectlayers>`
    + `<properties>${properties}</properties></qgis>`
}

function parcels(xml: string): StacCollection {
  return generateStacCatalogue(parseQgsXml(project(xml))).collections!.find((collection) => collection.id === 'parcels_1')!
}

describe('quac:geometry_options', () => {
  it('writes nothing for the block every layer saves with QGIS defaults, or for none', () => {
    expect(parcels(options({}))).not.toHaveProperty('quac:geometry_options')
    expect(parcels('')).not.toHaveProperty('quac:geometry_options')
    expect(parcels(options({ precision: '0.0' }))).not.toHaveProperty('quac:geometry_options')
  })

  it('writes each setting away from its default, and reads it back', () => {
    const collection = parcels(options({ precision: '0.0001', duplicates: '1' }, ['QgsIsValidCheck', 'QgsGeometryGapCheck'], gapConfiguration('easements_1')))

    const expected = { precision: 0.0001, remove_duplicate_nodes: true, checks: ['QgsIsValidCheck', 'QgsGeometryGapCheck'], allowed_gaps: { collection: 'easements_1', buffer: 0.5 } }
    expect(collection['quac:geometry_options']).toEqual(expected)
    expect(readCollectionGeometryOptions(collection)).toEqual(expected)
  })

  it('writes each setting on its own', () => {
    expect(parcels(options({ precision: ' 2.5 ' }))['quac:geometry_options']).toEqual({ precision: 2.5 })
    expect(parcels(options({ duplicates: '1' }))['quac:geometry_options']).toEqual({ remove_duplicate_nodes: true })
    expect(parcels(options({}, ['QgsGeometryOverlapCheck']))['quac:geometry_options']).toEqual({ checks: ['QgsGeometryOverlapCheck'] })
  })

  it('reads the attributes as QGIS does: a precision that is no number, or below 0, is none, and only 1 removes duplicates', () => {
    for (const precision of ['abc', '0x10', '-1', 'Infinity', '']) {
      expect(parcels(options({ precision }))).not.toHaveProperty('quac:geometry_options')
    }
    for (const duplicates of ['true', '2', '']) {
      expect(parcels(options({ duplicates }))).not.toHaveProperty('quac:geometry_options')
    }
  })

  it('writes each check id once, and no blank one', () => {
    expect(parcels(options({}, ['QgsIsValidCheck', ' ', 'QgsIsValidCheck']))['quac:geometry_options']).toEqual({ checks: ['QgsIsValidCheck'] })
    expect(parcels(options({}, [' ']))).not.toHaveProperty('quac:geometry_options')
  })

  it('writes the allowed gaps only where the Gap check and its Allowed Gaps box are both ticked and the layer is in the project', () => {
    expect(parcels(options({}, ['QgsIsValidCheck'], gapConfiguration('easements_1')))['quac:geometry_options']).toEqual({ checks: ['QgsIsValidCheck'] })
    const gap = ['QgsGeometryGapCheck']
    expect(parcels(options({}, gap, gapConfiguration('easements_1', '<Option type="bool" value="false" name="allowedGapsEnabled"/>')))['quac:geometry_options']).toEqual({ checks: gap })
    expect(parcels(options({}, gap, gapConfiguration('easements_1', '')))['quac:geometry_options']).toEqual({ checks: gap })
    expect(parcels(options({}, gap, gapConfiguration('')))['quac:geometry_options']).toEqual({ checks: gap })
    expect(parcels(options({}, gap, gapConfiguration('not_in_project')))['quac:geometry_options']).toEqual({ checks: gap })
  })

  it("reads a non-Boolean Allowed Gaps tick as Qt reads it, and a buffer that is no number as 0", () => {
    const gap = ['QgsGeometryGapCheck']
    expect(parcels(options({}, gap, gapConfiguration('easements_1', '<Option type="QString" value="1" name="allowedGapsEnabled"/>', 'wide')))['quac:geometry_options'])
      .toEqual({ checks: gap, allowed_gaps: { collection: 'easements_1', buffer: 0 } })
  })

  it('reads no member of the wrong kind from a hand-written Collection', () => {
    const collection = { ...parcels(''), 'quac:geometry_options': { precision: -1, remove_duplicate_nodes: 'yes', checks: ['QgsIsValidCheck', 3, ''], allowed_gaps: { collection: 'x' } } } as unknown as StacCollection
    expect(readCollectionGeometryOptions(collection)).toEqual({ checks: ['QgsIsValidCheck'] })
    expect(readCollectionGeometryOptions({ ...parcels(''), 'quac:geometry_options': { precision: 0 } } as StacCollection)).toBeNull()
    expect(readCollectionGeometryOptions(parcels(''))).toBeNull()
  })
})

describe('quac:geometry_options in a catalogue QGIS Server serves', () => {
  const SERVER = 'https://qgis.example.test/ows?MAP=/projects/digitizing.qgs'
  const xml = (restricted: string[] = []) => project(
    options({ precision: '0.01' }, ['QgsGeometryGapCheck'], gapConfiguration('easements_1')),
    restricted.length > 0 ? `<WMSRestrictedLayers type="QStringList">${restricted.map((name) => `<value>${name}</value>`).join('')}</WMSRestrictedLayers>` : ''
  )
  const served = (restricted: string[] = []) => generateServerStacCatalogue(parseQgsXml(xml(restricted)), { serverAddress: SERVER }).collections!.find((collection) => collection.id === 'Parcels')!

  it('names the Allowed Gaps layer by its served id', () => {
    expect(served()['quac:geometry_options']).toEqual({ precision: 0.01, checks: ['QgsGeometryGapCheck'], allowed_gaps: { collection: 'Easements', buffer: 0.5 } })
  })

  it('leaves the allowed gaps out where that layer is not served', () => {
    expect(served(['Easements'])['quac:geometry_options']).toEqual({ precision: 0.01, checks: ['QgsGeometryGapCheck'] })
  })
})
