import '../tests/xmlParser.ts'

import { describe, expect, it } from 'vitest'

import { brandColorOf, parseBrandColour } from './parseBrandColour.ts'
import { generateStacCatalogue } from '../generate/stacCatalogue.ts'
import { readCatalogueBrandColor } from '../generate/normalizedProject.ts'
import { parseQgsXml } from './parseQgsXml.ts'

const parse = (properties: string) =>
  parseBrandColour(new DOMParser().parseFromString(`<qgis><properties>${properties}</properties></qgis>`, 'text/xml').documentElement)

// The QGIS 3 shape: each key is an element named after it.
const qgis3Palette = (colours: string[], labels: string[]) => `
  <Palette>
    <Colors type="QStringList">${colours.map((c) => `<value>${c}</value>`).join('')}</Colors>
    <Labels type="QStringList">${labels.map((l) => `<value>${l}</value>`).join('')}</Labels>
  </Palette>`

describe('parseBrandColour', () => {
  it('reads the colour labelled Brand from a QGIS 3 palette', () => {
    expect(parse(qgis3Palette(
      ['255,0,0,255,rgb:1,0,0,1', '7,122,125,255,rgb:0.0274510,0.4784314,0.4901961,1'],
      ['Warning', 'Brand']
    ))).toBe('7,122,125,255,rgb:0.0274510,0.4784314,0.4901961,1')
  })

  it('reads the QGIS 4 shape, where every key is a named properties element', () => {
    expect(parse(`
      <properties name="Palette">
        <properties name="Colors" type="QStringList"><value>7,122,125,255,rgb:0.0274510,0.4784314,0.4901961,1</value></properties>
        <properties name="Labels" type="QStringList"><value>Brand</value></properties>
      </properties>`)).toBe('7,122,125,255,rgb:0.0274510,0.4784314,0.4901961,1')
  })

  it('matches the label ignoring case and surrounding spaces', () => {
    expect(parse(qgis3Palette(['6,32,43,255'], [' brand ']))).toBe('6,32,43,255')
  })

  it('takes the first colour labelled Brand', () => {
    expect(parse(qgis3Palette(['6,32,43,255', '255,0,0,255'], ['Brand', 'BRAND']))).toBe('6,32,43,255')
  })

  it('reads none where no colour is labelled Brand, the palette is absent, or the label has no colour', () => {
    expect(parse(qgis3Palette(['6,32,43,255'], ['Primary']))).toBeNull()
    expect(parse('<Measurement/>')).toBeNull()
    expect(parse(qgis3Palette([], ['Brand']))).toBeNull()
  })

  it('reaches the parsed project', () => {
    const xml = `<qgis version="3.44.8"><properties>${qgis3Palette(['6,32,43,255'], ['Brand'])}</properties></qgis>`
    expect(parseQgsXml(xml).brandColour).toBe('6,32,43,255')
    expect(parseQgsXml('<qgis version="3.44.8"/>').brandColour).toBeNull()
  })
})

describe('brandColorOf', () => {
  it("reads the leading 8-bit channels of QGIS's colour string, whatever its model", () => {
    expect(brandColorOf('7,122,125,255,rgb:0.0274510,0.4784314,0.4901961,1')).toBe('#077a7d')
    expect(brandColorOf('255,0,0,128,hsv:0,1,1,0.5')).toBe('#ff0000')
  })

  it("reads an rgb colour's fractions where its leading channels are not whole numbers", () => {
    expect(brandColorOf('x,y,z,w,rgb:1,0.5,0,1')).toBe('#ff8000')
    expect(brandColorOf('x,y,z,w,hsv:0,1,1,1')).toBeNull()
  })

  it('reads the older comma form as QString::toInt reads each part', () => {
    expect(brandColorOf('6,32,43,255')).toBe('#06202b')
    expect(brandColorOf('6,32,43')).toBe('#06202b')
    expect(brandColorOf('6,blue,43')).toBe('#06002b')
    expect(brandColorOf('6,300,43')).toBeNull()
  })

  it("reads Qt's hex forms and nothing else", () => {
    expect(brandColorOf('#0a7')).toBe('#00aa77')
    expect(brandColorOf('#077A7D')).toBe('#077a7d')
    expect(brandColorOf('#80077a7d')).toBe('#077a7d')
    expect(brandColorOf('#fff000000')).toBe('#ff0000')
    expect(brandColorOf('#ffff00000000')).toBe('#ff0000')
    expect(brandColorOf('#12345')).toBeNull()
    expect(brandColorOf('teal')).toBeNull()
    expect(brandColorOf('')).toBeNull()
    expect(brandColorOf(null)).toBeNull()
  })

  it("is written as the top-level Catalog's quac:brand_color, and read back", () => {
    const xml = `<qgis version="3.44.8"><properties>${qgis3Palette(['7,122,125,255,rgb:0.0274510,0.4784314,0.4901961,1'], ['Brand'])}</properties></qgis>`
    const catalogue = generateStacCatalogue(parseQgsXml(xml))
    expect(catalogue['quac:brand_color']).toBe('#077a7d')
    expect(readCatalogueBrandColor(catalogue)).toBe('#077a7d')
    expect(generateStacCatalogue(parseQgsXml('<qgis version="3.44.8"/>'))['quac:brand_color']).toBeUndefined()
  })
})
