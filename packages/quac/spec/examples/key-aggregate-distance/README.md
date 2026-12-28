# `quac:default`, with the distance to the nearest feature two keys find

**The QGIS setting:** a **Default value** on the Meters layer's `lot_distance` field, `aggregate(layer:='Lots', aggregate:='min', expression:=distance(transform($geometry, 'EPSG:7844', 'EPSG:7899'), transform(geometry(@parent), 'EPSG:4326', 'EPSG:7899')), filter:="lot_no" = attribute(@parent, 'lot_no') AND "area_code" = attribute(@parent, 'area_code'))`, with **Apply default value on update** ticked. A lot's number is unique only within its area, so the filter compares both fields. Meters holds points in `EPSG:4326`, and Lots polygons in `EPSG:7844`.

**What the project file holds:** `<default field="lot_distance" expression="…" applyOnUpdate="1"/>`, the expression's quotes as `&quot;`.

**What the catalogue says:** this example is read with both further forms of a key aggregate asked for (`"keyAggregates": { "severalKeys": true, "distance": true }` in `example.json`), so the `lot_distance` column has `quac:default: { kind: "expression", expression: …, on_update: true }`, the expression as the project wrote it. A reader finds each lot whose `lot_no` and `area_code` both equal the meter's, and gives the distance to the nearest in metres, the unit of `EPSG:7899`: 0 for a meter inside one of them. A meter that no lot matches, or with no geometry, gets NULL, as in QGIS 3.34.4.

Read with `"keyAggregates": true`, which asks for a filter of one pair and no distance, or with none asked for, the column has no default, and `quac:rules_left_out` lists it as `{ "rule": "default", "text": … }`.
