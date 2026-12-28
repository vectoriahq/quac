import { describe, expect, it } from 'vitest'

import { expressionToGeoStylerFunction, KEY_LOOKUP, KEY_SHAPE_TEST, qgisConditionToFilter, readExpressionFields, readKeyAggregates, readKeyLookups, readKeyShapeTests, readLayerLookups, readQgisExpression } from './qgisExpression.ts'

const POINT = "geometry(get_feature('Address points', 'pfi', \"address_pfi\"))"
const PARCEL = "geometry(get_feature('Parcels', 'parcel_pfi', \"parcel_pfi\"))"
const WITHIN = `within(${POINT}, ${PARCEL})`
/** Every option an application passes for a default value, `keyShapeTests` apart. */
const DEFAULT_VALUE = { geometry: true, aggregates: true, lookups: true, keyLookups: true, keyAggregates: { severalKeys: true, distance: true }, variables: true, coordinates: true, dates: true } as const

function read(expression: string) {
  return readQgisExpression(expression, { ...DEFAULT_VALUE, keyShapeTests: true })
}

describe('within and intersects of two features found by a key', () => {
  it('are read as the function and each layer and key field, in the order written', () => {
    const node = read(WITHIN)!
    const shapes = [{ layer: 'Address points', field: 'pfi' }, { layer: 'Parcels', field: 'parcel_pfi' }]
    expect(readKeyShapeTests(node)).toEqual([{
      key: JSON.stringify({ predicate: 'within', shapes }),
      predicate: 'within',
      shapes: shapes.map((shape) => ({ key: JSON.stringify(shape), ...shape }))
    }])
    expect(readKeyShapeTests(read(`INTERSECTS(${PARCEL}, ${POINT})`)!)).toMatchObject([{ predicate: 'intersects', shapes: [{ layer: 'Parcels' }, { layer: 'Address points' }] }])
    expect([readKeyLookups(node), readKeyAggregates(node), readLayerLookups(node)]).toEqual([[], [], []])
    expect(readExpressionFields(node)).toEqual(['address_pfi', 'parcel_pfi'])
  })

  it('become the shape test function with its key and the two values to look up', () => {
    const node = read(`NOT ${WITHIN}`)!
    expect(expressionToGeoStylerFunction(node)).toEqual({
      name: 'not',
      args: [{
        name: 'custom',
        fnName: KEY_SHAPE_TEST,
        args: [readKeyShapeTests(node)[0]!.key, { name: 'property', args: ['address_pfi'] }, { name: 'property', args: ['parcel_pfi'] }]
      }]
    })
  })

  it('take get_feature\'s arguments by name, values worked out from the record\'s fields, and one layer twice', () => {
    const node = read("within(geometry(get_feature(layer:=' Lots ', attribute:='lot', value:=upper(\"a\") || '-1')), geometry(get_feature('Lots', 'lot', \"b\")))")!
    expect(readKeyShapeTests(node)[0]!.shapes.map(({ layer }) => layer)).toEqual(['Lots', 'Lots'])
    expect(readExpressionFields(node)).toEqual(['a', 'b'])
  })

  it('share one key where only the values differ', () => {
    expect(readKeyShapeTests(read(`${WITHIN} OR ${WITHIN.replace('"parcel_pfi"', '"other_pfi"')}`)!)).toHaveLength(1)
    expect(readKeyShapeTests(read(`${WITHIN} OR ${WITHIN.replace('within', 'intersects')}`)!)).toHaveLength(2)
  })

  it('stand beside every other read, and inside a condition', () => {
    const node = read(`if(${WITHIN}, attribute(get_feature('Parcels', 'parcel_pfi', "parcel_pfi"), 'spi'), aggregate('links', 'count', "p", "p" = attribute(@parent, 'q')))`)!
    expect([readKeyShapeTests(node).length, readKeyLookups(node).length, readKeyAggregates(node).length]).toEqual([1, 1, 1])
    expect(JSON.stringify(expressionToGeoStylerFunction(node))).toContain(KEY_LOOKUP)
    expect(read(`"address_pfi" IS NULL OR ${WITHIN}`)).not.toBeNull()
    expect(read(`${WITHIN} AND intersects(geometry(@parent), $geometry)`)).toBeNull()
  })

  it('are read only where the caller says keyShapeTests, whatever else it says', () => {
    expect(readQgisExpression(WITHIN)).toBeNull()
    expect(readQgisExpression(WITHIN, DEFAULT_VALUE)).toBeNull()
    expect(readQgisExpression(WITHIN, { ...DEFAULT_VALUE, currentValue: true, formShape: true })).toBeNull()
    expect(readQgisExpression(WITHIN, { keyShapeTests: true })).not.toBeNull()
    expect(readQgisExpression("attribute(get_feature('Parcels', 'parcel_pfi', \"p\"), 'spi')", { keyShapeTests: true })).toBeNull()
    expect(qgisConditionToFilter(WITHIN)).toBeNull()
  })

  it('are unread with a transform, or with any other shape', () => {
    expect(read(`within(transform(${POINT}, 'EPSG:4326', 'EPSG:7899'), transform(${PARCEL}, 'EPSG:7844', 'EPSG:7899'))`)).toBeNull()
    expect(read(`within(transform(${POINT}, 'EPSG:4326', 'EPSG:7844'), ${PARCEL})`)).toBeNull()
    expect(read(`within($geometry, ${PARCEL})`)).toBeNull()
    expect(read(`intersects($geometry, ${PARCEL})`)).toBeNull()
    expect(read(`within(${POINT}, geometry(@parent))`)).toBeNull()
    expect(read('within($geometry, geometry(@parent))')).toBeNull()
    expect(read('within("a", "b")')).toBeNull()
    expect(read(`within(get_feature('Address points', 'pfi', "a"), ${PARCEL})`)).toBeNull()
    expect(read(`contains(${PARCEL}, ${POINT})`)).toBeNull()
    expect(read(POINT)).toBeNull()
    expect(read(`within(${POINT})`)).toBeNull()
  })

  it('are unread where a layer or key field is not text, or a value reads more than the record\'s fields', () => {
    for (const feature of ["\"layer\", 'pfi', \"a\"", "' ', 'pfi', \"a\"", "'Points', \"pfi\", \"a\"", "'Points', '', \"a\"", "'Points', 'pfi', NULL", "'Points', 'pfi', @cloud_useremail", "'Points', 'pfi', $x", "'Points', 'pfi', $area",
      "'Points', 'pfi', maximum(\"n\")", "'Points', 'pfi', now()", "'Points', 'pfi', regexp_replace(\"a\", \"b\", '')", "'Points', 'pfi', attribute(get_feature('Links', 'id', \"a\"), 'pfi')"]) {
      expect(read(`within(geometry(get_feature(${feature})), ${PARCEL})`), feature).toBeNull()
      expect(read(`within(${PARCEL}, geometry(get_feature(${feature})))`), feature).toBeNull()
    }
  })

  it('are unread inside another read of a layer, whose records are not the one the test is for', () => {
    expect(read(`maximum(${WITHIN})`)).toBeNull()
    expect(read(`array_first(overlay_within('zones', ${WITHIN}))`)).toBeNull()
    expect(read(`aggregate('links', 'count', ${WITHIN}, "p" = attribute(@parent, 'q'))`)).toBeNull()
    expect(read(`attribute(get_feature('Links', 'id', ${WITHIN}), 'pfi')`)).toBeNull()
    expect(read(`within(geometry(get_feature('Links', 'id', ${WITHIN})), ${PARCEL})`)).toBeNull()
  })
})
