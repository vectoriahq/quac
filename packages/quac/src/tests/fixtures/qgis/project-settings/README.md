# Project settings QGIS fixture

A made-up project holding the project- and layer-level settings a catalogue carries, and the cases where one names a layer the catalogue does not hold. `settings.qgs` has:

- a point layer marked Private, with an embedded legend placeholder image, a layer icon, field icons named several ways, a Color widget, an added message, and three named styles, the applied one categorised and another graduated;
- a table of inspections that is the child of four relations, of which only the two whose parent the catalogue holds reach it, and one relation with no field pair, which is skipped;
- a layer the project leaves out of WMS, which is also the initial active layer and the parent of one relation and the layer of one filter, all of which the catalogue drops;
- an ArcGIS FeatureServer layer with a `sql=` filter, and a WFS layer whose `srsname` is blank;
- Mergin Maps filters: two kept, one `Text` filter, one on a field the layer does not have, one with a blank `sql_expression`, and one on the left-out layer.
- the project's metadata: an author, keywords in two vocabularies sharing one, and four contacts: an originator, a distributor with neither a name nor an organisation, which is skipped, a distributor, and a second distributor whose Role is typed `Distributor`; and two links, a map service's and then a web page's, whose Format alone says it is HTML;
- each layer's metadata, one licence case each: Trees an SPDX identifier with spaces around it, its own keywords and its own contact with another Role; Inspections a licence's web address and nothing else of its own, so it takes the project's keywords and contacts; Parcels an SPDX identifier in lower case, an attribution, and two contacts of its own, a distributor with no email and an owner; Parks a blank licence, then free text, then a web address, of which the first that is not blank counts, its own keyword, and its own link to a web page whose MIME type is `text/html` with a charset.
- QGIS Server descriptions, which only the server route reads: the project's Abstract under Service capabilities, with spaces around it, and Trees' own Abstract and Keyword list under Layer Properties ▸ QGIS Server, one value holding two keywords split by a comma, one with spaces around it and one a repeat.

The data files it names are not here: the fixture is read from its text alone. Its layer ids have the shape QGIS writes, a name and a long suffix: QGIS Server 3.44 and 4.2 left this fixture's layers out of GetCapabilities while their ids were as short as `trees_1`, and QGIS Server 3.34 does the same to a layer whose data file is missing when its id is shorter than 11 characters. Tests read the files saved beside it; change them only when the tested parser or catalogue contract changes.
