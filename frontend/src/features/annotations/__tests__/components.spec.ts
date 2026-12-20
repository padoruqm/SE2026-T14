import { afterEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { effectScope } from 'vue'
import { createMemoryHistory, createRouter } from 'vue-router'

import type { AnnotationApi } from '../api'
import AnnotationDetails from '../AnnotationDetails.vue'
import AnnotationDialog from '../AnnotationDialog.vue'
import AnnotationPanel from '../AnnotationPanel.vue'
import { useAnnotations } from '../useAnnotations'
import { annotation } from './fixtures'

function router() {
  return createRouter({
    history: createMemoryHistory(),
    routes: [{ path: '/:rest(.*)*', component: { template: '<div />' } }],
  })
}

async function panel(readonly: boolean) {
  const api: AnnotationApi = {
    list: vi
      .fn<AnnotationApi['list']>()
      .mockResolvedValue([annotation(), annotation({ id: 'ann_2', title: 'Bombo' })]),
    create: vi.fn<AnnotationApi['create']>(),
    update: vi.fn<AnnotationApi['update']>(),
    remove: vi.fn<AnnotationApi['remove']>(),
  }
  const store = effectScope().run(() => useAnnotations('prj_1', api))!
  const wrapper = mount(AnnotationPanel, {
    props: { store, projectId: 'prj_1', readonly },
    global: { plugins: [router()] },
  })
  await flushPromises()
  return { wrapper, store }
}

afterEach(() => {
  document.body.innerHTML = ''
})

describe('AnnotationPanel', () => {
  it('gives an editor with the lock edit and delete buttons', async () => {
    const { wrapper, store } = await panel(false)
    expect(wrapper.findAll('li')).toHaveLength(2)

    await wrapper.get('[aria-label="Edit Bombo"]').trigger('click')
    expect(store.editor.value).toMatchObject({ mode: 'edit', annotation: { id: 'ann_2' } })
    await wrapper.get('[aria-label="Delete Kiama Blowhole"]').trigger('click')
    expect(store.deleteTarget.value?.id).toBe('ann_1')
  })

  it('is read-only for viewers but keeps the exports', async () => {
    const { wrapper } = await panel(true)
    expect(wrapper.find('[aria-label^="Edit"]').exists()).toBe(false)
    expect(wrapper.find('[aria-label^="Delete"]').exists()).toBe(false)
    expect(wrapper.get('[data-testid="export-kml"]').attributes('href')).toBe(
      '/api/projects/prj_1/annotations/export?format=kml',
    )
    expect(wrapper.get('[data-testid="export-csv"]').attributes()).toMatchObject({
      href: '/api/projects/prj_1/annotations/export?format=csv',
      download: '',
    })
  })

  it('selects and asks the map to fly on a click in the list', async () => {
    const { wrapper, store } = await panel(true)
    await wrapper.findAll('button.row')[1]!.trigger('click')
    expect(store.selectedId.value).toBe('ann_2')
    expect(store.focusRequest.value).toBe(1)
  })
})

describe('AnnotationDetails', () => {
  it('shows both positions with the CRS, attributes, site and author', () => {
    const wrapper = mount(AnnotationDetails, {
      props: { annotation: annotation({ siteId: 'site_7', z: 4.44 }) },
    })
    const text = wrapper.text()
    expect(text).toContain('150.864100, -34.671600')
    expect(text).toContain('304303.98, 6161298.66')
    expect(text).toContain('EPSG:28356')
    expect(text).toContain('4.44')
    expect(text).toContain('latite')
    expect(text).toContain('site_7')
    expect(text).toContain('Added by editor')
    // Read-only: only Unselect.
    expect(wrapper.findAll('button').map((b) => b.text())).toEqual(['Unselect'])
  })

  it('says when z is not known and offers actions only when editing is allowed', async () => {
    const wrapper = mount(AnnotationDetails, { props: { annotation: annotation(), canEdit: true } })
    expect(wrapper.text()).toContain('not set')
    await wrapper.get('button.danger-text').trigger('click')
    expect(wrapper.emitted('remove')).toEqual([['ann_1']])
  })
})

describe('AnnotationDialog', () => {
  it('requires a title before it submits', async () => {
    const wrapper = mount(AnnotationDialog, {
      props: { mode: 'create', position: { lon: 150.8641, lat: -34.6716 } },
      attachTo: document.body,
    })
    expect(wrapper.text()).toContain('150.864100, -34.671600')
    await wrapper.get('form').trigger('submit')
    expect(wrapper.emitted('submit')).toBeUndefined()
    expect(wrapper.text()).toContain('Enter a title.')

    await wrapper.get('input[type="text"]').setValue('Blowhole')
    await wrapper.get('textarea').setValue('Spray')
    await wrapper.get('button.add-row').trigger('click')
    await wrapper.get('[aria-label="Attribute 1 name"]').setValue('material')
    await wrapper.get('[aria-label="Attribute 1 value"]').setValue('latite')
    await wrapper.get('form').trigger('submit')
    expect(wrapper.emitted('submit')).toEqual([
      [{ title: 'Blowhole', note: 'Spray', attributes: { material: 'latite' } }],
    ])
    wrapper.unmount()
  })

  it('shows a server refusal of the title next to the title', () => {
    const wrapper = mount(AnnotationDialog, {
      props: {
        mode: 'edit',
        initial: { title: 'x', note: '', attributes: [] },
        error: 'The server did not accept the title: too long.',
        errorField: 'title',
      },
    })
    expect(wrapper.get('input[type="text"]').attributes('aria-invalid')).toBe('true')
    expect(wrapper.text()).toContain('Save changes')
  })
})
