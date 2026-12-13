import { mount, type VueWrapper } from '@vue/test-utils'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import FilterPanel from '@/features/editor-tools/FilterPanel.vue'
import { resetRecipeStores, SAVE_DEBOUNCE_MS } from '@/features/editor-tools/useRecipe'
import { stubSite } from '@/features/editor-tools/__tests__/fakes'
import { allVisible, type ClassVisibility } from '@/features/viewer/classVisibility'

import CameraPanel from '../CameraPanel.vue'
import DisplayPanel from '../DisplayPanel.vue'
import ShowClassesPanel from '../ShowClassesPanel.vue'

// The real "Surf Beach" build of Kiama 2011 (LAS 1.2).
const COUNTS = { 2: 80007, 3: 7409, 4: 6387, 5: 7991, 6: 4532, 7: 15, 9: 165719, 10: 29, 12: 69743 }

const wrappers: VueWrapper[] = []
function track<T extends VueWrapper>(wrapper: T): T {
  wrappers.push(wrapper)
  return wrapper
}

const settle = () => vi.advanceTimersByTimeAsync(0)
const save = () => vi.advanceTimersByTimeAsync(SAVE_DEBOUNCE_MS + 10)

beforeEach(() => vi.useFakeTimers())
afterEach(() => {
  wrappers.splice(0).forEach((wrapper) => wrapper.unmount())
  resetRecipeStores()
  vi.useRealTimers()
  vi.unstubAllGlobals()
})

function mountPanel(visibility: ClassVisibility = allVisible()) {
  return track(
    mount(ShowClassesPanel, {
      props: {
        visibility,
        counts: COUNTS,
      },
      attachTo: document.body,
    }),
  )
}

function lastVisibility(wrapper: VueWrapper): ClassVisibility {
  const events = wrapper.emitted('update:visibility')!
  return (events[events.length - 1] as [ClassVisibility])[0]
}

describe('ShowClassesPanel', () => {
  it('lists the classes of the site first, with their point counts', async () => {
    stubSite(null)
    const wrapper = mountPanel()
    await settle()
    const rows = wrapper.findAll('.class-row')
    expect(rows.map((row) => row.get('.code').text())).toEqual([
      '2',
      '3',
      '4',
      '5',
      '6',
      '7',
      '9',
      '10',
      '12',
    ])
    expect(rows[6]!.text()).toContain('165,719')
    expect(wrapper.text()).toContain('All 9 classes of this site shown.')

    await wrapper.get('.more').trigger('click')
    expect(wrapper.findAll('.class-row').length).toBeGreaterThan(9)
  })

  it('toggles, solos, applies presets and inverts, all as view state', async () => {
    stubSite(null)
    const wrapper = mountPanel()
    await settle()

    await wrapper.findAll('.class-row input')[6]!.setValue(false)
    expect(lastVisibility(wrapper)).toEqual({ hidden: [9], hideOthers: false })

    await wrapper.findAll('.class-row .only')[0]!.trigger('click')
    expect(lastVisibility(wrapper).hidden).not.toContain(2)
    expect(lastVisibility(wrapper).hidden).toContain(9)

    const preset = (label: string) =>
      wrapper.findAll('.presets button').find((button) => button.text() === label)!
    await preset('Ground + water').trigger('click')
    expect(lastVisibility(wrapper).hidden).not.toContain(9)
    // The panel only emits; the page owns the state, so this inverts "all shown".
    await preset('Invert').trigger('click')
    expect(lastVisibility(wrapper).hidden).toHaveLength(19)
    expect(lastVisibility(wrapper).hideOthers).toBe(true)
  })

  it('is a view filter only, with no recipe step', async () => {
    stubSite(null)
    const wrapper = mountPanel()
    await settle()
    expect(wrapper.find('[data-testid="classes-to-recipe"]').exists()).toBe(false)
    expect(wrapper.findAll('.class-row input')).toHaveLength(9)
  })
})

describe('FilterPanel bridge', () => {
  it('fills the form from the classes shown in the view without saving', async () => {
    const { saved } = stubSite(null)
    const wrapper = track(
      mount(FilterPanel, {
        props: {
          siteId: 'site_1',
          projectId: 'prj_1',
          viewer: null,
          readonly: false,
          fromView: { type: 'classFilter', keep: [2, 9], excludeOverlap: true },
        },
        attachTo: document.body,
      }),
    )
    await settle()
    expect(wrapper.get('h2').text()).toBe('Keep classes in the build')

    await wrapper.get('[data-testid="filter-from-view"] button').trigger('click')
    expect(wrapper.get<HTMLInputElement>('.list-field input').element.value).toBe('2, 9')
    expect(wrapper.get<HTMLInputElement>('.overlap input').element.checked).toBe(true)
    await save()
    expect(saved).toEqual([])
  })
})

describe('CameraPanel', () => {
  it('switches the projection and offers the views', async () => {
    const wrapper = track(
      mount(CameraPanel, {
        props: { controls: 'orbit', moveSpeed: null, projection: 'perspective', fov: 60 },
      }),
    )
    const modes = wrapper.findAll('[aria-label="Projection"] button')
    expect(modes.map((button) => button.text())).toEqual(['Perspective', 'Orthographic'])
    await modes[1]!.trigger('click')
    expect(wrapper.emitted('change')).toEqual([[{ projection: 'orthographic' }]])
    await wrapper.setProps({ projection: 'orthographic' })
    expect(wrapper.get<HTMLInputElement>('input[type="range"]').element.disabled).toBe(true)
  })
})

describe('DisplayPanel background', () => {
  it('offers the four backgrounds and emits the choice', async () => {
    const wrapper = track(
      mount(DisplayPanel, {
        props: {
          colorMode: 'elevation',
          disabledColorModes: [],
          pointSize: 1,
          edl: { enabled: false, strength: 0.4, radius: 1.4 },
          edlSupported: true,
          pointBudget: 1_000_000,
          elevationBounds: null,
          elevationRange: null,
          colorRamp: 'spectral',
          background: 'gradient',
        },
      }),
    )
    const buttons = wrapper.findAll('[aria-label="Background"] button')
    expect(buttons.map((button) => button.text())).toEqual([
      'Dark gradient',
      'Light gradient',
      'Black',
      'Light grey',
      'White',
    ])
    expect(buttons[0]!.attributes('aria-pressed')).toBe('true')
    await buttons[4]!.trigger('click')
    expect(wrapper.emitted('update:background')).toEqual([['white']])
  })
})

describe('DisplayPanel elevation colours', () => {
  const props = (colorMode: 'elevation' | 'rgb') => ({
    colorMode,
    disabledColorModes: [],
    pointSize: 1,
    edl: { enabled: false, strength: 0.4, radius: 1.4 },
    edlSupported: true,
    pointBudget: 1_000_000,
    elevationBounds: [0, 50] as [number, number],
    elevationRange: null,
    colorRamp: 'spectral' as const,
    background: 'gradient' as const,
  })

  it('offers the colour ramps; picking one shows Elevation colours', async () => {
    const wrapper = track(mount(DisplayPanel, { props: props('rgb') }))
    const select = wrapper.get('[data-testid="color-ramp"]')
    const labels = select.findAll('option').map((o) => o.text())
    expect(labels).toEqual(expect.arrayContaining(['Viridis', 'Inferno', 'Topo (land)']))
    await select.setValue('inferno')
    expect(wrapper.emitted('change')).toEqual([[{ colorRamp: 'inferno' }]])
    expect(wrapper.emitted('update:colorMode')).toEqual([['elevation']])
  })

  it('greys out the elevation range unless colours are by Elevation', () => {
    const off = track(mount(DisplayPanel, { props: props('rgb') }))
    expect(off.get('[data-testid="elevation-range"]').attributes('disabled')).toBeDefined()
    const on = track(mount(DisplayPanel, { props: props('elevation') }))
    expect(on.get('[data-testid="elevation-range"]').attributes('disabled')).toBeUndefined()
  })
})
