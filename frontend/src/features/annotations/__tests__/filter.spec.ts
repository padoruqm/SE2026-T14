import { describe, expect, it } from 'vitest'

import { filterAnnotations, fold } from '../filter'
import { annotation } from './fixtures'

const ITEMS = [
  annotation(),
  annotation({
    id: 'ann_2',
    title: 'Little Blowhole',
    note: '',
    createdBy: 'quang',
    attributes: { access: 'stairs' },
    siteId: 'site_kiama',
  }),
  annotation({
    id: 'ann_3',
    title: 'Bombo Headland',
    note: 'Basalt quarry, Café nearby',
    attributes: {},
  }),
]

const ids = (query: string) => filterAnnotations(ITEMS, query).map((item) => item.id)

describe('filterAnnotations', () => {
  it('keeps everything for an empty query', () => {
    expect(ids('')).toEqual(['ann_1', 'ann_2', 'ann_3'])
    expect(ids('   ')).toEqual(['ann_1', 'ann_2', 'ann_3'])
  })

  it('matches title, note, author, site and attributes, ignoring case', () => {
    expect(ids('blowhole')).toEqual(['ann_1', 'ann_2'])
    expect(ids('QUARRY')).toEqual(['ann_3'])
    expect(ids('quang')).toEqual(['ann_2'])
    expect(ids('site_kiama')).toEqual(['ann_2'])
    expect(ids('stairs')).toEqual(['ann_2'])
    expect(ids('height_m')).toEqual(['ann_1'])
    expect(ids('12.5')).toEqual(['ann_1'])
  })

  it('needs every word and ignores accents', () => {
    expect(ids('blowhole little')).toEqual(['ann_2'])
    expect(ids('cafe')).toEqual(['ann_3'])
    expect(ids('blowhole quarry')).toEqual([])
  })

  it('folds case and accents', () => {
    expect(fold('Kiamá ÉTÉ')).toBe('kiama ete')
  })
})
