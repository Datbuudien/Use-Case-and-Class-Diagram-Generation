import { afterEach, describe, expect, it } from 'vitest'
import { useRevealStore } from './reveal-store'

afterEach(() => useRevealStore.setState({ reveals: {} }))

describe('reveal store', () => {
  it('stages every diagram a generation wrote, until each is finished', () => {
    const { request, arrange, finish } = useRevealStore.getState()
    request(['uc', 'cl'], 'job-1')
    arrange('uc')
    expect(useRevealStore.getState().reveals).toEqual({
      uc: { jobId: 'job-1', arrange: true },
      cl: { jobId: 'job-1', arrange: false },
    })
    finish('uc')
    expect(Object.keys(useRevealStore.getState().reveals)).toEqual(['cl'])
  })

  it('ignores arranging or finishing a diagram that is not staged', () => {
    const before = useRevealStore.getState().reveals
    useRevealStore.getState().arrange('nothing')
    useRevealStore.getState().finish('nothing')
    expect(useRevealStore.getState().reveals).toBe(before)
  })
})
