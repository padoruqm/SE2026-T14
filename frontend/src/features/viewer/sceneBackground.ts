// The background of the 3D view, chosen once for every viewer and kept in localStorage.
// Potree 1.8.2 draws "gradient", "black" and "white" itself (`viewer.setBackground`); with
// `null` it clears the canvas to transparent (the WebGL context has alpha), so the light grey
// is the CSS colour of the frame behind the canvas.
//
// Overlays drawn over the scene read these custom properties from the stage element:
//   --scene-bg    colour behind the points
//   --scene-fg    text and strokes drawn straight on the scene
//   --scene-halo  outline around such text, the opposite of --scene-fg
//   --scene-line  lines and vertices of drawn shapes (polygon, crop box)
// and the stage carries the class `scene-light` or `scene-dark`.

import { ref, type Ref } from 'vue'

export type SceneBackground = 'gradient' | 'light-gradient' | 'black' | 'grey' | 'white'

export type PotreeBackground = 'gradient' | 'black' | 'white' | null

export interface SceneBackgroundOption {
  id: SceneBackground
  label: string
  /** What `viewer.setBackground` gets. */
  potree: PotreeBackground
  /** The CSS background behind the canvas; the canvas covers it unless `potree` is null. */
  css: string
  /** How its swatch looks in the toolbar and the Display panel. */
  swatch: string
  light: boolean
}

// CloudCompare's light look: pale blue at the top fading to white.
const LIGHT_GRADIENT = 'linear-gradient(180deg, #a9c8e8 0%, #dbe8f5 55%, #ffffff 100%)'

/** In the order the B key steps through them: the gradients first, then the plain ones. */
export const SCENE_BACKGROUNDS: readonly SceneBackgroundOption[] = [
  {
    id: 'gradient',
    label: 'Dark gradient',
    potree: 'gradient',
    css: '#10161d',
    swatch: 'linear-gradient(180deg, #0b0f14, #2a3a4c)',
    light: false,
  },
  {
    id: 'light-gradient',
    label: 'Light gradient',
    potree: null,
    css: LIGHT_GRADIENT,
    swatch: LIGHT_GRADIENT,
    light: true,
  },
  { id: 'black', label: 'Black', potree: 'black', css: '#000000', swatch: '#000000', light: false },
  { id: 'grey', label: 'Light grey', potree: null, css: '#c4c9d0', swatch: '#c4c9d0', light: true },
  { id: 'white', label: 'White', potree: 'white', css: '#ffffff', swatch: '#ffffff', light: true },
]

export const DEFAULT_SCENE_BACKGROUND: SceneBackground = 'gradient'
export const SCENE_BACKGROUND_STORAGE_KEY = 'pce.sceneBackground'

export function backgroundOption(id: SceneBackground): SceneBackgroundOption {
  return SCENE_BACKGROUNDS.find((option) => option.id === id) ?? SCENE_BACKGROUNDS[0]!
}

export function isSceneBackground(value: unknown): value is SceneBackground {
  return SCENE_BACKGROUNDS.some((option) => option.id === value)
}

export function nextBackground(id: SceneBackground, step: 1 | -1 = 1): SceneBackground {
  const index = SCENE_BACKGROUNDS.findIndex((option) => option.id === id)
  const count = SCENE_BACKGROUNDS.length
  return SCENE_BACKGROUNDS[(((index + step) % count) + count) % count]!.id
}

/** The class and custom properties for the element that holds the canvas and its overlays. */
export function sceneTheme(id: SceneBackground): {
  class: string
  style: Record<string, string>
} {
  const option = backgroundOption(id)
  return {
    class: option.light ? 'scene-light' : 'scene-dark',
    style: {
      '--scene-bg': option.css,
      '--scene-fg': option.light ? '#11161c' : '#ffffff',
      '--scene-halo': option.light ? '#ffffff' : '#000000',
      '--scene-line': option.light ? '#0067a3' : '#00e0ff',
    },
  }
}

function readStored(storage: Storage | undefined): SceneBackground {
  try {
    const value = storage?.getItem(SCENE_BACKGROUND_STORAGE_KEY)
    return isSceneBackground(value) ? value : DEFAULT_SCENE_BACKGROUND
  } catch {
    return DEFAULT_SCENE_BACKGROUND
  }
}

function browserStorage(): Storage | undefined {
  try {
    return globalThis.localStorage
  } catch {
    return undefined
  }
}

let shared: Ref<SceneBackground> | null = null

/** One background for the whole app; every change is written to localStorage. */
export function useSceneBackground(storage: Storage | undefined = browserStorage()) {
  shared ??= ref(readStored(storage))
  const background = shared
  function set(id: SceneBackground): void {
    background.value = id
    try {
      storage?.setItem(SCENE_BACKGROUND_STORAGE_KEY, id)
    } catch {
      // Private mode or a full quota: the choice lasts for this page only.
    }
  }
  return {
    background,
    set,
    cycle: (step: 1 | -1 = 1) => set(nextBackground(background.value, step)),
  }
}

/** Forget the shared state, so tests start from what storage says. */
export function resetSceneBackground(): void {
  shared = null
}
