// oxlint-disable-next-line typescript/triple-slash-reference -- the augmentation must load with this module
/// <reference path="./leaflet-rotate.d.ts" />
// oxlint-disable-next-line typescript/triple-slash-reference
/// <reference path="./leaflet-rotate-module.d.ts" />
// leaflet-rotate patches the global `L` that Leaflet's browser build sets, so Leaflet loads first.
import L from 'leaflet'
import 'leaflet-rotate'
import 'leaflet/dist/leaflet.css'

export default L
