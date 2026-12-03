# `quac:layer_crs` on a Collection

**The source:** a QGIS project's Trees layer, held in EPSG:28355 (`<srs><spatialrefsys><authid>`), exported by the QUAC plugin for QGIS, the one producer of this field, with a GeoParquet copy of its data. Since the first-tier harness reads no plugin, `catalogue.json` holds the Collection the plugin's `plan_publication` wrote for that layer, less its links and `updated`, inside a Catalog.

**What the catalogue says:** the data asset is the GeoParquet copy, whose `proj:code` is EPSG:4326, the coordinate system the copy is written in, and the Collection's `quac:layer_crs` is EPSG:28355, the one QGIS holds the layer in and gives `$x`, `$y` and `$geometry` in.
