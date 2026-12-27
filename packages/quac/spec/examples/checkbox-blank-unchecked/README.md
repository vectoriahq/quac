# `quac:checkbox` with an empty Unchecked state

**The QGIS setting:** **Widget Type** set to Checkbox for the text field `heritage`, with `Y` as the checked state and the unchecked state left empty.

**What the project file holds:** `<editWidget type="CheckBox">` with `CheckedState` `Y` and an `UncheckedState` whose value is empty text.

**What the catalogue says:** the `heritage` column has `quac:checkbox: { checked: "Y", unchecked: "" }`: the field holds `Y` where the box is ticked, and an unticked box empties it, so a blank field reads as unticked. A checkbox whose two states are both empty writes neither.
