import { afterEach, describe, expect, it } from 'vitest'
import { mount, type VueWrapper } from '@vue/test-utils'

import ViewerSidePanel from '../ViewerSidePanel.vue'

type PanelWrapper = VueWrapper<InstanceType<typeof ViewerSidePanel>>

const mounted: PanelWrapper[] = []

function mountPanel(props: { inUse?: ('measure' | 'crop')[] } = {}): PanelWrapper {
  const wrapper = mount(ViewerSidePanel, {
    attachTo: document.body,
    props,
    slots: {
      info: '<p>info content</p>',
      measure: '<p>measure content</p>',
      crop: '<p>crop content</p>',
      download: '<p>download content</p>',
    },
  })
  mounted.push(wrapper)
  return wrapper
}

afterEach(() => {
  for (const wrapper of mounted.splice(0)) wrapper.unmount()
})

function tabs(wrapper: PanelWrapper) {
  return wrapper.findAll('[role="tab"]')
}

describe('ViewerSidePanel', () => {
  it('labels a tablist with Info, Measure, Crop and Download tabs', () => {
    const wrapper = mountPanel()

    expect(wrapper.get('[role="tablist"]').attributes('aria-label')).toBeTruthy()
    expect(tabs(wrapper).map((tab) => tab.text())).toEqual(['Info', 'Measure', 'Crop', 'Download'])
    expect(tabs(wrapper).every((tab) => tab.element.tagName === 'BUTTON')).toBe(true)
  })

  it('selects Info first and shows only its panel', () => {
    const wrapper = mountPanel()
    const [info, measure] = tabs(wrapper)

    expect(info!.attributes('aria-selected')).toBe('true')
    expect(measure!.attributes('aria-selected')).toBe('false')
    const panels = wrapper.findAll('[role="tabpanel"]')
    expect(panels.map((panel) => panel.isVisible())).toEqual([true, false, false, false])
    expect(info!.attributes('aria-controls')).toBe(panels[0]!.attributes('id'))
    expect(panels[0]!.attributes('aria-labelledby')).toBe(info!.attributes('id'))
  })

  it('shows the panel of the tab that is clicked and keeps the others mounted', async () => {
    const wrapper = mountPanel()

    await tabs(wrapper)[2]!.trigger('click')

    expect(wrapper.emitted('update:tab')).toEqual([['crop']])
    expect(wrapper.get('#tabpanel-crop').isVisible()).toBe(true)
    expect(wrapper.get('#tabpanel-info').isVisible()).toBe(false)
    expect(wrapper.get('#tabpanel-info').text()).toBe('info content')
  })

  it('only puts the selected tab in the tab order', () => {
    const wrapper = mountPanel()

    expect(tabs(wrapper).map((tab) => tab.attributes('tabindex'))).toEqual(['0', '-1', '-1', '-1'])
  })

  it('moves between tabs with the arrow keys, wrapping around', async () => {
    const wrapper = mountPanel()
    const list = wrapper.get('[role="tablist"]')

    await list.trigger('keydown', { key: 'ArrowRight' })
    expect(wrapper.get('#tab-measure').attributes('aria-selected')).toBe('true')
    expect(document.activeElement).toBe(wrapper.get('#tab-measure').element)

    await list.trigger('keydown', { key: 'ArrowLeft' })
    await list.trigger('keydown', { key: 'ArrowLeft' })
    expect(wrapper.get('#tab-download').attributes('aria-selected')).toBe('true')
    expect(document.activeElement).toBe(wrapper.get('#tab-download').element)

    await list.trigger('keydown', { key: 'ArrowRight' })
    expect(wrapper.get('#tab-info').attributes('aria-selected')).toBe('true')
  })

  it('jumps to the first and last tab with Home and End', async () => {
    const wrapper = mountPanel()
    const list = wrapper.get('[role="tablist"]')

    await list.trigger('keydown', { key: 'End' })
    expect(wrapper.get('#tab-download').attributes('aria-selected')).toBe('true')

    await list.trigger('keydown', { key: 'Home' })
    expect(wrapper.get('#tab-info').attributes('aria-selected')).toBe('true')
  })

  it('ignores other keys', async () => {
    const wrapper = mountPanel()

    await wrapper.get('[role="tablist"]').trigger('keydown', { key: 'a' })

    expect(wrapper.emitted('update:tab')).toBeUndefined()
  })

  it('tells assistive technology which tools are switched on', () => {
    const wrapper = mountPanel({ inUse: ['measure'] })

    expect(wrapper.get('#tab-measure').text()).toContain('(in use)')
    expect(wrapper.get('#tab-crop').text()).not.toContain('(in use)')
  })
})
