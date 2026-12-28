import { describe, expect, it } from 'vitest'

import { expressionToGeoStylerFunction, LAYER_LOOKUP, qgisConditionToFilter, readExpressionFields, readKeyAggregates, readKeyLookups, readLayerLookups, readQgisExpression } from './qgisExpression.ts'

import type { KeyAggregateForms } from './qgisExpression.ts'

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

const AREA = "\"area\" = attribute(@parent, 'my_area')"
const KEY = `"key" = ${PARENT}`
const DISTANCE = "distance(transform($geometry, 'EPSG:7844', 'EPSG:7899'), transform(geometry(@parent), 'EPSG:4326', 'EPSG:7899'))"

/** An expression read with every option for a default value and the forms of a `KeyAggregate` given. */
function readForms(expression: string, keyAggregates: KeyAggregateForms = { severalKeys: true, distance: true }) {
  return readQgisExpression(expression, { ...DEFAULT_VALUE, keyAggregates })
}

/** The nearest lot's `aggregate` of an expression, with the filter given. */
function ofLots(expression: string, filter = KEY, kind = 'min'): string {
  return `aggregate('lots', '${kind}', ${expression}, ${filter})`
}

describe('aggregate with a filter by a key', () => {
  it('is read as the layer, the two fields, the kind and the expression', () => {
    const lookup = { layer: 'Parcel links', field: 'property_pfi', parentField: 'here_property', keys: [{ field: 'property_pfi', parentField: 'here_property' }], aggregate: 'count', expression: { kind: 'field', name: 'parcel_pfi' } }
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

describe('aggregate with a filter by several keys', () => {
  it('gives every pair in the filter\'s order, the first as its field and parentField, in any brackets', () => {
    const keys = [{ field: 'key', parentField: 'here' }, { field: 'area', parentField: 'my_area' }, { field: 'zone', parentField: 'zone' }]
    const zone = "attribute(@parent, 'zone') = \"zone\""
    for (const filter of [`${KEY} AND ${AREA} AND ${zone}`, `((${KEY}) AND (${AREA} and (${zone})))`, `(${KEY} AND ${AREA}) AND ${zone}`]) {
      expect(readKeyAggregates(readForms(ofLots('"n"', filter))!), filter).toMatchObject([{ field: 'key', parentField: 'here', keys }])
    }
    expect(readKeyAggregates(readForms(ofLots('"n"', `${AREA} AND ${KEY}`))!)).toMatchObject([{ field: 'area', parentField: 'my_area' }])
  })

  it('is read only where the caller says severalKeys', () => {
    const several = ofLots('"n"', `${KEY} AND ${AREA}`)
    for (const forms of [true, false, {}, { severalKeys: false }, { distance: true }]) expect(readForms(several, forms), JSON.stringify(forms)).toBeNull()
    expect(readForms(several, { severalKeys: true })).not.toBeNull()
    for (const forms of [true, {}, { distance: true }]) expect(readForms(ofLots('"n"'), forms), JSON.stringify(forms)).not.toBeNull()
    expect(readForms(ofLots('"n"'), false)).toBeNull()
  })

  it('names each of the record\'s fields once', () => {
    expect(readExpressionFields(readForms(ofLots('"n"', `${KEY} AND ${AREA} AND "other" = ${PARENT}`))!)).toEqual(['here', 'my_area'])
  })

  it.each([
    ['a value written in', `${KEY} AND "open" = 1`],
    ['OR', `${KEY} OR ${AREA}`],
    ['an OR in brackets', `${KEY} AND (${AREA} OR ${KEY})`],
    ['NOT', `${KEY} AND NOT ${AREA}`],
    ['TRUE', `${KEY} AND TRUE`],
    ['the record\'s shape', `${KEY} AND intersects($geometry, geometry(@parent))`]
  ])('is unread where the filter also holds %s', (_name, filter) => {
    expect(readForms(ofLots('"n"', filter))).toBeNull()
  })

  it('leaves attribute(@parent, …) unread outside the filter', () => {
    expect(readForms(`${ofLots('"n"', `${KEY} AND ${AREA}`)} = ${PARENT}`)).toBeNull()
  })
})

describe('aggregate of the distance to the record', () => {
  it('gives the coordinate system it is measured in, and the distance as read', () => {
    const [lookup] = readKeyAggregates(readForms(ofLots(DISTANCE, `${KEY} AND ${AREA}`))!)
    expect(lookup).toMatchObject({ layer: 'lots', aggregate: 'min', keys: [{ field: 'key' }, { field: 'area' }], distance: { crs: 'EPSG:7899' } })
    const { key, ...rest } = lookup!
    expect(key).toBe(JSON.stringify(rest))
    expect(lookup!.expression).toMatchObject({ kind: 'call', name: 'distance', args: [{ name: 'transform', args: [{ name: '$geometry' }, { value: 'EPSG:7844' }, { value: 'EPSG:7899' }] }, { name: 'transform' }] })
    expect(readExpressionFields(lookup!.expression)).toEqual([])
    expect(readKeyAggregates(readForms(ofLots('"n"'))!)[0]).not.toHaveProperty('distance')
  })

  it('takes either shape first, and min, max or count, but not concatenate', () => {
    const swapped = "distance(transform(geometry(@parent), 'EPSG:4326', 'EPSG:7899'), transform($geometry, 'EPSG:7844', 'EPSG:7899'))"
    expect(readKeyAggregates(readForms(ofLots(swapped))!)).toMatchObject([{ distance: { crs: 'EPSG:7899' } }])
    for (const kind of ['min', 'MAX', 'count']) expect(readKeyAggregates(readForms(ofLots(DISTANCE, KEY, kind))!), kind).toMatchObject([{ aggregate: kind.toLowerCase(), distance: { crs: 'EPSG:7899' } }])
    expect(readForms(ofLots(DISTANCE, KEY, 'concatenate'))).toBeNull()
  })

  it('is read only where the caller says distance', () => {
    for (const forms of [true, false, {}, { severalKeys: true }, { distance: false }]) expect(readForms(ofLots(DISTANCE), forms), JSON.stringify(forms)).toBeNull()
    expect(readForms(ofLots(DISTANCE), { distance: true })).not.toBeNull()
    expect(readForms(ofLots(DISTANCE, `${KEY} AND ${AREA}`), { distance: true })).toBeNull()
  })

  it('has a key of its own for each system, kind and filter', () => {
    const expressions = [
      ofLots(DISTANCE), ofLots(DISTANCE, `${KEY} AND ${AREA}`), ofLots(DISTANCE, AREA), ofLots(DISTANCE, KEY, 'max'), ofLots('"n"'), ofLots('"n"', `${KEY} AND ${AREA}`),
      ofLots(DISTANCE.replaceAll('EPSG:7899', 'EPSG:28355')), ofLots(DISTANCE.replace('EPSG:7844', 'EPSG:4283')), ofLots(DISTANCE.replace('EPSG:4326', 'EPSG:4283'))
    ]
    expect(new Set(expressions.map((expression) => readKeyAggregates(readForms(expression)!)[0]!.key)).size).toBe(expressions.length)
  })

  it('stands inside a longer expression, which the answers work out', () => {
    const near = ofLots(DISTANCE)
    const node = readForms(`CASE WHEN ${near} = 0 THEN 'inside' WHEN round(${near}) <= 5 THEN 'near' ELSE if(${ofLots('"n"', KEY, 'count')} = 0, 'none', 'far') END`)!
    const lookups = readKeyAggregates(node)
    expect(lookups.map((lookup) => lookup.aggregate).sort()).toEqual(['count', 'min'])
    const read = { name: 'custom', fnName: 'aggregate', args: ['min', '', { name: 'custom', fnName: LAYER_LOOKUP, args: [lookups.find((lookup) => lookup.distance)!.key] }] }
    expect(expressionToGeoStylerFunction(readForms(near)!)).toEqual(read)
    expect(expressionToGeoStylerFunction(readForms(`round(${near})`)!)).toEqual({ name: 'custom', fnName: 'round', args: [read] })
  })

  it.each([
    ['no transform', 'distance($geometry, geometry(@parent))'],
    ['one transform', "distance(transform($geometry, 'EPSG:7844', 'EPSG:7899'), geometry(@parent))"],
    ['two systems to measure in', DISTANCE.replace("'EPSG:7899'))", "'EPSG:28355'))")],
    ['a system QGIS does not take, for the space around it', DISTANCE.replaceAll('EPSG:7899', ' EPSG:7899 ')],
    ['a system with no authority', DISTANCE.replaceAll('EPSG:7899', '7899')],
    ['a system given by a variable', DISTANCE.replace("'EPSG:7844'", '@layer_crs')],
    ['a system given by a field', DISTANCE.replace("'EPSG:7844'", '"crs"')],
    ['the feature\'s shape twice', DISTANCE.replace('geometry(@parent)', '$geometry')],
    ['the record\'s shape twice', DISTANCE.replace('$geometry', 'geometry(@parent)')],
    ['geometry(@feature)', DISTANCE.replace('geometry(@parent)', 'geometry(@feature)')],
    ['part of a shape', DISTANCE.replace('$geometry', 'start_point($geometry)')],
    ['a sum on the distance', `${DISTANCE} / 1000`]
  ])('is unread with %s', (_name, distance) => {
    expect(readForms(ofLots(distance))).toBeNull()
  })

  it('is read nowhere but in an aggregate with a filter by a key', () => {
    expect(readForms(DISTANCE)).toBeNull()
    expect(readForms(`${ofLots(DISTANCE)} + ${DISTANCE}`)).toBeNull()
    expect(readForms(ofLots(DISTANCE, 'intersects($geometry, geometry(@parent))'))).toBeNull()
    expect(readForms(`array_first(overlay_nearest('lots', ${DISTANCE}))`)).toBeNull()
    expect(readForms(`maximum(${ofLots(DISTANCE)})`)).toBeNull()
    expect(qgisConditionToFilter(`${ofLots(DISTANCE)} = 0`)).toBeNull()
  })
})
