# `quac:left_out` on the top-level Catalog

**The source:** a QGIS project of three layers, written out by the QUAC plugin for QGIS, the one producer of this field, into the project's own folder: Trees, read from `./trees.geojson` in that folder; Assets, read from a PostgreSQL table; and Paths, read from `../Shared data/paths.geojson`, outside it. Since the first-tier harness reads no plugin, `catalogue.json` is the root document the plugin's `plan_publication` wrote for that project, as it wrote it.

**What the catalogue says:** the top-level Catalog links Trees, and lists the other two layers in `quac:left_out`, each with the id its Collection would have had, its title and why it was left out: Assets as `not_a_file`, as its data is in a database, and Paths as `outside_folder`, as its file is outside the chosen folder.
