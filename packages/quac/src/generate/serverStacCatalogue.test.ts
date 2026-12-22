import '../tests/xmlParser.ts'

import { describe, expect, it } from 'vitest'

import { generateServerStacCatalogue, serverWmsEndpoint } from './serverStacCatalogue.ts'
import { generateStacCatalogue } from './stacCatalogue.ts'
import { QUAC_SCHEMA_URL } from '../model/quacExtension.ts'
import { collectCatalogueCollections } from '../model/stacTreeWalk.ts'
import { parseQgsXml } from '../parse/parseQgsXml.ts'
import fixtureXml from '../tests/fixtures/qgis/related-datasets/street-trees.qgs?raw'
import relationEditorXml from '../../spec/examples/form-relation-editor/project.qgs?raw'
import serverAddresses from '../tests/fixtures/server-addresses.json'

import type { StacCatalog, StacCollection, TableColumn } from '../model/Stac.ts'

const TREES_ID = 'street_trees_5b1d0a72_4e33_4c1a_9f6d_2c8b7a1e4d90'
const INSPECTIONS_ID = 'tree_inspections_0a4f9c81_7b26_4f55_8ad3_16e0f9b25c47'
const SERVER = 'https://qgis.example.com/ows?MAP=/projects/street-trees.qgs'

function values(name: string, items: string[]): string {
  return `<${name} type="QStringList">${items.map((item) => `<value>${item}</value>`).join('')}</${name}>`
}

/** The fixture with QGIS Server settings: the layers published for WFS, with every edit allowed, those left out of WMS, and any other edit. */
function project(options: { wfs?: string[]; restricted?: string[]; edit?: (xml: string) => string } = {}): string {
  const wfs = options.wfs ?? [TREES_ID, INSPECTIONS_ID]
  const transactions = `<WFSTLayers>${values('Insert', wfs)}${values('Update', wfs)}${values('Delete', wfs)}</WFSTLayers>`
  const properties = `<properties>${values('WFSLayers', wfs)}${transactions}${values('WMSRestrictedLayers', options.restricted ?? [])}</properties>`
  const xml = fixtureXml.replace('</qgis>', `${properties}</qgis>`)
  return options.edit ? options.edit(xml) : xml
}

function serve(xml: string): StacCatalog {
  return JSON.parse(JSON.stringify(generateServerStacCatalogue(parseQgsXml(xml), { serverAddress: SERVER }))) as StacCatalog
}

function byId(catalog: StacCatalog): Map<string, StacCollection> {
  return new Map(collectCatalogueCollections(catalog).map((collection) => [collection.id, collection]))
}

function columnNames(collection: StacCollection | undefined): string[] {
  return ((collection?.['table:columns'] ?? []) as TableColumn[]).map((column) => column.name)
}

/** Sets a field's configurationFlags in the layer whose block holds it. */
function flag(field: string, flags: string): (xml: string) => string {
  return (xml) => xml.replace(`<field configurationFlags="NoFlag" name="${field}"/>`, `<field configurationFlags="${flags}" name="${field}"/>`)
}

describe('generateServerStacCatalogue', () => {
  it('gives each Collection the layer\'s WMS name as its id', () => {
    expect([...byId(serve(project())).keys()].sort()).toEqual(['Inspections', 'Street trees'])
  })

  it('reaches the data only through the server', () => {
    const trees = byId(serve(project())).get('Street trees')!
    expect(trees.links).toEqual([{ rel: 'wms', href: SERVER, type: 'image/png', 'wms:layers': ['Street trees'], 'wms:styles': [''], 'wms:transparent': true, 'quac:wms_crs': 'EPSG:3857' }])
    expect(Object.keys(trees.assets ?? {})).toEqual(['data'])
    expect(trees.assets!.data!.href).toBe(`${SERVER}&SERVICE=WFS&VERSION=2.0.0&REQUEST=GetFeature&TYPENAMES=Street_trees&OUTPUTFORMAT=application%2Fjson`)
    expect(trees['quac:wfs_endpoint']).toBe(SERVER)
    expect(trees['quac:wfs_type_name']).toBe('Street_trees')
  })

  it('names no file of the project', () => {
    expect(JSON.stringify(serve(project()))).not.toMatch(/geojson|\.qgs#/)
  })

  it('gives a layer not published for WFS a WMS link only, and no editing', () => {
    const trees = byId(serve(project({ wfs: [INSPECTIONS_ID] }))).get('Street trees')!
    expect(trees.assets).toBeUndefined()
    expect(trees['quac:wfs_endpoint']).toBeUndefined()
    expect(trees['quac:editable']).toBe(false)
    expect(trees.links.map((link) => link.rel)).toEqual(['wms'])
  })

  it('leaves out a layer the project leaves out of WMS, though it is published for WFS, and drops a relation to it', () => {
    const served = byId(serve(project({ restricted: ['Street trees'] })))
    expect([...served.keys()]).toEqual(['Inspections'])
    expect(served.get('Inspections')!['quac:related_to']).toBeUndefined()
  })

  it('leaves out every layer inside a group the project leaves out of WMS', () => {
    const grouped = project({
      restricted: ['Hidden group'],
      edit: (xml) => xml.replace(/(<layer-tree-layer[^>]*id="street_trees[^"]*">[\s\S]*?<\/layer-tree-layer>)/, '<layer-tree-group name="Hidden group" checked="Qt::Checked" expanded="1">$1</layer-tree-group>')
    })
    const catalog = serve(grouped)
    expect([...byId(catalog).keys()]).toEqual(['Inspections'])
    expect(catalog.catalogs).toBeUndefined()
  })

  it('rewrites a relation to the parent\'s WMS name', () => {
    expect(byId(serve(project())).get('Inspections')!['quac:related_to']).toEqual([
      { id: 'tree_inspections_rel', name: 'Inspections', parent_collection_id: 'Street trees', fields: [{ parent: 'tree_id', child: 'tree_id' }] }
    ])
  })

  it('keeps a Composition\'s strength on a relation it serves', () => {
    const composition = project({ edit: (xml) => xml.replace('strength="Association"', 'strength="Composition"') })
    expect(byId(serve(composition)).get('Inspections')!['quac:related_to']).toEqual([
      { id: 'tree_inspections_rel', name: 'Inspections', parent_collection_id: 'Street trees', fields: [{ parent: 'tree_id', child: 'tree_id' }], strength: 'composition' }
    ])
  })

  it('leaves out a field hidden from WMS, from WFS or from both, read from configurationFlags', () => {
    const served = byId(serve(project({ edit: (xml) => flag('species', 'HideFromWms')(flag('planted', 'HideFromWfs')(xml)) })))
    expect(columnNames(served.get('Street trees'))).toEqual(['tree_id'])
  })

  it('reads the fields a project saved by QGIS 3.14 or older excludes', () => {
    const legacy = project({ edit: (xml) => xml.replace('<layername>Street trees</layername>', '<layername>Street trees</layername><excludeAttributesWFS><attribute>species</attribute></excludeAttributesWFS>') })
    expect(columnNames(byId(serve(legacy)).get('Street trees'))).toEqual(['tree_id', 'planted'])
  })

  it('drops a relation joined on a hidden field', () => {
    const served = byId(serve(project({ edit: flag('tree_id', 'HideFromWms|HideFromWfs') })))
    expect(served.get('Inspections')!['quac:related_to']).toBeUndefined()
  })

  it('drops the display field where it is hidden', () => {
    const plain = byId(serve(project())).get('Street trees')!
    expect(plain['quac:display_field']).toBe('species')
    const hidden = byId(serve(project({ edit: flag('species', 'HideFromWfs') }))).get('Street trees')!
    expect(hidden['quac:display_field']).toBeUndefined()
  })

  it('drops the display expression where it uses a hidden field', () => {
    const expression = (xml: string) => xml.replace('<previewExpression>"species"</previewExpression>', '<previewExpression>"tree_id" || \' \' || "species"</previewExpression>')
    const plain = byId(serve(project({ edit: expression }))).get('Street trees')!
    expect(plain['quac:display_expression']).toBe('"tree_id" || \' \' || "species"')
    const hidden = byId(serve(project({ edit: (xml) => flag('species', 'HideFromWfs')(expression(xml)) }))).get('Street trees')!
    expect(hidden['quac:display_expression']).toBeUndefined()
  })

  it('drops the map tip where an expression in it uses a hidden field', () => {
    const tip = (template: string) => (xml: string) => xml.replace('<previewExpression>"species"</previewExpression>', `<previewExpression>"species"</previewExpression><mapTip enabled="1">${template}</mapTip>`)
    const plain = byId(serve(project({ edit: tip('Tree [% &quot;species&quot; %]') }))).get('Street trees')!
    expect(plain['quac:map_tip']).toBe('Tree [% "species" %]')
    const hidden = byId(serve(project({ edit: (xml) => flag('species', 'HideFromWfs')(tip('Tree [% &quot;species&quot; %]')(xml)) }))).get('Street trees')!
    expect(columnNames(hidden)).not.toContain('species')
    expect(hidden['quac:map_tip']).toBeUndefined()
  })

  it('keeps a map tip that names a hidden field only in the text around its expressions', () => {
    const tip = (xml: string) => xml.replace('<previewExpression>"species"</previewExpression>', '<previewExpression>"species"</previewExpression><mapTip enabled="1">species: unknown, planted [% &quot;planted&quot; %]</mapTip>')
    const hidden = byId(serve(project({ edit: (xml) => flag('species', 'HideFromWfs')(tip(xml)) }))).get('Street trees')!
    expect(hidden['quac:map_tip']).toBe('species: unknown, planted [% "planted" %]')
  })

  it('drops each expression that uses a hidden field, and keeps the rest', () => {
    const forms = '<constraints><constraint field="planted" constraints="4" notnull_strength="0" unique_strength="0" exp_strength="1"/></constraints>'
      + '<constraintExpressions><constraint field="planted" exp="&quot;species&quot; IS NOT NULL" desc=""/></constraintExpressions>'
      + '<defaults><default field="tree_id" expression="&quot;species&quot; || \'-1\'" applyOnUpdate="0"/><default field="planted" expression="now()" applyOnUpdate="0"/></defaults>'
    const withForms = (xml: string) => xml.replace('<aliases>\n        <alias field="tree_id"', `${forms}<aliases>\n        <alias field="tree_id"`)
    const columnsOf = (xml: string) => new Map(((byId(serve(xml)).get('Street trees')!['table:columns'] ?? []) as TableColumn[]).map((column) => [column.name, column]))

    const shown = columnsOf(project({ edit: withForms }))
    expect(shown.get('planted')!['quac:constraints']).toBeDefined()
    expect(shown.get('tree_id')!['quac:default']).toBeDefined()

    const hidden = columnsOf(project({ edit: (xml) => flag('species', 'HideFromWfs')(withForms(xml)) }))
    expect(hidden.get('planted')!['quac:constraints']).toBeUndefined()
    expect(hidden.get('tree_id')!['quac:default']).toBeUndefined()
    expect(hidden.get('planted')!['quac:default']).toEqual({ kind: 'now', on_update: false })
  })

  it('locks an edit for every feature where its lock\'s expression uses a hidden field', () => {
    const lock = '<customproperties><Option type="Map">'
      + '<Option type="bool" name="QFieldSync/is_attribute_editing_locked" value="false"/>'
      + '<Option type="bool" name="QFieldSync/is_attribute_editing_locked_expression_active" value="true"/>'
      + '<Option type="QString" name="QFieldSync/attribute_editing_locked_expression" value="&quot;species&quot; = \'oak\'"/>'
      + '</Option></customproperties>'
    const withLock = (xml: string) => xml.replace('<layername>Street trees</layername>', `<layername>Street trees</layername>${lock}`)
    expect(byId(serve(project({ edit: withLock }))).get('Street trees')!['quac:locks']).toEqual({ attributes: { expression: '"species" = \'oak\'' } })
    expect(byId(serve(project({ edit: (xml) => flag('species', 'HideFromWms')(withLock(xml)) }))).get('Street trees')!['quac:locks']).toEqual({ attributes: true })
  })

  describe('on a form', () => {
    /** A one-layer project published for WFS: `notes` is editable while `last_inspected` is empty, and `photo` is an attachment kept under a folder of the author's. */
    function formProject(lastInspectedFlags: string): string {
      const editable = '<field name="notes"><Option type="Map"><Option type="QString" value="" name="name"/><Option type="Map" name="properties">'
        + '<Option type="Map" name="dataDefinedEditable"><Option type="bool" value="true" name="active"/>'
        + '<Option type="QString" value="&quot;last_inspected&quot; IS NULL" name="expression"/><Option type="int" value="3" name="type"/></Option>'
        + '</Option><Option type="QString" value="collection" name="type"/></Option></field>'
      const attachment = '<editWidget type="ExternalResource"><config><Option type="Map">'
        + '<Option type="QString" value="C:\\Users\\author\\survey\\photos" name="DefaultRoot"/><Option type="int" value="1" name="RelativeStorage"/>'
        + '</Option></config></editWidget>'
      const fields = ['last_inspected', 'notes', 'photo']
      return '<?xml version="1.0" encoding="UTF-8"?><qgis version="3.44.8-Solothurn" projectname="Form">'
        + '<projectCrs><spatialrefsys><authid>EPSG:4326</authid></spatialrefsys></projectCrs>'
        + '<projectlayers><maplayer type="vector" geometry="Point"><id>assets_1</id><layername>Assets</layername>'
        + '<datasource>./assets.geojson</datasource><provider>ogr</provider><srs><spatialrefsys><authid>EPSG:4326</authid></spatialrefsys></srs>'
        + '<fieldConfiguration>'
        + `<field name="last_inspected" configurationFlags="${lastInspectedFlags}"><editWidget type="TextEdit"><config><Option/></config></editWidget></field>`
        + '<field name="notes" configurationFlags="NoFlag"><editWidget type="TextEdit"><config><Option/></config></editWidget></field>'
        + `<field name="photo" configurationFlags="NoFlag">${attachment}</field>`
        + '</fieldConfiguration><editorlayout>tablayout</editorlayout><attributeEditorForm>'
        + fields.map((name, index) => `<attributeEditorField index="${index}" name="${name}" showLabel="1"/>`).join('')
        + `</attributeEditorForm><dataDefinedFieldProperties>${editable}</dataDefinedFieldProperties>`
        + '</maplayer></projectlayers>'
        + '<layer-tree-group><layer-tree-layer id="assets_1" checked="Qt::Checked" name="Assets"/></layer-tree-group>'
        + `<properties>${values('WFSLayers', ['assets_1'])}<WFSTLayers>${values('Insert', ['assets_1'])}${values('Update', ['assets_1'])}${values('Delete', ['assets_1'])}</WFSTLayers></properties>`
        + '</qgis>'
    }

    function columnsOf(xml: string): Map<string, TableColumn> {
      return new Map(((byId(serve(xml)).get('Assets')!['table:columns'] ?? []) as TableColumn[]).map((column) => [column.name, column]))
    }

    it('makes a field read-only where the expression deciding when it is editable uses a hidden field', () => {
      const shown = columnsOf(formProject('NoFlag')).get('notes')!
      expect(shown['quac:editable_when']).toBe('"last_inspected" IS NULL')
      expect(shown['quac:editable']).toBeUndefined()

      const hidden = columnsOf(formProject('HideFromWfs')).get('notes')!
      expect(hidden['quac:editable_when']).toBeUndefined()
      expect(hidden['quac:editable']).toBe(false)
    })

    it('leaves out an attachment\'s default folder', () => {
      const photo = columnsOf(formProject('NoFlag')).get('photo')!
      expect(photo['quac:attachment']).toEqual({ relative_storage: 'project' })
      expect(JSON.stringify(serve(formProject('NoFlag')))).not.toContain('author')
    })
  })

  it('asks for EPSG:3857 where the project restricts no CRS, or where its restriction lists it', () => {
    const crsOf = (xml: string) => byId(serve(xml)).get('Street trees')!.links[0]!['quac:wms_crs']
    expect(crsOf(project())).toBe('EPSG:3857')
    expect(crsOf(project({ edit: (xml) => xml.replace('</properties>', `${values('WMSCrsList', ['EPSG:4326', 'EPSG:3857'])}</properties>`) }))).toBe('EPSG:3857')
  })

  it('asks for the first CRS the project restricts its WMS layers to where EPSG:3857 is not one', () => {
    const xml = project({ edit: (text) => text.replace('</properties>', `${values('WMSCrsList', ['EPSG:28350', 'EPSG:4326'])}</properties>`) })
    expect(byId(serve(xml)).get('Street trees')!.links[0]!['quac:wms_crs']).toBe('EPSG:28350')
  })

  it('refuses a server address holding a password, or not on the web', () => {
    const parsed = parseQgsXml(project())
    expect(() => generateServerStacCatalogue(parsed, { serverAddress: 'https://user:secret@qgis.example.com/ows' })).toThrow(/no user name, password/)
    expect(() => generateServerStacCatalogue(parsed, { serverAddress: 'https://qgis.example.com/ows?MAP=postgresql://user:secret@db/qgis' })).toThrow(/in its query either/)
    expect(() => generateServerStacCatalogue(parsed, { serverAddress: 'file:///projects/ows' })).toThrow(/http or https/)
  })

  it('lists the QUAC schema on the top-level Catalog', () => {
    expect(serve(project()).stac_extensions).toEqual([QUAC_SCHEMA_URL])
  })

  it('gives each column the type QGIS Server reports for its field, with its data type', () => {
    const fieldTypes = { [TREES_ID]: { tree_id: { type: 'qlonglong', typeName: 'Integer64' }, species: { type: 'QString', typeName: 'String' } } }
    const trees = byId(JSON.parse(JSON.stringify(generateServerStacCatalogue(parseQgsXml(project()), { serverAddress: SERVER, fieldTypes }))) as StacCatalog).get('Street trees')!
    const columns = trees['table:columns'] as TableColumn[]
    expect(columns.find((column) => column.name === 'tree_id')).toMatchObject({ type: 'long', data_type: 'int64' })
    expect(columns.find((column) => column.name === 'species')).toMatchObject({ type: 'string', data_type: 'other' })
    expect(columns.filter((column) => column.type !== undefined).map((column) => column.name).sort()).toEqual(['species', 'tree_id'])
  })

  it("describes a column by its data's comment where the project saves none of its own, and hides it behind a blank one", () => {
    const fieldTypes = {
      [TREES_ID]: {
        tree_id: { type: 'qlonglong', typeName: 'Integer64', comment: ' The tree register number ' },
        species: { type: 'QString', typeName: 'String', comment: 'From the data' },
        planted: { type: 'QDate', typeName: 'Date', comment: 'Also from the data' }
      }
    }
    const comments = '<customComments><customComment field="species" value="From the project"/><customComment field="planted" value=""/></customComments>'
    const xml = project({ edit: (text) => text.replace(`<id>${TREES_ID}</id>`, `<id>${TREES_ID}</id>${comments}`) })
    const trees = byId(JSON.parse(JSON.stringify(generateServerStacCatalogue(parseQgsXml(xml), { serverAddress: SERVER, fieldTypes }))) as StacCatalog).get('Street trees')!
    const description = (name: string) => (trees['table:columns'] as TableColumn[]).find((column) => column.name === name)?.description
    expect(description('tree_id')).toBe('The tree register number')
    expect(description('species')).toBe('From the project')
    expect(description('planted')).toBeUndefined()
  })

  it("serves the project's and each layer's quac_ variables, leaving out the same ones as the project file's catalogue", () => {
    const projectVariables = '<Variables><variableNames type="QStringList"><value>quac_site_name</value><value>site_code</value><value>quac_logo</value></variableNames>'
      + '<variableValues type="QStringList"><value>Riverside Park</value><value>RP-04</value><value>images/logo.svg</value></variableValues></Variables>'
    const layerVariables = '<customproperties><Option type="Map"><Option name="variableNames" type="StringList"><Option type="QString" value="quac_survey_team"/><Option type="QString" value="crew_code"/><Option type="QString" value="quac_icon"/></Option>'
      + '<Option name="variableValues" type="StringList"><Option type="QString" value="North crew"/><Option type="QString" value="NC-1"/><Option type="QString" value="tabler:tree"/></Option></Option></customproperties>'
    const xml = project({ edit: (text) => text.replace(`<id>${TREES_ID}</id>`, `<id>${TREES_ID}</id>${layerVariables}`).replace('<properties>', `<properties>${projectVariables}`) })
    const served = serve(xml)
    expect(served['quac:variables']).toEqual({ quac_site_name: 'Riverside Park' })
    expect(byId(served).get('Street trees')!['quac:variables']).toEqual({ quac_survey_team: 'North crew' })
    expect(JSON.stringify(served)).not.toMatch(/RP-04|NC-1/)
  })

  it("serves no variable of a layer it does not serve", () => {
    const layerVariables = '<customproperties><Option type="Map"><Option name="variableNames" type="StringList"><Option type="QString" value="quac_survey_team"/></Option>'
      + '<Option name="variableValues" type="StringList"><Option type="QString" value="North crew"/></Option></Option></customproperties>'
    const xml = project({ restricted: ['Street trees'], edit: (text) => text.replace(`<id>${TREES_ID}</id>`, `<id>${TREES_ID}</id>${layerVariables}`) })
    expect(byId(serve(xml)).has('Street trees')).toBe(false)
    expect(JSON.stringify(serve(xml))).not.toContain('North crew')
  })

  it('serves Hide Form on Add Feature as quac:form_on_add', () => {
    const xml = project({ edit: (text) => text.replace(`<id>${TREES_ID}</id>`, `<id>${TREES_ID}</id><featformsuppress>1</featformsuppress>`) })
    expect(byId(serve(xml)).get('Street trees')!['quac:form_on_add']).toBe('hide')
    expect(byId(serve(project())).get('Street trees')!).not.toHaveProperty('quac:form_on_add')
  })

  it("writes a field's comment and Label on top from the project, and nothing for a field hidden from WMS", () => {
    const settings = '<customComments><customComment field="species" value="Common name"/><customComment field="planted" value="Year planted"/></customComments>'
      + '<labelOnTop><field name="tree_id" labelOnTop="0"/><field name="species" labelOnTop="1"/><field name="planted" labelOnTop="1"/></labelOnTop>'
    const xml = project({ edit: (text) => flag('planted', 'HideFromWms')(text.replace(`<id>${TREES_ID}</id>`, `<id>${TREES_ID}</id>${settings}`)) })
    const served = serve(xml)
    const trees = byId(served).get('Street trees')!
    const columns = trees['table:columns'] as TableColumn[]
    expect(columns.find((column) => column.name === 'species')).toMatchObject({ description: 'Common name', 'quac:label_on_top': true })
    expect(columns.find((column) => column.name === 'tree_id')!['quac:label_on_top']).toBeUndefined()
    expect(columnNames(trees)).not.toContain('planted')
    expect(JSON.stringify(served)).not.toContain('Year planted')
  })

  it("writes each field's length, precision and filling by its data, and the layer's primary key, as QGIS gives them", () => {
    const fieldTypes = {
      [TREES_ID]: {
        tree_id: { type: 'qlonglong', typeName: 'Integer64', length: 10, precision: 0, filledByData: true, primaryKey: true },
        species: { type: 'QString', typeName: 'String', length: 50, precision: -1 },
        planted: { type: 'QDate', typeName: 'Date', length: 10 }
      }
    }
    const trees = byId(JSON.parse(JSON.stringify(generateServerStacCatalogue(parseQgsXml(project()), { serverAddress: SERVER, fieldTypes }))) as StacCatalog).get('Street trees')!
    const columns = new Map((trees['table:columns'] as TableColumn[]).map((column) => [column.name, column]))
    expect(columns.get('tree_id')).toMatchObject({ 'quac:length': 10, 'quac:filled_by_data': true })
    expect(columns.get('tree_id')).not.toHaveProperty('quac:precision')
    expect(columns.get('species')).toMatchObject({ 'quac:length': 50 })
    expect(columns.get('planted')).not.toHaveProperty('quac:length')
    expect(trees['table:primary_key']).toEqual(['tree_id'])
  })

  it("writes a primary key of several fields in the key's order, and in the columns' order where QGIS gives no places", () => {
    const keyOf = (tree_id: boolean | number, species: boolean | number) => {
      const fieldTypes = { [TREES_ID]: { tree_id: { type: 'qlonglong', typeName: 'Integer64', primaryKey: tree_id }, species: { type: 'QString', typeName: 'String', primaryKey: species } } }
      return byId(generateServerStacCatalogue(parseQgsXml(project()), { serverAddress: SERVER, fieldTypes })).get('Street trees')!['table:primary_key']
    }
    expect(keyOf(2, 1)).toEqual(['species', 'tree_id'])
    expect(keyOf(1, 2)).toEqual(['tree_id', 'species'])
    expect(keyOf(true, true)).toEqual(['tree_id', 'species'])
  })

  it('writes no primary key where a field of it is not among the columns', () => {
    const fieldTypes = { [TREES_ID]: { tree_id: { type: 'qlonglong', typeName: 'Integer64', primaryKey: true }, register: { type: 'QString', typeName: 'String', primaryKey: true } } }
    const trees = byId(JSON.parse(JSON.stringify(generateServerStacCatalogue(parseQgsXml(project()), { serverAddress: SERVER, fieldTypes }))) as StacCatalog).get('Street trees')!
    expect(trees).not.toHaveProperty('table:primary_key')
  })

  it('takes the box of a layer whose project saves none from QGIS Server, and covers only the served layers at the top', () => {
    const box = { xmin: 115.8, ymin: -32.0, xmax: 115.9, ymax: -31.9 }
    const away = { xmin: 0, ymin: 0, xmax: 1, ymax: 1 }
    const parsed = parseQgsXml(project({ restricted: ['Inspections'] }))
    const trees = parsed.layers.find((layer) => layer.id === TREES_ID)!
    const inspections = parsed.layers.find((layer) => layer.id === INSPECTIONS_ID)!
    trees.wgs84Extent = null
    inspections.wgs84Extent = away
    const served = JSON.parse(JSON.stringify(generateServerStacCatalogue(parsed, { serverAddress: SERVER, layerWgs84Extents: { [TREES_ID]: box } }))) as StacCatalog
    expect(byId(served).get('Street trees')!.extent.spatial.bbox).toEqual([[115.8, -32.0, 115.9, -31.9]])
    expect((served['extent'] as { spatial: { bbox: number[][] } }).spatial.bbox).toEqual([[115.8, -32.0, 115.9, -31.9]])
  })

  describe('describing layers', () => {
    const METADATA_TAB = '<resourceMetadata><abstract>From the Metadata tab.</abstract><keywords vocabulary="Keywords"><keyword>metadata keyword</keyword></keywords><license>Free to reuse with credit.</license></resourceMetadata>'
    const PROJECT_METADATA = '<projectMetadata><abstract>The project from its Metadata tab.</abstract><keywords vocabulary="Keywords"><keyword>project keyword</keyword></keywords></projectMetadata>'
    const SERVER_SETTINGS = '<abstract> Every street tree the council looks after. </abstract><keywordList><value>trees, urban forest</value><value> canopy </value><value>trees</value></keywordList>'

    /** The fixture with the Street trees layer's and the project's Metadata tabs filled in, and, where asked, their QGIS Server descriptions. */
    function described(withServer: boolean): string {
      return project({
        edit: (xml) => xml
          .replace('<layername>Street trees</layername>', `<layername>Street trees</layername>${METADATA_TAB}${withServer ? SERVER_SETTINGS : ''}`)
          .replace('</qgis>', `${PROJECT_METADATA}</qgis>`)
          .replace('<properties>', withServer ? '<properties><WMSServiceAbstract type="QString">The project as the council serves it.</WMSServiceAbstract>' : '<properties>')
      })
    }

    it('describes a layer and the Catalog from their QGIS Server settings, not their Metadata tabs, and gives no licence', () => {
      const served = serve(described(true))
      const trees = byId(served).get('Street trees')!
      expect(served.description).toBe('The project as the council serves it.')
      expect(trees.description).toBe('Every street tree the council looks after.')
      expect(trees.keywords).toEqual(['trees', 'urban forest', 'canopy'])
      expect(trees.license).toBe('other')
      expect(trees['quac:license_text']).toBeUndefined()
      expect(byId(served).get('Inspections')!.keywords).toBeUndefined()
    })

    it('gives the description a layer or project with no QGIS Server abstract takes, and no keywords', () => {
      const served = serve(described(false))
      const trees = byId(served).get('Street trees')!
      expect(served.description).toBe('STAC catalogue generated from QGIS project "Street trees".')
      expect(trees.description).toBe('Layer "Street trees" from the QGIS project.')
      expect(trees.keywords).toBeUndefined()
      expect(trees.license).toBe('other')
      expect(trees['quac:license_text']).toBeUndefined()
    })

    it("leaves the project file's catalogue reading the Metadata tabs", () => {
      const catalogue = generateStacCatalogue(parseQgsXml(described(true)), [])
      const trees = collectCatalogueCollections(catalogue).find((collection) => collection.id === TREES_ID)!
      expect(catalogue.description).toBe('The project from its Metadata tab.')
      expect(trees.description).toBe('From the Metadata tab.')
      expect(trees.keywords).toEqual(['metadata keyword'])
      expect(trees['quac:license_text']).toBe('Free to reuse with credit.')
    })
  })

  it.each(serverAddresses.cases)('names $address in a WMS link as $wms', ({ address, wms }) => {
    expect(serverWmsEndpoint(address)).toBe(wms)
  })
})

describe('a served form\'s relation editor', () => {
  const itemTypes = (xml: string) => (byId(serve(xml)).get('Trees')?.['quac:form_items'] as Array<{ type: string }> | undefined)?.map((item) => item.type)
  const hideInChild = (flags: string) => {
    const at = relationEditorXml.lastIndexOf('<field configurationFlags="NoFlag" name="tree_id"/>')
    return relationEditorXml.slice(0, at) + `<field configurationFlags="${flags}" name="tree_id"/>` + relationEditorXml.slice(at + '<field configurationFlags="NoFlag" name="tree_id"/>'.length)
  }

  it('stays with its relation, and goes where the relation joins on a field the child hides or the child is not served', () => {
    expect(itemTypes(relationEditorXml)).toEqual(['action', 'relation'])
    expect(itemTypes(hideInChild('HideFromWfs'))).toEqual(['action'])
    const restricted = relationEditorXml.replace('</qgis>', '<properties><WMSRestrictedLayers type="QStringList"><value>Inspections</value></WMSRestrictedLayers></properties></qgis>')
    expect(itemTypes(restricted)).toEqual(['action'])
  })

  it('leaves out a link filter that names a field the child hides, listing it in the item\'s rules_left_out', () => {
    const relationItem = (xml: string) => (byId(serve(xml)).get('Trees')?.['quac:form_items'] as Array<Record<string, unknown>>).find((item) => item.type === 'relation')
    expect(relationItem(relationEditorXml)).toMatchObject({ link_filter: '"inspected_on" IS NULL' })
    expect(relationItem(relationEditorXml)).not.toHaveProperty('rules_left_out')
    const hidden = relationEditorXml.replace('<field configurationFlags="NoFlag" name="inspected_on"/>', '<field configurationFlags="HideFromWms" name="inspected_on"/>')
    const served = relationItem(hidden)!
    expect(served).not.toHaveProperty('link_filter')
    expect(served.rules_left_out).toEqual([{ rule: 'link_filter' }])
    expect(served).toMatchObject({ relation: 'tree_inspections', form_on_add: 'hide', buttons: ['AddChildFeature', 'DeleteChildFeature', 'ZoomToChildFeature'] })
  })
})
