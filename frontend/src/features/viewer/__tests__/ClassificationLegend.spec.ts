import { describe, expect, it, vi } from 'vitest'
import { mount } from '@vue/test-utils'

import ClassificationLegend from '../ClassificationLegend.vue'
import { CLASSIFICATION_LEGEND } from '../classificationLegend'

function entry(code: number | null) {
  const found = CLASSIFICATION_LEGEND.find((item) => item.code === code)
  if (!found) throw new Error(`No legend entry for ${code}`)
  return found
}

describe('CLASSIFICATION_LEGEND', () => {
  it('lists the standard ASPRS classes', () => {
    const codes = CLASSIFICATION_LEGEND.map((item) => item.code)

    expect(codes).toEqual(expect.arrayContaining([0, 1, 2, 3, 4, 5, 6, 7, 9, 10, 11, 17]))
    expect(entry(2).label).toBe('Ground')
    expect(entry(6).label).toBe('Building')
    expect(entry(11).label).toBe('Road surface')
  })

  it('uses the colours Potree draws, truncated to bytes like its shader texture', () => {
    expect(entry(1).color).toBe('#7f7f7f')
    expect(entry(2).color).toBe('#a0512d')
    expect(entry(3).color).toBe('#00ff00')
    expect(entry(5).color).toBe('#009900')
    expect(entry(6).color).toBe('#ffa800')
    expect(entry(9).color).toBe('#0000ff')
  })

  it('shows classes Potree has no colour for in its default colour', () => {
    expect(entry(10).color).toBe('#4c9999')
    expect(entry(17).color).toBe('#4c9999')
    expect(entry(null).color).toBe('#4c9999')
  })
})

describe('ClassificationLegend', () => {
  it('shows a swatch, the class code and the name for every entry', () => {
    const wrapper = mount(ClassificationLegend)
    const items = wrapper.findAll('li')

    expect(items).toHaveLength(CLASSIFICATION_LEGEND.length)
    const ground = items.find((item) => item.text().includes('Ground'))!
    expect(ground.text()).toBe('2 Ground')
    expect(ground.get('.swatch').attributes('style')).toContain(
      'background-color: rgb(160, 81, 45)',
    )
  })

  it('has no class code on the row for every other class', () => {
    const wrapper = mount(ClassificationLegend)

    expect(wrapper.findAll('li').pop()!.text()).toBe('Other classes')
  })

  it('collapses and expands from its heading button', async () => {
    const wrapper = mount(ClassificationLegend)
    const toggle = wrapper.get('button')

    expect(toggle.attributes('aria-expanded')).toBe('true')
    expect(wrapper.get('ul').attributes('style') ?? '').not.toContain('display: none')

    await toggle.trigger('click')

    expect(toggle.attributes('aria-expanded')).toBe('false')
    expect(wrapper.get('ul').attributes('style')).toContain('display: none')
  })

  it('starts collapsed on a narrow or short viewport', () => {
    vi.stubGlobal('matchMedia', () => ({
      matches: true,
      addEventListener: () => {},
      removeEventListener: () => {},
    }))

    const wrapper = mount(ClassificationLegend)
    vi.unstubAllGlobals()

    expect(wrapper.get('button').attributes('aria-expanded')).toBe('false')
  })
})
