/** The "Light" budget of the display panel, for tablets. */
export const LIGHT_POINT_BUDGET = 300_000

export interface DeviceInfo {
  /** A touch screen is the main pointer (`(pointer: coarse)`). */
  touch: boolean
  /** `navigator.deviceMemory` in GB (Chromium only, capped at 8); null where it is not reported. */
  memoryGb: number | null
}

export function readDevice(): DeviceInfo {
  if (typeof window === 'undefined') return { touch: false, memoryGb: null }
  const coarse =
    typeof window.matchMedia === 'function' && window.matchMedia('(pointer: coarse)').matches
  const touch = coarse && (navigator.maxTouchPoints ?? 0) > 0
  const memory = (navigator as Navigator & { deviceMemory?: number }).deviceMemory
  return { touch, memoryGb: typeof memory === 'number' && memory > 0 ? memory : null }
}

/**
 * Why the light point budget is chosen by default, or null when the standard one is kept: a
 * touch device that reports 4 GB of memory or less. Browsers that do not report memory (Safari,
 * Firefox) keep the standard budget; the person can still pick Light.
 */
export function lightBudgetReason({ touch, memoryGb }: DeviceInfo): string | null {
  if (!touch || memoryGb === null || memoryGb > 4) return null
  return `Light budget chosen for this touch device (${memoryGb} GB of memory reported).`
}
