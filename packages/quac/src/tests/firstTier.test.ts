import './xmlParser.ts'

import { Validator } from '@cfworker/json-schema'
import { describe, expect, it } from 'vitest'

import { generateServerStacCatalogue, generateStacCatalogue, generateStacCatalogueFromArcgisLayers, generateStacCatalogueFromWfsCapabilities, parseQgsXml } from '../index.ts'
import { stacErrors } from './stacSchemas.ts'
import schemaJson from '../schema/quac.schema.json?raw'

import type { QgisFieldType } from '../generate/serverStacCatalogue.ts'
import type { KeyAggregateForms } from '../index.ts'
import type { ArcgisLayerSet } from '../model/arcgis.ts'
import type { StacCatalog, StacCollection } from '../model/Stac.ts'
import type { WfsCapabilities } from '../model/wfs.ts'
import type { ParseOptions } from '../parse/parseLayers.ts'

/**
 * The first tier of QUAC's fixtures: one small example per field, under
 * `packages/quac/spec/examples/`, each a source holding the one setting that
 * writes the field and the catalogue it gives, cut down by `essentials` to the
 * tree, the `quac:` fields and a Collection's `table:primary_key` so a person can read it against the field
 * reference. A person reviews each one; `npx vitest run -u` rewrites an
 * `expected.json` only to be read as a diff.
 *
 * The catalogue a QGIS Server serves for each example's QGIS project is saved
 * as well, cut down the same way, in `firstTierServer.catalogues.json`: what
 * the plugin's Python port must match on the first tier. It is a generated
 * file, read as a diff.
 */

interface ExampleManifest {
  /** The fields the example shows, as the reference names them: `quac:` fields, a Collection's `table:primary_key`, and STAC fields of the top-level Catalog. */
  fields: string[]
  /** The kind of source, which picks the producer. */
  source: 'qgis-project' | 'qgis-server' | 'wfs' | 'arcgis' | 'hand-written'
  /** The input's file name in the example's folder. */
  input: string
  /** For a WFS service, its address with no query; for a QGIS Server, the address it serves the project from. */
  endpoint?: string
  /** For a QGIS project whose canvas is in WGS84: pass its extent as the initial view, the conversion a caller does being none. */
  canvasAsInitialView?: boolean
  /** For a QGIS project: read with reads of another layer by a key kept (`ParseOptions`). */
  keyLookups?: boolean
  /** For a QGIS project: read with aggregates of another layer's features found by a key kept, `true` or the forms kept (`ParseOptions`). */
  keyAggregates?: KeyAggregateForms
  /** For a QGIS project: read with tests of two features found by a key kept (`ParseOptions`). */
  keyShapeTests?: boolean
  /** For a QGIS Server: what QGIS gives for each field beyond the project's text, by layer id and field name. */
  fieldTypes?: Record<string, Record<string, QgisFieldType>>
}

const FILES = import.meta.glob(['../../spec/examples/*/*.{json,qgs}'], { query: '?raw', import: 'default', eager: true }) as Record<string, string>
const MANIFESTS = Object.keys(FILES).filter((path) => path.endsWith('/example.json'))

const validator = new Validator(JSON.parse(schemaJson), '7', false)

function folderOf(path: string): string {
  return path.slice(0, path.lastIndexOf('/'))
}

function quacFieldsOf(value: object): Record<string, unknown> {
  return Object.fromEntries(Object.entries(value).filter(([key]) => key.startsWith('quac:')))
}

function hasQuacField(value: unknown): value is object {
  return Boolean(value) && typeof value === 'object' && Object.keys(value as object).some((key) => key.startsWith('quac:'))
}

/** A Collection cut down to its id, its `table:primary_key` and its `quac:` fields, wherever they sit. */
function collectionEssentials(collection: StacCollection): Record<string, unknown> {
  const out: Record<string, unknown> = { type: 'Collection', id: collection.id, ...quacFieldsOf(collection) }
  if (collection['table:primary_key']) out['table:primary_key'] = collection['table:primary_key']
  if (hasQuacField(collection.summaries)) out['summaries'] = quacFieldsOf(collection.summaries)
  const assets = Object.entries(collection.assets ?? {}).filter(([, asset]) => hasQuacField(asset))
  if (assets.length > 0) out['assets'] = Object.fromEntries(assets.map(([key, asset]) => [key, quacFieldsOf(asset)]))
  const links = (collection.links ?? []).filter(hasQuacField)
  if (links.length > 0) out['links'] = links.map((link) => ({ rel: link.rel, ...quacFieldsOf(link) }))
  const columns = ((collection['table:columns'] ?? []) as Array<{ name: string }>).filter(hasQuacField)
  if (columns.length > 0) out['table:columns'] = columns.map((column) => ({ name: column.name, ...quacFieldsOf(column) }))
  return out
}

/**
 * A Catalog cut down to its tree, its `quac:` fields and its logo's `icon`
 * links, and, on the top-level Catalog, each STAC field in `catalogFields`,
 * those an example's `fields` names that are not `quac:` fields.
 */
function essentials(catalog: StacCatalog, catalogFields: readonly string[] = []): Record<string, unknown> {
  const out: Record<string, unknown> = { type: 'Catalog', id: catalog.id }
  for (const [field, value] of Object.entries(catalog)) if (catalogFields.includes(field) && !field.startsWith('quac:')) out[field] = value
  Object.assign(out, quacFieldsOf(catalog))
  const icons = (catalog.links ?? []).filter((link) => link.rel === 'icon')
  if (icons.length > 0) out['links'] = icons.map((link) => ({ rel: link.rel, href: link.href, ...quacFieldsOf(link) }))
  if (catalog.collections?.length) out['collections'] = catalog.collections.map(collectionEssentials)
  if (catalog.catalogs?.length) out['catalogs'] = catalog.catalogs.map((child) => essentials(child))
  return out
}

function parseOptions({ keyLookups = false, keyAggregates = false, keyShapeTests = false }: ExampleManifest): ParseOptions {
  return { keyLookups, keyAggregates, keyShapeTests }
}

function generate(manifest: ExampleManifest, input: string): StacCatalog {
  switch (manifest.source) {
    case 'qgis-project': {
      const project = parseQgsXml(input, parseOptions(manifest))
      const extent = project.mapExtent
      const initialView = manifest.canvasAsInitialView && extent?.crs === 'EPSG:4326'
        ? { xmin: extent.xmin, ymin: extent.ymin, xmax: extent.xmax, ymax: extent.ymax }
        : null
      return generateStacCatalogue(project, [], { initialView })
    }
    case 'qgis-server':
      return generateServerStacCatalogue(parseQgsXml(input, parseOptions(manifest)), { serverAddress: manifest.endpoint!, ...(manifest.fieldTypes ? { fieldTypes: manifest.fieldTypes } : {}) })
    case 'wfs':
      return generateStacCatalogueFromWfsCapabilities(manifest.endpoint!, JSON.parse(input) as WfsCapabilities)
    case 'arcgis':
      return generateStacCatalogueFromArcgisLayers(JSON.parse(input) as ArcgisLayerSet)
    case 'hand-written':
      return JSON.parse(input) as StacCatalog
  }
}

describe('the first-tier examples', () => {
  it('has examples to check', () => {
    expect(MANIFESTS.length).toBeGreaterThan(0)
  })

  it.each(MANIFESTS.map((path) => [folderOf(path).split('/').pop()!, path]))('%s gives its expected catalogue', async (_name, path) => {
    const manifest = JSON.parse(FILES[path]!) as ExampleManifest
    const input = FILES[`${folderOf(path)}/${manifest.input}`]
    expect(input, `${manifest.input} is in the example's folder`).toBeDefined()

    const catalogue = JSON.parse(JSON.stringify(generate(manifest, input!))) as StacCatalog
    const result = validator.validate(catalogue)
    expect(result.valid ? [] : result.errors.map((error) => `${error.instanceLocation}: ${error.error}`)).toEqual([])
    expect(stacErrors(catalogue)).toEqual([])

    const shown = essentials(catalogue, manifest.fields)
    for (const field of manifest.fields) expect(JSON.stringify(shown), `the example shows ${field}`).toContain(`"${field}"`)
    await expect(`${JSON.stringify(shown, null, 2)}\n`).toMatchFileSnapshot(`${folderOf(path)}/expected.json`)
  })
})

/** The address the server route is given for an example's QGIS project. */
const SERVER_ADDRESS = 'https://qgis.example.com/ows'

describe('the server route on the first tier', () => {
  it('saves the catalogue a QGIS Server serves for each example\'s QGIS project', async () => {
    const served: Record<string, unknown> = {}
    for (const path of [...MANIFESTS].sort()) {
      const manifest = JSON.parse(FILES[path]!) as ExampleManifest
      if (manifest.source !== 'qgis-project' && manifest.source !== 'qgis-server') continue
      const input = FILES[`${folderOf(path)}/${manifest.input}`]!
      const catalogue = generateServerStacCatalogue(parseQgsXml(input, parseOptions(manifest)), { serverAddress: manifest.endpoint ?? SERVER_ADDRESS, ...(manifest.fieldTypes ? { fieldTypes: manifest.fieldTypes } : {}) })
      expect(stacErrors(catalogue), folderOf(path)).toEqual([])
      served[folderOf(path).split('/').pop()!] = essentials(JSON.parse(JSON.stringify(catalogue)) as StacCatalog, manifest.fields)
    }
    expect(Object.keys(served).length).toBeGreaterThan(0)
    await expect(`${JSON.stringify(served, null, 2)}\n`).toMatchFileSnapshot('./firstTierServer.catalogues.json')
  })
})

describe('the first tier as a whole', () => {
  type Place = 'catalog' | 'collection' | 'summaries' | 'link' | 'asset' | 'column'

  /** Each `quac:` field the schema defines, with the place it sits, less those it marks deprecated, which no producer writes. */
  function schemaPlaces(): Set<string> {
    const definitions = (JSON.parse(schemaJson) as { definitions: Record<string, { properties: Record<string, { properties?: Record<string, unknown> }> }> }).definitions
    const places: Array<[Place, Record<string, unknown>]> = [
      ['catalog', definitions.catalog!.properties],
      ['collection', definitions.collection!.properties],
      ['summaries', definitions.collection!.properties.summaries!.properties ?? {}],
      ['link', definitions.link!.properties],
      ['asset', definitions.asset!.properties],
      ['column', definitions.column!.properties]
    ]
    return new Set(places.flatMap(([place, fields]) => Object.entries(fields).filter(([name, field]) => name.startsWith('quac:') && !(field as { deprecated?: boolean }).deprecated).map(([name]) => `${place} ${name}`)))
  }

  /** Each `quac:` field an expected catalogue shows, with the place it sits. */
  function examplePlaces(expected: Record<string, unknown>, into: Set<string>): Set<string> {
    const add = (place: Place, value: unknown) => {
      for (const key of Object.keys((value ?? {}) as object)) if (key.startsWith('quac:')) into.add(`${place} ${key}`)
    }
    add('catalog', expected)
    for (const link of (expected['links'] ?? []) as unknown[]) add('link', link)
    for (const collection of (expected['collections'] ?? []) as Array<Record<string, unknown>>) {
      add('collection', collection)
      add('summaries', collection['summaries'])
      for (const asset of Object.values((collection['assets'] ?? {}) as Record<string, unknown>)) add('asset', asset)
      for (const link of (collection['links'] ?? []) as unknown[]) add('link', link)
      for (const column of (collection['table:columns'] ?? []) as unknown[]) add('column', column)
    }
    for (const catalog of (expected['catalogs'] ?? []) as Array<Record<string, unknown>>) examplePlaces(catalog, into)
    return into
  }

  it('shows every field the schema defines and has not deprecated, in every place it can sit', () => {
    const EXPECTED = import.meta.glob(['../../spec/examples/*/expected.json'], { query: '?raw', import: 'default', eager: true }) as Record<string, string>
    const shown = new Set<string>()
    for (const text of Object.values(EXPECTED)) examplePlaces(JSON.parse(text) as Record<string, unknown>, shown)
    expect([...schemaPlaces()].filter((place) => !shown.has(place))).toEqual([])
  })
})
