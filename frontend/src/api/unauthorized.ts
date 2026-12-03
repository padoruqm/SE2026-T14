import type { Client } from '@/api/generated/client'
import { notifyUnauthorized } from '@/shared/http'

/** Send the person to the login page when a generated-client call is answered with a 401. */
export function reportUnauthorized(client: Client): void {
  client.interceptors.response.use((response) => {
    if (response.status === 401) notifyUnauthorized()
    return response
  })
}
