import '../tests/xmlParser.ts'

import { describe, expect, it } from 'vitest'

import { readCatalogueAuthor } from './normalizedProject.ts'
import { generateStacCatalogue, isQgisPlaceholderDescription, qgisPlaceholderDescription } from './stacCatalogue.ts'
import { stacLicense } from '../util/stacLicense.ts'
import { parseQgsXml } from '../parse/parseQgsXml.ts'
import graffitiFixtureXml from '../tests/fixtures/qgis/graffiti/graffiti.qgs?raw'

/**
 * The QGIS project and layer metadata QGIS's Metadata dialog writes
 * (`<projectMetadata>`, `<resourceMetadata>`, `<attribution>`), and a
 * ValueMap edit widget's picklist. Element names verified against a QGIS
 * project's metadata
 * (resourceMetadata, attribution) and, for the license and ValueMap shapes no
 * fixture in this repo populates, against QGIS's own source
 * (`qgis/QGIS@master`, read 2026-08-12 — cited beside the parser functions in
 * `packages/quac/src/parse/parseLayers.ts`).
 */

/**
 * The QUAC page's tickbox that names the project's author as the producer of
 * its layers, as QGIS 3.44 saves the value the plugin writes for it:
 * `<publish_author type="int">1</publish_author>` (saved by
 * `QgsProject.writeEntry('quac', 'catalogue/publish_author', True)` in QGIS
 * 3.44.8, 2026-12-04).
 */
function publishAuthorXml(value: string, type = 'int'): string {
  return `<properties><quac><catalogue><publish_author type="${type}">${value}</publish_author></catalogue></quac></properties>`
}

const METADATA_XML = `<?xml version="1.0" encoding="UTF-8"?>
<qgis version="3.44.8-Solothurn" projectname="Metadata test">
  <title>Metadata test</title>
  <projectCrs>
    <spatialrefsys>
      <authid>EPSG:4326</authid>
    </spatialrefsys>
  </projectCrs>
  <projectlayers>
    <maplayer type="vector" geometry="Point">
      <id>sites_1</id>
      <layername>Sites</layername>
      <datasource>./sites.geojson</datasource>
      <provider>ogr</provider>
      <srs>
        <spatialrefsys>
          <authid>EPSG:4326</authid>
        </spatialrefsys>
      </srs>
      <map-layer-style-manager current="default">
        <map-layer-style name="Archived">
          <qgis>
            <fieldConfiguration>
              <field name="status" configurationFlags="NoFlag">
                <editWidget type="ValueMap">
                  <config>
                    <Option type="Map">
                      <Option type="List" name="map">
                        <Option type="Map">
                          <Option type="QString" name="Decoy" value="decoy"/>
                        </Option>
                      </Option>
                    </Option>
                  </config>
                </editWidget>
              </field>
            </fieldConfiguration>
          </qgis>
        </map-layer-style>
      </map-layer-style-manager>
      <resourceMetadata>
        <identifier></identifier>
        <parentidentifier></parentidentifier>
        <language></language>
        <type>dataset</type>
        <title></title>
        <abstract>Monitoring sites visited each quarter.</abstract>
        <contact>
          <name>Jamie Lee</name>
          <organization>Coastal Catchments Authority</organization>
          <position></position>
          <voice></voice>
          <fax></fax>
          <email>jamie.lee@example.test</email>
          <role></role>
        </contact>
        <links/>
        <license>CC-BY-4.0</license>
        <keywords vocabulary="gmd:topicCategory">
          <keyword>environment</keyword>
          <keyword>monitoring</keyword>
        </keywords>
        <fees></fees>
        <encoding></encoding>
        <extent>
          <spatial crs="EPSG:4326" minx="0" miny="0" maxx="0" maxy="0" minz="0" maxz="0"/>
          <temporal>
            <period>
              <start>2026-01-01T00:00:00</start>
              <end>2026-06-30T00:00:00</end>
            </period>
          </temporal>
        </extent>
      </resourceMetadata>
      <attribution href="https://coastal.example.test">Coastal Catchments Authority</attribution>
      <fieldConfiguration>
        <field name="status" configurationFlags="NoFlag">
          <editWidget type="ValueMap">
            <config>
              <Option type="Map">
                <Option type="List" name="map">
                  <Option type="Map">
                    <Option type="QString" name="Waiting" value="waiting"/>
                  </Option>
                  <Option type="Map">
                    <Option type="QString" name="Actioned" value="actioned"/>
                  </Option>
                </Option>
              </Option>
            </config>
          </editWidget>
        </field>
      </fieldConfiguration>
    </maplayer>
  </projectlayers>
  <projectMetadata>
    <identifier></identifier>
    <parentidentifier></parentidentifier>
    <language></language>
    <type></type>
    <title></title>
    <abstract>Quarterly monitoring project for the coastal catchments region.</abstract>
    <contact>
      <name></name>
      <organization></organization>
      <position></position>
      <voice></voice>
      <fax></fax>
      <email></email>
      <role></role>
    </contact>
    <links/>
    <author>Jamie Lee</author>
    <creation>2026-01-01T00:00:00</creation>
  </projectMetadata>
  <layer-tree-group>
    <layer-tree-layer id="sites_1" checked="Qt::Checked" name="Sites"/>
  </layer-tree-group>
  ${publishAuthorXml('1')}
</qgis>`

describe('QGIS metadata flowing into the generated catalogue', () => {
  const project = parseQgsXml(METADATA_XML)
  const catalog = generateStacCatalogue(project)
  const collection = catalog.collections![0]!

  it('takes the project abstract as the Catalog description, which reads as no placeholder', () => {
    expect(catalog.description).toBe('Quarterly monitoring project for the coastal catchments region.')
    expect(isQgisPlaceholderDescription(catalog.description)).toBe(false)
  })

  it('writes the project author once on the Catalog, as its own producer', () => {
    expect(catalog.providers).toEqual([{ name: 'Jamie Lee', roles: ['producer'] }])
    expect(readCatalogueAuthor(catalog)).toBe('Jamie Lee')
  })

  it('takes the layer abstract as the Collection description', () => {
    expect(collection.description).toBe('Monitoring sites visited each quarter.')
  })

  it('takes the layer’s own licence over the default', () => {
    expect(collection.license).toBe('CC-BY-4.0')
  })

  it('takes the layer keywords', () => {
    expect(collection.keywords).toEqual(['environment', 'monitoring'])
  })

  it('combines the project author, the layer’s attribution and its contact into providers', () => {
    expect(collection.providers).toEqual([
      { name: 'Jamie Lee', roles: ['producer'] },
      { name: 'Coastal Catchments Authority', roles: ['licensor'], url: 'https://coastal.example.test' },
      {
        name: 'Coastal Catchments Authority',
        roles: ['producer'],
        url: 'mailto:jamie.lee@example.test'
      }
    ])
  })

  it('takes the declared temporal range over the open interval', () => {
    expect(collection.extent.temporal.interval).toEqual([
      ['2026-01-01T00:00:00', '2026-06-30T00:00:00']
    ])
  })

  // Also guards against reading a ValueMap out of a saved alternate style's
  // embedded `<fieldConfiguration>` instead of the layer's own: the fixture's
  // "Archived" style declares a decoy map for the same field, ahead of the
  // real one in document order.
  it('carries the ValueMap picklist on its field’s table:columns entry, not a saved style’s decoy', () => {
    const columns = collection['table:columns'] as { name: string, 'quac:values'?: unknown }[]
    const statusColumn = columns.find((c) => c.name === 'status')
    expect(statusColumn?.['quac:values']).toEqual([
      { value: 'waiting', label: 'Waiting' },
      { value: 'actioned', label: 'Actioned' }
    ])
  })
})

// The elements QGIS's Metadata dialog writes on every project, empty fields
// and all, as a saved QGIS project holds them.
const EMPTY_RESOURCE_METADATA_XML = `
      <resourceMetadata>
        <identifier></identifier>
        <parentidentifier></parentidentifier>
        <language></language>
        <type></type>
        <title></title>
        <abstract></abstract>
        <contact>
          <name></name>
          <organization></organization>
          <position></position>
          <voice></voice>
          <fax></fax>
          <email></email>
          <role></role>
        </contact>
        <links/>
        <dates/>
        <fees></fees>
        <encoding></encoding>
        <extent>
          <spatial crs="EPSG:4326" minx="0" miny="0" maxx="0" maxy="0" minz="0" maxz="0"/>
          <temporal>
            <period>
              <start></start>
              <end></end>
            </period>
          </temporal>
        </extent>
      </resourceMetadata>`

const NO_METADATA_XML = `<?xml version="1.0" encoding="UTF-8"?>
<qgis version="3.44.8-Solothurn">
  <title></title>
  <projectCrs>
    <spatialrefsys>
      <authid>EPSG:4326</authid>
    </spatialrefsys>
  </projectCrs>
  <projectlayers>
    <maplayer type="vector" geometry="Point">
      <id>sites_1</id>
      <layername>Sites</layername>
      <datasource>./sites.geojson</datasource>
      <provider>ogr</provider>
      <srs>
        <spatialrefsys>
          <authid>EPSG:4326</authid>
        </spatialrefsys>
      </srs>${EMPTY_RESOURCE_METADATA_XML}
    </maplayer>
  </projectlayers>
  <projectMetadata>
    <identifier></identifier>
    <parentidentifier></parentidentifier>
    <language></language>
    <type></type>
    <title></title>
    <abstract></abstract>
    <contact>
      <name></name>
      <organization></organization>
      <position></position>
      <voice></voice>
      <fax></fax>
      <email></email>
      <role></role>
    </contact>
    <links/>
  </projectMetadata>
  <layer-tree-group>
    <layer-tree-layer id="sites_1" checked="Qt::Checked" name="Sites"/>
  </layer-tree-group>
</qgis>`

describe('a project with no metadata filled in', () => {
  // QGIS writes both metadata blocks on every project, empty fields and all,
  // so this is what "today's output unchanged" actually exercises.
  const project = parseQgsXml(NO_METADATA_XML)
  const catalog = generateStacCatalogue(project)
  const collection = catalog.collections![0]!

  it('keeps the boilerplate Catalog description, which reads as a placeholder', () => {
    expect(catalog.description).toBe('STAC catalogue generated from a QGIS project.')
    expect(isQgisPlaceholderDescription(catalog.description)).toBe(true)
  })

  it('lists no providers on the Catalog, so it reads no author', () => {
    expect(catalog.providers).toBeUndefined()
    expect(readCatalogueAuthor(catalog)).toBeNull()
  })

  it('keeps the boilerplate Collection description and the default licence', () => {
    expect(collection.description).toBe('Layer "Sites" from the QGIS project.')
    expect(collection.license).toBe('other')
  })

  it('carries no keywords or providers', () => {
    expect(collection.keywords).toBeUndefined()
    expect(collection.providers).toBeUndefined()
  })

  it('keeps the open temporal interval', () => {
    expect(collection.extent.temporal.interval).toEqual([[null, null]])
  })
})

describe('the real graffiti fixture, whose project has an author and does not ask for it to be named', () => {
  const project = parseQgsXml(graffitiFixtureXml)
  const catalog = generateStacCatalogue(project)
  const collection = catalog.collections!.find((c) => c.title === 'Schools')!

  it('reads the author, and no setting to name it', () => {
    expect(project.metadata.author).toBe('Vectoria')
    expect(project.metadata.publishAuthor).toBe(false)
  })

  it('names the author on no layer that declares no attribution or contact of its own', () => {
    expect(collection.providers).toBeUndefined()
  })

  it('names it on the Catalog nowhere either', () => {
    expect(catalog.providers).toBeUndefined()
    expect(readCatalogueAuthor(catalog)).toBeNull()
  })

  it('names it on the Catalog and on that layer where the project asks', () => {
    const asked = generateStacCatalogue(parseQgsXml(graffitiFixtureXml.replace('\n  <properties>', '\n  <properties><quac><catalogue><publish_author type="int">1</publish_author></catalogue></quac>')))
    expect(asked.providers).toEqual([{ name: 'Vectoria', roles: ['producer'] }])
    expect(asked.collections!.find((c) => c.title === 'Schools')!.providers).toEqual([{ name: 'Vectoria', roles: ['producer'] }])
  })
})

describe('naming the project’s author only where the project asks', () => {
  const withAuthor = (author: string, properties: string) => projectWithMetadata(
    `<author>${author}</author>${contactXml('Open data', 'Example Hosting', 'opendata@example.test', 'distributor')}`,
    { trees: '' },
    properties
  )
  const named = (xml: string) => {
    const catalog = generateStacCatalogue(parseQgsXml(xml))
    return { catalog: catalog.providers, collection: catalog.collections![0]!.providers }
  }
  const HOST = { name: 'Example Hosting', roles: ['host'], email: 'opendata@example.test' }

  it('names it on the Catalog and on every Collection where the tickbox is on', () => {
    expect(named(withAuthor('Alex Example', publishAuthorXml('1')))).toEqual({
      catalog: [{ name: 'Alex Example', roles: ['producer'] }],
      collection: [{ name: 'Alex Example', roles: ['producer'] }, HOST]
    })
  })

  it('names it nowhere where the tickbox is off, and keeps the contacts', () => {
    expect(named(withAuthor('Alex Example', publishAuthorXml('0')))).toEqual({ catalog: undefined, collection: [HOST] })
  })

  it('names it nowhere where the project saves no such setting', () => {
    expect(named(withAuthor('Alex Example', ''))).toEqual({ catalog: undefined, collection: [HOST] })
  })

  it('names no one where the author is blank, whatever the tickbox says', () => {
    expect(named(withAuthor('  ', publishAuthorXml('1')))).toEqual({ catalog: undefined, collection: [HOST] })
  })

  it.each([
    ['1', 'int', true],
    ['0', 'int', false],
    [' 2 ', 'int', true],
    ['true', 'int', false],
    ['true', 'bool', true],
    ['false', 'bool', false],
    ['FALSE', 'QString', false],
    ['', 'bool', false],
    ['0.5', 'double', true],
    ['0', 'double', false]
  ])('reads %j saved as %s as %s, as QGIS reads it', (value, type, expected) => {
    expect(parseQgsXml(withAuthor('Alex Example', publishAuthorXml(value, type))).metadata.publishAuthor).toBe(expected)
  })

  it('reads the setting as QGIS 4 saves it, each key a <properties name> element', () => {
    const qgis4 = '<properties><properties name="quac"><properties name="catalogue"><properties name="publish_author" type="bool">true</properties></properties></properties></properties>'
    expect(parseQgsXml(withAuthor('Alex Example', qgis4)).metadata.publishAuthor).toBe(true)
  })
})

describe('the placeholder descriptions', () => {
  it.each([
    ['a titled project', qgisPlaceholderDescription('project', 'Street trees'), 'STAC catalogue generated from QGIS project "Street trees".'],
    ['an untitled project', qgisPlaceholderDescription('project', ''), 'STAC catalogue generated from a QGIS project.'],
    ['a layer', qgisPlaceholderDescription('layer', 'Trees'), 'Layer "Trees" from the QGIS project.'],
    ['a group', qgisPlaceholderDescription('group', 'Parks'), 'Layer group "Parks" from the QGIS project.']
  ])('recognises the one written for %s', (_kind, written, text) => {
    expect(written).toBe(text)
    expect(isQgisPlaceholderDescription(written)).toBe(true)
  })

  it.each([
    'Street trees the council looks after.',
    'STAC catalogue generated from QGIS project "Street trees". Updated each week.',
    'STAC catalogue generated from QGIS Server WMS GetProjectSettings for "Street trees".'
  ])('does not take %j for one', (text) => {
    expect(isQgisPlaceholderDescription(text)).toBe(false)
  })

  it('does not take a missing description for one', () => {
    expect(isQgisPlaceholderDescription(undefined)).toBe(false)
  })
})

describe('reading the project’s author back off a Catalog', () => {
  const catalogWith = (providers: unknown) => ({ ...generateStacCatalogue(parseQgsXml(NO_METADATA_XML)), providers }) as Parameters<typeof readCatalogueAuthor>[0]

  it('reads the first producer, past a provider in any other role', () => {
    expect(readCatalogueAuthor(catalogWith([
      { name: 'Example Licensing', roles: ['licensor'] },
      { name: 'Example Council', roles: ['producer'] },
      { name: 'Example Survey', roles: ['producer'] }
    ]))).toBe('Example Council')
  })

  it.each([
    ['no providers', undefined],
    ['providers that are not a list', { name: 'Example Council', roles: ['producer'] }],
    ['no producer', [{ name: 'Example Hosting', roles: ['host'] }]],
    ['a producer with a blank name', [{ name: ' ', roles: ['producer'] }]]
  ])('reads none from %s', (_case, providers) => {
    expect(readCatalogueAuthor(catalogWith(providers))).toBeNull()
  })
})

describe('the licence a layer gives, as a Collection’s license', () => {
  it.each([
    ['CC-BY-4.0', 'CC-BY-4.0'],
    [' Apache-2.0 ', 'Apache-2.0'],
    ['cc-by-sa-4.0', 'CC-BY-SA-4.0'],
    ['mit', 'MIT'],
    ['GPL-2.0', 'GPL-2.0']
  ])('writes the SPDX identifier %j as the list spells it, with no link', (text, license) => {
    expect(stacLicense(text)).toEqual({ license, link: null, text: null })
  })

  it.each([
    'https://example.test/licence',
    'http://example.test/licences/open?version=2#terms',
    'HTTPS://Example.test/licence'
  ])('writes the web address %j as other, with a license link to it', (text) => {
    expect(stacLicense(` ${text} `)).toEqual({ license: 'other', link: { rel: 'license', href: text }, text: null })
  })

  it.each([
    'proprietary',
    'Licensed to council staff only',
    'MIT OR Apache-2.0',
    'www.example.test/licence'
  ])('writes %j as other, with no link, and keeps its text', (text) => {
    expect(stacLicense(` ${text} `)).toEqual({ license: 'other', link: null, text })
  })

  it.each([
    null,
    '',
    '   ',
    'https://reader:example-secret@example.test/licence',
    'https://example.test/a licence',
    'ftp://example.test/licence'
  ])('writes %j as other, with no link and no text', (text) => {
    expect(stacLicense(text)).toEqual({ license: 'other', link: null, text: null })
  })
})

function contactXml(name: string, organization: string, email: string, role: string): string {
  return `<contact><name>${name}</name><organization>${organization}</organization><position></position><voice></voice><fax></fax><email>${email}</email><role>${role}</role></contact>`
}

function projectWithMetadata(projectMetadata: string, layerMetadata: Record<string, string>, properties = publishAuthorXml('1')): string {
  const layers = Object.entries(layerMetadata).map(([id, metadata]) => `
    <maplayer type="vector" geometry="Point">
      <id>${id}</id>
      <layername>${id}</layername>
      <datasource>./${id}.geojson</datasource>
      <provider>ogr</provider>
      <resourceMetadata>${metadata}</resourceMetadata>
    </maplayer>`).join('')
  const tree = Object.keys(layerMetadata).map((id) => `<layer-tree-layer id="${id}" checked="Qt::Checked" name="${id}"/>`).join('')
  return `<qgis version="3.44.8-Solothurn"><title>Contacts</title>
  <projectMetadata>${projectMetadata}</projectMetadata>
  <projectlayers>${layers}</projectlayers>
  <layer-tree-group>${tree}</layer-tree-group>
  ${properties}
</qgis>`
}

describe('the project’s keywords and contacts, and a layer’s own', () => {
  const xml = projectWithMetadata(
    `<keywords vocabulary="gmd:topicCategory"><keyword>environment</keyword></keywords>
     <keywords vocabulary="Council"><keyword>streets</keyword><keyword> environment </keyword></keywords>
     ${contactXml('Data team', 'Example Council', 'data@example.test', 'originator')}
     ${contactXml('Open data', 'Example Hosting', 'opendata@example.test', 'distributor')}
     ${contactXml('', '', 'nobody@example.test', 'distributor')}
     <author>Example Council</author>
     <links>
       <link name=" Street register " type="WWW:LINK" url=" https://example.test/streets " format="HTML" mimeType="text/html" description="" size=""/>
       <link name="Nothing" type="WWW:LINK" url=" " format="" mimeType="" description="" size=""/>
     </links>`,
    {
      trees: '<license>CC-BY-4.0</license>',
      lakes: `${contactXml('Lake team', ' example council ', 'lakes@example.test', 'owner')}
        ${contactXml('Survey', 'Example Survey', '', 'processor')}
        <links><link name="" type="OGC:WMS" url="https://example.test/wms" format="" mimeType="image/png" description="" size=""/></links>`,
      kerbs: `<keywords vocabulary="Keywords"><keyword>kerbs</keyword></keywords>
        ${contactXml('Kerb data', '', '', 'Distributor')}`,
      parks: contactXml('Parks team', 'Example Parks', 'parks@example.test', 'owner')
    }
  )
  const project = parseQgsXml(xml)
  const collections = new Map(generateStacCatalogue(project).collections!.map((collection) => [collection.id, collection]))

  it('reads the project’s keywords, each once, and its contacts with a name or organisation, with their Roles', () => {
    expect(project.metadata.keywords).toEqual(['environment', 'streets'])
    expect(project.metadata.contacts).toEqual([
      { name: 'Data team', organization: 'Example Council', email: 'data@example.test', role: 'originator' },
      { name: 'Open data', organization: 'Example Hosting', email: 'opendata@example.test', role: 'distributor' }
    ])
  })

  it('gives a layer with no keywords or contacts of its own the project’s, a distributor as a host with an email', () => {
    const trees = collections.get('trees')!
    expect(trees.keywords).toEqual(['environment', 'streets'])
    expect(trees.providers).toEqual([
      { name: 'Example Council', roles: ['producer'], url: 'mailto:data@example.test' },
      { name: 'Example Hosting', roles: ['host'], email: 'opendata@example.test' }
    ])
  })

  it('lists a contact named as the author, in any case, once, as the author’s producer with the contact’s url', () => {
    expect(collections.get('lakes')!.providers).toEqual([
      { name: 'Example Council', roles: ['producer'], url: 'mailto:lakes@example.test' },
      { name: 'Example Survey', roles: ['producer'] }
    ])
  })

  it('reads each link with a url, from the project and from a layer', () => {
    expect(project.metadata.links).toEqual([
      { name: 'Street register', url: 'https://example.test/streets', format: 'HTML', mimeType: 'text/html' }
    ])
    expect(project.layers.find((layer) => layer.id === 'lakes')!.resourceMetadata.links).toEqual([
      { name: '', url: 'https://example.test/wms', format: '', mimeType: 'image/png' }
    ])
    expect(project.layers.find((layer) => layer.id === 'trees')!.resourceMetadata.links).toEqual([])
  })

  it('gives a layer its own keywords and contacts in place of the project’s, a Role in any case', () => {
    const kerbs = collections.get('kerbs')!
    expect(kerbs.keywords).toEqual(['kerbs'])
    expect(kerbs.providers).toEqual([
      { name: 'Example Council', roles: ['producer'] },
      { name: 'Kerb data', roles: ['host'] }
    ])
  })

  it('decides keywords and contacts separately', () => {
    const parks = collections.get('parks')!
    expect(parks.keywords).toEqual(['environment', 'streets'])
    expect(parks.providers).toEqual([
      { name: 'Example Council', roles: ['producer'] },
      { name: 'Example Parks', roles: ['producer'], url: 'mailto:parks@example.test' }
    ])
  })
})
