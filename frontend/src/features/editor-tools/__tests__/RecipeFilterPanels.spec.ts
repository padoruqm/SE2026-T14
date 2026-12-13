import { mount, type VueWrapper } from '@vue/test-utils'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import FilterPanel from '../FilterPanel.vue'
import RecipePanel from '../RecipePanel.vue'
import type { Recipe } from '../recipe'
import { resetRecipeStores, SAVE_DEBOUNCE_MS } from '../useRecipe'
import { stubSite } from './fakes'

const props = { siteId: 'site_1', projectId: 'prj_1', viewer: null, readonly: false }
const wrappers: VueWrapper[] = []

function mountPanel(component: typeof FilterPanel | typeof RecipePanel, extra = {}) {
  const wrapper = mount(component, { props: { ...props, ...extra }, attachTo: document.body })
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

const stored: Recipe = {
  version: 1,
  ops: [
    { type: 'classFilter', keep: [2, 3, 4, 5, 6, 9], excludeOverlap: true },
    { type: 'box', center: [0, 0, 0], size: [40, 30, 20], rotationZ: 0, mode: 'inside' },
    {
      type: 'polygon',
      mode: 'outside',
      polygon: [
        [0, 0],
        [10, 0],
        [10, 10],
        [8, 12],
        [5, 14],
        [2, 12],
        [0, 10],
      ],
      zRange: null,
    },
  ],
}

describe('RecipePanel', () => {
  it('shows an empty state for a site without steps', async () => {
    stubSite(null)
    const wrapper = mountPanel(RecipePanel)
    await settle()
    expect(wrapper.text()).toContain('No edits yet')
    expect(wrapper.find('ol').exists()).toBe(false)
  })

  it('lists every step with its summary', async () => {
    stubSite(stored)
    const wrapper = mountPanel(RecipePanel)
    await settle()

    const items = wrapper.findAll('li')
    expect(items).toHaveLength(3)
    expect(items[0]!.text()).toContain('Keep classes 2-6, 9; exclude overlap')
    expect(items[1]!.text()).toContain('Box 40 x 30 x 20 m')
    expect(items[2]!.text()).toContain('Polygon, remove inside, 7 vertices')
  })

  it('removes and reorders steps, emits and saves', async () => {
    const { saved } = stubSite(stored)
    const wrapper = mountPanel(RecipePanel)
    await settle()

    await wrapper.get('[aria-label="Move step 3 up"]').trigger('click')
    expect(wrapper.findAll('li')[1]!.text()).toContain('Polygon, remove inside')
    await wrapper.get('[aria-label="Remove step 1"]').trigger('click')
    expect(wrapper.findAll('li')).toHaveLength(2)

    const emitted = wrapper.emitted('recipe-changed')!
    expect(emitted).toHaveLength(2)
    expect((emitted[1]![0] as Recipe).ops.map((op) => op.type)).toEqual(['polygon', 'box'])
    await save()
    expect(saved).toHaveLength(1)
    expect((saved[0] as Recipe).ops.map((op) => op.type)).toEqual(['polygon', 'box'])
  })

  it('disables moving past the ends of the list', async () => {
    stubSite(stored)
    const wrapper = mountPanel(RecipePanel)
    await settle()
    expect(wrapper.get('[aria-label="Move step 1 up"]').attributes('disabled')).toBeDefined()
    expect(wrapper.get('[aria-label="Move step 3 down"]').attributes('disabled')).toBeDefined()
  })

  it('is view only for viewers', async () => {
    const { saved } = stubSite(stored)
    const wrapper = mountPanel(RecipePanel, { readonly: true })
    await settle()
    expect(wrapper.findAll('li')).toHaveLength(3)
    expect(wrapper.find('button').exists()).toBe(false)
    expect(wrapper.text()).toContain('View only')
    await save()
    expect(saved).toEqual([])
  })

  it('shows why a save failed and the recipe that is kept', async () => {
    stubSite(stored)
    const wrapper = mountPanel(RecipePanel)
    await settle()
    vi.stubGlobal(
      'fetch',
      vi.fn<typeof fetch>(() =>
        Promise.resolve(
          Response.json(
            { error: { code: 'LOCKED', message: 'Locked', details: { heldBy: 'alice' } } },
            { status: 409 },
          ),
        ),
      ),
    )
    await wrapper.get('[aria-label="Remove step 1"]').trigger('click')
    await save()
    expect(wrapper.get('[role="alert"]').text()).toContain('alice is editing this project')
    expect(wrapper.findAll('li')).toHaveLength(3)
  })
})

describe('FilterPanel', () => {
  const checked = (wrapper: VueWrapper) =>
    wrapper
      .findAll<HTMLInputElement>('.class-row input')
      .flatMap((input, index) => (input.element.checked ? [index] : []))

  it('offers the standard classes with their colours and names', async () => {
    stubSite(null)
    const wrapper = mountPanel(FilterPanel)
    await settle()
    const rows = wrapper.findAll('.class-row')
    expect(rows).toHaveLength(18)
    expect(rows[2]!.text()).toContain('Ground')
    expect(rows[2]!.get('.swatch').attributes('style')).toContain('rgb(160, 81, 45)')
    expect(wrapper.text()).toContain('Exclude overlap points (LAS 1.2 class 12)')
  })

  it('fills the classes from a preset and the CloudCompare set replaces them', async () => {
    stubSite(null)
    const wrapper = mountPanel(FilterPanel)
    await settle()
    const preset = (label: string) =>
      wrapper.findAll('.presets button').find((b) => b.text() === label)!

    await preset('Ground').trigger('click')
    await preset('Water').trigger('click')
    expect(wrapper.get<HTMLInputElement>('.list-field input').element.value).toBe('2, 9')
    await preset('Vegetation').trigger('click')
    expect(wrapper.get<HTMLInputElement>('.list-field input').element.value).toBe('2-5, 9')
    await preset('Ground').trigger('click')
    expect(wrapper.get<HTMLInputElement>('.list-field input').element.value).toBe('3-5, 9')

    await preset('CloudCompare keep set').trigger('click')
    expect(wrapper.get<HTMLInputElement>('.list-field input').element.value).toBe('2-6, 9')
    expect(checked(wrapper)).toEqual([2, 3, 4, 5, 6, 9])
    expect(preset('CloudCompare keep set').attributes('aria-pressed')).toBe('true')
  })

  it('applies the classes and the overlap setting as a classFilter step', async () => {
    const { saved } = stubSite(null)
    const wrapper = mountPanel(FilterPanel)
    await settle()
    const apply = () => wrapper.findAll('.actions button').find((b) => b.text().includes('filter'))!

    expect(apply().attributes('disabled')).toBeDefined()
    await wrapper.findAll('.presets button')[4]!.trigger('click')
    await wrapper.get('.overlap input').setValue(true)
    await apply().trigger('click')

    expect(wrapper.emitted('recipe-changed')).toHaveLength(1)
    await save()
    expect(saved).toEqual([
      {
        version: 1,
        ops: [{ type: 'classFilter', keep: [2, 3, 4, 5, 6, 9], excludeOverlap: true }],
      },
    ])
  })

  it('starts from the filter in the recipe and replaces it instead of adding another', async () => {
    const { saved } = stubSite({
      version: 1,
      ops: [
        { type: 'classFilter', keep: [2], excludeOverlap: false },
        { type: 'box', center: [0, 0, 0], size: [1, 1, 1], rotationZ: 0, mode: 'inside' },
      ],
    })
    const wrapper = mountPanel(FilterPanel)
    await settle()
    expect(checked(wrapper)).toEqual([2])

    await wrapper.findAll<HTMLInputElement>('.class-row input')[9]!.setValue(true)
    await wrapper.get('.actions .primary').trigger('click')
    await save()
    const ops = (saved[0] as Recipe).ops
    expect(ops.map((op) => op.type)).toEqual(['classFilter', 'box'])
    expect(ops[0]).toEqual({ type: 'classFilter', keep: [2, 9], excludeOverlap: false })
  })

  it('reads a typed class list and flags a bad one', async () => {
    stubSite(null)
    const wrapper = mountPanel(FilterPanel)
    await settle()
    const input = wrapper.get('.list-field input')

    await input.setValue('2, 13-15')
    expect(wrapper.get('#filter-list-hint').classes()).not.toContain('error-text')
    expect(wrapper.get('.actions .primary').attributes('disabled')).toBeUndefined()

    await input.setValue('2, banana')
    expect(wrapper.get('#filter-list-hint').classes()).toContain('error-text')
  })

  it('removes the filter step', async () => {
    const { saved } = stubSite({
      version: 1,
      ops: [{ type: 'classFilter', keep: [2], excludeOverlap: false }],
    })
    const wrapper = mountPanel(FilterPanel)
    await settle()
    await wrapper
      .findAll('.actions button')
      .find((b) => b.text() === 'Remove filter')!
      .trigger('click')
    await save()
    expect(saved).toEqual([{ version: 1, ops: [] }])
  })

  it('cannot be changed in read-only mode', async () => {
    const { saved } = stubSite(null)
    const wrapper = mountPanel(FilterPanel, { readonly: true })
    await settle()
    expect(wrapper.get('fieldset.classes').attributes('disabled')).toBeDefined()
    expect(wrapper.get('.overlap input').attributes('disabled')).toBeDefined()
    expect(wrapper.get('.list-field input').attributes('disabled')).toBeDefined()
    expect(
      wrapper.findAll('.presets button').every((b) => b.attributes('disabled') !== undefined),
    ).toBe(true)
    expect(wrapper.get('.actions .primary').attributes('disabled')).toBeDefined()
    await save()
    expect(saved).toEqual([])
  })
})
