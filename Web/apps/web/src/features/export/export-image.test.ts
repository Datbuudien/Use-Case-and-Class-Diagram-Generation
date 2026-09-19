import { afterEach, describe, expect, it, vi } from 'vitest'
import { renderDiagramImage } from './export-image'

/** The options `html-to-image` is given, as far as this module is concerned. */
type CaptureOptions = {
  width: number
  height: number
  pixelRatio: number
  skipFonts: boolean
  filter: (node: HTMLElement) => boolean
  style: Record<string, string>
}
type Capture = (node: HTMLElement, options: CaptureOptions) => Promise<string>

const { toPng, toSvg } = vi.hoisted(() => ({
  toPng: vi.fn<(node: HTMLElement, options: never) => Promise<string>>(async () => 'data:image/png;base64,PNG'),
  toSvg: vi.fn<(node: HTMLElement, options: never) => Promise<string>>(async () => 'data:image/svg+xml,SVG'),
}))
vi.mock('html-to-image', () => ({ toPng, toSvg }))

const callOf = (mock: typeof toPng): Parameters<Capture> => {
  const [node, options] = mock.mock.calls[0] ?? []
  if (!node) throw new Error('nothing was captured')
  return [node, options as unknown as CaptureOptions]
}

/** A React Flow root the way the canvas mounts it: the viewport is what gets cloned. */
function mountFlow() {
  const root = document.createElement('div')
  root.className = 'react-flow'
  const viewport = document.createElement('div')
  viewport.className = 'react-flow__viewport'
  root.append(viewport)
  document.body.append(root)
  return { root, viewport }
}

const element = (className: string) => {
  const node = document.createElement('div')
  node.className = className
  return node
}

afterEach(() => {
  document.body.replaceChildren()
  vi.clearAllMocks()
})

describe('renderDiagramImage', () => {
  it('frames the whole diagram, whichever kind it is', async () => {
    const { root, viewport } = mountFlow()
    const bounds = { x: -40, y: 120, width: 800, height: 300 }

    expect(await renderDiagramImage(root, bounds, 'png')).toBe('data:image/png;base64,PNG')

    expect(toPng).toHaveBeenCalledTimes(1)
    const [captured, options] = callOf(toPng)
    expect(captured).toBe(viewport)
    // The picture is the bounds of every node plus a margin, at zoom 1 — not the part of the canvas on screen.
    expect(options).toMatchObject({ width: 880, height: 380, pixelRatio: 2, skipFonts: true })
    expect(options.style).toMatchObject({ transform: 'translate(80px, -80px) scale(1)' })
  })

  it('renders SVG without the doubled pixel ratio of a bitmap', async () => {
    const { root } = mountFlow()
    expect(await renderDiagramImage(root, { x: 0, y: 0, width: 10, height: 10 }, 'svg')).toBe('data:image/svg+xml,SVG')
    expect(toPng).not.toHaveBeenCalled()
    expect(callOf(toSvg)[1]).toMatchObject({ pixelRatio: 1 })
  })

  it('leaves out what is not part of the diagram', async () => {
    const { root } = mountFlow()
    await renderDiagramImage(root, { x: 0, y: 0, width: 10, height: 10 }, 'png')
    const { filter } = callOf(toPng)[1]

    expect(filter(element('react-flow__node'))).toBe(true)
    for (const className of ['export-exclude', 'react-flow__handle', 'react-flow__nodesselection']) {
      expect(filter(element(className))).toBe(false)
    }
  })

  it('marks the root while capturing, and clears the mark even when capturing fails', async () => {
    const { root } = mountFlow()
    toPng.mockImplementationOnce(async () => {
      expect(root.dataset.exporting).toBe('true')
      throw new Error('canvas is tainted')
    })

    await expect(renderDiagramImage(root, { x: 0, y: 0, width: 10, height: 10 }, 'png')).rejects.toThrow(
      'canvas is tainted',
    )
    expect(root.dataset.exporting).toBeUndefined()
  })

  it('refuses a root without a mounted viewport', async () => {
    const root = document.createElement('div')
    await expect(renderDiagramImage(root, { x: 0, y: 0, width: 10, height: 10 }, 'png')).rejects.toThrow(/viewport/)
    expect(toPng).not.toHaveBeenCalled()
  })
})
