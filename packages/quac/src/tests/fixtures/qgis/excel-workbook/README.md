# Excel workbook QGIS fixture

A hand-written project whose tables are sheets of Excel workbooks. It was not saved by QGIS Desktop, and the workbooks are not here.

- **Inspections** reads the sheet of that name, whose first row holds the column names.
- **Kinds** reads a sheet of text alone in the same workbook. QGIS takes its first row as a record, so its fields are `Field1` and `Field2`.
- **Species** names no sheet, so it reads the workbook's first one, with GDAL's `HEADERS=FORCE` option.
