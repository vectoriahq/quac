import { describe, expect, it } from 'vitest'

import { FORM_SHAPE_INTERSECTS, expressionToGeoStylerFunction, readCurrentValueFields, readQgisExpression } from './qgisExpression.ts'

const SHAPE_TEST = { name: 'custom', fnName: FORM_SHAPE_INTERSECTS, args: [] }

describe('intersects(@current_geometry, $geometry) in a Value Relation filter', () => {
  it('is read either way round where the caller says formShape, as the form-shape test', () => {
    for (const filter of ['intersects(@current_geometry, $geometry)', 'intersects($geometry, @current_geometry)', 'INTERSECTS( @current_geometry , $geometry )']) {
      const node = readQgisExpression(filter, { formShape: true })
      expect(node, filter).not.toBeNull()
      expect(expressionToGeoStylerFunction(node!), filter).toEqual(SHAPE_TEST)
    }
  })

  it('is not read where the caller does not say formShape', () => {
    expect(readQgisExpression('intersects(@current_geometry, $geometry)')).toBeNull()
    expect(readQgisExpression('intersects(@current_geometry, $geometry)', { currentValue: true })).toBeNull()
  })

  it('is read beside a test of the record\'s own fields and the form\'s values', () => {
    const node = readQgisExpression('intersects(@current_geometry, $geometry) AND "kind" = current_value(\'kind\')', { formShape: true, currentValue: true })
    expect(node).not.toBeNull()
    expect(readCurrentValueFields(node!)).toEqual(['kind'])
    const fn = expressionToGeoStylerFunction(node!) as { args: unknown[] }
    expect(fn.args[0]).toEqual(SHAPE_TEST)
  })

  it('leaves any other use of intersects, $geometry or @current_geometry unread', () => {
    for (const filter of [
      'intersects($geometry, $geometry)',
      'intersects(@current_geometry, @current_geometry)',
      'intersects(@current_geometry, buffer($geometry, 10))',
      'intersects(@current_geometry, geometry(@parent))',
      'intersects(@current_geometry)',
      'within(@current_geometry, $geometry)',
      '@current_geometry IS NOT NULL',
      'area($geometry) > 10'
    ]) {
      expect(readQgisExpression(filter, { formShape: true }), filter).toBeNull()
    }
  })
})
