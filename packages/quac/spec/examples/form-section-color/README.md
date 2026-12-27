# `quac:form_section_color`

**The QGIS setting:** a **Drag and Drop Designer** form on the Attributes Form tab, with a tab named Tree holding `status` and a group box named Removal, which holds `removal_reason`. The group box has a yellow **Background color**. The tab has none.

**What the project file holds:** an `<attributeEditorContainer name="Tree" type="Tab">` holding the `status` field and an `<attributeEditorContainer name="Removal" type="GroupBox" showLabel="1" backgroundColor="#ffff99">`, which holds `removal_reason`.

**What the catalogue says:** the `removal_reason` column has `quac:form_section: ["Tree", "Removal"]` and `quac:form_section_color: [null, "#ffff99"]`: of the titles around it, the tab Tree has no colour and the group box Removal is yellow. The `status` column, inside the tab alone, has no `quac:form_section_color`.
