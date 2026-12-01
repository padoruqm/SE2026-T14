// Potree 1.8.2 is a classic script that sets `window.Potree` and finds its workers
// through `document.currentScript`, so it is served from public/potree (see
// scripts/fetch-potree.sh) and loaded with script tags instead of being bundled.

import type { Vec3 } from '@/features/measure'

import type { ColorMode, PointAttributeInfo } from './colorModes'
import { projectToScreen, type CameraLike, type ScreenPoint } from './projection'

interface PotreeRenderer {
  domElement: HTMLElement
  setAnimationLoop(callback: null): void
  dispose(): void
  forceContextLoss(): void
}

interface PotreeMaterial {
  size: number
  activeAttributeName: string
}

interface PotreeAttribute {
  name: string
  /** A single value for one-channel attributes, one value per channel otherwise. */
  range: [number | number[], number | number[]]
}

interface PotreePointCloud {
  material: PotreeMaterial
  getAttributes(): { attributes: PotreeAttribute[] }
  /** The octree; its root node owns every node loaded for this cloud. */
  pcoGeometry?: { root: unknown }
}

/** Potree's global cache of loaded octree nodes, shared by every viewer on the page. */
interface PotreeLru {
  /** Free the decoded points of `node` and its loaded descendants and forget them. */
  disposeDescendants(node: unknown): void
}

interface PotreeViewer {
  renderer: PotreeRenderer
  scene: {
    addPointCloud(pointCloud: unknown): void
    pointclouds: unknown[]
    getActiveCamera(): CameraLike
  }
  addEventListener(type: 'update', listener: () => void): void
  removeEventListener(type: 'update', listener: () => void): void
  setPointBudget(budget: number): void
  setEDLEnabled(enabled: boolean): void
  fitToScreen(): void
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

export interface PotreeViewerHandle {
  setPointSize(size: number): void
  setColorMode(mode: ColorMode): void
  resetView(): void
  /**
   * Call `onPick` with the world coordinates of the point under the cursor after a
   * click. Drags (camera moves) are ignored. Returns a function that stops picking.
   */
  enableMeasure(onPick: (point: Vec3) => void): () => void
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

/** A pointer that moves farther than this between press and release is a drag, not a click. */
const MAX_CLICK_MOVEMENT_PX = 4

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

/** `onLoad` is called with the point cloud's attributes once it has loaded, unless disposed first. */
export async function mountPotreeViewer(
  element: HTMLElement,
  pointCloudUrl: string,
  potree?: PotreeGlobal,
  onLoad?: (attributes: PointAttributeInfo[]) => void,
): Promise<PotreeViewerHandle> {
  const Potree = potree ?? (await loadPotree())
  // The viewer adds listeners to window (device orientation) and to the body (file
  // drag and drop) that it never removes and that keep the whole viewer alive after
  // dispose (#119), so they are recorded here and removed in dispose.
  const { value: viewer, remove: removeGlobalListeners } = recordGlobalListeners(
    () => new Potree.Viewer(element),
  )
  viewer.setEDLEnabled(false)
  viewer.setPointBudget(1_000_000)

  let disposed = false
  const cleanups = new Set<() => void>()
  let loaded: PotreePointCloud | null = null
  // Remembered so a change made while the cloud is still loading is applied once it arrives.
  let pointSize: number | null = null
  let colorMode: ColorMode | null = null

  // Only material settings change, so the point cloud is never converted or fetched again.
  function applyMaterial() {
    if (!loaded) return
    if (pointSize !== null) loaded.material.size = pointSize
    if (colorMode !== null) loaded.material.activeAttributeName = COLOR_ATTRIBUTES[colorMode]
  }

  Potree.loadPointCloud(pointCloudUrl).then(({ pointcloud }) => {
    if (disposed) return
    loaded = pointcloud as PotreePointCloud
    applyMaterial()
    viewer.scene.addPointCloud(pointcloud)
    viewer.fitToScreen()
    onLoad?.(loaded.getAttributes().attributes.map(attributeInfo))
  })

  return {
    setPointSize(size) {
      pointSize = size
      applyMaterial()
    },
    setColorMode(mode) {
      colorMode = mode
      applyMaterial()
    },
    resetView() {
      viewer.fitToScreen()
    },
    enableMeasure(onPick) {
      const canvas = viewer.renderer.domElement
      const previousCursor = canvas.style.cursor
      let pressedAt: { x: number; y: number } | null = null

      const onDown = (event: PointerEvent) => {
        pressedAt = event.button === 0 ? { x: event.clientX, y: event.clientY } : null
      }
      const onUp = (event: PointerEvent) => {
        const start = pressedAt
        pressedAt = null
        if (!start || event.button !== 0) return
        if (Math.hypot(event.clientX - start.x, event.clientY - start.y) > MAX_CLICK_MOVEMENT_PX) {
          return
        }
        const bounds = canvas.getBoundingClientRect()
        const hit = Potree.Utils.getMousePointCloudIntersection(
          { x: event.clientX - bounds.left, y: event.clientY - bounds.top },
          viewer.scene.getActiveCamera(),
          viewer,
          viewer.scene.pointclouds,
        )
        if (hit) onPick({ x: hit.location.x, y: hit.location.y, z: hit.location.z })
      }

      canvas.addEventListener('pointerdown', onDown)
      canvas.addEventListener('pointerup', onUp)
      canvas.style.cursor = 'crosshair'

      const disable = () => {
        if (!cleanups.delete(disable)) return
        canvas.removeEventListener('pointerdown', onDown)
        canvas.removeEventListener('pointerup', onUp)
        canvas.style.cursor = previousCursor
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
