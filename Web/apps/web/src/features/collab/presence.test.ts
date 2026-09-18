import { describe, expect, it } from 'vitest'
import { cursorsOn, initialsOf, peerColor, readPeers, selectionColorsOn, uniquePeople } from './presence'

const state = (id: string, name: string, extra: Record<string, unknown> = {}) => ({
  user: { id, name },
  ...extra,
})

const states = (entries: [number, unknown][]) => new Map<number, unknown>(entries)

describe('readPeers', () => {
  it('leaves out the own client', () => {
    const peers = readPeers(
      states([
        [1, state('u-1', 'An')],
        [2, state('u-2', 'Bình')],
      ]),
      1,
    )
    expect(peers.map((peer) => peer.userId)).toEqual(['u-2'])
  })

  it('orders peers by client id so avatars keep their place', () => {
    const peers = readPeers(
      states([
        [9, state('u-9', 'Chi')],
        [3, state('u-3', 'An')],
      ]),
      1,
    )
    expect(peers.map((peer) => peer.clientId)).toEqual([3, 9])
  })

  it('skips states that do not parse instead of breaking the canvas', () => {
    const peers = readPeers(
      states([
        [2, { user: { id: '', name: 'Nameless' } }],
        [3, { user: { name: 'No id' } }],
        [4, null],
        [5, 'not an object'],
        [6, state('u-6', 'Chi')],
      ]),
      1,
    )
    expect(peers.map((peer) => peer.userId)).toEqual(['u-6'])
  })

  it('keeps a peer whose cursor or selection is malformed, without that field', () => {
    const [peer] = readPeers(
      states([
        [
          2,
          state('u-2', 'An', {
            cursor: { diagramId: 'd1', x: 'left' },
            selection: { diagramId: 'd1', keys: ['n1'] },
          }),
        ],
      ]),
      1,
    )
    expect(peer).toMatchObject({ userId: 'u-2', cursor: null })
    expect(peer!.selection).toEqual({ diagramId: 'd1', keys: ['n1'] })
  })

  it('accepts a cleared cursor and selection', () => {
    const [peer] = readPeers(states([[2, state('u-2', 'An', { cursor: null, selection: null })]]), 1)
    expect(peer).toMatchObject({ userId: 'u-2', cursor: null, selection: null })
  })

  it('reads cursor and selection when they are there', () => {
    const [peer] = readPeers(
      states([
        [
          2,
          state('u-2', 'An', {
            cursor: { diagramId: 'd1', x: 12.5, y: -4 },
            selection: { diagramId: 'd1', keys: ['n1', 'n2'] },
          }),
        ],
      ]),
      1,
    )
    expect(peer!.cursor).toEqual({ diagramId: 'd1', x: 12.5, y: -4 })
    expect(peer!.selection).toEqual({ diagramId: 'd1', keys: ['n1', 'n2'] })
  })

  it('gives the same person the same colour in every browser', () => {
    const [here] = readPeers(states([[2, state('u-2', 'An')]]), 1)
    const [there] = readPeers(states([[77, state('u-2', 'An renamed')]]), 5)
    expect(here!.color).toBe(there!.color)
    expect(here!.color).toBe(peerColor('u-2'))
    expect(peerColor('u-2')).not.toBe(peerColor('u-3'))
  })

  it('falls back to a placeholder name when the peer sends an empty one', () => {
    const [peer] = readPeers(states([[2, state('u-2', '   ')]]), 1)
    expect(peer!.name).toBe('?')
    expect(peer!.initials).toBe('U-')
  })
})

describe('initialsOf', () => {
  it('takes the first and last word of a name', () => {
    expect(initialsOf('Nguyễn Đức Đạt', 'u-1')).toBe('NĐ')
  })

  it('takes two letters of a single word', () => {
    expect(initialsOf('an', 'u-1')).toBe('AN')
  })

  it('falls back to the account id when there is no name', () => {
    expect(initialsOf('', 'ab-cd')).toBe('AB')
  })
})

describe('uniquePeople', () => {
  it('shows one avatar for a person with two tabs open', () => {
    const peers = readPeers(
      states([
        [2, state('u-2', 'An')],
        [3, state('u-2', 'An')],
        [4, state('u-4', 'Bình')],
      ]),
      1,
    )
    expect(uniquePeople(peers).map((peer) => peer.userId)).toEqual(['u-2', 'u-4'])
  })
})

describe('cursorsOn', () => {
  it('keeps only the peers pointing at this diagram', () => {
    const peers = readPeers(
      states([
        [2, state('u-2', 'An', { cursor: { diagramId: 'd1', x: 1, y: 2 } })],
        [3, state('u-3', 'Bình', { cursor: { diagramId: 'd2', x: 3, y: 4 } })],
        [4, state('u-4', 'Chi')],
      ]),
      1,
    )
    expect(cursorsOn(peers, 'd1').map((peer) => peer.userId)).toEqual(['u-2'])
  })
})

describe('selectionColorsOn', () => {
  it('maps every selected key to the colour of its peer', () => {
    const peers = readPeers(
      states([
        [2, state('u-2', 'An', { selection: { diagramId: 'd1', keys: ['n1', 'n2'] } })],
        [3, state('u-3', 'Bình', { selection: { diagramId: 'd1', keys: ['n3'] } })],
      ]),
      1,
    )
    expect(selectionColorsOn(peers, 'd1')).toEqual(
      new Map([
        ['n1', peerColor('u-2')],
        ['n2', peerColor('u-2')],
        ['n3', peerColor('u-3')],
      ]),
    )
  })

  it('ignores selections made on another diagram', () => {
    const peers = readPeers(states([[2, state('u-2', 'An', { selection: { diagramId: 'd2', keys: ['n1'] } })]]), 1)
    expect(selectionColorsOn(peers, 'd1').size).toBe(0)
  })

  it('gives an element selected by two peers one colour, the same for everyone', () => {
    const peers = readPeers(
      states([
        [7, state('u-7', 'Chi', { selection: { diagramId: 'd1', keys: ['n1'] } })],
        [2, state('u-2', 'An', { selection: { diagramId: 'd1', keys: ['n1'] } })],
      ]),
      1,
    )
    expect(selectionColorsOn(peers, 'd1').get('n1')).toBe(peerColor('u-2'))
  })
})
