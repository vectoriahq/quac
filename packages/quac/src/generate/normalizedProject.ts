import { readFieldControl } from '../model/fieldControl.ts'
import { readHttpsAddress } from '../model/fieldIconAddress.ts'
import { isComputerPath } from '../parse/parsePrintLayouts.ts'
import { declareQuacExtension } from '../model/quacExtension.ts'
import { STAC_VERSION } from '../model/Stac.ts'
import { PROJ_CODE, PROJECTION_EXTENSION } from '../model/stacProjection.ts'
import { collectCatalogueCollections } from '../model/stacTreeWalk.ts'
import { readNonBlank } from '../util/nonBlankText.ts'
import { nameRecord } from '../util/nameRecord.ts'

import type { EditLock, LayerLocks, PrintLayoutTemplate, LockedEdit, FieldAttachment, FieldCheckbox, FieldConstraintExpression, FieldDefaultExpression, FieldDefaultValue, FieldEditRule, FieldFixedValue, FieldRange, FieldUniqueValues, FormLayoutField, FormLayoutItem, LayerAction, RelationEditorButton, LayerFormLayout, LayerScaleRange, ProjectMeasurement } from '../model/QgsProject.ts'
import type { CollectionAction, CollectionFormItem, StacAsset, StacCatalog, StacCollection, StacExtent, StacLink, StacProvider, TableColumn, TableColumnAttachment, TableColumnDataType, TableColumnRuleLeftOut, TableColumnType, TableColumnRelationReference, TableColumnValue, TableColumnValueRelation, CollectionGeometryOptions } from '../model/Stac.ts'

/**
 * Source-agnostic intermediate model + the single STAC generator that
 * consumes it.
 *
 * Both source pipelines — the static `.qgs` path (QgsProject) and the live
 * QGIS Server path (WmsProject) — project their model into a
 * `NormalizedProject`, then hand it to `generateStacFromNormalized`. All the
 * shared tree-walk / catalog / collection / link assembly is here once;
 * the per-source wording, id fallbacks, bbox field names, `table:columns`
 * derivation and asset shapes are resolved by the source adapters *before*
 * they build the normalized tree, so this core has no source
 * conditionals.
 *
 * This is the convergence point for the STAC data-model direction: new
 * source types only need a `*ToNormalized` adapter, not a fresh generator.
 */

/**
 * STAC extension URL for the Table extension. Pinned to the version we wrote
 * against — changes here imply schema review since the extension is still
 * maturing.
 */
export const TABLE_EXTENSION = 'https://stac-extensions.github.io/table/v1.4.0/schema.json'

/** STAC extension URL for the Vector extension, whose `vector:geometry_types` a Collection carries. */
export const VECTOR_EXTENSION = 'https://stac-extensions.github.io/vector/v0.1.0/schema.json'

/**
 * The key a Collection takes for the relations that make it a related dataset
 * rather than a map layer (`packages/quac/spec/README.md`). Its value is
 * an array, because one set of records can hang off more than one parent.
 */
export const QUAC_RELATED_TO_FIELD = 'quac:related_to'

/**
 * The key a Collection takes when its source keeps it out of the legend: a QGIS
 * layer's Private flag (`packages/quac/spec/README.md`). Written only as
 * `true`.
 */
export const QUAC_PRIVATE_FIELD = 'quac:private'

/**
 * The key a Collection takes for the edits its source locks: `{ add?,
 * attributes?, geometry?, delete? }`, each `true` or `{ expression }`. Written
 * only where the source locks an edit.
 */
export const QUAC_LOCKS_FIELD = 'quac:locks'

/**
 * The key a Collection takes for the filters its source sets up: a list of
 * `{ field, name? }`, in the source's order. Written only where it sets one.
 */
export const QUAC_FILTERS_FIELD = 'quac:filters'
export const QUAC_LEGEND_IMAGE_FIELD = 'quac:legend_image'

/**
 * The key a Collection takes for the icon drawn beside its name: an `https://`
 * address, the same form as a column's `quac:icon`.
 */
export const QUAC_ICON_FIELD = 'quac:icon'

/**
 * The key a Collection takes for the message shown once a feature is added to
 * it: text that may hold HTML markup.
 */
export const QUAC_ADDED_MESSAGE_FIELD = 'quac:added_message'

/**
 * The key a Collection takes for its map tip: HTML holding QGIS expressions
 * between `[%` and `%]`, which a reader fills in for a feature.
 */
export const QUAC_MAP_TIP_FIELD = 'quac:map_tip'

/**
 * The key a Collection takes for the source's settings for a new or edited
 * geometry: `{ precision?, remove_duplicate_nodes?, checks?, allowed_gaps? }`.
 */
export const QUAC_GEOMETRY_OPTIONS_FIELD = 'quac:geometry_options'

/**
 * The key a Collection takes for whether the source opens its form once a
 * feature is added: `hide` or `show`, absent where each user's own setting
 * decides.
 */
export const QUAC_FORM_ON_ADD_FIELD = 'quac:form_on_add'

/**
 * The key a Collection takes for the layer's Open URL actions: a list of
 * `{ name, address, short_name?, icon?, scopes?, editable_only? }`, each
 * address text holding QGIS expressions between `[%` and `%]`.
 */
export const QUAC_ACTIONS_FIELD = 'quac:actions'

/** The key a `table:columns` entry takes where the source works the column's value out and never stores it. */
export const QUAC_COMPUTED_FIELD = 'quac:computed'

/**
 * The key a Collection takes for the QGIS expression whose value names each
 * feature, where the source's display name is an expression rather than one
 * field (`quac:display_field`).
 */
export const QUAC_DISPLAY_EXPRESSION_FIELD = 'quac:display_expression'

/**
 * The key a Collection takes for the area and distance units its source gives
 * `$area`, `$length` and `$perimeter` in: `{ area_unit, distance_unit }`, each
 * the name QGIS saves.
 */
export const QUAC_MEASUREMENT_FIELD = 'quac:measurement'

/**
 * The key a Collection takes for the fields its source's form layout places, in
 * the layout's order: a QGIS Drag and Drop Designer form
 * (`packages/quac/spec/README.md`). A Collection whose source has no such layout has no such field.
 */
export const QUAC_FORM_ORDER_FIELD = 'quac:form_order'

/**
 * The key a Collection takes for the items its source's form layout places
 * besides fields and containers, in the layout's order: a QGIS Drag and Drop
 * Designer form's Text, HTML and Spacer Widgets (`packages/quac/spec/README.md`).
 * Written only where the layout places one.
 */
export const QUAC_FORM_ITEMS_FIELD = 'quac:form_items'

/**
 * The key a group Catalog takes when its source shows only one of its children
 * at a time: a QGIS mutually exclusive group. Written only when true.
 */
export const QUAC_MUTUALLY_EXCLUSIVE_FIELD = 'quac:mutually_exclusive'

/**
 * The key a top-level Catalog takes for the box its source's author saved the
 * map showing, in WGS84, as STAC writes a bbox.
 */
const INITIAL_VIEW_FIELD = 'quac:initial_view'

/**
 * The key a top-level Catalog takes for the id of the Collection its source
 * names as the one the map opens with as the active layer.
 */
export const QUAC_ACTIVE_COLLECTION_FIELD = 'quac:active_collection'
/** The project's print layouts, on the top-level Catalog: each as its name and its QGIS layout template. */
export const QUAC_PRINT_LAYOUTS_FIELD = 'quac:print_layouts'
/** The colour the source names as its brand, on the top-level Catalog, as `#rrggbb`. */
export const QUAC_BRAND_COLOR_FIELD = 'quac:brand_color'
/** The key a top-level Catalog lists the source's layers left out of it under, each with its id, title and reason. */
export const QUAC_LEFT_OUT_FIELD = 'quac:left_out'

/** The top-level Catalog's field listing the logo variables that write no `icon` link, and why. */
export const QUAC_LOGO_LEFT_OUT_FIELD = 'quac:logo_left_out'
/** The key an `icon` link takes for the theme its image is for: `dark` for the logo shown in a dark theme. */
export const QUAC_THEME_FIELD = 'quac:theme'
/**
 * The field holding the source's variables whose names start with `quac_`, by
 * name: on the top-level Catalog the project's, other than the logo's, and on
 * a Collection the layer's, other than those QUAC reads for a setting of its
 * own.
 */
export const QUAC_VARIABLES_FIELD = 'quac:variables'
/** The start of the name of every variable `quac:variables` holds. */
export const QUAC_VARIABLE_PREFIX = 'quac_'

/**
 * One relation a Collection declares in `quac:related_to`: the parent
 * Collection its records hang off, the field pair(s) joining them, and the name
 * the relation is shown under.
 */
export interface CollectionRelation {
  /** The relation's id within its catalogue. */
  id: string
  /** Display name for the relation; empty when the source declares none. */
  name: string
  /** Id of the Collection holding the parent records. */
  parentCollectionId: string
  /** The field pairs joining this Collection to the parent. Several make one composite key. */
  fields: CollectionRelationField[]
  /**
   * `composition` where the source makes this Collection's records part of
   * their parent, so deleting the parent deletes them; absent for an association.
   */
  strength?: 'composition'
}

/** One field on each side of a relation's join. */
export interface CollectionRelationField {
  /** Field name on the parent Collection. */
  parent: string
  /** Field name on the Collection holding the relation. */
  child: string
}

/** Bounding box in WGS84, CRS-free — the shape both source bboxes normalise to. */
export interface NormalizedBbox {
  xmin: number
  ymin: number
  xmax: number
  ymax: number
}

/** A node in the normalized tree — either a group container or a leaf layer. */
export type NormalizedNode = NormalizedGroup | NormalizedLayer

export interface NormalizedGroup {
  kind: 'group'
  /** Slugified catalog id — the adapter has already applied any 'group' fallback. */
  id: string
  /**
   * Raw group title (may be empty). The generator uses `title || undefined`
   * for the catalog's `title`, and the raw value for the child link's title —
   * matching the two source pipelines' original behaviour.
   */
  title: string
  /** Fully-built catalog description (source-specific wording resolved by the adapter). */
  description: string
  /** True when the source shows only one of its children at a time. */
  mutuallyExclusive?: boolean
  children: NormalizedNode[]
}

/**
 * The names QGIS Server gives a layer: its WMS layer name, and its WFS type
 * name where the project publishes it for WFS. Null where the route does not
 * know a name.
 */
export interface QgisServerNames {
  wmsName: string | null
  wfsTypeName: string | null
}

export interface NormalizedLayer {
  kind: 'layer'
  /** Collection id. */
  id: string
  /** Collection title — also used verbatim as the child link's title. */
  title: string
  /** Fully-built collection description. */
  description: string
  /** WGS84 bbox; null falls back to the world extent in `buildStacExtent`. */
  bbox: NormalizedBbox | null
  /** The geometry type as QGIS names it, written as `quac:geometry_type`. */
  geometryType: string | null
  /**
   * Every geometry type, in order, for a Collection made from QGIS's per-shape
   * layers, written as `quac:geometry_type` in place of `geometryType`.
   */
  geometryTypes?: readonly string[] | null
  /**
   * The WKB type names the layer's features take, such as `MultiPolygon` or
   * `PointZ`: one for most layers, one per shape for a file the project splits
   * into a layer per shape. Written as `vector:geometry_types` where each is a
   * GeoJSON type. Empty or absent where the source does not give them.
   */
  wkbTypes?: readonly string[]
  /** The names QGIS Server gives the layer, written as `quac:qgis_server_wms_name` and `quac:qgis_server_wfs_type_name`. */
  qgisServerNames?: QgisServerNames | null
  /** Already-derived `table:columns`; empty array omits the Table extension. */
  tableColumns: TableColumn[]
  /** Already-built STAC assets for this layer. */
  assets: Record<string, StacAsset>
  /** Free-text keywords the source declares; omitted from the Collection when empty. */
  keywords?: string[]
  /** SPDX identifier or free text the source declares; falls back to `'other'` when absent. */
  license?: string | null
  /** The licence's text where `license` is `other` and no `license` link carries it; omitted where null or absent. */
  licenseText?: string | null
  /** Who produced, licensed or hosts this layer's data, beyond the project-wide defaults. */
  providers?: StacProvider[]
  /** When the source says its description of the layer was created, as an ISO 8601 UTC time; omitted when it does not. */
  created?: string
  /** When the source says its description of the layer was last changed, as an ISO 8601 UTC time; omitted when it does not. */
  updated?: string
  /** Temporal range the source declares; falls back to the open interval when absent. */
  temporalInterval?: [string | null, string | null] | null
  displayField: string | null
  /** Emitted as `quac:display_expression`: the expression whose value names each feature, as the source wrote it. */
  displayExpression?: string | null
  /**
   * Whether the source has this layer switched on. Records the project author's
   * intent, so a source that declares none of it — a bare WFS service or a
   * folder of files — passes null and the field is left off the
   * Collection entirely.
   */
  visibilityChecked: boolean | null
  /**
   * Emits `quac:editable` when non-null. The WMS path passes null because
   * GetProjectSettings doesn't expose readOnly, so it omits the field.
   */
  editable: boolean | null
  /**
   * Emits `quac:identifiable` when non-null: false means the layer can be shown on
   * the map but never become the active layer. A source with no such
   * declaration leaves it off.
   */
  identifiable?: boolean | null
  /**
   * The scales the source draws the layer between. Emitted as
   * `quac:min_scale` and `quac:max_scale`, each only when it sets a limit.
   */
  scaleRange?: LayerScaleRange | null
  /**
   * The opacity the source draws the layer at, from 0 to 1. Emitted as
   * `quac:opacity` when non-null; a source with no author behind it leaves it off.
   */
  opacity?: number | null
  /**
   * Relations with this layer as the child. Emitted as
   * `quac:related_to`; a layer with none has no such field.
   */
  relatedTo?: CollectionRelation[]
  /** Emitted as `quac:private` when true: the source keeps the layer out of its legend. */
  isPrivate?: boolean
  /** Emitted as `quac:legend_image`: the image the source shows in place of the layer's legend, as a `data:` URL. */
  legendImage?: string | null
  /** Emitted as `quac:icon`: the `https://` address of the icon drawn beside the layer's name. */
  icon?: string | null
  /** Emitted as `quac:added_message`: the message shown once a feature is added, as the source wrote it. */
  addedMessage?: string | null
  /** Emitted as `quac:geometry_options`: the source's settings for a new or edited geometry. */
  geometryOptions?: CollectionGeometryOptions
  /** Emitted as `quac:variables` where it holds one: the layer's own `quac_` variables, by name. */
  variables?: Record<string, string>
  /** Emitted as `quac:form_on_add`: whether the source opens the form once a feature is added. */
  formOnAdd?: 'hide' | 'show' | null
  /** Emitted as `quac:map_tip`: the template of the layer's map tip, as the source wrote it. */
  mapTip?: string | null
  /** Emitted as `quac:actions` where the source has an Open URL action. */
  actions?: LayerAction[]
  /** Emitted as `quac:locks` where it locks an edit. */
  locks?: LayerLocks
  /** Emitted as `quac:filters` where the source sets one up. */
  filters?: CollectionFilter[]
  /**
   * The names of the fields the source's form layout places, in its order.
   * Emitted as `quac:form_order`; absent for a source with no form layout.
   */
  formOrder?: string[]
  /**
   * The items the source's form layout places besides fields and containers,
   * in its order. Emitted as `quac:form_items`; absent where it places none.
   */
  formItems?: FormLayoutItem[]
  /**
   * Source-declaring fields copied straight onto the Collection, such as
   * the `quac:wfs_*` keys the profile defines. Omitted keys simply don't appear on the
   * Collection.
   */
  vendorFields?: Record<string, unknown>
  links?: StacLink[]
  extensions?: string[]
}

export interface NormalizedProject {
  /** Slugified catalog id — adapter has applied any project-level fallback. */
  id: string
  /** Raw project title; the catalog's `title` becomes `title || undefined`. */
  title: string
  /** Fully-built top-level catalog description. */
  description: string
  /** Catalog-level WGS84 bbox, covering the data; null omits the extent entirely. */
  bbox: NormalizedBbox | null
  /**
   * The WGS84 box the source's author saved the map showing. A different fact
   * from `bbox`; null or absent where the source saves no view.
   */
  initialView?: NormalizedBbox | null
  /**
   * The id of the Collection the source names as the map's opening active
   * layer. Written only where the tree holds a Collection with that id; null
   * or absent where the source names none.
   */
  activeCollectionId?: string | null
  /** Vendor-namespaced fields copied straight onto the top-level Catalog. */
  vendorFields?: Record<string, unknown>
  /** Links the top-level Catalog carries after its own, such as its logo's `icon` links. */
  links?: StacLink[]
  /**
   * Project-wide providers — the project's own author, say — written on the
   * top-level Catalog as the project's own, and merged onto every Collection
   * the tree produces, alongside whatever that layer declares of its own.
   */
  providers?: StacProvider[]
  /** Ordered top-level tree (the source root group's children, flattened one level). */
  nodes: NormalizedNode[]
}

/**
 * Records where a catalogue came from as the Catalog's `self` link, so the
 * document says it rather than a reader holding it alongside. Sources with no
 * address of their own leave it off.
 */
export function withSelfLink(catalogue: StacCatalog, selfHref: string | undefined): StacCatalog {
  if (!selfHref) return catalogue
  catalogue.links = [
    ...catalogue.links.filter((link) => link.rel !== 'self'),
    { rel: 'self', href: selfHref, type: 'application/json' }
  ]
  return catalogue
}

/**
 * Builds a STAC Catalog tree from a NormalizedProject, listing the QUAC schema
 * in `stac_extensions` where `declareQuacExtension` says:
 *   NormalizedProject   → top-level Catalog
 *   group nodes         → nested Catalogs
 *   layer nodes         → Collections
 */
export function generateStacFromNormalized(project: NormalizedProject): StacCatalog {
  const { collections, catalogs, links } = walkNodes(project.nodes, project.providers ?? [], './')

  const catalog: StacCatalog = {
    type: 'Catalog',
    stac_version: STAC_VERSION,
    id: project.id,
    title: project.title || undefined,
    description: project.description,
    providers: project.providers && project.providers.length > 0 ? project.providers.map((provider) => ({ ...provider })) : undefined,
    links: [
      { rel: 'self', href: './catalog.json', type: 'application/json' },
      { rel: 'root', href: './catalog.json', type: 'application/json' },
      ...links,
      ...(project.links ?? [])
    ]
  }

  if (project.bbox) {
    catalog['extent'] = buildStacExtent(project.bbox)
  }

  if (project.initialView) {
    const { xmin, ymin, xmax, ymax } = project.initialView
    catalog[INITIAL_VIEW_FIELD] = [xmin, ymin, xmax, ymax]
  }

  for (const [key, value] of Object.entries(project.vendorFields ?? {})) {
    catalog[key] = value
  }

  if (collections.length > 0) catalog.collections = collections
  if (catalogs.length > 0) catalog.catalogs = catalogs

  const activeCollectionId = project.activeCollectionId
  if (activeCollectionId && collectCatalogueCollections(catalog).some((collection) => collection.id === activeCollectionId)) {
    catalog[QUAC_ACTIVE_COLLECTION_FIELD] = activeCollectionId
  }

  return declareQuacExtension(catalog)
}

interface WalkResult {
  catalogs: StacCatalog[]
  collections: StacCollection[]
  links: StacLink[]
}

/**
 * Every relative href in the catalogue starts from the top-level document, the
 * one document that holds the whole tree. `folder` is where the Catalog
 * holding `nodes` would sit as a file of its own, relative to that document:
 * `./` for the top level and `./catalogs/<id>/` for a group, nested group by
 * group.
 */
function walkNodes(nodes: NormalizedNode[], defaultProviders: StacProvider[], folder: string): WalkResult {
  const collections: StacCollection[] = []
  const catalogs: StacCatalog[] = []
  const links: StacLink[] = []

  for (const node of nodes) {
    if (node.kind === 'layer') {
      const collection = buildCollection(node, defaultProviders, folder)
      collections.push(collection)
      links.push({
        rel: 'child',
        href: `${folder}collections/${collection.id}.json`,
        type: 'application/json',
        title: collection.title
      })
    } else {
      const groupFolder = `${folder}catalogs/${node.id}/`
      const sub = walkNodes(node.children, defaultProviders, groupFolder)
      const subCatalog: StacCatalog = {
        type: 'Catalog',
        stac_version: STAC_VERSION,
        id: node.id,
        title: node.title || undefined,
        description: node.description,
        links: [
          { rel: 'self', href: `${groupFolder}catalog.json`, type: 'application/json' },
          { rel: 'parent', href: `${folder}catalog.json`, type: 'application/json' },
          { rel: 'root', href: './catalog.json', type: 'application/json' },
          ...sub.links
        ]
      }
      if (node.mutuallyExclusive) subCatalog[QUAC_MUTUALLY_EXCLUSIVE_FIELD] = true
      if (sub.collections.length > 0) subCatalog.collections = sub.collections
      if (sub.catalogs.length > 0) subCatalog.catalogs = sub.catalogs
      catalogs.push(subCatalog)
      links.push({
        rel: 'child',
        href: `${groupFolder}catalog.json`,
        type: 'application/json',
        title: node.title
      })
    }
  }

  return { collections, catalogs, links }
}

function buildCollection(layer: NormalizedLayer, defaultProviders: StacProvider[], folder: string): StacCollection {
  const stacExtensions: string[] = [...(layer.extensions ?? [])]
  if (layer.tableColumns.length > 0) {
    stacExtensions.push(TABLE_EXTENSION)
  }

  const vectorGeometryTypes = geoJsonGeometryTypes(layer.wkbTypes ?? [])
  if (vectorGeometryTypes) stacExtensions.push(VECTOR_EXTENSION)
  if (Object.values(layer.assets).some((asset) => typeof asset[PROJ_CODE] === 'string')) stacExtensions.push(PROJECTION_EXTENSION)

  const summaries: Record<string, unknown> = {}
  const geometryTypes = layer.geometryTypes ?? (layer.geometryType ? [layer.geometryType] : [])
  if (geometryTypes.length > 0) summaries['quac:geometry_type'] = [...geometryTypes]

  const providers = withProducersMerged([...defaultProviders, ...(layer.providers ?? [])])

  const collection: StacCollection = {
    type: 'Collection',
    stac_version: STAC_VERSION,
    id: layer.id,
    title: layer.title,
    description: layer.description,
    license: layer.license ?? 'other',
    providers: providers.length > 0 ? providers : undefined,
    extent: buildStacExtent(layer.bbox, layer.temporalInterval ?? undefined),
    summaries: Object.keys(summaries).length > 0 ? summaries : undefined,
    assets: layer.assets,
    links: [
      { rel: 'self', href: `${folder}collections/${layer.id}.json`, type: 'application/json' },
      { rel: 'parent', href: `${folder}catalog.json`, type: 'application/json' },
      { rel: 'root', href: './catalog.json', type: 'application/json' },
      ...(layer.links ?? [])
    ]
  }

  if (layer.keywords && layer.keywords.length > 0) collection['keywords'] = layer.keywords
  if (layer.licenseText) collection['quac:license_text'] = layer.licenseText
  if (layer.created) collection['created'] = layer.created
  if (layer.updated) collection['updated'] = layer.updated

  // Per-layer source declarations that STAC core does not model. Attached
  // directly on the Collection (not under summaries) since they're single
  // values per layer, not facet ranges.
  if (layer.displayField) collection['quac:display_field'] = layer.displayField
  if (layer.displayExpression) collection[QUAC_DISPLAY_EXPRESSION_FIELD] = layer.displayExpression
  if (layer.visibilityChecked !== null) collection['quac:visibility_checked'] = layer.visibilityChecked
  if (layer.editable !== null) collection['quac:editable'] = layer.editable
  if (layer.identifiable != null) collection['quac:identifiable'] = layer.identifiable
  if (layer.scaleRange?.minScale) collection['quac:min_scale'] = layer.scaleRange.minScale
  if (layer.scaleRange?.maxScale) collection['quac:max_scale'] = layer.scaleRange.maxScale
  if (layer.opacity != null) collection['quac:opacity'] = layer.opacity

  // A Collection with this is a related dataset rather than a map layer,
  // and the field states what its records hang off.
  if (layer.relatedTo && layer.relatedTo.length > 0) {
    collection[QUAC_RELATED_TO_FIELD] = layer.relatedTo.map(relationToJson)
  }

  if (layer.isPrivate) collection[QUAC_PRIVATE_FIELD] = true
  if (layer.locks && Object.keys(layer.locks).length > 0) collection[QUAC_LOCKS_FIELD] = { ...layer.locks }
  if (layer.filters && layer.filters.length > 0) {
    collection[QUAC_FILTERS_FIELD] = layer.filters.map(({ field, name }) => (name ? { field, name } : { field }))
  }
  if (layer.legendImage) collection[QUAC_LEGEND_IMAGE_FIELD] = layer.legendImage
  if (layer.icon) collection[QUAC_ICON_FIELD] = layer.icon
  if (layer.addedMessage) collection[QUAC_ADDED_MESSAGE_FIELD] = layer.addedMessage
  if (layer.geometryOptions) collection[QUAC_GEOMETRY_OPTIONS_FIELD] = layer.geometryOptions
  if (layer.variables && Object.keys(layer.variables).length > 0) collection[QUAC_VARIABLES_FIELD] = { ...layer.variables }
  if (layer.formOnAdd) collection[QUAC_FORM_ON_ADD_FIELD] = layer.formOnAdd
  if (layer.mapTip) collection[QUAC_MAP_TIP_FIELD] = layer.mapTip
  if (layer.actions && layer.actions.length > 0) collection[QUAC_ACTIONS_FIELD] = layer.actions.map(actionToJson)
  if (layer.formOrder) collection[QUAC_FORM_ORDER_FIELD] = layer.formOrder
  if (layer.formItems && layer.formItems.length > 0) collection[QUAC_FORM_ITEMS_FIELD] = layer.formItems.map(formItemToJson)

  // Source-declaring vendor fields (`quac:wfs_*`), copied verbatim so a consumer reads the source structurally rather than by
  // sniffing the asset href.
  for (const [key, value] of Object.entries(layer.vendorFields ?? {})) {
    collection[key] = value
  }

  if (stacExtensions.length > 0) collection.stac_extensions = stacExtensions
  if (vectorGeometryTypes) collection['vector:geometry_types'] = vectorGeometryTypes
  if (layer.qgisServerNames?.wmsName) collection['quac:qgis_server_wms_name'] = layer.qgisServerNames.wmsName
  if (layer.qgisServerNames?.wfsTypeName) collection['quac:qgis_server_wfs_type_name'] = layer.qgisServerNames.wfsTypeName
  if (layer.tableColumns.length > 0) collection['table:columns'] = layer.tableColumns.map(withDataType)

  return collection
}

/** The geometry types GeoJSON defines, the only values `vector:geometry_types` takes. */
const GEOJSON_GEOMETRY_TYPES = new Set(['Point', 'MultiPoint', 'LineString', 'MultiLineString', 'Polygon', 'MultiPolygon', 'GeometryCollection'])

/**
 * The GeoJSON geometry types of WKB type names, each once: a name less any Z,
 * M, ZM or 25D suffix, where that is a GeoJSON type. Null where there are no
 * names, or where one has no GeoJSON type, such as `CompoundCurve` or
 * `NoGeometry`, since a list missing it would misstate the layer.
 */
function geoJsonGeometryTypes(wkbTypes: readonly string[]): string[] | null {
  const types = new Set<string>()
  for (const wkbType of wkbTypes) {
    const base = wkbType.replace(/(ZM|Z|M|25D)$/, '')
    if (!GEOJSON_GEOMETRY_TYPES.has(base)) return null
    types.add(base)
  }
  return types.size > 0 ? [...types] : null
}

/**
 * The STAC common metadata data type each column type holds its values in
 * (`commons/common-metadata.md` § Data Types, `radiantearth/stac-spec@master`,
 * read 2026-11-03). `int` is a 32-bit integer, as Qt's `int` and ArcGIS's
 * integer field are; `long` is 64-bit and `double` a 64-bit float.
 */
const DATA_TYPE_BY_COLUMN_TYPE: Record<TableColumnType, TableColumnDataType> = {
  int: 'int32',
  long: 'int64',
  double: 'float64',
  string: 'other',
  boolean: 'other',
  date: 'other',
  time: 'other',
  timestamp: 'other'
}

/**
 * The column with `data_type` written beside its `type`, as the Table
 * extension recommends. A `type` outside `TableColumnType`, such as a QGIS
 * Server type name this package does not map, gets no `data_type`.
 */
export function withDataType(column: TableColumn): TableColumn {
  const type = column.type
  if (!type || !Object.hasOwn(DATA_TYPE_BY_COLUMN_TYPE, type)) return column
  return { ...column, data_type: DATA_TYPE_BY_COLUMN_TYPE[type as TableColumnType] }
}

/** A form item as `quac:form_items` stores it, its place first and `visible_when` written only where it holds an expression. */
function formItemToJson(item: FormLayoutItem): CollectionFormItem {
  const place = {
    type: item.type,
    ...(item.after !== undefined ? { after: item.after } : {}),
    ...(item.label !== undefined ? { label: item.label } : {}),
    ...(item.section?.length ? { section: [...item.section] } : {}),
    ...(item.section?.length && item.sectionCollapsed?.includes(true) ? { section_collapsed: [...item.sectionCollapsed] } : {}),
    ...(item.section?.length && item.sectionColor?.some((color) => color !== null) ? { section_color: [...item.sectionColor] } : {}),
    ...(item.visibleWhen.length > 0 ? { visible_when: [...item.visibleWhen] } : {})
  }
  if (item.type === 'text') return { ...place, type: 'text', text: item.text }
  if (item.type === 'html') return { ...place, type: 'html', html: item.html }
  if (item.type === 'relation') {
    return {
      ...place,
      type: 'relation',
      relation: item.relation,
      buttons: [...item.buttons],
      ...(item.manyToMany ? { many_to_many: item.manyToMany } : {}),
      ...(item.showFirstFeature === false ? { show_first_feature: false as const } : {}),
      ...(item.allowAddWithoutGeometry ? { allow_add_without_geometry: true as const } : {}),
      ...(item.widget ? { widget: item.widget } : {}),
      ...(item.formOnAdd ? { form_on_add: item.formOnAdd } : {}),
      ...(item.linkFilter ? { link_filter: item.linkFilter } : {})
    }
  }
  if (item.type === 'action') return { ...place, type: 'action', action: item.action }
  return { ...place, type: 'spacer', ...(item.line ? { line: true as const } : {}) }
}

/**
 * An Open URL action as `quac:actions` stores it: a member the project leaves
 * blank is left off, `editable_only` is written only as `true`, and an icon
 * that is a path on the computer that saved the project (`isComputerPath`) is
 * left off, as a print layout's path is, since it would publish the
 * computer's folder names and names no file a reader can open.
 */
function actionToJson(action: LayerAction): CollectionAction {
  return {
    ...(action.id ? { id: action.id } : {}),
    name: action.name,
    address: action.address,
    ...(action.shortName ? { short_name: action.shortName } : {}),
    ...(action.icon && !isComputerPath(action.icon) ? { icon: action.icon } : {}),
    ...(action.scopes.length > 0 ? { scopes: [...action.scopes] } : {}),
    ...(action.editableOnly ? { editable_only: true as const } : {})
  }
}

/** The column types a length applies to: text and numbers. */
const SIZED_COLUMN_TYPES: ReadonlySet<string> = new Set(['string', 'int', 'long', 'double'])

/**
 * The column with `quac:length` and `quac:precision` as its data defines the
 * field: a length for a text or number column, a precision for a `double`
 * one, each where it is a whole number above nothing. QGIS gives 0 or -1
 * where the data defines none, and a length for other types too, such as 1
 * for a GeoPackage boolean, which says nothing about the values it holds.
 */
export function withFieldSize(column: TableColumn, length: number | undefined, precision: number | undefined): TableColumn {
  const sized: TableColumn = { ...column }
  const type = column.type ?? ''
  if (SIZED_COLUMN_TYPES.has(type) && isWholeAboveNothing(length)) sized['quac:length'] = length
  if (type === 'double' && isWholeAboveNothing(precision)) sized['quac:precision'] = precision
  return sized
}

function isWholeAboveNothing(value: number | undefined): value is number {
  return Number.isSafeInteger(value) && (value as number) > 0
}

/**
 * Reads `quac:active_collection` back off a Catalog: the id of the Collection
 * the map opens with as the active layer, or null where the source names none.
 */
export function readCatalogueActiveCollection(catalog: StacCatalog): string | null {
  const value: unknown = catalog[QUAC_ACTIVE_COLLECTION_FIELD]
  return typeof value === 'string' && value !== '' ? value : null
}

/**
 * Reads `quac:initial_view` back off a Catalog.
 *
 * Returns null for a Catalog that declares nothing, which is what every source
 * with no saved view behind it publishes. Null means "the source said nothing
 * about where to open", so a caller frames the map its own way rather than
 * reading a missing field as an instruction.
 */
/**
 * Reads `quac:print_layouts` back off a Catalog: each print layout's name and
 * template, in its order. An entry without a string name, or whose template is
 * not a `<Layout>` element, is not read. Empty where the Catalog lists none.
 */
export function readCataloguePrintLayouts(catalog: StacCatalog): PrintLayoutTemplate[] {
  const value: unknown = catalog[QUAC_PRINT_LAYOUTS_FIELD]
  if (!Array.isArray(value)) return []
  return value.flatMap((entry: unknown) => {
    if (!entry || typeof entry !== 'object') return []
    const { name, template } = entry as Record<string, unknown>
    return typeof name === 'string' && typeof template === 'string' && /^<Layout[\s/>]/.test(template) ? [{ name, template }] : []
  })
}

/** The top-level Catalog's `quac:brand_color`, as `#rrggbb` in lower case, or null where it has none or it is not that form. */
export function readCatalogueBrandColor(catalog: StacCatalog): string | null {
  return readHexColor(catalog[QUAC_BRAND_COLOR_FIELD])
}

/** A `#rrggbb` colour in lower case, or null for any other value. */
function readHexColor(value: unknown): string | null {
  return typeof value === 'string' && /^#[0-9a-f]{6}$/i.test(value) ? value.toLowerCase() : null
}

/**
 * The top-level Catalog's `quac:variables`, each variable's value by its name,
 * in the Catalog's order. An entry whose name does not start with `quac_`, or
 * whose value is not text, is not read. Empty where the Catalog holds none.
 */
export function readCatalogueVariables(catalog: StacCatalog): Record<string, string> {
  const value: unknown = catalog[QUAC_VARIABLES_FIELD]
  if (!value || typeof value !== 'object' || Array.isArray(value)) return {}
  return Object.fromEntries(Object.entries(value as Record<string, unknown>).filter((entry): entry is [string, string] => entry[0].startsWith(QUAC_VARIABLE_PREFIX) && typeof entry[1] === 'string'))
}

/**
 * A Collection's `quac:variables`, each of its layer's variables' value by its
 * name, in the Collection's order, read as `readCatalogueVariables` reads the
 * Catalog's. Empty where the Collection holds none.
 */
export function readCollectionVariables(collection: StacCollection | null | undefined): Record<string, string> {
  const value: unknown = collection?.[QUAC_VARIABLES_FIELD]
  if (!value || typeof value !== 'object' || Array.isArray(value)) return {}
  return Object.fromEntries(Object.entries(value as Record<string, unknown>).filter((entry): entry is [string, string] => entry[0].startsWith(QUAC_VARIABLE_PREFIX) && typeof entry[1] === 'string'))
}

/**
 * The top-level Catalog's own author: the name of the first of its `providers`
 * with the `producer` role, which a QGIS project writes from its author. Null
 * where the Catalog lists none.
 */
export function readCatalogueAuthor(catalog: StacCatalog): string | null {
  const providers: unknown = catalog.providers
  if (!Array.isArray(providers)) return null
  for (const provider of providers as unknown[]) {
    if (!provider || typeof provider !== 'object') continue
    const { name, roles } = provider as Record<string, unknown>
    if (typeof name === 'string' && name.trim() !== '' && Array.isArray(roles) && roles.includes('producer')) return name
  }
  return null
}

/** A logo a top-level Catalog links: its address and, where the link gives it, its media type. */
export interface CatalogueLogo {
  href: string
  type?: string
}

/**
 * The logos a top-level Catalog links with `rel: "icon"`: `light`, the first
 * with no `quac:theme`, and `dark`, the first whose `quac:theme` is `dark`.
 * Each is null where the Catalog links none.
 */
export function readCatalogueLogos(catalog: StacCatalog): { light: CatalogueLogo | null, dark: CatalogueLogo | null } {
  const icons = (catalog.links ?? []).filter((link) => link.rel === 'icon' && typeof link.href === 'string' && link.href !== '')
  const logo = (link: StacLink | undefined): CatalogueLogo | null => link ? { href: link.href, ...(typeof link.type === 'string' ? { type: link.type } : {}) } : null
  return {
    light: logo(icons.find((link) => link[QUAC_THEME_FIELD] === undefined)),
    dark: logo(icons.find((link) => link[QUAC_THEME_FIELD] === 'dark'))
  }
}

/** Why a source's layer was left out of its catalogue, as `quac:left_out` gives it. */
export type LeftOutReason = 'outside_folder' | 'not_a_file' | 'holds_credentials' | 'not_opened' | 'not_copied' | 'copy_failed'

const LEFT_OUT_REASONS: ReadonlySet<string> = new Set<LeftOutReason>(['outside_folder', 'not_a_file', 'holds_credentials', 'not_opened', 'not_copied', 'copy_failed'])

/** A layer `quac:left_out` names: the id its Collection would have had, its title, and why it was left out. */
export interface LeftOutLayer {
  id: string
  title: string
  reason: LeftOutReason
}

/**
 * The layers a top-level Catalog lists in `quac:left_out`, in its order. An
 * entry without a string id and title, or with a reason this package does
 * not know, is not read. Empty where the Catalog lists none.
 */
export function readCatalogueLeftOut(catalog: StacCatalog): LeftOutLayer[] {
  const value: unknown = catalog[QUAC_LEFT_OUT_FIELD]
  if (!Array.isArray(value)) return []
  return value.flatMap((entry: unknown) => {
    if (!entry || typeof entry !== 'object') return []
    const { id, title, reason } = entry as Record<string, unknown>
    return typeof id === 'string' && id !== '' && typeof title === 'string' && typeof reason === 'string' && LEFT_OUT_REASONS.has(reason)
      ? [{ id, title, reason: reason as LeftOutReason }]
      : []
  })
}

/**
 * Why a logo variable writes no `icon` link, as `quac:logo_left_out` gives it:
 * its value does not end in a logo's file type (`not_an_image`), is an
 * absolute path, a drive, a home folder or an address (`not_relative`), or
 * leaves the project's folder (`outside_folder`); its file could not be read
 * (`not_read`); or it is the dark logo, and no logo is linked (`no_logo`).
 */
export type LogoLeftOutReason = 'not_an_image' | 'not_relative' | 'outside_folder' | 'not_read' | 'no_logo'

/** A logo variable `quac:logo_left_out` names, by the variable's name, never its value, and why it writes no link. */
export interface LogoLeftOut {
  variable: 'quac_logo' | 'quac_logo_dark'
  reason: LogoLeftOutReason
}

const LOGO_LEFT_OUT_REASONS: ReadonlySet<string> = new Set<LogoLeftOutReason>(['not_an_image', 'not_relative', 'outside_folder', 'not_read', 'no_logo'])

/**
 * The logo variables a top-level Catalog lists in `quac:logo_left_out`, in its
 * order. An entry naming another variable, or a reason this package does not
 * know, is not read. Empty where the Catalog lists none.
 */
export function readCatalogueLogoLeftOut(catalog: StacCatalog): LogoLeftOut[] {
  const value: unknown = catalog[QUAC_LOGO_LEFT_OUT_FIELD]
  if (!Array.isArray(value)) return []
  return value.flatMap((entry: unknown) => {
    if (!entry || typeof entry !== 'object') return []
    const { variable, reason } = entry as Record<string, unknown>
    return (variable === 'quac_logo' || variable === 'quac_logo_dark') && typeof reason === 'string' && LOGO_LEFT_OUT_REASONS.has(reason)
      ? [{ variable, reason: reason as LogoLeftOutReason }]
      : []
  })
}

export function readCatalogueInitialView(catalog: StacCatalog): NormalizedBbox | null {
  const value: unknown = catalog[INITIAL_VIEW_FIELD]
  if (!Array.isArray(value) || value.length !== 4) return null
  const numbers = (value as unknown[]).filter(
    (entry): entry is number => typeof entry === 'number' && Number.isFinite(entry)
  )
  if (numbers.length !== 4) return null

  const [xmin, ymin, xmax, ymax] = numbers as [number, number, number, number]
  // A box with no width or height frames nothing, and an inverted one frames
  // the whole world — neither is a view, so neither is read as one.
  if (xmin >= xmax || ymin >= ymax) return null
  return { xmin, ymin, xmax, ymax }
}

/**
 * Reads shared source declarations back off a Collection.
 *
 * Each returns null for a Collection that declares nothing, which is what every
 * source with no author behind it publishes. Null means "the source said
 * nothing", never "the source said no", so a caller supplies its own default
 * rather than reading a missing field as `false`.
 */

/** The field the source nominates as the layer's title attribute. */
export function readCollectionDisplayField(collection: StacCollection): string | null {
  return readNonBlank(collection['quac:display_field'])
}

/**
 * The QGIS expression whose value names each feature (`quac:display_expression`),
 * as the source wrote it, or null where it gives none. The application works
 * it out for a feature, as far as it reads the expression.
 */
export function readCollectionDisplayExpression(collection: StacCollection | null | undefined): string | null {
  const expression = collection?.[QUAC_DISPLAY_EXPRESSION_FIELD]
  return typeof expression === 'string' && expression.trim() !== '' ? expression : null
}

/**
 * Each entry of a Collection's `table:columns` that is an object with a
 * non-blank `name`, as `[trimmed name, column]`, in declared order. An entry
 * of any other shape, or a `table:columns` that is not a list, yields nothing.
 */
export function* declaredColumns(collection: StacCollection): Generator<[string, Record<string, unknown>]> {
  const columns = collection['table:columns']
  if (!Array.isArray(columns)) return
  for (const column of columns) {
    const candidate = readObject(column)
    const name = readNonBlank(candidate?.name)
    if (candidate && name) yield [name, candidate]
  }
}

/** The column field naming the QGIS Server services that hide a field. */
export const QUAC_QGIS_SERVER_HIDDEN_FIELD = 'quac:qgis_server_hidden'

/** The column field listing a field's rules the catalogue leaves out. */
export const QUAC_RULES_LEFT_OUT_FIELD = 'quac:rules_left_out'

/**
 * The fields a Collection's columns hide from QGIS Server's WMS and from its
 * WFS (`quac:qgis_server_hidden`), each in declared order. An application
 * that serves the layer's features itself leaves these fields' values out of
 * the same services. A service this package does not know is not read.
 */
export function readCollectionServerHiddenFields(collection: StacCollection): { wms: string[], wfs: string[] } {
  const hidden = { wms: [] as string[], wfs: [] as string[] }
  for (const [name, column] of declaredColumns(collection)) {
    const services = column[QUAC_QGIS_SERVER_HIDDEN_FIELD]
    if (!Array.isArray(services)) continue
    if (services.includes('wms')) hidden.wms.push(name)
    if (services.includes('wfs')) hidden.wfs.push(name)
  }
  return hidden
}

const RULE_LEFT_OUT_KINDS: ReadonlySet<string> = new Set<TableColumnRuleLeftOut['rule']>(['widget', 'default', 'constraint', 'value_relation', 'computed'])

/**
 * Each field's rules the catalogue leaves out (`quac:rules_left_out`), keyed
 * by field name, in the column's order. An entry whose `rule` this package
 * does not know is not read; a `text` that is not a string and a `strength`
 * other than `enforced` or `warn` are left off. A field with none is absent.
 */
export function readCollectionFieldRulesLeftOut(collection: StacCollection): Record<string, TableColumnRuleLeftOut[]> {
  const result = nameRecord<TableColumnRuleLeftOut[]>()
  for (const [name, column] of declaredColumns(collection)) {
    const value = column[QUAC_RULES_LEFT_OUT_FIELD]
    if (!Array.isArray(value)) continue
    const rules = value.flatMap((entry: unknown): TableColumnRuleLeftOut[] => {
      const candidate = readObject(entry)
      const rule = candidate?.rule
      if (typeof rule !== 'string' || !RULE_LEFT_OUT_KINDS.has(rule)) return []
      const { text, strength } = candidate as Record<string, unknown>
      return [{
        rule: rule as TableColumnRuleLeftOut['rule'],
        ...(typeof text === 'string' && text !== '' ? { text } : {}),
        ...(strength === 'enforced' || strength === 'warn' ? { strength } : {})
      }]
    })
    if (rules.length > 0) result[name] = rules
  }
  return result
}

/** Each field's alias, its column's `title`. A column with a blank or no `title` is absent. */
export function readCollectionFieldAliases(collection: StacCollection): Record<string, string> {
  const aliases = nameRecord<string>()
  for (const [name, column] of declaredColumns(collection)) {
    const alias = readNonBlank(column.title)
    if (alias) aliases[name] = alias
  }
  return aliases
}

/** Each field's comment, its column's `description`, trimmed. A column with a blank or no `description` is absent. */
export function readCollectionFieldComments(collection: StacCollection): Record<string, string> {
  const comments = nameRecord<string>()
  for (const [name, column] of declaredColumns(collection)) {
    const comment = readNonBlank(column.description)
    if (comment) comments[name] = comment
  }
  return comments
}

/**
 * Every field name a Collection declares, in the order it declares them.
 * Empty for a Collection with no `table:columns`. Read from the catalogue
 * alone, so it lists a column no loaded record holds, which
 * `collectFieldNames` does not.
 */
export function readCollectionFieldNames(collection: StacCollection): string[] {
  return Array.from(declaredColumns(collection), ([name]) => name)
}

/** Each declared column `type`, keyed by field name. A column with no `type` is absent. */
export function readCollectionFieldTypes(collection: StacCollection): Record<string, string> {
  const types = nameRecord<string>()
  for (const [name, column] of declaredColumns(collection)) {
    const type = readNonBlank(column.type)
    if (type) types[name] = type
  }
  return types
}

/**
 * Each column's `quac:values` picklist, keyed by field name. A value is returned as
 * stored, string or number. An entry with no label, or with a value of any
 * other kind, is dropped, and a column left with no entries is absent. An
 * entry's `icon` is kept where it is an `https://` address, and its `group` and
 * `description` where they are strings that are not blank: a reader's working
 * copy filled from a Value Relation's lookup carries them, a catalogue never.
 */
export function readCollectionFieldValues(collection: StacCollection): Record<string, TableColumnValue[]> {
  const picklists = nameRecord<TableColumnValue[]>()
  for (const [name, column] of declaredColumns(collection)) {
    const declared = column['quac:values']
    if (!Array.isArray(declared)) continue

    const entries: TableColumnValue[] = []
    for (const entry of declared) {
      if (!entry || typeof entry !== 'object') continue
      const { value, label, icon, group, description } = entry as Record<string, unknown>
      const isValue = typeof value === 'string' || (typeof value === 'number' && Number.isFinite(value))
      if (!isValue || typeof label !== 'string' || !label.trim()) continue
      const address = readHttpsAddress(icon)
      entries.push({
        value,
        label,
        ...(address ? { icon: address } : {}),
        ...(typeof group === 'string' && group.trim() ? { group } : {}),
        ...(typeof description === 'string' && description.trim() ? { description } : {})
      })
    }
    if (entries.length > 0) picklists[name] = entries
  }
  return picklists
}

/**
 * Each column's `quac:value_relation`, keyed by field name — the
 * counterpart of the write in `stacCatalogue.ts`. A column declaring none is
 * absent from the result. An entry missing its Collection id, `key` or `value`
 * is dropped, and an `order_by` that is not `value`, or `field` without an
 * `order_field`, reads as ordered by key. A `display_group_name` without a
 * `group`, a `columns` that is not a whole number above 1, and a `completer`
 * other than `starts_with` or `contains` are dropped.
 */
export function readCollectionFieldValueRelations(collection: StacCollection): Record<string, TableColumnValueRelation> {
  const relations = nameRecord<TableColumnValueRelation>()
  for (const [name, column] of declaredColumns(collection)) {
    const declared = column['quac:value_relation']
    if (!declared || typeof declared !== 'object') continue

    const entry = declared as Record<string, unknown>
    const lookup = readTrimmedString(entry.collection)
    const key = readTrimmedString(entry.key)
    const value = readTrimmedString(entry.value)
    if (!lookup || !key || !value) continue

    const filter = readTrimmedString(entry.filter)
    const orderField = readTrimmedString(entry.order_field)
    const orderBy = entry.order_by === 'value' ? 'value' : entry.order_by === 'field' && orderField ? 'field' : null
    const group = readTrimmedString(entry.group)
    const description = readTrimmedString(entry.description)
    relations[name] = {
      collection: lookup,
      key,
      value,
      ...(filter ? { filter } : {}),
      ...(entry.allow_null === true ? { allow_null: true as const } : {}),
      ...(entry.allow_multi === true ? { allow_multi: true as const } : {}),
      ...(orderBy ? { order_by: orderBy } : {}),
      ...(orderBy === 'field' ? { order_field: orderField } : {}),
      ...(entry.descending === true ? { descending: true as const } : {}),
      ...(group ? { group } : {}),
      ...(group && entry.display_group_name === true ? { display_group_name: true as const } : {}),
      ...(description ? { description } : {}),
      ...(typeof entry.columns === 'number' && Number.isInteger(entry.columns) && entry.columns > 1 ? { columns: entry.columns } : {}),
      ...(entry.completer === 'starts_with' || entry.completer === 'contains' ? { completer: entry.completer } : {})
    }
  }
  return relations
}

/**
 * Each column's `quac:relation_reference`, keyed by field name — the
 * counterpart of the write in `stacCatalogue.ts`. A column declaring none is
 * absent from the result, as is one naming no relation or a relation the
 * Collection's `quac:related_to` does not declare.
 */
export function readCollectionFieldRelationReferences(collection: StacCollection): Record<string, TableColumnRelationReference> {
  const declaredRelations = new Set(readCollectionRelatedTo(collection).map((relation) => relation.id))
  const references = nameRecord<TableColumnRelationReference>()
  for (const [name, column] of declaredColumns(collection)) {
    const entry = readObject(column['quac:relation_reference'])
    if (!entry) continue
    const relation = readTrimmedString(entry.relation)
    if (!relation || !declaredRelations.has(relation)) continue
    const filter = readTrimmedString(entry.filter)
    const filterFields = Array.isArray(entry.filter_fields)
      ? entry.filter_fields.map(readTrimmedString).filter((field): field is string => !!field)
      : []
    const orderExpression = readTrimmedString(entry.order_expression)
    const fetchLimit = entry.fetch_limit
    references[name] = {
      relation,
      ...(entry.allow_null === true ? { allow_null: true as const } : {}),
      ...(filter ? { filter } : {}),
      ...(filterFields.length > 0 ? { filter_fields: filterFields } : {}),
      ...(filterFields.length > 0 && entry.chain_filters === true ? { chain_filters: true as const } : {}),
      ...(orderExpression ? { order_expression: orderExpression } : {}),
      ...(entry.descending === true ? { descending: true as const } : {}),
      ...(entry.map_identification === true ? { map_identification: true as const } : {}),
      ...(entry.show_form === true ? { show_form: true as const } : {}),
      ...(entry.show_open_form_button === false ? { show_open_form_button: false as const } : {}),
      ...(entry.allow_add_features === true ? { allow_add_features: true as const } : {}),
      ...(entry.read_only === true ? { read_only: true as const } : {}),
      ...(typeof fetchLimit === 'number' && Number.isInteger(fetchLimit) && fetchLimit > 0 ? { fetch_limit: fetchLimit } : {})
    }
  }
  return references
}

/**
 * The units a Collection's source measures in, or null where it names none or
 * names anything this does not read, which is read as QGIS's default of square
 * metres and metres.
 */
export function readCollectionMeasurement(collection: StacCollection | null | undefined): ProjectMeasurement | null {
  const value = collection?.[QUAC_MEASUREMENT_FIELD] as { area_unit?: unknown, distance_unit?: unknown } | null | undefined
  if (typeof value?.area_unit !== 'string' || typeof value.distance_unit !== 'string') return null
  return { areaUnit: value.area_unit, distanceUnit: value.distance_unit }
}

/** The image a Collection shows in place of its legend (`quac:legend_image`), or null where it names none a browser draws. */
export function readCollectionLegendImage(collection: StacCollection | null | undefined): string | null {
  const image = collection?.[QUAC_LEGEND_IMAGE_FIELD]
  return typeof image === 'string' && /^data:image\/[\w+.-]+;base64,/.test(image) ? image : null
}

/** The icon drawn beside a Collection's name (`quac:icon`), or null where it names no `https://` address. */
export function readCollectionIcon(collection: StacCollection | null | undefined): string | null {
  return readHttpsAddress(collection?.[QUAC_ICON_FIELD])
}

/**
 * The message shown once a feature is added to a Collection
 * (`quac:added_message`), as the source wrote it, or null where it names none.
 * It may hold HTML markup, which the application shows only as far as it
 * judges safe.
 */
export function readCollectionAddedMessage(collection: StacCollection | null | undefined): string | null {
  const message = collection?.[QUAC_ADDED_MESSAGE_FIELD]
  return typeof message === 'string' && message.trim() !== '' ? message : null
}

/**
 * A Collection's settings for a new or edited geometry
 * (`quac:geometry_options`), or null where it gives none. A member of the
 * wrong kind is not read: a `precision` that is not a number above 0, a
 * `remove_duplicate_nodes` other than true, a check id that is not text or is
 * blank, and an `allowed_gaps` without a `collection` or a numeric `buffer`.
 * Null where no member is left.
 */
export function readCollectionGeometryOptions(collection: StacCollection | null | undefined): CollectionGeometryOptions | null {
  const value: unknown = collection?.[QUAC_GEOMETRY_OPTIONS_FIELD]
  if (!value || typeof value !== 'object' || Array.isArray(value)) return null
  const fields = value as Record<string, unknown>
  const checks = Array.isArray(fields.checks) ? fields.checks.filter((id): id is string => typeof id === 'string' && id.trim() !== '') : []
  const gaps = fields.allowed_gaps as Record<string, unknown> | null | undefined
  const allowedGaps = gaps && typeof gaps === 'object' && typeof gaps.collection === 'string' && gaps.collection !== '' && typeof gaps.buffer === 'number' && Number.isFinite(gaps.buffer)
    ? { collection: gaps.collection, buffer: gaps.buffer }
    : null
  const options: CollectionGeometryOptions = {
    ...(typeof fields.precision === 'number' && Number.isFinite(fields.precision) && fields.precision > 0 ? { precision: fields.precision } : {}),
    ...(fields.remove_duplicate_nodes === true ? { remove_duplicate_nodes: true as const } : {}),
    ...(checks.length > 0 ? { checks } : {}),
    ...(allowedGaps ? { allowed_gaps: allowedGaps } : {})
  }
  return Object.keys(options).length > 0 ? options : null
}

/**
 * Whether the source opens a Collection's form once a feature is added
 * (`quac:form_on_add`): `hide` or `show`, or null where it leaves that to each
 * user's own setting, or holds anything else.
 */
export function readCollectionFormOnAdd(collection: StacCollection | null | undefined): 'hide' | 'show' | null {
  const value = collection?.[QUAC_FORM_ON_ADD_FIELD]
  return value === 'hide' || value === 'show' ? value : null
}

/**
 * The template of a Collection's map tip (`quac:map_tip`), as the source wrote
 * it, or null where it gives none. It is HTML holding QGIS expressions between
 * `[%` and `%]`, which the application fills in for a feature and shows only as
 * far as it judges safe.
 */
export function readCollectionMapTip(collection: StacCollection | null | undefined): string | null {
  const template = collection?.[QUAC_MAP_TIP_FIELD]
  return typeof template === 'string' && template.trim() !== '' ? template : null
}

/**
 * A Collection's Open URL actions (`quac:actions`), in its order: each one's
 * name and its address as the source wrote it, text holding QGIS expressions
 * between `[%` and `%]`, and its short name, icon, scopes and `editable_only`
 * where the entry gives them. An application fills the address in for a
 * feature as it fills a map tip, and decides which results it opens, such as
 * only an `http` or `https` address. An entry without both a name and an
 * address as non-blank text is left out; a short name or icon that is not
 * non-blank text, scopes that are not a list of non-blank text, and an
 * `editable_only` other than `true` are left off the entry, which keeps the
 * rest. A catalogue written before these members holds none of them.
 */
export function readCollectionActions(collection: StacCollection | null | undefined): CollectionAction[] {
  const actions = collection?.[QUAC_ACTIONS_FIELD]
  if (!Array.isArray(actions)) return []
  return actions.flatMap((action: Record<string, unknown> | null) => {
    const name = action?.name
    const address = action?.address
    if (typeof name !== 'string' || name.trim() === '' || typeof address !== 'string' || address.trim() === '') return []
    const { id, short_name: shortName, icon, scopes, editable_only: editableOnly } = action!
    const nonBlank = (value: unknown): value is string => typeof value === 'string' && value.trim() !== ''
    return [{
      ...(nonBlank(id) ? { id } : {}),
      name,
      address,
      ...(nonBlank(shortName) ? { short_name: shortName } : {}),
      ...(nonBlank(icon) ? { icon } : {}),
      ...(Array.isArray(scopes) && scopes.length > 0 && scopes.every(nonBlank) ? { scopes: [...scopes] } : {}),
      ...(editableOnly === true ? { editable_only: true as const } : {})
    }]
  })
}

/**
 * A Collection's computed columns (`quac:computed`), by column name: the
 * fields the source works out for each feature and never stores, which an
 * application shows and never writes. `expression` is the QGIS expression
 * that works the value out, as the source wrote it, or null where the
 * catalogue does not carry it.
 */
export function readCollectionComputedFields(collection: StacCollection | null | undefined): Record<string, { expression: string | null }> {
  const fields = nameRecord<{ expression: string | null }>()
  const columns = collection?.['table:columns']
  if (!Array.isArray(columns)) return fields
  for (const column of columns as Array<TableColumn | null>) {
    const computed = column?.[QUAC_COMPUTED_FIELD]
    if (typeof column?.name !== 'string' || !computed || typeof computed !== 'object' || Array.isArray(computed)) continue
    const expression = (computed as { expression?: unknown }).expression
    fields[column.name] = { expression: typeof expression === 'string' && expression.trim() !== '' ? expression : null }
  }
  return fields
}

const LOCKED_EDITS: readonly LockedEdit[] = ['add', 'attributes', 'geometry', 'delete']

/**
 * Reads `quac:locks` back off a Collection: the edits it locks, each `true` or
 * `{ expression }`. A member that is neither, or an expression that is blank,
 * is not read, so the edit stays as the rest of the Collection allows.
 */
export function readCollectionLocks(collection: StacCollection): LayerLocks {
  const value: unknown = collection[QUAC_LOCKS_FIELD]
  if (!value || typeof value !== 'object' || Array.isArray(value)) return {}
  const locks: LayerLocks = {}
  for (const edit of LOCKED_EDITS) {
    const lock = readEditLock((value as Record<string, unknown>)[edit])
    if (lock) locks[edit] = lock
  }
  return locks
}

function readEditLock(value: unknown): EditLock | null {
  if (value === true) return true
  if (!value || typeof value !== 'object') return null
  const expression: unknown = (value as Record<string, unknown>)['expression']
  return typeof expression === 'string' && expression.trim() !== '' ? { expression } : null
}

/** A filter a Collection's source sets up: the field, and the name it is shown under, null where the source gives none. */
export interface CollectionFilter {
  field: string
  name: string | null
}

/**
 * Reads `quac:filters` back off a Collection, in order. An entry with no
 * field is not read, and a later entry on a field already read is dropped,
 * since a layer holds one filter per field.
 */
export function readCollectionFilters(collection: StacCollection): CollectionFilter[] {
  const value: unknown = collection[QUAC_FILTERS_FIELD]
  if (!Array.isArray(value)) return []
  const filters: CollectionFilter[] = []
  for (const entry of value as unknown[]) {
    if (!entry || typeof entry !== 'object') continue
    const { field, name } = entry as Record<string, unknown>
    if (typeof field !== 'string' || field === '' || filters.some((filter) => filter.field === field)) continue
    filters.push({ field, name: typeof name === 'string' && name.trim() !== '' ? name : null })
  }
  return filters
}

/** Whether a Collection is private: its source keeps it out of the legend. */
export function readCollectionPrivate(collection: StacCollection): boolean {
  return collection[QUAC_PRIVATE_FIELD] === true
}

/** An Attachment's external storage: a blank or missing `type` reads as none, and a blank address or expression as null. */
function readAttachmentStorage(value: unknown): FieldAttachment['storage'] {
  if (!value || typeof value !== 'object' || Array.isArray(value)) return null
  const storage = value as Record<string, unknown>
  const type = readNonBlank(storage.type)
  return type ? { type, url: readNonBlank(storage.url), urlExpression: readNonBlank(storage.url_expression) } : null
}

/** A side length in pixels: a whole number above 0, or null. */
function readImageSide(value: unknown): number | null {
  return typeof value === 'number' && Number.isInteger(value) && value > 0 ? value : null
}

/**
 * The fields a Collection declares as holding a file, keyed by field name —
 * the counterpart of the `quac:attachment` write in `stacCatalogue.ts`.
 * A column declaring none is absent from the result.
 *
 * An omitted `viewer`, `filter`, `default_root` or `naming` reads as null, an
 * omitted or unrecognised `relative_storage` as absolute, and a
 * `max_long_side` or `max_short_side` that is not a whole number above 0 as null.
 * So do an omitted `storage`, `default_root_expression`, `viewer_expression`
 * or `link`, and a `viewer_width` or `viewer_height` that is not a whole
 * number above 0; `show_path` and `show_button` read as true unless false.
 */
export function readCollectionFieldAttachments(collection: StacCollection): Record<string, FieldAttachment> {
  const attachments = nameRecord<FieldAttachment>()
  for (const [name, column] of declaredColumns(collection)) {
    const declared = column['quac:attachment']
    if (!declared || typeof declared !== 'object' || Array.isArray(declared)) continue
    const fields = declared as Partial<TableColumnAttachment>

    attachments[name] = {
      viewer: ATTACHMENT_VIEWERS.includes(fields.viewer as never) ? fields.viewer ?? null : null,
      filter: readNonBlank(fields.filter),
      defaultRoot: readNonBlank(fields.default_root),
      relativeStorage: ATTACHMENT_RELATIVE_STORAGE.includes(fields.relative_storage as never)
        ? fields.relative_storage ?? 'absolute'
        : 'absolute',
      naming: readNonBlank(fields.naming),
      maxLongSide: readImageSide(fields.max_long_side),
      maxShortSide: readImageSide(fields.max_short_side),
      storage: readAttachmentStorage(fields.storage),
      defaultRootExpression: readNonBlank(fields.default_root_expression),
      viewerExpression: readNonBlank(fields.viewer_expression),
      link: fields.link === 'file_name' || fields.link === 'full_path' ? fields.link : null,
      showPath: fields.show_path !== false,
      showButton: fields.show_button !== false,
      viewerWidth: readImageSide(fields.viewer_width),
      viewerHeight: readImageSide(fields.viewer_height)
    }
  }
  return attachments
}

/**
 * What each column says about changing it, keyed by field name — the
 * counterpart of the `quac:editable`, `quac:default`,
 * `quac:constraints`, `quac:hidden`, `quac:searchable` and
 * `quac:reuse_last_value` writes in `stacCatalogue.ts`. A column
 * declaring none of them is absent from the result.
 *
 * Only `quac:editable: false` makes a field read-only, only
 * `quac:searchable: false` keeps it out of a search, and only
 * `quac:hidden: true`, `quac:reuse_last_value: true`, `quac:color: true` and
 * `quac:label_on_top: true`, `quac:multiline: true`, `quac:html: true` and
 * `quac:calendar_popup: false` set theirs, and `quac:reuse_last_value: false`
 * sets `reuseLastValueOff`. A blank `quac:display_format`,
 * `quac:title_expression` or `quac:description_expression` is left out. A `quac:icon` that is not an `https://` address is left out, as
 * is a `quac:control` that names no control (`FIELD_CONTROLS`). A
 * `quac:no_data` is read without its surrounding spaces, and a blank
 * one is left out.
 * A default of an unrecognised `kind`, or a `fixed` one without a `value`, is
 * left out; a `uuid` one of an omitted or unrecognised `format` reads as
 * `with_braces`. A `not_null` or `unique` other than `enforced` or `warn` reads
 * as none, and a `quac:duplicate_policy` other than `default` or `unset`
 * reads as none. A constraint `expression` or a default of `kind` `expression`
 * with no expression text is left out.
 */
export function readCollectionFieldEditRules(collection: StacCollection): Record<string, FieldEditRule> {
  const relations = readCollectionFieldValueRelations(collection)
  const rules = nameRecord<FieldEditRule>()
  for (const [name, candidate] of declaredColumns(collection)) {
    const readOnly = candidate['quac:editable'] === false
    const defaultValue = readColumnDefault(candidate['quac:default'])
    const constraints = readObject(candidate['quac:constraints'])
    const notNull = constraints?.not_null === 'enforced' || constraints?.not_null === 'warn' ? constraints.not_null : null
    const unique = constraints?.unique === 'enforced' || constraints?.unique === 'warn' ? constraints.unique : null
    const constraintExpression = readConstraintExpression(constraints?.expression)
    const hidden = candidate['quac:hidden'] === true
    const reuseLastValue = candidate['quac:reuse_last_value'] === true
    const reuseLastValueOff = candidate['quac:reuse_last_value'] === false
    const duplicatePolicy = candidate['quac:duplicate_policy'] === 'default' || candidate['quac:duplicate_policy'] === 'unset'
      ? candidate['quac:duplicate_policy']
      : null
    const checkbox = readColumnCheckbox(candidate['quac:checkbox'])
    const range = readColumnRange(candidate['quac:range'])
    const dateFormat = readNonBlank(candidate['quac:date_format'])
    const colour = candidate['quac:color'] === true
    const notSearchable = candidate['quac:searchable'] === false
    const icon = readHttpsAddress(candidate['quac:icon'])
    const control = readFieldControl(candidate['quac:control'])
    const noData = readNonBlank(candidate['quac:no_data'])
    const labelOnTop = candidate['quac:label_on_top'] === true
    const multiline = candidate['quac:multiline'] === true
    const html = candidate['quac:html'] === true
    const displayFormat = readNonBlank(candidate['quac:display_format'])
    const calendarPopup = candidate['quac:calendar_popup'] === false ? false as const : undefined
    const aliasExpression = readNonBlank(candidate['quac:title_expression'])
    const commentExpression = readNonBlank(candidate['quac:description_expression'])
    const uniqueValues = readColumnUniqueValues(candidate['quac:unique_values'])
    const defaultExpression = readDefaultExpression(candidate['quac:default'])
    const relation = relations[name]
    // A field storing several keys gets no list, so no rule about its blank choice.
    const valueRelation = relation && relation.allow_multi !== true ? { allowNull: relation.allow_null === true, relation } : null
    if (valueRelation || readOnly || defaultValue || defaultExpression || notNull || unique || constraintExpression || hidden || reuseLastValue || duplicatePolicy || checkbox || range || dateFormat || colour || notSearchable || icon || control || noData || labelOnTop || multiline || reuseLastValueOff || html || displayFormat || calendarPopup === false || aliasExpression || commentExpression || uniqueValues) {
      rules[name] = {
        readOnly, defaultValue, notNull, unique, hidden, reuseLastValue, duplicatePolicy,
        ...(constraintExpression ? { constraintExpression } : {}),
        ...(defaultExpression ? { defaultExpression } : {}),
        ...(checkbox ? { checkbox } : {}),
        ...(range ? { range } : {}),
        ...(dateFormat ? { dateFormat } : {}),
        ...(colour ? { colour } : {}),
        ...(notSearchable ? { notSearchable } : {}),
        ...(icon ? { icon } : {}),
        ...(control ? { control } : {}),
        ...(noData ? { noData } : {}),
        ...(labelOnTop ? { labelOnTop } : {}),
        ...(multiline ? { multiline } : {}),
        ...(reuseLastValueOff ? { reuseLastValueOff } : {}),
        ...(html ? { html } : {}),
        ...(displayFormat ? { displayFormat } : {}),
        ...(calendarPopup === false ? { calendarPopup } : {}),
        ...(aliasExpression ? { aliasExpression } : {}),
        ...(commentExpression ? { commentExpression } : {}),
        ...(uniqueValues ? { uniqueValues } : {}),
        ...(valueRelation ? { valueRelation } : {})
      }
    }
  }
  return rules
}

/** A Collection's form layout: the fields it places, in its order, and the columns it leaves out. */
export interface CollectionFormLayout extends LayerFormLayout {
  /** The columns the layout does not place. The form leaves them out. */
  unplaced: string[]
}

/**
 * The form layout the source declared, counterpart of the `quac:form_order`,
 * `quac:visible_when`, `quac:in_form`, `quac:editable_when`, `quac:form_section`,
 * `quac:form_section_collapsed` and `quac:form_section_color` writes in `stacCatalogue.ts`. Null for
 * a Collection with no `quac:form_order`, whose form places every field.
 *
 * A placed field's `visibleWhen` is its column's `quac:visible_when`, with a
 * blank or non-text entry left out and each expression kept as written: whether
 * it can be read is for the caller. A name in the order that is not text is
 * skipped. Its `editableWhen` is its column's `quac:editable_when`, as written,
 * and its `section` its column's `quac:form_section`, read as `visibleWhen` is
 * and left out when it holds no title. Its `sectionCollapsed` has one entry
 * per title kept, true where `quac:form_section_collapsed` holds `true` at
 * the title's place, and is left out where none is. Its `sectionColor` has one
 * entry per title kept, the colour `quac:form_section_color` holds at the
 * title's place as `#rrggbb` in lower case, null where it holds none or text
 * that is not that form, and is left out where every entry is null.
 * Its `showLabel` is false where its column says `quac:show_label: false`.
 * A column is unplaced only when it says `quac:in_form: false` and the
 * order does not list it.
 *
 * Its `items` are `quac:form_items`, in their order, read as a column's
 * `visible_when`, `section`, `section_collapsed` and `section_color` are, with
 * a blank `label` left out. An entry is left out where it is not an object, its `type` is not
 * one this reader knows, its `text` or `html` is not text, or its `after` names
 * no field in the order; a relation editor where its `relation` is blank or its
 * `buttons` is not a list, whose names it keeps where they are QGIS's, in
 * QGIS's order; and an action button whose `action` is the `id` of no entry
 * of `quac:actions` this reader keeps. `items` is absent where none is kept.
 */
export function readCollectionFormLayout(collection: StacCollection): CollectionFormLayout | null {
  const order = collection[QUAC_FORM_ORDER_FIELD]
  if (!Array.isArray(order)) return null

  const columns = new Map(declaredColumns(collection))

  const fields: FormLayoutField[] = []
  const placed = new Set<string>()
  for (const entry of order) {
    const name = readNonBlank(entry)
    if (!name || placed.has(name)) continue
    placed.add(name)
    const chain = columns.get(name)?.['quac:visible_when']
    const visibleWhen = Array.isArray(chain) ? chain.flatMap((expression) => readNonBlank(expression) ?? []) : []
    const editableWhen = readNonBlank(columns.get(name)?.['quac:editable_when'])
    fields.push({
      name,
      visibleWhen,
      ...readSection(columns.get(name)?.['quac:form_section'], columns.get(name)?.['quac:form_section_collapsed'], columns.get(name)?.['quac:form_section_color']),
      ...(columns.get(name)?.['quac:show_label'] === false ? { showLabel: false as const } : {}),
      ...(editableWhen ? { editableWhen } : {})
    })
  }
  const unplaced = Array.from(columns).filter(([name, column]) => column['quac:in_form'] === false && !placed.has(name)).map(([name]) => name)
  const actionIds = new Set(readCollectionActions(collection).flatMap((action) => action.id ?? []))
  const items = readFormItems(collection[QUAC_FORM_ITEMS_FIELD], placed, actionIds)
  return { fields, ...(items.length > 0 ? { items } : {}), unplaced }
}

/** A `quac:form_section`, `quac:form_section_collapsed` and `quac:form_section_color` as `section`, `sectionCollapsed` and `sectionColor`, each left out where it holds nothing. */
function readSection(titles: unknown, closed: unknown, colors: unknown): Pick<FormLayoutField, 'section' | 'sectionCollapsed' | 'sectionColor'> {
  const section: string[] = []
  const sectionCollapsed: boolean[] = []
  const sectionColor: Array<string | null> = []
  for (const [index, entry] of (Array.isArray(titles) ? titles : []).entries()) {
    const title = readNonBlank(entry)
    if (!title) continue
    section.push(title)
    sectionCollapsed.push(Array.isArray(closed) && closed[index] === true)
    sectionColor.push(Array.isArray(colors) ? readHexColor(colors[index]) : null)
  }
  return {
    ...(section.length > 0 ? { section } : {}),
    ...(sectionCollapsed.includes(true) ? { sectionCollapsed } : {}),
    ...(sectionColor.some((color) => color !== null) ? { sectionColor } : {})
  }
}

/** The relation editor's buttons, in QGIS's order (`QgsRelationEditorWidget::Button`). */
const RELATION_EDITOR_BUTTONS: readonly RelationEditorButton[] = ['Link', 'Unlink', 'SaveChildEdits', 'AddChildFeature', 'DuplicateChildFeature', 'DeleteChildFeature', 'ZoomToChildFeature']

/** `quac:form_items` as `readCollectionFormLayout` reads it, an action button kept only where `actionIds` holds its action. */
function readFormItems(declared: unknown, placed: ReadonlySet<string>, actionIds: ReadonlySet<string>): FormLayoutItem[] {
  if (!Array.isArray(declared)) return []
  return declared.flatMap((entry): FormLayoutItem[] => {
    const fields = readObject(entry)
    if (!fields) return []
    const after = fields.after === undefined ? null : readNonBlank(fields.after)
    if (fields.after !== undefined && (!after || !placed.has(after))) return []
    const label = readNonBlank(fields.label)
    const visibleWhen = Array.isArray(fields.visible_when) ? fields.visible_when.flatMap((expression) => readNonBlank(expression) ?? []) : []
    const place = {
      ...(after ? { after } : {}),
      ...(label ? { label } : {}),
      visibleWhen,
      ...readSection(fields.section, fields.section_collapsed, fields.section_color)
    }
    if (fields.type === 'text' && typeof fields.text === 'string') return [{ type: 'text', ...place, text: fields.text }]
    if (fields.type === 'html' && typeof fields.html === 'string') return [{ type: 'html', ...place, html: fields.html }]
    if (fields.type === 'spacer') return [{ type: 'spacer', ...place, ...(fields.line === true ? { line: true as const } : {}) }]
    const relation = readNonBlank(fields.relation)
    if (fields.type === 'relation' && relation && Array.isArray(fields.buttons)) {
      const manyToMany = readNonBlank(fields.many_to_many)
      const widget = readNonBlank(fields.widget)
      const linkFilter = typeof fields.link_filter === 'string' && fields.link_filter.trim() ? fields.link_filter : null
      return [{
        type: 'relation',
        ...place,
        relation,
        buttons: RELATION_EDITOR_BUTTONS.filter((button) => (fields.buttons as unknown[]).includes(button)),
        ...(manyToMany ? { manyToMany } : {}),
        ...(fields.show_first_feature === false ? { showFirstFeature: false as const } : {}),
        ...(fields.allow_add_without_geometry === true ? { allowAddWithoutGeometry: true as const } : {}),
        ...(widget ? { widget } : {}),
        ...(fields.form_on_add === 'hide' ? { formOnAdd: 'hide' as const } : {}),
        ...(linkFilter ? { linkFilter } : {})
      }]
    }
    const action = readNonBlank(fields.action)
    if (fields.type === 'action' && action && actionIds.has(action)) return [{ type: 'action', ...place, action }]
    return []
  })
}

/** The `expression` of `quac:constraints`; one with no expression text, or a strength other than `enforced` or `warn`, is left out. */
function readConstraintExpression(declared: unknown): FieldConstraintExpression | null {
  const fields = readObject(declared)
  const expression = readNonBlank(fields?.expression)
  if (!fields || !expression || (fields.strength !== 'enforced' && fields.strength !== 'warn')) return null
  const description = readNonBlank(fields.description)
  return { expression, ...(description ? { description } : {}), strength: fields.strength }
}

/** A `quac:default` of `kind` `expression`; one with no expression text is left out. */
function readDefaultExpression(declared: unknown): FieldDefaultExpression | null {
  const fields = readObject(declared)
  const expression = readNonBlank(fields?.expression)
  return fields?.kind === 'expression' && expression ? { expression, onUpdate: fields.on_update === true } : null
}

/**
 * A `quac:checkbox`. Any object reads as a checkbox: its members default to
 * unset, show Yes and No, and no blank. An empty `unchecked` counts only
 * beside `checked`, where it means an unticked box empties the field.
 */
function readColumnCheckbox(declared: unknown): FieldCheckbox | null {
  const fields = readObject(declared)
  if (!fields) return null
  const checkedValue = readNonBlank(fields.checked)
  return {
    checkedValue,
    uncheckedValue: checkedValue !== null && fields.unchecked === '' ? '' : readNonBlank(fields.unchecked),
    showStoredValue: fields.show_stored === true,
    allowNull: fields.allow_null === true
  }
}

/** A `quac:unique_values`. Any object reads as the widget, `editable` only where it is `true`. */
function readColumnUniqueValues(declared: unknown): FieldUniqueValues | null {
  const fields = readObject(declared)
  return fields ? { editable: fields.editable === true } : null
}

/** A `quac:range`; a member that is not a finite number, a suffix that is not text, or a style it does not name, is left out. */
function readColumnRange(declared: unknown): FieldRange | null {
  const fields = readObject(declared)
  if (!fields) return null
  const range: FieldRange = {}
  for (const key of ['min', 'max', 'step'] as const) {
    const value = fields[key]
    if (typeof value === 'number' && Number.isFinite(value)) range[key] = value
  }
  const precision = fields.precision
  if (typeof precision === 'number' && Number.isInteger(precision) && precision >= 0) range.precision = precision
  if (typeof fields.suffix === 'string' && fields.suffix) range.suffix = fields.suffix
  if (fields.style === 'spin_box' || fields.style === 'slider' || fields.style === 'dial') range.style = fields.style
  return Object.keys(range).length > 0 ? range : null
}

function readColumnDefault(declared: unknown): FieldDefaultValue | null {
  const fields = readObject(declared)
  if (!fields) return null
  const onUpdate = fields.on_update === true
  switch (fields.kind) {
    case 'now': return { kind: 'now', onUpdate }
    case 'uuid': return { kind: 'uuid', format: UUID_FORMATS.find((format) => format === fields.format) ?? 'with_braces', onUpdate }
    case 'fixed': return isFixedValue(fields.value) ? { kind: 'fixed', value: fields.value, onUpdate } : null
    default: return null
  }
}

const UUID_FORMATS = ['with_braces', 'without_braces', 'id128'] as const

function isFixedValue(value: unknown): value is FieldFixedValue {
  return value === null || typeof value === 'string' || typeof value === 'boolean' || (typeof value === 'number' && Number.isFinite(value))
}

function readObject(value: unknown): Record<string, unknown> | null {
  return value && typeof value === 'object' && !Array.isArray(value) ? value as Record<string, unknown> : null
}

const ATTACHMENT_VIEWERS = ['image', 'web', 'audio', 'video'] as const
const ATTACHMENT_RELATIVE_STORAGE = ['absolute', 'project', 'default-root'] as const

/** Whether the source declares the layer editable. */
export function readCollectionEditable(collection: StacCollection): boolean | null {
  const value = collection['quac:editable']
  return typeof value === 'boolean' ? value : null
}

/** Whether the source lets the layer be the active layer. */
export function readCollectionIdentifiable(collection: StacCollection): boolean | null {
  const value = collection['quac:identifiable']
  return typeof value === 'boolean' ? value : null
}

/** Whether the source has the layer, or the group a Catalog stands for, switched on. */
export function readCollectionVisibility(collection: StacCollection | StacCatalog): boolean | null {
  const value = collection['quac:visibility_checked']
  return typeof value === 'boolean' ? value : null
}

/** The layer's geometry type as QGIS names it ("Point", "Line", "Polygon", "No geometry"); null when the source gives none. */
export function readCollectionGeometryType(collection: StacCollection): string | null {
  const summary = collection.summaries?.['quac:geometry_type']
  const value = Array.isArray(summary) ? summary[0] : null
  return typeof value === 'string' ? value : null
}

/**
 * Every geometry type a Collection's summaries give, in order: one for a
 * layer, and one per shape for a Collection made from QGIS's per-shape layers.
 * Empty where it gives none.
 */
export function readCollectionGeometryTypes(collection: StacCollection): string[] {
  const summary = collection.summaries?.['quac:geometry_type']
  return Array.isArray(summary) ? summary.filter((value): value is string => typeof value === 'string') : []
}

/** The scales the source draws the layer between; null when it sets no limit. */
export function readCollectionScaleRange(collection: StacCollection): LayerScaleRange | null {
  const minScale = readScaleDenominator(collection['quac:min_scale'])
  const maxScale = readScaleDenominator(collection['quac:max_scale'])
  if (minScale === null && maxScale === null) return null
  return { minScale, maxScale }
}

function readScaleDenominator(value: unknown): number | null {
  return typeof value === 'number' && Number.isFinite(value) && value > 0 ? value : null
}

/**
 * The opacity a Collection declares for its layer, as `quac:opacity` (0 to 1).
 *
 * Null for a Collection that states none, which is every source with no
 * project author behind it, and for a value that is not a number above 0: a
 * layer declared fully transparent would open invisible with nothing saying
 * why, so it is read as stating nothing. A caller draws a layer that states
 * none at full opacity.
 */
export function readCollectionOpacity(collection: StacCollection): number | null {
  return statedOpacity(collection['quac:opacity'])
}

/** A layer's opacity as `readCollectionOpacity` reads it, for a source that holds the number without a Collection. */
export function statedOpacity(value: unknown): number | null {
  if (typeof value !== 'number' || !Number.isFinite(value) || value <= 0) return null
  return Math.min(1, value)
}

/** One relation as `quac:related_to` stores it. */
function relationToJson(relation: CollectionRelation): Record<string, unknown> {
  return {
    id: relation.id,
    ...(relation.name ? { name: relation.name } : {}),
    parent_collection_id: relation.parentCollectionId,
    fields: relation.fields.map((field) => ({ parent: field.parent, child: field.child })),
    ...(relation.strength === 'composition' ? { strength: 'composition' } : {})
  }
}

/**
 * The relations a Collection declares — the counterpart of the
 * `quac:related_to` write in `buildCollection` above, kept beside it so
 * the two cannot drift.
 *
 * An empty result means the Collection is a map layer like any other. A relation
 * missing its id, its parent Collection id or every field pair is dropped, since
 * none of those describes a join a reader could follow.
 */
export function readCollectionRelatedTo(collection: StacCollection): CollectionRelation[] {
  const value = collection[QUAC_RELATED_TO_FIELD]
  if (!Array.isArray(value)) return []

  const relations: CollectionRelation[] = []
  for (const entry of value) {
    if (!entry || typeof entry !== 'object') continue
    const candidate = entry as Record<string, unknown>
    const id = readTrimmedString(candidate.id)
    const parentCollectionId = readTrimmedString(candidate.parent_collection_id)
    const fields = readRelationFields(candidate.fields)
    if (!id || !parentCollectionId || fields.length === 0) continue
    relations.push({
      id,
      name: readTrimmedString(candidate.name),
      parentCollectionId,
      fields,
      ...(candidate.strength === 'composition' ? { strength: 'composition' as const } : {})
    })
  }
  return relations
}

function readRelationFields(value: unknown): CollectionRelationField[] {
  if (!Array.isArray(value)) return []

  const fields: CollectionRelationField[] = []
  for (const entry of value) {
    if (!entry || typeof entry !== 'object') continue
    const candidate = entry as Record<string, unknown>
    const parent = readTrimmedString(candidate.parent)
    const child = readTrimmedString(candidate.child)
    if (!parent || !child) continue
    fields.push({ parent, child })
  }
  return fields
}

function readTrimmedString(value: unknown): string {
  return typeof value === 'string' ? value.trim() : ''
}

/** The box covering every given box, or null when none is given. */
export function unionBboxes(boxes: Array<NormalizedBbox | null>): NormalizedBbox | null {
  let union: NormalizedBbox | null = null
  for (const box of boxes) {
    if (!box) continue
    union = union
      ? {
        xmin: Math.min(union.xmin, box.xmin),
        ymin: Math.min(union.ymin, box.ymin),
        xmax: Math.max(union.xmax, box.xmax),
        ymax: Math.max(union.ymax, box.ymax)
      }
      : { ...box }
  }
  return union
}

/**
 * STAC's `extent.spatial.bbox` is an array of bboxes. We emit one, falling
 * back to the world extent when no bbox is known.
 *
 * `temporal` is required on a Collection extent, so it is always emitted.
 * A source that declares no temporal range gets the open interval
 * `[[null, null]]` — the spec's "unbounded at both ends".
 */
export function buildStacExtent(
  bbox: NormalizedBbox | null,
  interval: Array<string | null> = [null, null]
): StacExtent {
  return {
    spatial: {
      bbox: bbox
        ? [[bbox.xmin, bbox.ymin, bbox.xmax, bbox.ymax]]
        : [[-180, -90, 180, 90]]
    },
    temporal: { interval: [interval] }
  }
}

/**
 * Lower-cases, replaces non-alphanumerics with hyphens, collapses repeats.
 * STAC ids should be URL-safe; this is a conservative slugifier.
 */
export function slugify(input: string): string {
  return input
    .toLowerCase()
    .replace(/[^a-z0-9_-]+/g, '-')
    .replace(/-+/g, '-')
    .replace(/^-|-$/g, '')
}

/**
 * `providers` with each producer whose name, trimmed and in any case, an
 * earlier producer already has merged into that one: its roles are added to
 * the earlier one's, and each of its fields the earlier one lacks, such as a
 * `url`, is kept. So a project's author and a contact of the same
 * organisation are one producer.
 */
function withProducersMerged(providers: StacProvider[]): StacProvider[] {
  const merged: StacProvider[] = []
  const producers = new Map<string, number>()
  for (const provider of providers) {
    const isProducer = provider.roles?.includes('producer') ?? false
    const key = provider.name.trim().toLowerCase()
    const earlier = isProducer ? producers.get(key) : undefined
    if (earlier === undefined) {
      if (isProducer) producers.set(key, merged.length)
      merged.push({ ...provider })
      continue
    }
    const kept = merged[earlier]
    const roles = [...(kept.roles ?? [])]
    for (const role of provider.roles ?? []) if (!roles.includes(role)) roles.push(role)
    merged[earlier] = { ...provider, ...kept, roles }
  }
  return merged
}
