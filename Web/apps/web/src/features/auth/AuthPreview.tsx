import type { ReactNode } from 'react'
import { messages } from '@/messages'

/** A class of the drawing: name, one attribute per line; the size is fixed so the relations can meet its edges. */
function ClassBox({ x, y, name, lines }: { x: number; y: number; name: string; lines: string[] }) {
  return (
    <g transform={`translate(${x} ${y})`}>
      <rect
        width="132"
        height={34 + lines.length * 17}
        rx="4"
        fill="var(--uml-node-bg)"
        stroke="var(--uml-node-border)"
      />
      <path d="M.5 26V4a3.5 3.5 0 0 1 3.5-3.5h124a3.5 3.5 0 0 1 3.5 3.5v22z" fill="var(--uml-node-header)" />
      <path d="M0 26h132" stroke="var(--uml-node-border)" />
      <text x="66" y="17.5" textAnchor="middle" fontSize="12" fontWeight="600" fill="var(--uml-node-header-fg)">
        {name}
      </text>
      {lines.map((line, index) => (
        <text key={line} x="10" y={43 + index * 17} fontSize="10.5" fill="var(--foreground)" className="font-mono">
          {line}
        </text>
      ))}
    </g>
  )
}

function UseCase({ x, y, children }: { x: number; y: number; children: ReactNode }) {
  return (
    <g transform={`translate(${x} ${y})`}>
      <ellipse rx="72" ry="25" fill="var(--uml-node-bg)" stroke="var(--uml-usecase-border)" />
      <text textAnchor="middle" y="4" fontSize="12" fill="var(--foreground)">
        {children}
      </text>
    </g>
  )
}

/**
 * What the product is for, next to the form on a wide screen: a use case diagram and the classes behind it, drawn in
 * the notation and the colours of the editor. A drawing, not a screenshot: it follows the theme and loads nothing.
 */
export function AuthPreview() {
  return (
    <aside
      className="hidden flex-col justify-center gap-10 border-l px-12 py-12 lg:flex"
      style={{
        backgroundColor: 'var(--uml-canvas-bg)',
        backgroundImage: 'radial-gradient(var(--uml-grid) 1px, transparent 1px)',
        backgroundSize: '20px 20px',
      }}
    >
      <svg viewBox="0 0 560 400" aria-hidden className="mx-auto w-full max-w-xl">
        <rect
          x="106"
          y="20"
          width="196"
          height="164"
          rx="6"
          fill="var(--uml-boundary-bg)"
          stroke="var(--uml-boundary-border)"
        />
        <g fill="none" stroke="var(--uml-edge-stroke)" strokeWidth="1.4">
          <path d="M66 96 126 70M66 104l62 38" />
          <path d="M202 90v27" strokeDasharray="5 4" />
          <path d="m197 109 5 8 5-8" />
          <path d="M152 300h90" />
          <path d="M374 300h34" />
          <path d="M202 168v44h105v46" strokeDasharray="2 4" opacity=".6" />
        </g>
        <path d="M374 300l9-5.5 9 5.5-9 5.5z" fill="var(--uml-edge-stroke)" />
        <g fill="none" stroke="var(--uml-actor-stroke)" strokeWidth="1.8" strokeLinecap="round">
          <circle cx="46" cy="76" r="7.5" fill="var(--uml-actor-head)" />
          <path d="M46 84v20M32 91h28M46 104l-11 17M46 104l11 17" />
        </g>
        <text x="46" y="138" textAnchor="middle" fontSize="12" fill="var(--foreground)">
          Student
        </text>
        <UseCase x={202} y={65}>
          Register Course
        </UseCase>
        <UseCase x={202} y={143}>
          Check Prerequisite
        </UseCase>
        <text x="211" y="107" fontSize="10" fill="var(--muted-foreground)">
          «include»
        </text>
        <ClassBox x={20} y={262} name="Student" lines={['- id: UUID', '- email: String']} />
        <ClassBox x={242} y={262} name="Enrollment" lines={['- status: Status', '- createdAt: Date']} />
        <ClassBox x={408} y={262} name="Payment" lines={['- amount: decimal', '- paidAt: Date']} />
        <g fontSize="10.5" fill="var(--muted-foreground)">
          <text x="158" y="294">
            1
          </text>
          <text x="216" y="294">
            0..*
          </text>
        </g>
      </svg>
      <div className="mx-auto grid max-w-md gap-1.5 text-center">
        <p className="text-base font-semibold">{messages.auth.previewTitle}</p>
        <p className="text-muted-foreground text-sm">{messages.auth.previewBody}</p>
      </div>
    </aside>
  )
}
