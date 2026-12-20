import { onBeforeUnmount, onMounted, ref } from 'vue'

const MIN_WIDTH = 320

/**
 * A side panel the person widens by dragging its edge: from enough for its text to a third of
 * the screen, remembered per browser under `key`. `onResized` runs after a drag (for example a
 * map that has to measure itself again).
 */
export function useResizablePanel(
  key: string,
  options: { initial?: number; onResized?: () => void } = {},
) {
  const max = () => Math.max(MIN_WIDTH, Math.round(window.innerWidth / 3))
  const clamp = (w: number) => Math.min(max(), Math.max(MIN_WIDTH, Math.round(w)))
  const width = ref(clamp(Number(localStorage.getItem(key)) || options.initial || 380))

  function startResize(event: PointerEvent): void {
    const startX = event.clientX
    const startWidth = width.value
    const move = (e: PointerEvent) => {
      width.value = clamp(startWidth + startX - e.clientX)
    }
    const up = () => {
      window.removeEventListener('pointermove', move)
      window.removeEventListener('pointerup', up)
      window.removeEventListener('pointercancel', up)
      localStorage.setItem(key, String(width.value))
      options.onResized?.()
    }
    window.addEventListener('pointermove', move)
    window.addEventListener('pointerup', up)
    window.addEventListener('pointercancel', up)
  }

  const onWindowResize = () => (width.value = clamp(width.value))
  onMounted(() => window.addEventListener('resize', onWindowResize))
  onBeforeUnmount(() => window.removeEventListener('resize', onWindowResize))

  return { width, startResize }
}
