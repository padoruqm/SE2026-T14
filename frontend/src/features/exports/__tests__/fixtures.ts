import type { ExportRecord } from '../api'

export function exportRecord(overrides: Partial<ExportRecord> = {}): ExportRecord {
  const id = overrides.id ?? 'exp_1'
  return {
    id,
    projectId: 'prj_1',
    projectName: 'Kiama',
    siteId: 'site_1',
    siteName: 'Harbour',
    filename: 'Kiama_Harbour_20261202-090000.laz',
    format: 'laz',
    sizeBytes: 1_258_291,
    pointCount: 355_855,
    bounds: { minX: 303600, minY: 6160800, minZ: -2, maxX: 304400, maxY: 6161600, maxZ: 60 },
    crs: 'EPSG:28356',
    classesKept: [2, 3, 4, 5, 6, 9],
    recipe: { version: 1, ops: [] },
    note: null,
    hidden: false,
    createdBy: 'editor',
    createdAt: '2026-12-02T09:00:00Z',
    downloadUrl: `/api/exports/${id}/download`,
    viewerUrl: `/api/exports/${id}/viewer/metadata.json`,
    ...overrides,
  }
}

export const exportFixture = exportRecord

/** Three exports of two projects, newest first. */
export const RECORDS: ExportRecord[] = [
  exportRecord({
    id: 'exp_3',
    siteId: 'site_2',
    siteName: 'Blowhole',
    filename: 'Kiama_Blowhole_20261202-110000.las',
    format: 'las',
    createdAt: '2026-12-02T11:00:00Z',
    note: 'Ground only',
  }),
  exportRecord({
    id: 'exp_2',
    projectId: 'prj_2',
    projectName: 'Auckland',
    siteId: 'site_9',
    siteName: 'Muriwai',
    filename: 'Auckland_Muriwai_20261202-100000.laz',
    crs: 'EPSG:2193',
    classesKept: null,
    createdAt: '2026-12-02T10:00:00Z',
  }),
  exportRecord({ id: 'exp_1' }),
]
