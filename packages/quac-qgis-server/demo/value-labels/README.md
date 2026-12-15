# Value labels over WFS

A web map that reads a QGIS Server layer over WFS, to draw it in the browser, list its features in a table or filter them, learns about the layer's fields from GetProjectSettings. For a coded field, a Value Map or a Value Relation, GetProjectSettings says which widget the field has but not what its codes mean, so the web map shows `SW` where QGIS shows *Swing*. The QUAC catalogue says what they mean. This demo shows the difference on a small project with invented data.

## What the catalogue adds to GetProjectSettings

This is all GetProjectSettings says about the fields of the demo's Playground equipment layer, as QGIS Server 4.2 gives it. QGIS Server 3.44 gives the same attributes in another order.

```xml
<Layer displayField="Asset ID" expanded="1" geometryType="Point" opacity="1" queryable="1" visibilityChecked="1" visible="1">
  <Name>Playground equipment</Name>
  <Attributes>
    <Attribute alias="Asset ID" comment="" editType="" length="0" name="asset_id" precision="0" type="QString" typeName="String"/>
    <Attribute alias="Equipment" comment="" editType="ValueMap" length="0" name="equipment" precision="0" type="QString" typeName="String"/>
    <Attribute alias="Condition" comment="" editType="ValueMap" length="0" name="condition" precision="0" type="int" typeName="Integer"/>
    <Attribute alias="Supplier" comment="" editType="ValueRelation" length="0" name="supplier" precision="0" type="QString" typeName="String"/>
    <Attribute alias="Year installed" comment="" editType="" length="0" name="installed" precision="0" type="int" typeName="Integer"/>
  </Attributes>
  <!-- the layer's other elements left out -->
</Layer>
```

For each of the three coded fields, `editType` is the whole story. `ValueMap` and `ValueRelation` name the widget, but nothing says which codes the field holds, what each one means, or which layer a Value Relation looks them up in. The layer's `displayField` is `Asset ID`, the field's alias, while WFS names the field `asset_id`.

This is the layer's Collection in the QUAC catalogue, cut down to its display field and its columns:

```json
{
  "id": "Playground equipment",
  "quac:display_field": "asset_id",
  "table:columns": [
    {"name": "asset_id", "title": "Asset ID", "type": "string", "data_type": "other"},
    {"name": "equipment", "title": "Equipment", "quac:values": [{"value": "SW", "label": "Swing"}, {"value": "SL", "label": "Slide"}, {"value": "CF", "label": "Climbing frame"}, {"value": "SR", "label": "Spring rocker"}], "type": "string", "data_type": "other"},
    {"name": "condition", "title": "Condition", "quac:values": [{"value": "1", "label": "Good"}, {"value": "2", "label": "Fair"}, {"value": "3", "label": "Poor"}, {"value": "4", "label": "Closed for repair"}, {"value": "", "label": "Not inspected"}], "type": "int", "data_type": "int32"},
    {"name": "supplier", "title": "Supplier", "quac:value_relation": {"collection": "Suppliers", "key": "code", "value": "name", "order_by": "value"}, "type": "string", "data_type": "other"},
    {"name": "installed", "title": "Year installed", "type": "int", "data_type": "int32"}
  ]
}
```

Side by side, for each coded field and the display field:

| Layer | Field | GetProjectSettings | QUAC catalogue |
|---|---|---|---|
| Playground equipment | `equipment` | `editType="ValueMap"` | `quac:values`: `"SW"` Swing, `"SL"` Slide, `"CF"` Climbing frame, `"SR"` Spring rocker |
| Playground equipment | `condition` | `editType="ValueMap"` | `quac:values`: `"1"` Good, `"2"` Fair, `"3"` Poor, `"4"` Closed for repair, `""` Not inspected |
| Playground equipment | `supplier` | `editType="ValueRelation"` | `quac:value_relation`: stores `code` and shows `name` from the layer Suppliers |
| Playground equipment | display field | `Asset ID` | `quac:display_field`: `asset_id` |

- **A Value Map's list.** The column's `quac:values` holds the list as `{ value, label }`, a blank entry included.
- **A Value Relation's lookup.** The column's `quac:value_relation` names the lookup layer by its WMS name, which is the id of its Collection, and the lookup's fields stored (`key`) and shown (`value`). The web map reads the lookup over WFS once, keeps the stored value for filtering, joining and editing, and shows its label.
- **A display field WFS can use.** A WFS client cannot match GetProjectSettings' `Asset ID` with any field WFS gives. The catalogue's `quac:display_field` is `asset_id`, the name WFS uses, and the alias is the column's `title`.
- **Only what the person asking may see.** The plugin leaves `quac:value_relation` out where QGIS Server does not serve the lookup, where the lookup uses a field the project hides, or, with an access-control plugin, where the person asking may not read the lookup or see its fields.

Without the catalogue, the usual workaround is a virtual field holding a `CASE` expression, or a join, for each coded field, kept in step with the widget by hand.

## What a web map gets for the features

The same run reads the layer's features over WFS and turns each stored value into its label through the catalogue:

| Feature | Equipment | Condition | Supplier |
|---|---|---|---|
| PG-001 | `"SW"` → Swing | `1` → Good | `"ACM"` → Acme Play |
| PG-002 | `"SL"` → Slide | `2` → Fair | `"EXO"` → Example Outdoor Co |
| PG-003 | `"CF"` → Climbing frame | `4` → Closed for repair | `"ACM"` → Acme Play |
| PG-004 | `"SR"` → Spring rocker | `null` → Not inspected | `"EXO"` → Example Outdoor Co |

Each label is the one WMS GetFeatureInfo gives for the same feature. GetFeatureInfo is the one place QGIS Server applies the widgets itself: it passes each value through the widget's formatter (`QgsRenderer::replaceValueMapAndRelation`, `src/server/services/wms/qgswmsrenderer.cpp`, `qgis/QGIS@master`, read 2026-11-17). But it answers for the features under one click on a WMS map, so it cannot fill a table, a filter's choices or an edit form. WFS GetFeature gives the stored values, and the catalogue gives the labels to go with them.

## The project

`playgrounds.qgs` has two layers, published for WMS and WFS:

- **Playground equipment**, points in `equipment.geojson`:

  | Field | Widget |
  |---|---|
  | `equipment`, text | Value Map: `SW` Swing, `SL` Slide, `CF` Climbing frame, `SR` Spring rocker |
  | `condition`, whole number | Value Map: `1` Good, `2` Fair, `3` Poor, `4` Closed for repair, blank Not inspected |
  | `supplier`, text | Value Relation to Suppliers, storing `code` and showing `name` |

- **Suppliers**, records with no geometry in `suppliers.geojson`: `code` and `name`.

## Running it

`show_value_labels.py` asks a QGIS Server for the project's GetProjectSettings, QUAC catalogue, WFS GetFeature and WMS GetFeatureInfo, and prints the GetProjectSettings and catalogue excerpts and the two tables above. For a Value Relation it reads the lookup layer over WFS, as a web map would. Where a label read through the catalogue differs from GetFeatureInfo's, the cell gives both and the script exits with 1. It uses Python's standard library only.

```bash
python3 packages/quac-qgis-server/build_plugin.py dist
```

Install the zip's `quac/` folder in the server's plugins folder, put this folder's `playgrounds.qgs`, `equipment.geojson` and `suppliers.geojson` where the server can read them, and then:

```bash
python3 packages/quac-qgis-server/demo/value-labels/show_value_labels.py https://qgis.example.test /srv/qgis/playgrounds.qgs
```

The QGIS Server workflow, `.github/workflows/qgis-server.yml`, runs it on QGIS Server 3.44 and 4.2 and adds its output to the run's summary. The plugin has served `quac:values` and `quac:value_relation` since version 0.2.0.

## Reading the catalogue in a client

- **Compare as text.** WFS gives `condition` as the number `1`; the list holds the text `"1"`, as QGIS saves it. QGIS compares a value with the list as text, and so does the script.
- **A blank is `""`.** WFS gives a blank `condition` as `null`; the list's blank entry has the value `""`.
- **A Value Relation needs its lookup on WFS.** To read the lookup's records, the application needs the lookup published for WFS, as Suppliers is here. Its Collection's `quac:qgis_server_wfs_type_name` gives the name to ask WFS for.
