# `quac:attachment` with external storage and display settings

**The QGIS setting:** **Widget Type** set to Attachment for the `photo` field, with these settings:
- **Storage type** set to WebDAV, with **Store URL** `https://files.example.test/trees/` and an authentication picked under **Authentication**;
- **Use a hyperlink for document path (read-only)** ticked, and **Display the full path** left unticked;
- **Display button to open file dialog** unticked;
- the **Integrated Document Viewer**'s **Type** set by the expression `CASE WHEN "species" IS NULL THEN 'web' ELSE 'image' END` from the data-defined button beside it;
- its **Height** set to 300 px, and its **Width** left on Auto.

**What the project file holds:** `<editWidget type="ExternalResource">` with these options:
- `StorageType` `WebDAV`, `StorageUrl`, and `StorageAuthConfigId` naming the authentication;
- `UseLink` true;
- `FileWidgetButton` false;
- `DocumentViewer` 1, `DocumentViewerHeight` 300 and `DocumentViewerWidth` 0;
- a `PropertyCollection` whose active `documentViewerContent` property holds the expression.

**What the catalogue says:** the `photo` column's `quac:attachment` has these members:
- `storage: { type: "WebDAV", url: "https://files.example.test/trees/" }`;
- `link: "file_name"`;
- `show_button: false`;
- `viewer_expression` holding the expression, beside `viewer: "image"`;
- `viewer_height: 300`.

The authentication is not written. A Store URL with a user name or password before its host, or with a query string, writes no `url`, since either can carry a credential.
