# `quac:multiline`

**The QGIS setting:** a **Text Edit** widget with **Multiline** ticked for the `notes` field, and left unticked for `species`, on the Attributes Form tab.

**What the project file holds:** `<editWidget type="TextEdit">` with `<Option type="bool" value="true" name="IsMultiline"/>` for `notes`, and with `value="false"` for `species`.

**What the catalogue says:** the `notes` column has `quac:multiline: true`: the form gives it a text box of several lines. The `species` column has no such field.
