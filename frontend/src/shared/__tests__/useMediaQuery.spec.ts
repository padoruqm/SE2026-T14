import { afterEach, describe, expect, it, vi } from 'vitest'
import { effectScope } from 'vue'

import { useMediaQuery } from '../useMediaQuery'

afterEach(() => {
  vi.unstubAllGlobals()
})

describe('useMediaQuery', () => {
  it('is false where matchMedia does not exist', () => {
    vi.stubGlobal('matchMedia', undefined)

    expect(useMediaQuery('(max-width: 899px)').value).toBe(false)
  })

  it('starts with the current match, follows changes and stops listening with its scope', () => {
    let listener: (event: MediaQueryListEvent) => void = () => {}
    const removeEventListener = vi.fn<(type: string, fn: unknown) => void>()
    vi.stubGlobal('matchMedia', () => ({
      matches: true,
      addEventListener: (_type: string, fn: typeof listener) => (listener = fn),
      removeEventListener,
    }))
    const scope = effectScope()

    const matches = scope.run(() => useMediaQuery('(max-width: 899px)'))!
    expect(matches.value).toBe(true)

    listener({ matches: false } as MediaQueryListEvent)
    expect(matches.value).toBe(false)

    scope.stop()
    expect(removeEventListener).toHaveBeenCalledWith('change', listener)
  })
})
