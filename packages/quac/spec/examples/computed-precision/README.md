# `quac:length` and `quac:precision` on a computed column

**The QGIS setting:** a **virtual field** named `area_ha` on the Parcels layer, a decimal number worked out as `"area_m2" / 10000`, made with a length of 10 and a precision of 2, as `QgsVectorLayer.addExpressionField` makes it from a plugin or a script. The Field Calculator's dialog leaves a virtual decimal field's length and precision unset.

**What the project file holds:** `<expressionfields>` with one `<field name="area_ha" type="6" typeName="double precision" length="10" precision="2">`, its `expression` attribute holding the expression with its quotes escaped as `&quot;`.

**What the catalogue says:** the `area_ha` column has `quac:length: 10` and `quac:precision: 2` beside `quac:computed`. QGIS holds the field's value rounded to 2 places, a half away from zero, so for a parcel whose `area_m2` is `12345` it holds and shows `1.23`, and its exports write `1.23`, where a virtual field of precision 0 holds `1.2345`. The `area_m2` column, which the data stores, has neither field: GeoJSON defines no sizes.
