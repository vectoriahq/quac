# `quac:form_items`

**The QGIS setting:** a **Drag and Drop Designer** form on the Attributes Form tab, with a tab named Tree holding, in order, a **Text Widget** named Tree with **Show label** on, the `status` field, a **Spacer Widget** with **Draw horizontal line** ticked, and a group box named Removal, shown only while `"status" = 'Removed'`, which holds an **HTML Widget** named Before you remove a tree and the `removal_reason` field.

**What the project file holds:** an `<attributeEditorTextElement name="Tree" showLabel="1">` whose text is `Tree [% "status" %]`, an `<attributeEditorSpacerElement drawLine="1">` after the `status` field, and an `<attributeEditorHtmlElement name="Before you remove a tree" showLabel="1">` inside the group box, its HTML as the element's text. They are written from `QgsAttributeEditorElement::toDomElement` and each element's `saveConfiguration` in QGIS's `src/core/editform/`, without the `<labelStyle>` QGIS also writes.

**What the catalogue says:** `quac:form_items` lists the three in the form's order. The text comes before every field, so it has no `after`, and carries its label and its expression as written. The spacer follows `status` and draws a line. The HTML also follows `status`, the last field placed before it, with the group box's title in `section` and its expression in `visible_when`, as `removal_reason` has them.
