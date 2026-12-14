import { MEASURE_ATTRIBUTE, type AnnotationCreate } from '@/features/annotations/api'
import type { DraftValues } from '@/features/annotations/form'

import type { MeasureMode, MeasureVertex } from './useMeasureTool'

/** Millimetres are finer than any LiDAR point; picked float coordinates are rounded to them. */
const mm = (value: number) => Math.round(value * 1000) / 1000

/**
 * The POST body that saves a measurement as an annotation of the site: a point (x, y, z), a
 * line or a polygon (points in the site's CRS). The server adds lon/lat and the measurements.
 */
export function measurementAnnotationInput(
  mode: MeasureMode,
  vertices: readonly MeasureVertex[],
  site: { id: string; crs: string },
  values: DraftValues,
): AnnotationCreate {
  const common = {
    title: values.title,
    crs: site.crs,
    siteId: site.id,
    ...(values.note === null ? {} : { note: values.note }),
    attributes: { ...values.attributes, [MEASURE_ATTRIBUTE]: mode },
  }
  if (mode === 'point') {
    const [point] = vertices
    if (!point) throw new RangeError('No point to save')
    return { ...common, x: mm(point.x), y: mm(point.y), z: mm(point.z) }
  }
  return {
    ...common,
    kind: mode === 'distance' ? 'line' : 'polygon',
    points: vertices.map((vertex) => [mm(vertex.x), mm(vertex.y), mm(vertex.z)]),
  }
}
