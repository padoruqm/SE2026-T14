// One picking service per Potree viewer: the only code that listens for clicks on the canvas
// for tools. Exactly one tool owns it at a time; a tool that claims it displaces the previous
// owner, which is told through `onRelease` so it can drop its drawing. Every tool of the editor
// (measure, annotate, polygon cut) and the legacy viewer page go through it.

import type { Vec3 } from '@/features/measure/measurement'

import type { CameraLike } from './projection'

/** Attributes of the picked LAS point, when the octree has them. */
export interface PickedAttributes {
  classification?: number
  intensity?: number
  returnNumber?: number
  numberOfReturns?: number
}

export interface PickHit extends Vec3 {
  attributes: PickedAttributes
}

export interface PickEvent {
  /** Canvas pixels from the top left. */
  mouse: { x: number; y: number }
  /** The point of the cloud under the cursor (computed on first call), or null. */
  pick(): PickHit | null
}

export interface PickHandlers {
  onClick(event: PickEvent): void
  /** A second click at the same spot right after the first; the first was a click too. */
  onDoubleClick?(event: PickEvent): void
  /** Another tool took over, or everything was released (tab, site or viewer change). */
  onRelease?(): void
}

export interface PickingService {
  /** The current owner, or null. */
  readonly owner: string | null
  /** Make `owner` the one tool that gets clicks. Returns its release (a no-op once displaced). */
  claim(owner: string, handlers: PickHandlers): () => void
  /** Release whoever owns it, telling them. */
  releaseAll(): void
  /** The point under a canvas position (snapping at most PICK_RADIUS_PX), or null. */
  pickAt(mouse: { x: number; y: number }): PickHit | null
  onOwnerChange(listener: (owner: string | null) => void): () => void
  dispose(): void
}

/** A pointer that moves farther than this between press and release is a camera drag. */
export const MAX_CLICK_MOVEMENT_PX = 4
/**
 * Potree picks the point nearest the cursor inside a square window, 65 px by default: a click
 * on empty ground or sky then lands on a point up to 45 px away. 15 px (7 px each side) keeps
 * the snap to the point under the cursor, as CloudCompare does, and misses on empty space.
 */
export const PICK_WINDOW_PX = 15
/** Two clicks this close in time and space are a double click. */
export const DOUBLE_CLICK_MS = 350
export const DOUBLE_CLICK_PX = 6

interface RawPoint {
  position: Vec3
  [attribute: string]: unknown
}

interface PickableCloud {
  pick?(
    viewer: unknown,
    camera: CameraLike,
    ray: unknown,
    params: { x: number; y: number; pickWindowSize: number },
  ): RawPoint | null
}

export interface PickingViewer {
  renderer: { domElement: HTMLElement }
  scene: { pointclouds: unknown[]; getActiveCamera(): CameraLike }
}

export interface PickingPotree {
  Utils: {
    mouseToRay?(mouse: { x: number; y: number }, camera: CameraLike, w: number, h: number): unknown
    getMousePointCloudIntersection(
      mouse: { x: number; y: number },
      camera: CameraLike,
      viewer: never,
      pointClouds: unknown[],
    ): { location: Vec3; point?: RawPoint } | null
  }
}

function first(value: unknown): number | undefined {
  const item =
    ArrayBuffer.isView(value) || Array.isArray(value) ? (value as ArrayLike<number>)[0] : value
  return typeof item === 'number' && Number.isFinite(item) ? item : undefined
}

export function pickedAttributes(point: Partial<RawPoint> | undefined): PickedAttributes {
  if (!point) return {}
  const attributes: PickedAttributes = {}
  const classification = first(point.classification)
  const intensity = first(point.intensity)
  const returnNumber = first(point['return number'])
  const numberOfReturns = first(point['number of returns'])
  if (classification !== undefined) attributes.classification = classification
  if (intensity !== undefined) attributes.intensity = intensity
  if (returnNumber !== undefined) attributes.returnNumber = returnNumber
  if (numberOfReturns !== undefined) attributes.numberOfReturns = numberOfReturns
  return attributes
}

function distance(a: Vec3, b: Vec3): number {
  return Math.hypot(a.x - b.x, a.y - b.y, a.z - b.z)
}

/** The point under `mouse`: the nearest one to the camera among the clouds' picks. */
export function pickPoint(
  viewer: PickingViewer,
  potree: PickingPotree,
  mouse: { x: number; y: number },
): PickHit | null {
  const camera = viewer.scene.getActiveCamera()
  const canvas = viewer.renderer.domElement
  const clouds = viewer.scene.pointclouds as PickableCloud[]
  const mouseToRay = potree.Utils.mouseToRay
  if (!mouseToRay || clouds.some((cloud) => typeof cloud.pick !== 'function')) {
    // Fakes in tests and anything unexpected: Potree's own helper (65 px window).
    const hit = potree.Utils.getMousePointCloudIntersection(mouse, camera, viewer as never, clouds)
    if (!hit) return null
    const { x, y, z } = hit.location
    return { x, y, z, attributes: pickedAttributes(hit.point) }
  }
  const ray = mouseToRay(mouse, camera, canvas.clientWidth, canvas.clientHeight)
  const eye = (camera as unknown as { position: Vec3 }).position
  let best: RawPoint | null = null
  for (const cloud of clouds) {
    const point = cloud.pick!(viewer, camera, ray, {
      x: mouse.x,
      y: canvas.clientHeight - mouse.y,
      pickWindowSize: PICK_WINDOW_PX,
    })
    if (!point?.position) continue
    if (!best || distance(eye, point.position) < distance(eye, best.position)) {
      best = point
    }
  }
  if (!best) return null
  const { x, y, z } = best.position
  return { x, y, z, attributes: pickedAttributes(best) }
}

export function createPickingService(viewer: PickingViewer, potree: PickingPotree): PickingService {
  const canvas = viewer.renderer.domElement
  let current: { owner: string; handlers: PickHandlers; token: object } | null = null
  let pressedAt: { x: number; y: number } | null = null
  let lastClick: { x: number; y: number; time: number } | null = null
  let savedCursor = ''
  let attached = false
  const listeners = new Set<(owner: string | null) => void>()

  const notify = () => {
    for (const listener of listeners) listener(current?.owner ?? null)
  }

  function event(mouse: { x: number; y: number }): PickEvent {
    let cached: PickHit | null | undefined
    return {
      mouse,
      pick: () => (cached === undefined ? (cached = pickPoint(viewer, potree, mouse)) : cached),
    }
  }

  const onDown = (e: PointerEvent) => {
    pressedAt = e.button === 0 && e.isPrimary !== false ? { x: e.clientX, y: e.clientY } : null
  }
  const onUp = (e: PointerEvent) => {
    const start = pressedAt
    pressedAt = null
    const owner = current
    if (!owner || !start || e.button !== 0) return
    if (Math.hypot(e.clientX - start.x, e.clientY - start.y) > MAX_CLICK_MOVEMENT_PX) return
    const bounds = canvas.getBoundingClientRect()
    const mouse = { x: e.clientX - bounds.left, y: e.clientY - bounds.top }
    const now = e.timeStamp || performance.now()
    const double =
      !!lastClick &&
      now - lastClick.time <= DOUBLE_CLICK_MS &&
      Math.hypot(mouse.x - lastClick.x, mouse.y - lastClick.y) <= DOUBLE_CLICK_PX
    lastClick = double ? null : { ...mouse, time: now }
    if (double && owner.handlers.onDoubleClick) owner.handlers.onDoubleClick(event(mouse))
    else owner.handlers.onClick(event(mouse))
  }
  // Potree's orbit controls fly to a double-clicked point; a tool finishing with a double
  // click must not move the camera. Window capture runs before the canvas' own listeners.
  const onDoubleClick = (e: MouseEvent) => {
    if (current && e.target === canvas) e.stopImmediatePropagation()
  }

  function attach(): void {
    attached = true
    canvas.addEventListener('pointerdown', onDown)
    canvas.addEventListener('pointerup', onUp)
    window.addEventListener('dblclick', onDoubleClick, true)
    savedCursor = canvas.style.cursor
    canvas.style.cursor = 'crosshair'
  }

  function detach(): void {
    if (!attached) return
    attached = false
    canvas.removeEventListener('pointerdown', onDown)
    canvas.removeEventListener('pointerup', onUp)
    window.removeEventListener('dblclick', onDoubleClick, true)
    canvas.style.cursor = savedCursor
    pressedAt = null
    lastClick = null
  }

  function drop(tell: boolean): void {
    const previous = current
    if (!previous) return
    current = null
    detach()
    notify()
    if (tell) previous.handlers.onRelease?.()
  }

  return {
    get owner() {
      return current?.owner ?? null
    },
    claim(owner, handlers) {
      const previous = current
      const token = {}
      current = { owner, handlers, token }
      lastClick = null
      if (!attached) attach()
      // The displaced tool hears about it after the new owner is in place, so its cleanup
      // cannot release the newcomer by mistake.
      previous?.handlers.onRelease?.()
      notify()
      return () => {
        if (current?.token === token) drop(false)
      }
    },
    releaseAll() {
      drop(true)
    },
    pickAt(mouse) {
      return pickPoint(viewer, potree, mouse)
    },
    onOwnerChange(listener) {
      listeners.add(listener)
      return () => listeners.delete(listener)
    },
    dispose() {
      drop(true)
      listeners.clear()
    },
  }
}

const services = new WeakMap<object, PickingService>()

/** The picking service of this viewer, made on first use. */
export function pickingServiceFor(viewer: PickingViewer, potree: PickingPotree): PickingService {
  let service = services.get(viewer)
  if (!service) {
    service = createPickingService(viewer, potree)
    services.set(viewer, service)
  }
  return service
}

/** Forget the service of a viewer that is going away, releasing its owner. */
export function disposePickingService(viewer: object): void {
  services.get(viewer)?.dispose()
  services.delete(viewer)
}
