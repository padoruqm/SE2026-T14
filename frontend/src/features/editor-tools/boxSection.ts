// Box section on top of Potree 1.8.2's own tools: a `BoxVolume` in the scene plus the
// viewer's `TransformationTool`, which draws the handles of the selected volume: a
// sphere on each of the six faces (drag to resize that face, the opposite one stays),
// three axis bars (drag to move) and rotation arcs. Only the rotation about the
// vertical axis is kept, because the recipe box is turned about Z only.

import type { BoxOp, Vec3Tuple } from './recipe'
import type { BoxVolumeLike, DataBounds, PotreeNamespace, PotreeViewerLike } from './potree'

export interface BoxFields {
  center: Vec3Tuple
  size: Vec3Tuple
  /** Degrees, counter-clockwise seen from above. */
  rotationDeg: number
}

const RAD = Math.PI / 180
/** Potree never scales a side below this (TransformationTool.dragScaleHandle). */
export const MIN_BOX_SIDE = 0.1

/** Angles in the recipe are kept in (-180, 180] degrees so a full turn reads as 0. */
export function normalizeDegrees(degrees: number): number {
  const wrapped = ((((degrees + 180) % 360) + 360) % 360) - 180
  return wrapped === -180 ? 180 : wrapped
}

export function fieldsToOp(fields: BoxFields): BoxOp {
  return {
    type: 'box',
    center: [...fields.center],
    size: [...fields.size],
    rotationZ: normalizeDegrees(fields.rotationDeg) * RAD,
    mode: 'inside',
  }
}

export function opToFields(op: BoxOp): BoxFields {
  return {
    center: [...op.center],
    size: [...op.size],
    rotationDeg: normalizeDegrees(op.rotationZ / RAD),
  }
}

export const BOX_FIELD_KEYS = [
  'centerX',
  'centerY',
  'centerZ',
  'sizeX',
  'sizeY',
  'sizeZ',
  'rotation',
] as const
export type BoxFieldKey = (typeof BOX_FIELD_KEYS)[number]
export type BoxDraft = Record<BoxFieldKey, string>

export type BoxParse = { fields: BoxFields; error: null } | { fields: null; error: string }

/** Turns what was typed into the fields, or says what is wrong with them. */
export function parseBoxDraft(draft: BoxDraft): BoxParse {
  const value = {} as Record<BoxFieldKey, number>
  for (const key of BOX_FIELD_KEYS) {
    const text = draft[key].trim()
    const number = text === '' ? NaN : Number(text)
    if (!Number.isFinite(number)) return { fields: null, error: 'Every field needs a number.' }
    value[key] = number
  }
  if (value.sizeX < MIN_BOX_SIDE || value.sizeY < MIN_BOX_SIDE || value.sizeZ < MIN_BOX_SIDE) {
    return { fields: null, error: `Every side must be at least ${MIN_BOX_SIDE} m.` }
  }
  return {
    error: null,
    fields: {
      center: [value.centerX, value.centerY, value.centerZ],
      size: [value.sizeX, value.sizeY, value.sizeZ],
      rotationDeg: value.rotation,
    },
  }
}

function text(value: number): string {
  return String(Math.round(value * 1000) / 1000)
}

export function fieldsToDraft(fields: BoxFields): BoxDraft {
  return {
    centerX: text(fields.center[0]),
    centerY: text(fields.center[1]),
    centerZ: text(fields.center[2]),
    sizeX: text(fields.size[0]),
    sizeY: text(fields.size[1]),
    sizeZ: text(fields.size[2]),
    rotation: text(normalizeDegrees(fields.rotationDeg)),
  }
}

/** A starting box in the middle of the data: half of each horizontal side, the full height. */
export function defaultBoxFields(bounds: DataBounds): BoxFields {
  const [minX, minY, minZ] = bounds.min
  const [maxX, maxY, maxZ] = bounds.max
  const side = (min: number, max: number, share: number) =>
    Math.max(MIN_BOX_SIDE, Math.round((max - min) * share * 100) / 100)
  return {
    center: [(minX + maxX) / 2, (minY + maxY) / 2, (minZ + maxZ) / 2],
    size: [side(minX, maxX, 0.5), side(minY, maxY, 0.5), side(minZ, maxZ, 1.2)],
    rotationDeg: 0,
  }
}

export interface BoxSection {
  readonly volume: BoxVolumeLike
  /** Current state of the box in the 3D view. */
  read(): BoxFields
  /** Move the box in the 3D view to match typed values. */
  write(fields: BoxFields): void
  /** Remove the box and its handles from the viewer. Safe to call twice. */
  dispose(): void
}

const CHANGE_EVENTS = ['position_changed', 'scale_changed', 'orientation_changed'] as const
const HIDDEN_ROTATIONS = ['rotation.x', 'rotation.y'] as const
// Cyan frame and fill: yellow is taken by the transformation handles, green by Potree's default.
const BOX_COLOR = 0x00e0ff
const FRAME_COLOR = 0xffffff
// The white frame disappears on the light backgrounds (white, and null: the light grey).
const FRAME_COLOR_ON_LIGHT = 0x1a2430

function frameColor(viewer: PotreeViewerLike): number {
  return viewer.background === 'white' || viewer.background === null
    ? FRAME_COLOR_ON_LIGHT
    : FRAME_COLOR
}

/**
 * Add a box volume to the viewer, select it so its handles show, and call `onChange`
 * whenever a drag moves, resizes or turns it. The volume stays selected when the
 * person clicks elsewhere in the view.
 */
export function createBoxSection(
  viewer: PotreeViewerLike,
  potree: Pick<PotreeNamespace, 'BoxVolume'>,
  initial: BoxFields,
  onChange: (fields: BoxFields) => void,
): BoxSection {
  const volume = new potree.BoxVolume()
  volume.showVolumeLabel = false
  volume.label.visible = false
  volume.material.color.set(BOX_COLOR)
  volume.material.opacity = 0.18
  volume.frame.material.color.set(frameColor(viewer))

  const read = (): BoxFields => ({
    center: [volume.position.x, volume.position.y, volume.position.z],
    size: [volume.scale.x, volume.scale.y, volume.scale.z],
    rotationDeg: normalizeDegrees(volume.rotation.z / RAD),
  })
  const write = (fields: BoxFields) => {
    volume.position.set(...fields.center)
    volume.scale.set(...fields.size)
    volume.rotation.set(0, 0, normalizeDegrees(fields.rotationDeg) * RAD)
  }
  write(initial)

  const tool = viewer.transformationTool
  // The tool keeps every handle's hit volume in one list; the pointer can only
  // grab what is in it, so taking the x and y rotation out leaves a turn about Z.
  const hiddenPicks: { index: number; pick: unknown }[] = []
  const hiddenNodes: { node: { visible: boolean }; was: boolean }[] = []
  for (const name of HIDDEN_ROTATIONS) {
    const handle = tool.rotationHandles[name]
    if (!handle) continue
    hiddenNodes.push({ node: handle.node, was: handle.node.visible })
    handle.node.visible = false
    const pick = (handle.node as { children?: { children?: { handle?: unknown }[] }[] }).children
      ?.flatMap((box) => box.children ?? [])
      .find((child) => child.handle === name)
    const index = pick ? tool.pickVolumes.indexOf(pick) : -1
    if (pick && index !== -1) {
      tool.pickVolumes.splice(index, 1)
      hiddenPicks.push({ index, pick })
    }
  }

  viewer.scene.addVolume(volume)

  // Potree's plain renderer updates the transformation tool but never draws its handles (the EDL and
  // HQ renderers do), so they are drawn here after the scene pass.
  const drawHandles = () => {
    if (viewer.useEDL || viewer.useHQ) return
    viewer.renderer.render(tool.scene, viewer.scene.getActiveCamera())
  }
  viewer.addEventListener('render.pass.perspective_overlay', drawHandles)

  const recolour = () => volume.frame.material.color.set(frameColor(viewer))
  viewer.addEventListener('background_changed', recolour)

  const changed = () => onChange(read())
  for (const type of CHANGE_EVENTS) volume.addEventListener(type, changed)

  let disposed = false
  const keepSelected = () => {
    if (disposed || viewer.inputHandler.selection.includes(volume)) return
    viewer.inputHandler.toggleSelection(volume)
  }
  viewer.inputHandler.addEventListener('selection_changed', keepSelected)
  viewer.inputHandler.toggleSelection(volume)

  return {
    volume,
    read,
    write,
    dispose() {
      if (disposed) return
      disposed = true
      viewer.removeEventListener('render.pass.perspective_overlay', drawHandles)
      viewer.removeEventListener('background_changed', recolour)
      viewer.inputHandler.removeEventListener('selection_changed', keepSelected)
      for (const type of CHANGE_EVENTS) volume.removeEventListener(type, changed)
      viewer.inputHandler.deselect(volume)
      viewer.scene.removeVolume(volume)
      for (const { node, was } of hiddenNodes) node.visible = was
      for (const { index, pick } of hiddenPicks.reverse()) tool.pickVolumes.splice(index, 0, pick)
    },
  }
}
