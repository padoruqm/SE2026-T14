import { onScopeDispose, reactive, toValue, watchEffect, type MaybeRefOrGetter } from 'vue'

import type { EditorTab } from './EditorSidePanel.vue'

/**
 * Work in progress that pins the side panel to its tab (a crop box being placed, a filter not
 * applied, a polygon or a measurement being drawn, a point being picked): the other tabs stay
 * shut until it is finished or cancelled, so no tool is left half done behind another.
 */
const holds = reactive(new Map<EditorTab, string>())

export function useTabHold(
  tab: EditorTab,
  busy: MaybeRefOrGetter<boolean>,
  reason: MaybeRefOrGetter<string>,
): void {
  watchEffect(() => {
    if (toValue(busy)) holds.set(tab, toValue(reason))
    else holds.delete(tab)
  })
  onScopeDispose(() => holds.delete(tab))
}

/** The tab that holds the panel and why, or null when the person may move freely. */
export function tabHold(): { tab: EditorTab; reason: string } | null {
  const first = holds.entries().next()
  return first.done ? null : { tab: first.value[0], reason: first.value[1] }
}
