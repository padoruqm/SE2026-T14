import { describe, expect, it } from 'vitest'

import { ApiError } from '@/shared/http'

import { annotationErrorField, describeAnnotationError } from '../errors'

const validation = (location: string[], reason: string) =>
  new ApiError(422, 'VALIDATION_ERROR', 'The request is invalid', {
    fields: [{ location, reason }],
  })

describe('describeAnnotationError', () => {
  it('explains a project without a CRS', () => {
    expect(describeAnnotationError(new ApiError(409, 'CRS_REQUIRED', 'x'))).toBe(
      'This project has no coordinate system yet: upload a tile first.',
    )
  })

  it('names the editor who holds the lock, or says the lock was lost', () => {
    expect(describeAnnotationError(new ApiError(409, 'LOCKED', 'x', { heldBy: 'quang' }))).toMatch(
      /locked by quang/,
    )
    expect(describeAnnotationError(new ApiError(409, 'LOCKED', 'x', { heldBy: null }))).toMatch(
      /no longer hold the project lock/,
    )
  })

  it('names the refused field of a validation error', () => {
    expect(
      describeAnnotationError(
        validation(['body', 'title'], 'String should have at most 120 characters'),
      ),
    ).toBe('The server did not accept the title: String should have at most 120 characters.')
    expect(
      describeAnnotationError(
        validation(
          ['body', 'attributes', 'colour'],
          'Value error, Text must not contain control characters',
        ),
      ),
    ).toBe(
      'The server did not accept the attribute “colour”: Text must not contain control characters.',
    )
    expect(
      describeAnnotationError(
        validation(['body', 'lat'], 'Input should be less than or equal to 90'),
      ),
    ).toMatch(/^The server did not accept the position/)
  })

  it('covers roles, missing items, the network and the server', () => {
    expect(describeAnnotationError(new ApiError(403, 'FORBIDDEN', 'x'))).toMatch(/view annotations/)
    expect(describeAnnotationError(new ApiError(404, 'NOT_FOUND', 'x'))).toMatch(/no longer exists/)
    expect(describeAnnotationError(new ApiError(0, 'NETWORK_ERROR', 'x'))).toMatch(
      /reach the server/,
    )
    expect(describeAnnotationError(new ApiError(500, 'INTERNAL', 'x'))).toMatch(
      /server had a problem/,
    )
    expect(describeAnnotationError(new Error('boom'))).toMatch(/Something went wrong/)
  })
})

describe('annotationErrorField', () => {
  it('points at the form field of a validation error', () => {
    expect(annotationErrorField(validation(['body', 'title'], 'x'))).toBe('title')
    expect(annotationErrorField(validation(['body', 'note'], 'x'))).toBe('note')
    expect(annotationErrorField(validation(['body', 'attributes', 'k'], 'x'))).toBe('attributes')
    expect(annotationErrorField(validation(['body', 'lon'], 'x'))).toBe('position')
    expect(annotationErrorField(new ApiError(409, 'LOCKED', 'x'))).toBeNull()
  })
})
