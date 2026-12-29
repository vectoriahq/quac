"""Mirrors `packages/quac/src/model/QgsProject.ts`, as far as the plugin's catalogues read a project."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Optional, Union

# An edit's lock: `True`, or `{'expression': ...}`, the expression locking the feature it is true for.
EditLock = Union[bool, dict[str, str]]


@dataclass
class ProjectMeasurement:
    """The unit names QGIS saves under `<Measurement>` (`QgsUnitTypes::encodeUnit`), such as `ha` and `meters`."""

    area_unit: str
    distance_unit: str


@dataclass
class FieldRuleLeftOut:
    """
    A rule of a field its Collection does not carry, as `quac:rules_left_out`
    writes it: `rule` is `widget`, `default`, `constraint`, `value_relation` or
    `computed`, `text` the widget's type or the expression, and `strength` a
    constraint expression's. A `computed` rule's text is a virtual field's
    expression, which the Collection still carries in `quac:computed`.
    """

    rule: str
    text: Optional[str] = None
    strength: Optional[str] = None


@dataclass
class ServerHiddenFields:
    """The fields QGIS Server leaves out of WMS and of WFS."""

    wms: list[str]
    wfs: list[str]


@dataclass
class BoundingBox:
    xmin: float
    ymin: float
    xmax: float
    ymax: float


@dataclass
class LayerAllowedGaps:
    """The Gap check's Allowed Gaps: the id of the layer whose features mark the gaps allowed, and the buffer around them, in map units."""

    layer_id: str
    buffer: float


@dataclass
class LayerGeometryOptions:
    """A layer's Digitizing tab, from `<geometryOptions>`; None where every setting is QGIS's default."""

    # Geometry precision, in map units; None where it is 0.
    precision: Optional[float]
    remove_duplicate_nodes: bool
    # The ids of the Geometry checks and Topology checks ticked, in the order QGIS saved them.
    checks: list[str]
    allowed_gaps: Optional[LayerAllowedGaps]


@dataclass
class LayerScaleRange:
    """The scales the layer is drawn between; None on a side with no limit."""

    min_scale: Optional[float]
    max_scale: Optional[float]


@dataclass
class LayerContact:
    """
    A `<contact>` of a project's or a layer's metadata, its fields trimmed and
    empty where blank. `role` is the text QGIS stores for the contact's Role,
    such as `distributor` or `originator`.
    """

    name: str = ''
    organization: str = ''
    email: str = ''
    role: str = ''


@dataclass(frozen=True)
class MetadataLink:
    """
    One link of QGIS's Metadata ▸ Links, a project's or a layer's, as
    `<links><link name type url format mimeType>` holds it
    (`QgsAbstractMetadataBase::writeMetadataXml`). Each is its attribute's
    text, trimmed, or empty.
    """

    name: str = ''
    url: str = ''
    format: str = ''
    mime_type: str = ''


@dataclass
class LayerResourceMetadata:
    """The parts of a layer's `<resourceMetadata>` the catalogues read."""

    abstract: Optional[str] = None
    license: Optional[str] = None
    # Every `<keyword>` text inside any `<keywords>` block, each once, in order.
    keywords: list[str] = field(default_factory=list)
    # Every `<contact>` with a name or organisation.
    contacts: list[LayerContact] = field(default_factory=list)
    # Every `<links><link>` with a url.
    links: list[MetadataLink] = field(default_factory=list)
    temporal_interval: Optional[list[Optional[str]]] = None


@dataclass
class LayerAttribution:
    """QGIS's per-layer `<attribution href="...">text</attribution>`: a credit line."""

    text: str
    href: Optional[str] = None


@dataclass
class FieldValueMapEntry:
    """One entry of a Value Map widget's list: the value QGIS stores in the field, and the label shown for it."""

    value: str
    label: str


@dataclass
class FieldValueRelation:
    """
    A field's Value Relation widget, as far as `quac:value_relation` reads it:
    the lookup layer it names, by id and by name, the fields stored and shown,
    how the list is filtered and ordered, grouped and described, laid out and
    searched.
    """

    layer_id: str
    layer_name: str
    key_field: str
    value_field: str
    filter_expression: str
    allow_null: bool
    allow_multi: bool
    # What orders the list: `key`, `value`, or `field`, the lookup field in `order_field`.
    order_by: str
    order_field: Optional[str]
    descending: bool
    # The lookup field the list is grouped by (`Group`); None for none.
    group_field: Optional[str] = None
    display_group_name: bool = False
    # The expression over each lookup record giving its description (`Description`); empty for none.
    description_expression: str = ''
    # The columns a list of several choices is laid out in (`NofColumns`), at least 1.
    columns: int = 1
    # How a completer matches typed text: `starts_with` or `contains`; None where the widget has none.
    completer: Optional[str] = None


@dataclass
class FieldRelationReference:
    """
    A field's Relation Reference widget, as far as `quac:relation_reference`
    reads it: the relation it names (empty where it names none), whether it
    offers a blank (None where the widget does not say), the expression
    narrowing the parent's features, and the widget's other settings, as the
    JavaScript's `FieldRelationReference` holds them.
    """

    relation_id: str
    allow_null: Optional[bool]
    filter_expression: str
    filter_fields: list[str] = field(default_factory=list)
    chain_filters: bool = False
    order_expression: str = ''
    order_descending: bool = False
    map_identification: bool = False
    show_form: bool = False
    show_open_form_button: bool = True
    allow_add_features: bool = False
    read_only: bool = False
    fetch_limit: Optional[int] = None


# A fixed default, typed as QGIS's expression parser reads the literal: text, a number, true or false, or None for NULL.
FieldFixedValue = Union[str, int, float, bool, None]


@dataclass
class FieldDefaultValue:
    """
    A default value: `now` is the moment the feature is created, or saved where
    `on_update` is set; `uuid` is a new random identifier written in `format`,
    `with_braces`, `without_braces` or `id128`; `fixed` is `value` as the
    source wrote it.
    """

    kind: str
    on_update: bool
    format: Optional[str] = None
    value: FieldFixedValue = None


@dataclass
class FieldDefaultExpression:
    """A default worked out from the feature's other values; `on_update` fills it on every save rather than only the one creating the feature."""

    expression: str
    on_update: bool


@dataclass
class FieldConstraintExpression:
    """A QGIS constraint expression, its strength, `enforced` or `warn`, and the message the source gives for it, None where it gives none."""

    expression: str
    strength: str
    description: Optional[str] = None


@dataclass
class FieldCheckbox:
    """A Checkbox widget: the values a ticked and an unticked box write to a text field, None where unset (an unticked one's is `''` where it empties the field), and its two display settings."""

    checked_value: Optional[str]
    unchecked_value: Optional[str]
    show_stored_value: bool
    allow_null: bool


@dataclass
class AttachmentStorage:
    """An Attachment widget's external storage: QGIS's id for it, such as `WebDAV`, the address as written and its data-defined expression."""

    type: str
    url: Optional[str] = None
    url_expression: Optional[str] = None


@dataclass
class FieldUniqueValues:
    """A Unique Values widget: `editable` is its Editable, a text box suggesting the layer's values rather than a list of them."""

    editable: bool


@dataclass
class FieldAttachment:
    """
    A field's Attachment widget, which QGIS calls `ExternalResource`: what its
    document viewer shows (`image`, `web`, `audio` or `video`, None for none),
    its file filter and default root folder as written (None where unset), and
    what a stored path is relative to (`absolute`, `project` or `default-root`),
    and the field apps' settings for a new file: its naming expression and,
    for an image, the longest and shortest side it is shrunk to (None where unset).
    """

    viewer: Optional[str]
    filter: Optional[str]
    default_root: Optional[str]
    relative_storage: str
    naming: Optional[str] = None
    max_long_side: Optional[int] = None
    max_short_side: Optional[int] = None
    # The external storage a picked file is sent to (Storage type, Store URL and its expression); never its authentication.
    storage: Optional[AttachmentStorage] = None
    # The data-defined expressions beside Default path and the document viewer's Type, as written.
    default_root_expression: Optional[str] = None
    viewer_expression: Optional[str] = None
    # 'file_name' or 'full_path' where the path is a read-only link.
    link: Optional[str] = None
    # Display Resource Path and Display button to open file dialog.
    show_path: bool = True
    show_button: bool = True
    # The document viewer's size, in pixels; None for Auto.
    viewer_width: Optional[int] = None
    viewer_height: Optional[int] = None


@dataclass
class FormLayoutField:
    """
    A field the Drag and Drop Designer form places: the visibility expressions
    of the containers around it, outermost first, the expression behind its
    data-defined Editable property, None where it has none, and the titles QGIS
    shows for the tabs and group boxes around it, outermost first, with, one
    entry per title, which start closed and their background colours as
    `#rrggbb`, None for one with none.
    """

    name: str
    visible_when: list[str]
    editable_when: Optional[str] = None
    section: list[str] = field(default_factory=list)
    section_collapsed: list[bool] = field(default_factory=list)
    section_color: list[Optional[str]] = field(default_factory=list)
    # False where the form shows the field without its label.
    show_label: bool = True


@dataclass
class FormLayoutItem:
    """
    An item a Drag and Drop Designer form places besides fields and containers,
    as `QgsProject.ts`'s `FormLayoutItem` holds it: `type` is `text`, `html` or
    `spacer`; `after` the placed field before it, None where it comes before
    every field; `label` the label QGIS shows for it, None where it shows none;
    `visible_when`, `section`, `section_collapsed` and `section_color` as a field's; `text` a
    text's or an HTML's content as written, and `line` whether a spacer draws a
    horizontal line. `type` is also `relation` for a relation editor and
    `action` for an action button.
    """

    type: str
    visible_when: list[str]
    after: Optional[str] = None
    label: Optional[str] = None
    section: list[str] = field(default_factory=list)
    section_collapsed: list[bool] = field(default_factory=list)
    section_color: list[Optional[str]] = field(default_factory=list)
    text: str = ''
    line: bool = False
    # A relation editor's relation id, buttons left on by QGIS's names, second relation of a many-to-many link,
    # whether it opens on the first child record, whether a child can be added without a geometry, its widget type
    # where not `relation_editor`, and whether its label is the relation's name. An action button's action id.
    relation: str = ''
    buttons: list[str] = field(default_factory=list)
    many_to_many: Optional[str] = None
    show_first_feature: bool = True
    allow_add_without_geometry: bool = False
    widget: Optional[str] = None
    label_from_relation: bool = False
    # A relation editor's Force hide form on add feature, and the expression narrowing the records its Link button offers, as written.
    form_on_add_hidden: bool = False
    link_filter: Optional[str] = None
    action: str = ''


@dataclass
class LayerFormLayout:
    """A layer's Drag and Drop Designer form: the fields it places, in its order, and the items it places besides them."""

    fields: list[FormLayoutField]
    items: list[FormLayoutItem] = field(default_factory=list)


@dataclass
class FieldEditRule:
    """
    What a field's form settings say about changing it, as `parseLayers.ts`'s
    `FieldEditRule` holds it. `range` holds only the members the source sets,
    of `min`, `max`, `step`, `precision` and `suffix`, and always `style`.
    """

    read_only: bool = False
    default_value: Optional[FieldDefaultValue] = None
    # `enforced` or `warn`, None where the source sets none.
    not_null: Optional[str] = None
    unique: Optional[str] = None
    # `default` or `unset`, None for QGIS's `Duplicate`.
    duplicate_policy: Optional[str] = None
    constraint_expression: Optional[FieldConstraintExpression] = None
    default_expression: Optional[FieldDefaultExpression] = None
    hidden: bool = False
    reuse_last_value: bool = False
    # True where reuse is allowed but off until someone turns it on (`AllowedDefaultOff`).
    reuse_last_value_off: bool = False
    checkbox: Optional[FieldCheckbox] = None
    range: Optional[dict[str, Any]] = None
    date_format: Optional[str] = None
    # The pattern dates show in, None where it is QGIS's default.
    display_format: Optional[str] = None
    # False where the date box has no calendar.
    calendar_popup: bool = True
    colour: bool = False
    not_searchable: bool = False
    label_on_top: bool = False
    multiline: bool = False
    html: bool = False
    # The data-defined Alias and Comment, each one QGIS expression.
    alias_expression: Optional[str] = None
    comment_expression: Optional[str] = None
    unique_values: Optional[FieldUniqueValues] = None


@dataclass
class LayerStyle:
    """
    One of a layer's named styles, as far as `quac:categorised_field` reads
    it: its name in QGIS's style manager, whether it is the one applied, and
    the field a categorised or graduated renderer classifies by. The
    renderer's own XML is not kept.
    """

    name: str
    is_active: bool
    categorised_field: Optional[str] = None


@dataclass
class DataSource:
    """
    Where a layer's data comes from: its kind, the source as the project holds
    it, and what a data asset or web map link says of it. For a file, its name,
    its path as the project writes it, or the address of an online file, the
    GeoPackage table it names, the shape its `|geometrytype=` keeps, its
    Delimited Text options and its feature filter; for a WFS layer, its service
    address and feature type and its feature filter; for an ArcGIS layer, its
    service layer's address and filter; for a WMS, WMTS or XYZ layer, its
    address and the settings its link carries; for a source of another kind,
    the provider it names. The server route writes none of them, and never
    writes `raw`.
    """

    kind: str
    raw: str
    geometry_type_filter: Optional[str] = None
    # A file's name, the last segment of its path or address.
    filename: Optional[str] = None
    # A file's path as the project writes it, each backslash made `/`, or an online file's address.
    rel_path: Optional[str] = None
    # An online file's address, read through GDAL's `/vsicurl/` or `/vsicurl_streaming/` or given as `http` or `https`; a WFS service's; an ArcGIS service layer's;
    # a WMS service's as the source gives it; a WMTS service's less its request parameters; an XYZ layer's tile template.
    url: Optional[str] = None
    # `csv` where a file source names the format with GDAL's `CSV:` prefix, whatever its name ends in.
    file_format: Optional[str] = None
    layer_name: Optional[str] = None
    # `{'expression': ..., 'dialect': ...}`, as `quac:feature_filter` writes it.
    feature_filter: Optional[dict[str, str]] = None
    # A Delimited Text source's options, as `quac:delimited_text` writes them.
    delimited_text: Optional[dict[str, Any]] = None
    type_name: Optional[str] = None
    # A WFS layer's `srsname`, the coordinate system it asks the service for.
    srs_name: Optional[str] = None
    # An ArcGIS layer's filter, sent to the service as its query's `where`.
    where: Optional[str] = None
    # A WMS layer's layer names and style names, tile or image format, CRS, version, transparency and `TIME` or `ELEVATION` dimension.
    layers: Optional[list[str]] = None
    styles: Optional[list[str]] = None
    format: Optional[str] = None
    crs: Optional[str] = None
    version: Optional[str] = None
    transparent: Optional[bool] = None
    # A WMS layer's dimensions, or a WMTS layer's `tileDimensions`, by name.
    dimensions: Optional[dict[str, str]] = None
    # A WMTS layer's layer, style (empty for the layer's default) and tile matrix set.
    layer: Optional[str] = None
    style: Optional[str] = None
    tile_matrix_set: Optional[str] = None
    # What an XYZ layer's tiles hold, `image` or `vector`, and the deepest zoom level QGIS requests (`zmax`).
    tiles: Optional[str] = None
    max_zoom: Optional[int] = None
    # For a source of kind `unsupported`, the provider it names, or one guessed from its text.
    hint: Optional[str] = None


@dataclass(frozen=True)
class VirtualField:
    """A virtual field of a layer: its name, the QGIS expression that works its value out, as written, the type QGIS saves for it, a `QMetaType` number, None where it saves none, and the type's name, and its length and precision as QGIS saves them, 0 where it saves none that is a whole number, as QGIS reads them."""

    name: str
    expression: str
    type: Optional[int]
    type_name: str
    length: int = 0
    precision: int = 0


@dataclass(frozen=True)
class LayerAction:
    """An Open URL action of a layer: the name QGIS shows for it, and its address as written, text holding QGIS expressions between `[%` and `%]`; its short name and icon as written, None where blank; the ids of the scopes it is offered in, in the order saved; and whether it is enabled only while the layer is being edited."""

    name: str
    address: str
    short_name: Optional[str] = None
    icon: Optional[str] = None
    scopes: tuple[str, ...] = ()
    editable_only: bool = False
    # The action's `<actionsetting id>` as written, which a form's action button names it by; None where blank.
    id: Optional[str] = None


@dataclass
class LayerEntry:
    id: str
    name: str
    short_name: Optional[str]
    server_hidden_fields: Optional[ServerHiddenFields] = None
    # The layer's Abstract under Layer Properties → QGIS Server (`<maplayer><abstract>`), trimmed; None where blank. Not the Metadata tab's.
    server_abstract: Optional[str] = None
    # The layer's Keyword list under Layer Properties → QGIS Server (`<maplayer><keywordList><value>`), each value split at commas, trimmed, each once.
    server_keywords: list[str] = field(default_factory=list)
    # Each field's rules the Collection leaves out, by field name, in the order they are read: an edit widget not read, and a default or constraint expression `read_qgis_expression` cannot read.
    field_rules_left_out: dict[str, list[FieldRuleLeftOut]] = field(default_factory=dict)
    type: str = ''
    geometry_type: Optional[str] = None
    wkb_type: Optional[str] = None
    wgs84_extent: Optional[BoundingBox] = None
    # The layer's coordinate system as QGIS holds it (`<srs><spatialrefsys><authid>`).
    crs: Optional[str] = None
    data_source: DataSource = field(default_factory=lambda: DataSource(kind='unsupported', raw=''))
    display_field: Optional[str] = None
    # The layer's Display Name where it is an expression other than one field, as written; None where it is blank or names one field.
    display_expression: Optional[str] = None
    is_visible: bool = True
    queryable: bool = True
    opacity: float = 1
    editable: bool = True
    field_names: list[str] = field(default_factory=list)
    field_aliases: dict[str, str] = field(default_factory=dict)
    field_value_maps: dict[str, list[FieldValueMapEntry]] = field(default_factory=dict)
    field_value_relations: dict[str, FieldValueRelation] = field(default_factory=dict)
    field_relation_references: dict[str, FieldRelationReference] = field(default_factory=dict)
    resource_metadata: LayerResourceMetadata = field(default_factory=LayerResourceMetadata)
    # The layer's `<attribution>` element, a credit line beside its `<resourceMetadata>`.
    attribution: Optional[LayerAttribution] = None
    scale_range: Optional[LayerScaleRange] = None
    locks: dict[str, EditLock] = field(default_factory=dict)
    # The layer's named styles, and the index of the one applied, -1 where there is none.
    styles: list[LayerStyle] = field(default_factory=list)
    active_style_index: int = -1
    # **Private** in Project Properties → Data Sources: the layer is kept out of the legend.
    is_private: bool = False
    # The legend placeholder image the project embeds, as a `data:` URL.
    legend_image: Optional[str] = None
    # The address of the icon the layer's `quac_icon` variable names, and its `quac_added_message`.
    icon: Optional[str] = None
    added_message: Optional[str] = None
    # The layer's Digitizing tab, where any of it is away from QGIS's defaults.
    geometry_options: Optional[LayerGeometryOptions] = None
    # The layer's variables whose names start with `quac_`, by name in the layer's order, other than those QUAC reads for a setting of its own.
    variables: dict[str, str] = field(default_factory=dict)
    # Whether QGIS opens the form once a feature is added, from `<featformsuppress>`: 'hide' for 1, 'show' for 2, None for 0.
    form_on_add: Optional[str] = None
    # The layer's HTML map tip, from `<mapTip>`, as written and unfilled; None where Enable Map Tips is off or it is blank.
    map_tip: Optional[str] = None
    # The layer's virtual fields, from `<expressionfields>`, and its Open URL actions, from `<attributeactions>`, each in the project's order.
    virtual_fields: list[VirtualField] = field(default_factory=list)
    actions: list[LayerAction] = field(default_factory=list)
    # The address of the icon each field's `quac_icon_<field>` variable names, by field name.
    field_icons: dict[str, str] = field(default_factory=dict)
    field_edit_rules: dict[str, FieldEditRule] = field(default_factory=dict)
    # Each field's Attachment widget, the control its `quac_control_<field>` variable asks for, the stored value its `quac_no_data_<field>` variable names, and its custom comment, by field name; a blank comment, which hides the data's own, is an empty string.
    field_attachments: dict[str, FieldAttachment] = field(default_factory=dict)
    field_controls: dict[str, str] = field(default_factory=dict)
    field_no_data: dict[str, str] = field(default_factory=dict)
    field_comments: dict[str, str] = field(default_factory=dict)
    # The layer's Drag and Drop Designer form, None where its form is not one or places nothing.
    form_layout: Optional[LayerFormLayout] = None


@dataclass
class MapExtent:
    """The map canvas extent the project saves, in the canvas's coordinate system, or the project's where the canvas names none."""

    xmin: float
    ymin: float
    xmax: float
    ymax: float
    crs: Optional[str]


@dataclass
class QgsRelationFieldPair:
    """One `<fieldRef>` of a relation: the field on the parent layer (`referencedField`) and on the child (`referencingField`)."""

    parent_field: str
    child_field: str


@dataclass
class QgsRelation:
    """
    One of the project's relations: its id and name (empty where the project
    gives none), the parent layer's id (`referencedLayer`), the child's
    (`referencingLayer`), the field pairs joining them in file order, and
    QGIS's `strength` as written, None where the project gives none.
    """

    id: str
    name: str
    parent_layer_id: str
    child_layer_id: str
    field_pairs: list[QgsRelationFieldPair]
    strength: Optional[str]


@dataclass
class PresetFilter:
    """A filter the project sets up on a layer's field, and the name it is shown under, None where it has none."""

    layer_id: str
    field: str
    name: Optional[str]


@dataclass
class LayerTreeLeaf:
    layer_id: str
    name: str
    checked: bool
    kind: str = 'layer'


@dataclass
class LayerGroup:
    name: str
    checked: bool
    children: list['LayerTreeNode']
    mutually_exclusive: bool = False
    kind: str = 'group'


LayerTreeNode = Union[LayerGroup, LayerTreeLeaf]


@dataclass
class WmsPublishing:
    """From Project Properties → QGIS Server → WMS capabilities."""

    use_layer_ids: bool
    restricted_layers: list[str]


@dataclass
class WfsTransactionLayers:
    """Layer ids, from Project Properties → QGIS Server → WFS capabilities."""

    published: list[str]
    insert: list[str]
    update: list[str]
    delete: list[str]


@dataclass
class ProjectMetadata:
    """The parts of `<projectMetadata>` the catalogues read."""

    abstract: Optional[str] = None
    author: Optional[str] = None
    # Every `<keyword>` text inside any `<keywords>` block, each once, in order.
    keywords: list[str] = field(default_factory=list)
    # Every `<contact>` with a name or organisation.
    contacts: list[LayerContact] = field(default_factory=list)
    # Every `<links><link>` with a url.
    links: list[MetadataLink] = field(default_factory=list)
    # Whether the project asks for `author` to be named as the producer of its layers, from the QUAC plugin's setting in `<properties><quac>`.
    publish_author: bool = False


@dataclass
class PrintLayoutTemplate:
    """A print layout as its name and its `<Layout>` element, which is a QGIS layout template."""

    name: str
    template: str


@dataclass
class QgsProject:
    layers: list[LayerEntry]
    layer_tree: LayerGroup
    wfs_transaction_layers: Optional[WfsTransactionLayers] = None
    wms_publishing: Optional[WmsPublishing] = None
    qgis_version: Optional[str] = None
    title: str = ''
    project_crs: Optional[str] = None
    metadata: ProjectMetadata = field(default_factory=ProjectMetadata)
    wms_crs_list: list[str] = field(default_factory=list)
    # The project's QGIS Server Abstract under Service capabilities (`parse_wms_service_abstract`); None where blank.
    wms_service_abstract: Optional[str] = None
    map_extent: Optional[MapExtent] = None
    relations: list[QgsRelation] = field(default_factory=list)
    # The layer the QFieldSync plugin names as the one the project opens with as the active layer.
    initial_active_layer_id: Optional[str] = None
    mergin_filters: list[PresetFilter] = field(default_factory=list)
    # The project's area and distance units, None where it saves neither.
    measurement: Optional[ProjectMeasurement] = None
    print_layouts: list[PrintLayoutTemplate] = field(default_factory=list)
    # The project colour labelled Brand, as QGIS saved it (`parse_brand_colour`); None where it has none.
    brand_colour: Optional[str] = None
    # The project's own variables (Project Properties > Variables) by name (`parse_project_variables`).
    variables: dict[str, str] = field(default_factory=dict)
