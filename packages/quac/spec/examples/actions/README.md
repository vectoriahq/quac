# `quac:actions` on a Collection

**The QGIS setting:** two actions under **Actions** in the Pipes layer's Layer Properties. **Open drawing** has the type **Open URL** and the action text `[% 'https://files.example.test/drawings/' || "drawing_ref" || '.pdf' %]`. **Show the drawing's reference** has the type **Python**.

**What the project file holds:** the layer's `<attributeactions>`, with an `<actionsetting>` for each action. Open drawing's has `type="5"`, QGIS's number for Open URL, its name in `name` and its text in `action`, the quotes escaped as `&quot;`. The Python action's has `type="1"`.

**What the catalogue says:** the Pipes Collection's `quac:actions` is `[{ "name": "Open drawing", "address": "[% 'https://files.example.test/drawings/' || \"drawing_ref\" || '.pdf' %]" }]`: the address as written, unfilled. A reader fills it in for a feature as it fills a map tip, which for a pipe whose `drawing_ref` is `D-104` gives `https://files.example.test/drawings/D-104.pdf`. The Python action is left out, as every type but Open URL is.
