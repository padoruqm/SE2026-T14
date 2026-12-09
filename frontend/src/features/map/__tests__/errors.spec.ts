import { describe, expect, it } from 'vitest'

import { MapApiError, describeMapError, errorFromResponse } from '../errors'

describe('describeMapError', () => {
  it('names the limit for a 413', () => {
    const text = describeMapError(new MapApiError(413, 'HTTP_413', 'x'), {
      maxUploadBytes: 2 * 1024 ** 3,
    })

    expect(text).toBe('The file is larger than the upload limit of 2.00 GB.')
  })

  it('asks for a CRS when the file declares none', () => {
    const text = describeMapError(errorFromResponse(422, { error: { code: 'CRS_REQUIRED' } }))

    expect(text).toContain('does not say which coordinate system')
    expect(text).toContain('EPSG')
  })

  it('says a file is not a readable point cloud for INVALID_POINT_CLOUD', () => {
    const text = describeMapError(
      errorFromResponse(422, {
        error: { code: 'INVALID_POINT_CLOUD', message: 'raw backend text' },
      }),
    )

    expect(text).toContain('not a readable LAS or LAZ')
    expect(text).not.toContain('raw backend text')
  })

  it('says a duplicate tile is already in the project for CONFLICT', () => {
    const text = describeMapError(errorFromResponse(409, { error: { code: 'CONFLICT' } }))

    expect(text).toContain('already in the project')
  })

  it('does not treat a differing CRS as an error any more', () => {
    const text = describeMapError(
      errorFromResponse(422, { error: { code: 'CRS_MISMATCH', message: 'plain text' } }),
    )

    expect(text).toBe('plain text')
  })

  it('names the limit for FILE_TOO_LARGE from the server', () => {
    const text = describeMapError(
      errorFromResponse(413, { error: { code: 'FILE_TOO_LARGE', message: 'x' } }),
      { maxUploadBytes: 512 * 1024 ** 2 },
    )

    expect(text).toBe('The file is larger than the upload limit of 512 MB.')
  })

  it('names who holds the lock for LOCKED', () => {
    const error = errorFromResponse(409, {
      error: { code: 'LOCKED', details: { heldBy: 'alice' } },
    })

    expect(describeMapError(error)).toContain('locked by alice')
  })

  it('reads a holder object with a username', () => {
    const error = errorFromResponse(409, {
      error: { code: 'LOCKED', details: { heldBy: { username: 'bob' } } },
    })

    expect(describeMapError(error)).toContain('locked by bob')
  })

  it('still reads LOCKED without a holder', () => {
    expect(describeMapError(errorFromResponse(409, { error: { code: 'LOCKED' } }))).toContain(
      'by another editor',
    )
  })

  it('tells apart a lost lock and a missing permission', () => {
    expect(
      describeMapError(errorFromResponse(403, { error: { code: 'NOT_LOCK_HOLDER' } })),
    ).toContain('lock')
    expect(describeMapError(errorFromResponse(403, { error: { code: 'FORBIDDEN' } }))).toContain(
      'not allowed',
    )
  })

  it('shows the server message for other 422 errors', () => {
    const error = errorFromResponse(422, {
      error: { code: 'INVALID_LAS', message: 'Not a LAS file' },
    })

    expect(describeMapError(error)).toBe('Not a LAS file')
  })

  it('handles network, session and server failures', () => {
    expect(describeMapError(new MapApiError(0, 'NETWORK', ''))).toContain('Could not reach')
    expect(describeMapError(new MapApiError(401, 'UNAUTHENTICATED', ''))).toContain('Sign in')
    expect(describeMapError(new MapApiError(500, 'INTERNAL', ''))).toContain('server had a problem')
  })

  it('has a generic text for anything else', () => {
    expect(describeMapError(new Error('boom'))).toBe('Something went wrong. Please try again.')
  })
})
