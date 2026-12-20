import { vi } from 'vitest'

import type { BoxVolumeLike, PotreeNamespace, PotreeViewerLike } from '../potree'

type Listener = (event: { type: string }) => void

export class Emitter {
  listeners = new Map<string, Set<Listener>>()
  addEventListener(type: string, listener: Listener) {
    this.listeners.set(type, (this.listeners.get(type) ?? new Set()).add(listener))
  }
  removeEventListener(type: string, listener: Listener) {
    this.listeners.get(type)?.delete(listener)
  }
  emit(type: string) {
    for (const listener of this.listeners.get(type) ?? []) listener({ type })
  }
  count(type: string) {
    return this.listeners.get(type)?.size ?? 0
  }
}

class Vec {
  constructor(
    public x = 0,
    public y = 0,
    public z = 0,
  ) {}
  set(x: number, y: number, z: number) {
    Object.assign(this, { x, y, z })
    return this
  }
}

export class FakeBoxVolume extends Emitter {
  position = new Vec()
  scale = new Vec(1, 1, 1)
  rotation = new Vec()
  visible = true
  showVolumeLabel = true
  label = { visible: true }
  material = { color: { set: vi.fn<(color: number) => void>() }, opacity: 0.3 }
  frame = { material: { color: { set: vi.fn<(color: number) => void>() } } }
  update() {}
}

export function fakePotree(): Pick<PotreeNamespace, 'BoxVolume' | 'Utils' | 'Gradients'> {
  return {
    BoxVolume: FakeBoxVolume as unknown as new () => BoxVolumeLike,
    Utils: {
      getMousePointCloudIntersection: vi.fn<
        PotreeNamespace['Utils']['getMousePointCloudIntersection']
      >(() => null),
      mouseToRay: vi.fn<PotreeNamespace['Utils']['mouseToRay']>(() => ({
        origin: { x: 0, y: 0, z: 100 },
        direction: { x: 0, y: 0, z: -1 },
      })),
    },
    Gradients: {
      SPECTRAL: [
        [0, { r: 0, g: 0, b: 1 }],
        [1, { r: 1, g: 0, b: 0 }],
      ],
      VIRIDIS: [
        [0, { r: 0.2, g: 0, b: 0.3 }],
        [1, { r: 1, g: 1, b: 0 }],
      ],
    },
  }
}

export const BOUNDS = { min: [500000, 2000000, 100], max: [500100, 2000100, 110] }

const identity = () => [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1]

/** A Potree viewer stand-in: one point cloud, a transformation tool with rotation handles and an input handler. */
export function fakeViewer(options: { loaded?: boolean } = {}) {
  const events = new Emitter()
  const inputHandler = Object.assign(new Emitter(), {
    selection: [] as unknown[],
    toggleSelection: vi.fn<(object: unknown) => void>(function (
      this: { selection: unknown[] },
      object: unknown,
    ) {
      const index = this.selection.indexOf(object)
      if (index === -1) this.selection.push(object)
      else this.selection.splice(index, 1)
    }),
    deselect: vi.fn<(object: unknown) => void>(function (
      this: { selection: unknown[] },
      object: unknown,
    ) {
      this.selection = this.selection.filter((item) => item !== object)
    }),
  })
  const pick = (handle: string) => ({ handle })
  const picks = { x: pick('rotation.x'), y: pick('rotation.y'), z: pick('rotation.z') }
  const node = (name: 'x' | 'y' | 'z') => ({
    visible: true,
    children: [{ children: [{}, picks[name]] }],
  })
  const transformationTool = {
    scene: {},
    pickVolumes: [{ handle: 'scale.x+' }, picks.x, picks.y, picks.z] as unknown[],
    rotationHandles: {
      'rotation.x': { node: node('x') },
      'rotation.y': { node: node('y') },
      'rotation.z': { node: node('z') },
    },
  }
  const cloud = {
    material: {
      activeAttributeName: 'rgba',
      elevationRange: [0, 0] as [number, number],
      gradient: null as unknown,
    },
    getAttributes: () => ({
      attributes: [{ name: 'position', range: [BOUNDS.min, BOUNDS.max] as [number[], number[]] }],
    }),
  }
  const canvas = document.createElement('canvas')
  const parent = document.createElement('div')
  parent.append(canvas)
  document.body.append(parent)
  const camera = {
    matrixWorldInverse: { elements: identity() },
    projectionMatrix: { elements: identity() },
  }
  const viewer = Object.assign(events, {
    renderer: { domElement: canvas, render: vi.fn<(scene: unknown, camera: unknown) => void>() },
    scene: {
      pointclouds: options.loaded === false ? [] : [cloud],
      volumes: [] as unknown[],
      addVolume: vi.fn<(volume: unknown) => void>(function (volume: unknown) {
        viewer.scene.volumes.push(volume)
      }),
      removeVolume: vi.fn<(volume: unknown) => void>(function (volume: unknown) {
        viewer.scene.volumes = viewer.scene.volumes.filter((item) => item !== volume)
      }),
      getActiveCamera: () => camera,
    },
    inputHandler,
    transformationTool,
    setTopView: vi.fn<() => void>(),
    cloud,
    parent,
    picks,
  }) as unknown as PotreeViewerLike & {
    cloud: typeof cloud
    parent: HTMLElement
    emit(type: string): void
    picks: typeof picks
  }
  return viewer
}

/** Answers GET and PATCH /api/sites/{id}; `saved` collects the recipes that were patched. */
export function stubSite(recipe: unknown = null) {
  const saved: unknown[] = []
  vi.stubGlobal(
    'fetch',
    vi.fn<typeof fetch>((_url, init) => {
      if (init?.method === 'PATCH') {
        saved.push((JSON.parse(String(init.body)) as { recipe: unknown }).recipe)
        return Promise.resolve(Response.json({ status: 'stale' }))
      }
      return Promise.resolve(Response.json({ status: 'ready', recipe }))
    }),
  )
  return { saved }
}

export function installPotree() {
  const potree = fakePotree()
  ;(window as unknown as { Potree: unknown }).Potree = potree
  return potree
}
