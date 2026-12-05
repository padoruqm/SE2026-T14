import { beforeEach, describe, expect, it } from 'vitest'

import {
  SCENE_BACKGROUNDS,
  SCENE_BACKGROUND_STORAGE_KEY,
  backgroundOption,
  nextBackground,
  resetSceneBackground,
  sceneTheme,
  useSceneBackground,
} from '../sceneBackground'

function memoryStorage(initial: Record<string, string> = {}): Storage {
  const data = new Map(Object.entries(initial))
  return {
    get length() {
      return data.size
    },
    clear: () => data.clear(),
    getItem: (key) => data.get(key) ?? null,
    key: (index) => [...data.keys()][index] ?? null,
    removeItem: (key) => void data.delete(key),
    setItem: (key, value) => void data.set(key, value),
  }
}

beforeEach(() => resetSceneBackground())

describe('scene background', () => {
  it('cycles the two gradients, black, light grey, white and back', () => {
    const order = ['gradient']
    for (let i = 0; i < 5; i++) order.push(nextBackground(order[order.length - 1] as never))
    expect(order).toEqual(['gradient', 'light-gradient', 'black', 'grey', 'white', 'gradient'])
    expect(nextBackground('gradient', -1)).toBe('white')
  })

  it('maps each choice to what Potree draws', () => {
    expect(SCENE_BACKGROUNDS.map((option) => [option.id, option.potree])).toEqual([
      ['gradient', 'gradient'],
      ['light-gradient', null],
      ['black', 'black'],
      ['grey', null],
      ['white', 'white'],
    ])
    expect(backgroundOption('grey').css).toBe('#c4c9d0')
  })

  it('gives overlays dark ink on the light backgrounds', () => {
    expect(sceneTheme('gradient')).toMatchObject({
      class: 'scene-dark',
      style: { '--scene-fg': '#ffffff', '--scene-halo': '#000000' },
    })
    expect(sceneTheme('white')).toMatchObject({
      class: 'scene-light',
      style: { '--scene-bg': '#ffffff', '--scene-fg': '#11161c', '--scene-halo': '#ffffff' },
    })
  })

  it('remembers the choice in storage for every viewer', () => {
    const storage = memoryStorage()
    const first = useSceneBackground(storage)
    expect(first.background.value).toBe('gradient')
    first.cycle()
    first.cycle()
    expect(storage.getItem(SCENE_BACKGROUND_STORAGE_KEY)).toBe('black')
    expect(useSceneBackground(storage).background.value).toBe('black')

    resetSceneBackground()
    expect(useSceneBackground(storage).background.value).toBe('black')
  })

  it('ignores a stored value it does not know', () => {
    const storage = memoryStorage({ [SCENE_BACKGROUND_STORAGE_KEY]: 'skybox' })
    expect(useSceneBackground(storage).background.value).toBe('gradient')
  })
})
