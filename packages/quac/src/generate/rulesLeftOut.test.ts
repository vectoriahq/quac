import '../tests/xmlParser.ts'

import { describe, expect, it } from 'vitest'

import { readCollectionFieldRulesLeftOut, readCollectionServerHiddenFields } from './normalizedProject.ts'
import { generateServerStacCatalogue, withoutHiddenFields } from './serverStacCatalogue.ts'
import { generateStacCatalogue } from './stacCatalogue.ts'
import { collectCatalogueCollections } from '../model/stacTreeWalk.ts'
import { parseQgsXml } from '../parse/parseQgsXml.ts'
import hiddenXml from '../../spec/examples/qgis-server-hidden/project.qgs?raw'
import rulesXml from '../../spec/examples/rules-left-out/project.qgs?raw'

import type { StacCollection, TableColumn } from '../model/Stac.ts'

const columnsOf = (collection: StacCollection): TableColumn[] => (collection['table:columns'] ?? []) as TableColumn[]
const onlyCollection = (xml: string): StacCollection => collectCatalogueCollections(generateStacCatalogue(parseQgsXml(xml)))[0]!

describe('the rules a layer\'s fields leave out', () => {
  it('keeps each field\'s left-out rules on the parsed layer, as the notes give them, with a constraint\'s strength', () => {
    const project = parseQgsXml(rulesXml)
    expect(project.layers[0]!.fieldRulesLeftOut).toEqual({
      condition: [{ rule: 'widget', text: 'Enumeration' }],
      species: [{ rule: 'constraint', text: 'array_length(string_to_array("species", \',\')) < 3', strength: 'enforced' }],
      planted: [{ rule: 'default', text: 'make_date(2020, 1, 1)' }],
      zone_trees: [{ rule: 'computed', text: 'count("species", group_by:="zone")' }]
    })
    expect(project.notes?.map((note) => [note.field, note.reason])).toEqual([
      ['condition', 'widget'],
      ['planted', 'default'],
      ['species', 'constraint'],
      ['zone', 'value-relation']
    ])
  })

  it('writes them on the columns, and leaves out a Value Relation whose lookup is not in the catalogue, unnamed', () => {
    const collection = onlyCollection(rulesXml)
    expect(readCollectionFieldRulesLeftOut(collection)).toEqual({
      condition: [{ rule: 'widget', text: 'Enumeration' }],
      species: [{ rule: 'constraint', text: 'array_length(string_to_array("species", \',\')) < 3', strength: 'enforced' }],
      planted: [{ rule: 'default', text: 'make_date(2020, 1, 1)' }],
      zone: [{ rule: 'value_relation' }],
      zone_trees: [{ rule: 'computed', text: 'count("species", group_by:="zone")' }]
    })
    expect(columnsOf(collection).find((column) => column.name === 'zone_trees')!['quac:computed']).toEqual({ expression: 'count("species", group_by:="zone")' })
    const zone = columnsOf(collection).find((column) => column.name === 'zone')!
    expect(zone['quac:value_relation']).toBeUndefined()
    expect(JSON.stringify(zone)).not.toContain('Zones')
  })

  it('leaves out a Value Relation whose lookup layer the project keeps out of WMS', () => {
    const lookup = '<maplayer type="vector" geometry="Point" wkbType="Point"><id>zones_9</id><datasource>./zones.geojson</datasource><layername>Zones</layername><provider encoding="UTF-8">ogr</provider></maplayer>'
    const excluded = rulesXml
      .replace('</projectlayers>', `${lookup}</projectlayers>`)
      .replace('</qgis>', '<properties><WMSRestrictedLayers type="QStringList"><value>Zones</value></WMSRestrictedLayers></properties></qgis>')
    const project = parseQgsXml(excluded)
    expect(project.notes?.some((note) => note.reason === 'value-relation')).toBe(false)
    expect(readCollectionFieldRulesLeftOut(onlyCollection(excluded)).zone).toEqual([{ rule: 'value_relation' }])
  })

  it('reads only the rules it knows, and leaves off a text or strength of the wrong shape', () => {
    const collection = {
      'table:columns': [
        { name: 'a', 'quac:rules_left_out': [{ rule: 'widget', text: 3 }, { rule: 'lost' }, 'widget', { rule: 'constraint', strength: 'hard' }] },
        { name: 'b', 'quac:rules_left_out': 'widget' },
        { name: 'c' }
      ]
    } as unknown as StacCollection
    expect(readCollectionFieldRulesLeftOut(collection)).toEqual({ a: [{ rule: 'widget' }, { rule: 'constraint' }] })
  })
})

describe('the fields QGIS Server hides', () => {
  it('writes the services that hide each field, WMS first, and reads them back', () => {
    const collection = onlyCollection(hiddenXml)
    expect(columnsOf(collection).map((column) => [column.name, column['quac:qgis_server_hidden']])).toEqual([
      ['parcel_id', undefined],
      ['owner_phone', ['wfs']],
      ['valuation', ['wms']],
      ['owner_email', ['wms', 'wfs']]
    ])
    expect(readCollectionServerHiddenFields(collection)).toEqual({ wms: ['valuation', 'owner_email'], wfs: ['owner_phone', 'owner_email'] })
  })

  it('reads a project saved by QGIS 3.14 or older, which lists the fields under excludeAttributesWMS and excludeAttributesWFS', () => {
    const legacy = hiddenXml
      .replace(/configurationFlags="[^"]*"/g, 'configurationFlags="NoFlag"')
      .replace('</fieldConfiguration>', '</fieldConfiguration><excludeAttributesWMS><attribute>valuation</attribute></excludeAttributesWMS><excludeAttributesWFS><attribute>owner_phone</attribute></excludeAttributesWFS>')
    expect(readCollectionServerHiddenFields(onlyCollection(legacy))).toEqual({ wms: ['valuation'], wfs: ['owner_phone'] })
  })

  it('serves no column for a hidden field, so the served catalogue writes none', () => {
    const served = collectCatalogueCollections(generateServerStacCatalogue(parseQgsXml(hiddenXml), { serverAddress: 'https://maps.example.test/ows' }))[0]!
    expect(columnsOf(served).map((column) => column.name)).toEqual(['parcel_id'])
    expect(readCollectionServerHiddenFields(served)).toEqual({ wms: [], wfs: [] })
  })

  it('reads none from columns that name no service it knows', () => {
    const collection = { 'table:columns': [{ name: 'a', 'quac:qgis_server_hidden': ['wcs'] }, { name: 'b', 'quac:qgis_server_hidden': 'wms' }] } as unknown as StacCollection
    expect(readCollectionServerHiddenFields(collection)).toEqual({ wms: [], wfs: [] })
  })
})

describe('withoutHiddenFields — the rules it drops', () => {
  const collection = {
    type: 'Collection',
    id: 'trees',
    links: [],
    'table:columns': [
      { name: 'owner' },
      {
        name: 'height',
        'quac:default': { kind: 'expression', expression: '"owner" || \'-\'', on_update: false },
        'quac:constraints': { not_null: 'enforced', expression: { expression: '"height" > 0 OR "owner" IS NULL', strength: 'warn' } },
        'quac:rules_left_out': [{ rule: 'widget', text: 'owner' }]
      },
      { name: 'planted', 'quac:rules_left_out': [{ rule: 'default', text: 'make_date("owner", 1, 1)' }] },
      { name: 'zone', 'quac:value_relation': { collection: 'zones', key: 'code', value: 'name' } }
    ]
  } as unknown as StacCollection

  it('lists a default, a constraint expression and a Value Relation it drops, and keeps no expression naming a hidden field', () => {
    const served = withoutHiddenFields(collection, 'trees', { hiddenOf: (id) => new Set(id === 'trees' ? ['owner'] : []), servedId: () => null })
    expect(columnsOf(served)).toEqual([
      {
        name: 'height',
        'quac:constraints': { not_null: 'enforced' },
        'quac:rules_left_out': [{ rule: 'widget', text: 'owner' }, { rule: 'default' }, { rule: 'constraint', strength: 'warn' }]
      },
      { name: 'planted', 'quac:rules_left_out': [{ rule: 'default' }] },
      { name: 'zone', 'quac:rules_left_out': [{ rule: 'value_relation' }] }
    ])
  })
})
