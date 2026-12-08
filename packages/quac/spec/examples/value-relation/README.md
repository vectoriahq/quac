# `quac:value_relation`

**The QGIS setting:** **Widget Type** set to Value Relation for the Trees layer's `species` field, with the Species layer, **Key column** `code`, **Value column** `common_name`, **Group column** `family` with **Display group name** ticked, **Description** `"genus"`, **Use completer** ticked with **Only match from the beginning of the string** unticked, and **Order By** set to **Value**.

**What the project file holds:** `<editWidget type="ValueRelation">` with `Layer` `species_1`, `Key` `code`, `Value` `common_name`, `OrderByValue` true, `Group` `family`, `DisplayGroupName` true, `Description` `"genus"`, `NofColumns` 1, `UseCompleter` true and `CompleterMatchFlags` 1 (`Qt::MatchContains`).

**What the catalogue says:** the `species` column has `quac:value_relation: { collection: "species_1", key: "code", value: "common_name", order_by: "value", group: "family", display_group_name: true, description: "\"genus\"", completer: "contains" }`: its choices are the Species records, storing `code` and showing `common_name`, grouped under each record's `family` with the family's name shown, each described by its `genus`, and searched by typing text found anywhere in a name. `NofColumns` is 1, its default, so no `columns` is written.
