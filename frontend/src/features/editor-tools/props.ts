/** What the editor page passes to every tool panel. */
export interface EditorToolProps {
  siteId: string
  projectId: string
  /** The Potree viewer instance (`window.Potree.Viewer`), or null/undefined until it exists. */
  viewer?: unknown
  /** Viewers cannot edit: the panels show the state but change nothing. */
  readonly: boolean
}
