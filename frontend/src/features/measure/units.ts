export interface DistanceUnit {
  /** Text to show after a distance. */
  label: string
  /** True when coordinates are angles, so a straight-line distance is meaningless. */
  geographic: boolean
}

const EPSG = /^EPSG:(\d+)$/i

/** Projected CRSs in metres that the surveys of this team use, as inclusive EPSG ranges. */
const METRIC_RANGES: readonly [number, number][] = [
  [32601, 32660], // WGS 84 / UTM north
  [32701, 32760], // WGS 84 / UTM south
  [28348, 28358], // GDA94 / MGA zones 48-58 (NSW tiles: 28356)
  [7846, 7859], // GDA2020 / MGA zones 46-59
  [2193, 2193], // NZGD2000 / New Zealand Transverse Mercator (LINZ tiles)
  [3405, 3406], // VN-2000 / UTM zones 48N and 49N
  [25828, 25838], // ETRS89 / UTM
  [26901, 26923], // NAD83 / UTM
]

/**
 * Work out how to label distances for a CRS such as `EPSG:32648`. Only codes that
 * are clearly metric or clearly angular are recognised; everything else is
 * reported as plain "units" rather than guessed.
 */
export function distanceUnit(crs: string | null): DistanceUnit {
  const code = Number(EPSG.exec(crs?.trim() ?? '')?.[1])
  if (!Number.isInteger(code)) return { label: 'units', geographic: false }

  // EPSG 4000-4999 are geographic CRSs, except 4978 which is geocentric (metres).
  if (code >= 4000 && code <= 4999 && code !== 4978) return { label: '°', geographic: true }
  if (code === 4978 || code === 3857) return { label: 'm', geographic: false }
  if (METRIC_RANGES.some(([from, to]) => code >= from && code <= to)) {
    return { label: 'm', geographic: false }
  }
  return { label: 'units', geographic: false }
}

/** A length for display: three decimals and the unit of the CRS. */
export function formatLength(value: number, crs: string | null): string {
  return `${value.toFixed(3)} ${distanceUnit(crs).label}`
}

const grouped = (value: number, digits: number) =>
  value.toLocaleString('en-US', { minimumFractionDigits: digits, maximumFractionDigits: digits })

/**
 * A length for the measure tool: centimetres (LiDAR tiles are stored at 1 cm or 1 mm, and
 * their accuracy is a few centimetres at best), thousands grouped, with the CRS unit.
 */
export function formatDistance(value: number, crs: string | null): string {
  return `${grouped(value, 2)} ${distanceUnit(crs).label}`
}

/** A height difference with its sign: `+1.25 m`, `-0.40 m`. */
export function formatSignedDistance(value: number, crs: string | null): string {
  const text = formatDistance(Math.abs(value), crs)
  return Number(Math.abs(value).toFixed(2)) === 0 ? text : `${value < 0 ? '−' : '+'}${text}`
}

/** An area in square units; large areas in metres also in hectares. */
export function formatArea(value: number, crs: string | null): string {
  const { label } = distanceUnit(crs)
  const unit = label === 'units' ? 'units²' : `${label}²`
  const text = `${grouped(value, 1)} ${unit}`
  return label === 'm' && value >= 10_000 ? `${text} (${grouped(value / 10_000, 2)} ha)` : text
}

/** A signed number with a real minus sign and no "-0.0". */
export function signed(value: number, digits: number): string {
  const text = Math.abs(value).toFixed(digits)
  if (Number(text) === 0) return text
  return `${value < 0 ? '−' : '+'}${text}`
}

/** `+12.3° (+21.8 %)`; a vertical leg has no percent. */
export function formatSlope(degrees: number, percent: number | null): string {
  const angle = `${signed(degrees, 1)}°`
  return percent === null ? angle : `${angle} (${signed(percent, 1)} %)`
}

/** A coordinate: millimetres in a projected CRS, 7 decimals in degrees. */
export function formatCoordinate(value: number, crs: string | null): string {
  return value.toFixed(distanceUnit(crs).geographic ? 7 : 3)
}
