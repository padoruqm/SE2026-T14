import { createPickingService, type PickingService } from '../pickingService'

type Point = { x: number; y: number; z: number }

/**
 * A real picking service over a fake viewer: `click` presses and releases the mouse on the
 * canvas, and the pick answers `next` (set it before clicking), null for "no point here".
 */
export function fakePicking(): {
  picking: PickingService
  canvas: HTMLCanvasElement
  next: { hit: (Point & { classification?: number; intensity?: number }) | null }
  click(x?: number, y?: number, timeStamp?: number): void
} {
  const canvas = document.createElement('canvas')
  canvas.getBoundingClientRect = () => ({ left: 0, top: 0 }) as DOMRect
  const next: { hit: (Point & { classification?: number; intensity?: number }) | null } = {
    hit: null,
  }
  const viewer = {
    renderer: { domElement: canvas },
    scene: { pointclouds: ['cloud'], getActiveCamera: () => ({}) as never },
  }
  const potree = {
    Utils: {
      getMousePointCloudIntersection: () => {
        const hit = next.hit
        if (!hit) return null
        const { classification, intensity, ...location } = hit
        return {
          location,
          point: { position: location, classification: [classification], intensity: [intensity] },
        }
      },
    },
  }
  const picking = createPickingService(viewer, potree)
  let clock = 1000
  return {
    picking,
    canvas,
    next,
    click(x = 10, y = 10, timeStamp) {
      // Far apart in time unless asked, so two clicks are not a double click.
      clock = timeStamp ?? clock + 1000
      const init = { clientX: x, clientY: y, button: 0, bubbles: true }
      canvas.dispatchEvent(new MouseEvent('pointerdown', init))
      const up = new MouseEvent('pointerup', init)
      Object.defineProperty(up, 'timeStamp', { value: clock })
      canvas.dispatchEvent(up)
    },
  }
}
