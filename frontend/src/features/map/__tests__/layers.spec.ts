import { describe, expect, it } from 'vitest'
import { ref } from 'vue'

import { parseFootprints } from '../api'
import {
  describeCrs,
  formatPercent,
  groupLayers,
  layerNotice,
  overlapsWithOtherLayers,
  projectCrsOf,
  resolveActiveLayer,
  tileTooltip,
  useLayers,
} from '../layers'
import type { FootprintCollection, TileProperties } from '../types'
import footprints from '../__fixtures__/footprints.json'
import layerFootprints from '../__fixtures__/footprints-layers.json'

const kiama = parseFootprints(layerFootprints)
const groups = groupLayers(kiama)
const [older, newer] = groups
const tileById = new Map(
  groups.flatMap((group) => group.tiles).map((tile) => [tile.id, tile] as const),
)

function tile(id: string): TileProperties {
  return tileById.get(id)!
}

describe('describeCrs', () => {
  it('names the well known datums', () => {
    expect(describeCrs('EPSG:7856')).toBe('GDA2020 / EPSG:7856')
    expect(describeCrs('EPSG:28356')).toBe('GDA94 / EPSG:28356')
  })

  it('leaves an unknown code as it is', () => {
    expect(describeCrs('EPSG:32633')).toBe('EPSG:32633')
    expect(describeCrs(null)).toBe('unknown CRS')
  })
})

describe('groupLayers', () => {
  it('lists the default survey first and carries the layer feature numbers', () => {
    expect(older).toMatchObject({
      label: 'Kiama201103-LID1-C3-AHD',
      tileCount: 2,
      pointCount: 10314717,
      crs: 'EPSG:28356',
    })
    expect(older?.areaKm2).toBeCloseTo(8, 1)
    expect(older?.bytes).toBe(23913890 + 11326421)
    expect(newer?.tiles.map((t) => t.layerId)).toEqual(Array(6).fill(newer?.id))
  })

  it('makes one layer of a folder with a single survey', () => {
    const only = groupLayers(parseFootprints(footprints))

    expect(only).toHaveLength(1)
    expect(only[0]?.tiles).toHaveLength(14)
  })

  it('groups tiles of a server that sends no layer features, by their layer label', () => {
    const tilesOnly: FootprintCollection = {
      ...kiama,
      features: kiama.features.filter((feature) => feature.properties.kind === 'tile'),
    }

    const bare = groupLayers(tilesOnly)

    expect(bare.map((group) => [group.label, group.tileCount, group.isDefault])).toEqual([
      ['Kiama201103-LID1-C3-AHD', 2, true],
      ['KiamaCo2018-C3-AHD', 6, false],
    ])
  })

  it('has no group for an empty project', () => {
    expect(groupLayers({ type: 'FeatureCollection', features: [] })).toEqual([])
  })

  it('takes the project CRS from the default survey', () => {
    expect(projectCrsOf(groups)).toBe('EPSG:28356')
    expect(projectCrsOf([])).toBeNull()
  })
})

describe('active survey', () => {
  it('starts on the default survey', () => {
    expect(resolveActiveLayer(groups, null)).toBe(older?.id)
  })

  it('keeps a choice that still exists and falls back when it is gone', () => {
    expect(resolveActiveLayer(groups, newer!.id)).toBe(newer?.id)
    expect(resolveActiveLayer(groups, 'layer_deleted')).toBe(older?.id)
    expect(resolveActiveLayer([], 'layer_x')).toBeNull()
  })

  it('follows the choice in useLayers and the default while nothing was chosen', () => {
    const collection = ref<FootprintCollection>({ type: 'FeatureCollection', features: [] })
    const state = useLayers(collection)
    expect(state.activeId.value).toBeNull()
    expect(state.notice.value).toBeNull()

    collection.value = kiama
    expect(state.activeId.value).toBe(older?.id)
    expect(state.projectCrs.value).toBe('EPSG:28356')

    state.select(newer!.id)
    expect(state.activeId.value).toBe(newer?.id)
    expect(state.active.value?.label).toBe('KiamaCo2018-C3-AHD')

    collection.value = footprints as FootprintCollection
    expect(state.activeId.value).not.toBe(newer?.id)
    expect(state.groups.value).toHaveLength(1)
  })
})

describe('layerNotice', () => {
  it('says nothing for one survey', () => {
    expect(layerNotice(groupLayers(parseFootprints(footprints)), 'x')).toBeNull()
  })

  it('names the count and the survey sites will use', () => {
    expect(layerNotice(groups, older!.id)).toBe(
      'This project has 2 surveys that overlap. Sites use one survey at a time: Kiama201103-LID1-C3-AHD.',
    )
    expect(layerNotice(groups, newer!.id)).toContain('KiamaCo2018-C3-AHD.')
  })
})

describe('overlaps and tooltips', () => {
  it('lists overlaps with other surveys only, biggest first', () => {
    const found = overlapsWithOtherLayers(tile('tile_02'), tileById)

    expect(found).toHaveLength(4)
    expect(found.every((item) => item.layerLabel === 'KiamaCo2018-C3-AHD')).toBe(true)
    expect(found[0]?.fraction).toBe(1)
  })

  it('formats a share of the smaller tile', () => {
    expect(formatPercent(1)).toBe('100%')
    expect(formatPercent(0.999973)).toBe('100%')
    expect(formatPercent(0.42)).toBe('42%')
    expect(formatPercent(0.004)).toBe('<1%')
  })

  it('shows file, points, size, survey, CRS and overlaps for a tile of the active survey', () => {
    const model = tileTooltip(tile('tile_01'), {
      projectCrs: 'EPSG:28356',
      activeId: older!.id,
      tileById,
    })

    expect(model.title).toBe('Kiama201103-LID1-C3-AHD_3026160_56_0002_0002.laz')
    expect(model.lines).toEqual([
      '6,822,382 points · 22.8 MB',
      'Survey: Kiama201103-LID1-C3-AHD (default, active)',
      'CRS: GDA94 / EPSG:28356',
    ])
    expect(model.warning).toBeNull()
    expect(model.overlaps).toEqual([
      '100% with KiamaCo2018-C3-AHD_3036161_56_0001_0001.laz (KiamaCo2018-C3-AHD)',
      '100% with KiamaCo2018-C3-AHD_3036160_56_0001_0001.laz (KiamaCo2018-C3-AHD)',
    ])
  })

  it('explains a tile whose CRS differs from the project', () => {
    const model = tileTooltip(tile('tile_03'), {
      projectCrs: 'EPSG:28356',
      activeId: older!.id,
      tileById,
    })

    expect(model.warning).toBe(
      'GDA2020 / EPSG:7856, differs from project EPSG:28356; only sites drawn on its own survey use it.',
    )
    expect(model.lines).toContain('Survey: KiamaCo2018-C3-AHD')
    expect(model.overlaps[0]).toContain('(Kiama201103-LID1-C3-AHD)')
  })

  it('cuts a long list of overlaps short', () => {
    const base = tile('tile_02')
    const many: TileProperties = {
      ...base,
      overlaps: [
        { id: 'tile_05', fraction: 1 },
        { id: 'tile_06', fraction: 0.9 },
        { id: 'tile_07', fraction: 0.8 },
        { id: 'tile_08', fraction: 0.7 },
      ],
    }

    const model = tileTooltip(many, { projectCrs: null, activeId: null, tileById })

    expect(model.overlaps).toHaveLength(4)
    expect(model.overlaps[3]).toBe('and 1 more')
  })
})
