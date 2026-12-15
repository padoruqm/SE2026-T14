import { afterEach, describe, expect, it, vi } from 'vitest'

import { ApiError } from '@/shared/http'

import { annotationApi, annotationExportUrl, parseAnnotation, parseAnnotations } from '../api'
import { annotation } from './fixtures'

function stubFetch(response: Response = Response.json({})) {
  const fetchMock = vi.fn<typeof fetch>(() => Promise.resolve(response.clone()))
  vi.stubGlobal('fetch', fetchMock)
  return fetchMock
}

function lastCall(fetchMock: ReturnType<typeof stubFetch>) {
  const [path, init] = fetchMock.mock.calls[fetchMock.mock.calls.length - 1]!
  return { path, method: init?.method, body: init?.body }
}

afterEach(() => {
  vi.unstubAllGlobals()
})

describe('parseAnnotation', () => {
  it('keeps every field of a server annotation', () => {
    const source = annotation({ z: 4.44, siteId: 'site_1' })
    expect(parseAnnotation(JSON.parse(JSON.stringify(source)))).toEqual(source)
  })

  it('fills what an older server may omit and drops unknown attribute values', () => {
    const parsed = parseAnnotation({
      id: 'ann_2',
      lon: 150.86,
      lat: -34.67,
      title: 'Spot',
      attributes: { ok: 'yes', nested: { a: 1 }, list: [1], big: Number.NaN, flag: false },
    })
    expect(parsed).toMatchObject({
      id: 'ann_2',
      note: '',
      siteId: null,
      z: null,
      crs: '',
      attributes: { ok: 'yes', flag: false },
    })
    expect(Number.isNaN(parsed?.x)).toBe(true)
  })

  it('refuses an annotation without an id or a position', () => {
    expect(parseAnnotation({ id: 'ann_3', lon: 'x', lat: 1 })).toBeNull()
    expect(parseAnnotation({ lon: 1, lat: 1 })).toBeNull()
    expect(parseAnnotation(null)).toBeNull()
  })

  it('drops malformed entries of a list but refuses a body that is not a list', () => {
    expect(parseAnnotations([annotation(), { id: 'bad' }])).toHaveLength(1)
    expect(() => parseAnnotations({ items: [] })).toThrow(ApiError)
  })
})

describe('annotation api', () => {
  it('lists the annotations of a project', async () => {
    const fetchMock = stubFetch(Response.json([annotation()]))

    await expect(annotationApi.list('prj 1')).resolves.toEqual([annotation()])
    expect(lastCall(fetchMock)).toMatchObject({
      path: '/api/projects/prj%201/annotations',
      method: 'GET',
    })
  })

  it('creates one with lon/lat and returns the parsed answer', async () => {
    const fetchMock = stubFetch(Response.json(annotation(), { status: 201 }))

    const created = await annotationApi.create('prj_1', {
      title: 'Kiama Blowhole',
      lon: 150.8641,
      lat: -34.6716,
    })

    expect(created.x).toBeCloseTo(304303.982)
    expect(lastCall(fetchMock)).toMatchObject({
      path: '/api/projects/prj_1/annotations',
      method: 'POST',
      body: '{"title":"Kiama Blowhole","lon":150.8641,"lat":-34.6716}',
    })
  })

  it('patches and deletes by annotation id', async () => {
    const fetchMock = stubFetch(Response.json(annotation({ title: 'New' })))
    await expect(
      annotationApi.update('ann_1', { title: 'New', note: null }),
    ).resolves.toMatchObject({ title: 'New' })
    expect(lastCall(fetchMock)).toMatchObject({
      path: '/api/annotations/ann_1',
      method: 'PATCH',
      body: '{"title":"New","note":null}',
    })

    stubFetch(new Response(null, { status: 204 }))
    await expect(annotationApi.remove('ann_1')).resolves.toBeUndefined()
  })

  it('turns an error body into an ApiError with code and details', async () => {
    stubFetch(
      Response.json(
        { error: { code: 'LOCKED', message: 'locked', details: { heldBy: 'erin' } } },
        { status: 409 },
      ),
    )
    const failure = await annotationApi.remove('ann_1').catch((error: unknown) => error)
    expect(failure).toBeInstanceOf(ApiError)
    expect(failure).toMatchObject({ status: 409, code: 'LOCKED', heldBy: 'erin' })
  })

  it('refuses a malformed created annotation', async () => {
    stubFetch(Response.json({ id: 'ann_1' }, { status: 201 }))
    await expect(annotationApi.create('prj_1', { title: 'x', lon: 1, lat: 1 })).rejects.toThrow(
      'malformed',
    )
  })

  it('builds same-origin export links', () => {
    expect(annotationExportUrl('prj_1', 'kml')).toBe(
      '/api/projects/prj_1/annotations/export?format=kml',
    )
    expect(annotationExportUrl('a/b', 'csv')).toBe(
      '/api/projects/a%2Fb/annotations/export?format=csv',
    )
  })
})
