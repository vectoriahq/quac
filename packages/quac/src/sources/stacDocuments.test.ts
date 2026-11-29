import { describe, expect, it } from 'vitest'

import { resolveDocumentHrefs } from './stacDocuments.ts'

import type { StacCollection } from '../model/Stac.ts'

const COLLECTION_URL = 'https://example.test/maps/basemaps/quiet/collection.json'

function styleCollection(overrides: unknown): StacCollection {
  return {
    type: 'Collection',
    stac_version: '1.1.0',
    id: 'quiet',
    description: '',
    license: 'other',
    extent: { spatial: { bbox: [[-180, -90, 180, 90]] }, temporal: { interval: [[null, null]] } },
    links: [{ rel: 'parent', href: '../catalog.json' }],
    assets: {
      quiet: {
        href: 'https://tiles.example.test/styles/quiet',
        type: 'application/vnd.mapbox.style+json',
        roles: ['style', 'default'],
        'quac:style_overrides': overrides
      }
    }
  } as unknown as StacCollection
}

const overridesOf = (collection: StacCollection): unknown =>
  (collection.assets!.quiet as unknown as Record<string, unknown>)['quac:style_overrides']

describe('resolveDocumentHrefs', () => {
  it('resolves an asset href and a link href against the document\'s own address', () => {
    const resolved = resolveDocumentHrefs({ ...styleCollection([]), assets: { data: { href: './roads.parquet' } } } as StacCollection, COLLECTION_URL)
    expect(resolved.assets!.data!.href).toBe('https://example.test/maps/basemaps/quiet/roads.parquet')
    expect(resolved.links![0]!.href).toBe('https://example.test/maps/basemaps/catalog.json')
  })

  it('resolves a style override written by address the same way, and keeps one written in place', () => {
    const inPlace = { layers: [{ id: 'ferry', layout: { visibility: 'none' } }] }
    const resolved = resolveDocumentHrefs(styleCollection(['../quiet.tidy.json', 'https://other.example.test/shared.json', inPlace]), COLLECTION_URL)
    expect(overridesOf(resolved)).toEqual([
      'https://example.test/maps/basemaps/quiet.tidy.json',
      'https://other.example.test/shared.json',
      inPlace
    ])
  })

  it('resolves the overrides of a Collection inlined in a Catalog against the Catalog\'s address', () => {
    const catalog = { type: 'Catalog', stac_version: '1.1.0', id: 'maps', description: '', links: [], collections: [styleCollection(['./overrides/quiet.json'])] }
    const resolved = resolveDocumentHrefs(catalog as never, 'https://example.test/maps/catalog.json') as { collections: StacCollection[] }
    expect(overridesOf(resolved.collections[0]!)).toEqual(['https://example.test/maps/overrides/quiet.json'])
  })

  it('leaves an asset with no overrides without the field', () => {
    const resolved = resolveDocumentHrefs({ ...styleCollection([]), assets: { data: { href: './roads.parquet' } } } as StacCollection, COLLECTION_URL)
    expect('quac:style_overrides' in resolved.assets!.data!).toBe(false)
  })
})
