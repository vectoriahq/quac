# `quac:title_expression` and `quac:description_expression`

**The QGIS setting:** on the Attributes Form tab, the `condition` field's **Alias** has its data-defined override set to `if("last_inspected" IS NULL, 'Condition', 'Condition at last inspection')`, and its **Comment** has its override set to `'Inspected ' || to_string("last_inspected")`. The form is generated, with no Drag and Drop Designer layout.

**What the project file holds:** a `<dataDefinedFieldProperties>` entry for `condition` whose `dataDefinedAlias` and `dataDefinedCustomComment` properties are active, with those expressions. No QGIS test project saves either property, so this block is written from `QgsEditFormConfig::writeXml`, in the shape QGIS saves the Editable property.

**What the catalogue says:** the `condition` column has `quac:title_expression` and `quac:description_expression` holding the two expressions: the form labels the field and comments on it with what they give for the feature.
