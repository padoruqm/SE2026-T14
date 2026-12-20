import { reactive } from 'vue'

import { allVisible, type ClassVisibility } from '@/features/viewer/classVisibility'
import type { ColorMode } from '@/features/viewer/colorModes'
import { LIGHT_POINT_BUDGET, lightBudgetReason, readDevice } from '@/features/viewer/deviceProfile'
import {
  DEFAULT_VIEWER_SETTINGS,
  type CameraState,
  type ViewerSettings,
} from '@/features/viewer/viewerSettings'

/** Everything about how one site is looked at, kept while its tab is not the active one. */
export interface SiteView {
  settings: ViewerSettings
  pointSize: number
  /** `null` picks the default for the point cloud once its attributes are known. */
  colorMode: ColorMode | null
  camera: CameraState | null
  /** Classes the 3D view draws (display only, nothing is saved to the site). */
  classes: ClassVisibility
}

/** Set when this device starts with the light point budget, with the reason shown in the panel. */
export const autoBudgetReason = lightBudgetReason(readDevice())

function createView(): SiteView {
  const settings = structuredClone(DEFAULT_VIEWER_SETTINGS)
  if (autoBudgetReason) settings.pointBudget = LIGHT_POINT_BUDGET
  return {
    settings,
    pointSize: 1,
    colorMode: null,
    camera: null,
    classes: allVisible(),
  }
}

const views = reactive(new Map<string, SiteView>())

/** The view state of every site opened in this session. It is lost on a page reload. */
export function useSiteViews() {
  function get(siteId: string): SiteView {
    if (!views.has(siteId)) views.set(siteId, createView())
    return views.get(siteId)!
  }

  return {
    get,
    update(
      siteId: string,
      patch: Partial<Omit<SiteView, 'settings'>> & { settings?: Partial<ViewerSettings> },
    ) {
      const view = get(siteId)
      const { settings, ...rest } = patch
      Object.assign(view, rest)
      if (settings) Object.assign(view.settings, settings)
    },
    saveCamera(siteId: string, camera: CameraState | null) {
      if (camera) get(siteId).camera = camera
    },
    forget(siteId: string) {
      views.delete(siteId)
    },
    clear() {
      views.clear()
    },
  }
}
