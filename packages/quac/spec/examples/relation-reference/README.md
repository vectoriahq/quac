# `quac:relation_reference`

**The QGIS setting:** **Widget Type** set to Relation Reference for the Inspections layer's `tree_id` field, with the Inspections relation chosen, **Allow NULL value** unticked, **On map identification (for geometric layers only)** ticked, the **Filters** group on with a **Filter expression** of `"planted" < 2020` and `species` as its one filter field, and **Order By** set to `"planted"` with **Descending order** ticked.

**What the project file holds:** `<editWidget type="RelationReference">` with `Relation` `tree_inspections`, `AllowNULL` false, `MapIdentification` true, `FilterExpression` `"planted" < 2020`, a `FilterFields` string list holding `species`, `OrderExpression` `"planted"` and `OrderDescending` true. The widget's other options are left at QGIS's defaults.

**What the catalogue says:** the `tree_id` column has `quac:relation_reference: { relation: "tree_inspections", filter: "\"planted\" < 2020", filter_fields: ["species"], order_expression: "\"planted\"", descending: true, map_identification: true }`: it is filled by picking a Trees feature planted before 2020, listed from the latest planted, narrowed by a species picked first or picked on the map, and it may not be left blank. The relation is the one the Collection's `quac:related_to` names.
