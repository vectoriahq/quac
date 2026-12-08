import { describe, expect, it } from 'vitest'

import { withoutHiddenFields } from './serverStacCatalogue.ts'

import type { StacCollection } from '../model/Stac.ts'

const collection = {
  type: 'Collection',
  stac_version: '1.1.0',
  id: 'submissions',
  description: 'Submissions',
  license: 'other',
  extent: { spatial: { bbox: [[0, 0, 1, 1]] }, temporal: { interval: [[null, null]] } },
  links: [],
  assets: {
    data: { href: './submissions.geojson', roles: ['data'] },
    default: { href: './project.qgs#submissions/default', roles: ['style'], 'quac:categorised_field': 'email' }
  },
  'quac:display_field': 'email',
  'quac:form_order': ['comment', 'email'],
  'quac:related_to': [{ parent_collection_id: 'parks', fields: [{ parent: 'park_id', child: 'park_id' }] }],
  'table:columns': [
    { name: 'comment', 'quac:visible_when': ['"email" IS NOT NULL', '"comment" <> \'\''] },
    { name: 'email' },
    { name: 'park_id', 'quac:editable_when': '"email" IS NULL' }
  ]
} as unknown as StacCollection

describe('withoutHiddenFields', () => {
  it('drops every mention of a hidden field, and locks a field whose edit depends on one', () => {
    const shown = withoutHiddenFields(collection, 'submissions', {
      hiddenOf: (id) => new Set(id === 'submissions' ? ['email'] : []),
      servedId: (id) => id
    })
    expect(shown['quac:display_field']).toBeUndefined()
    expect(shown['quac:form_order']).toEqual(['comment'])
    expect(shown['table:columns']).toEqual([
      { name: 'comment', 'quac:visible_when': ['"comment" <> \'\''] },
      { name: 'park_id', 'quac:editable': false }
    ])
    expect(shown.assets?.default).toEqual({ href: './project.qgs#submissions/default', roles: ['style'] })
    expect(shown['quac:related_to']).toEqual(collection['quac:related_to'])
  })

  it('drops a relation to a layer that is not served, or joined on a field its parent hides', () => {
    const unserved = withoutHiddenFields(collection, 'submissions', { hiddenOf: () => new Set(), servedId: () => null })
    expect(unserved['quac:related_to']).toBeUndefined()
    const parentHides = withoutHiddenFields(collection, 'submissions', { hiddenOf: (id) => new Set(id === 'parks' ? ['park_id'] : []), servedId: (id) => id })
    expect(parentHides['quac:related_to']).toBeUndefined()
  })

  it('drops a map tip whose expressions use a hidden field, and keeps one that only labels it', () => {
    const context = { hiddenOf: (id: string) => new Set(id === 'submissions' ? ['email'] : []), servedId: (id: string) => id }
    const tipped = (template: string) => ({ ...collection, 'quac:map_tip': template }) as unknown as StacCollection
    expect(withoutHiddenFields(tipped('<b>[% "comment" %]</b><br>[%\n  coalesce("email", \'none\')\n%]'), 'submissions', context)['quac:map_tip']).toBeUndefined()
    expect(withoutHiddenFields(tipped('email: on file. [% "comment" %]'), 'submissions', context)['quac:map_tip']).toBe('email: on file. [% "comment" %]')
    expect(withoutHiddenFields(tipped('email [% "comment" %] [% email'), 'submissions', context)['quac:map_tip']).toBe('email [% "comment" %] [% email')
  })

  // Read in one pass: a lazy pattern tried from every `[%` takes time that grows with the square of an unclosed tip's length.
  it('reads a long map tip whose last [% is never closed in one pass', () => {
    const context = { hiddenOf: (id: string) => new Set(id === 'submissions' ? ['email'] : []), servedId: (id: string) => id }
    const template = `[% "email" %]${'[%a'.repeat(200_000)}`
    const started = performance.now()
    const kept = withoutHiddenFields({ ...collection, 'quac:map_tip': template } as unknown as StacCollection, 'submissions', context)
    expect(kept['quac:map_tip']).toBeUndefined()
    expect(performance.now() - started).toBeLessThan(1000)
  })

  it('drops a Value Relation\'s group or description that uses a hidden lookup field, and keeps the list', () => {
    const relation = {
      collection: 'species',
      key: 'code',
      value: 'name',
      group: 'family',
      display_group_name: true,
      description: '"genus" || \' \' || "epithet"',
      columns: 2,
      completer: 'contains'
    }
    const withList = { ...collection, 'table:columns': [{ name: 'species', 'quac:value_relation': relation }] } as unknown as StacCollection
    const hiding = (fields: string[]) => (withoutHiddenFields(withList, 'submissions', {
      hiddenOf: (id) => new Set(id === 'species' ? fields : []),
      servedId: (id) => id
    })['table:columns'] as unknown[] | undefined)?.[0]

    expect(hiding([])).toEqual({ name: 'species', 'quac:value_relation': relation })
    expect(hiding(['family'])).toEqual({
      name: 'species',
      'quac:value_relation': { collection: 'species', key: 'code', value: 'name', description: relation.description, columns: 2, completer: 'contains' }
    })
    expect(hiding(['epithet'])).toEqual({
      name: 'species',
      'quac:value_relation': { collection: 'species', key: 'code', value: 'name', group: 'family', display_group_name: true, columns: 2, completer: 'contains' }
    })
  })

  it('does not change the Collection it was given', () => {
    const copy = structuredClone(collection)
    withoutHiddenFields(collection, 'submissions', { hiddenOf: () => new Set(['email']), servedId: (id) => id })
    expect(collection).toEqual(copy)
  })
})

describe('withoutHiddenFields, for quac:form_items', () => {
  const context = { hiddenOf: (id: string) => new Set(id === 'submissions' ? ['email'] : []), servedId: (id: string) => id }
  const itemsFor = (items: unknown[], order = ['comment', 'email', 'park_id']) =>
    withoutHiddenFields({ ...collection, 'quac:form_order': order, 'quac:form_items': items } as unknown as StacCollection, 'submissions', context)

  it('drops an item whose text, HTML or visible_when names a hidden field', () => {
    const shown = itemsFor([
      { type: 'text', text: 'From [% "email" %]' },
      { type: 'text', text: 'Your email is kept private. [% "comment" %]' },
      { type: 'html', html: '<p>email</p><script>document.write(expression.evaluate("\\"email\\""))</script>' },
      { type: 'html', html: '<p>Write to the email on file.</p>' },
      { type: 'spacer', visible_when: ['"email" IS NOT NULL'] },
      { type: 'spacer', line: true, visible_when: ['"comment" IS NOT NULL'] }
    ])

    expect(shown['quac:form_items']).toEqual([
      { type: 'text', text: 'Your email is kept private. [% "comment" %]' },
      { type: 'html', html: '<p>Write to the email on file.</p>' },
      { type: 'spacer', line: true, visible_when: ['"comment" IS NOT NULL'] }
    ])
  })

  it('moves an item after a hidden field to the last field before it that is kept, or before every field', () => {
    expect(itemsFor([{ type: 'spacer', after: 'email' }, { type: 'spacer', after: 'park_id' }])['quac:form_items'])
      .toEqual([{ type: 'spacer', after: 'comment' }, { type: 'spacer', after: 'park_id' }])
    expect(itemsFor([{ type: 'spacer', after: 'email' }], ['email', 'comment'])['quac:form_items']).toEqual([{ type: 'spacer' }])
  })

  it('drops the field where no item is kept, and leaves the items alone where no field is hidden', () => {
    expect(itemsFor([{ type: 'text', text: '[% "email" %]' }])).not.toHaveProperty('quac:form_items')
    const items = [{ type: 'text', after: 'email', text: '[% "email" %]' }]
    expect(withoutHiddenFields({ ...collection, 'quac:form_items': items } as unknown as StacCollection, 'submissions', { hiddenOf: () => new Set(), servedId: (id) => id })['quac:form_items']).toEqual(items)
  })
})
