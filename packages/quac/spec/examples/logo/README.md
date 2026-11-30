# The logo, as `icon` links, and `quac:theme`

**The QGIS setting:** two project variables under **Project Properties → Variables**: `quac_logo`, set to `images/logo.svg`, and `quac_logo_dark`, set to `images/logo-dark.svg`, each a path relative to the project file.

**What the project file holds:** `<properties><Variables>`, holding the variables' names in `<variableNames>` and their values in `<variableValues>`, in the same order. This block is written from QGIS's source (`QgsProject::setCustomVariables`), not saved by QGIS.

**What the catalogue says:** the top-level Catalog links `./images/logo.svg` with `rel: "icon"`, and `./images/logo-dark.svg` with `rel: "icon"` and `quac:theme: "dark"`, each with the media type `image/svg+xml`.
