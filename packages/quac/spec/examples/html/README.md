# `quac:html`

**The QGIS setting:** a **Text Edit** widget with **Multiline** and **HTML** both ticked for the `notes` field, and with **HTML** ticked but **Multiline** not for `species`, on the Attributes Form tab.

**What the project file holds:** `<editWidget type="TextEdit">` with `IsMultiline` and `UseHtml` both true for `notes`, and with `IsMultiline` false and `UseHtml` true for `species`.

**What the catalogue says:** the `notes` column has `quac:html: true` beside `quac:multiline: true`: the form shows and stores its text as HTML. The `species` column has neither, as QGIS gives a one-line box of plain text whatever HTML says.
