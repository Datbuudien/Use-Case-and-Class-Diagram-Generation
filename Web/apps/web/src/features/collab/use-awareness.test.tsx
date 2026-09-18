import type { HocuspocusProvider } from '@hocuspocus/provider'
import { act, render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { peerColor } from './presence'
import { usePeerSelection, usePresencePeople } from './use-awareness'

/** The part of the provider these hooks use: an awareness that reports changes and hands out the states. */
function fakeProvider(clientId = 1) {
  const states = new Map<number, unknown>()
  const listeners = new Set<() => void>()
  const awareness = {
    clientID: clientId,
    getStates: () => states,
    on: (_event: string, handler: () => void) => listeners.add(handler),
    off: (_event: string, handler: () => void) => listeners.delete(handler),
  }
  return {
    provider: { awareness } as unknown as HocuspocusProvider,
    set(client: number, state: unknown) {
      act(() => {
        states.set(client, state)
        for (const notify of listeners) notify()
      })
    },
  }
}

const peer = (id: string, extra: Record<string, unknown> = {}) => ({ user: { id, name: id.toUpperCase() }, ...extra })

describe('usePeerSelection', () => {
  it('maps what the other people have selected on this diagram', () => {
    const { provider, set } = fakeProvider()
    let seen: ReadonlyMap<string, string> = new Map()
    function Probe() {
      seen = usePeerSelection(provider, 'd1')
      return null
    }
    render(<Probe />)

    set(2, peer('u-2', { selection: { diagramId: 'd1', keys: ['n1'] } }))
    expect(seen.get('n1')).toBe(peerColor('u-2'))
  })

  /**
   * Pointers move about twenty times a second per person. If that changed the value the canvas subscribes to, every
   * one of those moves would rebuild the nodes of the diagram.
   */
  it('hands back the very same value while people only move their pointer', () => {
    const { provider, set } = fakeProvider()
    const seen: ReadonlyMap<string, string>[] = []
    let renders = 0
    function Probe() {
      renders += 1
      seen.push(usePeerSelection(provider, 'd1'))
      return null
    }
    render(<Probe />)
    set(2, peer('u-2', { selection: { diagramId: 'd1', keys: ['n1'] } }))
    const afterSelection = renders

    set(2, peer('u-2', { selection: { diagramId: 'd1', keys: ['n1'] }, cursor: { diagramId: 'd1', x: 5, y: 5 } }))
    set(2, peer('u-2', { selection: { diagramId: 'd1', keys: ['n1'] }, cursor: { diagramId: 'd1', x: 9, y: 9 } }))

    expect(seen.at(-1)).toBe(seen[afterSelection - 1])
    expect(renders).toBe(afterSelection)
  })

  it('does hand back a new value when a selection actually changes', () => {
    const { provider, set } = fakeProvider()
    const seen: ReadonlyMap<string, string>[] = []
    function Probe() {
      seen.push(usePeerSelection(provider, 'd1'))
      return null
    }
    render(<Probe />)
    set(2, peer('u-2', { selection: { diagramId: 'd1', keys: ['n1'] } }))
    const before = seen.at(-1)

    set(2, peer('u-2', { selection: { diagramId: 'd1', keys: ['n2'] } }))
    expect(seen.at(-1)).not.toBe(before)
    expect(seen.at(-1)!.has('n2')).toBe(true)
  })

  it('is empty in local mode, where there is no provider', () => {
    function Probe() {
      return <span data-testid="size">{usePeerSelection(null, 'd1').size}</span>
    }
    render(<Probe />)
    expect(screen.getByTestId('size')).toHaveTextContent('0')
  })
})

describe('usePresencePeople', () => {
  it('leaves the avatar row alone while people move their pointer', () => {
    const { provider, set } = fakeProvider()
    const seen: unknown[] = []
    function Probe() {
      seen.push(usePresencePeople(provider))
      return null
    }
    render(<Probe />)
    set(2, peer('u-2'))
    const withPeer = seen.at(-1)

    set(2, peer('u-2', { cursor: { diagramId: 'd1', x: 1, y: 1 } }))
    expect(seen.at(-1)).toBe(withPeer)
  })

  it('updates when somebody joins', () => {
    const { provider, set } = fakeProvider()
    let people: { userId: string }[] = []
    function Probe() {
      people = usePresencePeople(provider)
      return null
    }
    render(<Probe />)
    set(2, peer('u-2'))
    set(3, peer('u-3'))
    expect(people.map((person) => person.userId)).toEqual(['u-2', 'u-3'])
  })
})
