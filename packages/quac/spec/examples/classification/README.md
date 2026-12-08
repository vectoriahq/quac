# `quac:values` from a Classification widget

**The QGIS setting:** **Widget Type** set to Classification for the `priority` field, on a layer whose active style is **Categorized** with four categories. The `<categories>` block is copied from a style QGIS saved, in `packages/quac/src/tests/fixtures/qgis/graffiti/graffiti.qgs`.

**What the project file holds:** `<editWidget type="Classification">`, which has no settings of its own, and the active style's `<renderer-v2 type="categorizedSymbol">`, with one `<category>` per category, each with its `value` and `label`.

**What the catalogue says:** the `priority` column has `quac:values` listing the four categories in the style's order, each with its `value` and its `label`, as QGIS's Classification widget lists them.
