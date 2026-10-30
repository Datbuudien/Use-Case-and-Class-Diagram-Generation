// PNG/SVG of the whole diagram from the React Flow DOM. The markers live inside the viewport (ViewportPortal), so the
// cloned viewport keeps them; overlays that are not part of the diagram carry `export-exclude`.
import type { Rect } from '@xyflow/react'
import { toPng, toSvg } from 'html-to-image'

export type ImageFormat = 'png' | 'svg'

const PADDING = 40
/** Elements left out of the picture: our overlays, connection handles and React Flow selection boxes. */
const EXCLUDED_CLASSES = ['export-exclude', 'react-flow__handle', 'react-flow__nodesselection', 'react-flow__selection']

const keep = (element: HTMLElement) => !EXCLUDED_CLASSES.some((name) => element.classList?.contains(name))

/**
 * Renders the diagram area `bounds` (flow coordinates of every node, not only the visible part) at zoom 1 on a white
 * background. While capturing, the root gets `data-exporting` so selection and lint marks are styled away and the
 * diagram takes the light palette, whatever mode the page is in (index.css).
 */
export async function renderDiagramImage(root: HTMLElement, bounds: Rect, format: ImageFormat) {
  const viewport = root.querySelector<HTMLElement>('.react-flow__viewport')
  if (!viewport) throw new Error('React Flow viewport is not mounted')
  const width = Math.ceil(bounds.width + PADDING * 2)
  const height = Math.ceil(bounds.height + PADDING * 2)
  const options = {
    width,
    height,
    backgroundColor: getComputedStyle(document.documentElement).getPropertyValue('--uml-export-bg').trim() || '#ffffff',
    pixelRatio: format === 'png' ? 2 : 1,
    // System fonts only: nothing to embed, and no stylesheet fetches.
    skipFonts: true,
    filter: keep,
    style: {
      width: `${width}px`,
      height: `${height}px`,
      transform: `translate(${PADDING - bounds.x}px, ${PADDING - bounds.y}px) scale(1)`,
    },
  }
  root.dataset.exporting = 'true'
  try {
    return format === 'png' ? await toPng(viewport, options) : await toSvg(viewport, options)
  } finally {
    delete root.dataset.exporting
  }
}
