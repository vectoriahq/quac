import { describe, expect, it } from 'vitest'

import { expressionToGeoStylerFunction, LAYER_LOOKUP, qgisConditionToFilter, readExpressionFields, readKeyAggregates, readKeyLookups, readLayerLookups, readQgisExpression } from './qgisExpression.ts'

const COUNT = "aggregate(layer:='Parcel links', aggregate:='count', expression:=\"parcel_pfi\", filter:=\"property_pfi\" = attribute(@parent, 'here_property'))"
const PARENT = "attribute(@parent, 'here')"
/** Every option an application passes for a default value, `keyAggregates` apart. */
const DEFAULT_VALUE = { geometry: true, aggregates: true, lookups: true, keyLookups: true, variables: true, coordinates: true, dates: true } as const

function read(expression: string) {
  return readQgisExpression(expression, { ...DEFAULT_VALUE, keyAggregates: true })
}

/** `aggregate` of the links with the filter given. */
function filtered(filter: string): string {
  return `aggregate('links', 'count', "parcel", ${filter})`
}

describe('aggregate with a filter by a key', () => {
  it('is read as the layer, the two fields, the kind and the expression', () => {
    const lookup = { layer: 'Parcel links', field: 'property_pfi', parentField: 'here_property', aggregate: 'count', expression: { kind: 'field', name: 'parcel_pfi' } }
    const node = read(COUNT)!
    expect(readKeyAggregates(node)).toEqual([{ key: JSON.stringify(lookup), ...lookup }])
    expect(expressionToGeoStylerFunction(node)).toEqual({
      name: 'custom',
      fnName: 'aggregate',
      args: ['count', '', { name: 'custom', fnName: LAYER_LOOKUP, args: [JSON.stringify(lookup)] }]
    })
  })

  it('is neither a read by a location nor a read of one feature by a key', () => {
    expect(readLayerLookups(read(COUNT)!)).toEqual([])
    expect(readKeyLookups(read(COUNT)!)).toEqual([])
  })

  it('is read only where the caller says keyAggregates, whatever else it says', () => {
    expect(readQgisExpression(COUNT, DEFAULT_VALUE)).toBeNull()
    expect(readQgisExpression(COUNT)).toBeNull()
    expect(readQgisExpression(COUNT, { keyAggregates: true })).not.toBeNull()
    expect(readQgisExpression("aggregate('links', 'count', \"parcel\", intersects($geometry, geometry(@parent)))", { keyAggregates: true })).toBeNull()
    expect(qgisConditionToFilter(`${COUNT} = 1`)).toBeNull()
  })

  it('takes either side of the = first, and arguments by position', () => {
    const [named] = readKeyAggregates(read(`aggregate(layer:='links', aggregate:='count', expression:="parcel", filter:="key" = ${PARENT})`)!)
    for (const filter of [`"key" = ${PARENT}`, `${PARENT} = "key"`, `key = ${PARENT}`, `(("key") = ${PARENT})`]) {
      expect(readKeyAggregates(read(filtered(filter))!), filter).toEqual([named])
    }
  })

  it('reads each kind, in any case, and concatenate\'s text between values', () => {
    for (const kind of ['count', 'min', 'max', 'concatenate']) {
      expect(readKeyAggregates(read(`aggregate('links', '${kind.toUpperCase()}', "parcel", "key" = ${PARENT})`)!)).toMatchObject([{ aggregate: kind }])
    }
    expect(expressionToGeoStylerFunction(read(`aggregate('links', 'concatenate', "parcel", "key" = ${PARENT}, ', ')`)!)).toMatchObject({ args: ['concatenate', ', ', { fnName: LAYER_LOOKUP }] })
    expect(read(`aggregate('links', 'sum', "n", "key" = ${PARENT})`)).toBeNull()
  })

  it('is read as part of a larger expression, beside other reads, one per distinct read', () => {
    const count = filtered(`"key" = ${PARENT}`)
    const larger = read(`if(${count} = 1, aggregate('links', 'max', "parcel", "key" = ${PARENT}), if(${count} = 0, "own", NULL))`)!
    expect(readKeyAggregates(larger).map((lookup) => lookup.aggregate)).toEqual(['count', 'max'])
    const beside = read(`${count} + aggregate('links', 'count', "parcel", intersects($geometry, geometry(@parent))) + attribute(get_feature('Pits', 'pit_no', "n"), 'depth')`)!
    expect([readKeyAggregates(beside), readLayerLookups(beside), readKeyLookups(beside)].map((lookups) => lookups.length)).toEqual([1, 1, 1])
  })

  it('names the record\'s field it looks up, and none of the other layer\'s', () => {
    expect(readExpressionFields(read(`if(${COUNT} = 1, "own", NULL)`)!)).toEqual(['here_property', 'own'])
  })

  it.each([
    ['a field of the other layer', '"key" = "here"'],
    ['a value written in', "\"key\" = 'A'"],
    ['two fields of the record', `${PARENT} = ${PARENT}`],
    ['another comparison', `"key" >= ${PARENT}`],
    ['IS', `"key" IS ${PARENT}`],
    ['IN', `"key" IN (${PARENT})`],
    ['a second condition', `"key" = ${PARENT} AND "open" = 1`],
    ['a value worked out from the record\'s field', `"key" = to_int(${PARENT})`],
    ['a value worked out from the other layer\'s field', `upper("key") = ${PARENT}`],
    ['a field not named in text', '"key" = attribute(@parent, "here")'],
    ['no field', "\"key\" = attribute(@parent, '')"],
    // In the filter these are the other layer's feature, and QGIS knows no variable `@PARENT`.
    ['$currentfeature', "\"key\" = attribute($currentfeature, 'here')"],
    ['@feature', "\"key\" = attribute(@feature, 'here')"],
    ['attribute with no feature', "\"key\" = attribute('here')"],
    ['@PARENT', "\"key\" = attribute(@PARENT, 'here')"]
  ])('is unread where the filter holds %s', (_name, filter) => {
    expect(read(filtered(filter))).toBeNull()
  })

  it('is unread with an order, a layer not named in text, or an expression that reads more than the other layer\'s fields', () => {
    expect(read(`aggregate('links', 'count', "parcel", "key" = ${PARENT}, order_by:="n")`)).toBeNull()
    expect(read(`aggregate("layer", 'count', "parcel", "key" = ${PARENT})`)).toBeNull()
    expect(read(`aggregate('links', 'count', $area, "key" = ${PARENT})`)).toBeNull()
    expect(read(`aggregate('links', 'count', @cloud_useremail, "key" = ${PARENT})`)).toBeNull()
    expect(read(`aggregate('links', 'count', ${PARENT}, "key" = ${PARENT})`)).toBeNull()
    expect(read(`aggregate('links', 'count', ${COUNT}, "key" = ${PARENT})`)).toBeNull()
  })

  it('leaves attribute(@parent, …) unread outside the filter', () => {
    expect(read(PARENT)).toBeNull()
    expect(read(`${COUNT} = ${PARENT}`)).toBeNull()
    expect(read(`maximum(${COUNT})`)).toBeNull()
    expect(read(`attribute(get_feature('Pits', 'pit_no', ${COUNT}), 'depth')`)).toBeNull()
  })
})
