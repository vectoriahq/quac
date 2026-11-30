# `quac:rules_left_out`

**The QGIS settings:** on the Attributes Form tab, **Widget Type** set to Enumeration for `condition`; an enforced constraint expression on `species`; a default value expression on `planted`; and a Value Relation widget on `zone` whose lookup layer, Zones, is not in the project.

**What the project file holds:** `<editWidget type="Enumeration">` with an empty config, written from QGIS's source in the shape the `hidden` example's Hidden widget takes; `<constraint field="species" constraints="4" exp_strength="1">` with its expression `array_length(string_to_array("species", ',')) < 3` in `<constraintExpressions>`; `<default field="planted" expression="make_date(2020, 1, 1)">`; and an `<editWidget type="ValueRelation">` naming the layer `zones_9`, which the project does not hold. The constraint and the Value Relation take the shapes of the `constraint-expression` and `value-relation` examples.

**What the catalogue says:** QUAC does not read an Enumeration widget, and cannot read either expression, and the catalogue has no Collection for Zones. So `condition` lists `{ "rule": "widget", "text": "Enumeration" }`, `species` lists its constraint with its text and `strength: "enforced"`, `planted` lists its default with its text, and `zone` lists `{ "rule": "value_relation" }`, without the lookup's name. None of the four columns carries the rule itself.
