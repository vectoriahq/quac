import { propertyList, readPropertyBlock } from './projectProperties.ts'

/** The project colour label this package reads as the map's brand colour, compared ignoring case. */
export const BRAND_COLOUR_LABEL = 'Brand'

/**
 * The project colour labelled {@link BRAND_COLOUR_LABEL} (Project Properties >
 * Colors), as QGIS saved it, or null where the project has none. QGIS saves
 * the palette as two parallel lists, `<Palette><Colors>` and
 * `<Palette><Labels>` (`QgsProject::setProjectColors`,
 * `src/core/project/qgsproject.cpp`), each colour in
 * `QgsColorUtils::colorToString` form, which starts `r,g,b,a,`
 * (`src/core/qgscolorutils.cpp`, `qgis/QGIS@master`, read 2026-10-25). The
 * first matching label wins. `brandColorOf` turns the text into the
 * catalogue's `#rrggbb`.
 */
export function parseBrandColour(qgisRoot: Element): string | null {
  const palette = readPropertyBlock(qgisRoot, 'Palette')
  if (!palette) return null
  const colours = propertyList(palette, 'Colors')
  const labels = propertyList(palette, 'Labels')
  const index = labels.findIndex((label) => label.trim().toLowerCase() === BRAND_COLOUR_LABEL.toLowerCase())
  if (index < 0) return null
  return colours[index]?.trim() || null
}

/**
 * `colorToString`'s form, `<r,g,b,a>,<model>:<v1>,<v2>,<v3>,<v4>[,<v5>]`, as
 * `colorFromString` matches it, taken apart: the 8-bit `r,g,b,a` QGIS writes
 * for older versions, the colour model, and its values. Null for any other
 * text. Read without a regular expression over the whole text, which would
 * backtrack.
 */
function readModelledColour(text: string): { leading: string, model: string, values: string[] } | null {
  const colon = text.lastIndexOf(':')
  if (colon < 0) return null
  const head = text.slice(0, colon)
  const comma = head.lastIndexOf(',')
  if (comma < 0) return null
  const model = head.slice(comma + 1)
  const values = text.slice(colon + 1).split(',')
  const number = /^[\d.-]+$/
  const valid = /^[a-z]+$/.test(model)
    && (values.length === 4 || (values.length === 5 && /^[\d.-]*$/.test(values[4]!)))
    && values.slice(0, 4).every((value) => number.test(value))
  return valid ? { leading: head.slice(0, comma), model, values } : null
}

/**
 * A project colour's text as `#rrggbb`, read as QGIS reads a project colour
 * (`QgsProjectColorScheme::fetchColors` reads each with
 * `QgsColorUtils::colorFromString`, `src/core/qgscolorscheme.cpp` and
 * `src/core/qgscolorutils.cpp`, `qgis/QGIS@master`, read 2026-11-30), or null
 * where QGIS reads no colour. Its opacity is not kept.
 *
 * - `colorToString`'s form, `r,g,b,a,<model>:…`: its leading `r,g,b`, which
 *   QGIS writes from the colour's own 8-bit channels whatever its model. Where
 *   they are not whole numbers, an `rgb:` colour's fractions from 0 to 1, each
 *   times 255.
 * - Three or more comma-separated parts: red, green and blue, each read as
 *   `QString::toInt` reads it, 0 where it is not a whole number.
 * - Otherwise Qt's hex forms, `#rgb`, `#rrggbb`, `#aarrggbb`, `#rrrgggbbb` and
 *   `#rrrrggggbbbb`. A colour name, which QGIS never saves itself, gives null.
 */
export function brandColorOf(text: string | null | undefined): string | null {
  if (!text) return null
  const modelled = readModelledColour(text)
  if (modelled) {
    const leading = channelsOf(modelled.leading.split(','), true)
    if (leading) return leading
    if (modelled.model !== 'rgb') return null
    const fractions = modelled.values.slice(0, 3).map(Number)
    return fractions.every((value) => Number.isFinite(value) && value >= 0 && value <= 1)
      ? hex(fractions.map((value) => Math.round(value * 255)))
      : null
  }
  const parts = text.split(',')
  if (parts.length >= 3) return channelsOf(parts, false)
  return hexColorOf(text)
}

/** A colour in one of Qt's hex forms, `#rgb`, `#rrggbb`, `#aarrggbb`, `#rrrgggbbb` or `#rrrrggggbbbb`, as `#rrggbb` in lower case without its opacity, or null for any other text. */
export function hexColorOf(text: string): string | null {
  return text.startsWith('#') ? fromHexDigits(text.slice(1)) : null
}

/**
 * `#rrggbb` from the first three parts and the optional fourth, alpha, each
 * 0 to 255, or null where one is out of range, which Qt reads as no colour.
 * `strict` asks for whole numbers; otherwise a part that is not one reads as
 * 0, as `QString::toInt` reads it.
 */
function channelsOf(parts: string[], strict: boolean): string | null {
  if (parts.length < 3) return null
  const read = (part: string) => (/^\s*[+-]?\d+\s*$/.test(part) ? Number(part) : strict ? Number.NaN : 0)
  const channels = parts.slice(0, 4).map(read)
  if (!channels.every((channel) => Number.isInteger(channel) && channel >= 0 && channel <= 255)) return null
  return hex(channels.slice(0, 3))
}

function fromHexDigits(digits: string): string | null {
  if (!/^[0-9a-f]+$/i.test(digits)) return null
  const read = (start: number, length: number, max: number) => Math.round((parseInt(digits.slice(start, start + length), 16) / max) * 255)
  switch (digits.length) {
    case 3: return hex([0, 1, 2].map((i) => read(i, 1, 15)))
    case 6: return hex([0, 2, 4].map((i) => read(i, 2, 255)))
    case 8: return hex([2, 4, 6].map((i) => read(i, 2, 255)))
    case 9: return hex([0, 3, 6].map((i) => read(i, 3, 4095)))
    case 12: return hex([0, 4, 8].map((i) => read(i, 4, 65535)))
    default: return null
  }
}

function hex(channels: number[]): string {
  return `#${channels.map((channel) => channel.toString(16).padStart(2, '0')).join('')}`
}
