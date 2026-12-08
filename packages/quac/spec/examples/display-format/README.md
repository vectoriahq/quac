# `quac:display_format` and `quac:calendar_popup`

**The QGIS setting:** **Widget Type** set to Date/Time for the date fields `surveyed` and `planted`. For `surveyed`, **Display Format** is set to the custom pattern `d MMM yyyy` and **Calendar popup** is not ticked. `planted` keeps the default display format and the calendar.

**What the project file holds:** `<editWidget type="DateTime">` with `display_format` `d MMM yyyy` and `calendar_popup` false for `surveyed`, and `display_format` `yyyy-MM-dd` and `calendar_popup` true for `planted`.

**What the catalogue says:** the `surveyed` column has `quac:display_format: "d MMM yyyy"`, so its dates show as `5 Mar 2026`, and `quac:calendar_popup: false`, so its date box has no calendar. The `planted` column has `quac:display_format: "yyyy-MM-dd"`, QGIS's default for a date, so its dates show as `2026-03-05`; a calendar writes nothing.
