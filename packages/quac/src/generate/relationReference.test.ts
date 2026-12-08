import '../tests/xmlParser.ts'

import { describe, expect, it } from 'vitest'

import { readCollectionFieldRelationReferences, readCollectionFieldRulesLeftOut } from './normalizedProject.ts'
import { withoutHiddenFields } from './serverStacCatalogue.ts'
import { generateStacCatalogue } from './stacCatalogue.ts'
import { validateNewFeature } from './validateNewFeature.ts'
import { collectCatalogueCollections } from '../model/stacTreeWalk.ts'
import { parseQgsXml } from '../parse/parseQgsXml.ts'
import projectXml from '../../spec/examples/relation-reference/project.qgs?raw'

import type { StacCollection, TableColumn } from '../model/Stac.ts'

const inspectionsOf = (xml: string): StacCollection => collectCatalogueCollections(generateStacCatalogue(parseQgsXml(xml)))
  .find((collection) => collection.id === 'inspections_1')!

/** The example's widget with its `Relation` and `AllowNULL` options replaced. */
function withWidgetOptions(options: string): string {
  return projectXml.replace(
    /<Option type="QString" value="tree_inspections" name="Relation"\/>\s*<Option type="bool" value="false" name="AllowNULL"\/>/,
    options
  )
}

describe('a Relation Reference widget', () => {
  it('names its relation, its filter, and no blank where the widget allows none', () => {
    expect(readCollectionFieldRelationReferences(inspectionsOf(projectXml))).toEqual({
      tree_id: {
        relation: 'tree_inspections',
        filter: '"planted" < 2020',
        filter_fields: ['species'],
        order_expression: '"planted"',
        descending: true,
        map_identification: true
      }
    })
  })

  it('carries the settings QGIS saves off their defaults, and none at them', () => {
    // The widget's whole option map replaced, so none of the example's own settings stays.
    const settings = (options: string) => readCollectionFieldRelationReferences(inspectionsOf(projectXml.replace(
      /(<editWidget type="RelationReference">\s*<config>\s*<Option type="Map">)[\s\S]*?(<\/Option>\s*<\/config>)/,
      `$1<Option type="QString" value="tree_inspections" name="Relation"/>${options}$2`
    ))).tree_id
    const changed = settings(`
      <Option type="StringList" name="FilterFields"><Option type="QString" value="district"/><Option type="QString" value="species"/></Option>
      <Option type="bool" value="true" name="ChainFilters"/>
      <Option type="bool" value="true" name="ShowForm"/>
      <Option type="bool" value="false" name="ShowOpenFormButton"/>
      <Option type="bool" value="true" name="AllowAddFeatures"/>
      <Option type="bool" value="true" name="ReadOnly"/>
      <Option type="bool" value="true" name="FetchLimitActive"/>
      <Option type="int" value="50" name="FetchLimitNumber"/>`)
    expect(changed).toMatchObject({
      filter_fields: ['district', 'species'],
      chain_filters: true,
      show_form: true,
      show_open_form_button: false,
      allow_add_features: true,
      read_only: true,
      fetch_limit: 50
    })

    const atDefaults = settings(`
      <Option name="FilterFields"/>
      <Option type="bool" value="true" name="ChainFilters"/>
      <Option type="bool" value="true" name="ShowOpenFormButton"/>
      <Option type="bool" value="false" name="FetchLimitActive"/>
      <Option type="int" value="50" name="FetchLimitNumber"/>
      <Option type="QString" value="" name="OrderExpression"/>`)
    for (const member of ['filter_fields', 'chain_filters', 'order_expression', 'descending', 'show_form', 'show_open_form_button', 'allow_add_features', 'read_only', 'fetch_limit']) {
      expect(atDefaults).not.toHaveProperty(member)
    }
  })

  it('takes the first relation joining the field where the widget names none or one the project lacks', () => {
    for (const options of ['', '<Option type="QString" value="gone" name="Relation"/>']) {
      expect(readCollectionFieldRelationReferences(inspectionsOf(withWidgetOptions(options))).tree_id?.relation).toBe('tree_inspections')
    }
  })

  it('allows a blank where the widget does not say, unless the field must not be blank', () => {
    const unsaid = withWidgetOptions('<Option type="QString" value="tree_inspections" name="Relation"/>')
    expect(readCollectionFieldRelationReferences(inspectionsOf(unsaid)).tree_id?.allow_null).toBe(true)

    const notNull = unsaid.replace('</fieldConfiguration>\n    </maplayer>\n  </projectlayers>', '</fieldConfiguration>\n      <constraints><constraint field="tree_id" constraints="1" notnull_strength="1" unique_strength="0" exp_strength="0"/></constraints>\n    </maplayer>\n  </projectlayers>')
    expect(notNull).not.toBe(unsaid)
    expect(readCollectionFieldRelationReferences(inspectionsOf(notNull)).tree_id?.allow_null).toBeUndefined()
  })

  it('is left out as a widget, and noted, where no relation joins the field', () => {
    const noRelation = projectXml.replace(/<relations>[\s\S]*<\/relations>/, '')
    const project = parseQgsXml(noRelation)
    expect(project.notes?.map((note) => [note.field, note.reason, note.text])).toContainEqual(['tree_id', 'widget', 'RelationReference'])
    const collection = inspectionsOf(noRelation)
    expect(readCollectionFieldRelationReferences(collection)).toEqual({})
    expect(readCollectionFieldRulesLeftOut(collection).tree_id).toEqual([{ rule: 'widget', text: 'RelationReference' }])
  })
})

describe('readCollectionFieldRelationReferences', () => {
  it('reads none naming a relation the Collection does not declare, or none at all', () => {
    const collection = {
      'quac:related_to': [{ id: 'kept', name: 'Kept', parent_collection_id: 'parents', fields: [{ parent: 'id', child: 'parent_id' }] }],
      'table:columns': [
        { name: 'parent_id', 'quac:relation_reference': { relation: 'kept', allow_null: 'yes' } },
        { name: 'other_id', 'quac:relation_reference': { relation: 'missing' } },
        { name: 'blank', 'quac:relation_reference': { relation: ' ' } }
      ]
    } as unknown as StacCollection
    expect(readCollectionFieldRelationReferences(collection)).toEqual({ parent_id: { relation: 'kept' } })
  })

  it('reads each setting of the right kind, and leaves off one of the wrong kind', () => {
    const read = (reference: Record<string, unknown>) => readCollectionFieldRelationReferences({
      'quac:related_to': [{ id: 'kept', name: 'Kept', parent_collection_id: 'parents', fields: [{ parent: 'id', child: 'parent_id' }] }],
      'table:columns': [{ name: 'parent_id', 'quac:relation_reference': { relation: 'kept', ...reference } }]
    } as unknown as StacCollection).parent_id
    expect(read({
      filter_fields: ['district', ' '], chain_filters: true, order_expression: '"planted"', descending: true,
      map_identification: true, show_form: true, show_open_form_button: false, allow_add_features: true, read_only: true, fetch_limit: 20
    })).toEqual({
      relation: 'kept', filter_fields: ['district'], chain_filters: true, order_expression: '"planted"', descending: true,
      map_identification: true, show_form: true, show_open_form_button: false, allow_add_features: true, read_only: true, fetch_limit: 20
    })
    expect(read({
      filter_fields: 'district', chain_filters: true, order_expression: 3, descending: 'yes',
      map_identification: 1, show_open_form_button: true, fetch_limit: 2.5
    })).toEqual({ relation: 'kept' })
  })
})

describe('a Relation Reference in what QGIS Server serves', () => {
  const source = {
    'quac:related_to': [{ id: 'rel', name: 'Rel', parent_collection_id: 'parents', fields: [{ parent: 'id', child: 'parent_id' }] }],
    'table:columns': [{ name: 'parent_id', 'quac:relation_reference': { relation: 'rel', filter: '"secret" = 1' } }]
  } as unknown as StacCollection

  const serve = (hiddenOf: (layerId: string) => ReadonlySet<string>, servedId: (layerId: string) => string | null) => (
    (withoutHiddenFields(source, 'children', { hiddenOf, servedId })['table:columns'] as TableColumn[])[0]!
  )

  it('keeps it where its relation is served and its filter uses no hidden field', () => {
    expect(serve(() => new Set(), (id) => id)['quac:relation_reference']).toEqual({ relation: 'rel', filter: '"secret" = 1' })
  })

  it('leaves it out as a widget where a filter field or its order uses a hidden field of the parent', () => {
    for (const setting of [{ filter_fields: ['secret'] }, { order_expression: '"secret"' }]) {
      const withSetting = {
        ...source,
        'table:columns': [{ name: 'parent_id', 'quac:relation_reference': { relation: 'rel', ...setting } }]
      } as unknown as StacCollection
      const column = (withoutHiddenFields(withSetting, 'children', {
        hiddenOf: (id) => new Set(id === 'parents' ? ['secret'] : []),
        servedId: (id) => id
      })['table:columns'] as TableColumn[])[0]!
      expect(column['quac:relation_reference']).toBeUndefined()
      expect(column['quac:rules_left_out']).toEqual([{ rule: 'widget', text: 'RelationReference' }])
    }
  })

  it('leaves it out as a widget where its relation is not served, or its filter uses a hidden field of the parent', () => {
    for (const column of [
      serve(() => new Set(), () => null),
      serve((id) => new Set(id === 'parents' ? ['secret'] : []), (id) => id)
    ]) {
      expect(column['quac:relation_reference']).toBeUndefined()
      expect(column['quac:rules_left_out']).toEqual([{ rule: 'widget', text: 'RelationReference' }])
    }
  })
})

describe('validateNewFeature on a Relation Reference field', () => {
  it('lists the parent\'s key as a rule it cannot check', () => {
    const check = validateNewFeature(inspectionsOf(projectXml), { tree_id: 'T-1' })
    expect(check.unchecked).toContainEqual({ field: 'tree_id', rule: 'relation-reference' })
  })
})
