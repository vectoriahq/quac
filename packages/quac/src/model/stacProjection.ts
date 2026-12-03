import { readDataAsset } from './stacAssetRoles.ts'

import type { StacCollection } from './Stac.ts'

/** STAC extension URL for the Projection extension, whose `proj:code` an asset carries for the coordinate system its data is in. */
export const PROJECTION_EXTENSION = 'https://stac-extensions.github.io/projection/v2.0.0/schema.json'

/** The Projection extension's key for the coordinate system an asset's data is in, such as `EPSG:28355`. */
export const PROJ_CODE = 'proj:code'

/** The Collection's field for the layer's coordinate system where its data asset is a copy in another, as an export writes. */
export const QUAC_LAYER_CRS = 'quac:layer_crs'

/**
 * The coordinate system QGIS holds a layer in, which it gives `$x`, `$y` and
 * `$geometry` in: the Collection's `quac:layer_crs`, or else its data asset's
 * `proj:code`. Null where the Collection names neither.
 */
export function readCollectionCrs(collection: StacCollection): string | null {
  for (const code of [collection[QUAC_LAYER_CRS], readDataAsset(collection)?.[PROJ_CODE]]) {
    if (typeof code === 'string' && code.trim()) return code.trim()
  }
  return null
}
