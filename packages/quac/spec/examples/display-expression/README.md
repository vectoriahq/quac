# `quac:display_expression`

**The QGIS setting:** **Display Name** on the Display tab of Layer Properties, set to the expression `"tree_id" || ' ' || "species"`.

**What the project file holds:** `<previewExpression>"tree_id" || ' ' || "species"</previewExpression>`. QGIS saves the display name as an expression; one that is not a single field in double quotes is written as it stands.

**What the catalogue says:** the Trees Collection's `quac:display_expression` is `"tree_id" || ' ' || "species"`, and it has no `quac:display_field`. A display name that names a single field gives `quac:display_field` instead ([display-field](../display-field/)).
