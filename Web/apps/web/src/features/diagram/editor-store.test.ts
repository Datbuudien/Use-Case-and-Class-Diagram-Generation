import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { INSPECTOR_DOCKED, SIDEBAR_DOCKED, useEditorStore } from './editor-store'

/** A window that is `width` pixels wide, as far as the two widths of the editor are concerned. */
function windowOf(width: number) {
  const wide: Record<string, boolean> = { [SIDEBAR_DOCKED]: width >= 1280, [INSPECTOR_DOCKED]: width >= 1024 }
  vi.stubGlobal('matchMedia', (query: string) => ({ matches: wide[query] ?? false }))
  useEditorStore.getState().fitPanelsToWidth()
}

const panels = () => {
  const { sidebarOpen, inspectorOpen, aiPanelOpen } = useEditorStore.getState()
  return { sidebarOpen, inspectorOpen, aiPanelOpen }
}

beforeEach(() => {
  localStorage.clear()
  useEditorStore.setState({ sidebarOpen: true, inspectorOpen: true, aiPanelOpen: false })
})
afterEach(() => {
  vi.unstubAllGlobals()
  localStorage.clear()
})

describe('the panels of the editor', () => {
  it('starts with what fits beside the canvas', () => {
    windowOf(1440)
    expect(panels()).toMatchObject({ sidebarOpen: true, inspectorOpen: true })
    windowOf(1100)
    expect(panels()).toMatchObject({ sidebarOpen: false, inspectorOpen: true })
    windowOf(390)
    expect(panels()).toMatchObject({ sidebarOpen: false, inspectorOpen: false })
  })

  it('remembers a panel closed on a wide window, not one closed because it covered the canvas', () => {
    windowOf(390)
    useEditorStore.getState().setSidebarOpen(true)
    useEditorStore.getState().leaveSidebar()
    expect(panels().sidebarOpen).toBe(false)
    windowOf(1440)
    expect(panels().sidebarOpen).toBe(true)

    useEditorStore.getState().leaveSidebar()
    expect(panels().sidebarOpen).toBe(true)
    useEditorStore.getState().setSidebarOpen(false)
    windowOf(390)
    windowOf(1440)
    expect(panels().sidebarOpen).toBe(false)
  })

  it('opens the properties in the place of the AI panel', () => {
    useEditorStore.getState().setAiPanelOpen(true)
    useEditorStore.getState().setInspectorOpen(true)
    expect(panels()).toMatchObject({ inspectorOpen: true, aiPanelOpen: false })
  })

  it('closing the AI panel leads back to the properties as they were', () => {
    useEditorStore.getState().setAiPanelOpen(true)
    expect(panels().inspectorOpen).toBe(true)
    useEditorStore.getState().setAiPanelOpen(false)
    expect(panels()).toMatchObject({ inspectorOpen: true, aiPanelOpen: false })
  })
})
