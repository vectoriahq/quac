# `quac:logo_left_out`

**The QGIS setting:** two project variables under **Project Properties → Variables**: `quac_logo`, set to `https://example.test/logo.svg`, an address, and `quac_logo_dark`, set to `images/logo-dark.gif`, a GIF.

**What the project file holds:** `<properties><Variables>`, in the shape of the `logo` example, which is written from QGIS's source (`QgsProject::setCustomVariables`).

**What the catalogue says:** the top-level Catalog links no logo, and lists both variables in `quac:logo_left_out`: `quac_logo` as `not_relative`, since a logo is a file beside the project, and `quac_logo_dark` as `not_an_image`, since a GIF is not one of a logo's file types. Neither value is written.
