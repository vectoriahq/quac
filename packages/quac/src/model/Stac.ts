/**
 * Minimal STAC type definitions for the documents this package generates.
 *
 * The shape these types describe — a Catalog of Collections, one Collection
 * per layer, vendor fields under `quac:` —
 * is written up in `packages/quac/spec/README.md`.
 *
 * STAC core (Item / Catalog / Collection) is an OGC Community Standard since
 * Oct 2025. We model only the subset we emit — extension fields and unused
 * core fields are reachable via the index signature.
 *
 * If validation needs grow beyond structural assertions, swap to a typed
 * STAC library (e.g. stac-js or @radiantearth/stac-spec-typescript). For
 * Phase 5 the inline types keep the dep tree small.
 */

import type { FieldControl } from './fieldControl.ts'

export const STAC_VERSION = '1.1.0' as const

/** Anything STAC-shaped — Catalog, Collection, or Item. */
export type StacObject = StacCatalog | StacCollection

export interface StacCatalog {
  type: 'Catalog'
  stac_version: typeof STAC_VERSION
  stac_extensions?: string[]
  id: string
  title?: string
  description: string
  /**
   * STAC's common metadata, which a Catalog may carry: on the top-level
   * Catalog of a QGIS project, the project's own author as a `producer`.
   */
  providers?: StacProvider[]
  links: StacLink[]
  /**
   * Phase 5 emits child Collections inline. A real server-side STAC endpoint
   * splits them into separate documents at the URLs in `links` (rel=child).
   * Keeping them inline here is convenient for dev-panel inspection.
   */
  collections?: StacCollection[]
  /** Nested Catalogs (used to model QGIS layer groups). */
  catalogs?: StacCatalog[]
  // Allow extension fields and provider-specific properties without
  // failing typing.
  [extension: string]: unknown
}

export interface StacCollection {
  type: 'Collection'
  stac_version: typeof STAC_VERSION
  stac_extensions?: string[]
  id: string
  title?: string
  description: string
  license: string
  /** Who produced, licensed or hosts the data — the source of the credit line. */
  providers?: StacProvider[]
  extent: StacExtent
  summaries?: Record<string, unknown>
  assets?: Record<string, StacAsset>
  links: StacLink[]
  [extension: string]: unknown
}

/**
 * An organisation that had a hand in the Collection's data. STAC's `roles` are
 * `licensor`, `producer`, `processor` and `host`. This is where credit lines
 * come from — an application reading the catalogue builds the on-screen
 * attribution out of these names and URLs, and no pre-written string is stored.
 */
export interface StacProvider {
  name: string
  description?: string
  roles?: string[]
  url?: string
  /** A maintainer's email address, which Portolan reads on a `host` provider (PORTO-CORE-051). */
  email?: string
}

/**
 * A STAC Item — one record inside a Collection, and a GeoJSON Feature in its own
 * right. A STAC API puts its data here rather than on the Collection, which is
 * why `packages/quac/src/sources/stacItems.ts` exists: a Collection served by an API
 * has no downloadable asset, and the Items inside it have them all.
 *
 * Only the fields this package reads are named. `properties.datetime` is what
 * orders an item list. An Item may have `start_datetime` / `end_datetime`
 * instead; which of the three STAC requires was not established here — no
 * specification document was reachable — so `readItemTimestamp` takes
 * `datetime`, falling back to `start_datetime`, and `itemAsCollection` reads
 * `end_datetime` for the interval end.
 */
export interface StacItem {
  type: 'Feature'
  stac_version: string
  stac_extensions?: string[]
  id: string
  collection?: string
  bbox?: number[]
  geometry: unknown
  properties: {
    datetime?: string | null
    start_datetime?: string
    end_datetime?: string
    title?: string
    description?: string
    [extension: string]: unknown
  }
  assets?: Record<string, StacAsset>
  links?: StacLink[]
  [extension: string]: unknown
}

export interface StacExtent {
  spatial: { bbox: number[][] }
  /**
   * STAC core marks `temporal` as required on Collection extents. Sources
   * that declare no temporal range emit the open interval `[[null, null]]`,
   * which the spec defines as "unbounded at both ends". Real intervals fill
   * in once a source declares one.
   */
  temporal: { interval: Array<Array<string | null>> }
}

export interface StacAsset {
  href: string
  type?: string
  title?: string
  description?: string
  roles?: string[]
  [extension: string]: unknown
}

export interface StacLink {
  rel: string
  href: string
  type?: string
  title?: string
  /**
   * Extension fields a relation type has — the web-map-links extension puts
   * `pmtiles:layers` on the link rather than on the entity.
   */
  [extension: string]: unknown
}

/** Table extension column descriptor (`table:columns`), at the version `TABLE_EXTENSION` names. */
export interface TableColumn {
  name: string
  /** The field's alias: the name the source shows for it in place of `name`. */
  title?: string
  /** The column's type: the `TableColumnType` an adapter maps the source's type to, or, for a QGIS Server type this package does not map, its lowercased type name. */
  type?: string
  /** The column's type as a STAC common metadata data type, written beside a `type` that maps to one. */
  data_type?: TableColumnDataType
  /** The field's comment: a note on what the field holds, which the source's form shows beside the field's name. */
  description?: string
  /** The values the source restricts the field to: a QGIS ValueMap widget or an ArcGIS coded-value domain. */
  'quac:values'?: TableColumnValue[]
  /** Declares that the column holds a file's path rather than a value of its own. */
  'quac:attachment'?: TableColumnAttachment
  /** Declares that the column's choices are the records of another Collection of the same catalogue. */
  'quac:value_relation'?: TableColumnValueRelation
  /** Declares that the column is filled by picking a feature of the parent Collection under one of this Collection's relations. */
  'quac:relation_reference'?: TableColumnRelationReference
  /** Written only as `false`: the source shows the column but does not let anyone change it. */
  'quac:editable'?: false
  /** A value the column is filled with on its own. */
  'quac:default'?: TableColumnDefault
  /** The constraints the source checks a value against before it saves. */
  'quac:constraints'?: TableColumnConstraints
  /** Written only as `true`: the source's form never shows the column. */
  'quac:hidden'?: true
  /** Written only as `false`: a search of the layer's features skips the column. */
  'quac:searchable'?: false
  /**
   * Whether a new feature is offered the value last entered in the column:
   * `true` where it is, `false` where it may be but is not until someone turns
   * it on. Absent where it is not offered.
   */
  'quac:reuse_last_value'?: boolean
  /**
   * Written only when the column does not pass its value on to a duplicate of
   * a feature: `default` takes the column's default value, or stays blank where
   * it has none; `unset` clears it.
   */
  'quac:duplicate_policy'?: 'default' | 'unset'
  /** Declares that the column is a Checkbox: a yes/no field with the source's own spelling. */
  'quac:checkbox'?: TableColumnCheckbox
  /** The limits and number format of a number column, each member written only where the source sets it. */
  'quac:range'?: TableColumnRange
  /** Declares that the column's choices are the values the layer's features already hold in it. */
  'quac:unique_values'?: TableColumnUniqueValues
  /**
   * Written only for a text column that holds dates in a format other than
   * ISO 8601: a QGIS date pattern such as `dd/MM/yyyy`.
   */
  'quac:date_format'?: string
  /** The QGIS date pattern the source shows the column's dates in, QGIS's default included. */
  'quac:display_format'?: string
  /** Written only as `false`: the source's form gives the column's date box no calendar. */
  'quac:calendar_popup'?: false
  /**
   * The QGIS expressions that decide whether the source's form shows the
   * column, outermost container first. Written only for a column inside
   * containers with an enabled visibility expression.
   */
  'quac:visible_when'?: string[]
  /**
   * The titles the source's form shows for the tabs and group boxes around the
   * column, outermost first. Written only for a placed column inside one that
   * shows a title.
   */
  'quac:form_section'?: string[]
  /**
   * Which of `quac:form_section`'s group boxes start closed, one entry per
   * title, in its order. Written only where one does.
   */
  'quac:form_section_collapsed'?: boolean[]
  /**
   * The background colours of `quac:form_section`'s tabs and group boxes, one
   * entry per title, in its order: `#rrggbb` in lower case, or null for one
   * with none. Written only where one has a colour.
   */
  'quac:form_section_color'?: Array<string | null>
  /** Written only as `false`: the source's form layout does not place the column. */
  'quac:in_form'?: false
  /** Written only as `false`: the source's form shows the placed column without its label. */
  'quac:show_label'?: false
  /** Written only as `true`: the column holds a colour. */
  'quac:color'?: true
  /**
   * A QGIS expression: the source's form locks the column while it comes out
   * false. Written only for a placed column in a Drag and Drop Designer form
   * with an active data-defined Editable property.
   */
  'quac:editable_when'?: string
  /** The `https://` address of the icon drawn beside the column's name. */
  'quac:icon'?: string
  /** The most characters a text column holds, or the most digits a number column holds, as its data defines the field. */
  'quac:length'?: number
  /** The most digits after the decimal point a number column holds, as its data defines the field. */
  'quac:precision'?: number
  /** Written only as `true`: the data gives the column a value of its own when a new feature leaves it empty. */
  'quac:filled_by_data'?: true
  /** The control the source asks the edit form to draw the column's choices with. */
  'quac:control'?: FieldControl
  /** The stored value that means the column holds no value, as text, such as `-9999`. */
  'quac:no_data'?: string
  /** Written only as `true`: the source's form puts the column's name above its value. */
  'quac:label_on_top'?: true
  /** Written only as `true`: the source's form gives the column a text box of several lines. */
  'quac:multiline'?: true
  /** Written only as `true`: the source's form shows and stores the column's text as HTML. */
  'quac:html'?: true
  /** A QGIS expression whose text, where it gives any, is the column's label in the source's form for a feature. */
  'quac:title_expression'?: string
  /** A QGIS expression whose text, where it gives any, is the column's comment in the source's form for a feature. */
  'quac:description_expression'?: string
  /**
   * Declares that the source works the column's value out for each feature and
   * never stores it: a reader shows it and never writes it. `expression` is
   * the QGIS expression that works it out, as the source wrote it, left off
   * where the catalogue does not carry it.
   */
  'quac:computed'?: TableColumnComputed
  /**
   * The QGIS Server services that leave the column's values out, `wms` before
   * `wfs`. Written only where the source hides the column from one.
   */
  'quac:qgis_server_hidden'?: TableColumnServerService[]
  /** The column's rules the catalogue leaves out, in the order the source was read. */
  'quac:rules_left_out'?: TableColumnRuleLeftOut[]
}

/** A computed column (`quac:computed`): a QGIS virtual field. */
export interface TableColumnComputed {
  expression?: string
}

/**
 * One entry of a Collection's `quac:actions`: an Open URL action's id, which
 * a `quac:form_items` action button names it by, its name and
 * its address, text holding QGIS expressions between `[%` and `%]`; its short
 * name and icon as the source wrote them; the ids of the scopes it is offered
 * in; and `editable_only` where it is enabled only while the layer is being
 * edited.
 */
export interface CollectionAction {
  id?: string
  name: string
  address: string
  short_name?: string
  icon?: string
  scopes?: string[]
  editable_only?: true
}

/**
 * One entry of a Collection's `quac:form_items`: an item its source's form
 * places besides fields and containers (text, HTML, a spacer, a relation
 * editor or an action button), with the field in `quac:form_order` it
 * follows (`after`, absent before every field), the label the form shows for it,
 * and the `section`, `section_collapsed`, `section_color` and `visible_when` a
 * column in its place would have.
 */
export type CollectionFormItem = CollectionFormItemPlace & (
  | { type: 'text'; text: string }
  | { type: 'html'; html: string }
  | { type: 'spacer'; line?: true }
  | CollectionFormRelationItem
  | { type: 'action'; action: string }
)

/**
 * A relation editor in `quac:form_items`: the id of the relation in the child
 * Collection's `quac:related_to`, the buttons QGIS leaves on, the second
 * relation of a many-to-many link, whether it opens on no child record,
 * whether a child can be added without a geometry, its widget type where
 * not QGIS's own, `form_on_add: "hide"` where a child is added without its
 * form, and the expression narrowing the records its Link button offers.
 */
export interface CollectionFormRelationItem {
  type: 'relation'
  relation: string
  buttons: string[]
  many_to_many?: string
  show_first_feature?: false
  allow_add_without_geometry?: true
  widget?: string
  form_on_add?: 'hide'
  link_filter?: string
  /** Written by a QGIS Server catalogue that leaves out a `link_filter` naming a field the listed layer hides. */
  rules_left_out?: Array<{ rule: 'link_filter'; text?: string }>
}

/** Where a `quac:form_items` entry is placed, and its label. */
export interface CollectionFormItemPlace {
  after?: string
  label?: string
  section?: string[]
  section_collapsed?: boolean[]
  section_color?: Array<string | null>
  visible_when?: string[]
}

/** A QGIS Server service that can hide a column (`quac:qgis_server_hidden`). */
export type TableColumnServerService = 'wms' | 'wfs'

/**
 * A rule of a column the catalogue leaves out: an edit `widget` it does not
 * read, a `default` or `constraint` expression it cannot read, a
 * `value_relation` whose lookup is not in the catalogue, or a `computed`
 * column whose expression a reader cannot work out (`quac:computed` still
 * carries it). `text` is the widget's type, the expression or the lookup
 * layer's name, and `strength` a constraint's.
 */
export interface TableColumnRuleLeftOut {
  rule: 'widget' | 'default' | 'constraint' | 'value_relation' | 'computed'
  text?: string
  strength?: 'enforced' | 'warn'
}

/**
 * A column whose choices come from another Collection's records: `key` is the
 * lookup field stored in the column, and `value` the one shown for it. Every
 * other member is written only where it differs from the source's default, so
 * a list ordered by key, unfiltered, with no blank choice and one selection
 * carries just the first three.
 */
export interface TableColumnValueRelation {
  /** The id of the Collection holding the lookup records. */
  collection: string
  /** The lookup field whose value the column stores. */
  key: string
  /** The lookup field whose value is shown for a stored key. */
  value: string
  /** A QGIS expression narrowing the list. */
  filter?: string
  /** Written only as `true`: the list offers a blank choice. */
  allow_null?: true
  /** Written only as `true`: the column stores several keys. */
  allow_multi?: true
  /** What orders the list when it is not the key: the shown value, or the lookup field named in `order_field`. */
  order_by?: 'value' | 'field'
  /** The lookup field the list is ordered by, written with `order_by` `field`. */
  order_field?: string
  /** Written only as `true`: the order is reversed. */
  descending?: true
  /** The lookup field the list is grouped by. */
  group?: string
  /** Written only as `true`, and only with `group`: each group's name is shown above its entries. */
  display_group_name?: true
  /** A QGIS expression over each lookup record, shown as that entry's description. */
  description?: string
  /** Written only above 1: the number of columns a list of several choices is laid out in. */
  columns?: number
  /** Written only where the list offers a completer: whether typed text matches the start of an entry or anywhere in it. */
  completer?: 'starts_with' | 'contains'
}

/**
 * A column filled by picking one of the parent's features under a relation
 * this Collection declares in `quac:related_to`. The picked feature's values
 * of the relation's parent fields fill its child fields, and the feature is
 * shown by the parent Collection's `quac:display_field`.
 */
export interface TableColumnRelationReference {
  /** The `id` of the relation, among this Collection's `quac:related_to`. */
  relation: string
  /** Written only as `true`: the field may be left without a parent. */
  allow_null?: true
  /** A QGIS expression narrowing the parent's features. */
  filter?: string
  /** The parent's fields offered as filters, in order: a value picked for each narrows the parent's features. */
  filter_fields?: string[]
  /** Written only as `true`, beside `filter_fields`: each filter narrows the values the next one offers. */
  chain_filters?: true
  /** A field name or QGIS expression the parent's features are listed by. */
  order_expression?: string
  /** Written only as `true`: the list is in descending order. */
  descending?: true
  /** Written only as `true`: the parent can be picked by identifying it on the map. */
  map_identification?: true
  /** Written only as `true`: the parent's form shows embedded under the field. */
  show_form?: true
  /** Written only as `false`: no button opens the parent's form. */
  show_open_form_button?: false
  /** Written only as `true`: a button adds a new parent feature. */
  allow_add_features?: true
  /** Written only as `true`: the parent shows in a read-only line rather than a list. */
  read_only?: true
  /** The most parent features the list loads. */
  fetch_limit?: number
}

/**
 * A Checkbox column. Every member is written only where it differs from the
 * source's default, so `{}` is a checkbox with no states that allows no blank.
 */
export interface TableColumnCheckbox {
  /** The value a text column holds for ticked. */
  checked?: string
  /** The value a text column holds for unticked: `''`, written only beside `checked`, where an unticked box empties the field. */
  unchecked?: string
  /** Written only as `true`: the source shows the stored value rather than true and false. */
  show_stored?: true
  /** Written only as `true`: a blank is a third state. */
  allow_null?: true
}

/**
 * A Unique Values widget. `editable` is written only as `true`: the column
 * takes any typed value, with the values it holds suggested. `{}` takes only
 * one of the values the layer's features hold.
 */
export interface TableColumnUniqueValues {
  editable?: true
}

/** A number column's limits and format. */
export interface TableColumnRange {
  min?: number
  max?: number
  step?: number
  /** Decimal places shown. */
  precision?: number
  /** Text shown after the number in the edit form. */
  suffix?: string
  /** The control a QGIS Range widget edits the number with. */
  style?: 'spin_box' | 'slider' | 'dial'
}

/**
 * A column's default value. `now` is the moment of the create or save, written
 * as the column's type holds it; `uuid` is a new random identifier written in
 * `format`; `fixed` is `value`; `expression` is a QGIS expression over the
 * feature's fields. `on_update` fills it on every save rather than only the
 * one creating the feature.
 */
export type TableColumnDefault =
  | { kind: 'now'; on_update: boolean }
  | { kind: 'uuid'; format: 'with_braces' | 'without_braces' | 'id128'; on_update: boolean }
  | { kind: 'fixed'; value: string | number | boolean | null; on_update: boolean }
  | { kind: 'expression'; expression: string; on_update: boolean }

/**
 * A column's constraints. `not_null` is `enforced` where a blank is refused
 * and `warn` where it saves with a warning; `unique` is `enforced` where a
 * value another feature holds is refused and `warn` where it saves with a
 * warning. `expression` is a QGIS expression over the feature's fields that must
 * be true, in `strength`'s terms; `description` is the message the source
 * gives for it.
 */
export interface TableColumnConstraints {
  not_null?: 'enforced' | 'warn'
  unique?: 'enforced' | 'warn'
  expression?: { expression: string; description?: string; strength: 'enforced' | 'warn' }
}

/** The column types the adapters map a source's declared field types to. */
export type TableColumnType = 'string' | 'int' | 'long' | 'double' | 'boolean' | 'date' | 'time' | 'timestamp'

/**
 * The STAC common metadata data types a `TableColumnType` maps to. STAC names
 * only numeric types and gives `other` for the rest, such as text, booleans
 * and dates.
 */
export type TableColumnDataType = 'int32' | 'int64' | 'float64' | 'other'

/**
 * One entry of a `table:columns` picklist — a display label and the value it
 * stores, as the source stores it. An ArcGIS domain can store a number.
 */
export interface TableColumnValue {
  value: string | number
  label: string
  /**
   * The `https://` address of the value's icon, from the `icon` column of a
   * Value Relation's lookup. Filled only on the copy of a Collection a layer is
   * built from (`withValueRelationLists`); a catalogue never carries it.
   */
  icon?: string
  /**
   * The value's group, from the lookup field a Value Relation's `group` names.
   * Filled only on a reader's working copy of a Collection; a catalogue never
   * carries it.
   */
  group?: string
  /**
   * The value's description, from a Value Relation's `description` expression
   * over its lookup record. Filled only on a reader's working copy of a
   * Collection; a catalogue never carries it.
   */
  description?: string
}

/** A column whose value is a path to a file. An absent member means the source declared nothing. */
export interface TableColumnAttachment {
  /** The QGIS expression a field app names a new file by, in QField's form. */
  naming?: string
  /** For an image: the longest side, in pixels, a new photo is shrunk to. */
  max_long_side?: number
  /** For an image: the shortest side, in pixels, a new photo is shrunk to. */
  max_short_side?: number
  /** How the file is meant to be shown. Absent where the source specifies no viewer. */
  viewer?: 'image' | 'web' | 'audio' | 'video'
  /** The file types the source supports, in the source's own wording. */
  filter?: string
  /** The folder the source declares the files live in. */
  default_root?: string
  /** What a stored path is relative to. */
  relative_storage: 'absolute' | 'project' | 'default-root'
  /** The external storage a picked file is sent to, and the address it is sent to or the expression giving it. */
  storage?: { type: string, url?: string, url_expression?: string }
  /** The QGIS expression giving the folder the files live in, which wins over `default_root`. */
  default_root_expression?: string
  /** The QGIS expression giving how the file is shown, which wins over `viewer`. */
  viewer_expression?: string
  /** The path is shown as a read-only link, by the file's name or by its full path. */
  link?: 'file_name' | 'full_path'
  /** Written only as false: the path is not shown. */
  show_path?: false
  /** Written only as false: no button opens a file picker. */
  show_button?: false
  /** The size of the document viewer, in pixels. */
  viewer_width?: number
  viewer_height?: number
}

/**
 * A Collection's `quac:geometry_options`: the source's settings for a new or
 * edited geometry, each written only away from its default.
 */
export interface CollectionGeometryOptions {
  /** The grid, in the layer's map units, each vertex is snapped to. */
  precision?: number
  /** Duplicate vertices are removed. */
  remove_duplicate_nodes?: true
  /** The ids of the checks run on a new or edited geometry, as QGIS names them, such as `QgsIsValidCheck`. */
  checks?: string[]
  /** The Gap check's allowed gaps: the Collection whose features mark them, and the buffer around those features, in map units. */
  allowed_gaps?: { collection: string, buffer: number }
}
