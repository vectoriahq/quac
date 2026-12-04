# `quac:computed`

**The QGIS setting:** a **virtual field** named `grade` on the Pipes layer, added in the Field Calculator with **Create virtual field** ticked: a decimal number worked out as `("us_level" - "ds_level") / $length`, with the alias `Grade`.

**What the project file holds:** `<expressionfields>` with one `<field name="grade" type="6" typeName="double precision">`, its `expression` attribute holding the expression with its quotes escaped as `&quot;`. `type` 6 is Qt's number for a decimal number. QGIS also lists the field in `<fieldConfiguration>` and `<aliases>`, as it lists a stored field.

**What the catalogue says:** the `grade` column has `quac:computed: { expression: "(\"us_level\" - \"ds_level\") / $length" }`, the expression as QGIS wrote it before escaping, and `quac:editable: false`: a reader shows the value and never writes it. Its `title` is `Grade` and its `type` is `double`. The `us_level` and `ds_level` columns, which the data stores, have neither field.
