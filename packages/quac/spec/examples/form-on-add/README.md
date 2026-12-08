# `quac:form_on_add` on a Collection

**The QGIS setting:** **Hide Form on Add Feature**, picked in the list at the top of the Trees layer's Attributes Form tab.

**What the project file holds:** `<featformsuppress>1</featformsuppress>` in the layer's `<maplayer>`. **Show Form on Add Feature** saves `2`, and QGIS's first choice, which follows each user's own setting, saves `0`.

**What the catalogue says:** the Trees Collection's `quac:form_on_add` is `"hide"`: an application adds a drawn tree without opening its form. `2` gives `"show"`, and `0` writes no field.
