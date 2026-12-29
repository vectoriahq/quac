# Online files QGIS fixture

A hand-written project whose layers read files through GDAL's path prefixes. It was not saved by QGIS Desktop, and its `data.example.test` addresses serve nothing.

- **Kinds** reads a CSV online, `CSV:/vsicurl_streaming/https://…/export?format=csv&tab=0`. The address has no `.csv` in its file name, so the `CSV:` prefix alone gives the format.
- **Contacts** reads a CSV beside the project whose name ends in `.txt`, `CSV:./data/contacts.txt`.
- **Trails** reads a GeoJSON file online through `/vsicurl_streaming/`, and **Gates** reads one through `/vsicurl/`.
