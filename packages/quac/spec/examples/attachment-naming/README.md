# `quac:attachment`: naming and photo sizes

**The QGIS settings:** two Attachment fields showing images, `photo` and `photo_after`. On the QField tab of Project Properties, QFieldSync names a new `photo` file by `'DCIM/trees_' || "tree_id" || '_' || format_date(now(),'yyyyMMddhhmmsszzz') || '.{extension}'`, and **Maximum image width/height** is 2000. On the Mergin Maps tab, the photo naming for `photo_after` is `'DCIM/after_' || "tree_id"`, and **Photo quality** is Medium.

**What the project file holds:** the layer custom property `QFieldSync/attachment_naming`, a JSON object holding the `photo` expression; `<properties><qfieldsync><maximumImageWidthHeight>` 2000; and `<properties><Mergin>` holding `PhotoQuality` 2 and `PhotoNaming/trees_1/photo_after`.

**What the catalogue says:** `photo` has `naming` set to QFieldSync's expression; `photo_after` has `naming` set to the Mergin Maps expression followed by `|| '.{extension}'`, as the Mergin Maps app adds the file's extension itself. Both have `max_long_side: 2000`, from QFieldSync, and `max_short_side: 1500`, Mergin Maps' Medium.
