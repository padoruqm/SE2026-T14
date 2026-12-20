import { useMagicKeys } from '@vueuse/core'
import { onScopeDispose, watch } from 'vue'

import type { CameraPreset } from '@/features/viewer/viewerSettings'

/** What a hotkey can do. The editor page implements these; tests pass fakes. */
export interface EditorActions {
  resetView(): void
  setPreset(preset: CameraPreset): void
  /** Perspective, then orthographic. */
  toggleProjection(): void
  /** Orbit, then fly. */
  toggleFly(): void
  isFlying(): boolean
  /** The next colour mode the cloud has (RGB, elevation, intensity, classification). */
  cycleColorMode(): void
  /** The previous (-1) or next (1) tab of the side panel. */
  stepTab(direction: 1 | -1): void
  /** The bounding box of the site's cloud on or off. */
  toggleSiteBox(): void
  /** Annotation names in the 3D view on or off (the pins stay). */
  toggleAnnotationLabels(): void
  /** Annotations (pins, lines, areas and their names) in the 3D view on or off. */
  toggleAnnotations(): void
  toggleEdl(): void
  toggleStats(): void
  toggleCheatSheet(): void
  /** Step the point size up (1) or down (-1). */
  stepPointSize(direction: 1 | -1): void
  /** The next point budget up (1) or down (-1). */
  stepPointBudget(direction: 1 | -1): void
  /** Arm (or cancel) picking a point of the cloud for a new annotation. */
  toggleAnnotate(): void
  /** False for viewers, without the lock, or before the cloud is on screen. */
  canAnnotate(): boolean
  /** Dark gradient, light gradient, black, light grey, white. */
  cycleBackground(): void
  /** The next colour ramp of Elevation (switching to Elevation colours). */
  cycleColorRamp(): void
}

export type HotkeyGroup = 'Camera' | 'Display' | 'Tools' | 'Panels'

export interface Hotkey {
  id: string
  /** A `useMagicKeys` expression: `r`, `1`, `alt+x`. Modifiers must match exactly. */
  keys: string
  /** What the cheat sheet shows for the keys. */
  display: string
  label: string
  group: HotkeyGroup
  /** The hotkey does nothing while this returns false. */
  when?: (actions: EditorActions) => boolean
  run: (actions: EditorActions) => void
}

/** Add a row here to add a hotkey; the registry and the cheat sheet both read this list. */
export const HOTKEYS: readonly Hotkey[] = [
  {
    id: 'color-mode',
    keys: 'k',
    display: 'K',
    label: 'Next colour mode (RGB, elevation, intensity, classes)',
    group: 'Display',
    run: (actions) => actions.cycleColorMode(),
  },
  {
    id: 'color-ramp',
    keys: 'g',
    display: 'G',
    label: 'Next elevation colours (Viridis, Inferno, Topo…)',
    group: 'Display',
    run: (actions) => actions.cycleColorRamp(),
  },
  {
    id: 'site-box',
    keys: 'x',
    display: 'X',
    label: 'Site bounding box on or off',
    group: 'Display',
    run: (actions) => actions.toggleSiteBox(),
  },
  {
    id: 'annotations',
    keys: 'h',
    display: 'H',
    label: 'Annotations on or off',
    group: 'Display',
    run: (actions) => actions.toggleAnnotations(),
  },
  {
    id: 'annotation-labels',
    keys: 'l',
    display: 'L',
    label: 'Annotation names on or off',
    group: 'Display',
    run: (actions) => actions.toggleAnnotationLabels(),
  },
  {
    id: 'tab-previous',
    keys: '[',
    display: '[',
    label: 'Previous panel tab',
    group: 'Panels',
    run: (actions) => actions.stepTab(-1),
  },
  {
    id: 'tab-next',
    keys: ']',
    display: ']',
    label: 'Next panel tab',
    group: 'Panels',
    run: (actions) => actions.stepTab(1),
  },
  {
    id: 'reset-view',
    keys: 'r',
    display: 'R',
    label: 'Reset view',
    group: 'Camera',
    // Flying, R moves up (Potree's first-person keys).
    when: (actions) => !actions.isFlying(),
    run: (actions) => actions.resetView(),
  },
  {
    id: 'toggle-fly',
    keys: 'c',
    display: 'C',
    label: 'Orbit or fly camera',
    group: 'Camera',
    run: (actions) => actions.toggleFly(),
  },
  {
    id: 'toggle-projection',
    keys: 'o',
    display: 'O',
    label: 'Perspective or orthographic',
    group: 'Camera',
    run: (actions) => actions.toggleProjection(),
  },
  {
    id: 'zoom-extent',
    keys: 'z',
    display: 'Z',
    label: 'Zoom to extent',
    group: 'Camera',
    run: (actions) => actions.setPreset('extent'),
  },
  {
    id: 'preset-top',
    keys: '1',
    display: '1',
    label: 'Top view',
    group: 'Camera',
    run: (actions) => actions.setPreset('top'),
  },
  {
    id: 'preset-front',
    keys: '2',
    display: '2',
    label: 'Front view',
    group: 'Camera',
    run: (actions) => actions.setPreset('front'),
  },
  {
    id: 'preset-side',
    keys: '3',
    display: '3',
    label: 'Side view',
    group: 'Camera',
    run: (actions) => actions.setPreset('side'),
  },

  {
    id: 'budget-down',
    keys: '-',
    display: '-',
    label: 'Fewer points (lower point budget)',
    group: 'Display',
    run: (actions) => actions.stepPointBudget(-1),
  },
  {
    id: 'budget-up',
    keys: '=',
    display: '=',
    label: 'More points (higher point budget)',
    group: 'Display',
    run: (actions) => actions.stepPointBudget(1),
  },
  {
    id: 'toggle-edl',
    keys: 'e',
    display: 'E',
    label: 'Eye-dome lighting on or off',
    group: 'Display',
    run: (actions) => actions.toggleEdl(),
  },
  {
    id: 'cycle-background',
    keys: 'b',
    display: 'B',
    label: 'Next background',
    group: 'Display',
    run: (actions) => actions.cycleBackground(),
  },
  {
    id: 'annotate',
    keys: 'n',
    display: 'N',
    label: 'Annotate: click a point (Esc cancels)',
    group: 'Tools',
    when: (actions) => actions.canAnnotate(),
    run: (actions) => actions.toggleAnnotate(),
  },
  {
    id: 'toggle-stats',
    keys: 'p',
    display: 'P',
    label: 'FPS and memory panel',
    group: 'Panels',
    run: (actions) => actions.toggleStats(),
  },
  {
    id: 'cheat-sheet',
    keys: '?',
    display: '?',
    label: 'This list of hotkeys',
    group: 'Panels',
    run: (actions) => actions.toggleCheatSheet(),
  },
]

/** Hotkeys that need the mouse wheel, so they are bound on the canvas and not through keys. */
export const WHEEL_HOTKEYS = [
  { id: 'point-size', display: 'Alt + scroll', label: 'Point size', group: 'Display' as const },
] as const

/** Keys the tools handle themselves (measure, annotate), listed so they can be found. */
export const TOOL_KEYS = [
  {
    id: 'finish',
    display: 'Enter',
    label: 'Measure: finish the line or area',
    group: 'Tools' as const,
  },
  {
    id: 'undo',
    display: 'Backspace',
    label: 'Measure: undo the last point',
    group: 'Tools' as const,
  },
  {
    id: 'escape',
    display: 'Esc',
    label: 'Cancel picking, clear a measurement, unselect an annotation',
    group: 'Tools' as const,
  },
] as const

/** Mouse gestures that are not keys, listed on the cheat sheet so they can be found. */
export const POINTER_HOTKEYS = [
  {
    id: 'fly-to',
    display: 'Double-click',
    label: 'Fly to the point (it becomes the orbit centre)',
    group: 'Camera' as const,
  },
  {
    id: 'legend-solo',
    display: 'Alt + click',
    label: 'Legend row: show only that class (again: all)',
    group: 'Display' as const,
  },
] as const

export interface CheatSheetRow {
  display: string
  label: string
}

/** The rows of the cheat sheet by group, in the order of the lists above. */
export function cheatSheet(
  hotkeys: readonly Hotkey[] = HOTKEYS,
): { group: HotkeyGroup; rows: CheatSheetRow[] }[] {
  const entries = [
    ...hotkeys.map(({ group, display, label }) => ({ group, display, label })),
    ...TOOL_KEYS,
    ...WHEEL_HOTKEYS,
    ...POINTER_HOTKEYS,
  ]
  const groups: HotkeyGroup[] = ['Camera', 'Display', 'Tools', 'Panels']
  return groups
    .map((group) => ({
      group,
      rows: entries
        .filter((entry) => entry.group === group)
        .map(({ display, label }) => ({ display, label })),
    }))
    .filter(({ rows }) => rows.length > 0)
}

// Inputs that take no typed text keep the hotkeys working, so a slider that has focus
// after a drag does not silence them.
const NON_TEXT_INPUTS = new Set([
  'range',
  'checkbox',
  'radio',
  'button',
  'submit',
  'reset',
  'file',
  'color',
  'image',
])

/** True where typing means text: hotkeys must leave such keystrokes alone. */
export function isEditableTarget(target: EventTarget | null): boolean {
  if (!(target instanceof HTMLElement)) return false
  if (target.isContentEditable) return true
  if (target instanceof HTMLInputElement) return !NON_TEXT_INPUTS.has(target.type)
  return target instanceof HTMLTextAreaElement || target instanceof HTMLSelectElement
}

const MODIFIERS = ['ctrl', 'meta', 'alt', 'shift'] as const

function modifiersMatch(keys: string, event: KeyboardEvent): boolean {
  const parts = keys.split('+')
  const wanted = new Set(parts)
  // A symbol such as ? is typed with Shift on many layouts, so Shift is not held against it.
  const symbol = !/^[a-z0-9]$/i.test(parts[parts.length - 1] ?? '')
  return MODIFIERS.every(
    (name) => (name === 'shift' && symbol) || event[`${name}Key`] === wanted.has(name),
  )
}

/**
 * The name `useMagicKeys` knows a key by. It reads `+`, `_` and `-` as combination separators,
 * so a lone minus is looked up by its code (`Minus`).
 */
function magicName(keys: string): string {
  return keys === '-' ? 'minus' : keys
}

export interface UseHotkeysOptions {
  hotkeys?: readonly Hotkey[]
  /** Called with the event of every key that ran a hotkey, to stop the browser's own action. */
  onHandled?: (event: KeyboardEvent) => void
  /** Called after a hotkey ran, to tell the person what it did. */
  onRun?: (hotkey: Hotkey) => void
}

/**
 * Run the hotkeys of the registry through `useMagicKeys`. Nothing fires while a text field
 * has the focus, or with a modifier the hotkey does not name (Ctrl+R stays a reload).
 */
export function useHotkeys(actions: EditorActions, options: UseHotkeysOptions = {}): void {
  const { hotkeys = HOTKEYS, onHandled, onRun } = options
  let last: KeyboardEvent | null = null
  // The watchers below run after the event has been delivered, so `last` is already set.
  const keys = useMagicKeys({
    passive: false,
    onEventFired(event) {
      if (event.type === 'keydown') last = event
    },
  })

  const stops = hotkeys.map((hotkey) =>
    watch(keys[magicName(hotkey.keys)]!, (pressed) => {
      const event = last
      if (!pressed || !event) return
      if (isEditableTarget(event.target) || isEditableTarget(document.activeElement)) return
      if (!modifiersMatch(hotkey.keys, event)) return
      if (hotkey.when && !hotkey.when(actions)) return
      hotkey.run(actions)
      onHandled?.(event)
      onRun?.(hotkey)
    }),
  )
  onScopeDispose(() => stops.forEach((stop) => stop()))
}

/**
 * Alt + wheel on `element` steps the point size instead of moving the camera. The listener is
 * on the way down to the canvas, so Potree never sees the event; other wheel turns are left alone.
 */
export function bindPointSizeWheel(element: HTMLElement, actions: EditorActions): () => void {
  const onWheel = (event: WheelEvent) => {
    // Some platforms report Alt + wheel as a sideways scroll.
    const delta = event.deltaY || event.deltaX
    if (!event.altKey || delta === 0) return
    event.preventDefault()
    event.stopPropagation()
    actions.stepPointSize(delta < 0 ? 1 : -1)
  }
  element.addEventListener('wheel', onWheel, { capture: true, passive: false })
  return () => element.removeEventListener('wheel', onWheel, { capture: true })
}
