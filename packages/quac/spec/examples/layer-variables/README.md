# `quac:variables` on a Collection

**The QGIS setting:** four variables under **Variables** in the Trees layer's Layer Properties: `quac_survey_team` set to `North crew`, `quac_icon` set to `tabler:tree`, `site_code` set to `RP-04`, and `quac_review_due` set to `2027-03-01`.

**What the project file holds:** the layer's `variableNames` and `variableValues` custom properties, holding the four names and their values in the same order.

**What the catalogue says:** the Trees Collection's `quac:variables` holds `quac_survey_team` and `quac_review_due`, as the layer holds them. `site_code` doesn't start with `quac_`, so it is left out. `quac_icon` is read as the Collection's `quac:icon`, as it is without this field, so it is left out of `quac:variables` too.
