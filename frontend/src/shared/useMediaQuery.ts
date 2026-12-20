import { onScopeDispose, ref, type Ref } from 'vue'

/** Below this width the viewer's side panel becomes a bottom sheet (keep in sync with the CSS). */
export const NARROW_VIEWPORT = '(max-width: 899px)'
/** Narrow or short: not enough room for the classification legend to start open. */
export const COMPACT_VIEWPORT = '(max-width: 899px), (max-height: 799px)'

export function useMediaQuery(query: string): Ref<boolean> {
  const matches = ref(false)
  if (typeof window === 'undefined' || typeof window.matchMedia !== 'function') return matches

  const list = window.matchMedia(query)
  matches.value = list.matches
  const update = (event: MediaQueryListEvent) => (matches.value = event.matches)
  list.addEventListener('change', update)
  onScopeDispose(() => list.removeEventListener('change', update))
  return matches
}
