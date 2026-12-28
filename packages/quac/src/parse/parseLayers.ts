import { isTrueValue, readCustomPropertyList } from './customProperties.ts'
import { parseDataDefinedFieldProperties } from './parseDataDefinedEditable.ts'
import { parseDataSource } from './parseDataSource.ts'
import { parseFormLayout } from './parseFormLayout.ts'
import { parseMerginPhotoNaming, parseMerginPhotoShortSide } from './parseMergin.ts'
import { parseQfieldSyncAttachmentNaming, parseQfieldSyncLocks, parseQfieldSyncMaxImageSize } from './parseQfieldSync.ts'
import { parseLayerStyles, readActiveStyleCategories } from './parseStyle.ts'
import { readQgisExpression, unescapeStringLiteral } from './qgisExpression.ts'
import { readFieldControl } from '../model/fieldControl.ts'
import { resolveFieldIconAddress } from '../model/fieldIconAddress.ts'
import { devLog } from '../util/devLog.ts'
import { nameRecord } from '../util/nameRecord.ts'

import type { FieldControl } from '../model/fieldControl.ts'
import type {
  BoundingBox,
  FieldAttachment,
  FieldConstraintExpression,
  FieldRuleLeftOut,
  FieldDefaultValue,
  FieldEditRule,
  FieldFixedValue,
  FieldRange,
  FieldRangeStyle,
  FieldUuidFormat,
  FieldValueMapEntry,
  FieldRelationReference,
  FieldValueRelation,
  LayerAction,
  LayerAttribution,
  LayerContact,
  MetadataLink,
  LayerEntry,
  LayerResourceMetadata,
  LayerGeometryOptions,
  LayerScaleRange,
  ProjectNote,
  ProjectNoteReason,
  ServerHiddenFields,
  VirtualField
} from '../model/QgsProject.ts'
import type { KeyAggregateForms } from './qgisExpression.ts'

/**
 * Parses the <projectlayers> block into a list of LayerEntry. Annotation
 * layers (<main-annotation-layer>) are filtered out — they're QGIS's drawing
 * layer, not real data.
 *
 * Each <maplayer> has the shape:
 *   <maplayer type="vector" geometry="Point" hasScaleBasedVisibilityFlag="0"
 *             minScale="..." maxScale="..." ...>
 *     <id>...</id>
 *     <datasource>...</datasource>
 *     <layername>...</layername>
 *     <provider>ogr</provider>            ← optional, used as a hint
 *     <srs><spatialrefsys><authid>EPSG:4326</authid>...
 *     <extent><xmin>...</xmin>...</extent>
 *     ...
 *     <renderer-v2 ...> ← inline symbology, captured by parseStyle
 *   </maplayer>
 *
 * On any per-layer failure the layer is skipped (logged via devLog) so a
 * single bad layer doesn't take down the whole project.
 *
 * Each setting a layer holds that its Collection will not carry is added to
 * `notes` (`ProjectNote`), as is each layer skipped.
 */
/**
 * What the caller of `parseQgsXml` says the reader of its catalogue can
 * answer, each off unless it is given.
 *
 * `keyLookups` keeps a default value or a constraint expression that reads
 * another layer by a key, `attribute(get_feature(layer, field, value), field)`
 * (`KeyLookup`, `qgisExpression.ts`). Without it such an expression is left
 * out, as any expression the reader cannot read is, and listed in the field's
 * `fieldRulesLeftOut`: an application that checks a constraint or fills a
 * default from the catalogue then meets none it cannot work out.
 *
 * `keyAggregates` keeps one that works out an `aggregate` of another layer's
 * features found by a key, with the filter
 * `"field" = attribute(@parent, 'field')` (`KeyAggregate`), in the same way. It
 * is apart from `keyLookups` because a reader can answer either without the
 * other. `true` keeps one with a filter of one pair and an expression over the
 * other layer's fields; `{ severalKeys: true }` also keeps a filter of two or
 * more pairs joined by `AND`, and `{ distance: true }` a distance from the
 * feature to the record, so a reader is given only the forms it can answer.
 *
 * `keyShapeTests` keeps one that asks whether a feature of one layer lies
 * within, or meets, a feature of another, each found by a key
 * (`KeyShapeTest`), apart from the other two in the same way.
 *
 * All three also say what the reader can work out for a virtual field. Its
 * expression is written either way, and listed in `fieldRulesLeftOut` only
 * where `readQgisExpression` cannot read it with these and `geometry`.
 */
export interface ParseOptions {
  keyLookups?: boolean
  keyAggregates?: KeyAggregateForms
  keyShapeTests?: boolean
}

export function parseProjectLayers(qgisRoot: Element, notes: ProjectNote[] = [], options: ParseOptions = {}): LayerEntry[] {
  const projectLayers = qgisRoot.querySelector('projectlayers')
  if (!projectLayers) return []

  const photoSettings: ProjectPhotoSettings = {
    merginNaming: parseMerginPhotoNaming(qgisRoot),
    maxLongSide: parseQfieldSyncMaxImageSize(qgisRoot),
    maxShortSide: parseMerginPhotoShortSide(qgisRoot)
  }
  const layers: LayerEntry[] = []
  for (const node of Array.from(projectLayers.children)) {
    if (node.tagName !== 'maplayer') continue
    try {
      const layer = parseMapLayer(node, notes, photoSettings, options)
      if (layer) layers.push(layer)
    } catch (err) {
      notes.push({
        layerId: node.querySelector('id')?.textContent?.trim() ?? '',
        layerName: node.querySelector('layername')?.textContent?.trim() ?? '',
        field: null,
        reason: 'layer',
        text: null
      })
      devLog('qgs/parseLayers', 'failed to parse a maplayer; skipping', {
        error: String(err),
        id: node.querySelector('id')?.textContent ?? '<unknown>'
      })
    }
  }
  return layers
}

/** What a project's field-app settings say about new files, for every layer. */
interface ProjectPhotoSettings {
  /** The Mergin Maps plugin's naming expressions, by layer id and field name (`parseMerginPhotoNaming`). */
  merginNaming: Record<string, Record<string, string>>
  /** QFieldSync's longest side for a photo (`parseQfieldSyncMaxImageSize`). */
  maxLongSide: number | null
  /** The Mergin Maps plugin's shortest side for a photo (`parseMerginPhotoShortSide`). */
  maxShortSide: number | null
}

function parseMapLayer(maplayer: Element, notes: ProjectNote[], photoSettings: ProjectPhotoSettings, options: ParseOptions): LayerEntry | null {
  const id = maplayer.querySelector('id')?.textContent?.trim()
  const name = maplayer.querySelector('layername')?.textContent?.trim() ?? ''
  if (!id) return null
  const layerNotes: ProjectNote[] = []
  const fieldRulesLeftOut = nameRecord<FieldRuleLeftOut[]>()
  const note: NoteSink = (reason, field, text, strength) => {
    layerNotes.push({ layerId: id, layerName: name, field, reason, text })
    if (field !== null && (reason === 'widget' || reason === 'default' || reason === 'constraint')) {
      (fieldRulesLeftOut[field] ??= []).push({ rule: reason, text, ...(strength ? { strength } : {}) })
    }
  }

  const type = maplayer.getAttribute('type') ?? ''
  const geometryType = maplayer.getAttribute('geometry') || null
  const wkbType = maplayer.getAttribute('wkbType') || null

  const crs = maplayer.querySelector('srs spatialrefsys authid')?.textContent?.trim() || null
  const extent = parseBoundingBox(maplayer, 'extent')
  const wgs84Extent = parseBoundingBox(maplayer, 'wgs84extent')

  const datasourceText = directChildText(maplayer, 'datasource') ?? ''
  const providerHint = directChildText(maplayer, 'provider') ?? null
  const dataSource = parseDataSource(datasourceText, providerHint)

  const fieldNames = parseFieldNames(maplayer)
  const fieldAliases = parseFieldAliases(maplayer)
  const { styles, activeIndex } = parseLayerStyles(maplayer)
  const fieldValueRelations = parseFieldValueRelations(maplayer)
  const fieldRelationReferences = parseFieldRelationReferences(maplayer)
  const fieldAttachments = parseFieldAttachments(maplayer, photoSettings.merginNaming[id] ?? nameRecord<string>(), photoSettings)
  const fieldValueMaps = parseFieldValueMaps(maplayer)

  if (dataSource.kind === 'unsupported') note('source', null, dataSource.hint)
  noteUnreadWidgets(maplayer, { fieldValueRelations, fieldAttachments, fieldValueMaps }, note)

  const layer: LayerEntry = {
    id,
    name,
    type,
    geometryType,
    wkbType,
    shortName: directChildText(maplayer, 'shortname') || null,
    serverAbstract: directChildText(maplayer, 'abstract') || null,
    serverKeywords: parseServerKeywords(maplayer),
    crs,
    extent,
    wgs84Extent,
    dataSource,
    displayField: parseDisplayField(maplayer),
    displayExpression: parseDisplayExpression(maplayer),
    // isVisible is set later by parseQgsXml after the layer tree is parsed,
    // since visibility flows from the layer-tree-layer's `checked` attribute
    // (and parent groups), not from the maplayer itself.
    isVisible: true,
    queryable: parseQueryable(maplayer),
    opacity: parseOpacity(maplayer),
    editable: maplayer.getAttribute('readOnly') !== '1',
    fieldNames,
    fieldAliases,
    fieldComments: parseFieldComments(maplayer),
    ...serverHiddenFieldsOf(maplayer),
    styles,
    activeStyleIndex: activeIndex,
    resourceMetadata: parseLayerResourceMetadata(maplayer),
    attribution: parseLayerAttribution(maplayer),
    fieldValueMaps,
    isPrivate: parsePrivate(maplayer),
    legendImage: parseLegendImage(maplayer),
    fieldValueRelations,
    ...(Object.keys(fieldRelationReferences).length > 0 ? { fieldRelationReferences } : {}),
    fieldAttachments,
    fieldEditRules: parseFieldEditRules(maplayer, note, options),
    icon: parseLayerIcon(maplayer),
    addedMessage: parseAddedMessage(maplayer),
    geometryOptions: parseGeometryOptions(maplayer),
    variables: parseLayerVariables(maplayer),
    formOnAdd: parseFormOnAdd(maplayer),
    mapTip: parseMapTip(maplayer),
    fieldIcons: parseFieldIcons(maplayer),
    fieldControls: parseFieldControls(maplayer),
    fieldNoData: parseFieldNoData(maplayer),
    formLayout: parseFormLayout(maplayer),
    scaleRange: parseScaleRange(maplayer),
    locks: parseQfieldSyncLocks(maplayer),
    rawXml: new XMLSerializer().serializeToString(maplayer)
  }
  const virtualFields = parseVirtualFields(maplayer)
  if (virtualFields.length > 0) layer.virtualFields = virtualFields
  // A reader works a computed column out with `readQgisExpression`'s geometry, and the reads by a key the caller says it answers, so one it cannot read is listed as left out, and still written.
  const { keyLookups, keyAggregates, keyShapeTests } = options
  for (const field of virtualFields) {
    if (!readQgisExpression(field.expression, { geometry: true, keyLookups, keyAggregates, keyShapeTests })) (fieldRulesLeftOut[field.name] ??= []).push({ rule: 'computed', text: field.expression })
  }
  if (Object.keys(fieldRulesLeftOut).length > 0) layer.fieldRulesLeftOut = fieldRulesLeftOut
  const actions = parseActions(maplayer)
  if (actions.length > 0) layer.actions = actions
  // Added once the layer is read whole, so a layer that fails part way leaves one `layer` note.
  notes.push(...layerNotes)
  return layer
}

/**
 * Adds a note about the layer being read: the reason, the field (null for the
 * layer's own setting) and the setting's text. A field's widget, default or
 * constraint is also kept as one of its `fieldRulesLeftOut`, with a constraint
 * expression's `strength`.
 */
type NoteSink = (reason: ProjectNoteReason, field: string | null, text: string | null, strength?: 'enforced' | 'warn') => void

/**
 * The edit widgets whose settings a Collection carries, by the type QGIS saves
 * in `<editWidget type>`. `TextEdit` is QGIS's plain text box, of which only
 * Multiline is carried. An empty type is a field with no widget set.
 */
const READ_WIDGET_TYPES = new Set(['', 'TextEdit', 'ValueMap', 'ValueRelation', 'RelationReference', 'ExternalResource', 'Hidden', 'Color', 'CheckBox', 'Range', 'DateTime', 'UuidGenerator', 'UniqueValues', 'Classification'])

/**
 * Notes each field's widget the Collection does not carry: one of a type not
 * in `READ_WIDGET_TYPES`, and a Value Relation or Attachment widget its reader
 * above passed over. A Classification widget whose active style lists no
 * categories is noted too: QGIS shows it as an empty list, which the
 * Collection does not carry.
 */
function noteUnreadWidgets(
  maplayer: Element,
  read: { fieldValueRelations: Record<string, FieldValueRelation>, fieldAttachments: Record<string, FieldAttachment>, fieldValueMaps: Record<string, FieldValueMapEntry[]> },
  note: NoteSink
): void {
  const seen = new Set<string>()
  for (const [name, editWidget] of layerEditWidgets(maplayer)) {
    if (seen.has(name) || !editWidget) continue
    seen.add(name)
    const type = editWidget.getAttribute('type') ?? ''
    const passedOver = (type === 'ValueRelation' && !read.fieldValueRelations[name]) ||
      (type === 'ExternalResource' && !read.fieldAttachments[name]) ||
      (type === 'Classification' && !read.fieldValueMaps[name])
    if (!READ_WIDGET_TYPES.has(type) || passedOver) note('widget', name, type)
  }
}

/**
 * The fields QGIS Server hides from WMS and from WFS. QGIS saves each field's
 * choice as `configurationFlags` on its `<fieldConfiguration><field>`, holding
 * `HideFromWms` and `HideFromWfs` joined by `|`, and a project saved by QGIS
 * 3.14 or older as the lists `<excludeAttributesWMS>` and
 * `<excludeAttributesWFS>` of `<attribute>` names, which QGIS still reads and
 * adds to the flags (`QgsVectorLayer::readSymbology`,
 * `src/core/vector/qgsvectorlayer.cpp`, `qgis/QGIS@master` at `ec40788`, read
 * 2026-11-06). Only the layer's own blocks are read, never a saved style's.
 */
function serverHiddenFieldsOf(maplayer: Element): { serverHiddenFields?: ServerHiddenFields } {
  const wms = new Set<string>()
  const wfs = new Set<string>()
  for (const [name, field] of layerFields(maplayer)) {
    const flags = configurationFlagsOf(field)
    if (flags.includes('HideFromWms')) wms.add(name)
    if (flags.includes('HideFromWfs')) wfs.add(name)
  }
  for (const [element, into] of [['excludeAttributesWMS', wms], ['excludeAttributesWFS', wfs]] as const) {
    for (const attribute of directChild(maplayer, element)?.querySelectorAll(':scope > attribute') ?? []) {
      const name = attribute.textContent?.trim()
      if (name) into.add(name)
    }
  }
  if (wms.size === 0 && wfs.size === 0) return {}
  return { serverHiddenFields: { wms: [...wms], wfs: [...wfs] } }
}

/**
 * Reads a `<resourceMetadata>` block — a direct child of `<maplayer>`, sibling
 * to `<srs>`. Both `<maplayer>` elements in
 * `packages/quac/src/tests/fixtures/qgis/graffiti/graffiti.qgs` have one, empty fields and
 * all; an absent block (a layer saved by something other than QGIS) reads the
 * same as one with nothing filled in.
 *
 * `license` reads the first non-blank `<license>` element: QGIS writes each
 * licence as its own sibling element under `<resourceMetadata>` rather than a
 * wrapper holding several (`QgsLayerMetadata::writeMetadataXml`,
 * `src/core/metadata/qgslayermetadata.cpp`, `qgis/QGIS@master`, read
 * 2026-08-12) — this repo's fixtures never populate one, so the element name
 * is checked against that source rather than a sample file.
 */
function parseLayerResourceMetadata(maplayer: Element): LayerResourceMetadata {
  const block = directChild(maplayer, 'resourceMetadata')
  if (!block) {
    return { abstract: null, license: null, keywords: [], contacts: [], links: [], temporalInterval: null }
  }

  const abstractText = directChildText(block, 'abstract')
  const license = Array.from(block.querySelectorAll(':scope > license'))
    .map((node) => node.textContent?.trim() ?? '')
    .find((text) => text.length > 0) ?? null

  return {
    abstract: abstractText && abstractText.length > 0 ? abstractText : null,
    license,
    keywords: parseMetadataKeywords(block),
    contacts: parseMetadataContacts(block),
    links: parseMetadataLinks(block),
    temporalInterval: parseResourceMetadataTemporal(block)
  }
}

/**
 * Every `<keyword>` of a project's `<projectMetadata>` or a layer's
 * `<resourceMetadata>` block, in any of its `<keywords>` vocabularies, trimmed,
 * each once, in order.
 */
export function parseMetadataKeywords(block: Element): string[] {
  const keywords: string[] = []
  const seenKeywords = new Set<string>()
  for (const keyword of block.querySelectorAll(':scope > keywords > keyword')) {
    const text = keyword.textContent?.trim()
    if (!text || seenKeywords.has(text)) continue
    seenKeywords.add(text)
    keywords.push(text)
  }
  return keywords
}

/** Every `<contact>` of a project's `<projectMetadata>` or a layer's `<resourceMetadata>` block that has a name or an organisation. */
export function parseMetadataContacts(block: Element): LayerContact[] {
  const contacts: LayerContact[] = []
  for (const contact of block.querySelectorAll(':scope > contact')) {
    const contactName = directChildText(contact, 'name') ?? ''
    const organization = directChildText(contact, 'organization') ?? ''
    const email = directChildText(contact, 'email') ?? ''
    const role = directChildText(contact, 'role') ?? ''
    if (!contactName && !organization) continue
    contacts.push({ name: contactName, organization, email, role })
  }
  return contacts
}

/** Every `<links><link>` of a project's `<projectMetadata>` or a layer's `<resourceMetadata>` block that has a url. */
export function parseMetadataLinks(block: Element): MetadataLink[] {
  const links: MetadataLink[] = []
  for (const link of block.querySelectorAll(':scope > links > link')) {
    const url = link.getAttribute('url')?.trim() ?? ''
    if (!url) continue
    links.push({
      name: link.getAttribute('name')?.trim() ?? '',
      url,
      format: link.getAttribute('format')?.trim() ?? '',
      mimeType: link.getAttribute('mimeType')?.trim() ?? ''
    })
  }
  return links
}

/**
 * Reads `<resourceMetadata><extent><temporal>`'s declared range: a
 * `<period><start>`/`<end>` — the shape `graffiti.qgs` writes, empty — or a
 * single `<instant>` read as both ends of the interval. No fixture in this
 * repo has an `<instant>`, so that alternative is checked instead against
 * `QgsLayerMetadata::writeMetadataXml` (`src/core/metadata/qgslayermetadata.cpp`,
 * `qgis/QGIS@master`, read 2026-08-12), which writes one or the other. Null
 * when the block declares neither, or declares them blank.
 */
function parseResourceMetadataTemporal(block: Element): [string | null, string | null] | null {
  const temporal = block.querySelector(':scope > extent > temporal')
  if (!temporal) return null

  const period = directChild(temporal, 'period')
  if (period) {
    const start = directChildText(period, 'start')
    const end = directChildText(period, 'end')
    if (!start && !end) return null
    return [start || null, end || null]
  }

  const instant = directChildText(temporal, 'instant')
  return instant ? [instant, instant] : null
}

/**
 * Reads `<attribution href="...">text</attribution>` — a direct child of
 * `<maplayer>`, separate from `<resourceMetadata>` (verified against
 * a saved QGIS project, where it sits alongside
 * `<resourceMetadata>` and `<provider>`). Null when the layer declares none.
 */
function parseLayerAttribution(maplayer: Element): LayerAttribution | null {
  const node = directChild(maplayer, 'attribution')
  const text = node?.textContent?.trim()
  if (!text) return null
  const href = node?.getAttribute('href')?.trim()
  return { text, href: href && href.length > 0 ? href : null }
}

/**
 * The layer's **Keyword list** under Layer Properties → QGIS Server, saved as
 * `<maplayer><keywordList><value>`. QGIS joins the values with commas and QGIS
 * Server's GetCapabilities splits them at commas again and trims each
 * (`QgsMapLayerServerProperties::readXml`,
 * `src/core/qgsmaplayerserverproperties.cpp`, and `writeServerProperties`,
 * `src/server/services/wms/qgswmsgetcapabilities.cpp`, `qgis/QGIS@release-3_44`,
 * read 2026-12-04), so each value is split at commas here too, and each
 * keyword trimmed, a blank one left out and a repeated one kept once.
 */
function parseServerKeywords(maplayer: Element): string[] {
  const keywords: string[] = []
  for (const value of directChild(maplayer, 'keywordList')?.querySelectorAll(':scope > *') ?? []) {
    for (const part of (value.textContent ?? '').split(',')) {
      const keyword = part.trim()
      if (keyword && !keywords.includes(keyword)) keywords.push(keyword)
    }
  }
  return keywords
}

/** `QgsValueMapFieldFormatter::NULL_VALUE`: the stored value of a value map's blank entry. */
const VALUE_MAP_NULL_CODE = '{2839923C-8B7D-419E-B84B-CA2FE9B80EC7}'

/**
 * Reads every field's ValueMap or Classification edit widget into its picklist, keyed by field
 * name. QGIS 3.x writes a widget's config as a generic `<Option>` tree
 * (verified in this project's own fixtures, e.g.
 * a saved QGIS project's `TextEdit`/`CheckBox` field
 * configs); for `ValueMap` specifically, each entry is a nested
 * `<Option type="Map">` holding one `<Option>` whose `name` is the display
 * label and `value` is what QGIS stores
 * (`QgsValueMapConfigDlg`, `src/gui/editorwidgets/qgsvaluemapconfigdlg.cpp`,
 * `qgis/QGIS@master`, read 2026-08-12 — no fixture in this repo has a
 * ValueMap widget to check the shape against directly):
 *
 *   <editWidget type="ValueMap">
 *     <config>
 *       <Option type="Map">
 *         <Option type="List" name="map">
 *           <Option type="Map">
 *             <Option type="QString" name="Waiting" value="waiting"/>
 *           </Option>
 *         </Option>
 *       </Option>
 *     </config>
 *   </editWidget>
 *
 * Older projects write the map flat instead, as one `<Option type="Map"
 * name="map">` whose children are the entries; QGIS reads both
 * (`QgsValueMapFieldFormatter::representValue`,
 * `src/core/fieldformatter/qgsvaluemapfieldformatter.cpp`, read 2026-10-23).
 *
 * QGIS writes the blank entry's value as the fixed code
 * `QgsValueMapFieldFormatter::NULL_VALUE` (same file); it is read as an empty
 * string, the blank choice's label.
 *
 * A Classification widget's entries are the categories of the layer's active
 * style (`readActiveStyleCategories`), which QGIS lists in the same kind of
 * combo box.
 *
 * A field with neither widget, or one with no entries, is absent from the
 * returned map.
 */
function parseFieldValueMaps(maplayer: Element): Record<string, FieldValueMapEntry[]> {
  const result = nameRecord<FieldValueMapEntry[]>()
  let categories: FieldValueMapEntry[] | null | undefined
  for (const [name, editWidget] of layerEditWidgets(maplayer)) {
    if (result[name]) continue

    // A Classification widget's choices are the active style's categories (`readActiveStyleCategories`).
    if (editWidget?.getAttribute('type') === 'Classification') {
      categories ??= readActiveStyleCategories(maplayer)
      if (categories?.length) result[name] = categories.map((entry) => ({ ...entry }))
      continue
    }

    if (editWidget?.getAttribute('type') !== 'ValueMap') continue

    const mapList = editWidget.querySelector(':scope > config > Option[type="Map"] > Option[type="List"][name="map"]')
    const flatMap = editWidget.querySelector(':scope > config > Option[type="Map"] > Option[type="Map"][name="map"]')
    const options = mapList
      ? mapList.querySelectorAll(':scope > Option[type="Map"] > Option')
      : flatMap?.querySelectorAll(':scope > Option') ?? []

    const entries: FieldValueMapEntry[] = []
    for (const entry of options) {
      const label = entry.getAttribute('name')
      const value = entry.getAttribute('value')
      if (label && value !== null) entries.push({ value: value === VALUE_MAP_NULL_CODE ? '' : value, label })
    }
    if (entries.length > 0) result[name] = entries
  }
  return result
}

/**
 * Reads every field's Value Relation edit widget, keyed by field name. QGIS
 * writes the widget's config as the same flat `<Option>` map the `TextEdit`
 * and `CheckBox` widgets use (`QgsValueRelationConfigDlg::config`,
 * `src/gui/editorwidgets/qgsvaluerelationconfigdlg.cpp`, `qgis/QGIS@master`,
 * read 2026-10-24):
 *
 *   <editWidget type="ValueRelation">
 *     <config>
 *       <Option type="Map">
 *         <Option type="QString" value="asset_types_1" name="Layer"/>
 *         <Option type="QString" value="Asset types" name="LayerName"/>
 *         <Option type="QString" value="name" name="Key"/>
 *         <Option type="QString" value="name" name="Value"/>
 *         <Option type="bool" value="false" name="AllowNull"/>
 *         <Option type="bool" value="true" name="OrderByValue"/>
 *       </Option>
 *     </config>
 *   </editWidget>
 *
 * The lookup is named by `Layer` (its id) and `LayerName`; a widget naming
 * neither, or with no `Key` or no `Value`, is skipped, since no list can come
 * from it. The order follows the formatter's: `OrderByValue` first, then
 * `OrderByField` where it names a field, and the key otherwise
 * (`QgsValueRelationFieldFormatter::createCache`,
 * `src/core/fieldformatter/qgsvaluerelationfieldformatter.cpp`, same commit).
 *
 * The widget also names the lookup field the list is grouped by (`Group`),
 * whether each group's name is shown (`DisplayGroupName`), an expression giving
 * each entry's description (`Description`), the columns a list of several
 * choices is laid out in (`NofColumns`, 1 to 10 in the dialog, read as at
 * least 1 as `QgsValueRelationWidgetWrapper::columnCount` does) and whether it
 * offers a completer (`UseCompleter`). The completer matches anywhere in an
 * entry where `CompleterMatchFlags` holds `Qt::MatchContains` (1), and from its
 * start otherwise, including where the key is absent, as
 * `QgsValueRelationWidgetWrapper::initWidget` reads it
 * (`src/gui/editorwidgets/qgsvaluerelationwidgetwrapper.cpp`,
 * `qgis/QGIS@f6e3683`, read 2026-12-08; the dialog writes 2,
 * `Qt::MatchStartsWith`, when **Only match from the beginning of the string**
 * is ticked).
 *
 * A field with no ValueRelation widget is absent from the returned map.
 */
/** `Qt::MatchContains`, as a Value Relation's `CompleterMatchFlags` saves it. */
const QT_MATCH_CONTAINS = 1

function parseFieldValueRelations(maplayer: Element): Record<string, FieldValueRelation> {
  const result = nameRecord<FieldValueRelation>()
  for (const [name, editWidget] of layerEditWidgets(maplayer)) {
    if (result[name]) continue

    if (editWidget?.getAttribute('type') !== 'ValueRelation') continue

    const options = readOptionMap(editWidget)

    const layerId = readTrimmedOption(options, 'Layer') ?? ''
    const layerName = readTrimmedOption(options, 'LayerName') ?? ''
    const keyField = readTrimmedOption(options, 'Key')
    const valueField = readTrimmedOption(options, 'Value')
    if ((!layerId && !layerName) || !keyField || !valueField) continue

    const orderField = readFlag(options, 'OrderByField') ? readTrimmedOption(options, 'OrderByFieldName') : null
    result[name] = {
      layerId,
      layerName,
      keyField,
      valueField,
      filterExpression: readTrimmedOption(options, 'FilterExpression') ?? '',
      allowNull: readFlag(options, 'AllowNull'),
      allowMulti: readFlag(options, 'AllowMulti'),
      orderBy: readFlag(options, 'OrderByValue') ? 'value' : orderField ? 'field' : 'key',
      orderField: readFlag(options, 'OrderByValue') ? null : orderField,
      descending: readFlag(options, 'OrderByDescending'),
      groupField: readTrimmedOption(options, 'Group'),
      displayGroupName: readFlag(options, 'DisplayGroupName'),
      descriptionExpression: readTrimmedOption(options, 'Description') ?? '',
      columns: Math.max(1, readQtInt(options.get('NofColumns') ?? null)),
      completer: !readFlag(options, 'UseCompleter') ? null
        : (readQtInt(options.get('CompleterMatchFlags') ?? null) & QT_MATCH_CONTAINS) !== 0 ? 'contains' : 'starts_with'
    }
  }
  return result
}

/**
 * Reads every field's Relation Reference edit widget, keyed by field name.
 * QGIS writes its config as a flat `<Option>` map
 * (`QgsRelationReferenceConfigDlg::config`,
 * `src/gui/editorwidgets/qgsrelationreferenceconfigdlg.cpp`,
 * `qgis/QGIS@release-3_40`, read 2026-12-02):
 *
 *   <editWidget type="RelationReference">
 *     <config>
 *       <Option type="Map">
 *         <Option type="QString" value="trees_inspections" name="Relation"/>
 *         <Option type="bool" value="false" name="AllowNULL"/>
 *         <Option type="QString" value="" name="FilterExpression"/>
 *         <Option type="StringList" name="FilterFields">
 *           <Option type="QString" value="district"/>
 *         </Option>
 *         <Option type="bool" value="true" name="ChainFilters"/>
 *         <Option type="QString" value="&quot;planted&quot;" name="OrderExpression"/>
 *         <Option type="bool" value="false" name="OrderDescending"/>
 *         <Option type="bool" value="true" name="MapIdentification"/>
 *         <Option type="bool" value="true" name="FetchLimitActive"/>
 *         <Option type="int" value="100" name="FetchLimitNumber"/>
 *       </Option>
 *     </config>
 *   </editWidget>
 *
 * `FilterFields` is a string list, written as `QgsXmlUtils::writeVariant`
 * writes one (`src/core/qgsxmlutils.cpp`, `qgis/QGIS@master`, read
 * 2026-12-08): an `<Option type="QString">` per field, and no `type` where
 * the list is empty. QGIS's wrapper reads `ChainFilters` only beside
 * `FilterFields`, takes `ShowOpenFormButton` as on where it is unset, and
 * limits the list to `FetchLimitNumber` only where `FetchLimitActive` is on
 * (`QgsRelationReferenceWidgetWrapper::initWidget`, same commit). Where
 * `FetchLimitActive` is unset QGIS uses its own setting, which a project does
 * not hold, so no limit is read.
 *
 * Every Relation Reference widget is read, as QGIS falls back to the first
 * relation joining the field where `Relation` names none or one the project
 * lacks, and leaves `AllowNULL` unset to mean "blank unless the field must
 * not be empty" (`QgsRelationReferenceWidgetWrapper::initWidget`,
 * `src/gui/editorwidgets/qgsrelationreferencewidgetwrapper.cpp`, same
 * branch). The catalogue resolves both.
 *
 * A field with no RelationReference widget is absent from the returned map.
 */
function parseFieldRelationReferences(maplayer: Element): Record<string, FieldRelationReference> {
  const result = nameRecord<FieldRelationReference>()
  for (const [name, editWidget] of layerEditWidgets(maplayer)) {
    if (result[name]) continue
    if (editWidget?.getAttribute('type') !== 'RelationReference') continue

    const options = readOptionMap(editWidget)
    const filterFields = readOptionStringList(editWidget, 'FilterFields').map((field) => field.trim()).filter(Boolean)
    const fetchLimit = readFlag(options, 'FetchLimitActive') ? Number.parseInt(options.get('FetchLimitNumber') ?? '', 10) : Number.NaN
    result[name] = {
      relationId: readTrimmedOption(options, 'Relation') ?? '',
      allowNull: options.has('AllowNULL') ? readFlag(options, 'AllowNULL') : null,
      filterExpression: readTrimmedOption(options, 'FilterExpression') ?? '',
      filterFields,
      chainFilters: filterFields.length > 0 && readFlag(options, 'ChainFilters'),
      orderExpression: readTrimmedOption(options, 'OrderExpression') ?? '',
      orderDescending: readFlag(options, 'OrderDescending'),
      mapIdentification: readFlag(options, 'MapIdentification'),
      showForm: readFlag(options, 'ShowForm'),
      showOpenFormButton: readFlag(options, 'ShowOpenFormButton', true),
      allowAddFeatures: readFlag(options, 'AllowAddFeatures'),
      readOnly: readFlag(options, 'ReadOnly'),
      fetchLimit: Number.isInteger(fetchLimit) && fetchLimit > 0 ? fetchLimit : null
    }
  }
  return result
}

/**
 * QGIS's `DocumentViewerContent`, by its own order from zero
 * (`src/gui/qgsexternalresourcewidget.h`, `qgis/QGIS@master`, read
 * 2026-08-29). `NoContent` is index 0 and reads as null.
 */
const DOCUMENT_VIEWERS: FieldAttachment['viewer'][] = [null, 'image', 'web', 'audio', 'video']

/**
 * QGIS's `QgsFileWidget::RelativeStorage`, by its own order from zero
 * (`src/gui/qgsfilewidget.h`, same commit).
 */
const RELATIVE_STORAGE: FieldAttachment['relativeStorage'][] = ['absolute', 'project', 'default-root']

/**
 * The `QgsFileWidget::StorageMode` values that pick one file — `GetFile` and
 * `SaveFile`, indices 0 and 3 of `GetFile, GetDirectory, GetMultipleFiles,
 * SaveFile` (`src/gui/qgsfilewidget.h`, same commit). A widget set to either
 * of the other two stores a directory or a list, neither of which is the
 * single path `quac:attachment` declares.
 */
const SINGLE_FILE_STORAGE_MODES = new Set([0, 3])

/**
 * Reads every field's Attachment edit widget into what the catalogue records,
 * keyed by field name. QGIS registers the widget as `ExternalResource`
 * (`QgsEditorWidgetRegistry::initEditors`,
 * `src/gui/editorwidgets/core/qgseditorwidgetregistry.cpp`, `qgis/QGIS@master`,
 * read 2026-08-29) and writes its config as the same flat `<Option>` map the
 * `TextEdit` and `CheckBox` widgets use in
 * `packages/quac/src/tests/fixtures/qgis/graffiti/graffiti.qgs`:
 *
 *   <editWidget type="ExternalResource">
 *     <config>
 *       <Option type="Map">
 *         <Option type="QString" value="photos" name="DefaultRoot"/>
 *         <Option type="int" value="1" name="DocumentViewer"/>
 *         <Option type="int" value="1" name="RelativeStorage"/>
 *       </Option>
 *     </config>
 *   </editWidget>
 *
 * The widget writes more keys than these four; the rest are left behind
 * and the catalogue does not carry them. A value-less `<Option type="invalid">`,
 * which QGIS writes for an unset key, is skipped rather than read as blank.
 * A widget whose `StorageMode` picks a directory or several files is not an
 * attachment here.
 *
 * The field apps' settings for a new file are added: the naming expression
 * QFieldSync sets for the field (`parseQfieldSyncAttachmentNaming`), else the
 * one the Mergin Maps plugin sets (`merginNaming`), and for an image the
 * project's size limits (`sizes`).
 *
 * A field with no ExternalResource widget is absent from the returned map.
 */
function parseFieldAttachments(
  maplayer: Element,
  merginNaming: Record<string, string>,
  sizes: Pick<ProjectPhotoSettings, 'maxLongSide' | 'maxShortSide'>
): Record<string, FieldAttachment> {
  const result = nameRecord<FieldAttachment>()
  const qfieldNaming = parseQfieldSyncAttachmentNaming(maplayer)
  for (const [name, editWidget] of layerEditWidgets(maplayer)) {
    if (result[name]) continue

    if (editWidget?.getAttribute('type') !== 'ExternalResource') continue

    const options = readOptionMap(editWidget)

    const storageMode = options.get('StorageMode')
    if (storageMode !== undefined && !SINGLE_FILE_STORAGE_MODES.has(Number(storageMode))) continue

    const viewer = DOCUMENT_VIEWERS[Number(options.get('DocumentViewer'))] ?? null
    const storageUrlExpression = readWidgetProperty(editWidget, 'storageUrl')
    const storageType = readTrimmedOption(options, 'StorageType')
    const storageUrl = readTrimmedOption(options, 'StorageUrl')
    const useLink = readFlag(options, 'UseLink')
    result[name] = {
      viewer,
      filter: readTrimmedOption(options, 'FileWidgetFilter'),
      defaultRoot: readTrimmedOption(options, 'DefaultRoot'),
      relativeStorage: RELATIVE_STORAGE[Number(options.get('RelativeStorage'))] ?? 'absolute',
      // QFieldSync's first where a project sets both.
      naming: qfieldNaming[name] ?? merginNaming[name] ?? null,
      // Both apps shrink only a photo.
      maxLongSide: viewer === 'image' ? sizes.maxLongSide : null,
      maxShortSide: viewer === 'image' ? sizes.maxShortSide : null,
      storage: storageType
        ? {
            type: storageType,
            url: storageUrl && !mayCarryCredential(storageUrl) ? storageUrl : null,
            urlExpression: storageUrlExpression && !mayCarryCredential(storageUrlExpression) ? storageUrlExpression : null
          }
        : null,
      defaultRootExpression: readWidgetProperty(editWidget, 'propertyRootPath'),
      viewerExpression: readWidgetProperty(editWidget, 'documentViewerContent'),
      link: useLink ? (readFlag(options, 'FullUrl') ? 'full_path' : 'file_name') : null,
      showPath: readFlag(options, 'FileWidget', true),
      showButton: readFlag(options, 'FileWidgetButton', true),
      viewerWidth: readViewerSize(options.get('DocumentViewerWidth')),
      viewerHeight: readViewerSize(options.get('DocumentViewerHeight'))
    }
  }
  return result
}

/**
 * Reads one of an edit widget's data-defined properties, from the property
 * collection QGIS saves in its config as `PropertyCollection`
 * (`QgsExternalResourceConfigDlg::config`,
 * `src/gui/editorwidgets/qgsexternalresourceconfigdlg.cpp`, `qgis/QGIS@master`,
 * read 2026-12-08), in the form `QgsPropertyCollection::toVariant` writes,
 * as `parseDataDefinedEditable` reads a field's:
 *
 *   <Option type="Map" name="PropertyCollection">
 *     <Option type="QString" value="" name="name"/>
 *     <Option type="Map" name="properties">
 *       <Option type="Map" name="storageUrl">
 *         <Option type="bool" value="true" name="active"/>
 *         <Option type="QString" value="'https://files.example.test/' || &quot;site&quot;" name="expression"/>
 *         <Option type="int" value="3" name="type"/>
 *       </Option>
 *     </Option>
 *     <Option type="QString" value="collection" name="type"/>
 *   </Option>
 *
 * The property's names are `QgsWidgetWrapper::propertyDefinitions`'s
 * (`src/gui/editorwidgets/core/qgswidgetwrapper.cpp`): `propertyRootPath`,
 * `documentViewerContent` and `storageUrl`. An expression (type 3) is read as
 * written, and a field (type 2) as the field's name in double quotes. Null
 * where the property is absent, not active, of another type, or blank.
 */
function readWidgetProperty(editWidget: Element, key: string): string | null {
  const property = editWidget.querySelector(`:scope > config > Option[type="Map"] > Option[name="PropertyCollection"] > Option[name="properties"] > Option[name="${key}"]`)
  if (!property) return null
  const values = new Map<string, string>()
  for (const option of Array.from(property.children)) {
    const name = option.getAttribute('name')
    if (name && option.tagName === 'Option') values.set(name, option.getAttribute('value') ?? '')
  }
  const active = values.get('active')?.trim().toLowerCase()
  if (active !== 'true' && active !== '1') return null
  switch (Number.parseInt(values.get('type') ?? '', 10)) {
    case 2: {
      const field = values.get('field')?.trim()
      return field ? `"${field.replaceAll('"', '""')}"` : null
    }
    case 3:
      return values.get('expression')?.trim() || null
    default:
      return null
  }
}

/**
 * Whether text holds an address that may carry a credential, which a catalogue
 * never writes: one with a user name or password before its host, such as
 * `https://name:password@files.example.test/`, or one with a query string,
 * which can hold a signature, a token or a key, such as
 * `https://store.example.test/docs?sv=2024&sig=abc`. Text holding several
 * addresses, such as an expression, is tested at each.
 */
function mayCarryCredential(text: string): boolean {
  return /[a-z][a-z0-9+.-]*:\/\/[^/\s'"@]*@/i.test(text) || /[a-z][a-z0-9+.-]*:\/\/[^\s'"?]*\?/i.test(text)
}

/** The document viewer's width or height, in pixels: a whole number above 0, or null for Auto. */
function readViewerSize(value: string | undefined): number | null {
  const size = Number((value ?? '').trim())
  return /^\s*\+?\d+\s*$/.test(value ?? '') && Number.isSafeInteger(size) && size > 0 ? size : null
}

/**
 * The default-value expressions read as `now`, compared with spaces removed
 * and in lower case. `$now` is QGIS's older spelling of `now()`.
 */
const NOW_EXPRESSIONS = new Set(['now()', '$now', 'to_date(now())', 'to_datetime(now())'])

/**
 * Reads the Attributes Form settings the catalogue records for every field, keyed
 * by field name. QGIS writes them as blocks of the layer's own, shown here as
 * `packages/quac/src/tests/fixtures/qgis/graffiti/graffiti.qgs` writes them:
 *
 *   <fieldConfiguration>
 *     <field name="date_report"><editWidget type="Hidden">…</editWidget></field>
 *   </fieldConfiguration>
 *   <defaults>
 *     <default field="date_report" expression="" applyOnUpdate="0"/>
 *   </defaults>
 *   <constraints>
 *     <constraint field="date_report" constraints="0" notnull_strength="0" unique_strength="0" exp_strength="0"/>
 *   </constraints>
 *   <editable>
 *     <field editable="1" name="date_report"/>
 *   </editable>
 *   <reuseLastValuePolicy>
 *     <field name="date_report" reuseLastValuePolicy="AllowedDefaultOn"/>
 *   </reuseLastValuePolicy>
 *   <duplicatePolicies>
 *     <policy field="date_report" policy="DefaultValue"/>
 *   </duplicatePolicies>
 *   <constraintExpressions>
 *     <constraint field="date_report" exp="" desc=""/>
 *   </constraintExpressions>
 *
 * A default is kept as a `defaultValue` where `parseDefaultExpression` reads it,
 * as a `defaultExpression` where only `readQgisExpression` does, and otherwise
 * left out. A constraint expression follows the same rule, and is read with its
 * reads of another layer by geometry (`LayerLookup`). Either is read with
 * its reads of another layer by a key only where the caller says `keyLookups`,
 * `keyAggregates` or `keyShapeTests` (`ParseOptions`). A field the
 * `<editable>` block does not list is editable. A field with none of these
 * settings is absent from the returned map.
 */
function parseFieldEditRules(maplayer: Element, note: NoteSink, options: ParseOptions): Record<string, FieldEditRule> {
  const { keyLookups = false, keyAggregates = false, keyShapeTests = false } = options
  const result = nameRecord<FieldEditRule>()
  const ruleFor = (name: string): FieldEditRule => {
    result[name] ??= { readOnly: false, defaultValue: null, notNull: null, unique: null, hidden: false, reuseLastValue: false, duplicatePolicy: null }
    return result[name]
  }

  // Scoped to the layer's own blocks, as the field configuration is above: a
  // saved alternate style embeds its own copies.
  const fieldsWithExpression = new Set<string>()
  for (const node of directChild(maplayer, 'defaults')?.querySelectorAll(':scope > default') ?? []) {
    const name = node.getAttribute('field')
    const expression = node.getAttribute('expression') ?? ''
    if (!name || !expression.trim()) continue
    fieldsWithExpression.add(name)
    const onUpdate = node.getAttribute('applyOnUpdate') === '1'
    const defaultValue = parseDefaultExpression(expression, onUpdate)
    if (defaultValue) ruleFor(name).defaultValue = defaultValue
    else if (readQgisExpression(expression, { geometry: true, aggregates: true, lookups: true, keyLookups, keyAggregates, keyShapeTests, variables: true, coordinates: true, dates: true })) ruleFor(name).defaultExpression = { expression: expression.trim(), onUpdate }
    else note('default', name, expression.trim())
  }

  // The UUID Generator widget disables its line edit and fills a null field
  // with `QUuid::createUuid().toString()`, which has braces
  // (`QgsUuidWidgetWrapper`, `src/gui/editorwidgets/qgsuuidwidgetwrapper.cpp`,
  // `qgis/QGIS@master`, read 2026-10-23). A default expression fills the field
  // first, so the widget's identifier stands only where there is none. The
  // widget's shortening to a string field's declared length is not followed:
  // a `.qgs` file does not carry a WFS field's length.
  const seenWidgets = new Set<string>()
  const allowNullOff = new Set<string>()
  for (const [name, field] of layerFields(maplayer)) {
    if (seenWidgets.has(name)) continue
    seenWidgets.add(name)
    const widgetType = directChild(field, 'editWidget')?.getAttribute('type')
    if (widgetType === 'Hidden') ruleFor(name).hidden = true
    // The Fields tab's Not searchable, which QGIS's search of the active
    // layer's features skips (`QgsActiveLayerFeaturesLocatorFilter`,
    // `src/app/locator/qgsactivelayerfeatureslocatorfilter.cpp`,
    // `qgis/QGIS@master`, read 2026-11-11).
    if (configurationFlagsOf(field).includes('NotSearchable')) ruleFor(name).notSearchable = true
    // The widget has no settings of its own (`QgsColorWidgetFactory::configWidget`,
    // `src/gui/editorwidgets/qgscolorwidgetfactory.cpp`, `qgis/QGIS@master`,
    // read 2026-10-25).
    if (widgetType === 'Color') ruleFor(name).colour = true
    // A Unique Values widget lists the values the layer holds; with `Editable`
    // it is a text box suggesting them (`QgsUniqueValuesWidgetWrapper`,
    // `src/gui/editorwidgets/qgsuniquevaluewidgetwrapper.cpp`, `qgis/QGIS@master`,
    // read 2026-12-08).
    if (widgetType === 'UniqueValues') ruleFor(name).uniqueValues = { editable: readFlag(readOptionMap(directChild(field, 'editWidget')), 'Editable') }
    // A Text Edit widget is a box of several lines where `IsMultiline` is on
    // (`QgsTextEditWrapper::createWidget`, `src/gui/editorwidgets/qgstexteditwrapper.cpp`,
    // `qgis/QGIS@master`, read 2026-12-04).
    // It is a rich text box, which shows and stores HTML, where `UseHtml` is on
    // as well; `UseHtml` alone changes nothing.
    if (widgetType === 'TextEdit') {
      const options = readOptionMap(directChild(field, 'editWidget'))
      if (readFlag(options, 'IsMultiline')) {
        ruleFor(name).multiline = true
        if (readFlag(options, 'UseHtml')) ruleFor(name).html = true
      }
    }
    if (widgetType === 'CheckBox' || widgetType === 'Range' || widgetType === 'DateTime') {
      readWidgetOptions(field, name, widgetType, ruleFor, allowNullOff)
    }
    if (widgetType === 'UuidGenerator') {
      const rule = ruleFor(name)
      rule.readOnly = true
      if (!fieldsWithExpression.has(name)) rule.defaultValue = { kind: 'uuid', format: 'with_braces', onUpdate: false }
    }
  }

  // `constraints` is a bit mask with Not null as 1, Unique as 2 and Expression
  // as 4, and a missing strength reads as 1, hard; 2 is soft and 0 not set
  // (`QgsVectorLayer::readSymbology`, `src/core/vector/qgsvectorlayer.cpp`, and
  // `QgsFieldConstraints`, `src/core/qgsfieldconstraints.h`, `qgis/QGIS@master`,
  // read 2026-10-23). An expression is kept only where `readQgisExpression`
  // reads it.
  const constraintExpressions = new Map<string, { expression: string, description: string }>()
  for (const node of directChild(maplayer, 'constraintExpressions')?.querySelectorAll(':scope > constraint') ?? []) {
    const name = node.getAttribute('field')
    const expression = (node.getAttribute('exp') ?? '').trim()
    if (name && expression) constraintExpressions.set(name, { expression, description: (node.getAttribute('desc') ?? '').trim() })
  }
  for (const node of directChild(maplayer, 'constraints')?.querySelectorAll(':scope > constraint') ?? []) {
    const name = node.getAttribute('field')
    const constraints = Number(node.getAttribute('constraints') ?? '0')
    if (!name || !Number.isInteger(constraints)) continue
    if (constraints & 1) {
      const notNull = constraintStrength(node.getAttribute('notnull_strength'))
      if (notNull) ruleFor(name).notNull = notNull
    }
    if (constraints & 2) {
      const unique = constraintStrength(node.getAttribute('unique_strength'))
      if (unique) ruleFor(name).unique = unique
    }
    const written = constraintExpressions.get(name)
    const strength = constraintStrength(node.getAttribute('exp_strength'))
    if (constraints & 4 && written && strength) {
      if (readQgisExpression(written.expression, { geometry: true, lookups: true, keyLookups, keyAggregates, keyShapeTests, dates: true })) {
        const expression: FieldConstraintExpression = { expression: written.expression, strength }
        if (written.description) expression.description = written.description
        ruleFor(name).constraintExpression = expression
      } else note('constraint', name, written.expression, strength)
    }
  }

  // A Range with Allow NULL off, or a Date/Time with it off, is a required
  // field.
  // It also raises a Not null that only warns.
  for (const name of allowNullOff) ruleFor(name).notNull = 'enforced'

  // A field absent from `<duplicatePolicies>`, or holding a key QGIS does not
  // know, reads as `Duplicate` (`QgsVectorLayer::readSymbology`,
  // `src/core/vector/qgsvectorlayer.cpp`, `qgis/QGIS@master`, read 2026-10-23).
  for (const node of directChild(maplayer, 'duplicatePolicies')?.querySelectorAll(':scope > policy') ?? []) {
    const name = node.getAttribute('field')
    const policy = node.getAttribute('policy')
    if (name && (policy === 'DefaultValue' || policy === 'UnsetField')) {
      ruleFor(name).duplicatePolicy = policy === 'DefaultValue' ? 'default' : 'unset'
    }
  }

  for (const node of directChild(maplayer, 'editable')?.querySelectorAll(':scope > field') ?? []) {
    const name = node.getAttribute('name')
    if (name && node.getAttribute('editable') === '0') ruleFor(name).readOnly = true
  }

  for (const [name, reuse] of parseReuseLastValue(maplayer)) {
    if (reuse === 'on') ruleFor(name).reuseLastValue = true
    if (reuse === 'off') ruleFor(name).reuseLastValueOff = true
  }

  // QGIS works the Alias and Comment out for every field of the form, whether
  // a Drag and Drop Designer layout places it or the form is generated
  // (`QgsAttributeForm::init` and `createWidgetFromDef`, `src/gui/qgsattributeform.cpp`,
  // `qgis/QGIS@master`, read 2026-12-08).
  for (const [name, properties] of parseDataDefinedFieldProperties(maplayer)) {
    if (properties.alias) ruleFor(name).aliasExpression = properties.alias
    if (properties.comment) ruleFor(name).commentExpression = properties.comment
  }

  // QGIS reads the flag as a number, any non-zero one setting it
  // (`QgsEditFormConfig::readXml`, `src/core/editform/qgseditformconfig.cpp`,
  // `qgis/QGIS@master`, read 2026-11-19).
  for (const node of directChild(maplayer, 'labelOnTop')?.querySelectorAll(':scope > field') ?? []) {
    const name = node.getAttribute('name')
    const flag = Number(node.getAttribute('labelOnTop'))
    if (name && Number.isInteger(flag) && flag !== 0) ruleFor(name).labelOnTop = true
  }

  return result
}

/**
 * A Range widget's `Style`. QGIS draws a slider for `Slider`, a dial for
 * `Dial` and a spin box for any other value, an absent one included
 * (`QgsRangeWidgetWrapper::createWidget`, `src/gui/editorwidgets/`,
 * `qgis/QGIS@master`, read 2026-12-03).
 */
function readRangeStyle(style: string | undefined): FieldRangeStyle {
  if (style === 'Slider') return 'slider'
  if (style === 'Dial') return 'dial'
  return 'spin_box'
}

/**
 * A Checkbox widget's `UncheckedState`: its text, `''` where it is saved as
 * empty text beside a Checked state, or null where it is not set. QGIS's
 * settings page saves both states as text however little is typed
 * (`QgsCheckBoxConfigDlg::config`, saved from QGIS 3.34.4 and 3.44.14,
 * 2026-12-27), so an empty one beside a Checked state is a box that clears its
 * field, and two empty ones are a widget nobody gave any states.
 */
function readUncheckedState(options: Map<string, string>, checkedValue: string | null): string | null {
  if (checkedValue !== null && options.get('UncheckedState') === '') return ''
  return readTrimmedOption(options, 'UncheckedState')
}

/**
 * Reads a Checkbox, Range or Date/Time widget's config into the field's rule.
 * QGIS writes the config as a flat `<Option type="Map">` and an untouched
 * widget writes an empty `<Option/>`, which reads as every default
 * (`QgsCheckboxConfigDlg`, `QgsRangeConfigDlg` and `QgsDateTimeEditConfig`,
 * `src/gui/editorwidgets/`, `qgis/QGIS@master`, read 2026-10-23). A value-less
 * `<Option type="invalid">` reads as unset. Range's `AllowNull` and Date/Time's
 * `allow_null` both default to true; a field with either off goes in `allowNullOff`.
 */
function readWidgetOptions(
  field: Element,
  name: string,
  widgetType: 'CheckBox' | 'Range' | 'DateTime',
  ruleFor: (name: string) => FieldEditRule,
  allowNullOff: Set<string>
): void {
  const options = readOptionMap(directChild(field, 'editWidget'))
  const number = (key: string): number | undefined => {
    const text = options.get(key)?.trim()
    if (!text) return undefined
    const value = Number(text)
    return Number.isFinite(value) ? value : undefined
  }

  switch (widgetType) {
    case 'CheckBox': {
      const checkedValue = readTrimmedOption(options, 'CheckedState')
      ruleFor(name).checkbox = {
        checkedValue,
        uncheckedValue: readUncheckedState(options, checkedValue),
        showStoredValue: options.get('TextDisplayMethod') === '1',
        allowNull: readFlag(options, 'AllowNullState', false)
      }
      return
    }
    case 'Range': {
      const range: FieldRange = {}
      const min = number('Min')
      const max = number('Max')
      const step = number('Step')
      const precision = number('Precision')
      const suffix = options.get('Suffix')
      if (min !== undefined) range.min = min
      if (max !== undefined) range.max = max
      if (step !== undefined) range.step = step
      if (precision !== undefined && Number.isInteger(precision) && precision >= 0) range.precision = precision
      if (suffix) range.suffix = suffix
      range.style = readRangeStyle(options.get('Style'))
      ruleFor(name).range = range
      if (!readFlag(options, 'AllowNull', true)) allowNullOff.add(name)
      return
    }
    case 'DateTime': {
      // A date or date-time field ignores `field_format`, which this parser
      // cannot tell here. ISO 8601 and the default for a date are what an
      // application already reads, so they write nothing.
      const format = options.get('field_format')?.trim()
      if (format && format !== 'yyyy-MM-dd' && !readFlag(options, 'field_iso_format', false)) ruleFor(name).dateFormat = format
      // The pattern QGIS shows the value in (`QgsDateTimeFieldFormatter::representValue`
      // and `QgsDateTimeEditWrapper::initWidget`, `qgis/QGIS@master`, read
      // 2026-12-08), QGIS's default for the field's type included, as Vectoria
      // decided on 2026-12-08.
      const displayFormat = options.get('display_format')?.trim()
      if (displayFormat) ruleFor(name).displayFormat = displayFormat
      if (!readFlag(options, 'calendar_popup', true)) ruleFor(name).calendarPopup = false
      if (!readFlag(options, 'allow_null', true)) allowNullOff.add(name)
    }
  }
}

/** A constraint's strength: 1, or absent, is hard; 2 is soft; 0 or anything else is not set. */
function constraintStrength(strength: string | null): 'enforced' | 'warn' | null {
  switch (strength ?? '1') {
    case '1': return 'enforced'
    case '2': return 'warn'
    default: return null
  }
}

/**
 * Each field's reuse policy for a new feature's value, from either of QGIS's
 * two forms: `on` where the value last entered is offered, `off` where it may
 * be but is not until someone turns it on, `none` where it is not. An older
 * project writes `<reuseLastValue><field name reuseLastValue="1"/></reuseLastValue>`,
 * any non-zero number reading as `on` and zero as `none`; QGIS now writes
 * `<reuseLastValuePolicy><field name reuseLastValuePolicy="AllowedDefaultOn"/></reuseLastValuePolicy>`,
 * with `AllowedDefaultOff` as `off` and any other key as `none`, and reads the
 * older block first so the newer one wins (`QgsEditFormConfig::readXml`,
 * `src/core/editform/qgseditformconfig.cpp`, `qgis/QGIS@master`, read 2026-12-08).
 */
function parseReuseLastValue(maplayer: Element): Map<string, 'on' | 'off' | 'none'> {
  const reuse = new Map<string, 'on' | 'off' | 'none'>()
  for (const node of directChild(maplayer, 'reuseLastValue')?.querySelectorAll(':scope > field') ?? []) {
    const name = node.getAttribute('name')
    const flag = Number(node.getAttribute('reuseLastValue'))
    if (name) reuse.set(name, Number.isInteger(flag) && flag !== 0 ? 'on' : 'none')
  }
  for (const node of directChild(maplayer, 'reuseLastValuePolicy')?.querySelectorAll(':scope > field') ?? []) {
    const name = node.getAttribute('name')
    const policy = node.getAttribute('reuseLastValuePolicy')
    if (name) reuse.set(name, policy === 'AllowedDefaultOn' ? 'on' : policy === 'AllowedDefaultOff' ? 'off' : 'none')
  }
  return reuse
}

/**
 * Reads a default-value expression an application can fill: one of
 * `NOW_EXPRESSIONS`, `uuid()` or `$uuid` with an optional format, or a lone
 * literal. Anything else, such as a field reference, a variable or a
 * calculation, is null.
 *
 * `uuid()` takes `format` (`WithBraces` by default, `WithoutBraces`, `Id128`,
 * compared ignoring case, with any other text read as `WithBraces`) and
 * `version` (4 by default, or 7), by position or by name (`format:='Id128'`)
 * (`fcnUuid` and its registration, `src/core/expression/qgsexpressionfunction.cpp`,
 * `qgis/QGIS@master`, read 2026-10-23). A version other than 4 is null: the
 * app makes version 4 identifiers only.
 */
function parseDefaultExpression(expression: string, onUpdate: boolean): FieldDefaultValue | null {
  if (NOW_EXPRESSIONS.has(expression.replace(/\s+/g, '').toLowerCase())) return { kind: 'now', onUpdate }

  const tokens = tokenizeExpression(expression)
  if (!tokens) return null

  const literal = readLiteral(tokens, 0)
  if (literal && literal.next === tokens.length) return { kind: 'fixed', value: literal.value, onUpdate }

  const format = readUuidCall(tokens)
  return format ? { kind: 'uuid', format, onUpdate } : null
}

type ExpressionToken =
  | { type: 'string'; value: string }
  | { type: 'number'; value: number }
  | { type: 'name'; value: string }
  | { type: 'named'; value: string }
  | { type: 'punct'; value: '(' | ')' | ',' | '-' }

/**
 * Splits an expression into the tokens a literal or a `uuid()` call is made
 * of, following QGIS's lexer (`src/core/qgsexpressionlexer.ll`,
 * `qgis/QGIS@master`, read 2026-10-23), which ignores case. Null where the
 * expression holds anything else, such as an operator, a quoted field name or
 * a comment.
 */
function tokenizeExpression(expression: string): ExpressionToken[] | null {
  const pattern = /\s+|'((?:''|\\.|[^'\\])*)'|(\d*(?:\.\d+(?:[eE][-+]?\d+)?|[eE][-+]?\d+)|\d+)|([A-Za-z_\x80-\uFFFF$][A-Za-z0-9_\x80-\uFFFF]*)(\s*:=\s*)?|([(),-])/y
  const tokens: ExpressionToken[] = []
  pattern.lastIndex = 0
  while (pattern.lastIndex < expression.length) {
    const match = pattern.exec(expression)
    if (!match) return null
    const [, text, number, name, named, punct] = match
    if (text !== undefined) tokens.push({ type: 'string', value: unescapeStringLiteral(text) })
    else if (number !== undefined) tokens.push({ type: 'number', value: Number(number) })
    else if (name !== undefined) tokens.push({ type: named ? 'named' : 'name', value: name.toLowerCase() })
    else if (punct !== undefined) tokens.push({ type: 'punct', value: punct as '(' | ')' | ',' | '-' })
  }
  return tokens
}

/** The literal starting at `index` — a string, a number with or without a minus, `TRUE`, `FALSE` or `NULL` — and the index after it. */
function readLiteral(tokens: ExpressionToken[], index: number): { value: FieldFixedValue; next: number } | null {
  const token = tokens[index]
  const after = tokens[index + 1]
  if (token?.type === 'punct' && token.value === '-' && after?.type === 'number') return { value: -after.value, next: index + 2 }
  if (token?.type === 'string' || token?.type === 'number') return { value: token.value, next: index + 1 }
  if (token?.type !== 'name') return null
  if (token.value === 'true') return { value: true, next: index + 1 }
  if (token.value === 'false') return { value: false, next: index + 1 }
  if (token.value === 'null') return { value: null, next: index + 1 }
  return null
}

/** The format of a whole-expression `uuid()` or `$uuid`, or null where the expression is not one. */
function readUuidCall(tokens: ExpressionToken[]): FieldUuidFormat | null {
  const [head, open] = tokens
  if (head?.type !== 'name') return null
  if (head.value === '$uuid') return tokens.length === 1 ? 'with_braces' : null
  if (head.value !== 'uuid' || open?.type !== 'punct' || open.value !== '(') return null
  const close = tokens[tokens.length - 1]
  if (close?.type !== 'punct' || close.value !== ')') return null

  const args: Partial<Record<'format' | 'version', FieldFixedValue>> = {}
  const positions = ['format', 'version'] as const
  let index = 2
  let position = 0
  while (index < tokens.length - 1) {
    if (position > 0) {
      const comma = tokens[index]
      if (comma?.type !== 'punct' || comma.value !== ',') return null
      index += 1
    }
    const token = tokens[index]
    let parameter: 'format' | 'version' | undefined = positions[position]
    if (token?.type === 'named') {
      if (token.value !== 'format' && token.value !== 'version') return null
      parameter = token.value
      index += 1
    }
    const literal = readLiteral(tokens, index)
    if (!parameter || !literal || parameter in args) return null
    args[parameter] = literal.value
    index = literal.next
    position += 1
  }

  if (args.version !== undefined && args.version !== 4) return null
  if (args.format === undefined) return 'with_braces'
  if (typeof args.format !== 'string') return null
  const format = args.format.toLowerCase()
  return format === 'withoutbraces' ? 'without_braces' : format === 'id128' ? 'id128' : 'with_braces'
}

function readTrimmedOption(options: Map<string, string>, key: string): string | null {
  const value = options.get(key)?.trim()
  return value ? value : null
}

function parseBoundingBox(maplayer: Element, tag: string): BoundingBox | null {
  const node = directChild(maplayer, tag)
  if (!node) return null
  const xmin = readNumber(node, 'xmin')
  const ymin = readNumber(node, 'ymin')
  const xmax = readNumber(node, 'xmax')
  const ymax = readNumber(node, 'ymax')
  if (xmin === null || ymin === null || xmax === null || ymax === null) return null
  return { xmin, ymin, xmax, ymax }
}

/**
 * Parses <fieldConfiguration> into the canonical list of field names.
 *
 *   <fieldConfiguration>
 *     <field name="objectid" configurationFlags="...">
 *       <editWidget type="...">...</editWidget>
 *     </field>
 *     ...
 *   </fieldConfiguration>
 *
 * Read from the `<fieldConfiguration>` that is a direct child of
 * `<maplayer>`, the layer's own, not a saved style's copy under
 * `<map-layer-style-manager>`, which can list other fields or other widgets.
 * Deduped, in first-seen order.
 *
 * QGIS does not declare field types here for WFS layers (those come from
 * DescribeFeatureType at runtime), so this function only returns names.
 */
function parseFieldNames(maplayer: Element): string[] {
  const seen = new Set<string>()
  const ordered: string[] = []
  for (const node of directChild(maplayer, 'fieldConfiguration')?.querySelectorAll(':scope > field') ?? []) {
    const name = node.getAttribute('name')
    if (!name) continue
    if (seen.has(name)) continue
    seen.add(name)
    ordered.push(name)
  }
  return ordered
}

/**
 * Parses <aliases> into a { fieldName: aliasText } map.
 *
 *   <aliases>
 *     <alias field="incident_uid" name="Incident UID" index="0"/>
 *     ...
 *   </aliases>
 *
 * Read from the `<aliases>` that is a direct child of `<maplayer>`, the
 * layer's own. Each saved style under `<map-layer-style-manager>` holds its
 * own `<aliases>`, and the current style's entry there is empty: QGIS writes
 * the layer's live settings at the `<maplayer>` level. An alias with an empty
 * `name` is no alias.
 */
function parseFieldAliases(maplayer: Element): Record<string, string> {
  const out = nameRecord<string>()
  for (const node of directChild(maplayer, 'aliases')?.querySelectorAll(':scope > alias') ?? []) {
    const field = node.getAttribute('field')
    const name = node.getAttribute('name')
    if (!field || !name) continue
    out[field] = name
  }
  return out
}

/**
 * Each field's custom comment, from the Attributes Form's Comment, which QGIS
 * 4.2 and later saves as a direct child of `<maplayer>`:
 *
 *   <customComments>
 *     <customComment field="species" value="As on the tree register"/>
 *   </customComments>
 *
 * (`QgsVectorLayer::readSymbology` and `writeSymbology`,
 * `src/core/vector/qgsvectorlayer.cpp`, `qgis/QGIS@master`, read 2026-11-19).
 * A blank comment, which QGIS saves to hide the comment the field's data gives,
 * is kept as an empty string, so a producer that has the data's comment knows
 * to leave it out (`QgsAttributeForm`, `src/gui/qgsattributeform.cpp`, same
 * revision, read 2026-11-25). Where two entries name a field, the later
 * stands, as QGIS's map of them keeps it.
 */
function parseFieldComments(maplayer: Element): Record<string, string> {
  const out = nameRecord<string>()
  for (const node of directChild(maplayer, 'customComments')?.querySelectorAll(':scope > customComment') ?? []) {
    const field = node.getAttribute('field')
    if (!field) continue
    out[field] = node.getAttribute('value')?.trim() ?? ''
  }
  return out
}

/** The start of the name of a layer variable that sets a field's icon: `quac_icon_species`. */
const FIELD_ICON_VARIABLE_PREFIX = 'quac_icon_'

/**
 * Reads the field icons the layer's variables set, as an address for each
 * field (`resolveFieldIconAddress`). A variable whose value names no icon is
 * left out; whether the layer has the field is for the reader of the result.
 *
 * QGIS keeps a layer's variables as two lists of the same length in its custom
 * properties, `variableNames` and `variableValues`
 * (`QgsExpressionContextUtils::setLayerVariable`,
 * `src/core/expression/qgsexpressioncontextutils.cpp`), saved as a direct
 * child of `<maplayer>`:
 *
 *   <customproperties>
 *     <Option type="Map">
 *       <Option name="variableNames" type="StringList">
 *         <Option type="QString" value="quac_icon_species"/>
 *       </Option>
 *       <Option name="variableValues" type="StringList">
 *         <Option type="QString" value="tabler:tree"/>
 *       </Option>
 *     </Option>
 *   </customproperties>
 *
 * A project saved before QGIS 3.20 holds `<property key="variableNames">`
 * with a `<value>` per entry, or a `value` attribute for a single one, which
 * QGIS still reads (`QgsObjectCustomProperties::readXml`,
 * `src/core/qgsobjectcustomproperties.cpp`, `qgis/QGIS@master`, read
 * 2026-10-25).
 */
function parseFieldIcons(maplayer: Element): Record<string, string> {
  const icons = nameRecord<string>()
  for (const [field, value] of readFieldVariables(maplayer, FIELD_ICON_VARIABLE_PREFIX)) {
    const address = resolveFieldIconAddress(value)
    if (address) icons[field] = address
  }
  return icons
}

/** The name of the layer variable that sets the layer's own icon. */
const LAYER_ICON_VARIABLE = 'quac_icon'

/** The name of the layer variable that holds the message shown once a feature is added. */
const ADDED_MESSAGE_VARIABLE = 'quac_added_message'

/**
 * The value of the layer variable of this name, held in the layer's
 * `variableNames` and `variableValues` custom properties. Null where the layer
 * has no such variable.
 */
function readLayerVariable(maplayer: Element, variable: string): string | null {
  const properties = directChild(maplayer, 'customproperties')
  if (!properties) return null
  const names = readCustomPropertyList(properties, 'variableNames')
  const values = readCustomPropertyList(properties, 'variableValues')
  const index = names.indexOf(variable)
  return index === -1 || index >= values.length ? null : values[index]
}

/**
 * Reads the icon the layer's `quac_icon` variable sets, as an address
 * (`resolveFieldIconAddress`). Null where the layer has no such variable or
 * its value names no icon.
 */
function parseLayerIcon(maplayer: Element): string | null {
  const value = readLayerVariable(maplayer, LAYER_ICON_VARIABLE)
  return value === null ? null : resolveFieldIconAddress(value)
}

/**
 * Reads the message the layer's `quac_added_message` variable holds, as
 * written. Null where the layer has no such variable or its value is blank.
 */
function parseAddedMessage(maplayer: Element): string | null {
  const value = readLayerVariable(maplayer, ADDED_MESSAGE_VARIABLE)
  return value === null || value.trim() === '' ? null : value
}

/**
 * Reads a layer's virtual fields from its own `<expressionfields>`, in the
 * order QGIS saved them:
 *
 *   <expressionfields>
 *     <field expression=" &quot;id&quot; * 3.14" subType="0" length="-1" precision="0" comment="" typeName="double precision" name="virtdbl" type="6"/>
 *   </expressionfields>
 *
 * as `QgsExpressionFieldBuffer::writeXml` writes them
 * (`src/core/qgsexpressionfieldbuffer.cpp`, `qgis/QGIS@ff89049`, read
 * 2026-12-04; the block is from `tests/testdata/qgis_server/bug_gh29767_double_vfield.qgs`).
 * `type` is a `QMetaType` number. `length` and `precision` are read as
 * `QgsExpressionFieldBuffer::readXml` reads them, with `QString::toInt`: a
 * whole number, spaces around it ignored, and 0 for anything else. QGIS holds
 * a virtual field's value as `QgsField::convertCompatible` makes it, a
 * decimal number rounded to `precision` places where that is above 0 and text
 * cut to `length` characters where that is above 0 (`src/core/qgsfield.cpp`,
 * called from `QgsVectorLayerFeatureIterator::addExpressionAttribute`,
 * `src/core/vector/qgsvectorlayerfeatureiterator.cpp`, `qgis/QGIS@release-3_44`,
 * read 2026-12-04). The expression is kept as written, spaces around it
 * trimmed, and none of it is checked. A field with no name or a blank
 * expression is left out, and a name given twice keeps its first.
 */
function parseVirtualFields(maplayer: Element): VirtualField[] {
  const fields: VirtualField[] = []
  const seen = new Set<string>()
  for (const node of directChild(maplayer, 'expressionfields')?.querySelectorAll(':scope > field') ?? []) {
    const name = node.getAttribute('name')
    const expression = (node.getAttribute('expression') ?? '').trim()
    if (!name || !expression || seen.has(name)) continue
    seen.add(name)
    const type = Number(node.getAttribute('type') ?? '')
    fields.push({
      name,
      expression,
      type: node.getAttribute('type')?.trim() && Number.isInteger(type) ? type : null,
      typeName: node.getAttribute('typeName') ?? '',
      length: readQtInt(node.getAttribute('length')),
      precision: readQtInt(node.getAttribute('precision'))
    })
  }
  return fields
}

/** An attribute read as `QString::toInt` reads it: a whole number, spaces around it ignored, and 0 for anything else or none. */
function readQtInt(value: string | null): number {
  const text = (value ?? '').trim()
  if (!/^[+-]?\d+$/.test(text)) return 0
  const number = Number(text)
  return Number.isSafeInteger(number) && Math.abs(number) <= 2147483647 ? number : 0
}

/** `Qgis::AttributeActionType::OpenUrl`, as `<actionsetting type>` saves it (`src/core/qgis.h`, `qgis/QGIS@ff89049`, read 2026-12-04). */
const OPEN_URL_ACTION_TYPE = '5'

/**
 * Reads a layer's Open URL actions (Layer Properties › Actions) from its own
 * `<attributeactions>`, in the order QGIS saved them:
 *
 *   <attributeactions>
 *     <defaultAction key="Canvas" value="{00000000-0000-0000-0000-000000000000}"/>
 *     <actionsetting action="[% &quot;PATH&quot; %]" capture="0" icon="" id="{0b9b8a91-2547-4611-9851-8279358fbe6c}" isEnabledOnlyWhenEditable="0" name="Open file" notificationMessage="" shortTitle="Open file" type="5">
 *       <actionScope id="Canvas"/>
 *       <actionScope id="Feature"/>
 *     </actionsetting>
 *   </attributeactions>
 *
 * as `QgsAction::writeXml` writes them (`src/core/actions/qgsaction.cpp`, same
 * revision; the block is from `tests/testdata/project_translation/points_translation.qgs`).
 * `name` is the action's description and `action` its address: text holding
 * QGIS expressions between `[%` and `%]`, which QGIS fills in for a feature
 * with `QgsExpression::replaceExpressionText` before it opens the result
 * (`QgsAction::run`). The address is kept as written, unfilled and unchecked.
 * Any other type of action, such as Python, is left out, and so is an action
 * with a blank name or address.
 *
 * `id`, which a form's action button names the action by, `shortTitle` and
 * `icon` are kept as written, and left off where blank: QGIS
 * saves the icon exactly as it was given, a path on the computer, a built-in
 * resource such as `:/images/themes/default/mActionOpen.svg`, or anything
 * else typed in. `scopes` are the `id`s of the `<actionScope>`s in the order
 * saved, a blank one or one given twice left out; where the action saves
 * none, they are `Canvas`, `Field` and `Feature`, as `QgsAction::readXml`
 * reads such an action (`src/core/actions/qgsaction.cpp`,
 * `qgis/QGIS@release-3_44`, read 2026-12-04). `editableOnly` is set where
 * `isEnabledOnlyWhenEditable` is a whole number other than 0, as QGIS reads it
 * with `toInt() != 0`. Capture output, the notification message and the
 * default action are not read.
 */
function parseActions(maplayer: Element): LayerAction[] {
  const actions: LayerAction[] = []
  for (const node of directChild(maplayer, 'attributeactions')?.querySelectorAll(':scope > actionsetting') ?? []) {
    if (node.getAttribute('type')?.trim() !== OPEN_URL_ACTION_TYPE) continue
    const name = (node.getAttribute('name') ?? '').trim()
    const address = (node.getAttribute('action') ?? '').trim()
    if (!name || !address) continue
    const shortName = node.getAttribute('shortTitle') ?? ''
    const icon = node.getAttribute('icon') ?? ''
    const id = node.getAttribute('id') ?? ''
    actions.push({
      ...(id.trim() ? { id } : {}),
      name,
      address,
      ...(shortName.trim() ? { shortName } : {}),
      ...(icon.trim() ? { icon } : {}),
      scopes: readActionScopes(node),
      ...(readQtInt(node.getAttribute('isEnabledOnlyWhenEditable')) !== 0 ? { editableOnly: true as const } : {})
    })
  }
  return actions
}

/** The scopes `QgsAction::readXml` gives an action that saves no `<actionScope>`. */
const DEFAULT_ACTION_SCOPES = ['Canvas', 'Field', 'Feature']

function readActionScopes(actionsetting: Element): string[] {
  const nodes = actionsetting.querySelectorAll(':scope > actionScope')
  if (nodes.length === 0) return [...DEFAULT_ACTION_SCOPES]
  const scopes: string[] = []
  for (const node of nodes) {
    const id = node.getAttribute('id') ?? ''
    if (id.trim() && !scopes.includes(id)) scopes.push(id)
  }
  return scopes
}

/**
 * Reads a vector layer's HTML Map Tip (Layer Properties › Display) from
 * `<mapTip>`, as written: HTML holding QGIS expressions between `[%` and
 * `%]`, left unfilled. Null where Enable Map Tips is off, which QGIS saves as
 * an `enabled` other than `1`, where the template is blank, and for a layer
 * that is not a vector layer. A missing `enabled` is on, as
 * `QgsVectorLayer::readSymbology` reads it (`src/core/vector/qgsvectorlayer.cpp`,
 * `qgis/QGIS@master`, read 2026-11-30). This is the map tip of the layer's
 * current style; another named style's own is not read.
 */
function parseMapTip(maplayer: Element): string | null {
  if (maplayer.getAttribute('type') !== 'vector') return null
  const node = directChild(maplayer, 'mapTip')
  const template = node?.textContent ?? ''
  if (!node || template.trim() === '') return null
  const enabled = node.getAttribute('enabled')
  return enabled === null || enabled.trim() === '1' ? template : null
}

/** The start of the name of a layer variable that chooses a field's control: `quac_control_condition`. */
const FIELD_CONTROL_VARIABLE_PREFIX = 'quac_control_'

/**
 * Reads the control each field's `quac_control_<field>` variable asks for,
 * held in the same lists as the field icons. The value is compared without
 * regard to case or surrounding spaces, and one that names no control is left
 * out.
 */
function parseFieldControls(maplayer: Element): Record<string, FieldControl> {
  const controls = nameRecord<FieldControl>()
  for (const [field, value] of readFieldVariables(maplayer, FIELD_CONTROL_VARIABLE_PREFIX)) {
    const control = readFieldControl(value.trim().toLowerCase())
    if (control) controls[field] = control
  }
  return controls
}

/** The start of the name of a layer variable that names the stored value meaning a field holds no value: `quac_no_data_height`. */
const FIELD_NO_DATA_VARIABLE_PREFIX = 'quac_no_data_'

/**
 * Reads the value each field's `quac_no_data_<field>` variable names,
 * held in the same lists as the field icons, as text without its surrounding
 * spaces. A blank one is left out.
 */
function parseFieldNoData(maplayer: Element): Record<string, string> {
  const values = nameRecord<string>()
  for (const [field, value] of readFieldVariables(maplayer, FIELD_NO_DATA_VARIABLE_PREFIX)) {
    const text = value.trim()
    if (text) values[field] = text
  }
  return values
}

/** The start of the name of every layer variable `parseLayerVariables` reads. */
const QUAC_LAYER_VARIABLE_PREFIX = 'quac_'

/**
 * The layer variables QUAC reads for a setting of its own, which
 * `parseLayerVariables` leaves to their own readers: by name, and by the start
 * of a name that a field's name follows.
 */
const OWN_LAYER_VARIABLES = new Set([LAYER_ICON_VARIABLE, ADDED_MESSAGE_VARIABLE])
const OWN_LAYER_VARIABLE_PREFIXES = [FIELD_ICON_VARIABLE_PREFIX, FIELD_CONTROL_VARIABLE_PREFIX, FIELD_NO_DATA_VARIABLE_PREFIX]

/**
 * Reads the layer's variables whose names start with `quac_`, in lower case,
 * each value as the layer holds it, a blank one included, in the layer's
 * order. Every other variable is left unread, whatever it holds, as is each
 * one QUAC reads for a setting of its own: `quac_icon`, `quac_added_message`,
 * and those starting `quac_icon_`, `quac_control_` or `quac_no_data_`.
 *
 * Read from the same lists as `quac_icon` (`parseFieldIcons` shows them), as
 * QGIS reads them (`QgsExpressionContextUtils::layerScope`,
 * `src/core/expression/qgsexpressioncontextutils.cpp`, `qgis/QGIS@master`,
 * read 2026-12-08): each name with the value at its place, stopping where the
 * values run out, and a name given twice takes its later value.
 */
function parseLayerVariables(maplayer: Element): Record<string, string> {
  const properties = directChild(maplayer, 'customproperties')
  const variables = nameRecord<string>()
  if (!properties) return variables
  const names = readCustomPropertyList(properties, 'variableNames')
  const values = readCustomPropertyList(properties, 'variableValues')
  names.forEach((name, index) => {
    if (index >= values.length || !name.startsWith(QUAC_LAYER_VARIABLE_PREFIX)) return
    if (OWN_LAYER_VARIABLES.has(name) || OWN_LAYER_VARIABLE_PREFIXES.some((prefix) => name.startsWith(prefix))) return
    variables[name] = values[index]!
  })
  return variables
}

/** Each of the layer's variables named `prefix` and a field's name, as that field's name and the variable's value. */
function readFieldVariables(maplayer: Element, prefix: string): Array<[string, string]> {
  const properties = directChild(maplayer, 'customproperties')
  if (!properties) return []
  const names = readCustomPropertyList(properties, 'variableNames')
  const values = readCustomPropertyList(properties, 'variableValues')
  return names.flatMap((variable, index): Array<[string, string]> => {
    if (!variable.startsWith(prefix) || index >= values.length) return []
    const field = variable.slice(prefix.length)
    return field ? [[field, values[index]]] : []
  })
}

/**
 * Reads the layer's preview/display field from `<previewExpression>`. QGIS
 * writes the value as a quoted field reference, e.g.
 * `<previewExpression>"location_description"</previewExpression>`. We strip
 * the surrounding quotes to recover the field name. More complex expressions
 * (concatenations, conditionals) are not a single field reference, so they
 * return null.
 */
function parseDisplayField(maplayer: Element): string | null {
  const text = readPreviewExpression(maplayer)
  if (!text) return null
  const match = SINGLE_FIELD.exec(text)
  return match ? match[1] : null
}

/** A display name that is one field in double quotes, such as `"species"`. */
const SINGLE_FIELD = /^"([^"]+)"$/

/** The layer's Display Name from `<previewExpression>`, trimmed, or null where it is blank. */
function readPreviewExpression(maplayer: Element): string | null {
  const text = directChild(maplayer, 'previewExpression')?.textContent?.trim()
  return text ? text : null
}

/**
 * Reads the layer's Display Name from `<previewExpression>` where it is an
 * expression other than one field, such as `"asset_id" || ' ' || "site"`, as
 * written. Null where it is blank or names one field, which `parseDisplayField`
 * reads.
 */
function parseDisplayExpression(maplayer: Element): string | null {
  const text = readPreviewExpression(maplayer)
  return text && !SINGLE_FIELD.test(text) ? text : null
}

/** The id of QGIS's Gap check, the one check whose configuration the Digitizing tab sets. */
const GAP_CHECK = 'QgsGeometryGapCheck'

/**
 * Reads the layer's Digitizing tab, from the `<geometryOptions>` QGIS writes
 * under `<maplayer>` (`QgsGeometryOptions::writeXml`,
 * `src/core/qgsgeometryoptions.cpp`, `qgis/QGIS@master`, read 2026-12-08), its
 * lists written by `QgsXmlUtils::writeVariant` (`src/core/qgsxmlutils.cpp`):
 *
 *   <geometryOptions removeDuplicateNodes="1" geometryPrecision="0.01">
 *     <activeChecks type="StringList">
 *       <Option type="QString" value="QgsIsValidCheck"/>
 *       <Option type="QString" value="QgsGeometryGapCheck"/>
 *     </activeChecks>
 *     <checkConfiguration type="Map">
 *       <Option type="Map" name="QgsGeometryGapCheck">
 *         <Option type="double" value="0.5" name="allowedGapsBuffer"/>
 *         <Option type="bool" value="true" name="allowedGapsEnabled"/>
 *         <Option type="QString" value="allowed_gaps_1" name="allowedGapsLayer"/>
 *       </Option>
 *     </checkConfiguration>
 *   </geometryOptions>
 *
 * Every layer QGIS saves holds the block, with `<activeChecks/>` and
 * `<checkConfiguration/>` empty and both attributes `0` where nothing is set,
 * as `packages/quac/src/tests/fixtures/qgis/graffiti/graffiti.qgs` holds it.
 * The controls are **Geometry precision**, **Remove duplicate nodes**,
 * **Geometry checks** and **Topology checks**, and the Gap check's **Allowed
 * Gaps** (`src/ui/qgsvectorlayerdigitizingproperties.ui` and
 * `src/app/qgsvectorlayerdigitizingproperties.cpp`). The Gap check's Allowed
 * Gaps is the only check configuration that page sets, and the only one read.
 *
 * Read as `QgsGeometryOptions::readXml` reads it: a precision that is not a
 * number is 0, and only `removeDuplicateNodes="1"` removes them. A precision
 * below 0 is read as none. A check id is read once, and a blank one not at all.
 * Null where the block is absent or every setting is QGIS's default.
 */
function parseGeometryOptions(maplayer: Element): LayerGeometryOptions | null {
  const block = directChild(maplayer, 'geometryOptions')
  if (!block) return null
  const precisionValue = readDecimal(block.getAttribute('geometryPrecision'))
  const precision = precisionValue > 0 ? precisionValue : null
  const duplicates = (block.getAttribute('removeDuplicateNodes') ?? '').trim()
  const removeDuplicateNodes = /^[+]?\d+$/.test(duplicates) && Number(duplicates) === 1

  const checksBlock = directChild(block, 'activeChecks')
  const checksType = checksBlock?.getAttribute('type')
  const checks: string[] = []
  if (checksBlock && (checksType === 'StringList' || checksType === 'List')) {
    for (const option of Array.from(checksBlock.children)) {
      const id = option.tagName === 'Option' ? (option.getAttribute('value') ?? '').trim() : ''
      if (id && !checks.includes(id)) checks.push(id)
    }
  }

  const allowedGaps = checks.includes(GAP_CHECK) ? readAllowedGaps(block) : null
  if (precision === null && !removeDuplicateNodes && checks.length === 0) return null
  return { precision, removeDuplicateNodes, checks, allowedGaps }
}

/**
 * The Gap check's Allowed Gaps, from `<checkConfiguration>`, as the Gap check
 * reads it (`QgsGeometryGapCheck::prepare`,
 * `src/analysis/vector/geometry_checker/qgsgeometrygapcheck.cpp`): only where
 * `allowedGapsEnabled` is true and `allowedGapsLayer` names a layer, with
 * `allowedGapsBuffer` as a number, 0 where it is not one.
 */
function readAllowedGaps(block: Element): { layerId: string, buffer: number } | null {
  const configuration = directChild(block, 'checkConfiguration')
  if (configuration?.getAttribute('type') !== 'Map') return null
  const gap = Array.from(configuration.children).find((option) => option.tagName === 'Option' && option.getAttribute('name') === GAP_CHECK && option.getAttribute('type') === 'Map')
  if (!gap) return null
  const option = (name: string) => Array.from(gap.children).find((entry) => entry.tagName === 'Option' && entry.getAttribute('name') === name) ?? null
  const enabled = option('allowedGapsEnabled')
  const enabledValue = enabled?.getAttribute('value') ?? null
  if (!(enabled?.getAttribute('type') === 'bool' ? enabledValue === 'true' : isTrueValue(enabledValue))) return null
  const layerId = (option('allowedGapsLayer')?.getAttribute('value') ?? '').trim()
  if (!layerId) return null
  return { layerId, buffer: readDecimal(option('allowedGapsBuffer')?.getAttribute('value') ?? null) }
}

/** A decimal number as Qt's `QString::toDouble` reads one QGIS wrote, surrounding spaces allowed; 0 where it is not one. */
function readDecimal(text: string | null): number {
  const trimmed = (text ?? '').trim()
  if (!/^[+-]?(\d+\.?\d*|\.\d+)([eE][+-]?\d+)?$/.test(trimmed)) return 0
  const value = Number(trimmed)
  return Number.isFinite(value) ? value : 0
}

/**
 * QGIS's `Qgis::AttributeFormSuppression`, by its own order from zero
 * (`src/core/qgis.h`, `qgis/QGIS@master`, read 2026-12-08): `Default` (0) leaves
 * it to the user's own setting and reads as null, `On` (1) hides the form and
 * `Off` (2) shows it.
 */
const FORM_ON_ADD: ('hide' | 'show' | null)[] = [null, 'hide', 'show']

/**
 * Reads whether QGIS opens the layer's form once a feature is added, from the
 * `<featformsuppress>` QGIS writes beside `<editorlayout>`
 * (`QgsEditFormConfig::writeXml`, `src/core/editform/qgseditformconfig.cpp`,
 * same commit), as `packages/quac/src/tests/fixtures/qgis/graffiti/graffiti.qgs`
 * holds it:
 *
 *   <featformsuppress>0</featformsuppress>
 *
 * The control is the Attributes Form tab's **Hide Form on Add Feature** /
 * **Show Form on Add Feature** list (`QgsAttributesFormProperties`,
 * `src/gui/vector/qgsattributesformproperties.cpp`). Null where the element is
 * absent, as QGIS reads that, or holds 0 or anything else.
 */
function parseFormOnAdd(maplayer: Element): 'hide' | 'show' | null {
  const text = directChildText(maplayer, 'featformsuppress')
  if (text === null || !/^\d+$/.test(text.trim())) return null
  return FORM_ON_ADD[Number(text.trim())] ?? null
}

/**
 * Reads the layer's queryable flag from `<flags><Identifiable>1</Identifiable></flags>`.
 * "1" means queryable; "0" means not. Defaults to true when the flags
 * element is absent (matches QGIS's default behaviour).
 */
function parseQueryable(maplayer: Element): boolean {
  const flags = directChild(maplayer, 'flags')
  if (!flags) return true
  const identifiable = directChild(flags, 'Identifiable')
  if (!identifiable) return true
  return identifiable.textContent?.trim() === '1'
}

/** The image types an embedded legend image is read as, by the bytes it opens with. */
const IMAGE_SIGNATURES: Array<[string, (bytes: string) => boolean]> = [
  ['image/png', (bytes) => bytes.startsWith('\x89PNG')],
  ['image/jpeg', (bytes) => bytes.startsWith('\xff\xd8\xff')],
  ['image/gif', (bytes) => bytes.startsWith('GIF8')],
  ['image/webp', (bytes) => bytes.startsWith('RIFF') && bytes.slice(8, 12) === 'WEBP'],
  ['image/svg+xml', (bytes) => /^\s*(?:<\?xml|<svg)/.test(bytes)]
]

/**
 * Reads the layer's legend placeholder image where QGIS embeds it. **Embed
 * File…** saves the file as `base64:` and its contents, with no type
 * (`QgsFileContentSourceLineEdit`, `src/gui/qgsfilecontentsourcelineedit.cpp`),
 * so the type is read from the bytes the image opens with. QGIS's image cache
 * also reads a `data:` URL (`QgsAbstractContentCacheBase::parseBase64DataUrl`,
 * `src/core/qgsabstractcontentcache.cpp`), so one is kept as written. Both
 * read at qgis/QGIS@master, 2026-10-25. A file path or web address is not
 * read: it names a file rather than holding one.
 */
function parseLegendImage(maplayer: Element): string | null {
  const source = maplayer.getAttribute('legendPlaceholderImage')?.trim() ?? ''
  if (/^data:image\/[\w+.-]+;base64,[A-Za-z0-9+/=\s]+$/.test(source)) return source
  const match = /^base64:([A-Za-z0-9+/=\s]+)$/i.exec(source)
  if (!match) return null
  const data = match[1]!.replace(/\s/g, '')
  let opening: string
  try {
    opening = atob(data.slice(0, 24))
  } catch {
    return null
  }
  const type = IMAGE_SIGNATURES.find(([, matches]) => matches(opening))?.[0]
  return type ? `data:${type};base64,${data}` : null
}

/**
 * Reads the layer's Private flag from `<flags><Private>1</Private></flags>`,
 * the **Private** column of QGIS's Project Properties → Data Sources
 * (`QgsMapLayer::writeCommonStyle`, `src/core/qgsmaplayer.cpp`,
 * `qgis/QGIS@master`, read 2026-10-24). QGIS writes every flag, each as 0 or 1.
 * A layer with no flags, or no Private flag, is not private.
 */
function parsePrivate(maplayer: Element): boolean {
  const flags = directChild(maplayer, 'flags')
  if (!flags) return false
  return directChild(flags, 'Private')?.textContent?.trim() === '1'
}

/**
 * Reads scale-dependent visibility from the `<maplayer>` attributes. QGIS
 * writes `minScale` and `maxScale` whether or not the flag is on, so both are
 * ignored unless `hasScaleBasedVisibilityFlag` is "1". A value of 0 means no
 * limit on that side.
 */
function parseScaleRange(maplayer: Element): LayerScaleRange | null {
  if (maplayer.getAttribute('hasScaleBasedVisibilityFlag') !== '1') return null
  const minScale = parseScaleDenominator(maplayer.getAttribute('minScale'))
  const maxScale = parseScaleDenominator(maplayer.getAttribute('maxScale'))
  if (minScale === null && maxScale === null) return null
  return { minScale, maxScale }
}

function parseScaleDenominator(text: string | null): number | null {
  const value = Number(text)
  return text && Number.isFinite(value) && value > 0 ? value : null
}

/**
 * Reads the layer's opacity from `<layerOpacity>`. Defaults to 1 when the
 * element is absent or unparseable.
 */
function parseOpacity(maplayer: Element): number {
  const text = directChildText(maplayer, 'layerOpacity')
    ?? maplayer.querySelector('pipe > rasterrenderer')?.getAttribute('opacity')
  if (!text) return 1
  const value = Number(text)
  return Number.isFinite(value) ? Math.max(0, Math.min(1, value)) : 1
}

/**
 * The layer's own `<fieldConfiguration>` fields that have a name, as
 * `[name, <field>]`, in document order. A saved alternate style embeds its
 * own `<fieldConfiguration>`, which can disagree with the layer's own, so only
 * the direct child of `<maplayer>` is read (see docs/gotchas.md).
 */
function* layerFields(maplayer: Element): Generator<[string, Element]> {
  for (const field of directChild(maplayer, 'fieldConfiguration')?.querySelectorAll(':scope > field') ?? []) {
    const name = field.getAttribute('name')
    if (name) yield [name, field]
  }
}

/**
 * A `<fieldConfiguration><field>`'s `configurationFlags`: the Fields tab's
 * Configuration column, saved as `Qgis::FieldConfigurationFlag` names joined
 * by `|`, such as `NotSearchable|HideFromWms`, and `NoFlag` where none is set.
 */
function configurationFlagsOf(field: Element): string[] {
  return (field.getAttribute('configurationFlags') ?? '').split('|').map((flag) => flag.trim())
}

/** The named fields' `<editWidget>`, as `[name, <editWidget>]`; null where a field has none. */
function* layerEditWidgets(maplayer: Element): Generator<[string, Element | null]> {
  for (const [name, field] of layerFields(maplayer)) yield [name, directChild(field, 'editWidget')]
}

/**
 * A flat widget config as key and value: the widget's `<Option type="Map">`
 * members that have a name and a `value`. An `<Option type="invalid">` that
 * QGIS writes for an unset key has no `value` and is left out.
 */
function readOptionMap(editWidget: Element | null): Map<string, string> {
  const options = new Map<string, string>()
  for (const option of editWidget?.querySelectorAll(':scope > config > Option[type="Map"] > Option') ?? []) {
    const key = option.getAttribute('name')
    const value = option.getAttribute('value')
    if (key && value !== null) options.set(key, value)
  }
  return options
}

/**
 * The entries of a widget option saved as a string list
 * (`<Option name="…" type="StringList">` holding an `<Option value="…">` per
 * entry). Empty where the option is absent or holds none.
 */
function readOptionStringList(editWidget: Element | null, key: string): string[] {
  for (const option of editWidget?.querySelectorAll(':scope > config > Option[type="Map"] > Option') ?? []) {
    if (option.getAttribute('name') !== key || option.getAttribute('type') !== 'StringList') continue
    return Array.from(option.children)
      .filter((entry) => entry.tagName === 'Option')
      .map((entry) => entry.getAttribute('value') ?? '')
  }
  return []
}

/** A Boolean widget option: `true` or `1` is on, any other value off, and an absent key `fallback`. */
function readFlag(options: Map<string, string>, key: string, fallback = false): boolean {
  const value = options.get(key)
  return value === undefined ? fallback : value === 'true' || value === '1'
}

function directChild(parent: Element, tag: string): Element | null {
  for (const child of Array.from(parent.children)) {
    if (child.tagName === tag) return child
  }
  return null
}

function directChildText(parent: Element, tag: string): string | null {
  return directChild(parent, tag)?.textContent?.trim() ?? null
}

function readNumber(parent: Element, tag: string): number | null {
  const text = parent.querySelector(tag)?.textContent?.trim()
  if (!text) return null
  const value = Number(text)
  return Number.isFinite(value) ? value : null
}
