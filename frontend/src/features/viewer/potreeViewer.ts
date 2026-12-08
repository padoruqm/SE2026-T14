// Potree 1.8.2 is a classic script that sets `window.Potree` and finds its workers
// through `document.currentScript`, so it is served from public/potree (see
// scripts/fetch-potree.sh) and loaded with script tags instead of being bundled.

import type { Vec3 } from '@/features/measure'

import { classificationScheme, type ClassVisibility } from './classVisibility'
import type { ColorMode, PointAttributeInfo } from './colorModes'
import {
  DEFAULT_VIEW_ANGLES,
  PRESET_ANGLES,
  closeUpCamera,
  fitCamera,
  type Bounds3,
  type ViewAngles,
} from './fitCamera'
import { disposePickingService, pickingServiceFor, type PickingService } from './pickingService'
import { potreeGradient } from './colorRamps'
import { projectToScreen, type CameraLike, type ScreenPoint } from './projection'
import { backgroundOption, type PotreeBackground, type SceneBackground } from './sceneBackground'
import {
  DEFAULT_VIEWER_SETTINGS,
  type CameraPreset,
  type CameraState,
  type MountOptions,
  type ViewerSettings,
  type ViewerStats,
} from './viewerSettings'

interface PotreeRenderer {
  domElement: HTMLElement
  setAnimationLoop(callback: null): void
  dispose(): void
  forceContextLoss(): void
}

interface PotreeMaterial {
  useOrthographicCamera?: boolean
  size: number
  activeAttributeName: string
  elevationRange?: [number, number]
  gradient?: unknown
}

interface PotreeView {
  position: Vec3 & { set(x: number, y: number, z: number): void }
  yaw: number
  pitch: number
  radius: number
  getPivot(): Vec3
  lookAt(x: number, y: number, z: number): void
  /** Moves the camera to `position` looking at `target`, animated over `duration` ms. */
  setView?(position: number[], target: number[], duration?: number): void
}

interface PotreeControls {
  lockElevation?: boolean
  /** Orbit controls: the pan still to apply, in fractions of the canvas size. */
  panDelta?: { x: number; y: number }
}

interface PotreeAttribute {
  name: string
  /** A single value for one-channel attributes, one value per channel otherwise. */
  range: [number | number[], number | number[]]
}

interface PotreePointCloud {
  material: PotreeMaterial
  numVisiblePoints?: number
  getAttributes(): { attributes: PotreeAttribute[] }
  /** The octree; its root node owns every node loaded for this cloud. */
  pcoGeometry?: { root: unknown }
}

/** Potree's global cache of loaded octree nodes, shared by every viewer on the page. */
interface PotreeLru {
  /** Free the decoded points of `node` and its loaded descendants and forget them. */
  disposeDescendants(node: unknown): void
  /** The loaded nodes, by id; their geometry holds the point buffers. */
  items?: Record<
    string,
    { node?: { geometry?: { attributes?: Record<string, { array?: { byteLength: number } }> } } }
  >
  elements?: number
  numPoints?: number
}

export interface PotreeViewer {
  renderer: PotreeRenderer
  scene: {
    addPointCloud(pointCloud: unknown): void
    pointclouds: unknown[]
    getActiveCamera(): CameraLike
    view: PotreeView
  }
  orbitControls: PotreeControls & { sceneControls?: unknown }
  fpControls: PotreeControls
  /** The active controls; `stop` drops the inertia left from the last drag. */
  controls?: { stop?(): void }
  inputHandler?: { mouse?: { x: number; y: number } }
  addEventListener(type: string, listener: () => void): void
  removeEventListener(type: string, listener: () => void): void
  setControls(controls: PotreeControls): void
  /** Potree draws 'gradient', 'black' and 'white' itself; null leaves the canvas transparent. */
  setBackground?(background: PotreeBackground): void
  /** Replaces the classification scheme (colours and visibility of each class code). */
  setClassifications?(scheme: Record<string, unknown>): void
  setPointBudget(budget: number): void
  getPointBudget(): number
  setEDLEnabled(enabled: boolean): void
  getEDLEnabled(): boolean
  setEDLStrength(strength: number): void
  getEDLStrength(): number
  setEDLRadius(radius: number): void
  getEDLRadius(): number
  setFOV(fov: number): void
  /** Potree.CameraMode; also tells the loaded point clouds' materials. */
  setCameraMode?(mode: number): void
  getFOV(): number
  setMoveSpeed(speed: number): void
  getMoveSpeed(): number
  fitToScreen(): void
  setTopView(): void
  setFrontView(): void
  setLeftView(): void
}

interface PotreeUtils {
  /** `mouse` is in pixels from the top left of the canvas; `location` is in world coordinates. */
  getMousePointCloudIntersection(
    mouse: { x: number; y: number },
    camera: CameraLike,
    viewer: PotreeViewer,
    pointClouds: unknown[],
  ): { location: Vec3 } | null
}

export interface PotreeGlobal {
  Viewer: new (element: HTMLElement) => PotreeViewer
  Utils: PotreeUtils
  loadPointCloud(url: string, name?: string): Promise<{ pointcloud: unknown }>
  lru?: PotreeLru
  Features?: { SHADER_EDL?: { isSupported(): boolean } }
  CameraMode?: { ORTHOGRAPHIC: number; PERSPECTIVE: number }
  /** Decoder workers waiting for work, by script URL. */
  workerPool?: { workers: Record<string, Worker[]> }
  /** Global map from each point cloud ever rendered to its last transform. */
  _pointcloudTransformVersion?: Map<unknown, unknown>
}

declare global {
  interface Window {
    Potree?: PotreeGlobal
  }
}

// Potree names the attribute that colors the points; RGB is called `rgba`.
const COLOR_ATTRIBUTES: Record<ColorMode, string> = {
  rgb: 'rgba',
  elevation: 'elevation',
  intensity: 'intensity',
  classification: 'classification',
}

const SETTINGS_EVENTS = [
  'fov_changed',
  'use_edl_changed',
  'edl_radius_changed',
  'edl_strength_changed',
  'point_budget_changed',
  'move_speed_changed',
]

export interface PotreeViewerHandle {
  setPointSize(size: number): void
  setColorMode(mode: ColorMode): void
  resetView(): void
  /** Change camera and display settings; anything left out stays as it is. */
  applySettings(settings: Partial<ViewerSettings>): void
  /** The settings in force, including changes Potree made itself (such as the fly speed). */
  getSettings(): ViewerSettings
  /** False when this browser cannot draw eye-dome lighting; turning it on then has no effect. */
  supportsEdl(): boolean
  /** The full elevation range of the cloud, once it has loaded. */
  getElevationBounds(): [number, number] | null
  /** Null until the cloud has loaded. */
  getCamera(): CameraState | null
  setCamera(camera: CameraState): void
  setPreset(preset: CameraPreset): void
  getStats(): ViewerStats
  /** Call `listener` when a setting changes, whoever changed it. Returns an unsubscribe function. */
  onSettingsChange(listener: () => void): () => void
  /** The raw Potree.Viewer, for tools that need more than this handle offers. */
  readonly raw: PotreeViewer
  /** The one owner of canvas clicks for tools (see pickingService.ts). */
  readonly picking: PickingService
  setBackground(background: SceneBackground): void
  /** Which classes are drawn (display only; works in every colour mode). */
  setClassVisibility(visibility: ClassVisibility): void
  /** Make the middle of the cloud the pivot and bring it to the middle of the view. */
  setPivotAtCenter(): void
  /**
   * Call `onPick` with the world coordinates of the point under the cursor after a
   * click. Drags (camera moves) are ignored. Claims the picking service, so any other
   * tool stops; `onRelease` runs when another tool takes it. Returns a function that stops.
   */
  enableMeasure(onPick: (point: Vec3) => void, onRelease?: () => void): () => void
  /**
   * Fly the camera to a close view of `point` (world coordinates), `distance` metres away,
   * keeping the side it looks from.
   */
  flyTo(point: Vec3, distance: number): void
  /** The tight bounds of the cloud (from its position attribute), once it has loaded. */
  getBounds(): Bounds3 | null
  /** Canvas pixel position of a world point, for drawing markers over the viewer. */
  project(point: Vec3): ScreenPoint
  /** Call `listener` after every frame the viewer updates. Returns an unsubscribe function. */
  onUpdate(listener: () => void): () => void
  dispose(): void
}

type ListenerArgs = Parameters<EventTarget['addEventListener']>

/**
 * Run `create` and record the listeners it adds to `window`, `document` and the body,
 * so they can be removed later with `remove`.
 */
export function recordGlobalListeners<T>(create: () => T): { value: T; remove: () => void } {
  const added: [EventTarget, ListenerArgs][] = []
  const targets: EventTarget[] = [window, document, document.body]
  // In browsers the method comes from the prototype, so the patch is an own property
  // that is simply deleted again; an own method is put back as it was.
  const saved = targets.map((target) => ({
    own: Object.hasOwnProperty.call(target, 'addEventListener'),
    original: target.addEventListener,
  }))
  targets.forEach((target, index) => {
    const { original } = saved[index]!
    target.addEventListener = function (this: EventTarget, ...args: ListenerArgs) {
      added.push([target, args])
      return original.apply(this, args)
    }
  })
  try {
    return {
      value: create(),
      remove() {
        for (const [target, [type, listener, options]] of added.splice(0)) {
          target.removeEventListener(type, listener, options)
        }
      },
    }
  } finally {
    targets.forEach((target, index) => {
      const { own, original } = saved[index]!
      if (own) target.addEventListener = original
      else delete (target as { addEventListener?: unknown }).addEventListener
    })
  }
}

function stopEvent(event: Event) {
  event.stopImmediatePropagation()
}

/**
 * Potree's orbit controls rotate with one finger, zoom with a pinch and pan only with three
 * fingers. Tablets expect two-finger pan, so the middle of two touches moves the view the way
 * Potree's three-finger pan does; the pinch zoom keeps working at the same time.
 */
export function enableTwoFingerPan(
  canvas: HTMLElement,
  controls: () => PotreeControls | null,
): () => void {
  let previous: { x: number; y: number } | null = null
  const middle = (touches: TouchList) => ({
    x: (touches[0]!.pageX + touches[1]!.pageX) / 2,
    y: (touches[0]!.pageY + touches[1]!.pageY) / 2,
  })
  const onTouch = (event: TouchEvent) => {
    if (event.touches.length !== 2) {
      previous = null
      return
    }
    const current = middle(event.touches)
    const pan = controls()?.panDelta
    if (event.type === 'touchmove' && previous && pan) {
      pan.x += (current.x - previous.x) / Math.max(1, canvas.clientWidth)
      pan.y += (current.y - previous.y) / Math.max(1, canvas.clientHeight)
    }
    previous = current
  }
  for (const type of ['touchstart', 'touchmove', 'touchend', 'touchcancel'] as const) {
    canvas.addEventListener(type, onTouch, { passive: true })
  }
  return () => {
    for (const type of ['touchstart', 'touchmove', 'touchend', 'touchcancel'] as const) {
      canvas.removeEventListener(type, onTouch)
    }
  }
}

const SCRIPTS = [
  'libs/jquery-3.1.1.min.js',
  'libs/BinaryHeap.js',
  'libs/tween.min.js',
  'libs/proj4.js',
  'potree.js',
]

let loading: Promise<PotreeGlobal> | null = null

function loadScript(src: string): Promise<void> {
  return new Promise((resolve, reject) => {
    const script = document.createElement('script')
    script.src = src
    script.async = false
    script.onload = () => resolve()
    script.onerror = () => reject(new Error(`Failed to load ${src}`))
    document.head.append(script)
  })
}

export function loadPotree(baseUrl = `${import.meta.env.BASE_URL}potree/`): Promise<PotreeGlobal> {
  loading ??= Promise.all(SCRIPTS.map((path) => loadScript(baseUrl + path))).then(() => {
    if (typeof window.Potree?.Viewer !== 'function') throw new Error('Potree failed to load')
    return window.Potree
  })
  loading.catch(() => {
    loading = null
  })
  return loading
}

function attributeInfo({ name, range }: PotreeAttribute): PointAttributeInfo {
  return { name, min: [range[0]].flat(), max: [range[1]].flat() }
}

/**
 * The tight bounds of the points. PotreeConverter 2 writes a cubic `boundingBox` (what Potree's
 * own fitToScreen uses, so a flat site ends up small in the view) and the real extent as the
 * min and max of the position attribute.
 */
export function cloudBounds(attributes: readonly PotreeAttribute[]): Bounds3 | null {
  const position = attributes.find((attribute) => attribute.name === 'position')
  const [min, max] = position?.range ?? []
  if (!Array.isArray(min) || !Array.isArray(max) || min.length < 3 || max.length < 3) return null
  const values = [...min.slice(0, 3), ...max.slice(0, 3)]
  if (!values.every(Number.isFinite)) return null
  return {
    min: { x: min[0]!, y: min[1]!, z: min[2]! },
    max: { x: max[0]!, y: max[1]!, z: max[2]! },
  }
}

/** `onLoad` is called with the point cloud's attributes once it has loaded, unless disposed first. */
/** What Potree's node cache holds: nodes, points and the bytes of their point buffers. */
function loadedStats(lru: PotreeLru | undefined) {
  if (!lru?.items) return {}
  let loadedBytes = 0
  for (const item of Object.values(lru.items)) {
    for (const attribute of Object.values(item.node?.geometry?.attributes ?? {}))
      loadedBytes += attribute.array?.byteLength ?? 0
  }
  return { loadedNodes: lru.elements ?? 0, loadedPoints: lru.numPoints ?? 0, loadedBytes }
}

export async function mountPotreeViewer(
  element: HTMLElement,
  pointCloudUrl: string,
  potree?: PotreeGlobal,
  onLoad?: (attributes: PointAttributeInfo[]) => void,
  options: MountOptions = {},
): Promise<PotreeViewerHandle> {
  const Potree = potree ?? (await loadPotree())
  // The viewer adds listeners to window (device orientation) and to the body (file
  // drag and drop) that it never removes and that keep the whole viewer alive after
  // dispose (#119), so they are recorded here and removed in dispose.
  const { value: viewer, remove: removeGlobalListeners } = recordGlobalListeners(
    () => new Potree.Viewer(element),
  )
  // The initial settings are whole objects: a missing edl leaves EDL off, as before.
  const settings: ViewerSettings = { ...DEFAULT_VIEWER_SETTINGS, ...options.settings }
  viewer.setEDLEnabled(settings.edl.enabled)
  viewer.setPointBudget(settings.pointBudget)
  if (options.settings?.edl) {
    viewer.setEDLStrength(settings.edl.strength)
    viewer.setEDLRadius(settings.edl.radius)
  }
  if (options.settings?.fov !== undefined) viewer.setFOV(settings.fov)
  // Potree's orthographic camera spans the orbit radius, so zooming works as in perspective.
  function applyProjection() {
    const modes = Potree.CameraMode ?? { ORTHOGRAPHIC: 0, PERSPECTIVE: 1 }
    viewer.setCameraMode?.(
      settings.projection === 'orthographic' ? modes.ORTHOGRAPHIC : modes.PERSPECTIVE,
    )
  }
  applyProjection()
  // Orbit by default; fly is Potree's first-person camera, free in all three axes.
  function setControls(mode: ViewerSettings['controls']) {
    if (mode === 'fly') {
      viewer.fpControls.lockElevation = false

      viewer.setControls(viewer.fpControls)
    } else {
      // Back to orbiting about what is straight ahead, at the distance flown to, not a pivot
      // left far behind.
      const view = viewer.scene.view as { radius?: number }
      if (bounds && view.radius !== undefined) {
        const size = Math.hypot(
          bounds.max.x - bounds.min.x,
          bounds.max.y - bounds.min.y,
          bounds.max.z - bounds.min.z,
        )
        view.radius = Math.min(Math.max(view.radius, size * 0.05), size)
      }
      viewer.setControls(viewer.orbitControls)
    }
    viewer.controls?.stop?.()
  }

  let disposed = false
  let pickClaims = 0
  const cleanups = new Set<() => void>()
  const stopTwoFingerPan = enableTwoFingerPan(viewer.renderer.domElement, () =>
    settings.controls === 'orbit' ? viewer.orbitControls : null,
  )
  cleanups.add(stopTwoFingerPan)
  let loaded: PotreePointCloud | null = null
  // Remembered so a change made while the cloud is still loading is applied once it arrives.
  let pointSize: number | null = null
  let colorMode: ColorMode | null = null
  let elevationBounds: [number, number] | null = null
  let bounds: Bounds3 | null = null
  setControls(settings.controls)

  // Only material settings change, so the point cloud is never converted or fetched again.
  function applyMaterial() {
    if (!loaded) return
    if (pointSize !== null) loaded.material.size = pointSize
    if (colorMode !== null) loaded.material.activeAttributeName = COLOR_ATTRIBUTES[colorMode]
    const range = settings.elevationRange ?? elevationBounds
    if (range) loaded.material.elevationRange = [...range]
    loaded.material.gradient = potreeGradient(settings.colorRamp)
    loaded.material.useOrthographicCamera = settings.projection === 'orthographic'
  }

  function setCamera({ position, target }: CameraState) {
    const { view } = viewer.scene
    view.position.set(position.x, position.y, position.z)
    view.lookAt(target.x, target.y, target.z)
  }

  /** Fill the view with the cloud from these angles; Potree's own fit when bounds are unknown. */
  function fitView(angles: ViewAngles) {
    const { view } = viewer.scene
    const canvas = viewer.renderer.domElement
    if (!bounds) {
      view.yaw = angles.yaw
      view.pitch = angles.pitch
      viewer.fitToScreen()
      return
    }
    const aspect = canvas.clientWidth / Math.max(1, canvas.clientHeight)
    setCamera(fitCamera(bounds, angles, { fov: viewer.getFOV(), aspect: aspect || 1 }))
    viewer.controls?.stop?.()
  }

  Potree.loadPointCloud(pointCloudUrl)
    .then(({ pointcloud }) => {
      if (disposed) return
      loaded = pointcloud as PotreePointCloud
      const { elevationRange } = loaded.material
      elevationBounds = elevationRange ? [elevationRange[0], elevationRange[1]] : null
      const { attributes } = loaded.getAttributes()
      bounds = cloudBounds(attributes)
      applyMaterial()
      viewer.scene.addPointCloud(pointcloud)
      // Adding a cloud makes Potree choose a move speed from its size, far too fast to fly
      // through a site: crossing its diagonal takes about 20 s, until the person changes it.
      if (settings.moveSpeed !== null) viewer.setMoveSpeed(settings.moveSpeed)
      else if (bounds) {
        const size = Math.hypot(bounds.max.x - bounds.min.x, bounds.max.y - bounds.min.y)
        viewer.setMoveSpeed(Math.max(1, Math.round(size / 20)))
      }
      if (options.camera) setCamera(options.camera)
      else fitView(DEFAULT_VIEW_ANGLES)
      onLoad?.(attributes.map(attributeInfo))
    })
    .catch((error: unknown) => {
      // The handle is returned before the cloud loads, so the caller learns of a failure here.
      if (!disposed) options.onLoadError?.(error)
    })

  return {
    raw: viewer,
    applySettings(patch) {
      Object.assign(settings, patch)
      if (patch.fov !== undefined) viewer.setFOV(patch.fov)
      if (patch.moveSpeed != null) viewer.setMoveSpeed(patch.moveSpeed)
      if (patch.pointBudget !== undefined) viewer.setPointBudget(patch.pointBudget)
      if (patch.edl) {
        viewer.setEDLEnabled(patch.edl.enabled)
        viewer.setEDLStrength(patch.edl.strength)
        viewer.setEDLRadius(patch.edl.radius)
      }
      if (patch.elevationRange !== undefined || patch.colorRamp !== undefined) applyMaterial()
      if (patch.controls !== undefined) setControls(patch.controls)
      if (patch.projection !== undefined) {
        applyProjection()
        applyMaterial()
      }
    },
    getSettings() {
      return {
        controls: settings.controls,
        projection: settings.projection,
        fov: viewer.getFOV(),
        moveSpeed: viewer.getMoveSpeed(),
        edl: {
          enabled: viewer.getEDLEnabled(),
          strength: viewer.getEDLStrength(),
          radius: viewer.getEDLRadius(),
        },
        pointBudget: viewer.getPointBudget(),
        elevationRange: settings.elevationRange,
        colorRamp: settings.colorRamp,
      }
    },
    supportsEdl() {
      return Potree.Features?.SHADER_EDL?.isSupported() ?? true
    },
    getElevationBounds() {
      return elevationBounds
    },
    getCamera() {
      if (!loaded) return null
      const { view } = viewer.scene
      const { x, y, z } = view.position
      return { position: { x, y, z }, target: { ...view.getPivot() } }
    },
    setCamera,
    setPreset(preset) {
      const { view } = viewer.scene
      if (preset === 'reset') fitView(DEFAULT_VIEW_ANGLES)
      else if (preset === 'extent') fitView({ yaw: view.yaw, pitch: view.pitch })
      else fitView(PRESET_ANGLES[preset])
    },
    getStats() {
      const clouds = viewer.scene.pointclouds as PotreePointCloud[]
      return {
        visiblePoints: clouds.reduce((total, cloud) => total + (cloud.numVisiblePoints ?? 0), 0),
        pointBudget: viewer.getPointBudget(),
        ...loadedStats(Potree.lru),
      }
    },
    onSettingsChange(listener) {
      for (const type of SETTINGS_EVENTS) viewer.addEventListener(type, listener)
      const unsubscribe = () => {
        if (!cleanups.delete(unsubscribe)) return
        for (const type of SETTINGS_EVENTS) viewer.removeEventListener(type, listener)
      }
      cleanups.add(unsubscribe)
      return unsubscribe
    },
    setPointSize(size) {
      pointSize = size
      applyMaterial()
    },
    setColorMode(mode) {
      colorMode = mode
      applyMaterial()
    },
    resetView() {
      fitView(DEFAULT_VIEW_ANGLES)
    },
    flyTo(point, distance) {
      const { view } = viewer.scene
      const { position, target } = closeUpCamera(point, view, distance)
      if (view.setView) {
        view.setView([position.x, position.y, position.z], [target.x, target.y, target.z], 600)
      } else {
        setCamera({ position, target })
      }
      viewer.controls?.stop?.()
    },
    getBounds() {
      return bounds
    },
    setBackground(background) {
      viewer.setBackground?.(backgroundOption(background).potree)
    },
    setClassVisibility(visibility) {
      // A fresh scheme every time: Potree's default scheme object is shared by every viewer.
      viewer.setClassifications?.(classificationScheme(visibility))
    },
    setPivotAtCenter() {
      if (!bounds) return
      const center = {
        x: (bounds.min.x + bounds.max.x) / 2,
        y: (bounds.min.y + bounds.max.y) / 2,
        z: (bounds.min.z + bounds.max.z) / 2,
      }
      const { view } = viewer.scene
      const pivot = view.getPivot()
      view.position.set(
        view.position.x + center.x - pivot.x,
        view.position.y + center.y - pivot.y,
        view.position.z + center.z - pivot.z,
      )
      viewer.controls?.stop?.()
    },
    get picking() {
      return pickingServiceFor(viewer, Potree)
    },
    enableMeasure(onPick, onRelease) {
      const release = pickingServiceFor(viewer, Potree).claim(`pick-${++pickClaims}`, {
        onClick(event) {
          const hit = event.pick()
          if (hit) onPick({ x: hit.x, y: hit.y, z: hit.z })
        },
        onRelease,
      })
      const disable = () => {
        if (!cleanups.delete(disable)) return
        release()
      }
      cleanups.add(disable)
      return disable
    },
    project(point) {
      const canvas = viewer.renderer.domElement
      return projectToScreen(
        point,
        viewer.scene.getActiveCamera(),
        canvas.clientWidth,
        canvas.clientHeight,
      )
    },
    onUpdate(listener) {
      viewer.addEventListener('update', listener)
      const unsubscribe = () => {
        if (!cleanups.delete(unsubscribe)) return
        viewer.removeEventListener('update', listener)
      }
      cleanups.add(unsubscribe)
      return unsubscribe
    },
    dispose() {
      if (disposed) return
      disposed = true
      for (const cleanup of cleanups) cleanup()
      disposePickingService(viewer)
      // Potree has no dispose of its own: stop its render loop, release the WebGL
      // context and remove the canvas and overlays it added to the element.
      viewer.renderer.setAnimationLoop(null)
      viewer.renderer.dispose()
      // Potree's own `webglcontextlost` listener calls console.log(event). The
      // console keeps logged objects, and the event leads to the canvas, its input
      // listeners and so to the whole viewer, which then never gets collected
      // (#119). The event arrives later, after the canvas has left the page, so the
      // stopping listener sits on the canvas itself: capturing listeners on the
      // target run before Potree's.
      viewer.renderer.domElement.addEventListener('webglcontextlost', stopEvent, {
        capture: true,
        once: true,
      })
      viewer.renderer.forceContextLoss()
      removeGlobalListeners()
      // Potree's node cache is global: without this it keeps the decoded points of
      // a closed viewer until another viewer needs the room. Its map of transforms
      // is global too and never forgets a point cloud.
      const root = loaded?.pcoGeometry?.root
      if (root) Potree.lru?.disposeDescendants(root)
      Potree._pointcloudTransformVersion?.delete(loaded)
      // An idle decoder worker keeps its last `onmessage`, which holds the node it
      // decoded and through it this viewer. Potree sets a new handler before every
      // use, so clearing it is safe; busy workers are not in the pool.
      for (const workers of Object.values(Potree.workerPool?.workers ?? {})) {
        for (const worker of workers) worker.onmessage = null
      }
      loaded = null
      element.replaceChildren()
    },
  }
}
