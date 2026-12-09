import { describe, expect, it } from 'vitest'

import { extentSize, inRing, insideExtent, parseMapAnnotations, type LonLat } from '../shapes'

const SQUARE: LonLat[] = [
  [0, 0],
  [10, 0],
  [10, 10],
  [0, 10],
  [0, 0],
]

describe('parseMapAnnotations', () => {
  it("reads today's points from lon and lat", () => {
    const [point] = parseMapAnnotations([
      { id: 'ann_1', title: 'Blowhole', note: 'n', lon: 150.86, lat: -34.67, createdBy: 'erin' },
    ])

    expect(point).toEqual({
      id: 'ann_1',
      title: 'Blowhole',
      note: 'n',
      kind: 'point',
      lonlat: [[150.86, -34.67]],
      createdBy: 'erin',
      createdAt: '',
    })
  })

  it('reads lines and polygons from lonlat, dropping a repeated closing vertex', () => {
    const parsed = parseMapAnnotations([
      {
        id: 'l',
        title: 'Wall',
        kind: 'line',
        lon: 1,
        lat: 1,
        lonlat: [
          [1, 1],
          [2, 2],
        ],
      },
      {
        id: 'p',
        title: 'Pool',
        kind: 'polygon',
        lon: 1,
        lat: 1,
        lonlat: [
          [0, 0],
          [1, 0],
          [1, 1],
          [0, 0],
        ],
      },
      {
        id: 'a',
        title: 'Area',
        kind: 'area',
        lonlat: [
          [0, 0],
          [1, 0],
          [1, 1],
        ],
      },
      {
        id: 'd',
        title: 'Loop',
        kind: 'distance',
        lonlat: [
          [0, 0],
          [1, 0],
          [1, 1],
          [0, 0],
        ],
      },
    ])

    expect(parsed.map((entry) => [entry.id, entry.kind, entry.lonlat.length])).toEqual([
      ['l', 'line', 2],
      ['p', 'polygon', 3],
      ['a', 'polygon', 3],
      ['d', 'line', 3],
    ])
  })

  it('reads a GeoJSON geometry and falls back to the point when the shape is unusable', () => {
    const parsed = parseMapAnnotations([
      {
        id: 'g',
        title: 'G',
        geometry: {
          type: 'LineString',
          coordinates: [
            [0, 0],
            [1, 1],
          ],
        },
      },
      {
        id: 'h',
        title: 'H',
        geometry: {
          type: 'Polygon',
          coordinates: [
            [
              [0, 0],
              [1, 0],
              [1, 1],
              [0, 0],
            ],
          ],
        },
      },
      { id: 'x', title: 'X', kind: 'line', lon: 5, lat: 6, lonlat: [[0, 'a']] },
    ])

    expect(parsed.map((entry) => [entry.id, entry.kind])).toEqual([
      ['g', 'line'],
      ['h', 'polygon'],
      ['x', 'point'],
    ])
    expect(parsed[2]!.lonlat).toEqual([[5, 6]])
  })

  it('drops entries without an id or a position, and answers [] to anything but a list', () => {
    expect(
      parseMapAnnotations([{ title: 'no id', lon: 1, lat: 1 }, { id: 'n', title: 'nowhere' }, 3]),
    ).toEqual([])
    expect(parseMapAnnotations({ items: [] })).toEqual([])
  })
})

describe('extent helpers', () => {
  it('tests points against the ring', () => {
    expect(inRing([5, 5], SQUARE)).toBe(true)
    expect(inRing([15, 5], SQUARE)).toBe(false)
  })

  it('counts an annotation as inside when one vertex is inside', () => {
    const [line] = parseMapAnnotations([
      {
        id: 'l',
        title: 'L',
        lonlat: [
          [-5, 5],
          [5, 5],
        ],
      },
    ])
    const [outside] = parseMapAnnotations([{ id: 'o', title: 'O', lon: 20, lat: 20 }])

    expect(insideExtent(line!, SQUARE)).toBe(true)
    expect(insideExtent(outside!, SQUARE)).toBe(false)
  })

  it('measures the extent in its CRS units', () => {
    const ring: LonLat[] = [
      [303600, 6160800],
      [304400, 6160800],
      [304400, 6161400],
      [303600, 6161400],
      [303600, 6160800],
    ]

    expect(extentSize(ring)).toEqual({ width: 800, height: 600, area: 480_000 })
    expect(extentSize(null)).toBeNull()
  })
})
