import { describe, expect, it } from 'vitest'

import { evaluateScale, expressionToGeoStylerFunction, qgisConditionToFilter, readExpressionFields, readQgisExpression, SCALE_FUNCTIONS } from './qgisExpression.ts'
import { readSqlFeatureTest } from './sqlFeatureFilter.ts'

const LINEAR = 'coalesce(scale_linear("flow", 0, 500, 1, 10), 0)'
const POLYNOMIAL = 'coalesce(scale_polynomial("flow", 0, 500, 1, 10, 0.57), 0)'

function read(expression: string, scales = true) {
  return readQgisExpression(expression, { scales })
}

describe('the scale functions of a size transformer\'s expression form', () => {
  it('are read where the caller says scales, as the transformer writes a size', () => {
    expect(readExpressionFields(read(LINEAR)!)).toEqual(['flow'])
    expect(expressionToGeoStylerFunction(read(LINEAR)!)).toEqual({
      name: 'custom',
      fnName: 'coalesce',
      args: [{ name: 'custom', fnName: 'scale_linear', args: [{ name: 'property', args: ['flow'] }, 0, 500, 1, 10] }, 0]
    })
    expect(expressionToGeoStylerFunction(read(POLYNOMIAL)!)).toMatchObject({ args: [{ fnName: 'scale_polynomial', args: [{ name: 'property', args: ['flow'] }, 0, 500, 1, 10, 0.57] }, 0] })
    expect(read('scale_exponential("flow", 0, 500, 1, 10, 2)')).not.toBeNull()
    expect(read('SCALE_LINEAR("flow" * 2, "low", "high", 1, 10)')).not.toBeNull()
  })

  it('reads scale_exp as scale_polynomial, as QGIS does', () => {
    expect(expressionToGeoStylerFunction(read('coalesce(scale_exp("flow", 0, 500, 1, 10, 0.5), 0)')!)).toMatchObject({ args: [{ fnName: 'scale_polynomial' }, 0] })
  })

  it('are read only where the caller says scales', () => {
    for (const expression of [LINEAR, POLYNOMIAL, 'scale_exponential("flow", 0, 500, 1, 10, 2)']) {
      expect(read(expression, false)).toBeNull()
      expect(readQgisExpression(expression)).toBeNull()
      expect(readQgisExpression(expression, { geometry: true, aggregates: true, lookups: true, keyLookups: true, variables: true, coordinates: true, dates: true })).toBeNull()
    }
  })

  it('are not read as a style rule\'s condition or a feature filter, which pass no option', () => {
    expect(qgisConditionToFilter('scale_linear("flow", 0, 500, 1, 10) > 3')).toBeNull()
    expect(readSqlFeatureTest({ dialect: 'ogr_sql', expression: 'scale_linear("flow", 0, 500, 1, 10) > 3' }).kind).toBe('unreadable')
  })

  it('are unread with the wrong number of arguments, arguments by name, or another scale function', () => {
    expect(read('scale_linear("flow", 0, 500, 1)')).toBeNull()
    expect(read('scale_linear("flow", 0, 500, 1, 10, 2)')).toBeNull()
    expect(read('scale_polynomial("flow", 0, 500, 1, 10)')).toBeNull()
    expect(read('scale_linear(value:="flow", domain_min:=0, domain_max:=500, range_min:=1, range_max:=10)')).toBeNull()
    expect(read('scale_cubic_bezier("flow", 0, 500, 1, 10, 0, 0, 1, 1)')).toBeNull()
  })
})

describe('evaluateScale', () => {
  it('names the three functions', () => {
    expect(SCALE_FUNCTIONS).toEqual(['scale_linear', 'scale_polynomial', 'scale_exponential'])
  })

  it('follows the line inside the domain', () => {
    expect(evaluateScale('scale_linear', 250, 0, 500, 1, 10)).toBeCloseTo(5.5, 12)
    expect(evaluateScale('scale_linear', 125, 0, 500, 10, 1)).toBeCloseTo(7.75, 12)
  })

  it('gives the end of the range at or beyond an end of the domain', () => {
    for (const name of SCALE_FUNCTIONS) {
      expect(evaluateScale(name, 500, 0, 500, 1, 10, 2)).toBe(10)
      expect(evaluateScale(name, 9000, 0, 500, 1, 10, 2)).toBe(10)
      expect(evaluateScale(name, 0, 0, 500, 1, 10, 2)).toBe(1)
      expect(evaluateScale(name, -3, 0, 500, 1, 10, 2)).toBe(1)
    }
  })

  it('works out the polynomial and the exponential scale as QGIS does', () => {
    expect(evaluateScale('scale_polynomial', 250, 0, 500, 1, 10, 2)).toBeCloseTo(9 / 500 ** 2 * 250 ** 2 + 1, 12)
    expect(evaluateScale('scale_polynomial', 250, 0, 500, 1, 10, 1)).toBeCloseTo(5.5, 12)
    expect(evaluateScale('scale_exponential', 1, 0, 2, 0, 3, 2)).toBeCloseTo(3 * (2 - 1) / (4 - 1), 12)
  })

  it('gives no value where QGIS gives none', () => {
    expect(evaluateScale('scale_linear', 5, 10, 10, 0, 1)).toBeNull()
    expect(evaluateScale('scale_linear', 5, 10, 0, 0, 1)).toBeNull()
    expect(evaluateScale('scale_linear', null, 0, 10, 0, 1)).toBeNull()
    expect(evaluateScale('scale_linear', 5, 0, 10, null, 1)).toBeNull()
    expect(evaluateScale('scale_linear', Number.NaN, 0, 10, 0, 1)).toBeNull()
    expect(evaluateScale('scale_polynomial', 5, 0, 10, 0, 1, 0)).toBeNull()
    expect(evaluateScale('scale_polynomial', 5, 0, 10, 0, 1)).toBeNull()
    expect(evaluateScale('scale_exponential', 5, 0, 10, 0, 1, -2)).toBeNull()
    expect(evaluateScale('scale_exponential', 5, 0, 10, 0, 1, 1)).toBeNull()
  })
})
