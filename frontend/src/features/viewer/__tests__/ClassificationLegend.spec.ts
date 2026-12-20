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
    const list = () => wrapper.get('#classification-legend-list')
    expect(list().attributes('style') ?? '').not.toContain('display: none')

    await toggle.trigger('click')

    expect(toggle.attributes('aria-expanded')).toBe('false')
    expect(list().attributes('style')).toContain('display: none')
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

describe('ClassificationLegend as a class filter', () => {
  const counts = { 2: 80007, 3: 7409, 9: 165719, 12: 69743 }
  const visibility = { hidden: [] as number[], hideOthers: false }

  function lastEmitted(wrapper: ReturnType<typeof mount>) {
    const events = wrapper.emitted('update:visibility')!
    return (events[events.length - 1] as [typeof visibility])[0]
  }

  it('lists the classes of the site with counts, the others behind a button', async () => {
    const wrapper = mount(ClassificationLegend, { props: { visibility, counts } })
    const rows = wrapper.findAll('li')
    expect(rows.map((row) => row.get('.code').text())).toEqual(['2', '3', '9', '12'])
    expect(rows[2]!.text()).toContain('166k')

    await wrapper.get('.more').trigger('click')
    expect(wrapper.findAll('li').length).toBe(CLASSIFICATION_LEGEND.length)
  })

  it('toggles a class on click and shows only it on Alt + click', async () => {
    const wrapper = mount(ClassificationLegend, { props: { visibility, counts } })
    await wrapper.findAll('li button')[2]!.trigger('click')
    expect(lastEmitted(wrapper)).toEqual({ hidden: [9], hideOthers: false })

    await wrapper.findAll('li button')[0]!.trigger('click', { altKey: true })
    const solo = lastEmitted(wrapper)
    expect(solo.hidden).not.toContain(2)
    expect(solo.hidden).toContain(9)
    expect(solo.hideOthers).toBe(true)
  })

  it('shows only a class after a long press, without toggling it on release', async () => {
    vi.useFakeTimers()
    const wrapper = mount(ClassificationLegend, { props: { visibility, counts } })
    const row = wrapper.findAll('li button')[3]!
    await row.trigger('pointerdown')
    vi.advanceTimersByTime(600)
    await row.trigger('click')
    vi.useRealTimers()

    expect(wrapper.emitted('update:visibility')).toHaveLength(1)
    expect(lastEmitted(wrapper).hidden).not.toContain(12)
    expect(lastEmitted(wrapper).hidden).toContain(2)
  })

  it('marks hidden rows and offers Show all', async () => {
    const wrapper = mount(ClassificationLegend, {
      props: { visibility: { hidden: [9], hideOthers: false }, counts },
    })
    const water = wrapper.findAll('li')[2]!
    expect(water.classes()).toContain('off')
    expect(water.get('button').attributes('aria-pressed')).toBe('false')

    await wrapper.get('[data-testid="legend-show-all"]').trigger('click')
    expect(lastEmitted(wrapper)).toEqual({ hidden: [], hideOthers: false })
  })
})
