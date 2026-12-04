import { collectLayerVisibility } from './collectLayerVisibility.ts'
import { parseBrandColour } from './parseBrandColour.ts'
import { parseMapExtent } from './parseExtent.ts'
import { parseMetadataContacts, parseMetadataKeywords, parseMetadataLinks, parseProjectLayers } from './parseLayers.ts'
import { parseLegendTree } from './parseLegendTree.ts'
import { parseProjectMeasurement } from './parseMeasurement.ts'
import { parseMerginFilters } from './parseMergin.ts'
import { parsePrintLayouts } from './parsePrintLayouts.ts'
import { parseProjectVariables } from './parseProjectVariables.ts'
import { parseInitialActiveLayerId, parseWfsTransactionLayers } from './parseQfieldSync.ts'
import { parseProjectRelations } from './parseRelations.ts'
import { crossLayerNotes } from './projectNotes.ts'
import { propertyBool, propertyChild, readPropertyBlock } from './projectProperties.ts'
import { parseWmsCrsList, parseWmsPublishing, parseWmsServiceAbstract } from './parseWmsPublishing.ts'
import { devLog } from '../util/devLog.ts'

import type { ParseOptions } from './parseLayers.ts'
import type { PresetFilter, ProjectMetadata, ProjectNote, QgsProject } from '../model/QgsProject.ts'

/**
 * Top-level orchestrator: reads a .qgs XML string and returns a typed
 * QgsProject.
 *
 * Parsing strategy:
 *   1. DOMParser → DOM tree (jsdom in tests, real DOM in browser).
 *   2. Locate the root <qgis> element.
 *   3. Each sub-parser handles one concern and isolates its own failures —
 *      a malformed legend tree shouldn't take down the layer list, etc.
 *
 * Throws only when `XMLSerializer` is missing, or the XML itself is
 * unparseable or has no <qgis> root.
 * Sub-parser failures yield empty / null fields rather than exceptions.
 *
 * `options` say what the caller's reader of the catalogue can answer
 * (`ParseOptions`).
 */
export function parseQgsXml(xmlText: string, options: ParseOptions = {}): QgsProject {
  // Each layer keeps its own XML through `XMLSerializer`. Without one, every
  // layer would fail on its own and be skipped, leaving a project with no
  // layers and no error.
  if (typeof XMLSerializer === 'undefined') {
    throw new Error('parseQgsXml needs XMLSerializer as well as DOMParser. A browser provides both; in Node, supply both from one library, such as jsdom.')
  }
  const parser = new DOMParser()
  const doc = parser.parseFromString(xmlText, 'text/xml')

  // DOMParser surfaces XML errors as a <parsererror> node in the document.
  const parserError = doc.querySelector('parsererror')
  if (parserError) {
    throw new Error(`Failed to parse QGS XML: ${parserError.textContent?.slice(0, 200) ?? 'unknown error'}`)
  }

  const qgisRoot = doc.documentElement
  if (!qgisRoot || qgisRoot.tagName !== 'qgis') {
    throw new Error(`Expected <qgis> root element, got <${qgisRoot?.tagName ?? 'nothing'}>`)
  }

  const qgisVersion = qgisRoot.getAttribute('version') || null
  const title = qgisRoot.querySelector(':scope > title')?.textContent?.trim() ?? ''
  const projectCrs = readProjectCrs(qgisRoot)

  const mapExtent = parseMapExtent(qgisRoot, projectCrs)
  const notes: ProjectNote[] = []
  const rawLayers = parseProjectLayers(qgisRoot, notes, options)
  const layerTree = parseLegendTree(qgisRoot)
  const relations = parseProjectRelations(qgisRoot)
  const textFilters: PresetFilter[] = []
  const merginFilters = parseMerginFilters(qgisRoot, textFilters)
  notes.push(...crossLayerNotes(rawLayers, relations, merginFilters, textFilters))

  // Visibility flows from the layer tree (where checked state is stored), not
  // from the maplayer itself. Walk the tree once, build a layerId →
  // effective visibility map, and apply it to each LayerEntry.
  const visibilityByLayerId = collectLayerVisibility(layerTree)
  const layers = rawLayers.map((layer) => ({
    ...layer,
    isVisible: visibilityByLayerId.get(layer.id) ?? true
  }))

  devLog('qgs/parseQgsXml', 'parsed project', {
    qgisVersion,
    title,
    projectCrs,
    layerCount: layers.length,
    relationCount: relations.length,
    noteCount: notes.length
  })

  return {
    qgisVersion,
    title,
    projectCrs,
    mapExtent,
    layers,
    layerTree,
    relations,
    metadata: parseProjectMetadata(qgisRoot),
    measurement: parseProjectMeasurement(qgisRoot),
    brandColour: parseBrandColour(qgisRoot),
    variables: parseProjectVariables(qgisRoot),
    initialActiveLayerId: parseInitialActiveLayerId(qgisRoot),
    wfsTransactionLayers: parseWfsTransactionLayers(qgisRoot),
    wmsPublishing: parseWmsPublishing(qgisRoot),
    wmsCrsList: parseWmsCrsList(qgisRoot),
    wmsServiceAbstract: parseWmsServiceAbstract(qgisRoot),
    merginFilters,
    notes,
    printLayouts: parsePrintLayouts(qgisRoot),
    rawXml: xmlText
  }
}

function readProjectCrs(qgisRoot: Element): string | null {
  // <qgis><projectCrs><spatialrefsys><authid>EPSG:4326</authid>
  return (
    qgisRoot.querySelector('projectCrs spatialrefsys authid')?.textContent?.trim() || null
  )
}

/**
 * Reads `<qgis><projectMetadata>` — separate from `<qgis><title>`, which
 * `parseQgsXml` reads directly above. QGIS's Project Properties > Metadata
 * dialog writes the element on every project, empty fields and all
 * (`src/tests/fixtures/qgis/simple-styles/sample.qgs`, `src/tests/fixtures/qgis/graffiti/graffiti.qgs`,
 * read 2026-08-12), so an absent element reads the same as one with nothing
 * filled in.
 */
function parseProjectMetadata(qgisRoot: Element): ProjectMetadata {
  const block = qgisRoot.querySelector(':scope > projectMetadata')
  const abstractText = block?.querySelector(':scope > abstract')?.textContent?.trim()
  const authorText = block?.querySelector(':scope > author')?.textContent?.trim()
  return {
    abstract: abstractText && abstractText.length > 0 ? abstractText : null,
    author: authorText && authorText.length > 0 ? authorText : null,
    keywords: block ? parseMetadataKeywords(block) : [],
    contacts: block ? parseMetadataContacts(block) : [],
    links: block ? parseMetadataLinks(block) : [],
    publishAuthor: parsePublishAuthor(qgisRoot)
  }
}

/**
 * Whether the project asks for its author to be named as the producer of its
 * layers: the tickbox on the QUAC page of Project Properties, which the QUAC
 * plugin for QGIS saves as `<properties><quac><catalogue><publish_author>`.
 * False where the project saves none.
 */
function parsePublishAuthor(qgisRoot: Element): boolean {
  const catalogue = readPropertyBlock(qgisRoot, 'quac')
  const settings = catalogue ? propertyChild(catalogue, 'catalogue') : null
  return settings ? propertyBool(settings, 'publish_author') : false
}

