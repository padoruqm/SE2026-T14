const BYTE_UNITS = ['B', 'KB', 'MB', 'GB', 'TB']

export function formatBytes(bytes: number): string {
  if (!Number.isFinite(bytes) || bytes < 0) return '-'
  let value = bytes
  let unit = 0
  while (value >= 1024 && unit < BYTE_UNITS.length - 1) {
    value /= 1024
    unit++
  }
  const digits = unit === 0 || value >= 100 ? 0 : value >= 10 ? 1 : 2
  return `${value.toFixed(digits)} ${BYTE_UNITS[unit]}`
}

export function formatPointCount(count: number): string {
  if (!Number.isFinite(count) || count < 0) return '-'
  if (count >= 1e9) return `${(count / 1e9).toFixed(2)} G`
  if (count >= 1e6) return `${(count / 1e6).toFixed(1)} M`
  if (count >= 1e3) return `${(count / 1e3).toFixed(1)} k`
  return String(count)
}

export function formatExactCount(count: number): string {
  return Number.isFinite(count) ? count.toLocaleString('en-US') : '-'
}

export function formatArea(km2: number): string {
  if (km2 < 0.01) return `${(km2 * 1e6).toFixed(0)} m²`
  return `${km2 < 10 ? km2.toFixed(2) : km2.toFixed(1)} km²`
}

/** The tile code in a file name: its longest run of digits (3026160, 2837). */
export function tileCode(name: string): string {
  const tokens = name
    .replace(/\.(copc\.)?la[sz]$/i, '')
    .split(/[_-]/)
    .filter((s) => /^\d+$/.test(s))
  return tokens.reduce((best, s) => (s.length >= best.length ? s : best), '') || name
}
