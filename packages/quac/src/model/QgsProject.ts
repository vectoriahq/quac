/**
 * Typed in-memory representation of a parsed QGIS project (.qgs) file.
 *
 * Every top-level type has an optional rawXml field — the original XML
 * node serialised back to a string. This lets future parsers (forms,
 * relations, virtual fields, joins) extract additional information without
 * re-parsing the .qgs from scratch.
 *
 * The model is intentionally a flat, plain-data representation: no methods,
 * no class instances, just JSON-shaped objects so that:
 *   - it serialises trivially with the workspace
 *   - it round-trips cleanly through tests
 *   - future server-side hosting can reuse the same types
 */

import type { DelimitedTextOptions } from './delimitedText.ts'
import type { FeatureFilter } from './featureFilter.ts'
import type { FieldControl } from './fieldControl.ts'
import type { TableColumnValueRelation } from './Stac.ts'

/** The unit names QGIS saves under <Measurement> (`QgsUnitTypes::encodeUnit`), such as `ha` and `meters`. */
export interface ProjectMeasurement {
  areaUnit: string
  distanceUnit: string
}

export interface QgsProject {
  /** QGIS version that wrote the project (e.g. "3.44.8-Solothurn"). */
  qgisVersion: string | null
  /** Project title from <title>; empty string if absent. */
  title: string
  /** Project CRS authority id (e.g. "EPSG:4326"); null if not declared. */
  projectCrs: string | null
  /** Initial map view extent from <mapcanvas><extent>. */
  mapExtent: MapExtent | null
  /** Vector / raster layers from <projectlayers>. Annotation layers are filtered out. */
  layers: LayerEntry[]
  /** Display tree from <layer-tree-group> — root group with children. */
  layerTree: LayerGroup
  /** Relations from <relations>, each joining a parent layer to a child layer. */
  relations?: QgsRelation[]
  /** Project-level <projectMetadata>, as far as QUAC reads it. */
  metadata: ProjectMetadata
  /** The area and distance units `$area`, `$length` and `$perimeter` are given in; null where the project saves none. */
  measurement?: ProjectMeasurement | null
  /** The project colour labelled Brand, in QGIS's colour-string form (`parseBrandColour`); null or absent where the project has none. */
  brandColour?: string | null
  /** The project's own variables (Project Properties > Variables) by name (`parseProjectVariables`); absent or empty where it has none. */
  variables?: Record<string, string>
  /** The layer id QFieldSync names as the project's **Initial active layer** (`parseInitialActiveLayerId`); null or absent where it names none. */
  initialActiveLayerId?: string | null
  /**
   * The layers the project publishes for WFS from QGIS Server, and which of
   * them take each WFS-T operation (`parseWfsTransactionLayers`). Null or absent
   * where the project saves no WFS publishing.
   */
  wfsTransactionLayers?: WfsTransactionLayers | null
  /** The project's WMS publishing from QGIS Server (`parseWmsPublishing`); null or absent where it saves none. */
  wmsPublishing?: WmsPublishing | null
  /** The CRSs the project restricts its WMS layers to (`parseWmsCrsList`); absent or empty where it restricts none. */
  wmsCrsList?: string[]
  /** The project's QGIS Server **Abstract**, under Service capabilities (`parseWmsServiceAbstract`); null or absent where it is blank. */
  wmsServiceAbstract?: string | null
  /**
   * The filters the Mergin Maps plugin sets up for the project, in its order
   * (`parseMerginFilters`); absent or empty where it sets none.
   */
  merginFilters?: PresetFilter[]
  /**
   * The project's settings that `generateStacCatalogue` does not carry into the
   * catalogue (`ProjectNote`); absent or empty where it carries them all. The
   * notes are not written into the catalogue.
   */
  notes?: ProjectNote[]
  /**
   * The project's print layouts, in its order (`parsePrintLayouts`); absent or
   * empty where it has none.
   */
  printLayouts?: PrintLayoutTemplate[]
  /** Original full QGS XML, retained so future parsers can re-mine without re-loading. */
  rawXml: string | null
}

/** A print layout as its name and its `<Layout>` element, which is a QGIS layout template. */
export interface PrintLayoutTemplate {
  name: string
  template: string
}

/**
 * Why a project's setting is not in its catalogue:
 *
 * - `widget`: a field's edit widget is not read, by its type, or is read but
 *   holds nothing the catalogue can carry: an Attachment that picks a folder or
 *   several files, or a Value Relation lacking its lookup layer, key or value.
 * - `default`: a field's default value expression is not read.
 * - `constraint`: a field's constraint expression is not read.
 * - `value-relation`: a field's Value Relation names a lookup layer the
 *   project does not hold.
 * - `source`: a layer's data source is not one the catalogue can address,
 *   such as a database or a service that needs a login. The layer's
 *   Collection has no data asset.
 * - `relation`: a relation names a layer the project does not hold.
 * - `filter`: a Mergin Maps filter is a `Text` filter, or names a layer the
 *   project does not hold or a field its layer does not have.
 * - `layer`: a layer could not be read at all, and has no Collection.
 */
export type ProjectNoteReason = 'widget' | 'default' | 'constraint' | 'value-relation' | 'source' | 'relation' | 'filter' | 'layer'

/** One setting of a project that its catalogue does not carry. */
export interface ProjectNote {
  /** The id of the layer the setting belongs to: a relation's child layer, a filter's layer. */
  layerId: string
  /** That layer's name; empty where the project holds no layer with the id. */
  layerName: string
  /** The field the setting belongs to; null for a setting of the layer. */
  field: string | null
  reason: ProjectNoteReason
  /**
   * The setting's own text, where it says what was not carried: the widget's
   * type, the expression, the lookup layer's name, the source's provider, the
   * relation's name or the filter's type. Null otherwise. A data source's
   * address is never given, because a database connection can hold a user name
   * and password.
   */
  text: string | null
}

/**
 * The parts of QGIS's project-level `<projectMetadata>` this package reads.
 * QGIS's own dialog (Project Properties > Metadata) writes the element on
 * every project, empty fields and all — `abstract` and `author` are null only
 * when the author left them blank, checked against a saved QGIS project
 * and `packages/quac/src/tests/fixtures/qgis/graffiti/graffiti.qgs` on 2026-08-12.
 */
export interface ProjectMetadata {
  /** From `<projectMetadata><abstract>`; null when blank. */
  abstract: string | null
  /** From `<projectMetadata><author>`; null when blank. */
  author: string | null
  /** Every `<keyword>` text inside any `<projectMetadata><keywords>` block, deduplicated in order. */
  keywords: string[]
  /** Every `<projectMetadata><contact>` with a name or organisation. */
  contacts: LayerContact[]
  /** Every `<projectMetadata><links><link>` with a url. */
  links: MetadataLink[]
  /**
   * Whether the project asks for `author` to be named as the producer of its
   * layers, from the QUAC plugin's setting saved in `<properties><quac>`.
   * QGIS fills in a blank author from the name of the computer's user account
   * when it creates or saves a project, so the project file cannot tell an
   * author someone typed from one QGIS filled in.
   */
  publishAuthor: boolean
}

/**
 * One `<relations><relation>` entry: two layers and the field pair(s) joining
 * them. QGIS's *referenced* layer is the parent and its *referencing* layer the
 * child, named here as parent and child.
 */
export interface QgsRelation {
  /** Relation id from the `id` attribute. */
  id: string
  /** Display name from the `name` attribute; empty when the project declares none. */
  name: string
  /** Layer id of the parent — QGIS's `referencedLayer`. */
  parentLayerId: string
  /** Layer id of the child — QGIS's `referencingLayer`. */
  childLayerId: string
  /** The field pairs joining the two, in file order. Several make one composite key. */
  fieldPairs: QgsRelationFieldPair[]
  /** QGIS's `strength` attribute as written; null when the project declares none. */
  strength: string | null
}

/** One `<fieldRef>` of a relation — one field on each side of the join. */
export interface QgsRelationFieldPair {
  /** Field on the parent layer — QGIS's `referencedField`. */
  parentField: string
  /** Field on the child layer — QGIS's `referencingField`. */
  childField: string
}

export interface MapExtent {
  xmin: number
  ymin: number
  xmax: number
  ymax: number
  /** CRS authority id (falls back to project CRS when omitted at the canvas level). */
  crs: string | null
}

/** Bounding box without CRS — used inside layers, which have their own crs separately. */
export interface BoundingBox {
  xmin: number
  ymin: number
  xmax: number
  ymax: number
}

export interface LayerEntry {
  /** Unique id from <id> — used to cross-reference layer-tree leaves. */
  id: string
  /** Display name from <layername>. */
  name: string
  /** Layer type from the maplayer's `type` attribute (e.g. "vector", "raster"). */
  type: string
  /** Geometry type as QGIS names it, from the `geometry` attribute (e.g. "Point", "Line"); null for non-vector. */
  geometryType: string | null
  /** WKB geometry type name from the `wkbType` attribute (e.g. "MultiLineString"); null or absent where the project writes none. */
  wkbType?: string | null
  /** The layer's **Short name**, from Layer Properties → QGIS Server; null or absent where it has none. */
  shortName?: string | null
  /**
   * The layer's **Abstract**, from Layer Properties → QGIS Server, saved as
   * `<maplayer><abstract>`, trimmed; null or absent where it is blank. Not the
   * Metadata tab's abstract, which is `resourceMetadata.abstract`.
   */
  serverAbstract?: string | null
  /**
   * The layer's **Keyword list**, from Layer Properties → QGIS Server, saved as
   * `<maplayer><keywordList><value>`: each value split at commas, trimmed, each
   * once, in order; absent or empty where it has none.
   */
  serverKeywords?: string[]
  /** Layer-level CRS authority id (e.g. "EPSG:4326"). */
  crs: string | null
  /** Layer's declared bounding box, in the layer CRS. */
  extent: BoundingBox | null
  /**
   * Layer's bounding box in WGS84 (EPSG:4326), as captured by QGIS in
   * `<wgs84extent>`. Preferred over `extent` for STAC catalogue output
   * because STAC requires WGS84 bboxes. Null if QGIS didn't write it.
   */
  wgs84Extent: BoundingBox | null
  /** Parsed datasource descriptor — file, WFS, WMS, XYZ, WMTS or unsupported. */
  dataSource: DataSource
  /**
   * Field nominated by QGIS as the layer's display attribute (its title
   * field) — extracted from `<previewExpression>"fieldname"</previewExpression>`.
   * Null when no preview expression is set or the expression isn't a
   * simple field reference.
   */
  displayField: string | null
  /**
   * The layer's Display Name where it is an expression other than one field,
   * such as `"asset_id" || ' ' || "site"`, as written in `<previewExpression>`.
   * Null or absent where it is blank or names one field (`displayField`).
   */
  displayExpression?: string | null
  /**
   * Whether the layer is checked in the QGIS layer tree. Computed by
   * walking the parsed `layerTree` and propagating parent-group state
   * through to leaves. Defaults to true if the layer isn't in the tree.
   */
  isVisible: boolean
  /**
   * Whether the layer is queryable for GetFeatureInfo / identify in QGIS
   * — extracted from `<flags><Identifiable>1</Identifiable></flags>`.
   * Defaults to true when the flags element is absent.
   */
  queryable: boolean
  /** Layer opacity 0..1 — from `<layerOpacity>`. Defaults to 1 when absent. */
  opacity: number
  /**
   * Whether the layer is editable. Negation of QGIS's `readOnly` attribute
   * on `<maplayer>`. Defaults to true when the attribute is absent or "0".
   */
  editable: boolean
  /**
   * Canonical list of field names declared in QGIS's <fieldConfiguration>.
   * Used as the seed for STAC `table:columns` so the schema is known even
   * before any feature data has loaded (relevant for WFS-backed layers).
   */
  fieldNames: string[]
  /**
   * Map of field name → human-readable alias as declared in QGIS's
   * <aliases> element. Empty entries (alias name="") are filtered out so
   * the field name itself becomes the display label by default. Used by
   * Phase 5 to populate the `title` field on STAC `table:columns`.
   */
  fieldAliases: Record<string, string>
  /**
   * Each field's comment from the Attributes Form's Comment, a custom comment
   * QGIS 4.2 and later saves in the project as `<customComments>`. A blank one,
   * which hides the comment the field's data gives, is an empty string. Fields
   * with none are absent.
   */
  fieldComments?: Record<string, string>
  /**
   * The layer's virtual fields, from `<expressionfields>`, in its order: fields
   * QGIS works out for each feature and never stores. Absent where the layer
   * has none.
   */
  virtualFields?: VirtualField[]
  /**
   * The layer's Open URL actions, from `<attributeactions>`, in its order.
   * Absent where the layer has none.
   */
  actions?: LayerAction[]
  /**
   * The fields QGIS Server leaves out of WMS (GetProjectSettings, GetFeatureInfo)
   * and of WFS (DescribeFeatureType, GetFeature): the **WMS** and **WFS**
   * checkboxes in the Attributes Form's QGIS Server settings. Absent where the
   * layer hides none.
   */
  serverHiddenFields?: ServerHiddenFields
  /**
   * The rules each field has that the layer's Collection does not carry,
   * keyed by field name, in the order they are read: an edit widget that is
   * not read, a default value expression or a constraint expression
   * `readQgisExpression` cannot read, each also a `ProjectNote`, then a
   * virtual field's expression `readQgisExpression(expression, { geometry: true })`
   * cannot read, which the Collection still carries in `quac:computed`.
   * Absent where the layer leaves none out.
   */
  fieldRulesLeftOut?: Record<string, FieldRuleLeftOut[]>
  /**
   * All named styles defined for the layer. QGIS allows multiple symbology
   * styles per layer (e.g. "Asset Owner" + "Priority") with one currently
   * applied. Phase 3+ uses the active one for rendering; the dev panel can
   * inspect them all.
   */
  styles: LayerStyle[]
  /** Index into styles[] of the active style; -1 if no styles were captured. */
  activeStyleIndex: number
  /** The layer's `<resourceMetadata>`, as far as QUAC reads it. */
  resourceMetadata: LayerResourceMetadata
  /** The layer's `<attribution>` element — a credit line, separate from resourceMetadata. */
  attribution: LayerAttribution | null
  /**
   * ValueMap edit widget picklists, keyed by field name — the display label a
   * user sees mapped to the value QGIS stores. Fields with no ValueMap widget,
   * or a widget with no entries, are absent from the map.
   */
  fieldValueMaps: Record<string, FieldValueMapEntry[]>
  /**
   * Whether the layer's Private flag is ticked in QGIS (`<flags><Private>`),
   * which keeps it out of the legend. False when the flag is absent.
   */
  isPrivate: boolean
  /**
   * The legend placeholder image the layer embeds (*Layer Properties → Legend*,
   * saved as `legendPlaceholderImage`), as a `data:` URL. Null where the layer
   * sets none, or sets a file or a web address in place of an embedded image.
   */
  legendImage?: string | null
  /**
   * Value Relation edit widgets, keyed by field name — the fields whose
   * choices QGIS reads from another layer of the project. Fields with no such
   * widget are absent.
   */
  fieldValueRelations: Record<string, FieldValueRelation>
  /**
   * Relation Reference edit widgets, keyed by field name — the fields QGIS
   * fills by picking a feature of the parent layer under one of the
   * project's relations. Fields with no such widget are absent.
   */
  fieldRelationReferences?: Record<string, FieldRelationReference>
  /**
   * Attachment edit widgets, keyed by field name — the fields QGIS declares as
   * holding a file rather than text. Fields with no such widget are absent.
   */
  fieldAttachments: Record<string, FieldAttachment>
  /**
   * What the Attributes Form says about changing each field: whether its
   * Editable box is unticked, and a default value an application can fill in.
   * Fields with neither are absent.
   */
  fieldEditRules: Record<string, FieldEditRule>
  /**
   * The address of the layer's own icon, from its `quac_icon` variable. Null
   * or absent where it sets none.
   */
  icon?: string | null
  /**
   * The message shown once a feature is added to the layer, from its
   * `quac_added_message` variable, as written. Null or absent where it sets
   * none.
   */
  addedMessage?: string | null
  /** The layer's Digitizing tab, where any of it is away from QGIS's defaults. Null or absent otherwise. */
  geometryOptions?: LayerGeometryOptions | null
  /**
   * The layer's variables whose names start with `quac_`, by name in the
   * layer's order, other than the ones QUAC reads for a setting of its own:
   * `quac_icon`, `quac_added_message`, and those starting `quac_icon_`,
   * `quac_control_` or `quac_no_data_`. Absent or empty where it sets none.
   */
  variables?: Record<string, string>
  /**
   * Whether QGIS opens the layer's form once a feature is added, from
   * `<featformsuppress>`: `hide` for 1 (**Hide Form on Add Feature**), `show`
   * for 2 (**Show Form on Add Feature**). Null or absent for 0, where each
   * user's own QGIS setting decides.
   */
  formOnAdd?: 'hide' | 'show' | null
  /**
   * The layer's HTML map tip, from `<mapTip>`, as written and unfilled. Null
   * or absent where Enable Map Tips is off or the template is blank.
   */
  mapTip?: string | null
  /**
   * The address of each field's icon, from the layer's `quac_icon_<field>`
   * variables. Fields with none are absent.
   */
  fieldIcons?: Record<string, string>
  /**
   * The control each field's `quac_control_<field>` variable asks for. Fields
   * with none are absent.
   */
  fieldControls?: Record<string, FieldControl>
  /**
   * The stored value each field's `quac_no_data_<field>` variable
   * names as meaning the field holds no value, as text. Fields with none are
   * absent.
   */
  fieldNoData?: Record<string, string>
  /**
   * The fields the layer's Drag and Drop Designer form places, with the
   * visibility expressions around each. Null or absent where the layer's form
   * is not set to the Drag and Drop Designer.
   */
  formLayout?: LayerFormLayout | null
  /**
   * The scales the layer is drawn between, from QGIS's scale-dependent
   * visibility. Null when the layer has it switched off or sets no limit.
   */
  scaleRange: LayerScaleRange | null
  /**
   * The edits the QFieldSync plugin locks on the layer (`parseQfieldSyncLocks`).
   * Absent or empty where it locks none.
   */
  locks?: LayerLocks
  /** Full <maplayer> XML, retained so future parsers (forms, fields, etc.) can re-mine. */
  rawXml: string | null
}

/** An edit a lock can stop: adding a feature, changing its attributes or its geometry, or deleting it. */
export type LockedEdit = 'add' | 'attributes' | 'geometry' | 'delete'

/** A lock: on for every feature, or on for a feature while a QGIS expression comes out true for it. */
export type EditLock = true | { expression: string }

/** The edits locked on a layer. An edit with no entry is not locked. */
export type LayerLocks = Partial<Record<LockedEdit, EditLock>>

/** A filter a project sets up on one field of one layer, under the name it gives it. */
export interface PresetFilter {
  layerId: string
  field: string
  /** The name the filter is shown under; null where the project gives none. */
  name: string | null
}

/** From Project Properties → QGIS Server → WMS capabilities. */
export interface WmsPublishing {
  /** **Use layer ids as names** is ticked, so QGIS Server names each layer by its layer id. */
  useLayerIds: boolean
  /** The names of the layers left out of WMS. */
  restrictedLayers: string[]
}

/** Layer ids, from Project Properties → QGIS Server → WFS capabilities. */
export interface WfsTransactionLayers {
  /** The layers ticked **Published**. */
  published: string[]
  /** The published layers ticked **Insert**. */
  insert: string[]
  /** The published layers ticked **Update**. */
  update: string[]
  /** The published layers ticked **Delete**. */
  delete: string[]
}

/**
 * The parts of QGIS's per-layer `<resourceMetadata>` this package reads.
 * `abstract`, `contacts` and `temporalInterval`'s `<period>` shape verified
 * against a saved QGIS project, whose `<resourceMetadata>`
 * has those fields written but empty on that fixture. `<license>` and
 * `temporalInterval`'s `<instant>` alternative are absent from every fixture
 * in this repo, so those shapes are verified instead against
 * `QgsLayerMetadata`'s XML read/write code (`src/core/metadata/qgslayermetadata.cpp`,
 * `qgis/QGIS@master`, read 2026-08-12). `<keywords>` is likewise absent from
 * every fixture, but its read/write code is in the base class instead
 * (`QgsAbstractMetadataBase::readMetadataXml`/`writeMetadataXml`,
 * `src/core/metadata/qgsabstractmetadatabase.cpp`, same commit).
 */
export interface LayerResourceMetadata {
  /** From `<resourceMetadata><abstract>`; null when blank. */
  abstract: string | null
  /**
   * The first non-blank `<resourceMetadata><license>` element's text — QGIS
   * writes each licence as its own sibling `<license>` element rather than a
   * wrapper holding several. Null when the layer declares none.
   */
  license: string | null
  /** Every `<keyword>` text inside any `<resourceMetadata><keywords>` block, deduplicated in order. */
  keywords: string[]
  /** Every `<resourceMetadata><contact>` with a name or organisation. */
  contacts: LayerContact[]
  /** Every `<resourceMetadata><links><link>` with a url. */
  links: MetadataLink[]
  /**
   * `<resourceMetadata><extent><temporal>`'s declared range, as ISO text —
   * a `<period><start>`/`<end>`, or a single `<instant>` read as both ends
   * (see `parseResourceMetadataTemporal` in `packages/quac/src/parse/parseLayers.ts`
   * for which of the two is fixture-verified and which is checked against
   * QGIS source only). Null when the layer declares neither.
   */
  temporalInterval: [string | null, string | null] | null
}

/**
 * A `<contact>` of a project's or a layer's metadata (Metadata ▸ Contact in
 * QGIS's Project or Layer Properties), its fields trimmed and empty where
 * blank. `role` is the text QGIS stores for the contact's Role, such as
 * `distributor` or `originator`, from ISO 19115's CI_RoleCode list
 * (`QgsAbstractMetadataBase::writeMetadataXml`).
 */
export interface LayerContact {
  name: string
  organization: string
  email: string
  role: string
}

/**
 * One link of QGIS's Metadata ▸ Links, a project's or a layer's, as
 * `<links><link name type url format mimeType>` holds it
 * (`QgsAbstractMetadataBase::writeMetadataXml`). Each is its attribute's text,
 * trimmed, or empty.
 */
export interface MetadataLink {
  name: string
  url: string
  format: string
  mimeType: string
}

/** QGIS's per-layer `<attribution href="...">text</attribution>` — a credit line. */
export interface LayerAttribution {
  text: string
  href: string | null
}

/** One entry of a ValueMap edit widget's picklist. */
export interface FieldValueMapEntry {
  /** The value QGIS stores in the field. */
  value: string
  /** The label shown for that value. */
  label: string
}

/**
 * A field's Value Relation edit widget, as far as QUAC reads it: the
 * lookup layer it names, the fields stored and shown, and how the list is
 * filtered and ordered, grouped and described, laid out and searched.
 */
export interface FieldValueRelation {
  /** The lookup layer's id (`Layer`); empty when the widget names none. */
  layerId: string
  /** The lookup layer's name (`LayerName`), tried when no layer has `layerId`. */
  layerName: string
  /** The lookup field whose value is stored (`Key`). */
  keyField: string
  /** The lookup field whose value is shown (`Value`). */
  valueField: string
  /** The QGIS expression narrowing the list (`FilterExpression`); empty for none. */
  filterExpression: string
  /** Whether the list offers a blank choice (`AllowNull`). */
  allowNull: boolean
  /** Whether the field stores several keys (`AllowMulti`). */
  allowMulti: boolean
  /** What orders the list: its key, its shown value, or another field of the lookup. */
  orderBy: 'key' | 'value' | 'field'
  /** The lookup field the list is ordered by, where `orderBy` is `field`. */
  orderField: string | null
  /** Whether the order is reversed (`OrderByDescending`). */
  descending: boolean
  /** The lookup field the list is grouped by (`Group`); null for none. */
  groupField: string | null
  /** Whether each group's name is shown above its entries (`DisplayGroupName`). */
  displayGroupName: boolean
  /** The QGIS expression over each lookup record giving its description (`Description`); empty for none. */
  descriptionExpression: string
  /** The number of columns a list of several choices is laid out in (`NofColumns`), at least 1. */
  columns: number
  /** How a completer matches typed text (`UseCompleter`, `CompleterMatchFlags`); null where the widget has none. */
  completer: 'starts_with' | 'contains' | null
}

/**
 * A field's Relation Reference edit widget, as far as QUAC reads it: the
 * relation whose parent features it offers, whether it offers a blank, and
 * the expression narrowing the parent features, and the widget's other
 * settings: its filter fields, order, map identification, embedded form,
 * buttons, read-only line and fetch limit.
 */
export interface FieldRelationReference {
  /** The relation's id (`Relation`); empty when the widget names none. */
  relationId: string
  /** Whether the widget offers a blank (`AllowNULL`); null when the widget does not say. */
  allowNull: boolean | null
  /** The QGIS expression narrowing the parent features (`FilterExpression`); empty for none. */
  filterExpression: string
  /** The parent's fields offered as filters, in order (`FilterFields`); empty for none. */
  filterFields: string[]
  /** Whether each filter narrows the choices of the next (`ChainFilters`). */
  chainFilters: boolean
  /** The field or expression the parent features are ordered by (`OrderExpression`); empty for none. */
  orderExpression: string
  /** Whether the order is descending (`OrderDescending`). */
  orderDescending: boolean
  /** Whether the parent can be picked on the map (`MapIdentification`). */
  mapIdentification: boolean
  /** Whether the parent's form shows embedded under the field (`ShowForm`). */
  showForm: boolean
  /** Whether a button opens the parent's form (`ShowOpenFormButton`). */
  showOpenFormButton: boolean
  /** Whether a button adds a new parent feature (`AllowAddFeatures`). */
  allowAddFeatures: boolean
  /** Whether the parent shows in a read-only line rather than a list (`ReadOnly`). */
  readOnly: boolean
  /** The most parent features the list loads (`FetchLimitNumber`, where `FetchLimitActive` is on); null for no limit set. */
  fetchLimit: number | null
}

/**
 * A field's Attachment edit widget, as far as QUAC reads it. QGIS calls
 * the widget `ExternalResource`; the field holds a file's path rather than
 * text.
 */
export interface FieldAttachment {
  /** What QGIS's document viewer shows for the file. Null where the widget shows none. */
  viewer: 'image' | 'web' | 'audio' | 'video' | null
  /** The file-picker filter QGIS offers, e.g. `Images (*.jpg *.png)`. Null when unset. */
  filter: string | null
  /** The widget's declared root folder, verbatim. Null when unset. */
  defaultRoot: string | null
  /** What a stored path is relative to. */
  relativeStorage: 'absolute' | 'project' | 'default-root'
  /**
   * The QGIS expression a field app names a new file by: its result is the
   * file's path, with `{extension}` standing for the file's extension and
   * `{filename}` for its own name. From QFieldSync, else from the Mergin Maps
   * plugin. Null where neither sets one.
   */
  naming: string | null
  /** For an image: the longest side, in pixels, a new photo is shrunk to (QFieldSync). Null for none. */
  maxLongSide: number | null
  /** For an image: the shortest side, in pixels, a new photo is shrunk to (the Mergin Maps plugin). Null for none. */
  maxShortSide: number | null
  /**
   * The external storage a picked file is sent to (**Storage type** and
   * **Store URL**): QGIS's id for the storage, such as `WebDAV`, the address
   * as written and its data-defined expression. Null or absent where the
   * widget keeps the file where it is picked. Its authentication is never read.
   */
  storage?: { type: string, url: string | null, urlExpression: string | null } | null
  /** The data-defined expression beside **Default path**, as written. Null or absent where none is active. */
  defaultRootExpression?: string | null
  /** The data-defined expression beside the document viewer's **Type**, as written. Null or absent where none is active. */
  viewerExpression?: string | null
  /** **Use a hyperlink for document path (read-only)**, and with it **Display the full path**. Null or absent where the path is not a link. */
  link?: 'file_name' | 'full_path' | null
  /** **Display Resource Path**: false where the path is hidden. True where absent. */
  showPath?: boolean
  /** **Display button to open file dialog**: false where the button is hidden. True where absent. */
  showButton?: boolean
  /** The document viewer's **Width** and **Height**, in pixels. Null or absent for Auto. */
  viewerWidth?: number | null
  viewerHeight?: number | null
}

/** A layer's Drag and Drop Designer form, as far as QUAC reads it: which fields it places, in its order, and what it places besides them. */
export interface LayerFormLayout {
  fields: FormLayoutField[]
  /** The form's items other than fields and containers, in the form's order. Absent where it has none. */
  items?: FormLayoutItem[]
}

/** Where the form places an item other than a field, and the label it shows for it. */
export interface FormLayoutItemPlace {
  /**
   * The placed field the item follows: the last field before it in the form's
   * order. Absent where it comes before every field.
   */
  after?: string
  /** The label QGIS shows for the item. Absent where it shows none. */
  label?: string
  /** As a field's `visibleWhen`: the expressions of the containers around the item. */
  visibleWhen: string[]
  /** As a field's `section`. */
  section?: string[]
  /** As a field's `sectionCollapsed`. */
  sectionCollapsed?: boolean[]
  /** As a field's `sectionColor`. */
  sectionColor?: Array<string | null>
}

/** A Text Widget: text with expressions between `[%` and `%]`, as QGIS wrote it. */
export interface FormLayoutTextItem extends FormLayoutItemPlace {
  type: 'text'
  text: string
}

/** An HTML Widget: HTML with expressions in `expression.evaluate("…")`, as QGIS wrote it. */
export interface FormLayoutHtmlItem extends FormLayoutItemPlace {
  type: 'html'
  html: string
}

/** A Spacer Widget, with `line` true where it draws a horizontal line. */
export interface FormLayoutSpacerItem extends FormLayoutItemPlace {
  type: 'spacer'
  line?: true
}

/**
 * A relation editor: the child records of `relation`, the relation's id as the
 * project saves it, with the buttons it shows, by QGIS's names.
 */
export interface FormLayoutRelationItem extends FormLayoutItemPlace {
  type: 'relation'
  relation: string
  /** The buttons left on, of `Link`, `Unlink`, `SaveChildEdits`, `AddChildFeature`, `DuplicateChildFeature`, `DeleteChildFeature` and `ZoomToChildFeature`, in that order. */
  buttons: RelationEditorButton[]
  /** The id of the second relation of a many-to-many link, as written. Absent for one-to-many. */
  manyToMany?: string
  /** False where the editor opens on no child record rather than the first. */
  showFirstFeature?: false
  /** True where a child record can be added without a geometry. */
  allowAddWithoutGeometry?: true
  /** The relation widget's type where it is not QGIS's own `relation_editor`. */
  widget?: string
  /** `hide` where QGIS adds a child record from this editor without opening its form. */
  formOnAdd?: 'hide'
  /** The expression that narrows the list of records the Link button offers, as written. */
  linkFilter?: string
  /**
   * True where QGIS shows a label and the element names none of its own, so
   * the label is the relation's name, which the project's relations give.
   */
  labelFromRelation?: true
}

/** A button of QGIS's relation editor, by its `QgsRelationEditorWidget::Button` name. */
export type RelationEditorButton = 'Link' | 'Unlink' | 'SaveChildEdits' | 'AddChildFeature' | 'DuplicateChildFeature' | 'DeleteChildFeature' | 'ZoomToChildFeature'

/** An action button: the action whose `<actionsetting id>` is `action`, as the form's element names it. */
export interface FormLayoutActionItem extends FormLayoutItemPlace {
  type: 'action'
  action: string
}

/** An item a form places besides its fields and containers. */
export type FormLayoutItem = FormLayoutTextItem | FormLayoutHtmlItem | FormLayoutSpacerItem | FormLayoutRelationItem | FormLayoutActionItem

/** A field the form places. */
export interface FormLayoutField {
  name: string
  /**
   * The visibility expressions of the containers around the field, outermost
   * first, each as QGIS wrote it. Only an enabled, non-blank expression is
   * listed; the field shows while all of them are true.
   */
  visibleWhen: string[]
  /**
   * The titles QGIS shows for the tabs and group boxes around the field,
   * outermost first. Absent where it shows none.
   */
  section?: string[]
  /**
   * Which of `section`'s containers start closed, one entry per title, in its
   * order. Absent where none does.
   */
  sectionCollapsed?: boolean[]
  /**
   * The background colours of `section`'s containers, one entry per title, in
   * its order: `#rrggbb` in lower case, or null for a container with none.
   * Absent where none has one.
   */
  sectionColor?: Array<string | null>
  /** False where the form shows the field without its label. Absent where it shows it. */
  showLabel?: false
  /**
   * The QGIS expression behind the field's data-defined Editable property:
   * the field is locked while it comes out false. A field-type property is the
   * field in double quotes, a static one `true` or `false`. Absent where the
   * field has no active property.
   */
  editableWhen?: string
}

/** What a field's form settings say about changing it. */
export interface FieldEditRule {
  /** True where the source shows the field but does not let anyone change it. */
  readOnly: boolean
  /** The value the field is filled with, or null where the source declares none an application can fill. */
  defaultValue: FieldDefaultValue | null
  /**
   * The field's Not null constraint: `enforced` refuses a blank, `warn` lets
   * it save with a warning. Null where the source sets none.
   */
  notNull: 'enforced' | 'warn' | null
  /**
   * The field's Unique constraint: `enforced` refuses a value another feature
   * holds, `warn` lets it save with a warning. Null or absent where the source sets none.
   */
  unique?: 'enforced' | 'warn' | null
  /**
   * What the field does when a feature is duplicated: `default` takes the
   * field's default value, or stays blank where it has none; `unset` clears it.
   * Null or absent where the value is passed on, QGIS's `Duplicate`.
   */
  duplicatePolicy?: 'default' | 'unset' | null
  /**
   * The field's constraint expression, kept as the source wrote it. Null or
   * absent where the source sets none or sets one that `readQgisExpression`
   * cannot read.
   */
  constraintExpression?: FieldConstraintExpression | null
  /**
   * An expression that fills the field, kept as the source wrote it. Null or
   * absent where the default is another kind (`defaultValue`), the source
   * sets none, or its expression cannot be read.
   */
  defaultExpression?: FieldDefaultExpression | null
  /** True where the source's form never shows the field. */
  hidden: boolean
  /** True where a new feature or record is offered the value last entered in the field. */
  reuseLastValue: boolean
  /**
   * True where the source allows a new feature or record the value last
   * entered in the field but leaves that off until someone turns it on.
   */
  reuseLastValueOff?: boolean
  /**
   * The field's Value Relation, where its choices come from another table and the
   * field stores one key. `allowNull` is the widget's Allow NULL value: the list
   * offers a blank choice. `relation` is the column's whole `quac:value_relation`,
   * for the edit form's filter. Null or absent where the field has none.
   */
  valueRelation?: { allowNull: boolean, relation?: TableColumnValueRelation } | null
  /** The field's Checkbox widget. Null or absent where it has none. */
  checkbox?: FieldCheckbox | null
  /** The limits and number format of a Range widget or an ArcGIS range domain. Null or absent where none is set. */
  range?: FieldRange | null
  /**
   * The format a text field stores its dates in, as a QGIS date pattern such
   * as `dd/MM/yyyy`. Null or absent where the field stores the default
   * `yyyy-MM-dd` or ISO 8601.
   */
  dateFormat?: string | null
  /**
   * The QGIS date pattern the source shows the field's dates in, such as
   * `dd MMM yyyy` or QGIS's default `yyyy-MM-dd`. Null or absent where the
   * source names none.
   */
  displayFormat?: string | null
  /** False where the source's form gives the field's date box no calendar. Absent where it does. */
  calendarPopup?: false
  /** True where the field holds a colour: a QGIS Color widget. */
  colour?: boolean
  /** True where the source's search of a layer's features skips the field: QGIS's Not searchable. */
  notSearchable?: boolean
  /** The `https://` address of the icon drawn beside the field's name. Null or absent where it has none. */
  icon?: string | null
  /** The control the edit form draws the field's choices with. Null or absent where the source asks for none. */
  control?: FieldControl | null
  /** The stored value that means the field holds no value, as text. Null or absent where the source names none. */
  noData?: string | null
  /** True where the source's form puts the field's name above its value: QGIS's Label on top. */
  labelOnTop?: boolean
  /** True where the source's form gives the field a box of several lines: a QGIS Text Edit widget's Multiline. */
  multiline?: boolean
  /** True where the source's form shows and stores the field's text as HTML: a Multiline QGIS Text Edit widget with HTML on. */
  html?: boolean
  /** A QGIS expression whose text, where it gives any, is the field's label in the source's form. */
  aliasExpression?: string | null
  /** A QGIS expression whose text, where it gives any, is the field's comment in the source's form. */
  commentExpression?: string | null
  /**
   * The field's Unique Values widget: its choices are the values the layer's
   * features already hold in it. Null or absent where it has none.
   */
  uniqueValues?: FieldUniqueValues | null
}

/**
 * A QGIS Unique Values widget. `editable` is its **Editable**: the field takes
 * any typed value, with the values the layer holds suggested; off, it takes
 * only one of those values.
 */
export interface FieldUniqueValues {
  editable: boolean
}

/**
 * A QGIS constraint expression. `enforced` refuses a save whose value is not
 * true, `warn` saves with a warning. `description` is the message the source
 * gives for it; absent where it gives none.
 */
export interface FieldConstraintExpression {
  expression: string
  description?: string
  strength: 'enforced' | 'warn'
}

/** A default value worked out from the feature's other values; `onUpdate` fills it on every save rather than only the one creating the feature. */
export interface FieldDefaultExpression {
  expression: string
  onUpdate: boolean
}

/**
 * A Checkbox widget. A state the widget leaves unset is null, and a boolean
 * field ignores both states.
 */
export interface FieldCheckbox {
  /** The value a ticked box writes to a text field. */
  checkedValue: string | null
  /** The value an unticked box writes to a text field: `''` where it empties the field, which only a box with a `checkedValue` has. */
  uncheckedValue: string | null
  /** True where the project shows the stored value rather than true and false. */
  showStoredValue: boolean
  /** True where a blank is a third, partly ticked state. */
  allowNull: boolean
}

/**
 * A number field's limits and format. Each member but `style` is set only
 * where the source sets it: an absent one takes QGIS's default of 1 for the
 * step, none for the decimal places and none for the suffix.
 */
export interface FieldRange {
  min?: number
  max?: number
  step?: number
  /** The number of decimal places the field shows. */
  precision?: number
  /** Text shown after the number in the edit form. */
  suffix?: string
  /** The control a QGIS Range widget edits the number with. Set for every Range widget; absent for an ArcGIS range domain. */
  style?: FieldRangeStyle
}

/** A QGIS Range widget's control: a `spin_box` (QGIS's **Editable**), a `slider` or a `dial`. */
export type FieldRangeStyle = 'spin_box' | 'slider' | 'dial'

/**
 * A default value: `now` is the moment the feature is created, or saved where
 * `onUpdate` is set, written as the field's type holds it; `uuid` is a new
 * random identifier written in `format`; `fixed` is `value` as the source
 * wrote it.
 */
export type FieldDefaultValue =
  | { kind: 'now'; onUpdate: boolean }
  | { kind: 'uuid'; format: FieldUuidFormat; onUpdate: boolean }
  | { kind: 'fixed'; value: FieldFixedValue; onUpdate: boolean }

/**
 * How a `uuid` default is written, as QGIS's `uuid()` names its formats:
 * `{6f1e…}`, `6f1e…` with its hyphens, or 32 hex digits without them.
 */
export type FieldUuidFormat = 'with_braces' | 'without_braces' | 'id128'

/** A fixed default, typed as QGIS's expression parser reads the literal. */
export type FieldFixedValue = string | number | boolean | null

/**
 * A layer's visible scale range, as scale denominators (10000 is 1:10,000).
 * Named as QGIS names them: the layer draws once you zoom in past `minScale`
 * (exclusive) and stops after `maxScale` (inclusive, the most zoomed-in scale
 * it still draws at), so `minScale` is the larger number. Null on either side
 * means no limit that way. The two boundaries are the ones QGIS's own fields
 * are labelled with, "Minimum (exclusive)" and "Maximum (inclusive)"
 * (`QgsScaleRangeWidget`, `src/gui/qgsscalerangewidget.cpp`, `qgis/QGIS@master`,
 * read 2026-10-04).
 */
/**
 * A layer's Digitizing tab, from `<geometryOptions>` (`QgsGeometryOptions`,
 * `src/core/qgsgeometryoptions.cpp`, `qgis/QGIS@master`, read 2026-12-08).
 * Absent or null where every setting is QGIS's default.
 */
export interface LayerGeometryOptions {
  /** **Geometry precision**, in the layer's map units: the grid each new or edited vertex is snapped to. Null where it is 0, QGIS's default. */
  precision: number | null
  /** **Remove duplicate nodes**. */
  removeDuplicateNodes: boolean
  /** The ids of the **Geometry checks** and **Topology checks** ticked, such as `QgsIsValidCheck`, in the order QGIS saved them. */
  checks: string[]
  /**
   * The Gap check's **Allowed Gaps**, where the Gap check is ticked and its
   * Allowed Gaps box is: the id of the layer whose features mark the gaps
   * allowed, and the buffer around them, in map units. Null otherwise.
   */
  allowedGaps: { layerId: string, buffer: number } | null
}

export interface LayerScaleRange {
  minScale: number | null
  maxScale: number | null
}

export interface LayerStyle {
  /** User-facing style name from QGIS's style manager (e.g. "Asset Owner"). */
  name: string
  /** True if this style is the one currently applied to the layer. */
  isActive: boolean
  /** Inline <renderer-v2> XML for this style; null if not present in the file. */
  rendererV2RawXml: string | null
  /**
   * The field a categorised renderer classifies by, as QGIS records it. Null for
   * every other renderer type, and for a style whose renderer is absent.
   */
  categorisedField: string | null
  /**
   * Inline vector tile `<renderer>` XML for this style, on a vector tile layer
   * whose file holds one: QGIS writes it in place of `<renderer-v2>`.
   */
  vectorTileRendererRawXml?: string
  /**
   * The style as a QGIS style document (`.qml`), holding its symbology,
   * labels, diagrams and rendering settings, which a catalogue's style file
   * holds (`generateCatalogueFiles`). Absent for a style with no renderer.
   */
  styleDocument?: string
}

export type DataSource =
  | FileDataSource
  | WfsDataSource
  | WmsDataSource
  | XyzDataSource
  | WmtsDataSource
  | ArcgisFeatureServerDataSource
  | UnsupportedDataSource

export interface FileDataSource {
  kind: 'file'
  /** Basename of the data file — used for drag-drop companion matching. */
  filename: string
  /**
   * Full relative path as written in the QGS file, with backslashes normalised
   * to forward slashes (e.g. 'data/roads.geojson' or './data/roads.geojson').
   * Used by the remote project loader to match cloud folder listings.
   * May equal filename when the QGS was authored with no directory prefix.
   */
  relPath: string
  /** Optional sub-layer name (e.g. for GeoPackage); null if absent. */
  layerName: string | null
  /**
   * The address of an online file: a path QGIS reads through GDAL's
   * `/vsicurl/` or `/vsicurl_streaming/` prefix, or an `http`/`https` path.
   * Absent for a file on disk. `filename` is the address's last segment, and
   * `relPath` the address.
   */
  url?: string
  /** The format the source names with GDAL's `CSV:` prefix, whatever `filename` ends in; absent where the name's extension gives it. */
  fileFormat?: 'csv'
  /**
   * The one shape of feature the layer shows, from the source's
   * `|geometrytype=` option, as QGIS splits a file holding several shapes into
   * one layer per shape; null where the source names no shape this reads.
   */
  geometryTypeFilter: 'Point' | 'LineString' | 'Polygon' | null
  /**
   * How the file splits, where QGIS reads it with its Delimited Text provider
   * rather than OGR: the separators, quotes and header its data source names.
   */
  delimitedText?: DelimitedTextOptions
  /** The filter QGIS sets on the layer's data (Provider Feature Filter), so the layer holds only the features it keeps. */
  featureFilter?: FeatureFilter
  /** Original raw <datasource> string. */
  raw: string
}

export interface WfsDataSource {
  kind: 'wfs'
  url: string
  typeName: string
  srsName: string | null
  /** The filter QGIS sets on the layer (Provider Feature Filter): a QGIS expression, a `SELECT` statement or OGC Filter XML, which QGIS sends to the server as an OGC Filter. */
  featureFilter?: FeatureFilter
  /** Original raw <datasource> string. */
  raw: string
}

export interface WmsDataSource {
  kind: 'wms'
  url: string
  layers: string[]
  styles: string[]
  format: string
  crs: string
  version: '1.1.1' | '1.3.0' | null
  transparent: boolean
  dimensions: Record<string, string>
  raw: string
}

/**
 * A QGIS XYZ tile layer: the `wms` provider with `type=xyz` for image tiles,
 * or the `xyzvectortiles` provider for vector tiles.
 */
export interface XyzDataSource {
  kind: 'xyz'
  /** What each tile holds: an image, or vector features (Mapbox Vector Tile). */
  tiles: 'image' | 'vector'
  /**
   * Absolute tile URL template, with QGIS's `{q}` written as Bing's `{quadkey}`.
   * A vector template holds `{z}`, `{x}` and `{y}`.
   */
  url: string
  /** The deepest zoom level QGIS requests (`zmax`); null when the source states none. */
  maxZoom: number | null
  raw: string
}

/** A QGIS WMTS layer: the `wms` provider with `tileMatrixSet`. */
export interface WmtsDataSource {
  kind: 'wmts'
  /** The service address with its WMTS request parameters removed, or the address of its capabilities document. */
  url: string
  layer: string
  /** Style identifier; empty for the layer's default style. */
  style: string
  tileMatrixSet: string
  /** Tile image media type, e.g. `image/png`. */
  format: string
  /** Dimension values from QGIS's `tileDimensions`, e.g. `{ Time: '2024-01-01' }`. */
  dimensions: Record<string, string>
  raw: string
}

/**
 * A QGIS layer read through its `arcgisfeatureserver` provider: one layer of
 * an ArcGIS FeatureServer or MapServer, read through the service's query.
 */
export interface ArcgisFeatureServerDataSource {
  kind: 'arcgis'
  /** The service layer's address, `…/FeatureServer/{index}` or `…/MapServer/{index}`. */
  url: string
  /** The filter QGIS sets on the layer (Provider Feature Filter), which QGIS sends to the service as its `where` clause. Null for none. */
  where: string | null
  raw: string
}

export interface UnsupportedDataSource {
  kind: 'unsupported'
  /** Original raw <datasource> string for diagnostics. */
  raw: string
  /** Best-guess provider/protocol if detectable (e.g. "postgres", "wms"). */
  hint: string | null
}

/** A node in the layer panel display tree — either a group or a leaf referencing a layer. */
export type LayerTreeNode = LayerGroup | LayerTreeLeaf

export interface LayerGroup {
  kind: 'group'
  /** Group name; the root group has empty name "". */
  name: string
  /** Whether the group is checked in the layer panel. */
  checked: boolean
  /** True when QGIS shows only one of its children at a time (`mutually-exclusive="1"`). */
  mutuallyExclusive?: boolean
  children: LayerTreeNode[]
}

export interface LayerTreeLeaf {
  kind: 'layer'
  /** Layer id matching LayerEntry.id. */
  layerId: string
  /** Display name (typically equals LayerEntry.name). */
  name: string
  /** Whether the layer is checked in the layer panel. */
  checked: boolean
}

/** The fields of a layer QGIS Server hides, by the service that hides them. */
/**
 * A rule of a field that its Collection does not carry, as
 * `quac:rules_left_out` writes it: `rule` says which, `text` is the widget's
 * type, the expression, or the lookup layer's name, and `strength` is a
 * constraint expression's. A `computed` rule's text is a virtual field's
 * expression, which the Collection still carries in `quac:computed`.
 */
export interface FieldRuleLeftOut {
  rule: FieldRuleLeftOutKind
  text: string | null
  strength?: 'enforced' | 'warn'
}

/** The kinds of field rule a Collection leaves out (`quac:rules_left_out`). */
export type FieldRuleLeftOutKind = 'widget' | 'default' | 'constraint' | 'value_relation' | 'computed'

export interface ServerHiddenFields {
  wms: string[]
  wfs: string[]
}

/**
 * A virtual field of a layer: its name, the QGIS expression that works its
 * value out, as written, and the type QGIS saves for it, a `QMetaType` number
 * and the type's name, such as 6 and `double precision`. `type` is null where
 * the project saves none that is a number. `length` and `precision` are the
 * field's length and digits after the decimal point, as QGIS saves them, 0
 * where it saves none that is a whole number, as QGIS reads them.
 */
export interface VirtualField {
  name: string
  expression: string
  type: number | null
  typeName: string
  length: number
  precision: number
}

/**
 * An Open URL action of a layer: the name QGIS shows for it, and its address
 * as written, text holding QGIS expressions between `[%` and `%]`, unfilled;
 * its short name and icon as written, absent where blank; the ids of the
 * scopes it is offered in, in the order saved; and `editableOnly` where it is
 * enabled only while the layer is being edited.
 */
export interface LayerAction {
  /** The action's `<actionsetting id>`, as written. Absent where it is blank. */
  id?: string
  name: string
  address: string
  shortName?: string
  icon?: string
  scopes: string[]
  editableOnly?: true
}
