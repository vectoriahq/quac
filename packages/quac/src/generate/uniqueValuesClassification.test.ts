import '../tests/xmlParser.ts'

import { describe, expect, it } from 'vitest'

import { readCollectionFieldEditRules } from './normalizedProject.ts'
import { generateStacCatalogue } from './stacCatalogue.ts'
import { parseQgsXml } from '../parse/parseQgsXml.ts'

import type { QgsProject } from '../model/QgsProject.ts'
import type { StacCollection, TableColumn } from '../model/Stac.ts'

/**
 * QGIS's Unique Values and Classification widgets, through to
 * `quac:unique_values` and `quac:values` on the field's `table:columns` entry
 * and back out again. The Unique Values config is written from
 * `QgsUniqueValuesConfigDlg::config`; the `<category>` shapes are the ones
 * `QgsCategorizedSymbolRenderer::save` writes (`qgis/QGIS@master`, read
 * 2026-12-08), the first two as `packages/quac/src/tests/fixtures/qgis/graffiti/graffiti.qgs`
 * holds them.
 */

function uniqueValues(name: string, editable: string | null): string {
  const config = editable === null ? '<Option/>' : `<Option type="Map"><Option type="bool" value="${editable}" name="Editable"/></Option>`
  return `<field name="${name}" configurationFlags="NoFlag"><editWidget type="UniqueValues"><config>${config}</config></editWidget></field>`
}

const CLASSIFICATION = '<field name="priority" configurationFlags="NoFlag"><editWidget type="Classification"><config><Option/></config></editWidget></field>'

function renderer(type: string, categories: string): string {
  return `<renderer-v2 type="${type}" attr="kind" forceraster="0" symbollevels="0" enableorderby="0"><categories>${categories}</categories><symbols/></renderer-v2>`
}

const CATEGORIES = [
  '<category uuid="{1}" label="Urgent (Offensive)" render="true" value="Urgent (Offensive)" type="string" symbol="0"/>',
  '<category uuid="{2}" label="" render="true" value="Routine" type="string" symbol="1"/>',
  '<category uuid="{3}" label="Two kinds" render="true" symbol="2"><val value="a" type="string"/><val value="b" type="string"/></category>',
  '<category uuid="{4}" label="Other" render="false" value="NULL" type="NULL" symbol="3"/>',
  '<category uuid="{5}" label="" render="true" value="" type="string" symbol="4"/>'
].join('')

function projectFor(fieldsXml: string, styleXml = ''): QgsProject {
  return parseQgsXml(
    '<?xml version="1.0" encoding="UTF-8"?>'
    + '<qgis version="3.44.8-Solothurn" projectname="Widgets">'
    + '<projectCrs><spatialrefsys><authid>EPSG:4326</authid></spatialrefsys></projectCrs>'
    + '<projectlayers><maplayer type="vector" geometry="Point">'
    + '<id>assets_1</id><layername>Assets</layername>'
    + '<datasource>./assets.geojson</datasource><provider>ogr</provider>'
    + '<srs><spatialrefsys><authid>EPSG:4326</authid></spatialrefsys></srs>'
    + styleXml
    + `<fieldConfiguration>${fieldsXml}</fieldConfiguration>`
    + '</maplayer></projectlayers>'
    + '<layer-tree-group><layer-tree-layer id="assets_1" checked="Qt::Checked" name="Assets"/></layer-tree-group>'
    + '</qgis>'
  )
}

function collectionFor(fieldsXml: string, styleXml = ''): StacCollection {
  return generateStacCatalogue(projectFor(fieldsXml, styleXml)).collections![0]!
}

function column(collection: StacCollection, name: string): TableColumn | undefined {
  return (collection['table:columns'] as TableColumn[]).find((entry) => entry.name === name)
}

describe('a Unique Values widget', () => {
  it('writes {} for a fixed list and editable for Editable, and reads both back', () => {
    const collection = collectionFor(uniqueValues('species', 'false') + uniqueValues('surveyor', 'true') + uniqueValues('site', null))
    expect(column(collection, 'species')?.['quac:unique_values']).toEqual({})
    expect(column(collection, 'surveyor')?.['quac:unique_values']).toEqual({ editable: true })
    expect(column(collection, 'site')?.['quac:unique_values']).toEqual({})
    const rules = readCollectionFieldEditRules(collection)
    expect(rules.species?.uniqueValues).toEqual({ editable: false })
    expect(rules.surveyor?.uniqueValues).toEqual({ editable: true })
  })

  it('is not left out', () => {
    expect(projectFor(uniqueValues('species', 'true')).notes).toEqual([])
  })
})

describe('a Classification widget', () => {
  it('lists the active style\'s categories as QGIS does: the label or the value, blank for "all other values" and a category of several values', () => {
    const collection = collectionFor(CLASSIFICATION, renderer('categorizedSymbol', CATEGORIES))
    expect(column(collection, 'priority')?.['quac:values']).toEqual([
      { value: 'Urgent (Offensive)', label: 'Urgent (Offensive)' },
      { value: 'Routine', label: 'Routine' },
      { value: '', label: 'Two kinds' },
      { value: '', label: 'Other' }
    ])
    expect(column(collection, 'priority')?.['quac:rules_left_out']).toBeUndefined()
  })

  it('reads the active style, not another saved one', () => {
    const styles = '<map-layer-style-manager current="Plain">'
      + `<map-layer-style name="By kind"><qgis>${renderer('categorizedSymbol', CATEGORIES)}</qgis></map-layer-style>`
      + '<map-layer-style name="Plain"/></map-layer-style-manager>'
      + renderer('singleSymbol', '')
    const project = projectFor(CLASSIFICATION, styles)
    expect(project.layers[0]!.fieldValueMaps.priority).toBeUndefined()
    expect(project.notes).toEqual([{ layerId: 'assets_1', layerName: 'Assets', field: 'priority', reason: 'widget', text: 'Classification' }])
  })

  it('writes nothing and is left out where the active style is not Categorized, or lists no category', () => {
    for (const style of [renderer('graduatedSymbol', CATEGORIES), renderer('categorizedSymbol', ''), '']) {
      const collection = collectionFor(CLASSIFICATION, style)
      expect(column(collection, 'priority')?.['quac:values']).toBeUndefined()
      expect(column(collection, 'priority')?.['quac:rules_left_out']).toEqual([{ rule: 'widget', text: 'Classification' }])
    }
  })
})
