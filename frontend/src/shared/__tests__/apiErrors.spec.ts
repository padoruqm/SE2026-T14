import { describe, expect, it } from 'vitest'

import { describeApiError, describeBuildFailure, firstField, heldByOf } from '../apiErrors'
import { ApiError } from '../http'

const validation = (location: string[], reason: string) =>
  new ApiError(422, 'VALIDATION_ERROR', 'The request is invalid', {
    fields: [{ location, reason }],
  })

describe('describeApiError', () => {
  it('explains a rectangle that misses every tile of the layer', () => {
    const error = validation(
      ['body', 'polygon'],
      'The site does not overlap any tile of the survey layer Kiama201103-LID1-C3-AHD',
    )
    expect(describeApiError(error, { subject: 'site' })).toBe(
      'The rectangle does not cover any tile of the survey Kiama201103-LID1-C3-AHD. Draw it over the tiles of the active survey (the amber outline).',
    )
  })

  it('names a taken site name', () => {
    const error = new ApiError(409, 'CONFLICT', 'A site named Beach already exists in this project')
    expect(describeApiError(error, { subject: 'site' })).toBe(
      'A site named “Beach” already exists in this project. Choose another name.',
    )
  })

  it('says to wait while a site builds and to rebuild before an export', () => {
    expect(
      describeApiError(
        new ApiError(409, 'CONFLICT', 'The site is building or exporting; wait until it finishes'),
        { subject: 'site' },
      ),
    ).toContain('Wait until it finishes')
    expect(
      describeApiError(new ApiError(409, 'CONFLICT', 'Rebuild the site before exporting')),
    ).toContain('Rebuild the site first')
  })

  it('tells who holds the lock, or that nobody does', () => {
    expect(describeApiError(new ApiError(409, 'LOCKED', 'Locked', { heldBy: 'alice' }))).toBe(
      'alice is editing this project, so changes are not allowed until they leave.',
    )
    expect(describeApiError(new ApiError(409, 'LOCKED', 'x', { heldBy: null }))).toContain(
      'Reopen the project',
    )
  })

  it('names the thing that no longer exists, never "project or site"', () => {
    expect(
      describeApiError(new ApiError(404, 'NOT_FOUND', 'Site not found'), { subject: 'site' }),
    ).toBe('This site no longer exists. Another editor may have deleted it; reload the page.')
    expect(describeApiError(new ApiError(404, 'NOT_FOUND', 'x'), { subject: 'export' })).toContain(
      'export no longer exists',
    )
  })

  it('points at the step of a refused recipe', () => {
    const error = validation(['body', 'recipe', 'ops', '1', 'zRange'], 'Field required')
    expect(describeApiError(error, { subject: 'recipe' })).toBe(
      'The server refused the recipe. Step 2: Field required.',
    )
  })

  it('covers names, network, roles and server failures', () => {
    expect(describeApiError(validation(['body', 'name'], 'String should have at most 80'))).toBe(
      'A site name needs 1 to 80 characters.',
    )
    expect(describeApiError(new ApiError(0, 'NETWORK_ERROR', 'x'))).toContain('Could not reach')
    expect(describeApiError(new ApiError(403, 'FORBIDDEN', 'x'))).toContain('can look')
    expect(describeApiError(new ApiError(500, 'INTERNAL_ERROR', 'boom'))).toContain('server had')
    expect(describeApiError(new Error('plain'))).toBe('Something went wrong. Please try again.')
  })
})

describe('helpers', () => {
  it('reads heldBy as a name or a user object', () => {
    expect(heldByOf({ heldBy: 'bob' })).toBe('bob')
    expect(heldByOf({ heldBy: { username: 'eve' } })).toBe('eve')
    expect(heldByOf({ heldBy: null })).toBeNull()
  })

  it('reads the first field problem', () => {
    expect(firstField({ fields: [{ location: ['body', 'x'], reason: 'bad' }] })).toEqual({
      location: ['body', 'x'],
      reason: 'bad',
    })
    expect(firstField({})).toBeNull()
  })

  it('describes build failures, including a restart', () => {
    expect(describeBuildFailure('interrupted')).toContain('The server restarted')
    expect(describeBuildFailure('The site and its recipe keep no points')).toContain(
      'keep no points',
    )
    expect(describeBuildFailure('The PDAL step failed')).toBe(
      'The last build failed: The PDAL step failed. Rebuild to try again.',
    )
    expect(describeBuildFailure(null)).toContain('Rebuild')
  })
})
