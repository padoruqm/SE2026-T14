import { Download, List, Map, MapPin, Search } from 'lucide-vue-next'

/** The app's one icon set (Lucide), by the names the icon components take. */
export const ICONS = {
  download: Download,
  map: Map,
  pin: MapPin,
  search: Search,
  list: List,
}

export type IconName = keyof typeof ICONS
