// The slice of the Potree 1.8.2 viewer that the editing tools use. The tools get the
// raw `Potree.Viewer` instance (not the handle of features/viewer) because they add
// volumes to its scene and read its camera and point cloud material.

import type { CameraLike } from '@/features/viewer/projection'

export interface Vec3Like {
  x: number
  y: number
  z: number
}

export interface Vector3Like extends Vec3Like {
  set(x: number, y: number, z: number): unknown
}

export interface Euler3Like {
  x: number
  y: number
  z: number
  set(x: number, y: number, z: number): unknown
}

type Listener = (event: { type: string; [key: string]: unknown }) => void

export interface EventTargetLike {
  addEventListener(type: string, listener: Listener): void
  removeEventListener(type: string, listener: Listener): void
}

/** Potree's `BoxVolume`: a unit cube moved, scaled and turned by its transform. */
export interface BoxVolumeLike extends EventTargetLike {
  position: Vector3Like
  scale: Vector3Like
  rotation: Euler3Like
  visible: boolean
  showVolumeLabel: boolean
  label: { visible: boolean }
  /** With the viewer's clip task, the points outside (or inside) the box are not drawn. */
  clip?: boolean
  material: { color: { set(color: number): unknown }; opacity: number }
  frame: { material: { color: { set(color: number): unknown } } }
  update(): void
}

export interface TransformationToolLike {
  scene: unknown
  /** Hit volumes of every handle; dropping the x and y rotation ones leaves only z. */
  pickVolumes: unknown[]
  rotationHandles: Record<string, { node: { visible: boolean }; translateNode?: unknown }>
}

export interface InputHandlerLike extends EventTargetLike {
  selection: unknown[]
  toggleSelection(object: unknown): void
  deselect(object: unknown): void
}

export interface PointCloudMaterialLike {
  activeAttributeName: string
  elevationRange: [number, number]
  gradient: unknown
}

export interface PointCloudLike {
  material: PointCloudMaterialLike
  getAttributes(): { attributes: { name: string; range: [number | number[], number | number[]] }[] }
}

export interface RayLike {
  origin: Vec3Like
  direction: Vec3Like
}

export interface PotreeViewerLike extends EventTargetLike {
  renderer: { domElement: HTMLCanvasElement; render(scene: unknown, camera: unknown): void }
  useEDL?: boolean
  useHQ?: boolean
  /** Potree's background: 'gradient', 'black', 'white', or null for the light grey of the page. */
  background?: string | null
  scene: {
    pointclouds: PointCloudLike[]
    volumes: unknown[]
    addVolume(volume: unknown): void
    removeVolume(volume: unknown): void
    getActiveCamera(): CameraLike
  }
  inputHandler: InputHandlerLike
  transformationTool: TransformationToolLike
  setTopView?(): void
  /** Potree.ClipTask: what clip volumes do to the points. */
  setClipTask?(task: number): void
  clipTask?: number
}

export type GradientStops = [number, { r: number; g: number; b: number }][]

export interface PotreeNamespace {
  BoxVolume: new () => BoxVolumeLike
  Utils: {
    getMousePointCloudIntersection(
      mouse: { x: number; y: number },
      camera: CameraLike,
      viewer: PotreeViewerLike,
      pointClouds: unknown[],
    ): { location: Vec3Like } | null
    mouseToRay(
      mouse: { x: number; y: number },
      camera: CameraLike,
      width: number,
      height: number,
    ): RayLike
  }
  Gradients: Record<string, GradientStops>
  ClipTask?: { NONE: number; HIGHLIGHT: number; SHOW_INSIDE: number; SHOW_OUTSIDE: number }
}

/** `window.Potree` is typed by features/viewer for what it needs; the tools read more of it. */
export function getPotree(): PotreeNamespace | null {
  const potree = window.Potree as unknown as Partial<PotreeNamespace> | undefined
  return potree && typeof potree.BoxVolume === 'function' ? (potree as PotreeNamespace) : null
}

function isViewer(value: unknown): value is PotreeViewerLike {
  const candidate = value as Partial<PotreeViewerLike> | null
  return (
    typeof value === 'object' &&
    candidate !== null &&
    typeof candidate.scene === 'object' &&
    candidate.scene !== null &&
    typeof candidate.renderer === 'object' &&
    candidate.renderer !== null
  )
}

/**
 * The `viewer` prop is the raw Potree viewer; the handle of features/viewer is accepted
 * too when it exposes it as `raw`. Null while there is no viewer yet.
 */
export function resolveViewer(input: unknown): PotreeViewerLike | null {
  if (isViewer(input)) return input
  const wrapped = (input as { raw?: unknown } | null)?.raw
  return isViewer(wrapped) ? wrapped : null
}

/** The first point cloud of the scene, if one has loaded. */
export function firstPointCloud(viewer: PotreeViewerLike): PointCloudLike | null {
  return viewer.scene.pointclouds[0] ?? null
}

export interface DataBounds {
  min: [number, number, number]
  max: [number, number, number]
}

/** The extent of the loaded cloud in world coordinates, from its position attribute. */
export function pointCloudBounds(cloud: PointCloudLike): DataBounds | null {
  const position = cloud
    .getAttributes()
    .attributes.find((attribute) => attribute.name === 'position')
  const [min, max] = position?.range ?? []
  if (!Array.isArray(min) || !Array.isArray(max) || min.length < 3 || max.length < 3) return null
  return {
    min: [min[0]!, min[1]!, min[2]!],
    max: [max[0]!, max[1]!, max[2]!],
  }
}

/** Calls `listener` after each frame the viewer renders. Returns the unsubscribe function. */
export function onViewerUpdate(viewer: PotreeViewerLike, listener: () => void): () => void {
  viewer.addEventListener('update', listener)
  return () => viewer.removeEventListener('update', listener)
}
