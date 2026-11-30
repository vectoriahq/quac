# `quac:brand_color` on the top-level Catalog

**The QGIS setting:** two colours under **Project Properties → Colors**, a red labelled `Warning` and a teal labelled `Brand`.

**What the project file holds:** `<properties><Palette>`, holding the colours in `<Colors>` and their labels in `<Labels>`, in the same order. QGIS writes each colour as its red, green, blue and opacity from 0 to 255, then its colour model and values, so the teal is `7,122,125,255,rgb:0.0274510,0.4784314,0.4901961,1`. This block is written from QGIS's source (`QgsProject::setProjectColors` and `QgsColorUtils::colorToString`), not saved by QGIS.

**What the catalogue says:** the top-level Catalog's `quac:brand_color` is `#077a7d`, the teal's red, green and blue.
