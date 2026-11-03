import { describe, expect, it } from 'vitest'
import css from './index.css?raw'

/** Custom properties declared by the rules whose selector is exactly `selector`, later rules winning. */
function declarations(selector: string): Map<string, string> {
  const result = new Map<string, string>()
  for (let start = css.indexOf(`\n${selector} {`); start >= 0; start = css.indexOf(`\n${selector} {`, start + 1)) {
    const body = css.slice(css.indexOf('{', start) + 1, css.indexOf('\n}', start)).replace(/\/\*[\s\S]*?\*\//g, '')
    for (const [, name, value] of body.matchAll(/(--[\w-]+):\s*([^;]+);/g)) result.set(name!, value!.trim())
  }
  expect(result.size, `rule ${selector}`).toBeGreaterThan(0)
  return result
}

const light = declarations(':root')
// `.dark` only overrides what changes; the rest comes from :root.
const dark = new Map([...light, ...declarations('.dark')])

/** sRGB colour of `#rrggbb` or `rgb(r g b)` (an alpha part is ignored), as 0–255 channels. */
function channels(color: string): [number, number, number] {
  const hex = /^#([\da-f]{2})([\da-f]{2})([\da-f]{2})$/i.exec(color)
  if (hex) return [parseInt(hex[1]!, 16), parseInt(hex[2]!, 16), parseInt(hex[3]!, 16)]
  const rgb = /^rgb\((\d+)[ ,]+(\d+)[ ,]+(\d+)/.exec(color)
  if (rgb) return [Number(rgb[1]), Number(rgb[2]), Number(rgb[3])]
  throw new Error(`not a plain colour: ${color}`)
}

/** WCAG 2.x contrast ratio. */
function contrast(a: string, b: string): number {
  const luminance = (color: string) => {
    const [r, g, bl] = channels(color).map((c) => {
      const s = c / 255
      return s <= 0.04045 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4
    })
    return 0.2126 * r! + 0.7152 * g! + 0.0722 * bl!
  }
  const [hi, lo] = [luminance(a), luminance(b)].sort((x, y) => y - x)
  return (hi! + 0.05) / (lo! + 0.05)
}

describe.each([
  ['light', light],
  ['dark', dark],
])('selection colours, %s mode', (_mode, theme) => {
  const get = (name: string) => {
    const value = theme.get(name)
    expect(value, name).toBeDefined()
    return value!
  }

  it('declares every selection variable', () => {
    for (const name of [
      '--uml-selection',
      '--uml-selection-width',
      '--uml-selection-halo',
      '--uml-selection-glow',
      '--uml-selection-edge-width',
      '--uml-selection-area-bg',
    ])
      get(name)
  })

  it('keeps the selection at least 3:1 against the canvas (WCAG 1.4.11)', () => {
    expect(contrast(get('--uml-selection'), get('--uml-canvas-bg'))).toBeGreaterThanOrEqual(3)
  })

  it('tells a selection apart from a plain relation and from the AI mark', () => {
    const selection = get('--uml-selection')
    expect(selection).not.toBe(get('--uml-edge-stroke'))
    expect(selection).not.toBe(get('--uml-ai-highlight'))
    // A different hue, not a shade: the AI mark is violet (more red than green), the selection blue.
    const [r, g] = channels(get('--uml-ai-highlight'))
    const [sr, sg] = channels(selection)
    expect(r).toBeGreaterThan(g)
    expect(sg).toBeGreaterThan(sr)
  })

  it('draws a selected relation thicker than a plain one', () => {
    expect(parseFloat(get('--uml-selection-edge-width'))).toBeGreaterThan(parseFloat(get('--uml-edge-width')))
  })
})

describe('selection in the stylesheet', () => {
  it('styles the area selection with the selection colours', () => {
    const canvas = declarations('.react-flow.uml-canvas')
    expect(canvas.get('--xy-selection-border')).toContain('var(--uml-selection)')
    expect(canvas.get('--xy-selection-background-color')).toBe('var(--uml-selection-area-bg)')
  })

  it('leaves a selected relation out of an exported image', () => {
    expect(declarations(".react-flow[data-exporting='true']").get('--uml-selection-edge-width')).toBe(
      'var(--uml-edge-width)',
    )
    expect(declarations(".react-flow[data-exporting='true'] .react-flow__viewport").get('--uml-selection')).toBe(
      'var(--uml-edge-stroke)',
    )
    expect(css).toMatch(/\.react-flow\[data-exporting='true'\] \.uml-frame\.uml-selected,/)
  })

  it('stops the selection transitions while exporting, so the capture never catches a fading glow', () => {
    for (const selector of [
      ".react-flow[data-exporting='true'] .react-flow__node {",
      ".react-flow[data-exporting='true'] .react-flow__edge .react-flow__edge-path {",
    ]) {
      const start = css.indexOf(selector)
      expect(start, selector).toBeGreaterThanOrEqual(0)
      expect(css.slice(start, css.indexOf('\n}', start))).toContain('transition: none;')
    }
  })
})
