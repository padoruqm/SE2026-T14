import { describe, expect, it } from 'vitest'

import { doing, editingIn, type Person } from '../usePresence'

const harbour = { projectId: 'prj_h', projectName: 'Harbour', since: '2026-12-02T10:00:05Z' }
const beach = { projectId: 'prj_b', projectName: 'Beach', since: '2026-12-02T10:00:00Z' }

function person(overrides: Partial<Person> = {}): Person {
  return {
    username: 'erin',
    role: 'editor',
    online: true,
    lastSeenAt: '2026-12-02T10:00:00Z',
    place: { view: 'map', projectId: null, projectName: null, siteId: null, siteName: null },
    editing: null,
    ...overrides,
  }
}

describe('presence with several locks', () => {
  const both = person({ editing: harbour, editingProjects: [harbour, beach] })

  it('finds the lock of each project a person holds, not only the latest', () => {
    expect(editingIn(both, 'prj_h')).toEqual(harbour)
    expect(editingIn(both, 'prj_b')).toEqual(beach)
    expect(editingIn(both, 'prj_other')).toBeNull()
    expect(editingIn(both, null)).toBeNull()
  })

  it('falls back to `editing` when the list is missing', () => {
    expect(editingIn(person({ editing: beach }), 'prj_b')).toEqual(beach)
    expect(editingIn(person(), 'prj_b')).toBeNull()
  })

  it('names every project being edited', () => {
    expect(doing(both)).toBe('Editing Harbour, Beach · on the map')
    expect(doing(person())).toBe('Looking on the map')
  })
})
