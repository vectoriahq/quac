# `quac:form_section_collapsed`

**The QGIS setting:** a **Drag and Drop Designer** form on the Attributes Form tab, with a tab named Tree holding `status` and a group box named Removal, which holds `removal_reason`. The group box has **Collapsed** ticked.

**What the project file holds:** an `<attributeEditorContainer name="Tree" type="Tab" collapsed="0">` holding the `status` field and an `<attributeEditorContainer name="Removal" type="GroupBox" showLabel="1" collapsed="1">`, which holds `removal_reason`.

**What the catalogue says:** the `removal_reason` column has `quac:form_section: ["Tree", "Removal"]` and `quac:form_section_collapsed: [false, true]`: of the titles around it, the group box Removal starts closed. The `status` column, inside the tab alone, has no `quac:form_section_collapsed`.
