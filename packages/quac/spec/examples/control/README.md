# `quac:control`

**The QGIS setting:** a layer variable named `quac_control_species`, set to `buttons` under **Variables** in the Trees layer's Layer Properties. The variable is QUAC's own; QGIS's own form does not read it.

**What the project file holds:** the layer's `variableNames` and `variableValues` custom properties, holding `quac_control_species` and `buttons`.

**What the catalogue says:** the `species` column has `quac:control: "buttons"`: the edit form draws the field's choices as buttons. `dropdown` asks for a drop-down list, and `suggestions` for a list that also accepts typed text.
