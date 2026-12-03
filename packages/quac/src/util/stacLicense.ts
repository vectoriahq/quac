import { SPDX_LICENSE_IDS } from './spdxLicenseIds.ts'

import type { StacLink } from '../model/Stac.ts'

/**
 * A licence that is a web address: http or https, a host with no user name
 * or password, and no space.
 */
const LICENSE_ADDRESS = /^https?:\/\/[^\s/?#@]+(?:[/?#]\S*)?$/i

/** Text that starts as an address does, such as `https://` or `ftp://`, which may hold a user name and password. */
const ADDRESS_SCHEME = /^[a-z][a-z0-9+.-]*:\/\//i

const SPDX_IDS_BY_LOWER_CASE = new Map(SPDX_LICENSE_IDS.map((id) => [id.toLowerCase(), id]))

/**
 * The `license` a Collection takes from the licence its source gives, such as
 * a QGIS layer's (Layer Properties ▸ Metadata ▸ Access) or an ArcGIS item's,
 * the `rel: "license"` link that goes with it, and the licence's text where
 * neither carries it. QGIS gives a project no licence, so a layer's is its own.
 *
 * - An SPDX License List identifier, in any case, is written as the list
 *   spells it, such as `CC-BY-4.0`, with no link.
 * - A web address is written as `other`, with a `license` link to it, as STAC
 *   asks of `other`.
 * - Any other text is written as `other` with no link, and the text, trimmed,
 *   as `text`: free text is not a value STAC's `license` takes, and Portolan
 *   forbids the deprecated `proprietary` (PORTO-CORE-060).
 * - An address that is no licence link, such as one with a user name and
 *   password or an `ftp://` one, and no licence, are written as `other` with
 *   no link and no text.
 */
export function stacLicense(text: string | null): { license: string, link: StacLink | null, text: string | null } {
  const value = text?.trim() ?? ''
  const spdx = SPDX_IDS_BY_LOWER_CASE.get(value.toLowerCase())
  if (spdx) return { license: spdx, link: null, text: null }
  if (LICENSE_ADDRESS.test(value)) return { license: 'other', link: { rel: 'license', href: value }, text: null }
  return { license: 'other', link: null, text: value && !ADDRESS_SCHEME.test(value) ? value : null }
}
