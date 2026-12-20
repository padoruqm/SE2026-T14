import { describe, expect, it, vi } from 'vitest'

import {
  createBoxSection,
  defaultBoxFields,
  fieldsToDraft,
  fieldsToOp,
  normalizeDegrees,
  opToFields,
  parseBoxDraft,
  type BoxDraft,
  type BoxFields,
} from '../boxSection'
import { validateOp } from '../recipe'
import { BOUNDS, FakeBoxVolume, fakePotree, fakeViewer } from './fakes'

const draft = (overrides: Partial<BoxDraft> = {}): BoxDraft => ({
  centerX: '500050',
  centerY: '2000050',
  centerZ: '105',
  sizeX: '40',
  sizeY: '30',
  sizeZ: '20',
  rotation: '0',
  ...overrides,
})

describe('box fields and the box op', () => {
  it('turns typed values into a valid box op in radians', () => {
    const parsed = parseBoxDraft(draft({ rotation: '90' }))
    expect(parsed.error).toBeNull()
    const op = fieldsToOp(parsed.fields!)
    expect(op).toEqual({
      type: 'box',
      center: [500050, 2000050, 105],
      size: [40, 30, 20],
      rotationZ: Math.PI / 2,
      mode: 'inside',
    })
    expect(validateOp(op)).toEqual([])
  })

  it('names what is wrong with the fields', () => {
    expect(parseBoxDraft(draft({ sizeX: '' })).error).toContain('number')
    expect(parseBoxDraft(draft({ centerY: 'abc' })).error).toContain('number')
    expect(parseBoxDraft(draft({ sizeZ: '0' })).error).toContain('at least')
    expect(parseBoxDraft(draft({ sizeY: '-5' })).fields).toBeNull()
  })

  it('wraps angles into -180 to 180 degrees', () => {
    expect(normalizeDegrees(0)).toBe(0)
    expect(normalizeDegrees(270)).toBe(-90)
    expect(normalizeDegrees(-190)).toBe(170)
    expect(normalizeDegrees(180)).toBe(180)
    expect(normalizeDegrees(-180)).toBe(180)
    expect(normalizeDegrees(360)).toBe(0)
  })

  it('round-trips between an op, the fields and the draft', () => {
    const op = fieldsToOp({ center: [1, 2, 3], size: [4, 5, 6], rotationDeg: 45 })
    const fields = opToFields(op)
    expect(fields.rotationDeg).toBeCloseTo(45, 9)
    expect(fieldsToDraft(fields)).toEqual({
      centerX: '1',
      centerY: '2',
      centerZ: '3',
      sizeX: '4',
      sizeY: '5',
      sizeZ: '6',
      rotation: '45',
    })
  })

  it('starts with half of each horizontal side, centred on the data', () => {
    const start = defaultBoxFields({
      min: [BOUNDS.min[0]!, BOUNDS.min[1]!, BOUNDS.min[2]!],
      max: [BOUNDS.max[0]!, BOUNDS.max[1]!, BOUNDS.max[2]!],
    })
    expect(start).toEqual({ center: [500050, 2000050, 105], size: [50, 50, 12], rotationDeg: 0 })
  })
})

describe('createBoxSection', () => {
  const start = {
    center: [10, 20, 30] as [number, number, number],
    size: [4, 5, 6] as [number, number, number],
    rotationDeg: 0,
  }

  it('puts a selected box volume in the scene and reads it back', () => {
    const viewer = fakeViewer()
    const section = createBoxSection(viewer, fakePotree(), start, () => {})

    expect(viewer.scene.volumes).toEqual([section.volume])
    expect(viewer.inputHandler.selection).toEqual([section.volume])
    expect(section.read()).toEqual(start)

    section.write({ center: [1, 2, 3], size: [7, 8, 9], rotationDeg: 30 })
    expect(section.read().rotationDeg).toBeCloseTo(30, 9)
    expect(section.volume.position).toMatchObject({ x: 1, y: 2, z: 3 })
    expect(section.volume.scale).toMatchObject({ x: 7, y: 8, z: 9 })
    expect(section.volume.rotation).toMatchObject({ x: 0, y: 0 })
  })

  it('reports drags of the handles', () => {
    const viewer = fakeViewer()
    const onChange = vi.fn<(fields: BoxFields) => void>()
    const section = createBoxSection(viewer, fakePotree(), start, onChange)
    const volume = section.volume as unknown as FakeBoxVolume

    volume.scale.x = 12
    volume.emit('scale_changed')
    expect(onChange).toHaveBeenCalledWith(expect.objectContaining({ size: [12, 5, 6] }))
  })

  it('keeps only the rotation about Z grabbable and restores the handles afterwards', () => {
    const viewer = fakeViewer()
    const tool = viewer.transformationTool
    const before = [...tool.pickVolumes]
    const section = createBoxSection(viewer, fakePotree(), start, () => {})

    expect(tool.pickVolumes).toEqual([before[0], before[3]])
    expect(tool.rotationHandles['rotation.x']!.node.visible).toBe(false)
    expect(tool.rotationHandles['rotation.z']!.node.visible).toBe(true)

    section.dispose()
    expect(tool.pickVolumes).toEqual(before)
    expect(tool.rotationHandles['rotation.x']!.node.visible).toBe(true)
  })

  it('selects the box again when a click in empty space deselects it', () => {
    const viewer = fakeViewer()
    const section = createBoxSection(viewer, fakePotree(), start, () => {})

    viewer.inputHandler.selection = []
    ;(viewer.inputHandler as unknown as { emit(type: string): void }).emit('selection_changed')
    expect(viewer.inputHandler.selection).toEqual([section.volume])
  })

  it('draws the handles itself unless EDL or HQ rendering does', () => {
    const viewer = fakeViewer()
    createBoxSection(viewer, fakePotree(), start, () => {})
    viewer.emit('render.pass.perspective_overlay')
    expect(viewer.renderer.render).toHaveBeenCalledWith(
      viewer.transformationTool.scene,
      expect.anything(),
    )

    vi.mocked(viewer.renderer.render).mockClear()
    viewer.useEDL = true
    viewer.emit('render.pass.perspective_overlay')
    expect(viewer.renderer.render).not.toHaveBeenCalled()
  })

  it('draws the frame dark on the light backgrounds', () => {
    const viewer = fakeViewer()
    const section = createBoxSection(viewer, fakePotree(), start, () => {})
    const frame = (section.volume as unknown as FakeBoxVolume).frame.material.color.set
    expect(frame).toHaveBeenLastCalledWith(0xffffff)

    Object.assign(viewer, { background: 'white' })
    viewer.emit('background_changed')
    expect(frame).toHaveBeenLastCalledWith(0x1a2430)
    Object.assign(viewer, { background: 'black' })
    viewer.emit('background_changed')
    expect(frame).toHaveBeenLastCalledWith(0xffffff)

    section.dispose()
    expect((viewer as unknown as { count(type: string): number }).count('background_changed')).toBe(
      0,
    )
  })

  it('removes everything on dispose, once', () => {
    const viewer = fakeViewer()
    const section = createBoxSection(viewer, fakePotree(), start, () => {})
    section.dispose()
    section.dispose()

    expect(viewer.scene.volumes).toEqual([])
    expect(viewer.scene.removeVolume).toHaveBeenCalledTimes(1)
    expect(viewer.inputHandler.selection).toEqual([])
    expect(
      (viewer as unknown as { count(type: string): number }).count(
        'render.pass.perspective_overlay',
      ),
    ).toBe(0)
  })
})
