import { describe, expect, it } from 'vitest'

import { expressionToGeoStylerFunction, KEY_LOOKUP, qgisConditionToFilter, readExpressionFields, readKeyLookups, readLayerLookups, readQgisExpression } from './qgisExpression.ts'
import { readSqlFeatureTest } from './sqlFeatureFilter.ts'

const FLOOR = "attribute(get_feature('Pits', 'pit_no', \"up_pit_no\"), 'floor_level')"

function read(expression: string, keyLookups = true) {
  return readQgisExpression(expression, { keyLookups })
}

describe('attribute(get_feature(layer, field, value), field)', () => {
  it('is read as a lookup of another layer by a key', () => {
    const node = read(`"us_level" >= ${FLOOR}`)
    expect(node).not.toBeNull()
    expect(readKeyLookups(node!)).toEqual([
      { key: JSON.stringify({ layer: 'Pits', field: 'pit_no', attribute: 'floor_level' }), layer: 'Pits', field: 'pit_no', attribute: 'floor_level' }
    ])
    expect(readLayerLookups(node!)).toEqual([])
  })

  it('names the record\'s fields the value reads, and none of the other layer\'s', () => {
    expect(readExpressionFields(read(`"us_level" >= ${FLOOR}`)!)).toEqual(['us_level', 'up_pit_no'])
  })

  it('takes get_feature\'s arguments by name, and a value worked out from the record\'s fields', () => {
    expect(readKeyLookups(read("attribute(get_feature(layer:='Pits', attribute:='pit_no', value:=\"up_pit_no\"), 'floor_level')")!)).toHaveLength(1)
    expect(readKeyLookups(read("attribute(get_feature(' Pits ', 'pit_no', upper(\"up_pit_no\") || '-A'), 'floor_level')")!)[0]).toMatchObject({ layer: 'Pits' })
  })

  it('gives reads that differ only in the value one key, and reads of another field another', () => {
    const sameField = read("attribute(get_feature('Pits', 'pit_no', \"up_pit_no\"), 'floor_level') - attribute(get_feature('Pits', 'pit_no', \"down_pit_no\"), 'floor_level')")!
    expect(readKeyLookups(sameField)).toHaveLength(1)
    const twoFields = read("attribute(get_feature('Pits', 'pit_no', \"up_pit_no\"), 'floor_level') || attribute(get_feature('Pits', 'pit_no', \"up_pit_no\"), 'cover')")!
    expect(readKeyLookups(twoFields).map((lookup) => lookup.attribute)).toEqual(['floor_level', 'cover'])
  })

  it('becomes the key lookup function with its key and the value to look up', () => {
    const node = read(FLOOR)!
    expect(expressionToGeoStylerFunction(node)).toEqual({
      name: 'custom',
      fnName: KEY_LOOKUP,
      args: [readKeyLookups(node)[0]!.key, { name: 'property', args: ['up_pit_no'] }]
    })
  })

  it('reads the rule filter QGIS\'s own test project saves', () => {
    expect(read("attribute(get_feature('geo_1a4e7b82', 'fid', \"gid\" + 1), 'val') = 1.723")).not.toBeNull()
  })

  it('is read only where the caller says keyLookups', () => {
    expect(read(FLOOR, false)).toBeNull()
    expect(readQgisExpression(FLOOR)).toBeNull()
    expect(readQgisExpression(FLOOR, { lookups: true })).toBeNull()
    expect(readQgisExpression(FLOOR, { geometry: true, aggregates: true, lookups: true, variables: true, coordinates: true, dates: true })).toBeNull()
  })

  it('is not read as a style rule\'s condition or a feature filter, which pass no option', () => {
    expect(qgisConditionToFilter(`${FLOOR} > 2`)).toBeNull()
    expect(readSqlFeatureTest({ dialect: 'ogr_sql', expression: `${FLOOR} > 2` }).kind).toBe('unreadable')
  })

  it('is unread where either call stands alone or reads the record itself', () => {
    expect(read("get_feature('Pits', 'pit_no', \"up_pit_no\")")).toBeNull()
    expect(read("attribute('floor_level')")).toBeNull()
    expect(read("attribute(\"pit\", 'floor_level')")).toBeNull()
  })

  it('is unread where the layer or a field is not written as text, or the value is left out', () => {
    expect(read("attribute(get_feature('Pits', 'pit_no', \"up_pit_no\"), \"which\")")).toBeNull()
    expect(read("attribute(get_feature('Pits', 'pit_no', \"up_pit_no\"), '')")).toBeNull()
    expect(read("attribute(get_feature(\"layer\", 'pit_no', \"up_pit_no\"), 'floor_level')")).toBeNull()
    expect(read("attribute(get_feature('', 'pit_no', \"up_pit_no\"), 'floor_level')")).toBeNull()
    expect(read("attribute(get_feature('Pits', \"key\", \"up_pit_no\"), 'floor_level')")).toBeNull()
    expect(read("attribute(get_feature('Pits', map('pit_no', \"up_pit_no\")), 'floor_level')")).toBeNull()
    expect(read("attribute(get_feature('Pits', 'pit_no', NULL), 'floor_level')")).toBeNull()
    expect(read("attribute(get_feature('Pits', 'pit_no'), 'floor_level')")).toBeNull()
  })

  it('is unread where the value reads more than the record\'s fields', () => {
    const all = { keyLookups: true, lookups: true, variables: true, coordinates: true, geometry: true as const, aggregates: true }
    expect(readQgisExpression("attribute(get_feature('Pits', 'pit_no', @cloud_useremail), 'floor_level')", all)).toBeNull()
    expect(readQgisExpression("attribute(get_feature('Pits', 'pit_no', $x), 'floor_level')", all)).toBeNull()
    expect(readQgisExpression("attribute(get_feature('Pits', 'pit_no', $length), 'floor_level')", all)).toBeNull()
    expect(readQgisExpression("attribute(get_feature('Pits', 'pit_no', maximum(\"n\")), 'floor_level')", all)).toBeNull()
    expect(readQgisExpression("attribute(get_feature('Pits', 'pit_no', attribute(get_feature('Pipes', 'id', \"id\"), 'pit')), 'floor_level')", all)).toBeNull()
    expect(readQgisExpression("attribute(get_feature('Pits', 'pit_no', array_first(overlay_nearest('Pits', \"pit_no\"))), 'floor_level')", all)).toBeNull()
  })

  it('is unread inside an overlay lookup or an aggregate, which read the other layer\'s records', () => {
    const all = { keyLookups: true, lookups: true, aggregates: true }
    expect(readQgisExpression("array_first(overlay_within('zones', attribute(get_feature('Pits', 'pit_no', \"n\"), 'floor_level')))", all)).toBeNull()
    expect(readQgisExpression("maximum(attribute(get_feature('Pits', 'pit_no', \"n\"), 'floor_level'))", all)).toBeNull()
  })
})
