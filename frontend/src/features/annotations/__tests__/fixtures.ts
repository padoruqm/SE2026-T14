import type { Annotation } from '../api'

/** Kiama Blowhole as the backend stores it (EPSG:28356, converted with pyproj). */
export function annotation(overrides: Partial<Annotation> = {}): Annotation {
  return {
    id: 'ann_1',
    projectId: 'prj_1',
    siteId: null,
    title: 'Kiama Blowhole',
    note: 'Rock platform, spray at high tide',
    lon: 150.8641,
    lat: -34.6716,
    x: 304303.982,
    y: 6161298.659,
    z: null,
    crs: 'EPSG:28356',
    attributes: { material: 'latite', height_m: 12.5, checked: true, source: null },
    createdBy: 'editor',
    createdAt: '2026-12-02T10:00:00Z',
    updatedAt: '2026-12-02T10:00:00Z',
    kind: 'point',
    points: null,
    lonlat: null,
    measurements: null,
    ...overrides,
  }
}
