import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { mount } from '@vue/test-utils'

import FootprintMap from '../FootprintMap.vue'
import L from '../leaflet'
import {
  baseTileLayer,
  createBaseMap,
  seamlessTileLayer,
  TILE_OVERLAP_PX,
  ZOOM_OPTIONS,
} from '../baseMap'

describe('fine zoom', () => {
  it('snaps to quarter levels and steps half a level', () => {
    expect(ZOOM_OPTIONS).toMatchObject({ zoomSnap: 0.25, zoomDelta: 0.5 })
    // Leaflet's default is 60 px per level; a larger value means a smaller step per notch.
    expect(ZOOM_OPTIONS.wheelPxPerZoomLevel).toBeGreaterThan(60)
  })

  it('draws every base-map tile one pixel larger than its slot', () => {
    const layer = seamlessTileLayer('https://tiles.example/{z}/{x}/{y}.png')
    const tile = document.createElement('img')

    ;(layer as unknown as { _initTile: (tile: HTMLElement) => void })._initTile(tile)

    expect(TILE_OVERLAP_PX).toBe(1)
    expect([tile.style.width, tile.style.height]).toEqual(['257px', '257px'])
    expect(tile.classList.contains('leaflet-tile')).toBe(true)
    expect(layer.options.className).toBe('lz-seamless')
  })

  it('keeps the tile size of a layer with larger tiles', () => {
    const layer = seamlessTileLayer('https://tiles.example/{z}/{x}/{y}.png', { tileSize: 512 })
    const tile = document.createElement('img')

    ;(layer as unknown as { _initTile: (tile: HTMLElement) => void })._initTile(tile)

    expect(tile.style.width).toBe('513px')
  })
})

describe('base map helpers', () => {
  it('builds both base layers as seamless tile layers', () => {
    const osm = baseTileLayer('osm')
    const esri = baseTileLayer('esri')

    expect(osm.options.className).toBe('lz-seamless')
    expect((esri as unknown as { _url: string })._url).toContain('World_Imagery')
  })

  it('creates a map with the fine zoom', () => {
    const element = document.createElement('div')
    document.body.append(element)
    const map = createBaseMap(element)

    expect([map.options.zoomSnap, map.options.zoomDelta]).toEqual([0.25, 0.5])
    map.remove()
    element.remove()
  })
})

describe('FootprintMap zoom', () => {
  beforeEach(() => {
    vi.stubGlobal(
      'ResizeObserver',
      class {
        observe() {}
        disconnect() {}
      },
    )
  })
  afterEach(() => vi.unstubAllGlobals())

  it('creates its map with the fine zoom and a seamless base layer', () => {
    const wrapper = mount(FootprintMap, {
      props: { collection: { type: 'FeatureCollection', features: [] }, baseLayer: 'osm' },
      attachTo: document.body,
    })
    const map = (wrapper.vm as unknown as { leafletMap: L.Map }).leafletMap

    expect(map.options.zoomSnap).toBe(0.25)
    expect(map.options.zoomDelta).toBe(0.5)
    const tiles: L.TileLayer[] = []
    map.eachLayer((layer) => {
      if (layer instanceof L.TileLayer) tiles.push(layer)
    })
    expect(tiles.map((layer) => layer.options.className)).toEqual(['lz-seamless'])
    wrapper.unmount()
  })
})
