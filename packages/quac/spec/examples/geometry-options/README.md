# `quac:geometry_options` on a Collection

**The QGIS setting:** these settings on the Parcels layer's Digitizing tab:
- **Geometry precision** set to `0.0001`, which ticks and locks **Remove duplicate nodes**;
- **Is Valid** ticked under **Geometry checks**;
- **Gap** ticked under **Topology checks**, with **Allowed Gaps** ticked, the Easements layer and a buffer of `0.00001`.

The Easements layer keeps QGIS's defaults.

**What the project file holds:** Parcels's `<geometryOptions removeDuplicateNodes="1" geometryPrecision="0.0001">`. Its `<activeChecks>` lists `QgsIsValidCheck` and `QgsGeometryGapCheck`, and its `<checkConfiguration>` holds the Gap check's `allowedGapsEnabled`, `allowedGapsLayer` (`easements_1`) and `allowedGapsBuffer`. The Easements layer holds the empty block every QGIS layer saves.

**What the catalogue says:** the Parcels Collection's `quac:geometry_options` is `{ precision: 0.0001, remove_duplicate_nodes: true, checks: ["QgsIsValidCheck", "QgsGeometryGapCheck"], allowed_gaps: { collection: "easements_1", buffer: 0.00001 } }`. The Easements Collection has no such field.
