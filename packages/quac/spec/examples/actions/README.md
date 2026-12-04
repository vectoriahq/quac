# `quac:actions` on a Collection

**The QGIS setting:** three actions under **Actions** in the Pipes layer's Layer Properties.

- **Open drawing** has the type **Open URL**, the action text `[% 'https://files.example.test/drawings/' || "drawing_ref" || '.pdf' %]`, the **Short Name** `Drawing`, QGIS's built-in open icon as its **Icon**, and the **Action Scopes** **Canvas** and **Feature** ticked.
- **Report a fault** has the type **Open URL**, the action text `https://faults.example.test/new?pipe=[% "drawing_ref" %]`, a web address as its **Icon**, no Short Name, no Action Scope ticked, and **Enable only when editable** ticked.
- **Show the drawing's reference** has the type **Python**.

**What the project file holds:** the layer's `<attributeactions>`, with an `<actionsetting>` for each action. Open drawing's has `type="5"`, QGIS's number for Open URL, its name in `name`, its text in `action`, the quotes escaped as `&quot;`, `shortTitle="Drawing"`, `icon=":/images/themes/default/mActionOpen.svg"` and an `<actionScope>` for each scope. Report a fault's has `type="5"`, `icon="https://icons.example.test/fault.svg"`, `isEnabledOnlyWhenEditable="1"` and no `<actionScope>`. The Python action's has `type="1"`.

**What the catalogue says:** the Pipes Collection's `quac:actions` lists the two Open URL actions in order, each address as written, unfilled. A reader fills one in for a feature as it fills a map tip, which for a pipe whose `drawing_ref` is `D-104` gives `https://files.example.test/drawings/D-104.pdf`. Open drawing has `short_name: "Drawing"`, its icon as written and `scopes: ["Canvas", "Feature"]`. Report a fault has its icon as written, `scopes: ["Canvas", "Field", "Feature"]`, which is how QGIS reads an action saved with no scope, and `editable_only: true`. The Python action is left out, as every type but Open URL is.
