# `quac:qgis_server_hidden`

**The QGIS setting:** in the Attributes Form tab's **QGIS Server** settings for each field, **WFS** unticked for `owner_phone`, **WMS** unticked for `valuation`, and both unticked for `owner_email`.

**What the project file holds:** `configurationFlags` on each `<fieldConfiguration><field>`: `HideFromWfs` for `owner_phone`, `HideFromWms` for `valuation` and `HideFromWms|HideFromWfs` for `owner_email`, as `QgsVectorLayer::writeSymbology` joins the flags. The single-flag lines are copied from the QGIS project fixture `server-publishing`; the joined one follows QGIS's source.

**What the catalogue says:** `owner_phone` has `quac:qgis_server_hidden: ["wfs"]`, `valuation` has `["wms"]` and `owner_email` has `["wms", "wfs"]`. QGIS Server leaves those values out of the services named, so an application that serves the layer's features itself leaves them out too. `parcel_id` has no such field. The catalogue QGIS Server serves for this project has no column for any of the three hidden fields.
