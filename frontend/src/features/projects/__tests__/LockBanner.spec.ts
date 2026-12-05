import { describe, expect, it } from 'vitest'
import { mount } from '@vue/test-utils'

import LockBanner from '../LockBanner.vue'

describe('LockBanner', () => {
  it('shows nothing while the lock is held or being taken', () => {
    expect(mount(LockBanner, { props: { state: 'held', heldBy: null } }).html()).toBe('<!--v-if-->')
    expect(mount(LockBanner, { props: { state: 'acquiring', heldBy: null } }).html()).toBe(
      '<!--v-if-->',
    )
  })

  it('names the editor who has the lock and offers to take it again', async () => {
    const wrapper = mount(LockBanner, { props: { state: 'lost', heldBy: 'alice' } })

    expect(wrapper.get('[role="alert"]').text()).toContain('alice is editing this project')
    await wrapper.get('button').trigger('click')
    expect(wrapper.emitted('retry')).toHaveLength(1)
  })

  it('says the lock was lost when nobody else has it', () => {
    const wrapper = mount(LockBanner, { props: { state: 'lost', heldBy: null } })

    expect(wrapper.get('[role="alert"]').text()).toContain('no longer hold the editing lock')
  })

  it('tells a viewer the page is read-only', () => {
    const wrapper = mount(LockBanner, { props: { state: 'readonly', heldBy: null } })

    expect(wrapper.get('[role="status"]').text()).toContain('Read-only view')
  })
})
