// leaflet-rotate ships no types: what the app uses of it.
import 'leaflet'

export {}

declare module 'leaflet' {
  interface MapOptions {
    rotate?: boolean
    bearing?: number
    rotateControl?: boolean | { closeOnZeroBearing?: boolean; position?: ControlPosition }
    touchRotate?: boolean
    shiftKeyRotate?: boolean
    pitchDrag?: boolean
    touchPitch?: boolean
  }
  interface Map {
    /** Degrees clockwise from north. */
    setBearing(degrees: number, options?: { animate?: boolean; duration?: number }): this
    getBearing(): number
  }
}
