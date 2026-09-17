import { describe, expect, it } from 'vitest'
import { freeSpot } from './palette-items'

describe('freeSpot', () => {
  it('uses the centre of the view when it is free', () => {
    expect(freeSpot({ x: 100, y: 100 }, [])).toEqual({ x: 100, y: 100 })
    expect(freeSpot({ x: 100, y: 100 }, [{ x: 1000, y: 1000, w: 50, h: 50 }])).toEqual({ x: 100, y: 100 })
  })

  it('walks away from nodes already in the middle', () => {
    const occupied = [{ x: 40, y: 60, w: 120, h: 80 }]
    const spot = freeSpot({ x: 100, y: 100 }, occupied)
    expect(spot.x).toBeGreaterThan(100)
    expect(spot).toEqual({ x: spot.y, y: spot.y })
  })
})
