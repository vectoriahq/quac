# The project's author and abstract on the top-level Catalog

**The QGIS setting:** **Author** and **Abstract** on the Metadata tab of Project Properties, set to `Example Council` and `The street trees the council looks after.`, and, on the QUAC page of Project Properties, the tickbox that names the project's author as the producer of its layers.

**What the project file holds:** `<projectMetadata>`, holding `<author>Example Council</author>` and `<abstract>The street trees the council looks after.</abstract>`. This block is written by hand, not saved by QGIS, which also writes the project's contacts in it. The tickbox is `<properties><quac><catalogue><publish_author type="int">1</publish_author>`, as QGIS 3.44 saves the value the QUAC plugin writes for it.

**What the catalogue says:** the top-level Catalog's `description` is the abstract, and its `providers` lists the author once, as the project's own `producer`. Without the tick, it lists no `providers`. The layer's Collection lists the author among its `providers` too, which this cut-down catalogue does not show.
