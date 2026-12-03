# Working in this repository

QUAC is a STAC profile and its two implementations: `packages/quac/` (the JavaScript package, with the spec in `packages/quac/spec/`) and `packages/quac-qgis-server/` (the QGIS Server plugin and its Python port of the JavaScript reader). The README says what each holds.

## Writing in this repository

- **Describe the change, not the conversation.** Code comments, notes, commit messages and pull request bodies say what the code does and what the spec says. They don't name private individuals, quote discussions, or point at documents outside this repository.
- **No links to agent sessions** in commits or pull requests. The GitHub tool that opens a pull request adds one to its description's footer, so read the description back once it is open and remove the link.
- **No real data.** Test projects and examples use made-up data and `example.test` addresses, never a real person's name, a real organisation's data or a path from someone's computer.

## Checks

```bash
npm ci
npm test
npm run typecheck
npm run test:server
```

The first runs the JavaScript tests, the second checks the JavaScript's types, and the third runs the plugin's Python tests. The QGIS Server workflow, `.github/workflows/qgis-server.yml`, runs the plugin inside QGIS Server; it cannot run in an agent's container, so push and read its run.

### QGIS Desktop in the container

The QGIS Desktop check, `tests/desktop/check_desktop.py`, and the site's screenshots, `site/qgis/draw_screenshots.py`, can run in an agent's container with QGIS from conda-forge. Install it when a change touches what QGIS Desktop shows or does: the QUAC page in `quac/desktop.py`, exporting or uploading, or the site's screenshots. Skip it for the JavaScript, the spec or `quac_server` alone, which `npm run test:server` covers. It takes a few minutes and about 3 GB, and it lets you see the page, which a CI run's screenshots may not: a container can be refused the address GitHub serves artifacts from.

```bash
mkdir -p /opt/mm && curl -sSL https://micro.mamba.pm/api/micromamba/linux-64/latest | tar -xj -C /opt/mm bin/micromamba
MAMBA_ROOT_PREFIX=/opt/mm/root /opt/mm/bin/micromamba create -y -q -n qgis -c conda-forge qgis=3.44
```

Then, from `packages/quac-qgis-server`, given a file name the check draws the QUAC page there, with `-unsaved` and `-viewers` drawings beside it, and `-upload` where it runs the S3 upload:

```bash
mkdir -p /tmp/page && QT_QPA_PLATFORM=offscreen MAMBA_ROOT_PREFIX=/opt/mm/root /opt/mm/bin/micromamba run -n qgis python tests/desktop/check_desktop.py /tmp/page/settings-page.png
```

Without `QUAC_S3_ENDPOINT` it skips the S3 upload, and without `libgdal-arrow-parquet` in the environment it copies vector data as FlatGeobuf rather than GeoParquet; the workflow's jobs run both.

## Releasing

`RELEASING.md` says how the JavaScript package, the QGIS plugin, and the schema and site are published.

When a release needs a person to publish it, hand them a link to the new-release form with the tag, the target, the title and the notes filled in, and the same fields typed out: the tag, the target, the title (the tag, typed out), the notes to paste and the release option to pick. `RELEASING.md` § "The title and the notes" says what goes in each and how the link fills them in.

## Keeping the two implementations in agreement

Each module under `packages/quac-qgis-server/quac_server/` mirrors the JavaScript module of the same name in `packages/quac/src/`. A change under `packages/quac/src/parse/` or `generate/` that moves a saved catalogue needs the same change in the Python, and `packages/quac-qgis-server/README.md` says how the tests keep them in agreement.

## Commit messages

`<type>(<scope>): <summary>`, then one to three plain bullets: the change, its effect, and the checks run.
