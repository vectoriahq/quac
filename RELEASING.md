# Releasing

How each part of QUAC is published.

## The JavaScript package

1. Set the new version in `packages/quac/package.json`, check the descriptions of QUAC against the release's notes, as § "The descriptions of QUAC" says, and merge it to `main`.
2. Publish a GitHub release from `main` whose tag is the package's name and that version, such as `@vectoriahq/quac@0.1.0`.

The [Publish to npm](.github/workflows/npm-publish.yml) workflow then checks the tag against the version, runs the types and tests, and publishes the package to npm.

### A test version

To try a change before it is released, publish a test version from its pull request's branch:

1. Choose the version. A test version is published from its branch, so versions can be published in a different order from the one their pull requests merge in, and an open pull request may already hold the next number. Look at the version on `main` and in `packages/quac/package.json` on each open pull request. Where one of them already holds the next number, as a release or a test version, take the number after it: if `main` or an open pull request holds `0.7.0-next.1`, set `0.8.0-next.1`. Never publish a second test version of a number another branch owns, such as `0.7.0-next.2`.
2. On the branch, set the version to that test version, such as `0.2.0-next.1`.
3. Publish a GitHub release from that branch, tagged `@vectoriahq/quac@0.2.0-next.1`, with **Set as a pre-release** picked.

npm lists a test version under its `next` tag, so `npm install @vectoriahq/quac` still installs the last full release, and `npm install @vectoriahq/quac@0.2.0-next.1` installs the test version. Before the pull request merges, set the version to the release it will become, and run `npm install` so `package-lock.json` gives the same version. Until then, the pull request's **Release version** check fails: it is the reminder to set the release's version, not a fault in the change.

## The QGIS plugin

1. Set the new version in `packages/quac-qgis-server/quac/metadata.txt` and in the service's `version()` in `quac/service.py`, which `tests/test_plugin_zip.py` checks agree. Add the version to the top of `changelog` in `metadata.txt`, as `0.9.0 (30 Nov 2026)`, and remove the oldest version there, so it holds the last three. QGIS's Plugin Manager shows the changelog under the plugin's other details, so it is a short summary, and the GitHub release holds the full notes. Under the version go three to five plain lines starting `- `, each saying what a user can now do, the largest change first, with field-by-field detail gathered into one line. Keep any step a user must take after updating, such as an export that copies every layer again or an address that changes. Leave out the pull request numbers, `<` and `>`. The changelog ends with `Earlier versions:` and the releases page's address. The test checks the changelog starts with the version, holds three versions at most and ends with that line. Check the descriptions of QUAC against the release's notes, as § "The descriptions of QUAC" says. Merge it to `main`.
2. Publish a GitHub release from `main` whose tag is the plugin's folder name and that version, such as `quac@0.1.0`.
3. Download the zip the [Build the QGIS plugin](.github/workflows/plugin-release.yml) workflow attaches to the release, and upload it at [plugins.qgis.org](https://plugins.qgis.org/plugins/add/).

The workflow checks the tag against the version and runs the plugin's tests before it builds the zip.

## The descriptions of QUAC

A release that changes what QUAC does, or who it is for, can leave a description of it behind. Before merging a release's version change, read the release's notes against each place that tells a newcomer what QUAC is, and change a sentence that no longer holds in the same pull request:

- the opening of [`README.md`](README.md), and its list of what QUAC lets you know about a catalogue
- the site's front page, [`site/index.html`](site/index.html)
- for a plugin release, the plugin's page, [`site/qgis/index.html`](site/qgis/index.html), and `description` and `about` in [`packages/quac-qgis-server/quac/metadata.txt`](packages/quac-qgis-server/quac/metadata.txt), which plugins.qgis.org and QGIS's Plugin Manager show

The QUAC card on [vectoria.com.au](https://vectoria.com.au/#quac) is kept in Vectoria's website repository. Where a sentence on it no longer holds, open an issue there naming the sentence and the release that changed it.

## The title and the notes

Every release, test version and plugin release alike, is published with three things filled in by hand:

- **The title is the tag**, typed out, such as `@vectoriahq/quac@0.6.0`. Left blank, GitHub shows the tag with the last commit's message, such as a merge commit's.
- **The notes are plain bullets** saying what changed for someone using the package, each ending in its pull request number, such as `(#51)`. Say what a user has to do, if anything.
- **The release option is picked**, one of a set of radio buttons: **Set as a pre-release** for a test version, **Set as the latest release** for a release of the package or the plugin. Name the one to pick, not one to leave unpicked.

A link can fill in the form. GitHub's new-release form reads the tag, the target, the title and the notes from the query parameters `tag`, `target`, `title` and `body`, and picks **Set as a pre-release** from `prerelease=1` ([GitHub's documentation](https://docs.github.com/en/repositories/releasing-projects-on-github/automation-for-release-forms-with-query-parameters), read 2026-11-24). Encode each value, the notes' line breaks included (`%0A`), as in `https://github.com/vectoriahq/quac/releases/new?tag=%40vectoriahq%2Fquac%400.6.0&target=main&title=%40vectoriahq%2Fquac%400.6.0&body=...`. No parameter picks **Set as the latest release**.

## The schema and the site

The [Publish the schema and front page](.github/workflows/schema-pages.yml) workflow runs when a change to the schema, the site or the mark reaches `main`. It copies the schema to the `gh-pages` branch at the path its `$id` names, each version in a folder of its own, writes the site's front page from [`site/`](site/), listing every version, publishes the demo catalogue in [`site/demo/`](site/demo/) at `demo/`, and the QGIS plugin's page in [`site/qgis/`](site/qgis/) at `qgis/`, which the plugin's metadata names as its homepage. Its screenshots of the QUAC page are drawn from the demo project by `site/qgis/draw_screenshots.py`, run by hand in QGIS's Python when the page changes. GitHub Pages serves that branch at [`https://vectoriahq.github.io/quac/`](https://vectoriahq.github.io/quac/).
