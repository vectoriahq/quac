# `quac:show_label`

**The QGIS setting:** a **Drag and Drop Designer** form on the Attributes Form tab placing `species` and `notes`, with **Show label** unticked for `notes`.

**What the project file holds:** `<attributeEditorField name="species" showLabel="1">` and `<attributeEditorField name="notes" showLabel="0">`.

**What the catalogue says:** the `notes` column has `quac:show_label: false`: the form shows its value without its name. The `species` column has none, as QGIS shows its label.
