import { MARKER } from './edge-style'

const stroke = { stroke: 'var(--uml-edge-stroke)', strokeWidth: 1.5, strokeLinejoin: 'round' } as const
const hollow = { ...stroke, fill: 'var(--uml-canvas-bg)' }
const filled = { ...stroke, fill: 'var(--uml-edge-stroke)' }

/**
 * Marker definitions, rendered inside ViewportPortal so image export (which clones the viewport) keeps them.
 * `auto-start-reverse` lets the same marker point outwards at either end.
 */
export function UmlMarkerDefs() {
  return (
    <svg className="pointer-events-none absolute size-0 overflow-visible" aria-hidden="true">
      <defs>
        <marker
          id={MARKER.openArrow}
          viewBox="0 0 12 12"
          refX="11"
          refY="6"
          markerWidth="12"
          markerHeight="12"
          markerUnits="userSpaceOnUse"
          orient="auto-start-reverse"
        >
          <path d="M1,1 L11,6 L1,11" style={{ ...stroke, fill: 'none' }} />
        </marker>
        <marker
          id={MARKER.hollowTriangle}
          viewBox="0 0 14 14"
          refX="13"
          refY="7"
          markerWidth="14"
          markerHeight="14"
          markerUnits="userSpaceOnUse"
          orient="auto-start-reverse"
        >
          <path d="M1,1 L13,7 L1,13 Z" style={hollow} />
        </marker>
        <marker
          id={MARKER.hollowDiamond}
          viewBox="0 0 20 12"
          refX="19"
          refY="6"
          markerWidth="20"
          markerHeight="12"
          markerUnits="userSpaceOnUse"
          orient="auto-start-reverse"
        >
          <path d="M1,6 L10,1 L19,6 L10,11 Z" style={hollow} />
        </marker>
        <marker
          id={MARKER.filledDiamond}
          viewBox="0 0 20 12"
          refX="19"
          refY="6"
          markerWidth="20"
          markerHeight="12"
          markerUnits="userSpaceOnUse"
          orient="auto-start-reverse"
        >
          <path d="M1,6 L10,1 L19,6 L10,11 Z" style={filled} />
        </marker>
      </defs>
    </svg>
  )
}
