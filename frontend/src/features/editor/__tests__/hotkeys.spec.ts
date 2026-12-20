import { afterEach, describe, expect, it, vi } from 'vitest'
import { nextTick } from 'vue'
import { mount } from '@vue/test-utils'

import {
  HOTKEYS,
  bindPointSizeWheel,
  cheatSheet,
  isEditableTarget,
  useHotkeys,
  type EditorActions,
  type Hotkey,
} from '../hotkeys'

function fakeActions(annotate = true, flying = false): EditorActions {
  return {
    toggleAnnotate: vi.fn<() => void>(),
    canAnnotate: () => annotate,
    resetView: vi.fn<() => void>(),
    setPreset: vi.fn<EditorActions['setPreset']>(),
    toggleProjection: vi.fn<() => void>(),
    toggleFly: vi.fn<() => void>(),
    isFlying: () => flying,
    cycleColorMode: vi.fn<() => void>(),
    stepTab: vi.fn<EditorActions['stepTab']>(),
    toggleSiteBox: vi.fn<() => void>(),
    toggleAnnotationLabels: vi.fn<() => void>(),
    toggleEdl: vi.fn<() => void>(),
    toggleStats: vi.fn<() => void>(),
    toggleCheatSheet: vi.fn<() => void>(),
    stepPointSize: vi.fn<EditorActions['stepPointSize']>(),
    stepPointBudget: vi.fn<EditorActions['stepPointBudget']>(),
    toggleAnnotations: vi.fn<EditorActions['toggleAnnotations']>(),
    cycleColorRamp: vi.fn<EditorActions['cycleColorRamp']>(),
    cycleBackground: vi.fn<() => void>(),
  }
}

const mounted: { unmount(): void }[] = []
afterEach(() => {
  mounted.splice(0).forEach((wrapper) => wrapper.unmount())
  document.body.replaceChildren()
})

function setup(actions: EditorActions, hotkeys?: readonly Hotkey[]) {
  const wrapper = mount({
    setup() {
      useHotkeys(actions, { hotkeys })
      return () => null
    },
  })
  mounted.push(wrapper)
}

async function press(key: string, init: KeyboardEventInit = {}, target: EventTarget = window) {
  const code = /^\d$/.test(key) ? `Digit${key}` : key === '?' ? 'Slash' : `Key${key.toUpperCase()}`
  target.dispatchEvent(new KeyboardEvent('keydown', { key, code, bubbles: true, ...init }))
  await nextTick()
  target.dispatchEvent(new KeyboardEvent('keyup', { key, code, bubbles: true, ...init }))
  await nextTick()
}

describe('useHotkeys', () => {
  it('runs the action of a pressed key', async () => {
    const actions = fakeActions()
    setup(actions)

    await press('r')
    await press('2')
    await press('e')
    await press('o')
    await press('p')

    expect(actions.resetView).toHaveBeenCalledOnce()
    expect(actions.setPreset).toHaveBeenCalledExactlyOnceWith('front')
    expect(actions.toggleEdl).toHaveBeenCalledOnce()
    expect(actions.toggleProjection).toHaveBeenCalledOnce()
    expect(actions.toggleStats).toHaveBeenCalledOnce()
  })

  it('arms the annotation picking with N only when the editor may annotate', async () => {
    const editor = fakeActions(true)
    setup(editor)
    await press('n')
    expect(editor.toggleAnnotate).toHaveBeenCalledOnce()

    const viewer = fakeActions(false)
    setup(viewer)
    await press('n')
    expect(viewer.toggleAnnotate).not.toHaveBeenCalled()
  })

  it('cycles the background with B', async () => {
    const actions = fakeActions()
    setup(actions)

    await press('b')
    await press('b')

    expect(actions.cycleBackground).toHaveBeenCalledTimes(2)
  })

  it('opens the cheat sheet with ?', async () => {
    const actions = fakeActions()
    setup(actions)

    window.dispatchEvent(
      new KeyboardEvent('keydown', { key: 'Shift', code: 'ShiftLeft', shiftKey: true }),
    )
    await press('?', { shiftKey: true })
    window.dispatchEvent(new KeyboardEvent('keyup', { key: 'Shift', code: 'ShiftLeft' }))

    expect(actions.toggleCheatSheet).toHaveBeenCalledOnce()
  })

  it('does not fire while typing in a text field', async () => {
    const actions = fakeActions()
    setup(actions)
    const input = document.createElement('input')
    const select = document.createElement('select')
    document.body.append(input, select)

    await press('r', {}, input)
    await press('e', {}, select)

    expect(actions.resetView).not.toHaveBeenCalled()
    expect(actions.toggleEdl).not.toHaveBeenCalled()
  })

  it('still fires from a slider that has the focus', async () => {
    const actions = fakeActions()
    setup(actions)
    const slider = document.createElement('input')
    slider.type = 'range'
    document.body.append(slider)

    await press('e', {}, slider)

    expect(actions.toggleEdl).toHaveBeenCalledOnce()
  })

  it('ignores a key pressed with a modifier the hotkey does not name', async () => {
    const actions = fakeActions()
    setup(actions)

    await press('r', { ctrlKey: true })

    expect(actions.resetView).not.toHaveBeenCalled()
  })

  it('skips a hotkey whose condition is false', async () => {
    // Flying, R moves the camera up instead of resetting the view.
    const actions = fakeActions(true, true)
    setup(actions)

    await press('r')

    expect(actions.resetView).not.toHaveBeenCalled()
  })

  it('takes more keys from a list', async () => {
    const run = vi.fn<() => void>()
    setup(fakeActions(), [
      { id: 'x', keys: 'x', display: 'X', label: 'Extra', group: 'Display', run },
    ])

    await press('x')

    expect(run).toHaveBeenCalledOnce()
  })

  it('stops listening when the component goes away', async () => {
    const actions = fakeActions()
    setup(actions)
    mounted.splice(0).forEach((wrapper) => wrapper.unmount())

    await press('r')

    expect(actions.resetView).not.toHaveBeenCalled()
  })
})

describe('isEditableTarget', () => {
  it('is true for text inputs, textareas, selects and editable elements', () => {
    const text = document.createElement('input')
    const number = Object.assign(document.createElement('input'), { type: 'number' })
    expect(isEditableTarget(text)).toBe(true)
    expect(isEditableTarget(number)).toBe(true)
    expect(isEditableTarget(document.createElement('textarea'))).toBe(true)
    expect(isEditableTarget(document.createElement('select'))).toBe(true)
    expect(isEditableTarget(document.createElement('button'))).toBe(false)
    expect(isEditableTarget(null)).toBe(false)
  })
})

describe('bindPointSizeWheel', () => {
  it('steps the point size on Alt + wheel and keeps the event from the canvas', () => {
    const actions = fakeActions()
    const stage = document.createElement('div')
    const canvas = document.createElement('canvas')
    stage.append(canvas)
    const reachedCanvas = vi.fn<() => void>()
    canvas.addEventListener('wheel', reachedCanvas)
    bindPointSizeWheel(stage, actions)

    const up = new WheelEvent('wheel', {
      deltaY: -100,
      altKey: true,
      cancelable: true,
      bubbles: true,
    })
    canvas.dispatchEvent(up)
    canvas.dispatchEvent(new WheelEvent('wheel', { deltaY: 100, altKey: true, bubbles: true }))

    expect(up.defaultPrevented).toBe(true)
    expect(actions.stepPointSize).toHaveBeenNthCalledWith(1, 1)
    expect(actions.stepPointSize).toHaveBeenNthCalledWith(2, -1)
    expect(reachedCanvas).not.toHaveBeenCalled()
  })

  it('leaves a plain wheel turn to the camera', () => {
    const actions = fakeActions()
    const stage = document.createElement('div')
    const canvas = document.createElement('canvas')
    stage.append(canvas)
    const reachedCanvas = vi.fn<() => void>()
    canvas.addEventListener('wheel', reachedCanvas)
    bindPointSizeWheel(stage, actions)

    const plain = new WheelEvent('wheel', { deltaY: -100, cancelable: true, bubbles: true })
    canvas.dispatchEvent(plain)

    expect(plain.defaultPrevented).toBe(false)
    expect(reachedCanvas).toHaveBeenCalledOnce()
    expect(actions.stepPointSize).not.toHaveBeenCalled()
  })
})

describe('cheatSheet', () => {
  it('lists every hotkey, the wheel hotkey and the mouse gestures', () => {
    const labels = cheatSheet().flatMap((group) => group.rows.map((row) => row.label))
    for (const hotkey of HOTKEYS) expect(labels).toContain(hotkey.label)
    expect(labels).toContain('Point size')
    expect(labels).toContain('Fly to the point (it becomes the orbit centre)')
  })

  it('gives every hotkey its own key', () => {
    const keys = HOTKEYS.map((hotkey) => hotkey.keys)
    expect(new Set(keys).size).toBe(keys.length)
    expect(keys).toEqual(
      expect.arrayContaining([
        'r',
        '1',
        '2',
        '3',
        'e',
        'n',
        'p',
        'b',
        'c',
        'o',
        'z',
        'k',
        'x',
        'l',
        '[',
        ']',
      ]),
    )
  })
})
