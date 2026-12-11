import { describe, expect, it } from 'vitest'

import { polygonAreaKm2, rectangleToPolygon } from '../siteGeometry'

describe('rectangleToPolygon', () => {
  it('returns four [lon, lat] vertices, south-west first and counter-clockwise', () => {
    // Leaflet reports a drawn rectangle starting at its south-west corner, clockwise.
    const corners = [
      { lat: -34.1, lng: 151.1 },
      { lat: -34.0, lng: 151.1 },
      { lat: -34.0, lng: 151.2 },
      { lat: -34.1, lng: 151.2 },
    ]

    expect(rectangleToPolygon(corners)).toEqual([
      [151.1, -34.1],
      [151.2, -34.1],
      [151.2, -34.0],
      [151.1, -34.0],
    ])
  })

  it('gives the same polygon whichever corner is drawn first', () => {
    const north = { lat: -34.0, lng: 151.2 }
    const south = { lat: -34.1, lng: 151.1 }
    const reversed = [north, { lat: -34.0, lng: 151.1 }, south, { lat: -34.1, lng: 151.2 }]

    expect(rectangleToPolygon(reversed)).toEqual([
      [151.1, -34.1],
      [151.2, -34.1],
      [151.2, -34.0],
      [151.1, -34.0],
    ])
  })

  it('wraps longitudes from a map panned past the antimeridian', () => {
    const corners = [
      { lat: 10, lng: 360 + 100 },
      { lat: 11, lng: 360 + 100 },
      { lat: 11, lng: 360 + 101 },
      { lat: 10, lng: 360 + 101 },
    ]

    expect(rectangleToPolygon(corners)?.[0]).toEqual([100, 10])
  })

  it('rounds to seven decimals', () => {
    const corners = [
      { lat: 0.123456789, lng: 1.987654321 },
      { lat: 1, lng: 1.987654321 },
      { lat: 1, lng: 3 },
      { lat: 0.123456789, lng: 3 },
    ]

    expect(rectangleToPolygon(corners)?.[0]).toEqual([1.9876543, 0.1234568])
  })

  it('returns null for a rectangle with no area or too few corners', () => {
    const flat = [
      { lat: 5, lng: 1 },
      { lat: 5, lng: 2 },
      { lat: 5, lng: 3 },
    ]

    expect(rectangleToPolygon(flat)).toBeNull()
    expect(rectangleToPolygon([{ lat: 1, lng: 1 }])).toBeNull()
  })
})

describe('polygonAreaKm2', () => {
  it('is about 4 km2 for a 2 km by 2 km square near Sydney', () => {
    const lat = -34.05
    const width = 2 / (111.32 * Math.cos((lat * Math.PI) / 180))
    const height = 2 / 110.574
    const area = polygonAreaKm2([
      [151, lat],
      [151 + width, lat],
      [151 + width, lat + height],
      [151, lat + height],
    ])

    expect(area).toBeCloseTo(4, 1)
  })
})
