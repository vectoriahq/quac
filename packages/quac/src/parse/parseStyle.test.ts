import '../tests/xmlParser.ts'

import { describe, expect, it } from 'vitest'

import { parseQgsXml } from './parseQgsXml.ts'
import { parseLayerStyles, readStyleKeyLines } from './parseStyle.ts'
import { readKeyLine, readQgisExpression } from './qgisExpression.ts'
import keyLineProject from '../../spec/examples/style-key-line/project.qgs?raw'

/**
 * `categorisedField` is read from the renderer's own `attr`, gated on the
 * renderer type — a graduated renderer identifies its field the same way a
 * categorized one does, one range per rule rather than one value, per
 * `geostyler-qgis-parser`'s `QGISStyleParser.js` categories/ranges branches.
 */

function maplayerWithRenderer(rendererXml: string): Element {
  const doc = new DOMParser().parseFromString(`<maplayer>${rendererXml}</maplayer>`, 'text/xml')
  return doc.documentElement
}

describe('parseLayerStyles — categorisedField extraction', () => {
  it('reads the field from a categorized renderer', () => {
    const maplayer = maplayerWithRenderer('<renderer-v2 type="categorizedSymbol" attr="asset_type"/>')
    const { styles } = parseLayerStyles(maplayer)
    expect(styles[0].categorisedField).toBe('asset_type')
  })

  it('reads the field from a graduated renderer', () => {
    const maplayer = maplayerWithRenderer('<renderer-v2 type="graduatedSymbol" attr="risk_level"/>')
    const { styles } = parseLayerStyles(maplayer)
    expect(styles[0].categorisedField).toBe('risk_level')
  })

  it('reads nothing from a single-symbol renderer, even where it carries an attr', () => {
    const maplayer = maplayerWithRenderer('<renderer-v2 type="singleSymbol" attr="asset_type"/>')
    const { styles } = parseLayerStyles(maplayer)
    expect(styles[0].categorisedField).toBeNull()
  })

  it('reads nothing from a rule-based renderer', () => {
    const maplayer = maplayerWithRenderer('<renderer-v2 type="RuleRenderer"/>')
    const { styles } = parseLayerStyles(maplayer)
    expect(styles[0].categorisedField).toBeNull()
  })
})

describe('a line to the nearest feature of another layer that holds a key', () => {
  const COLLECT = "aggregate('Lots', 'collect', $geometry, \"lot_no\" = attribute(@parent, 'lot_no'))"
  const lotNo = { field: 'lot_no', parentField: 'lot_no' }
  const line = { layer: 'Lots', keys: [lotNo, { field: 'area_code', parentField: 'area_code' }], fromCrs: 'EPSG:7844', toCrs: 'EPSG:4326' }

  it('is read from its expression, with the coordinate systems only where it has a transform', () => {
    expect(readKeyLine(`make_line($geometry, closest_point(${COLLECT}, $geometry))`)).toEqual({ layer: 'Lots', keys: [lotNo] })
    expect(readKeyLine(`make_line(closest_point(transform(${COLLECT}, 'EPSG:7844', 'EPSG:4326'), $geometry), $geometry)`)).toEqual({ ...line, keys: [lotNo] })
  })

  it('is read by readKeyLine alone, and collect nowhere else', () => {
    const all = { currentValue: true, representValue: true, geometry: true as const, aggregates: true, lookups: true, keyLookups: true, keyAggregates: { severalKeys: true, distance: true }, scales: true, variables: true, coordinates: true, dates: true, formShape: true }
    for (const expression of [COLLECT, `make_line($geometry, closest_point(${COLLECT}, $geometry))`, `x(closest_point(${COLLECT}, $geometry))`, COLLECT.replace('$geometry', '"lot_no"'), 'make_line("a", "b")', 'closest_point("a", "b")']) {
      expect(readQgisExpression(expression, all), expression).toBeNull()
    }
  })

  it('is given once for a style whose symbols draw the same one, from its document or its renderer', () => {
    const { layers } = parseQgsXml(keyLineProject)
    const [style] = layers[0]!.styles
    expect(readStyleKeyLines(style!.styleDocument!)).toEqual([line])
    expect(readStyleKeyLines(style!.rendererV2RawXml!)).toEqual([line])
    expect(layers[1]!.styles).toEqual([])
  })

  it('is given for each that differs, in the style\'s order', () => {
    const xml = parseQgsXml(keyLineProject.replace("'Lots'", "'Blocks'")).layers[0]!.styles[0]!.rendererV2RawXml!
    expect(readStyleKeyLines(xml)).toEqual([{ ...line, layer: 'Blocks' }, line])
  })

  it('is not given for a symbol layer that is unticked, in other units or of another shape', () => {
    const xml = parseQgsXml(keyLineProject).layers[0]!.styles[0]!.rendererV2RawXml!
    for (const [from, to] of [['enabled="1"', 'enabled="0"'], ['value="MapUnit"', 'value="Pixel"'], ['value="Line"', 'value="Marker"'], ['make_line(', 'shortest_line(']] as const) {
      expect(xml).toContain(from)
      expect(readStyleKeyLines(xml.replaceAll(from, to)), to).toEqual([])
    }
    expect(readStyleKeyLines('')).toEqual([])
    expect(readStyleKeyLines('<qgis')).toEqual([])
  })
})
