import '../tests/xmlParser.ts'

import { describe, expect, it } from 'vitest'

import { readCollectionActions, readCollectionComputedFields, readCollectionFieldEditRules, readCollectionFieldRulesLeftOut } from './normalizedProject.ts'
import { generateServerStacCatalogue, withoutHiddenFields } from './serverStacCatalogue.ts'
import { generateStacCatalogue } from './stacCatalogue.ts'
import { readNewFeatureFields, validateNewFeature } from './validateNewFeature.ts'
import { collectCatalogueCollections } from '../model/stacTreeWalk.ts'
import { parseQgsXml } from '../parse/parseQgsXml.ts'
import actionsXml from '../../spec/examples/actions/project.qgs?raw'
import computedXml from '../../spec/examples/computed/project.qgs?raw'
import computedPrecisionXml from '../../spec/examples/computed-precision/project.qgs?raw'
import keyAggregateDistanceXml from '../../spec/examples/key-aggregate-distance/project.qgs?raw'
import keyAggregateXml from '../../spec/examples/key-aggregate/project.qgs?raw'
import keyLookupXml from '../../spec/examples/key-lookup/project.qgs?raw'
import keyShapeTestXml from '../../spec/examples/key-shape-test/project.qgs?raw'

import type { StacCollection, TableColumn } from '../model/Stac.ts'

const SERVER = 'https://qgis.example.test/ows'
const DRAWING_ADDRESS = '[% \'https://files.example.test/drawings/\' || "drawing_ref" || \'.pdf\' %]'
const FAULT_ADDRESS = 'https://faults.example.test/new?pipe=[% "drawing_ref" %]'
const OPEN_DRAWING_ACTION = { id: '{0b9b8a91-2547-4611-9851-8279358fbe6c}', name: 'Open drawing', address: DRAWING_ADDRESS, shortName: 'Drawing', icon: ':/images/themes/default/mActionOpen.svg', scopes: ['Canvas', 'Feature'] }
const REPORT_FAULT_ACTION = { id: '{5d0c2f7e-8a41-4b6e-9f3a-2c7d1e9b4a60}', name: 'Report a fault', address: FAULT_ADDRESS, icon: 'https://icons.example.test/fault.svg', scopes: ['Canvas', 'Field', 'Feature'], editableOnly: true }
const KEY_CONSTRAINT = '"us_level" >= attribute(get_feature(\'Pits\', \'pit_no\', "up_pit_no"), \'floor_level\')'
const GRADE = '("us_level" - "ds_level") / $length'
/** Virtual field expressions `readQgisExpression(expression, { geometry: true })` cannot read, each as `test_computed_and_actions.py` lists them too. */
const UNREADABLE_COMPUTED = [
  'sum("us_level")',
  'aggregate(\'Pits\', \'max\', "floor_level")',
  '"us_level" - @pit_floor',
  'attribute(get_feature(\'Pits\', \'pit_no\', "up_pit_no"), \'floor_level\')',
  'current_value(\'us_level\')',
  '"us_level" -'
]
/** The computed example with its expression replaced, the replacement escaped as QGIS writes an attribute. */
const withGrade = (expression: string): string =>
  computedXml.replace('expression="(&quot;us_level&quot; - &quot;ds_level&quot;) / $length"', `expression="${expression.replaceAll('&', '&amp;').replaceAll('"', '&quot;').replaceAll('<', '&lt;')}"`)

const columnsOf = (collection: StacCollection): TableColumn[] => (collection['table:columns'] ?? []) as TableColumn[]
const columnOf = (collection: StacCollection, name: string): TableColumn => columnsOf(collection).find((column) => column.name === name)!
const collectionsOf = (xml: string, options?: Parameters<typeof parseQgsXml>[1]): StacCollection[] => collectCatalogueCollections(generateStacCatalogue(parseQgsXml(xml, options)))
const servedOf = (xml: string, options?: Parameters<typeof parseQgsXml>[1]): StacCollection[] =>
  collectCatalogueCollections(JSON.parse(JSON.stringify(generateServerStacCatalogue(parseQgsXml(xml, options), { serverAddress: SERVER }))))

/** A field's `configurationFlags` set so that QGIS Server hides it from WMS and WFS. */
function hide(xml: string, field: string): string {
  const shown = `<field configurationFlags="NoFlag" name="${field}"/>`
  expect(xml).toContain(shown)
  return xml.replace(shown, `<field configurationFlags="HideFromWms|HideFromWfs" name="${field}"/>`)
}

describe('a layer\'s virtual fields', () => {
  it('are read from the project in its order, with the type QGIS saves', () => {
    expect(parseQgsXml(computedXml).layers[0]!.virtualFields).toEqual([
      { name: 'grade', expression: '("us_level" - "ds_level") / $length', type: 6, typeName: 'double precision', length: -1, precision: 0 }
    ])
    expect(parseQgsXml(computedPrecisionXml).layers[0]!.virtualFields).toEqual([
      { name: 'area_ha', expression: '"area_m2" / 10000', type: 6, typeName: 'double precision', length: 10, precision: 2 }
    ])
  })

  it('read a length and a precision as QGIS reads them, 0 for one that is not a whole number', () => {
    const sized = (length: string, precision: string) => {
      const field = parseQgsXml(computedPrecisionXml.replace('length="10"', `length="${length}"`).replace('precision="2"', `precision="${precision}"`)).layers[0]!.virtualFields![0]!
      return [field.length, field.precision]
    }
    expect(sized(' 12 ', '+3')).toEqual([12, 3])
    expect(sized('', 'two')).toEqual([0, 0])
    expect(sized('1.5', '99999999999')).toEqual([0, 0])
    expect(parseQgsXml(computedPrecisionXml.replace(' length="10"', '').replace(' precision="2"', '')).layers[0]!.virtualFields![0]).toMatchObject({ length: 0, precision: 0 })
  })

  it('write the length and precision QGIS holds the value to, by the rules of quac:length and quac:precision', () => {
    const [parcels] = collectionsOf(computedPrecisionXml)
    expect(columnOf(parcels!, 'area_ha')).toEqual({
      name: 'area_ha',
      type: 'double',
      data_type: 'float64',
      title: 'Area (ha)',
      'quac:editable': false,
      'quac:computed': { expression: '"area_m2" / 10000' },
      'quac:length': 10,
      'quac:precision': 2
    })
    // The Field Calculator's dialog saves a virtual decimal field as length -1 and precision 0: neither is written.
    expect(columnOf(collectionsOf(computedXml)[0]!, 'grade')).not.toHaveProperty('quac:length')
    expect(columnOf(collectionsOf(computedXml)[0]!, 'grade')).not.toHaveProperty('quac:precision')
    const asType = (type: string, typeName: string) => columnOf(collectionsOf(computedPrecisionXml.replace('typeName="double precision"', `typeName="${typeName}"`).replace('type="6"', `type="${type}"`))[0]!, 'area_ha')
    // A whole number's precision says nothing; a text field's length cuts its value.
    expect(asType('2', 'integer')).toMatchObject({ type: 'int', 'quac:length': 10 })
    expect(asType('2', 'integer')).not.toHaveProperty('quac:precision')
    expect(asType('10', 'string')).toMatchObject({ type: 'string', 'quac:length': 10 })
    expect(asType('14', 'date')).not.toHaveProperty('quac:length')
  })

  it('give the same length and precision on the project-file route as QGIS Server gives for the field', () => {
    const fromProject = columnOf(collectionsOf(computedPrecisionXml)[0]!, 'area_ha')
    // As QGIS 3.44 gives the field to the server route and the plugin (`QgsField::length`, `QgsField::precision`).
    const fieldTypes = { parcels_1: { area_ha: { type: 'double', typeName: 'double precision', length: 10, precision: 2 } } }
    const served = collectCatalogueCollections(JSON.parse(JSON.stringify(generateServerStacCatalogue(parseQgsXml(computedPrecisionXml), { serverAddress: SERVER, fieldTypes }))))[0]!
    const sizes = (column: TableColumn) => [column['quac:length'], column['quac:precision']]
    expect(sizes(columnOf(served, 'area_ha'))).toEqual(sizes(fromProject))
    expect(sizes(columnOf(servedOf(computedPrecisionXml)[0]!, 'area_ha'))).toEqual([10, 2])
  })

  it('are absent from a layer with none, and leave out a field with no name or a blank expression', () => {
    expect(parseQgsXml(actionsXml).layers[0]!).not.toHaveProperty('virtualFields')
    const blank = computedXml.replace('expression="(&quot;us_level&quot; - &quot;ds_level&quot;) / $length"', 'expression="  "')
    expect(parseQgsXml(blank).layers[0]!).not.toHaveProperty('virtualFields')
    expect(columnOf(collectionsOf(blank)[0]!, 'grade')).toEqual({ name: 'grade', title: 'Grade' })
  })

  it('become computed columns that no one can change, with the alias and the type', () => {
    const [pipes] = collectionsOf(computedXml)
    expect(columnOf(pipes!, 'grade')).toEqual({
      name: 'grade',
      type: 'double',
      data_type: 'float64',
      title: 'Grade',
      'quac:editable': false,
      'quac:computed': { expression: '("us_level" - "ds_level") / $length' }
    })
    expect(columnOf(pipes!, 'us_level')).toEqual({ name: 'us_level' })
    expect(columnsOf(pipes!).map((column) => column.name)).toEqual(['us_level', 'ds_level', 'grade'])
  })

  it('are written as columns where QGIS did not list them among the layer\'s fields', () => {
    const unlisted = computedXml.replace('<field configurationFlags="NoFlag" name="grade"/>', '').replace('<alias field="grade" index="2" name="Grade"/>', '')
    expect(columnOf(collectionsOf(unlisted)[0]!, 'grade')['quac:computed']).toEqual({ expression: '("us_level" - "ds_level") / $length' })
  })

  it('take each type QGIS saves: whole numbers, text, dates, and a type it does not know by its name', () => {
    const typed = (type: string, typeName: string) => columnOf(collectionsOf(computedXml.replace('typeName="double precision" name="grade" type="6"', `typeName="${typeName}" name="grade" type="${type}"`))[0]!, 'grade').type
    expect(typed('2', 'integer')).toBe('int')
    expect(typed('4', 'int8')).toBe('long')
    expect(typed('10', 'string')).toBe('string')
    expect(typed('1', 'bool')).toBe('boolean')
    expect(typed('14', 'date')).toBe('date')
    expect(typed('16', 'datetime')).toBe('timestamp')
    expect(typed('12', 'Binary')).toBe('binary')
    expect(typed('', '')).toBeUndefined()
  })

  it('are read back by name, and kept out of what a new feature\'s form fills', () => {
    const [pipes] = collectionsOf(computedXml)
    expect(readCollectionComputedFields(pipes)).toEqual({ grade: { expression: '("us_level" - "ds_level") / $length' } })
    expect(readCollectionFieldEditRules(pipes!).grade?.readOnly).toBe(true)
    expect(readNewFeatureFields(pipes!)).toEqual(['us_level', 'ds_level'])
    expect(validateNewFeature(pipes!, { grade: 0.01 }).problems).toEqual([{ field: 'grade', problem: 'not-fillable' }])
  })

  it('are read from a hand-written column with no expression, or one that is not text', () => {
    const collection = { 'table:columns': [{ name: 'a', 'quac:computed': {} }, { name: 'b', 'quac:computed': { expression: 5 } }, { name: 'c', 'quac:computed': true }, { name: 'd' }] } as unknown as StacCollection
    expect(readCollectionComputedFields(collection)).toEqual({ a: { expression: null }, b: { expression: null } })
    expect(readCollectionComputedFields(null)).toEqual({})
    expect(readNewFeatureFields(collection)).toEqual(['c', 'd'])
  })

  it('stay in a QGIS Server catalogue, without an expression that uses a field the server hides, and are not listed as left out', () => {
    const served = columnOf(servedOf(computedXml)[0]!, 'grade')
    expect(served['quac:computed']).toEqual({ expression: GRADE })
    expect(served['quac:rules_left_out']).toBeUndefined()
    const grade = columnOf(servedOf(hide(computedXml, 'ds_level'))[0]!, 'grade')
    expect(grade['quac:computed']).toEqual({})
    expect(grade['quac:editable']).toBe(false)
    expect(grade['quac:rules_left_out']).toBeUndefined()
    expect(readCollectionComputedFields(servedOf(hide(computedXml, 'ds_level'))[0])).toEqual({ grade: { expression: null } })
  })

  it('list an expression a reader cannot read as a computed rule left out, and still write it', () => {
    for (const expression of UNREADABLE_COMPUTED) {
      expect(parseQgsXml(withGrade(expression)).layers[0]!.fieldRulesLeftOut, expression).toEqual({ grade: [{ rule: 'computed', text: expression }] })
      const grade = columnOf(collectionsOf(withGrade(expression))[0]!, 'grade')
      expect(grade['quac:computed'], expression).toEqual({ expression })
      expect(grade['quac:rules_left_out'], expression).toEqual([{ rule: 'computed', text: expression }])
    }
  })

  it('do not list an expression that reads another layer by a key in a form the caller answers', () => {
    const lookup = UNREADABLE_COMPUTED[3]!
    const one = 'aggregate(\'Pits\', \'max\', "floor_level", "pit_no" = attribute(@parent, \'up_pit_no\'))'
    const several = one.replace('))', ') AND "area" = attribute(@parent, \'area\'))')
    const distance = one.replace('"floor_level"', 'distance(transform($geometry, \'EPSG:4326\', \'EPSG:7899\'), transform(geometry(@parent), \'EPSG:4326\', \'EPSG:7899\'))')
    const listed = (options?: Parameters<typeof parseQgsXml>[1]) => [lookup, one, several, distance].filter((expression) => {
      const grade = columnOf(collectionsOf(withGrade(expression), options)[0]!, 'grade')
      expect(grade['quac:computed']).toEqual({ expression })
      if (grade['quac:rules_left_out']) expect(grade['quac:rules_left_out']).toEqual([{ rule: 'computed', text: expression }])
      return Boolean(grade['quac:rules_left_out'])
    })
    expect(listed()).toEqual([lookup, one, several, distance])
    expect(listed({ keyLookups: true })).toEqual([one, several, distance])
    expect(listed({ keyAggregates: true })).toEqual([lookup, several, distance])
    expect(listed({ keyAggregates: { severalKeys: true } })).toEqual([lookup, distance])
    expect(listed({ keyLookups: true, keyAggregates: { severalKeys: true, distance: true } })).toEqual([])
    // Every other expression a computed column cannot use is listed as before.
    for (const expression of UNREADABLE_COMPUTED.filter((entry) => entry !== lookup)) {
      expect(columnOf(collectionsOf(withGrade(expression), { keyLookups: true, keyAggregates: { severalKeys: true, distance: true } })[0]!, 'grade')['quac:rules_left_out'], expression).toEqual([{ rule: 'computed', text: expression }])
    }
  })

  it('list none for an expression a reader can read, with or without the geometry', () => {
    expect(parseQgsXml(computedXml).layers[0]!).not.toHaveProperty('fieldRulesLeftOut')
    expect(parseQgsXml(withGrade('"us_level" - "ds_level"')).layers[0]!).not.toHaveProperty('fieldRulesLeftOut')
    expect(columnOf(collectionsOf(computedXml)[0]!, 'grade')['quac:rules_left_out']).toBeUndefined()
  })

  it('are listed in the project file\'s catalogue and not in a QGIS Server catalogue, which gives the values', () => {
    for (const expression of UNREADABLE_COMPUTED) {
      expect(columnOf(collectionsOf(withGrade(expression))[0]!, 'grade')['quac:rules_left_out'], expression).toEqual([{ rule: 'computed', text: expression }])
      const served = columnOf(servedOf(withGrade(expression))[0]!, 'grade')
      expect(served['quac:computed'], expression).toEqual({ expression })
      expect(served['quac:rules_left_out'], expression).toBeUndefined()
    }
    const hidden = columnOf(servedOf(hide(withGrade('sum("ds_level")'), 'ds_level'))[0]!, 'grade')
    expect(hidden['quac:computed']).toEqual({})
    expect(hidden['quac:rules_left_out']).toBeUndefined()
    // A rule of another kind on the same column stays.
    const collection = { type: 'Collection', id: 'pipes', links: [], 'table:columns': [{ name: 'grade', 'quac:computed': { expression: 'sum("a")' }, 'quac:rules_left_out': [{ rule: 'computed', text: 'sum("a")' }, { rule: 'widget', text: 'Enumeration' }] }] } as unknown as StacCollection
    const served = withoutHiddenFields(collection, 'pipes', { hiddenOf: () => new Set(), servedId: () => null })
    expect(columnsOf(served)[0]!['quac:rules_left_out']).toEqual([{ rule: 'widget', text: 'Enumeration' }])
  })

  it('add no unchecked rule to a new feature for one left out', () => {
    const [pipes] = collectionsOf(withGrade(UNREADABLE_COMPUTED[0]!))
    expect(validateNewFeature(pipes!, { us_level: 3 }).unchecked).toEqual([])
    const handWritten = { 'table:columns': [{ name: 'a', 'quac:rules_left_out': [{ rule: 'computed', text: 'sum("b")' }] }] } as unknown as StacCollection
    expect(validateNewFeature(handWritten, { a: 1 }).unchecked).toEqual([])
    expect(readCollectionFieldRulesLeftOut(handWritten)).toEqual({ a: [{ rule: 'computed', text: 'sum("b")' }] })
  })
})

describe('a layer\'s Open URL actions', () => {
  it('are read from the project in its order, every other type left out', () => {
    expect(parseQgsXml(actionsXml).layers[0]!.actions).toEqual([OPEN_DRAWING_ACTION, REPORT_FAULT_ACTION])
    expect(parseQgsXml(computedXml).layers[0]!).not.toHaveProperty('actions')
  })

  it('keep the id, short name and icon as written, and leave each off where blank', () => {
    const changed = (from: string, to: string) => {
      expect(actionsXml).toContain(from)
      return parseQgsXml(actionsXml.replace(from, to)).layers[0]!.actions![0]!
    }
    expect(changed('shortTitle="Drawing"', 'shortTitle=" Drawing "').shortName).toBe(' Drawing ')
    expect(changed('id="{0b9b8a91-2547-4611-9851-8279358fbe6c}"', 'id=" "')).not.toHaveProperty('id')
    expect(changed('shortTitle="Drawing"', 'shortTitle=" "')).not.toHaveProperty('shortName')
    expect(changed('icon=":/images/themes/default/mActionOpen.svg"', 'icon=""')).not.toHaveProperty('icon')
    expect(changed('icon=":/images/themes/default/mActionOpen.svg"', 'icon="/home/example/icons/drawing.svg"').icon).toBe('/home/example/icons/drawing.svg')
  })

  it('read the scopes in the order saved, and those QGIS reads where none is saved', () => {
    const scoped = (scopes: string) => parseQgsXml(actionsXml.replace('<actionScope id="Canvas"/>\n          <actionScope id="Feature"/>', scopes)).layers[0]!.actions![0]!.scopes
    expect(scoped('<actionScope id="Layer"/><actionScope id="Form"/><actionScope id="Field"/>')).toEqual(['Layer', 'Form', 'Field'])
    expect(scoped('<actionScope id="Feature"/><actionScope id=" "/><actionScope/><actionScope id="Feature"/><actionScope id="ExamplePluginScope"/>')).toEqual(['Feature', 'ExamplePluginScope'])
    expect(scoped('')).toEqual(['Canvas', 'Field', 'Feature'])
    expect(scoped('<actionScope id=""/>')).toEqual([])
  })

  it('read Enable only when editable as QGIS does, any whole number but 0', () => {
    const editable = (value: string) => parseQgsXml(actionsXml.replace('isEnabledOnlyWhenEditable="1"', `isEnabledOnlyWhenEditable="${value}"`)).layers[0]!.actions![1]!.editableOnly
    expect(editable('1')).toBe(true)
    expect(editable('2')).toBe(true)
    expect(editable('0')).toBeUndefined()
    expect(editable('true')).toBeUndefined()
  })

  it('leave out an action with a blank name or a blank address', () => {
    const names = (xml: string) => parseQgsXml(xml).layers[0]!.actions?.map((action) => action.name)
    expect(names(actionsXml.replace('name="Open drawing"', 'name=" "'))).toEqual(['Report a fault'])
    const noAddress = actionsXml.replace(/action="\[% 'https[^"]*"/, 'action=""')
    expect(noAddress).not.toBe(actionsXml)
    expect(names(noAddress)).toEqual(['Report a fault'])
    expect(parseQgsXml(noAddress.replace('name="Report a fault"', 'name=""')).layers[0]!).not.toHaveProperty('actions')
  })

  it('are written on the Collection and read back, the address unfilled', () => {
    const [pipes] = collectionsOf(actionsXml)
    expect(pipes!['quac:actions']).toEqual([
      { id: '{0b9b8a91-2547-4611-9851-8279358fbe6c}', name: 'Open drawing', address: DRAWING_ADDRESS, short_name: 'Drawing', icon: ':/images/themes/default/mActionOpen.svg', scopes: ['Canvas', 'Feature'] },
      { id: '{5d0c2f7e-8a41-4b6e-9f3a-2c7d1e9b4a60}', name: 'Report a fault', address: FAULT_ADDRESS, icon: 'https://icons.example.test/fault.svg', scopes: ['Canvas', 'Field', 'Feature'], editable_only: true }
    ])
    expect(readCollectionActions(pipes)).toEqual(pipes!['quac:actions'])
    expect(collectionsOf(computedXml)[0]!).not.toHaveProperty('quac:actions')
  })

  it.each([
    ['a built-in resource', ':/images/themes/default/mActionOpen.svg', true],
    ['a web address', 'https://icons.example.test/drawing.svg', true],
    ['a relative path', 'icons/drawing.svg', true],
    ['a path from the root', '/home/example/icons/drawing.svg', false],
    ['a path in a home folder', '~/icons/drawing.svg', false],
    ['a path on a drive', 'C:\\Users\\example\\icons\\drawing.svg', false],
    ['a network share', '\\\\fileserver.example.test\\icons\\drawing.svg', false],
    ['a file: address', 'file:///srv/example/icons/drawing.svg', false]
  ])('write an icon that is %s %s', (_form, icon, written) => {
    const xml = actionsXml.replace('icon=":/images/themes/default/mActionOpen.svg"', `icon="${icon}"`)
    const [action] = collectionsOf(xml)[0]!['quac:actions'] as Array<Record<string, unknown>>
    if (written) expect(action!.icon).toBe(icon)
    else expect(action).not.toHaveProperty('icon')
    expect(action).toMatchObject({ name: 'Open drawing', short_name: 'Drawing' })
  })

  it('are read back with each member that is not of its form left off, the entry kept', () => {
    const collection = {
      'quac:actions': [
        { name: 'Open', address: 'https://example.test/', short_name: 5, icon: ' ', scopes: ['Canvas', 7], editable_only: 'yes' },
        { name: 'Also', address: 'https://example.test/', short_name: 'A', icon: 'https://icons.example.test/a.svg', scopes: [], editable_only: false },
        { name: 'Scoped', address: 'https://example.test/', scopes: 'Canvas' }
      ]
    } as unknown as StacCollection
    expect(readCollectionActions(collection)).toEqual([
      { name: 'Open', address: 'https://example.test/' },
      { name: 'Also', address: 'https://example.test/', short_name: 'A', icon: 'https://icons.example.test/a.svg' },
      { name: 'Scoped', address: 'https://example.test/' }
    ])
  })

  it('are read back from a catalogue written before the short name, icon, scopes and editable-only setting', () => {
    const earlier = { 'quac:actions': [{ name: 'Open drawing', address: DRAWING_ADDRESS }] } as unknown as StacCollection
    expect(readCollectionActions(earlier)).toEqual([{ name: 'Open drawing', address: DRAWING_ADDRESS }])
  })

  it('are read back without an entry that lacks a name or an address', () => {
    const collection = { 'quac:actions': [{ name: 'Open', address: 'https://example.test/[% "id" %]' }, { name: 'No address' }, { name: ' ', address: 'https://example.test/' }, null, 'text'] } as unknown as StacCollection
    expect(readCollectionActions(collection)).toEqual([{ name: 'Open', address: 'https://example.test/[% "id" %]' }])
    expect(readCollectionActions({ 'quac:actions': 'none' } as unknown as StacCollection)).toEqual([])
    expect(readCollectionActions(undefined)).toEqual([])
  })

  it('stay in a QGIS Server catalogue, unless the address uses a field the server hides', () => {
    expect(servedOf(actionsXml)[0]!['quac:actions']).toEqual(collectionsOf(actionsXml)[0]!['quac:actions'])
    expect(readCollectionActions(servedOf(actionsXml)[0])).toHaveLength(2)
    expect(servedOf(hide(actionsXml, 'drawing_ref'))[0]!).not.toHaveProperty('quac:actions')
    // Only the action whose address uses the hidden field is dropped, whole; the other keeps every member.
    const oneUses = actionsXml.replace('https://faults.example.test/new?pipe=[% &quot;drawing_ref&quot; %]', 'https://faults.example.test/new')
    expect(servedOf(hide(oneUses, 'drawing_ref'))[0]!['quac:actions']).toEqual([
      { id: '{5d0c2f7e-8a41-4b6e-9f3a-2c7d1e9b4a60}', name: 'Report a fault', address: 'https://faults.example.test/new', icon: 'https://icons.example.test/fault.svg', scopes: ['Canvas', 'Field', 'Feature'], editable_only: true }
    ])
  })
})

describe('a constraint that reads another layer by geometry', () => {
  const OVERLAY_CONSTRAINT = 'array_contains(overlay_intersects(\'Pits\', "pit_no"), "up_pit_no")'
  const overlayXml = keyLookupXml
    .replace('exp_strength="1"', 'exp_strength="2"')
    .replace(/exp="[^"]*" desc="[^"]*"/, 'exp="array_contains(overlay_intersects(\'Pits\', &quot;pit_no&quot;), &quot;up_pit_no&quot;)" desc="Not a pit the pipe meets"')

  it('is kept without the caller asking for key lookups, as a default that does so is', () => {
    const [pipes] = collectionsOf(overlayXml)
    expect(columnOf(pipes!, 'us_level')['quac:constraints']).toEqual({ expression: { expression: OVERLAY_CONSTRAINT, description: 'Not a pit the pipe meets', strength: 'warn' } })
    expect(columnOf(pipes!, 'us_level')['quac:rules_left_out']).toBeUndefined()
    expect(parseQgsXml(overlayXml).notes).toEqual([])
  })
})

describe('a default that works out an aggregate of the features found by a key', () => {
  const COUNT = 'aggregate(layer:=\'Parcel links\', aggregate:=\'count\', expression:="parcel_pfi", filter:="property_pfi" = attribute(@parent, \'property_pfi\'))'
  const servedColumn = (xml: string) => columnOf(servedOf(xml, { keyAggregates: true }).find((collection) => collection.id === 'Properties')!, 'parcel_count')

  it('is left out unless the caller asks for key aggregates, which key lookups are not', () => {
    for (const options of [undefined, { keyLookups: true }]) {
      const [properties] = collectionsOf(keyAggregateXml, options)
      expect(columnOf(properties!, 'parcel_count')).toEqual({ name: 'parcel_count', 'quac:rules_left_out': [{ rule: 'default', text: COUNT }] })
      expect(parseQgsXml(keyAggregateXml, options).notes?.map((note) => [note.field, note.reason])).toEqual([['parcel_count', 'default']])
    }
  })

  it('stays in a QGIS Server catalogue while the layer it names is served with each field it reads', () => {
    expect(servedColumn(keyAggregateXml)['quac:default']).toEqual({ kind: 'expression', expression: COUNT, on_update: false })
    expect(servedColumn(keyAggregateXml.replace('layer:=\'Parcel links\'', 'layer:=\'parcel_links_1\''))['quac:default']).toBeDefined()
  })

  it.each([
    ['hides a field its expression reads', (xml: string) => hide(xml, 'parcel_pfi')],
    ['hides the key field', (xml: string) => {
      const at = xml.indexOf('<id>parcel_links_1</id>')
      return xml.slice(0, at) + hide(xml.slice(at), 'property_pfi')
    }],
    ['hides a field its expression reads, written in upper case', (xml: string) => hide(xml, 'parcel_pfi').replace('aggregate(layer', 'AGGREGATE(layer')],
    ['is left out of WMS', (xml: string) => xml.replace('</qgis>', '<properties><WMSRestrictedLayers type="QStringList"><value>Parcel links</value></WMSRestrictedLayers></properties></qgis>')],
    ['is not in the project', (xml: string) => xml.replace('layer:=\'Parcel links\'', 'layer:=\'Links\'')]
  ])('is left out of a QGIS Server catalogue where the layer it names %s', (_name, change) => {
    const column = servedColumn(change(keyAggregateXml))
    expect(column['quac:default']).toBeUndefined()
    expect(column['quac:rules_left_out']).toEqual([{ rule: 'default' }])
  })
})

describe('a default that works out the distance to the features found by two keys', () => {
  const forms = { severalKeys: true, distance: true }
  const servedColumn = (xml: string) => columnOf(servedOf(xml, { keyAggregates: forms }).find((collection) => collection.id === 'Meters')!, 'lot_distance')
  const inLots = (xml: string, change: (lots: string) => string) => {
    const at = xml.indexOf('<id>lots_1</id>')
    return xml.slice(0, at) + change(xml.slice(at))
  }

  it('is left out unless the caller asks for both forms', () => {
    for (const keyAggregates of [undefined, true, { severalKeys: true }, { distance: true }]) {
      const column = columnOf(collectionsOf(keyAggregateDistanceXml, { keyLookups: true, keyAggregates })[0]!, 'lot_distance')
      expect(column['quac:default']).toBeUndefined()
      expect(column['quac:rules_left_out']).toMatchObject([{ rule: 'default' }])
    }
    expect(columnOf(collectionsOf(keyAggregateDistanceXml, { keyAggregates: forms })[0]!, 'lot_distance')['quac:default']).toMatchObject({ kind: 'expression', on_update: true })
  })

  it('is left out of a QGIS Server catalogue where the other layer hides either key field', () => {
    expect(servedColumn(keyAggregateDistanceXml)['quac:default']).toBeDefined()
    for (const field of ['lot_no', 'area_code']) {
      const column = servedColumn(inLots(keyAggregateDistanceXml, (lots) => hide(lots, field)))
      expect(column['quac:default'], field).toBeUndefined()
      expect(column['quac:rules_left_out'], field).toEqual([{ rule: 'default' }])
    }
  })
})

describe('a test of two features found by a key', () => {
  const asDefault = keyShapeTestXml.replace('<constraints>', `<defaults>${/<field name="meets_parcel" (expression="[^"]*")/.exec(keyShapeTestXml)![1]!.replace(/^/, '<default field="parcel_pfi" applyOnUpdate="1" ')}/></defaults><constraints>`)
  const served = (xml: string) => servedOf(xml, { keyShapeTests: true }).find((collection) => collection.id === 'Changes')!

  it('is left out of a constraint and a default, and listed for a virtual field, unless the caller asks for it', () => {
    for (const options of [undefined, { keyLookups: true, keyAggregates: { severalKeys: true, distance: true } }]) {
      const [changes] = collectionsOf(asDefault, options)
      const parcel = columnOf(changes!, 'parcel_pfi')
      expect([parcel['quac:default'], parcel['quac:constraints']]).toEqual([undefined, undefined])
      expect(parcel['quac:rules_left_out']).toMatchObject([{ rule: 'default' }, { rule: 'constraint', strength: 'warn' }])
      expect(columnOf(changes!, 'meets_parcel')['quac:rules_left_out']).toMatchObject([{ rule: 'computed' }])
    }
    const [changes] = collectionsOf(asDefault, { keyShapeTests: true })
    const parcel = columnOf(changes!, 'parcel_pfi')
    expect(parcel['quac:default']).toMatchObject({ kind: 'expression', on_update: true })
    expect(parcel['quac:constraints']).toMatchObject({ expression: { strength: 'warn' } })
    expect([parcel['quac:rules_left_out'], columnOf(changes!, 'meets_parcel')['quac:rules_left_out']]).toEqual([undefined, undefined])
  })

  it('is left out of a QGIS Server catalogue where either layer hides its key field or is not served', () => {
    expect(columnOf(served(asDefault), 'parcel_pfi')['quac:constraints']).toBeDefined()
    const inLayer = (id: string, change: (layer: string) => string) => {
      const at = asDefault.indexOf(`<id>${id}</id>`)
      return asDefault.slice(0, at) + change(asDefault.slice(at))
    }
    for (const xml of [inLayer('address_points_1', (layer) => hide(layer, 'pfi')), inLayer('parcels_1', (layer) => hide(layer, 'parcel_pfi')), asDefault.replaceAll("'Parcels'", "'Blocks'")]) {
      const parcel = columnOf(served(xml), 'parcel_pfi')
      expect([parcel['quac:default'], parcel['quac:constraints']]).toEqual([undefined, undefined])
      expect(parcel['quac:rules_left_out']).toMatchObject([{ rule: 'default' }, { rule: 'constraint' }])
    }
  })
})

describe('a constraint or default that reads another layer by a key', () => {
  const asDefault = keyLookupXml.replace('<constraints>', '<defaults><default field="us_level" expression="attribute(get_feature(\'Pits\', \'pit_no\', &quot;up_pit_no&quot;), \'floor_level\')" applyOnUpdate="0"/></defaults><constraints>')

  it('is left out unless the caller asks for key lookups, exactly as an expression that is not read', () => {
    const [pipes] = collectionsOf(keyLookupXml)
    expect(columnOf(pipes!, 'us_level')).toEqual({ name: 'us_level', 'quac:rules_left_out': [{ rule: 'constraint', text: KEY_CONSTRAINT, strength: 'enforced' }] })
    expect(readCollectionFieldEditRules(pipes!).us_level).toBeUndefined()
    expect(parseQgsXml(keyLookupXml).notes?.map((note) => [note.field, note.reason])).toEqual([['us_level', 'constraint']])
    expect(collectionsOf(keyLookupXml, {})).toEqual(collectionsOf(keyLookupXml))
    expect(collectionsOf(keyLookupXml, { keyLookups: false })).toEqual(collectionsOf(keyLookupXml))
  })

  it('leaves out a default the same way', () => {
    const [pipes] = collectionsOf(asDefault)
    expect(columnOf(pipes!, 'us_level')['quac:default']).toBeUndefined()
    expect(readCollectionFieldRulesLeftOut(pipes!).us_level?.map((rule) => rule.rule)).toEqual(['default', 'constraint'])
  })

  it('is kept where the caller asks for key lookups', () => {
    const [pipes] = collectionsOf(asDefault, { keyLookups: true })
    const column = columnOf(pipes!, 'us_level')
    expect(column['quac:constraints']).toEqual({ expression: { expression: KEY_CONSTRAINT, description: 'Not below the floor of the upstream pit', strength: 'enforced' } })
    expect(column['quac:default']).toEqual({ kind: 'expression', expression: 'attribute(get_feature(\'Pits\', \'pit_no\', "up_pit_no"), \'floor_level\')', on_update: false })
    expect(column['quac:rules_left_out']).toBeUndefined()
    expect(parseQgsXml(asDefault, { keyLookups: true }).notes).toEqual([])
  })

  it('stays in a QGIS Server catalogue while the layer it names is served with both fields', () => {
    const pipes = servedOf(asDefault, { keyLookups: true }).find((collection) => collection.id === 'Pipes')!
    expect(columnOf(pipes, 'us_level')['quac:constraints']).toBeDefined()
    expect(columnOf(pipes, 'us_level')['quac:default']).toBeDefined()
    const byId = servedOf(keyLookupXml.replace('\'Pits\'', '\'pits_1\''), { keyLookups: true }).find((collection) => collection.id === 'Pipes')!
    expect(columnOf(byId, 'us_level')['quac:constraints']).toBeDefined()
  })

  it.each([
    ['hides the key field', (xml: string) => hide(xml, 'pit_no')],
    ['hides the field read', (xml: string) => hide(xml, 'floor_level')],
    ['is left out of WMS', (xml: string) => xml.replace('</qgis>', '<properties><WMSRestrictedLayers type="QStringList"><value>Pits</value></WMSRestrictedLayers></properties></qgis>')],
    ['is not in the project', (xml: string) => xml.replaceAll('\'Pits\'', '\'Manholes\'')]
  ])('is left out of a QGIS Server catalogue where the layer it names %s', (_name, change) => {
    const pipes = servedOf(change(asDefault), { keyLookups: true }).find((collection) => collection.id === 'Pipes')!
    const column = columnOf(pipes, 'us_level')
    expect(column['quac:constraints']).toBeUndefined()
    expect(column['quac:default']).toBeUndefined()
    expect(column['quac:rules_left_out']).toEqual([{ rule: 'default' }, { rule: 'constraint', strength: 'enforced' }])
  })

  it('is left out of a QGIS Server catalogue that hides the field read where its functions are in upper case', () => {
    const upper = hide(keyLookupXml, 'floor_level').replace('attribute(get_feature(', 'ATTRIBUTE(GET_FEATURE(')
    const pipes = servedOf(upper, { keyLookups: true }).find((collection) => collection.id === 'Pipes')!
    expect(columnOf(pipes, 'us_level')['quac:constraints']).toBeUndefined()
  })

  it('is left out by withoutHiddenFields where the caller cannot say which layer a name means', () => {
    const [pipes] = collectionsOf(keyLookupXml, { keyLookups: true })
    const context = { hiddenOf: () => new Set<string>(), servedId: (id: string) => id }
    expect(columnOf(withoutHiddenFields(pipes!, 'pipes_1', context), 'us_level')['quac:constraints']).toBeUndefined()
    const named = { ...context, layerIdOf: (layer: string) => (layer === 'Pits' ? 'pits_1' : null) }
    expect(columnOf(withoutHiddenFields(pipes!, 'pipes_1', named), 'us_level')['quac:constraints']).toBeDefined()
  })
})
