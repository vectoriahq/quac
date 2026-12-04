import { isQgisPlaceholderDescription } from './stacCatalogue.ts'

/**
 * The descriptions the producers write where a source gives none, since STAC
 * requires one, and `isGeneratedDescription`, which tells them apart from a
 * source's own. The producers other than `generateStacCatalogue` take their
 * sentences from the functions and constants here, and the check's patterns
 * are built from the same ones. `generateStacCatalogue` writes the QGIS
 * project's: its layer and group sentences are `qgisPlaceholderDescription`'s,
 * which `isQgisPlaceholderDescription` recognises, and its Catalog's sentence
 * is matched by a pattern below.
 */

/** The Catalog of a QGIS Server's WMS GetProjectSettings, by the project's title. */
export function wmsCatalogueDescription(title: string): string {
  return title
    ? `STAC catalogue generated from QGIS Server WMS GetProjectSettings for "${title}".`
    : 'STAC catalogue generated from a QGIS Server WMS GetProjectSettings response.'
}

/** A layer or group of a QGIS Server's WMS GetProjectSettings. */
export function wmsLayerDescription(kind: 'layer' | 'group', name: string): string {
  return `${kind === 'group' ? 'Layer group' : 'Layer'} "${name}" from the QGIS Server project.`
}

/** The Catalog of a WFS GetCapabilities response, by the service's title. */
export function wfsCatalogueDescription(title: string): string {
  return title
    ? `STAC catalogue generated from the WFS GetCapabilities response for "${title}".`
    : 'STAC catalogue generated from a WFS GetCapabilities response.'
}

/** The Catalog of an OGC API - Features collections document, by the service's title. */
export function ogcFeaturesCatalogueDescription(title: string): string {
  return title
    ? `STAC catalogue generated from the OGC API - Features service "${title}".`
    : 'STAC catalogue generated from an OGC API - Features collections document.'
}

/** A WFS feature type or an OGC API - Features collection. */
export function mapServerLayerDescription(title: string): string {
  return `Layer "${title}" from a map server.`
}

/** The Catalog of an ArcGIS Online item, by its type, such as `Web Map`, and its title. */
export function arcgisCatalogueDescription(itemType: string, title: string): string {
  return `STAC catalogue generated from the ArcGIS Online ${itemType} "${title}".`
}

/** A layer or group of an ArcGIS Online map. */
export function arcgisLayerDescription(kind: 'layer' | 'group', title: string): string {
  return `${kind === 'group' ? 'Group' : 'Layer'} "${title}" of an ArcGIS Online map.`
}

/** The Catalog of a cloud folder's data files. */
export const FOLDER_CATALOGUE_DESCRIPTION = 'Layers published from a cloud folder.'

/**
 * The description of a Collection made from one data file, which says nothing
 * of itself: `Layer from roads.geojson.`. The folder's files and a single
 * dropped or linked file share it.
 */
export function fileLayerDescription(fileName: string): string {
  return `Layer from ${fileName}.`
}

/** The Catalog `normalizeExternalStacCatalogue` wraps round a Collection at an endpoint's root. */
export const SYNTHETIC_CATALOG_DESCRIPTION = 'Synthetic Catalog wrapping the Collection at the endpoint root.'

// Stands for a name in a sentence while its pattern is built.
const NAME = '\u0000'

/** A sentence's pattern, any text standing where it holds `NAME`. */
function sentencePattern(sentence: string): RegExp {
  const parts = sentence.split(NAME).map((part) => part.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'))
  return new RegExp(`^${parts.join('[\\s\\S]*')}$`)
}

const GENERATED_DESCRIPTIONS: RegExp[] = [
  // The QGIS project Catalog's, which `generateStacCatalogue` writes where the project has no abstract.
  /^STAC catalogue generated from QGIS project "[\s\S]*"\.$/,
  /^STAC catalogue generated from a QGIS project\.$/,
  ...[
    wmsCatalogueDescription(NAME),
    wmsCatalogueDescription(''),
    wmsLayerDescription('layer', NAME),
    wmsLayerDescription('group', NAME),
    wfsCatalogueDescription(NAME),
    wfsCatalogueDescription(''),
    ogcFeaturesCatalogueDescription(NAME),
    ogcFeaturesCatalogueDescription(''),
    mapServerLayerDescription(NAME),
    arcgisCatalogueDescription(NAME, NAME),
    arcgisLayerDescription('layer', NAME),
    arcgisLayerDescription('group', NAME),
    FOLDER_CATALOGUE_DESCRIPTION,
    fileLayerDescription(NAME),
    SYNTHETIC_CATALOG_DESCRIPTION
  ].map(sentencePattern)
]

/**
 * Whether a description is one a producer of this package writes where its
 * source gives none, for any source: whatever `isQgisPlaceholderDescription`
 * recognises, and every sentence above.
 */
export function isGeneratedDescription(description: string | undefined): boolean {
  if (description === undefined) return false
  return isQgisPlaceholderDescription(description) || GENERATED_DESCRIPTIONS.some((pattern) => pattern.test(description))
}
