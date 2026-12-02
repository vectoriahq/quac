# `quac:form_section`

**The QGIS setting:** a **Drag and Drop Designer** form on the Attributes Form tab, with a tab named Tree holding `status` and a group box named Removal, which holds `removal_reason`.

**What the project file holds:** an `<attributeEditorContainer name="Tree" type="Tab">` holding the `status` field and an `<attributeEditorContainer name="Removal" type="GroupBox" showLabel="1">`, which holds `removal_reason`.

**What the catalogue says:** the `status` column has `quac:form_section: ["Tree"]` and the `removal_reason` column has `quac:form_section: ["Tree", "Removal"]`: the titles the form shows around each field, outermost first.
