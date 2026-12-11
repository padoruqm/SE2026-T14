import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { createHttpMapApi, parseFootprints } from '../api'
import { MapApiError } from '../errors'
import footprints from '../__fixtures__/footprints.json'

const fetchMock = vi.fn<typeof fetch>()

function json(status: number, body: unknown) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  })
}

function feature(kind: string, properties: Record<string, unknown>) {
  return {
    type: 'Feature',
    geometry: {
      type: 'Polygon',
      coordinates: [
        [
          [0, 0],
          [1, 0],
          [1, 1],
          [0, 0],
        ],
      ],
    },
    properties: { kind, ...properties },
  }
}

function call(index = 0): { url: string; init: RequestInit } {
  const [url, init] = fetchMock.mock.calls[index]!
  return { url: String(url), init: init ?? {} }
}

beforeEach(() => vi.stubGlobal('fetch', fetchMock))

afterEach(() => {
  fetchMock.mockReset()
  vi.unstubAllGlobals()
})

describe('map api over fetch', () => {
  const api = createHttpMapApi('')

  it('reads the upload limit', async () => {
    fetchMock.mockResolvedValue(json(200, { maxUploadBytes: 2147483648 }))

    await expect(api.getLimits()).resolves.toEqual({ maxUploadBytes: 2147483648 })
    expect(call().url).toBe('/api/limits')
    expect(call().init.credentials).toBe('same-origin')
  })

  it('rejects a limits response without a usable number', async () => {
    fetchMock.mockResolvedValue(json(200, { maxUploadBytes: 'big' }))

    await expect(api.getLimits()).rejects.toMatchObject({ code: 'BAD_RESPONSE' })
  })

  it('loads footprints of the encoded project and keeps tile and site features', async () => {
    fetchMock.mockResolvedValue(json(200, footprints))

    const result = await api.getFootprints('prj a/1')

    expect(call().url).toBe('/api/projects/prj%20a%2F1/footprints')
    expect(result.features).toHaveLength(15)
    expect(result.features.filter((feature) => feature.properties.kind === 'tile')).toHaveLength(14)
    expect(result.features.filter((feature) => feature.properties.kind === 'layer')).toHaveLength(1)
  })

  it('keeps every tile, layer and site field the backend sends', () => {
    const result = parseFootprints({
      type: 'FeatureCollection',
      features: [
        feature('tile', {
          id: 'tile_1',
          name: 'a.laz',
          pointCount: 10,
          sizeBytes: 20,
          crs: 'EPSG:7856',
          crsMatchesProject: false,
          layerId: 'layer_1',
          layerLabel: 'A',
          inDefaultLayer: false,
          overlaps: [
            { id: 'tile_2', fraction: 0.5 },
            { id: 'tile_3', fraction: 0 },
            { fraction: 1 },
          ],
        }),
        feature('layer', {
          id: 'layer_1',
          name: 'A',
          tileCount: 1,
          pointCount: 10,
          crs: 'EPSG:7856',
          areaKm2: 4.5,
          isDefault: false,
        }),
        feature('site', {
          id: 'site_1',
          name: 'S',
          status: 'ready',
          layerId: 'layer_1',
          pointCount: 823210,
        }),
      ],
    })

    expect(result.features.map((f) => f.properties)).toEqual([
      {
        kind: 'tile',
        id: 'tile_1',
        name: 'a.laz',
        pointCount: 10,
        sizeBytes: 20,
        crs: 'EPSG:7856',
        crsMatchesProject: false,
        layerId: 'layer_1',
        layerLabel: 'A',
        inDefaultLayer: false,
        overlaps: [{ id: 'tile_2', fraction: 0.5 }],
      },
      {
        kind: 'layer',
        id: 'layer_1',
        name: 'A',
        tileCount: 1,
        pointCount: 10,
        crs: 'EPSG:7856',
        areaKm2: 4.5,
        isDefault: false,
      },
      {
        kind: 'site',
        id: 'site_1',
        name: 'S',
        status: 'ready',
        layerId: 'layer_1',
        pointCount: 823210,
      },
    ])
  })

  it('fills the site fields an older server omits and drops unknown statuses', () => {
    const result = parseFootprints({
      type: 'FeatureCollection',
      features: [
        feature('site', { id: 'site_1', name: 'S', status: 'weird', pointCount: null }),
        feature('site', { id: 'site_2', name: 'T', status: 'building' }),
      ],
    })

    expect(result.features.map((f) => f.properties)).toEqual([
      { kind: 'site', id: 'site_1', name: 'S', status: 'empty', layerId: null, pointCount: null },
      {
        kind: 'site',
        id: 'site_2',
        name: 'T',
        status: 'building',
        layerId: null,
        pointCount: null,
      },
    ])
  })

  it('fills the layer fields of a tile from a server that does not send them', () => {
    const result = parseFootprints({
      type: 'FeatureCollection',
      features: [feature('tile', { id: 'tile_1', name: 'a.laz', pointCount: 3 })],
    })

    expect(result.features[0]?.properties).toEqual({
      kind: 'tile',
      id: 'tile_1',
      name: 'a.laz',
      pointCount: 3,
      crs: null,
      crsMatchesProject: true,
      layerId: null,
      layerLabel: null,
      inDefaultLayer: true,
      overlaps: [],
    })
  })

  it('drops features the map cannot draw', () => {
    const tile = footprints.features[0]
    const result = parseFootprints({
      type: 'FeatureCollection',
      features: [
        tile,
        { ...tile, properties: { ...tile?.properties, kind: 'other' } },
        { ...tile, geometry: { type: 'Point', coordinates: [0, 0] } },
        null,
      ],
    })

    expect(result.features).toHaveLength(1)
  })

  it('rejects a body that is not a feature collection', () => {
    expect(() => parseFootprints({ nope: true })).toThrow(MapApiError)
  })

  it('posts a new site as name and polygon', async () => {
    fetchMock.mockResolvedValue(json(201, { id: 'site_1', name: 'North', status: 'empty' }))
    const polygon: [number, number][] = [
      [151.1, -34.1],
      [151.2, -34.1],
      [151.2, -34.0],
      [151.1, -34.0],
    ]

    const site = await api.createSite('prj_1', { name: 'North', polygon, layerId: 'lyr_a' })

    expect(site.id).toBe('site_1')
    expect(call().url).toBe('/api/projects/prj_1/sites')
    expect(call().init.method).toBe('POST')
    expect(new Headers(call().init.headers).get('Content-Type')).toBe('application/json')
    expect(JSON.parse(String(call().init.body))).toEqual({
      name: 'North',
      polygon,
      layerId: 'lyr_a',
    })
  })

  it('leaves the layer to the server when no layer is known', async () => {
    fetchMock.mockResolvedValue(json(201, { id: 'site_1', name: 'North', status: 'empty' }))
    const polygon: [number, number][] = [
      [151.1, -34.1],
      [151.2, -34.1],
      [151.2, -34.0],
    ]

    await api.createSite('prj_1', { name: 'North', polygon, layerId: null })

    expect(JSON.parse(String(call().init.body))).toEqual({ name: 'North', polygon })
  })

  it('renames a site with a PATCH carrying only the name', async () => {
    fetchMock.mockResolvedValue(json(200, { id: 'site_1', name: 'South', status: 'empty' }))

    await api.renameSite('site_1', 'South')

    expect(call().url).toBe('/api/sites/site_1')
    expect(call().init.method).toBe('PATCH')
    expect(JSON.parse(String(call().init.body))).toEqual({ name: 'South' })
  })

  it('deletes a site and accepts the empty 204 body', async () => {
    fetchMock.mockResolvedValue(new Response(null, { status: 204 }))

    await expect(api.deleteSite('site_1')).resolves.toBeUndefined()
    expect(call().url).toBe('/api/sites/site_1')
    expect(call().init.method).toBe('DELETE')
  })

  it('turns an error body into a MapApiError with code, message and details', async () => {
    fetchMock.mockResolvedValue(
      json(409, { error: { code: 'LOCKED', message: 'Held', details: { heldBy: 'alice' } } }),
    )

    await expect(api.deleteSite('site_1')).rejects.toMatchObject({
      status: 409,
      code: 'LOCKED',
      message: 'Held',
      details: { heldBy: 'alice' },
    })
  })

  it('keeps the status when the error body is not JSON', async () => {
    fetchMock.mockResolvedValue(new Response('<html>Bad gateway</html>', { status: 502 }))

    await expect(api.getLimits()).rejects.toMatchObject({ status: 502, code: 'HTTP_502' })
  })

  it('reports a network failure as status 0', async () => {
    fetchMock.mockRejectedValue(new TypeError('Failed to fetch'))

    await expect(api.getLimits()).rejects.toMatchObject({ status: 0, code: 'NETWORK' })
  })
})

class FakeXhr {
  static instances: FakeXhr[] = []
  upload: { onprogress: ((event: Partial<ProgressEvent>) => void) | null } = { onprogress: null }
  onload: (() => void) | null = null
  onerror: (() => void) | null = null
  onabort: (() => void) | null = null
  responseType = ''
  status = 0
  responseText = ''
  method = ''
  url = ''
  body: FormData | null = null
  aborted = false

  constructor() {
    FakeXhr.instances.push(this)
  }

  open(method: string, url: string) {
    this.method = method
    this.url = url
  }

  send(body: FormData) {
    this.body = body
  }

  abort() {
    this.aborted = true
    this.onabort?.()
  }

  respond(status: number, body: unknown) {
    this.status = status
    this.responseText = typeof body === 'string' ? body : JSON.stringify(body)
    this.onload?.()
  }
}

describe('tile upload over XMLHttpRequest', () => {
  const api = createHttpMapApi('')
  const file = new File(['abc'], 'tile.laz')

  beforeEach(() => {
    FakeXhr.instances = []
    vi.stubGlobal('XMLHttpRequest', FakeXhr)
  })

  it('posts the file as multipart field "file" and reports progress', async () => {
    const progress: number[] = []

    const pending = api.uploadTile('prj_1', file, { onProgress: (value) => progress.push(value) })
    const xhr = FakeXhr.instances[0]!
    xhr.upload.onprogress?.({ lengthComputable: true, loaded: 25, total: 100 })
    xhr.upload.onprogress?.({ lengthComputable: true, loaded: 50, total: 100 })
    xhr.respond(201, { id: 'tile_1', filename: 'tile.laz', pointCount: 3, sizeBytes: 3 })

    await expect(pending).resolves.toMatchObject({ id: 'tile_1' })
    expect(xhr.method).toBe('POST')
    expect(xhr.url).toBe('/api/projects/prj_1/tiles')
    expect((xhr.body!.get('file') as File).name).toBe('tile.laz')
    expect(progress).toEqual([0.25, 0.5, 1])
  })

  it('rejects with the server error for 413', async () => {
    const pending = api.uploadTile('prj_1', file)
    FakeXhr.instances[0]!.respond(413, '<html>Too large</html>')

    await expect(pending).rejects.toMatchObject({ status: 413 })
  })

  it('rejects with the error code for a file without a CRS', async () => {
    const pending = api.uploadTile('prj_1', file)
    FakeXhr.instances[0]!.respond(422, { error: { code: 'CRS_REQUIRED', message: 'no CRS' } })

    await expect(pending).rejects.toMatchObject({ status: 422, code: 'CRS_REQUIRED' })
  })

  it('rejects with CONFLICT for a duplicate tile', async () => {
    const pending = api.uploadTile('prj_1', file)
    FakeXhr.instances[0]!.respond(409, { error: { code: 'CONFLICT', message: 'duplicate' } })

    await expect(pending).rejects.toMatchObject({ status: 409, code: 'CONFLICT' })
  })

  it('aborts the request when the signal fires', async () => {
    const controller = new AbortController()
    const pending = api.uploadTile('prj_1', file, { signal: controller.signal })

    controller.abort()

    await expect(pending).rejects.toMatchObject({ name: 'AbortError' })
    expect(FakeXhr.instances[0]!.aborted).toBe(true)
  })

  it('does not start when the signal is already aborted', async () => {
    const controller = new AbortController()
    controller.abort()

    await expect(
      api.uploadTile('prj_1', file, { signal: controller.signal }),
    ).rejects.toMatchObject({ name: 'AbortError' })
    expect(FakeXhr.instances).toHaveLength(0)
  })

  it('reports a network failure as status 0', async () => {
    const pending = api.uploadTile('prj_1', file)
    FakeXhr.instances[0]!.onerror?.()

    await expect(pending).rejects.toMatchObject({ status: 0 })
  })
})
