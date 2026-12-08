import type { Vec3 } from '@/features/measure'
import { DEFAULT_COLOR_RAMP, type ColorRamp } from './colorRamps'

/** Orbit: Potree's turntable about the pivot, Z up. Fly: Potree's first-person camera (W A S D). */
export type ControlMode = 'orbit' | 'fly'
/** Perspective, or orthographic (parallel lines stay parallel: true plan and section views). */
export type Projection = 'perspective' | 'orthographic'

export type CameraPreset = 'top' | 'front' | 'side' | 'extent' | 'reset'

export interface EdlSettings {
  enabled: boolean
  strength: number
  radius: number
}

/** What the camera and display panels change. `null` leaves Potree's own choice. */
export interface ViewerSettings {
  controls: ControlMode
  projection: Projection
  fov: number
  moveSpeed: number | null
  edl: EdlSettings
  pointBudget: number
  elevationRange: [number, number] | null
  /** The colours of Elevation, low to high. */
  colorRamp: ColorRamp
}

export interface CameraState {
  position: Vec3
  target: Vec3
}

export interface ViewerStats {
  visiblePoints: number
  pointBudget: number
  /** Octree nodes held in memory (Potree's cache of decoded nodes), and their points. */
  loadedNodes?: number
  loadedPoints?: number
  /** The bytes of their point buffers: what the cloud takes on the GPU, roughly. */
  loadedBytes?: number
}

export interface MountOptions {
  settings?: Partial<ViewerSettings>
  /** Where the camera starts; the view is fitted to the cloud when missing. */
  camera?: CameraState | null
  /** Called when the point cloud fails to load (or to be added), unless disposed first. */
  onLoadError?: (error: unknown) => void
}

/** Smallest first: the - and = hotkeys step through them. */
export const POINT_BUDGETS = [
  { value: 100_000, label: 'Minimal (100k points)' },
  { value: 300_000, label: 'Light (300k points, tablets)' },
  { value: 500_000, label: 'Reduced (500k points)' },
  { value: 1_000_000, label: 'Standard (1M points)' },
  { value: 2_000_000, label: 'High (2M points)' },
  { value: 3_000_000, label: 'Higher (3M points)' },
  { value: 5_000_000, label: 'Very high (5M points)' },
  { value: 8_000_000, label: 'Maximum (8M points, strong GPU)' },
] as const

export const STANDARD_POINT_BUDGET = 1_000_000

/** The next budget up (1) or down (-1) from `current`, staying at the ends. */
export function stepPointBudget(current: number, direction: 1 | -1): number {
  const values: number[] = POINT_BUDGETS.map((budget) => budget.value)
  const next =
    direction > 0
      ? values.find((value) => value > current)
      : [...values].reverse().find((value) => value < current)
  return next ?? (direction > 0 ? values[values.length - 1]! : values[0]!)
}

export function pointBudgetLabel(value: number): string {
  return (
    POINT_BUDGETS.find((budget) => budget.value === value)?.label ??
    `${value.toLocaleString('en-US')} points`
  )
}

export const DEFAULT_VIEWER_SETTINGS: ViewerSettings = {
  controls: 'orbit',
  projection: 'perspective',
  fov: 60,
  moveSpeed: null,
  edl: { enabled: false, strength: 0.4, radius: 1.4 },
  pointBudget: STANDARD_POINT_BUDGET,
  elevationRange: null,
  colorRamp: DEFAULT_COLOR_RAMP,
}

export const FOV_RANGE = { min: 20, max: 100 } as const
export const EDL_STRENGTH_RANGE = { min: 0, max: 2 } as const
export const EDL_RADIUS_RANGE = { min: 0.5, max: 4 } as const
export const POINT_SIZE_RANGE = { min: 0.5, max: 8, step: 0.5 } as const
