# `quac:not_applicable`

**The QGIS setting:** a layer variable named `quac_not_applicable_height`, set to `-9999` under **Variables** in the Trees layer's Layer Properties. The variable is QUAC's own; QGIS's own form has no such setting.

**What the project file holds:** the layer's `variableNames` and `variableValues` custom properties, holding `quac_not_applicable_height` and `-9999`.

**What the catalogue says:** the `height` column has `quac:not_applicable: "-9999"`: a feature whose `height` holds -9999 has no height to record. The value is text, as the variable holds it.
