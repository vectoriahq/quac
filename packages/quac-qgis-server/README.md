# QUAC for QGIS Server and QGIS Desktop

The QUAC plugin for QGIS Server and QGIS Desktop, and the Python it is built on. The plugin is in the QGIS plugin repository as [QUAC](https://plugins.qgis.org/plugins/quac/).

## The plugin

`quac/` is the plugin, one plugin for both. QGIS Server starts it through `serverClassFactory` and QGIS Desktop through `classFactory` (`quac/__init__.py`), and each imports only its own part: the server never loads `desktop.py`, which needs `qgis.gui`, and QGIS Desktop never loads `service.py`.

On a QGIS Server with it installed, `SERVICE=QUAC&REQUEST=GetCatalogue&MAP=<project>` answers the open project's catalogue as one STAC document with its Collections inlined. An installed copy holds `quac_server` inside its folder. `build_plugin.py` lays it out that way, both for the plugin's zip and for the QGIS Server job. The plugin's `icon.png` is `assets/quac-mark.svg` drawn at 128 pixels square.

- It reads the project's stored text and builds the catalogue with `quac_server`, taking from QGIS what the text does not hold: each field's type, the comment its data holds, such as a PostgreSQL column comment, its length and precision, whether its data fills it when a new feature leaves it empty, and its place in the layer's primary key, and each layer's WGS84 box (`qgis_inputs.py`). A column's comment follows the spec's rule for a producer that has both the project's comment and the data's. The links name the address QGIS Server's own `QgsServerProjectUtils.wmsServiceUrl` gives.
- It describes each layer as QGIS Server's own GetCapabilities does: a layer's description is its Abstract under Layer Properties ▸ QGIS Server and its keywords are its Keyword list there, and the catalogue's description is the Abstract under Project Properties ▸ QGIS Server ▸ Service capabilities. The Metadata tabs are not read for these, and a layer's licence is `other`, as GetCapabilities gives a layer no licence. A layer or project with no such abstract gets a description naming it, such as `Layer "Trees" from the QGIS project.`
- It keeps one copy per project, server address and modification time while QGIS's access controls allow a shared copy, which is while no access-control plugin gives a cache key (`QgsAccessControl.fillCacheKey`), and builds each answer afresh otherwise. The `X-QUAC-Cache` header says `hit`, `miss` or `off`.
- On any error it answers "The catalogue could not be built for this project. The server's log has the details." and writes the cause to QGIS Server's log, under the tag `QUAC`. A server address holding a password, in the address or in its `MAP`, is refused this way, with a hint to give the project an advertised WMS address or name its database through a pg_service file. So a project stored in PostgreSQL is served when `MAP` names it by service (`postgresql:///?service=…&schema=…&project=…`), not when `MAP` carries its user name and password.
- A project saved by a newer major version of QGIS than the server runs is served, with a warning in the log naming both versions: QGIS Server 3.44 does not read the server settings a QGIS 4 project saves, so the catalogue, which follows the project as saved, can list layers and services differently from what the server publishes.

- With an access-control plugin installed, each person gets the catalogue QGIS's combined access answers allow them (`access.py`):
  - A layer they may not read is left out, and so is a group left with no layer they may read.
  - A field they may not see is left out, and so is a primary key (`table:primary_key`) holding one.
  - Each edit they may not make is locked in `quac:locks`.
  - A Value Relation whose lookup layer they may not read, or that uses a field of either layer they may not see, is left out.

  QGIS answers nothing finer than that per layer. So which fields a person sees but may not change, changing details but not moving shapes, and which features they may edit are not in the catalogue. The access plugin refuses such a save.

`quac/catalogue.py` and `quac/access.py` need no QGIS module, so `tests/test_catalogue.py` and `tests/test_access.py` check the answer, the cache, the warning and each person's catalogue anywhere.

## In QGIS Desktop

When a project is saved, the plugin writes its catalogue as STAC documents into a folder chosen in the project's settings, with each layer's data linked by a path relative to the document that links it. The folder can then be read by STAC software as it is: opened from disk, from a synced cloud folder, or from a copy on web storage. Choosing a folder inside the project's folder publishes the layers in it while the project file stays out of what is shared. It can also be written on demand, from the Project menu or by a Processing algorithm, which `qgis_process` runs from the command line.

### The settings

A QUAC page in Project Properties. It opens with the QUAC mark and a sentence on what the plugin does, with **What is STAC?** opening https://stacspec.org/. Under it, a status line says what the page's choices do and when the catalogue in the folder last changed, such as "**Writes on each save.** Last changed today at 2:05 pm.", or "**Exports when you ask.** Project ▸ Write STAC exports a copy and uploads it to parks-catalogue. Last changed 27 Nov 2026 at 2:05 am.", or "Not written yet." or "Not exported yet." where the folder holds none, with **Open folder** and **Open in STAC Browser**, which opens the catalogue in a viewer, under it (§ "Opening the catalogue in a viewer"). Where the export is a Portolan catalogue (`declares_portolan`), a line in the status panel says "✓ Portolan catalogue", with **About Portolan** opening https://portolan-sdi.org/; nothing is said where it is not. Then the settings:

- **How to publish**, in a box of its own as on QGIS's own pages, one of two ways, each with a line on when to choose it, and only the chosen way's settings shown:
  - **Export a copy of every layer**, chosen until the other is: every layer's data is copied into the catalogue's folder, read-only: a vector layer's in the **Formats** ticked, GeoParquet, FlatGeobuf, GeoPackage and GeoJSON for the data, CSV as a table for spreadsheets and PMTiles for viewing it on a web map, and a raster layer's as a cloud-optimised GeoTIFF (§ "Exporting a copy of every layer"). A save writes nothing. GeoParquet and PMTiles are ticked until another choice is made, and FlatGeobuf in GeoParquet's place where this QGIS cannot write GeoParquet, whose box is then greyed out with the tooltip "This version of QGIS can't write GeoParquet."; PMTiles's box is greyed out likewise where neither GDAL nor tippecanoe can write it. CSV's box has the tooltip "A table for spreadsheets. Point layers get X and Y columns." Any formats can be ticked, and a line under them says where they would export nothing: "Tick a format to export." with none ticked, and "No format holds the vector layers' data." with PMTiles or CSV alone. An export of a project that ticks no format is refused, and nothing is changed. The status line's last change is the root document's: `<project>.stac.json` while linking, `<project>.stac/catalog.json` while exporting.
  - **Rasters**, under **Formats** while exporting, where the project has a raster it applies to: **Imagery**, a list of **Keep every cell value**, the default, lossless WebP, and WebP at quality 90 or 75, and, for each floating-point raster, an error limit beside its range of values, blank by default (§ "Exporting a copy of every layer").
  - **Link the data where it is**: each layer's data is linked where it is, and **Write the catalogue each time the project is saved**, off until it is ticked, writes it on each save.
- **Where**, in a box of its own: **Folder**, the project's own folder until another is chosen, **Catalogue**, the root document's name and where the other documents go: "Parks.stac.json, with the other documents in Parks.stac/" while linking, "Parks.stac/catalog.json, with a folder for each layer beside it" while exporting, and **Web address**, empty until it is given, the folder's address on the web, for opening the catalogue in a viewer. Its placeholder says "Optional. Only for opening it in a viewer", and its tooltip, on the field and its label, says that writing, exporting and uploading work without it, what it is for, and that the bucket or server must allow CORS.
- While exporting, **Upload to an S3 bucket after each export**, QGIS's collapsible box with a tick box in its heading, open while it is ticked and closed otherwise (§ "Uploading an export to an S3 bucket").
- **The author tick box**, in a row of its own below the upload box: a tick box that names the author under Metadata ▸ Author in Project Properties, such as **Name the project's author, Example Council, as the producer of its layers**, off until it is ticked, with a line under it: "QGIS fills this in from your computer's account name. Change it under Project Properties ▸ Metadata ▸ Author." Ticked, the catalogue names the author as the `producer` on the top-level Catalog and on every Collection, and an export's README.md names it as the producer of the layers; unticked, the author is written nowhere. Contacts from the Metadata tab are written either way. Where the author is blank, the line says "The project has no author. Add one under Project Properties ▸ Metadata ▸ Author.", and the tick box is unticked and greyed out. The page reads the author each time it is shown. The setting is saved in the project as `catalogue/publish_author`, which QGIS writes as `<properties><quac><catalogue><publish_author type="int">1</publish_author>`, and the catalogue reads it from the project file, so every route that reads the file names the author alike.
- **Keep rules that read another layer by a key**, a tick box in a row of its own below the author tick box, off until it is ticked, with **About these rules** beside it, opening the plugin's homepage at `#rules-that-read-another-layer`, its section on these rules (no link where `metadata.txt` gives no homepage), no line under it, and the tooltip "Tick this if your app can look up a feature of another layer. QUAC then keeps the default values and constraints that need it." Ticked, the catalogue keeps a field's default or constraint that reads another layer by a key, as § "The folder rules" says. It is saved in the project as `catalogue/key_lookups`.
- **Help others reuse this data**, where the project's metadata lacks something that helps people reuse the data, whichever way the project publishes: QGIS's collapsible box, closed each time the page opens, whose heading counts the suggestions, such as "Help others reuse this data: 2 suggestions". Each suggestion says what is missing, what that leaves people using the data without, and where in QGIS to give it (`portolan_gaps`): "No contact names who made the data", or "… for" the layers with no producer, where neither the author, while the author tick box names it, nor a contact other than the first with the role distributor is one, with both ways to give one, a contact or the tick box; "No contact has the role distributor", or "… for" the layers whose own contacts have none, where a layer with contacts of its own takes them in place of the project's; that the first contact with the role distributor has no email; "No licence link for" the layers whose licence is neither an SPDX identifier nor a web address, or "any layer"; and "No source page for" the layers whose distributor is a different organisation from the author, while the author tick box names it, and the other contacts, so that the data reads as a copy, that have no web page among their Metadata ▸ Links or the project's. A suggestion names up to four layers and counts the rest. It reads the layers the catalogue holds, as QGIS has them now, and leaves out a layer left out of WMS and one QGIS could not open, unless it is a WMS layer.

#### Opening the catalogue in a viewer

A viewer is a web app, so it opens the catalogue from the web, not from the computer's disk. **Web address** is where the folder can be read on the web, such as `https://parks-catalogue.s3.amazonaws.com/catalogues/parks` for an export uploaded to the folder `catalogues/parks` of the bucket `parks-catalogue`, or the address of a folder served by a web server. The catalogue's address is the root document's name under it, and an address that already ends in that name is taken as it is. The web server or bucket must let other websites read the catalogue (CORS), or the viewer cannot open it. The plugin does not work the address out from the bucket, since a bucket's public address depends on its region, a custom domain or a CDN (`quac/viewers.py`).

Before a viewer opens, the plugin asks for the catalogue as the viewer would: a `GET` of its address with the viewer's website in an `Origin` header, such as `Origin: https://browser.moregeo.it`, through QGIS's own network settings, so its proxy and SSL settings apply, without credentials, without the cache, and giving up after 5 seconds (`quac/viewer_check.py`). While it waits, the button is off and its tooltip says it is checking; QGIS stays responsive. Where the answer says the viewer may fail, a warning on the page's own message bar, under the status line, says "STAC Browser may fail to open the catalogue." and why, with what to do and a link to § "Setting up the bucket" (`viewers.reach_problem`):

- **Not found**, a `404` or `410`: check the web address, and that the catalogue has been uploaded there.
- **Not public**, a `401` or `403`: let anyone read the bucket or folder. A bucket that does not let anyone list it also answers `403` for a file it does not hold, so the warning also says to check the catalogue has been uploaded.
- **No CORS**, a `2xx` whose `Access-Control-Allow-Origin` is missing, or allows only another website: give the bucket or web server a CORS rule that allows `GET` from any website. The answer is read as a browser reads it: `*` or the viewer's own website allows it, anything else does not.
- **Another error**, any other status, named, or **no answer**, with QGIS's reason, such as "Connection refused" or "no answer in 5 seconds".

The viewer opens all the same, after the warning, since the check can be wrong where the viewer is not: a server that answers the viewer's browser differently, or a network QGIS reaches differently. The warning is also written to the QUAC tab of the Log Messages panel. A catalogue whose answer allows the viewer opens with no warning.

The button beside **Open folder** opens the catalogue in the viewer last opened, STAC Browser at first, and its arrow lists each viewer and **Copy the catalogue's address**, which copies it for any other app. Until the folder has an http or https web address the button is off, and its tooltip says why. The viewers:

- **STAC Browser**, at https://browser.moregeo.it: `https://browser.moregeo.it/external/<address without https://>`, the path STAC Browser gives a catalogue it was not built for (its `toBrowserPath`, in history mode, with `allowExternalAccess` on).

The web address is saved in the project as `catalogue/web_address`; the viewer last opened is saved in the user's QGIS settings as `quac/viewer`, not in the project.

The page ends with the plugin's version, links to this repository and its issues, and "Made by Vectoria" with Vectoria's logo, linking to https://vectoria.com.au. The page keeps 12 pixels from the dialog's edges and its list of pages, since QGIS gives a plugin's page no margin of its own. Its colours come from QGIS's palette, so it follows QGIS's light or dark theme, with the logo drawn for each.

They are saved in the project (`QgsProject.writeEntry`, scope `quac`): the way as `catalogue/mode`, `link` or `export` (a project with no way saved exports, or links its data where it has a `catalogue/write_on_save` or `catalogue/folder`, as it was set up before the plugin could export), the option as `catalogue/write_on_save`, the folder as `catalogue/folder`, a path relative to the project file, empty for the project's own folder, and the formats as `catalogue/formats`, a list of `geoparquet`, `flatgeobuf`, `geopackage`, `geojson`, `csv` and `pmtiles`. So they travel with the project. A folder on another drive, which has no path relative to the project, is saved as it is. For a project not saved as a `.qgs` or `.qgz` file, such as one kept in a database, the page's controls are off and a note in the status line's place says to save the project as a file first, and a save writes nothing.

### What it writes

For a project `Parks.qgz` with `publish/` chosen, linking its data (an export is laid out as § "Exporting a copy of every layer" says):

```
Parks Project/
├── Parks.qgz                        not in the chosen folder, so not shared
└── publish/                         the chosen folder
    ├── Parks.stac.json              the root Catalog
    ├── Parks.stac/
    │   ├── catalogs/
    │   │   └── recreation/
    │   │       ├── catalog.json
    │   │       └── collections/
    │   │           └── <layer id>.json
    │   ├── collections/
    │   │   └── <layer id>.json      a layer outside any group
    │   ├── styles/
    │   │   └── <layer id>.qml
    │   └── logo.svg                 the logo quac_logo names, copied
    └── vector/
        └── parks.geojson
```

- The root document is `<project>.stac.json`, `<project>` being the project file's name less `.qgs` or `.qgz`, and every other document is under `<project>.stac/`, laid out by `split_catalogue`. So several projects can publish into one folder. The documents follow the layer tree: a group's folder is its name through `slugify`, and a Collection's file is its QGIS layer id.
- The catalogue is the project file's (`generate_stac_catalogue`), with what QGIS gives for each column, by the same `with_field_type` the server route uses, and the layer's primary key (`primary_key_of`), less the names QGIS Server would give a layer. Each Collection's data asset names its data file, with the file's size as `file:size` and when it last changed as `updated`, as the file system gives them, or a web layer's own address, and a WMS, WMTS or XYZ layer's web map link names its service's address. The root's `quac:initial_view` is the map canvas's extent the project saves, converted to WGS84 by QGIS.
- Each layer's current style is written as `<project>.stac/styles/<the Collection's file name>.qml`, as QGIS writes a style (`QgsMapLayer.exportNamedStyle`), with only its drawing settings: symbols, labels, diagrams and rendering. A Geometry Generator is kept as QGIS writes it, a line to a feature of another layer that a key finds among them, whether or not that layer is written. A layer's form settings are left out, because a Value Relation's there names its lookup's data source, which can hold a password. The Collection gets a style asset with the `style` and `default` roles and the QML media type, keyed by the style's name as the spec's § Styles says, and with the `quac:categorised_field` of a categorised or graduated style. Each image file a style's settings name in the project's folder or the chosen folder, such as an SVG marker's or a raster image marker's picture, is copied beside the style file, and the setting names the copy as `./<file name>`: QGIS saves a raster image marker's picture as it was given, so one chosen with the file browser is saved by its full path, even in a project that saves relative paths. A file named by two styles in one folder is copied once there, and two files of one name are copied as `tree.svg` and `tree-2.svg`. A style whose QML still names the project's folder or the chosen folder, such as by a file that could not be read, is not written, with a warning. A Collection made from QGIS's per-shape layers over one file has each layer's current style, as `<the Collection's file name>.<shape>.qml`, each asset titled with the first layer's style name and carrying its layer's shape as `quac:geometry_filter`; where a layer has no style, the Collection has none.
- The logo files the project's variables `quac_logo` and `quac_logo_dark` name are copied into `<project>.stac/` as `logo.<extension>` and `logo-dark.<extension>`, and the root's `icon` links point at the copies, so a folder holding only the catalogue holds the logo. A logo file that cannot be read is not written, with a warning, and a dark logo is not written without the logo. The root lists each logo variable set that writes no link in `quac:logo_left_out`, by the variable's name and why, never its value: a file that could not be read is `not_read`, and a dark logo left without the logo is `no_logo`, beside the reasons the project's text gives.
- Each Collection's `license`, `providers` and `keywords` come from QGIS's metadata, as [the field reference](../quac/spec/README.md#licence-providers-and-keywords) says: the layer's first licence under Metadata ▸ Access ▸ Licenses, the layer's keywords and contacts, or else the project's, and its attribution as a `licensor`. A contact with the role distributor is a `host` with its `email`, any other a `producer`. Portolan asks for exactly one `host`, listed last, so the first host the catalogue gives is moved to the end and any later one is written as a `producer` (`with_one_host_last`).
- A Collection Portolan takes as a mirror, where no producer has the host's name (`is_mirror`), gets a `via` link with the type `text/html` to the first web page among the layer's Metadata ▸ Links, or else the project's (`source_page`): a link whose MIME type is `text/html`, or that has no MIME type and whose Format is `HTML` or `text/html`, at an http or https address with no user name or password. It is written beside the `via` link to the project file, which has no type, so it is not taken for the source page.
- Each Catalog and Collection carries `updated`, the time it was written in UTC. A document that says what the one already in the chosen folder says, `updated` aside, keeps that one's `updated` (`_place_updated`), so writing again with nothing changed leaves every document as it is, and the upload sends none of them again.
- A table with no geometry, which the catalogue would give the whole world as its extent, gets the extent of the parent layer of its first relation written, following a parent that is itself a table to that table's parent, or else the root's extent, which is worked out from the other layers (`_place_table_areas`). Portolan asks a table for the bounds of the area it is about. A layer with geometry and no extent, such as an XYZ layer, keeps the whole world, and so does a table where no layer has an extent.

### The folder rules

- A data file in the chosen folder or below it is linked by its path relative to the document, worked out from the project's folder and the chosen folder, so a Windows drive or an absolute path never reaches an href.
- A layer is left out, and the message bar names it, where its data file is outside the chosen folder, where its data is not in a file, such as a layer held in a database, where QGIS could not open its data, or where its web address holds a user name or password, which the server plugin refuses for its own address too. A layer from a web feature service or an ArcGIS service keeps its address, and so does a layer from a WMS, WMTS or XYZ service, in a web map link as the JavaScript's `generateStacCatalogue` writes it; one whose source holds a user name, a password or an `authcfg` is left out. A WMS, WMTS or XYZ layer is written whether or not QGIS opened it: QGIS opens a WMS or WMTS layer by reading its server's capabilities, so it cannot open one whose server it could not reach at that moment, such as in a project opened offline, while its address is still right and a reader contacts the server itself. Such a layer is written without the extent QGIS would work out for it, and without a style. A key written into a service's address, such as an `api_key` query parameter, is written as it is.
- The root lists the layers left out as `quac:left_out`, each with the id its Collection would have had, its title and the reason: `outside_folder`, `not_a_file`, `holds_credentials`, `not_opened`, `not_copied` or `copy_failed`. A layer the project leaves out of WMS is not listed.
- Nothing else names a layer left out: a `quac:value_relation` whose lookup was left out is not written, and the warning says what to do to keep it, and a relation in `quac:related_to` whose parent layer was left out is not written either, with a warning. A field's default, constraint, condition for showing it (`quac:visible_when`) or condition for editing it (`quac:editable_when`) whose expression names a layer not written, by its id or name in a text literal, is not written, with a warning; a text literal naming such a layer counts whatever the expression does with it. Where the initial active layer is left out, the root has no `quac:active_collection`. A group left with no layer is left out too. A layer the project leaves out of WMS is left out, as in the served catalogue, and so is every relation, filter and initial active layer naming it.
- A field's default or constraint whose expression reads another layer by a key, `attribute(get_feature('Pits', 'pit_no', "up_pit_no"), 'floor_level')`, is written only where the project asks for it, since only a reader that can look up a feature of another layer can answer it. The same holds for one that works out an `aggregate` of the features a key finds, `aggregate('Pits', 'count', "floor_level", "pit_no" = attribute(@parent, 'up_pit_no'))`, a filter of several keys joined by `AND` and a distance to the record among them, and for one that asks whether a feature found by a key lies `within`, or `intersects`, another found by a key, as the field reference says. The setting, the QUAC page's **Keep rules that read another layer by a key**, is saved in the project as `catalogue/key_lookups`, which QGIS writes as `<properties><quac><catalogue><key_lookups type="int">1</key_lookups>`, off until it is set, and read from the project file (`keeps_key_lookups`), so writing on save, Project ▸ Write STAC, the Processing algorithm and the upload all follow it. Off, the Collection lists each such rule in the column's `quac:rules_left_out`, as the field reference says. A virtual field's expression is written either way, and listed there too while the setting is off; with it on, one that reads by a key is listed only where the layer it reads is not written, or its copy lacks a field it uses. A kept rule still follows the rule above: where it names a layer not written, it is not written, with a warning. In an export, a kept rule whose key field or a field read is one QGIS Server excludes from the layer it reads, which that layer's copy leaves out (§ "Exporting a copy of every layer"), is not written either, with a warning, since the lookup would find nothing in the copy.
- An icon (`quac:icon`) whose web address holds a user name or password is not written, as the field reference says of any value that names no icon.
- An Attachment widget's default folder (`default_root` in `quac:attachment`) that is not a path relative to the project, such as an absolute path, a drive, a network share, `~` or a `file:` address, is not written, as no catalogue writes one, and the warning says to give the widget a path relative to the project's folder. QGIS's folder picker fills the setting with an absolute path.
- Each Collection's `related` link to the project file is written only where the project file is in the chosen folder or below it.

### Exporting a copy of every layer

Where the project exports a copy of every layer, Project ▸ Write STAC and the algorithm (§ "Writing on demand") copy every layer QGIS opened, wherever its data is, in a file in the folder or outside it, in a database or behind a sign-in, into the catalogue's folder (`quac/copy_data.py`), and the catalogue names the copies. A layer QGIS could not open is left out, and a WMS, WMTS or XYZ layer keeps its web map link.

An export is laid out as a Portolan catalogue: the root is `catalog.json` inside `<project>.stac/` (PORTO-CORE-001), each layer's Collection is `collection.json` in a folder of its own (PORTO-CORE-015), and the layer's copies, thumbnail and styles sit in that folder beside it, as Portolan's single-file Collections do (PORTO-CORE-017). For `Parks.qgz` with `publish/` chosen:

```
publish/                             the chosen folder
└── Parks.stac/
    ├── catalog.json                 the root Catalog
    ├── README.md                    for a person, beside each Catalog and Collection
    ├── AGENTS.md                    for an automated reader, the same
    ├── _assets/
    │   └── logo.svg                 the logo quac_logo names, copied
    ├── recreation/                  a group
    │   ├── catalog.json
    │   └── <layer id>/
    │       ├── collection.json
    │       ├── README.md
    │       ├── AGENTS.md
    │       ├── <layer id>.parquet   a copy, one for each format ticked
    │       ├── thumbnail.png
    │       └── styles/
    │           └── <layer id>.qml
    └── <layer id>/                  a layer outside any group
        └── collection.json …
```

- A layer's folder is its Collection's id, the QGIS layer id, and a group's its name through `slugify`, as linking names them; where two would share a name, ignoring case, or a layer's would be `catalog.json` or `_assets` beside the root, the later one is numbered, such as `<layer id>-2`. A layer id holds capital letters, so Portolan's PTL-COL-003 warns that the Collection's id is not lowercase; Vectoria keeps the ids as they are.
- An export writes no `<project>.stac.json`, and a link to the project file or a data file outside `<project>.stac/` names it through `..` from each document. The logo copies are in `<project>.stac/_assets/`, where Portolan's § Catalog Logo keeps a catalogue's logo.
- Each copy is `<project>.stac/<layer folder>/<layer id>.<extension>`, one for each format ticked. GeoParquet, `.parquet`, is written where this QGIS's GDAL writes it with the bounding-box covering column Portolan asks for (`WRITE_COVERING_BBOX`, GDAL 3.9 and later), with its rows sorted in space (`SORT_BY_BBOX`) and zstd where GDAL offers them; where it is ticked and cannot be written, FlatGeobuf, `.fgb`, is written in its place and the message says so. Portolan accepts GeoParquet only as a layer's data. The GeoParquet copy of a table with no geometry that is a relation's child holds its rows sorted by the field that joins them to their parent, in row groups of 8,192 rows, so the records of one parent sit together, in one or two row groups unless there are thousands of them, and an application can read those groups alone by the lowest and highest value the file gives for each. Rows with no value for the field come last. Where the table has more than one relation, it is sorted by the first. Its other copies keep the table's order.
- GeoPackage, `.gpkg`, GeoJSON, `.geojson`, written to RFC 7946, and CSV, `.csv`, are written by GDAL wherever they are ticked. In a GeoPackage or FlatGeobuf copy, the one layer is named by the layer id, as the PMTiles copy's tile layer is. A FlatGeobuf copy has a spatial index, except a table with no geometry's, as GDAL refuses a feature with no geometry in a file with one.
- A CSV copy is a table for spreadsheets: a point layer's geometry is its last two columns, `X` and `Y`, longitude and latitude, named `X_WGS84` and `Y_WGS84` where the layer has a field named X or Y in any case, and any other layer's, a multipoint one among them, is left out. The points are written in WGS84 to a temporary FlatGeobuf first, and the columns read from it. It starts with a UTF-8 byte order mark, so Excel reads accented text correctly. It is never the layer's data: its asset is keyed `csv` with the `table` role, as QUAC's file formats name a CSV, and the CSV media type.
- The first of the other formats ticked is the layer's data, the Collection's asset keyed `data`, in the order GeoParquet, FlatGeobuf, GeoPackage, GeoJSON, and a layer copied as PMTiles or CSV alone has no data asset; another is an asset keyed by its format's id, `flatgeobuf`, `geopackage` or `geojson`, with the `data` role too. Each asset gives `file:size` and `file:checksum`, the file's SHA-256 as a multihash. A GeoParquet copy of a layer with geometry names its geometry column, `geometry` (`GEOPARQUET_GEOMETRY_COLUMN` in `quac/publish.py`, which the copy passes to GDAL as `GEOMETRY_NAME`), as the Table extension's `table:primary_geometry` on its asset, which Portolan's validator takes as the copy's geometry, as `table:columns` lists the layer's fields alone; a table with no geometry, and a copy in any other format, names none. The layer is read-only (`quac:editable: false`), since an edit to a copy is lost at the next export. The fields that name where the layer's own data comes from, such as `quac:wfs_endpoint`, are left out.
- Where PMTiles is ticked, each layer with geometry also gets `<layer id>.pmtiles` in its folder, a copy for viewing on a web map, registered as Portolan registers one: a `rel: "pmtiles"` link (web-map-links v1.3.0) whose `pmtiles:layers` names its one tile layer, the layer id, and an asset keyed `pmtiles` with the `visual` role, giving its size and checksum. tippecanoe writes it where it is installed on the PATH, from zoom 0, thinning the densest tiles evenly (`--drop-densest-as-needed`) and choosing the largest zoom itself, no smaller than 13. Otherwise GDAL writes it, which thins a tile over 500,000 bytes or 200,000 features by itself, unevenly across the map, so it is written only from the smallest zoom at which no tile needs thinning: `fitting_zooms` counts each feature's tiles at each zoom from its box, with an estimated size of 8 bytes, 4 for each vertex and the text of its attributes, and takes the first zoom whose densest tile is within 400,000 bytes and 200,000 features, up to the largest, the first from 13 to 16 whose densest tile holds 2,000 features or fewer. A layer too dense for any zoom to fit is written at the largest alone.
- A copy holds what the project shows: the layer's filter applies, and the fields QGIS Server excludes are left out, of the copy and of its `table:columns`, with the display field, Value Relations, relations and map tips that use one, each named in a warning. Fields with the Hidden widget are kept, since one often relates a child layer's records to their parent. The geometry is in WGS84 (EPSG:4326).
- A raster layer is copied as a cloud-optimised GeoTIFF, `<layer id>.tif` in its folder, whatever formats are ticked: the cell values QGIS reads from its source, in the layer's own coordinate system, with its no-data value, each band's statistics in the file, and overviews, compressed with DEFLATE and the predictor GDAL picks for the data type. QGIS writes the cells to a temporary GeoTIFF (`QgsRasterFileWriter`), GDAL works out the statistics into it and its COG driver copies it.
- **Rasters**, among the export's settings and shown where the project has a raster it applies to, makes a raster's copy smaller, only where chosen (`quac/raster_copies.py`):
  - **Imagery**, for the whole project: **Keep every cell value**, the default, with DEFLATE; **Smaller, keeping every value: lossless WebP**; or **Smaller, with some loss: WebP at quality 90** or **75**. Imagery is a raster of bytes with 3 bands and no colour table, or 4 whose last is an alpha band. Lossless WebP is written with `COMPRESS=WEBP` and `QUALITY=100`, at which GDAL's COG driver writes it without loss: every cell and the no-data value are kept, and the copy takes several times as long to write as with DEFLATE. At a quality below 100, the copy keeps no no-data value, since WebP changes the cells at an area's edge: a 3-band raster's cells that its first band's no-data value leaves out become a fourth band, an alpha band, first, so no cell changes from inside the area to outside it or back. The setting is saved as `catalogue/imagery_quality` in the project, 100 for lossless WebP and 0 for DEFLATE. It is offered where this QGIS's COG driver writes WebP, and greyed out with the tooltip "This version of QGIS can't write WebP, so imagery keeps every cell value." otherwise.
  - An error limit for each raster of one band of floating-point numbers, such as elevation, listed by name beside its range of values, which QGIS works out from a sample of 250,000 cells once the page is shown. The limit is in the layer's own units, and blank, the default, keeps every value. A layer with a limit is written with `COMPRESS=LERC_DEFLATE` and `MAX_Z_ERROR` at the limit: each cell within the limit of its value, give or take single precision's rounding, and its no-data cells as they are. A limit that is not a number above 0 is not saved, with "Not a number above 0, so every value is kept." under it, and one more than 1% of the range is saved, with "More than 1% of the layer's range of values." under it. The limit is saved as the layer's custom property `quac/max_z_error`, so it goes with the layer when the layer is duplicated or saved as a layer definition.

  Any other raster, such as one of classes, with a colour table, of integers, or of several bands of measurements, keeps every value. A copy written another way than DEFLATE says how in its `processing:lineage`, such as ", compressed without loss as WebP." or ", compressed with some loss, by LERC: each cell is within 0.01 of its value in the layer, and no-data cells are kept.", and a copy written with DEFLATE has the lineage it had before these choices, so changing a choice copies again only the rasters it changes, and updating the plugin copies none again.

  A copy written with WebP or LERC can only be read by software that decodes them. GDAL reads both where it was built with libwebp and LERC, as conda-forge's QGIS and the official QGIS images are. geotiff.js 3.0.5, which many web maps use, reads LERC with its own decoder, but WebP only through the browser's image decoder (`createImageBitmap`): a web page reads it, and a Node.js script does not. So keep every cell value with DEFLATE for imagery a Node.js app reads. GDAL writes RGB JPEG in a COG as YCbCr, which geotiff.js's `readRasters` gives back unconverted, so the page offers no JPEG; and geotiff.js does not read a GeoTIFF's mask, so lossy WebP marks no-data cells with an alpha band rather than a mask.

  The copy is the Collection's `data` asset, with the COG media type, `file:size` and `file:checksum`, and the layer is read-only. A raster layer that gives an image to draw rather than cells, such as an ArcGIS map service, cannot be copied, and is left out with the reason in the QGIS log.
- Each copied layer with geometry and each copied raster layer gets a thumbnail, as Portolan asks of every Collection (PORTO-CORE-067: "Collections MUST include a thumbnail generated from default styling"): `thumbnail.png` in the layer's folder, the layer drawn in its current QGIS style with no basemap (`quac/thumbnails.py`). The Collection gets an asset keyed `thumbnail`, with the `thumbnail` role, the `image/png` media type, a title, a description, `file:size` and `file:checksum`. A table with no geometry gets none, nor does a layer QGIS draws nothing of, such as one with no features. A Collection made from QGIS's per-shape layers over one file draws them together.
  - **Size**: 256 pixels on its long edge, the other edge in proportion to the layer's extent, no shorter than 64 pixels. STAC Browser shows a thumbnail small, in its lists, so a few hundred pixels is plenty, and 64 keeps a long, thin layer from becoming a sliver.
  - **Extent**: the layer's own, in the project's coordinate system, with a margin of 5% on each side, so a symbol at the edge is not cut off; a layer of one point is drawn over 200 metres around it. The layer is drawn whatever its scale range, so a layer whose scale-dependent visibility hides it at that extent still shows its features: a copy of it with its scale range off is drawn, and the project's layer is left as it is. The scale ranges inside its style, such as a rule's or its labels', apply as they are.
  - **Background**: plain, the project's background colour, white unless the project sets another, as QGIS draws the map canvas. A layer drawn in dark colours over a transparent background would vanish in a viewer with a dark theme.
  - It is drawn by QGIS's map renderer onto an image, with no window (`QgsMapRendererCustomPainterJob`), so the algorithm draws it as the menu does. The same layer in the same style gives the same bytes, so an export with nothing changed leaves each thumbnail as it is, and the upload does not send it again.
- Each copy is written to a temporary file beside where it goes and moved into place once every copy is made, so a cancelled export changes nothing. A layer whose copy fails is left out, and the QGIS log says why.
- A copied vector layer's Collection gives its feature count, the layer's filter applied, as the Table extension's `table:row_count`, where QGIS gives one (`QgsVectorLayer.featureCount`). A raster layer has none.
- A copied vector layer, with or without geometry, whose layer metadata gives no temporal extent (Metadata ▸ Extent) gets the time span of its data as `extent.temporal`, as Portolan asks of a table with a time dimension (PORTO-FMT-037): the earliest and latest values of its date or date-time column, the layer's filter applied, with a field QGIS Server excludes never counted (`layer_time_span` in `quac/qgis_inputs.py`). The column is the one the layer's QGIS temporal settings name, where they are on and read fields (Layer Properties ▸ Temporal): the field of an instant, the start and end fields, or the start field of a start and a duration. Otherwise it is the layer's one date or date-time column, where it has exactly one. A layer with several and no such settings, or with none, keeps `extent.temporal` open at both ends. A date is read as midnight UTC, and a date-time with no time zone as UTC. A layer whose metadata gives a temporal extent keeps that one.
- A copied vector layer whose times are read from one column, by the same rule, names it as the Table extension's `table:primary_datetime` (`layer_primary_datetime` in `quac/qgis_inputs.py`), whether or not its metadata gives a temporal extent. A layer whose temporal settings name a start and an end field has no one column, so it names none.
- Each copy's asset says how it was made, with the [Processing extension](https://github.com/stac-extensions/processing) v1.3.0: `processing:software`, the versions of the plugin, QGIS and GDAL that made it, `processing:version`, the copy format version (`COPY_FORMAT_VERSION` in `quac/copy_data.py`), and `processing:lineage`, a sentence naming the fields copied and the layer's filter, or, for a raster, how its copy was compressed where it was not with DEFLATE. The copy format version is raised only when a change to the plugin changes what a copy of the same data holds, such as a format's GDAL creation options, the CSV's columns, the PMTiles settings or the COG's options, and not for a release that leaves the copies as they were. It gives the source's last change as `updated`, where the plugin can tell it (`source_last_edit`): a GeoPackage table's `last_change` in `gpkg_contents`, which GDAL updates when the table is edited, a shapefile's latest change to its parts, or another file's last change. A GeoPackage copy's own `last_change` is that time.
- A layer whose data has not changed is not copied again (`unchanged_copies`): its copies are kept as they are where its source's last change is the `updated` of each copy the catalogue already names, the copies are the files this export would write, each the size its asset gives, and each would hold what a copy made now holds: the same copy format version and lineage, so the same fields and filter, and the same GDAL feature release, its major and minor version, such as 3.9.
  - A new version of the plugin or of QGIS, or a GDAL bug-fix release, such as 3.9.1 to 3.9.2, keeps the copies. A kept copy keeps its Processing fields, so `processing:software` still names the versions that made it, which may be older than the plugin that wrote the catalogue.
  - A GDAL feature release, such as 3.9 to 3.10, copies every layer again, as one can change what a driver writes: GDAL 3.9 added GeoParquet's bounding-box column and the sorting of its rows. Where a new GDAL makes GeoParquet writable, or no longer, the files the export would write change, and the layer is copied again for that.
  - A copy whose asset gives no `processing:version`, made by the plugin 0.11.0 or earlier, which wrote none, is copied again once.
- A layer whose source's last change cannot be told, such as a database table or a web service, or that changed, is copied again, and each copy the same as the one in place is not moved, so a sync sees nothing to upload: the same by checksum, or for FlatGeobuf and GeoPackage, whose headers hold the coordinate system as GDAL writes it on that thread and the time of writing, the same layer, coordinate system, fields and features. So that an unchanged layer gives an identical file, GDAL's PMTiles is named by the layer id and tippecanoe runs on fixed file names, as both write a name into the file.
- The message bar says how many layers were copied and how many were unchanged and kept: "Exported the STAC catalogue Parks.stac/catalog.json. Copied the data of one layer. 3 layers were unchanged and kept as they were."
- Each layer's current style is written as `styles/<layer id>.qml` in its folder, as § "What it writes" says of a linked catalogue's, and its style asset gives `file:size` and `file:checksum`. QGIS writes a style's attributes in an order that differs from one QGIS process to the next, so where the style file in place says the same, it is kept, and the asset gives its size and checksum: an export with nothing changed writes the same bytes.
- Beside each Catalog and Collection, the export writes a `README.md`, for a person, and an `AGENTS.md`, for an automated reader, as Portolan asks (PORTO-CORE-005), each linked from its document with the `text/markdown` media type, `file:size` and `file:checksum`: the README by `rel: "describedby"` (PORTO-CORE-062), AGENTS.md by `rel: "agents"` (PORTO-CORE-061). They are written from the documents and the project alone (`quac/readme.py`), so an export with nothing changed writes the same bytes and the upload does not send them again.
  - A Collection's README gives its title, its description, what it holds with its feature or record count, each copy's file, format and coordinate system, its fields with their aliases, types and comments, its licence, and where it comes from: its producers and host, the source page a mirror links, the project file where the catalogue links it, and the copy's lineage (PORTO-CORE-063). Where the project describes none of its fields, it says so. A Catalog's README lists its layers and groups, with what each holds and its licence, and the producers of its layers.
  - A layer with a relation to a parent, such as a table of related records, gives in both files the fields each relation joins by and, where both layers' data are files of the export, a DuckDB query joining the two by their paths from its folder (PORTO-FMT-038). The parent's files name the layers related to it.
  - A Collection's AGENTS.md names the data file with a query reading it, its geometry column, its coordinate system, its key, its joins and the fields that hold coded values. A Catalog's lists each layer's folder and data file.
- Where GeoParquet is ticked and this QGIS writes it, no layer has a PMTiles copy, and the project's metadata lacks nothing the QUAC page names, every Catalog and Collection of the export lists Portolan's schema, `https://schemas.portolan-sdi.org/portolan/v0.3.0/schema.json` (`PORTOLAN_SCHEMA_URL` in `quac/portolan.py`), in its `stac_extensions`, as Portolan asks of each (PORTO-CORE-006). One function decides it for the export and the page (`declares_portolan`). Where the metadata changes so that it is declared or no longer declared, every document is written again, and the upload sends them again. A linked catalogue and the catalogue QGIS Server serves list it nowhere.
- Once the project links its data again, the export is removed, its copies and thumbnails among its files, and an export removes a linked catalogue, as § "How it writes" says.

### How it writes

- Each file is written to a temporary file in its own folder and then renamed over the old one, so a sync client never uploads half a file. A file whose bytes have not changed is left as it is.
- An existing root document, `<project>.stac.json` or an export's `<project>.stac/catalog.json`, that is not a QUAC Catalog, because it is not JSON, is not `type: Catalog` or lists no QUAC schema in `stac_extensions`, is left as it is, nothing is written, and the message bar says so.
- After writing, the documents and styles under `<project>.stac/` that the previous catalogue linked and the new one does not are removed, found by walking the previous root's documents' `child` links, style, data and thumbnail assets, the image copies each style names beside it, the root's logo links and each document's README.md and AGENTS.md links. Where the folder also holds the other way's root, `<project>.stac/catalog.json` while linking or `<project>.stac.json` while exporting, and it is a QUAC Catalog, that root is removed with what it links, found the same way. Nothing else is removed, and nothing else outside `<project>.stac/`. A folder under `<project>.stac/` left empty is removed.
- A failure never stops the save. The message bar says what happened and what to do, and the details go to the QGIS log under the tag `QUAC`. A save that leaves layers out shows one warning listing them; any other shows a short message naming the root file.

### Writing on demand

The save, the menu action and the algorithm below write through one function, `write_catalogue` in `quac/desktop.py`, so they write the same files and give the same reasons for what they leave out. The menu action and the algorithm write whether or not the project writes its catalogue on save, as the project's way of publishing says (`write_as_set`).

- **Project ▸ Write STAC** writes the catalogue of the open project as it was last saved, into its chosen folder, without saving it: such as after its data has changed, which moves a layer's extent or fields. It reads the saved file into a project of its own, apart from the one on screen, so a change not yet saved does not reach the catalogue; where there is one, the message ends "It follows the project as last saved. To include your unsaved changes, save the project." For a project not saved as a `.qgs` or `.qgz` file the action stays in the menu and says to save the project as a file first.
- Where the project exports a copy of every layer, **Project ▸ Write STAC** first copies every layer's data, in a background task, which QGIS's task manager shows with its progress and a cancel button; the catalogue is written once the copies are made, and a cancelled export changes nothing.
- **Write QUAC catalogue** (`quac:writequaccatalogue`), in the QUAC provider of the Processing Toolbox, takes a project file (`PROJECT`) and, optionally, a folder (`FOLDER`); with no folder it writes into the project's chosen folder. It opens the project in a `QgsProject` of its own, never the one on screen, and releases its layers when it is done, so batch mode can run it over many project files from one table. It writes as the project's way of publishing says, so a scheduled run of a project that exports refreshes its copies. It gives the root file's path (`ROOT_FILE`) and the number of layers written (`LAYERS_WRITTEN`), left out (`LAYERS_LEFT_OUT`), copied (`LAYERS_COPIED`) and, in an export, kept as they were since their data had not changed (`LAYERS_UNCHANGED`), and reports what was left out as a warning in its log, with the message bar's reasons and next steps. A file QGIS cannot read as a project, a folder that does not exist, or a root file in the way that is not a QUAC catalogue stops it with an error, and nothing is written. The folder is a folder input rather than a folder output: an empty one then means the project's chosen folder, where Processing would offer a temporary folder in its place for an output.

`qgis_process` runs the algorithm once the plugin is installed in the plugins folder of the QGIS profile it uses, `default`, and enabled for it: until then `qgis_process list` does not list it. These commands were run with `qgis_process` 3.34; on a machine with no display, set `QT_QPA_PLATFORM=offscreen` first, as `qgis_process` needs it there even to list its plugins.

```bash
qgis_process plugins enable quac
qgis_process help quac:writequaccatalogue
qgis_process run quac:writequaccatalogue -- PROJECT=/data/projects/Parks.qgz
qgis_process run quac:writequaccatalogue -- PROJECT=/data/projects/Parks.qgz FOLDER=/data/publish
```

`qgis_process run` exits with 1 where the algorithm stops with an error, and `--json` before `--` prints the results and the log as JSON. To write every project in a folder each night, a script such as this can be run by `cron` or another scheduler:

```bash
#!/bin/sh
export QT_QPA_PLATFORM=offscreen
for project in /data/projects/*.qgz; do
  qgis_process run quac:writequaccatalogue -- PROJECT="$project" || echo "Not written: $project" >&2
done
```

On Windows, `qgis_process` is started through a batch file in the `bin` folder of the QGIS installation: `qgis_process-qgis-ltr.bat` for a long-term release or `qgis_process-qgis.bat` for the latest, under `C:\Program Files\QGIS <version>\` for QGIS's own installer or `C:\OSGeo4W\` for OSGeo4W. Enable the plugin once, as the Windows user the scheduled task runs as, since each user has their own QGIS profile:

```bat
"C:\Program Files\QGIS 3.40\bin\qgis_process-qgis-ltr.bat" plugins enable quac
```

A batch file such as this, saved as `write-catalogues.cmd`, writes every project in a folder. Change the two paths to the installation's batch file and the projects' folder:

```bat
@echo off
set QGIS_PROCESS="C:\Program Files\QGIS 3.40\bin\qgis_process-qgis-ltr.bat"
for %%p in ("D:\GIS\Projects\*.qgz") do (
  call %QGIS_PROCESS% run quac:writequaccatalogue -- "PROJECT=%%~fp" || echo Not written: %%~fp 1>&2
)
```

Task Scheduler then runs it each night. This command, run once, creates the task:

```bat
schtasks /Create /SC DAILY /ST 02:00 /TN "Write QUAC catalogues" /TR "D:\GIS\write-catalogues.cmd"
```

The Windows commands follow the batch file names and folders QGIS's Windows installers use; they have not been run on Windows by this repository's checks.

### Uploading an export to an S3 bucket

Where a project exports a copy of every layer, the plugin can upload each export to an S3 bucket, or to an S3-compatible store reached at another endpoint, such as Cloudflare R2 or MinIO. On the QUAC page, tick **Upload to an S3 bucket after each export** and fill in:

| Setting | What it holds |
|---|---|
| Bucket | The bucket's name alone, such as `parks-catalogue`. |
| Folder in bucket | The folder the catalogue goes into, such as `catalogues/parks`. Empty for the bucket's top level. |
| Endpoint | An S3-compatible store's address, such as `https://storage.example.test`. Empty for Amazon S3. The plugin reaches the bucket by path on it, as `https://storage.example.test/parks-catalogue/`. |
| Credentials | An "AWS S3" configuration in QGIS's Authentication Manager (Settings ▸ Options ▸ Authentication), holding the access key, the secret key and the region. The project holds the configuration's id, never the keys. |

Each export from Project ▸ Write STAC, and each run of Write QUAC catalogue, then uploads the files that changed since the last upload under `<project>.stac/`, each to the same path under the folder: the copies, thumbnails, styles and the images they name, logos, README.md and AGENTS.md files first, then the Collections and Catalogs, the deepest first, then the root, so the uploaded catalogue never names a file that is not there yet. Then it removes each file it uploaded before that the catalogue no longer names. A run in which nothing changed uploads nothing.

- **The record.** `Parks.stac/.catalog.upload.json`, beside the root `Parks.stac/catalog.json`, holds the bucket, folder and endpoint last uploaded to, and each file's checksum as uploaded. A file put in the bucket another way is never removed, and one the record names that is already gone from the bucket counts as removed. Changing the bucket, folder or endpoint uploads every file to the new place and leaves the old one as it is.
- **After updating from 0.12.0 or earlier.** Those versions exported the root as `Parks.stac.json` and kept the record as `.Parks.stac.upload.json` beside it. Where the folder holds that record and not the new one, and it names the same bucket, folder and endpoint, the first upload also removes from the bucket each file of the earlier export that the new one does not hold, `Parks.stac.json` among them, after the new root is uploaded, and then deletes the earlier record. Where it names another bucket, folder or endpoint, the files there and the earlier record are left as they are.
- **The upload's credentials** are given to GDAL, which QGIS ships, for that bucket alone, and cleared when the upload ends. They are not written into the catalogue, the project or the record.
- **Failures.** The message names the bucket and says what to do: credentials QGIS cannot read, a bucket that does not exist, a store that refuses the credentials, or one that does not answer. The first file that fails stops the upload, so the root is never uploaded before the files it names. The export in the folder is left as written, and the next run uploads what was missed.
- **Media types.** Each file is uploaded with the media type a browser reads it by, such as `application/json` for a document, `application/vnd.pmtiles` for a PMTiles copy and `text/markdown; charset=utf-8` for a README.md or AGENTS.md.
- **Requests.** Against the S3 emulator the checks use, the plugin listed the folder and put and deleted files in it. On Amazon S3, that would be `s3:ListBucket` on the bucket and `s3:PutObject` and `s3:DeleteObject` on the folder; that has not been run against Amazon S3 itself.
- **GDAL 3.6 or later**, which gives credentials for one bucket alone.

From the menu, the upload runs in a background task of its own, in QGIS's task manager. The algorithm takes the same settings as parameters: `UPLOAD_BUCKET`, `UPLOAD_FOLDER`, `UPLOAD_ENDPOINT` and `UPLOAD_CREDENTIALS`, an "AWS S3" configuration's id. Given a bucket, it uploads there with the folder, endpoint and credentials given beside it, and none of the QUAC page's; given none, it uploads as the QUAC page says. It gives `FILES_UPLOADED` and `FILES_REMOVED`, and fails, with the message, where the upload does, so a scheduled task's run reports it.

#### In a scheduled task

QGIS keeps the credentials behind its master password, which nobody is there to type in a scheduled run. `QGIS_AUTH_PASSWORD_FILE` names a file holding the master password, which QGIS reads to unlock them:

```bash
#!/bin/sh
set -e
export QT_QPA_PLATFORM=offscreen
export QGIS_AUTH_PASSWORD_FILE=/home/gis/.quac/master-password
qgis_process run quac:writequaccatalogue -- PROJECT=/data/projects/Parks.qgz
```

The file unlocks every credential in that QGIS profile, so it must be readable only by the account that runs the task: on Linux and macOS, `chmod 600` it, in a folder only that account can open. Without the file, the run fails at once with a message that QGIS could not read the credentials, with no prompt and no wait. The QGIS Desktop check runs the algorithm this way in a separate process, with the file and without it, on Linux; `qgis_process` with the file was run with QGIS 3.34 on Linux. Neither has been run on Windows or macOS, where QGIS may keep the master password in the system's keychain.

#### Setting up the bucket

The plugin uploads the files and sets up nothing else. For a web map in another website to read the catalogue, the bucket needs two settings, made once by whoever administers it:

- **Public reads** of the folder. On Amazon S3, a bucket policy such as this one, with the bucket's Block Public Access settings turned off for policies:

  ```json
  {
    "Version": "2012-10-17",
    "Statement": [{
      "Effect": "Allow",
      "Principal": "*",
      "Action": "s3:GetObject",
      "Resource": "arn:aws:s3:::parks-catalogue/catalogues/parks/*"
    }]
  }
  ```

- **Reads from other websites, in parts.** A CORS rule allowing `GET` and `HEAD` with a `Range` header, which a reader of a PMTiles, FlatGeobuf, GeoParquet or COG copy sends to read part of a file:

  ```json
  [{
    "AllowedOrigins": ["*"],
    "AllowedMethods": ["GET", "HEAD"],
    "AllowedHeaders": ["Range"],
    "ExposeHeaders": ["Content-Range", "Content-Length", "ETag"]
  }]
  ```

Against the S3 emulator, with a policy and a CORS rule like these, a request for part of a PMTiles copy from another website answered `206` with `Access-Control-Allow-Origin`; without the policy, an anonymous read was refused. An S3-compatible store sets these its own way.

### Uploading an export another way

The plugin uploads to S3 and S3-compatible stores alone. Putting an exported catalogue anywhere else, such as an organisation's own web server, is a separate step, which can run after the export in the same scheduled task. [rclone](https://rclone.org/) is one tool for it: a remote set up once with `rclone config`, here one named `opendata`, then commands that copy the folder to it.

These upload in an order that never leaves the uploaded catalogue naming a file not there yet: the copies, thumbnails, styles and the images they name, logos, README.md and AGENTS.md files first, then the other documents, then the root, and last a `sync` that removes the files the catalogue no longer names. They leave out the plugin's upload record, whose name starts with a dot. rclone leaves a file whose size and modification time match the remote's, and the export leaves an unchanged copy, document or style as it is, so a run in which nothing changed uploads nothing.

```bash
#!/bin/sh
set -e
export QT_QPA_PLATFORM=offscreen
qgis_process run quac:writequaccatalogue -- PROJECT=/data/projects/Parks.qgz
cd /data/projects/publish
rclone copy Parks.stac opendata:maps/Parks.stac --exclude '*.json' --exclude '.*'
rclone copy Parks.stac opendata:maps/Parks.stac --exclude '/catalog.json' --exclude '.*'
rclone copyto Parks.stac/catalog.json opendata:maps/Parks.stac/catalog.json
rclone sync Parks.stac opendata:maps/Parks.stac --exclude '.*'
```

These commands have not been run by this repository's checks. On Windows, the same commands go in a batch file after the export, each followed by `|| exit /b 1`, with `\` in the local paths.

### Limits

- STAC software that opens a cloud folder's share link cannot follow relative paths: the link names the folder, and a file inside it is reached through the provider's own API, given the link and the file's path. An application that reads cloud folders through each provider's API, or software that opens the synced folder from disk or a copy on web storage, can follow them.
- Every `.tif` or `.tiff` data file is given the Cloud Optimized GeoTIFF media type, `image/tiff; application=geotiff; profile=cloud-optimized`, whether or not it is one (`quac_server/util/catalogue_file_formats.py`). Software reading the whole file reads a plain GeoTIFF as usual. Software that trusts the label may request parts of the file over the web, which only a cloud-optimised GeoTIFF is laid out for, so on a plain GeoTIFF it can be slow or fail. An export's copy of a raster layer is a cloud-optimised GeoTIFF.
- A raster's copy written with WebP or LERC, which **Rasters** offers, can only be read by software that decodes them: a Node.js app using geotiff.js cannot read a WebP copy (§ "Exporting a copy of every layer").
- The catalogue is as current as the last save with the option on, or the last time it was written on demand, and copied data is as current as the last export.
- It writes every setting the JavaScript's `generateStacCatalogue` writes for a QGIS project on a Collection and its columns, apart from the style assets and `related` link that `port-exemptions.json` records: among them each field's name, alias, comment and type, its form settings (Value Map and Value Relation choices, Attachment, Checkbox, Range, Date/Time and Color widgets, defaults, constraints, read-only, hidden and Not searchable fields, Reuse last value, duplicate policy, Label on top, Multiline and controls), the Drag and Drop Designer form's order, conditions and collapsed group boxes, whether the form opens once a feature is added, the Digitizing tab's geometry precision, duplicate-node removal and checks, the services QGIS Server hides each field from (`quac:qgis_server_hidden`), each field's rules the catalogue leaves out (`quac:rules_left_out`), and the project's measurement units. It serves the project's and each layer's variables whose names start with `quac_` as `quac:variables`, apart from those QUAC reads for a setting of its own.

### Its code and checks

`quac/publish.py` works out what to write, from the saved project's bytes and what QGIS gives, with no QGIS module, `quac/desktop.py` reads those from QGIS, draws the settings page, adds the menu action and writes the files, `quac/viewers.py` makes a viewer's link and says from the answer to a request for the catalogue why the viewer may fail to open it, with no QGIS module, `quac/viewer_check.py` sends that request through QGIS, `quac/copy_data.py` copies a layer's data with QGIS, `quac/thumbnails.py` draws an exported layer's thumbnail with QGIS, `quac/readme.py` writes the README.md and AGENTS.md beside each document of an export, with no QGIS module, `quac/file_fields.py` gives the size and checksum of each file an export writes and links, with no QGIS module, `quac/upload.py` uploads an export to an S3 bucket, `quac/portolan.py` puts one `host` provider last, finds a mirror's source page, says what the project's metadata lacks for Portolan and whether an export is declared a Portolan catalogue, with no QGIS module, and `quac/algorithm.py` is the Processing provider and its algorithm. `tests/scan_plugin.sh` runs Bandit and detect-secrets over the plugin's zip, the two scanners whose findings block a version on plugins.qgis.org, and fails on any finding; the workflow's `Python reader` job runs it. `tests/test_upload.py` checks the upload's order, its record, what it removes, its settings and its messages, through a bucket kept in memory. `tests/test_publish.py` checks `publish.py` anywhere: the paths, the hrefs and the folder rules, Windows paths and the settings that name a layer left out among them, the styles, the thumbnails, the README.md and AGENTS.md files, where Portolan's schema is declared, what an earlier catalogue leaves to remove and the messages, and that no document written for any fixture holds an absolute path, an Attachment widget's default folder on the computer among them, a user name or a password. `tests/test_portolan.py` checks the one host listed last, which Collections are mirrors, which links are web pages and the source page each mirror links to, `updated` and when a document keeps it, each in an export of the project-settings fixture among others, and each line of the note on what the metadata lacks. It imports the plugin as QGIS installs it (`tests/installed_plugin.py`).

`tests/desktop/check_desktop.py` runs the Desktop part in QGIS's own Python: it starts the plugin through `classFactory` with a stand-in for QGIS's `iface`, saves a made-up project, with a field default and form conditions, one reading a layer left out, with the option off and on, after removing a layer and after a layer's data file is deleted, runs Project ▸ Write STAC with the option off, with and without unsaved changes and for a project not saved as a file, runs the Processing algorithm on two project files one after the other and on a file that is not a project, exports a project set to export a copy of every layer in every format, with a filtered layer outside its folder holding a field QGIS Server excludes, a layer inside it and a raster outside it, from the menu and the algorithm, checking the raster's copy is a COG with overviews and its band's statistics, exports a project of a floating-point raster, imagery with a no-data value and a raster of classes, checking the page lists the floating-point raster alone for an error limit beside its range, warns of a limit that is not a number and of one wider than 1% of the range, and saves the imagery quality and the limit, that the floating-point raster's copy is LERC within its limit with its no-data cells kept, the imagery's is WebP with an alpha band where no cell changes sides, and the classes' keeps every value, each with its lineage, that a new limit copies that raster alone again, and that lossless WebP copies the imagery alone again with every cell and its no-data value kept, each layer's thumbnail, and a README.md and an AGENTS.md beside each Catalog and Collection, then exports it again with nothing changed, with no last change known and after a layer's file changes, checking which copies are kept as they are, and after a layer is removed, checking its thumbnail is removed, exports a parent layer and a table of its related records with no geometry, checking the table has no thumbnail, that the parent's is drawn though its scale range hides it at its whole extent, that another process draws it byte for byte the same, that the table's GeoParquet copy follows the parent copy's order in row groups of 8,192 rows, and that it follows the parent's earlier copy after only the table changes, exports a project with an author with the page's author tick box off and on, checking the export names the author nowhere and then as the producer, exports a project whose field default and constraint read another layer by a key with the page's **Keep rules that read another layer by a key** tick box off and on, checking the rules are listed as left out and then kept, and that the link beside it opens the section `site/qgis/index.html` holds without ticking the box, and draws the settings page, with its box of suggestions closed and open for a project with no metadata and for one lacking a host, a distributor's email, a licence link and a mirror's source page, and with the Portolan mark for one lacking none, saving the drawings where it is given a file name, as the QGIS Desktop job does for its `settings-page` artifact. Given `QUAC_S3_ENDPOINT`, an S3 emulator's address, it also uploads an export to a bucket there, with credentials from QGIS's Authentication Manager: from the menu, into a folder holding the record of an upload by 0.12.0 or earlier, checking the bucket loses that upload's files and the folder its record, then by the algorithm with nothing changed, with GeoParquet ticked and the metadata Portolan needs given, where this QGIS writes GeoParquet, after a layer changes and after one is removed, checking the bucket holds the export byte for byte; to a bucket that does not exist; in a separate process given the master password by `QGIS_AUTH_PASSWORD_FILE` and in one given none; and, given `QUAC_S3_REFUSING_ENDPOINT`, to an emulator that refuses the credentials. With the same emulator, it opens a catalogue in STAC Browser from the QUAC page, with the link caught rather than opened: from a bucket whose CORS rule allows any website, with no warning, and from a bucket with no CORS rule, a file that is not public, a folder that holds none and an address that does not answer, each with its own warning, and from a page closed while the check waits. The workflow's QGIS Desktop jobs run [moto](https://github.com/getmoto/moto) for these, with `MOTO_DISABLE_GLOBAL_CORS` set, so a bucket answers with `Access-Control-Allow-Origin` only where its own CORS rule allows the asking website, as S3 does; without it moto allows every website on every answer. `tests/test_viewers.py` checks what the warning says for each answer. It needs QGIS's Processing plugin, which it loads from QGIS's own `python/plugins` folder. The `QGIS Desktop` job of `.github/workflows/qgis-server.yml` runs it in the official `qgis/qgis` image, whose GDAL has no Parquet driver, so the copy there is FlatGeobuf; the `QGIS Desktop 3.44 LTR, GeoParquet` job runs it in conda-forge's QGIS with `libgdal-arrow-parquet`, and checks the copy is GeoParquet 1.1 with a bounding-box covering column, zstd, and no row group over 150,000 rows. To run it where QGIS's Python bindings are installed:

```bash
cd packages/quac-qgis-server && QT_QPA_PLATFORM=offscreen python3 tests/desktop/check_desktop.py settings-page.png
```

## The Python

`quac_server` takes a QGIS project's stored text (a `.qgs`, a `.qgz`, or the zip QGIS keeps in a database) and the server's address, and returns the catalogue QGIS Server serves for it: the same catalogue as the JavaScript's `generateServerStacCatalogue` (`packages/quac/src/generate/serverStacCatalogue.ts`), holding only the fields the plugin declares. `quac_server/declared_fields.json` is that list, the plugin's first release, by the place each field sits. It also returns the layer tree QGIS Server publishes, as the JavaScript's `serverLayerTree` does, and `generate/split_catalogue.py` writes a catalogue as separate documents, each with its path, as the JavaScript's `splitCatalogue` does. The project file's catalogue the server route starts from, `generate_stac_catalogue`, gives each file, WFS or ArcGIS layer the data asset the JavaScript's `generateStacCatalogue` gives it, a file's by the path the project gives it; the server route replaces that asset with its own WFS request or drops it, so a served catalogue names no data file. It also carries settings the first release does not declare, such as `quac:related_to`, which the QGIS Desktop part writes; the server route keeps only the declared ones. It does not return the notes the JavaScript's `parseQgsXml` gives on the settings a catalogue does not carry: of a field's form settings, the served catalogue carries only a Value Map's list, as `quac:values`, a Value Relation, as `quac:value_relation`, and Label on top, as `quac:label_on_top`, and of a layer's form settings whether the form opens once a feature is added, as `quac:form_on_add`, so the notes would not describe what it leaves out.

It uses Python's standard library only, so it runs in QGIS Server's own Python and anywhere else. Each module under `quac_server/parse/`, `generate/`, `model/` and `util/` mirrors the JavaScript module of the same name in `packages/quac/src/`, with the function names in Python's form (`parseWmsPublishing` is `parse_wms_publishing`). Two modules have no counterpart: `parse/xml_text.py` gives the answers the browser's DOM gives the JavaScript, and `js_compat.py` gives JavaScript's own answers for numbers and text. A port builds on them to keep the JavaScript's quirks. A layer's id and name, for example, come from the first `<id>` and `<layername>` anywhere inside its `<maplayer>`, as `querySelector` finds them, and a list property's values keep their spaces.

## How it is kept in agreement with the JavaScript

- `tests/test_parity.py` fails when a module in `packages/quac/src/parse/` or `generate/` has no Python module of the same name, or a function it exports has no Python function of the same name, and `port-exemptions.json` gives no reason. It also fails on an exemption that is no longer needed.
- `tests/test_catalogues.py` compares the catalogue with the one the JavaScript saved beside each whole-project fixture as `<name>.server.catalogue.json`, cut down to the declared fields, the `.qgz` included.
- `tests/test_first_tier.py` does the same for every QGIS project among the per-field examples in `packages/quac/spec/examples/`, against `packages/quac/src/tests/firstTierServer.catalogues.json`.
- `tests/test_fixtures.py` compares the layer tree with each fixture's `<name>.server.layers.json`.
- `tests/test_data_assets.py` compares each layer's data asset in the project file's catalogue with the one in each fixture's `<name>.catalogue.json`, and its `quac:` fields with each QGIS example's `expected.json`.
- `tests/test_catalogue_agreement.py` compares every Catalog and Collection `quac:` field and the whole of each Collection's `table:columns` in the project file's catalogue with each fixture's `<name>.catalogue.json`, and with each QGIS example's `expected.json`, listing any field it does not compare as a departure. The fixture `form-settings` holds the form settings the examples show one at a time, and their other forms.
- `tests/test_project_settings.py` does the same for the project's and each layer's settings, such as `quac:related_to`, `quac:filters` and `quac:icon`, and a style's `quac:categorised_field`.
- `tests/test_computed_and_actions.py` checks a layer's virtual fields, Open URL actions and reads of another layer by a key against the values `packages/quac/src/generate/computedAndActions.test.ts` checks the JavaScript against, the column's `type` among them, which an example's `expected.json` does not show.
- `tests/test_parse_measurement.py`, `test_qt_date_format.py`, `test_qt_regex.py`, `test_qgis_expression.py` and `test_sql_feature_filter.py` give each expression module's answers for the inputs in `packages/quac/src/tests/answers/<module>.json`, and compare them with the JavaScript's, which `packages/quac/src/tests/expressionAnswers.test.ts` saved there.
- `tests/test_parse_style.py` does the same for the lines a style draws to another layer's features, with `answers/parseStyle.json`.
- `tests/test_split_catalogue.py` splits each fixture's `<name>.catalogue.json`, and the made-up catalogue in `packages/quac/src/tests/fixtures/split/`, and compares the documents with the ones the JavaScript saved beside it as `<name>.split.json`.

Where a Python function does what its JavaScript counterpart does in a different way, `port-exemptions.json` says so under `departures`, with the reason. A change to the JavaScript under `parse/` or `generate/` that moves a saved catalogue needs the same change here. Adding a field to the first release means its Python, its entry in `declared_fields.json`, and its first-tier example.

## The demo

[`demo/value-labels/`](demo/value-labels/) shows what the catalogue tells a web map that reads a layer over WFS beyond what GetProjectSettings does: GetProjectSettings names a Value Map or Value Relation field's widget, while the catalogue's `quac:values` and `quac:value_relation` give its list or its lookup, and its `quac:display_field` names the display field as WFS does. The QGIS Server workflow runs it.

## Running it

```bash
npm run test:server
```

```bash
python3 packages/quac-qgis-server/build_plugin.py dist
```

```bash
cd packages/quac-qgis-server && python3 -m quac_server ../quac/spec/examples/server-wms-crs/project.qgs https://qgis.example.com/ows
```

```bash
cd packages/quac-qgis-server && python3 -m quac_server --tree ../quac/src/tests/fixtures/qgis/server-groups/groups.qgs
```

The first runs the tests, the Desktop part's included; CI runs them in the `Test` job of `ci.yml`, which `main` requires. The second prints one project's catalogue, and the third its layer tree.

## Inside QGIS Server

`.github/workflows/qgis-server.yml` runs QGIS Server, in the official `qgis/qgis-server` image, on `main` and on each pull request that changes this folder, the fixtures, the examples or the JavaScript it mirrors. `tests/server/quac_spike_harness/` is a QGIS Server plugin used only by that job: it answers `SERVICE=QUACSPIKE&REQUEST=GetLayerTree` with the tree of the project QGIS Server has open, read from its stored text. `tests/server/check_qgis_server.py` lays out the projects and the plugins, asks the server, and compares the harness's answers with the JavaScript's and with QGIS Server's own GetProjectSettings, WFS GetCapabilities and DescribeFeatureType. `tests/server/check_catalogue.py` then checks the catalogue plugin on the same server:

- each served catalogue equals the one `quac_server` builds from the same text with the field types GetProjectSettings reports;
- each passes the leak checks in `tests/leaks.py`, which `tests/test_leaks.py` also runs on every fixture without a server;
- the cache serves a copy only where it may, and builds an edited project again;
- an address holding a password is refused with the failure message alone;
- a newer project's warning reaches the log.

`tests/server/quac_test_access/` is an access-control plugin used only by the job. While a request carries `TESTUSER`, it gives QGIS Server a cache key and refuses what `rules.py` lists for that test person. `check_catalogue.py` compares each person's catalogue with the one their answers give, and with GetProjectSettings for the same person. The run's summary holds both reports.

Reading the job's report:

- The report is printed in the job's log, before QGIS Server's own log, as well as written to the run's summary.
- QGIS's log may say "Permission denied" or "Read-only file system" for a data file a project names, because the job mounts the files read-only. In the runs of 2026-11-06 those layers still opened: the report counted none it could not open. Trust that count, not the warning.
- On QGIS 3.44.15 the step that stores a project in PostgreSQL printed that it had stored it, and GitHub still marked the step failed (2026-11-06). The cause was not found. The step now logs the script's exit code, and the PostgreSQL route is checked whatever that step reports.

## How fast it answers

Measured on 2026-11-07 by the QGIS Server workflow, before QUAC moved to this repository, in milliseconds:

| Layers | QGIS Server | Built for the request | Built with an access key, median of 3 | From the plugin's cache, median of 5 | GetProjectSettings, already answered once, median of 5 |
|---|---|---|---|---|---|
| 50 | 3.44.15 | 29.5 | 27.8 | 11.1 | 11.0 |
| 50 | 4.2.3 | 40.2 | 37.6 | 11.5 | 11.4 |
| 200 | 3.44.15 | 103.5 | 111.6 | 11.1 | 21.1 |
| 200 | 4.2.3 | 154.3 | 151.4 | 11.5 | 21.6 |
| 1000 | 3.44.15 | 705.2 | 659.0 | 12.0 | 87.3 |
| 1000 | 4.2.3 | 910.2 | 840.8 | 14.3 | 94.3 |

What the figures are:

- The projects are generated by `check_qgis_server.py`: point layers in groups of ten, each with 30 fields, all reading one small GeoJSON file.
- Each figure is the time for one `GetCatalogue` request, timed by the job's own client on the same machine as the server, so it holds no network distance.
- QGIS Server already had each project open from the job's earlier checks. "Built for the request" is the plugin's first request for that project, which builds the catalogue and keeps it. "Built with an access key" is a request that an access-control plugin gives a key, which builds the catalogue every time.
- The last column is QGIS Server's own GetProjectSettings for the same project, after its first answer, from the reading-route report in the same run.
- The machines are GitHub's shared ones, and the same job varies between runs: in a run earlier the same day, a catalogue built for 1000 layers took 467.1 on 4.2.3 and 927.4 on 3.44.15. Read the figures as a size, not as the speed of a client's server.

To measure again, run the "QGIS Server" workflow on `main` from the repository's Actions tab, or with the command below. Each server's job summary ends with "Cost of a catalogue request, by project size", and the reading-route report above it has the GetProjectSettings figures. Replace the table and its date together, and link the run.

```bash
gh workflow run qgis-server.yml --ref main
```

## Licence

Copyright 2026 Vectoria Pty Ltd. This folder is free software: you can redistribute it and modify it under the terms of the GNU General Public License as published by the Free Software Foundation, version 2 of the License or (at your option) any later version. It is distributed without any warranty; see [`LICENSE`](LICENSE). The installed plugin carries the same text in `quac/LICENSE`.
