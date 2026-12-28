# `quac:default`, with an aggregate of another layer's features found by a key

**The QGIS setting:** a **Default value** on the Properties layer's `parcel_count` field, `aggregate(layer:='Parcel links', aggregate:='count', expression:="parcel_pfi", filter:="property_pfi" = attribute(@parent, 'property_pfi'))`, with **Apply default value on update** unticked. The Parcel links layer is a table with no geometry, and each of its rows holds a property's identifier in `property_pfi` and a parcel's in `parcel_pfi`.

**What the project file holds:** `<default field="parcel_count" expression="…" applyOnUpdate="0"/>`, the expression's quotes as `&quot;`.

**What the catalogue says:** this example is read with key aggregates asked for (`"keyAggregates": true` in `example.json`), so the `parcel_count` column has `quac:default: { kind: "expression", expression: …, on_update: false }`, the expression as the project wrote it. A reader counts the rows of Parcel links whose `property_pfi` equals the new property's `property_pfi`; a property whose `property_pfi` is NULL gets 0, as in QGIS 3.34.4.

Read without key aggregates asked for, which is how a producer reads a project unless its caller says otherwise, the column has no default, and `quac:rules_left_out` lists it as `{ "rule": "default", "text": … }`.
