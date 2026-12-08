# `quac:unique_values`

**The QGIS setting:** **Widget Type** set to Unique Values for the `species` field, with **Editable** unticked, and for the `surveyor` field, with **Editable** ticked.

**What the project file holds:** `<editWidget type="UniqueValues">`, whose config holds `Editable` as `false` for `species` and `true` for `surveyor`.

**What the catalogue says:** the `species` column has `quac:unique_values: {}`: its choices are the values the layer's features already hold in it, and nothing else. The `surveyor` column has `quac:unique_values: { editable: true }`: it takes any typed value, with those values suggested.
