# `quac:relation_reference`

**The QGIS setting:** **Widget Type** set to Relation Reference for the Inspections layer's `tree_id` field, with the Inspections relation chosen, **Allow NULL value** unticked and a **Filter expression** of `"planted" < 2020`.

**What the project file holds:** `<editWidget type="RelationReference">` with `Relation` `tree_inspections`, `AllowNULL` false and `FilterExpression` `"planted" < 2020`.

**What the catalogue says:** the `tree_id` column has `quac:relation_reference: { relation: "tree_inspections", filter: "\"planted\" < 2020" }`: it is filled by picking a Trees feature planted before 2020, and it may not be left blank. The relation is the one the Collection's `quac:related_to` names.
