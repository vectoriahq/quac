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
import keyLookupXml from '../../spec/examples/key-lookup/project.qgs?raw'

import type { StacCollection, TableColumn } from '../model/Stac.ts'

const SERVER = 'https://qgis.example.test/ows'
const KEY_CONSTRAINT = '"us_level" >= attribute(get_feature(\'Pits\', \'pit_no\', "up_pit_no"), \'floor_level\')'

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
      { name: 'grade', expression: '("us_level" - "ds_level") / $length', type: 6, typeName: 'double precision' }
    ])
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

  it('stay in a QGIS Server catalogue, without an expression that uses a field the server hides', () => {
    expect(columnOf(servedOf(computedXml)[0]!, 'grade')['quac:computed']).toEqual({ expression: '("us_level" - "ds_level") / $length' })
    const grade = columnOf(servedOf(hide(computedXml, 'ds_level'))[0]!, 'grade')
    expect(grade['quac:computed']).toEqual({})
    expect(grade['quac:editable']).toBe(false)
    expect(readCollectionComputedFields(servedOf(hide(computedXml, 'ds_level'))[0])).toEqual({ grade: { expression: null } })
  })
})

describe('a layer\'s Open URL actions', () => {
  it('are read from the project in its order, every other type left out', () => {
    expect(parseQgsXml(actionsXml).layers[0]!.actions).toEqual([
      { name: 'Open drawing', address: '[% \'https://files.example.test/drawings/\' || "drawing_ref" || \'.pdf\' %]' }
    ])
    expect(parseQgsXml(computedXml).layers[0]!).not.toHaveProperty('actions')
  })

  it('leave out an action with a blank name or a blank address', () => {
    expect(parseQgsXml(actionsXml.replace('name="Open drawing"', 'name=" "')).layers[0]!).not.toHaveProperty('actions')
    const noAddress = actionsXml.replace(/action="\[% 'https[^"]*"/, 'action=""')
    expect(noAddress).not.toBe(actionsXml)
    expect(parseQgsXml(noAddress).layers[0]!).not.toHaveProperty('actions')
  })

  it('are written on the Collection and read back, the address unfilled', () => {
    const [pipes] = collectionsOf(actionsXml)
    expect(pipes!['quac:actions']).toEqual([{ name: 'Open drawing', address: '[% \'https://files.example.test/drawings/\' || "drawing_ref" || \'.pdf\' %]' }])
    expect(readCollectionActions(pipes)).toEqual(pipes!['quac:actions'])
    expect(collectionsOf(computedXml)[0]!).not.toHaveProperty('quac:actions')
  })

  it('are read back without an entry that lacks a name or an address', () => {
    const collection = { 'quac:actions': [{ name: 'Open', address: 'https://example.test/[% "id" %]' }, { name: 'No address' }, { name: ' ', address: 'https://example.test/' }, null, 'text'] } as unknown as StacCollection
    expect(readCollectionActions(collection)).toEqual([{ name: 'Open', address: 'https://example.test/[% "id" %]' }])
    expect(readCollectionActions({ 'quac:actions': 'none' } as unknown as StacCollection)).toEqual([])
    expect(readCollectionActions(undefined)).toEqual([])
  })

  it('stay in a QGIS Server catalogue, unless the address uses a field the server hides', () => {
    expect(readCollectionActions(servedOf(actionsXml)[0])).toHaveLength(1)
    expect(servedOf(hide(actionsXml, 'drawing_ref'))[0]!).not.toHaveProperty('quac:actions')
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

  it('is left out by withoutHiddenFields where the caller cannot say which layer a name means', () => {
    const [pipes] = collectionsOf(keyLookupXml, { keyLookups: true })
    const context = { hiddenOf: () => new Set<string>(), servedId: (id: string) => id }
    expect(columnOf(withoutHiddenFields(pipes!, 'pipes_1', context), 'us_level')['quac:constraints']).toBeUndefined()
    const named = { ...context, layerIdOf: (layer: string) => (layer === 'Pits' ? 'pits_1' : null) }
    expect(columnOf(withoutHiddenFields(pipes!, 'pipes_1', named), 'us_level')['quac:constraints']).toBeDefined()
  })
})
