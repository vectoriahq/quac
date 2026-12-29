import { arcgisQueryAsset } from './arcgisStacCatalogue.ts'
import {
  QUAC_BRAND_COLOR_FIELD,
  QUAC_THEME_FIELD,
  QUAC_MEASUREMENT_FIELD,
  QUAC_LOGO_LEFT_OUT_FIELD,
  QUAC_PRINT_LAYOUTS_FIELD,
  QUAC_VARIABLE_PREFIX,
  QUAC_VARIABLES_FIELD,
  slugify,
  generateStacFromNormalized,
  unionBboxes,
  withFieldSize,
  withSelfLink
} from './normalizedProject.ts'
import { wfsGetFeatureAsset } from './wfsStacCatalogue.ts'
import { mapQtTypeToStacTableType } from './wmsStacCatalogue.ts'
import { delimitedTextField, QUAC_DELIMITED_TEXT } from '../model/delimitedText.ts'
import { featureFilterField, QUAC_FEATURE_FILTER } from '../model/featureFilter.ts'
import { readDataAsset } from '../model/stacAssetRoles.ts'
import { decodeAssetPath, encodeAssetPath } from '../model/stacHref.ts'
import { PROJ_CODE } from '../model/stacProjection.ts'
import { DEFAULT_STYLE_ROLE, styleAssetKey } from '../model/stacStyles.ts'
import { buildWmsLink, WEB_MAP_LINKS_EXTENSION } from '../model/stacWms.ts'
import { buildWmtsLink } from '../model/stacWmts.ts'
import { buildXyzLink } from '../model/stacXyz.ts'
import { brandColorOf } from '../parse/parseBrandColour.ts'
import { safeName } from './splitCatalogue.ts'
import { findGeometrySiblings, readSiblingShapes, siblingCollectionId } from '../parse/geometrySiblings.ts'
import { findRelationReferenceRelation, findValueRelationLookup, isFilterInProject, isRelationInProject } from '../parse/projectNotes.ts'
import { CSV_MEDIA_TYPE, declaredMediaTypeForFile, isLayerFileOfFormat, PROJECT_DATA_ROLES, QML_STYLE_MEDIA_TYPE } from '../util/catalogueFileFormats.ts'
import { nameRecord } from '../util/nameRecord.ts'
import { stacLicense } from '../util/stacLicense.ts'

import type { CollectionFilter, CollectionRelation, LogoLeftOut, LogoLeftOutReason, NormalizedLayer, NormalizedNode, NormalizedProject, QgisServerNames } from './normalizedProject.ts'
import type { FieldControl } from '../model/fieldControl.ts'
import type { BoundingBox, EditLock, FieldAttachment, FieldConstraintExpression, FieldDefaultValue, FieldEditRule, FieldRelationReference, FieldRuleLeftOut, FieldValueMapEntry, FieldValueRelation, FileDataSource, FormLayoutItem, LayerAction, LayerContact, LayerEntry, LayerFormLayout, LayerGroup, LayerLocks, LayerStyle, LayerTreeNode, LockedEdit, PresetFilter, ProjectMeasurement, QgsProject, QgsRelation, ServerHiddenFields, VirtualField, WfsTransactionLayers, WmsPublishing, LayerGeometryOptions } from '../model/QgsProject.ts'
import type { StacAsset, StacCatalog, StacCollection, StacLink, StacProvider, TableColumn, TableColumnAttachment, TableColumnConstraints, TableColumnDefault, TableColumnRuleLeftOut, TableColumnRelationReference, TableColumnServerService, TableColumnType, TableColumnValueRelation, CollectionGeometryOptions } from '../model/Stac.ts'
import type { FeatureCollection } from 'geojson'

/**
 * Inputs to the STAC generator: per-layer optional GeoJSON FeatureCollection
 * (used to derive `table:columns` from real properties when available).
 */
export interface StacCompanionData {
  /** Layer id matching QgsProject.LayerEntry.id. */
  layerId: string
  /** GeoJSON FeatureCollection if loaded; null for unmatched/WFS layers. */
  geojson: FeatureCollection | null
}

/**
 * Generates a STAC Catalog tree from a parsed QgsProject.
 *
 * Mapping:
 *   QgsProject               → top-level Catalog
 *   QgsProject.layerTree     → nested Catalogs (groups) + Collection links
 *   LayerEntry               → Collection
 *   LayerEntry.dataSource    → Asset within the Collection
 *   GeoJSON properties       → table:columns extension on the Collection
 *
 * Pure function — no side effects, no I/O. Companion GeoJSONs are passed
 * in by the caller; if absent for a given layer, the Collection is still
 * emitted but `table:columns` is omitted.
 *
 * This is a thin wrapper: `qgsProjectToNormalized` resolves the QGS-specific
 * wording, assets and columns into the shared `NormalizedProject`, and
 * `generateStacFromNormalized` (see normalizedProject.ts) builds the catalogue.
 *
 * A layer or group the project leaves out of WMS (**Exclude layers**) is left
 * out, as `generateServerStacCatalogue` leaves it out: the catalogue is built
 * as if the project did not hold it, so a relation, Value Relation, filter or
 * initial active layer naming it is dropped too (`wmsExcludedLayerIds`).
 */
export function generateStacCatalogue(
  project: QgsProject,
  companions: StacCompanionData[] = [],
  options: StacCatalogueOptions = {}
): StacCatalog {
  return buildProjectCatalogue(project, companions, options, null)
}

/** What `generateStacCatalogue` and `generateCatalogueFiles` take beyond the project. */
export interface StacCatalogueOptions {
  selfHref?: string
  projectPath?: string
  projectFileName?: string
  initialView?: BoundingBox | null
  layerWgs84Extents?: Map<string, BoundingBox>
}

/** A file a catalogue carries beside its documents, such as a layer's style. */
export interface CatalogueFile {
  /**
   * Where the file goes, relative to the top-level document's folder: names
   * joined by `/`, not escaped, each safe as a file name on any system. The
   * catalogue's href for it is this path, escaped, after `./`.
   */
  path: string
  mediaType: string
  text: string
}

/**
 * A QGIS project's catalogue with the files it carries: the twin of
 * `generateStacCatalogue`, built by the same code, which gives each layer's
 * styles as files of the catalogue's own rather than as addresses into the
 * project file. Each style is a QGIS style document (`.qml`,
 * `LayerStyle.styleDocument`) in `<filesFolder>/styles/<Collection>/`, named
 * after the style, and for a Collection made from QGIS's per-shape layers,
 * after the style and the shape. A folder name is made safe as
 * `splitCatalogue` makes one. `filesFolder`, empty by default, is where a
 * caller writing the catalogue as separate documents puts its other documents,
 * `splitCatalogue`'s `childrenFolder`, so the files sit with them.
 */
export function generateCatalogueFiles(
  project: QgsProject,
  companions: StacCompanionData[] = [],
  options: StacCatalogueOptions & { filesFolder?: string } = {}
): { catalogue: StacCatalog, files: CatalogueFile[] } {
  let folder = options.filesFolder ?? ''
  while (folder.endsWith('/')) folder = folder.slice(0, -1)
  const styleFiles: StyleFiles = { folder: folder ? `${folder}/` : '', files: [], taken: new Set() }
  const catalogue = buildProjectCatalogue(project, companions, options, styleFiles)
  return { catalogue, files: styleFiles.files }
}

/** The style files `generateCatalogueFiles` writes, and the paths they have taken, in lower case. */
interface StyleFiles {
  folder: string
  files: CatalogueFile[]
  taken: Set<string>
}

/** `generateStacCatalogue`, writing each style as a file into `styleFiles` where it is given. */
function buildProjectCatalogue(
  project: QgsProject,
  companions: StacCompanionData[],
  options: StacCatalogueOptions,
  styleFiles: StyleFiles | null
): StacCatalog {
  // `selfHref` is the folder the project was published from, for a project
  // loaded out of cloud storage. A dragged-in project has no address to record.
  //
  // `projectPath` is the project document's own path inside that folder, which
  // the layers' style assets address into — a path, not an href, so the
  // generator is the one place that escapes it. A caller that doesn't know
  // where the project file sits leaves it off, and the style assets fall back
  // to a bare fragment — see `buildStyleAssets` — which only a reader already
  // holding the project can follow. A catalogue to be published or saved apart
  // from the project needs both `selfHref` and `projectPath`.
  //
  // `projectFileName` is the project file's name for each layer's `via` link
  // alone, where the caller knows it but leaves `projectPath` off, as the drop
  // route does. `projectPath` gives the link where it is set.
  //
  // `initialView` is the project's saved map canvas extent **already in
  // WGS84**, which is what `quac:initial_view` publishes. The canvas has
  // its own CRS and this package holds no reprojection — it must not import
  // OpenLayers or proj4 (see `packages/quac/src/index.ts`) — so the caller converts and
  // passes the result, or leaves it off.
  //
  // `layerWgs84Extents` is the same conversion, per layer, for a layer whose
  // `<wgs84extent>` QGIS didn't write: `layer.extent` is in the layer's own
  // CRS, and this package cannot reproject it for the same reason it cannot
  // reproject the canvas. `resolveLayerWgs84Extents` in the same file builds
  // this map; a layer left out of it (or a caller that leaves the option off
  // entirely) has no box of its own.
  return withSelfLink(
    generateStacFromNormalized(qgsProjectToNormalized(
      withoutWmsExcludedLayers(project),
      companions,
      options.projectPath,
      options.projectPath ?? options.projectFileName,
      options.initialView ?? null,
      options.layerWgs84Extents,
      styleFiles
    )),
    options.selfHref
  )
}

/**
 * The key a style asset takes for the field its renderer classifies by, when
 * that renderer is a categorised one. The project author's declaration.
 */
export const QUAC_CATEGORISED_FIELD = 'quac:categorised_field'

/**
 * The key a data asset takes for the shapes of feature its Collection holds,
 * from QGIS file sources' `|geometrytype=`: a list of `Point`, `LineString` and
 * `Polygon`, a `Multi*` geometry counting as its single-part shape.
 */
export const QUAC_GEOMETRY_FILTER = 'quac:geometry_filter'

type GeometryFilterShape = NonNullable<FileDataSource['geometryTypeFilter']>

/**
 * The shapes a Collection's data asset keeps, or null where it names none, or
 * names anything this does not read, so a data file is read whole.
 */
export function readCollectionGeometryFilter(collection: StacCollection): GeometryFilterShape[] | null {
  const value: unknown = readDataAsset(collection)?.[QUAC_GEOMETRY_FILTER]
  if (!Array.isArray(value) || value.length === 0) return null
  const isShape = (entry: unknown): entry is GeometryFilterShape => entry === 'Point' || entry === 'LineString' || entry === 'Polygon'
  return value.every(isShape) ? value : null
}

/**
 * The key a data asset takes for the table of a GeoPackage its Collection
 * reads, from a QGIS file source's `|layername=`.
 */
export const QUAC_LAYER_NAME = 'quac:layer_name'

/** The table a Collection's data asset names, or null where it names none. */
export function readCollectionLayerName(collection: StacCollection): string | null {
  const value: unknown = readDataAsset(collection)?.[QUAC_LAYER_NAME]
  return typeof value === 'string' && value.trim() !== '' ? value : null
}

/** Projects a parsed QgsProject into the source-agnostic normalized model. */
function qgsProjectToNormalized(
  project: QgsProject,
  companions: StacCompanionData[],
  projectPath: string | undefined,
  projectFileName: string | undefined,
  initialView: BoundingBox | null,
  layerWgs84Extents: Map<string, BoundingBox> | undefined,
  styleFiles: StyleFiles | null
): NormalizedProject {
  const companionByLayerId = new Map<string, FeatureCollection>()
  for (const c of companions) {
    if (c.geojson) companionByLayerId.set(c.layerId, c.geojson)
  }

  const layersById = new Map<string, LayerEntry>()
  for (const layer of project.layers) layersById.set(layer.id, layer)

  // Layers QGIS split out of one file by shape are one Collection, under the
  // first sibling's id, so whatever names a later sibling names that Collection.
  const siblingsById = findGeometrySiblings(project)
  const collectionIdOf = (layerId: string) => siblingCollectionId(siblingsById, layerId)

  const context: LayerContext = {
    companionByLayerId,
    projectPath,
    projectFileName,
    layerWgs84Extents,
    styleFiles,
    relationsByChildLayerId: collectRelationsByChildLayerId(project.relations ?? [], layersById, collectionIdOf),
    carriedRelations: new Map((project.relations ?? []).filter((relation) => isRelationInProject(relation, layersById)).map((relation) => [relation.id, relation])),
    valueRelationsByLayerId: collectValueRelationsByLayerId(project.layers, layersById, collectionIdOf),
    relationReferencesByLayerId: collectRelationReferencesByLayerId(project.layers, project.relations ?? [], layersById),
    siblingsById,
    measurement: project.measurement ?? null,
    wfsTransactionLayers: project.wfsTransactionLayers ?? null,
    wmsPublishing: project.wmsPublishing ?? null,
    filtersByCollectionId: collectFiltersByCollectionId(project.merginFilters ?? [], layersById, collectionIdOf),
    projectKeywords: project.metadata.keywords ?? [],
    projectContacts: project.metadata.contacts ?? [],
    collectionIdOfLayer: (layerId) => (layersById.has(layerId) ? collectionIdOf(layerId) : null)
  }
  const nodes = walkQgsGroup(project.layerTree, layersById, context)

  // A layer the layers panel does not list comes after every listed one, in the
  // order the project file holds it.
  const listedLayerIds = new Set<string>()
  const collectListedLayerIds = (group: LayerGroup) => {
    for (const child of group.children) {
      if (child.kind === 'layer') listedLayerIds.add(child.layerId)
      else collectListedLayerIds(child)
    }
  }
  collectListedLayerIds(project.layerTree)
  for (const layer of project.layers) {
    if (listedLayerIds.has(layer.id)) continue
    const node = layerToNormalized(layer, context)
    if (node) nodes.push(node)
  }

  // The Catalog's extent is what the project's data covers — the union of its
  // layers' boxes, the same thing every other source's Catalog extent means.
  // Where the map *opens* is a different fact, and is only true of a project
  // whose author saved a canvas position, so it goes in its own field below
  // and is absent from a project that declares none.
  const logos = projectLogos(project.variables ?? {})
  return {
    id: slugify(project.title || 'qgs-project') || 'qgs-project',
    title: project.title,
    description: project.metadata.abstract ?? qgisPlaceholderDescription('project', project.title),
    bbox: unionExtent(project.layers, layerWgs84Extents),
    // The author only where the project asks for it to be named (`publishAuthor`).
    providers: project.metadata.author && project.metadata.publishAuthor ? [{ name: project.metadata.author, roles: ['producer'] }] : undefined,
    initialView,
    activeCollectionId: project.initialActiveLayerId && layersById.has(project.initialActiveLayerId)
      ? collectionIdOf(project.initialActiveLayerId)
      : null,
    vendorFields: projectVendorFields(project, logos.leftOut),
    links: logos.links,
    nodes
  }
}

/** The top-level Catalog's fields the project sets: its print layouts, its Brand colour, the logos it leaves out and its `quac_` variables. */
function projectVendorFields(project: QgsProject, logosLeftOut: LogoLeftOut[]): Record<string, unknown> | undefined {
  const fields: Record<string, unknown> = {}
  if (project.printLayouts && project.printLayouts.length > 0) {
    fields[QUAC_PRINT_LAYOUTS_FIELD] = project.printLayouts.map(({ name, template }) => ({ name, template }))
  }
  const brandColor = brandColorOf(project.brandColour)
  if (brandColor) fields[QUAC_BRAND_COLOR_FIELD] = brandColor
  if (logosLeftOut.length > 0) fields[QUAC_LOGO_LEFT_OUT_FIELD] = logosLeftOut
  const variables = publishedVariables(project.variables ?? {})
  if (Object.keys(variables).length > 0) fields[QUAC_VARIABLES_FIELD] = variables
  return Object.keys(fields).length > 0 ? fields : undefined
}

/**
 * The project variables `quac:variables` holds: each whose name starts with
 * `quac_`, other than `quac_logo` and `quac_logo_dark`, with its value as the
 * project holds it, in the project's order. Every other variable is left out.
 */
function publishedVariables(variables: Readonly<Record<string, string>>): Record<string, string> {
  return Object.fromEntries(Object.entries(variables).filter(([name]) => name.startsWith(QUAC_VARIABLE_PREFIX) && name !== LOGO_VARIABLE && name !== LOGO_DARK_VARIABLE))
}

/** The project variables naming the map's logo, and the logo shown in a dark theme. */
export const LOGO_VARIABLE = 'quac_logo'
export const LOGO_DARK_VARIABLE = 'quac_logo_dark'

/** The logo files a catalogue links, by extension, with the media type of each. */
const LOGO_MEDIA_TYPES: Record<string, string> = {
  svg: 'image/svg+xml',
  png: 'image/png',
  jpg: 'image/jpeg',
  jpeg: 'image/jpeg',
  webp: 'image/webp'
}

/**
 * The top-level Catalog's `icon` links to the map's logo, from the project
 * variables `quac_logo` and `quac_logo_dark`: the second link carries
 * `quac:theme: "dark"`. Each names a file by its path relative to the
 * project, which the link gives as a data asset's href gives its file. A
 * value that is not such a path, such as an absolute path or an address,
 * leaves the folder, or does not end in a logo's extension, writes nothing,
 * and a dark logo is written only beside a logo. Each variable set that
 * writes no link is in `leftOut`, with why, as `quac:logo_left_out` lists it.
 */
function projectLogos(variables: Readonly<Record<string, string>>): { links: StacLink[], leftOut: LogoLeftOut[] } {
  const links: StacLink[] = []
  const leftOut: LogoLeftOut[] = []
  const light = logoLink(variables[LOGO_VARIABLE])
  if (typeof light === 'string') leftOut.push({ variable: LOGO_VARIABLE, reason: light })
  else if (light) links.push(light)
  const dark = logoLink(variables[LOGO_DARK_VARIABLE])
  if (typeof dark === 'string') leftOut.push({ variable: LOGO_DARK_VARIABLE, reason: dark })
  else if (dark && links.length === 0) leftOut.push({ variable: LOGO_DARK_VARIABLE, reason: 'no_logo' })
  else if (dark) links.push({ ...dark, title: 'Logo for a dark theme', [QUAC_THEME_FIELD]: 'dark' })
  return { links, leftOut }
}

/** A logo variable's link, why it writes none, or null where the variable is unset or blank. */
function logoLink(value: string | undefined): StacLink | LogoLeftOutReason | null {
  const text = (value ?? '').trim()
  if (!text) return null
  if (!isProjectRelativeFolder(text)) return 'not_relative'
  if (leavesFolder(text)) return 'outside_folder'
  const path = projectRelativeFile(text)
  const mediaType = path ? LOGO_MEDIA_TYPES[path.slice(path.lastIndexOf('.') + 1).toLowerCase()] : undefined
  return path && mediaType ? { rel: 'icon', href: `./${encodeAssetPath(path)}`, type: mediaType, title: 'Logo' } : 'not_an_image'
}

/** Whether a relative path's `..` names climb above the folder it starts in. */
function leavesFolder(text: string): boolean {
  let depth = 0
  for (const name of text.split(/[\\/]/)) {
    if (name === '' || name === '.') continue
    depth += name === '..' ? -1 : 1
    if (depth < 0) return true
  }
  return false
}

/**
 * A path relative to the project and inside its folder, with `/` between its
 * names and no `.` names, or null for anything else: an absolute path, a drive,
 * a home folder or an address (`isProjectRelativeFolder`), or a path whose `..`
 * leaves the folder.
 */
export function projectRelativeFile(value: string): string | null {
  const text = value.trim()
  if (!text || !isProjectRelativeFolder(text)) return null
  const names: string[] = []
  for (const name of text.split(/[\\/]/)) {
    if (name === '' || name === '.') continue
    if (name === '..') {
      if (names.length === 0) return null
      names.pop()
    } else names.push(name)
  }
  return names.length > 0 ? names.join('/') : null
}

/** What turning one project layer into a Collection reads beyond the layer itself. */
interface LayerContext {
  companionByLayerId: Map<string, FeatureCollection>
  projectPath: string | undefined
  /** Where each style is written as a file; null addresses it inside the project file. */
  styleFiles: StyleFiles | null
  /** The project file each layer's `via` link names, where the caller knows it. */
  projectFileName: string | undefined
  layerWgs84Extents: Map<string, BoundingBox> | undefined
  relationsByChildLayerId: Map<string, CollectionRelation[]>
  /** The relations the catalogue carries, by id: those whose two layers the project holds. */
  carriedRelations: Map<string, QgsRelation>
  valueRelationsByLayerId: Map<string, Record<string, TableColumnValueRelation>>
  relationReferencesByLayerId: Map<string, Record<string, TableColumnRelationReference>>
  /** `findGeometrySiblings`. */
  siblingsById: Map<string, readonly LayerEntry[]>
  /** The project's area and distance units, written onto every layer's Collection. */
  measurement: ProjectMeasurement | null
  /** The project's WFS publishing, which locks the edits a published layer does not take. */
  wfsTransactionLayers: WfsTransactionLayers | null
  /** The project's WMS publishing, which decides the WMS name QGIS Server gives each layer. */
  wmsPublishing: WmsPublishing | null
  /** The filters the project sets up, by the id of the Collection each goes onto. */
  filtersByCollectionId: Map<string, CollectionFilter[]>
  /** The project's own keywords, which a layer with none of its own takes. */
  projectKeywords: readonly string[]
  /** The project's own contacts, which a layer with none of its own takes. */
  projectContacts: readonly LayerContact[]
  /** The id of the Collection a project layer is written as, or null where the project has no such layer. */
  collectionIdOfLayer: (layerId: string) => string | null
}

/**
 * A layer's form items as the catalogue carries them. A relation editor stays
 * where the catalogue carries its relation, taking the relation's name as its
 * label where QGIS shows that. An action button stays where the layer's
 * `quac:actions` carries its action, and names it by the action's `id` as
 * written: QGIS finds the action by its id read as a UUID, braces and case
 * aside (`QgsAttributeEditorAction::action`, `QUuid`).
 */
function carriedFormItems(items: FormLayoutItem[], actions: LayerAction[], relations: ReadonlyMap<string, QgsRelation>): FormLayoutItem[] {
  return items.flatMap((item): FormLayoutItem[] => {
    if (item.type === 'relation') {
      const relation = relations.get(item.relation)
      if (!relation) return []
      const { labelFromRelation, ...kept } = item
      return [labelFromRelation && relation.name ? { ...kept, label: relation.name } : kept]
    }
    if (item.type === 'action') {
      const action = actions.find((entry) => entry.id !== undefined && uuidKey(entry.id) === uuidKey(item.action))
      return action ? [{ ...item, action: action.id! }] : []
    }
    return [item]
  })
}

/** A UUID's text as `QUuid` reads it, with its braces and case set aside. */
function uuidKey(text: string): string {
  return text.trim().replace(/^\{(.*)\}$/, '$1').toLowerCase()
}

/**
 * Sorts a project's filters by the Collection each goes onto: its layer's, the
 * first sibling's for a layer QGIS split by shape. A filter whose layer is not
 * in the project, or does not have its field, goes nowhere.
 */
function collectFiltersByCollectionId(
  filters: readonly PresetFilter[],
  layersById: Map<string, LayerEntry>,
  collectionIdOf: (layerId: string) => string
): Map<string, CollectionFilter[]> {
  const byCollectionId = new Map<string, CollectionFilter[]>()
  for (const filter of filters) {
    if (!isFilterInProject(filter, layersById)) continue
    const { layerId, field, name } = filter
    const collectionId = collectionIdOf(layerId)
    byCollectionId.set(collectionId, [...(byCollectionId.get(collectionId) ?? []), { field, name }])
  }
  return byCollectionId
}

/**
 * Groups the project's relations under the child layer each one hangs off a
 * parent, which is the layer whose Collection has them.
 *
 * A `.qgs` Collection's id is the QGIS layer id (`packages/quac/spec/README.md`
 * § Collection ids), so a relation's layer ids are already Collection ids. One
 * pointing to a layer the project does not hold is dropped — it would point at a
 * Collection this catalogue has no entry for.
 */
function collectRelationsByChildLayerId(
  relations: QgsRelation[],
  layersById: Map<string, LayerEntry>,
  collectionIdOf: (layerId: string) => string
): Map<string, CollectionRelation[]> {
  const byChildLayerId = new Map<string, CollectionRelation[]>()

  for (const relation of relations) {
    if (!isRelationInProject(relation, layersById)) continue
    const childCollectionId = collectionIdOf(relation.childLayerId)
    const forChild = byChildLayerId.get(childCollectionId) ?? []
    forChild.push({
      id: relation.id,
      name: relation.name,
      parentCollectionId: collectionIdOf(relation.parentLayerId),
      fields: relation.fieldPairs.map((pair) => ({ parent: pair.parentField, child: pair.childField })),
      ...(isComposition(relation.strength) ? { strength: 'composition' as const } : {})
    })
    byChildLayerId.set(childCollectionId, forChild)
  }

  return byChildLayerId
}

/**
 * Whether a relation's `strength` makes it a Composition. QGIS reads the
 * attribute with `qgsEnumKeyToValue`, which takes the key `Composition` or its
 * number, `1`, and reads anything else as an association
 * (`QgsRelation::createFromXml`, `src/core/qgsrelation.cpp`).
 */
function isComposition(strength: string | null): boolean {
  return strength === 'Composition' || strength === '1'
}

/**
 * Each layer's Value Relation widgets as `quac:value_relation` writes
 * them, keyed by layer id and then field name. The lookup is found as
 * `findValueRelationLookup` finds it; its Collection id is its layer id. A widget naming a
 * layer the project does not hold writes nothing, since it would point at a
 * Collection this catalogue has no entry for.
 */
function collectValueRelationsByLayerId(
  layers: LayerEntry[],
  layersById: Map<string, LayerEntry>,
  collectionIdOf: (layerId: string) => string
): Map<string, Record<string, TableColumnValueRelation>> {
  const byLayerId = new Map<string, Record<string, TableColumnValueRelation>>()

  for (const layer of layers) {
    const relations = nameRecord<TableColumnValueRelation>()
    for (const [field, widget] of Object.entries(layer.fieldValueRelations)) {
      const lookup = findValueRelationLookup(widget, layers, layersById)
      if (lookup) relations[field] = valueRelationToJson(collectionIdOf(lookup.id), widget)
    }
    if (Object.keys(relations).length > 0) byLayerId.set(layer.id, relations)
  }

  return byLayerId
}

/**
 * Each layer's Relation Reference widgets as `quac:relation_reference`
 * writes them, keyed by layer id and then field name. The relation is found
 * as `findRelationReferenceRelation` finds it; a widget with none writes
 * nothing. Where the widget does not say whether a blank is allowed, one is
 * allowed unless a field the relation joins must not be blank, as QGIS
 * decides (`QgsRelation::referencingFieldsAllowNull`,
 * `src/core/qgsrelation.cpp`, `qgis/QGIS@release-3_40`).
 */
function collectRelationReferencesByLayerId(
  layers: LayerEntry[],
  relations: readonly QgsRelation[],
  layersById: Map<string, LayerEntry>
): Map<string, Record<string, TableColumnRelationReference>> {
  const byLayerId = new Map<string, Record<string, TableColumnRelationReference>>()

  for (const layer of layers) {
    const references = nameRecord<TableColumnRelationReference>()
    for (const [field, widget] of Object.entries(layer.fieldRelationReferences ?? {})) {
      const relation = findRelationReferenceRelation(layer.id, field, widget, relations, layersById)
      if (!relation) continue
      const allowNull = widget.allowNull ?? relation.fieldPairs.every((pair) => !layer.fieldEditRules[pair.childField]?.notNull)
      references[field] = {
        relation: relation.id,
        ...(allowNull ? { allow_null: true as const } : {}),
        ...(widget.filterExpression ? { filter: widget.filterExpression } : {}),
        ...relationReferenceSettingsToJson(widget)
      }
    }
    if (Object.keys(references).length > 0) byLayerId.set(layer.id, references)
  }

  return byLayerId
}

/**
 * A Relation Reference widget's settings besides its relation, blank and
 * filter, as `quac:relation_reference` stores them: a member at QGIS's default
 * is left off.
 */
function relationReferenceSettingsToJson(widget: FieldRelationReference): Omit<TableColumnRelationReference, 'relation' | 'allow_null' | 'filter'> {
  return {
    ...(widget.filterFields.length > 0 ? { filter_fields: [...widget.filterFields] } : {}),
    ...(widget.filterFields.length > 0 && widget.chainFilters ? { chain_filters: true as const } : {}),
    ...(widget.orderExpression ? { order_expression: widget.orderExpression } : {}),
    ...(widget.orderDescending ? { descending: true as const } : {}),
    ...(widget.mapIdentification ? { map_identification: true as const } : {}),
    ...(widget.showForm ? { show_form: true as const } : {}),
    ...(widget.showOpenFormButton ? {} : { show_open_form_button: false as const }),
    ...(widget.allowAddFeatures ? { allow_add_features: true as const } : {}),
    ...(widget.readOnly ? { read_only: true as const } : {}),
    ...(widget.fetchLimit !== null ? { fetch_limit: widget.fetchLimit } : {})
  }
}

/** A Value Relation widget as `quac:value_relation` stores it: a member at its default is left off. */
function valueRelationToJson(collectionId: string, widget: FieldValueRelation): TableColumnValueRelation {
  return {
    collection: collectionId,
    key: widget.keyField,
    value: widget.valueField,
    ...(widget.filterExpression ? { filter: widget.filterExpression } : {}),
    ...(widget.allowNull ? { allow_null: true as const } : {}),
    ...(widget.allowMulti ? { allow_multi: true as const } : {}),
    ...(widget.orderBy !== 'key' ? { order_by: widget.orderBy } : {}),
    ...(widget.orderBy === 'field' && widget.orderField ? { order_field: widget.orderField } : {}),
    ...(widget.descending ? { descending: true as const } : {}),
    ...(widget.groupField ? { group: widget.groupField } : {}),
    ...(widget.groupField && widget.displayGroupName ? { display_group_name: true as const } : {}),
    ...(widget.descriptionExpression ? { description: widget.descriptionExpression } : {}),
    ...(widget.columns > 1 ? { columns: widget.columns } : {}),
    ...(widget.completer ? { completer: widget.completer } : {})
  }
}

/**
 * Walks a QGIS layer tree group and returns its children as normalized nodes,
 * resolving each leaf's LayerEntry (leaves whose layer id isn't in the
 * project are skipped, as before). A group holding nothing but one set of
 * geometry siblings is that set's layer, titled with the group's name.
 */
function walkQgsGroup(
  group: LayerGroup,
  layersById: Map<string, LayerEntry>,
  context: LayerContext
): NormalizedNode[] {
  const nodes: NormalizedNode[] = []

  for (const node of group.children) {
    if (node.kind === 'layer') {
      const layer = layersById.get(node.layerId)
      if (!layer) continue
      const normalized = layerToNormalized(layer, context)
      if (normalized) nodes.push(normalized)
    } else if (node.kind === 'group') {
      const siblings = wholeGroupSiblings(node, context.siblingsById)
      if (siblings) {
        nodes.push(siblingsToNormalized(siblings, node.name, context))
        continue
      }
      nodes.push({
        kind: 'group',
        id: slugify(node.name) || 'group',
        title: node.name,
        description: qgisPlaceholderDescription('group', node.name),
        ...(node.mutuallyExclusive ? { mutuallyExclusive: true } : {}),
        children: walkQgsGroup(node, layersById, context)
      })
    }
  }

  return nodes
}

/** The set of geometry siblings that is the whole of `group`'s contents, or null. */
function wholeGroupSiblings(
  group: LayerGroup,
  siblingsById: Map<string, readonly LayerEntry[]>
): readonly LayerEntry[] | null {
  const first = group.children[0]
  const siblings = first?.kind === 'layer' ? siblingsById.get(first.layerId) : undefined
  if (!siblings || group.children.length !== siblings.length) return null
  const isWholeGroup = group.children.every((child) => (
    child.kind === 'layer' && siblings.some((sibling) => sibling.id === child.layerId)
  ))
  return isWholeGroup ? siblings : null
}

/**
 * A layer's Collection: its own, or for a geometry sibling, the set's, which
 * its first sibling stands for, so a later sibling has none and gives null.
 */
function layerToNormalized(layer: LayerEntry, context: LayerContext): NormalizedLayer | null {
  const siblings = context.siblingsById.get(layer.id)
  if (!siblings) return qgsLayerToNormalized(layer, context)
  return siblings[0] === layer ? siblingsToNormalized(siblings, layer.name, context) : null
}

/**
 * One Collection for layers QGIS split out of one file by shape: the first
 * sibling's settings,
 * every sibling's extent, and a data asset keeping the siblings' shapes. With
 * all three shapes it keeps none, so the layer reads the whole file, features
 * with no shape included.
 */
function siblingsToNormalized(
  siblings: readonly LayerEntry[],
  title: string,
  context: LayerContext
): NormalizedLayer {
  const first = siblings[0]
  const shapes = readSiblingShapes(siblings)
  const wkbTypes = siblings.flatMap((layer) => layer.wkbType ? [layer.wkbType] : [])
  const geometryTypes = siblings.flatMap((layer) => layer.geometryType ? [layer.geometryType] : [])
  return {
    ...qgsLayerToNormalized(first, context, shapes.length === 3 ? null : shapes, siblings.map((layer, index) => ({ layer, shape: shapes[index] ?? null }))),
    // Each layer's own, so the Collection says every shape it holds, all three included.
    // A layer that names none leaves the list to the first layer's alone.
    ...(geometryTypes.length === siblings.length ? { geometryTypes } : {}),
    title,
    description: first.resourceMetadata.abstract ?? qgisPlaceholderDescription('layer', title),
    bbox: unionExtent([...siblings], context.layerWgs84Extents),
    // A sibling that names no WKB type leaves the list unknown, so none is written.
    wkbTypes: wkbTypes.length === siblings.length ? wkbTypes : [],
    // QGIS Server names each sibling separately, so the one Collection has no name of its own.
    qgisServerNames: null
  }
}

/**
 * The names QGIS Server would give the layer if it served the project
 * (`QgsWmsLayerInfos::buildWmsLayerInfos`, `src/server/services/wms/qgswmslayerinfos.cpp`,
 * and `QgsMapLayerServerProperties::wfsTypeName`, `src/core/qgsmaplayerserverproperties.cpp`,
 * `qgis/QGIS@master`, read 2026-11-03). Its WMS name is its layer id where the
 * project ticks **Use layer ids as names**, else its short name, else its name,
 * and none where the project leaves it out of WMS. Its WFS type name, given
 * only where the project publishes it for WFS, is its short name or else its
 * name, with each space made `_` and each `:` and em dash made `-`.
 */
export function qgisServerNamesOf(layer: LayerEntry, context: { wmsPublishing: WmsPublishing | null; wfsTransactionLayers: WfsTransactionLayers | null }): QgisServerNames {
  const publishing = context.wmsPublishing
  const ownName = layer.shortName || layer.name
  const wmsName = publishing?.restrictedLayers.includes(layer.name)
    ? null
    : publishing?.useLayerIds ? layer.id : ownName
  const wfsPublished = context.wfsTransactionLayers?.published.includes(layer.id) ?? false
  const wfsTypeName = wfsPublished ? ownName.replace(/ /g, '_').replace(/[:\u2014]/g, '-') : null
  return { wmsName: wmsName || null, wfsTypeName: wfsTypeName || null }
}

/**
 * The layers a project leaves out of WMS under **Exclude layers**
 * (`WMSRestrictedLayers`): each layer whose name it lists, wherever the layer
 * sits, and every layer inside a group whose name it lists. Neither route's
 * catalogue holds them.
 */
export function wmsExcludedLayerIds(project: QgsProject): Set<string> {
  const restricted = new Set(project.wmsPublishing?.restrictedLayers ?? [])
  const excluded = new Set<string>()
  if (restricted.size === 0) return excluded
  for (const layer of project.layers) {
    if (restricted.has(layer.name)) excluded.add(layer.id)
  }
  const walk = (group: LayerGroup, inExcludedGroup: boolean): void => {
    for (const node of group.children) {
      if (node.kind === 'group') walk(node, inExcludedGroup || restricted.has(node.name))
      else if (inExcludedGroup) excluded.add(node.layerId)
    }
  }
  walk(project.layerTree, false)
  return excluded
}

/** The project less the layers and groups it leaves out of WMS (`wmsExcludedLayerIds`). */
function withoutWmsExcludedLayers(project: QgsProject): QgsProject {
  const excluded = wmsExcludedLayerIds(project)
  if (excluded.size === 0) return project
  const restricted = new Set(project.wmsPublishing?.restrictedLayers ?? [])
  const prune = (group: LayerGroup): LayerGroup => ({
    ...group,
    children: group.children.flatMap((node): LayerTreeNode[] => {
      if (node.kind === 'group') return restricted.has(node.name) ? [] : [prune(node)]
      return excluded.has(node.layerId) ? [] : [node]
    })
  })
  return { ...project, layers: project.layers.filter((layer) => !excluded.has(layer.id)), layerTree: prune(project.layerTree) }
}

/** The shape a file layer's own `|geometrytype=` keeps, as the list `quac:geometry_filter` holds. */
function geometryFilterOf(layer: LayerEntry): GeometryFilterShape[] | null {
  const shapes = readSiblingShapes([layer])
  return shapes.length > 0 ? shapes : null
}

function qgsLayerToNormalized(
  layer: LayerEntry,
  context: LayerContext,
  geometryFilter: GeometryFilterShape[] | null = geometryFilterOf(layer),
  styleParts: readonly StylePart[] = [{ layer, shape: null }]
): NormalizedLayer {
  const geojson = context.companionByLayerId.get(layer.id) ?? null
  const { layerWgs84Extents } = context
  const relatedTo = context.relationsByChildLayerId.get(layer.id)
  const valueRelations = context.valueRelationsByLayerId.get(layer.id)
  const relationReferences = context.relationReferencesByLayerId.get(layer.id)
  const bbox = effectiveWgs84Bbox(layer, layerWgs84Extents)
  const metadata = layer.resourceMetadata
  const ds = layer.dataSource
  const webMapLink = ds.kind === 'wms' ? buildWmsLink(ds) : ds.kind === 'wmts' ? buildWmtsLink(ds) : ds.kind === 'xyz' ? buildXyzLink(ds.url, ds.tiles) : null
  const license = stacLicense(metadata.license)
  const links = [
    ...(webMapLink ? [webMapLink] : []),
    ...(license.link ? [license.link] : []),
    ...(context.projectFileName ? [projectLink(context.projectFileName)] : [])
  ]
  // A layer's own keywords, or else the project's.
  const keywords = metadata.keywords.length > 0 ? metadata.keywords : context.projectKeywords

  return {
    kind: 'layer',
    id: layer.id,
    title: layer.name,
    // Text written into the catalogue document, which carries the project's own name.
    description: metadata.abstract ?? qgisPlaceholderDescription('layer', layer.name),
    bbox,
    geometryType: layer.geometryType,
    wkbTypes: layer.wkbType ? [layer.wkbType] : [],
    qgisServerNames: qgisServerNamesOf(layer, context),
    tableColumns: deriveTableColumns(
      geojson,
      layer.fieldNames,
      layer.fieldAliases,
      layer.fieldValueMaps,
      layer.fieldAttachments,
      layer.fieldEditRules,
      valueRelations,
      layer.formLayout ?? null,
      layer.fieldIcons,
      layer.fieldControls,
      layer.fieldNoData,
      layer.fieldComments,
      layer.serverHiddenFields,
      fieldRulesLeftOutOf(layer, valueRelations, relationReferences),
      relationReferences,
      layer.virtualFields
    ),
    formOrder: layer.formLayout?.fields.map((field) => field.name),
    formItems: layer.formLayout?.items ? carriedFormItems(layer.formLayout.items, layer.actions ?? [], context.carriedRelations) : undefined,
    assets: buildLayerAssets(layer, context, geometryFilter, styleParts),
    keywords: keywords.length > 0 ? [...keywords] : undefined,
    license: license.license,
    licenseText: license.text,
    providers: buildLayerProviders(layer, context.projectContacts),
    temporalInterval: metadata.temporalInterval,
    displayField: layer.displayField,
    displayExpression: layer.displayExpression,
    visibilityChecked: layer.isVisible,
    // An image layer has no features to edit. An ArcGIS layer keeps the
    // project's own Read-only tick: whether edits are written back to the
    // service is left to the application reading the catalogue.
    editable: ds.kind === 'wms' || ds.kind === 'wmts' || ds.kind === 'xyz' ? false : layer.editable,
    identifiable: layer.queryable,
    scaleRange: layer.scaleRange,
    opacity: layer.opacity,
    relatedTo,
    isPrivate: layer.isPrivate,
    legendImage: layer.legendImage,
    icon: layer.icon,
    addedMessage: layer.addedMessage,
    geometryOptions: geometryOptionsToJson(layer.geometryOptions ?? null, context),
    variables: layer.variables,
    formOnAdd: layer.formOnAdd,
    mapTip: layer.mapTip,
    actions: layer.actions,
    locks: combineLocks(layer.locks ?? {}, wfsTransactionLocks(layer.id, context.wfsTransactionLayers)),
    filters: context.filtersByCollectionId.get(layer.id),
    vendorFields: buildVendorFields(layer, context.measurement),
    ...(links.length > 0 ? { links } : {}),
    ...(webMapLink ? { extensions: [WEB_MAP_LINKS_EXTENSION] } : {})
  }
}

/**
 * A layer's Digitizing tab as `quac:geometry_options` stores it, each member
 * only where it is away from QGIS's default. The Allowed Gaps layer is named
 * by its Collection's id, and left out with its buffer where the project has
 * no such layer. Undefined where nothing is left to write.
 */
function geometryOptionsToJson(options: LayerGeometryOptions | null, context: LayerContext): CollectionGeometryOptions | undefined {
  if (!options) return undefined
  const allowedGapsCollection = options.allowedGaps ? context.collectionIdOfLayer(options.allowedGaps.layerId) : null
  const json: CollectionGeometryOptions = {
    ...(options.precision !== null ? { precision: options.precision } : {}),
    ...(options.removeDuplicateNodes ? { remove_duplicate_nodes: true as const } : {}),
    ...(options.checks.length > 0 ? { checks: [...options.checks] } : {}),
    ...(options.allowedGaps && allowedGapsCollection !== null ? { allowed_gaps: { collection: allowedGapsCollection, buffer: options.allowedGaps.buffer } } : {})
  }
  return Object.keys(json).length > 0 ? json : undefined
}

/** The title of the `related` link to the QGIS project a layer's Collection was written from. */
export const QGIS_PROJECT_LINK_TITLE = 'QGIS project'

/**
 * A `related` link to the project file, beside the Collection: where its
 * details came from. Not `via`, which Portolan keeps for a mirror's link to the
 * original data.
 */
function projectLink(projectFileName: string): StacLink {
  return { rel: 'related', href: `./${encodeAssetPath(projectFileName)}`, title: QGIS_PROJECT_LINK_TITLE }
}

const PLACEHOLDER_DESCRIPTION = /^(?:Layer (?:group )?"[\s\S]*" from the QGIS project|STAC catalogue generated from (?:QGIS project "[\s\S]*"|a QGIS project))\.$/

/**
 * The description a Catalog or Collection takes where its QGIS project, layer
 * or group has no abstract of its own, since STAC requires one: a project's
 * names it by its title, or as a QGIS project where it has none.
 * `isQgisPlaceholderDescription` tells it apart from one the project wrote.
 */
export function qgisPlaceholderDescription(kind: 'project' | 'layer' | 'group', name: string): string {
  if (kind === 'project') return name ? `STAC catalogue generated from QGIS project "${name}".` : 'STAC catalogue generated from a QGIS project.'
  return `${kind === 'group' ? 'Layer group' : 'Layer'} "${name}" from the QGIS project.`
}

/** Whether a description is the one `qgisPlaceholderDescription` writes. */
export function isQgisPlaceholderDescription(description: string | undefined): boolean {
  return description !== undefined && PLACEHOLDER_DESCRIPTION.test(description)
}

/**
 * The edits a layer published for WFS does not take: an unticked **Insert**
 * locks adding, **Update** both attributes and geometry, which WFS-T updates
 * together, and **Delete** deleting. A layer the project does not publish
 * locks nothing, so a project that publishes nothing is unchanged.
 */
function wfsTransactionLocks(layerId: string, layers: WfsTransactionLayers | null): LayerLocks {
  if (!layers?.published.includes(layerId)) return {}
  const locks: LayerLocks = {}
  if (!layers.insert.includes(layerId)) locks.add = true
  if (!layers.update.includes(layerId)) {
    locks.attributes = true
    locks.geometry = true
  }
  if (!layers.delete.includes(layerId)) locks.delete = true
  return locks
}

/** Either source's locks, where `true` from either wins over the other's expression. */
function combineLocks(first: LayerLocks, second: LayerLocks): LayerLocks {
  const locks: LayerLocks = { ...first }
  for (const [edit, lock] of Object.entries(second) as [LockedEdit, EditLock][]) {
    if (lock === true || !locks[edit]) locks[edit] = lock
  }
  return locks
}

/**
 * A layer's providers beyond the project-wide author: its `<attribution>`
 * credit line as a `licensor`, then each contact identifying an organisation
 * or a person, the layer's own `<resourceMetadata><contact>`s where it has
 * any and the project's `<projectMetadata><contact>`s where it has none. A
 * contact whose Role is `distributor` is a `host`, with its email as `email`,
 * the field Portolan reads for a host's maintainer address (PORTO-CORE-051);
 * any other is a `producer`, with its email as a `mailto:` url. The author,
 * which `qgsProjectToNormalized` puts on the Catalog, `buildCollection` merges
 * onto every layer's providers separately.
 */
function buildLayerProviders(layer: LayerEntry, projectContacts: readonly LayerContact[]): StacProvider[] | undefined {
  const providers: StacProvider[] = []

  if (layer.attribution) {
    providers.push({
      name: layer.attribution.text,
      roles: ['licensor'],
      ...(layer.attribution.href ? { url: layer.attribution.href } : {})
    })
  }

  const contacts = layer.resourceMetadata.contacts.length > 0 ? layer.resourceMetadata.contacts : projectContacts
  for (const contact of contacts) {
    const name = contact.organization || contact.name
    if (!name) continue
    if (isDistributor(contact)) {
      providers.push({ name, roles: ['host'], ...(contact.email ? { email: contact.email } : {}) })
    } else {
      providers.push({
        name,
        roles: ['producer'],
        ...(contact.email ? { url: `mailto:${contact.email}` } : {})
      })
    }
  }

  return providers.length > 0 ? providers : undefined
}

/** Whether a contact's Role is QGIS's `distributor`, the party that distributes the data, whatever its case. */
function isDistributor(contact: LayerContact): boolean {
  return contact.role.toLowerCase() === 'distributor'
}

/**
 * Declares the project's measurement units, an XYZ layer's deepest zoom
 * level as `quac:max_zoom`, a WFS-backed layer's service and feature
 * type as `quac:wfs_*` fields, and an ArcGIS layer's address and filter as
 * `quac:arcgis_*` fields, so a consumer reads them directly instead of taking
 * them back apart out of the asset href.
 */
function buildVendorFields(layer: LayerEntry, measurement: ProjectMeasurement | null): Record<string, unknown> {
  const ds = layer.dataSource
  const shared: Record<string, unknown> = measurement
    ? { [QUAC_MEASUREMENT_FIELD]: { area_unit: measurement.areaUnit, distance_unit: measurement.distanceUnit } }
    : {}
  if (ds.kind === 'xyz') return ds.maxZoom === null ? shared : { ...shared, 'quac:max_zoom': ds.maxZoom }
  // The same fields an ArcGIS Online layer's Collection carries, so one reader loads both.
  if (ds.kind === 'arcgis') {
    return { ...shared, 'quac:arcgis_layer_url': ds.url, ...(ds.where ? { 'quac:arcgis_where': ds.where } : {}) }
  }
  if (ds.kind !== 'wfs') return shared

  const fields: Record<string, unknown> = {
    ...shared,
    'quac:wfs_endpoint': ds.url,
    'quac:wfs_type_name': ds.typeName
  }
  if (ds.srsName) fields['quac:wfs_srs_name'] = ds.srsName
  return fields
}

/** The layer's data asset and its style set, in one namespace with no clashes. */
function buildLayerAssets(
  layer: LayerEntry,
  context: LayerContext,
  geometryFilter: GeometryFilterShape[] | null,
  styleParts: readonly StylePart[]
): Record<string, StacAsset> {
  const dataAssets = buildAssets(layer, geometryFilter)
  return { ...dataAssets, ...buildStyleAssets(styleParts, context, dataAssets) }
}

/**
 * The layer's coordinate system as QGIS holds it (`<srs><spatialrefsys><authid>`),
 * which `$x`, `$y` and the coordinates of `$geometry` are given in, as
 * `proj:code`. Nothing for a table with no geometry, which holds no
 * coordinates, where the project names none, or where it names one with no
 * authority code, such as a user-defined system.
 */
function layerCrsField(layer: LayerEntry): Record<string, string> {
  if (layer.wkbType === 'NoGeometry') return {}
  return layer.crs && /^[A-Za-z]+:\S+$/.test(layer.crs) ? { [PROJ_CODE]: layer.crs } : {}
}

function buildAssets(layer: LayerEntry, geometryFilter: GeometryFilterShape[] | null): Record<string, StacAsset> {
  const ds = layer.dataSource
  if (ds.kind === 'wms' || ds.kind === 'wmts') return {}
  if (ds.kind === 'xyz') {
    // A `{quadkey}` template has no `rel: "xyz"` link to go in, so it goes in
    // the data asset (`packages/quac/spec/README.md` § "A layer's data,
    // and the ways to reach it").
    if (buildXyzLink(ds.url)) return {}
    return {
      data: {
        href: ds.url,
        title: 'XYZ tile template',
        roles: ['data']
      }
    }
  }
  if (ds.kind === 'file') {
    return {
      data: {
        // The path the project gives, not just the file's name: a project
        // referencing `data/roads.geojson` publishes an href that finds it.
        // Relative to the Catalog's `self` link, which for a cloud project is
        // the folder it was published from.
        // An online file's own address; it is not beside the project.
        href: ds.url ?? `./${encodeAssetPath(ds.relPath)}`,
        type: ds.fileFormat === 'csv' ? CSV_MEDIA_TYPE : declaredMediaTypeForFile(ds.filename, PROJECT_DATA_ROLES),
        title: ds.filename,
        roles: ['data'],
        ...(geometryFilter ? { [QUAC_GEOMETRY_FILTER]: geometryFilter } : {}),
        // Only a GeoPackage's: QGIS also writes `|layername=` for a GeoJSON
        // file, which holds one layer.
        ...(ds.layerName && isLayerFileOfFormat(ds.filename, 'geopackage') ? { [QUAC_LAYER_NAME]: ds.layerName } : {}),
        ...(ds.delimitedText ? { [QUAC_DELIMITED_TEXT]: delimitedTextField(ds.delimitedText) } : {}),
        ...(ds.featureFilter ? { [QUAC_FEATURE_FILTER]: featureFilterField(ds.featureFilter) } : {}),
        ...layerCrsField(layer)
      }
    }
  }
  if (ds.kind === 'arcgis') {
    return { data: { ...arcgisQueryAsset({ layerUrl: ds.url, where: ds.where }, layer.name), ...layerCrsField(layer) } }
  }
  if (ds.kind === 'wfs') {
    return {
      data: {
        ...wfsGetFeatureAsset(ds.url, ds.typeName, ds.typeName),
        ...(ds.featureFilter ? { [QUAC_FEATURE_FILTER]: featureFilterField(ds.featureFilter) } : {}),
        ...layerCrsField(layer)
      }
    }
  }
  // A source the catalogue cannot address, such as a database, has no data
  // asset: STAC requires an asset's href, and the source's own address is not
  // written because a database connection string can hold a user name and
  // password. The project's `source` note names the provider.
  return {}
}

/**
 * One layer whose styles a Collection draws, and the shape it draws them for:
 * null for a layer of its own, and each layer's shape for QGIS's per-shape
 * layers over one file.
 */
interface StylePart {
  layer: LayerEntry
  shape: GeometryFilterShape | null
}

/**
 * Declares a layer's named styles as `style` assets, one per style the project
 * defines (`packages/quac/spec/README.md` § Styles). QGIS keeps them in its style
 * manager — "Asset Owner" and "Priority" on the graffiti sample — and they are
 * declared here rather than embedded, like every other style in the profile.
 *
 * **The active style is emitted first and has the `default` role**, because
 * QGIS records which style is current independently of the order they appear in
 * the file — emitting file order and leaving the default unmarked would hand a
 * consumer a different style from the one QGIS draws.
 *
 * A style QGIS defined but wrote no renderer for is skipped — there would be
 * nothing at the address to fetch.
 *
 * For QGIS's per-shape layers over one file, the styles are the first layer's,
 * by name, and each is one asset per layer, carrying the layer's shape as
 * `quac:geometry_filter`: that layer's style of the same name, or else its
 * active one. A style some layer has no renderer for is skipped, so no shape is
 * left with nothing to draw it.
 *
 * `existing` is the assets already built for the layer, so a style named after
 * one of them takes a disambiguated key instead of replacing it.
 */
function buildStyleAssets(
  parts: readonly StylePart[],
  context: LayerContext,
  existing: Record<string, StacAsset>
): Record<string, StacAsset> {
  const assets = nameRecord<StacAsset>()
  const [first] = parts
  if (!first) return assets
  // The first style with a renderer is the default — the active one, unless
  // QGIS wrote no renderer for it. Marked rather than left to its position,
  // because a style named `2024` takes an asset key JavaScript enumerates
  // ahead of every other, whenever it was written.
  let defaultMarked = false

  for (const style of orderActiveStyleFirst(first.layer.styles, first.layer.activeStyleIndex)) {
    const chosen = parts.map((part) => part.layer === first.layer
      ? style
      : part.layer.styles.find((own) => own.name === style.name) ?? part.layer.styles[part.layer.activeStyleIndex])
    if (!chosen.every(hasRenderer)) continue
    parts.forEach((part, index) => {
      const own = chosen[index]!
      assets[styleAssetKey({ ...existing, ...assets }, part.shape ? `${style.name} (${part.shape})` : style.name)] = {
        href: styleHref(part, own, first.layer.id, context),
        type: QML_STYLE_MEDIA_TYPE,
        title: style.name,
        roles: defaultMarked ? ['style'] : ['style', DEFAULT_STYLE_ROLE],
        ...(part.shape ? { [QUAC_GEOMETRY_FILTER]: [part.shape] } : {}),
        // Written only for a categorised style, so a reader can tell which field
        // a style classifies by without fetching and converting the style itself.
        ...(own.categorisedField ? { [QUAC_CATEGORISED_FIELD]: own.categorisedField } : {})
      }
    })
    defaultMarked = true
  }

  return assets
}

function hasRenderer(style: LayerStyle | undefined): style is LayerStyle {
  return Boolean(style && (style.rendererV2RawXml || style.vectorTileRendererRawXml))
}

/**
 * A style asset's address. Written as a file (`context.styleFiles`), it is the
 * style file's path, and the file is added to the catalogue's files. Otherwise
 * it is a fragment into the project document, `./project.qgs#<layer-id>/<style>`,
 * which the reference marks as going: `projectPath` names that document where
 * the caller knows where it sits, and is omitted otherwise, leaving a bare
 * fragment. The path and both halves of the fragment are escaped, so a project
 * or style whose name holds a `#` still gives an address that can be taken back
 * apart.
 */
function styleHref(part: StylePart, style: LayerStyle, collectionId: string, context: LayerContext): string {
  const files = context.styleFiles
  if (files && style.styleDocument) {
    const folder = `${files.folder}styles/${safeName(collectionId)}`
    const name = safeName(part.shape ? `${style.name}.${part.shape}` : style.name)
    let path = `${folder}/${name}.qml`
    for (let count = 2; files.taken.has(path.toLowerCase()); count += 1) path = `${folder}/${name}-${count}.qml`
    files.taken.add(path.toLowerCase())
    files.files.push({ path, mediaType: QML_STYLE_MEDIA_TYPE, text: style.styleDocument })
    return `./${encodeAssetPath(path)}`
  }
  const fragment = `${encodeURIComponent(part.layer.id)}/${encodeURIComponent(style.name)}`
  return `${context.projectPath ? `./${encodeAssetPath(context.projectPath)}` : ''}#${fragment}`
}

/**
 * A QGIS style asset's address, taken back apart — the counterpart of the href
 * `buildStyleAssets` writes, kept beside it so the two cannot drift.
 *
 * The address is `./project.qgs#<layer-id>/<style-name>`, with the document
 * path and both halves of the fragment percent-encoded, and the document absent
 * for a caller that did not know where the project file sat. Because the
 * document path is escaped, the first `#` is always the one starting the
 * fragment — a project named `Assets #2.qgs` has its `#` as `%23`, where
 * unescaped it would cut the address in half and leave every layer in that
 * project unstyled.
 *
 * Returns null for an href with no such fragment — a style file sitting
 * beside the data, which is the folder catalogue's shape and is dereferenced by
 * fetching it rather than by reading the project.
 */
export function parseQgisStyleAssetHref(href: string): {
  /** Path of the project document the style is in; null for a bare fragment. */
  documentPath: string | null
  layerId: string
  styleName: string
} | null {
  const hash = href.indexOf('#')
  if (hash < 0) return null

  const fragment = href.slice(hash + 1)
  const slash = fragment.indexOf('/')
  if (slash <= 0 || slash === fragment.length - 1) return null

  try {
    const document = href.slice(0, hash)
    return {
      documentPath: document ? decodeAssetPath(document) : null,
      layerId: decodeURIComponent(fragment.slice(0, slash)),
      styleName: decodeURIComponent(fragment.slice(slash + 1))
    }
  } catch {
    // A malformed escape sequence — not an address this wrote.
    return null
  }
}

/** The active style, then the rest in the order the project lists them. */
function orderActiveStyleFirst(styles: LayerStyle[], activeIndex: number): LayerStyle[] {
  const active = styles[activeIndex]
  if (!active) return styles
  return [active, ...styles.filter((style) => style !== active)]
}

/**
 * A layer's bbox in WGS84: QGIS's own `<wgs84extent>` when it wrote one,
 * otherwise the caller-supplied reprojection of `layer.extent` keyed by
 * layer id, otherwise null. `layer.extent` itself is in the layer's CRS and
 * is never published as it stands.
 */
function effectiveWgs84Bbox(
  layer: LayerEntry,
  layerWgs84Extents: Map<string, BoundingBox> | undefined
): BoundingBox | null {
  return layer.wgs84Extent ?? layerWgs84Extents?.get(layer.id) ?? null
}

/**
 * Returns the union of all layers' bboxes (preferring wgs84Extent, then a
 * caller-supplied reprojection), or null if no layer has any extent.
 */
function unionExtent(layers: LayerEntry[], layerWgs84Extents: Map<string, BoundingBox> | undefined): BoundingBox | null {
  return unionBboxes(layers.map((layer) => effectiveWgs84Bbox(layer, layerWgs84Extents)))
}

/**
 * Emits a `table:columns` array seeded by the canonical list of fields
 * QGIS declares in <fieldConfiguration>, enriched with whatever extra
 * metadata is available:
 *
 * - **name**       always — from `fieldNames` (or as a fallback, from
 *                  GeoJSON properties or alias keys, so callers that
 *                  haven't parsed fieldConfiguration still get something)
 * - **title**      from QGIS field aliases when set (non-empty)
 * - **description** from the field's custom comment in QGIS's Attributes Form
 * - **type**       inferred from every GeoJSON property value when data
 *                  is available; omitted otherwise (QGIS doesn't declare
 *                  field types in the .qgs for WFS layers — the type
 *                  fills in once the WFS fetch resolves and the STAC
 *                  catalogue regenerates)
 * - **values**     a field's ValueMap picklist, when QGIS's edit widget
 *                  config declares one, or a Classification widget's
 *                  categories from the active style
 * - **quac:value_relation**
 *                  the Collection a field's choices are read from, when
 *                  QGIS's Value Relation edit widget names one the project holds
 * - **quac:relation_reference**
 *                  the relation whose parent features fill the field, when
 *                  QGIS's Relation Reference edit widget joins it to a parent
 *                  the project holds
 * - **quac:attachment**
 *                  that the field holds a file's path, when QGIS's
 *                  Attachment edit widget declares one
 * - **quac:editable** / **quac:default** /
 *   **quac:constraints** / **quac:hidden** /
 *   **quac:reuse_last_value**
 *                  that the field cannot be changed, a value it is filled
 *                  with, that it must not be blank, that the form never
 *                  shows it, and whether a new feature is offered its last
 *                  value, from QGIS's Attributes Form
 * - **quac:searchable**
 *                  that a search of the layer's features skips the field,
 *                  from QGIS's Not searchable in the Fields tab
 * - **quac:color**  that the field holds a colour, when QGIS's Color edit
 *                  widget declares one
 * - **quac:unique_values**
 *                  that the field's choices are the values the layer
 *                  holds, when QGIS's Unique Values edit widget declares one
 * - **quac:visible_when** / **quac:in_form** / **quac:editable_when** /
 *   **quac:form_section** / **quac:form_section_collapsed** /
 *   **quac:form_section_color** / **quac:show_label**
 *                  the expressions that decide whether the form shows the
 *                  field, that the form layout does not place it, the
 *                  expression that locks it while false, the titles of
 *                  the tabs and group boxes around it, which of those
 *                  group boxes start closed, their background colours,
 *                  and that the form shows it without its label, from QGIS's Drag and Drop Designer
 * - **quac:icon**   the address of the icon drawn beside the field's name,
 *                  from the layer's `quac_icon_<field>` variable
 * - **quac:control** the control the edit form draws the field's choices
 *                  with, from the layer's `quac_control_<field>` variable
 * - **quac:no_data**
 *                  the stored value that means the field holds no value,
 *                  from the layer's `quac_no_data_<field>` variable
 * - **quac:label_on_top**
 *                  that the form puts the field's name above its value,
 *                  from QGIS's Label on top in the Attributes Form
 * - **quac:computed** / **quac:editable**
 *                  that QGIS works the field's value out and never stores
 *                  it, with the expression, and so that no one can change
 *                  it, from a QGIS virtual field
 * - **quac:multiline**
 *                  that the form gives the field a text box of several
 *                  lines, from a QGIS Text Edit widget's Multiline
 * - **quac:html**   that the form shows and stores the field's text as
 *                  HTML, from a Multiline Text Edit widget's HTML
 * - **quac:display_format** / **quac:calendar_popup**
 *                  the pattern dates show in, and that the date box has no
 *                  calendar, from a QGIS Date/Time widget
 * - **quac:title_expression** / **quac:description_expression**
 *                  the expressions that work out the field's label and
 *                  comment for a feature, from the data-defined Alias and
 *                  Comment in QGIS's Attributes Form
 *
 * The QGS fieldConfiguration is the source of truth for "what fields
 * exist": this means a hidden WFS layer's schema is fully visible to the
 * dev panel and to STAC clients before any data is fetched.
 */
function deriveTableColumns(
  geojson: FeatureCollection | null,
  fieldNames: string[],
  fieldAliases: Record<string, string>,
  fieldValueMaps: Record<string, FieldValueMapEntry[]> = nameRecord(),
  fieldAttachments: Record<string, FieldAttachment> = nameRecord(),
  fieldEditRules: Record<string, FieldEditRule> = nameRecord(),
  fieldValueRelations: Record<string, TableColumnValueRelation> = nameRecord(),
  formLayout: LayerFormLayout | null = null,
  fieldIcons: Record<string, string> = nameRecord(),
  fieldControls: Record<string, FieldControl> = nameRecord(),
  fieldNoData: Record<string, string> = nameRecord(),
  fieldComments: Record<string, string> = nameRecord(),
  serverHiddenFields: ServerHiddenFields | undefined = undefined,
  fieldRulesLeftOut: Record<string, FieldRuleLeftOut[]> = nameRecord(),
  fieldRelationReferences: Record<string, TableColumnRelationReference> = nameRecord(),
  virtualFields: VirtualField[] = []
): TableColumn[] {
  const observedTypes = new Map<string, TableColumnType>()
  const orderedFieldNames: string[] = []
  const seen = new Set<string>()
  const addFieldName = (name: string) => {
    if (seen.has(name)) return
    seen.add(name)
    orderedFieldNames.push(name)
  }

  // Canonical order from QGIS fieldConfiguration.
  for (const name of fieldNames) addFieldName(name)
  // Pick up alias-only fields (rare) and GeoJSON-only fields (e.g. if QGIS
  // didn't write fieldConfiguration) so nothing is silently dropped.
  for (const name of Object.keys(fieldAliases)) addFieldName(name)
  // A virtual field QGIS did not list in fieldConfiguration.
  const computed = nameRecord<VirtualField>()
  for (const field of virtualFields) {
    addFieldName(field.name)
    computed[field.name] = field
  }

  if (geojson) {
    for (const feature of geojson.features) {
      const props = feature.properties
      if (!props) continue
      for (const [key, value] of Object.entries(props)) {
        addFieldName(key)
        if (value === null || value === undefined) continue
        const type = inferTableType(value)
        const observed = observedTypes.get(key)
        observedTypes.set(key, observed ? widenTableType(observed, type) : type)
      }
    }
  }

  const placedFields = new Map(formLayout?.fields.map((field) => [field.name, field]))
  return orderedFieldNames.map((name) => {
    const column: TableColumn = { name }
    const virtualField = computed[name]
    // A virtual field's values are not in the layer's data, so its type is the one the project saves for it.
    const type = virtualField ? virtualFieldType(virtualField) : observedTypes.get(name)
    if (type) column.type = type
    const alias = fieldAliases[name]
    if (alias) column.title = alias
    const comment = fieldComments[name]
    if (comment) column.description = comment
    const values = fieldValueMaps[name]
    if (values) column['quac:values'] = values
    const valueRelation = fieldValueRelations[name]
    if (valueRelation) column['quac:value_relation'] = valueRelation
    const relationReference = fieldRelationReferences[name]
    if (relationReference) column['quac:relation_reference'] = relationReference
    const attachment = fieldAttachments[name]
    if (attachment) column['quac:attachment'] = attachmentToJson(attachment)
    const editRule = fieldEditRules[name]
    // QGIS never lets a virtual field be edited (`QgsFields::OriginExpression`).
    if (editRule?.readOnly || virtualField) column['quac:editable'] = false
    if (editRule?.defaultValue) column['quac:default'] = defaultToJson(editRule.defaultValue)
    else if (editRule?.defaultExpression) {
      column['quac:default'] = { kind: 'expression', expression: editRule.defaultExpression.expression, on_update: editRule.defaultExpression.onUpdate }
    }
    if (editRule?.notNull || editRule?.unique || editRule?.constraintExpression) {
      const { constraintExpression } = editRule
      column['quac:constraints'] = {
        ...(editRule.notNull ? { not_null: editRule.notNull } : {}),
        ...(editRule.unique ? { unique: editRule.unique } : {}),
        ...(constraintExpression ? { expression: constraintExpressionToJson(constraintExpression) } : {})
      }
    }
    if (editRule?.hidden) column['quac:hidden'] = true
    if (editRule?.notSearchable) column['quac:searchable'] = false
    if (editRule?.reuseLastValue) column['quac:reuse_last_value'] = true
    else if (editRule?.reuseLastValueOff) column['quac:reuse_last_value'] = false
    if (editRule?.duplicatePolicy) column['quac:duplicate_policy'] = editRule.duplicatePolicy
    if (editRule?.checkbox) {
      const { checkedValue, uncheckedValue, showStoredValue, allowNull } = editRule.checkbox
      column['quac:checkbox'] = {
        ...(checkedValue ? { checked: checkedValue } : {}),
        ...(uncheckedValue !== null ? { unchecked: uncheckedValue } : {}),
        ...(showStoredValue ? { show_stored: true as const } : {}),
        ...(allowNull ? { allow_null: true as const } : {})
      }
    }
    if (editRule?.range) column['quac:range'] = { ...editRule.range }
    if (editRule?.dateFormat) column['quac:date_format'] = editRule.dateFormat
    if (editRule?.displayFormat) column['quac:display_format'] = editRule.displayFormat
    if (editRule?.calendarPopup === false) column['quac:calendar_popup'] = false
    if (editRule?.colour) column['quac:color'] = true
    if (editRule?.uniqueValues) column['quac:unique_values'] = editRule.uniqueValues.editable ? { editable: true } : {}
    const icon = fieldIcons[name]
    if (icon) column['quac:icon'] = icon
    const control = fieldControls[name]
    if (control) column['quac:control'] = control
    const noData = fieldNoData[name]
    if (noData) column['quac:no_data'] = noData
    if (editRule?.labelOnTop) column['quac:label_on_top'] = true
    if (editRule?.multiline) column['quac:multiline'] = true
    if (editRule?.html) column['quac:html'] = true
    if (editRule?.aliasExpression) column['quac:title_expression'] = editRule.aliasExpression
    if (editRule?.commentExpression) column['quac:description_expression'] = editRule.commentExpression
    if (formLayout) {
      const placed = placedFields.get(name)
      if (!placed) column['quac:in_form'] = false
      else if (placed.visibleWhen.length > 0) column['quac:visible_when'] = [...placed.visibleWhen]
      if (placed?.section?.length) column['quac:form_section'] = [...placed.section]
      if (placed?.section?.length && placed.sectionCollapsed?.includes(true)) column['quac:form_section_collapsed'] = [...placed.sectionCollapsed]
      if (placed?.section?.length && placed.sectionColor?.some((color) => color !== null)) column['quac:form_section_color'] = [...placed.sectionColor]
      if (placed?.editableWhen) column['quac:editable_when'] = placed.editableWhen
      if (placed?.showLabel === false) column['quac:show_label'] = false
    }
    const hiddenFrom: TableColumnServerService[] = []
    if (serverHiddenFields?.wms.includes(name)) hiddenFrom.push('wms')
    if (serverHiddenFields?.wfs.includes(name)) hiddenFrom.push('wfs')
    if (hiddenFrom.length > 0) column['quac:qgis_server_hidden'] = hiddenFrom
    const leftOut = fieldRulesLeftOut[name]
    if (leftOut?.length) column['quac:rules_left_out'] = leftOut.map(ruleLeftOutToJson)
    if (virtualField) column['quac:computed'] = { expression: virtualField.expression }
    // QGIS holds a virtual field's value rounded to its precision and text cut to its length, so the column says both, as QGIS gives them on the server route.
    return virtualField ? withFieldSize(column, virtualField.length, virtualField.precision) : column
  })
}

/**
 * The `QMetaType` numbers a virtual field's `type` saves, as the Qt type names
 * `mapQtTypeToStacTableType` reads (`QMetaType::Type`, Qt's `qmetatype.h`).
 */
const QT_TYPE_NAMES: Record<number, string> = {
  1: 'bool',
  2: 'int',
  4: 'qlonglong',
  6: 'double',
  10: 'QString',
  14: 'QDate',
  15: 'QTime',
  16: 'QDateTime',
  38: 'float'
}

/** A virtual field's column type, from the type the project saves for it, or undefined where it saves none. */
function virtualFieldType(field: VirtualField): string | undefined {
  const qtType = field.type !== null && Object.hasOwn(QT_TYPE_NAMES, field.type) ? QT_TYPE_NAMES[field.type]! : ''
  return mapQtTypeToStacTableType(qtType, field.typeName)
}

/**
 * A layer's field rules its Collection leaves out: those its parsing left out
 * (`fieldRulesLeftOut`), then each Value Relation whose lookup layer is not
 * in the catalogue, which `quac:value_relation` therefore does not name, then
 * each Relation Reference with no relation, as a widget left out. The
 * lookup is not named either: it may be a layer the project leaves out of WMS.
 */
function fieldRulesLeftOutOf(
  layer: LayerEntry,
  valueRelations: Readonly<Record<string, TableColumnValueRelation>> | undefined,
  relationReferences: Readonly<Record<string, TableColumnRelationReference>> | undefined
): Record<string, FieldRuleLeftOut[]> {
  const leftOut = nameRecord<FieldRuleLeftOut[]>()
  for (const [field, rules] of Object.entries(layer.fieldRulesLeftOut ?? {})) leftOut[field] = [...rules]
  for (const field of Object.keys(layer.fieldValueRelations)) {
    if (valueRelations?.[field]) continue
    (leftOut[field] ??= []).push({ rule: 'value_relation', text: null })
  }
  for (const field of Object.keys(layer.fieldRelationReferences ?? {})) {
    if (relationReferences?.[field]) continue
    (leftOut[field] ??= []).push({ rule: 'widget', text: 'RelationReference' })
  }
  return leftOut
}

/** A left-out field rule as `quac:rules_left_out` stores it: a blank text is left off. */
function ruleLeftOutToJson(rule: FieldRuleLeftOut): TableColumnRuleLeftOut {
  return {
    rule: rule.rule,
    ...(rule.text ? { text: rule.text } : {}),
    ...(rule.strength ? { strength: rule.strength } : {})
  }
}

/** A field's constraint expression as `quac:constraints` stores it: a description the source left blank is left off. */
function constraintExpressionToJson(constraint: FieldConstraintExpression): NonNullable<TableColumnConstraints['expression']> {
  return {
    expression: constraint.expression,
    ...(constraint.description ? { description: constraint.description } : {}),
    strength: constraint.strength
  }
}

/** A field's default value as `quac:default` stores it. */
function defaultToJson(defaultValue: FieldDefaultValue): TableColumnDefault {
  switch (defaultValue.kind) {
    case 'now': return { kind: 'now', on_update: defaultValue.onUpdate }
    case 'uuid': return { kind: 'uuid', format: defaultValue.format, on_update: defaultValue.onUpdate }
    case 'fixed': return { kind: 'fixed', value: defaultValue.value, on_update: defaultValue.onUpdate }
  }
}

/**
 * Whether an Attachment widget's default folder is a path relative to the
 * project, and not a path on the computer that saved it, such as
 * `/srv/photos`, `C:\\Survey` or `~/photos`, a network share or an address.
 * QGIS's folder picker saves an absolute path, which would publish the
 * computer's folder names.
 */
export function isProjectRelativeFolder(folder: string): boolean {
  return !/^(?:[/\\~]|[A-Za-z][A-Za-z0-9+.-]*:)/.test(folder.trim())
}

/**
 * A field's Attachment widget as `quac:attachment` stores it. A member
 * the source said nothing about is left off rather than written null, and a
 * default folder that is not relative to the project is left off.
 */
function attachmentToJson(attachment: FieldAttachment): TableColumnAttachment {
  return {
    ...(attachment.viewer ? { viewer: attachment.viewer } : {}),
    ...(attachment.filter ? { filter: attachment.filter } : {}),
    ...(attachment.defaultRoot && isProjectRelativeFolder(attachment.defaultRoot) ? { default_root: attachment.defaultRoot } : {}),
    relative_storage: attachment.relativeStorage,
    ...(attachment.naming ? { naming: attachment.naming } : {}),
    ...(attachment.maxLongSide ? { max_long_side: attachment.maxLongSide } : {}),
    ...(attachment.maxShortSide ? { max_short_side: attachment.maxShortSide } : {}),
    ...(attachment.storage ? { storage: storageToJson(attachment.storage) } : {}),
    ...(attachment.defaultRootExpression ? { default_root_expression: attachment.defaultRootExpression } : {}),
    ...(attachment.viewerExpression ? { viewer_expression: attachment.viewerExpression } : {}),
    ...(attachment.link ? { link: attachment.link } : {}),
    ...(attachment.showPath === false ? { show_path: false as const } : {}),
    ...(attachment.showButton === false ? { show_button: false as const } : {}),
    ...(attachment.viewerWidth ? { viewer_width: attachment.viewerWidth } : {}),
    ...(attachment.viewerHeight ? { viewer_height: attachment.viewerHeight } : {})
  }
}

/** An Attachment widget's external storage as `quac:attachment` stores it: the address only where no expression gives it, as QGIS uses the expression where it has one. */
function storageToJson(storage: NonNullable<FieldAttachment['storage']>): NonNullable<TableColumnAttachment['storage']> {
  return {
    type: storage.type,
    ...(storage.urlExpression ? { url_expression: storage.urlExpression } : storage.url ? { url: storage.url } : {})
  }
}

/**
 * The narrowest type holding values of both types: `int` and `long` make
 * `long`, a whole number and a fraction make `double`, a date and a timestamp
 * make `timestamp`, and any other pair makes `string`.
 */
function widenTableType(a: TableColumnType, b: TableColumnType): TableColumnType {
  if (a === b) return a
  const pair = new Set([a, b])
  if (pair.has('double') && (pair.has('int') || pair.has('long'))) return 'double'
  if (pair.has('int') && pair.has('long')) return 'long'
  if (pair.has('date') && pair.has('timestamp')) return 'timestamp'
  return 'string'
}

/** The range of a 32-bit integer, the values an `int` column holds. */
const INT32_MIN = -(2 ** 31)
const INT32_MAX = 2 ** 31 - 1

function inferTableType(value: unknown): TableColumnType {
  if (typeof value === 'boolean') return 'boolean'
  if (typeof value === 'number') {
    if (!Number.isInteger(value)) return 'double'
    return value >= INT32_MIN && value <= INT32_MAX ? 'int' : 'long'
  }
  if (typeof value === 'string') {
    // ISO-8601 date or datetime sniffing — strict to avoid false positives.
    if (/^\d{4}-\d{2}-\d{2}([T ]\d{2}:\d{2}(:\d{2}(\.\d+)?)?(Z|[+-]\d{2}:?\d{2})?)?$/.test(value)) {
      return value.length > 10 ? 'timestamp' : 'date'
    }
    return 'string'
  }
  return 'string'
}
