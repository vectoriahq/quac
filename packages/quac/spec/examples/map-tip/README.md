# `quac:map_tip` on a Collection

**The QGIS setting:** **Enable Map Tips** ticked and an **HTML Map Tip** of `<h3>[% "species" %]</h3><p>Planted [% format_date("planted", 'd MMM yyyy') %]</p>` under **Display** in the Trees layer's Layer Properties.

**What the project file holds:** the layer's `<mapTip enabled="1">`, holding the template, its markup escaped as XML escapes it.

**What the catalogue says:** the Trees Collection's `quac:map_tip` is the template as written, unfilled, markup and expressions included.
