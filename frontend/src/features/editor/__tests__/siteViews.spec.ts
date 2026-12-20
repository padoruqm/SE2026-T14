import { beforeEach, describe, expect, it } from 'vitest'

import { DEFAULT_VIEWER_SETTINGS } from '@/features/viewer/viewerSettings'

import { useSiteViews } from '../siteViews'

const camera = { position: { x: 1, y: 2, z: 3 }, target: { x: 4, y: 5, z: 6 } }

describe('useSiteViews', () => {
  const views = useSiteViews()
  beforeEach(() => views.clear())

  it('starts every site with the default view', () => {
    const view = views.get('site_a')
    expect(view.settings).toEqual(DEFAULT_VIEWER_SETTINGS)
    expect(view.camera).toBeNull()
    expect(view.colorMode).toBeNull()
    expect(view.settings).not.toBe(DEFAULT_VIEWER_SETTINGS)
  })

  it('keeps the camera, colour, point size and EDL of each site apart', () => {
    views.saveCamera('site_a', camera)
    views.update('site_a', {
      pointSize: 3,
      colorMode: 'intensity',
      settings: { edl: { enabled: true, strength: 1, radius: 2 } },
    })

    expect(views.get('site_b').camera).toBeNull()
    expect(views.get('site_b').pointSize).toBe(1)
    expect(views.get('site_b').settings.edl.enabled).toBe(false)

    const restored = views.get('site_a')
    expect(restored.camera).toEqual(camera)
    expect(restored.pointSize).toBe(3)
    expect(restored.colorMode).toBe('intensity')
    expect(restored.settings.edl).toEqual({ enabled: true, strength: 1, radius: 2 })
  })

  it('keeps the shown classes of each site apart, all shown at first', () => {
    expect(views.get('site_a').classes).toEqual({ hidden: [], hideOthers: false })
    views.update('site_a', { classes: { hidden: [9, 12], hideOthers: false } })

    expect(views.get('site_b').classes).toEqual({ hidden: [], hideOthers: false })
    expect(views.get('site_a').classes).toEqual({ hidden: [9, 12], hideOthers: false })
  })

  it('keeps the projection of a site', () => {
    views.update('site_a', { settings: { projection: 'orthographic' } })
    expect(views.get('site_a').settings.projection).toBe('orthographic')
    expect(views.get('site_b').settings.projection).toBe('perspective')
  })

  it('does not replace a saved camera with a missing one', () => {
    views.saveCamera('site_a', camera)
    views.saveCamera('site_a', null)
    expect(views.get('site_a').camera).toEqual(camera)
  })
})
