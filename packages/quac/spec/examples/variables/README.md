# `quac:variables` on the top-level Catalog

**The QGIS setting:** three project variables under **Project Properties → Variables**: `quac_site_name`, set to `Riverside Park`, `site_code`, set to `RP-04`, and `quac_survey_season`, set to `Spring 2026`.

**What the project file holds:** `<properties><Variables>`, in the shape of the `logo` example, which is written from QGIS's source (`QgsProject::setCustomVariables`).

**What the catalogue says:** the top-level Catalog's `quac:variables` holds `quac_site_name` and `quac_survey_season`, with their values, in the project's order. `site_code` is left out, as its name does not start with `quac_`.
