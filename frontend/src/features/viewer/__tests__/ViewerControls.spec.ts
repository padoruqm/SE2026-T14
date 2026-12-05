import { describe, expect, it } from 'vitest'
import { mount } from '@vue/test-utils'

import ViewerControls from '../ViewerControls.vue'

const BASE = {
  pointSize: 1,
  pointBudget: 1_000_000,
  colorRamp: 'spectral',
  background: 'gradient',
} as const

function selectWith(wrapper: ReturnType<typeof mountControls>, value: string) {
  return wrapper
    .findAll('select')
    .find((select) => select.find(`option[value="${value}"]`).exists())!
}

function mountControls(colorMode: 'rgb' | 'elevation' = 'rgb') {
  return mount(ViewerControls, { props: { ...BASE, colorMode } })
}

describe('ViewerControls', () => {
  it('emits the new point size', async () => {
    const wrapper = mountControls()

    await wrapper.get('input[type="range"]').setValue('3')

    expect(wrapper.emitted('update:pointSize')).toEqual([[3]])
  })

  it('emits the chosen color mode', async () => {
    const wrapper = mountControls()

    await wrapper.get('select').setValue('elevation')

    expect(wrapper.emitted('update:colorMode')).toEqual([['elevation']])
  })

  it('disables the color modes the point cloud cannot show', () => {
    const wrapper = mount(ViewerControls, {
      props: { ...BASE, colorMode: 'elevation', disabledColorModes: ['rgb'] },
    })

    expect(wrapper.get('option[value="rgb"]').attributes('disabled')).toBeDefined()
    expect(wrapper.get('option[value="rgb"]').text()).toContain('not in this file')
    expect(wrapper.get('option[value="elevation"]').attributes('disabled')).toBeUndefined()
    expect(wrapper.get('option[value="intensity"]').attributes('disabled')).toBeUndefined()
  })

  it('enables every color mode by default', () => {
    const wrapper = mountControls()

    expect(wrapper.findAll('option[disabled]')).toHaveLength(0)
  })

  it('offers the elevation ramps only while colouring by elevation', async () => {
    expect(mountControls('rgb').text()).not.toContain('Ramp')

    const wrapper = mountControls('elevation')
    await selectWith(wrapper, 'viridis').setValue('viridis')

    expect(wrapper.emitted('update:colorRamp')).toEqual([['viridis']])
  })

  it('emits the chosen point budget and background', async () => {
    const wrapper = mountControls()

    await selectWith(wrapper, '3000000').setValue('3000000')
    await selectWith(wrapper, 'white').setValue('white')

    expect(wrapper.emitted('update:pointBudget')).toEqual([[3_000_000]])
    expect(wrapper.emitted('update:background')).toEqual([['white']])
  })

  it('toggles the FPS and memory panel', async () => {
    const wrapper = mountControls()

    await wrapper.get('button[aria-pressed]').trigger('click')

    expect(wrapper.emitted('toggleStats')).toHaveLength(1)
  })

  it('emits resetView when the button is clicked', async () => {
    const wrapper = mountControls()

    await wrapper
      .findAll('button')
      .find((button) => button.text().includes('Reset view'))!
      .trigger('click')

    expect(wrapper.emitted('resetView')).toHaveLength(1)
  })
})
