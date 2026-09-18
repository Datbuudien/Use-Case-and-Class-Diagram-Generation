import { describe, expect, it } from 'vitest'
import { collabWsUrl } from './collab-url'

describe('collabWsUrl', () => {
  it('keeps the origin of the page and swaps http for ws', () => {
    expect(collabWsUrl('http://localhost:5173')).toBe('ws://localhost:5173/ws/collab')
  })

  it('uses a secure socket on a secure page', () => {
    expect(collabWsUrl('https://uml.example.com')).toBe('wss://uml.example.com/ws/collab')
  })

  it('ignores a path the app happens to be served under', () => {
    expect(collabWsUrl('http://localhost:5173/p/123')).toBe('ws://localhost:5173/ws/collab')
  })

  it('takes the configured address when one is set', () => {
    expect(collabWsUrl('http://localhost:5173', 'ws://collab.internal:1234')).toBe('ws://collab.internal:1234')
  })

  it('treats an empty variable as unset', () => {
    expect(collabWsUrl('http://localhost:5173', '')).toBe('ws://localhost:5173/ws/collab')
  })
})
