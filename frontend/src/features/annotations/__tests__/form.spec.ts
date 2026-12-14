import { describe, expect, it } from 'vitest'

import { draftFrom, emptyDraft, validateDraft, type AnnotationDraft } from '../form'
import { annotation } from './fixtures'

const draft = (overrides: Partial<AnnotationDraft> = {}): AnnotationDraft => ({
  ...emptyDraft(),
  title: 'Blowhole',
  ...overrides,
})

describe('validateDraft', () => {
  it('requires a title and trims it', () => {
    expect(validateDraft(draft({ title: '   ' })).errors.title).toBe('Enter a title.')
    expect(validateDraft(draft({ title: '  Blowhole ' })).values).toEqual({
      title: 'Blowhole',
      note: null,
      attributes: null,
    })
  })

  it('applies the server limits to the title and the note', () => {
    expect(validateDraft(draft({ title: 'x'.repeat(120) })).values).not.toBeNull()
    expect(validateDraft(draft({ title: 'x'.repeat(121) })).errors.title).toMatch(/120/)
    expect(validateDraft(draft({ note: 'n'.repeat(2001) })).errors.note).toMatch(/2000/)
  })

  it('keeps the note as typed, newlines included, and drops a blank one', () => {
    expect(validateDraft(draft({ note: 'line 1\nline 2 ' })).values?.note).toBe('line 1\nline 2 ')
    expect(validateDraft(draft({ note: ' \n ' })).values?.note).toBeNull()
  })

  it('builds attributes from the rows and ignores empty rows', () => {
    const result = validateDraft(
      draft({
        attributes: [
          { key: ' material ', value: 'latite' },
          { key: '', value: '' },
          { key: 'empty', value: '' },
        ],
      }),
    )
    expect(result.values?.attributes).toEqual({ material: 'latite', empty: '' })
  })

  it('flags a value without a name, a repeated name and a long value per row', () => {
    const { errors, values } = validateDraft(
      draft({
        attributes: [
          { key: '', value: 'orphan' },
          { key: 'a', value: '1' },
          { key: 'a ', value: '2' },
          { key: 'b', value: 'v'.repeat(501) },
          { key: 'k'.repeat(65), value: '' },
        ],
      }),
    )
    expect(values).toBeNull()
    expect(errors.rows).toEqual({
      0: 'Give this value a name.',
      2: '“a” is used twice.',
      3: 'Keep the value to 500 characters or fewer.',
      4: 'Keep the name to 64 characters or fewer.',
    })
  })

  it('allows at most 32 attributes', () => {
    const rows = Array.from({ length: 33 }, (_, index) => ({ key: `k${index}`, value: 'v' }))
    expect(validateDraft(draft({ attributes: rows })).errors.attributes).toMatch(/32/)
    expect(validateDraft(draft({ attributes: rows.slice(0, 32) })).values).not.toBeNull()
  })

  it('keeps numbers, booleans and null from the server while their text is unchanged', () => {
    const edit = draftFrom(annotation())
    expect(edit.attributes.map((row) => [row.key, row.value])).toEqual([
      ['material', 'latite'],
      ['height_m', '12.5'],
      ['checked', 'true'],
      ['source', ''],
    ])
    expect(validateDraft(edit).values?.attributes).toEqual(annotation().attributes)

    edit.attributes[1]!.value = '13'
    expect(validateDraft(edit).values?.attributes?.height_m).toBe('13')
  })

  it('sends null attributes when every row is removed', () => {
    const edit = draftFrom(annotation())
    edit.attributes = []
    expect(validateDraft(edit).values?.attributes).toBeNull()
  })
})
