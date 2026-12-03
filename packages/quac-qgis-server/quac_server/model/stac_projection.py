"""The Projection extension's field and QUAC's field for a layer's coordinate system (`packages/quac/src/model/stacProjection.ts`)."""

# STAC extension URL for the Projection extension, whose `proj:code` an asset carries for the coordinate system its data is in.
PROJECTION_EXTENSION = 'https://stac-extensions.github.io/projection/v2.0.0/schema.json'

# The key an asset takes for the coordinate system its data is in.
PROJ_CODE = 'proj:code'

# The Collection's field for the layer's coordinate system where its data asset is a copy in another, as an export writes.
QUAC_LAYER_CRS = 'quac:layer_crs'
