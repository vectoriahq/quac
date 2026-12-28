import { writeLayoutTemplate, writeXmlElement } from './parsePrintLayouts.ts'
import { readKeyLine } from './qgisExpression.ts'
import { devLog } from '../util/devLog.ts'

import type { KeyLine } from './qgisExpression.ts'
import type { FieldValueMapEntry, LayerStyle } from '../model/QgsProject.ts'

/**
 * Captures all named styles defined for a layer, plus the index of the
 * active one.
 *
 * QGIS layer style structure:
 *   <maplayer>
 *     ...
 *     <map-layer-style-manager current="Priority">
 *       <map-layer-style name="Asset Owner">
 *         <style ...><renderer-v2 ...>...</renderer-v2>...</style>
 *       </map-layer-style>
 *       <map-layer-style name="Priority"/>      ← empty: active style's
 *     </map-layer-style-manager>                  contents are duplicated
 *     ...                                         at the maplayer level
 *     <renderer-v2 ...>...</renderer-v2>          ← the active style's renderer
 *   </maplayer>
 *
 * If <map-layer-style-manager> is absent (older or simpler projects), we
 * fall back to a single anonymous "default" style sourced from the direct-
 * child <renderer-v2>.
 *
 * A vector tile layer (`type="vector-tile"`) has a `<renderer>` in place of
 * `<renderer-v2>`, in the same places, and its XML is kept as
 * `vectorTileRendererRawXml` instead.
 *
 * Returns { styles: [], activeIndex: -1 } when nothing is found, so callers
 * can downgrade gracefully to default styling.
 */
export function parseLayerStyles(maplayer: Element): { styles: LayerStyle[], activeIndex: number } {
  try {
    const manager = directChild(maplayer, 'map-layer-style-manager')
    const tag = maplayer.getAttribute('type') === 'vector-tile' ? 'renderer' : 'renderer-v2'

    if (!manager) {
      const direct = captureMaplayerRenderer(maplayer, tag)
      if (!direct) return { styles: [], activeIndex: -1 }
      return { styles: [{ name: 'default', isActive: true, ...rendererFields(direct, tag), styleDocument: writeStyleDocument(maplayer, maplayer, tag) }], activeIndex: 0 }
    }

    const currentName = manager.getAttribute('current') ?? ''
    const styles: LayerStyle[] = []
    let activeIndex = -1

    for (const node of Array.from(manager.children)) {
      if (node.tagName !== 'map-layer-style') continue
      const name = node.getAttribute('name') ?? ''
      const isActive = name === currentName

      // Active style's renderer-v2 is duplicated at the maplayer level (the
      // <map-layer-style> for the active style is typically empty).
      // Non-active styles store their renderer inside <map-layer-style>/<style>/<renderer-v2>.
      const renderer = isActive
        ? captureMaplayerRenderer(maplayer, tag)
        : captureNestedRenderer(node, tag)

      // The active style's settings are the layer's own; another's are the <qgis> document QGIS saved it as.
      const source = isActive ? maplayer : node.firstElementChild
      if (isActive) activeIndex = styles.length
      styles.push({ name, isActive, ...rendererFields(renderer, tag), ...(renderer && source ? { styleDocument: writeStyleDocument(source, maplayer, tag) } : {}) })
    }

    return { styles, activeIndex }
  } catch (err) {
    devLog('qgs/parseStyle', 'failed to capture layer styles', { error: String(err) })
    return { styles: [], activeIndex: -1 }
  }
}

/**
 * Lifts the `tag` renderer element directly inside a <maplayer>. This is the
 * shape the active style takes. Falls back to a renderer nested inside
 * <map-layer-style-manager><map-layer-style> in the rare case where QGIS
 * stores the active renderer there too.
 */
function captureMaplayerRenderer(maplayer: Element, tag: RendererTag): Element | null {
  const direct = directChild(maplayer, tag)
  if (direct) return direct

  const manager = directChild(maplayer, 'map-layer-style-manager')
  if (manager) {
    const nested = manager.querySelector(tag)
    if (nested) return nested
  }
  return null
}

/**
 * The style categories a style document holds, as `QgsMapLayer::StyleCategories`
 * names them, in their order: what the QUAC plugin exports a layer's style
 * with, so both write the same kind of document.
 */
const STYLE_CATEGORIES = 'Symbology|Symbology3D|Labeling|Diagrams|Rendering'

/**
 * The elements QGIS writes for those categories (`QgsMapLayer::writeCommonStyle`,
 * `src/core/qgsmaplayer.cpp`; `QgsVectorLayer::writeStyle`,
 * `src/core/vector/qgsvectorlayer.cpp`; `qgis/QGIS@master`, read
 * 2026-11-30): the renderer, the selection colour, the labels, the blend
 * modes, the opacity, the 3D renderer and the diagrams. The renderer is added
 * by its own tag.
 */
const STYLE_ELEMENTS = new Set([
  'selection', 'labeling', 'blendMode', 'featureBlendMode', 'layerOpacity', 'renderer-3d',
  'SingleCategoryDiagramRenderer', 'LinearlyInterpolatedDiagramRenderer', 'StackedDiagramRenderer', 'DiagramLayerSettings'
])

/** The attributes QGIS writes on the layer's element for those categories, by the same functions. */
const STYLE_ATTRIBUTES = new Set([
  'layerType', 'labelsEnabled', 'hasScaleBasedVisibilityFlag', 'maxScale', 'minScale', 'autoRefreshMode', 'autoRefreshTime',
  'symbologyReferenceScale', 'simplifyDrawingHints', 'simplifyAlgorithm', 'simplifyDrawingTol', 'simplifyLocal', 'simplifyMaxScale'
])

/**
 * A style as a QGIS style document (`.qml`), as `QgsMapLayer::exportNamedStyle`
 * writes one for `STYLE_CATEGORIES`: a `<qgis>` element holding the project's
 * QGIS version, the categories, and the attributes and elements of `source`
 * that belong to them, written by `writeLayoutTemplate`'s rule, so it holds no
 * path on the computer that saved the project. `source` is the layer's own
 * element for its active style, and the `<qgis>` element QGIS saved for any
 * other.
 */
function writeStyleDocument(source: Element, maplayer: Element, tag: RendererTag): string {
  const version = maplayer.ownerDocument?.documentElement?.getAttribute('version') ?? ''
  const attributes: Array<[string, string]> = [['version', version], ['styleCategories', STYLE_CATEGORIES]]
  for (const attribute of Array.from(source.attributes)) {
    if (STYLE_ATTRIBUTES.has(attribute.name)) attributes.push([attribute.name, attribute.value])
  }
  const children = Array.from(source.children)
    .filter((child) => child.tagName === tag || STYLE_ELEMENTS.has(child.tagName))
    .map(writeLayoutTemplate)
    .join('')
  return `<!DOCTYPE qgis PUBLIC 'http://mrcc.com/qgis.dtd' 'SYSTEM'>\n${writeXmlElement('qgis', attributes, children)}\n`
}

/** The element a layer's renderer is written as: `renderer` for a vector tile layer. */
type RendererTag = 'renderer-v2' | 'renderer'

/** A style's renderer fields, from its renderer element or none. */
function rendererFields(renderer: Element | null, tag: RendererTag): Pick<LayerStyle, 'rendererV2RawXml' | 'categorisedField' | 'vectorTileRendererRawXml'> {
  if (tag === 'renderer') {
    return { rendererV2RawXml: null, categorisedField: null, ...(renderer ? { vectorTileRendererRawXml: serialise(renderer) } : {}) }
  }
  return { rendererV2RawXml: renderer ? serialise(renderer) : null, categorisedField: readCategorisedField(renderer) }
}

/**
 * The field a categorised or graduated renderer classifies by — QGIS writes it
 * as the renderer's `attr`, which the graffiti fixture's two categorised styles
 * have. A graduated renderer identifies the same field by the same attribute, one
 * range per rule rather than one value — `geostyler-qgis-parser`'s
 * `QGISStyleParser.js` reads `renderer-v2`'s `attr` for both its categories and
 * ranges branches.
 *
 * Read only from those two renderer types. Another renderer type with an
 * `attr` would not mean the same thing by it, so the gate is on the type
 * rather than on the attribute being present.
 */
function readCategorisedField(renderer: Element | null): string | null {
  if (!renderer) return null
  const type = renderer.getAttribute('type')
  if (type !== 'categorizedSymbol' && type !== 'graduatedSymbol') return null
  return renderer.getAttribute('attr')?.trim() || null
}

/**
 * The categories of the layer's active style, as a QGIS Classification widget
 * lists them: each category's label, or its value where the label is blank,
 * with the value as text, in the style's order. Null where the active renderer
 * is not a categorised one, where QGIS's list is empty.
 *
 * The widget reads the layer's current renderer whatever field it classifies
 * by, and stores `value().toString()`: the "all other values" category
 * (`type="NULL"`) and a category of several values (`<val>` children) both
 * store blank (`QgsClassificationWidgetWrapper::initWidget`,
 * `src/gui/editorwidgets/qgsclassificationwidgetwrapper.cpp`;
 * `QgsCategorizedSymbolRenderer::create`,
 * `src/core/symbology/qgscategorizedsymbolrenderer.cpp`, `qgis/QGIS@master`,
 * read 2026-12-08). A category with neither label nor value is left out, as
 * a reader offers a blank choice of its own.
 */
export function readActiveStyleCategories(maplayer: Element): FieldValueMapEntry[] | null {
  const renderer = directChild(maplayer, 'renderer-v2')
  if (renderer?.getAttribute('type') !== 'categorizedSymbol') return null
  const entries: FieldValueMapEntry[] = []
  for (const category of renderer.querySelectorAll(':scope > categories > category')) {
    const value = category.getAttribute('type') === 'NULL' ? '' : category.getAttribute('value') ?? ''
    const label = category.getAttribute('label') || value
    if (label) entries.push({ value, label })
  }
  return entries
}

/** The renderers whose symbols `readStyleKeyLines` reads: each keeps every symbol it draws with under its `<symbols>`. */
const SYMBOL_RENDERERS = new Set(['singleSymbol', 'categorizedSymbol', 'graduatedSymbol', 'RuleRenderer'])

/**
 * Each distinct `KeyLine` a style's marker symbols draw, in the order the
 * style holds them, so an application knows which layers and fields to have
 * ready before it draws. `styleXml` is a QGIS style document (`.qml`), such as
 * `LayerStyle.styleDocument`, or a `<renderer-v2>` alone, such as
 * `LayerStyle.rendererV2RawXml`. Empty where it draws none or cannot be read.
 *
 * A `KeyLine` is read from a symbol layer of class `GeometryGenerator`
 * directly in a marker symbol of a single, categorised, graduated or
 * rule-based style, where it is ticked, its `SymbolType` is `Line`, its
 * `units` are map units, as they are where it saves none, and `readKeyLine`
 * reads its `geometryModifier`. In any other unit QGIS gives the expression the
 * feature's point in that unit, not in the layer's coordinates. A category or
 * rule that is unticked still counts, since a reader may offer to tick it.
 */
export function readStyleKeyLines(styleXml: string): KeyLine[] {
  const doc = new DOMParser().parseFromString(styleXml, 'text/xml')
  const root = doc.querySelector('parsererror') ? null : doc.documentElement
  const renderer = root?.tagName === 'renderer-v2' ? root : root && directChild(root, 'renderer-v2')
  if (!renderer || !SYMBOL_RENDERERS.has(renderer.getAttribute('type') ?? '')) return []
  const lines = new Map<string, KeyLine>()
  for (const layer of renderer.querySelectorAll(':scope > symbols > symbol[type="marker"] > layer[class="GeometryGenerator"]')) {
    if (layer.getAttribute('enabled') === '0' || symbolLayerSetting(layer, 'SymbolType') !== 'Line') continue
    if ((symbolLayerSetting(layer, 'units') ?? 'MapUnit') !== 'MapUnit') continue
    const line = readKeyLine(symbolLayerSetting(layer, 'geometryModifier') ?? '')
    if (line) lines.set(JSON.stringify(line), line)
  }
  return [...lines.values()]
}

/** A symbol layer's own setting: an `<Option name value>` in its `<Option type="Map">`, or the `<prop k v>` of an older project. Null where it saves none. */
function symbolLayerSetting(layer: Element, name: string): string | null {
  for (const option of layer.querySelectorAll(':scope > Option > Option')) if (option.getAttribute('name') === name) return option.getAttribute('value')
  for (const prop of layer.querySelectorAll(':scope > prop')) if (prop.getAttribute('k') === name) return prop.getAttribute('v')
  return null
}

/**
 * Lifts the `tag` renderer element nested inside a non-active <map-layer-style>.
 * QGIS embeds the full standalone-QML <qgis> document inside each non-active
 * <map-layer-style>, with the renderer as a descendant — we just need
 * any such element inside the map-layer-style element.
 */
function captureNestedRenderer(mapLayerStyle: Element, tag: RendererTag): Element | null {
  return mapLayerStyle.querySelector(tag)
}

function directChild(parent: Element, tag: string): Element | null {
  for (const child of Array.from(parent.children)) {
    if (child.tagName === tag) return child
  }
  return null
}

function serialise(el: Element): string {
  return new XMLSerializer().serializeToString(el)
}
