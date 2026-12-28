import { buildStacExtent, QUAC_ACTIONS_FIELD, QUAC_FORM_ITEMS_FIELD, QUAC_COMPUTED_FIELD, QUAC_DISPLAY_EXPRESSION_FIELD, QUAC_LOGO_LEFT_OUT_FIELD, QUAC_MAP_TIP_FIELD, unionBboxes, withDataType, withFieldSize, QUAC_GEOMETRY_OPTIONS_FIELD } from './normalizedProject.ts'
import { serverLayerTree, wmsPublishedLayerIds } from './serverLayerTree.ts'
import { generateStacCatalogue, QUAC_CATEGORISED_FIELD } from './stacCatalogue.ts'
import { wfsGetFeatureAsset } from './wfsStacCatalogue.ts'
import { mapQtTypeToStacTableType } from './wmsStacCatalogue.ts'
import { declareQuacExtension, QUAC_SCHEMA_URL } from '../model/quacExtension.ts'
import { PROJECTION_EXTENSION } from '../model/stacProjection.ts'
import { catalogueFolder, collectCatalogueCollections } from '../model/stacTreeWalk.ts'
import { chooseWmsCrs, WEB_MAP_LINKS_EXTENSION, WMS_REQUEST_PARAMETERS } from '../model/stacWms.ts'
import { readExpressionFields, readKeyAggregates, readKeyLookups, readKeyShapeTests, readQgisExpression } from '../parse/qgisExpression.ts'

import type { BoundingBox, LayerEntry, QgsProject } from '../model/QgsProject.ts'
import type { CollectionGeometryOptions, StacAsset, StacCatalog, StacCollection, StacLink, TableColumn, TableColumnRuleLeftOut } from '../model/Stac.ts'

/**
 * The catalogue a QGIS Server would serve for a project: the QUAC plugin's
 * route, as a pure function of the project's text and the server's address, so
 * that the plugin's Python port has one function to agree with.
 *
 * It starts from the catalogue a project file gives (`generateStacCatalogue`)
 * and applies the project's own QGIS Server settings, as GetProjectSettings
 * does:
 *
 * - A layer or group whose name the project leaves out of WMS
 *   (`WMSRestrictedLayers`) is left out, with every layer inside the group, as
 *   `generateStacCatalogue` already leaves it out. A
 *   layer published for WFS but left out of WMS is left out too, because a
 *   server's Collection id is the WMS name (D1). A file the project splits into
 *   a layer per shape is left out: the project route writes it as one
 *   Collection, and QGIS Server names each of its layers separately.
 * - Each Collection's id is the layer's WMS name, and every reference to
 *   another Collection is rewritten to that id or, where that Collection is not
 *   served, dropped.
 * - Its data is reached through the server only: a WFS GetFeature data asset
 *   where the project publishes the layer for WFS, and a WMS link always, in
 *   the CRS `chooseWmsCrs` picks from `serverWmsCrsList`. No
 *   file path, style asset, `via` link or detail of the layer's own data source
 *   is written, nor an Attachment widget's default folder, nor the logo's
 *   `icon` links, which name files beside the project, nor so
 *   `quac:logo_left_out`.
 * - A field the project hides from WMS or from WFS is left out of
 *   `table:columns`, and every mention of it is dropped: from the form order,
 *   the preset filters, the display field, a relation's join, and any
 *   expression that uses it, except that a lock's expression becomes `true`
 *   and a field editable only while an expression holds becomes read-only, so
 *   that hiding a field never unlocks an edit.
 *
 * - The top-level Catalog's extent covers the served layers only, so a layer the
 *   project keeps off the web does not widen it.
 * - Layers and the top-level Catalog are described as QGIS Server's
 *   GetCapabilities describes them, not from the Metadata tabs
 *   (`describedAsServed`).
 *
 * Two inputs come from QGIS Server rather than the project's text, which does
 * not hold them: each field's type, as GetProjectSettings reports it, which
 * gives the column its `type`; and the WGS84 box of a layer whose project saves
 * no `<wgs84extent>`. A field or layer left out of them has none.
 *
 * The access answers of the person asking are not applied; the plugin applies
 * them to this function's result.
 *
 * Throws for a server address that `serverWmsEndpoint` refuses: one that is not
 * an `http` or `https` address, has no host, holds a space or a control
 * character, or holds a user name or password, which every served data address
 * would repeat.
 */
export function generateServerStacCatalogue(project: QgsProject, options: ServerCatalogueOptions): StacCatalog {
  const wmsHref = serverWmsEndpoint(options.serverAddress)
  if (!wmsHref) throw new Error('The server address must be an http or https address with a host, and hold no user name, password, space or control character, in its query either.')
  const layerWgs84Extents = options.layerWgs84Extents ?? {}
  const catalogue = generateStacCatalogue(describedAsServed(project), [], { layerWgs84Extents: new Map(Object.entries(layerWgs84Extents)) })
  const layersById = new Map(project.layers.map((layer) => [layer.id, layer]))
  const servedLayerIds = wmsPublishedLayerIds(serverLayerTree(project))
  const wfsPublished = new Set(project.wfsTransactionLayers?.published ?? [])

  const servedIds = new Map<string, string>()
  const walkIds = (node: StacCatalog): void => {
    for (const collection of node.collections ?? []) {
      const wmsName = collection['quac:qgis_server_wms_name']
      if (servedLayerIds.has(collection.id) && typeof wmsName === 'string') servedIds.set(collection.id, wmsName)
    }
    for (const child of node.catalogs ?? []) walkIds(child)
  }
  walkIds(catalogue)

  // A relation is served where its child and parent are, and joins on no field either hides, as `serveRelations` keeps it.
  const servedRelationIds = new Set<string>()
  // Each relation's child and parent, by its id, for the layer a relation editor's Link button lists.
  const relationLayers = new Map<string, { child: string; parent: string }>()
  for (const collection of collectCatalogueCollections(catalogue)) {
    if (!Array.isArray(collection['quac:related_to'])) continue
    for (const relation of collection['quac:related_to'] as Array<{ id: string; parent_collection_id: string }>) {
      relationLayers.set(relation.id, { child: collection.id, parent: relation.parent_collection_id })
    }
    if (!servedIds.has(collection.id)) continue
    const childHidden = hiddenFieldsOf(layersById.get(collection.id))
    for (const relation of collection['quac:related_to'] as Array<{ id: string; parent_collection_id: string; fields: Array<{ parent: string; child: string }> }>) {
      const parentHidden = hiddenFieldsOf(layersById.get(relation.parent_collection_id))
      if (servedIds.has(relation.parent_collection_id) && !relation.fields.some((pair) => childHidden.has(pair.child) || parentHidden.has(pair.parent))) servedRelationIds.add(relation.id)
    }
  }

  const context: ServeContext = {
    layersById,
    servedIds,
    servedRelationIds,
    relationLayers,
    wfsPublished,
    serverAddress: options.serverAddress,
    wmsHref,
    wmsCrs: chooseWmsCrs(serverWmsCrsList(project)),
    fieldTypes: options.fieldTypes ?? {}
  }

  const serveCatalog = (node: StacCatalog): StacCatalog => {
    const collections = (node.collections ?? []).filter((collection) => servedIds.has(collection.id)).map((collection) => serveCollection(collection, context))
    const catalogs = (node.catalogs ?? []).map(serveCatalog)
    const served: StacCatalog = { ...node, links: [...node.links.filter((link) => link.rel !== 'child' && link.rel !== 'icon'), ...childLinks(catalogueFolder(node) ?? './', collections, catalogs)] }
    delete served.collections
    delete served.catalogs
    delete served.stac_extensions
    delete served[QUAC_LOGO_LEFT_OUT_FIELD]
    if (collections.length > 0) served.collections = collections
    if (catalogs.length > 0) served.catalogs = catalogs
    return served
  }

  const served = serveCatalog(catalogue)
  const servedBox = unionBboxes([...servedIds.keys()].map((layerId) => layersById.get(layerId)?.wgs84Extent ?? layerWgs84Extents[layerId] ?? null))
  if (servedBox) served['extent'] = buildStacExtent(servedBox)
  else delete served['extent']
  const active = served['quac:active_collection']
  const activeId = typeof active === 'string' ? servedIds.get(active) : undefined
  if (activeId) served['quac:active_collection'] = activeId
  else delete served['quac:active_collection']
  return declareQuacExtension(served)
}

/**
 * The project as QGIS Server's WMS and WFS GetCapabilities describe it, which
 * the served catalogue is written from: each layer's abstract and keywords
 * from Layer Properties → QGIS Server in place of its Metadata tab's, and no
 * licence, since GetCapabilities gives a layer none; the project's abstract
 * from Project Properties → QGIS Server → Service capabilities in place of
 * Project Properties → Metadata, and none of the Metadata tab's keywords, so
 * a layer with no keywords of its own has none (`writeServerProperties`,
 * `src/server/services/wms/qgswmsgetcapabilities.cpp`, and
 * `src/server/services/wfs/qgswfsgetcapabilities.cpp`,
 * `qgis/QGIS@release-3_44`, read 2026-12-04). Where QGIS Server has no
 * abstract, the Catalog or Collection takes the description
 * `generateStacCatalogue` gives one with none.
 */
function describedAsServed(project: QgsProject): QgsProject {
  return {
    ...project,
    metadata: { ...project.metadata, abstract: project.wmsServiceAbstract ?? null, keywords: [] },
    layers: project.layers.map((layer) => ({
      ...layer,
      resourceMetadata: { ...layer.resourceMetadata, abstract: layer.serverAbstract ?? null, keywords: layer.serverKeywords ?? [], license: null }
    }))
  }
}

/**
 * The address a served layer's WMS link names: the server's address as
 * written, its scheme lower-cased, less its fragment and any query parameter a
 * WMS request sets, such as `SERVICE` or `REQUEST`. Other parameters, such as
 * `MAP`, are kept as written. The rule is spelled out rather than left to the
 * `URL` class, so that the plugin's Python gives the same address.
 * Null for an address that is not
 * `http` or `https`, has no host, holds a user name or password, or holds a
 * space or a control character. A query holding `@` or the word `password`,
 * in any case and escaped or not, is refused too: it may hold a project's
 * database connection, such as `MAP=postgresql://user:secret@db/…`, which every
 * served address would repeat.
 */
export function serverWmsEndpoint(serverAddress: string): string | null {
  if ([...serverAddress].some((char) => char.charCodeAt(0) <= 0x20 || char.charCodeAt(0) === 0x7f)) return null
  const match = /^(https?):\/\/([^/?#]*)([^?#]*)(?:\?([^#]*))?/i.exec(serverAddress)
  if (!match) return null
  const [, scheme, authority, path, query] = match as unknown as [string, string, string, string, string | undefined]
  if (!authority || authority.includes('@')) return null
  if (/@|%40|password/i.test(query ?? '')) return null
  const kept = (query ?? '').split('&').filter((pair) => pair !== '' && !WMS_REQUEST_PARAMETERS.has(pair.split('=')[0]!.toUpperCase()))
  return `${scheme.toLowerCase()}://${authority}${path}${kept.length > 0 ? `?${kept.join('&')}` : ''}`
}

/**
 * A field as QGIS gives it. GetProjectSettings reports its Qt type name, such
 * as `qlonglong`, its provider's type name, the comment its data holds, such
 * as a PostgreSQL column comment (`QgsField::comment`), its length and
 * precision (`QgsField::length`, `QgsField::precision`), and its place in the
 * layer's primary key (`QgsVectorLayer::primaryKeyAttributes`).
 * `filledByData` is whether the data gives it a value of its own when a new
 * feature leaves it empty (`QgsVectorDataProvider::defaultValueClause`), which
 * QGIS Server does not report.
 */
export interface QgisFieldType {
  type: string
  typeName: string
  comment?: string
  length?: number
  precision?: number
  filledByData?: boolean
  /** The field's place in the key, from 1, or `true` where only its being part of the key is known; absent or `false` where it is not part. */
  primaryKey?: boolean | number
}

export interface ServerCatalogueOptions {
  /** The address QGIS Server serves the project from, as its own `wmsServiceUrl` gives it. */
  serverAddress: string
  /** Each layer's field types and comments, by layer id and then field name. */
  fieldTypes?: Record<string, Record<string, QgisFieldType>>
  /** The WGS84 box of a layer whose project saves no `<wgs84extent>`, by layer id. */
  layerWgs84Extents?: Record<string, BoundingBox>
}

interface ServeContext {
  layersById: Map<string, LayerEntry>
  /** The project's layer id of each served Collection, mapped to its WMS name. */
  servedIds: Map<string, string>
  /** The ids of the relations the served catalogue keeps. */
  servedRelationIds: Set<string>
  /** Each relation's child and parent layer, by the relation's id. */
  relationLayers: Map<string, { child: string; parent: string }>
  wfsPublished: Set<string>
  serverAddress: string
  wmsHref: string
  /** The CRS every layer's WMS link asks for. */
  wmsCrs: string
  fieldTypes: Record<string, Record<string, QgisFieldType>>
}

/**
 * The CRSs QGIS Server offers a project's WMS layers in: the project's
 * restriction where it saves one, else the project's own CRS, EPSG:4326 and
 * EPSG:3857 (`QgsServerProjectUtils::wmsOutputCrsList`,
 * `src/server/qgsserverprojectutils.cpp`, `qgis/QGIS@master`, read
 * 2026-11-07). The list is the same for every layer.
 */
export function serverWmsCrsList(project: QgsProject): string[] {
  if (project.wmsCrsList && project.wmsCrsList.length > 0) return [...project.wmsCrsList]
  const projectCrs = project.projectCrs ?? ''
  const crsList = [projectCrs]
  if (projectCrs.toUpperCase() !== 'EPSG:4326') crsList.push('EPSG:4326')
  if (projectCrs.toUpperCase() !== 'EPSG:3857') crsList.push('EPSG:3857')
  return crsList
}

/** A served Catalog's child links, from the top-level document as every relative href is: `folder` is the Catalog's own. */
function childLinks(folder: string, collections: StacCollection[], catalogs: StacCatalog[]): StacLink[] {
  return [
    ...collections.map((collection) => ({ rel: 'child', href: `${folder}collections/${encodeURIComponent(collection.id)}.json`, type: 'application/json', title: collection.title })),
    ...catalogs.map((catalog) => ({ rel: 'child', href: `${folder}catalogs/${encodeURIComponent(catalog.id)}/catalog.json`, type: 'application/json', title: catalog.title }))
  ]
}

/** The fields of a layer QGIS Server hides from either service. */
function hiddenFieldsOf(layer: LayerEntry | undefined): Set<string> {
  return new Set([...(layer?.serverHiddenFields?.wms ?? []), ...(layer?.serverHiddenFields?.wfs ?? [])])
}

/**
 * Whether an expression names one of the fields, in double quotes or bare.
 * It errs towards yes: a word inside a string literal that matches a field name
 * counts, so a hidden name is never kept by mistake.
 */
function mentionsAny(expression: unknown, fields: ReadonlySet<string>): boolean {
  if (typeof expression !== 'string' || fields.size === 0) return false
  for (const field of fields) {
    const escaped = field.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')
    if (new RegExp(`(^|[^A-Za-z0-9_])${escaped}($|[^A-Za-z0-9_])`).test(expression)) return true
  }
  return false
}

/**
 * Whether a template, such as a map tip, names one of the fields in an
 * expression between `[%` and `%]`, which QGIS finds as
 * `QgsExpression::replaceExpressionText` does (`src/core/expression/qgsexpression.cpp`).
 * A name in the text around the expressions, such as a label beside one, does
 * not count.
 */
function templateMentionsAny(template: unknown, fields: ReadonlySet<string>): boolean {
  if (typeof template !== 'string') return false
  return templateExpressions(template).some((expression) => mentionsAny(expression, fields))
}

/**
 * The expressions between `[%` and `%]` in a template: from each `[%` to the
 * first `%]` after it, then on from there, so the scan reads the template once.
 */
function templateExpressions(template: string): string[] {
  const expressions: string[] = []
  let from = 0
  for (;;) {
    const start = template.indexOf('[%', from)
    if (start === -1) return expressions
    const end = template.indexOf('%]', start + 2)
    if (end === -1) return expressions
    expressions.push(template.slice(start + 2, end))
    from = end + 2
  }
}

/** Fields that name where a layer's own data comes from, which a server's catalogue never carries. */
const SOURCE_FIELDS = ['quac:wfs_endpoint', 'quac:wfs_type_name', 'quac:wfs_srs_name', 'quac:arcgis_layer_url', 'quac:arcgis_where', 'quac:max_zoom']

function serveCollection(source: StacCollection, context: ServeContext): StacCollection {
  const layerId = source.id
  const wmsName = context.servedIds.get(layerId)!
  const wfsTypeName = context.wfsPublished.has(layerId) ? source['quac:qgis_server_wfs_type_name'] : undefined

  const collection: StacCollection = { ...source, id: wmsName, links: [], assets: {} }
  for (const field of SOURCE_FIELDS) delete collection[field]

  const links: StacLink[] = [{ rel: 'wms', href: context.wmsHref, type: 'image/png', 'wms:layers': [wmsName], 'wms:styles': [''], 'wms:transparent': true, 'quac:wms_crs': context.wmsCrs }]
  collection.links = links

  if (typeof wfsTypeName === 'string') {
    collection.assets = { data: wfsGetFeatureAsset(context.serverAddress, wfsTypeName, wmsName) }
    collection['quac:wfs_endpoint'] = context.serverAddress
    collection['quac:wfs_type_name'] = wfsTypeName
  } else {
    delete collection.assets
    collection['quac:editable'] = false
  }

  // The Allowed Gaps layer is named by its served id, and left out where it is not served.
  const geometryOptions = source[QUAC_GEOMETRY_OPTIONS_FIELD] as CollectionGeometryOptions | undefined
  if (geometryOptions?.allowed_gaps) {
    const { allowed_gaps: allowedGaps, ...rest } = geometryOptions
    const servedGapsId = context.servedIds.get(allowedGaps.collection)
    const served = servedGapsId ? { ...rest, allowed_gaps: { ...allowedGaps, collection: servedGapsId } } : rest
    if (Object.keys(served).length > 0) collection[QUAC_GEOMETRY_OPTIONS_FIELD] = served
    else delete collection[QUAC_GEOMETRY_OPTIONS_FIELD]
  }

  // The served Collection gives the data asset afresh, without `proj:code`.
  const extensions = (source.stac_extensions ?? []).filter((url) => url !== QUAC_SCHEMA_URL && url !== WEB_MAP_LINKS_EXTENSION && url !== PROJECTION_EXTENSION)
  extensions.push(WEB_MAP_LINKS_EXTENSION)
  if (extensions.length > 0) collection.stac_extensions = extensions
  else delete collection.stac_extensions

  const shown = withoutHiddenFields(collection, layerId, {
    hiddenOf: (id) => hiddenFieldsOf(context.layersById.get(id)),
    servedId: (id) => context.servedIds.get(id) ?? null,
    relationServed: (id) => context.servedRelationIds.has(id),
    linkedLayerOf: (relation, manyToMany) => (manyToMany ? context.relationLayers.get(manyToMany)?.parent : context.relationLayers.get(relation)?.child) ?? null,
    layerIdOf: (layer) => (context.layersById.has(layer) ? layer : [...context.layersById.values()].find((entry) => entry.name === layer)?.id ?? null)
  })
  serveFieldTypes(shown, context.fieldTypes[layerId] ?? {}, context.layersById.get(layerId)?.fieldComments ?? {})
  return shown
}

/**
 * How `withoutHiddenFields` reads the other layers a Collection refers to: the
 * fields a layer hides, by its project layer id, and the id a layer is served
 * under, or null where it is not served.
 */
export interface HiddenFieldContext {
  hiddenOf: (layerId: string) => ReadonlySet<string>
  servedId: (layerId: string) => string | null
  /**
   * The project layer id of the layer an expression names by its id or its
   * name, or null where the project has none: the layer a read by a key looks
   * in (`KeyLookup`, `KeyAggregate`). Without it no such layer is found.
   */
  layerIdOf?: (layer: string) => string | null
  /**
   * Whether the served catalogue keeps the relation with this id, in its
   * child's `quac:related_to`: a form's relation editor goes with it. Without
   * it every relation editor is kept.
   */
  relationServed?: (relationId: string) => boolean
  /**
   * The project layer id of the layer a relation editor's Link button lists:
   * the relation's child, or for a many-to-many link the parent of its second
   * relation. Null where it is not known. Without it every `link_filter` is kept.
   */
  linkedLayerOf?: (relationId: string, manyToMany: string | null) => string | null
}

/**
 * A layer's Collection with every mention of the fields it hides from WMS or
 * WFS dropped, as QGIS Server leaves them out of what it serves: its columns,
 * its form order, its preset filters, its display field and display
 * expression, a map tip whose expressions use one, a style's categorised
 * field, a relation joined on a hidden field, and any expression that uses one.
 * A lock whose expression uses one becomes `true`, and a field editable only
 * while such an expression holds becomes read-only, so that hiding a field
 * never unlocks an edit. A relation or Value Relation to a layer that is not
 * served is dropped, and one to a served layer names it by its served id. A
 * Value Relation's `group` naming a hidden lookup field, or its `description`
 * mentioning one, is dropped from it, as the list still works without it. A
 * Relation Reference goes with its relation, or where its filter, a filter
 * field or its order uses a hidden field. A default or constraint expression that reads another layer
 * by a key goes where that layer is not found or not served, or hides the key
 * field or the field read. A computed column loses an expression that uses a
 * hidden field and stays, and an Open URL action whose address uses one is
 * dropped. A form item goes as `serveFormItems` says. A column's default, constraint expression, Value Relation or
 * Relation Reference dropped so is added to its `quac:rules_left_out`, and a
 * rule already there loses an expression that names a hidden field. A served
 * catalogue lists no `computed` rule, because the server gives every virtual
 * field's values. For
 * an application that serves a project's layers itself, as
 * `generateServerStacCatalogue` does for QGIS Server.
 */
export function withoutHiddenFields(source: StacCollection, layerId: string, context: HiddenFieldContext): StacCollection {
  const collection: StacCollection = { ...source }
  const hidden = new Set(context.hiddenOf(layerId))
  if (hidden.has(String(collection['quac:display_field']))) delete collection['quac:display_field']
  if (mentionsAny(collection[QUAC_DISPLAY_EXPRESSION_FIELD], hidden)) delete collection[QUAC_DISPLAY_EXPRESSION_FIELD]
  if (templateMentionsAny(collection[QUAC_MAP_TIP_FIELD], hidden)) delete collection[QUAC_MAP_TIP_FIELD]
  serveActions(collection, hidden)
  serveFormItems(collection, hidden, context)
  serveFormOrder(collection, hidden)
  serveFilters(collection, hidden)
  serveRelations(collection, hidden, context)
  serveLocks(collection, hidden)
  serveColumns(collection, hidden, context, servedRelationParents(source, collection))
  serveStyleFields(collection, hidden)
  return collection
}

/**
 * A Collection's `quac:form_items` without an item whose text, HTML or
 * `visible_when` names a hidden field: a text's expressions between `[%` and
 * `%]`, and an HTML's from its first `expression.evaluate` on, as far as QGIS's
 * own pattern for them reaches (`QgsHtmlWidgetWrapper`,
 * `src/gui/editorwidgets/qgshtmlwidgetwrapper.cpp`). An item that follows a
 * hidden field follows the last field before it in `quac:form_order` that is
 * not hidden, or comes before every field where there is none. An action
 * button goes with its action, so it is read after `quac:actions`, and a
 * relation editor with its relation (`relationServed`). Read before the form
 * order loses its hidden fields.
 */
function serveFormItems(collection: StacCollection, hidden: Set<string>, context: HiddenFieldContext): void {
  const items = collection[QUAC_FORM_ITEMS_FIELD]
  if (!Array.isArray(items)) return
  const order = Array.isArray(collection['quac:form_order']) ? collection['quac:form_order'].map(String) : []
  const actionIds = new Set((Array.isArray(collection[QUAC_ACTIONS_FIELD]) ? collection[QUAC_ACTIONS_FIELD] : []).map((action: { id?: unknown } | null) => action?.id))
  const kept = items.flatMap((source: Record<string, unknown> | null) => {
    if (!source || typeof source !== 'object') return [source]
    if (source.type === 'action' && !actionIds.has(source.action)) return []
    if (source.type === 'relation' && context.relationServed && !context.relationServed(String(source.relation))) return []
    if (templateMentionsAny(source.text, hidden) || htmlMentionsAny(source.html, hidden)) return []
    if (Array.isArray(source.visible_when) && source.visible_when.some((expression) => mentionsAny(expression, hidden))) return []
    const served = source.type === 'relation' ? withoutHiddenLinkFilter(source, context) : source
    if (typeof served.after !== 'string' || !hidden.has(served.after)) return [served]
    const item = { ...served }
    const at = order.indexOf(served.after)
    const before = order.slice(0, at === -1 ? 0 : at).filter((name) => !hidden.has(name)).at(-1)
    if (before === undefined) delete item.after
    else item.after = before
    return [item]
  })
  if (kept.length > 0) collection[QUAC_FORM_ITEMS_FIELD] = kept
  else delete collection[QUAC_FORM_ITEMS_FIELD]
}

/**
 * A relation editor without its `link_filter` where the filter names a field
 * the layer its Link button lists hides, the filter then listed in the item's
 * `rules_left_out` as `{ rule: "link_filter" }`, its text left off as a
 * column's is where it names a hidden field.
 */
function withoutHiddenLinkFilter(source: Record<string, unknown>, context: HiddenFieldContext): Record<string, unknown> {
  if (typeof source.link_filter !== 'string' || !context.linkedLayerOf) return source
  const layerId = context.linkedLayerOf(String(source.relation), typeof source.many_to_many === 'string' ? source.many_to_many : null)
  if (layerId === null || !mentionsAny(source.link_filter, new Set(context.hiddenOf(layerId)))) return source
  const { link_filter: _dropped, ...item } = source
  const leftOut = Array.isArray(source.rules_left_out) ? source.rules_left_out : []
  return { ...item, rules_left_out: [...leftOut, { rule: 'link_filter' }] }
}

/** Whether an HTML item's expressions name one of the fields: its text from the first `expression.evaluate` on. */
function htmlMentionsAny(html: unknown, fields: ReadonlySet<string>): boolean {
  if (typeof html !== 'string') return false
  const start = html.indexOf('expression.evaluate')
  return start !== -1 && mentionsAny(html.slice(start), fields)
}

function serveFormOrder(collection: StacCollection, hidden: Set<string>): void {
  const order = collection['quac:form_order']
  if (Array.isArray(order)) collection['quac:form_order'] = order.filter((name) => !hidden.has(String(name)))
}

function serveFilters(collection: StacCollection, hidden: Set<string>): void {
  const filters = collection['quac:filters']
  if (!Array.isArray(filters)) return
  const kept = filters.filter((filter: { field?: unknown }) => !hidden.has(String(filter.field)))
  if (kept.length > 0) collection['quac:filters'] = kept
  else delete collection['quac:filters']
}

function serveActions(collection: StacCollection, hidden: Set<string>): void {
  const actions = collection[QUAC_ACTIONS_FIELD]
  if (!Array.isArray(actions)) return
  const kept = actions.filter((action: { address?: unknown } | null) => !mentionsAny(action?.address, hidden))
  if (kept.length > 0) collection[QUAC_ACTIONS_FIELD] = kept
  else delete collection[QUAC_ACTIONS_FIELD]
}

/**
 * Whether an expression reads another layer by a key that a served catalogue
 * cannot answer: the layer is not found or not served, or it hides a key
 * field or a field read. An expression with no such read, or one
 * `readQgisExpression` cannot read, does not.
 */
function readsUnservedKey(expression: unknown, context: HiddenFieldContext): boolean {
  // QGIS takes a function's name in any case, as `readQgisExpression` does.
  if (typeof expression !== 'string' || !/get_feature|aggregate/i.test(expression)) return false
  const node = readQgisExpression(expression, { geometry: true, aggregates: true, lookups: true, keyLookups: true, keyAggregates: { severalKeys: true, distance: true }, keyShapeTests: true, variables: true, coordinates: true, dates: true })
  if (!node) return false
  const reads = [
    ...readKeyLookups(node).map(({ layer, field, attribute }) => ({ layer, fields: [field, attribute] })),
    ...readKeyAggregates(node).map(({ layer, keys, expression: value }) => ({ layer, fields: [...keys.map((pair) => pair.field), ...readExpressionFields(value)] })),
    ...readKeyShapeTests(node).flatMap(({ shapes }) => shapes.map(({ layer, field }) => ({ layer, fields: [field] })))
  ]
  return reads.some(({ layer, fields }) => {
    const layerId = context.layerIdOf?.(layer) ?? null
    if (layerId === null || !context.servedId(layerId)) return true
    const lookupHidden = context.hiddenOf(layerId)
    return fields.some((name) => lookupHidden.has(name))
  })
}

function serveRelations(collection: StacCollection, hidden: Set<string>, context: HiddenFieldContext): void {
  const relations = collection['quac:related_to']
  if (!Array.isArray(relations)) return
  const kept = relations.flatMap((relation: { parent_collection_id: string; fields: Array<{ parent: string; child: string }> }) => {
    const parentId = context.servedId(relation.parent_collection_id)
    if (!parentId) return []
    const parentHidden = context.hiddenOf(relation.parent_collection_id)
    if (relation.fields.some((pair) => hidden.has(pair.child) || parentHidden.has(pair.parent))) return []
    return [{ ...relation, parent_collection_id: parentId }]
  })
  if (kept.length > 0) collection['quac:related_to'] = kept
  else delete collection['quac:related_to']
}

function serveLocks(collection: StacCollection, hidden: Set<string>): void {
  const locks = collection['quac:locks']
  if (!locks || typeof locks !== 'object') return
  const served: Record<string, unknown> = {}
  for (const [edit, lock] of Object.entries(locks as Record<string, unknown>)) {
    served[edit] = lock && typeof lock === 'object' && mentionsAny((lock as { expression?: unknown }).expression, hidden) ? true : lock
  }
  collection['quac:locks'] = served
}

/**
 * Each relation `serveRelations` kept, by id, with its parent's id in the
 * source catalogue, where that parent's hidden fields are read.
 */
function servedRelationParents(source: StacCollection, served: StacCollection): Map<string, string> {
  const keptIds = new Set(Array.isArray(served['quac:related_to'])
    ? (served['quac:related_to'] as Array<{ id: string }>).map((relation) => relation.id)
    : [])
  const parents = new Map<string, string>()
  if (!Array.isArray(source['quac:related_to'])) return parents
  for (const relation of source['quac:related_to'] as Array<{ id: string, parent_collection_id: string }>) {
    if (keptIds.has(relation.id)) parents.set(relation.id, relation.parent_collection_id)
  }
  return parents
}

function serveColumns(collection: StacCollection, hidden: Set<string>, context: HiddenFieldContext, servedRelations: ReadonlyMap<string, string>): void {
  const columns = collection['table:columns']
  if (!Array.isArray(columns)) return
  const kept = (columns as TableColumn[])
    .filter((column) => !hidden.has(column.name))
    .map((column) => serveColumn(column, hidden, context, servedRelations))
  if (kept.length > 0) collection['table:columns'] = kept
  else delete collection['table:columns']
}

/**
 * Each column with what QGIS gives for its field (`withFieldType`), and the
 * Collection with its primary key (`primaryKeyOf`).
 */
function serveFieldTypes(collection: StacCollection, fieldTypes: Record<string, QgisFieldType>, projectComments: Record<string, string>): void {
  const columns = collection['table:columns']
  if (!Array.isArray(columns)) return
  const typed = (columns as TableColumn[]).map((column) => withFieldType(column, fieldTypes[column.name], projectComments))
  collection['table:columns'] = typed
  const primaryKey = primaryKeyOf(typed, fieldTypes)
  if (primaryKey) collection['table:primary_key'] = primaryKey
}

/**
 * The names of the fields QGIS gives as the layer's primary key, in the
 * key's order, or null where it gives none or where a key field is not among
 * the columns, such as one hidden: part of a key identifies nothing. Fields
 * whose place in the key is not known are in the columns' order.
 */
function primaryKeyOf(columns: TableColumn[], fieldTypes: Record<string, QgisFieldType>): string[] | null {
  const keys = Object.entries(fieldTypes).filter(([, fieldType]) => fieldType.primaryKey).map(([name]) => name)
  const names = new Set(columns.map((column) => column.name))
  if (keys.length === 0 || keys.some((name) => !names.has(name))) return null
  return columns.map((column) => column.name)
    .filter((name) => keys.includes(name))
    .sort((a, b) => Number(fieldTypes[a]!.primaryKey) - Number(fieldTypes[b]!.primaryKey))
}

/** A style asset's categorised field, dropped where the layer hides it. */
function serveStyleFields(collection: StacCollection, hidden: Set<string>): void {
  if (!collection.assets) return
  const assets: Record<string, StacAsset> = {}
  for (const [key, asset] of Object.entries(collection.assets)) {
    if (hidden.has(String(asset[QUAC_CATEGORISED_FIELD]))) {
      const served = { ...asset }
      delete served[QUAC_CATEGORISED_FIELD]
      assets[key] = served
    } else assets[key] = asset
  }
  collection.assets = assets
}

/**
 * The column with the `type` QGIS Server reports for its field, and the
 * `data_type` beside it, where QGIS Server reports one. Its `description` is
 * the comment the field's data holds where the project saves no comment of its
 * own for the field, `projectComments` holding those, a blank one included:
 * QGIS's form shows the project's comment, hides the data's behind a blank
 * one, and shows the data's otherwise (`QgsAttributeForm`,
 * `src/gui/qgsattributeform.cpp`, `qgis/QGIS@master`, read 2026-11-25). It
 * takes `quac:length` and `quac:precision` (`withFieldSize`), and
 * `quac:filled_by_data` where the data fills the field.
 */
function withFieldType(column: TableColumn, fieldType: QgisFieldType | undefined, projectComments: Record<string, string>): TableColumn {
  if (!fieldType) return column
  const type = mapQtTypeToStacTableType(fieldType.type, fieldType.typeName)
  const typed: TableColumn = type ? withDataType({ ...column, type }) : { ...column }
  const comment = fieldType.comment?.trim()
  if (comment && !Object.hasOwn(projectComments, column.name)) typed.description = comment
  const sized = withFieldSize(typed, fieldType.length, fieldType.precision)
  if (fieldType.filledByData) sized['quac:filled_by_data'] = true
  return sized
}

function serveColumn(
  source: TableColumn,
  hidden: Set<string>,
  context: HiddenFieldContext,
  servedRelations: ReadonlyMap<string, string>
): TableColumn {
  const column: Record<string, unknown> = { ...source }

  const visibleWhen = column['quac:visible_when']
  if (Array.isArray(visibleWhen)) {
    const kept = visibleWhen.filter((expression) => !mentionsAny(expression, hidden))
    if (kept.length > 0) column['quac:visible_when'] = kept
    else delete column['quac:visible_when']
  }
  // The expression locks the field while it is false, so dropping it alone
  // would unlock the field: it becomes read-only instead.
  if (mentionsAny(column['quac:editable_when'], hidden)) {
    delete column['quac:editable_when']
    column['quac:editable'] = false
  }

  // The folder an Attachment widget saves, or an expression giving it, is a path on the author's machine.
  const attachment = column['quac:attachment'] as Record<string, unknown> | undefined
  let attachmentLeftOut = false
  if (attachment) {
    const served = { ...attachment }
    delete served.default_root
    delete served.default_root_expression
    // An expression naming a hidden field is dropped, as a default's or a constraint's is.
    if (mentionsAny(served.viewer_expression, hidden)) {
      delete served.viewer_expression
      attachmentLeftOut = true
    }
    const storage = served.storage as Record<string, unknown> | undefined
    if (storage && mentionsAny(storage.url_expression, hidden)) {
      const rest = { ...storage }
      delete rest.url_expression
      served.storage = rest
      attachmentLeftOut = true
    }
    column['quac:attachment'] = served
  }

  // A rule left out already keeps its kind, but not an expression that names a hidden field. A served
  // catalogue lists no `computed` rule, because the server gives every virtual field's values.
  const leftOut: TableColumnRuleLeftOut[] = Array.isArray(column['quac:rules_left_out'])
    ? (column['quac:rules_left_out'] as TableColumnRuleLeftOut[]).filter((rule) => rule.rule !== 'computed').map((rule) => {
      if (rule.rule === 'widget' || !mentionsAny(rule.text, hidden)) return rule
      const kept = { ...rule }
      delete kept.text
      return kept
    })
    : []

  // The server still gives a virtual field's values, so the column stays without the expression.
  const computed = column[QUAC_COMPUTED_FIELD] as { expression?: unknown } | undefined
  if (computed && mentionsAny(computed.expression, hidden)) column[QUAC_COMPUTED_FIELD] = {}

  const fieldDefault = column['quac:default'] as { kind?: unknown; expression?: unknown } | undefined
  if (fieldDefault?.kind === 'expression' && (mentionsAny(fieldDefault.expression, hidden) || readsUnservedKey(fieldDefault.expression, context))) {
    delete column['quac:default']
    leftOut.push({ rule: 'default' })
  }

  const constraints = column['quac:constraints'] as Record<string, unknown> | undefined
  const constraintExpression = constraints?.expression as { expression?: unknown; strength?: 'enforced' | 'warn' } | undefined
  if (constraints && (mentionsAny(constraintExpression?.expression, hidden) || readsUnservedKey(constraintExpression?.expression, context))) {
    const rest = { ...constraints }
    delete rest.expression
    if (Object.keys(rest).length > 0) column['quac:constraints'] = rest
    else delete column['quac:constraints']
    leftOut.push({ rule: 'constraint', ...(constraintExpression?.strength ? { strength: constraintExpression.strength } : {}) })
  }

  if (attachmentLeftOut) leftOut.push({ rule: 'widget', text: 'ExternalResource' })

  const relation = column['quac:value_relation'] as { collection: string; key: string; value: string; filter?: string; order_field?: string; group?: string; description?: string } | undefined
  if (relation) {
    const lookupId = context.servedId(relation.collection)
    const lookupHidden = context.hiddenOf(relation.collection)
    const usesHidden = [relation.key, relation.value, relation.order_field].some((field) => field !== undefined && lookupHidden.has(field))
      || mentionsAny(relation.filter, lookupHidden)
      || mentionsAny(relation.filter, hidden)
    if (!lookupId || usesHidden) {
      delete column['quac:value_relation']
      leftOut.push({ rule: 'value_relation' })
    } else {
      const served: Record<string, unknown> = { ...relation, collection: lookupId }
      if (relation.group !== undefined && lookupHidden.has(relation.group)) {
        delete served.group
        delete served.display_group_name
      }
      if (mentionsAny(relation.description, lookupHidden)) delete served.description
      column['quac:value_relation'] = served
    }
  }

  const reference = column['quac:relation_reference'] as { relation: string; filter?: string; filter_fields?: string[]; order_expression?: string } | undefined
  if (reference) {
    const parentId = servedRelations.get(reference.relation)
    const parentHidden = parentId === undefined ? new Set<string>() : context.hiddenOf(parentId)
    const usesHidden = mentionsAny(reference.filter, parentHidden)
      || mentionsAny(reference.filter, hidden)
      || (reference.filter_fields ?? []).some((field) => parentHidden.has(field))
      || mentionsAny(reference.order_expression, parentHidden)
    if (parentId === undefined || usesHidden) {
      delete column['quac:relation_reference']
      leftOut.push({ rule: 'widget', text: 'RelationReference' })
    }
  }

  if (leftOut.length > 0) column['quac:rules_left_out'] = leftOut
  else delete column['quac:rules_left_out']
  return column as unknown as TableColumn
}
