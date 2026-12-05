# `quac:constraints`, with a lookup of another layer by a key

**The QGIS setting:** an **Expression** constraint on the Pipes layer's `us_level` field, `"us_level" >= attribute(get_feature('Pits', 'pit_no', "up_pit_no"), 'floor_level')`, described as `Not below the floor of the upstream pit`, with **Enforce expression constraint** ticked. A pipe names its upstream pit by number in `up_pit_no`; the Pits layer holds each pit's number in `pit_no` and its floor in `floor_level`.

**What the project file holds:** `<constraint field="us_level" constraints="4" exp_strength="1"/>`, and the expression in `<constraintExpressions>`, in the `exp` attribute, its `>` escaped as `&gt;` and its quotes as `&quot;`.

**What the catalogue says:** this example is read with key lookups asked for (`"keyLookups": true` in `example.json`), so the `us_level` column has `quac:constraints: { expression: { expression: "\"us_level\" >= attribute(get_feature('Pits', 'pit_no', \"up_pit_no\"), 'floor_level')", description: "Not below the floor of the upstream pit", strength: "enforced" } }`. A reader finds the first pit whose `pit_no` equals the pipe's `up_pit_no` and compares the pipe's `us_level` with that pit's `floor_level`; a pipe that names no pit gives NULL for the pit's `floor_level`, which a comparison with `>=` does not meet, as in QGIS 3.44.14.

Read without key lookups asked for, which is how a producer reads a project unless its caller says otherwise, the column has no constraint expression, and `quac:rules_left_out` lists it as `{ "rule": "constraint", "text": …, "strength": "enforced" }`.
