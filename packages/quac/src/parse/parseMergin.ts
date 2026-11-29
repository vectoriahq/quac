import { isTrueValue } from './customProperties.ts'
import { propertyChild, propertyText, readPropertyBlock } from './projectProperties.ts'
import { nameRecord } from '../util/nameRecord.ts'

import type { PresetFilter } from '../model/QgsProject.ts'

/** The Mergin Maps filter types the filter row has a control for; `Text`, a "contains" search, is not one. */
const READ_FILTER_TYPES = new Set(['Number', 'Date', 'Checkbox', 'Single select', 'Multi select'])

/**
 * The filters the Mergin Maps plugin sets up, on its **Mergin Maps** tab of
 * Project Properties: the project entries `Mergin/Filtering/Enabled` and
 * `Mergin/Filtering/Filters`, saved as `<properties><Mergin><Filtering>`
 * (`ProjectSettingsWidget.apply`, `Mergin/project_settings_widget.py`,
 * `MerginMaps/qgis-plugin@eb2c52a`). The second is a JSON list of filters, each
 * with `filter_name`, `layer_id`, `field_name`, `filter_type` and
 * `sql_expression` (`FieldFilter`, `Mergin/field_filtering.py`, same commit).
 *
 * The app offers them only while `Enabled` is true, and skips a filter that
 * lacks `layer_id`, `field_name` or `sql_expression` (`FilterController`,
 * `app/filter/filtercontroller.cpp`, `MerginMaps/mobile@779434d`), as this
 * does. `sql_expression`, a template for the data source's own SQL, is not
 * read beyond that: the filter row filters the field itself. A `Text` filter
 * is left out, and added to `textFilters`. Empty where the project sets none,
 * or the list does not read as JSON.
 */
export function parseMerginFilters(qgisRoot: Element, textFilters: PresetFilter[] = []): PresetFilter[] {
  const block = readPropertyBlock(qgisRoot, 'Mergin')
  const filtering = block ? propertyChild(block, 'Filtering') : null
  if (!filtering || !isTrueValue(propertyText(filtering, 'Enabled'))) return []

  let entries: unknown
  try {
    entries = JSON.parse(propertyText(filtering, 'Filters') ?? '[]')
  } catch {
    return []
  }
  if (!Array.isArray(entries)) return []

  const text = (entry: Record<string, unknown>, key: string) => {
    const value = entry[key]
    return typeof value === 'string' && value.trim() !== '' ? value : null
  }
  return entries.flatMap((entry: unknown) => {
    if (!entry || typeof entry !== 'object') return []
    const filter = entry as Record<string, unknown>
    const layerId = text(filter, 'layer_id')
    const field = text(filter, 'field_name')
    const type = text(filter, 'filter_type')
    if (!layerId || !field || !text(filter, 'sql_expression') || !type) return []
    const preset = { layerId, field, name: text(filter, 'filter_name')?.trim() ?? null }
    if (type === 'Text') textFilters.push(preset)
    return READ_FILTER_TYPES.has(type) ? [preset] : []
  })
}

/** A property block's direct entries by key, in either shape `propertyChild` reads. */
function propertyEntries(parent: Element): [string, Element][] {
  return Array.from(parent.children).map((child) => [
    child.tagName === 'properties' ? child.getAttribute('name') ?? '' : child.tagName,
    child
  ])
}

/**
 * The photo naming expressions the Mergin Maps plugin sets, keyed by layer id
 * and then field name: the project entries `Mergin/PhotoNaming/<layer id>/<field
 * name>` (`ProjectSettingsWidget.apply`, `Mergin/project_settings_widget.py`,
 * `MerginMaps/qgis-plugin@eb2c52a`).
 *
 * The app evaluates the expression for the feature, takes the result as the
 * file's name without its extension, adds the file's own extension, and keeps
 * the original name where the result is blank (`AttributeController::renamePhotos`,
 * `app/attributes/attributecontroller.cpp`, `MerginMaps/mobile@779434d`). So
 * each is given here in QField's form, the result followed by `.{extension}`,
 * which reads the same. A blank expression gives none.
 */
export function parseMerginPhotoNaming(qgisRoot: Element): Record<string, Record<string, string>> {
  const block = readPropertyBlock(qgisRoot, 'Mergin')
  const naming = block ? propertyChild(block, 'PhotoNaming') : null
  const byLayer = nameRecord<Record<string, string>>()
  if (!naming) return byLayer
  for (const [layerId, layer] of propertyEntries(naming)) {
    for (const [field, entry] of propertyEntries(layer)) {
      const expression = entry.textContent?.trim()
      if (!layerId || !field || !expression) continue
      byLayer[layerId] ??= nameRecord<string>()
      byLayer[layerId][field] = `(${expression}) || '.{extension}'`
    }
  }
  return byLayer
}

/** The shorter side, in pixels, each Mergin Maps photo quality shrinks a photo to; 0, Original, shrinks none. */
const MERGIN_PHOTO_SHORT_SIDES: Record<number, number> = { 1: 3000, 2: 1500, 3: 1000 }

/**
 * The shorter side, in pixels, the Mergin Maps app shrinks a photo to: the
 * project entry `Mergin/PhotoQuality`, 0 for Original and 1, 2 and 3 for High,
 * Medium and Low (`ProjectSettingsWidget`, `Mergin/project_settings_widget.py`,
 * `MerginMaps/qgis-plugin@eb2c52a`). The app scales a portrait photo to that
 * width and a landscape one to that height, leaving one already that small
 * (`ImageUtils::rescale`, `app/imageutils.cpp`, `MerginMaps/mobile@779434d`).
 * Null for Original and where the project sets none.
 */
export function parseMerginPhotoShortSide(qgisRoot: Element): number | null {
  const block = readPropertyBlock(qgisRoot, 'Mergin')
  const quality = Number(block ? propertyText(block, 'PhotoQuality') : null)
  return MERGIN_PHOTO_SHORT_SIDES[quality] ?? null
}
