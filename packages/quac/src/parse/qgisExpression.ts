import { isFormattableQtDatePattern } from './qtDateFormat.ts'
import { compileQtRegex } from './qtRegex.ts'

import type { MeasureFactors } from './parseMeasurement.ts'
import type { Filter } from 'geostyler-style'

type Comparison = '=' | '!=' | '<>' | '<' | '<=' | '>' | '>='
type Punct = '||' | '(' | ')' | '[' | ']' | ',' | ':=' | '+' | '-' | '*' | '/' | '//' | '%' | '^' | '~' | Comparison
type Arithmetic = '+' | '-' | '*' | '/' | '//' | '%' | '^'

type ExpressionToken =
  | { type: 'field'; value: string }
  | { type: 'text'; value: string }
  | { type: 'number'; value: number }
  | { type: 'name'; value: string }
  | { type: 'punct'; value: Punct }

export type ExpressionNode =
  | { kind: 'field'; name: string }
  | { kind: 'text'; value: string }
  | { kind: 'number'; value: number }
  | { kind: 'boolean'; value: boolean }
  | { kind: 'null' }
  | { kind: 'call'; name: string; args: ExpressionNode[]; factor?: number }
  | { kind: 'arithmetic'; op: Arithmetic; left: ExpressionNode; right: ExpressionNode }
  | { kind: 'negate'; arg: ExpressionNode }
  | { kind: 'compare'; op: Comparison; left: ExpressionNode; right: ExpressionNode }
  | { kind: 'predicate'; op: 'is' | 'like' | 'ilike' | 'in' | 'between' | 'regexp'; negate: boolean; args: ExpressionNode[] }
  | { kind: 'logic'; op: 'and' | 'or'; args: ExpressionNode[] }
  | { kind: 'not'; arg: ExpressionNode }
  | { kind: 'case'; whens: Array<{ when: ExpressionNode; then: ExpressionNode }>; otherwise: ExpressionNode | null }

type Read = { node: ExpressionNode; next: number } | null

/** Words QGIS's lexer reads as keywords rather than field names, ignoring case. */
const QGIS_KEYWORDS = new Set([
  'and', 'between', 'case', 'else', 'end', 'false', 'ilike', 'in', 'is', 'like', 'not', 'null', 'or', 'then', 'true', 'when'
])

/** The one-argument QGIS functions a label expression may call, and the GeoStyler function each becomes. */
const ONE_ARGUMENT_FUNCTIONS: Record<string, 'strToUpperCase' | 'strToLowerCase' | 'strCapitalize' | 'strTrim'> = {
  upper: 'strToUpperCase',
  lower: 'strToLowerCase',
  title: 'strCapitalize',
  trim: 'strTrim'
}

/**
 * The QGIS functions with no GeoStyler function of the same meaning, and the
 * fewest and most arguments each takes by position. Each becomes a GeoStyler
 * `custom` function with the QGIS name as its `fnName`.
 */
const QGIS_ONLY_FUNCTIONS: Record<string, [min: number, max: number]> = {
  coalesce: [1, Infinity],
  if: [3, 3],
  length: [1, 1],
  round: [1, 2],
  format_number: [1, 5],
  left: [2, 2],
  right: [2, 2],
  substr: [2, 3],
  replace: [3, 3],
  current_value: [1, 1],
  represent_value: [1, 1],
  to_int: [1, 1],
  to_string: [1, 1],
  lpad: [2, 3],
  maximum: [1, 1],
  minimum: [1, 1],
  format_date: [2, 3],
  now: [0, 0],
  make_interval: [0, 7],
  max: [0, Infinity],
  min: [0, Infinity],
  abs: [1, 1],
  floor: [1, 1],
  ceil: [1, 1],
  to_real: [1, 1],
  rpad: [2, 3],
  strpos: [2, 2],
  nullif: [2, 2],
  wordwrap: [2, 3],
  year: [1, 1],
  month: [1, 1],
  day: [1, 1],
  week: [1, 1],
  day_of_week: [1, 1],
  hour: [1, 1],
  minute: [1, 1],
  second: [1, 1],
  regexp_match: [2, 2],
  regexp_replace: [3, 3],
  regexp_substr: [2, 2],
  array_first: [1, 1],
  array_get: [2, 2],
  array_contains: [2, 2],
  overlay_within: [1, 5],
  overlay_intersects: [1, 9],
  overlay_nearest: [1, 6],
  aggregate: [3, 6],
  geometry: [1, 1],
  intersects: [2, 2],
  within: [2, 2],
  x: [1, 1],
  y: [1, 1],
  z: [1, 1],
  transform: [3, 3],
  distance: [2, 2],
  make_line: [2, 2],
  closest_point: [2, 2],
  layer_property: [2, 2],
  start_point: [1, 1],
  end_point: [1, 1],
  get_feature: [3, 3],
  attribute: [2, 2],
  scale_linear: [5, 5],
  scale_polynomial: [6, 6],
  scale_exponential: [6, 6]
}

/**
 * The functions that scale a number from a domain to a range, which the
 * expression form of a data-defined size or width's size transformer uses:
 * `SCALE_FUNCTIONS`.
 */
const SCALES = ['scale_linear', 'scale_polynomial', 'scale_exponential'] as const

/** A scale function's name: the `fnName` of the GeoStyler `custom` function it becomes. */
export type ScaleFunction = typeof SCALES[number]

/**
 * The scale functions this reader takes. QGIS's Size Assistant does not save
 * these expressions in a project: a data-defined size or width is saved as the
 * property's `field` and, beside it, an `<Option name="transformer">` holding
 * `d` (`exponent`, `maxSize`, `maxValue`, `minSize`, `minValue`, `nullSize`,
 * `scaleType`) and `t`, checked against a project saved by QGIS 3.44.14. The
 * expression form comes from `QgsProperty::asExpression()`, which asks the
 * transformer (`QgsSizeScaleTransformer::toExpression`,
 * `src/core/qgspropertytransformer.cpp`, `qgis/QGIS@ff89049`), and is
 * `coalesce(scale_linear("a", 0, 100, 1, 10), 0)` for the Linear method; the
 * other methods give `scale_polynomial(…, exponent)`, with the null size as
 * `coalesce`'s last argument. `scale_exponential` is QGIS's third, which the
 * transformer does not write.
 */
export const SCALE_FUNCTIONS: readonly ScaleFunction[] = SCALES

/**
 * Other names QGIS gives a function, and the name each is read as. `scale_exp`
 * is `scale_polynomial`, not `scale_exponential` (the aliases of
 * `scale_polynomial`, `src/core/expression/qgsexpressionfunction.cpp`, same
 * revision).
 */
const FUNCTION_ALIASES: Record<string, string> = { scale_exp: 'scale_polynomial' }


/**
 * The functions that take a coordinate of a point: of the point a variable
 * holds (`EXPRESSION_VARIABLE`), or of the record's shape (`SHAPE_COORDINATE`).
 */
const POINT_PARTS = ['x', 'y', 'z']

/** The coordinates of the record's own point, written with no brackets. */
const FEATURE_COORDINATES = ['$x', '$y']

/**
 * The `fnName` of the GeoStyler `custom` function that stands for a coordinate
 * of the record's shape. Its arguments are the coordinate, `x`, `y` or `z`; how
 * it is taken, `feature` for `$x` and `$y`, `shape` for `x()`, `y()` and
 * `z()` of `$geometry`, or `start` or `end` for those of `start_point()` or
 * `end_point()` of `$geometry`; and the coordinate systems a `transform()`
 * takes the shape from and to, each a code such as `EPSG:28355` or
 * `LAYER_CRS`, or both null where there is no `transform()`. The evaluator
 * works it out from the shape and the layer's coordinate system before it
 * starts.
 */
export const SHAPE_COORDINATE = 'shape_coordinate'

/** The functions that take one point of a line, by how a `SHAPE_COORDINATE` says it is taken. */
const LINE_POINTS: Record<string, 'start' | 'end'> = { start_point: 'start', end_point: 'end' }

/** Stands for the layer's own coordinate system in a `SHAPE_COORDINATE`, written `@layer_crs` or `layer_property(@layer, 'crs')`. */
export const LAYER_CRS = '@layer_crs'

/**
 * The `fnName` of the GeoStyler `custom` function that stands for a variable,
 * such as `@cloud_useremail`. Its first argument is the variable's name with
 * no `@`; a second, `x`, `y` or `z`, is the coordinate of the point the
 * variable holds, read from `x(@position_coordinate)` and the like. The
 * evaluator is handed the values before it starts.
 */
export const EXPRESSION_VARIABLE = 'expression_variable'

/** The name of the variable a node is, with no `@`, or null for any other node and for `@parent`. */
function variableName(node: ExpressionNode | undefined): string | null {
  return node?.kind === 'call' && node.name.startsWith('@') && node.name !== '@parent' ? node.name.slice(1) : null
}

function isVariable(node: ExpressionNode | undefined): boolean {
  return variableName(node) !== null
}

/** The variables at or under a node, other than `@parent`. */
function findVariables(node: ExpressionNode): ExpressionNode[] {
  return [...(isVariable(node) ? [node] : []), ...childNodes(node).flatMap(findVariables)]
}

type CallNode = ExpressionNode & { kind: 'call' }

/** Whether a node is a coordinate of the record's shape: `$x`, `$y`, or `x()`, `y()` or `z()` of anything but a variable. */
function isCoordinateCall(node: ExpressionNode): boolean {
  if (node.kind !== 'call') return false
  return FEATURE_COORDINATES.includes(node.name) || (POINT_PARTS.includes(node.name) && !isVariable(node.args[0]))
}

/** The coordinates of the record's shape at or under a node, not looking inside one. */
function findCoordinateCalls(node: ExpressionNode): CallNode[] {
  return isCoordinateCall(node) ? [node as CallNode] : childNodes(node).flatMap(findCoordinateCalls)
}

function isRecordShape(node: ExpressionNode | undefined): boolean {
  return node?.kind === 'call' && node.name === '$geometry'
}

/** A coordinate system written as text, as `@layer_crs`, or as `layer_property(@layer, 'crs')`. */
function isReadableCrs(node: ExpressionNode | undefined): boolean {
  if (node?.kind === 'text') return node.value.trim() !== ''
  if (variableName(node) === 'layer_crs') return true
  if (node?.kind !== 'call' || node.name !== 'layer_property') return false
  const [layer, property] = node.args
  return variableName(layer) === 'layer' && property?.kind === 'text' && property.value.toLowerCase() === 'crs'
}

/** The code a readable coordinate system names, or `LAYER_CRS` for the layer's own. */
function crsOf(node: ExpressionNode): string {
  return node.kind === 'text' ? node.value.trim() : LAYER_CRS
}

/** The shape a coordinate is read from: how it is taken, and the coordinate systems a `transform()` takes it from and to. */
interface CoordinateShape {
  taken: 'shape' | 'start' | 'end'
  from: string | null
  to: string | null
}

/**
 * `$geometry`, with at most one `start_point()` or `end_point()` and at most
 * one `transform(shape, from, to)` around it, in either order. Null for
 * anything else.
 */
function readCoordinateShape(node: ExpressionNode | undefined): CoordinateShape | null {
  if (isRecordShape(node)) return { taken: 'shape', from: null, to: null }
  if (node?.kind !== 'call') return null
  const inner = readCoordinateShape(node.args[0])
  if (!inner) return null
  if (Object.hasOwn(LINE_POINTS, node.name)) return inner.taken === 'shape' ? { ...inner, taken: LINE_POINTS[node.name]! } : null
  if (node.name !== 'transform' || inner.from !== null) return null
  const [, from, to] = node.args
  return isReadableCrs(from) && isReadableCrs(to) ? { ...inner, from: crsOf(from!), to: crsOf(to!) } : null
}

/** `$x`, `$y`, or `x()`, `y()` or `z()` of a shape `readCoordinateShape` reads. */
function isReadableCoordinate(call: CallNode): boolean {
  return FEATURE_COORDINATES.includes(call.name) || readCoordinateShape(call.args[0]) !== null
}

/** The `SHAPE_COORDINATE` a readable coordinate becomes. */
function coordinateFunction(call: CallNode): unknown {
  if (FEATURE_COORDINATES.includes(call.name)) return { name: 'custom', fnName: SHAPE_COORDINATE, args: [call.name.slice(1), 'feature', null, null] }
  const shape = readCoordinateShape(call.args[0])!
  return { name: 'custom', fnName: SHAPE_COORDINATE, args: [call.name, shape.taken, shape.from, shape.to] }
}

/**
 * A node with each coordinate of the record's shape replaced by NULL, for the
 * checks that do not look inside one. Nodes holding none are kept as they are,
 * so a `$area` found in the result is the one in the expression.
 */
function withoutCoordinates(node: ExpressionNode): ExpressionNode {
  return setAside(node, isCoordinateCall)
}

/** The tree with each node `isSetAside` picks out read as what `readAs` gives for it, NULL unless it is given, for the checks that would refuse it. */
function setAside(node: ExpressionNode, isSetAside: (node: ExpressionNode) => boolean, readAs: (node: ExpressionNode) => ExpressionNode = () => ({ kind: 'null' })): ExpressionNode {
  if (isSetAside(node)) return readAs(node)
  const children = childNodes(node)
  const replaced = children.map((child) => setAside(child, isSetAside, readAs))
  if (replaced.every((child, index) => child === children[index])) return node
  const next = (() => {
    let index = 0
    return () => replaced[index++]!
  })()
  switch (node.kind) {
    case 'call': return { ...node, args: node.args.map(next) }
    case 'predicate':
    case 'logic': return { ...node, args: node.args.map(next) } as ExpressionNode
    case 'arithmetic':
    case 'compare': return { ...node, left: next(), right: next() } as ExpressionNode
    case 'negate':
    case 'not': return { ...node, arg: next() } as ExpressionNode
    case 'case': return {
      ...node,
      whens: node.whens.map(() => ({ when: next(), then: next() })),
      otherwise: node.otherwise ? next() : null
    }
    default: return node
  }
}

/** The functions whose second argument is a regular expression, which QGIS compiles with Unicode properties. */
const REGEXP_FUNCTIONS = ['regexp_match', 'regexp_replace', 'regexp_substr']

/**
 * The names of the functions that take a named value, such as
 * `make_interval(days:=14)`, in the order QGIS gives them by position, and the
 * value each takes when it is left out (`QgsExpressionFunction::Parameter`,
 * `src/core/expression/qgsexpressionfunction.cpp`, `qgis/QGIS@master`, read
 * 2026-10-27).
 */
const NAMED_PARAMETERS: Record<string, { names: string[], omitted: ExpressionNode }> = {
  make_interval: { names: ['years', 'months', 'weeks', 'days', 'hours', 'minutes', 'seconds'], omitted: { kind: 'number', value: 0 } },
  // QGIS's own lists go on past the ones that are read (`min_overlap`,
  // `min_inscribed_circle_radius` and `return_details` of `overlay_intersects`);
  // a value for any of those leaves the expression unread.
  overlay_within: { names: ['layer', 'expression', 'filter', 'limit', 'cache'], omitted: { kind: 'null' } },
  overlay_intersects: {
    names: ['layer', 'expression', 'filter', 'limit', 'cache', 'min_overlap', 'min_inscribed_circle_radius', 'return_details', 'sort_by_intersection_size'],
    omitted: { kind: 'null' }
  },
  overlay_nearest: { names: ['layer', 'expression', 'filter', 'limit', 'max_distance', 'cache'], omitted: { kind: 'null' } },
  aggregate: { names: ['layer', 'aggregate', 'expression', 'filter', 'concatenator', 'order_by'], omitted: { kind: 'null' } },
  get_feature: { names: ['layer', 'attribute', 'value'], omitted: { kind: 'null' } }
}

/** The calls that read another layer of the project: a `LayerLookup`, or for an `aggregate` with a filter by a key a `KeyAggregate`. */
const LOOKUPS = ['overlay_within', 'overlay_intersects', 'overlay_nearest', 'aggregate']

/**
 * What `aggregate` reads the filter `intersects($geometry, geometry(@parent))`
 * through, which stand nowhere else. `@parent` also stands once for each
 * pair in the filter by a key of a `KeyAggregate`, and `geometry(@parent)` and
 * `$geometry` once each in its `distance`, which is checked apart
 * (`readParentDistance`). The `intersects` and `geometry` of a `KeyShapeTest`
 * are set aside first.
 */
const PARENT_GEOMETRY_CALLS = ['intersects', 'geometry', '$geometry', '@parent']

/** The functions that draw a `KeyLine`, which only `readKeyLine` reads. */
const KEY_LINE_CALLS = ['make_line', 'closest_point']

/** The `aggregate` kinds this reader takes, which the caller works out (`QgsAggregateCalculator::aggregates`). */
export const LOOKUP_AGGREGATES = ['count', 'min', 'max', 'concatenate'] as const

/**
 * One read of another layer of the project: the features of `layer`, named by
 * its name or its QGIS id, that the record's shape lies within or meets, or
 * that are nearest to it (`predicate`), kept by `filter` and cut to `limit`,
 * each giving the value of `expression`. The answer is the list of those
 * values, in the order the caller works out: nearest first for `nearest`;
 * otherwise by `sortByOverlap` where it is given, and else as the caller
 * chooses. `key` tells one read from another.
 *
 * `sortByOverlap` is QGIS's `sort_by_intersection_size` of `overlay_intersects`:
 * the features ordered by the size of the intersection, the largest first for
 * `descending`. `maxDistance` is `overlay_nearest`'s `max_distance`. Each is
 * left out where the expression does not give it. A `limit` of null keeps
 * every feature; `overlay_nearest` keeps one, as QGIS does, where none is given.
 */
export interface LayerLookup {
  key: string
  layer: string
  predicate: 'within' | 'intersects' | 'nearest'
  expression: ExpressionNode
  filter: ExpressionNode | null
  limit: number | null
  sortByOverlap?: 'descending' | 'ascending'
  maxDistance?: number
}

/**
 * The forms of a `KeyAggregate` a caller can answer. `true` is one pair of
 * fields and an `expression` over the other layer's own fields. An object is
 * that and each form it says: `severalKeys`, a filter of two or more pairs
 * joined by `AND`; and `distance`, an `expression` that is a distance to the
 * record (`KeyAggregate`'s `keys` and `distance`).
 */
export type KeyAggregateForms = boolean | { severalKeys?: boolean, distance?: boolean }

/** A field of the other layer and the record's field it equals, from a `KeyAggregate`'s filter. */
export interface KeyPair {
  field: string
  parentField: string
}

/**
 * One `aggregate` of the features of another layer that hold a key, written
 * `aggregate('layer', 'count', expression, "field" = attribute(@parent, 'parentField'))`,
 * the `=` either way round: the features of `layer`, named by its name or its
 * QGIS id, whose `field` equals the `parentField` of the record the expression
 * is worked out for, each giving the value of `expression`. A filter may hold
 * several such pairs joined by `AND`, and a feature is then found where every
 * pair is equal: `keys` is each pair, in the filter's order, and `field` and
 * `parentField` are the first. The answer is the
 * list of those values, as for a `LayerLookup`, a NULL among them given as
 * null; the `aggregate` function around the read works its `aggregate` out
 * from the list. `aggregate` and `expression` are here so that a caller can
 * ask a server for no more than they need. `key` tells one read from another,
 * and holds no value of a record: an answer is for the record it was asked for.
 *
 * What QGIS 3.34.4 gives, from a run on memory layers, GeoJSON and GeoPackage:
 *
 * - A `parentField` that is NULL finds no feature, even one whose `field` is
 *   NULL, where `get_feature` finds one (`KeyLookup`). An empty text finds an
 *   empty text.
 * - Two texts are equal where they are the same text, so `'7'` is not `'07'`.
 *   A number and a text are compared as numbers, so 7 finds `'7'`, `'07'` and
 *   `'7.0'`, and a text that is no number finds no number. A GeoPackage's text field
 *   is the exception: the number 7 finds only `'7'` there.
 * - Each of several pairs is matched by the rules above, so a NULL in any one
 *   of the record's fields finds no feature.
 * - With no feature found, `count` is 0 and the others are NULL
 *   (`concatenate` is an empty text where `expression` is not a lone field).
 * - `count` counts every feature found where `expression` is a field of text
 *   or dates, one whose value is NULL included, and leaves out the NULL ones
 *   where it is a field of numbers. For any other expression the first value
 *   that is not NULL decides: text or a date counts the NULL ones too, a
 *   number leaves them out, and where every value is NULL the count is 0.
 * - Neither layer needs a geometry. A field is found by its name in any case,
 *   and a layer by its exact name or id; a layer that is not found, or an
 *   `expression` naming a field that is not, is an evaluation error. A `field`
 *   or `parentField` that is not found is NULL.
 *
 * `distance` is there where `expression` is a distance from the other layer's
 * feature to the record, written
 * `distance(transform($geometry, 'A', 'C'), transform(geometry(@parent), 'B', 'C'))`,
 * either argument first, for a `count`, `min` or `max`. `crs` is C as written,
 * such as `EPSG:7899`. The answer is then one number for each feature found:
 * the shortest distance between the two shapes, each with its vertices taken
 * to C and joined there by straight lines, measured on C's plane and in C's
 * units, not over the ellipsoid. It is 0 where they touch or one holds the
 * other, and null where the feature or the record has no geometry.
 * `expression` is the `distance` call as read, and holds A and B, the systems
 * the project says the feature's and the record's shapes are in. It is there
 * to be looked at, such as to tell whether A and B are the layers' own, and is
 * not evaluated: it names no field, and `expressionToGeoStylerFunction` does
 * not write it.
 *
 * This reader knows no coordinate system, only that C is a code. A caller that
 * does not know C cannot answer, and a geographic C, such as `EPSG:4326`, gives
 * degrees. What the same runs of QGIS 3.34.4 give for a distance:
 *
 * - `min` is 0 for a record inside a polygon found, and NULL where no feature
 *   is found, the record has no geometry, or no feature found has one. A
 *   feature with no geometry beside one that has it is passed over.
 * - `count` counts the features found that have a geometry, and is 0 for a
 *   record with none.
 * - An empty shape, such as `POINT EMPTY`, is not the same as no geometry: it
 *   gave 0 for the record and -1 for the feature. A missing geometry can be
 *   saved in a GeoPackage as an empty one, so a caller gives null for either.
 * - `transform` with a system QGIS does not know, one written with a space
 *   around it among them, leaves the shape as it is, with no error, so an
 *   unknown C gives a distance in the units of A and B, and an unknown A or B
 *   a number that means nothing. So does an A or a B that is not the layer's.
 * - `distance($geometry, geometry(@parent))`, with no `transform`, measures
 *   the coordinates as they stand, in degrees for a layer in `EPSG:4326`, and
 *   between two systems where the layers differ. The expression does not say
 *   the units, so it is not read.
 */
export interface KeyAggregate extends KeyPair {
  key: string
  layer: string
  keys: readonly KeyPair[]
  aggregate: typeof LOOKUP_AGGREGATES[number]
  expression: ExpressionNode
  distance?: { crs: string }
}

/**
 * The `fnName` of the GeoStyler `custom` function that stands for a
 * `LayerLookup` or a `KeyAggregate`, with its `key` as its one argument. The
 * evaluator is handed the answers before it starts.
 */
export const LAYER_LOOKUP = 'layer_lookup'

/**
 * The `fnName` of the GeoStyler `custom` function that stands for
 * `intersects(@current_geometry, $geometry)`, either way round, in a Value
 * Relation's filter: whether the lookup record's shape meets the shape of the
 * record the form is editing. It takes no argument; the caller answers it for
 * each lookup record.
 */
export const FORM_SHAPE_INTERSECTS = 'form_shape_intersects'

/**
 * Whether a node is `intersects(@current_geometry, $geometry)`, either way
 * round: `@current_geometry` is the shape of the record the form is editing,
 * and `$geometry` the shape of the lookup record a Value Relation's filter is
 * tested against (`QgsExpressionContextUtils::formScope`).
 */
function isFormShapeIntersects(node: ExpressionNode): boolean {
  if (node.kind !== 'call' || node.name !== 'intersects' || node.args.length !== 2) return false
  const isRecordShape = (arg: ExpressionNode | undefined) => arg?.kind === 'call' && arg.name === '$geometry' && arg.args.length === 0
  const isFormShape = (arg: ExpressionNode | undefined) => arg?.kind === 'call' && arg.name === '@current_geometry'
  const [first, second] = node.args
  return (isRecordShape(first) && isFormShape(second)) || (isFormShape(first) && isRecordShape(second))
}

/** The two calls that together read one feature of another layer by a key: `KeyLookup`. */
const KEY_LOOKUP_CALLS = ['get_feature', 'attribute']

/**
 * One read of another layer of the project by a key, written
 * `attribute(get_feature('layer', 'field', value), 'attribute')`: of the first
 * feature of `layer`, named by its name or its QGIS id, whose `field` equals a
 * value worked out from the record, the value of `attribute`. `key` tells one
 * read from another; reads that differ only in the value share one.
 *
 * QGIS takes the first feature the layer gives that matches, and no feature
 * where the layer or `field` is not found (`fcnGetFeature`,
 * `src/core/expression/qgsexpressionfunction.cpp`). `attribute()` of no
 * feature is NULL, with no error (`fcnAttribute`, same file, and
 * `QgsExpressionUtils::getFeature`, `src/core/expression/qgsexpressionutils.h`;
 * `qgis/QGIS@ff89049`; a run of QGIS 3.44.14 gave NULL with no parser or
 * evaluation error for a key that matches nothing and for a layer that does
 * not exist). A default then fills nothing, and a constraint that compares the
 * NULL is not met, while one that allows for no match, such as
 * `coalesce(attribute(…), 0) <= 5` or `attribute(…) IS NULL OR …`, is met.
 * This reader parses the expression and evaluates none of it.
 */
export interface KeyLookup {
  key: string
  layer: string
  field: string
  attribute: string
}

/**
 * The `fnName` of the GeoStyler `custom` function that stands for a
 * `KeyLookup`. Its arguments are the lookup's `key` and the GeoStyler function
 * of the value to look up. The evaluator works the value out for the record
 * and asks its caller for the answer to that key and value.
 */
export const KEY_LOOKUP = 'key_lookup'

/** The calls of a `KeyShapeTest`. `within` is read nowhere else. */
const KEY_SHAPE_TEST_CALLS = ['within', 'intersects']

/**
 * The shape of one feature of another layer found by a key, written
 * `geometry(get_feature('layer', 'field', value))`: of the first feature of
 * `layer`, named by its name or its QGIS id, whose `field` equals a value
 * worked out from the record, as for a `KeyLookup`. `key` tells one from
 * another, and those that differ only in the value share one.
 */
export interface KeyShape {
  key: string
  layer: string
  field: string
}

/**
 * Whether a feature of one layer lies within, or meets, a feature of another,
 * or of the same one, each found by a key, written
 * `within(geometry(get_feature('layer', 'field', value)), geometry(get_feature('other', 'field', value)))`,
 * or the same with `intersects`. `shapes` are the two, in the order written:
 * `within` asks whether the first lies within the second. `key` tells one test
 * from another; tests that differ only in the values share one.
 *
 * What QGIS 3.34.4 gives, from a run on memory layers, and on GeoJSON and
 * GeoPackage for the NULL key:
 *
 * - 1 or 0, and NULL where either shape is missing: a key that finds nothing,
 *   a layer or key field that is not found, or a feature with no geometry.
 *   None of these is an error. So `NOT within(…)` is NULL there too, and
 *   `if(within(…), 'yes', 'no')` is `'no'`.
 * - The feature is the first that holds the key. Where that one has no
 *   geometry the answer is NULL, even with a second one that has it.
 * - A NULL key finds the first feature whose own field is NULL, and nothing
 *   where every feature has a value.
 * - A point on the polygon's edge, at one of its corners or on the edge of a
 *   hole is not `within` it, and `intersects` it. A point in a hole does
 *   neither. A shape is `within` itself.
 * - An empty shape, such as `POINT EMPTY`, is not the same as no geometry: it
 *   gives 0 for both.
 * - The coordinates are compared as they stand. A point inside the polygon
 *   gave 0 for both where the two layers were in different coordinate
 *   systems, with no error.
 *
 * A `transform` around either shape is not read. In the same run it gave the
 * right answer for a point inside or outside, and an unknown system gave 0
 * with no error. A point on an edge gave 1 for `within` once both shapes were
 * taken from `EPSG:4326` to `EPSG:7899`, since only the corners are moved and
 * the line between them is straight in either system.
 *
 * So a test is meant for two layers in one coordinate system. This reader does
 * not know the layers' systems, so a caller compares them, and answers only
 * where they are the same.
 */
export interface KeyShapeTest {
  key: string
  predicate: 'within' | 'intersects'
  shapes: readonly [KeyShape, KeyShape]
}

/**
 * The `fnName` of the GeoStyler `custom` function that stands for a
 * `KeyShapeTest`. Its arguments are the test's `key` and the GeoStyler
 * functions of the two values to look up, in the order of its `shapes`. The
 * evaluator works the values out for the record and asks its caller for the
 * answer to that key and those values: 1, 0 or null.
 */
export const KEY_SHAPE_TEST = 'key_shape_test'

/** The functions that take a date as their first argument, where `now()` may stand. */
const DATE_TAKERS = ['format_date', 'year', 'month', 'day', 'week', 'day_of_week', 'hour', 'minute', 'second']

/** The aggregates this reader reads, which scan the records of a layer. */
const AGGREGATES = ['maximum', 'minimum']

/**
 * The values QGIS gives a feature from its geometry that this reader takes, and
 * the unit each is in: an area or a distance. They are written with no
 * brackets (`$area`).
 */
export const GEOMETRY_VALUES: Readonly<Record<string, 'area' | 'distance'>> = {
  $area: 'area',
  $length: 'distance',
  $perimeter: 'distance'
}

/** The GeoStyler function each comparison becomes. */
const COMPARISON_FUNCTIONS: Record<Comparison, string> = {
  '=': 'equalTo',
  '!=': 'notEqualTo',
  '<>': 'notEqualTo',
  '<': 'lessThan',
  '<=': 'lessThanOrEqualTo',
  '>': 'greaterThan',
  '>=': 'greaterThanOrEqualTo'
}

/** The GeoStyler function each arithmetic operator becomes. */
const ARITHMETIC_FUNCTIONS: Record<Arithmetic, string> = {
  '+': 'add',
  '-': 'sub',
  '*': 'mul',
  '/': 'div',
  '//': 'intdiv',
  '%': 'mod',
  '^': 'pow'
}

/**
 * The `fnName` of the GeoStyler `custom` function that wraps a condition read
 * from a QGIS rule, which `src/style/labelFunction.ts` works out with QGIS's
 * rules.
 */
export const QGIS_CONDITION = 'qgis_condition'

/** Whether a filter is a condition `qgisConditionToFilter` wrapped. */
export function isQgisConditionFilter(filter: unknown): filter is { name: 'custom', fnName: typeof QGIS_CONDITION, args: [unknown] } {
  const call = filter as { name?: unknown, fnName?: unknown, args?: unknown } | null
  return typeof call === 'object' && call !== null && call.name === 'custom' && call.fnName === QGIS_CONDITION && Array.isArray(call.args)
}

/**
 * Reads a QGIS expression into a tree: fields, text, numbers, `TRUE`, `FALSE`,
 * `NULL`, `||`, `+`, `-`, `*`, `/`, `//`, `%`, `^`, conditions, `~`, `CASE`
 * and calls to the functions below, `current_value` among them. Null for any
 * other expression, such as another function, a named argument to a function
 * outside `NAMED_PARAMETERS`, or a variable.
 *
 * A regular expression, the pattern of `~` or of a `regexp_` function, is read
 * where it is text written into the expression that `compileQtRegex` can
 * translate (`qtRegex.ts`).
 *
 * `make_interval` is read only as the right side of a `+` or `-`, where the
 * evaluator adds it to a date or takes it away. QGIS reads an interval
 * elsewhere too, which the evaluator does not.
 *
 * `overlay_within`, `overlay_intersects`, `overlay_nearest` and `aggregate` read another layer,
 * and are read only where the caller says `lookups`: the caller then answers
 * each `LayerLookup` before it evaluates (a default value, a constraint). See
 * `areLookupsReadable` for the forms read.
 *
 * An `aggregate` whose filter is one field of the other layer, `=` and
 * `attribute(@parent, 'field')`, either way round, is read only where the
 * caller says `keyAggregates`, whatever it says of `lookups`: the caller then
 * answers each `KeyAggregate` before it evaluates (a default value, a
 * constraint). `$currentfeature` and `@feature` in the filter are the other
 * layer's feature, not the record's, so neither stands for `@parent`.
 * `keyAggregates` as an object reads two more forms, each only where it is
 * said (`KeyAggregateForms`): with `severalKeys`, a filter of two or more such
 * pairs joined by `AND`, in any brackets; and with `distance`, a `count`,
 * `min` or `max` of the distance from the other layer's feature to the record,
 * `distance(transform($geometry, 'A', 'C'), transform(geometry(@parent), 'B', 'C'))`,
 * either argument first, where each system is a code written as text and C is
 * written the same both times. `distance` is read nowhere else.
 *
 * `current_value` is read only where the caller says `currentValue`: the
 * caller then supplies the form's values (a Value Relation's filter), or reads
 * the expression where there is no form, which gives NULL (a label, a style
 * rule). A constraint or a default value is not read when it calls it.
 *
 * `represent_value` is read only where the caller says `representValue`, and
 * only with one argument, a field, as in `represent_value("type")`: the caller
 * then gives each call the label the field's widget shows for the record's
 * value, such as a Value Map's description (a map tip). QGIS also takes a
 * value and a field's name, `represent_value('3', 'type')`, which is not read.
 *
 * `$area`, `$length` and `$perimeter` are read only where the caller says
 * `geometry`: `true` reads their shape alone, as the project reader does before
 * the units are known, and the project's `MeasureFactors` read them in those
 * units. A unit with no factor makes the expression unreadable. A caller that
 * does not pass `geometry` has no feature shape to measure, so the expression
 * is not read.
 *
 * `maximum` and `minimum` are read only where the caller says `aggregates`:
 * the caller then supplies the records to scan (a default value), and every
 * other caller would scan them for each feature drawn or field shown. Only
 * their first argument is read, so `group_by` and `filter` make them
 * unreadable, and so does a shape or another aggregate inside one: the records
 * scanned carry no shape.
 *
 * `format_date` is read where its pattern and any language are text written
 * into the expression, and the pattern holds no `t` (`qtDateFormat.ts`).
 * `now()`, or `$now`, is read as the date of `format_date` or of a function
 * that takes a part of a date, such as `year`. Where the caller says `dates`
 * (a default value, a constraint), it is read as a date in three more places: as the value
 * of the whole expression, as a side of a comparison, and as the date an
 * interval is added to or taken from. A branch of `if`, `CASE` or `coalesce`
 * in any of those places is one too, as in
 * `if("condition" IS NULL, "checked", now())`. Anywhere else, such as inside
 * `||` or `to_string`, it would be used as text or a number, which the
 * evaluator does not do (`findDatedNows`).
 *
 * A variable other than `@parent`, such as `@cloud_useremail`, is read only
 * where the caller says `variables`: the caller then supplies each one's value
 * (`EXPRESSION_VARIABLE`) as a record is created or saved (a default value).
 * `x`, `y` and `z` are read only with a variable as their point, as in
 * `x(@position_coordinate)`. A read of another layer cannot use a variable.
 *
 * The coordinates of the record's shape are read only where the caller says
 * `coordinates`: the caller then works each one out from the shape in the
 * layer's coordinate system (`SHAPE_COORDINATE`), as a record is created or
 * saved (a default value). They are `$x` and `$y`, and `x()`, `y()` and `z()`
 * of `$geometry` or of `transform($geometry, from, to)`, where each
 * coordinate system is a code written as text, `@layer_crs` or
 * `layer_property(@layer, 'crs')`. `start_point()` or `end_point()` around
 * the `$geometry` or the `transform()` takes the first or last point of a
 * line. A read of another layer cannot use one.
 *
 * `get_feature` and `attribute` are read only where the caller says
 * `keyLookups`, and only together, as
 * `attribute(get_feature('layer', 'field', value), 'attribute')`: the caller
 * then answers each `KeyLookup` for the value the record gives (a default
 * value, a constraint). The layer and both field names are text written into
 * the expression, and the value reads only the record's own fields: no
 * variable, shape, aggregate or other read of a layer. `get_feature` takes its
 * arguments by position or by name. Its form with a map of fields, a
 * `get_feature` anywhere else, and `attribute` of the record itself are not
 * read. See `areKeyLookupsReadable`.
 *
 * `within` and `intersects` of two features, each found by a key,
 * `within(geometry(get_feature('layer', 'field', value)), geometry(get_feature('other', 'field', value)))`,
 * are read only where the caller says `keyShapeTests`, whatever it says of
 * `keyLookups`: the caller then answers each `KeyShapeTest` for the two values
 * the record gives (a default value, a constraint, a virtual field). Each
 * `get_feature` follows the rules above. A test cannot stand inside another
 * read of a layer, and `within` of anything else is not read.
 *
 * `scale_linear`, `scale_polynomial` and `scale_exponential` are read only
 * where the caller says `scales`: the caller then works each one out as
 * `evaluateScale` does (a data-defined size or width). `scale_exp` is read as
 * `scale_polynomial`, as QGIS reads it. Each takes its arguments by position.
 *
 * `intersects(@current_geometry, $geometry)`, either way round, is read only
 * where the caller says `formShape` (a Value Relation's filter): the caller
 * then answers it for each lookup record, true where the record's shape meets
 * the shape of the record the form is editing (`FORM_SHAPE_INTERSECTS`). No
 * other use of `intersects`, `$geometry` or `@current_geometry` is read by it.
 */
export function readQgisExpression(
  expression: string,
  options: { currentValue?: boolean, representValue?: boolean, geometry?: true | MeasureFactors, aggregates?: boolean, lookups?: boolean, keyLookups?: boolean, keyAggregates?: KeyAggregateForms, keyShapeTests?: boolean, scales?: boolean, variables?: boolean, coordinates?: boolean, dates?: boolean, formShape?: boolean } = {}
): ExpressionNode | null {
  const root = readTree(expression)
  if (!root || findCalls(root, ...KEY_LINE_CALLS).length > 0) return null
  const coordinates = findCoordinateCalls(root)
  if (coordinates.length > 0 && (!options.coordinates || !coordinates.every(isReadableCoordinate))) return null
  if (findCalls(root, ...LOOKUPS, ...KEY_LOOKUP_CALLS).some((call) => findCoordinateCalls(call).length > 0)) return null
  const keyAggregates = typeof options.keyAggregates === 'object' ? options.keyAggregates : options.keyAggregates === true ? {} : null
  const distances = findCalls(root, 'distance')
  if (distances.length > 0) {
    const measured = keyAggregates?.distance === true ? findCalls(root, 'aggregate').map(readMeasuredDistance) : []
    if (!distances.every((call) => measured.includes(call))) return null
  }
  const shapeTests = findCalls(root, ...KEY_SHAPE_TEST_CALLS).filter(isKeyShapeTest)
  if (shapeTests.length > 0 && (!options.keyShapeTests || !shapeTests.every(isReadableKeyShapeTest))) return null
  if (findCalls(root, ...LOOKUPS, ...AGGREGATES, 'get_feature').some((call) => findCalls(call, ...KEY_SHAPE_TEST_CALLS).some(isKeyShapeTest))) return null
  // The rest is checked with each coordinate and each distance set aside: the
  // shapes, the coordinate systems and `@layer` in them are read above.
  const parsed = { node: setAside(withoutCoordinates(root), (node) => distances.includes(node as CallNode), () => ({ kind: 'number', value: 0 })) }
  // A Value Relation's filter may test the form's shape against each lookup
  // record's (`FORM_SHAPE_INTERSECTS`); the caller answers that test, so the
  // rest is checked without it.
  if (options.formShape) parsed.node = setAside(parsed.node, isFormShapeIntersects)
  // A test of two features found by a key is checked above, apart from what its two values hold.
  if (shapeTests.length > 0) parsed.node = setAside(parsed.node, isKeyShapeTest, (node) => ({ kind: 'call', name: 'concat', args: keyShapeValues(node as CallNode) }))
  if (findCalls(parsed.node, 'within').length > 0) return null
  if (findCalls(parsed.node, ...FEATURE_COORDINATES, 'transform', 'layer_property', ...Object.keys(LINE_POINTS)).length > 0) return null
  if (!options.currentValue && findCalls(parsed.node, 'current_value').length > 0) return null
  const representValueCalls = findCalls(parsed.node, 'represent_value')
  if (representValueCalls.length > 0 && (!options.representValue || !representValueCalls.every((call) => call.args[0]?.kind === 'field'))) return null
  if (!options.variables && findVariables(parsed.node).length > 0) return null
  if (!findCalls(parsed.node, ...POINT_PARTS).every((call) => isVariable(call.args[0]))) return null
  const aggregateCalls = findCalls(parsed.node, ...AGGREGATES)
  if (aggregateCalls.length > 0 && !options.aggregates) return null
  if (aggregateCalls.some((call) => findCalls(call.args[0]!, ...AGGREGATES, ...KEY_LOOKUP_CALLS, ...Object.keys(GEOMETRY_VALUES)).length > 0)) return null

  if (!findCalls(parsed.node, ...REGEXP_FUNCTIONS).every((call) => isReadableRegex(call.args[1], true))) return null
  if (!findRegexpPredicates(parsed.node).every((predicate) => isReadableRegex(predicate.args[1], false))) return null

  const formatDateCalls = findCalls(parsed.node, 'format_date')
  if (!formatDateCalls.every(isReadableFormatDate)) return null
  const datedNows = new Set(findDatedNows(parsed.node, options.dates === true, options.dates === true))
  if (findCalls(parsed.node, 'now').some((call) => !datedNows.has(call))) return null

  if (!areLookupsReadable(parsed.node, options.lookups === true, keyAggregates !== null, keyAggregates?.severalKeys === true)) return null
  if (!areKeyLookupsReadable(parsed.node, options.keyLookups === true)) return null
  if (!options.scales && findCalls(parsed.node, ...SCALES).length > 0) return null

  const addedIntervals = new Set(findAddedIntervals(parsed.node))
  if (findCalls(parsed.node, 'make_interval').some((call) => !addedIntervals.has(call))) return null

  const geometryCalls = findCalls(parsed.node, ...Object.keys(GEOMETRY_VALUES))
  if (geometryCalls.length === 0) return root
  if (!options.geometry) return null
  if (options.geometry === true) return root
  for (const call of geometryCalls) {
    const factor = options.geometry[GEOMETRY_VALUES[call.name]!]
    if (factor === null) return null
    call.factor = factor
  }
  return root
}

/** An expression's tree, before anything in it is checked against what a caller can answer. Null where it does not parse, or calls a function this module does not know. */
function readTree(expression: string): ExpressionNode | null {
  const tokens = tokenizeExpression(expression)
  if (!tokens || tokens.length === 0) return null
  const read = readOr(tokens, 0)
  return read && read.next === tokens.length ? read.node : null
}

/**
 * A scale function's value, as QGIS works it out (`fcnLinearScale`,
 * `fcnPolynomialScale` and `fcnExponentialScale`,
 * `src/core/expression/qgsexpressionfunction.cpp`, `qgis/QGIS@ff89049`, read
 * 2026-12-04). A value at or above `domainMax` gives `rangeMax` and one at or
 * below `domainMin` gives `rangeMin`, so the answer never leaves the range.
 * Between them `scale_linear` follows the straight line,
 * `scale_polynomial` gives
 * `(rangeMax - rangeMin) / (domainMax - domainMin) ^ exponent * (value - domainMin) ^ exponent + rangeMin`,
 * and `scale_exponential` gives
 * `(rangeMax - rangeMin) * (exponent ^ (value - domainMin) - 1) / (exponent ^ (domainMax - domainMin) - 1) + rangeMin`.
 *
 * Null where QGIS gives no value: a `domainMin` that is not below
 * `domainMax`, or an `exponent` that is not above 0, which are evaluation
 * errors in QGIS; any argument that is NULL, for which QGIS gives NULL before
 * the function runs, which is why the size transformer's expression form wraps
 * the call in `coalesce`; and an answer that is not a finite number, such as
 * `scale_exponential` with an exponent of 1. `scale_linear` takes no exponent.
 */
export function evaluateScale(
  name: ScaleFunction,
  value: number | null,
  domainMin: number | null,
  domainMax: number | null,
  rangeMin: number | null,
  rangeMax: number | null,
  exponent: number | null = null
): number | null {
  if (value === null || domainMin === null || domainMax === null || rangeMin === null || rangeMax === null) return null
  if ([value, domainMin, domainMax, rangeMin, rangeMax].some(Number.isNaN)) return null
  if (name !== 'scale_linear' && (exponent === null || Number.isNaN(exponent) || exponent <= 0)) return null
  if (domainMin >= domainMax) return null
  if (value >= domainMax) return rangeMax
  if (value <= domainMin) return rangeMin
  let scaled: number
  if (name === 'scale_linear') {
    const m = (rangeMax - rangeMin) / (domainMax - domainMin)
    scaled = m * value + (rangeMin - domainMin * m)
  } else if (name === 'scale_polynomial') {
    scaled = ((rangeMax - rangeMin) / Math.pow(domainMax - domainMin, exponent!)) * Math.pow(value - domainMin, exponent!) + rangeMin
  } else {
    const ratio = (Math.pow(exponent!, value - domainMin) - 1) / (Math.pow(exponent!, domainMax - domainMin) - 1)
    scaled = (rangeMax - rangeMin) * ratio + rangeMin
  }
  return Number.isFinite(scaled) ? scaled : null
}

/** A regular expression written into the expression as text, which `compileQtRegex` translates. */
function isReadableRegex(pattern: ExpressionNode | undefined, unicode: boolean): boolean {
  return pattern?.kind === 'text' && compileQtRegex(pattern.value, unicode) !== null
}

/** The `~` predicates at or under a node. */
function findRegexpPredicates(node: ExpressionNode): Array<ExpressionNode & { kind: 'predicate' }> {
  const own = node.kind === 'predicate' && node.op === 'regexp' ? [node] : []
  return [...own, ...childNodes(node).flatMap(findRegexpPredicates)]
}

/** A `format_date` call whose pattern and language are written-in text, and whose pattern this package formats. */
function isReadableFormatDate(call: ExpressionNode & { kind: 'call' }): boolean {
  const [, pattern, language] = call.args
  return pattern?.kind === 'text' && isFormattableQtDatePattern(pattern.value) && (language === undefined || language.kind === 'text')
}

/**
 * A QGIS rule's condition as a GeoStyler filter: the condition's GeoStyler
 * function inside a `custom` function named `QGIS_CONDITION`, which
 * `geostyler-openlayers-parser` hands to the evaluator the application gives it.
 * Null for a condition `readQgisExpression` cannot read. `measure` is the
 * project's units, which `$area` and `$length` need.
 */
export function qgisConditionToFilter(expression: string, measure?: MeasureFactors): Filter | null {
  const node = readQgisExpression(expression, { currentValue: true, geometry: measure })
  return node && ({ name: 'custom', fnName: QGIS_CONDITION, args: [expressionToGeoStylerFunction(node)] } as Filter)
}

/**
 * A string literal's text, as QGIS's `stripText` makes it: `''` becomes a
 * quote first, then a backslash and the character after it become that
 * character, `\n` and `\t` as a newline and a tab, and any character but
 * those, `\` and `'` as `?`.
 */
export function unescapeStringLiteral(text: string): string {
  const escapes: Record<string, string> = { n: '\n', t: '\t', '\\': '\\', "'": "'" }
  return text.replace(/''/g, "'").replace(/\\(.)/gs, (_, chr: string) => escapes[chr] ?? '?')
}

/**
 * Splits an expression into field references, string literals, numbers, names
 * and punctuation, following QGIS's lexer (`src/core/qgsexpressionlexer.ll`,
 * `qgis/QGIS@master`, read 2026-10-23). A `char(n)` call is read as the text of
 * the character with that code, so `char(10)` is a line break, as `'\n'` is.
 * Null where the expression holds anything else.
 */
function tokenizeExpression(expression: string): ExpressionToken[] | null {
  const pattern = /\s+|'((?:''|\\.|[^'\\])*)'|"((?:""|[^"])*)"|[Cc][Hh][Aa][Rr]\s*\(\s*(\d+)\s*\)|(\d*\.\d+(?:[eE][-+]?\d+)?|\d+(?:[eE][-+]?\d+)?)|([$@]?[A-Za-z_\x80-\uFFFF][A-Za-z0-9_\x80-\uFFFF]*)|(\|\||<>|!=|<=|>=|:=|\/\/|[()[\],=<>+*/%^~-])/y
  const tokens: ExpressionToken[] = []
  pattern.lastIndex = 0
  while (pattern.lastIndex < expression.length) {
    const match = pattern.exec(expression)
    if (!match) return null
    const [, text, quotedField, charCode, number, name, punct] = match
    if (text !== undefined || charCode !== undefined) {
      const code = Number(charCode)
      if (charCode !== undefined && (code < 1 || code > 0x10FFFF)) return null
      tokens.push({ type: 'text', value: text !== undefined ? unescapeStringLiteral(text) : String.fromCodePoint(code) })
    } else if (quotedField !== undefined) {
      const value = quotedField.replace(/""/g, '"')
      if (!value) return null
      tokens.push({ type: 'field', value })
    } else if (number !== undefined) {
      tokens.push({ type: 'number', value: Number(number) })
    } else if (name !== undefined) {
      tokens.push({ type: 'name', value: name })
    } else if (punct !== undefined) {
      tokens.push({ type: 'punct', value: punct as Punct })
    }
  }
  return tokens
}

function isPunct(token: ExpressionToken | undefined, value: Punct): boolean {
  return token?.type === 'punct' && token.value === value
}

function isWord(token: ExpressionToken | undefined, word: string): boolean {
  return token?.type === 'name' && token.value.toLowerCase() === word
}

// The readers below follow QGIS's operator precedence, loosest first: `OR`,
// `AND`, `NOT`, `BETWEEN`, the comparisons, `~`, `IS`, `LIKE` and `IN`, then `+` and
// `-`, `*`, `/`, `//` and `%`, then `^` (right to left), `||`, and a unary minus
// tightest of all, so `1 + 2 || 3` is `1 + (2 || 3)` and `-2 ^ 2` is 4
// (`%left` and `%right` lines of `src/core/qgsexpressionparser.yy`,
// `qgis/QGIS@master`, read 2026-10-23, and `qgis/QGIS@16eddb2`, read 2026-10-26).

function readOr(tokens: ExpressionToken[], index: number): Read {
  return readLogic(tokens, index, 'or', readAnd)
}

function readAnd(tokens: ExpressionToken[], index: number): Read {
  return readLogic(tokens, index, 'and', readNot)
}

function readLogic(tokens: ExpressionToken[], index: number, op: 'and' | 'or', readOperand: (tokens: ExpressionToken[], index: number) => Read): Read {
  const first = readOperand(tokens, index)
  if (!first) return null

  const args = [first.node]
  let next = first.next
  while (isWord(tokens[next], op)) {
    const operand = readOperand(tokens, next + 1)
    if (!operand) return null
    args.push(operand.node)
    next = operand.next
  }
  return { node: args.length === 1 ? args[0]! : { kind: 'logic', op, args }, next }
}

function readNot(tokens: ExpressionToken[], index: number): Read {
  if (!isWord(tokens[index], 'not')) return readPredicate(tokens, index)
  const operand = readNot(tokens, index + 1)
  return operand && { node: { kind: 'not', arg: operand.node }, next: operand.next }
}

/** A value, and any comparison, `IS`, `LIKE`, `ILIKE`, `IN` or `BETWEEN` after it, left to right. */
function readPredicate(tokens: ExpressionToken[], index: number): Read {
  let read = readSum(tokens, index)
  while (read) {
    const left = read.node
    let next = read.next
    const token = tokens[next]

    if (token?.type === 'punct' && Object.hasOwn(COMPARISON_FUNCTIONS, token.value)) {
      const right = readSum(tokens, next + 1)
      read = right && { node: { kind: 'compare', op: token.value as Comparison, left, right: right.node }, next: right.next }
      continue
    }
    if (isPunct(token, '~')) {
      const right = readSum(tokens, next + 1)
      read = right && { node: { kind: 'predicate', op: 'regexp', negate: false, args: [left, right.node] }, next: right.next }
      continue
    }
    if (isWord(token, 'is')) {
      const negate = isWord(tokens[next + 1], 'not')
      const right = readSum(tokens, next + (negate ? 2 : 1))
      read = right && { node: { kind: 'predicate', op: 'is', negate, args: [left, right.node] }, next: right.next }
      continue
    }

    const negate = isWord(token, 'not')
    if (negate) next += 1
    const op = ['like', 'ilike', 'in', 'between'].find((word) => isWord(tokens[next], word)) as 'like' | 'ilike' | 'in' | 'between' | undefined
    if (!op) return negate ? null : read

    if (op === 'like' || op === 'ilike') {
      const pattern = readSum(tokens, next + 1)
      read = pattern && { node: { kind: 'predicate', op, negate, args: [left, pattern.node] }, next: pattern.next }
    } else if (op === 'in') {
      const list = readList(tokens, next + 1)
      read = list && { node: { kind: 'predicate', op, negate, args: [left, ...list.nodes] }, next: list.next }
    } else {
      const low = readSum(tokens, next + 1)
      const high = low && isWord(tokens[low.next], 'and') ? readSum(tokens, low.next + 1) : null
      read = high && { node: { kind: 'predicate', op, negate, args: [left, low!.node, high.node] }, next: high.next }
    }
  }
  return null
}

/** `(a, b, …)` from `index`: the expressions, and the index after the closing bracket. */
function readList(tokens: ExpressionToken[], index: number): { nodes: ExpressionNode[]; next: number } | null {
  if (!isPunct(tokens[index], '(')) return null
  const nodes: ExpressionNode[] = []
  let next = index + 1
  while (!isPunct(tokens[next], ')')) {
    if (next >= tokens.length) return null
    if (nodes.length > 0) {
      if (!isPunct(tokens[next], ',')) return null
      next += 1
    }
    const item = readOr(tokens, next)
    if (!item) return null
    nodes.push(item.node)
    next = item.next
  }
  return { nodes, next: next + 1 }
}

/** `a + b - c …` from `index`, left to right, or a lone product, and the index after it. */
function readSum(tokens: ExpressionToken[], index: number): Read {
  return readArithmetic(tokens, index, ['+', '-'], readProduct)
}

/** `a * b / c // d % e …` from `index`, left to right, or a lone power, and the index after it. */
function readProduct(tokens: ExpressionToken[], index: number): Read {
  return readArithmetic(tokens, index, ['*', '/', '//', '%'], readPower)
}

/** `a ^ b ^ …` from `index`, right to left, so `2 ^ 3 ^ 2` is `2 ^ 9`, or a lone concatenation, and the index after it. */
function readPower(tokens: ExpressionToken[], index: number): Read {
  const base = readConcat(tokens, index)
  if (!base || !isPunct(tokens[base.next], '^')) return base
  const exponent = readPower(tokens, base.next + 1)
  return exponent && { node: { kind: 'arithmetic', op: '^', left: base.node, right: exponent.node }, next: exponent.next }
}

function readArithmetic(tokens: ExpressionToken[], index: number, ops: Arithmetic[], readOperand: (tokens: ExpressionToken[], index: number) => Read): Read {
  let read = readOperand(tokens, index)
  while (read) {
    const token = tokens[read.next]
    if (token?.type !== 'punct' || !ops.includes(token.value as Arithmetic)) return read
    const right = readOperand(tokens, read.next + 1)
    read = right && { node: { kind: 'arithmetic', op: token.value as Arithmetic, left: read.node, right: right.node }, next: right.next }
  }
  return null
}

/**
 * `a || b || …` from `index`, or a lone unary term, and the index after it. It
 * is a call named `||`, kept apart from `concat`: QGIS gives NULL when any part
 * of `||` is NULL, where `concat` skips it (`QgsExpressionNodeBinaryOperator::evalNode`,
 * `boConcat`, `src/core/expression/qgsexpressionnodeimpl.cpp`, `qgis/QGIS@master`,
 * read 2026-10-25).
 */
function readConcat(tokens: ExpressionToken[], index: number): Read {
  const first = readUnary(tokens, index)
  if (!first) return null

  const terms = [first.node]
  let next = first.next
  while (isPunct(tokens[next], '||')) {
    const term = readUnary(tokens, next + 1)
    if (!term) return null
    terms.push(term.node)
    next = term.next
  }
  return { node: terms.length === 1 ? terms[0]! : { kind: 'call', name: '||', args: terms }, next }
}

/** A term, or a minus or plus before one: a minus before a number is the negative number. */
function readUnary(tokens: ExpressionToken[], index: number): Read {
  const token = tokens[index]
  if (!isPunct(token, '-') && !isPunct(token, '+')) return readIndexed(tokens, index)

  const operand = readUnary(tokens, index + 1)
  if (!operand || isPunct(token, '+')) return operand
  const { node } = operand
  return { node: node.kind === 'number' ? { kind: 'number', value: -node.value } : { kind: 'negate', arg: node }, next: operand.next }
}

/** A term and any `[index]` after it, read as `array_get`, as QGIS's index operator works on an array. */
function readIndexed(tokens: ExpressionToken[], index: number): Read {
  let read = readTerm(tokens, index)
  while (read && isPunct(tokens[read.next], '[')) {
    const position = readOr(tokens, read.next + 1)
    if (!position || !isPunct(tokens[position.next], ']')) return null
    read = { node: { kind: 'call', name: 'array_get', args: [read.node, position.node] }, next: position.next + 1 }
  }
  return read
}

/**
 * A field reference, quoted or bare, a string literal, a number,
 * `TRUE`, `FALSE`, `NULL`, a bracketed expression, a `CASE`,
 * or a call to one of the label functions, from `index`.
 */
function readTerm(tokens: ExpressionToken[], index: number): Read {
  const token = tokens[index]
  const after = tokens[index + 1]
  if (token?.type === 'field') return { node: { kind: 'field', name: token.value }, next: index + 1 }
  if (token?.type === 'text') return { node: { kind: 'text', value: token.value }, next: index + 1 }
  if (token?.type === 'number') return { node: { kind: 'number', value: token.value }, next: index + 1 }
  if (isPunct(token, '(')) {
    const inner = readOr(tokens, index + 1)
    return inner && isPunct(tokens[inner.next], ')') ? { node: inner.node, next: inner.next + 1 } : null
  }
  if (token?.type !== 'name') return null

  if (!isPunct(after, '(')) {
    const word = token.value.toLowerCase()
    if (word.startsWith('$')) {
      if (word === '$now') return { node: { kind: 'call', name: 'now', args: [] }, next: index + 1 }
      return Object.hasOwn(GEOMETRY_VALUES, word) || word === '$geometry' || FEATURE_COORDINATES.includes(word)
        ? { node: { kind: 'call', name: word, args: [] }, next: index + 1 }
        : null
    }
    // `@parent` is read inside an `aggregate` filter, and any other variable
    // where the caller says `variables`. A variable keeps its spelling, since
    // QGIS looks one up by its exact name: `@PARENT` is not `@parent`.
    if (word.startsWith('@')) return { node: { kind: 'call', name: token.value, args: [] }, next: index + 1 }
    if (word === 'true' || word === 'false') return { node: { kind: 'boolean', value: word === 'true' }, next: index + 1 }
    if (word === 'null') return { node: { kind: 'null' }, next: index + 1 }
    if (word === 'case') return readCase(tokens, index + 1)
    if (QGIS_KEYWORDS.has(word)) return null
    return { node: { kind: 'field', name: token.value }, next: index + 1 }
  }

  const written = token.value.toLowerCase()
  const name = Object.hasOwn(FUNCTION_ALIASES, written) ? FUNCTION_ALIASES[written]! : written
  const argumentRange = argumentRangeOf(name)
  if (!argumentRange) return null
  const list = readArguments(tokens, index + 1, NAMED_PARAMETERS[name])
  if (!list || list.nodes.length < argumentRange[0] || list.nodes.length > argumentRange[1]) return null
  return { node: { kind: 'call', name, args: list.nodes }, next: list.next }
}

/**
 * A call's arguments from its opening bracket, each by position or as
 * `name:=value`, in the order of the function's `parameters`, with a left-out
 * one given its `omitted` value. As in QGIS, a value by position cannot follow
 * a named one, and a name must be the function's and given once
 * (`exp_list` in `src/core/qgsexpressionparser.yy` and
 * `QgsExpressionNodeFunction::validateParams` in `qgsexpressionnodeimpl.cpp`,
 * `qgis/QGIS@master`, read 2026-10-27). Null for a named value where the
 * function has no `parameters`.
 */
function readArguments(
  tokens: ExpressionToken[],
  index: number,
  parameters: { names: string[], omitted: ExpressionNode } | undefined
): { nodes: ExpressionNode[]; next: number } | null {
  if (!isPunct(tokens[index], '(')) return null
  const positional: ExpressionNode[] = []
  const named = new Map<string, ExpressionNode>()
  let next = index + 1
  while (!isPunct(tokens[next], ')')) {
    if (next >= tokens.length) return null
    if (positional.length + named.size > 0) {
      if (!isPunct(tokens[next], ',')) return null
      next += 1
    }
    const nameToken = tokens[next]
    const isNamed = nameToken?.type === 'name' && isPunct(tokens[next + 1], ':=')
    const item = readOr(tokens, isNamed ? next + 2 : next)
    if (!item) return null
    if (isNamed) {
      const position = parameters?.names.indexOf(nameToken.value.toLowerCase()) ?? -1
      if (position < 0 || position < positional.length || named.has(parameters!.names[position]!)) return null
      named.set(parameters!.names[position]!, item.node)
    } else {
      if (named.size > 0) return null
      positional.push(item.node)
    }
    next = item.next
  }
  if (named.size === 0) return { nodes: positional, next: next + 1 }
  const nodes = parameters!.names.map((parameter, position) => positional[position] ?? named.get(parameter) ?? parameters!.omitted)
  return { nodes, next: next + 1 }
}

/** `WHEN … THEN …`, one or more, an optional `ELSE …`, and `END`, from just after `CASE`. */
function readCase(tokens: ExpressionToken[], index: number): Read {
  const whens: Array<{ when: ExpressionNode; then: ExpressionNode }> = []
  let next = index
  while (isWord(tokens[next], 'when')) {
    const when = readOr(tokens, next + 1)
    if (!when || !isWord(tokens[when.next], 'then')) return null
    const then = readOr(tokens, when.next + 1)
    if (!then) return null
    whens.push({ when: when.node, then: then.node })
    next = then.next
  }
  if (whens.length === 0) return null

  let otherwise: ExpressionNode | null = null
  if (isWord(tokens[next], 'else')) {
    const read = readOr(tokens, next + 1)
    if (!read) return null
    otherwise = read.node
    next = read.next
  }
  return isWord(tokens[next], 'end') ? { node: { kind: 'case', whens, otherwise }, next: next + 1 } : null
}

/** The fewest and most arguments a label function takes, or null for a function this reader does not read. */
function argumentRangeOf(name: string): [min: number, max: number] | null {
  if (name === 'concat') return [1, Infinity]
  if (Object.hasOwn(ONE_ARGUMENT_FUNCTIONS, name)) return [1, 1]
  return Object.hasOwn(QGIS_ONLY_FUNCTIONS, name) ? QGIS_ONLY_FUNCTIONS[name]! : null
}

/** The nodes directly under a node. */
function childNodes(node: ExpressionNode): ExpressionNode[] {
  switch (node.kind) {
    case 'call':
    case 'predicate':
    case 'logic':
      return node.args
    case 'arithmetic':
    case 'compare':
      return [node.left, node.right]
    case 'negate':
    case 'not':
      return [node.arg]
    case 'case':
      return [...node.whens.flatMap(({ when, then }) => [when, then]), ...(node.otherwise ? [node.otherwise] : [])]
    default:
      return []
  }
}

/** Whether a node is a `+` or `-` with a `make_interval` call as its right side. */
function isAddedInterval(node: ExpressionNode): node is ExpressionNode & { kind: 'arithmetic' } {
  return node.kind === 'arithmetic' && (node.op === '+' || node.op === '-') && node.right.kind === 'call' && node.right.name === 'make_interval'
}

/**
 * The `now()` calls at or under a node that stand where the evaluator takes a
 * date (`readQgisExpression`). `dated` says whether the node itself stands in
 * one; `dates` is the caller's option, without which only the first argument
 * of a `DATE_TAKERS` call does.
 */
function findDatedNows(node: ExpressionNode, dated: boolean, dates: boolean): ExpressionNode[] {
  if (node.kind === 'call' && node.name === 'now') return dated ? [node] : []
  return datedChildren(node, dated, dates).flatMap(([child, childDated]) => findDatedNows(child, childDated, dates))
}

/** The nodes directly under a node, each with whether it stands where a date is taken. */
function datedChildren(node: ExpressionNode, dated: boolean, dates: boolean): Array<[ExpressionNode, boolean]> {
  if (node.kind === 'call' && DATE_TAKERS.includes(node.name)) return node.args.map((arg, index) => [arg, index === 0])
  if (dates) {
    if (node.kind === 'compare') return [[node.left, true], [node.right, true]]
    if (isAddedInterval(node)) return [[node.left, dated], [node.right, false]]
    if (node.kind === 'call' && node.name === 'if') return node.args.map((arg, index) => [arg, dated && index > 0])
    if (node.kind === 'call' && node.name === 'coalesce') return node.args.map((arg) => [arg, dated])
    if (node.kind === 'case') {
      return [
        ...node.whens.flatMap(({ when, then }): Array<[ExpressionNode, boolean]> => [[when, false], [then, dated]]),
        ...(node.otherwise ? [[node.otherwise, dated] as [ExpressionNode, boolean]] : [])
      ]
    }
  }
  return childNodes(node).map((child) => [child, false])
}

/** The `make_interval` calls that are the right side of a `+` or `-` at or under a node. */
function findAddedIntervals(node: ExpressionNode): ExpressionNode[] {
  const own = isAddedInterval(node) ? [node.right] : []
  return [...own, ...childNodes(node).flatMap(findAddedIntervals)]
}

/** The calls that read the array an `overlay_` call gives. */
const ARRAY_READERS = ['array_first', 'array_get', 'array_contains']

/**
 * Whether an expression's reads of other layers are ones the caller can answer.
 * With `allowed` false, it holds none but a `KeyAggregate`, and with
 * `keyAggregatesAllowed` false none of those, or with `severalKeysAllowed`
 * false none with more than one pair. Otherwise each `overlay_within`,
 * `overlay_intersects` or `overlay_nearest` gives an expression and is the array that
 * `array_first` or a whole-number `[index]` reads, or that `array_contains`
 * searches; each `aggregate` is a
 * `count`, `min`, `max` or `concatenate` of the features its filter
 * `intersects($geometry, geometry(@parent))`, or its filter by a key
 * (`readParentKeys`), keeps, with no `order_by`; the layer is named in
 * text; the target's expression and filter read only the target's fields; and
 * `array_first`, `array_get`, `array_contains` and the calls of those filters
 * stand nowhere else.
 */
function areLookupsReadable(root: ExpressionNode, allowed: boolean, keyAggregatesAllowed: boolean, severalKeysAllowed: boolean): boolean {
  const lookups = findCalls(root, ...LOOKUPS)
  if (lookups.length === 0) {
    return findCalls(root, ...ARRAY_READERS, ...PARENT_GEOMETRY_CALLS).length === 0
  }
  const keyFilters = lookups.map(readKeyFilter).filter((keys) => keys !== null)
  if (keyFilters.length > 0 && !keyAggregatesAllowed) return false
  if (keyFilters.some((keys) => keys.length > 1) && !severalKeysAllowed) return false
  if (keyFilters.length < lookups.length && !allowed) return false
  if (!lookups.every(isReadableLookup)) return false
  const overlays: ExpressionNode[] = lookups.filter((call) => call.name !== 'aggregate')
  const readers = findCalls(root, ...ARRAY_READERS)
  if (readers.length !== overlays.length) return false
  if (!readers.every((reader) => overlays.includes(reader.args[0]!))) return false
  if (readers.some((reader) => reader.name === 'array_get' && !isWholeNumber(reader.args[1]))) return false
  const filterCalls = (lookups.length - overlays.length - keyFilters.length) * PARENT_GEOMETRY_CALLS.length + keyFilters.flat().length
  return findCalls(root, ...PARENT_GEOMETRY_CALLS).length === filterCalls
}

function isWholeNumber(node: ExpressionNode | undefined): boolean {
  return node?.kind === 'number' && Number.isInteger(node.value)
}

/** The arguments a lookup was given, by name, a left-out one read as NULL. */
function lookupArguments(call: ExpressionNode & { kind: 'call' }): Record<string, ExpressionNode> {
  const names = NAMED_PARAMETERS[call.name]!.names
  return Object.fromEntries(names.map((name, position) => [name, call.args[position] ?? { kind: 'null' }]))
}

/** An expression over the target's own fields: no read of another layer, form, shape or variable. */
function readsTargetFieldsOnly(node: ExpressionNode): boolean {
  return findCalls(node, ...LOOKUPS, ...KEY_LOOKUP_CALLS, ...PARENT_GEOMETRY_CALLS, ...ARRAY_READERS, 'current_value', 'represent_value', ...AGGREGATES, ...Object.keys(GEOMETRY_VALUES)).length === 0
    && findVariables(node).length === 0
}

/** Whether a node is `geometry(@parent)`, the shape of the record an `aggregate` is worked out for. */
function isParentShape(node: ExpressionNode | undefined): boolean {
  return node?.kind === 'call' && node.name === 'geometry' && node.args[0]?.kind === 'call' && node.args[0].name === '@parent'
}

function isParentIntersectsFilter(node: ExpressionNode): boolean {
  if (node.kind !== 'call' || node.name !== 'intersects') return false
  const [first, second] = node.args
  return (isRecordShape(first) && isParentShape(second)) || (isParentShape(first) && isRecordShape(second))
}

/** The field a node reads of the record an `aggregate` is worked out for, written `attribute(@parent, 'field')`, or null for any other node. */
function readParentField(node: ExpressionNode): string | null {
  if (node.kind !== 'call' || node.name !== 'attribute') return null
  const [feature, field] = node.args
  return feature?.kind === 'call' && feature.name === '@parent' && field?.kind === 'text' && field.value ? field.value : null
}

/**
 * Each pair of fields an `aggregate` filter by a key compares, in its order:
 * `"field" = attribute(@parent, 'parentField')`, either way round, or two or
 * more of them joined by `AND`. Null for a filter that holds anything else.
 */
function readParentKeys(node: ExpressionNode): KeyPair[] | null {
  if (node.kind === 'logic' && node.op === 'and') {
    const pairs = node.args.map(readParentKeys)
    return pairs.every((pair) => pair !== null) ? pairs.flat() : null
  }
  if (node.kind !== 'compare' || node.op !== '=') return null
  const [own, parent] = node.left.kind === 'field' ? [node.left, node.right] : [node.right, node.left]
  const parentField = readParentField(parent)
  return own.kind === 'field' && parentField !== null ? [{ field: own.name, parentField }] : null
}

/** The pairs of an `aggregate` with a filter by a key, or null for any other call. */
function readKeyFilter(call: CallNode): KeyPair[] | null {
  return call.name === 'aggregate' ? readParentKeys(lookupArguments(call).filter!) : null
}

/** Whether a call is an `aggregate` with a filter by a key: `KeyAggregate`. */
function isKeyAggregate(call: CallNode): boolean {
  return readKeyFilter(call) !== null
}

/** A coordinate system's code, an authority and a name such as `EPSG:7899`. QGIS knows none with a space around it. */
const CRS_CODE = /^[A-Za-z][A-Za-z0-9_]*:[A-Za-z0-9_.]+$/

/** Whether a node is a coordinate system's code written as text. */
function isCrsCode(node: ExpressionNode | undefined): node is ExpressionNode & { kind: 'text' } {
  return node?.kind === 'text' && CRS_CODE.test(node.value)
}

/**
 * The coordinate system a distance from the other layer's feature to the
 * record is measured in: C of
 * `distance(transform($geometry, 'A', 'C'), transform(geometry(@parent), 'B', 'C'))`,
 * either argument first. Null for any other node, one whose two shapes are
 * taken to systems written differently among them.
 */
function readParentDistance(node: ExpressionNode): string | null {
  if (node.kind !== 'call' || node.name !== 'distance') return null
  const systems = node.args.map((arg) => {
    if (arg.kind !== 'call' || arg.name !== 'transform') return null
    const [, from, to] = arg.args
    return isCrsCode(from) && isCrsCode(to) ? to.value : null
  })
  const [first, second] = node.args.map((arg) => (arg.kind === 'call' ? arg.args[0] : undefined))
  if (!(isRecordShape(first) && isParentShape(second)) && !(isParentShape(first) && isRecordShape(second))) return null
  return systems[0] === systems[1] ? systems[0]! : null
}

/** The `distance` a `count`, `min` or `max` with a filter by a key works out, where `readParentDistance` reads it, or null. */
function readMeasuredDistance(call: CallNode): ExpressionNode | null {
  const { aggregate, expression } = lookupArguments(call)
  if (!isKeyAggregate(call) || readParentDistance(expression!) === null) return null
  // QGIS 3.34.4 gives an error for `concatenate` of a distance.
  return aggregate!.kind === 'text' && aggregate!.value.toLowerCase() !== 'concatenate' ? expression! : null
}

function isReadableLookup(call: ExpressionNode & { kind: 'call' }): boolean {
  const args = lookupArguments(call)
  const layer = args.layer!
  const expression = args.expression!
  if (layer.kind !== 'text' || !layer.value.trim()) return false
  if (expression.kind === 'null' || !readsTargetFieldsOnly(expression)) return false
  if (call.name === 'aggregate') {
    const aggregate = args.aggregate!
    return aggregate.kind === 'text'
      && (LOOKUP_AGGREGATES as readonly string[]).includes(aggregate.value.toLowerCase())
      && (isParentIntersectsFilter(args.filter!) || isKeyAggregate(call))
      && (args.concatenator!.kind === 'null' || args.concatenator!.kind === 'text')
      && args.order_by!.kind === 'null'
  }
  const isReadableOverlay = (args.filter!.kind === 'null' || readsTargetFieldsOnly(args.filter!))
    && (args.limit!.kind === 'null' || isWholeNumber(args.limit))
    && (args.cache!.kind === 'null' || args.cache!.kind === 'boolean')
  if (call.name === 'overlay_nearest') {
    return isReadableOverlay && (args.max_distance!.kind === 'null' || (args.max_distance!.kind === 'number' && args.max_distance!.value >= 0))
  }
  if (call.name === 'overlay_intersects') {
    const sort = args.sort_by_intersection_size!
    return isReadableOverlay
      && args.min_overlap!.kind === 'null'
      && args.min_inscribed_circle_radius!.kind === 'null'
      && args.return_details!.kind === 'null'
      && (sort.kind === 'null' || (sort.kind === 'text' && OVERLAP_SORTS.has(sort.value.trim().toLowerCase())))
  }
  return isReadableOverlay
}

/** The values of `sort_by_intersection_size` that QGIS takes: `des` for the largest overlap first, `asc` for the smallest. */
const OVERLAP_SORTS = new Map<string, 'descending' | 'ascending'>([['des', 'descending'], ['asc', 'ascending']])

/** The `LayerLookup` a readable lookup call makes. */
function toLayerLookup(call: ExpressionNode & { kind: 'call' }): LayerLookup {
  const args = lookupArguments(call)
  const isAggregate = call.name === 'aggregate'
  const layer = args.layer!
  const limit = args.limit
  const isNearest = call.name === 'overlay_nearest'
  const sort = args.sort_by_intersection_size
  const maxDistance = args.max_distance
  const lookup: Omit<LayerLookup, 'key'> = {
    layer: layer.kind === 'text' ? layer.value.trim() : '',
    predicate: call.name === 'overlay_within' ? 'within' : isNearest ? 'nearest' : 'intersects',
    expression: args.expression!,
    filter: isAggregate || args.filter!.kind === 'null' ? null : args.filter!,
    // `overlay_nearest` gives the one nearest feature unless it is given a limit, and every one for a limit of -1.
    limit: isAggregate ? null : limit?.kind === 'number' ? (limit.value >= 0 ? limit.value : null) : isNearest ? 1 : null
  }
  if (sort?.kind === 'text') lookup.sortByOverlap = OVERLAP_SORTS.get(sort.value.trim().toLowerCase())
  if (maxDistance?.kind === 'number') lookup.maxDistance = maxDistance.value
  return { key: JSON.stringify(lookup), ...lookup }
}

/**
 * The reads of other layers in an expression `readQgisExpression` read with
 * `lookups`, one per distinct read. An `aggregate` with a filter by a key is
 * none of these: `readKeyAggregates` gives it.
 */
export function readLayerLookups(node: ExpressionNode): LayerLookup[] {
  const lookups = new Map<string, LayerLookup>()
  for (const call of findCalls(node, ...LOOKUPS)) {
    if (isKeyAggregate(call)) continue
    const lookup = toLayerLookup(call)
    lookups.set(lookup.key, lookup)
  }
  return [...lookups.values()]
}

/** The `KeyAggregate` a readable `aggregate` with a filter by a key makes. */
function toKeyAggregate(call: CallNode): KeyAggregate {
  const { layer, aggregate, expression, filter } = lookupArguments(call)
  const keys = readParentKeys(filter!)!
  const crs = readParentDistance(expression!)
  const lookup: Omit<KeyAggregate, 'key'> = {
    layer: layer!.kind === 'text' ? layer!.value.trim() : '',
    ...keys[0]!,
    keys,
    aggregate: (aggregate!.kind === 'text' ? aggregate!.value.toLowerCase() : 'count') as KeyAggregate['aggregate'],
    expression: expression!,
    ...(crs === null ? {} : { distance: { crs } })
  }
  return { key: JSON.stringify(lookup), ...lookup }
}

/**
 * The aggregates of other layers' features found by a key in an expression
 * `readQgisExpression` read with `keyAggregates`, one per distinct read.
 */
export function readKeyAggregates(node: ExpressionNode): KeyAggregate[] {
  const lookups = new Map<string, KeyAggregate>()
  for (const call of findCalls(node, 'aggregate')) {
    if (!isKeyAggregate(call)) continue
    const lookup = toKeyAggregate(call)
    lookups.set(lookup.key, lookup)
  }
  return [...lookups.values()]
}

/**
 * A line from a feature's own point to the nearest point of the features of
 * another layer that hold its keys, which a marker symbol draws with a
 * **Geometry Generator** of type LineString (`readKeyLine`): `layer`, named by
 * its name or its QGIS id, and `keys`, each pair of fields its filter compares,
 * matched as a `KeyAggregate`'s are. `fromCrs` and `toCrs` are the coordinate
 * systems of the `transform` around the other layer's shapes, as written, such
 * as `EPSG:7844`; neither is there where the expression has no `transform`.
 *
 * The line is in the coordinate system of the layer the style is on. So
 * `toCrs` is meant to be that system, and `fromCrs` the other layer's, and
 * with neither the two layers are meant to share one. This reader does not
 * know the layers' systems, so a caller compares them. Where they do not
 * agree, QGIS draws a line to the wrong place, with no error.
 *
 * What QGIS 3.34.4 gives, from a run on memory layers:
 *
 * - One line for each feature, to the one nearest point, however many
 *   features hold the keys and where they overlap. The point is on the edge
 *   of a polygon.
 * - The nearest is by the coordinates as they stand in the layer's own system.
 *   In `EPSG:4326` that is degrees: at 37° south a polygon 0.009° away
 *   to the south (999 m) was taken before one 0.0095° away to the east (845 m).
 * - A feature inside a polygon gives a line of no length, from its point to
 *   the same point. A square cap draws that as a dot the width of the line,
 *   and a flat or a round one draws nothing.
 * - No line is drawn where no feature holds the keys, a key is NULL, the
 *   feature has no geometry or an empty one, or no feature found has a shape.
 *   The symbol's other layers are drawn as ever. A feature found with no
 *   geometry beside one that has it is passed over.
 * - No line is drawn for a multipoint, even one of a single point, since
 *   `make_line` takes points.
 * - An unknown system in `transform` leaves the shapes as they are.
 */
export interface KeyLine {
  layer: string
  keys: readonly KeyPair[]
  fromCrs?: string
  toCrs?: string
}

/**
 * The `KeyLine` a Geometry Generator's expression draws, written
 * `make_line($geometry, closest_point(transform(aggregate('layer', 'collect', $geometry, filter), 'A', 'B'), $geometry))`,
 * with `make_line`'s two points either way round, with the `transform` or
 * without it, and with a filter `readParentKeys` reads. Null for any other
 * expression. `collect`, which gives shapes rather than values, is read
 * nowhere else.
 */
export function readKeyLine(expression: string): KeyLine | null {
  const root = readTree(expression)
  if (root?.kind !== 'call' || root.name !== 'make_line') return null
  const [first, second] = root.args
  const nearest = isRecordShape(first) ? second : isRecordShape(second) ? first : undefined
  if (nearest?.kind !== 'call' || nearest.name !== 'closest_point' || !isRecordShape(nearest.args[1])) return null
  const shapes = nearest.args[0]!
  if (shapes.kind !== 'call' || shapes.name !== 'transform') return readCollectedByKey(shapes)
  const [collected, from, to] = shapes.args
  const found = readCollectedByKey(collected!)
  return found && isCrsCode(from) && isCrsCode(to) ? { ...found, fromCrs: from.value, toCrs: to.value } : null
}

/** The layer and keys of `aggregate('layer', 'collect', $geometry, filter)` with a filter by a key, or null for any other node. */
function readCollectedByKey(node: ExpressionNode): { layer: string, keys: KeyPair[] } | null {
  if (node.kind !== 'call' || node.name !== 'aggregate') return null
  const { layer, aggregate, expression, filter, concatenator, order_by } = lookupArguments(node)
  const keys = readParentKeys(filter!)
  if (!keys || layer!.kind !== 'text' || !layer!.value.trim() || !isRecordShape(expression)) return null
  if (aggregate!.kind !== 'text' || aggregate!.value.toLowerCase() !== 'collect') return null
  return concatenator!.kind === 'null' && order_by!.kind === 'null' ? { layer: layer!.value.trim(), keys } : null
}

/**
 * Whether an expression's reads of another layer by a key are ones the caller
 * can answer. With `allowed` false, it holds none. Otherwise every `attribute`
 * names a field in text and reads a `get_feature`, every `get_feature` is the
 * feature an `attribute` reads, and each `get_feature` names its layer and its
 * key field in text and gives a value that reads only the record's own fields.
 * An `attribute` of `@parent` is set aside: `areLookupsReadable` checks it. So
 * is each `KeyShapeTest`, which `isReadableKeyShapeTest` checks.
 */
function areKeyLookupsReadable(root: ExpressionNode, allowed: boolean): boolean {
  const features = findCalls(root, 'get_feature')
  const attributes = findCalls(root, 'attribute').filter((call) => readParentField(call) === null)
  if (features.length === 0 && attributes.length === 0) return true
  if (!allowed || attributes.length !== features.length) return false
  return attributes.every(isReadableKeyLookup)
}

function isReadableKeyLookup(call: CallNode): boolean {
  const [feature, attribute] = call.args
  return isFeatureByKey(feature) && isReadableFeatureByKey(feature) && attribute?.kind === 'text' && attribute.value !== ''
}

function isFeatureByKey(node: ExpressionNode | undefined): node is CallNode {
  return node?.kind === 'call' && node.name === 'get_feature'
}

/** Whether a `get_feature` names its layer and its key field in text and gives a value that reads only the record's own fields. */
function isReadableFeatureByKey(feature: CallNode): boolean {
  const [layer, field, value] = feature.args
  return layer?.kind === 'text' && layer.value.trim() !== ''
    && field?.kind === 'text' && field.value !== ''
    && value !== undefined && value.kind !== 'null' && readsTargetFieldsOnly(value)
}

/** The layer and key field a readable `get_feature` names. */
function keyOfFeature(feature: CallNode): { layer: string, field: string } {
  const [layer, field] = feature.args
  return { layer: layer?.kind === 'text' ? layer.value.trim() : '', field: field?.kind === 'text' ? field.value : '' }
}

/** The `KeyLookup` a readable `attribute(get_feature(…), …)` makes. */
function toKeyLookup(call: CallNode): KeyLookup {
  const [feature, attribute] = call.args as [CallNode, ExpressionNode]
  const lookup: Omit<KeyLookup, 'key'> = { ...keyOfFeature(feature), attribute: attribute.kind === 'text' ? attribute.value : '' }
  return { key: JSON.stringify(lookup), ...lookup }
}

/**
 * The reads of other layers by a key in an expression `readQgisExpression`
 * read with `keyLookups`, one per distinct layer, key field and field read.
 */
export function readKeyLookups(node: ExpressionNode): KeyLookup[] {
  const lookups = new Map<string, KeyLookup>()
  for (const call of findCalls(node, 'attribute')) {
    if (readParentField(call) !== null) continue
    const lookup = toKeyLookup(call)
    lookups.set(lookup.key, lookup)
  }
  return [...lookups.values()]
}

/** Whether a node is `within` or `intersects` of two features, each `geometry(get_feature(…))`: `KeyShapeTest`. */
function isKeyShapeTest(node: ExpressionNode): boolean {
  return node.kind === 'call' && KEY_SHAPE_TEST_CALLS.includes(node.name)
    && node.args.every((arg) => arg.kind === 'call' && arg.name === 'geometry' && isFeatureByKey(arg.args[0]))
}

/** The two `get_feature` calls of a `KeyShapeTest`. */
function keyShapeFeatures(test: CallNode): CallNode[] {
  return test.args.map((shape) => (shape as CallNode).args[0] as CallNode)
}

function isReadableKeyShapeTest(test: CallNode): boolean {
  return keyShapeFeatures(test).every(isReadableFeatureByKey)
}

/** The two values a `KeyShapeTest` looks up. */
function keyShapeValues(test: CallNode): ExpressionNode[] {
  return keyShapeFeatures(test).map((feature) => feature.args[2]!)
}

/** The `KeyShapeTest` a readable call makes. */
function toKeyShapeTest(call: CallNode): KeyShapeTest {
  const predicate = call.name as KeyShapeTest['predicate']
  const shapes = keyShapeFeatures(call).map(keyOfFeature)
  return {
    key: JSON.stringify({ predicate, shapes }),
    predicate,
    shapes: shapes.map((shape) => ({ key: JSON.stringify(shape), ...shape })) as [KeyShape, KeyShape]
  }
}

/**
 * The tests of two features found by a key in an expression
 * `readQgisExpression` read with `keyShapeTests`, one per distinct function,
 * layers and key fields.
 */
export function readKeyShapeTests(node: ExpressionNode): KeyShapeTest[] {
  const tests = new Map<string, KeyShapeTest>()
  for (const call of findCalls(node, ...KEY_SHAPE_TEST_CALLS).filter(isKeyShapeTest)) {
    const test = toKeyShapeTest(call)
    tests.set(test.key, test)
  }
  return [...tests.values()]
}

/** The calls to any of the named functions at or under a node. */
function findCalls(node: ExpressionNode, ...names: string[]): Array<ExpressionNode & { kind: 'call' }> {
  const own = node.kind === 'call' && names.includes(node.name) ? [node] : []
  return [...own, ...childNodes(node).flatMap((child) => findCalls(child, ...names))]
}

/**
 * The form fields an expression reads through `current_value`, or null where
 * QGIS could not tell. QGIS names them by evaluating each call's argument with
 * no feature (`expressionFormAttributes`,
 * `src/core/fieldformatter/qgsvaluerelationfieldformatter.cpp`,
 * `qgis/QGIS@master`, read 2026-10-24), so an argument that reads a field
 * gives a blank name and the filter is not used. This reader takes a text
 * literal as the one constant argument. An empty list is an expression that
 * reads no form value.
 */
export function readCurrentValueFields(node: ExpressionNode): string[] | null {
  const fields: string[] = []
  for (const call of findCalls(node, 'current_value')) {
    const arg = call.args[0]
    if (arg?.kind !== 'text' || !arg.value) return null
    fields.push(arg.value)
  }
  return fields
}

/**
 * The fields an expression names, each once, in the order it first names
 * them. An `aggregate` with a filter by a key names each of the record's
 * fields it looks up, and none of the other layer's.
 */
export function readExpressionFields(node: ExpressionNode): string[] {
  const keys = node.kind === 'call' ? readKeyFilter(node) : null
  if (keys) return [...new Set(keys.map((pair) => pair.parentField))]
  const own = node.kind === 'field' ? [node.name] : []
  return [...new Set([...own, ...childNodes(node).flatMap(readExpressionFields)])]
}

/**
 * The `{{field}}` template of a label made only of fields, text and joins, or
 * null where it holds anything else. A template draws a field with no value as
 * blank, which is what `concat` does, so a `||` join is a template only when
 * none of its parts can be NULL.
 */
export function expressionToTemplate(node: ExpressionNode): string | null {
  switch (node.kind) {
    case 'field':
      return `{{${node.name}}}`
    case 'text':
      return node.value
    case 'number':
    case 'boolean':
      return String(node.value)
    case 'null':
      return ''
    case 'call': {
      if (node.name === '||' && !node.args.every((arg) => arg.kind === 'text' || arg.kind === 'number' || arg.kind === 'boolean')) return null
      if (node.name !== 'concat' && node.name !== '||') return null
      const parts = node.args.map(expressionToTemplate)
      return parts.every((part) => part !== null) ? parts.join('') : null
    }
    default:
      return null
  }
}

/**
 * The GeoStyler function for a label. A comparison, `AND`, `OR`, `NOT`, `IN`,
 * `BETWEEN`, `CASE` and the four arithmetic operators take GeoStyler's own
 * names (`add`, `sub`, `mul`, `div`); `IS`, `LIKE`, `ILIKE` and
 * `QGIS_ONLY_FUNCTIONS` are `custom` functions with the QGIS name.
 */
export function expressionToGeoStylerFunction(node: ExpressionNode): unknown {
  const negated = (fn: unknown, negate: boolean) => (negate ? { name: 'not', args: [fn] } : fn)
  switch (node.kind) {
    case 'field':
      return { name: 'property', args: [node.name] }
    case 'null':
      return null
    case 'text':
    case 'number':
    case 'boolean':
      return node.value
    case 'compare':
      return { name: COMPARISON_FUNCTIONS[node.op], args: [expressionToGeoStylerFunction(node.left), expressionToGeoStylerFunction(node.right)] }
    case 'logic':
      return { name: node.op === 'and' ? 'all' : 'any', args: node.args.map(expressionToGeoStylerFunction) }
    case 'not':
      return { name: 'not', args: [expressionToGeoStylerFunction(node.arg)] }
    case 'arithmetic':
      return { name: ARITHMETIC_FUNCTIONS[node.op], args: [expressionToGeoStylerFunction(node.left), expressionToGeoStylerFunction(node.right)] }
    case 'negate':
      return { name: 'custom', fnName: 'negate', args: [expressionToGeoStylerFunction(node.arg)] }
    case 'predicate': {
      const args = node.args.map(expressionToGeoStylerFunction)
      const fn = node.op === 'in' || node.op === 'between' ? { name: node.op, args } : { name: 'custom', fnName: node.op, args }
      return negated(fn, node.negate)
    }
    case 'case':
      return {
        name: 'case',
        args: [
          node.otherwise ? expressionToGeoStylerFunction(node.otherwise) : null,
          ...node.whens.map(({ when, then }) => ({ case: expressionToGeoStylerFunction(when), value: expressionToGeoStylerFunction(then) }))
        ]
      }
    case 'call': {
      if (isCoordinateCall(node)) return coordinateFunction(node as CallNode)
      if (isFormShapeIntersects(node)) return { name: 'custom', fnName: FORM_SHAPE_INTERSECTS, args: [] }
      if (isKeyShapeTest(node)) return { name: 'custom', fnName: KEY_SHAPE_TEST, args: [toKeyShapeTest(node).key, ...keyShapeValues(node).map(expressionToGeoStylerFunction)] }
      const variable = variableName(node)
      if (variable !== null) return { name: 'custom', fnName: EXPRESSION_VARIABLE, args: [variable] }
      const point = variableName(node.args[0])
      if (POINT_PARTS.includes(node.name) && point !== null) return { name: 'custom', fnName: EXPRESSION_VARIABLE, args: [point, node.name] }
      // Before the arguments are converted: a filter by a key holds an `attribute(@parent, …)`, which is no function of its own.
      if (node.name === 'aggregate') {
        const { aggregate, concatenator } = lookupArguments(node)
        return {
          name: 'custom',
          fnName: 'aggregate',
          args: [
            aggregate!.kind === 'text' ? aggregate!.value.toLowerCase() : null,
            concatenator!.kind === 'text' ? concatenator!.value : '',
            { name: 'custom', fnName: LAYER_LOOKUP, args: [(isKeyAggregate(node) ? toKeyAggregate(node) : toLayerLookup(node)).key] }
          ]
        }
      }
      const args = node.args.map(expressionToGeoStylerFunction)
      if (node.name === 'concat') return { name: 'strConcat', args }
      if (node.name === '||') return { name: 'custom', fnName: '||', args }
      if (Object.hasOwn(GEOMETRY_VALUES, node.name)) return { name: 'custom', fnName: node.name, args: [node.factor ?? null] }
      if (node.name === 'overlay_within' || node.name === 'overlay_intersects' || node.name === 'overlay_nearest') return { name: 'custom', fnName: LAYER_LOOKUP, args: [toLayerLookup(node).key] }
      if (node.name === 'attribute') {
        const value = (node.args[0] as CallNode).args[2]!
        return { name: 'custom', fnName: KEY_LOOKUP, args: [toKeyLookup(node).key, expressionToGeoStylerFunction(value)] }
      }
      if (Object.hasOwn(QGIS_ONLY_FUNCTIONS, node.name)) return { name: 'custom', fnName: node.name, args }
      return { name: ONE_ARGUMENT_FUNCTIONS[node.name]!, args }
    }
  }
}
