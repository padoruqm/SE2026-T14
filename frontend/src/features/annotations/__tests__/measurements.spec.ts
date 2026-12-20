import { afterEach, describe, expect, it, vi } from 'vitest'
import { mount } from '@vue/test-utils'

import L from '@/features/map/leaflet'

import { MEASURE_COLOR, parseAnnotation, type Annotation } from '../api'
import AnnotationDetails from '../AnnotationDetails.vue'
import AnnotationList from '../AnnotationList.vue'
import AnnotationMarkers from '../AnnotationMarkers.vue'
import { filterByKind, kindCounts } from '../filter'
import { FOCUS_ZOOM, SHAPE_MAX_ZOOM, flyToAnnotation } from '../flyTo'
import { measurementRows, measurementSummary } from '../format'
import KindFilter from '../KindFilter.vue'
import { placeAnnotations, type SceneSite } from '../scene'
import SceneAnnotationShapes from '../SceneAnnotationShapes.vue'
import { annotation } from './fixtures'

const LINE_MEASURE = {
  unit: 'm',
  vertexCount: 3,
  length2d: 70,
  length3d: 80,
  heightDiff: 30,
  segments: [
    { length2d: 30, length3d: 30, dz: 0, slopeDeg: 0, slopePercent: 0 },
    { length2d: 40, length3d: 50, dz: 30, slopeDeg: 36.8699, slopePercent: 75 },
  ],
  area: null,
  perimeter: null,
  perimeter3d: null,
}

function line(overrides: Partial<Annotation> = {}): Annotation {
  return annotation({
    id: 'ann_line',
    title: 'Harbour wall',
    kind: 'line',
    x: 303000,
    y: 6161000,
    z: 2,
    points: [
      [303000, 6161000, 2],
      [303030, 6161000, 2],
      [303030, 6161040, 32],
    ],
    lonlat: [
      [150.85, -34.67],
      [150.8503, -34.67],
      [150.8503, -34.6696],
    ],
    measurements: LINE_MEASURE,
    ...overrides,
  })
}

function area(): Annotation {
  return line({
    id: 'ann_area',
    title: 'Ramp',
    kind: 'polygon',
    points: [
      [303000, 6161000, null],
      [303030, 6161000, null],
      [303030, 6161040, null],
    ],
    measurements: {
      ...LINE_MEASURE,
      length2d: null,
      length3d: null,
      heightDiff: null,
      segments: null,
      area: 600,
      perimeter: 120,
      perimeter3d: null,
    },
  })
}

afterEach(() => {
  document.body.innerHTML = ''
})

describe('measurement annotations from the server', () => {
  it('parses kind, vertices and measurements', () => {
    const parsed = parseAnnotation(JSON.parse(JSON.stringify(line())))!
    expect(parsed.kind).toBe('line')
    expect(parsed.points).toEqual(line().points)
    expect(parsed.measurements?.segments?.[1]?.slopePercent).toBe(75)
  })

  it('falls back to a point when the vertices are unusable, and older answers are points', () => {
    const broken = { ...JSON.parse(JSON.stringify(line())), points: [[1, 'x', 2]] }
    expect(parseAnnotation(broken)).toMatchObject({
      kind: 'point',
      points: null,
      measurements: null,
    })
    const { kind: _kind, points: _p, lonlat: _l, measurements: _m, ...old } = annotation()
    expect(parseAnnotation(old)).toMatchObject({ kind: 'point', points: null })
  })

  it('summarises and lists the values with units', () => {
    expect(measurementSummary(line())).toBe('80.00 m')
    expect(measurementSummary(line({ measurements: { ...LINE_MEASURE, length3d: null } }))).toBe(
      '70.00 m horiz.',
    )
    expect(measurementSummary(area())).toBe('600.0 m²')
    expect(measurementSummary(annotation())).toBeNull()
    expect(measurementRows(line())).toContainEqual(['Height difference', '+30.00 m'])
    expect(measurementRows(area())).toContainEqual(['Perimeter (3D)', 'no heights'])
  })

  it('filters and counts by kind', () => {
    const all = [annotation(), line(), area()]
    expect(kindCounts(all)).toEqual({ all: 3, point: 1, line: 1, polygon: 1 })
    expect(filterByKind(all, 'polygon').map((a) => a.id)).toEqual(['ann_area'])
    expect(filterByKind(all, 'all')).toHaveLength(3)
  })

  it('shows the kind filter only when there are measurements', async () => {
    const onlyPoints = mount(KindFilter, { props: { annotations: [annotation()] } })
    expect(onlyPoints.find('[role="radiogroup"]').exists()).toBe(false)
    const mixed = mount(KindFilter, { props: { annotations: [annotation(), line()] } })
    const options = mixed.findAll('[role="radio"]')
    expect(options.map((o) => o.text())).toEqual(['All 2', 'Points 1', 'Distances 1', 'Areas 0'])
    await options[2]!.trigger('click')
    expect(mixed.emitted('update:modelValue')).toEqual([['line']])
  })

  it('lists and details a measurement with its values', () => {
    const list = mount(AnnotationList, { props: { annotations: [line(), area()] } })
    expect(list.findAll('[data-testid="annotation-measure"]').map((m) => m.text())).toEqual([
      'Distance · 80.00 m',
      'Area · 600.0 m²',
    ])
    const details = mount(AnnotationDetails, { props: { annotation: line() } })
    const facts = details.find('[data-testid="annotation-measurements"]').text()
    expect(facts).toContain('Length (3D)80.00 m')
    expect(facts).toContain('Length (horizontal)70.00 m')
    expect(details.text()).toContain('Start x, y')
  })
})

describe('measurements in 3D', () => {
  const SITE: SceneSite = {
    id: 'site_1',
    crs: 'EPSG:28356',
    polygonCrs: [
      [302990, 6160990],
      [303100, 6160990],
      [303100, 6161100],
      [302990, 6161100],
      [302990, 6160990],
    ],
    bounds: { minX: 302990, minY: 6160990, minZ: 0, maxX: 303100, maxY: 6161100, maxZ: 10 },
  }

  it('places lines and polygons of the site with their vertices', () => {
    const outside = line({
      id: 'ann_far',
      points: [
        [400000, 6161000, 1],
        [400010, 6161000, 1],
      ],
    })
    const { placed, outside: count } = placeAnnotations([line(), area(), outside], SITE)
    expect(count).toBe(1)
    expect(placed[0]!.shape).toEqual({
      points: [
        { x: 303000, y: 6161000, z: 2 },
        { x: 303030, y: 6161000, z: 2 },
        { x: 303030, y: 6161040, z: 32 },
      ],
      closed: false,
    })
    expect(placed[0]!.heightKnown).toBe(true)
    // No heights: drawn at the middle of the site's z range.
    expect(placed[1]!.shape?.points[0]).toEqual({ x: 303000, y: 6161000, z: 5 })
    expect(placed[1]!.shape?.closed).toBe(true)
    expect(placed[1]!.heightKnown).toBe(false)
  })

  it('draws them over the cloud with a label that selects them', async () => {
    const { placed } = placeAnnotations([line(), area()], SITE)
    const wrapper = mount(SceneAnnotationShapes, {
      props: {
        placements: placed,
        project: (p: { x: number; y: number }) => ({
          x: p.x - 302990,
          y: 6161100 - p.y,
          visible: true,
        }),
        version: 0,
        selectedId: null,
      },
    })
    expect(wrapper.findAll('[data-shape="ann_line"] line')).toHaveLength(2)
    expect(wrapper.findAll('[data-shape="ann_area"] line')).toHaveLength(3)
    expect(wrapper.find('[data-shape="ann_area"] polygon').exists()).toBe(true)
    const label = wrapper.find('[data-shape-label="ann_area"]')
    expect(label.text()).toBe('600.0 m²')
    await label.trigger('click')
    expect(wrapper.emitted('select')).toEqual([['ann_area']])
  })
})

describe('measurements on the map', () => {
  it('draws a line and a polygon with their values and selects them on click', () => {
    const element = document.createElement('div')
    Object.defineProperty(element, 'clientWidth', { value: 800 })
    Object.defineProperty(element, 'clientHeight', { value: 600 })
    document.body.append(element)
    const map = L.map(element, { center: [-34.67, 150.85], zoom: 16 })
    const wrapper = mount(AnnotationMarkers, { props: { map, annotations: [line(), area()] } })

    const shapes: L.Path[] = []
    map.eachLayer((layer) => {
      if (layer instanceof L.Polyline && (layer.options as L.PathOptions).color === MEASURE_COLOR) {
        shapes.push(layer)
      }
    })
    expect(shapes).toHaveLength(2)
    expect(shapes.filter((shape) => shape instanceof L.Polygon)).toHaveLength(1)
    const labels: string[] = []
    map.eachLayer((layer) => {
      if (layer instanceof L.Tooltip)
        labels.push((layer.getContent() as HTMLElement).textContent ?? '')
    })
    expect(labels.some((label) => label.includes('Distance 80.00 m'))).toBe(true)
    expect(labels.some((label) => label.includes('Area 600.0 m²'))).toBe(true)
    shapes[1]!.fire('click')
    expect(wrapper.emitted('select')).toEqual([['ann_area']])
    wrapper.unmount()
    map.remove()
    vi.restoreAllMocks()
  })
})

describe('going to a measurement on the map', () => {
  it('centres the whole shape, closer than street zoom when it is small', () => {
    const element = document.createElement('div')
    Object.defineProperty(element, 'clientWidth', { value: 800 })
    Object.defineProperty(element, 'clientHeight', { value: 600 })
    document.body.append(element)
    const map = L.map(element, { center: [-34.67, 150.85], zoom: 12 })
    const fly = vi.spyOn(map, 'flyTo').mockReturnValue(map)

    flyToAnnotation(map, line())
    const [center, zoom] = fly.mock.calls[0]!
    expect(L.latLng(center as L.LatLngExpression).lat).toBeCloseTo(-34.6698, 4)
    expect(L.latLng(center as L.LatLngExpression).lng).toBeCloseTo(150.85015, 5)
    expect(zoom).toBeGreaterThan(FOCUS_ZOOM)
    expect(zoom).toBeLessThanOrEqual(SHAPE_MAX_ZOOM)
    flyToAnnotation(map, annotation())
    expect(fly.mock.calls[1]![1]).toBe(FOCUS_ZOOM)
    map.remove()
  })
})
