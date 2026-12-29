# QUAC field reference

QUAC (Quite Useful Additions for Catalogs) is a profile of [STAC](https://stacspec.org) 1.1.0 for describing the layers of a map: where each layer's data comes from, how its fields are filled in and checked, how it is drawn, and how its layers relate. This page is for a developer reading a QUAC catalogue. For each field it says what the field means, when it is present, which kinds of source write it, how settled it is, and gives an example.

QUAC is pre-1.0, and any field may change before 1.0. The schema is [`../src/schema/quac.schema.json`](../src/schema/quac.schema.json), a JSON Schema (draft-07) whose `$id` is `https://vectoriahq.github.io/quac/v0.3.0/schema.json`. [`../src/schema/examples/every-field.json`](../src/schema/examples/every-field.json) is a catalogue that carries every field once; the examples on this page are taken from it unless an entry says otherwise. [`examples/`](examples/README.md) holds, field by field, a source holding the one setting that writes the field and the catalogue it gives.

## The document

**A source is a Catalog.** A layer is a Collection, and a group of layers is a Catalog nested inside its parent. There are no Items: a layer's features are fetched as a whole, not catalogued one by one.

**A QGIS project's layers and groups listed under Exclude layers** (Project Properties → QGIS Server → WMS capabilities) **are not in its catalogue**, whether it is built from the project file or served by QGIS Server, and neither is any layer inside such a group. A field that would name one, such as `quac:related_to`, `quac:value_relation` or `quac:active_collection`, is not written.

**A catalogue is one document, or separate documents.** In one document, a Catalog carries its child Collections in a `collections` array and its child Catalogs in a `catalogs` array, so the document holds the whole tree. It may also carry `rel: "child"` links to where each child would sit as a separate document. A reader takes the inlined children and does not follow the `child` links of a child it already holds. As separate documents, laid out as a Portolan catalogue is, the root Catalog, each nested Catalog and each Collection is a document of its own, linked by `rel: "child"`, and no Catalog has a `collections` or `catalogs` array. **A reader tells the two apart by those arrays**: a Catalog with neither is read by following its `child` links.

**In one document, every relative href starts from the top-level document**, the one that holds the tree: it is a URI reference against that document's `self` link. That holds inside an inlined Collection or Catalog too, for its `self`, `parent`, `root` and `child` links, its assets and its other links alike. An inlined child's `self` link names where it would sit as a file of its own, inside its parent Catalog's folder: `collections/<id>.json` for a Collection and `catalogs/<id>/catalog.json` for a group, so a Collection in a group `water` at the top level is `./catalogs/water/collections/<id>.json`.

**As separate documents, every relative href starts from the document that holds it**, its `self`, `parent`, `root` and `child` links included. The root Catalog's file is `catalog.json`, or is named after its source, such as `Parks.json`, with the other documents in a folder of the same name. A Catalog's Collections sit in a `collections` folder beside it, and its nested Catalogs each in a folder of their own under `catalogs`, holding its `catalog.json`. A document's file or folder name is its id made safe as a file name on Windows, macOS and Linux: each character a file name cannot hold, `/` among them, and each `.` or space at its end is made `_`, and a name Windows keeps for a device, such as `con`, is given a leading `_`. So a Collection `survey/roads.geojson` is `collections/survey_roads.geojson.json`. Where two documents in one folder would take the same name, in any case, the later one is given `-2`, `-3` and so on, so a reader finds a document by its links, not by its id. A file the catalogue names keeps its place: a data asset `./street-trees.geojson` in one document is `../street-trees.geojson` in the Collection's own document under `collections/`.

**A catalogue says it follows QUAC** by listing the schema's address, `https://vectoriahq.github.io/quac/v0.3.0/schema.json`, in `stac_extensions`: always on the top-level Catalog, and on each nested Catalog or Collection that carries a `quac:` field of its own, whether on itself, in its summaries or on one of its assets, links or columns. That is how STAC lists an extension on each object that uses its fields, and it lets a reader learn which version of QUAC a document follows.

**An absent field means the source said nothing.** Every QUAC field is optional and written only where the source declares it, so a missing field is never a "no". Where an absent field has a reading, such as "editable" or "full opacity", the field's entry gives it. An application can therefore read one QUAC field and ignore the rest.

**QUAC uses STAC's own fields and extensions where one fits**, and adds a field only where none does. A layer's fields are `table:columns` and its primary key `table:primary_key`, from the [Table extension](https://github.com/stac-extensions/table) v1.4.0; its GeoJSON geometry types are `vector:geometry_types` from the [Vector extension](https://github.com/stac-extensions/vector); its WMS, WMTS, XYZ and PMTiles addresses are links from the [Web Map Links extension](https://github.com/stac-extensions/web-map-links) v1.3.0; a data file's size is `file:size` from the [File extension](https://github.com/stac-extensions/file).

**A column's `title` is the field's alias**: the Alias in a QGIS layer's Attributes Form, the alias QGIS Server gives an attribute, or an ArcGIS field's alias. It is the `title` of [STAC common metadata](https://github.com/radiantearth/stac-spec/blob/v1.1.0/commons/common-metadata.md#basics), which the Table extension v1.3.0 lets a column carry beside its own `name`, `description` and `type` (`stac-extensions/table` README at `v1.3.0`, Column Object, read 2026-11-15). A field the source gives no alias has no `title`. **A column's `description` is the field's comment**, a note on what the field holds that QGIS's form shows when the pointer rests on the field's name: from a QGIS project, the Comment in the field's **General** group on the Attributes Form tab, which QGIS 4.2 and later saves as `<customComments><customComment field value>` (`QgsVectorLayer::readSymbology`, `src/core/vector/qgsvectorlayer.cpp`, `qgis/QGIS@master`, read 2026-11-19), a blank one writing nothing; from QGIS Server, the comment GetProjectSettings gives an attribute, which is the comment the field's data holds, such as a PostgreSQL column comment, and not the project's (`qgswmsgetcapabilities.cpp`, same revision). A producer that has both, such as the QUAC plugin for QGIS, takes them as QGIS's form shows them: the project's comment where it saves one, nothing where the project's is blank, and the data's otherwise (`QgsAttributeForm`, `src/gui/qgsattributeform.cpp`, `qgis/QGIS@master`, read 2026-11-25). A comment set by an expression is not read. A reader never shows a `description` as the field's name. The values a field takes are `quac:values`, since neither the Table extension nor common metadata describes them.

**Every field QUAC adds has the `quac:` prefix.** A field from a STAC extension keeps that extension's prefix, and QUAC adds no field without one. This follows STAC's suggestion of a prefix for each vendor's fields ([Prefixes](https://github.com/radiantearth/stac-spec/blob/v1.1.0/extensions/README.md#prefixes), STAC 1.1.0). A field holding a detail that only one kind of source has starts with that kind's name, such as `quac:wfs_endpoint` or `quac:arcgis_layer_url`.

### A layer's data, and the ways to reach it

A layer's data is **the asset carrying the `data` role**, whatever its key. A Collection may also offer rendering links: `rel: "wms"`, `rel: "wmts"`, `rel: "xyz"` and `rel: "pmtiles"`. A Collection can offer more than one of these, and the reading application chooses which to use: features from the data asset where it wants to select or edit them, or images or tiles from a link where it only draws the layer.

A Collection may offer its data in more than one format, each a file of its own with the `data` role. The one keyed `data` is the layer's data, which a reader takes first; each other is keyed by its format, `geoparquet`, `flatgeobuf`, `geopackage` or `geojson`, as `CATALOGUE_FILE_FORMATS` in `src/util/catalogueFileFormats.ts` names them, for a reader or a person to download in the format they want. A CSV copy, which holds at most a point layer's coordinates, is a table rather than the layer's data: keyed `csv`, with the `table` role that `CATALOGUE_FILE_FORMATS` gives a CSV.

A Collection may hold several `rel: "wms"` links for the same layer, one per style it can be drawn in, each naming its style in `wms:styles` and titled with the style's title. The first leaves the style empty, which asks the server for the layer's current style; a reader that draws one style takes the first. A QGIS Server layer published only over WMS has them where it has more than one named style.

A tile template must hold `{z}`, `{x}` and `{y}` to be an `xyz` link. A template addressed by Bing's `{quadkey}` is therefore written as the data asset's href instead. An `xyz` link to vector tiles states `type: "application/vnd.mapbox-vector-tile"`, which stretches the extension: Web Map Links v1.3.0 describes an XYZ link's `type` as the image type the tiles come in (`stac-extensions/web-map-links` README at `v1.3.0`, read 2026-11-05).

A relative asset or link href is escaped per path segment, so a file named `Building #3.geojson` is `./Building%20%233.geojson`.

A data asset that names a file may carry the file's size in bytes as `file:size`, with the File extension listed in the Collection's `stac_extensions`, and when the file last changed as `updated`, which [STAC common metadata](https://github.com/radiantearth/stac-spec/blob/v1.1.0/commons/common-metadata.md#date-and-time) gives an asset as the date of its data, where a Collection's own `updated` dates its metadata. A size of nothing is not written.

A QGIS project's layer gives its data asset the layer's coordinate system as `proj:code`, from the [Projection extension](https://github.com/stac-extensions/projection) v2.0.0, such as `"EPSG:28355"`. It is the coordinate system QGIS holds the layer in (`<srs><spatialrefsys><authid>`), which `$x`, `$y` and `$geometry` are given in. A table with no geometry, which holds no coordinates, has none, nor does a layer whose coordinate system has no authority code, such as one the user defined. A QGIS Server catalogue gives the data asset afresh, without it. Where the QUAC plugin for QGIS exports a copy of a layer's data, each copy's asset carries the coordinate system its file is in instead, and the Collection carries the layer's as `quac:layer_crs`.

### Styles

**A Collection's styles are the assets carrying the `style` role.** An asset's `title` is the style's name and its `type` says what kind of style document sits behind the href. **The default style is the one asset that also carries the `default` role.** A Collection that marks none falls back to the first style listed, which depends on key order and is unsafe for a style whose name looks like a whole number, so a producer always marks one.

**A style kept inside a QGIS project is written as a style file the catalogue carries**, with type `application/x-qgis-qml+xml`: a QGIS style document (`.qml`), whose `<qgis>` element holds the style's symbology, labels, diagrams and rendering settings, the categories `Symbology|Symbology3D|Labeling|Diagrams|Rendering`, as `QgsMapLayer::exportNamedStyle` writes them (`src/core/qgsmaplayer.cpp`, `qgis/QGIS@master`, read 2026-11-30). It is an ordinary relative href, as a `.qml` or `.sld` beside the data is, so a reader needs no project to draw the layer. Each of a layer's named styles is a file: the active one taken from the layer's own settings in the project, and each other one from the `<qgis>` document QGIS saved it as. A path on the computer that saved the project, such as an SVG marker's, is written empty, by the rule `quac:print_layouts` follows. Where a producer puts the files is its own choice; a reader finds each by its href. The QGIS project producer writes them under `styles/<Collection>/`, the folder named after the Collection's id as a document's is, and the QUAC plugin for QGIS writes each layer's current style, as QGIS exports it, under `<project>.stac/styles/` where it links the layer's data, and under `styles/` in the layer's own folder where it exports a copy. The plugin copies each image file a style names in the project's folder or the chosen folder, such as an SVG marker's, beside the style file, and the style names the copy by a path starting `./`, from the style file's folder.

**A style may draw a line to a feature of another layer.** A marker symbol's **Geometry Generator** of type LineString is written in the style file as QGIS saved it, whatever its expression, and no `quac:` field repeats it. A catalogue for QGIS Server carries no style file, because the server draws each layer. One form is defined here for a reader that draws the style itself:

```text
make_line($geometry, closest_point(transform(aggregate('Lots', 'collect', $geometry, "lot_no" = attribute(@parent, 'lot_no')), 'EPSG:7844', 'EPSG:4326'), $geometry))
```

`make_line` takes its two points either way round, and the `transform` may be left out. The filter is one or more pairs of fields joined by `AND`, matched as `quac:default` says of an `aggregate` by a key. The other layer is named by its name or its QGIS id, and each coordinate system is a code written as text: the other layer's, then the styled layer's. The generator's units are map units, as they are where the style saves none. `readKeyLine` in `@vectoriahq/quac` reads the expression, and `readStyleKeyLines` gives each distinct line a style file draws, with its layer and fields. A reader that does not draw one draws the symbol's other layers. A reader draws the line as QGIS does (runs of QGIS 3.34.4 on memory layers):

- Each feature has one line, from its own point to the nearest point of all the features that hold its keys, on the edge of a polygon. The nearest is by the coordinates as they stand in the styled layer's own system, so in `EPSG:4326` it is by degrees: a polygon 0.009° to the south was taken before one 0.0095° to the east, though it was farther in metres.
- A feature inside a polygon found has a line of no length. A square cap draws that as a dot the width of the line, and a flat or round cap draws nothing.
- No line is drawn where no feature holds the keys, a key is NULL, or either side has no geometry or an empty one. Nor is one drawn for a multipoint, even of a single point.
- `transform` with a system QGIS does not know leaves the shapes as they are, with no error, so the line can end in the wrong place.

The layer a style names may not be in the catalogue, or an exported copy of it may lack a key field that QGIS Server hides. A reader then draws no line.

**Deprecated: a style addressed by a fragment into the project document**, `./project.qgs#<layer-id>/<style-name>`, which earlier versions of the QGIS project producer wrote and its one-document form still writes, is to be removed in a later version. The document path and both halves of the fragment are percent-encoded, so the first `#` always starts the fragment. A producer that does not know where the project file sits leaves the document half off, giving `#<layer-id>/<style-name>`, which only a reader already holding the project can resolve.

**A Collection made from a QGIS project's per-shape layers over one file** (see `quac:geometry_filter`) draws each shape with its own layer's style. So each of its styles is one asset per layer, all titled with the style's name, each carrying its layer's shape as `quac:geometry_filter`, and each part of the default style carrying the `default` role. A layer's part is its own style of that name, or where it has none, its active style. A reader draws each shape of the data with its part. The styles are the first layer's, and a style that some layer has no renderer for is not written.

### Collection ids

A Collection's id is its stable handle within its source: the same layer keeps the same id across loads, and the id is never slugified or escaped. It is unique within its source only, so an application holding several sources identifies a layer by the source and the id together.

| Source | Collection id |
|---|---|
| QGIS project | the QGIS layer id |
| QGIS Server | the layer's WMS name, as GetProjectSettings lists it |
| WFS service | the feature type name |
| OGC API Features | the id the service gives the collection |
| STAC | the id the source published |
| ArcGIS | the Web Map's layer id, or `{itemId}_{layerIndex}` for a layer of a Feature Service item, or `{serviceUrl}_{layerIndex}` for a layer of a FeatureServer that names no item |
| A folder of data files | the data file's path inside the folder |
| A single data file | the file's path as given, or for a file at a web address the file name taken from the address, lower-cased |

A group Catalog's id is slugified from its name, because a QGIS group has no id of its own. An ArcGIS Web Map's group layer has one, so its Catalog's id is slugified from that id. Where two groups would take the same id, the later one is given `-2`, `-3` and so on.

A field that names another Collection, such as `quac:related_to`, `quac:value_relation` or `quac:active_collection`, names it by this id, never by an id of the source's own.

### Licence, providers and keywords

A Collection's `license`, `providers` and `keywords` are STAC's own fields ([STAC 1.1.0 Collection](https://github.com/radiantearth/stac-spec/blob/v1.1.0/collection-spec/collection-spec.md)). A QGIS project gives them from QGIS's metadata, the Metadata tabs of Layer Properties and Project Properties:

| Field | From a QGIS project |
|---|---|
| `license` | The layer's first licence that is not blank, under Metadata ▸ Access ▸ Licenses; a project has no licence of its own. An identifier in the [SPDX License List](https://spdx.org/licenses/) 3.29.0, in any case, is written as the list spells it, such as `CC-BY-4.0`. A web address, http or https, is written as `other` with a `rel: "license"` link to it. Any other text is written as `other` with no link, and the text as `quac:license_text`. No licence is written as `other` with no link. `proprietary` is never written. |
| `keywords` | The layer's keywords, from every vocabulary, without repeats; where the layer has none, the project's. |
| `providers` | The project's author as a `producer`, where the project asks for it to be named, the one the top-level Catalog lists as its own (§ The project's author and abstract); the layer's attribution as a `licensor`, with its link as `url`; then each contact that has a name or an organisation, the layer's own where it has any and the project's where it has none, named by its organisation, or else its name. A contact whose Role is `distributor`, in any case, is a `host`, with its email as `email`; any other is a `producer`, with its email as a `mailto:` `url`. A producer whose name an earlier producer has, trimmed and in any case, is listed once, as the earlier one, with the fields only the later one has, so an author and a contact of the same organisation are one producer. |

An ArcGIS item's licence is read the same way. So is a WFS service's `AccessConstraints`, which WFS gives for the whole service, so every feature type's Collection takes it; `AccessConstraints` that is blank or `none`, in any case, gives no licence.

Keywords and contacts are each taken from the layer where it has any, separately: a layer with keywords of its own and no contacts takes the project's contacts. The QUAC plugin for QGIS writes one `host`, the first, listed last, and makes any later one a `producer`, as Portolan asks (PORTO-CORE-047). Where no producer has the host's name, trimmed and in any case, Portolan takes the Collection as a mirror (its core.md § Source Provenance), and the plugin adds a `via` link with the type `text/html` to the first web page among the layer's Metadata ▸ Links, or else the project's: a link whose MIME type is `text/html`, or that has no MIME type and whose Format is `HTML` or `text/html`, at an http or https address. It also gives each Catalog and Collection it writes `updated`, the time it was written, which a document that says what it said before keeps.

A QGIS Server catalogue (`generateServerStacCatalogue`) describes a layer as QGIS Server's WMS and WFS GetCapabilities do, from Layer Properties ▸ QGIS Server rather than the Metadata tab: its `description` is the Abstract there, and its `keywords` the Keyword list there, each value split at commas, trimmed and kept once, with none where the layer has none, whatever the project's. GetCapabilities gives a layer no licence, so `license` is `other`, with no link and no `quac:license_text`. The top-level Catalog's `description` is the Abstract under Project Properties ▸ QGIS Server ▸ Service capabilities, which GetCapabilities gives whether or not that box is ticked. Where QGIS Server has no abstract, the Catalog or Collection takes the description a project file's catalogue gives one with none. It carries the same `providers`. The QUAC plugin for QGIS Server serves only the fields it declares, which include `license`, `keywords` and the links but not `providers`.

The Inspections layer of [`settings.qgs`](../src/tests/fixtures/qgis/project-settings/settings.qgs), whose project has an author it does not ask to be named, four contacts, an originator of the author's organisation, a distributor with neither a name nor an organisation, and two distributors, and a link to a web page whose Format is `HTML`, as the QUAC plugin for QGIS writes it, less its other links and `updated`:

```json
"license": "other",
"links": [
  { "rel": "license", "href": "https://example.test/licences/inspections" },
  { "rel": "via", "href": "https://example.test/open-data", "type": "text/html", "title": "Council open data" }
],
"keywords": ["environment", "planning", "streets"],
"providers": [
  { "name": "Example Council", "roles": ["producer"], "url": "mailto:data@example.test" },
  { "name": "Example Mirror", "roles": ["producer"], "url": "mailto:mirror@example.test" },
  { "name": "Example Hosting", "roles": ["host"], "email": "opendata@example.test" }
]
```

## Producers and maturity

**Each field names the kinds of source that write it**, so a reader knows where to expect it:

- **QGIS project**: a `.qgs` file, or the `.qgs` inside a `.qgz`.
- **QGIS Server**: a GetProjectSettings response, with the server's WFS capabilities where they are given.
- **WFS**: a WFS service's capabilities.
- **OGC API Features**: a service's collections. This producer writes no `quac:` field.
- **ArcGIS**: an ArcGIS Online Web Map or Feature Service item, or a FeatureServer.
- **STAC**: a catalogue fetched from somewhere else, which keeps every field the source declared.
- **A folder of data files**, with no project file, and **a single data file**.
- **Hand-written**: a field no producer writes, which a catalogue's author writes by hand.
- **The QUAC plugin for QGIS**: a QGIS project as QGIS Desktop or QGIS Server opens it, with what QGIS gives about the layers' data beyond the project's text. It writes the fields the QGIS project producer writes, and the fields named here as written by it.

In this first stage the WFS, ArcGIS and OGC API Features producers take an application's parsed form of the service's description, not the service's own document. The QGIS project and QGIS Server producers take the documents themselves.

**A producer states which fields it writes**, and is measured against its own list, not against every field this page defines.

**Each field is stable or experimental.** A field is **experimental** where its meaning depends on a single application, and **stable** where it restates a setting a source declares that other applications already act on, such as QGIS, QField, Mergin Maps or an ArcGIS client. Vectoria set this reading on 2026-11-05: only one application read QUAC then, so a field read by only one application would otherwise make every field experimental. Some stable fields are marked **name under review**: their names and value shapes will be reviewed before QUAC 1.0.

## On a top-level Catalog

### The project's author and abstract: `providers` and `description`

The top-level Catalog's `providers` and `description` are STAC's own fields. `providers` is STAC's common metadata, which STAC 1.1.0's Catalog schema takes (`catalog-spec/json-schema/catalog.json` refers to `item-spec/json-schema/common.json`, which holds `provider.json`). A QGIS project gives them from **Author** and **Abstract** on the Metadata tab of Project Properties, which QGIS saves as `<projectMetadata><author>` and `<projectMetadata><abstract>`:

| Field | From a QGIS project |
|---|---|
| `providers` | The author, trimmed, as the one provider, a `producer`: the project's own. Absent where the author is blank, or where the project does not ask for it to be named. |
| `description` | The abstract, trimmed. Where it is blank, the Catalog takes the placeholder `STAC catalogue generated from QGIS project "<title>".`, with the project's title, or `STAC catalogue generated from a QGIS project.` where the project has no title, since STAC requires a description. |

A project asks for its author to be named with **Name the project's author as the producer of its layers**, a tick box on the QUAC page of Project Properties, which the QUAC plugin for QGIS adds and saves as `<properties><quac><catalogue><publish_author>`; QGIS 3.44 saves it ticked as `<publish_author type="int">1</publish_author>`. It is read as QGIS reads a project's true-or-false entry (`QgsProject::readBoolEntry`): saved with the type `int` or `uint`, it is true where its text is a whole number other than 0; with the type `double`, a number other than 0; with any other type, such as `bool`, text other than empty, `0` or `false` in any case. Absent, or false, the author is written nowhere, neither here nor on any Collection. QGIS fills in a blank author with the name of the computer's user account when it creates a project and when it saves one (`QgsProject::clear` and `QgsProject::writeProjectFile`, `src/core/project/qgsproject.cpp`, `qgis/QGIS@release-3_44`, read 2026-12-04), so the project file cannot tell an author someone typed from one QGIS filled in.

A reader takes the name of the first `producer` among the top-level Catalog's `providers` as the project's author, and the `description` as the project's abstract where it is not one of those two placeholders, such as for QGIS's `@project_author` and `@project_abstract`. Each Collection lists the author among its `providers` too, where the project asks for it to be named (§ Licence, providers and keywords), and a contact of the same name is merged into it. The QUAC plugin for QGIS Server serves the `description` and not `providers`, as it serves no Collection's `providers`.

Written by: QGIS project. Stable. Example: `"description": "The street trees the council looks after."`, `"providers": [{ "name": "Example Council", "roles": ["producer"] }]`.

### `quac:active_collection`

The id of the Collection whose layer the source opens as the active layer. Written from **Initial active layer** on the QField tab of a QGIS project's Project Properties, which the QFieldSync plugin adds and saves as `<properties><qfieldsync><initialActiveLayer>`, a layer id. QFieldSync writes the key on every OK but blank until an author picks a layer, so a saved id is a choice. The id is that of the Collection made from the layer: the first sibling's, for a layer QGIS split by shape. Present only where the Catalog holds that Collection.

Written by: QGIS project. Stable. Example: `"trees"`.

### `quac:initial_view`

The area the source's author saved the map showing, as a WGS84 box `[west, south, east, north]`. It is separate from the Catalog's `extent`, which says what the data covers: this is where the author chose to look.

From a QGIS project, the canvas extent `<mapcanvas><extent>`, which is in the canvas's own CRS (`<mapcanvas><destinationsrs>`, else the project CRS) and is converted to WGS84, held to ±180 longitude and to the latitudes Web Mercator can show. From an ArcGIS Web Map, `initialState.viewpoint.targetGeometry`, converted from the `EPSG:` code its spatial reference gives. Absent where the source saved no view, saved one with no CRS or a CRS that cannot be converted, or saved a viewpoint with no box, such as a scale alone.

Written by: QGIS project, ArcGIS (Web Map). Stable, name under review. Example: `[144.9, -37.9, 145.0, -37.8]`.

### `quac:print_layouts`

The source's print layouts, in the order the project holds them, each an object with the layout's `name` and its `template`: the layout's `<Layout>` element as XML text. That element is what QGIS saves as a layout template (`.qpt`), since `QgsLayout::saveAsTemplate` writes the same element as the file's only element (`src/core/layout/qgslayout.cpp`, `qgis/QGIS@master`, read 2026-11-25). So a reader can load a template into QGIS, or read the layout's pages and items from it.

Written from a QGIS project's `<qgis><Layouts>`. A layout whose name the project lists under **Exclude layouts** (Project Properties → QGIS Server → WMS capabilities), saved as `WMSRestrictedComposers`, is not written, as its excluded layers are not. Reports are not written. Absent where the project has no print layout.

**A template holds no data source and no absolute path.** QGIS writes a layer's data source and provider into a layout, on a map item's `<Layer>` and as an atlas's `coverageLayerSource`, and a source can hold a file path or a password. So the attributes named `source` or `provider`, and those whose names end in `Source` or `Provider`, are left out; a layer is still named by its id and name. An attribute whose value is a path on the computer that saved the project, from the root of a disk or a home folder (`~/`), a drive, a network share or a `file:` address, is written empty, such as a picture's `file` given from the root of the disk. A path relative to the project file is kept as the project holds it.

**The text is written by one fixed rule**, so that every producer writes the same text for the same project: attributes in the order the project holds them; an element with no children closed as `<name/>`; text that is only white space, comments and processing instructions left out; `&`, `<` and `>` escaped everywhere, and `"`, tab, line feed and carriage return escaped in attribute values too.

Written by: QGIS project. Experimental. Example: `[{ "name": "Park plan", "template": "<Layout name=\"Park plan\" units=\"mm\" printResolution=\"300\">…</Layout>" }]`.

### `quac:brand_color`

The colour the source names as its brand, as `#rrggbb` in lower case, for a reader to theme its screens by. From a QGIS project, the first colour labelled `Brand`, ignoring case and surrounding spaces, in **Project Properties → Colors**, which QGIS saves as the parallel lists `<Palette><Colors>` and `<Palette><Labels>`. The colour is read as QGIS reads a project colour (`QgsProjectColorScheme::fetchColors` and `QgsColorUtils::colorFromString`, `src/core/qgscolorscheme.cpp` and `src/core/qgscolorutils.cpp`, `qgis/QGIS@master`, read 2026-11-30): the red, green and blue that QGIS writes first in every colour it saves, whatever the colour's model. Its opacity is not written. Absent where no colour is labelled `Brand`, or where QGIS would read no colour from its text, such as a colour name, which QGIS never saves itself.

Written by: QGIS project. Experimental: the label is QUAC's own. Example: `"#077a7d"`.

### The logo, as `icon` links, and `quac:theme`

The map's logo is a link from the top-level Catalog with `rel: "icon"`, the [IANA link relation](https://www.iana.org/assignments/link-relations/link-relations.xhtml) that "refers to an icon representing the link's context", with its image's media type and the title `Logo`. STAC names no relation for a logo, and asks for IANA's relations to be reused where possible (STAC 1.1.0, `commons/links.md` § "Relation Types"); a Catalog cannot carry it as an asset, since a STAC Catalog lists none (STAC 1.1.0, `best-practices.md` § "Using Relation Types"). A second `icon` link carrying `quac:theme: "dark"`, titled `Logo for a dark theme`, is the logo shown in a dark theme. A reader with no dark logo shows the first in either theme.

From a QGIS project's variables (**Project Properties → Variables**): `quac_logo` names the logo, and `quac_logo_dark` the one for a dark theme, each by a path relative to the project file, such as `images/logo.svg`. Each must end in `.svg`, `.png`, `.jpg`, `.jpeg` or `.webp`, ignoring case. A value of any other form, such as an absolute path, an address, or a path that leaves the project's folder, writes nothing, and `quac_logo_dark` writes nothing without `quac_logo`. Each such variable is listed in `quac:logo_left_out`. Neither variable is written into `quac:variables`. From the QGIS project producer the link names the file where the project names it, as a data asset does. The QUAC plugin for QGIS copies each file into the catalogue's folder, as `logo.<extension>` and `logo-dark.<extension>` in `<project>.stac/` where it links the layers' data, or in `<project>.stac/_assets/` where it exports a copy, and links the copy, so a folder holding only the catalogue still holds the logo. A catalogue QGIS Server serves links no logo, as it names no file.

Written by: QGIS project. Experimental: the variables are QUAC's own. Example: `{ "rel": "icon", "href": "./images/logo.svg", "type": "image/svg+xml", "title": "Logo" }`, and `{ "rel": "icon", "href": "./images/logo-dark.svg", "type": "image/svg+xml", "title": "Logo for a dark theme", "quac:theme": "dark" }`.

### `quac:left_out`

The source's layers the catalogue leaves out, in the source's order, so a reader can name them and say why they are missing. Each is an object: `id`, the id the layer's Collection would have had (§ Collection ids); `title`, the layer's name; and `reason`, why it was left out:

| `reason` | The layer was left out because |
|---|---|
| `outside_folder` | its data file is outside the folder the catalogue was written to |
| `not_a_file` | its data is not in a file or at a web address, such as a table in a database |
| `holds_credentials` | its web address or data source holds a user name, a password or an `authcfg` |
| `not_opened` | QGIS could not open its data |
| `not_copied` | an export did not copy its data |
| `copy_failed` | an export tried to copy its data and failed |

Absent where nothing was left out. A layer the source leaves out of its WMS under **Exclude layers** is never listed, since its author kept it out of what the project publishes (§ The document). The QGIS project producer writes no `quac:left_out`: it leaves no layer out, and a layer whose data it cannot address, such as a table in a database, is a Collection with no data asset.

Written by: the QUAC plugin for QGIS. Experimental. Example: `[{ "id": "assets_2", "title": "Assets", "reason": "not_a_file" }]`.

### `quac:logo_left_out`

The logo variables the source sets that write no `icon` link, so a reader can tell its user why no logo shows. A list of `{ variable, reason }`, the logo's before the dark logo's: `variable` is `quac_logo` or `quac_logo_dark`, the variable's name. Its value is never written, since it can be a path on the author's computer. `reason` is why it writes no link:

| `reason` | The variable writes no link because |
|---|---|
| `not_an_image` | its value does not end in `.svg`, `.png`, `.jpg`, `.jpeg` or `.webp` |
| `not_relative` | its value is an absolute path, a drive, a home folder or an address |
| `outside_folder` | its value's `..` leaves the project's folder |
| `not_read` | the logo's file could not be read |
| `no_logo` | it is `quac_logo_dark`, and no logo is linked beside it |

A variable is checked against the first three in that order. Absent where every logo variable set writes its link, and where neither is set; a blank variable is not set. `not_read` is written only by the QUAC plugin for QGIS, which copies each logo, and with it a dark logo left without its logo is `no_logo`. A catalogue QGIS Server serves writes none, as it links no logo.

Written by: QGIS project, the QUAC plugin for QGIS. Experimental: the variables are QUAC's own. Example: `[{ "variable": "quac_logo_dark", "reason": "not_an_image" }]`.

### `quac:variables`

The source's variables whose names start with `quac_`, as an object holding each variable's value as text under its name, in the source's order. A reader can then fill an expression that reads one, such as `[% @quac_site_name %]` in a map tip, from the catalogue alone.

From a QGIS project's variables (**Project Properties → Variables**), which QGIS saves as the parallel lists `<properties><Variables><variableNames>` and `<variableValues>`. Only a variable whose name starts with `quac_`, in lower case, is written: an author publishes a variable by giving it such a name, and every other variable is left out, whatever it holds. `quac_logo` and `quac_logo_dark` are left out too, as they write the logo's `icon` links (§ The logo, as `icon` links, and `quac:theme`) and their values can be a path on the author's computer. A value is written as the project holds it, a blank one included. Global variables, which QGIS does not save in the project, are not written. Absent where the project sets no such variable. Vectoria's decision (2026-12-08): a catalogue QGIS Server serves carries it too, with the same variables left out, the QUAC plugin for QGIS Server included. A layer's own `quac_` variables are written on its Collection (§ `quac:variables` on a Collection).

Written by: QGIS project. Experimental: the variables' names are QUAC's own. Example: `{ "quac_site_name": "Riverside Park", "quac_survey_season": "Spring 2026" }`.

### `quac:wfs_endpoint`, `quac:wfs_version` and `quac:wfs_output_formats`

On a Catalog made from a WFS service: the service's address with no query, the WFS version it answered in, and the formats it can send features in.

Written by: WFS. Stable. Examples: `"https://example.com/wfs"`, `"2.0.0"`, `["application/gml+xml; version=3.2", "application/json"]`.

### `quac:arcgis_item_id`

The id of the ArcGIS Online Web Map or Feature Service item the catalogue was made from. Absent for a FeatureServer that reports no item.

Written by: ArcGIS. Stable. Example: `"0123456789abcdef0123456789abcdef"`.

## On a group Catalog

### `quac:mutually_exclusive`

The group shows only one of its children at a time: a QGIS mutually exclusive group. Written only as `true`, from a layer-tree group's `mutually-exclusive="1"` in a project or `mutuallyExclusive="1"` in GetProjectSettings.

Written by: QGIS project, QGIS Server. Stable. Example: `true`.

### `quac:visibility_checked`

Whether the group opens switched on.

Written by: hand-written only. Experimental. Example: `true`.

## On a Collection

### Shared layer defaults

These restate settings most layer sources have, and every producer that has the setting writes the same field.

#### `quac:license_text`

The licence the source gives, as text, trimmed, where it is neither an SPDX identifier nor a web address: `license` is then `other`, with no `rel: "license"` link (§ Licence, providers and keywords). A reader shows it where it would show the licence. Text that starts as an address does, such as `https://` or `ftp://`, is never written, as it may hold a user name and password. Absent where `license` is an SPDX identifier, where a link gives the licence, and where the source gives none.

Written by: QGIS project, ArcGIS, WFS. Experimental. Example: `"Free to reuse with credit."`.

#### `quac:display_field`

The field whose value names each feature. From a QGIS layer's Display Name where it names a single field, QGIS Server's display field, or an ArcGIS service layer's `displayField` where it matches a declared field. Absent, blank or not a declared field: absent.

Written by: QGIS project, QGIS Server, ArcGIS. Stable, name under review. Example: `"species"`.

#### `quac:display_expression`

The QGIS expression whose value names each feature, where the source's display name is an expression other than a single field. From a QGIS layer's Display Name, in Layer Properties › Display, as the project saves it in `<previewExpression>`. A reader works it out for a feature as QGIS does, and where it cannot read the expression it names features as it would with no display name. A producer writes the expression as the source holds it and checks none of it. A Collection has `quac:display_field` or `quac:display_expression`, never both. A catalogue that leaves out a field a server hides leaves out an expression that uses one.

Written by: QGIS project. Experimental. Example: `"\"tree_id\" || ' ' || \"species\""`.

#### `quac:map_tip`

The template of the card an application shows for a feature on the map: HTML holding QGIS expressions between `[%` and `%]`. A reader fills it in for a feature as QGIS does (`QgsExpression::replaceExpressionText`, `src/core/expression/qgsexpression.cpp`, `qgis/QGIS@master`, read 2026-11-30): each expression is replaced by its value for the feature as text, unescaped, and a NULL by nothing. A producer writes the template as the source holds it, unfilled, and checks none of it, so an application shows only the markup it can show safely and never runs a script the template holds. A catalogue that leaves out a field a server hides leaves out a map tip with an expression that uses one; the field's name in the text around the expressions does not count. Absent, the application shows its own card.

From a QGIS vector layer's **HTML Map Tip** with **Enable Map Tips** ticked, in Layer Properties › Display. QGIS saves it as `<mapTip enabled="1">` on the layer, and reads a `<mapTip>` with no `enabled` as ticked (`QgsVectorLayer::readSymbology`, `src/core/vector/qgsvectorlayer.cpp`, same revision). A blank template writes nothing. It is the map tip of the layer's current style: a named style saved with the Map Tips category holds its own, which is not read.

Written by: QGIS project. Experimental. Example: `"<h3>[% \"species\" %]</h3><p>Planted [% format_date(\"planted\", 'd MMM yyyy') %]</p>"`.

#### `quac:actions`

The layer's Open URL actions, in the source's order: a list of `{ id?, name, address, short_name?, icon?, scopes?, editable_only? }`. `name` is the name the source shows for the action. `address` is what it opens for a feature: text holding QGIS expressions between `[%` and `%]`, which a reader fills in for the feature as it fills `quac:map_tip`, each expression replaced by its value as text and a NULL by nothing. A producer writes the address as the source holds it, unfilled, and checks none of it, so an address that holds a key or a password publishes it. The filled address is whatever the feature's values make it, so a reader decides what it opens: it should open only an `http` or `https` address, and never run one as a command or open a file from it. Absent, the layer has no such action.

From a QGIS vector layer's **Actions**, in Layer Properties, those whose type is **Open URL**. QGIS saves each as an `<actionsetting>` under the layer's `<attributeactions>`, with its type as a number in `type`, 5 for Open URL (`Qgis::AttributeActionType`, `src/core/qgis.h`), its description in `name` and its text in `action` (`QgsAction::writeXml`, `src/core/actions/qgsaction.cpp`), and fills the text with `QgsExpression::replaceExpressionText` before it opens the result (`QgsAction::run`, same file); `qgis/QGIS@ff89049`, read 2026-12-04. An action of any other type, such as Generic, Python or the two that submit a form, is left out: it runs a program or code on the computer, or sends data. So is one with a blank name or a blank address. **Capture output**, the notification message and the default action are not read. A catalogue that leaves out a field a server hides leaves out an action whose address uses one, all its members with it.

The other members, from the same `<actionsetting>` (`QgsAction::writeXml` and `QgsAction::readXml`, `src/core/actions/qgsaction.cpp`, `qgis/QGIS@release-3_44`, read 2026-12-04), let a reader place the action as QGIS does, or show it its own way:

| Member | What it is |
|---|---|
| `id` | The action's id (`<actionsetting id>`), a UUID in braces, as written, which an action button in `quac:form_items` names the action by. Absent where blank, and in a catalogue written before this member. |
| `short_name` | The action's **Short Name** (`shortTitle`), as written, which QGIS shows in place of the name where space is short. Absent where blank. |
| `icon` | The action's **Icon** (`icon`), as written. QGIS saves what it is given, unresolved, and draws it with `QIcon`: a built-in resource such as `:/images/themes/default/mActionOpen.svg`, a web address, or a path. A path on the computer that saved the project, from the root of a disk or a home folder (`~/`), a drive, a network share or a `file:` address, is not written, by the rule `quac:print_layouts` follows; the dialog's **…** button always gives one. A relative path is written as the project holds it; QGIS opens it from its own working folder, not the project's. In QGIS 3.44.14 a web address draws no icon. Absent where blank. |
| `scopes` | The ids of the **Action Scopes** ticked, each an `<actionScope id>`, in the order saved, which is no order QGIS shows. QGIS registers `Canvas` (the action tool on the map), `Field` (a field, as in the attribute table), `Feature` (a feature's form or row), `Layer` (the layer, as on top of the attribute table) and `Form` (a form's action button) (`QgsActionScopeRegistry`, `src/core/actions/qgsactionscoperegistry.cpp`, same revision); a QGIS plugin can register others. An action saved with none ticked is read by QGIS as `Canvas`, `Field` and `Feature`, as `QgsAction::readXml` reads one with no `<actionScope>`, so that is what is written. Absent in a catalogue written before this member: the catalogue does not say. |
| `editable_only` | Written only as `true`: the action is enabled only while the layer is being edited, QGIS's **Enable only when editable** (`isEnabledOnlyWhenEditable`, any whole number but 0). |

Written by: QGIS project. Experimental. Example: `[{ "name": "Open drawing", "address": "[% 'https://files.example.test/drawings/' || \"drawing_ref\" || '.pdf' %]", "short_name": "Drawing", "scopes": ["Canvas", "Feature"] }]`.

#### `quac:visibility_checked`

Whether the layer opens switched on. Absent means it opens on. From the tick beside a QGIS layer, from QGIS Server, or from an ArcGIS Web Map layer's visibility; a Feature Service item's layers declare none.

Written by: QGIS project, QGIS Server, ArcGIS (Web Map). Stable, name under review. Example: `true`.

#### `quac:editable`

Whether the source lets the layer's features be edited. Absent means they can be. From a QGIS layer's **Read-only** setting, reversed. QGIS Server writes it only as `false`, on a layer it publishes over WMS and not for WFS. A QGIS project's layer read from an ArcGIS FeatureServer is written `false`.

Written by: QGIS project, QGIS Server. Stable, name under review. Example: `true`.

#### `quac:identifiable`

Whether the layer's features can be identified, as QGIS's identify tool and WMS GetFeatureInfo do, and so whether the layer can be the active layer. Absent means they can be. From a QGIS layer's **Identifiable** flag, or QGIS Server's `queryable` attribute. WMS calls the same thing `queryable`. Some desktop GIS, such as MapInfo, have a related setting called selectable, which decides whether a layer's features can be selected on the map; selecting is not the same as identifying.

Written by: QGIS project, QGIS Server. Stable, name under review. Example: `true`.

#### `quac:min_scale` and `quac:max_scale`

The most zoomed-out and the most zoomed-in scale the layer shows at, as denominators: `25000` is 1:25,000. Absent means no limit on that side.

A QGIS project writes them only where the layer has scale-dependent visibility switched on (`hasScaleBasedVisibilityFlag`), since QGIS saves both attributes on every layer either way. QGIS Server publishes the same limits as WMS `MinScaleDenominator` and `MaxScaleDenominator`, named from the other end: `MinScaleDenominator` is the most zoomed-in scale, so it becomes `quac:max_scale`. An ArcGIS layer takes its service's own range, narrowed by any limit its Web Map sets, since Esri's [`FeatureLayer.minScale`](https://developers.arcgis.com/javascript/latest/references/core/layers/FeatureLayer/) and `maxScale` should stay within the service's; a `0` from either is no limit.

Written by: QGIS project, QGIS Server, ArcGIS. Stable, name under review. Examples: `50000` and `500`.

#### `quac:opacity`

The opacity the layer is drawn at, from 0 to 1. Absent or `0` means full opacity, so a layer never opens invisible with nothing saying why. From QGIS's `<layerOpacity>` on every layer a project or QGIS Server describes, and an ArcGIS Web Map layer's `opacity`. Absent where the source has no author's setting, such as a Feature Service item.

Written by: QGIS project, QGIS Server, ArcGIS (Web Map). Stable, name under review. Example: `0.8`.

#### `quac:geometry_type`, in `summaries`

The layer's geometry type as QGIS names its kind of geometry, in a one-item array: `Point`, `Line` or `Polygon`, with a multi-part type counting as its single-part kind. From a QGIS layer's geometry, QGIS Server's WKB type name (so `MultiPolygonZ` is `Polygon`), or an ArcGIS layer's geometry type. A type with no equivalent, such as a geometry collection or an ArcGIS envelope, gives none. Beside it, `vector:geometry_types` lists the GeoJSON types of the layer's features. A Collection made from a QGIS project's per-shape layers over one file (see `quac:geometry_filter`) lists each layer's type, in their order, such as `["Point", "Line", "Polygon"]`, so it says every shape the file holds whether or not it filters any out; where one of those layers names no type, it lists the first layer's alone.

Written by: QGIS project, QGIS Server, ArcGIS. Stable. Example: `["Point"]`.

### Where a layer's data comes from

#### `quac:wfs_endpoint` and `quac:wfs_type_name`

The layer is read from a WFS service: the service's address with no query, and the feature type name as the service publishes it. A reader takes them as they stand instead of taking a GetFeature URL apart. Present for a QGIS project's WFS layer, a QGIS Server layer whose WFS type the capabilities confirm, a WFS service's layer, and a fetched STAC Collection whose GetFeature data asset gives both where the source declared neither. A QGIS project's WFS layer whose source signs in, through a saved login (`authcfg`) or a user name and password, gets neither.

Written by: QGIS project, QGIS Server, WFS, STAC. Stable. Examples: `"https://example.com/wfs"` and `"ns:parks"`.

#### `quac:wfs_srs_name`

The coordinate reference system a QGIS project pins for a WFS layer.

Written by: QGIS project. Stable. Example: `"EPSG:7855"`.

#### `quac:wfs_default_srs`, `quac:wfs_supported_srs` and `quac:wfs_operations`

What a WFS service's capabilities declare for the feature type: its default CRS, every CRS it lists, and which of `Query`, `Insert`, `Update` and `Delete` it supports.

Written by: WFS. Stable. Examples: `"urn:ogc:def:crs:EPSG::7855"`, `["urn:ogc:def:crs:EPSG::7855", "urn:ogc:def:crs:EPSG::4326"]`, `{"Query": true, "Insert": true, "Update": true, "Delete": false}`.

#### `quac:qgis_server_wms_name` and `quac:qgis_server_wfs_type_name`

The names QGIS Server gives the layer, so an application reading QGIS Server beside the catalogue can match its layers to the Collections. Unlike `quac:wfs_type_name`, they do not say the layer is read from WFS.

- **`quac:qgis_server_wms_name`** is the layer's WMS name, which QGIS Server lists as its `<Name>`. From a project it is worked out as QGIS Server does (`QgsWmsLayerInfos::buildWmsLayerInfos`, `qgswmslayerinfos.cpp`, `qgis/QGIS@master`, read 2026-11-03): the layer id where the project ticks **Use layer ids as names**, else the layer's **Short name**, else its name.
- **`quac:qgis_server_wfs_type_name`** is the WFS type name, for a layer the project publishes for WFS. From a project it is the short name or else the name, with each space made `_` and each `:` and em dash made `-` (`QgsMapLayerServerProperties::wfsTypeName`). From QGIS Server it is the type name the WFS capabilities confirm.

A file the project splits into a layer per shape gets neither, because QGIS Server names each of those layers separately. Two layers with the same name or short name get the same name here; QGIS's own server check reports that as an error (`QgsProjectServerValidator`).

Written by: QGIS project, QGIS Server. Stable. Example: `"trees"` for both.

#### `quac:arcgis_layer_url`, `quac:arcgis_where` and `quac:arcgis_not_shown`

A layer read from ArcGIS:

- **`quac:arcgis_layer_url`** is the address of the layer, `…/FeatureServer/{index}`, or from a QGIS project's ArcGIS layer a MapServer layer's, `…/MapServer/{index}`. Absent on a layer that `quac:arcgis_not_shown` marks.
- **`quac:arcgis_where`** is the filter on the layer, in ArcGIS's SQL: the one an ArcGIS Web Map sets, or a QGIS layer's Provider Feature Filter, which QGIS sends to the service as the query's `where`.
- **`quac:arcgis_not_shown`** says why the layer cannot be read as features: `not-queryable`, `not-a-feature-layer` or `layer-unavailable`. The Collection is still written, with no data asset, so the layer can be listed with its reason.

A QGIS project writes the first two for a layer read through QGIS's `arcgisfeatureserver` provider, with `quac:editable: false`. A source needing a sign-in or a header, or limited to a box, gets neither.

Written by: ArcGIS; the first two also by QGIS project. `quac:arcgis_not_shown` is experimental, because its values are an application's reasons for not loading a layer, not ArcGIS's; the others are stable. Examples: `"https://services.arcgis.com/example/arcgis/rest/services/Species/FeatureServer/0"`, `"status = 'native'"`, `"not-a-feature-layer"`.

#### `table:primary_key`

The names of the fields whose values identify a feature in the layer's data, its primary key, in the key's order as QGIS gives it: the Table extension's field (`stac-extensions/table` README at `v1.4.0`, read 2026-12-22). A key of more than one field lists each. Absent where the data names none, such as a GeoJSON layer, or where a field of the key is not among the columns, such as one hidden: part of a key identifies nothing.

From the primary key QGIS gives the layer (`QgsVectorLayer::primaryKeyAttributes`, `src/core/vector/qgsvectorlayer.cpp`), which QGIS Server lists in GetProjectSettings as `<PrimaryKey><PrimaryKeyAttribute>` (`qgswmsgetcapabilities.cpp`). A GeoPackage layer's key is its feature id column, such as `fid` (`QgsOgrProvider`, `src/core/providers/ogr/qgsogrprovider.cpp`); all three read at `qgis/QGIS@master` on 2026-11-25. QGIS's PostgreSQL provider asks the database for a key's columns without their order in the key (`QgsPostgresProvider::determinePrimaryKey`, `src/providers/postgres/qgspostgresprovider.cpp`, read there on 2026-12-22), so a PostgreSQL key of several fields may be listed in another order than the key's own.

Written by: QGIS Server, the QUAC plugin for QGIS. Example: `["fid"]`.

**Deprecated: `quac:primary_key`**, which earlier versions wrote for the same list, in the columns' order, before the Table extension had a field for it. No producer writes it now, and it is to be removed in a later version. A reader of older catalogues takes it where `table:primary_key` is absent.

#### `quac:layer_crs`

The coordinate system QGIS holds the layer in, which `$x`, `$y` and `$geometry` are given in, by the rule the data asset's `proj:code` follows. Only an exported catalogue writes it, where the data asset is a copy whose `proj:code` names the copy's own coordinate system: EPSG:4326 for a GeoParquet, FlatGeobuf, GeoPackage or GeoJSON copy and for a point layer's CSV, EPSG:3857 for a PMTiles copy, and a raster layer's own for its cloud-optimised GeoTIFF. A reader takes it before the data asset's `proj:code`.

Written by: the QUAC plugin for QGIS. Experimental. Example: `"EPSG:28355"`.

### Relations between layers

#### `quac:related_to`

The relations this Collection is the child side of: an array, because one set of records can hang off more than one parent. Each entry is an object:

| Key | Meaning |
|---|---|
| `id` | the relation's id within this catalogue |
| `name` | the relation's display name; absent when the source declares none |
| `parent_collection_id` | the id of the Collection holding the parent records |
| `fields` | the field pairs joining the two, in source order: an array of `{ parent, child }`, where several pairs make one composite key |
| `strength` | `composition` where the records are part of their parent, so deleting a parent deletes its records with it; absent for an association, where they are not |

`parent` and `child` rather than QGIS's `referenced` and `referencing`, because the field does not belong to one kind of source. The relation is written on the child rather than kept as a list for the whole catalogue, so it travels with the Collection. A Collection carrying it is a set of records reached through a parent feature; whether it is also a map layer is decided by `quac:private`. A related Collection can itself be a parent, so a chain has no fixed depth.

From a QGIS project's **Relations**. `strength` is the relation's **Relationship strength**, which QGIS saves as the `<relation>` element's `strength` attribute: `Composition`, or its number `1`, writes `composition`, and `Association`, any other value or none writes nothing (`QgsRelation::createFromXml` and `writeXml`, `src/core/qgsrelation.cpp`). Where it is `composition`, QGIS deletes a parent's records when the parent is deleted, and theirs in turn where their own relations are compositions (`QgsVectorLayer::deleteFeatureCascade`), and copies them when the parent is duplicated (`QgsVectorLayerUtils::duplicateFeature`). QGIS Server's WFS-T delete removes the parent only. A relation is written on its child Collection, so a catalogue that leaves out a Collection, or a person's catalogue that leaves out one they may not see, leaves its relations out with it, and `serverStacCatalogue` also drops a relation whose parent or join fields are not served: a reader following a composition reaches only Collections the catalogue holds. The catalogue the QUAC plugin serves from QGIS Server carries no `quac:related_to`.

Written by: QGIS project. Stable. Example: `[{"id": "tree_inspections", "name": "Inspections", "parent_collection_id": "trees", "fields": [{"parent": "tree_id", "child": "tree_id"}]}]`.

#### `quac:private`

The source keeps the Collection off its map and legend, such as a table that only feeds a list. Written only as `true`, from a QGIS layer's **Private** flag (`<flags><Private>1</Private></flags>`; `QgsMapLayer::writeCommonStyle`, `src/core/qgsmaplayer.cpp`, `qgis/QGIS@master`, read 2026-10-24). It takes a Collection off the map and changes nothing about its data.

Written by: QGIS project. Stable. Example: `true`.

### Editing and forms

#### `quac:locks`

The edits the source locks, as `{ add?, attributes?, geometry?, delete? }`. Each member is `true`, locked for every feature, or `{ expression }`, locked for a feature while the QGIS expression is true for it. A member is written only for an edit that is locked, and the field only where one is, so a Collection without it locks nothing. `add` is decided before a new feature has values, so an expression on it locks every new feature. The field narrows what `quac:editable` allows and never widens it.

A QGIS project fills it from two settings, and either can lock an edit; `true` from either wins over an expression from the other.

- **Project Properties → QGIS Server → WFS capabilities**, for a layer ticked **Published** only: an unticked **Insert** locks `add`, **Update** both `attributes` and `geometry`, which a WFS-T update changes together, and **Delete** `delete`. QGIS saves the ticks as lists of layer ids, `<properties><WFSLayers>` and `<WFSTLayers><Insert>`, `<Update>` and `<Delete>`. A layer the project does not publish locks nothing.
- **The QFieldSync plugin's Permissions**, on the QField tab of Layer Properties: **Disable feature addition**, **Disable attribute editing**, **Disable geometry editing** and **Disable feature deletion**, each a box with a data-defined button. QFieldSync saves each as the layer custom properties `QFieldSync/is_<edit>_locked`, `QFieldSync/is_<edit>_locked_expression_active` and `QFieldSync/<edit>_locked_expression`. Where the button is active and its expression is not blank, the expression is written as QFieldSync saved it; otherwise the box decides. A layer saved by QFieldSync before 4.15 holds the one lock `QFieldSync/is_geometry_locked`, read as `add`, `geometry` and `delete`.

A layer QGIS split by shape takes its first sibling's locks.

Written by: QGIS project. Stable. Example: `{"add": {"expression": "\"status\" = 'surveyed'"}, "delete": true}`.

#### `quac:filters`

The filters the source sets up for the layer, in its order: a list of `{ field, name? }`, where `name` is shown in place of the field's own and is left out where the source gives none. A reader keeps the first entry on a field.

From the filters the Mergin Maps plugin saves on the **Mergin Maps** tab of a QGIS project's Project Properties, the project entries `Mergin/Filtering/Enabled` and `Mergin/Filtering/Filters`. They are read only while `Enabled` is true, as the Mergin Maps app reads them. Filters of the types `Number`, `Date`, `Checkbox`, `Single select` and `Multi select` are read; a `Text` filter is not. A filter lacking a layer, a field or an SQL template is left out, and the template itself is not read. A filter goes onto the Collection made from its layer, the first sibling's for a layer QGIS split by shape; one whose layer is not in the project, or lacks its field, goes nowhere.

Written by: QGIS project. Stable. Example: `[{"field": "status", "name": "Condition"}, {"field": "species"}]`.

#### `quac:measurement`

The units the source gives `$area`, `$length` and `$perimeter` in: `{ area_unit, distance_unit }`, each the name QGIS saves. Absent means square metres and metres.

A QGIS project sets one area unit and one distance unit for all its layers (**Project Properties → General → Measurements**), so it is written on every layer's Collection: `<properties><Measurement><AreaUnits>` and `<DistanceUnits>` (`QgsProject::writeProject`, `src/core/project/qgsproject.cpp`, `qgis/QGIS@master`, read 2026-10-25), as `QgsUnitTypes::encodeUnit` names them (`src/core/qgsunittypes.cpp`, same revision). A project that saves neither writes no field, which reads as QGIS's default of `m2` and `meters` (`QgsProject::clear`); one that saves only one writes the other as that default. The project's ellipsoid is not carried.

Written by: QGIS project. Stable. Example: `{"area_unit": "ha", "distance_unit": "meters"}`.

#### `quac:form_order`

The names of the fields the source's form layout places, in the layout's order. A column not listed is left out of the form and carries `quac:in_form: false`. Absent, the form places every field.

From QGIS's **Drag and Drop Designer** (`<editorlayout>tablayout</editorlayout>` and the `<attributeEditorForm>` tree under it). QGIS saves the tree under every layer but builds the form from it only for `tablayout`, so under `generatedlayout` or `uifilelayout` the tree is not read; nor is a `tablayout` tree with no elements, where QGIS places every field itself (`QgsEditFormConfig::readXml` and `setFields`, `src/core/editform/qgseditformconfig.cpp`, `qgis/QGIS@master`, read 2026-10-24). Each `<attributeEditorField>` places the field it names; a field placed twice keeps its first place. Containers (tabs, group boxes and rows, nested to any depth) are walked through and contribute their visibility expressions, in `quac:visible_when`, and the titles the form shows, in `quac:form_section`. Text, HTML, spacer, relation and action elements are read in the same walk, into `quac:form_items`. QML elements, columns and label styles are not read.

Written by: QGIS project. Stable. Example: `["tree_id", "species", "status", "label", "heritage", "photo", "removal_reason"]`.

#### `quac:form_items`

The items the source's form layout places besides fields and containers, in the layout's order, so a reader can show them among the fields as the form does. Each is an object:

- `type`: `text`, `html`, `spacer`, `relation` or `action`.
- `after`: the field in `quac:form_order` the item follows, the last one placed before it. Absent where it comes before every field. Several items after one field keep their order in the list.
- `label`: the label the form shows for the item, beside a text and above HTML and a relation editor. Absent where it shows none, and never on a spacer or an action button.
- `section`, `section_collapsed`, `section_color` and `visible_when`: what a column in the item's place would carry as `quac:form_section`, `quac:form_section_collapsed`, `quac:form_section_color` and `quac:visible_when`, read in the same way. A reader shows the item while every `visible_when` expression is true.
- For `text`, `text`: the text, with QGIS expressions between `[%` and `%]`, as QGIS wrote it. A reader fills each expression for the feature, as QGIS does (`QgsExpression::replaceExpressionText`), or shows the text without them.
- For `html`, `html`: the HTML, with QGIS expressions in `expression.evaluate("…")`, as QGIS wrote it. A producer checks none of it, so a reader shows only the markup it can show safely and never runs a script it holds.
- For `spacer`, `line`: written only as `true`, where the spacer draws a horizontal line.
- For `relation`, a relation editor, which lists the feature's child records: `relation`, the `id` of the relation in the child Collection's `quac:related_to`; `buttons`, the editor's buttons left on, by QGIS's names, in this order: `Link`, `Unlink`, `SaveChildEdits`, `AddChildFeature`, `DuplicateChildFeature`, `DeleteChildFeature` and `ZoomToChildFeature`; `many_to_many`, for a many-to-many link, the id of the second relation, from the linking table to the far layer, as written; `show_first_feature`, written only as `false`, where the editor opens on no child record rather than the first; `allow_add_without_geometry`, written only as `true`, where a child record can be added without a geometry; `widget`, the relation widget's type where it is not QGIS's own `relation_editor`, such as one a QGIS plugin adds; `form_on_add`, written only as `hide`, where a child record added from the editor is added without its form opening, whatever the child Collection's `quac:form_on_add` says; and `link_filter`, a QGIS expression, as written, that narrows the list of records the **Link** button offers to link. `link_filter` narrows only that list, not the child records the editor shows. A catalogue QGIS Server serves leaves out a `link_filter` that names a field QGIS Server hides on the layer the **Link** button lists, the child, or for a many-to-many link the far layer, and lists it in the item's own `rules_left_out` as `{ "rule": "link_filter" }`, in the shape of a column's `quac:rules_left_out`, its text left off as there; the rest of the item stays. A reader that does not know the `widget` can show the relation as QGIS's own editor.
- For `action`, an action button: `action`, the `id` of an entry in the Collection's `quac:actions`.

From QGIS's **Drag and Drop Designer**, the **Text Widget**, **HTML Widget** and **Spacer Widget** under **Other Widgets**: `<attributeEditorTextElement>`, `<attributeEditorHtmlElement>` and `<attributeEditorSpacerElement>` in the `<attributeEditorForm>` tree, read only where `quac:form_order` is. A text's or HTML's content is the element's text (`QgsAttributeEditorTextElement::loadConfiguration` and `QgsAttributeEditorHtmlElement::loadConfiguration`, `src/core/editform/`, `qgis/QGIS@master`, read 2026-12-08), without the white space QGIS writes around the `<labelStyle>` it saves before it, which QGIS does not read back. Its `label` is its `name` where the name is not blank and its **Show label** is on (`showLabel` absent or a number other than zero); QGIS shows a text's label beside it and an HTML's above it, and no label for a spacer (`QgsAttributeForm::createWidgetFromDef`, `src/gui/qgsattributeform.cpp`, read 2026-12-08). A spacer's `line` is its **Draw horizontal line**, `drawLine` read as a number other than zero (`QgsAttributeEditorSpacerElement::loadConfiguration`). A relation editor is an `<attributeEditorRelation>`. Its `relation` is the element's `relation`; one whose `relation` is blank or `[None]`, QGIS's value for none, or names a relation the catalogue does not carry, is left out. Its label is the element's `label`, or the relation's name where that is blank, where its **Show label** is on (`createWidgetFromDef`). Its settings are read as `QgsAttributeEditorRelation::loadConfiguration` and `QgsRelationEditorWidget::setConfig` read them (`src/gui/qgsrelationeditorwidget.cpp`, read 2026-12-08): from `<editor_configuration type="Map">`, `buttons` as QGIS reads a flag (empty is every button and `0` none; otherwise names joined by `|`, each a button or `AllButtons`, or a whole number whose bits are buttons; any other value every button), `show_first_feature` and `allow_add_child_feature_with_no_geometry`, which QGIS takes as true and false where absent. Where the configuration has no `buttons`, the buttons are the element's own `buttons`, as QGIS 3.16 and 3.17 saved them, or else every button but those whose `showLinkButton`, `showUnlinkButton` or `showSaveChildEditsButton` is `0`, as QGIS 3.14 and older saved them. `many_to_many` is `nmRelationId` and `widget` is `relationWidgetTypeId`. `form_on_add` is the editor's **Force hide form on add feature**, the element's `forceSuppressFormPopup` read as a whole number other than 0 (`QgsAttributeEditorRelation::loadConfiguration`, which takes 0 where it is absent); QGIS then adds a child from this editor without its form (`QgsRelationWidgetWrapper::setForceSuppressFormPopup`, `src/gui/editorwidgets/qgsrelationwidgetwrapper.cpp`). `link_filter` is the configuration's `filter_expression`, kept as written and left out where blank, which QGIS gives only to the dialog the **Link** button opens (`QgsRelationEditorWidget::linkFeature` and `QgsAbstractRelationEditorWidget::linkFeature`, `src/gui/qgsabstractrelationeditorwidget.cpp`, read 2026-12-08). Vectoria decided on 2026-12-08 that both settings are carried.

An action button is an `<attributeEditorAction>`. QGIS finds its action by its `ActionUUID` read as a UUID, braces and case aside (`QgsAttributeEditorAction::loadConfiguration` and `action`), and so does the producer: the item names the action's `id` as `quac:actions` writes it, and is left out where `quac:actions` does not carry the action, such as a Python action. QGIS shows no label for it.

Label styles and stretch are not read. Written only where the layout places one such item.

A catalogue QGIS Server serves leaves out an item whose text's expressions, whose HTML from its first `expression.evaluate` on, or whose `visible_when` names a field QGIS Server hides (`quac:qgis_server_hidden`), a relation editor whose relation it leaves out of the child's `quac:related_to`, and an action button whose action it leaves out of `quac:actions`. An item that follows a hidden field follows the last field before it in `quac:form_order` that is not hidden, or comes before every field.

Written by: QGIS project. Stable. Example: `[{"type": "text", "label": "Tree", "section": ["Tree"], "text": "Tree [% \"tree_id\" %]"}, {"type": "spacer", "after": "photo", "section": ["Tree"], "line": true}, {"type": "relation", "after": "photo", "label": "Inspections", "relation": "tree_inspections", "buttons": ["AddChildFeature", "ZoomToChildFeature"]}]`.

#### `quac:added_message`

The message an application shows once a feature is added to the layer, in place of its own. It is text and may hold HTML markup, such as a heading, a paragraph, a list, a link or an image. A producer writes it as the source holds it and checks none of it, so an application shows only the markup it can show safely and never runs a script the message holds. Absent, the application shows its own.

From a QGIS layer variable named `quac_added_message`, set in **Layer Properties › Variables** and held in the same lists as `quac:icon`'s. A blank value writes nothing. QGIS shows no such message. A Collection made from QGIS's per-shape layers takes its first layer's.

Written by: QGIS project. Experimental: the variable is QUAC's own. Example: `"<h2>Thank you</h2><p>Your tree is on the map.</p>"`.

#### `quac:geometry_options`

What the source does to a geometry that is drawn or edited, before the feature is saved: `{ precision?, remove_duplicate_nodes?, checks?, allowed_gaps? }`. Each member is written only where it is away from the source's default. Absent, the source does none of it.

| Key | Meaning |
|---|---|
| `precision` | the size of the grid, in the layer's map units, that each vertex is snapped to; above 0 |
| `remove_duplicate_nodes` | written only as `true`: a vertex that repeats the one before it is removed |
| `checks` | the checks a geometry is to pass, in the source's order, by QGIS's ids: `QgsIsValidCheck` (**Is Valid**), and for a polygon layer `QgsGeometryGapCheck` (**Gap**), `QgsGeometryOverlapCheck` (**Overlap**) and `QgsGeometryMissingVertexCheck` (**Missing Vertex**) (`src/analysis/vector/geometry_checker/`). A reader that cannot run a check it is given saves the feature as it would without it |
| `allowed_gaps` | for the Gap check: `{ collection, buffer }`. A gap that lies inside the features of the Collection whose `id` is `collection`, each grown by `buffer` in map units, is allowed |

From the QGIS vector layer's **Digitizing** tab: **Geometry precision**, **Remove duplicate nodes**, **Geometry checks** and **Topology checks** (`src/ui/qgsvectorlayerdigitizingproperties.ui`, `qgis/QGIS@master`, read 2026-12-08). QGIS saves them as `<geometryOptions geometryPrecision removeDuplicateNodes>`, holding `<activeChecks>` and `<checkConfiguration>` (`QgsGeometryOptions::writeXml`, `src/core/qgsgeometryoptions.cpp`), under every vector layer. A layer whose precision is 0, which does not remove duplicate nodes and which ticks no check writes nothing. They are read as `QgsGeometryOptions::readXml` reads them: a precision that is not a number is 0, and only `removeDuplicateNodes="1"` removes them. A precision below 0 is not written, and a check id is written once. Setting a precision ticks **Remove duplicate nodes** in QGIS, so the two usually come together.

`allowed_gaps` is the Gap check's **Allowed Gaps** box, held in `<checkConfiguration>` as the Gap check's `allowedGapsEnabled`, `allowedGapsLayer` and `allowedGapsBuffer`. It is written only where the Gap check is ticked, the box is ticked and its layer is in the catalogue, as the Gap check allows no gap where its layer cannot be found (`QgsGeometryGapCheck::prepare`, `src/analysis/vector/geometry_checker/qgsgeometrygapcheck.cpp`). That is the only check configuration the Digitizing tab sets; any other `<checkConfiguration>` entry is not read. A catalogue QGIS Server serves names the Allowed Gaps layer by its served `id`, and leaves `allowed_gaps` out where that layer is not served.

Written by: QGIS project. Experimental. Example: `{"precision": 0.0001, "remove_duplicate_nodes": true, "checks": ["QgsIsValidCheck", "QgsGeometryGapCheck"], "allowed_gaps": {"collection": "easements_1", "buffer": 0.00001}}`.

#### `quac:variables` on a Collection

The layer's own variables whose names start with `quac_`, held the way the top-level Catalog's `quac:variables` holds the project's: an object holding each variable's value as text under its name, in the layer's order. A reader can then fill an expression that reads one, such as `[% @quac_survey_team %]` in this layer's map tip, from the catalogue alone. Where a layer variable and a project variable share a name, the layer's is the one QGIS gives the layer's expressions.

From a QGIS layer's variables (**Layer Properties → Variables**), held in the same lists as `quac:icon`'s, as QGIS reads them (`QgsExpressionContextUtils::layerScope`, `src/core/expression/qgsexpressioncontextutils.cpp`, `qgis/QGIS@master`, read 2026-12-08): each name takes the value at its place, the names past the last value are not read, and a name given twice takes its later value. Only a variable whose name starts with `quac_`, in lower case, is written: every other variable is left out, whatever it holds. The variables QUAC reads for a setting of its own are left out too, and are read as they are without this field: `quac_icon` (`quac:icon`), `quac_added_message` (`quac:added_message`), and each starting `quac_icon_`, `quac_control_` or `quac_no_data_` (a column's `quac:icon`, `quac:control` and `quac:no_data`). A value is written as the layer holds it, a blank one included. Absent where the layer sets no such variable. A Collection made from QGIS's per-shape layers takes its first layer's. Vectoria's decision (2026-12-08): a catalogue QGIS Server serves carries it too, with the same variables left out, the QUAC plugin for QGIS Server included. A layer the server does not serve, or that the person asking may not read, has no Collection, so none of its variables is served.

Written by: QGIS project. Experimental: the variables' names are QUAC's own. Example: `{ "quac_survey_team": "North crew", "quac_review_due": "2027-03-01" }`.

#### `quac:form_on_add`

Whether the source opens the layer's form once a feature is drawn: `hide` to add the feature without showing the form, filling each field with its default, or `show` to open the form every time. Absent, the source leaves it to each user's own setting, and an application does as it would without this field.

From the QGIS layer's Attributes Form tab, the list that QGIS saves as `<featformsuppress>` (`QgsEditFormConfig::writeXml`, `src/core/editform/qgseditformconfig.cpp`, `qgis/QGIS@master`, read 2026-12-08), with its values in `Qgis::AttributeFormSuppression` (`src/core/qgis.h`): **Hide Form on Add Feature**, `1`, writes `hide`, and **Show Form on Add Feature**, `2`, writes `show`. QGIS's first choice, which follows the user's own setting for new features (`0`), writes nothing, as does an absent element or any other value. A Collection made from QGIS's per-shape layers takes its first layer's.

Written by: QGIS project. Stable. Example: `"hide"`.

### How a layer is shown

#### `quac:legend_image`

An image the source shows in place of every entry of the layer's legend, as a `data:image/…;base64,` URL. From a QGIS layer's **Legend placeholder image** (*Layer Properties → Legend*, the `legendPlaceholderImage` attribute of `<maplayer>`), when QGIS embeds it in the project: **Embed File…** saves it as `base64:` and its contents, and the type is read from the bytes it opens with (PNG, JPEG, GIF, WebP or SVG). A placeholder naming a file or a web address writes nothing (`QgsDefaultVectorLayerLegend::createLayerTreeModelLegendNodes`, `src/core/qgsmaplayerlegend.cpp`, `qgis/QGIS@master`, read 2026-10-25). A Collection made from QGIS's per-shape layers takes its first layer's.

Written by: QGIS project. Stable. Example: `"data:image/png;base64,iVBORw0KGgo…"`, shortened here.

#### `quac:icon`

The `https://` address of an icon drawn before the layer's name. A reader takes the address as it stands. From a QGIS layer variable named `quac_icon`, set in **Layer Properties › Variables**, whose value is one of:

- an `https://` address, written as it stands, unless it holds a user name or password, when nothing is written;
- `prefix:name`, an icon named as Iconify names it, from one of the libraries below, such as `lucide:tree-pine`;
- a bare name, such as `tree`, read as a Tabler icon.

A name becomes the address of the icon's file in the library's npm package on jsDelivr, `https://cdn.jsdelivr.net/npm/<package>@<major>/…`, pinned to the major version below so that a new release adds icons but never renames one. Where the file sits within the package follows that package's own layout. A name is lower-case letters and digits joined by single hyphens. A value of any other form, or naming any other library, writes nothing. QGIS's own layer list shows no such icon. A Collection made from QGIS's per-shape layers takes its first layer's.

| Prefix | Library | npm package | Major version |
|---|---|---|---|
| `tabler`, or none | Tabler Icons | `@tabler/icons` | 3 |
| `lucide` | Lucide | `lucide-static` | 1 |
| `heroicons` | Heroicons | `heroicons` | 2 |
| `ph` | Phosphor | `@phosphor-icons/core` | 2 |
| `bi` | Bootstrap Icons | `bootstrap-icons` | 1 |
| `material-symbols` | Material Symbols | `@material-symbols/svg-400` | 0 |
| `maki` | Maki | `@mapbox/maki` | 8 |
| `temaki` | Temaki | `@rapideditor/temaki` | 5 |

Written by: QGIS project. Experimental: the variable is QUAC's own. Example: `"https://cdn.jsdelivr.net/npm/@tabler/icons@3/icons/outline/building-monument.svg"`, from the column entry, since the example file has none on a Collection.

#### `quac:light_style` and `quac:dark_style`

For a Collection drawn from style documents of type `application/vnd.mapbox.style+json`: the style drawn in a light theme and in a dark theme, each by its asset's `title`. Where the Collection names none, or names one it does not offer, the default style is drawn.

Written by: hand-written only. Experimental. Examples: `"Bright"`, `"Dark"`.

#### `quac:cross_origin`

For a Collection drawn from tiles: `true` to request the tiles with cross-origin access, so an exported map image can include them. A server that sends no cross-origin headers then draws nothing. Absent, the tiles are requested without it.

Written by: hand-written only. Experimental. Example: `true`.

#### `quac:max_zoom`

For a Collection drawn from tiles: the deepest tile level requested, as a whole number; past it, the last level's tiles are enlarged. Absent, there is no limit. From a QGIS XYZ layer's `zmax`.

Written by: QGIS project, hand-written. Stable. Example: `19`.

#### `quac:contrast`, `quac:brightness`, `quac:gamma` and `quac:saturation`

Colour adjustments applied to the layer as drawn, whatever it draws: an image, tiles or features. Each applies to the red, green and blue values of every pixel the layer draws, each on a scale from 0 to 1, in this order, and the result is kept between 0 and 1:

1. `quac:contrast`, from −1 to 1: each value's distance from 0.5 is multiplied by (1 + contrast)². At −1 the layer is flat mid-grey.
2. `quac:brightness`, from −1 to 1: added to each value.
3. `quac:gamma`, from 0.1 to 10: each value is raised to the power 1 ÷ gamma. Above 1 the mid-tones lighten, and black and white stay as they are.
4. `quac:saturation`, from −1 to 1: each colour's saturation is multiplied by 1 + saturation. At −1 the layer is drawn in greys.

Absent, a field leaves the layer unchanged, as `0` does, or `1` for `quac:gamma`.

QGIS has these settings in two places, both under *Layer Properties → Symbology → Layer Rendering*, and both apply them in the order above:

| QGIS setting | `quac:contrast` | `quac:brightness` | `quac:gamma` | `quac:saturation` |
|---|---|---|---|---|
| A raster layer's **Contrast**, **Brightness**, **Gamma** and **Saturation** | QGIS's value ÷ 100 | QGIS's value ÷ 255 | QGIS's value | QGIS's value ÷ 100 |
| A vector layer's **Draw effects**, with a **Colorise** effect | √(1 + QGIS's value ÷ 100) − 1, since QGIS multiplies a vector layer's contrast by 1 + value ÷ 100 rather than squaring it | QGIS's value ÷ 255 | none | QGIS's value ÷ 100 |

From `QgsBrightnessContrastFilter`, `QgsHueSaturationFilter` and `QgsRasterPipe::set` (`src/core/raster/`), and `QgsColorEffect` and `QgsImageOperation` (`src/core/effects/`), `qgis/QGIS@final-3_40_0`, read 2026-11-28. QGIS lowers saturation in HSL and raises it along a curve, so a reader drawing saturation with an adjustment of its own, such as a browser's `saturate()` filter, gives a near match rather than the same pixels.

Written by: hand-written only. Experimental. Examples: `-0.1`, `0.1`, `1.8` and `-0.2`.

## On a link

### `quac:wms_crs` and `quac:wms_version`

On a `rel: "wms"` link: the CRS and WMS version the images are requested in, which Web Map Links does not define. From a QGIS WMS layer. A QGIS Server layer's WMS link gets `EPSG:3857` where the server offers that CRS, and otherwise the first CRS it offers, and no version. The server offers the CRSs the project's **CRS restrictions** list, or where it restricts none, the project's own CRS, `EPSG:4326` and `EPSG:3857`. An absent version is for the reader to negotiate with the service.

Written by: QGIS project, QGIS Server (`quac:wms_crs` only). Stable. Examples: `"EPSG:3857"` and `"1.3.0"`.

### `quac:wmts_tile_matrix_set` and `quac:wmts_style`

On a `rel: "wmts"` link: the tile matrix set and the style identifier the tiles are requested in, which Web Map Links does not define. From a QGIS WMTS layer. The style is absent where QGIS uses the default, and a link without a tile matrix set takes the layer's first.

Written by: QGIS project. Stable. Examples: `"GoogleMapsCompatible"` and `"default"`.

## On an asset

### `quac:categorised_field`

On a style asset: the field a QGIS **Categorized** style colours features by, QGIS's `<renderer-v2 attr>`. Written only for a renderer of type `categorizedSymbol`, so a reader can learn which field a style splits by without fetching and converting the style. Absent means the source said nothing, not that the style is uncategorised: a style file beside the data and a catalogue from somewhere else both leave it out.

Written by: QGIS project. Stable. Example: `"park_type"`.

### `quac:style_overrides`

On a style asset of type `application/vnd.mapbox.style+json`: overrides to merge into the style document before it is drawn, in order. Each entry is the address of a JSON document or the document itself. An address is a URI reference, as an asset's href is: a relative one starts from the same document a relative href in that asset starts from. An override has the shape of the style document and holds only the values that differ. It merges as JSON Merge Patch ([RFC 7396](https://www.rfc-editor.org/rfc/rfc7396)), except that `layers` merges by each layer's `id`: an override layer is merged into the style layer with the same `id`, and one whose `id` the style lacks is ignored. A layer is hidden by setting `layout.visibility` to `"none"`. An override names layers by `id`, so it belongs to the style it was written for.

Written by: hand-written only. Experimental. Example: `["./overrides/bright.streets-cleanup.json"]`.

### `quac:geometry_filter`

On a data asset: the shapes of feature in the asset's file that belong to the Collection, as a list of `Point`, `LineString` and `Polygon`. A multi-part geometry counts as its single-part shape, and a feature with no geometry or a geometry collection belongs to none. Absent, the whole file does.

From a QGIS file source's `|geometrytype=` option, which QGIS writes when it splits a file holding several shapes into a layer per shape, such as `./annotations.geojson|geometrytype=Point`. No field is written where `uniqueGeometryType=yes` turns the filter off, or the option names a geometry collection or `None`. Where a project's per-shape layers over one file are written as one Collection, the field lists each of their shapes, and is absent where they are all three. It filters; `quac:geometry_type` states a shape and filters nothing.

On a style asset: the one shape whose features the style draws, for a Collection made from per-shape layers (§ Styles).

Written by: QGIS project. Stable. Example: `["Point"]`.

### `quac:feature_filter`

On a data asset: the filter that keeps some of the data's features, as `{ expression, dialect }`. `expression` is the filter as the source writes it, and `dialect` its language: `ogr_sql` for GDAL's OGR SQL `WHERE` clause, `qgis_expression` for a QGIS expression, `wfs_sql` for the `SELECT` statement a QGIS WFS layer can carry, or `ogc_filter` for OGC Filter XML. Absent, all of the data belongs to the Collection.

From a QGIS layer's **Provider Feature Filter** (Layer Properties › Source › Query Builder). QGIS's OGR provider writes it as `|subset=` at the end of the data source, and everything after that option is the filter, as `QgsOgrProviderMetadata::decodeUri` reads it. The Delimited Text provider writes it as the `subset` query item, a QGIS expression. A WFS layer carries it as the `filter` parameter, a QGIS expression or, where it is XML, an OGC Filter, or as a `SELECT` statement after `sql=`.

Written by: QGIS project. Stable. Example: `{"expression": "\"status\" = 'approved'", "dialect": "ogr_sql"}`.

### `quac:delimited_text`

On a data asset: how the asset's CSV file splits, where QGIS reads it with its Delimited Text provider: `{ delimiter, quote, escape, skip_lines, header, trim }`. `delimiter`, `quote` and `escape` are each a set of characters, any of which counts; `skip_lines` is the number of lines before the header or first row; `header` says whether the first row read holds the column names; `trim` says whether space around an unquoted cell is removed. A key left out takes QGIS's default: `,`, `"`, `"`, 0, true and false. Absent, the file is read as GDAL's CSV driver reads it with no options, which is how QGIS reads a CSV it opens with OGR.

From a `delimitedtext` provider's data source, such as `file:./types.csv?type=csv&delimiter=;`, as `QgsDelimitedTextFile::setFromUrl` reads it. A split on whitespace or a regular expression writes nothing.

Written by: QGIS project. Stable. Example: `{"delimiter": ";", "quote": "\"", "escape": "\"", "skip_lines": 0, "header": true, "trim": false}`.

### `quac:layer_name`

On a data asset that is a GeoPackage or an Excel workbook (`.xlsx`): the table, or the sheet, the Collection reads, such as `sites`. Absent, a GeoPackage holding one table is read whole, and a workbook's first sheet is read. From a QGIS file source's `|layername=` option, for these two formats only, since QGIS writes the option for a single-layer GeoJSON file too; and for each table of a GeoPackage read with no project.

A sheet does not say whether its first row holds the column names. QGIS takes GDAL's answer: the first row holds them where every cell of it is text and the second row has a value that is not, or where the source has the option `|option:HEADERS=FORCE` (`OGRXLSXDataSource::DetectHeaderLine`, `ogr/ogrsf_frmts/xlsx/ogrxlsxdatasource.cpp`, `OSGeo/gdal@v3.13.3`). Otherwise the fields are `Field1`, `Field2` and so on, and the first row is a record. The Collection's `table:columns` gives the names QGIS had when the project was saved, so a reader compares them with the first row: where they hold its texts, that row holds the names. In runs of QGIS 3.44.14 with GDAL 3.13.3, `HEADERS=FORCE` changed the first sheet of a workbook only.

Written by: QGIS project, a single data file. Stable. Example: `"parks"`.

## On a `table:columns` entry

These describe one field of the layer, and what a form may do with it. Each is read from the layer's own settings in a QGIS project, never a saved alternate style's. The settings are independent of each other. QGIS Server's GetProjectSettings publishes none of them. QGIS sources for this section are `qgis/QGIS@master`, read 2026-10-22 to 2026-10-26 as each entry says.

### `quac:editable`

Written only as `false`: the field is shown but no one can change it. From a field's unticked **Editable** box (`<editable><field editable="0">`), a **UUID Generator** widget, or a virtual field (`quac:computed`).

Written by: QGIS project. Stable. Example: `false`.

### `quac:default`

A value the field is filled with: `{ kind, value?, format?, expression?, on_update }`.

| `kind` | Filled with | Other members |
|---|---|---|
| `now` | the moment of the create or save: a date for a date field, a UTC date and time for a field holding times | none |
| `uuid` | a new random identifier | `format`: `with_braces` (`{6f1e…}`), `without_braces` (`6f1e…`, with its hyphens) or `id128` (32 hex digits); omitted or unrecognised reads as `with_braces` |
| `fixed` | `value`: a string, a number, a boolean or `null` | `value`, without which the default is left out |
| `expression` | the value of `expression`, a QGIS expression over the record's other values and any expression variables, such as `@cloud_useremail` | `expression`, without which the default is left out |

`on_update` set means every save that adds or changes the feature fills the field again, over whatever it held; unset, only a blank field of a new feature is filled, as its form opens.

A variable is worked out by the reader as the record is created or saved, as the field app that sets it would: QField and Mergin Maps set `@position_` variables from the device's position and name the signed-in person in `@cloud_useremail` and `@mm_user_email`. A variable the reader has no value for is NULL, as QGIS gives NULL for a variable it does not know. `x()`, `y()` and `z()` are read with a variable as their point, as in `x(@position_coordinate)`, or with the record's shape: `$geometry`, or `transform($geometry, from, to)` where each coordinate system is a code written as text, `@layer_crs` or `layer_property(@layer, 'crs')`. `start_point()` or `end_point()` around the `$geometry` or the `transform()` reads the first or last point of a line, as in `x(end_point($geometry))`. `$x` and `$y` are read too. A shape's coordinates are worked out in the coordinate system of the layer's data asset (`proj:code`), as QGIS works them out in the layer's.

An expression can read one feature of another layer by a key, written `attribute(get_feature('layer', 'field', value), 'attribute')`: of the first feature of the named layer whose `field` equals `value`, the value of `attribute`. The layer is named by its name or its QGIS id, the layer and both field names are text written into the expression, and `value` is worked out from the record's own fields. QGIS takes the first feature the layer gives that matches, and none where the layer or the field is not found (`fcnGetFeature`, `src/core/expression/qgsexpressionfunction.cpp`); where it finds none, `attribute()` of that no feature is NULL, with no error (`fcnAttribute`, same file, and `QgsExpressionUtils::getFeature`, `src/core/expression/qgsexpressionutils.h`; `qgis/QGIS@ff89049`; and a run of QGIS 3.44.14, which gave NULL with no parser or evaluation error for a key that matches nothing and for a layer that does not exist, and true for `coalesce(attribute(get_feature(…), 'a'), 0) <= 5` and for `attribute(get_feature(…), 'name') IS NULL OR 1 = 2`). A default then fills nothing, and a constraint that compares the NULL is not met; an expression that allows for no match, as those two do, is met. Experimental: a producer keeps such an expression, here or in `quac:constraints`, only where its caller says the catalogue's reader can answer the lookup (`parseQgsXml`'s `keyLookups`), and otherwise lists it in `quac:rules_left_out`. A catalogue for QGIS Server lists it there too where the layer it names is not served, or hides either field.

An expression can also count the features of another layer that hold a key, or join, or take the lowest or highest of, their values: `aggregate(layer:='Parcel links', aggregate:='count', expression:="parcel_pfi", filter:="property_pfi" = attribute(@parent, 'property_pfi'))`. The filter is one field of the other layer, `=` and `attribute(@parent, 'field')`, a field of the record, either side first, or two or more such pairs joined by `AND`, in any brackets; `aggregate` is `count`, `min`, `max` or `concatenate`; `expression` reads the other layer's own fields, or is a distance as below; and there is no `order_by`. The arguments are given by name or by position. Any other filter by a key is not read, such as one that also compares a field with a written-in value, one with `OR`, or one with a value worked out from the record's field, and neither is one with `$currentfeature` or `@feature`, which in the filter are the other layer's feature. A reader finds the features as QGIS does (runs of QGIS 3.34.4 on a memory layer, a GeoJSON file and a GeoPackage, with and without geometry):

- A record's field that is NULL finds no feature, even one whose own field is NULL, where `get_feature` finds one. An empty text finds an empty text.
- Two texts match where they are the same text, so `'7'` does not find `'07'`. A number and a text are compared as numbers, so 7 finds `'7'`, `'07'` and `'7.0'`, and a text that is not a number finds no number. A GeoPackage's text field is the exception: the number 7 finds only `'7'` there.
- Each of several pairs is matched by these rules, and a feature is found where every pair matches, so a NULL in any one of the record's fields finds no feature.
- Where no feature is found, `count` is 0, and `min` and `max` are NULL. `concatenate` is NULL for a lone field, and an empty text for any other expression.
- `count` counts every feature found where `expression` is a field of text or dates, those where it is NULL included, and leaves the NULL ones out where it is a field of numbers. For any other expression the first value that is not NULL decides: a number leaves the NULL ones out, and text or a date does not. Where every value is NULL, the count is 0.
- Neither layer needs a geometry.

`expression` can also be the distance from the other layer's feature to the record, for a `count`, `min` or `max`: `distance(transform($geometry, 'EPSG:7844', 'EPSG:7899'), transform(geometry(@parent), 'EPSG:4326', 'EPSG:7899'))`, either shape first. Each coordinate system is a code written as text, and both shapes are taken to the same one, written the same way. The first code in each `transform` is the system the project says that shape is in, and the second is the one the distance is measured in. A reader takes the vertices of each shape to that system from the system it holds the shape in, joins them by straight lines, and gives the shortest distance on that system's plane, in its units: metres for `EPSG:7899`, and degrees for a geographic system such as `EPSG:4326`. A reader that does not know the system cannot work the expression out. In runs of QGIS 3.34.4:

- `min` is 0 for a record inside a polygon found, and NULL where no feature is found, where the record has no geometry, or where no feature found has one. A feature with no geometry beside one that has it is passed over.
- `count` counts the features found that have a geometry, and is 0 for a record with none.
- An empty shape, such as `POINT EMPTY`, is not the same as no geometry: `min` was 0 for a record holding one, and -1 where a feature found did. A reader gives NULL for both, as for no geometry.
- `transform` with a system QGIS does not know leaves the shape as it is, with no error, so the number is not a distance in the system named.

A distance with no `transform`, `distance($geometry, geometry(@parent))`, is not read: QGIS measures the coordinates as they stand, so the expression does not say the units, and where the layers are in different systems the number means nothing.

Experimental: a producer keeps such an expression, here or in `quac:constraints`, only where its caller says the catalogue's reader can answer it (`parseQgsXml`'s `keyAggregates`, apart from `keyLookups`: `true` for a filter of one pair over the other layer's fields, and `{ severalKeys, distance }` for each further form), and otherwise lists it in `quac:rules_left_out`. A catalogue for QGIS Server lists it there too where the layer it names is not served, or hides a key field or a field `expression` reads. A reader that cannot read the expression leaves the default unfilled or the constraint unchecked.

An expression can also ask whether a feature of one layer lies within, or meets, a feature of another, each found by a key: `within(geometry(get_feature('Address points', 'pfi', "address_pfi")), geometry(get_feature('Parcels', 'parcel_pfi', "parcel_pfi")))`, or the same with `intersects`. Each `get_feature` names its layer, its key field and its value as above, and the two may name one layer. `within` asks whether the first feature lies within the second. A reader gives what QGIS gives (runs of QGIS 3.34.4 on memory layers, and on a GeoJSON file and a GeoPackage for the NULL key):

- The answer is 1 or 0. It is NULL, with no error, where either key finds no feature, where a layer or key field is not found, and where a feature found has no geometry. `NOT within(…)` is then NULL too, and `if(within(…), 'yes', 'no')` is `'no'`. A constraint that is NULL is not met.
- Each feature is the first that holds its key, so the answer is NULL where that one has no geometry, even if another with the key has one.
- A NULL key finds the first feature whose own field is NULL, and none where every feature has a value. A reader that cannot tell which feature is first, such as one that asks a server by key, may give NULL for a NULL key.
- A point on a polygon's edge, on one of its corners or on the edge of a hole is not `within` the polygon, and `intersects` it. A point in a hole does neither. A shape is `within` itself.
- An empty shape, such as `POINT EMPTY`, gives 0 for both.
- The coordinates are compared as they stand, so for two layers in different coordinate systems the answer means nothing: a point inside the polygon gave 0 for both functions, with no error.

A `transform` around either shape is not read. In the same runs it put a point inside or outside the polygon correctly, but a point on an edge became `within` the polygon once both shapes were taken from `EPSG:4326` to `EPSG:7899`, since `transform` moves only the corners. So a reader answers only where both layers are in the same coordinate system, which the expression does not say and their Collections do (`proj:code`). Where they differ, or a reader cannot tell, it treats the expression as one it cannot read.

Experimental: a producer keeps such an expression, here or in `quac:constraints`, only where its caller says the catalogue's reader can answer it (`parseQgsXml`'s `keyShapeTests`, apart from `keyLookups` and `keyAggregates`), and otherwise lists it in `quac:rules_left_out`. A catalogue for QGIS Server lists it there too where a layer it names is not served, or hides its key field.

From a field's default value expression and **Apply default value on update** (`<defaults><default expression applyOnUpdate>`). `now()`, `$now`, `to_date(now())` and `to_datetime(now())` become `now`. `uuid()` and `$uuid` become `uuid`, with `uuid()`'s `format` argument by position or by name, and a `version` other than 4 left out (`fcnUuid`, `src/core/expression/qgsexpressionfunction.cpp`). A lone literal becomes `fixed`, read as QGIS's lexer reads it (`src/core/qgsexpressionlexer.ll`): a single-quoted string with `''` or a backslash escaping a quote, a number, and `TRUE`, `FALSE` or `NULL` in any case. Another expression the producer can read becomes `expression`, as the project wrote it; one it cannot read is left out. The overwrite on update is QGIS's own rule (`QgsVectorLayer::updateDefaultValues`, `src/core/vector/qgsvectorlayer.cpp`). A **UUID Generator** widget (`<editWidget type="UuidGenerator">`) gives a `uuid` default with braces, applied on creation only, unless a default expression on the field fills it first (`QgsUuidWidgetWrapper`, `src/gui/editorwidgets/qgsuuidwidgetwrapper.cpp`).

Written by: QGIS project. Stable. Example: `{"kind": "uuid", "format": "with_braces", "on_update": false}`.

### `quac:constraints`

What a value is checked against before a save: `{ not_null?, unique?, expression? }`.

- `not_null` is `enforced` where a blank is refused and `warn` where it is saved with a warning. In a Checkbox whose `unchecked` is empty text and that has no `allow_null`, a blank is the answer unticked, so neither strength applies to it.
- `unique` is `enforced` where a value another feature holds is refused and `warn` where it is saved with a warning; a blank is never a duplicate.
- `expression` is `{ expression, description?, strength }`: a QGIS expression that must be true for the record's values, the message the source gives for it, and `enforced` or `warn`. It is left out where the expression is blank or the strength is neither. It can compare the record with a feature it names in another layer, as `quac:default` says of a read by a key: `"us_level" >= attribute(get_feature('Pits', 'pit_no', "up_pit_no"), 'floor_level')`. It can use an `aggregate` of the features a key finds, as `quac:default` says too. It can compare a field with `now()` or `$now`, the moment the reader checks the record in the reader's own time zone, as QGIS works `now()` out on the machine that checks it; a date compares as the start of its day, so `"planted" IS NULL OR "planted" <= now()` holds for today and fails for tomorrow (a run of QGIS 3.44 on a GeoJSON date field). Two readers in different time zones can disagree near midnight, so such a rule is better a `warn`. `now()` is read as a date where `readQgisExpression` reads it for a default value: as a side of a comparison, as the date an interval is added to or taken from, and in a branch of `if`, `CASE` or `coalesce` there.

From the **Constraints** group of the Attributes Form (`<constraints><constraint field constraints notnull_strength unique_strength exp_strength>` and `<constraintExpressions><constraint field exp desc>`). Bits 1, 2 and 4 of the `constraints` mask are not null, unique and expression; each strength of 1, or absent, is `enforced`, 2 is `warn`, and 0 leaves the member out (`QgsVectorLayer::readSymbology`, `src/core/vector/qgsvectorlayer.cpp`, and `QgsFieldConstraints`, `src/core/qgsfieldconstraints.h`, read 2026-10-23). A **Range** widget with `AllowNull` off, or a **Date/Time** widget with `allow_null` off, writes `not_null` as `enforced`. Both keys default to true, so an untouched widget writes nothing.

Written by: QGIS project. Stable. Example: `{"not_null": "warn", "expression": {"expression": "\"height\" < 80", "description": "Taller than any tree in the city", "strength": "warn"}}`.

### `quac:hidden`

Written only as `true`: the source's form never shows the field. From a **Hidden** widget (`<editWidget type="Hidden">`). It is the form's widget, not QGIS Server's settings that hide a field from WMS or WFS (`quac:qgis_server_hidden`).

Written by: QGIS project. Stable. Example: `true`.

### `quac:qgis_server_hidden`

The QGIS Server services that leave the field's values out: `wms`, for GetFeatureInfo and GetProjectSettings, and `wfs`, for DescribeFeatureType and GetFeature, `wms` first. An application that serves the layer's features itself leaves the field's values out of the same services, so it publishes no more than QGIS Server would. Absent where neither hides the field.

From the **WMS** and **WFS** boxes of the field's **QGIS Server** settings on the Attributes Form tab: `HideFromWms` and `HideFromWfs` in the `configurationFlags` of the field's `<fieldConfiguration><field>`, joined by `|`, and in a project saved by QGIS 3.14 or older the `<attribute>` names under `<excludeAttributesWMS>` and `<excludeAttributesWFS>`, which QGIS still reads (`QgsVectorLayer::readSymbology`, `src/core/vector/qgsvectorlayer.cpp`). QGIS Server leaves a `wfs` field out of GetFeature (`src/server/services/wfs/qgswfsgetfeature.cpp`), but a WFS Transaction's Insert still sets it, as it maps each attribute it is given onto the layer's fields without the flag (`src/server/services/wfs/qgswfstransaction.cpp`, both `qgis/QGIS@master`, read 2026-11-30). So the field says what is served, not what may be written. A catalogue QGIS Server serves has no column for such a field.

Written by: QGIS project. Stable. Example: `["wfs"]`.

### `quac:searchable`

Written only as `false`: a search of the layer's features skips the field. The field is still shown, filtered on and edited as before. From **Not searchable** in the **Configuration** column of the Fields tab (`<field configurationFlags>` holding `NotSearchable`, with any other flags joined by `|`). QGIS's search of the active layer's features skips such a field (`QgsActiveLayerFeaturesLocatorFilter`, `src/app/locator/qgsactivelayerfeatureslocatorfilter.cpp`, read 2026-11-11).

Written by: QGIS project. Stable. Example: `false`.

### `quac:reuse_last_value`

Whether a new feature is offered the value last entered in the field. `true`: it is, and a reader that lets a person turn the offer off for a field starts it on. `false`: the offer may be turned on but starts off, so a reader with no way to turn it on offers nothing. Absent: it is not offered. From the field's reuse policy on the Attributes Form tab, in either form QGIS reads: the newer `<reuseLastValuePolicy><field name reuseLastValuePolicy>`, `AllowedDefaultOn` writing `true` and `AllowedDefaultOff` writing `false`, or the older `<reuseLastValue><field name reuseLastValue="1">`, which writes `true`; the newer wins where both name a field (`QgsEditFormConfig::readXml`, `src/core/editform/qgseditformconfig.cpp`, read 2026-12-08). QGIS's own form, while it adds a feature, shows a button beside each field with either policy that turns the offer on and off, starting as the policy says (`QgsAttributeFormEditorWidget`, `src/gui/qgsattributeformeditorwidget.cpp`). A reader that only checks for `true` reads `false` as not offered.

Written by: QGIS project. Stable. Examples: `true`, `false`.

### `quac:duplicate_policy`

What the field does when a feature is duplicated: `default` takes the field's default value, and stays blank where there is none; `unset` clears it. Absent, the value is passed on to the duplicate. From the field's **Duplicate** setting (`<duplicatePolicies><policy field policy>`): `DefaultValue` as `default` and `UnsetField` as `unset` (`QgsVectorLayer::readSymbology`, read 2026-10-23).

Written by: QGIS project. Stable. Example: `"default"`.

### `quac:checkbox`

A **Checkbox** widget (`<editWidget type="CheckBox">`): `{ checked?, unchecked?, show_stored?, allow_null? }`. `checked` and `unchecked` are the values a text field holds for ticked and unticked, from `CheckedState` and `UncheckedState`, each left out where the widget sets none; a boolean field ignores both. `unchecked` is empty text, `""`, where the project saves an empty `UncheckedState` beside a `CheckedState`: a ticked box stores `checked` and an unticked one empties the field, so a blank field reads as unticked. Where the project saves both states empty, as QGIS does for a widget nobody gave states, neither is written. `show_stored` is written only as `true`, from `TextDisplayMethod` 1. `allow_null` is written only as `true`, from `AllowNullState`, where a blank is a third state. Written for every Checkbox widget, so `{}` is a plain checkbox (`QgsCheckboxConfigDlg`, `src/gui/editorwidgets/qgscheckboxconfigdlg.cpp`).

Written by: QGIS project. Stable. Example: `{"checked": "Y", "unchecked": "N", "show_stored": true, "allow_null": true}`.

### `quac:range`

A number's limits, format and control: `{ min?, max?, step?, precision?, suffix?, style? }`. `step` is the spin box's step, `precision` a whole number of decimal places and `suffix` the text after the number, each written only where the source sets it. `style` is the control the number is edited with: `spin_box` (QGIS's **Editable**), `slider` or `dial`, from the widget's `Style`, where QGIS draws a slider for `Slider`, a dial for `Dial` and a spin box for any other value or none (`QgsRangeWidgetWrapper::createWidget`, `src/gui/editorwidgets/qgsrangewidgetwrapper.cpp`, `qgis/QGIS@master`, read 2026-12-03). From a **Range** widget (`<editWidget type="Range">`), which writes `style` every time, so `{"style": "spin_box"}` is a Range widget that sets nothing else, or an ArcGIS range domain on a numeric column, which writes `min` and `max` and no `style`.

Written by: QGIS project, ArcGIS. Stable. Example: `{"min": 0, "max": 80, "step": 0.5, "precision": 1, "suffix": " m", "style": "spin_box"}`.

### `quac:date_format`

The QGIS date pattern a text field stores its dates in, as a **Date/Time** widget's `field_format` writes it. Written only where it is not ISO 8601: left out where `field_iso_format` is on or the format is `yyyy-MM-dd`. A date or date-time column ignores it.

Written by: QGIS project. Stable. Example: `"dd/MM/yyyy"`.

### `quac:display_format`

The QGIS date pattern the source shows the field's dates in, wherever it shows one: its attribute table, its identify results and its form (`QgsDateTimeFieldFormatter::representValue`, `src/core/fieldformatter/qgsdatetimefieldformatter.cpp`, and `QgsDateTimeEditWrapper::initWidget`, `src/gui/editorwidgets/qgsdatetimeeditwrapper.cpp`, `qgis/QGIS@master`, read 2026-12-08). From a **Date/Time** widget's **Display Format** (`display_format`), written whenever the widget saves one, QGIS's default patterns included: `yyyy-MM-dd` for a date, `yyyy-MM-dd HH:mm:ss` for a date and time and `HH:mm:ss` for a time. QGIS's Date/Time dialog saves the pattern it shows, so a field whose **Display Format** was left at **Default** carries the default for its type. Vectoria decided on 2026-12-08 that a reader shows a field's dates in this pattern wherever it shows them, the default included. A widget that saves no pattern writes nothing. QGIS shows a date and time in its default pattern followed by the time zone's abbreviation, such as `2026-03-05 09:30:00 (AEDT)` (`QgsDateTimeFieldFormatter::representValue`). The pattern is Qt's, as `quac:date_format`'s is.

Written by: QGIS project. Experimental. Examples: `"d MMM yyyy"`, `"yyyy-MM-dd"`.

### `quac:calendar_popup`

Written only as `false`: the source's form gives the field's date box no calendar to pick from, so a date is typed. From a **Date/Time** widget's **Calendar popup** (`calendar_popup`) left unticked; QGIS's default is a calendar (`QgsDateTimeEditWrapper::initWidget`).

Written by: QGIS project. Experimental. Example: `false`.

### `quac:color`

Written only as `true`: the field holds a colour. From a **Color** widget (`<editWidget type="Color">`), which has no settings of its own (`QgsColorWidgetFactory::configWidget`, `src/gui/editorwidgets/qgscolorwidgetfactory.cpp`, read 2026-10-25). QGIS reads the stored text with Qt's `QColor`, so a `#rrggbb` value opens in QGIS's colour button.

Written by: QGIS project. Stable. Example: `true`.

### `quac:unique_values`

The field's choices are the values the layer's features already hold in it: `{ editable? }`. Written for every **Unique Values** widget (`<editWidget type="UniqueValues">`), so `{}` takes only one of those values, as QGIS's list does. `editable` is written only as `true`, from the widget's **Editable** (`Editable`, `true` or `1` setting it): the field takes any typed value, and the values the layer holds are suggested as it is typed, without regard to case. QGIS asks the layer's data for the values, of any type, a blank among them where a feature holds none, in no set order (`QgsUniqueValuesWidgetWrapper`, `src/gui/editorwidgets/qgsuniquevaluewidgetwrapper.cpp`, `qgis/QGIS@master`, read 2026-12-08). The catalogue holds no values: a reader lists them from the layer's features.

Written by: QGIS project. Experimental. Example: `{"editable": true}`.

### `quac:visible_when`

The QGIS expressions that decide whether the form shows the field, outermost container first, each as QGIS wrote it. The field shows while all are true. Written only for a field inside a Drag and Drop Designer container whose `visibilityExpressionEnabled` is non-zero and whose expression is not blank, as `QgsAttributeEditorContainer::loadConfiguration` reads them. An expression is kept whether or not a reader can evaluate it.

Written by: QGIS project. Stable. Example: `["\"status\" <> 'Healthy'", "\"heritage\" IS NULL"]`.

### `quac:form_section`

The titles the source's form shows for the tabs and group boxes around the field, outermost first, so a reader can head each run of fields as the form does. Written only for a field a Drag and Drop Designer form places inside a container that shows a title. QGIS shows a top-level tab's name on its tab, and a group box's name as its title unless the group box's **Show label** is off (`showLabel` reads as `0`). It shows no title for a row, or for a tab inside another container (`QgsAttributeForm::init` and `createWidgetFromDef`, `src/gui/qgsattributeform.cpp`, `qgis/QGIS@master`, read 2026-12-02). A container's kind is its `type` (`Tab`, `GroupBox` or `Row`, any other value a group box); without one, its `groupBox`; without either, a tab at the top level and a group box inside another container (`QgsAttributeEditorContainer::loadConfiguration`, `src/core/editform/qgsattributeeditorcontainer.cpp`). A blank name shows no title.

Written by: QGIS project. Stable. Example: `["Site", "Access"]`.

### `quac:form_section_collapsed`

Which of the group boxes in the field's `quac:form_section` start closed when the form opens: a list of `true` and `false`, one entry per title, in the titles' order. Written only where at least one entry is `true`, so a field without it has every container around it open. A reader that lets a person open and close a section starts each one as its entry says.

From a group box's **Collapsed** in the Drag and Drop Designer (`<attributeEditorContainer collapsed="1">`), any number other than zero setting it (`QgsAttributeEditorContainer::loadConfiguration`, `src/core/editform/qgsattributeeditorcontainer.cpp`, `qgis/QGIS@master`, read 2026-12-04). QGIS closes only a group box (`createWidgetFromDef`, `src/gui/qgsattributeform.cpp`, read 2026-12-04), so a tab's entry is always `false`. A collapsed group box that shows no title has no entry, since `quac:form_section` does not list it. **Control Collapsed by Expression** (`collapsedExpression`) is not read. Vectoria marked this field stable on 2026-12-08, as QGIS acts on a group box's **Collapsed**.

Written by: QGIS project. Stable. Example: `[false, true]`.

### `quac:form_section_color`

The background colours of the tabs and group boxes in the field's `quac:form_section`: a list with one entry per title, in the titles' order, each a colour as `#rrggbb` in lower case, or `null` for a tab or group box with no colour of its own. Written only where at least one entry is a colour. A colour fills its whole tab or group box, the containers inside it included, up to one with a colour of its own. So at a `null` entry a reader shows the nearest colour before it in the list, or its own background where there is none.

From a container's **Background color** in the Drag and Drop Designer (`<attributeEditorContainer backgroundColor="#ffff99">`). QGIS writes no attribute where none is set, and does not save the colour's transparency. It reads the attribute as a `QColor` and draws the container without transparency, so a producer reads Qt's hex forms, `#rgb`, `#rrggbb`, `#aarrggbb`, `#rrrgggbbb` and `#rrrrggggbbbb`, and leaves the opacity out. Text QGIS reads no colour from gives `null`, and so does a colour name, which QGIS reads but never saves here itself (tested with QGIS 3.34.4).

A container that shows no title has no entry, since `quac:form_section` does not list it, so its colour is not written: a group box with **Show label** unticked, a container with a blank name, a row, or a tab inside another container. The entries around it stay in step with their titles.

Written by: QGIS project. Experimental. Example: `[null, "#ffff99"]`.

### `quac:in_form`

Written only as `false`: the source's form layout does not place the field. Present on every column a Drag and Drop Designer layout leaves out, beside the Collection's `quac:form_order`.

Written by: QGIS project. Stable. Example: `false`.

### `quac:show_label`

Written only as `false`: the source's form shows the field without its label, so a reader shows its value with no name beside or above it. From a placed field's **Show label** in the Drag and Drop Designer (`<attributeEditorField showLabel="0">`): QGIS reads `showLabel` as a number, a value that is not one as zero, and shows the label where it is absent (`QgsAttributeEditorElement::create`, `src/core/editform/qgsattributeeditorelement.cpp`, and `createWidgetFromDef`, `src/gui/qgsattributeform.cpp`, `qgis/QGIS@master`, read 2026-12-08). Written only for a field the layout places, beside the Collection's `quac:form_order`.

Written by: QGIS project. Stable. Example: `false`.

### `quac:editable_when`

One QGIS expression: the form locks the field while it is false. From a placed field's active data-defined **Editable** property (the **Data defined override** button beside **Editable**, `<dataDefinedFieldProperties><field name><Option … name="dataDefinedEditable">`): `type` 3 is its `expression`, `type` 2 its `field` as the field in double quotes, and `type` 1 its `val` as `true`, or `false` for empty, `0` or `false` (`QgsPropertyCollection::toVariant` and `QgsProperty::toVariant`, read 2026-10-25). QGIS registers it only for a field of the form (`QgsAttributeForm`, `src/gui/qgsattributeform.cpp`), so a field the layout does not place has none. `quac:editable: false` locks the field whatever this says.

Written by: QGIS project. Stable. Example: `"\"last_inspected\" IS NULL"`.

### `quac:icon`

The `https://` address of an icon drawn beside the field's name. From a layer variable named `quac_icon_` followed by the field's name, held in the layer's `variableNames` and `variableValues` custom properties (`QgsExpressionContextUtils::setLayerVariable`, `src/core/expression/qgsexpressioncontextutils.cpp`), including the form from before QGIS 3.20 (`src/core/qgsobjectcustomproperties.cpp`, read 2026-10-25). The value becomes an address as the Collection's `quac:icon` does. QGIS's own form shows no icon.

Written by: QGIS project. Experimental: the variable is QUAC's own. Example: `"https://cdn.jsdelivr.net/npm/@tabler/icons@3/icons/outline/building-monument.svg"`.

### `quac:control`

How the edit form draws the field's list of choices:

- `buttons` shows each choice as a button.
- `dropdown` is a list that opens.
- `suggestions` is a list that also accepts typed text. Where the choices have labels, a typed label stands for its stored value, and any other text is stored as typed. It changes nothing for a list that allows more than one value, such as a Value Relation with **Allow multiple selections** (`allow_multi`), or for a field with no list of choices.

From a layer variable named `quac_control_` followed by the field's name, held in the same lists as `quac:icon`'s, compared without regard to case or surrounding spaces; any other value writes nothing. QGIS's own form does not read the variable: a Value Map is always a combo box (`src/ui/editorwidgets/qgsvaluemapconfigdlgbase.ui`, read 2026-10-26). With `suggestions` it stays a closed one, which takes no typed text and shows a stored value outside its list in brackets (`QgsValueMapWidgetWrapper::createWidget` and `updateValues`, `src/gui/editorwidgets/qgsvaluemapwidgetwrapper.cpp`, `qgis/QGIS@master`, read 2026-12-27).

Written by: QGIS project. Experimental: the variable is QUAC's own. Example: `"buttons"`.

### `quac:no_data`

The value the data uses to mean the field holds no value, such as `-9999` in a number field or `NA` in a text field that may not be left empty. A reader treats a field holding it as empty, and a writer writes it back for a field left empty. From a layer variable named `quac_no_data_` followed by the field's name, held in the same lists as `quac:icon`'s. The value is text, written as the variable holds it without its surrounding spaces, and a blank variable writes nothing. A reader compares a field's value with it as text, and a number field's value as a number, so `-9999` is also `-9999.0`. QGIS's own form has no such setting.

Written by: QGIS project. Experimental: the variable is QUAC's own. Example: `"-9999"`.

### `quac:length` and `quac:precision`

The most characters a text field holds, or the most digits a number field holds, as the field's data defines it, such as `50` for a PostgreSQL `varchar(50)`; and the most digits after the decimal point a decimal number field holds, such as `2` for a `numeric(10,2)`. Each is a whole number above nothing, written only for those types: `quac:length` for a column whose `type` is `string`, `int`, `long` or `double`, and `quac:precision` for a `double`. Absent where the data defines none, such as for a GeoJSON field.

From the length and precision QGIS gives a field (`QgsField::length` and `QgsField::precision`), which QGIS Server writes as an attribute's `length` and `precision` in GetProjectSettings. QGIS gives 0 or -1 where the data defines none, and a length for other types too, such as 1 for a GeoPackage boolean.

On a computed column (`quac:computed`), they are the virtual field's own `length` and `precision`, which the project saves and which QGIS Server and the QGIS plugin give alike. The data defines nothing there: QGIS holds the field's value rounded to `quac:precision` places, and a text value cut to `quac:length` characters, as `quac:computed` says.

Written by: QGIS project (a virtual field), QGIS Server, the QUAC plugin for QGIS. Experimental. Examples: `50`, `2`.

### `quac:filled_by_data`

Written only as `true`: the field's data gives the field a value of its own when a new feature leaves it empty, such as the next number of a sequence or the time of the save. A reader leaves such a field empty on a new feature, so the data fills it, even where `quac:constraints` refuses a blank: a GeoPackage's feature id is both. A `quac:default` the project sets fills the field first, as QGIS fills a new feature (`QgsVectorLayerUtils::createFeatures`, `src/core/vector/qgsvectorlayerutils.cpp`).

From the default QGIS gives a field from its data source (`QgsVectorDataProvider::defaultValueClause`, `src/core/vector/qgsvectordataprovider.cpp`): any default the source states writes `true`. Its text is not written, because it is the source's own, such as an SQL expression from PostgreSQL, or a word QGIS shows in its form in the user's language, such as `Autogenerate` for a GeoPackage's feature id (`QgsOgrProvider`, `src/core/providers/ogr/qgsogrprovider.cpp`, `qgis/QGIS@master`, read 2026-11-25). QGIS Server does not report it.

Written by: the QUAC plugin for QGIS. Experimental. Example: `true`.

### `quac:label_on_top`

Written only as `true`: the form puts the field's name above its value, so the value takes the form's whole width. From **Label on top** in the field's **General** group on the Attributes Form tab (`<labelOnTop><field name labelOnTop="1">`), any non-zero number setting it, as `QgsEditFormConfig::readXml` reads it (`src/core/editform/qgseditformconfig.cpp`, read 2026-11-19). QGIS saves an entry for every field, so `0` is the common case and writes nothing.

Written by: QGIS project. Stable. Example: `true`.

### `quac:multiline`

Written only as `true`: the form gives the field a text box of several lines, so a reader shows it taller than one line even while it is empty. From **Multiline** on a **Text Edit** widget (`<editWidget type="TextEdit">` with `IsMultiline`), `true` or `1` setting it (`QgsTextEditWrapper::createWidget`, `src/gui/editorwidgets/qgstexteditwrapper.cpp`, `qgis/QGIS@master`, read 2026-12-04). The widget's **HTML** option is `quac:html`.

Written by: QGIS project. Experimental. Example: `true`.

### `quac:html`

Written only as `true`: the source's form shows the field's text as HTML and stores it as HTML, in a rich text box. From a **Text Edit** widget with both **Multiline** and **HTML** ticked (`IsMultiline` and `UseHtml`): QGIS gives a Multiline field with HTML a rich text box, which saves its content as an HTML document, and gives a field with HTML but not Multiline a one-line box of plain text, so HTML alone writes nothing (`QgsTextEditWrapper::createWidget` and `QgsTextEditWrapper::value`, `src/gui/editorwidgets/qgstexteditwrapper.cpp`, `qgis/QGIS@master`, read 2026-12-08). The value is HTML as a person or another application wrote it, so a reader removes anything in it that could run code before showing it. `quac:multiline: true` is written beside it.

Written by: QGIS project. Experimental. Example: `true`.

### `quac:title_expression` and `quac:description_expression`

QGIS expressions whose text is the field's label and its comment in the source's form for the feature it shows: a reader works each out from the feature's values and shows its text in place of the column's `title` or `description`. Where an expression gives no text, or cannot be worked out, the form keeps the `title` or `description` (`QgsAttributeForm::updateLabels`, `src/gui/qgsattributeform.cpp`, `qgis/QGIS@master`, read 2026-12-08). QGIS shows the comment where its form shows a field's comment, beside the field's label.

From the field's active data-defined **Alias** and **Comment** properties (the **Data defined override** buttons beside **Alias** and **Comment** on the Attributes Form tab, `<dataDefinedFieldProperties><field name><Option … name="dataDefinedAlias">` and `name="dataDefinedCustomComment"`), read as `quac:editable_when` reads the Editable one, except that a static property is its text in single quotes, and a blank one writes nothing. QGIS works them out for every field its form shows, whether a Drag and Drop Designer layout places it or the form is generated (`QgsAttributeForm::init` and `createWidgetFromDef`), so a column carries them whatever `quac:in_form` says. The Comment property is new in QGIS 4.2.

Written by: QGIS project. Experimental. Examples: `"if(\"last_inspected\" IS NULL, 'Condition', 'Condition at last inspection')"`, `"'Inspected ' || to_string(\"last_inspected\")"`.

### `quac:computed`

Declares that the source works the field's value out for each feature and never stores it: `{ expression? }`. A reader shows the value and never writes it: it leaves the field out of what it saves, and offers no way to change it. `expression` is the QGIS expression that works the value out, as the source wrote it; a producer checks none of it. A reader that has the layer's data from a source that already gives the value, as QGIS Server's WMS and WFS do, shows that; one that reads the stored data works the expression out for each feature as QGIS does, and shows no value where it cannot read the expression. The QGIS project producer lists an expression `readQgisExpression(expression, { geometry: true })` cannot read, given also the `keyLookups`, `keyAggregates` and `keyShapeTests` its caller says the catalogue's reader can answer, in the column's `quac:rules_left_out` as well, as a `computed` rule, so a reader knows on load which computed columns it cannot work out. `expression` is left off where the catalogue does not carry it: a catalogue that leaves out a field a server hides leaves out an expression that uses one and keeps the column. The column's `title`, `description` and `type` are read as for any column, and `quac:editable` is written as `false` beside it, so that a reader that does not know `quac:computed` does not offer to change the field.

From a QGIS vector layer's **virtual fields**, made in the Field Calculator with **Create virtual field** ticked. QGIS saves each as a `<field>` under the layer's `<expressionfields>`, with `name`, `expression`, `type`, a Qt type number such as 6 for a decimal number, and `typeName` (`QgsExpressionFieldBuffer::writeXml`, `src/core/qgsexpressionfieldbuffer.cpp`, `qgis/QGIS@ff89049`, read 2026-12-04), and lists it among the layer's fields with its alias and widget as it lists a stored field. The QGIS project producer writes the column's `type` from that number, since the layer's data holds no values for the field. A virtual field with a blank expression is left out of `quac:computed` and written as any column.

The `<field>` also saves the virtual field's `length` and `precision`, which the QGIS project producer writes as the column's `quac:length` and `quac:precision`, by the rules of those fields, as the QGIS Server and QGIS plugin producers already do from what QGIS gives. They change the value QGIS holds, not only how it shows it: QGIS passes each value it works out through `QgsField::convertCompatible` (`QgsVectorLayerFeatureIterator::addExpressionAttribute`, `src/core/vector/qgsvectorlayerfeatureiterator.cpp`; `src/core/qgsfield.cpp`; `qgis/QGIS@release-3_44`, read 2026-12-04), which rounds a decimal number to `precision` places, a half away from zero, where `precision` is above 0, and cuts text to its first `length` characters where `length` is above 0. In QGIS 3.44.14, `"a" / 3` with `a` 10 in a decimal virtual field of length 10 and precision 2 holds and shows 3.33, and QGIS's GeoJSON, CSV and GeoPackage exports write 3.33; with length 0 and precision 0 it holds 3.3333333333333335; and `'abcdef'` in a text virtual field of length 3 holds `abc`. The Field Calculator's dialog leaves a virtual decimal field's length and precision unset, and saves `length="-1" precision="0"`, so a precision of 1 or more on a virtual field comes from elsewhere, such as a plugin or a script.

Written by: QGIS project. Experimental. Example: `{ "expression": "(\"us_level\" - \"ds_level\") / $length" }`.

### `quac:values`

The values the field takes, in the source's order: a list of `{ value, label }`, where `value` is what the field stores, a string or a number, and `label` the text a form shows for it. A `value` of `""` is QGIS's blank choice, which QGIS saves as the code `{2839923C-8B7D-419E-B84B-CA2FE9B80EC7}` (`QgsValueMapFieldFormatter::NULL_VALUE`, `src/core/fieldformatter/qgsvaluemapfieldformatter.cpp`).

From a QGIS **Value Map** widget (`<editWidget type="ValueMap">`): each entry's description as `label` and its value as `value`, read from either form QGIS saves the map in, a list of one-entry maps or, in older projects, one map (`QgsValueMapFieldFormatter::representValue`, same file, read 2026-10-23). An entry with no description is left out. From an ArcGIS coded-value domain: each code as `value` and its name as `label`.

From a QGIS **Classification** widget (`<editWidget type="Classification">`, no settings of its own): the categories of the layer's active style where its renderer is **Categorized** (`<renderer-v2 type="categorizedSymbol">`), in the style's order, whatever field the style classifies by. Each category's `label` is `label`, or its value where the label is blank, and its `value` is `value`. The "all other values" category (`type="NULL"`) and a category of several values (`<val>` children) are written with `value` `""`, since QGIS stores their value as blank text; one with neither label nor value is left out (`QgsClassificationWidgetWrapper::initWidget`, `src/gui/editorwidgets/qgsclassificationwidgetwrapper.cpp`; `QgsCategorizedSymbolRenderer::create`, `src/core/symbology/qgscategorizedsymbolrenderer.cpp`, `qgis/QGIS@master`, read 2026-12-08). Where the active style is not Categorized, or lists no category, QGIS's list is empty: nothing is written, and the widget is listed in `quac:rules_left_out`.

Written by: QGIS project, ArcGIS. Stable; the Classification source is experimental. Example: `[{"value": "Healthy", "label": "Healthy"}, {"value": "Stressed", "label": "Stressed"}, {"value": "", "label": "Not recorded"}]`.

### `quac:value_relation`

The field's choices are the records of another Collection of the same catalogue: `{ collection, key, value, filter?, allow_null?, allow_multi?, order_by?, order_field?, descending?, group?, display_group_name?, description?, columns?, completer? }`.

- `collection` is that Collection's id, so a reader needs nothing from the source to follow it; `key` is its field the column stores and `value` the field shown for it.
- `filter` is the QGIS expression narrowing the list, as the project wrote it.
- `allow_null` and `allow_multi` are written only as `true`: the list offers a blank choice, and the column stores several keys.
- `order_by` is `value` where the list is ordered by its shown value and `field` where it is ordered by another field, named in `order_field`; absent, the list is ordered by its key. `descending` is written only as `true`.
- `group` is the lookup field the list is grouped by, and `display_group_name`, written only as `true` and only with `group`, shows each group's name above its entries.
- `description` is a QGIS expression over each lookup record, shown as that entry's description, as the project wrote it.
- `columns` is the number of columns a list of several choices is laid out in, written only above 1.
- `completer` is written only where the list offers a completer: `starts_with` where typed text matches the start of a shown value, and `contains` where it matches anywhere in it.

A column whose `key`, `value` or `collection` is blank is read as having no value relation. A `display_group_name` without a `group`, a `columns` that is not a whole number above 1, and a `completer` that is neither value are read as absent.

A reader that fills a column's `quac:values` from the lookup for its own use may give each entry the record's `group` and `description` beside its `label`; a catalogue's `quac:values` never carries them.

From a **Value Relation** widget (`<editWidget type="ValueRelation">`). `Layer` and `LayerName` find the lookup: the layer whose id is `Layer`, and where none has it the first layer named `LayerName`, as QGIS finds it (`QgsVectorLayerRef::resolveByIdOrNameOnly`, called from `QgsValueRelationFieldFormatter::resolveLayer`, `src/core/fieldformatter/qgsvaluerelationfieldformatter.cpp`). A widget whose lookup is in no layer of the project writes nothing. `OrderByValue` wins over `OrderByField`, which wins over the key, as `createCache` sorts. `Group` is the **Group column**, `DisplayGroupName` **Display group name**, `Description` **Description** and `NofColumns` **Number of columns** (1 to 10 in the dialog; a value below 1 reads as 1, as `QgsValueRelationWidgetWrapper::columnCount` reads it). `UseCompleter` is **Use completer**; its match is `contains` where `CompleterMatchFlags` holds `Qt::MatchContains` (1), which the dialog writes with **Only match from the beginning of the string** unticked, and `starts_with` otherwise, including a project without the key, as `QgsValueRelationWidgetWrapper` reads it (`src/gui/editorwidgets/qgsvaluerelationwidgetwrapper.cpp`). On a QGIS Server catalogue, a `group` naming a field the lookup hides, or a `description` mentioning one, is dropped and the rest of the value relation kept.

Written by: QGIS project. Stable. Example: `{"collection": "species", "key": "code", "value": "common_name", "filter": "\"in_use\" = 1", "allow_null": true, "order_by": "field", "order_field": "sort_order", "descending": true, "group": "family", "display_group_name": true, "description": "\"genus\"", "completer": "contains"}`.

### `quac:relation_reference`

The field is filled by picking one of the parent's features under a relation this Collection declares: `{ relation, allow_null?, filter?, filter_fields?, chain_filters?, order_expression?, descending?, map_identification?, show_form?, show_open_form_button?, allow_add_features?, read_only?, fetch_limit? }`.

- `relation` is the `id` of one of this Collection's `quac:related_to` entries. The picked feature's values of that relation's `parent` fields fill its `child` fields, and a reader shows each feature by the parent Collection's `quac:display_field`.
- `allow_null` is written only as `true`: the field may be left without a parent.
- `filter` is the QGIS expression narrowing the parent's features, as the project wrote it.
- `filter_fields` lists the parent's fields offered as filters, in order. A value picked for each narrows the parent's features to those holding it, together with `filter`.
- `chain_filters` is written only as `true`, and only beside `filter_fields`: each filter offers only the values found with the values picked in the filters before it.
- `order_expression` is the field name or QGIS expression the parent's features are listed by, and `descending`, written only as `true`, reverses that order.
- `map_identification` is written only as `true`: the parent can be picked by identifying it on the map.
- `show_form`, `allow_add_features` and `read_only` are written only as `true`: the parent's form shows embedded under the field, a button adds a new parent feature, and the parent shows in a read-only line rather than a list.
- `show_open_form_button` is written only as `false`: no button opens the parent's form.
- `fetch_limit` is the most parent features the list loads.

A column whose `relation` is blank, or names no relation in the Collection's `quac:related_to`, is read as having no relation reference.

From a **Relation Reference** widget (`<editWidget type="RelationReference">`). `Relation` names the relation. Where it names none, or one that does not join this field to a parent the project holds, the first relation that does is used, as QGIS falls back to the first relation referencing the field (`QgsRelationReferenceWidgetWrapper::initWidget`, `src/gui/editorwidgets/qgsrelationreferencewidgetwrapper.cpp`). A widget with no such relation writes nothing, and is listed in `quac:rules_left_out` as a `widget`. Where `AllowNULL` is not set, a blank is allowed unless a field the relation joins has a Not null constraint, as QGIS decides (`QgsRelation::referencingFieldsAllowNull`, `src/core/qgsrelation.cpp`). `FilterFields` gives `filter_fields`, and is written only where the widget's **Filters** group is on; `ChainFilters` is read only beside it, as QGIS reads it. `OrderExpression` and `OrderDescending` give `order_expression` and `descending`; `MapIdentification`, `ShowForm`, `ShowOpenFormButton`, `AllowAddFeatures` and `ReadOnly` give the members of the same names. `FetchLimitNumber` gives `fetch_limit` only where `FetchLimitActive` is on; where `FetchLimitActive` is unset, QGIS uses a setting of its own that the project does not hold, and no limit is written.

Written by: QGIS project. Stable. Example: `{"relation": "tree_inspections", "allow_null": true, "filter": "\"planted\" < 2020", "filter_fields": ["district"], "order_expression": "\"planted\"", "map_identification": true}`.

### `quac:attachment`

The column holds a path to a file rather than a value of its own: `{ viewer?, filter?, default_root?, relative_storage, naming?, max_long_side?, max_short_side?, storage?, default_root_expression?, viewer_expression?, link?, show_path?, show_button?, viewer_width?, viewer_height? }`.

| Key | Meaning |
|---|---|
| `viewer` | how the file is meant to be shown: `image`, `web`, `audio` or `video`; absent where the source names none |
| `filter` | the file types the source offers, in the source's own wording |
| `default_root` | the folder the source declares the files live in, relative to the project; a folder given as a path on the computer, such as `C:\Survey\sketches` or `/srv/photos`, a network share or an address is not written |
| `relative_storage` | what a stored path is relative to: `absolute`, `project` or `default-root`. Always written. `absolute` names a path on the author's own machine |
| `naming` | the QGIS expression a field app names a new file by, evaluated for the record. Its result is the file's path, relative as `relative_storage` says, with `{extension}` standing for the file's extension and `{filename}` for the file's own name. A reader that cannot evaluate it, or gets a blank result or one with no name before the extension, names the file its own way |
| `max_long_side` | for an image: the longest side, in pixels, a new photo is shrunk to; a photo already that small is kept as it is |
| `max_short_side` | for an image: the shortest side, in pixels, a new photo is shrunk to; a photo already that small is kept as it is. Where both are written, a reader shrinks a photo to fit both |
| `storage` | the external storage a picked file is sent to, with the stored path the address it is kept at: `{ type, url?, url_expression? }`. `type` is QGIS's id for the storage, such as `WebDAV` or `AWSS3`. `url` is the address the file is sent to, and `url_expression` the QGIS expression giving it for the record, written in its place where the source has one. Absent where the file is kept where it is picked. A reader that cannot send a file to that storage does not offer to pick one |
| `default_root_expression` | the QGIS expression giving the folder the files live in, evaluated for the record. Where written it wins over `default_root` |
| `viewer_expression` | the QGIS expression giving how the file is shown, evaluated for the record: `image`, `web`, `audio`, `video` or `nocontent`, in any case. Where written it wins over `viewer`, and a reader that cannot evaluate it uses `viewer` |
| `link` | the path is shown as a read-only link opening the file: `file_name` shows the file's name, and `full_path` the whole path. Absent, the path is shown as text |
| `show_path` | written only as `false`: the path is not shown |
| `show_button` | written only as `false`: no button opens a file picker |
| `viewer_width`, `viewer_height` | the size of the document viewer, in pixels. Absent, the reader sizes it |

From a QGIS **Attachment** widget, which QGIS registers as `ExternalResource`: its `DocumentViewer`, `FileWidgetFilter`, `DefaultRoot` and `RelativeStorage`, and the settings below, as `QgsExternalResourceConfigDlg::config` writes them and `QgsExternalResourceWidgetWrapper` reads them (`src/gui/editorwidgets/qgsexternalresourceconfigdlg.cpp` and `qgsexternalresourcewidgetwrapper.cpp`, `qgis/QGIS@master`, read 2026-12-08):

- `storage` from **Storage type** (`StorageType`) and **Store URL** (`StorageUrl`), written only where the storage type is not blank, which is QGIS's **Select Existing file**. QGIS then stores an absolute path, so `relative_storage` is `absolute`.
- `default_root_expression`, `viewer_expression` and `url_expression` from the data-defined buttons beside **Default path**, the document viewer's **Type** and **Store URL**: the active `propertyRootPath`, `documentViewerContent` and `storageUrl` properties of the widget's `PropertyCollection` (`QgsWidgetWrapper::propertyDefinitions`, `src/gui/editorwidgets/core/qgswidgetwrapper.cpp`). An expression is written as the source wrote it, and a field as its name in double quotes.
- `link` from **Use a hyperlink for document path (read-only)** (`UseLink`) and **Display the full path** (`FullUrl`).
- `show_path` from **Display Resource Path** (`FileWidget`) and `show_button` from **Display button to open file dialog** (`FileWidgetButton`), both true unless saved false.
- `viewer_width` and `viewer_height` from the document viewer's **Width** and **Height** (`DocumentViewerWidth`, `DocumentViewerHeight`), where QGIS saves 0 for Auto.

The authentication picked under **Authentication** (`StorageAuthConfigId`) is never read or written, nor is anything from an authentication configuration. Nor is a `url` or `url_expression` holding an address that may carry a credential: one with a user name or password before its host, such as `https://name:password@files.example.test/`, or one with a query string, which can hold a signature, a token or a key, such as `https://store.example.test/docs?sv=2024&sig=abc`. An expression is tested at each address it holds. A widget whose `StorageMode` picks a directory or several files writes no `quac:attachment`, as above. A catalogue QGIS Server serves leaves out `default_root_expression`, as it leaves out `default_root`, and leaves out a `viewer_expression` or `url_expression` that names a field QGIS Server hides, listing the widget in `quac:rules_left_out` as `ExternalResource`.

`naming` and the two sizes come from the project's settings for the field apps. `naming` is the expression QFieldSync sets for the field, the layer custom property `QFieldSync/attachment_naming` (or `QFieldSync/photo_naming`, from QFieldSync before 4.3), else the one the Mergin Maps plugin sets, the project entry `Mergin/PhotoNaming/<layer id>/<field name>`. The Mergin Maps app adds the file's extension to its expression's result, so that expression is written followed by `|| '.{extension}'`. `max_long_side` is QFieldSync's **Maximum image width/height**, `maximumImageWidthHeight` in the project's `qfieldsync` properties. `max_short_side` is the Mergin Maps plugin's **Photo quality**, the project entry `Mergin/PhotoQuality`: High, Medium and Low are 3000, 1500 and 1000 pixels, and Original writes none. Both sizes are written only for an image.

Written by: QGIS project. Stable. Example: `{"viewer": "image", "filter": "Images (*.jpg *.png)", "default_root": "photos", "relative_storage": "project", "naming": "'DCIM/trees_' || format_date(now(),'yyyyMMddhhmmsszzz') || '.{extension}'", "max_long_side": 2000, "max_short_side": 1500}`.

### `quac:rules_left_out`

The field's rules the catalogue leaves out, in the order the source was read, so a reader knows the column does not carry everything the source checks or fills. A list of `{ rule, text?, strength? }`:

| `rule` | Left out | `text` |
|---|---|---|
| `widget` | an edit widget the producer does not read, which may restrict the field's values or how it is entered, or a Value Relation, Relation Reference, Attachment or Classification widget it read but could not carry | the widget's type, such as `RelationReference` |
| `default` | a default value expression the producer cannot read, one that reads another layer by a key where the producer was not asked to keep those, or one that names a field a QGIS Server catalogue hides | the expression |
| `constraint` | a constraint expression the producer cannot read, one that reads another layer by a key where the producer was not asked to keep those, or one that names a field a QGIS Server catalogue hides; `strength` is `enforced` or `warn`, as in `quac:constraints` | the expression |
| `value_relation` | a Value Relation whose lookup layer has no Collection in the catalogue | none: the lookup can be a layer the source keeps out of what it publishes |
| `computed` | a computed field's expression the producer cannot read, so a reader cannot work the field's value out from it. A catalogue for a source that gives every computed field's values, as QGIS Server's WMS and WFS do, lists none | the expression |

`text` is written as the source wrote it, and left off where there is none or where it names a field a QGIS Server catalogue hides. A rule listed here is not also written in its own field: the column has no `quac:default`, constraint expression or `quac:value_relation` for it. A `computed` rule is the exception: the column keeps its `quac:computed`, with the expression where the catalogue carries it, so a reader still knows the field is worked out and never stored, and knows on load that it cannot work the value out itself. A reader that checks new features from the catalogue alone treats an enforced `constraint`, a `value_relation` or a `widget` as a rule it cannot check, and so does `validateNewFeature`. A `warn` constraint refuses nothing, a `default` changes what a field is filled with, not what it accepts, and a `computed` field is filled by no new feature.

From the QGIS project producer's reading of the Attributes Form: each widget whose `<editWidget type>` is not one it reads, or a Value Relation lacking its key or value field, or a Relation Reference with no relation joining its field to a parent the project holds, or an Attachment that picks a folder or several files, or a Classification whose active style lists no categories; each `<default expression>` and `<constraintExpressions>` entry that `readQgisExpression` cannot read; each virtual field whose expression `readQgisExpression(expression, { geometry: true })` cannot read, such as one with an aggregate, a variable or a read of another layer, unless it is a read by a key that the producer's caller says the catalogue's reader can answer (`keyLookups`, `keyAggregates`, `keyShapeTests`); and each Value Relation whose lookup is not in the project or is under **Exclude layers**. The producer's `notes` give the same widgets and expressions, apart from a virtual field's, which the catalogue still carries. The catalogue `generateServerStacCatalogue` gives for QGIS Server lists no `computed` rule, because the server gives the values. It also lists here a default, a constraint expression or a Value Relation it drops because it uses a hidden field or a layer that is not served, and, as a `widget`, a Relation Reference it drops with its relation or because its filter, a filter field or its order uses a hidden field, and an Attachment whose `viewer_expression` or `url_expression` it drops because it uses a hidden field.

Written by: QGIS project, the QUAC plugin for QGIS. Experimental. Example: `[{ "rule": "constraint", "text": "array_length(string_to_array(\"species\", ',')) < 3", "strength": "enforced" }]`.
