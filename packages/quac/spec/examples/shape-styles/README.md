# `quac:geometry_type` and `quac:geometry_filter` for per-shape layers

**The QGIS setting:** none to tick. Adding a GeoJSON file that holds points, lines and polygons, QGIS asks which geometry types to add and makes a layer per type, in a group; this project kept all three, each drawn with a style of its own.

**What the project file holds:** three layers over `./annotations.geojson`, whose data sources end `|geometrytype=Point`, `|geometrytype=LineString` and `|geometrytype=Polygon`, each with its own `<renderer-v2>`: a marker, a line and a fill. The project is QUAC's per-shape test fixture, `packages/quac/src/tests/fixtures/qgis/geometry-sublayers/annotations.qgs`.

**What the catalogue says:** one Collection for the three layers, in place of their group. Its data asset has no `quac:geometry_filter`, as it holds the whole file. Its summaries list each layer's type, `quac:geometry_type: ["Point", "Line", "Polygon"]`. Its style, `default`, is three assets, one per layer, each carrying its layer's shape as `quac:geometry_filter`: `["Point"]`, `["LineString"]` and `["Polygon"]`.
