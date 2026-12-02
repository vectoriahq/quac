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
      tree_id: { relation: 'tree_inspections', filter: '"planted" < 2020' }
    })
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
