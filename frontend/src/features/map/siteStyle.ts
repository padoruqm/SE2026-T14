import L from './leaflet'
import type { SiteProperties, SiteStatus } from './types'

/**
 * How a site is drawn, on the project's map and on the map home's overview alike.
 */
// Sites take the colour of their status, the same hues as the status chips in the panel and
// editor. Saturated, so they read on the light OpenStreetMap (sea, parks) and on dark imagery.
export const SITE_COLORS: Record<SiteStatus, string> = {
  empty: '#4c9aff',
  building: '#a371f7',
  ready: '#1f6feb',
  stale: '#ff7a1a',
  failed: '#e5302a',
}

export const FAILED_HATCH_ID = 'fp-failed-hatch'

/** The hatch pattern of failed sites, in a hidden SVG next to the map (ids are page-wide). */
export function addFailedHatch(container: HTMLElement): void {
  if (document.getElementById(FAILED_HATCH_ID)) return
  const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg')
  svg.setAttribute('aria-hidden', 'true')
  svg.setAttribute('width', '0')
  svg.setAttribute('height', '0')
  svg.style.position = 'absolute'
  svg.innerHTML = `<defs><pattern id="${FAILED_HATCH_ID}" width="10" height="10" patternUnits="userSpaceOnUse" patternTransform="rotate(45)"><rect width="10" height="10" fill="#e5302a" fill-opacity="0.1"/><line x1="0" y1="0" x2="0" y2="10" stroke="#e5302a" stroke-width="3" stroke-opacity="0.45"/></pattern></defs>`
  container.append(svg)
}

export function siteStyle(site: SiteProperties, muted: boolean): L.PathOptions {
  const color = SITE_COLORS[site.status] ?? SITE_COLORS.empty
  if (muted) {
    return {
      color,
      weight: 1.5,
      opacity: 0.55,
      dashArray: '3 5',
      fillColor: color,
      fillOpacity: 0.05,
    }
  }
  switch (site.status) {
    // Not built: an outline only.
    case 'empty':
      return {
        color,
        weight: 2.5,
        opacity: 1,
        dashArray: '7 5',
        fillColor: color,
        fillOpacity: 0.06,
      }
    // The dashes run while the build does (CSS animation, see fp-site-building).
    case 'building':
      return {
        color,
        weight: 3,
        opacity: 1,
        dashArray: '8 6',
        fillColor: color,
        fillOpacity: 0.12,
        className: 'fp-site-building',
      }
    // Red hatching: a plain red fill mixes with the blue sea of OpenStreetMap into grey.
    case 'failed':
      return { color, weight: 3, opacity: 1, fillColor: `url(#${FAILED_HATCH_ID})`, fillOpacity: 1 }
    default:
      return { color, weight: 3, opacity: 1, fillColor: color, fillOpacity: 0.18 }
  }
}

export function siteLabel(site: SiteProperties, layerName: string | null | undefined): HTMLElement {
  const box = document.createElement('div')
  const name = document.createElement('span')
  name.className = 'fp-site-name'
  name.textContent = site.name
  const status = document.createElement('span')
  status.className = `fp-site-status is-${site.status}`
  status.textContent = layerName ? `${site.status} · ${layerName}` : site.status
  box.append(name, status)
  return box
}
